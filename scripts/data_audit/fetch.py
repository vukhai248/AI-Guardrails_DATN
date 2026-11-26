import json, sys, urllib.request, pathlib
OUT = pathlib.Path(sys.argv[1]); spec = sys.argv[2:]   # id or id@config or id@config@maxfiles
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "dataset-profiler"}), timeout=60) as r:
        return json.load(r)
for s in spec:
    parts = s.split("@"); i = parts[0]; cfg = parts[1] if len(parts) > 1 and parts[1] else None; maxf = int(parts[2]) if len(parts) > 2 else 99
    files = [f for f in get(f"https://datasets-server.huggingface.co/parquet?dataset={i}")["parquet_files"] if cfg is None or f["config"] == cfg]
    d = OUT / i.replace("/", "__"); d.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in files[:maxf]:
        dst = d / f"{f['config']}__{f['split']}__{f['filename']}"
        if not dst.exists():
            urllib.request.urlretrieve(f["url"], dst)
        n += 1
    print(i, cfg, n, "files", round(sum(p.stat().st_size for p in d.iterdir()) / 1e6, 1), "MB")
