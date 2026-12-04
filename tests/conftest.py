"""Shared test hooks."""

import gc

import pytest


@pytest.fixture(autouse=True, scope="module")
def _release_classifier_weights():
    """Drop cached classifier instances after each test module.

    The cache key includes the tokenizer mode, so a run that mixes ai-guardrails.yaml (tokenizer: auto) with
    default configs (json) would otherwise hold two copies of PG2 (~1.1 GB each) for the whole session;
    on a 7.7 GB machine the second load crashed the interpreter."""
    yield
    from ai_guardrails.detectors import classifier

    classifier._INSTANCES.clear()
    gc.collect()
