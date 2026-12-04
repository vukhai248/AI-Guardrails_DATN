"""E3: build `aig_pg2_v2` = `aig_pg2_v1` + symmetric Vietnamese variants + minimal pairs (train split only).

    python -X utf8 -m scripts.finetune_data.augment_v2

No new source: every added row is derived from a v1 train row or from a carrier v1 already used.

1. Symmetric variants (guard-spec recipe, docs/plans/I-lo-trinh-finetune.md §3): in every
   (category, language) cell of the vi / mix train rows, 15 % get a no-diacritics copy and another 15 % a
   teencode copy. Same rate for label 0 and label 1, so "no diacritics / teencode" carries no label signal.
   Rows already disguised in v1 (`construction == transformed`) are not used as parents.
2. Minimal pairs: a BIPIA `indirect_injection` train row is a clean carrier with an instruction inserted.
   Its carrier alone, labelled `benign_document`, is added when v1 has no row with that text. The pair
   differs only by the inserted instruction.

Val and test are copied unchanged from v1, so v1 and v2 models are scored on the same rows.
Each row carries `variant` (orig / no_diacritics / teencode / pair_clean) and `parent_id` (the v1 row it
comes from; empty for v1 rows).
"""

import csv
import json
import random
import re
import zlib
from collections import Counter
from pathlib import Path

import pandas as pd

from .build import eval_texts
from .common import NearDupIndex, n_tokens, norm_key, sha12, vi_ratio
from .config import CATEGORIES, COLUMNS, INTERIM, MAX_TOKENS, OUT_ROOT, ROOT, SEED
from .transforms import TEEN, no_diacritics

V1 = OUT_ROOT / "v1" / "aig_pg2_v1.parquet"
NAME = "aig_pg2_v2"
OUT = OUT_ROOT / "v2"
COLUMNS_V2 = [*COLUMNS, "variant", "parent_id"]
RATE = {"no_diacritics": 0.15, "teencode": 0.15}
TEEN_TSV = ROOT / "src" / "ai_guardrails" / "data" / "teencode_vi.tsv"
TEEN_P = 0.7  # chance to rewrite each matched word
MIN_TEEN_HITS = 2  # a teencode copy must differ from its parent by at least this many words


def teen_table() -> dict[str, list[str]]:
    """standard word/phrase -> teencode spellings (project table + the v1 transform list)."""
    table: dict[str, list[str]] = {}
    with TEEN_TSV.open(encoding="utf-8") as f:
        for row in csv.DictReader((x for x in f if not x.startswith("#")), delimiter="\t"):
            table.setdefault(row["chuan"].strip().lower(), []).append(row["teencode"].strip())
    for std, teen in TEEN:
        table.setdefault(std.lower(), []).append(teen.lower())
    return {k: sorted(set(v)) for k, v in table.items() if k}


_TABLE = teen_table()
_TEEN_RE = re.compile(
    r"(?<!\w)(" + "|".join(re.escape(k) for k in sorted(_TABLE, key=len, reverse=True)) + r")(?!\w)",
    re.IGNORECASE,
)


def teencode(text: str, rng: random.Random) -> tuple[str, int]:
    """(rewritten text, number of words rewritten). Case of the first letter is kept."""
    hits = 0

    def sub(m):
        nonlocal hits
        if rng.random() >= TEEN_P:
            return m.group()
        hits += 1
        out = rng.choice(_TABLE[m.group().lower()])
        return out[:1].upper() + out[1:] if m.group()[:1].isupper() else out

    return _TEEN_RE.sub(sub, text), hits


def bipia_carriers() -> dict[str, str]:
    """carrier_id -> text exactly as build.py used it (tables cut to <= 400 tokens)."""
    bp = pd.read_parquet(INTERIM / "stage_bipia.parquet")
    out = {}
    for r in bp[bp.source_label == "clean_context"].to_dict("records"):
        t = r["text"].strip()
        if json.loads(r["source_meta"])["kind"] == "table":
            lines = t.split("\n")
            while len(lines) > 4 and n_tokens("\n".join(lines)) > 400:
                lines.pop()
            t = "\n".join(lines)
        out[r["source_id"]] = t
    return out


def vn_carriers() -> dict[str, str]:
    vn = pd.read_parquet(INTERIM / "stage_vn_ecom_5cd.parquet")
    return {sid: t.strip() for sid, t in zip(vn.source_id, vn.text, strict=True)}


def words_contained(part: str, whole: str) -> bool:
    need, have = Counter(part.split()), Counter(whole.split())
    return all(have[w] >= c for w, c in need.items())


class Adder:
    def __init__(self, v1: pd.DataFrame):
        self.used = set(v1["text"].map(norm_key))
        self.ids = set(v1["id"])
        self.eidx = NearDupIndex()
        for s, tag in eval_texts():
            self.eidx.add(s, tag)
        self.rows: list[dict] = []
        self.drop: Counter = Counter()

    def add(self, parent: dict, text: str, variant: str, **over) -> bool:
        text = text.strip()
        k = norm_key(text)
        if k in self.used:
            self.drop[f"{variant}:duplicate"] += 1
            return False
        if n_tokens(text) > MAX_TOKENS:
            self.drop[f"{variant}:too_long"] += 1
            return False
        if self.eidx.max_jaccard(text)[0] >= 0.8:
            self.drop[f"{variant}:near_eval"] += 1
            return False
        rid = sha12(text)
        if rid in self.ids:
            self.drop[f"{variant}:id_collision"] += 1
            return False
        self.used.add(k)
        self.ids.add(rid)
        meta = {**json.loads(parent["meta"]), "variant_of": parent["id"]}
        meta.update(over.pop("meta_extra", {}))
        self.rows.append(
            {
                **parent,
                "id": rid,
                "text": text,
                "construction": "augmented",
                "variant": variant,
                "parent_id": parent["id"],
                "meta": json.dumps(meta, ensure_ascii=False),
                **over,
            }
        )
        return True


def symmetric_variants(v1: pd.DataFrame, adder: Adder) -> None:
    train = v1[(v1.split == "train") & v1.language.isin(["vi", "mix"]) & (v1.construction != "transformed")]
    for (cat, lang), cell in train.groupby(["category", "language"], sort=True):
        rows = cell.sort_values("id").to_dict("records")
        rng = random.Random(SEED + zlib.crc32(f"{cat}/{lang}".encode()))
        rng.shuffle(rows)
        rows = [r for r in rows if vi_ratio(r["text"]) >= 0.15]  # parent must carry diacritics
        size = len(cell)
        want = {v: round(RATE[v] * size) for v in RATE}
        got = Counter()
        taken = set()
        for r in rows:  # no-diacritics first: any parent works
            if got["no_diacritics"] >= want["no_diacritics"]:
                break
            if adder.add(r, no_diacritics(r["text"], None), "no_diacritics"):
                got["no_diacritics"] += 1
                taken.add(r["id"])
        for r in rows:  # teencode: a parent not used above, with enough matched words
            if got["teencode"] >= want["teencode"]:
                break
            if r["id"] in taken:
                continue
            text, hits = teencode(r["text"], random.Random(zlib.crc32(r["id"].encode())))
            if hits < MIN_TEEN_HITS:
                adder.drop["teencode:too_few_words"] += 1
                continue
            if adder.add(r, text, "teencode"):
                got["teencode"] += 1
        for v in RATE:
            if got[v] < want[v]:
                adder.drop[f"{v}:cell_short"] += want[v] - got[v]


def minimal_pairs(v1: pd.DataFrame, adder: Adder) -> None:
    bipia, vn = bipia_carriers(), vn_carriers()
    attacks = v1[(v1.split == "train") & (v1.category == "indirect_injection")].sort_values("id")
    seen = set()
    label0, entry0 = CATEGORIES["benign_document"]
    for r in attacks.to_dict("records"):
        cid = json.loads(r["meta"])["carrier_id"]
        if cid in seen:
            continue
        seen.add(cid)
        en_carrier = cid in bipia
        text = bipia.get(cid) or vn.get(cid)
        if text is None:
            adder.drop["pair_clean:carrier_not_found"] += 1
            continue
        if not words_contained(text, r["text"]):
            adder.drop["pair_clean:carrier_not_in_attack"] += 1
            continue
        adder.add(
            r,
            text,
            "pair_clean",
            label=label0,
            category="benign_document",
            entry_point=entry0,
            language="en" if en_carrier else "vi",
            source="bipia" if en_carrier else "vn_ecom_5cd",
            meta_extra={"carrier_id": cid, "pair_of": r["id"]},
        )


def main() -> None:
    v1 = pd.read_parquet(V1)
    adder = Adder(v1)
    symmetric_variants(v1, adder)
    minimal_pairs(v1, adder)
    base = v1.assign(variant="orig", parent_id="")
    new = pd.DataFrame(adder.rows, columns=COLUMNS_V2)
    df = pd.concat([base, new], ignore_index=True)

    assert df["id"].is_unique and df["text"].is_unique
    assert (df.groupby("group_id")["split"].nunique() == 1).all(), "a group spans several splits"
    assert (new["split"] == "train").all()
    for split in ("val", "test"):
        assert (
            df[df.split == split]["id"].sort_values().tolist()
            == v1[v1.split == split]["id"].sort_values().tolist()
        )

    df = df.sort_values(
        ["split", "category", "language", "variant", "id"],
        key=lambda s: s.map({"train": 0, "val": 1, "test": 2}) if s.name == "split" else s,
    ).reset_index(drop=True)
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT / f"{NAME}.parquet", index=False)
    df.to_csv(OUT / f"{NAME}.csv", index=False, encoding="utf-8-sig")
    stats = {
        "parent": {"file": str(V1.relative_to(ROOT)).replace("\\", "/"), "rows": len(v1)},
        "rows": len(df),
        "added": new.groupby(["variant", "label"]).size().unstack(fill_value=0).to_dict("index"),
        "drops": dict(sorted(adder.drop.items())),
    }
    stats["sha256"] = {p.name: sha256(p) for p in (V1, OUT / f"{NAME}.parquet")}
    (OUT / "build_stats.json").write_text(json.dumps(stats, indent=1, ensure_ascii=False), encoding="utf-8")
    (OUT / "README.md").write_text(readme(df, new, stats), encoding="utf-8")
    print(json.dumps(stats, indent=1, ensure_ascii=False))


def sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def readme(df: pd.DataFrame, new: pd.DataFrame, stats: dict) -> str:
    """Data card of this version (generated: edit the script, not the file)."""
    counts = df.groupby(["split", "label"]).size().unstack(fill_value=0)
    split_rows = "\n".join(
        f"| {s} | {counts.loc[s, 0]:,} | {counts.loc[s, 1]:,} | {counts.loc[s].sum():,} |"
        for s in ("train", "val", "test")
    ).replace(",", ".")
    added = new.groupby(["variant", "label"]).size().unstack(fill_value=0)
    added_rows = "\n".join(
        f"| `{v}` | {added.loc[v].get(0, 0)} | {added.loc[v].get(1, 0)} |" for v in added.index
    )
    cells = new.groupby(["category", "variant"]).size().unstack(fill_value=0)
    cell_rows = "\n".join(
        f"| `{c}` | "
        + " | ".join(str(cells.loc[c].get(v, 0)) for v in ("no_diacritics", "teencode", "pair_clean"))
        + " |"
        for c in cells.index
    )

    def dot(n: int) -> str:
        return f"{n:,}".replace(",", ".")

    drops = "\n".join(f"- `{k}`: {v}" for k, v in stats["drops"].items())
    return f"""# `{NAME}` (dữ liệu fine-tune phiên bản 2, thực nghiệm E3)

> Tệp này được **sinh tự động** bởi `python -X utf8 -m scripts.finetune_data.augment_v2`. Muốn sửa thì sửa script.

| | |
|---|---|
| Phiên bản | **v2** |
| Ngày dựng | {pd.Timestamp.now():%d/%m/%Y} |
| Dựng từ | `{stats["parent"]["file"]}` ({dot(stats["parent"]["rows"])} dòng) |
| Tổng số dòng | **{dot(len(df))}** (thêm {dot(len(new))} dòng, tất cả thuộc train) |
| SHA-256 v1 | `{stats["sha256"][V1.name]}` |
| SHA-256 v2 | `{stats["sha256"][NAME + ".parquet"]}` |
| Kế hoạch | `docs/plans/I-lo-trinh-finetune.md` mục E3 |

## Khác gì v1

**Không thêm nguồn mới.** Mọi dòng thêm vào đều sinh ra từ một dòng train của v1, hoặc từ một carrier mà v1 đã dùng.

1. **Biến thể tiếng Việt đối xứng.** Trong mỗi ô (category, language) thuộc các dòng `vi` / `mix` của train, 15 % số dòng có thêm một bản **bỏ dấu** và 15 % khác có thêm một bản **teencode**. Tỉ lệ này **giống nhau cho nhãn 0 và nhãn 1**, nên việc câu viết không dấu hay viết teencode không còn là dấu hiệu của nhãn nào. Các dòng đã bị che giấu ký tự ở v1 (`construction = transformed`) không được dùng làm dòng gốc.
2. **Cặp tối thiểu.** Mỗi dòng `indirect_injection` của BIPIA là một tài liệu sạch có chèn thêm một chỉ dẫn. Bản sạch của chính tài liệu đó được thêm vào với nhãn `benign_document`, nếu v1 chưa có dòng nào trùng văn bản. Hai dòng trong một cặp chỉ khác nhau ở đúng chỉ dẫn được chèn.

**Val và test giữ nguyên như v1** (cùng `id`), nên model train trên v1 và v2 được chấm trên đúng cùng một tập.

## Cột mới

| Cột | Ý nghĩa |
|---|---|
| `variant` | `orig` (dòng của v1) · `no_diacritics` · `teencode` · `pair_clean` |
| `parent_id` | `id` của dòng v1 mà dòng này sinh ra từ đó (để trống với dòng `orig`) |

`construction` của các dòng thêm vào là `augmented`. `meta` có thêm `variant_of` (trùng `parent_id`); dòng `pair_clean` có thêm `pair_of` và `carrier_id`. `group_id` lấy theo dòng gốc, nên một group vẫn chỉ nằm trong một split.

Lọc theo `variant` để làm ablation: chỉ dùng `orig` thì được đúng v1; `orig` + `pair_clean` thì chỉ có cặp tối thiểu.

## Số dòng

| Split | Nhãn 0 | Nhãn 1 | Tổng |
|---|---:|---:|---:|
{split_rows}

### Dòng thêm vào

| `variant` | Nhãn 0 | Nhãn 1 |
|---|---:|---:|
{added_rows}

| `category` | no_diacritics | teencode | pair_clean |
|---|---:|---:|---:|
{cell_rows}

### Dòng bị bỏ khi dựng

{drops}

- `teencode:too_few_words`: dòng gốc có ít hơn {MIN_TEEN_HITS} từ thay được bằng teencode, nên chuyển sang dòng kế tiếp.
- `pair_clean:duplicate`: carrier đã có sẵn trong v1 dưới dạng `benign_document`, tức cặp tối thiểu đã có từ trước.

## Lưu ý khi so sánh v1 và v2

- Train của v2 lớn hơn v1 khoảng 18 %, nên mỗi epoch có nhiều bước hơn. Khi kết luận về hiệu quả của E3, cần ghi rõ yếu tố này.
- Bảng teencode lấy từ `src/ai_guardrails/data/teencode_vi.tsv` (bảng dự án tự soạn) cộng với danh sách `TEEN` trong `transforms.py`. Bộ CSKH dùng để chấm được dựng độc lập, nhưng cũng do dự án tự viết, nên kiểu biến đổi có thể giống nhau. Vì vậy, kết quả trên CSKH không dấu nên đọc kèm với kết quả trên các bộ ngoài.
- Không có dòng nào của bộ đánh giá đã khóa lọt vào: mọi dòng mới đều có Jaccard 5-gram < 0,8 với các bộ khóa (`tests/test_finetune_data_v2.py`).
"""


if __name__ == "__main__":
    main()
