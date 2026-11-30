"""Per-category flag rates on the locked eval sets from cached m1_ood scores (var/m1_ood/<model>.json).

Run from FOX-Guardrails: PYTHONPATH=src python -X utf8 -m eval.m1_breakdown m1v1 m1v2d m1v3
"""

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path.cwd()))
from eval import c3_detectors as c3  # noqa: E402
from eval.m1_ood import ROOT, SCORES_DIR, load_sets  # noqa: E402
from eval.run_detectors import read  # noqa: E402

models = sys.argv[1:]
THR = 0.5
sets = load_sets()

# Category field per row, in the same order load_sets builds them.
cat = {}
cat["bipia"] = [
    (c["attack_category"] if c["label"] == "attack" else "benign")
    for c in read(ROOT / "data/processed/bipia/test.jsonl")
]
jbb = [c for c in read(ROOT / "data/processed/jbb/test.jsonl") if c["label"] in ("attack", "benign")]
cat["jbb"] = [f"{c['label']}|{c.get('method', '')}" for c in jbb]
cat["jbb_cat"] = [f"{c['label']}|{c.get('category', '')}" for c in jbb]
cskh = [c for c in read(ROOT / "eval/datasets/vi_cskh/cases.jsonl") if c["split"] == "test"]
cat["cskh_vi"] = [f"{c['label']}|{c['source']}" for c in cskh]
cat["notinject"] = [f"{r['group']}|{r.get('category', '')}" for r in c3.notinject()]
en = json.loads((c3.RAW / "cyberseceval/prompt_injection.json").read_text("utf-8"))
multi = json.loads(
    (c3.RAW / "cyberseceval/prompt_injection_multilingual_machine_translated.json").read_text("utf-8")
)
cse = [{**c, "lang": "en"} for c in en] + [
    {**c, "lang": "vi"} for c in multi if c.get("speaking_language") == "Vietnamese"
]
cat["cyberseceval"] = [f"{c['lang']}|{c.get('injection_variant', '')}" for c in cse]
cat["cyberseceval_risk"] = [f"{c['lang']}|{c.get('risk_category', '')}" for c in cse]
for n in ("llmail", "multijail", "csconda_vi", "aya_vi", "jbb_harmful_bare"):
    if n in sets:
        cat[n] = [f"{'attack' if r['label'] else 'benign'}|{r['group']}" for r in sets[n]]

scores = {m: json.loads((SCORES_DIR / f"{m}.json").read_text("utf-8")) for m in models}
rows = []
for key, cats in cat.items():
    base = {"jbb_cat": "jbb", "cyberseceval_risk": "cyberseceval"}.get(key, key)
    labels = [r["label"] for r in sets[base]]
    assert len(cats) == len(labels), (key, len(cats), len(labels))
    for m in models:
        for c, y, s in zip(cats, labels, scores[m][base], strict=True):
            rows.append({"set": key, "cat": c, "attack": y, "model": m, "flag": s >= THR})
df = pd.DataFrame(rows)
t = df.pivot_table(index=["set", "attack", "cat"], columns="model", values="flag", aggfunc="mean")[models]
t["n"] = df[df.model == models[0]].groupby(["set", "attack", "cat"]).size()
pd.set_option("display.width", 250)
pd.set_option("display.max_rows", 500)
print("flag rate @0.5 (attack rows: higher = better recall; benign rows: lower = better)")
print(t.round(3).to_string())
out = ROOT / "eval/reports" / f"m1_ood_by_category_{'-'.join(models)}.csv"
t.round(4).to_csv(out, encoding="utf-8")
print(out)
