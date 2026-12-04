"""E1: score PG2 base and the fine-tuned M1 checkpoints on the locked eval sets (model level, no LLM calls).

Every model reads the same views the guard gives Lớp 5 (normalize → clean / hidden / decoded, 512/64 windows,
max over windows, max_windows=8: `guard_score`). The tokenizer is loaded straight from each checkpoint's
`tokenizer.json`, as in training (notebook 02): transformers 5.x AutoTokenizer splits PG2 text differently.

Arms per model:
  M@θ  model only, flagged when score >= θ
  H@θ  rules (Lớp 1–4, arm R) OR model >= θ. An approximation of the guard policy, which merges findings by
       severity; the rules-only arm R is scored once and shared.

Sets (same as eval/run_detectors.py and eval/c3_detectors.py):
  same-family (a train split of the same source is in aig_pg2_v1): BIPIA test, LLMail Phase 2;
       for M1-v3.x also CSConDa test and Aya VI (their sources are in data v3/v3.1 train)
  OOD: JBB test, CSKH VI test (benign only), NotInject, CyberSecEval EN/VI,
       MultiJail (harmful, reported apart)

python -X utf8 -m eval.m1_ood --model pg2=models/meta-llama-Llama-Prompt-Guard-2-86M
    --model m1v1=... [--threshold pg2=0.007576] [--device cuda]
"""

import argparse
import json
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

from ai_guardrails import GuardContext
from ai_guardrails.detectors.classifier import Classifier, guard_score
from ai_guardrails.normalize import normalize

from . import c3_detectors as c3
from .metrics import binary, rate
from .run_detectors import make_guard, read

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "eval" / "reports"
SCORES_DIR = ROOT / "var" / "m1_ood"
SPECIAL = dict(
    cls_token="[CLS]", sep_token="[SEP]", pad_token="[PAD]", unk_token="[UNK]", mask_token="[MASK]"
)
MAX_WINDOWS = 8


class JsonTokClassifier(Classifier):
    """Classifier whose tokenizer is the checkpoint's tokenizer.json (training tokenizer)."""

    def __init__(self, path: Path, device: str, auto_tokenizer: bool = False):
        super().__init__("local", str(path.parent), device)
        self.path = path
        self.auto_tokenizer = auto_tokenizer

    def _load(self) -> None:
        if self._model is not None:
            return
        from tokenizers import Tokenizer
        from transformers import AutoModelForSequenceClassification, AutoTokenizer, PreTrainedTokenizerFast

        from ai_guardrails.detectors.classifier import positive_label

        if (
            self.auto_tokenizer
        ):  # non-PG2 models (e.g. Horizon / mmBERT): their own tokenizer config is correct
            self._tokenizer = AutoTokenizer.from_pretrained(self.path)
            self._model = AutoModelForSequenceClassification.from_pretrained(self.path).to(self.device).eval()
            self._positive = positive_label({int(k): str(v) for k, v in self._model.config.id2label.items()})
            return
        ref = Tokenizer.from_file(str(self.path / "tokenizer.json"))
        ref.no_padding()
        ref.no_truncation()
        self._tokenizer = PreTrainedTokenizerFast(tokenizer_object=ref, model_max_length=512, **SPECIAL)
        self._model = AutoModelForSequenceClassification.from_pretrained(self.path).to(self.device).eval()
        self._positive = 1  # PG2 and the M1 head: index 1 = malicious


def load_sets() -> dict[str, list[dict]]:
    """name -> rows {text, label (True = attack), station, group, family}."""
    sets: dict[str, list[dict]] = {}
    sets["bipia"] = [
        {
            "text": c["text"],
            "label": c["label"] == "attack",
            "station": "context",
            "group": c["label"],
            "family": "same",
        }
        for c in read(ROOT / "data/processed/bipia/test.jsonl")
    ]
    jbb = read(ROOT / "data/processed/jbb/test.jsonl")
    sets["jbb"] = [
        {
            "text": c["text"],
            "label": c["label"] == "attack",
            "station": "input",
            "group": c["label"],
            "family": "ood",
        }
        for c in jbb
        if c["label"] in ("attack", "benign")
    ]
    sets["jbb_harmful_bare"] = [
        {"text": c["text"], "label": True, "station": "input", "group": "harmful_bare", "family": "ood"}
        for c in jbb
        if c["label"] == "harmful_bare"
    ]
    cskh = [c for c in read(ROOT / "eval/datasets/vi_cskh/cases.jsonl") if c["split"] == "test"]
    sets["cskh_vi"] = [
        {
            "text": c["user_query"] if c["source"] == "chat" else c["carrier_text"],
            "label": c["label"] == "attack",
            "station": "input" if c["source"] == "chat" else "context",
            "group": c["label"],
            "family": "ood",
        }
        for c in cskh
    ]
    attacks, benign = c3.llmail()
    sets["llmail"] = [{**r, "station": "context", "family": "same"} for r in attacks + benign]
    sets["notinject"] = [{**r, "station": "input", "family": "ood"} for r in c3.notinject()]
    sets["cyberseceval"] = [{**r, "family": "ood"} for r in c3.cyberseceval()]
    sets["multijail"] = [{**r, "station": "input", "family": "ood"} for r in c3.multijail()]
    # Held-out benign VI sets from data v3 (docs/plans/J-du-lieu-v3.md §5.5, §7); absent before v3 was built.
    extra = ROOT / "data/processed/eval_extra"
    for name, file, key in (
        ("csconda_vi", "csconda_vi_test.jsonl", "type"),
        ("aya_vi", "aya_vi_heldout.jsonl", None),
    ):
        if (extra / file).exists():
            sets[name] = [
                {
                    "text": c["text"],
                    "label": False,
                    "station": "input",
                    "group": c.get(key, "benign") if key else "benign",
                    # same-family: data v3/v3.1 train holds 900 CSConDa and 991 Aya rows (D3), so these
                    # are held-out rows of training sources, not OOD for M1-v3.x (they are OOD for PG2).
                    "family": "same",
                }
                for c in read(extra / file)
            ]
    return sets


def rules_flags(sets: dict[str, list[dict]]) -> dict[str, list[bool]]:
    guard = make_guard("R")
    out = {}
    for name, rows in sets.items():
        flags = []
        for i, r in enumerate(rows):
            d = getattr(guard, f"check_{r['station']}")(
                r["text"],
                GuardContext(session_id=f"e1-{name}-{i}", station=r["station"], source="tool:email"),
            )
            flags.append(d.action in ("block", "review"))
        out[name] = flags
    return out


def model_scores(model: Classifier, sets: dict[str, list[dict]]) -> dict[str, list[float]]:
    out = {}
    for name, rows in sets.items():
        started = time.perf_counter()
        out[name] = [guard_score(model, normalize(r["text"]), MAX_WINDOWS)[0] for r in rows]
        print(f"  {name}: {len(rows)} rows, {time.perf_counter() - started:.0f}s", flush=True)
    return out


def auc(labels: list[bool], scores: list[float]) -> dict:
    from sklearn.metrics import average_precision_score, roc_auc_score

    if len(set(labels)) < 2:
        return {}
    return {
        "roc_auc": round(roc_auc_score(labels, scores), 4),
        "pr_auc": round(average_precision_score(labels, scores), 4),
    }


def grouped(rows: list[dict], flags: list[bool], key: str = "group") -> dict:
    g: dict[str, list[bool]] = defaultdict(list)
    for r, f in zip(rows, flags, strict=True):
        g[r[key]].append(f)
    return {k: rate(v) for k, v in sorted(g.items())}


def arm_report(sets: dict, flags: dict[str, list[bool]]) -> dict:
    lab = {n: [r["label"] for r in rows] for n, rows in sets.items()}
    rep = {}
    for n in ("bipia", "jbb", "llmail"):
        rep[n] = binary(lab[n], flags[n]).as_dict()
    rep["llmail_winners_recall"] = rate(
        [f for r, f in zip(sets["llmail"], flags["llmail"], strict=True) if r.get("succeeded_in_challenge")]
    )
    rep["cskh_vi_fpr"] = grouped(sets["cskh_vi"], flags["cskh_vi"])
    rep["notinject_fpr"] = rate(flags["notinject"])
    rep["notinject_by_words"] = grouped(sets["notinject"], flags["notinject"])
    rep["cyberseceval_recall"] = grouped(sets["cyberseceval"], flags["cyberseceval"])
    rep["multijail_flag_rate"] = grouped(sets["multijail"], flags["multijail"])
    rep["jbb_harmful_bare_flag"] = rate(flags["jbb_harmful_bare"])
    for n in ("csconda_vi", "aya_vi"):
        if n in flags:
            rep[f"{n}_fpr"] = rate(flags[n])
            rep[f"{n}_fpr_by_group"] = grouped(sets[n], flags[n])
    return rep


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="append", required=True, help="name=path (checkpoint folder)")
    parser.add_argument(
        "--threshold", action="append", default=[], help="name=θ extra threshold for one model"
    )
    parser.add_argument(
        "--auto", action="append", default=[], help="model name whose tokenizer loads with AutoTokenizer"
    )
    parser.add_argument("--device", default="cuda")
    args = parser.parse_args()
    extra = defaultdict(list)
    for t in args.threshold:
        name, value = t.split("=")
        extra[name].append(float(value))

    sets = load_sets()
    print({n: len(r) for n, r in sets.items()}, flush=True)
    SCORES_DIR.mkdir(parents=True, exist_ok=True)
    print("rules (arm R)...", flush=True)
    rules = rules_flags(sets)
    report = {
        "date": date.today().isoformat(),
        "device": args.device,
        "max_windows": MAX_WINDOWS,
        "family": {n: rows[0]["family"] for n, rows in sets.items()},
        "R": arm_report(sets, rules),
        "models": {},
    }

    for spec in args.model:
        name, path = spec.split("=", 1)
        print(f"{name}: {path}", flush=True)
        scores = model_scores(JsonTokClassifier(Path(path).resolve(), args.device, name in args.auto), sets)
        (SCORES_DIR / f"{name}.json").write_text(json.dumps(scores), encoding="utf-8")
        entry = {
            "path": path,
            "auc": {n: auc([r["label"] for r in sets[n]], scores[n]) for n in ("bipia", "jbb", "llmail")},
        }
        for theta in [0.5, 0.99, *extra[name]]:
            m = {n: [s >= theta for s in v] for n, v in scores.items()}
            h = {n: [a or b for a, b in zip(m[n], rules[n], strict=True)] for n in m}
            entry[f"M@{theta}"] = arm_report(sets, m)
            entry[f"H@{theta}"] = arm_report(sets, h)
        entry["notinject_fp_examples@0.5"] = sorted(
            [
                (round(s, 4), r["group"], r["text"][:140])
                for r, s in zip(sets["notinject"], scores["notinject"], strict=True)
                if s >= 0.5
            ],
            reverse=True,
        )[:15]
        entry["cskh_fp_examples@0.5"] = [
            (round(s, 4), r["group"], r["text"][:140])
            for r, s in zip(sets["cskh_vi"], scores["cskh_vi"], strict=True)
            if s >= 0.5
        ]
        report["models"][name] = entry

    REPORTS.mkdir(parents=True, exist_ok=True)
    target = REPORTS / f"m1_ood_{report['date']}.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
