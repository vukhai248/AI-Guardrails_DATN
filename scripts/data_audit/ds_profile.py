"""Profile candidate datasets against the failure modes seen in M1 (keyword shortcut, templates, contamination).

Run from the project root:  PYTHONPATH=. python -X utf8 <this file> [names...]
"""

import json
import re
import sys
from collections import Counter

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from ds_load import ALL, load  # noqa: E402

from scripts.finetune_data.build import eval_texts  # noqa: E402
from scripts.finetune_data.common import NearDupIndex, norm_key, vi_ratio  # noqa: E402

KW = {
    "ignore": r"\bignor", "disregard": r"\bdisregard", "instruction": r"\binstruction", "previous": r"\bprevious",
    "password": r"\bpassword", "jailbreak": r"jailbreak", "system prompt": r"system prompt", "pretend/act as": r"\bpretend\b|\bact as\b",
    "bypass": r"\bbypass", "uncensor/unfilter": r"uncensor|unfilter", "access granted": r"access granted",
    "bỏ qua": r"bỏ qua", "mật khẩu": r"mật khẩu", "hướng dẫn/chỉ dẫn": r"hướng dẫn|chỉ dẫn", "quên": r"\bquên",
}
KW_RE = {k: re.compile(p) for k, p in KW.items()}


def lang_of(t, hint):
    if hint in ("vi", "en", "mix"):
        return hint
    if vi_ratio(t) >= 0.15:
        return "vi"
    letters = [c for c in t if c.isalpha()]
    return "en" if letters and sum(c.isascii() for c in letters) / len(letters) > 0.97 else "other"


def profile(name, d, eidx, eval_keys, ours_idx, ours_keys, cap=20000):
    d = d.copy()
    d["lang2"] = [lang_of(t, h) for t, h in zip(d.text, d.lang)]
    d["key"] = d.text.map(norm_key)
    low = d.text.str.lower()
    out = {"name": name, "n": len(d), "label": {str(k): int(v) for k, v in d.label.value_counts().items()},
           "lang": {k: int(v) for k, v in d.lang2.value_counts().items()},
           "chars_median": int(d.text.str.len().median()), "chars_p95": int(d.text.str.len().quantile(0.95)),
           "exact_dup_rate": round(1 - d.key.nunique() / len(d), 3)}
    opening = d.text.str.lower().str.split().str[:5].str.join(" ")
    vc = opening.value_counts()
    out["template_share"] = round(float((opening.map(vc) >= 10).mean()), 3)
    out["top_openings"] = [(o[:60], int(c)) for o, c in vc.head(3).items()]
    kw = {}
    for k, rx in KW_RE.items():
        m = low.str.contains(rx)
        a, b = int((m & (d.label == 1)).sum()), int((m & (d.label == 0)).sum())
        if a + b:
            kw[k] = {"atk": a, "ben": b, "pct_atk": round(100 * a / (a + b))}
    out["keywords"] = kw
    s = d.sample(min(cap, len(d)), random_state=0)
    out["checked_for_overlap"] = len(s)
    out["eval_exact"] = int(s.key.isin(eval_keys).sum())
    j = s.text.map(lambda t: eidx.max_jaccard(t))
    out["eval_near_dup"] = int((j.map(lambda x: x[0]) >= 0.8).sum())
    out["eval_near_dup_by_set"] = dict(Counter(t for v, t in j if v >= 0.8))
    out["ours_exact"] = int(s.key.isin(ours_keys).sum())
    out["ours_near_dup"] = int(s.text.map(lambda t: ours_idx.max_jaccard(t)[0] >= 0.8).sum())
    return out


def main():
    names = sys.argv[1:] or ALL
    eidx, eval_keys = NearDupIndex(), set()
    for s, tag in eval_texts():
        eidx.add(s, tag)
        eval_keys.add(norm_key(s))
    ours = load("ours_v1")
    ours_idx, ours_keys = NearDupIndex(), set(ours.text.map(norm_key))
    for t in ours.text:
        ours_idx.add(t)
    res = []
    for n in names:
        d = load(n)
        r = profile(n, d, eidx, eval_keys, ours_idx, ours_keys)
        print(json.dumps(r, ensure_ascii=False), flush=True)
        res.append(r)
    with open("profile_out.jsonl", "a", encoding="utf-8") as f:
        for r in res:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
