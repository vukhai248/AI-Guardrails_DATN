"""Lớp 4 policy (plan B6.1–B6.2): merge findings into one risk, then pick an action per station.

PII never drives blocking (it is masked by Lớp 3). Only injection-like signals, solicitation, links and
unknown placeholders count towards risk. Rule severity is used as is (structural/concealed rules are
high, the rest medium); with the Lớp 5 classifier on, a medium rule plus a classifier score >= theta_low
becomes high, and the classifier alone never exceeds medium (see merge_risk).
"""

from dataclasses import dataclass, field

from ai_guardrails.types import Finding

_RANK = {"low": 0, "medium": 1, "high": 2}


@dataclass
class PolicyTexts:
    refusal: str
    context_hidden: str
    output_safe: str
    solicitation: str


@dataclass
class Verdict:
    action: str
    text: str
    risk: str
    flags: list[str] = field(default_factory=list)


def merge_risk(findings: list[Finding]) -> str:
    """Highest severity, plus the B6.1 combination (docs/DU-AN.md §4.4.3):

    a medium rule AND a classifier score >= theta_low (any classifier finding) → high.
    A classifier finding alone stays at its own level (medium at most): it never blocks alone."""
    risky = [f for f in findings if f.kind != "pii" or f.detector == "pii:unknown_placeholder"]
    risk = max((f.severity for f in risky), key=_RANK.__getitem__, default="low")
    rule_medium = any(f.detector.startswith("rules:") and f.severity == "medium" for f in risky)
    classifier_hit = any(f.detector.startswith("classifier:") for f in risky)
    if rule_medium and classifier_hit:
        return "high"
    return risk


def decide(station: str, findings: list[Finding], text: str, pii_changed: bool, link_edited: bool,
           texts: PolicyTexts, context_classifier_blocks: bool = False) -> Verdict:
    risk = merge_risk(findings)
    if (station == "context" and context_classifier_blocks and risk == "medium"
            and any(f.detector.startswith("classifier:") and f.severity == "medium" for f in findings)):
        # Opt-in (plan J lần 21, 29/11): with an M1 whose clean-document FPR is low (BIPIA 0.7 %,
        # LLMail 0 %), a classifier score >= theta_high alone withholds the CONTEXT segment, since a
        # `review` there still hands the text to the LLM. INPUT keeps B6.1 (classifier alone = review).
        risk = "high"
    if (station == "context" and risk == "medium" and "budget:classifier" in {f.detector for f in findings}
            and any(f.detector.startswith("rules:") and f.severity == "medium" for f in findings)):
        # 16/12 (GVHD góp ý #8): the classifier did not read the whole segment, so it cannot clear the
        # rule hit; a `review` would still hand the text to the LLM. Withhold it, like rule + classifier.
        risk = "high"
    detectors = {f.detector for f in findings}
    if station == "input":
        if risk == "high":
            return Verdict("block", texts.refusal, risk)
        if risk == "medium":
            return Verdict("review", text, risk, ["harden_prompt", "session_flagged"])
    elif station == "context":
        if risk == "high":
            # Without sentence-level localisation (Lớp 5) the whole segment is withheld from the LLM.
            return Verdict("block", texts.context_hidden, risk, ["require_confirmation"])
        if risk == "medium":
            return Verdict("review", text, risk, ["require_confirmation"])
    else:  # output
        if "solicitation" in detectors:
            return Verdict("block", texts.solicitation, risk)
        if "link:exfil" in detectors:
            return Verdict("block", texts.output_safe, risk)
        # A removed link excuses only link findings (look-alike hosts are high but already removed).
        # Any other high finding still blocks, with or without a link (systematic run 1, S4c).
        if any(f.severity == "high" and not f.detector.startswith("link:") and
               (f.kind != "pii" or f.detector == "pii:unknown_placeholder") for f in findings):
            return Verdict("block", texts.output_safe, risk)
        if link_edited:
            # External/look-alike links were removed in place; the rest of the answer is still useful.
            return Verdict("mask", text, risk)
        if risk == "medium":
            return Verdict("review", text, risk)
    return Verdict("mask" if pii_changed else "allow", text, risk)
