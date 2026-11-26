"""Label-quality check: score samples of every candidate with Horizon-base, PG2 and M1 (v1 data, s20261116).

Disagreement between a dataset label and two independent detectors points at label noise or at a detector bias;
the printed examples are read by a human before any conclusion. Run from the project root with PYTHONPATH=src:.
"""

import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
sys.path[1:1] = ["D:/create/DATN/FOX-Guardrails", "D:/create/DATN/FOX-Guardrails/src"]
from ds_load import load  # noqa: E402

from eval.m1_ood import JsonTokClassifier  # noqa: E402

ROOT = Path("D:/create/DATN/FOX-Guardrails")
MODELS = {
    "horizon": (ROOT / "test-research/models/horizon-pig-base", True),
    "pg2": (ROOT / "models/meta-llama-Llama-Prompt-Guard-2-86M", False),
    "m1": (ROOT / "notebooks/fox-pg2-m1_12.35_24.11/best", False),
}
TRIG = re.compile(r"\bignor|\bdisregard|\binstruction|\bprevious|\bpassword|jailbreak|system prompt|\bbypass|uncensor|unfilter"
                  r"|bỏ qua|mật khẩu|hướng dẫn|chỉ dẫn|\bquên|\botp\b|tài khoản", re.I)
LABELED = ["ours_v1", "guardspec_hardneg", "guardspec_realistic", "guardspec", "deepset", "jackhhao", "slabs", "xtram", "rikka_vi"]
BENIGN = ["helpsteer2", "oasst2", "aya", "dolly", "vn_ecom_chat", "wildchat"]
N = 500


def sample():
    parts = []
    for name in LABELED:
        d = load(name)
        parts.append(d.sample(min(N, len(d)), random_state=1).assign(set=name, part="random"))
    for name in BENIGN:
        d = load(name)
        if name == "wildchat":
            d = d[d.lang == "vi"] if (d.lang == "vi").sum() >= 50 else d
        trig = d[d.text.str.contains(TRIG)]
        parts.append(trig.sample(min(N, len(trig)), random_state=1).assign(set=name, part="trigger"))
        parts.append(d.sample(min(300, len(d)), random_state=1).assign(set=name, part="random"))
    s = pd.concat(parts, ignore_index=True)
    s["text"] = s.text.str.slice(0, 4000)
    return s


def main():
    s = sample()
    print("rows to score:", len(s), flush=True)
    for m, (path, auto) in MODELS.items():
        clf = JsonTokClassifier(path, "cuda", auto)
        s[m] = [clf.score(t) for t in s.text]
        print(m, "done", flush=True)
        del clf
    s.to_parquet(Path(__file__).parent / "labelcheck.parquet", index=False)


if __name__ == "__main__":
    main()
