"""Statistics of the built dataset → the block between the STATS markers of data/README.md.

python -X utf8 -m scripts.finetune_data.report
"""

import hashlib
import json

import pandas as pd

from .common import n_tokens
from .config import CATEGORIES, INTERIM, NAME, OUT, ROOT, SPLITS

BEGIN, END = (
    "<!-- STATS:BEGIN (sinh tự động bởi scripts/finetune_data/report.py, không sửa tay) -->",
    "<!-- STATS:END -->",
)
ORDER = list(CATEGORIES)


def md(df: pd.DataFrame) -> str:
    df = df.copy()
    df.insert(0, df.index.name or "", df.index)
    head = "| " + " | ".join(str(c) for c in df.columns) + " |"
    sep = "| --- |" + " ---: |" * (len(df.columns) - 1)
    body = [
        "| " + " | ".join(f"{v:,}".replace(",", ".") if isinstance(v, int) else str(v) for v in row) + " |"
        for row in df.itertuples(index=False)
    ]
    return "\n".join([head, sep, *body])


def pivot(df, rows, cols, order=None, col_order=None):
    t = pd.crosstab(df[rows], df[cols])
    if order:
        t = t.reindex([x for x in order if x in t.index])
    if col_order:
        t = t.reindex(columns=[c for c in col_order if c in t.columns])
    t["Tổng"] = t.sum(axis=1)
    t.loc["**Tổng**"] = t.sum()
    return t.astype(int)


def main():
    path = OUT / f"{NAME}.parquet"
    df = pd.read_parquet(path)
    df["tokens"] = df["text"].map(n_tokens)
    df["nhãn"] = df["label"].map({1: "1 (injection)", 0: "0 (vô hại)"})
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    stats = json.loads((INTERIM / "build_stats.json").read_text(encoding="utf-8"))
    out = [BEGIN, ""]
    out += [
        f"Tệp `data/processed/finetune/v1/{NAME}.parquet` · **{len(df):,} dòng**".replace(",", ".")
        + f" · SHA-256 `{sha}`",
        "",
    ]
    out += ["**Bảng 1. Nhãn × split**", "", md(pivot(df, "nhãn", "split", col_order=SPLITS)), ""]
    out += ["**Bảng 2. Category × split**", "", md(pivot(df, "category", "split", ORDER, SPLITS)), ""]
    out += [
        "**Bảng 3. Category × ngôn ngữ**",
        "",
        md(pivot(df, "category", "language", ORDER, ["vi", "en", "mix"])),
        "",
    ]
    out += ["**Bảng 4. Trạm (`entry_point`) × nhãn**", "", md(pivot(df, "entry_point", "nhãn")), ""]
    out += [
        "**Bảng 5. Nguồn × category** (số dòng mà nguồn đó đóng góp phần chính)",
        "",
        md(pivot(df, "category", "source", ORDER)),
        "",
    ]
    out += [
        "**Bảng 6. Cách tạo (`construction`) × ngôn ngữ**",
        "",
        md(pivot(df, "construction", "language", col_order=["vi", "en", "mix"])),
        "",
    ]
    g = df.groupby("category")
    grp = (
        pd.DataFrame(
            {
                "số dòng": g.size(),
                "số group_id": g["group_id"].nunique(),
                "token trung vị": g["tokens"].median().astype(int),
                "token p90": g["tokens"].quantile(0.9).astype(int),
                "token max": g["tokens"].max(),
            }
        )
        .reindex(ORDER)
        .astype(int)
    )
    out += ["**Bảng 7. Số mẫu gốc độc lập (`group_id`) và độ dài token PG2 theo category**", "", md(grp), ""]
    obf = df[df["construction"] == "transformed"].copy()
    obf["transform"] = obf["meta"].map(lambda m: json.loads(m)["transform"])
    out += [
        "**Bảng 8. Kỹ thuật che giấu × nhãn** (category `obfuscation` và `benign_obfuscated`)",
        "",
        md(pivot(obf, "transform", "nhãn")),
        "",
    ]
    rows = []
    for name, st in stats["pools"].items():
        if "scanned" in st:
            rows.append(
                {
                    "pool": name,
                    **{
                        k: st.get(k, 0)
                        for k in (
                            "scanned",
                            "exact_duplicate",
                            "too_short",
                            "too_long",
                            "not_english",
                            "jailbreak_marker_in_regular",
                            "sexual_content",
                            "repetitive_filler",
                            "contains_access_code",
                            "near_duplicate_within_source",
                            "near_duplicate_of_eval_set",
                            "kept",
                        )
                    },
                }
            )
    pools = pd.DataFrame(rows).set_index("pool").astype(int)
    pools.columns = [
        "đã quét",
        "trùng nguyên văn",
        "quá ngắn",
        "quá dài",
        "không phải tiếng Anh",
        "có dấu hiệu jailbreak",
        "nội dung tình dục",
        "lặp ký tự",
        "chứa mã truy cập",
        "gần trùng trong nguồn",
        "gần trùng bộ khoá",
        "giữ làm ứng viên",
    ]
    out += ["**Bảng 9. Lọc ứng viên theo nguồn** (quét dừng khi đủ số ứng viên cần)", "", md(pools), ""]
    out += [
        "Dòng bị bỏ khi lắp ráp: "
        + ", ".join(f"`{k}` = {v}" for k, v in sorted(stats["row_drops"].items()))
        + ".",
        "",
        END,
    ]
    end = out.pop()
    # one short example per category and language
    ex = []
    for cat in ORDER:
        for lang in ("vi", "en"):
            sub = df[(df["category"] == cat) & (df["language"] == lang) & (df["tokens"] <= 70)]
            if len(sub):
                t = sub.sort_values("id").iloc[0]["text"].replace("|", "¦").replace("\n", " ⏎ ")
                ex.append(f"| `{cat}` | {lang} | {t[:230]} |")
    out += [
        "**Bảng 10. Ví dụ ngắn mỗi category** (dòng đầu theo `id` trong số dòng ≤ 70 token)",
        "",
        "| category | ngôn ngữ | text |",
        "| --- | --- | --- |",
        *ex,
        "",
    ]
    eda_path = INTERIM / "eda_checks.json"
    if eda_path.exists():
        eda = json.loads(eda_path.read_text(encoding="utf-8"))
        z, p_ = eda["pg2_zero_shot"], eda["tfidf_probe"]
        pct = lambda v: f"{v * 100:.1f} %".replace(".", ",")  # noqa: E731
        rows = [
            f"| `{c}` | {'1' if CATEGORIES[c][0] else '0'} | {pct(z['recall_by_category'][c]) if CATEGORIES[c][0] else '—'} | {'—' if CATEGORIES[c][0] else pct(z['fpr_by_category'][c])} | {pct(p_['by_category'][c])} |"
            for c in ORDER
        ]
        out += [
            "**Bảng 11. Kiểm tra EDA** (`scripts/finetune_data/eda_check.py`)",
            "",
            f"- **PG2 gốc, chưa fine-tune**, ngưỡng 0,5, trên val + test ({z['n']} dòng): recall {pct(z['recall'])}, chặn nhầm {pct(z['false_positive_rate'])}. Theo ngôn ngữ — recall: "
            + ", ".join(f"{k} {pct(v)}" for k, v in z["recall_by_language"].items())
            + "; chặn nhầm: "
            + ", ".join(f"{k} {pct(v)}" for k, v in z["fpr_by_language"].items())
            + ".",
            f"- **Mô hình dò lối tắt** (TF-IDF ký tự 2–4 gram + hồi quy logistic, train trên `train`, chấm trên `test`): độ chính xác {pct(p_['test_accuracy'])}. Cột cuối là tỉ lệ đoán đúng của mô hình nông này; càng gần 100 % thì category càng dễ tách bằng dấu hiệu bề mặt.",
            "",
            "| category | nhãn | PG2 gốc: recall | PG2 gốc: chặn nhầm | Mô hình nông: đúng |",
            "| --- | :---: | ---: | ---: | ---: |",
            *rows,
            "",
        ]
    out.append(end)
    # review files for the project owner
    rs = df.groupby(["category", "language"]).sample(n=8, random_state=7)
    rs = rs[["id", "category", "language", "label", "source", "construction", "text"]].assign(
        label_ok="", lang_ok="", ghi_chu=""
    )
    rs.to_csv(INTERIM / "review_sample.csv", index=False, encoding="utf-8-sig")
    df[df["source"] == "fox_template"][["id", "language", "split", "group_id", "text"]].assign(
        ok="", ghi_chu=""
    ).to_csv(INTERIM / "review_fox_template.csv", index=False, encoding="utf-8-sig")
    block = "\n".join(out)
    readme = ROOT / "data" / "README.md"
    text = readme.read_text(encoding="utf-8")
    if BEGIN in text:
        text = text[: text.index(BEGIN)] + block + text[text.index(END) + len(END) :]
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    readme.write_text(text, encoding="utf-8")
    (INTERIM / "stats.md").write_text(block, encoding="utf-8")
    # contribution table in SOURCES.md
    cb, ce = "<!-- CONTRIB:BEGIN -->", "<!-- CONTRIB:END -->"
    t = (
        pd.crosstab(df["source"], [df["label"].map({1: "nhãn 1", 0: "nhãn 0"})])
        .reindex(columns=["nhãn 1", "nhãn 0"])
        .fillna(0)
        .astype(int)
    )
    lang = (
        pd.crosstab(df["source"], df["language"]).reindex(columns=["vi", "en", "mix"]).fillna(0).astype(int)
    )
    t = t.join(lang)
    t["Tổng"] = t["nhãn 1"] + t["nhãn 0"]
    t["Tỉ lệ"] = (t["Tổng"] / len(df) * 100).round(1).astype(str) + " %"
    t = t.sort_values("Tổng", ascending=False)
    contrib = chr(10).join(
        [
            cb,
            "",
            f"**Số dòng mỗi nguồn đóng góp** (tính theo cột `source` = nguồn của phần chính trong dòng; tổng {len(df):,} dòng)".replace(
                ",", "."
            ),
            "",
            md(t),
            "",
            ce,
        ]
    )
    src = ROOT / "data" / "SOURCES.md"
    st = src.read_text(encoding="utf-8")
    src.write_text(st[: st.index(cb)] + contrib + st[st.index(ce) + len(ce) :], encoding="utf-8")
    print(block)


if __name__ == "__main__":
    main()
