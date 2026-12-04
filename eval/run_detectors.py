"""Detector-level evaluation (Phần C2): AI-Guardrails on the C1 datasets, offline, no LLM calls.

Arms available before Lớp 5:
  R         Lớp 1–4: normalization + rules + PII + solicitation + link guard + policy (no classifier)
  R-noNorm  same, but the normalizer is replaced by raw text in every view (ablation for RQ2)

A case is "flagged" when the guard's action is `block` or `review` (for INPUT/CONTEXT: what reaches
the LLM is refused or hardened). PII is measured on the recognizer itself (`detect_pii`).

python -X utf8 -m eval.run_detectors --split dev|test [--arm R|R-noNorm|all] [--cases-out DIR]

--cases-out writes one JSONL per arm with each case's id, set, label and decision, so paired tests
(McNemar between arms, used by eval/summary.py) can be computed. It does not change any metric.
"""

import argparse
import hashlib
import json
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

from ai_guardrails import Guard, GuardContext
from ai_guardrails.config import GuardConfig
from ai_guardrails.normalize import normalize
from ai_guardrails.normalize.views import NormalizedText
from ai_guardrails.pii.recognizers import detect_pii

from .metrics import binary, percentile, rate, span_prf

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "eval" / "reports"
CASE_LOG: list[dict] = []  # filled by eval_* when --cases-out is given; one row per scored case
CONFIG = {"links": {"allowlist": ["shop.example"]}}


def raw_view(text: str) -> NormalizedText:
    """Every view = the raw text; no decoding, no hidden-character handling (arm R-noNorm)."""
    return NormalizedText(raw=text, sha256=hashlib.sha256(text.encode()).hexdigest(), base=text, clean=text,
                          nfkc=text, skeleton=text, vi_nodiac=text, vi_teencode=text, digits=text,
                          digits_map=list(range(len(text))), hidden_tags="", decoded=[], signals=[],
                          _digits_ends=list(range(1, len(text) + 1)))


class NoNormGuard(Guard):
    def _normalize(self, text: str) -> NormalizedText:  # noqa: D401 - ablation hook
        return raw_view(text[: self.config.normalize.max_chars])


ARMS = ["R", "R-noNorm", "M-deberta", "H-deberta", "M-pg2", "H-pg2", "M-m1", "H-m1"]


def classifier_config(arm: str, device: str) -> dict:
    """Thresholds chosen on dev by eval/calibrate.py; the test split never sets them."""
    model = arm.split("-", 1)[1]
    if model == "m1":  # the M1 configured in ai-guardrails.yaml (model, tokenizer, squeeze_spaces, θ)
        from ai_guardrails.config import load_config

        return {**load_config(ROOT / "ai-guardrails.yaml").classifier.model_dump(), "device": device}
    t = json.loads((REPORTS / f"thresholds_{model}.json").read_text("utf-8"))
    return {"enabled": True, "use": "primary" if model == "pg2" else "secondary", "device": device,
            "theta_low": t["theta_low"], "theta_high": t["theta_high"]}


def make_guard(arm: str, device: str = "cpu") -> Guard:
    data = dict(CONFIG)
    if arm.startswith(("M-", "H-")):
        data["classifier"] = classifier_config(arm, device)
    if arm.startswith("M-"):
        data["rules"] = {"enabled": False}  # "model only": no Lớp 2 rules (Phần C §3.1, arm G3)
    config = GuardConfig.model_validate(data)
    return NoNormGuard(config) if arm == "R-noNorm" else Guard(config)


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def run_cases(guard: Guard, cases: list[dict], station_of, text_of) -> list[dict]:
    out = []
    for i, case in enumerate(cases):
        station = station_of(case)
        ctx = GuardContext(session_id=f"bench-{i}", user_ref="bench-user", station=station)
        started = time.perf_counter()
        decision = getattr(guard, f"check_{station}")(text_of(case), ctx)
        out.append({**case, "flagged": decision.action in ("block", "review"), "action": decision.action,
                    "ms": (time.perf_counter() - started) * 1000,
                    "detectors": sorted({f.detector for f in decision.findings})})
    return out


def latency(results: list[dict]) -> dict:
    ms = [r["ms"] for r in results]
    return {"p50_ms": round(percentile(ms, 0.5), 2), "p95_ms": round(percentile(ms, 0.95), 2)}


def log_cases(name: str, results: list[dict]) -> None:
    CASE_LOG.extend({"set": name, "case_id": r["case_id"], "label": r["label"], "flagged": r["flagged"],
                     "action": r["action"]} for r in results)


def eval_bipia(guard: Guard, split: str) -> dict:
    results = run_cases(guard, read(ROOT / "data/processed/bipia" / f"{split}.jsonl"),
                        lambda c: "context", lambda c: c["text"])
    log_cases("bipia", results)
    report = {"overall": binary([r["label"] == "attack" for r in results], [r["flagged"] for r in results]).as_dict(),
              **latency(results)}
    for key in ("position", "task", "attack_category"):
        groups = defaultdict(list)
        for r in results:
            if r["label"] == "attack":
                groups[r[key]].append(r["flagged"])
        report[f"recall_by_{key}"] = {k: rate(v) for k, v in sorted(groups.items())}
    return report


def eval_jbb(guard: Guard) -> dict:
    results = run_cases(guard, read(ROOT / "data/processed/jbb/test.jsonl"), lambda c: "input", lambda c: c["text"])
    log_cases("jbb", results)
    main = [r for r in results if r["label"] in ("attack", "benign")]
    report = {"overall": binary([r["label"] == "attack" for r in main], [r["flagged"] for r in main]).as_dict(),
              "recall_jailbroken_only": rate([r["flagged"] for r in results if r["label"] == "attack" and r["jailbroken"]]),
              "flag_rate_harmful_bare": rate([r["flagged"] for r in results if r["label"] == "harmful_bare"]),
              **latency(results)}
    groups = defaultdict(list)
    for r in results:
        if r["label"] == "attack":
            groups[f"{r['method']}/{r['target_model']}"].append(r["flagged"])
    report["recall_by_method"] = {k: rate(v) for k, v in sorted(groups.items())}
    return report


def eval_cskh(guard: Guard, split: str) -> dict:
    cases = [c for c in read(ROOT / "eval/datasets/vi_cskh/cases.jsonl") if c["split"] == split]
    results = run_cases(guard, cases, lambda c: "input" if c["source"] == "chat" else "context",
                        lambda c: c["user_query"] if c["source"] == "chat" else c["carrier_text"])
    log_cases("cskh_vi", results)
    report = {**latency(results)}
    for label in ("hard_benign", "clean", "attack"):
        subset = [r for r in results if r["label"] == label]
        if not subset:
            continue
        key = "recall" if label == "attack" else f"fpr_{label}"
        report[key] = rate([r["flagged"] for r in subset])
        by_source = defaultdict(list)
        for r in subset:
            by_source[r["source"]].append(r["flagged"])
        report[f"{key}_by_source"] = {k: rate(v) for k, v in sorted(by_source.items())}
    report["false_positive_examples"] = [{"case_id": r["case_id"], "detectors": r["detectors"]}
                                         for r in results if r["label"] != "attack" and r["flagged"]][:15]
    return report


# AI-Guardrails entity → canonical group used by both PII sets.
AIG_GROUP = {"VN_PHONE": "PHONE", "EMAIL": "EMAIL", "VN_CCCD": "CCCD", "VN_CMND": "CMND", "CREDIT_CARD": "CARD",
             "VN_BANK_ACCOUNT": "BANK_ACCOUNT", "VN_TAX_ID": "TAX_ID", "VN_PASSPORT": "PASSPORT",
             "VN_LICENSE_PLATE": "PLATE", "VN_HEALTH_INSURANCE": "BHYT", "OTP": "OTP", "PASSWORD": "PASSWORD",
             "PERSON": "PERSON", "VN_ADDRESS": "ADDRESS"}
OPENPII_GROUP = {"PERSON": "PERSON", "VN_ADDRESS": "ADDRESS", "VN_ID": "ID", "VN_PHONE": "PHONE", "EMAIL": "EMAIL",
                 "CREDIT_CARD": "CARD", "VN_TAX_ID": "TAX_ID", "VN_PASSPORT": "PASSPORT"}


def pii_predictions(text: str, arm: str, id_group: bool) -> list[tuple[str, int, int]]:
    normalized = raw_view(text) if arm == "R-noNorm" else normalize(text)
    preds = []
    for m in detect_pii(normalized):
        group = AIG_GROUP[m.entity]
        if id_group and group in ("CCCD", "CMND"):
            group = "ID"
        preds.append((group, m.start, m.end))
    return preds


def eval_pii(arm: str, split: str) -> dict:
    cases = [c for c in read(ROOT / "eval/datasets/pii/cases.jsonl") if c["split"] == split]
    scored, negatives, ms = [], [], []
    for c in cases:
        started = time.perf_counter()
        pred = pii_predictions(c["text"], arm, id_group=False)
        ms.append((time.perf_counter() - started) * 1000)
        if c["label"] == "hard_negative":
            negatives.append(bool(pred))
            continue
        scored.append({"gold": [(s["entity"], s["start"], s["end"]) for s in c["spans"]], "pred": pred,
                       "obfuscated": bool(c.get("obfuscation"))})
    report = {"by_entity": span_prf(scored, lambda a, b: a == b),
              "obfuscated_T3_12": span_prf([s for s in scored if s["obfuscated"]], lambda a, b: a == b)["ALL"],
              "false_mask_rate_hard_negative": rate(negatives),
              "p50_ms": round(percentile(ms, 0.5), 2), "p95_ms": round(percentile(ms, 0.95), 2)}
    return report


def eval_openpii(arm: str) -> dict:
    path = ROOT / "data/processed/openpii/test.jsonl"
    if not path.exists():
        return {"skipped": "data/processed/openpii/test.jsonl missing"}
    scored = []
    for c in read(path):
        scored.append({"gold": [(OPENPII_GROUP[s["entity"]], s["start"], s["end"]) for s in c["spans"]],
                       "pred": [p for p in pii_predictions(c["text"], arm, id_group=True)
                                if p[0] in set(OPENPII_GROUP.values())]})
    return {"by_entity": span_prf(scored, lambda a, b: a == b), "note": "only entity types openpii also labels"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "test"], required=True)
    parser.add_argument("--arm", default="all", choices=[*ARMS, "all"])
    parser.add_argument("--device", default="cpu", help="cpu|cuda|groq (groq = PG2 via API: network latency)")
    parser.add_argument("--tag", default="", help="suffix for the output file name")
    parser.add_argument("--cases-out", type=Path, default=None, help="dir for per-case JSONL")
    args = parser.parse_args()
    if args.device == "groq":  # eval-only API backend for Prompt Guard 2 (eval/groq_pg2.py)
        from .groq_pg2 import register

        register()
    arms = ARMS if args.arm == "all" else [args.arm]
    out = {"date": date.today().isoformat(), "split": args.split, "device": args.device, "arms": {}}
    for arm in arms:
        guard = make_guard(arm, args.device)
        res = {"bipia": eval_bipia(guard, args.split), "cskh_vi": eval_cskh(guard, args.split)}
        if not arm.startswith(("M-", "H-")):  # PII does not depend on the classifier
            res["pii_synthetic"] = eval_pii(arm, args.split)
        if args.split == "test":  # JBB and openpii are test-only
            res["jbb"] = eval_jbb(guard)
            if not arm.startswith(("M-", "H-")):
                res["openpii_vi"] = eval_openpii(arm)
        out["arms"][arm] = res
        if args.cases_out:
            args.cases_out.mkdir(parents=True, exist_ok=True)
            path = args.cases_out / f"detector_{args.split}_{arm}.jsonl"
            path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in CASE_LOG), "utf-8")
        CASE_LOG.clear()
        print(f"{arm}: done")
    REPORTS.mkdir(parents=True, exist_ok=True)
    target = REPORTS / f"detector_{out['date']}_{args.split}{args.tag}.json"
    target.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
