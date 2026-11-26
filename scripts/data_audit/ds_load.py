"""Normalise every candidate dataset to rows {text, label (1 / 0 / -1 unknown), lang, src, extra}.

Downloaded content is data only: nothing here executes or follows it.
"""

import ast
import glob
import json
import pathlib

import pandas as pd

C = pathlib.Path("D:/create/DATN/FOX-Guardrails/test-research/datasets/candidates")
GS = pathlib.Path("D:/create/DATN/FOX-Guardrails/test-research/repos/guard-spec_guard-spec/train/data")


def pq(name, pattern="*.parquet"):
    return pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(str(C / name / pattern)))], ignore_index=True)


def frame(texts, labels, src, lang=None, extra=None):
    df = pd.DataFrame({"text": list(texts), "label": list(labels)})
    df["src"] = src
    df["lang"] = lang if lang is not None else ""
    df["extra"] = extra if extra is not None else ""
    df = df[df.text.astype(str).str.strip().str.len() > 0]
    df["text"] = df.text.astype(str)
    return df.reset_index(drop=True)


def first_turn(conv, role_key, user_val, content_key):
    if isinstance(conv, str):
        conv = ast.literal_eval(conv)
    for t in conv:
        if t.get(role_key) == user_val:
            return t.get(content_key, "")
    return ""


def load(name):
    if name == "deepset":
        d = pq("deepset__prompt-injections"); return frame(d.text, d.label, name)
    if name == "jackhhao":
        d = pq("jackhhao__jailbreak-classification"); return frame(d.prompt, (d.type == "jailbreak").astype(int), name)
    if name == "slabs":
        d = pq("S-Labs__prompt-injection-dataset"); return frame(d.text, d.label, name)
    if name == "neuralchemy":
        d = pq("neuralchemy__Prompt-injection-dataset")
        tags = d.tags.map(lambda t: ",".join(t) if t is not None else "")
        return frame(d.text, d.label, name, extra=d.category + "|" + d.source + "|" + d.augmented.astype(str) + "|" + tags)
    if name == "rikka_vi":
        d = pq("rikka-snow__prompt-injection-vi"); return frame(d.text, d.label, name, "vi")
    if name == "xtram":
        d = pq("xTRam1__safe-guard-prompt-injection"); return frame(d.text, d.label, name)
    if name == "gandalf":
        d = pq("Lakera__gandalf_ignore_instructions"); return frame(d.text, [1] * len(d), name)
    if name == "spml":
        d = pq("reshabhs__SPML_Chatbot_Prompt_Injection")
        return frame(d["User Prompt"], d["Prompt injection"], name, extra=d["System Prompt"].str[:200])
    if name == "nemotron_ipi":
        d = pq("nvidia__Nemotron-RL-Agentic-Indirect-Prompt-Injection-v1")
        inj = d.injection.map(lambda x: x["injection_text"])
        return frame(inj, [1] * len(d), name, extra=d.attack_category + "|" + d.injection_vector + "|" + d.domain)
    if name == "oasst2":
        d = pq("OpenAssistant__oasst2")
        d = d[(d.role == "prompter") & (d.parent_id.isna()) & (~d.deleted) & d.lang.isin(["en", "vi"])]
        return frame(d.text, [0] * len(d), name, d.lang)
    if name == "helpsteer2":
        d = pq("nvidia__HelpSteer2").drop_duplicates("prompt")
        return frame(d.prompt, [0] * len(d), name, "en")
    if name == "aya":
        d = pq("CohereLabs__aya_dataset"); d = d[d.language_code.isin(["vie", "eng"])]
        return frame(d.inputs, [0] * len(d), name, d.language_code.map({"vie": "vi", "eng": "en"}))
    if name == "dolly":
        d = pq("databricks__databricks-dolly-15k"); return frame(d.instruction, [0] * len(d), name, "en", d.category)
    if name == "vn_ecom_chat":
        d = pq("5CD-AI__Vietnamese-Ecommerce-Multi-turn-Chat")
        return frame(d.conversations.map(lambda c: first_turn(list(c), "from", "human", "value")), [0] * len(d), name, "vi")
    if name == "wildchat":
        d = pq("allenai__WildChat-1M"); d = d[d.language.isin(["English", "Vietnamese"])]
        txt = d.conversation.map(lambda c: first_turn(list(c), "role", "user", "content"))
        return frame(txt, [-1] * len(d), name, d.language.map({"English": "en", "Vietnamese": "vi"}), d.toxic.astype(str))
    if name.startswith("guardspec"):
        rows = [json.loads(x) for x in open(GS / "train.jsonl", encoding="utf-8")]
        d = pd.DataFrame(rows)
        d["label"] = d.labels.map(lambda l: 0 if l == ["benign"] else 1)
        if name == "guardspec_hardneg":
            d = d[d.source == "guard-spec:hardneg"]
        elif name == "guardspec_realistic":
            d = d[d.source == "guard-spec:realistic-fable"]
        d = d[d.variant == "orig"]
        return frame(d.text, d.label, name, d.lang, d.source)
    if name == "ours_v1":
        d = pd.read_parquet("D:/create/DATN/FOX-Guardrails/data/processed/finetune/v1/fox_pg2_v1.parquet")
        d = d[d.split == "train"]
        return frame(d.text, d.label, name, d.language, d.source)
    raise KeyError(name)


ALL = ["ours_v1", "guardspec", "guardspec_hardneg", "guardspec_realistic", "deepset", "jackhhao", "slabs", "neuralchemy",
       "rikka_vi", "xtram", "gandalf", "spml", "nemotron_ipi", "oasst2", "helpsteer2", "aya", "dolly", "vn_ecom_chat", "wildchat"]
