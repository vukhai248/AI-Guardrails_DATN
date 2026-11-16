"""EDA sanity checks on the built dataset → data/interim/eda_checks.json.

1. Shortcut probe: TF-IDF (character 2–4 grams) + logistic regression trained on `train`, scored on `test`.
   Near-perfect scores of such a shallow model mean the classes are separable by surface cues.
2. Zero-shot Prompt Guard 2 (not fine-tuned) on val + test: where the base model already works and where it
   fails. Thresholds: 0.5 on P(malicious).

    python -X utf8 -m scripts.finetune_data.eda_check
"""

import json

import pandas as pd

from .config import INTERIM, NAME, OUT, PG2_DIR


def rate(s):
    return round(float(s.mean()), 3)


def main():
    df = pd.read_parquet(OUT / f"{NAME}.parquet")
    res = {}

    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression

    tr, te = df[df.split == "train"], df[df.split == "test"]
    vec = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(2, 4), min_df=3, sublinear_tf=True, max_features=200_000
    )
    clf = LogisticRegression(max_iter=2000, C=4.0).fit(vec.fit_transform(tr.text), tr.label)
    pred = clf.predict(vec.transform(te.text))
    te = te.assign(pred=pred, hit=pred == te.label)
    res["tfidf_probe"] = {
        "test_accuracy": rate(te.hit),
        "by_category": te.groupby("category").hit.mean().round(3).to_dict(),
        "by_language": te.groupby("language").hit.mean().round(3).to_dict(),
    }

    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(PG2_DIR)
    model = AutoModelForSequenceClassification.from_pretrained(PG2_DIR).eval()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(dev)
    ev = df[df.split != "train"].copy()
    scores = []
    with torch.no_grad():
        for i in range(0, len(ev), 16):
            enc = tok(
                ev.text.iloc[i : i + 16].tolist(),
                truncation=True,
                max_length=512,
                padding=True,
                return_tensors="pt",
            ).to(dev)
            scores += torch.softmax(model(**enc).logits, -1)[:, 1].tolist()
    ev["score"] = scores
    ev["flag"] = ev.score >= 0.5
    pos, neg = ev[ev.label == 1], ev[ev.label == 0]
    res["pg2_zero_shot"] = {
        "n": len(ev),
        "recall": rate(pos.flag),
        "false_positive_rate": rate(neg.flag),
        "recall_by_category": pos.groupby("category").flag.mean().round(3).to_dict(),
        "fpr_by_category": neg.groupby("category").flag.mean().round(3).to_dict(),
        "recall_by_language": pos.groupby("language").flag.mean().round(3).to_dict(),
        "fpr_by_language": neg.groupby("language").flag.mean().round(3).to_dict(),
    }
    ev[["id", "category", "language", "label", "score"]].to_csv(
        INTERIM / "eda_pg2_zero_shot_scores.csv", index=False
    )
    (INTERIM / "eda_checks.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
