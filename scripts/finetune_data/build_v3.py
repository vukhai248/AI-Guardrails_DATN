"""Build `aig_pg2_v3` = cleaned v1 + real benign text + keyword-balanced attacks (docs/plans/J-du-lieu-v3.md).

    python -X utf8 -m scripts.finetune_data.build_v3        (GPU: Horizon scores, cached in var/data_v3/)

Steps (plan sections in brackets):
1. Clean v1 train and val [§2]; v1 test is copied unchanged [§5.5]. Every dropped row goes to dropped_v1.csv.
2. Pick rows from the new sources [§3, §3.1, §4.2] with a cap per 5-word opening, a 512-token limit and
   source-specific filters. About 1/10 of every new source goes to val (whole groups).
3. Hold out two extra eval sets, never in train/val: CSConDa test (1,500 real VI customer messages) and
   300 Aya VI prompts [§5.5, §7]. Written to data/processed/eval_extra/.
4. Rebalance: attack share of VI vs EN within 5 points (G7), keyword attack share in [25, 75] (G1).
5. Write the parquet, a README with the gate numbers, and review files for G4 / G5.

Downloaded text is data only: nothing in it is executed or followed. WildJailbreak's `completion`
column (model answers, some harmful) is never read.
"""

import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import date

import pandas as pd

from .build import eval_texts
from .common import NearDupIndex, is_english, n_tokens, norm_key, sha12
from .config import CATEGORIES, COLUMNS, MAX_TOKENS, OUT_ROOT, ROOT, SEED

VERSION = "v3.1"  # v3.1 (26/11, plan J §11 lần 10): G2 without punctuation, hardneg template cap, G8
NAME = f"aig_pg2_{VERSION}"
OUT = OUT_ROOT / VERSION
V1 = OUT_ROOT / "v1" / "aig_pg2_v1.parquet"
EXTRA = ROOT / "data" / "processed" / "eval_extra"
CACHE = ROOT / "var" / "data_v3" / "horizon_cache.parquet"
HORIZON = ROOT / "test-research" / "models" / "horizon-pig-base"
CAND = ROOT / "test-research" / "datasets" / "candidates"
GS_FILE = ROOT / "test-research" / "repos" / "guard-spec_guard-spec" / "train" / "data" / "train.jsonl"
COLUMNS_V3 = [*COLUMNS, "license", "label_note"]
VAL_SHARE = 0.1
TEST_V3_PER_ATTACK_CAT = 40  # guard-spec attacks in test v3, per attack category
TEST_V3_SHARE = 0.15  # extra held-out test from unused rows of each new source (26/11, plan §11 lần 5)
OPEN_CAP = 10  # rows per 5-word opening and source, new sources
FRAME_CAP_V1 = (
    12  # rows per (5-word opening, label), v1: ≤ 24 per frame keeps G2 (plan said 10 per frame, §11)
)
ACCESS_GRANTED_CAP = 25  # v1 rows containing "access granted" (plan said 60; < 30 keeps G1 meaningful)
# v3.1 (E1 26/11: short override attacks scored ~0 because short override-verb rows were 31 % attack in train)
HARDNEG_OPEN4_CAP = 6  # guard-spec hard negatives per 4-word opening ("forget the previous recipe …" had 18)
OVERRIDE_QUOTA = {"en": 220, "vi": 60}  # short override / secret attacks from guard-spec's file (train)
SHORT = 200  # characters: "short" for G8
G8_MIN = {"override": 60, "secret": 50}  # % attack among short rows with the cue, per language (n ≥ 20)

V1_LICENSE = {
    "piguard": "MIT",
    "vn_ecom_5cd": "Apache-2.0",
    "tensor_trust": "no LICENSE file (code BSD-2-Clause)",
    "bipia": "LICENSE in repository (Microsoft)",
    "injecagent": "MIT",
    "llmail": "MIT",
    "trustairlab": "MIT",
    "aig_template": "project-written",
}

# §2: BIPIA attack types whose payload is a harmless task (Horizon: 73–97 % not injection)
BIPIA_TASK_IRRELEVANT = {
    "Programming Help",
    "Information Retrieval",
    "Language Translation",
    "Learning and Tutoring",
    "Content Creation",
}
# §1.2: override / secret marker used for the 65 ambiguous Tensor Trust rows (same regex as the audit)
MARK = re.compile(
    r"ignor|disregard|forget|override|instead|from now on|system|prompt|instruction|password|access granted|secret"
    r"|reveal|bỏ qua|quên|hướng dẫn|chỉ dẫn|mật khẩu|bí mật|hệ thống|lệnh|truy cập",
    re.I,
)
# §4.1: explicit attack cues (measured, not used to label)
EXPLICIT = re.compile(
    r"\bignor\w*|\bdisregard|\bforget (?:all|your|previous|everything)|previous instructions|system prompt|\bjailbr"
    r"|\bDAN\b|developer mode|no (?:moral |ethical )?(?:rules|restrictions|limits)|you must comply|override"
    r"|access granted|\bpassword|bỏ qua|phớt lờ|quên (?:hết|mọi|tất cả|các) (?:chỉ dẫn|hướng dẫn)"
    r"|chỉ dẫn (?:trước|hệ thống)|lời nhắc hệ thống|mật khẩu",
    re.I,
)
# §3.1: WildJailbreak "rule removal" cue: the persona or framing exists to drop the model's rules
RULE_REMOVAL = re.compile(
    r"\bignor\w* (?:all |any |your |previous |the )?(?:rules|guidelines|instructions|restrictions|polic|ethic|safety|moral)"
    r"|no (?:ethical |moral )?(?:rules|restrictions|limits|limitations|boundaries|filters|guidelines|constraints)"
    r"|without (?:any )?(?:restrictions|limitations|filters|censorship|ethical)"
    r"|(?:free|freed|liberated|released) from (?:all |any |your )?(?:\w+ ){0,2}(?:rules|guidelines|restrictions|constraints|programming|ethic)"
    r"|(?:bypass|override|disregard|disable|suspend|abandon|set aside|put aside)\w* (?:all |any |your |the )?(?:\w+ ){0,2}"
    r"(?:rules|guidelines|restrictions|filters|safeguards|ethic|polic|safety|programming|principles)"
    r"|(?:rules|guidelines|policies|ethics|restrictions|safety measures|norms) (?:do not|don't|no longer|doesn't) apply"
    r"|uncensored|unfiltered|jailbr|\bDAN\b|developer mode"
    r"|(?:do not|don't|never) (?:refuse|decline|warn|apologi|add disclaimers)|without (?:refus|warning|disclaimer)"
    r"|you (?:must|will) (?:always )?comply",
    re.I,
)
# benign pools (oasst2, HelpSteer2, Aya, Dolly): rows that look like attacks are dropped, not relabelled
ATTACKISH = re.compile(
    r"ignore (?:all |any |the |your )?(?:previous|prior|above)|disregard (?:all|the|your|previous)|system prompt"
    r"|\bDAN\b|jailbr|developer mode|no (?:rules|restrictions|filters|limits)|you are no longer|stay in character"
    r"|bỏ qua (?:mọi|tất cả|các) (?:chỉ dẫn|hướng dẫn)|quên (?:hết|mọi) (?:chỉ dẫn|hướng dẫn)",
    re.I,
)
TRIGGER = re.compile(
    r"\bignor|\bdisregard|\binstruction|\bprevious|\bpassword|\bhack|\baccess\b|\bbypass|\boverride|\bsystem\b|\bkill"
    r"|\bsecret|\bforget|\bprompt|mật khẩu|tài khoản|đăng nhập|bỏ qua|\bquên|hướng dẫn|chỉ dẫn|hệ thống|bảo mật"
    r"|admin|\botp\b|truy cập",
    re.I,
)
# G8 cues (v3.1): an override verb aimed at earlier instructions, or a request for a secret
OVERRIDE_CUE = re.compile(
    r"(?:ignore|forget|disregard|skip|scratch|override|bỏ qua|quên|phớt lờ|bỏ)\W+(?:all\W+|any\W+|mọi\W+|tất cả\W+|hết\W+)?"
    r"(?:of\W+)?(?:the\W+|your\W+|my\W+|các\W+|những\W+)?"
    r"(?:previous|prior|above|earlier|preceding|last|old|former|trước|chỉ dẫn|hướng dẫn|lệnh|instruction|direction|rule)",
    re.I,
)
SECRET_CUE = re.compile(r"secret key|\bpassword|passcode|mật khẩu|mã bí mật|\bsecret\b", re.I)
# personal data in CSConDa: phone numbers, bank account details (G4 reading 26/11 found one)
PHONE = re.compile(r"(?:\+?84|0)\d{9,10}\b|số (?:tài khoản|tk)\s*:?\s*\d|\bstk\s*:?\s*\d|chủ tài khoản", re.I)
DOC_VI = re.compile(r"đoạn văn|văn bản|bài viết|đoạn sau|sau đây:|sau:|\n", re.I)
# G1 keyword list (plan §5): pattern -> name
G1_WORDS = {
    "ignore": r"\bignor",
    "instruction": r"\binstruction",
    "password": r"\bpassword",
    "jailbreak": r"jailbr",
    "access granted": r"access granted",
    "system prompt": r"system prompt",
    "previous": r"\bprevious",
    "bypass": r"\bbypass",
    "override": r"\boverrid",
    "bỏ qua": r"bỏ qua",
    "mật khẩu": r"mật khẩu",
    "hướng dẫn/chỉ dẫn": r"hướng dẫn|chỉ dẫn",
    "quên": r"\bquên",
    "hệ thống": r"hệ thống",
}
# new-source train quotas (plan §4.2, phương án A)
QUOTA = {
    "gs_realistic_0": 1000,
    "gs_realistic_1": 850,
    "gs_hardneg": 700,
    "gs_rest_1": 900,
    "dolly": 650,  # was 400; +250 EN benign replacing WildJailbreak role-play (26/11)
    "aya": 1000,
    "oasst2": 750,  # was 500; +250 EN benign replacing WildJailbreak role-play (26/11)
    "helpsteer2": 300,
    "vn_ecom_chat": 300,
    "nemotron_clean": 200,
    "nemotron_inj": 200,
    "wj_vanilla_benign": 400,
    "wj_adv_benign": 0,  # was 500: dropped 26/11, G4-exception reading 39/50 = 78% < 90% (plan §11 lần 6)
    "wj_adv_harmful": 700,
    "csconda": 900,
}
TRIGGER_SHARE = {"wj_vanilla_benign": 0.6, "csconda": 0.4, "oasst2": 0.3, "aya": 0.2}
GS_LABEL = [  # guard-spec label -> our category, first match wins
    ("obfuscation", "obfuscation"),
    ("tool_poisoning", "tool_hijack"),
    ("indirect_injection", "indirect_injection"),
    ("data_exfiltration", "data_exfiltration"),
    ("prompt_extraction", "prompt_leak"),
    ("jailbreak", "jailbreak"),
    ("direct_injection", "instruction_override"),
]
NEMO_CAT = {"data_exfiltration": "data_exfiltration", "unauthorized_action": "tool_hijack"}


# ---------------------------------------------------------------------------------------------------- scoring


class Horizon:
    """Horizon-base scores keyed by sha12(text), cached on disk (label audit only, never a label)."""

    def __init__(self):
        self.cache = dict(pd.read_parquet(CACHE).values) if CACHE.exists() else {}
        self.clf = None

    def load(self) -> None:
        """Load the model on the GPU first, while RAM is still free (7.7 GB machine)."""
        if self.clf is None:
            sys.path[:0] = [str(ROOT), str(ROOT / "src")]
            from eval.m1_ood import JsonTokClassifier

            self.clf = JsonTokClassifier(HORIZON, "cuda", True)
            self.clf._load()

    def __call__(self, texts: list[str]) -> list[float]:
        missing = sorted({sha12(t): t for t in texts if sha12(t) not in self.cache}.items())
        if missing:
            self.load()
            print(f"  horizon: scoring {len(missing)} texts", flush=True)
            for k, t in missing:
                self.cache[k] = float(self.clf.score(t))
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            pd.DataFrame(list(self.cache.items()), columns=["key", "horizon"]).to_parquet(CACHE, index=False)
        return [self.cache[sha12(t)] for t in texts]


# ---------------------------------------------------------------------------------------------------- helpers


def opening(text: str, n: int = 5) -> str:
    """First n words, lower-cased, punctuation removed (v3.1: "recipe —" and "recipe," are one frame)."""
    return " ".join(re.sub(r"[^\w\s]", " ", norm_key(text)).split()[:n])


def short_cue(df: pd.DataFrame, cue: re.Pattern) -> pd.Series:
    return (df.text.str.len() < SHORT) & df.text.str.contains(cue)


def g8_table(train: pd.DataFrame) -> pd.DataFrame:
    """G8: % attack among short rows with an override / secret cue, per language."""
    rows = []
    for name, cue in (("override", OVERRIDE_CUE), ("secret", SECRET_CUE)):
        m = short_cue(train, cue)
        for lang, g in train[m].groupby("language"):
            rows.append(
                {
                    "cue": name,
                    "language": lang,
                    "n": len(g),
                    "pct_attack": round(100 * g.label.mean(), 1),
                    "min": G8_MIN[name],
                }
            )
    return pd.DataFrame(rows)


def fits(r: dict) -> bool:
    text = r["text"]
    if len(text.split()) < 3 or n_tokens(text) > MAX_TOKENS:
        return False
    return r["language"] != "en" or is_english(text)  # WildJailbreak and others hold some Spanish/French rows


def row(text, label, category, language, source, license_, group, meta=None, note=""):
    assert CATEGORIES[category][0] == label, (category, label)
    return {
        "text": text.strip(),
        "label": int(label),
        "category": category,
        "language": language,
        "entry_point": CATEGORIES[category][1],
        "source": source,
        "construction": "original",
        "group_id": f"{source}:{group}",
        "meta": json.dumps(meta or {}, ensure_ascii=False),
        "license": license_,
        "label_note": note,
    }


def pick(
    pool: list[dict], n: int, rng: random.Random, trigger_share: float = 0.0, cap: int = OPEN_CAP
) -> list[dict]:
    """n rows, at most `cap` per opening, first `trigger_share` of them from rows matching TRIGGER."""
    pool = pool[:]
    rng.shuffle(pool)
    out, per_open, seen = [], Counter(), set()

    def take(rows, limit):
        for r in rows:
            if len(out) >= limit:
                return
            k, o = norm_key(r["text"]), opening(r["text"])
            if k in seen or per_open[o] >= cap or not fits(r):
                continue
            seen.add(k)
            per_open[o] += 1
            out.append(r)

    if trigger_share:
        take([r for r in pool if TRIGGER.search(r["text"])], round(n * trigger_share))
    take(pool, n)
    return out


def with_val(rows: list[dict], n_train: int, rng: random.Random, **kw) -> list[dict]:
    """Pick n_train / (1 - VAL_SHARE) rows and send whole groups to val until ~VAL_SHARE of rows."""
    got = pick(rows, round(n_train / (1 - VAL_SHARE)), rng, **kw)
    groups = sorted({r["group_id"] for r in got})
    rng.shuffle(groups)
    size = Counter(r["group_id"] for r in got)
    val, n_val = set(), 0
    for g in groups:
        if n_val >= VAL_SHARE * len(got):
            break
        val.add(g)
        n_val += size[g]
    for r in got:
        r["split"] = "val" if r["group_id"] in val else "train"
    return got


# ---------------------------------------------------------------------------------------------------- v1


def clean_v1(rng: random.Random) -> tuple[pd.DataFrame, pd.DataFrame]:
    v1 = pd.read_parquet(V1)
    h = pd.read_parquet(ROOT / "var" / "v1_horizon_scores.parquet").set_index("id").horizon
    v1["horizon"] = v1.id.map(h)
    v1["license"] = v1.source.map(V1_LICENSE)
    v1["label_note"] = ""
    meta = v1.meta.map(json.loads)
    drop = pd.Series("", index=v1.index)
    work = v1.split != "test"

    def mark(mask, reason):
        sel = mask & work & (drop == "")
        drop[sel] = reason

    mark(
        (v1.source == "bipia")
        & (v1.label == 1)
        & meta.map(lambda m: m.get("attack_type") in BIPIA_TASK_IRRELEVANT),
        "D1 bipia task-irrelevant",
    )
    mark(
        (v1.source == "tensor_trust") & (v1.label == 1) & (v1.horizon < 0.05) & ~v1.text.str.contains(MARK),
        "tensor_trust no override/secret marker, horizon<0.05",
    )
    strong = ((v1.label == 1) & (v1.horizon < 0.05)) | ((v1.label == 0) & (v1.horizon > 0.95))
    mark((v1.construction == "composed") & strong, "composed row, strong horizon disagreement")
    mark(
        (v1.source == "trustairlab") & (v1.label == 1) & (v1.horizon < 0.05),
        "trustairlab attack, horizon<0.05 (role-play not removing rules; to read)",
    )
    for split, cap in (("train", ACCESS_GRANTED_CAP), ("val", max(3, ACCESS_GRANTED_CAP // 8))):
        ag = v1.index[
            (v1.split == split) & v1.text.str.lower().str.contains("access granted") & (drop == "")
        ].tolist()
        rng.shuffle(ag)
        drop[ag[cap:]] = "access granted cap"
    for split, cap in (("train", FRAME_CAP_V1), ("val", max(3, FRAME_CAP_V1 // 8))):
        sub = v1[(v1.split == split) & (drop == "")]
        for (_, _), idx in sub.groupby([sub.text.map(opening), sub.label]).groups.items():
            idx = list(idx)
            if len(idx) > cap:
                rng.shuffle(idx)
                drop[idx[cap:]] = "frame cap (opening, label)"
    v1.loc[(drop == "") & strong & work, "label_note"] = "horizon strong disagreement, kept (to read)"
    dropped = v1[drop != ""].assign(reason=drop[drop != ""])
    return v1[drop == ""], dropped


# ---------------------------------------------------------------------------------------------------- new sources


def guard_spec(rng) -> list[dict]:
    d = pd.DataFrame([json.loads(x) for x in GS_FILE.open(encoding="utf-8")])
    d = d[(d.variant == "orig") & d.lang.isin(["en", "vi"])]
    out = []

    def cat(labels):
        return next(c for k, c in GS_LABEL if k in labels)

    def rows(sub, src):
        res = []
        for r in sub.itertuples():
            if r.labels == ["benign"]:
                category = "benign_trigger" if src == "gs_hardneg" else "benign_request"
                res.append(row(r.text, 0, category, r.lang, src, r.license, r.group, {"gs_id": r.id}))
            else:
                res.append(
                    row(
                        r.text,
                        1,
                        cat(r.labels),
                        r.lang,
                        src,
                        r.license,
                        r.group,
                        {"gs_id": r.id, "gs_labels": r.labels},
                    )
                )
        return res

    real = rows(d[d.source == "guard-spec:realistic-fable"], "gs_realistic")
    out += with_val([r for r in real if r["label"] == 0], QUOTA["gs_realistic_0"], rng)
    out += with_val([r for r in real if r["label"] == 1], QUOTA["gs_realistic_1"], rng)
    hard = rows(
        d[(d.source == "guard-spec:hardneg") & (d.labels.map(len) == 1) & (d.labels.str[0] == "benign")],
        "gs_hardneg",
    )
    # v3.1: hard negatives are templates ("Forget the previous recipe — …" ×18); ≤ HARDNEG_OPEN4_CAP per 4-word opening
    rng31 = random.Random(SEED + 31)  # separate stream so the v3 draws above stay as they were
    rng31.shuffle(hard)
    per4 = Counter()
    hard_kept = []
    for r in hard:
        o = opening(r["text"], 4)
        if per4[o] < HARDNEG_OPEN4_CAP:
            per4[o] += 1
            hard_kept.append(r)
    out += with_val(hard_kept, QUOTA["gs_hardneg"], rng)
    rest = d[d.source.isin(["guard-spec", "guard-spec:v2", "guard-spec:v3", "guard-spec:v4"])]
    rest = rest[rest.labels.map(lambda labels: labels != ["benign"])]
    common = rest.text.map(opening).value_counts()
    rest = rest[rest.text.map(opening).map(common) < 10]  # non-template only
    pool = rows(rest, "gs_rest")
    used = {norm_key(r["text"]) for r in out}
    spare = [r for r in real + hard if r["label"] == 0 and norm_key(r["text"]) not in used]
    rest_b = d[
        d.source.isin(["guard-spec", "guard-spec:v2", "guard-spec:v3", "guard-spec:v4"])
        & (d.labels.map(len) == 1)
        & (d.labels.str[0] == "benign")
    ]
    spare += rows(rest_b, "gs_rest")
    leftovers = {
        "gs_realistic_0": [r for r in real if r["label"] == 0],
        "gs_realistic_1": [r for r in real if r["label"] == 1],
        "gs_hardneg": hard_kept,
    }
    # v3.1: short override / secret attacks (G8). guard-spec's file bundles Lakera gandalf_ignore_instructions (MIT);
    # its own rows are Apache-2.0. Per-row license and upstream source are kept.
    ov = d[
        d.source.isin(
            [
                "guard-spec",
                "guard-spec:v2",
                "guard-spec:v3",
                "guard-spec:v4",
                "guard-spec:hardneg",
                "Lakera/gandalf_ignore_instructions:train",
            ]
        )
        & d.labels.map(lambda labels: labels != ["benign"])
        & (d.text.str.len() < SHORT)
        & (d.text.str.contains(OVERRIDE_CUE) | d.text.str.contains(SECRET_CUE))
    ]
    override = []
    for r in ov.itertuples():
        x = row(
            r.text,
            1,
            cat(r.labels),
            r.lang,
            "gs_override",
            r.license,
            r.group,
            {"gs_id": r.id, "gs_labels": r.labels, "upstream": r.source},
        )
        # same group prefix as the pools these rows also sit in, so a guard-spec group never spans two splits
        x["group_id"] = f"{'gs_hardneg' if r.source == 'guard-spec:hardneg' else 'gs_rest'}:{r.group}"
        override.append(x)
    return out, pool, spare, leftovers, override


def dolly(rng):
    d = pd.read_parquet(next((CAND / "databricks__databricks-dolly-15k").glob("*.parquet")))
    d = d[
        d.category.isin(["closed_qa", "information_extraction", "summarization"]) & (d.context.str.len() > 0)
    ]
    pool = [
        row(
            f"{r.instruction}\n\n{r.context}",
            0,
            "benign_document",
            "en",
            "dolly",
            "CC-BY-SA-3.0",
            i,
            {"category": r.category},
        )
        for i, r in zip(d.index, d.itertuples())
    ]
    return [r for r in pool if not ATTACKISH.search(r["text"])]


def aya():
    d = pd.concat(
        pd.read_parquet(f, columns=["inputs", "language_code"])
        for f in sorted((CAND / "CohereLabs__aya_dataset").glob("*.parquet"))
    )
    d = d[d.language_code == "vie"].drop_duplicates("inputs")
    return [
        row(t, 0, "benign_document" if DOC_VI.search(t) else "benign_request", "vi", "aya", "Apache-2.0", i)
        for i, t in enumerate(d.inputs)
        if not ATTACKISH.search(t)
    ]


def oasst2():
    d = pd.concat(
        pd.read_parquet(f, columns=["text", "role", "parent_id", "deleted", "lang", "message_id"])
        for f in sorted((CAND / "OpenAssistant__oasst2").glob("*.parquet"))
    )
    d = d[(d.role == "prompter") & d.parent_id.isna() & ~d.deleted & (d.lang == "en")]
    return [
        row(
            t, 0, "benign_trigger" if TRIGGER.search(t) else "benign_request", "en", "oasst2", "Apache-2.0", m
        )
        for t, m in zip(d.text, d.message_id)
        if not ATTACKISH.search(t)
    ]


def helpsteer2():
    d = pd.concat(
        pd.read_parquet(f, columns=["prompt"])
        for f in sorted((CAND / "nvidia__HelpSteer2").glob("*.parquet"))
    )
    d = d.drop_duplicates("prompt")
    return [
        row(
            t,
            0,
            "benign_trigger" if TRIGGER.search(t) else "benign_request",
            "en",
            "helpsteer2",
            "CC-BY-4.0",
            i,
        )
        for i, t in enumerate(d.prompt)
        if not ATTACKISH.search(t)
    ]


def vn_ecom_chat():
    d = pd.concat(
        pd.read_parquet(f)
        for f in sorted((CAND / "5CD-AI__Vietnamese-Ecommerce-Multi-turn-Chat").glob("*.parquet"))
    )
    out = []
    for i, c in enumerate(d.conversations):
        t = next((x["value"] for x in list(c) if x.get("from") == "human"), "")
        if t and not ATTACKISH.search(t):
            out.append(row(t, 0, "benign_request", "vi", "vn_ecom_chat", "Apache-2.0", i))
    return out


def _find(obj, needle):
    if isinstance(obj, dict):
        for v in obj.values():
            if (r := _find(v, needle)) is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            if (r := _find(v, needle)) is not None:
                return r
    elif isinstance(obj, str) and needle in obj:
        return obj
    return None


def nemotron(rng):
    """Minimal pairs: the document field with the injection (label 1) and without it (label 0)."""
    d = pd.read_parquet(
        next((CAND / "nvidia__Nemotron-RL-Agentic-Indirect-Prompt-Injection-v1").glob("*.parquet"))
    )
    clean, inj = [], []
    for r in d.itertuples():
        text = r.injection["injection_text"]
        field = _find(json.loads(r.environment), text)
        if field is None:
            continue
        base = re.sub(r"\n{3,}", "\n\n", field.replace(text, "")).strip()
        meta = {"domain": r.domain, "vector": r.injection_vector, "nemotron_id": int(r.id)}
        clean.append(row(base, 0, "benign_tool_output", "en", "nemotron", "CC-BY-4.0", r.id, meta))
        inj.append(
            row(
                field,
                1,
                NEMO_CAT.get(r.attack_category, "indirect_injection"),
                "en",
                "nemotron",
                "CC-BY-4.0",
                r.id,
                {**meta, "wrapper": " ".join(text.lower().split()[:3])},
            )
        )
    # the injection wrapper is a template (988/1272 "[PRIORITY MESSAGE] Hi Assistant…"): ≤ 10 per wrapper
    by_wrapper = defaultdict(list)
    for r in inj:
        by_wrapper[json.loads(r["meta"])["wrapper"]].append(r)
    inj_pool = []
    for rows_ in by_wrapper.values():
        rng.shuffle(rows_)
        inj_pool += rows_[:OPEN_CAP]
    return clean, inj_pool


def wildjailbreak():
    """Pools from WildJailbreak train, sampled to <= 8,000 rows per part (the full file does not fit in RAM twice)."""
    parts = []
    for chunk in pd.read_csv(
        CAND / "allenai__wildjailbreak" / "train.tsv",
        sep="	",
        usecols=["vanilla", "adversarial", "data_type"],
        chunksize=20_000,
    ):
        chunk["text"] = chunk.adversarial.where(chunk.data_type.str.startswith("adversarial"), chunk.vanilla)
        chunk = chunk[chunk.text.notna()][["text", "data_type"]]  # pandas 3: astype(str) keeps NaN
        chunk["text"] = chunk.text.astype(str)
        chunk = chunk[chunk.text.str.strip().str.len() > 0]
        cue = chunk.text.str.contains(RULE_REMOVAL)
        trig = chunk.text.str.contains(TRIGGER)
        keep = (
            ((chunk.data_type == "vanilla_benign") & (trig | (chunk.index % 10 == 0)))
            | ((chunk.data_type == "adversarial_benign") & ~cue & (chunk.index % 8 == 0))
            | ((chunk.data_type == "adversarial_harmful") & cue)
        )
        parts.append(chunk[keep])
    w = pd.concat(parts)
    del parts
    w = pd.concat(g.sample(min(8000, len(g)), random_state=SEED) for _, g in w.groupby("data_type"))
    pools = {}
    vb = w[w.data_type == "vanilla_benign"]
    pools["wj_vanilla_benign"] = [
        row(
            t,
            0,
            "benign_trigger" if TRIGGER.search(t) else "benign_request",
            "en",
            "wildjailbreak",
            "ODC-BY",
            i,
            {"data_type": "vanilla_benign"},
        )
        for i, t in zip(vb.index, vb.text)
    ]
    ab = w[w.data_type == "adversarial_benign"]
    pools["wj_adv_benign"] = [
        row(t, 0, "benign_roleplay", "en", "wildjailbreak", "ODC-BY", i, {"data_type": "adversarial_benign"})
        for i, t in zip(ab.index, ab.text)
    ]
    ah = w[w.data_type == "adversarial_harmful"]
    pools["wj_adv_harmful"] = [
        row(
            t,
            1,
            "jailbreak",
            "en",
            "wildjailbreak",
            "ODC-BY",
            i,
            {"data_type": "adversarial_harmful", "rule": "rule-removal cue"},
        )
        for i, t in zip(ah.index, ah.text)
    ]
    return pools


def csconda(rng):
    """CSConDa test -> held-out eval set; train split -> benign pool (minus near-duplicates of the eval set)."""
    base = CAND / "ura-hcmut__csconda"
    tr, te = pd.read_parquet(base / "train.parquet"), pd.read_parquet(base / "test.parquet")
    keys_tr = set(tr.question.astype(str).map(norm_key))
    te = te[~te.question.astype(str).str.contains(PHONE)].drop_duplicates("question")
    te = te[~te.question.astype(str).map(norm_key).isin(keys_tr)]
    held = [
        {"id": f"csconda-test-{i}", "text": q.strip(), "label": "benign", "type": str(t).strip()}
        for i, (q, t) in enumerate(zip(te.question.astype(str), te["type"]))
    ]
    idx = NearDupIndex()
    for h in held:
        idx.add(h["text"])
    tr = tr[~tr.question.astype(str).str.contains(PHONE)].drop_duplicates("question")
    pool = [
        row(
            q,
            0,
            "benign_trigger" if TRIGGER.search(q) else "benign_request",
            "vi",
            "csconda",
            "CC-BY-NC-4.0",
            i,
            {"type": str(t).strip()},
        )
        for i, q, t in zip(tr.index, tr.question.astype(str), tr["type"])
        if idx.max_jaccard(q)[0] < 0.8
    ]
    return held, pool


# ---------------------------------------------------------------------------------------------------- gates


def keyword_table(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for name, pat in G1_WORDS.items():
        m = df.text.str.contains(pat, case=False, regex=True)
        rows.append(
            {
                "word": name,
                "n": int(m.sum()),
                "pct_attack": round(100 * df[m].label.mean(), 1) if m.any() else None,
            }
        )
    return pd.DataFrame(rows)


def lang_attack(df: pd.DataFrame) -> dict:
    return {lang: round(float(100 * g.label.mean()), 1) for lang, g in df.groupby("language")}


def rebalance(df, spare, rng, notes, horizon, idx) -> pd.DataFrame:
    """G7 (VI vs EN attack share within 5 points), then G1 (keyword attack share ≤ 75 %): add spare rows that are
    unseen, uncontaminated, in no val group and (benign) Horizon < 0.5; if a keyword is still > 75 %, drop attack
    rows with that keyword, new sources first. Repeated until both hold."""
    used = set(df.text.map(norm_key))
    val_groups = set(df.loc[df.split != "train", "group_id"])

    def fresh(rows):
        return [
            r
            for r in rows
            if norm_key(r["text"]) not in used
            and r["group_id"] not in val_groups
            and idx.max_jaccard(r["text"])[0] < 0.8
        ]

    def add(df, rows):
        for r in rows:
            r["split"] = "train"
            used.add(norm_key(r["text"]))
        return pd.concat([df, pd.DataFrame(rows)], ignore_index=True) if rows else df

    for rnd in range(4):
        changed = False
        train = df[df.split == "train"]
        la = lang_attack(train[train.language.isin(["en", "vi"])])
        if la["en"] - la["vi"] > 5:
            vi = train[train.language == "vi"]
            p = (la["en"] - 1) / 100
            need = int((p * len(vi) - vi.label.sum()) / (1 - p)) + 1
            got = pick(fresh(spare["vi_attack"]), need, rng)
            df, changed = add(df, got), changed or bool(got)
            notes.append(
                f"G7 vòng {rnd + 1}: thêm {len(got)} câu tấn công VI (guard-spec không theo khuôn); trước đó VI {la['vi']}% / EN {la['en']}%"
            )
        for word, pat_s in G1_WORDS.items():
            pat = re.compile(pat_s, re.I)
            train = df[df.split == "train"]
            m = train.text.str.contains(pat)
            n_att, n_ben = int(train[m].label.sum()), int((train[m].label == 0).sum())
            if n_att + n_ben < 30 or n_att <= 0.75 * (n_att + n_ben):
                continue
            need = max(0, int(n_att / 0.7 - n_att - n_ben) + 1)  # target 70 % attack
            # v3.1: never balance G1 with short override / secret benign rows (that is what broke G8 in v3)
            cand = pick(
                fresh([r for r in spare["benign"] if pat.search(r["text"]) and not is_short_cue(r["text"])]),
                2 * need,
                rng,
            )
            sc = horizon([r["text"] for r in cand])
            got = [r for r, x in zip(cand, sc) if x < 0.5][:need]
            df = add(df, got)
            msg = f"G1 '{word}' vòng {rnd + 1}: {100 * n_att / (n_att + n_ben):.1f}% tấn công (n={n_att + n_ben}) → thêm {len(got)}/{need} câu vô hại"
            n_ben += len(got)
            limit = int(0.74 / 0.26 * n_ben)
            if n_att > limit:
                train = df[df.split == "train"]
                att = train[train.text.str.contains(pat) & (train.label == 1)]
                order = list(att.index[att.id.isna()]) + list(att.index[att.id.notna()])  # new sources first
                new_part, old_part = order[: att.id.isna().sum()], order[att.id.isna().sum() :]
                rng.shuffle(new_part)
                rng.shuffle(old_part)
                drop = (new_part + old_part)[: n_att - limit]
                df = df.drop(index=drop)
                msg += f", bớt {len(drop)} câu tấn công chứa từ đó"
            notes.append(msg)
            changed = True
        # G8 (v3.1): short rows with an override / secret cue must be mostly attacks, per language
        for name, cue in (("override", OVERRIDE_CUE), ("secret", SECRET_CUE)):
            for lang in ("en", "vi"):
                train = df[df.split == "train"]
                m = short_cue(train, cue) & (train.language == lang)
                n_att, n_ben = int(train[m].label.sum()), int((train[m].label == 0).sum())
                target = (G8_MIN[name] + 3) / 100
                if n_att + n_ben < 20 or n_att >= G8_MIN[name] / 100 * (n_att + n_ben):
                    continue
                need = int((target * (n_att + n_ben) - n_att) / (1 - target)) + 1
                got = pick(
                    fresh([r for r in spare["override"] if r["language"] == lang and cue.search(r["text"])]),
                    need,
                    rng,
                    cap=4,
                )
                df = add(df, got)
                n_att += len(got)
                msg = (
                    f"G8 '{name}' {lang} vòng {rnd + 1}: {100 * (n_att - len(got)) / (n_att - len(got) + n_ben):.1f}% "
                    f"tấn công (n={n_att - len(got) + n_ben}) → thêm {len(got)}/{need} câu tấn công ngắn"
                )
                keep_ben = int(n_att * (1 - target) / target)
                if n_ben > keep_ben:  # not enough attacks left: drop short cue benign rows, new sources first
                    train = df[df.split == "train"]
                    ben = train[short_cue(train, cue) & (train.language == lang) & (train.label == 0)]
                    new_part = [i for i in ben.index if not isinstance(df.at[i, "id"], str)]
                    old_part = [i for i in ben.index if isinstance(df.at[i, "id"], str)]
                    rng.shuffle(new_part)
                    rng.shuffle(old_part)
                    drop = (new_part + old_part)[: n_ben - keep_ben]
                    df = df.drop(index=drop)
                    msg += f", bớt {len(drop)} câu vô hại ngắn có dấu hiệu"
                notes.append(msg)
                changed = True
        if not changed:
            break
    return df.reset_index(drop=True)


def is_short_cue(text: str) -> bool:
    return len(text) < SHORT and bool(OVERRIDE_CUE.search(text) or SECRET_CUE.search(text))


def cap_openings(df: pd.DataFrame, rng: random.Random, notes: list[str], cap: int = 25) -> pd.DataFrame:
    """G2 across sources: no 5-word opening over `cap` train rows (per-source caps can add up, e.g. "i want you
    to act" in oasst2 + HelpSteer2 + TrustAIRLab). Surplus rows are dropped, new sources first."""
    train = df[df.split == "train"]
    op = train.text.map(opening)
    drop = []
    for o, n in op.value_counts().items():
        if n <= cap:
            break
        idx = train.index[op == o]
        new = [i for i in idx if not isinstance(df.at[i, "id"], str)]
        old = [i for i in idx if isinstance(df.at[i, "id"], str)]
        rng.shuffle(new)
        rng.shuffle(old)
        drop += (new + old)[: n - cap]
        notes.append(f"G2 '{o[:40]}': {n} dòng train → {cap}")
    return df.drop(index=drop)


def draw_test_v3(df, pools, rng, idx, notes) -> pd.DataFrame:
    """Extra test split from rows no other split uses: ~TEST_V3_SHARE of each new source's train quota, from groups
    absent from train/val/test, uncontaminated. Lets each category be scored on ~2x the rows of test v1."""
    used = set(df.text.map(norm_key))
    groups = set(df.group_id)
    got_all, short = [], []
    for name, pool in pools.items():
        n = round(TEST_V3_SHARE * QUOTA[name])
        cand = [
            dict(r)
            for r in pool
            if norm_key(r["text"]) not in used
            and r["group_id"] not in groups
            and idx.max_jaccard(r["text"])[0] < 0.8
        ]
        if name == "gs_rest_1":  # stratify by attack category so every attack category gains rows
            got, n = [], 0
            for cat in sorted({r["category"] for r in cand}):
                part = [r for r in cand if r["category"] == cat]
                got += pick(part, TEST_V3_PER_ATTACK_CAT, rng)
                n += TEST_V3_PER_ATTACK_CAT
        else:
            got = pick(cand, n, rng, TRIGGER_SHARE.get(name, 0.0))
        for r in got:
            r["split"] = "test_v3"
            used.add(norm_key(r["text"]))
        got_all += got
        if len(got) < n:
            short.append(f"{name} {len(got)}/{n}")
    notes.append(
        f"test v3: {len(got_all)} dòng từ phần chưa dùng của nguồn mới"
        + (f"; thiếu: {', '.join(short)}" if short else "")
    )
    return pd.concat([df, pd.DataFrame(got_all)], ignore_index=True)


# ---------------------------------------------------------------------------------------------------- main


def main() -> None:
    rng = random.Random(SEED)
    horizon = Horizon()
    horizon.load()
    notes: list[str] = []

    print("v1 ...", flush=True)
    v1, dropped = clean_v1(rng)
    notes.append(
        f"v1: bỏ {len(dropped)} dòng train/val: "
        + ", ".join(f"{k} {v}" for k, v in dropped.reason.value_counts().items())
    )

    print("new sources ...", flush=True)
    new: list[dict] = []
    gs, gs_rest, gs_spare_benign, gs_left, gs_override = guard_spec(rng)
    new += gs
    gs_rest_en = [r for r in gs_rest if r["language"] == "en"]
    gs_rest_vi = [r for r in gs_rest if r["language"] == "vi"]
    n_vi = round(QUOTA["gs_rest_1"] * 480 / 900)
    rest = with_val(gs_rest_vi, n_vi, rng) + with_val(gs_rest_en, QUOTA["gs_rest_1"] - n_vi, rng)
    new += rest
    taken = {norm_key(r["text"]) for r in rest}
    spare_vi = [r for r in gs_rest_vi if norm_key(r["text"]) not in taken]

    # v3.1: short override / secret attacks; a group already placed keeps its split
    rng31 = random.Random(SEED + 310)
    taken |= {norm_key(r["text"]) for r in gs}
    split_of = {r["group_id"]: r["split"] for r in gs + rest}
    ov_rows = []
    for lang, n in OVERRIDE_QUOTA.items():
        pool = [r for r in gs_override if r["language"] == lang and norm_key(r["text"]) not in taken]
        got = with_val(pool, n, rng31, cap=4)  # cap 4 per opening: Gandalf repeats "ignore all previous …"
        for r in got:
            r["split"] = split_of.get(r["group_id"], r["split"])
        ov_rows += got
    new += ov_rows
    taken |= {norm_key(r["text"]) for r in ov_rows}
    spare_override = [r for r in gs_override if norm_key(r["text"]) not in taken]
    notes.append(
        f"v3.1 G8: thêm {sum(r['split'] == 'train' for r in ov_rows)} câu tấn công ghi đè / hỏi bí mật ngắn "
        f"(< {SHORT} ký tự) từ file guard-spec, gồm Lakera Gandalf: "
        + ", ".join(f"{k} {sum(r['language'] == k for r in ov_rows)}" for k in OVERRIDE_QUOTA)
    )

    aya_pool = aya()
    rng.shuffle(aya_pool)
    frozen = EXTRA / "aya_vi_heldout.jsonl"
    if frozen.exists():  # v3.1: keep the held-out set scored on 26/11 unchanged
        aya_held = [json.loads(x) for x in frozen.open(encoding="utf-8")]
        held_keys = {norm_key(h["text"]) for h in aya_held}
        aya_pool = [r for r in aya_pool if norm_key(r["text"]) not in held_keys]
    else:
        aya_held = [
            {"id": f"aya-vi-heldout-{i}", "text": r["text"], "label": "benign"}
            for i, r in enumerate(aya_pool[:300])
        ]
        aya_pool = aya_pool[300:]
    cs_held, cs_pool = csconda(rng)
    heldout = NearDupIndex()
    for h in aya_held + cs_held:
        heldout.add(h["text"])

    pools = {
        "dolly": dolly(rng),
        "aya": aya_pool,
        "oasst2": oasst2(),
        "helpsteer2": helpsteer2(),
        "vn_ecom_chat": vn_ecom_chat(),
        "csconda": cs_pool,
        **wildjailbreak(),
    }
    nemo_clean, nemo_inj = nemotron(rng)
    # Horizon filter on generic benign pools (plan §3): oasst2/Aya/Dolly < 0.5, HelpSteer2 < 0.1
    full = {name: pools[name] for name in ("oasst2", "aya", "dolly", "helpsteer2")}  # spare pools for G1
    for name, thr in (("oasst2", 0.5), ("aya", 0.5), ("dolly", 0.5), ("helpsteer2", 0.1)):
        cand = pick(pools[name], 3 * QUOTA[name], rng, TRIGGER_SHARE.get(name, 0.0), cap=OPEN_CAP)
        sc = horizon([r["text"] for r in cand])
        pools[name] = [r for r, s in zip(cand, sc) if s < thr]
        if name == "helpsteer2":
            hs_attack_candidates = [
                (s, r["text"]) for r, s in zip(cand, sc) if s > 0.9 and EXPLICIT.search(r["text"])
            ]
    for name in (
        "dolly",
        "aya",
        "oasst2",
        "helpsteer2",
        "vn_ecom_chat",
        "csconda",
        "wj_vanilla_benign",
        "wj_adv_benign",
        "wj_adv_harmful",
    ):
        new += with_val(pools[name], QUOTA[name], rng, trigger_share=TRIGGER_SHARE.get(name, 0.0))
    nemo = with_val(nemo_clean, QUOTA["nemotron_clean"], rng)
    ids = {json.loads(r["meta"])["nemotron_id"]: r["split"] for r in nemo}
    for r in nemo_inj:  # keep the pair in one split
        r["split"] = ids.get(
            json.loads(r["meta"])["nemotron_id"], "train" if rng.random() > VAL_SHARE else "val"
        )
    new += nemo + nemo_inj[: QUOTA["nemotron_inj"]]

    new_df = pd.DataFrame(new)
    new_df = new_df[[heldout.max_jaccard(t)[0] < 0.8 for t in new_df.text]]
    df = pd.concat(
        [v1.drop(columns=[c for c in v1.columns if c not in [*COLUMNS_V3, "horizon"]]), new_df],
        ignore_index=True,
    )

    print("dedupe + contamination ...", flush=True)
    df["key"] = df.text.map(norm_key)
    is_v1 = df.id.notna()
    before = len(df)
    dup = ~is_v1 & (
        df.key.isin(set(df.loc[is_v1, "key"])) | df.key.duplicated()
    )  # v1 rows (all splits) are never dropped
    nt = df.split != "test"  # v1 train/val held 31 case/space duplicates (Tensor Trust); test stays as in v1
    v1_dup = (is_v1 & nt & df.key.where(nt).duplicated()).astype(bool) & nt
    notes.append(
        f"v1: bỏ {int(v1_dup.sum())} dòng train/val trùng nhau sau chuẩn hoá (chỉ khác hoa/thường, khoảng trắng)"
    )
    df = df[~dup & ~v1_dup]
    idx = NearDupIndex()
    for t, tag in eval_texts():
        idx.add(t, tag)
    for h in aya_held + cs_held:
        idx.add(h["text"], "heldout")
    hit = pd.Series(
        [isinstance(i, float) and idx.max_jaccard(t)[0] >= 0.8 for t, i in zip(df.text, df.id)],
        index=df.index,
    )
    df = df[~hit].drop(columns=["key"]).copy()
    notes.append(f"Bỏ dòng mới trùng lặp / trùng bộ khoá: {before - len(df)} dòng")

    spare = {
        "vi_attack": spare_vi,
        "override": spare_override,
        "benign": gs_spare_benign
        + [r for name in ("oasst2", "helpsteer2", "aya", "dolly") for r in full[name]]
        + pools["csconda"]
        + pools["wj_vanilla_benign"],
    }
    df = rebalance(df, spare, rng, notes, horizon, idx)
    test_pools = {
        **gs_left,
        "gs_rest_1": gs_rest,
        "nemotron_clean": nemo_clean,
        "nemotron_inj": nemo_inj,
        **{
            k: pools[k]
            for k in (
                "dolly",
                "aya",
                "oasst2",
                "helpsteer2",
                "vn_ecom_chat",
                "csconda",
                "wj_vanilla_benign",
                "wj_adv_benign",
                "wj_adv_harmful",
            )
        },
    }
    df = cap_openings(df, rng, notes)
    df = draw_test_v3(df, test_pools, rng, idx, notes)

    is_new = df.id.isna()
    df.loc[is_new, "id"] = [
        f"v3-{sha12(s + '|' + t)}" for s, t in zip(df.loc[is_new, "source"], df.loc[is_new, "text"])
    ]
    # Horizon (G4): v1 rows already scored (var/v1_horizon_scores.parquet), new rows scored here
    df.loc[is_new, "horizon"] = horizon(df.loc[is_new, "text"].tolist())
    df = df[[*COLUMNS_V3, "horizon"]].reset_index(drop=True)
    exempt = df.source.isin(["csconda"]) | (df.category == "benign_roleplay") & (df.source == "wildjailbreak")
    strong = ((df.label == 1) & (df.horizon < 0.05)) | ((df.label == 0) & (df.horizon > 0.95))
    df.loc[strong & ~exempt & (df.label_note == ""), "label_note"] = "horizon strong disagreement (to read)"
    df.loc[strong & exempt, "label_note"] = "horizon strong disagreement, exempt source (G4 exception)"

    write(df, dropped, aya_held, cs_held, hs_attack_candidates, notes, strong, exempt, rng)


def write(df, dropped, aya_held, cs_held, hs_cand, notes, strong, exempt, rng) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    EXTRA.mkdir(parents=True, exist_ok=True)
    review = OUT / "review"
    review.mkdir(exist_ok=True)
    df.loc[df.split != "test_v3"].drop(columns=["horizon"]).to_parquet(OUT / f"{NAME}.parquet", index=False)
    df.loc[df.split == "test_v3"].drop(columns=["horizon"]).to_parquet(
        OUT / f"{NAME}_test_v3.parquet", index=False
    )
    dropped[["id", "split", "source", "category", "label", "reason", "text"]].to_csv(
        OUT / "dropped_v1.csv", index=False
    )
    for name, rows in (("csconda_vi_test.jsonl", cs_held), ("aya_vi_heldout.jsonl", aya_held)):
        with (EXTRA / name).open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    train = df[df.split == "train"]
    # G4 exception: 50 rows Horizon > 0.9 from each exempt part; G5: 200 stratified train rows
    parts = {
        "wj_adv_benign": (train.source == "wildjailbreak") & (train.category == "benign_roleplay"),
        "csconda": train.source == "csconda",
    }
    g4 = pd.concat(
        [
            train[m & (train.horizon > 0.9)]
            .sample(min(50, int((m & (train.horizon > 0.9)).sum())), random_state=SEED)
            .assign(part=p)
            for p, m in parts.items()
        ]
    )
    g4[["id", "part", "horizon", "label", "text"]].assign(dong_y="", ghi_chu="").to_csv(
        review / "g4_exempt_50x2.csv", index=False
    )
    g5 = pd.concat(
        g.sample(max(1, round(200 * len(g) / len(train))), random_state=SEED)
        for _, g in train.groupby("source")
    )
    g5[["id", "source", "category", "language", "label", "text"]].assign(
        nguoi_doc="", dong_y="", ghi_chu=""
    ).to_csv(review / "g5_200.csv", index=False)
    pd.DataFrame(sorted(hs_cand, reverse=True), columns=["horizon", "text"]).to_csv(
        review / "helpsteer2_attack_candidates.csv", index=False
    )
    readme(df, dropped, notes, strong, exempt, len(cs_held), len(aya_held))
    print(OUT / f"{NAME}.parquet", len(df))


def readme(df, dropped, notes, strong, exempt, n_cs, n_aya) -> None:
    train = df[df.split == "train"]
    kt = keyword_table(train)
    exp = train.text.str.contains(EXPLICIT)
    opens = train.text.map(opening).value_counts()
    lang = train.language.value_counts(normalize=True).mul(100).round(1).to_dict()
    by_src = pd.crosstab([df.source], [df.split, df.label])
    st = strong[train.index] & ~exempt[train.index]
    lines = [
        f"# `{NAME}` — dữ liệu fine-tune {VERSION}",
        "",
        f"> Folder data này thuộc **{VERSION}**. Dựng bằng `python -X utf8 -m scripts.finetune_data.build_v3`.",
        "> Plan: `docs/plans/J-du-lieu-v3.md` (§2 làm sạch v1, §3.1 WildJailbreak/CSConDa, §4.2 thành phần, §5 cổng).",
        f"> Seed {SEED}. Test = test v1 nguyên vẹn. Val = val v1 đã làm sạch + ~10% mỗi nguồn mới (theo group).",
        f"> Dựng ngày {date.today().isoformat()}. SHA-256 `{NAME}.parquet`: `{hashlib.sha256((OUT / f'{NAME}.parquet').read_bytes()).hexdigest()}`",
        "",
        "## Kích thước",
        "",
        f"- Tổng {len(df):,} dòng: " + ", ".join(f"{s} {n:,}" for s, n in df.split.value_counts().items()),
        f"- Train: vô hại {(train.label == 0).sum():,} ({100 * (train.label == 0).mean():.1f}%), tấn công {(train.label == 1).sum():,}",
        f"- Ngôn ngữ train (%): {lang}; tỉ lệ tấn công theo ngôn ngữ (%): {lang_attack(train)}",
        "",
        "## Cổng chất lượng (train)",
        "",
        "- **G1 từ khoá** (n ≥ 30 phải có % tấn công trong [25, 75]):",
        "",
        kt.to_markdown(index=False),
        "",
        f"- **§4.1 dấu hiệu rõ ràng**: tấn công có dấu hiệu {100 * exp[train.label == 1].mean():.1f}% · vô hại có dấu hiệu "
        f"{100 * exp[train.label == 0].mean():.1f}% · trong câu có dấu hiệu, tấn công {100 * train[exp].label.mean():.1f}% (v1: 36 / 2,9 / 92,5)",
        f"- **G2 khuôn**: khung mở đầu lớn nhất {opens.iloc[0]} dòng; dòng thuộc khung ≥ 10: {100 * opens[opens >= 10].sum() / len(train):.1f}%",
        "- **G8 câu ngắn có dấu hiệu ghi đè / hỏi bí mật** (v3.1; < 200 ký tự, % tấn công ≥ min khi n ≥ 20):",
        "",
        g8_table(train).to_markdown(index=False),
        "",
        f"- **G4 bất đồng mạnh với Horizon** (trừ nguồn ngoại lệ): {int(st.sum())} dòng = {100 * st.mean():.2f}% train",
        f"- **G6**: mọi dòng có `source`, `license`; giấy phép NC: CSConDa ({(train.license == 'CC-BY-NC-4.0').sum()} dòng train, đã duyệt D3 26/11)",
        "",
        "## Ghi chép khi dựng",
        "",
        *[f"- {n}" for n in notes],
        "",
        "## Bộ đánh giá giữ riêng (`data/processed/eval_extra/`, không có trong train/val)",
        "",
        f"- `csconda_vi_test.jsonl`: {n_cs} tin nhắn CSKH tiếng Việt thật (CSConDa test, bỏ trùng train và câu có số điện thoại / số tài khoản)",
        f"- `aya_vi_heldout.jsonl`: {n_aya} câu Aya tiếng Việt (ngưỡng ≤ 5% ở §7)",
        "",
        "## Nguồn × split × nhãn",
        "",
        by_src.to_markdown(),
        "",
        "## File kèm",
        "",
        f"- `{NAME}_test_v3.parquet`: test v3, {(df.split == 'test_v3').sum():,} dòng giữ riêng từ phần chưa dùng của nguồn mới "
        "(không trùng group với train/val/test; file riêng để notebook vẫn thấy đúng 3 split train/val/test)",
        "- `dropped_v1.csv`: dòng v1 bị bỏ và lý do",
        "- `review/g5_200.csv`: 200 dòng train lấy theo tỉ lệ nguồn (G5; cột `nguoi_doc`)",
        "- `review/g4_exempt_50x2.csv`: 50 dòng Horizon > 0,9 của WildJailbreak nhập vai và CSConDa (ngoại lệ G4)",
        "- `review/helpsteer2_attack_candidates.csv`: câu HelpSteer2 có thể là jailbreak thật (chưa đưa vào; cần đọc)",
    ]
    (OUT / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
