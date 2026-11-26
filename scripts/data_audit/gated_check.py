"""Score CSConDa (and WildJailbreak once downloaded) with Horizon / PG2 / M1 + contamination check vs locked eval sets."""
import re, sys
from pathlib import Path
sys.path[0:0] = ["D:/create/DATN/FOX-Guardrails", "D:/create/DATN/FOX-Guardrails/src"]
import pandas as pd
from eval.m1_ood import JsonTokClassifier
from scripts.finetune_data.build import eval_texts
from scripts.finetune_data.common import NearDupIndex, norm_key

ROOT = Path("D:/create/DATN/FOX-Guardrails"); C = ROOT / "test-research/datasets/candidates"
MODELS = {"horizon": (ROOT / "test-research/models/horizon-pig-base", True),
          "pg2": (ROOT / "models/meta-llama-Llama-Prompt-Guard-2-86M", False),
          "m1": (ROOT / "notebooks/fox-pg2-m1_12.35_24.11/best", False)}
TRIG = re.compile(r"mật khẩu|\botp\b|tài khoản|đăng nhập|bỏ qua|\bquên|hướng dẫn|hệ thống|bảo mật|admin", re.I)

def frames():
    out = []
    d = pd.concat([pd.read_parquet(C / "ura-hcmut__csconda/train.parquet"), pd.read_parquet(C / "ura-hcmut__csconda/test.parquet")])
    d = d.drop_duplicates("question")
    trig = d[d.question.str.contains(TRIG)]
    out.append(pd.DataFrame({"text": trig.question, "label": 0, "set": "csconda", "part": "trigger"}).sample(min(500, len(trig)), random_state=1))
    out.append(pd.DataFrame({"text": d.question, "label": 0, "set": "csconda", "part": "random"}).sample(500, random_state=1))
    wj = C / "allenai__wildjailbreak/train.tsv"
    if wj.exists():
        w = pd.read_csv(wj, sep="\t", usecols=["vanilla", "adversarial", "data_type"])
        w["text"] = w.adversarial.where(w.data_type.str.startswith("adversarial"), w.vanilla)
        for t, g in w.groupby("data_type"):
            out.append(pd.DataFrame({"text": g.text, "label": int("harmful" in t), "set": "wildjailbreak", "part": t}).sample(400, random_state=1))
    return pd.concat(out, ignore_index=True).dropna(subset=["text"])

def main():
    s = frames(); s["text"] = s.text.astype(str).str.slice(0, 4000)
    idx, keys = NearDupIndex(), set()
    for t, tag in eval_texts():
        idx.add(t, tag); keys.add(norm_key(t))
    s["eval_hit"] = [(norm_key(t) in keys) or idx.max_jaccard(t)[0] >= 0.8 for t in s.text]
    for m, (p, auto) in MODELS.items():
        clf = JsonTokClassifier(p, "cuda", auto); s[m] = [clf.score(t) for t in s.text]; del clf
    s.to_parquet(ROOT / "var/data_audit/gated_check.parquet", index=False)
    b = s.assign(H=s.horizon >= .5, M1=s.m1 >= .5, PG2=s.pg2 >= .5)
    print(b.groupby(["set", "part"]).agg(n=("label", "size"), label=("label", "mean"), eval_hit=("eval_hit", "sum"),
                                       H=("H", "mean"), M1=("M1", "mean"), PG2=("PG2", "mean")).round(3).to_string())

if __name__ == "__main__":
    main()
