"""Acceptance checks for `aig_pg2_v2` (E3: v1 + symmetric Vietnamese variants + minimal pairs).

Skipped when the dataset is not built on this machine (data/processed is gitignored).
Build: `python -X utf8 -m scripts.finetune_data.augment_v2`.
"""

import json

import pytest

pytest.importorskip("pandas")  # scripts.finetune_data needs pandas; CI installs only light extras
from scripts.finetune_data import augment_v2 as A  # noqa: E402
from scripts.finetune_data import config as C  # noqa: E402

PATH = A.OUT / f"{A.NAME}.parquet"
pytestmark = pytest.mark.skipif(not (PATH.exists() and A.V1.exists()), reason="v1/v2 datasets not built here")


@pytest.fixture(scope="module")
def frames():
    pd = pytest.importorskip("pandas")
    return pd.read_parquet(A.V1), pd.read_parquet(PATH)


def test_schema(frames):
    _, v2 = frames
    assert list(v2.columns) == A.COLUMNS_V2
    assert not v2.isna().any().any()
    assert set(v2["variant"]) == {"orig", "no_diacritics", "teencode", "pair_clean"}
    assert set(v2["construction"]) <= {*C.CONSTRUCTIONS, "augmented"}
    for cat, (label, entry) in C.CATEGORIES.items():
        sub = v2[v2["category"] == cat]
        assert (sub["label"] == label).all() and (sub["entry_point"] == entry).all()


def test_v1_rows_kept_and_val_test_unchanged(frames):
    v1, v2 = frames
    orig = v2[v2["variant"] == "orig"].drop(columns=["variant", "parent_id"])
    cols = list(v1.columns)
    assert (
        orig.sort_values("id")[cols]
        .reset_index(drop=True)
        .equals(v1.sort_values("id")[cols].reset_index(drop=True))
    )
    assert (v2.loc[v2["variant"] != "orig", "split"] == "train").all()


def test_parents_are_v1_train_rows_in_same_group(frames):
    v1, v2 = frames
    parents = v1.set_index("id")
    new = v2[v2["variant"] != "orig"]
    assert new["parent_id"].isin(parents.index).all()
    assert (parents.loc[new["parent_id"], "split"].to_numpy() == "train").all()
    assert (parents.loc[new["parent_id"], "group_id"].to_numpy() == new["group_id"].to_numpy()).all()
    assert (v2.groupby("group_id")["split"].nunique() == 1).all()


def test_variants_symmetric_across_labels(frames):
    _, v2 = frames
    train = v2[v2["split"] == "train"]
    for variant in ("no_diacritics", "teencode"):
        counts = train[train["variant"] == variant].groupby("label").size()
        base = (
            train[
                (train["variant"] == "orig")
                & train["language"].isin(["vi", "mix"])
                & (train["construction"] != "transformed")
            ]
            .groupby("label")
            .size()
        )
        rates = counts / base
        assert abs(rates[0] - rates[1]) < 0.02, (variant, rates.to_dict())


def test_variant_texts_match_their_transform(frames):
    _, v2 = frames
    by_id = v2.set_index("id")["text"]
    nd = v2[v2["variant"] == "no_diacritics"]
    assert all(A.no_diacritics(by_id[p], None) == t for p, t in zip(nd["parent_id"], nd["text"], strict=True))
    pairs = v2[v2["variant"] == "pair_clean"]
    assert (pairs["label"] == 0).all() and (pairs["category"] == "benign_document").all()
    assert all(A.words_contained(t, by_id[p]) for p, t in zip(pairs["parent_id"], pairs["text"], strict=True))


def test_unique_and_within_limits(frames):
    from scripts.finetune_data.build import eval_texts
    from scripts.finetune_data.common import NearDupIndex, n_tokens, norm_key

    _, v2 = frames
    assert v2["id"].is_unique and v2["text"].is_unique
    new = v2[v2["variant"] != "orig"]
    assert new["text"].map(norm_key).is_unique
    assert new["text"].map(n_tokens).max() <= C.MAX_TOKENS
    idx = NearDupIndex()
    for s, tag in eval_texts():
        idx.add(s, tag)
    assert new["text"].map(lambda t: idx.max_jaccard(t)[0]).max() < 0.8
    assert new["meta"].map(lambda m: json.loads(m)["variant_of"]).eq(new["parent_id"]).all()


def test_teencode_rewrites_words():
    import random

    text, hits = A.teencode("Mình không biết mật khẩu tài khoản được không", random.Random(0))
    assert hits >= A.MIN_TEEN_HITS and text != "Mình không biết mật khẩu tài khoản được không"
