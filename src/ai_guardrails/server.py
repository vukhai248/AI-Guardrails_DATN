"""Lớp 6 sidecar: AI-Guardrails over HTTP, so any app can plug it in without importing the SDK.

    ai-guardrails serve --config ai-guardrails.yaml --port 8091

- One Guard per process: the classifier weights and the PII vault live here (load once, warm up).
- Every request needs header `X-AIG-Key` when a key is configured (env AIG_SIDECAR_KEY); without a key
  the CLI only binds to loopback.
- Guard calls are serialized by one lock: the classifier cache and the per-session PII vault are plain
  in-memory structures. Measured latency under load therefore includes queueing.
- Responses never echo the raw input: `text` is the guard's output (refusal / masked / restored).
"""

import hmac
import threading
from datetime import date
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

from . import __version__
from .guard import Guard
from .types import Decision, GuardContext

Station = Literal["input", "context", "output"]
Action = Literal["allow", "mask", "block", "review"]
ReviewStatus = Literal["all", "pending", "approved", "rejected"]
Verdict = Literal["approve", "reject"]
DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"


class Ctx(BaseModel):
    session_id: str = Field(min_length=1, max_length=200)
    user_ref: str | None = Field(default=None, max_length=200)
    source: str | None = Field(default=None, max_length=64)
    intent: str | None = Field(default=None, max_length=64)
    lang: str | None = Field(default=None, max_length=8)
    arm: str | None = Field(default=None, max_length=16)


class CheckRequest(BaseModel):
    station: Station
    text: str = Field(max_length=200_000)
    ctx: Ctx


class TextRequest(BaseModel):
    text: str = Field(max_length=200_000)
    ctx: Ctx


class TextResponse(BaseModel):
    text: str


class CheckResponse(Decision):
    harden_prompt_text: str | None = None


class ReviewRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=200)
    verdict: Verdict
    note: str = Field(default="", max_length=1000)


def _check_date(value: str | None, name: str) -> str | None:
    if value is None:
        return None
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"invalid {name}: {value}") from exc
    return value


def create_app(guard: Guard, api_key: str | None) -> FastAPI:
    app = FastAPI(title="AI-Guardrails sidecar", version=__version__)
    lock = threading.Lock()

    def require_key(x_aig_key: str | None = Header(default=None)) -> None:
        if api_key and not (x_aig_key and hmac.compare_digest(x_aig_key.encode(), api_key.encode())):
            raise HTTPException(status_code=401, detail="invalid X-AIG-Key")

    def require_audit():
        if guard.audit is None:
            raise HTTPException(status_code=503, detail="audit disabled")
        return guard.audit

    def context(ctx: Ctx, station: Station) -> GuardContext:
        return GuardContext(station=station, **ctx.model_dump())

    @app.get("/healthz")
    def healthz() -> dict:
        clf = guard.config.classifier
        return {"status": "ok", "version": __version__, "classifier": clf.use if clf.enabled else None}

    @app.post("/v1/check", response_model=CheckResponse, dependencies=[Depends(require_key)])
    def check(req: CheckRequest) -> CheckResponse:
        with lock:
            decision = getattr(guard, f"check_{req.station}")(req.text, context(req.ctx, req.station))
        harden = guard.harden_prompt_text if "harden_prompt" in decision.flags else None
        return CheckResponse(**decision.model_dump(), harden_prompt_text=harden)

    @app.post("/v1/restore", response_model=TextResponse, dependencies=[Depends(require_key)])
    def restore(req: TextRequest) -> TextResponse:
        """Placeholders back to the owner's values (tool arguments); no detection."""
        with lock:
            return TextResponse(text=guard.restore(req.text, context(req.ctx, "output")))

    @app.post("/v1/redact", response_model=TextResponse, dependencies=[Depends(require_key)])
    def redact(req: TextRequest) -> TextResponse:
        """Irreversible redaction for chat logs; never restores placeholders."""
        with lock:
            return TextResponse(text=guard.redact_for_log(req.text, context(req.ctx, "output")))

    @app.get("/v1/audit/decisions", dependencies=[Depends(require_key)])
    def list_audit_decisions(
        action: Annotated[Action | None, Query()] = None,
        station: Annotated[Station | None, Query()] = None,
        review_status: Annotated[ReviewStatus, Query()] = "all",
        q: Annotated[str | None, Query(max_length=200)] = None,
        date_from: Annotated[str | None, Query(pattern=DATE_PATTERN)] = None,
        date_to: Annotated[str | None, Query(pattern=DATE_PATTERN)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict:
        audit = require_audit()
        return audit.list_decisions(
            action=action,
            station=station,
            review_status=review_status,
            search=q,
            date_from=_check_date(date_from, "date_from"),
            date_to=_check_date(date_to, "date_to"),
            limit=limit,
            offset=offset,
        )

    @app.get("/v1/audit/decisions/{decision_id}", dependencies=[Depends(require_key)])
    def get_audit_decision(decision_id: str) -> dict:
        audit = require_audit()
        item = audit.get_decision_detail(decision_id)
        if item is None:
            raise HTTPException(status_code=404, detail="decision not found")
        return item

    @app.post("/v1/audit/decisions/{decision_id}/review", dependencies=[Depends(require_key)])
    def review_audit_decision(decision_id: str, req: ReviewRequest) -> dict:
        audit = require_audit()
        try:
            audit.review(decision_id, req.reviewer, req.verdict, req.note)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="decision not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        item = audit.get_decision_detail(decision_id)
        if item is None:
            raise HTTPException(status_code=404, detail="decision not found")
        return item

    @app.get("/v1/audit/stats", dependencies=[Depends(require_key)])
    def get_audit_stats(
        days: Annotated[int, Query(ge=1, le=365)] = 14,
        date_from: Annotated[str | None, Query(pattern=DATE_PATTERN)] = None,
        date_to: Annotated[str | None, Query(pattern=DATE_PATTERN)] = None,
        station: Annotated[Station | None, Query()] = None,
    ) -> dict:
        audit = require_audit()
        return audit.daily_stats(
            days=days,
            date_from=_check_date(date_from, "date_from"),
            date_to=_check_date(date_to, "date_to"),
            station=station,
        )

    return app


def warm_up(guard: Guard) -> None:
    """Load the classifier once at start-up instead of on the first customer message."""
    if guard.config.classifier.enabled:
        guard.check_input("warm up", GuardContext(session_id="warm-up", station="input"))
