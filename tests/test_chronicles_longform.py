# tests/test_chronicles_longform.py — Chronicles 5-part long-form.
"""Body assembly (5 parts, no labels), generate_longform re-key
(section keys, truncation + length-preserving retry texts,
impression gate on THE UNWRITTEN, lead-gate hook), and the
finalize_draft banner path with a 5-part article JSON.

The §6 gates (validate_longform, validate_article_json) are the
REAL 5-part gates (5-part refactor); the fixture
pyr_chronicle_good.json passes all of them. Only the LLM is
stubbed. The lead gate is stubbed by default (its store must not
be written during tests); the two real-module tests at the end
bind Worker A's real lead functions to a tmp store.
"""
import copy
import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"

PYR_TOKEN = {"symbol": "PYR", "price": 0.0210, "price_change_percent": -48.8,
             "high_24h": 0.0470, "low_24h": 0.0190,
             "volume_24h": 500_000, "range_position": 0.07}
PYR_CLOSES = [
    0.0408, 0.0420, 0.0445, 0.0470, 0.0455, 0.0430, 0.0410, 0.0390,
    0.0375, 0.0360, 0.0340, 0.0325, 0.0310, 0.0295, 0.0280, 0.0265,
    0.0250, 0.0235, 0.0220, 0.0215, 0.0190, 0.0195, 0.0205, 0.0210,
]


def _load_chronicle():
    with open(FIXTURES / "pyr_chronicle_good.json") as f:
        return json.load(f)


def _snapshot():
    from schedulers.snapshot import CardSnapshot

    return CardSnapshot(token=dict(PYR_TOKEN, btc_change_24h=-1.7),
                        closes=list(PYR_CLOSES),
                        volume_7d_avg=833333.33, btc_change=-1.7)


@pytest.fixture
def chronicle():
    return _load_chronicle()


def _setup(monkeypatch, replies, lead=None, record=None):
    """Stub the LLM + lead gate for generate_longform.

    `replies` are JSON strings returned in order. `lead` is a
    (title, first_sentence) -> (unique, stored) callable; default
    passes. `record` is a (title, first_sentence) callable;
    default appends to `recorded`. The §6 gates are the REAL
    5-part gates. Returns (pg, calls, recorded) where `calls`
    collects the prompts and `recorded` the leads passed to record.
    """
    import generators.post_generator as pg

    calls = {"prompts": [], "max_tokens": []}
    recorded = []

    def fake_generate(prompt, system_prompt=None, category=None,
                      max_tokens=None, **kw):
        calls["prompts"].append(prompt)
        calls["max_tokens"].append(max_tokens)
        pg.llm.last_call_meta = {"provider": "test", "model": "test-model",
                                 "finish_reason": "stop"}
        return replies.pop(0) if replies else None

    monkeypatch.setattr(pg, "generate", fake_generate)
    monkeypatch.setattr(pg, "is_similar_to_recent", lambda c: False)
    monkeypatch.setattr(pg, "add_to_recent", lambda c: None)
    monkeypatch.setattr(pg, "lead_is_unique",
                        lead or (lambda t, s, path=None: (True, None)))
    monkeypatch.setattr(pg, "record_article_lead",
                        record or (lambda t, s, path=None:
                                   recorded.append((t, s))))
    return pg, calls, recorded


# ------------------------------------------------------- assembly + fixture
def test_assemble_article_body_no_labels_parts_in_order(chronicle):
    """Chronicles v2: the published body is the 5 parts joined with
    paragraph breaks only — none of the five section labels appears
    anywhere the reader sees (case-insensitive)."""
    from generators.post_generator import _assemble_article_body

    body = _assemble_article_body(chronicle)
    for label in ("THE OPENING", "THE DEVELOPMENT",
                  "THE HIDDEN CONTEXT", "THE UNWRITTEN CONFLICT",
                  "THE UNWRITTEN"):
        assert label.lower() not in body.lower(), label
    assert body.index(chronicle["opening"]) < body.index(
        chronicle["development"])
    assert body.index(chronicle["development"]) < body.index(
        chronicle["hidden_context"])
    assert body.index(chronicle["hidden_context"]) < body.index(
        chronicle["conflict"])
    assert body.index(chronicle["conflict"]) < body.index(
        chronicle["unwritten"])
    for old in ("THESIS", "WHAT HAPPENED", "WHY IT MATTERS", "BULL CASE",
                "BEAR CASE", "LIMITS AND INVALIDATION", "CONCLUSION"):
        assert old not in body
    assert chronicle["opening"] in body
    assert chronicle["unwritten"] in body


def test_chronicle_fixture_keys_and_bands(chronicle):
    from config import LONGFORM_TARGET_WORDS

    assert sorted(chronicle.keys()) == [
        "conflict", "deck", "development", "headline", "hidden_context",
        "invalidation", "opening", "stance", "title", "unwritten"]
    counts = {k: len(chronicle[k].split()) for k in
              ("opening", "development", "hidden_context", "conflict",
               "unwritten")}
    assert 60 <= counts["opening"] <= 100, counts
    assert 120 <= counts["development"] <= 180, counts
    assert 100 <= counts["hidden_context"] <= 160, counts
    assert 120 <= counts["conflict"] <= 180, counts
    assert 50 <= counts["unwritten"] <= 80, counts
    lo, hi = LONGFORM_TARGET_WORDS
    assert lo <= sum(counts.values()) <= hi, counts
    assert chronicle["unwritten"].rstrip().endswith(".")
    assert "?" not in chronicle["unwritten"]
    assert chronicle["stance"] == "BEARISH"
    assert len(chronicle["headline"]) <= 90
    assert len(chronicle["deck"]) <= 140


def test_first_sentence_helper():
    from generators.post_generator import _first_sentence

    assert _first_sentence("$PYR lost 48.8%. The rest follows.") == \
        "$PYR lost 48.8%."
    assert _first_sentence("No terminator here") == "No terminator here"
    assert _first_sentence("Ends with a question? Then more.") == \
        "Ends with a question?"
    assert _first_sentence("") == ""
    assert _first_sentence("   ") == ""


# ------------------------------------------------------- success path
def test_generate_longform_success_records_lead(monkeypatch, chronicle):
    import json

    pg, calls, recorded = _setup(
        monkeypatch, [json.dumps(chronicle)])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    title, body = result
    assert title == chronicle["title"]
    assert len(calls["prompts"]) == 1
    # v2: no section labels in the published body; the opening part
    # leads, the last word closes the narrative — the v2 footer
    # (record line + series signature) follows it.
    from generators.chronicles_identity import NAME, TAGLINE

    assert body.startswith(chronicle["opening"])
    assert chronicle["unwritten"].rstrip() in body
    assert "Record: $0.0210 · -48.8% · $0.5M vol · 7.1% of range" in body
    assert body.rstrip().endswith(f"{NAME} — {TAGLINE}")
    for label in ("THE OPENING", "THE DEVELOPMENT",
                  "THE HIDDEN CONTEXT", "THE UNWRITTEN CONFLICT",
                  "THE UNWRITTEN"):
        assert label.lower() not in body.lower(), label
    # v2: the `invalidation` field is JSON-only — no "invalidat*"
    # substring anywhere in the published body, while the stashed
    # article JSON still carries it.
    assert "invalidat" not in body.lower()
    assert pg.LAST_DRAFT_META["article"]["invalidation"] == \
        chronicle["invalidation"]
    # Exactly-1 cashtag: the fixture cites $PYR once, in the opening.
    assert body.count("$PYR") == 1
    # The lead is recorded: title + first sentence of the opening.
    assert recorded == [(chronicle["title"],
                         "The session cut the token nearly in half "
                         "while the wider market barely moved.")]
    # LAST_DRAFT_META stashing unchanged (article + research pack).
    assert pg.LAST_DRAFT_META["article"] == chronicle
    assert pg.LAST_DRAFT_META["research_pack"]["stance"] == "BEARISH"
    assert pg.LAST_DRAFT_META["angle"] is None


def test_generate_longform_cashtag_prepended_when_absent(monkeypatch,
                                                         chronicle):
    import json

    no_tag = copy.deepcopy(chronicle)
    no_tag["opening"] = no_tag["opening"].replace("$PYR fell",
                                                  "The token fell", 1)
    assert "$PYR" not in json.dumps(no_tag)
    pg, _, recorded = _setup(monkeypatch, [json.dumps(no_tag)])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    _, body = result
    assert body.count("$PYR") == 1
    assert body.startswith("$PYR ")
    assert recorded[0][1].startswith("The session cut")


# ------------------------------------------------------- retry paths
def test_generate_longform_truncation_retry_keeps_ten_keys(monkeypatch,
                                                           chronicle):
    import json

    pg2, calls, _ = _setup(monkeypatch, [json.dumps(chronicle),
                                         json.dumps(chronicle)])
    # First reply is cut by length even though it parses.
    orig = pg2.generate

    def flaky(prompt, system_prompt=None, category=None,
              max_tokens=None, **kw):
        first = len(calls["prompts"]) == 0
        out = orig(prompt, system_prompt, category, max_tokens, **kw)
        pg2.llm.last_call_meta = {
            "provider": "test", "model": "test-model",
            "finish_reason": "length" if first else "stop"}
        return out

    monkeypatch.setattr(pg2, "generate", flaky)
    result = pg2.generate_longform(PYR_TOKEN, "LOSERS", {},
                                   snapshot=_snapshot())
    assert result is not None
    assert len(calls["prompts"]) == 2
    assert "500 words max" in calls["prompts"][1]
    assert "keeping all 10 JSON keys" in calls["prompts"][1]
    assert "11 JSON keys" not in calls["prompts"][1]
    assert "keeping all 9 JSON keys" not in calls["prompts"][1]
    assert calls["max_tokens"] == [6000, 6000]


def test_generate_longform_validation_failure_length_preserving_retry(
        monkeypatch, chronicle):
    import json

    from config import LONGFORM_TARGET_WORDS

    short = copy.deepcopy(chronicle)
    short["development"] = (
        "The volume ratio of 2.495 signals heightened interest that "
        "often precedes further upside, implying that current demand "
        "could sustain the recent price appreciation well.")
    assert len(short["development"].split()) == 24

    # The real text gate fails only the short-development attempt,
    # on the part floor.
    pg, calls, _ = _setup(monkeypatch,
                           [json.dumps(short), json.dumps(chronicle)])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    assert len(calls["prompts"]) == 2
    retry = calls["prompts"][1]
    assert "THE DEVELOPMENT too short" in retry
    assert "SAME length" in retry
    assert ("every part at least 30 words (THE UNWRITTEN at least 25)"
            in retry)
    lo, hi = LONGFORM_TARGET_WORDS
    assert f"{lo}-{hi} words total" in retry


def test_generate_longform_missing_part_key_rejects(monkeypatch, chronicle):
    import json

    bad = copy.deepcopy(chronicle)
    del bad["conflict"]
    pg, calls, recorded = _setup(
        monkeypatch, [json.dumps(bad), json.dumps(bad)])
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot()) is None
    assert len(calls["prompts"]) == 2  # 1 call + 1 retry, then skip
    assert recorded == []


# ------------------------------------------------------- field-targeted repair
_MECHANICAL_OPENING = (
    "$PYR fell 48.8% to $0.0210 on $0.5M volume. The move arrived "
    "without a named catalyst, and the feeds offered no single "
    "explanation for the scale of the decline. Traders watched the "
    "session unfold in silence while the order book thinned and "
    "the usual explanations failed to appear. Nothing in the "
    "public record pointed to a cause, and the absence itself "
    "became the story of the day as the hours passed.")


def test_generate_longform_headline_repair_keeps_opening(monkeypatch,
                                                         chronicle):
    """Field-targeted repair: attempt 1 fails headline_all_caps; the
    retry asks for ONLY the headline (small max_tokens) and the
    attempt-1 opening survives verbatim into the published body.
    This is the PYR/VOLT round-2 failure mode: the old full-rewrite
    retry re-rolled the already-passing opening into the killed
    skeleton and failed mechanical_opening instead."""
    import json

    bad = copy.deepcopy(chronicle)
    bad["headline"] = "Token COLLAPSES Far Beyond Bitcoin's Move"
    repaired_headline = "Token Collapses Far Beyond Bitcoin's Move"
    pg, calls, _ = _setup(
        monkeypatch,
        [json.dumps(bad),
         json.dumps({"headline": repaired_headline})])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    title, body = result
    assert len(calls["prompts"]) == 2
    # The repair call is the small-field call, not a full rewrite.
    repair = calls["prompts"][1]
    assert "headline_all_caps" in repair
    assert "containing ONLY that field" in repair
    assert '"headline"' in repair
    assert "Rewrite the FULL article" not in repair
    assert calls["max_tokens"] == [6000, 2000]
    # The attempt-1 opening survives byte-identical; only the
    # headline changed.
    assert bad["opening"] in body
    assert pg.LAST_DRAFT_META["article"]["headline"] == repaired_headline
    assert pg.LAST_DRAFT_META["article"]["opening"] == bad["opening"]
    assert title == chronicle["title"]


def test_generate_longform_opening_repair_keeps_headline(monkeypatch,
                                                         chronicle):
    """Field-targeted repair for mechanical_opening: the retry asks
    for ONLY the opening; the attempt-1 headline, title and last
    word survive unchanged."""
    import json

    bad = copy.deepcopy(chronicle)
    bad["opening"] = _MECHANICAL_OPENING
    assert len(_MECHANICAL_OPENING.split()) >= 30
    pg, calls, _ = _setup(
        monkeypatch,
        [json.dumps(bad),
         json.dumps({"opening": chronicle["opening"]})])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    title, body = result
    assert len(calls["prompts"]) == 2
    repair = calls["prompts"][1]
    assert "mechanical_opening" in repair
    assert "containing ONLY that field" in repair
    assert '"opening"' in repair
    assert "Rewrite the FULL article" not in repair
    assert calls["max_tokens"] == [6000, 2000]
    # The NEW opening is in the body; the mechanical one is gone;
    # headline, title and unwritten are the attempt-1 values.
    assert chronicle["opening"] in body
    assert _MECHANICAL_OPENING not in body
    assert pg.LAST_DRAFT_META["article"]["headline"] == \
        chronicle["headline"]
    assert pg.LAST_DRAFT_META["article"]["unwritten"] == \
        chronicle["unwritten"]
    assert title == chronicle["title"]


def test_generate_longform_opening_repair_needs_more_than_400_tokens(
        monkeypatch, chronicle):
    """VOLT r3 (29 Nov): the opening field repair was cut by
    finish_reason=length at LONGFORM_REPAIR_MAX_TOKENS=400 — Luna
    spent all 400 completion tokens on reasoning (400, then 336)
    before any content, so generate_longform returned None. The
    stub models that: a repair call budgeted <=400 truncates, the
    raised budget returns the full repaired opening. This test FAILS
    on the old 400 budget (repair truncated -> None) and PASSES on
    the new one."""
    import json

    from config import LONGFORM_REPAIR_MAX_TOKENS

    assert LONGFORM_REPAIR_MAX_TOKENS > 400
    bad = copy.deepcopy(chronicle)
    bad["opening"] = _MECHANICAL_OPENING
    pg, calls, _ = _setup(monkeypatch, [])
    bad_json = json.dumps(bad)

    def budget_aware(prompt, system_prompt=None, category=None,
                     max_tokens=None, **kw):
        # Records the call like _setup's stub, then answers
        # budget-dependently: attempt 1 returns the bad article;
        # the repair call truncates at <=400 (VOLT r3: Luna's
        # reasoning eats the whole 400 before any content) and
        # returns the full repaired opening at the raised budget.
        calls["prompts"].append(prompt)
        calls["max_tokens"].append(max_tokens)
        if len(calls["prompts"]) == 1:
            pg.llm.last_call_meta = {
                "provider": "test", "model": "test-model",
                "finish_reason": "stop"}
            return bad_json
        if max_tokens is not None and max_tokens <= 400:
            pg.llm.last_call_meta = {
                "provider": "test", "model": "test-model",
                "finish_reason": "length"}
            return '{"opening": "When $PYR fell, the session '
        pg.llm.last_call_meta = {
            "provider": "test", "model": "test-model",
            "finish_reason": "stop"}
        return json.dumps({"opening": chronicle["opening"]})

    monkeypatch.setattr(pg, "generate", budget_aware)
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    _, body = result
    assert calls["max_tokens"] == [6000, LONGFORM_REPAIR_MAX_TOKENS]
    assert chronicle["opening"] in body
    assert _MECHANICAL_OPENING not in body


def test_generate_longform_unmapped_reason_keeps_full_rewrite(
        monkeypatch, chronicle):
    """Unmapped reasons keep the existing full-rewrite retry exactly
    as-is: stance_mismatch (gate 5, not in the repair map) retries
    with the length-preserving full-article prompt at full
    max_tokens."""
    import json

    bad = copy.deepcopy(chronicle)
    bad["stance"] = "BULLISH"
    pg, calls, _ = _setup(
        monkeypatch, [json.dumps(bad), json.dumps(chronicle)])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    assert len(calls["prompts"]) == 2
    retry = calls["prompts"][1]
    assert "stance_mismatch" in retry
    assert "Rewrite the FULL article" in retry
    assert "SAME length" in retry
    assert "containing ONLY that field" not in retry
    assert calls["max_tokens"] == [6000, 6000]


@pytest.mark.parametrize("repair_reply", [
    "not json at all",
    json.dumps({"deck": "a short deck"}),
    json.dumps({"headline": 123}),
    json.dumps({"headline": ""}),
    json.dumps({"headline": "   "}),
])
def test_generate_longform_unusable_repair_reply_rejects(
        monkeypatch, chronicle, repair_reply):
    """An unusable repair reply (invalid JSON, missing field, wrong
    type, empty value) rejects with None — no crash, no extra
    attempt."""
    import json

    bad = copy.deepcopy(chronicle)
    bad["headline"] = "Token COLLAPSES Far Beyond Bitcoin's Move"
    pg, calls, recorded = _setup(
        monkeypatch, [json.dumps(bad), repair_reply])
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot()) is None
    assert len(calls["prompts"]) == 2  # 1 call + 1 repair, then reject
    assert recorded == []


def test_generate_longform_deck_repair_keeps_opening(monkeypatch,
                                                     chronicle):
    """Field-targeted repair for deck_too_long: same shape as the
    headline test — small deck-only repair call, attempt-1 opening
    intact."""
    import json

    bad = copy.deepcopy(chronicle)
    bad["deck"] = "x" * 141
    pg, calls, _ = _setup(
        monkeypatch,
        [json.dumps(bad),
         json.dumps({"deck": chronicle["deck"]})])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    _, body = result
    assert len(calls["prompts"]) == 2
    repair = calls["prompts"][1]
    assert "deck_too_long" in repair
    assert "containing ONLY that field" in repair
    assert '"deck"' in repair
    assert "Rewrite the FULL article" not in repair
    assert calls["max_tokens"] == [6000, 2000]
    assert bad["opening"] in body
    assert pg.LAST_DRAFT_META["article"]["deck"] == chronicle["deck"]


def test_generate_longform_unwritten_repair_keeps_opening(monkeypatch,
                                                          chronicle):
    """Field-targeted repair for unwritten_too_short (5-part
    refactor): the retry asks for ONLY the unwritten; the
    attempt-1 opening survives verbatim into the published body.

    The text gate shadows the JSON reason in the live flow (a
    24-word Unwritten fails validate_longform first, "THE
    UNWRITTEN too short"), so — like the §6.6a retry tests — the
    text gate is stubbed here and the test pins the repair
    mechanics for the new reason, not the live gate order."""
    import json

    bad = copy.deepcopy(chronicle)
    bad["unwritten"] = (
        "The stance stays bearish: the token fell hard on thin volume, "
        "far behind BTC and pinned near its low. Watch the open level "
        "now.")
    assert len(bad["unwritten"].split()) == 24
    pg, calls, _ = _setup(
        monkeypatch,
        [json.dumps(bad),
         json.dumps({"unwritten": chronicle["unwritten"]})])
    monkeypatch.setattr(
        pg, "validate_longform",
        lambda title, content, symbol=None: (
            (True, content) if content else (False, "Empty content")))
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    _, body = result
    assert len(calls["prompts"]) == 2
    repair = calls["prompts"][1]
    assert "unwritten_too_short" in repair
    assert "containing ONLY that field" in repair
    assert '"unwritten"' in repair
    assert "Rewrite the FULL article" not in repair
    assert calls["max_tokens"] == [6000, 2000]
    assert bad["opening"] in body
    assert pg.LAST_DRAFT_META["article"]["unwritten"] == \
        chronicle["unwritten"]


# ------------------------------------------------------- impression gate
def _question_variant(article, question):
    art = copy.deepcopy(article)
    last = art["unwritten"].rstrip()
    assert last.endswith(".")
    art["unwritten"] = last[:-1] + ("?" if question else ".")
    return art


def test_generate_longform_impression_gate_on_unwritten(monkeypatch,
                                                        chronicle):
    import json

    pg, calls, _ = _setup(
        monkeypatch,
        [json.dumps(_question_variant(chronicle, True)),
         json.dumps(_question_variant(chronicle, False))])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot(),
                                  require_question=True)
    assert result is not None
    assert len(calls["prompts"]) == 2
    # Attempt 1 ends with a question: the text gate rejects it
    # first ("THE UNWRITTEN has question" — the 5-part text gate
    # enforces the no-question close, where the old gate accepted
    # "?" as terminal punctuation and let the JSON gate report
    # unwritten_has_question) and the retry carries that reason.
    assert "THE UNWRITTEN has question" in calls["prompts"][1]
    assert "never a question" in calls["prompts"][1]
    # The first prompt already carries the impression line.
    assert ("THE UNWRITTEN must close on a restrained observation or "
            "impression ending with a period" in calls["prompts"][0])


def test_generate_longform_impression_gate_skips_after_second_failure(
        monkeypatch, chronicle):
    import json

    pg, calls, _ = _setup(
        monkeypatch,
        [json.dumps(_question_variant(chronicle, True)),
         json.dumps(_question_variant(chronicle, True))])
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot(),
                                require_question=True) is None
    assert len(calls["prompts"]) == 2


# ------------------------------------------------------- lead gate hook
def test_generate_longform_lead_collision_retries_with_avoid_list(
        monkeypatch, chronicle):
    import json

    stored = ("- $PYR crashed 48.8% overnight.\n"
              "- $PYR halved in a day with no explanation.")
    seen = {"n": 0}

    def lead(title, first, path=None):
        seen["n"] += 1
        if seen["n"] == 1:
            return False, stored
        return True, None

    pg, calls, recorded = _setup(
        monkeypatch, [json.dumps(chronicle), json.dumps(chronicle)],
        lead=lead)
    # Deterministic empty store: the retry avoid-list must come
    # from the stubbed gate's return value here, not from whatever
    # the repo's default store happens to hold.
    monkeypatch.setattr(pg, "_load_stored_leads", lambda path: [])
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    assert len(calls["prompts"]) == 2
    retry = calls["prompts"][1]
    assert "lead_not_unique" in retry
    assert "Do not open like these" in retry
    assert stored in retry
    # Retried article's lead is recorded exactly once.
    assert len(recorded) == 1
    assert recorded[0][0] == chronicle["title"]


def test_generate_longform_lead_retry_lists_stored_leads_from_store(
        monkeypatch, chronicle, tmp_path):
    """Real lead module: the retry avoid-list is the stored leads'
    first sentences (the gate returns a reason code, not the
    leads). The store is pre-seeded with the fixture's own lead,
    so attempt 1 collides; attempt 2 is a distinct article."""
    import json
    from functools import partial

    from generators.article_leads import (
        lead_is_unique as real_unique,
        record_article_lead as real_record)
    from generators.post_generator import _first_sentence

    store = str(tmp_path / "leads.json")
    real_record(chronicle["title"],
                _first_sentence(chronicle["opening"]), path=store)
    distinct = copy.deepcopy(chronicle)
    distinct["title"] = "A Quiet Session, Read Carefully"
    rest = distinct["opening"].split(". ", 1)[1]
    distinct["opening"] = ("The token drifted sideways while volume "
                           "thinned to a whisper. " + rest)
    pg, calls, _ = _setup(
        monkeypatch,
        [json.dumps(chronicle), json.dumps(distinct)],
        lead=partial(real_unique, path=store),
        record=partial(real_record, path=store))
    monkeypatch.setattr(pg, "_LEADS_PATH", store)
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    assert len(calls["prompts"]) == 2
    retry = calls["prompts"][1]
    assert "lead_not_unique" in retry
    assert "Do not open like these" in retry
    assert _first_sentence(chronicle["opening"]) in retry
    # The distinct article's lead is recorded to the same store.
    stored = json.loads((tmp_path / "leads.json").read_text())
    assert stored[-1]["title"] == distinct["title"]


def test_generate_longform_records_lead_to_real_store(
        monkeypatch, chronicle, tmp_path):
    """Real lead module: a passing article's lead is recorded to
    the store (title + opening's first sentence)."""
    import json
    from functools import partial

    from generators.article_leads import (
        lead_is_unique as real_unique,
        record_article_lead as real_record)
    from generators.post_generator import _first_sentence

    store = str(tmp_path / "leads.json")
    pg, calls, _ = _setup(
        monkeypatch, [json.dumps(chronicle)],
        lead=partial(real_unique, path=store),
        record=partial(real_record, path=store))
    monkeypatch.setattr(pg, "_LEADS_PATH", store)
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    assert len(calls["prompts"]) == 1
    stored = json.loads((tmp_path / "leads.json").read_text())
    assert len(stored) == 1
    assert stored[0]["title"] == chronicle["title"]
    assert stored[0]["opening"] == _first_sentence(
        chronicle["opening"])


def test_generate_longform_lead_collision_twice_skips(monkeypatch,
                                                      chronicle):
    import json

    pg, calls, recorded = _setup(
        monkeypatch, [json.dumps(chronicle), json.dumps(chronicle)],
        lead=lambda t, s, path=None: (
            False, "- $PYR crashed 48.8% overnight."))
    assert pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                snapshot=_snapshot()) is None
    assert len(calls["prompts"]) == 2
    assert recorded == []


def test_generate_longform_lead_gate_absent_still_succeeds(monkeypatch,
                                                           chronicle):
    """Defensive fallback: while Worker A's article_leads module has
    not landed, generate_longform still succeeds (lead check
    skipped); the whole-article similarity check still applies."""
    import json

    import generators.post_generator as pg

    _, calls, _ = _setup(monkeypatch, [json.dumps(chronicle)])
    monkeypatch.setattr(pg, "lead_is_unique", None)
    monkeypatch.setattr(pg, "record_article_lead", None)
    result = pg.generate_longform(PYR_TOKEN, "LOSERS", {},
                                  snapshot=_snapshot())
    assert result is not None
    assert len(calls["prompts"]) == 1


# ------------------------------------------------------- finalize_draft
def test_finalize_draft_longform_five_part_banner(monkeypatch, chronicle):
    """finalize_draft works unchanged with a 5-part article JSON:
    it reads headline/deck/stance only."""
    import schedulers.orchestrator as orch
    from schedulers.snapshot import CardSnapshot

    token = dict(PYR_TOKEN, btc_change_24h=-1.7)
    snapshot = CardSnapshot(token=dict(token), closes=list(PYR_CLOSES),
                            volume_7d_avg=833333.33, btc_change=-1.7)
    pack = {"facts": {"symbol": "PYR", "change_24h": -48.8,
                      "volume_24h": 500_000},
            "stance": "BEARISH", "angle": "anomaly", "catalyst": None,
            "missing": {"fillable": [], "unavailable": []}}
    draft = orch.Draft(
        content="body", fmt="longform", title=chronicle["title"],
        token=token, category="LOSERS", scores={}, snapshot=snapshot,
        article_json=chronicle, research_pack=pack)
    seen = {}
    # Rendering test opts into visuals (default off since PIL retirement).
    monkeypatch.setattr(orch, "VISUALS_ENABLED", True)
    monkeypatch.setattr(orch._banner, "select_banner_style",
                        lambda p, a: "A")
    monkeypatch.setattr(orch._banner, "render_article_banner",
                        lambda *a, **k: seen.update(
                            args=a, kwargs=k) or "banner.png")
    content, fmt, title, paths = orch.finalize_draft(draft)
    assert fmt == "longform"
    assert paths == ["banner.png"]
    assert title == chronicle["title"]
    _, _, stance, deck, headline = seen["args"]
    assert headline == chronicle["headline"]
    assert deck == chronicle["deck"]
    assert stance == "BEARISH"
    assert seen["kwargs"] == {"style": "A"}


# ------------------------------------------------------- footer (v2 integration)
def test_append_article_footer_record_plus_signature(chronicle):
    """Integration: the published body ends with the compact record
    line plus the series signature — appended after validation, so
    the gates never see it and its numbers are exact by
    construction."""
    from generators.chronicles_identity import NAME, TAGLINE
    from generators.post_generator import (
        _append_article_footer, _assemble_article_body)

    facts = _snapshot().to_dict()
    footered = _append_article_footer(
        _assemble_article_body(chronicle), PYR_TOKEN, facts)
    assert footered.startswith(chronicle["opening"])
    assert chronicle["unwritten"].rstrip() in footered
    assert "Record: $0.0210 · -48.8% · $0.5M vol · 7.1% of range" in footered
    assert footered.rstrip().endswith(f"{NAME} — {TAGLINE}")
    for label in ("THE OPENING", "THE DEVELOPMENT",
                  "THE HIDDEN CONTEXT", "THE UNWRITTEN CONFLICT",
                  "THE UNWRITTEN"):
        assert label.lower() not in footered.lower(), label
    assert "invalidat" not in footered.lower()


def test_append_article_footer_empty_facts_keeps_signature(chronicle):
    """No metrics at all: no record line is invented, the series
    signature still closes the body."""
    from generators.chronicles_identity import NAME, TAGLINE
    from generators.post_generator import (
        _append_article_footer, _assemble_article_body)

    body = _assemble_article_body(chronicle)
    footered = _append_article_footer(body, {}, {})
    assert "Record:" not in footered
    assert footered.rstrip().endswith(f"{NAME} — {TAGLINE}")
    assert footered.startswith(chronicle["opening"])
