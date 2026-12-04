"""30/11: Hb-FT (gộp khoảng trắng) ở nhiều ngưỡng cố định, dùng điểm đã chấm sẵn."""
import contextlib, io, json, runpy
from pathlib import Path
import numpy as np, pandas as pd
HERE = Path(__file__).parent
with contextlib.redirect_stdout(io.StringIO()):
    g = runpy.run_path(str(HERE / "compare_hz.py"))
ROOT, TH, S, te, table = g["ROOT"], g["TH"], g["S"], g["te"], g["table"]
k = "hzb_soup_ws"
S[k] = json.loads((ROOT / f"var/m1_ood/{k}.json").read_text("utf-8"))
sc = pd.read_parquet(ROOT / f"var/m1_ood/{k}_test.parquet").set_index("id").loc[te.id, "score"].values
cols = []
for t in [0.117, 0.5, 0.848, 0.9, 0.95]:
    n = f"θ{t}"
    TH[n], S[n], te[n] = t, S[k], sc
    cols.append(n)
pd.set_option("display.width", 220)
print(table(cols).round(3).to_string())
# phân bố điểm: phân vị của câu tấn công và vô hại trên test
lab = te.label.values
for name, m in [("tấn công", lab == 1), ("vô hại", lab == 0)]:
    print(name, {q: round(float(np.quantile(sc[m], q)), 3) for q in [0.05, 0.1, 0.25, 0.5]})
for t in [0.117, 0.5, 0.848, 0.9]:
    print(t, "test attack missed", int(((sc < t) & (lab == 1)).sum()), "/", int((lab == 1).sum()),
          "benign flagged", int(((sc >= t) & (lab == 0)).sum()), "/", int((lab == 0).sum()))
