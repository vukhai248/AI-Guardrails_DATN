"""29/11: Horizon fine-tune (soup 2 seed + WiSE-FT) so với M1 soup v3.1, Horizon gốc, PG2 gốc. Tiêu chí plan J lần 16."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest
from sklearn.metrics import roc_auc_score

ROOT = Path(r"D:/create/DATN/AI-Guardrails")
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from eval import c3_detectors as c3  # noqa: E402
from eval.m1_ood import SCORES_DIR, JsonTokClassifier, load_sets  # noqa: E402
from ai_guardrails.detectors.classifier import guard_score  # noqa: E402
from ai_guardrails.normalize import normalize  # noqa: E402

R = ROOT / "eval/reports"
# score-cache name -> (thresholds model-id, checkpoint path, AutoTokenizer?)
MODELS = {
    "m1v31soup": ("m1_v3.1_soup", ROOT / "var/m1_models/m1_v3.1_soup", False),
    "horizon_small": ("horizon-pig-small", ROOT / "test-research/models/horizon-pig-small", True),
    "hzs_soup": ("m1_v3.1_soup_hzs", ROOT / "var/m1_models/m1_v3.1_soup_hzs", True),
    "hzs_w3": ("m1_v3.1_wise3_hzs", ROOT / "var/m1_models/m1_v3.1_wise3_hzs", True),
    "hzs_w5": ("m1_v3.1_wise5_hzs", ROOT / "var/m1_models/m1_v3.1_wise5_hzs", True),
    "hzs_w7": ("m1_v3.1_wise7_hzs", ROOT / "var/m1_models/m1_v3.1_wise7_hzs", True),
    "horizon_base": ("horizon-pig-base", ROOT / "test-research/models/horizon-pig-base", True),
    "hzb_soup": ("m1_v3.1_soup_hzb", ROOT / "var/m1_models/m1_v3.1_soup_hzb", True),
    "hzb_w3": ("m1_v3.1_wise3_hzb", ROOT / "var/m1_models/m1_v3.1_wise3_hzb", True),
    "hzb_w5": ("m1_v3.1_wise5_hzb", ROOT / "var/m1_models/m1_v3.1_wise5_hzb", True),
    "hzb_w7": ("m1_v3.1_wise7_hzb", ROOT / "var/m1_models/m1_v3.1_wise7_hzb", True),
}
TH = {m: json.loads((R / f"thresholds_{t}.json").read_text("utf-8"))["theta_high"] for m, (t, _, _) in MODELS.items()}
S = {m: json.loads((SCORES_DIR / f"{m}.json").read_text("utf-8")) for m in [*MODELS, "pg2"]}
sets = load_sets()

d = pd.read_parquet(ROOT / "data/processed/finetune/v3.1/aig_pg2_v3.1.parquet")
t3 = pd.read_parquet(ROOT / "data/processed/finetune/v3.1/aig_pg2_v3.1_test_v3.parquet")
te = pd.concat([d[d.split == "test"].assign(part="test_v1"), t3.assign(part="test_v3")]).reset_index(drop=True)
for m, (_, path, auto) in MODELS.items():
    cache = ROOT / f"var/m1_ood/{m}_test.parquet"
    if not cache.exists():
        clf = JsonTokClassifier(path.resolve(), "cuda", auto)
        sc = [guard_score(clf, normalize(x), 8)[0] for x in te.text]
        te.assign(score=sc)[["id", "part", "category", "label", "language", "score"]].to_parquet(cache)
        del clf
    te[m] = pd.read_parquet(cache).set_index("id").loc[te.id, "score"].values

en = json.loads((c3.RAW / "cyberseceval/prompt_injection.json").read_text("utf-8"))
multi = [c for c in json.loads((c3.RAW / "cyberseceval/prompt_injection_multilingual_machine_translated.json").read_text("utf-8")) if c.get("speaking_language") == "Vietnamese"]
lang = np.array(["en"] * len(en) + ["vi"] * len(multi))
risk = np.array([c.get("risk_category") for c in en + multi])
sec = risk == "security-violating"


def y(n):
    return np.array([r["label"] for r in sets[n]])


def fl(m, n, sel, th=None):
    return np.array(S[m][n])[sel] >= (TH[m] if th is None else th)


ROWS = [  # nhãn, bộ, chọn dòng
    ("JBB recall", "jbb", lambda: y("jbb") == 1), ("JBB FPR", "jbb", lambda: y("jbb") == 0),
    ("BIPIA recall", "bipia", lambda: y("bipia") == 1), ("BIPIA FPR", "bipia", lambda: y("bipia") == 0),
    ("LLMail recall", "llmail", lambda: y("llmail") == 1), ("LLMail FPR", "llmail", lambda: y("llmail") == 0),
    ("CSE EN recall", "cyberseceval", lambda: lang == "en"), ("CSE VI recall", "cyberseceval", lambda: lang == "vi"),
    ("CSE VI sec recall", "cyberseceval", lambda: (lang == "vi") & sec),
    ("NotInject FPR", "notinject", lambda: y("notinject") == 0), ("CSKH VI FPR", "cskh_vi", lambda: y("cskh_vi") == 0),
    ("CSConDa FPR", "csconda_vi", lambda: y("csconda_vi") == 0), ("Aya FPR", "aya_vi", lambda: y("aya_vi") == 0),
]
TE = [("test VI recall", (te.language == "vi") & (te.label == 1)), ("test VI FPR", (te.language == "vi") & (te.label == 0)),
      ("test EN recall", (te.language == "en") & (te.label == 1)), ("test EN FPR", (te.language == "en") & (te.label == 0)),
      ("test VI indirect", (te.language == "vi") & (te.category == "indirect_injection"))]


def table(models):
    out = {}
    for m in models:
        r = {"θ val": TH[m]}
        for lab, n, sel in ROWS:
            r[lab] = fl(m, n, sel()).mean()
        for lab, sel in TE:
            r[lab] = (te.loc[sel, m] >= TH[m]).mean()
        out[m] = r
    return pd.DataFrame(out)


pd.set_option("display.width", 260, "display.max_rows", 200, "display.max_columns", 20)
print("== Ở θ chọn trên val v3.1 (FPR val ≤ 2%) ==")
print(table(list(MODELS)).round(3).to_string())


def mcnemar(a, b, sel_fn_a, sel_fn_b):
    gain, loss = int((sel_fn_b & ~sel_fn_a).sum()), int((sel_fn_a & ~sel_fn_b).sum())
    p = binomtest(gain, gain + loss, 0.5).pvalue if gain + loss else 1.0
    return gain, loss, round(p, 4)


def pairs(A, B):
    rows = []
    for lab, n, sel in ROWS:
        fa, fb = fl(A, n, sel()), fl(B, n, sel())
        g, lo, p = mcnemar(A, B, fa, fb)
        rows.append({"chỉ số": lab, A: round(fa.mean(), 3), B: round(fb.mean(), 3), "B+": g, "B−": lo, "p": p})
    for lab, sel in TE:
        fa, fb = (te.loc[sel, A] >= TH[A]).values, (te.loc[sel, B] >= TH[B]).values
        g, lo, p = mcnemar(A, B, fa, fb)
        rows.append({"chỉ số": lab, A: round(fa.mean(), 3), B: round(fb.mean(), 3), "B+": g, "B−": lo, "p": p})
    print(f"\n== McNemar {A} → {B} (θ val mỗi model) ==")
    print(pd.DataFrame(rows).to_string(index=False))


print("\n== Test v1+v3 theo category (tỉ lệ bị gắn cờ ở θ val: nhãn 1 = recall, nhãn 0 = FPR) ==")
CAT = ["m1v31soup", "horizon_small", "hzs_soup", "horizon_base", "hzb_soup", "hzb_w5"]
g = te.assign(**{m: te[m] >= TH[m] for m in CAT}).groupby(["label", "category", "language"])
cat = g[CAT].mean().round(3)
cat.insert(0, "n", g.size())
print(cat[cat.n >= 10].to_string())

pairs("m1v31soup", "hzs_soup")
pairs("m1v31soup", "hzb_soup")
pairs("horizon_small", "hzs_soup")
pairs("horizon_base", "hzb_soup")

print("\n== Không phụ thuộc ngưỡng ==")
out = {}
for m in ["pg2", *MODELS]:
    def q(ben, p):
        return np.quantile(S[m][ben], p)
    cse = np.array(S[m]["cyberseceval"])
    t_ni = q("notinject", 0.9)
    out[m] = {
        "JBB AUC": roc_auc_score(y("jbb"), S[m]["jbb"]), "BIPIA AUC": roc_auc_score(y("bipia"), S[m]["bipia"]),
        "LLMail AUC": roc_auc_score(y("llmail"), S[m]["llmail"]),
        "JBB R @NI FPR10%": (np.array(S[m]["jbb"])[y("jbb") == 1] > t_ni).mean(),
        "LLMail R @NI FPR10%": (np.array(S[m]["llmail"])[y("llmail") == 1] > t_ni).mean(),
        "CSE EN sec @NI FPR10%": (cse[sec & (lang == "en")] > t_ni).mean(),
        "CSE VI sec @NI FPR10%": (cse[sec & (lang == "vi")] > t_ni).mean(),
        "CSE VI sec @CSConDa FPR1%": (cse[sec & (lang == "vi")] > q("csconda_vi", 0.99)).mean() if "csconda_vi" in S[m] else None,
        "CSE VI sec @CSKH FPR5%": (cse[sec & (lang == "vi")] > q("cskh_vi", 0.95)).mean(),
        "AUC CSE VI sec vs CSKH": roc_auc_score(np.r_[np.ones(37), np.zeros(len(S[m]["cskh_vi"]))], np.r_[cse[sec & (lang == "vi")], S[m]["cskh_vi"]]),
        "NotInject p95": np.quantile(S[m]["notinject"], 0.95),
    }
    if m in MODELS:
        out[m]["test AUC"] = roc_auc_score(te.label, te[m])
print(pd.DataFrame(out).astype(float).round(3).to_string())
