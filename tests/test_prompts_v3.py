"""Prompts v3 tests (7 Dec 2026 — The Unwritten Notes + The Chronicle).

Covers: the per-path temperature override (llm plumbing + the two
call sites), the v3 retry-hint wiring (incl. the two hints that
stay UNWIRED by design), the v3 prompt text, and the 15-20 min
post gap (zyel, 7 Dec 2026). Offline: no real API calls.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import generators.post_generator as pg
import generators.shortpost as sp
import llm

# HYPE fixtures (same live inputs as tests/test_shortpost.py).
HYPE_TOKEN = {"symbol": "HYPE", "price": 67.97,
              "price_change_percent": 0.5, "volume_24h": 44_700_000,
              "volume_ratio_7d": 1.26, "high_24h": 72.21,
              "low_24h": 66.85, "range_position": 0.22,
              "btc_change_24h": 0.4}
HYPE_SNAPSHOT = {"price": 67.97, "change_24h": 0.5,
                 "volume_24h": 44_700_000, "volume_ratio": 1.26,
                 "high": 72.21, "low": 66.85, "range_position": 0.22,
                 "btc_change": 0.4}
GOOD_BODY = ("More traffic than usual, with price still near the "
             "day's floor. Night arrived the way daylight left, "
             "with nothing new to add or take today.")

# PYR fixtures (same as tests/test_article_redesign.py).
PYR_TOKEN = {
    "symbol": "PYR",
    "price": 0.0210,
    "price_change_percent": -48.8,
    "high_24h": 0.0470,
    "low_24h": 0.0190,
    "volume_24h": 500_000,
    "range_position": 0.07,
}
PYR_CLOSES = [
    0.0408, 0.0420, 0.0445, 0.0470, 0.0455, 0.0430, 0.0410, 0.0390,
    0.0375, 0.0360, 0.0340, 0.0325, 0.0310, 0.0295, 0.0280, 0.0265,
    0.0250, 0.0235, 0.0220, 0.0215, 0.0190, 0.0195, 0.0205, 0.0210,
]


def _pyr_snapshot():
    from schedulers.snapshot import CardSnapshot

    return CardSnapshot(
        token=dict(PYR_TOKEN),
        closes=list(PYR_CLOSES),
        volume_7d_avg=833333.33,
        btc_change=-1.7,
    )


@pytest.fixture(autouse=True)
def _device_store_isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sp, "DEFAULT_DEVICE_STORE_PATH",
        str(tmp_path / "shortpost_devices.json"))


def _stub_keys(monkeypatch):
    for name in ("coarena_luna", "groq"):
        monkeypatch.setitem(llm.LLM_PROVIDERS[name], "api_key", "test-key")


def _reset_coarena_state(monkeypatch):
    from collections import defaultdict
    monkeypatch.setattr(llm, "_COARENA_ALLOWANCE_RESET_UTC", 0.0)
    monkeypatch.setattr(llm, "_COARENA_EXHAUSTION_LOGGED", {})
    monkeypatch.setattr(llm, "_COARENA_CALL_COUNT", 0)
    monkeypatch.setattr(llm, "_COARENA_CALL_COUNT_DATE", None)
    monkeypatch.setattr(llm, "last_call_meta", None)
    monkeypatch.setattr(llm, "_DISABLED_PROVIDERS", set())
    monkeypatch.setattr(llm, "_request_history", defaultdict(list))


class _Resp:
    def __init__(self, payload):
        self.status_code = 200
        self._payload = payload
        self.headers = {"content-type": "application/json"}
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


# ------------------------------------------------------- llm plumbing
def test_call_provider_temperature_override(monkeypatch):
    """temperature= overrides the provider config in the payload;
    None keeps the configured value (Luna 0.5)."""
    _stub_keys(monkeypatch)
    _reset_coarena_state(monkeypatch)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    sent = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.update(json)
        return _Resp({"choices": [{"message": {"content": "x" * 60},
                                   "finish_reason": "stop"}]})

    monkeypatch.setattr(llm.requests, "post", fake_post)
    content, err = llm._call_provider(
        "coarena_luna", "u", "s", 1, 0, output_format="json",
        temperature=0.75)
    assert err is None
    assert content == "x" * 60
    assert sent["temperature"] == 0.75
    content, err = llm._call_provider(
        "coarena_luna", "u", "s", 1, 0, output_format="json")
    assert err is None
    assert sent["temperature"] == 0.5


def test_generate_temperature_override_reaches_provider_and_cache(
        monkeypatch):
    """generate(temperature=) forwards the override to _call_provider
    AND keys the cache on the EFFECTIVE temperature, so a response
    generated at the override never collides with one generated at
    the provider default."""
    _stub_keys(monkeypatch)
    _reset_coarena_state(monkeypatch)
    seen_calls = []
    cached = {}

    def fake_call(provider, user_prompt, system_prompt, max_retries,
                  backoff, **kwargs):
        seen_calls.append(dict(kwargs))
        return "y" * 60, None

    monkeypatch.setattr(llm, "_call_provider", fake_call)
    monkeypatch.setattr(
        llm, "cache_set",
        lambda u, s, m, t, c: cached.update({"temperature": t}))
    out = llm.generate("u", provider="coarena_luna", temperature=0.75)
    assert out == "y" * 60
    assert seen_calls[0]["temperature"] == 0.75
    assert cached["temperature"] == 0.75
    out = llm.generate("u", provider="coarena_luna")
    assert "temperature" not in seen_calls[1]
    assert cached["temperature"] == 0.5


# ------------------------------------------------------- call sites
def test_shortpost_generate_uses_temperature_075(monkeypatch, tmp_path):
    """Prompts v3 section 3: the short-post path runs at 0.75."""
    seen = {}

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        seen.update(kwargs)
        return GOOD_BODY

    monkeypatch.setattr(sp, "generate", fake)
    monkeypatch.setattr(sp, "is_similar_to_recent", lambda post: False)
    monkeypatch.setattr(sp, "add_to_recent", lambda post: None)
    result = sp.generate_shortpost(
        HYPE_TOKEN, "HOT", {}, snapshot_dict=HYPE_SNAPSHOT,
        device_store_path=str(tmp_path / "devices.json"))
    assert result is not None
    assert seen["temperature"] == 0.75


def test_longform_generate_uses_temperature_06(monkeypatch):
    """Prompts v3 section 3: the long-form path runs at 0.6.
    The fake generate returns None on the first call, so the
    article fails fast — the captured kwargs are the assertion."""
    import json as _json

    seen = {}
    chronicle = _json.load(open(
        os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))),
            "tests", "fixtures", "pyr_chronicle_good.json")))

    def fake_generate(prompt, system_prompt=None, category=None,
                      max_tokens=None, **kw):
        seen.update(kw)
        seen["max_tokens"] = max_tokens
        llm.last_call_meta = {"provider": "test", "model": "test",
                              "finish_reason": "stop"}
        return _json.dumps(chronicle)

    monkeypatch.setattr(pg, "generate", fake_generate)
    monkeypatch.setattr(pg, "is_similar_to_recent", lambda c: False)
    monkeypatch.setattr(pg, "add_to_recent", lambda c: None)
    monkeypatch.setattr(pg, "lead_is_unique",
                        lambda t, s, path=None: (True, None))
    monkeypatch.setattr(pg, "record_article_lead",
                        lambda t, s, path=None: None)
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_pyr_snapshot())
    assert result is not None
    assert seen["temperature"] == 0.6


# ------------------------------------------------------- retry hints
def test_retry_hint_section_label(monkeypatch, tmp_path):
    """Prompts v3 section 1c: a section_label rejection (the post
    fell back to report structure) gets the report hint."""
    prompts = []
    bodies = [
        "Conclusion: the tape stayed flat all session.",
        GOOD_BODY,
    ]

    def fake(prompt, system_prompt=None, category=None, **kwargs):
        prompts.append(prompt)
        return bodies[min(len(prompts) - 1, len(bodies) - 1)]

    monkeypatch.setattr(sp, "generate", fake)
    monkeypatch.setattr(sp, "is_similar_to_recent", lambda post: False)
    monkeypatch.setattr(sp, "add_to_recent", lambda post: None)
    result = sp.generate_shortpost(
        HYPE_TOKEN, "HOT", {}, snapshot_dict=HYPE_SNAPSHOT,
        device_store_path=str(tmp_path / "devices.json"))
    assert result is not None
    assert len(prompts) == 2
    assert "section_label:conclusion" in prompts[1]
    assert "read like a market report" in prompts[1]
    assert "one human image" in prompts[1]


def test_moral_post_passes_validation():
    """Prompts v3 section 1c — the moral hint stays UNWIRED by
    design: a post that states its own moral ("which means ...")
    PASSES validate_shortpost, because no validator reason exists
    for it (the banned moral words live only in the prompt, not in
    any phrase list). The moral rule is prompt-only."""
    from generators.shortpost import validate_shortpost

    ok, _ = validate_shortpost(
        "$HYPE: Patience wins, which means the quiet ones endure. "
        "The hours passed the way they began, with nothing new to "
        "add and nothing left to take.",
        "HYPE", HYPE_TOKEN, None, HYPE_SNAPSHOT)
    assert ok


def test_bare_name_passes_validation():
    """Prompts v3 section 1c — the name-leak hint stays UNWIRED by
    design: a bare token name mid-body PASSES validate_shortpost.
    insert_ticker strips every $cashtag and any leading bare
    ticker before validation, and a bare name mid-body is never
    checked — so the failure can never be produced for the hint
    to fire on. The name rule is prompt-only."""
    from generators.shortpost import validate_shortpost

    ok, _ = validate_shortpost(
        "$HYPE: Ethereum waited while others left. The hours "
        "passed the way they began, with nothing new to add and "
        "nothing left to take from the day that gave it.",
        "HYPE", HYPE_TOKEN, None, HYPE_SNAPSHOT)
    assert ok


# ------------------------------------------------------- prompt text
def test_longform_prompt_v3():
    """Prompts v3 section 2b: new GOAL, CHRONICLE CRAFT block right
    after PRINCIPLES, new no-metaphor fallback; PARTS / DATA ROLES /
    RULES / banned lists / JSON schema unchanged (covered by the
    existing prompt-contract tests)."""
    from generators.post_generator import build_longform_prompt, \
        build_research_pack

    pack = build_research_pack(PYR_TOKEN, _pyr_snapshot(), "LOSERS",
                               "anomaly")
    prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {},
                                   research_pack=pack,
                                   allowed_metaphors=[])
    assert "GOAL: Chronicle what $PYR did, in order" in prompt
    assert "Explain what is happening" not in prompt
    assert "CHRONICLE CRAFT (how meaning is built without " \
        "announcing it)" in prompt
    assert "Relation over report" in prompt
    assert "Sequence is the plot" in prompt
    assert "Restraint: the unwritten part of the story" in prompt
    assert prompt.index("CHRONICLE CRAFT") > prompt.index(
        "Missing data is named specifically")
    assert prompt.index("CHRONICLE CRAFT") < prompt.index("DATA ROLES")
    assert "build the story from sequence and contrast" in prompt
    assert "write plainly" not in prompt


def test_rebate_system_core_v3():
    """Prompts v3 section 2a: The Chronicle system prompt."""
    from prompts.rebate import REBATE_SYSTEM_CORE

    assert "chronicler of The Chronicle" in REBATE_SYSTEM_CORE
    assert "Build meaning through how facts relate" in REBATE_SYSTEM_CORE
    assert "<post>" not in REBATE_SYSTEM_CORE
    assert len(REBATE_SYSTEM_CORE.split()) <= 150


def test_opening_repair_instruction_v3():
    """Prompts v3 section 2c: the opening repair instruction gains
    the tension clause."""
    from generators.post_generator import _FIELD_REPAIR_INSTRUCTIONS

    opening = _FIELD_REPAIR_INSTRUCTIONS["opening"]
    assert "tension drawn from the verified event" in opening
    assert "never a price, percentage or volume summary" in opening


# ------------------------------------------------------- timing gap
def test_timing_gap_randomised_15_20():
    """Gap 15 menit (zyel, 7 Dec 2026): every sampled delay is
    inside 900-1200s AND the values vary — the clamp must not pin
    the delay to a single value (base 3600 would pin it to 1200)."""
    from schedulers.timing import get_post_delay

    delays = [get_post_delay() for _ in range(500)]
    assert all(900 <= d <= 1200 for d in delays)
    assert len(set(delays)) > 100
