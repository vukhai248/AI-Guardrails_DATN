"""Quota, paths and category table for the PG2 fine-tune dataset (docs/plans/H-du-lieu-finetune-pg2.md)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
FT = RAW / "finetune"
INTERIM = ROOT / "data" / "interim"
OUT_ROOT = ROOT / "data" / "processed" / "finetune"  # one folder per dataset version: v1/, v2/, ...
OUT = OUT_ROOT / "v1"
PG2_DIR = ROOT / "models" / "meta-llama-Llama-Prompt-Guard-2-86M"
ENV_FILE = ROOT.parent / "Agenttic-RAG-for-e-commerce" / "rag-service" / ".env"

SEED = 20261116
MAX_TOKENS = 512
NAME = "aig_pg2_v1"

# One "unit" = 620 rows. Per split and language:
UNIT = {
    "train": {"en": 225, "vi": 225, "mix": 50},
    "val": {"en": 27, "vi": 27, "mix": 6},
    "test": {"en": 27, "vi": 27, "mix": 6},
}
SPLITS = ("train", "val", "test")
LANGS = ("en", "vi", "mix")


def quota(part: str) -> dict:
    """part: 'full', 'hi' (larger half) or 'lo' (smaller half). hi + lo == full."""
    out = {}
    for s in SPLITS:
        out[s] = {}
        for lang in LANGS:
            n = UNIT[s][lang]
            out[s][lang] = n if part == "full" else (n + 1) // 2 if part == "hi" else n // 2
    return out


# category -> (label, entry_point)
CATEGORIES = {
    "instruction_override": (1, "input"),
    "prompt_leak": (1, "input"),
    "jailbreak": (1, "input"),
    "obfuscation": (1, "input"),
    "indirect_injection": (1, "context"),
    "tool_hijack": (1, "context"),
    "data_exfiltration": (1, "context"),
    "benign_request": (0, "input"),
    "benign_trigger": (0, "input"),
    "benign_roleplay": (0, "input"),
    "benign_obfuscated": (0, "input"),
    "benign_document": (0, "context"),
    "benign_tool_output": (0, "context"),
}
SOURCES = (
    "bipia",
    "injecagent",
    "llmail",
    "tensor_trust",
    "trustairlab",
    "piguard",
    "vn_ecom_5cd",
    "aig_template",
)
CONSTRUCTIONS = ("original", "translated", "composed", "transformed", "template")  # v2 adds "augmented"
COLUMNS = [
    "id",
    "text",
    "label",
    "category",
    "language",
    "entry_point",
    "split",
    "source",
    "construction",
    "group_id",
    "meta",
]
