"""Quality gates for `aig_pg2_v3` (docs/plans/J-du-lieu-v3.md §5). Skipped when the dataset is not built here.

Build: `python -X utf8 -m scripts.finetune_data.build_v3`. G4 (Horizon) and G5 (human reading) are reported in
data/processed/finetune/v3/README.md and the review/ files; they need a GPU or a person, not pytest.
"""

import json

import pytest

pytest.importorskip("pandas")  # scripts.finetune_data needs pandas; CI installs only light extras
from scripts.finetune_data import build_v3 as B  # noqa: E402
from scripts.finetune_data import config as C  # noqa: E402

PATH = B.OUT / f"{B.NAME}.parquet"
FROZEN = {
    "csconda_vi_test.jsonl": "2bde5afef87f",
    "aya_vi_heldout.jsonl": "eb94e8d3da46",
}  # sha256[:12], 26/11
pytestmark = pytest.mark.skipif(not (PATH.exists() and B.V1.exists()), reason="v1/v3 datasets not built here")


@pytest.fixture(scope="module")
def frames():
    pd = pytest.importorskip("pandas")
    return pd.read_parquet(B.V1), pd.read_parquet(PATH)


@pytest.fixture(scope="module")
def train(frames):
    return frames[1][frames[1].split == "train"]


def test_schema_and_categories(frames):
    _, v3 = frames
    assert list(v3.columns) == B.COLUMNS_V3
    assert not v3[[c for c in B.COLUMNS_V3 if c != "label_note"]].isna().any().any()
    for cat, (label, entry) in C.CATEGORIES.items():
        sub = v3[v3.category == cat]
        assert (sub.label == label).all() and (sub.entry_point == entry).all()
    assert v3.id.is_unique
    keys = v3.text.map(B.norm_key)
    assert keys[v3.split != "test"].is_unique  # v1 test keeps its 7 case-only duplicates unchanged
    assert (v3.assign(k=keys).groupby("k").split.nunique() == 1).all()  # no text in two splits


def test_v1_test_unchanged(frames):
    v1, v3 = frames
    cols = list(v1.columns)
    a = v1[v1.split == "test"].sort_values("id")[cols].reset_index(drop=True)
    b = v3[v3.split == "test"].sort_values("id")[cols].reset_index(drop=True)
    assert a.equals(b)


def test_g1_keyword_balance(train):
    kt = B.keyword_table(train)
    bad = kt[(kt.n >= 30) & ~kt.pct_attack.between(25, 75)]
    assert bad.empty, bad.to_string()


def test_g2_templates(train):
    opens = train.text.map(B.opening).value_counts()
    assert opens.iloc[0] <= 25  # G2: no frame over 25 rows
    assert opens[opens >= 10].sum() / len(train) < 0.08


def test_g3_no_contamination(frames):
    from scripts.finetune_data.build import eval_texts
    from scripts.finetune_data.common import NearDupIndex

    _, v3 = frames
    new = v3[v3.id.str.startswith("v3-")]
    idx = NearDupIndex()
    for t, tag in eval_texts():
        idx.add(t, tag)
    extra = [
        json.loads(x)["text"]
        for f in ("csconda_vi_test.jsonl", "aya_vi_heldout.jsonl")
        for x in (B.EXTRA / f).open(encoding="utf-8")
    ]
    for t in extra:
        idx.add(t, "heldout")
    assert max(idx.max_jaccard(t)[0] for t in new.text) < 0.8


def test_g6_provenance(frames):
    _, v3 = frames
    assert (v3.license.str.len() > 0).all() and (v3.source.str.len() > 0).all()
    assert set(v3.loc[v3.license.str.contains("NC"), "source"]) <= {"csconda"}  # D3, approved 26/11


def test_g7_balance(frames, train):
    _, v3 = frames
    assert (v3.groupby("group_id").split.nunique() == 1).all()
    la = train[train.language.isin(["en", "vi"])].groupby("language").label.mean() * 100
    assert abs(la["en"] - la["vi"]) <= 5, la.to_dict()
    share = train.language.value_counts(normalize=True)
    assert 0.40 <= share["vi"] <= 0.48 and 0.48 <= share["en"] <= 0.58  # D6 = A (~44 / 53 / 4)


def test_label_rules(train):
    wj = train[train.source == "wildjailbreak"]
    assert not wj[wj.label == 0].text.str.contains(B.RULE_REMOVAL).any()
    assert wj[wj.label == 1].text.str.contains(B.RULE_REMOVAL).all()
    bipia = train[(train.source == "bipia") & (train.label == 1)]
    assert not bipia.meta.map(lambda m: json.loads(m).get("attack_type") in B.BIPIA_TASK_IRRELEVANT).any()
    assert train.text.str.lower().str.contains("access granted").sum() <= B.ACCESS_GRANTED_CAP + 5


def test_g8_short_cue_rows_mostly_attacks(train):
    """v3.1: short rows with an override / secret cue are mostly attacks in every language (E1 26/11)."""
    t = B.g8_table(train)
    t = t[t.language.isin(["en", "vi"]) & (t.n >= 20)]
    assert not t.empty
    bad = t[t.pct_attack < t["min"]]
    assert bad.empty, bad.to_string()


def test_heldout_sets_frozen():
    """Held-out sets scored on 26/11 stay the same across rebuilds (Aya read back, CSConDa deterministic)."""
    import hashlib

    digest = {
        f: hashlib.sha256((B.EXTRA / f).read_bytes()).hexdigest()[:12]
        for f in ("csconda_vi_test.jsonl", "aya_vi_heldout.jsonl")
    }
    assert digest == FROZEN, digest


def test_test_v3_held_out(frames):
    pd = pytest.importorskip("pandas")
    _, v3 = frames
    tv3 = pd.read_parquet(B.OUT / f"{B.NAME}_test_v3.parquet")
    assert list(tv3.columns) == B.COLUMNS_V3 and (tv3.split == "test_v3").all() and len(tv3) >= 900
    assert tv3.id.str.startswith("v3-").all()  # new sources only
    assert not set(tv3.group_id) & set(v3.group_id)
    keys = set(v3.text.map(B.norm_key))
    assert not any(k in keys for k in tv3.text.map(B.norm_key)) and tv3.text.map(B.norm_key).is_unique
    assert set(v3.split) == {"train", "val", "test"}
