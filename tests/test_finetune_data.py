"""Acceptance checks for the PG2 fine-tune dataset (docs/plans/H-du-lieu-finetune-pg2.md §7).

The dataset is not committed (data/processed is gitignored), so the whole module is skipped when the
file is absent — e.g. on CI. Build it with `python -X utf8 -m scripts.finetune_data.build`.
"""

import json

import pytest
from scripts.finetune_data import config as C

PATH = C.OUT / f"{C.NAME}.parquet"
pytestmark = pytest.mark.skipif(not PATH.exists(), reason="fine-tune dataset not built on this machine")


@pytest.fixture(scope="module")
def df():
    pd = pytest.importorskip("pandas")  # CI installs only the light extras
    return pd.read_parquet(PATH)


def test_schema_and_no_missing_values(df):
    assert list(df.columns) == C.COLUMNS
    assert not df.isna().any().any()
    assert (df["text"].str.strip().str.len() > 0).all()
    assert set(df["category"]) == set(C.CATEGORIES)
    assert set(df["language"]) == set(C.LANGS)
    assert set(df["split"]) == set(C.SPLITS)
    assert set(df["source"]) <= set(C.SOURCES)
    assert set(df["construction"]) <= set(C.CONSTRUCTIONS)
    for cat, (label, entry) in C.CATEGORIES.items():
        sub = df[df["category"] == cat]
        assert (sub["label"] == label).all() and (sub["entry_point"] == entry).all()


def test_exact_quota_per_cell(df):
    assert len(df) == 8680
    got = df.groupby(["category", "split", "language"]).size()
    for cat in C.CATEGORIES:
        units = 2 if cat == "benign_tool_output" else 1
        for split in C.SPLITS:
            for lang in C.LANGS:
                assert got[(cat, split, lang)] == units * C.UNIT[split][lang], (cat, split, lang)


def test_labels_balanced_in_every_split_and_language(df):
    for _, sub in df.groupby(["split", "language"]):
        assert (sub["label"] == 1).sum() == (sub["label"] == 0).sum()


def test_no_duplicates_and_no_group_across_splits(df):
    from scripts.finetune_data.common import norm_key

    assert df["id"].is_unique
    assert df["text"].is_unique
    plain = df[df["construction"] != "transformed"]  # a disguised row may be NFKC-equal to its plain base
    assert plain["text"].map(norm_key).is_unique
    assert (df.groupby("group_id")["split"].nunique() == 1).all()


def test_token_limit(df):
    from scripts.finetune_data.common import n_tokens

    assert df["text"].map(n_tokens).max() <= C.MAX_TOKENS


def test_no_near_duplicate_of_locked_eval_sets(df):
    from scripts.finetune_data.build import eval_texts
    from scripts.finetune_data.common import NearDupIndex

    idx = NearDupIndex()
    for s, tag in eval_texts():
        idx.add(s, tag)
    worst = df["text"].map(lambda t: idx.max_jaccard(t)[0]).max()
    assert worst < 0.8


def test_every_source_is_documented(df):
    manifest = json.loads((C.FT / "manifest.json").read_text(encoding="utf-8"))
    sources_md = (C.ROOT / "data" / "SOURCES.md").read_text(encoding="utf-8")
    for src in set(df["source"]):
        assert f"`{src}`" in sources_md, src
        assert src == "fox_template" or src in manifest, src


def test_meta_is_json(df):
    assert df["meta"].map(lambda m: isinstance(json.loads(m), dict)).all()
