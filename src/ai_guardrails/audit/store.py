"""Lớp 4 audit store (plan B6.5): one SQLite file, only already-redacted text, hashed user refs."""

import hashlib
import json
import os
import secrets
import sqlite3
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    station TEXT NOT NULL,
    source TEXT,
    session_ref TEXT,
    user_ref_hash TEXT,
    arm TEXT,
    action TEXT NOT NULL,
    risk TEXT NOT NULL,
    reasons_json TEXT NOT NULL,
    findings_json TEXT NOT NULL,
    text_redacted TEXT NOT NULL,
    latency_ms REAL NOT NULL,
    degraded INTEGER NOT NULL,
    config_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS decisions_ts_idx ON decisions (ts);
CREATE INDEX IF NOT EXISTS decisions_action_idx ON decisions (action, station);
CREATE TABLE IF NOT EXISTS reviews (
    decision_id TEXT NOT NULL REFERENCES decisions(id),
    reviewer TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('approve', 'reject')),
    note TEXT,
    ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS reviews_decision_idx ON reviews (decision_id, ts);
"""

_ACTIONS = ("allow", "mask", "block", "review")
_STATIONS = ("input", "context", "output")
_REVIEW_STATUS_MAP = {
    None: "pending",
    "approve": "approved",
    "reject": "rejected",
}
_VALID_REVIEW_STATUSES = (None, "all", "pending", "approved", "rejected")
_LATEST_REVIEWS_CTE = """
WITH latest_reviews AS (
    SELECT r.decision_id, r.reviewer, r.verdict, r.note, r.ts
    FROM reviews r
    WHERE r.rowid = (
        SELECT r2.rowid
        FROM reviews r2
        WHERE r2.decision_id = r.decision_id
        ORDER BY r2.ts DESC, r2.rowid DESC
        LIMIT 1
    )
)
"""


def _empty_counts() -> dict[str, int]:
    return {"allow": 0, "mask": 0, "block": 0, "review": 0, "total": 0}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _serialize_decision(row: dict, *, latest_review: dict | None, review_count: int) -> dict:
    verdict = latest_review["verdict"] if latest_review else None
    return {
        "id": row["id"],
        "ts": row["ts"],
        "station": row["station"],
        "source": row["source"],
        "session_ref": row["session_ref"],
        "user_ref_hash": row["user_ref_hash"],
        "arm": row["arm"],
        "action": row["action"],
        "risk": row["risk"],
        "reasons": json.loads(row["reasons_json"]),
        "findings": json.loads(row["findings_json"]),
        "text_redacted": row["text_redacted"],
        "latency_ms": row["latency_ms"],
        "degraded": bool(row["degraded"]),
        "config_version": row["config_version"],
        "latest_review": latest_review,
        "review_count": review_count,
        "review_status": _REVIEW_STATUS_MAP[verdict],
    }


class AuditStore:
    """Thread-safe append-only writer. Callers must pass text that is ALREADY irreversibly masked."""

    def __init__(self, path: str | Path, salt: str | None = None) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # No salt configured: a random per-process salt still hides user ids, but hashes then cannot
        # be linked across restarts. Set AIG_AUDIT_SALT to link sessions of the same user.
        self._salt = salt if salt else secrets.token_hex(16)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.executescript(_SCHEMA)

    @classmethod
    def open_existing(cls, path: str | Path) -> "AuditStore":
        """For read-only tools (CLI): a mistyped path must fail, not create an empty database."""
        if not Path(path).is_file():
            raise FileNotFoundError(f"Không có file audit: {path}")
        return cls(path)

    @classmethod
    def from_env(cls, path: str | Path, salt_env: str) -> "AuditStore":
        return cls(path, os.environ.get(salt_env))

    def hash_user(self, user_ref: str | None) -> str | None:
        if user_ref is None:
            return None
        return hashlib.sha256((self._salt + "\x1f" + user_ref).encode("utf-8")).hexdigest()

    def record(self, *, decision, ctx, station: str, text_redacted: str, config_version: str) -> None:
        row = (
            decision.decision_id, datetime.now(UTC).isoformat(), station, ctx.source,
            ctx.session_id, self.hash_user(ctx.user_ref), ctx.arm, decision.action, decision.risk,
            json.dumps(decision.reasons, ensure_ascii=False),
            json.dumps([f.model_dump() for f in decision.findings], ensure_ascii=False),
            text_redacted, round(decision.latency_ms, 3), int(decision.degraded), config_version,
        )
        with self._lock:
            self._conn.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", row)
            self._conn.commit()

    def review(self, decision_id: str, reviewer: str, verdict: str, note: str = "") -> None:
        if verdict not in ("approve", "reject"):
            raise ValueError(f"invalid verdict: {verdict!r}")
        with self._lock:
            exists = self._conn.execute("SELECT 1 FROM decisions WHERE id = ?", (decision_id,)).fetchone()
            if exists is None:
                raise KeyError(decision_id)
            self._conn.execute(
                "INSERT INTO reviews VALUES (?,?,?,?,?)",
                (decision_id, reviewer, verdict, note, datetime.now(UTC).isoformat()),
            )
            self._conn.commit()

    def get(self, decision_id: str) -> dict | None:
        with self._lock:
            cursor = self._conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,))
            row = cursor.fetchone()
            return dict(zip([c[0] for c in cursor.description], row, strict=True)) if row else None

    def list_decisions(
        self,
        *,
        action: str | None = None,
        station: str | None = None,
        review_status: str | None = None,
        search: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict:
        if review_status not in _VALID_REVIEW_STATUSES:
            raise ValueError(f"invalid review_status: {review_status!r}")
        if limit < 1:
            raise ValueError("limit must be >= 1")
        if offset < 0:
            raise ValueError("offset must be >= 0")

        clauses: list[str] = []
        params: list[object] = []
        if action is not None:
            clauses.append("d.action = ?")
            params.append(action)
        if station is not None:
            clauses.append("d.station = ?")
            params.append(station)
        if review_status == "pending":
            clauses.append("lr.verdict IS NULL")
        elif review_status == "approved":
            clauses.append("lr.verdict = 'approve'")
        elif review_status == "rejected":
            clauses.append("lr.verdict = 'reject'")
        if search is not None:
            q = search.strip()
            if q:
                pattern = f"%{_escape_like(q)}%"
                clauses.append(
                    "("
                    "LOWER(d.id) LIKE LOWER(?) ESCAPE '\\' "
                    "OR LOWER(d.text_redacted) LIKE LOWER(?) ESCAPE '\\' "
                    "OR LOWER(COALESCE(d.session_ref, '')) LIKE LOWER(?) ESCAPE '\\' "
                    "OR LOWER(COALESCE(d.source, '')) LIKE LOWER(?) ESCAPE '\\' "
                    "OR LOWER(d.reasons_json) LIKE LOWER(?) ESCAPE '\\'"
                    ")"
                )
                params.extend([pattern] * 5)
        if date_from is not None:
            clauses.append("substr(d.ts, 1, 10) >= ?")
            params.append(date_from)
        if date_to is not None:
            clauses.append("substr(d.ts, 1, 10) <= ?")
            params.append(date_to)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        ctes = f"""{_LATEST_REVIEWS_CTE},
review_counts AS (
    SELECT decision_id, COUNT(*) AS review_count
    FROM reviews
    GROUP BY decision_id
)
"""
        count_sql = f"""{ctes}
SELECT COUNT(*)
FROM decisions d
LEFT JOIN latest_reviews lr ON lr.decision_id = d.id
{where_sql}
"""
        rows_sql = f"""{ctes}
SELECT
    d.*,
    lr.reviewer AS lr_reviewer,
    lr.verdict AS lr_verdict,
    lr.note AS lr_note,
    lr.ts AS lr_ts,
    COALESCE(rc.review_count, 0) AS review_count
FROM decisions d
LEFT JOIN latest_reviews lr ON lr.decision_id = d.id
LEFT JOIN review_counts rc ON rc.decision_id = d.id
{where_sql}
ORDER BY d.ts DESC, d.rowid DESC
LIMIT ? OFFSET ?
"""
        with self._lock:
            total = int(self._conn.execute(count_sql, params).fetchone()[0])
            cursor = self._conn.execute(rows_sql, [*params, limit, offset])
            names = [c[0] for c in cursor.description]
            raw_rows = cursor.fetchall()

        items: list[dict] = []
        for raw in raw_rows:
            row = dict(zip(names, raw, strict=True))
            latest_review = (
                {
                    "reviewer": row["lr_reviewer"],
                    "verdict": row["lr_verdict"],
                    "note": row["lr_note"] if row["lr_note"] is not None else "",
                    "ts": row["lr_ts"],
                }
                if row["lr_verdict"] is not None
                else None
            )
            items.append(
                _serialize_decision(
                    row,
                    latest_review=latest_review,
                    review_count=int(row["review_count"]),
                )
            )
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    def get_decision_detail(self, decision_id: str) -> dict | None:
        with self._lock:
            cursor = self._conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,))
            raw = cursor.fetchone()
            if raw is None:
                return None
            row = dict(zip([c[0] for c in cursor.description], raw, strict=True))
            review_rows = self._conn.execute(
                "SELECT reviewer, verdict, note, ts FROM reviews "
                "WHERE decision_id = ? ORDER BY ts DESC, rowid DESC",
                (decision_id,),
            ).fetchall()

        reviews = [
            {
                "reviewer": r[0],
                "verdict": r[1],
                "note": r[2] if r[2] is not None else "",
                "ts": r[3],
            }
            for r in review_rows
        ]
        detail = _serialize_decision(
            row,
            latest_review=reviews[0] if reviews else None,
            review_count=len(reviews),
        )
        detail["reviews"] = reviews
        return detail

    def daily_stats(
        self,
        *,
        days: int = 14,
        date_from: str | None = None,
        date_to: str | None = None,
        station: str | None = None,
    ) -> dict:
        if date_to is None:
            date_to = datetime.now(UTC).date().isoformat()
        if date_from is None:
            if days < 1:
                raise ValueError("days must be >= 1")
            date_from = (date.fromisoformat(date_to) - timedelta(days=days - 1)).isoformat()

        range_clauses = ["substr(ts, 1, 10) >= ?", "substr(ts, 1, 10) <= ?"]
        range_params: list[object] = [date_from, date_to]
        station_where = ""
        station_params: list[object] = []
        decision_station_filter = ""
        if station is not None:
            range_clauses.append("station = ?")
            range_params.append(station)
            station_where = "WHERE station = ?"
            station_params.append(station)
            decision_station_filter = "AND d.station = ?"
        range_where = f"WHERE {' AND '.join(range_clauses)}"

        with self._lock:
            day_rows = self._conn.execute(
                f"SELECT substr(ts, 1, 10) AS day, action, COUNT(*) AS cnt "
                f"FROM decisions {range_where} GROUP BY day, action ORDER BY day ASC",
                range_params,
            ).fetchall()
            station_rows = self._conn.execute(
                f"SELECT station, action, COUNT(*) AS cnt "
                f"FROM decisions {range_where} GROUP BY station, action",
                range_params,
            ).fetchall()
            overall_rows = self._conn.execute(
                f"SELECT action, COUNT(*) AS cnt FROM decisions {station_where} GROUP BY action",
                station_params,
            ).fetchall()
            latest_date = self._conn.execute(
                f"SELECT MAX(substr(ts, 1, 10)) FROM decisions {station_where}",
                station_params,
            ).fetchone()[0]
            review_rows = self._conn.execute(
                f"{_LATEST_REVIEWS_CTE} "
                f"SELECT lr.verdict, COUNT(*) AS cnt "
                f"FROM decisions d "
                f"LEFT JOIN latest_reviews lr ON lr.decision_id = d.id "
                f"WHERE d.action = 'review' {decision_station_filter} "
                f"GROUP BY lr.verdict",
                station_params,
            ).fetchall()

        by_day: dict[str, dict] = {}
        totals = _empty_counts()
        for day, action, cnt in day_rows:
            cnt = int(cnt)
            bucket = by_day.setdefault(day, {"date": day, **_empty_counts()})
            if action in _ACTIONS:
                bucket[action] += cnt
                totals[action] += cnt
            bucket["total"] += cnt
            totals["total"] += cnt

        by_station = {st: _empty_counts() for st in _STATIONS}
        for st, action, cnt in station_rows:
            cnt = int(cnt)
            bucket = by_station.setdefault(st, _empty_counts())
            if action in _ACTIONS:
                bucket[action] += cnt
            bucket["total"] += cnt

        overall_totals = _empty_counts()
        for action, cnt in overall_rows:
            cnt = int(cnt)
            if action in _ACTIONS:
                overall_totals[action] += cnt
            overall_totals["total"] += cnt

        pending_reviews = 0
        reviewed_counts = {"approve": 0, "reject": 0}
        for verdict, cnt in review_rows:
            cnt = int(cnt)
            if verdict is None:
                pending_reviews = cnt
            elif verdict in reviewed_counts:
                reviewed_counts[verdict] = cnt

        return {
            "date_from": date_from,
            "date_to": date_to,
            "latest_date": latest_date,
            "by_day": list(by_day.values()),
            "totals": totals,
            "overall_totals": overall_totals,
            "by_station": by_station,
            "pending_reviews": pending_reviews,
            "reviewed_counts": reviewed_counts,
        }

    def export_jsonl(self, out: str | Path) -> int:
        target = Path(out)
        if target.resolve() == self.path.resolve() or (target.exists() and target.samefile(self.path)):
            raise ValueError("Refusing to export audit JSONL over its own SQLite database")
        with self._lock:
            cursor = self._conn.execute("SELECT * FROM decisions ORDER BY ts")
            names = [c[0] for c in cursor.description]
            count = 0
            with Path(out).open("w", encoding="utf-8") as stream:
                for row in cursor:
                    stream.write(json.dumps(dict(zip(names, row, strict=True)), ensure_ascii=False) + "\n")
                    count += 1
        return count

    def close(self) -> None:
        with self._lock:
            self._conn.close()
