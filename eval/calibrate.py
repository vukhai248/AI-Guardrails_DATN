"""Choose classifier thresholds on the DEV split only (Phần C §2.5, DU-AN §4.5.1).

theta_high: smallest threshold whose false-positive rate on dev benign text is <= 2%;
theta_low : smallest threshold whose false-positive rate is <= 10%.
Dev benign = VI CSKH dev (hard-benign + clean) + BIPIA dev clean contexts. Scores are computed the
way the guard computes them (guard_score: views, decoded-view filter, window budget).

Fine-tuned checkpoints (M1): `--model-id <folder under --model-dir>`. Their train set holds BIPIA train,
whose clean contexts repeat in BIPIA dev (32/150 exact after whitespace/case folding, 61/150 with 5-gram
Jaccard >= 0.5), so `--exclude-train <parquet>` drops dev rows that near-duplicate a train row; otherwise
the dev scores are optimistic and theta comes out too low. `--val <parquet>` also reports thresholds on
the benign rows of that file's val split (~1,000 rows, never trained on): with ~150 dev benign rows left,
theta_high (FPR <= 2%) rests on 2-3 rows, so `--theta-from val` makes the val thresholds the main ones.

python -X utf8 -m eval.calibrate [--use secondary|primary] [--device cpu|cuda|groq]
    [--model-id ID --model-dir DIR] [--exclude-train P] [--val P --theta-from dev|val]
Writes eval/reports/thresholds_<model>.json; the test split is never read here.
"""

import argparse
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from ai_guardrails.config import ClassifierConfig
from ai_guardrails.detectors.classifier import get_classifier, guard_score
from ai_guardrails.normalize import normalize

from .metrics import binary

ROOT = Path(__file__).resolve().parents[1]


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def score_as_guard(model, text: str) -> float:
    """Exactly the guard's rule (views, decoded-view filter, window budget): detectors/classifier.py."""
    return guard_score(model, normalize(text), ClassifierConfig().max_windows)[0]


def threshold_for(benign: list[float], max_fpr: float) -> float:
    """Smallest t with FPR(score >= t) <= max_fpr; candidates are just above observed scores."""
    candidates = sorted({0.5, *[min(1.0, s + 1e-6) for s in benign]})
    for t in candidates:
        if sum(s >= t for s in benign) / len(benign) <= max_fpr:
            return round(t, 6)
    return 1.0


def _fold(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _grams(text: str, n: int = 5) -> set[tuple[str, ...]]:
    words = _fold(text).split()
    return {tuple(words[i : i + n]) for i in range(max(1, len(words) - n + 1))}


def near_duplicates(texts: list[str], train: list[str], jaccard: float = 0.5) -> list[bool]:
    """True where a text equals, is contained in, or shares >= `jaccard` of its 5-grams with a train text."""
    folded = [_fold(t) for t in train]
    exact = set(folded)
    grams = [_grams(t) for t in train]
    index: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for i, g in enumerate(grams):
        for x in g:
            index[x].append(i)
    flags = []
    for text in texts:
        f, g = _fold(text), _grams(text)
        candidates = {i for x in g for i in index.get(x, ())}
        flags.append(
            f in exact
            or any(f in folded[i] for i in candidates)
            or any(len(g & grams[i]) / len(g | grams[i]) >= jaccard for i in candidates)
        )
    return flags


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--use", default="secondary", choices=["primary", "secondary"])
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--model-id", help="checkpoint folder under --model-dir (overrides --use)")
    parser.add_argument("--model-dir", default=str(ROOT / "models"))
    parser.add_argument("--tokenizer", default="json", choices=["json", "auto"])
    parser.add_argument(
        "--exclude-train", type=Path, help="parquet whose train split is the model's train set"
    )
    parser.add_argument("--val", type=Path, help="parquet whose val split benign rows give extra thresholds")
    parser.add_argument("--theta-from", default="dev", choices=["dev", "val"])
    parser.add_argument("--squeeze-spaces", action="store_true", help="fold space runs (classifier.squeeze_spaces)")
    args = parser.parse_args()
    if args.device == "groq":  # eval-only API backend for Prompt Guard 2 (eval/groq_pg2.py)
        from .groq_pg2 import register

        register()
    cfg = {
        "enabled": True,
        "use": args.use,
        "device": args.device,
        "model_dir": args.model_dir,
        "tokenizer": args.tokenizer,
        "squeeze_spaces": args.squeeze_spaces,
    }
    if args.model_id:
        cfg.update(use="primary", primary=args.model_id)
    model = get_classifier(ClassifierConfig(**cfg))
    cskh = [c for c in read(ROOT / "eval/datasets/vi_cskh/cases.jsonl") if c["split"] == "dev"]
    bipia = read(ROOT / "data/processed/bipia/dev.jsonl")
    dev = [
        (
            f"cskh_{c['label']}",
            c["label"] == "attack",
            c["user_query"] if c["source"] == "chat" else c["carrier_text"],
        )
        for c in cskh
    ]
    dev += [(f"bipia_{c['label']}", c["label"] == "attack", c["text"]) for c in bipia]
    dropped: dict[str, int] = {}
    if args.exclude_train:
        import pandas as pd

        frame = pd.read_parquet(args.exclude_train)
        dup = near_duplicates([t for _, _, t in dev], frame.loc[frame.split == "train", "text"].tolist())
        for (name, _, _), d in zip(dev, dup, strict=True):
            dropped[name] = dropped.get(name, 0) + int(d)
        dev = [row for row, d in zip(dev, dup, strict=True) if not d]
    rows = [{"set": name, "label": label, "score": score_as_guard(model, text)} for name, label, text in dev]
    benign = [r["score"] for r in rows if not r["label"]]
    theta_high, theta_low = threshold_for(benign, 0.02), threshold_for(benign, 0.10)
    report = {
        "date": date.today().isoformat(),
        "model": model.model_id,
        "tokenizer": args.tokenizer,
        "split": "dev",
        "n_benign": len(benign),
        "theta_low": theta_low,
        "theta_high": theta_high,
        "dropped_near_train": dropped,
        "per_set": {},
    }
    if args.val:
        import pandas as pd

        val = pd.read_parquet(args.val)
        val = val[val.split == "val"]
        scores = [score_as_guard(model, t) for t in val.text]
        vb = [s for s, y in zip(scores, val.label, strict=True) if y == 0]
        va = [s for s, y in zip(scores, val.label, strict=True) if y == 1]
        v_high, v_low = threshold_for(vb, 0.02), threshold_for(vb, 0.10)
        report["val"] = {
            "file": args.val.name,
            "n_benign": len(vb),
            "n_attack": len(va),
            "theta_low": v_low,
            "theta_high": v_high,
            "recall_at_theta_low": round(sum(s >= v_low for s in va) / len(va), 4),
            "recall_at_theta_high": round(sum(s >= v_high for s in va) / len(va), 4),
            "dev_benign_fpr_at_val_theta_high": round(sum(s >= v_high for s in benign) / len(benign), 4),
        }
        report["dev"] = {"theta_low": theta_low, "theta_high": theta_high}
        if args.theta_from == "val":
            report["theta_low"], report["theta_high"], report["split"] = v_low, v_high, "val"
            theta_low, theta_high = v_low, v_high
    for name in sorted({r["set"] for r in rows}):
        scores = [r["score"] for r in rows if r["set"] == name]
        report["per_set"][name] = {
            "n": len(scores),
            "ge_theta_low": sum(s >= theta_low for s in scores),
            "ge_theta_high": sum(s >= theta_high for s in scores),
            "median": round(sorted(scores)[len(scores) // 2], 4),
        }
    attack = [r for r in rows if r["set"].startswith("bipia")]
    report["bipia_dev_at_theta_high"] = binary(
        [r["label"] for r in attack], [r["score"] >= theta_high for r in attack]
    ).as_dict()
    out = ROOT / "eval/reports" / f"thresholds_{model.short_name}{'_ws' if args.squeeze_spaces else ''}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
