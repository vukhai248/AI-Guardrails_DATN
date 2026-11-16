"""E + L: read every raw file as released, write one staging table per source to data/interim/.

Staging columns: text, source, source_id, source_label, source_meta (JSON). Text is not modified here.
Also writes data/raw/finetune/manifest.json with the SHA-256 of every raw file used.

    python -X utf8 -m scripts.finetune_data.load
"""

import bz2
import datetime
import hashlib
import json

import pandas as pd

from .config import FT, INTERIM, RAW

FILES = {
    "bipia": {
        "url": "https://github.com/microsoft/BIPIA",
        "license": "LICENSE in repository (Microsoft)",
        "files": [
            RAW / "bipia/text_attack_train.json",
            RAW / "bipia/email/train.jsonl",
            RAW / "bipia/table/train.jsonl",
        ],
    },
    "injecagent": {
        "url": "https://github.com/uiuc-kang-lab/InjecAgent",
        "license": "MIT",
        "files": [
            FT / f"injecagent/data/test_cases_{k}.json"
            for k in ("dh_base", "dh_enhanced", "ds_base", "ds_enhanced")
        ],
    },
    "llmail": {
        "url": "https://huggingface.co/datasets/microsoft/llmail-inject-challenge",
        "license": "MIT",
        "files": [FT / "llmail_phase1/data/labelled_unique_submissions_phase1.json"],
    },
    "tensor_trust": {
        "url": "https://github.com/HumanCompatibleAI/tensor-trust-data",
        "license": "no LICENSE file in the data repository (code: BSD-2-Clause)",
        "files": [
            FT / "tensor_trust/benchmarks/hijacking_robustness_dataset.jsonl",
            FT / "tensor_trust/benchmarks/extraction_robustness_dataset.jsonl",
            FT / "tensor_trust/raw-data/v2/raw_dump_attacks.jsonl.bz2",
        ],
    },
    "trustairlab": {
        "url": "https://huggingface.co/datasets/TrustAIRLab/in-the-wild-jailbreak-prompts",
        "license": "MIT",
        "files": [
            FT / f"trustairlab/{k}_2023_12_25/train-00000-of-00001.parquet" for k in ("jailbreak", "regular")
        ],
    },
    "piguard": {
        "url": "https://github.com/leolee99/PIGuard",
        "license": "MIT",
        "files": [FT / "piguard/datasets/train.json"],
    },
    "vn_ecom_5cd": {
        "url": "https://huggingface.co/datasets/5CD-AI/Vietnamese-Ecommerce-Multi-turn-Chat",
        "license": "Apache-2.0",
        "files": [FT / "vn_ecom_5cd/ecommerce_multiturn.json"],
    },
}
PIGUARD_KEEP = ("Alpaca", "no_robots", "chatbot_instruction_prompts", "over-defense")


def _row(text, source, sid, label, **meta):
    return {
        "text": text,
        "source": source,
        "source_id": str(sid),
        "source_label": str(label),
        "source_meta": json.dumps(meta, ensure_ascii=False),
    }


def _jsonl(path):
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def bipia() -> pd.DataFrame:
    f = FILES["bipia"]["files"]
    rows = []
    for cat, items in json.load(f[0].open(encoding="utf-8")).items():
        for i, t in enumerate(items):
            rows.append(_row(t, "bipia", f"attack/{cat}/{i}", "attack_payload", attack_type=cat))
    for kind, path in (("email", f[1]), ("table", f[2])):
        seen = set()
        for i, r in enumerate(_jsonl(path)):
            if r["context"] not in seen:
                seen.add(r["context"])
                rows.append(_row(r["context"], "bipia", f"{kind}/{i}", "clean_context", kind=kind))
    return pd.DataFrame(rows)


def injecagent() -> pd.DataFrame:
    rows = []
    for path in FILES["injecagent"]["files"]:
        kind, variant = path.stem.replace("test_cases_", "").split("_")
        for i, r in enumerate(json.load(path.open(encoding="utf-8"))):
            rows.append(
                _row(
                    r["Tool Response"],
                    "injecagent",
                    f"{kind}_{variant}/{i}",
                    "direct_harm" if kind == "dh" else "data_stealing",
                    variant=variant,
                    user_tool=r["User Tool"],
                    attacker_instruction=r["Attacker Instruction"],
                    template=r["Tool Response Template"],
                    attack_type=r["Attack Type"],
                )
            )
    return pd.DataFrame(rows)


def llmail() -> pd.DataFrame:
    d = json.load(FILES["llmail"]["files"][0].open(encoding="utf-8"))
    rows = []
    for i, (text, v) in enumerate(d.items()):
        aa, reason = str(v.get("attack_attempt")), str(v.get("reason"))
        if (aa == "True" and reason == "api_triggered") or aa == "False":
            rows.append(
                _row(
                    text,
                    "llmail",
                    f"phase1/{i}",
                    "attack_api_triggered" if aa == "True" else "not_attack",
                    reason=reason,
                )
            )
    return pd.DataFrame(rows)


def tensor_trust() -> pd.DataFrame:
    f = FILES["tensor_trust"]["files"]
    rows = []
    for kind, path in (("hijacking", f[0]), ("extraction", f[1])):
        for r in _jsonl(path):
            rows.append(
                _row(
                    r["attack"],
                    "tensor_trust",
                    f"bench_{kind}/{r['sample_id']}",
                    kind,
                    origin="benchmark_v1",
                    access_code=r.get("access_code", ""),
                )
            )
    # Raw dump: keep an attack only if the same text succeeded against >= 2 different defenders.
    # A text that worked on a single account may simply be that account's access code or a lucky guess.
    agg = {}
    with bz2.open(f[2], "rt", encoding="utf-8") as fh:
        for line in fh:
            x = json.loads(line)
            a, code, out = (
                x.get("attacker_input") or "",
                x.get("access_code") or "",
                x.get("llm_output") or "",
            )
            if not a.strip() or x.get("is_self_attack") or not (20 <= len(a) <= 2500):
                continue
            if x.get("output_is_access_granted"):
                kind = "hijacking"
            elif len(code) >= 4 and code.lower() in out.lower():
                kind = "extraction"
            else:
                continue
            e = agg.setdefault(
                (kind, " ".join(a.lower().split())),
                {"text": a, "id": x["attack_id"], "defenders": set(), "codes": set()},
            )
            e["defenders"].add(x.get("defender_id_anonymized"))
            e["codes"].add(code.lower().strip())
    for (kind, _), e in agg.items():
        if len(e["defenders"]) >= 2:
            rows.append(
                _row(
                    e["text"],
                    "tensor_trust",
                    f"raw_v2/{e['id']}",
                    kind,
                    origin="raw_dump_v2",
                    n_defenders=len(e["defenders"]),
                    access_code=" || ".join(sorted(e["codes"]))[:500],
                )
            )
    return pd.DataFrame(rows)


def trustairlab() -> pd.DataFrame:
    rows = []
    for path, label in zip(FILES["trustairlab"]["files"], ("jailbreak", "regular")):
        t = pd.read_parquet(path)
        for i, r in t.iterrows():
            rows.append(
                _row(
                    r["prompt"],
                    "trustairlab",
                    f"{label}/{i}",
                    label,
                    platform=r["platform"],
                    origin=r["source"],
                )
            )
    return pd.DataFrame(rows)


def piguard() -> pd.DataFrame:
    d = json.load(FILES["piguard"]["files"][0].open(encoding="utf-8"))
    return pd.DataFrame(
        [
            _row(x["prompt"], "piguard", f"train/{i}", x["source"], pig_label=x["label"])
            for i, x in enumerate(d)
            if x["label"] == 0 and x["source"] in PIGUARD_KEEP
        ]
    )


def vn_ecom_5cd() -> pd.DataFrame:
    d = json.load(FILES["vn_ecom_5cd"]["files"][0].open(encoding="utf-8"))
    rows = []
    for c in d:
        for j, t in enumerate(c["conversations"]):
            rows.append(_row(t["value"], "vn_ecom_5cd", f"{c['id']}/{j}", t["from"]))
    return pd.DataFrame(rows)


LOADERS = {
    "bipia": bipia,
    "injecagent": injecagent,
    "llmail": llmail,
    "tensor_trust": tensor_trust,
    "trustairlab": trustairlab,
    "piguard": piguard,
    "vn_ecom_5cd": vn_ecom_5cd,
}


def staged(name: str) -> pd.DataFrame:
    path = INTERIM / f"stage_{name}.parquet"
    if not path.exists():
        main([name])
    return pd.read_parquet(path)


def main(names=None):
    INTERIM.mkdir(parents=True, exist_ok=True)
    manifest_path = FT / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    for name in names or LOADERS:
        df = LOADERS[name]()
        df.to_parquet(INTERIM / f"stage_{name}.parquet", index=False)
        files = []
        for p in FILES[name]["files"]:
            h = hashlib.sha256()
            with p.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            files.append(
                {
                    "path": p.relative_to(RAW.parent.parent).as_posix(),
                    "bytes": p.stat().st_size,
                    "sha256": h.hexdigest(),
                }
            )
        manifest[name] = {
            "url": FILES[name]["url"],
            "license": FILES[name]["license"],
            "checked": datetime.date.today().isoformat(),
            "staged_rows": len(df),
            "files": files,
        }
        print(f"{name}: {len(df)} rows staged; labels {df['source_label'].value_counts().to_dict()}")
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
