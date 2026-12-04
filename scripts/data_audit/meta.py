import json, sys, urllib.request
ids = sys.argv[1:]
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "dataset-profiler"}), timeout=30) as r:
            return json.load(r)
    except Exception as e:
        return {"_err": str(e)[:80]}
for i in ids:
    a = get(f"https://huggingface.co/api/datasets/{i}")
    card = a.get("cardData") or {}
    lic = card.get("license") or [t for t in a.get("tags", []) if t.startswith("license:")]
    lang = card.get("language") or [t[9:] for t in a.get("tags", []) if t.startswith("language:")]
    size = [t for t in a.get("tags", []) if t.startswith("size_categories:")]
    pq = get(f"https://datasets-server.huggingface.co/parquet?dataset={i}")
    files = pq.get("parquet_files", [])
    mb = sum(f.get("size", 0) for f in files) / 1e6
    splits = sorted({(f["config"], f["split"]) for f in files})
    print(json.dumps({"id": i, "err": a.get("_err"), "gated": a.get("gated"), "license": lic, "lang": lang[:6] if isinstance(lang, list) else lang,
                      "size": size, "downloads": a.get("downloads"), "modified": (a.get("lastModified") or "")[:10],
                      "parquet_MB": round(mb, 1), "splits": splits[:6]}, ensure_ascii=False))
