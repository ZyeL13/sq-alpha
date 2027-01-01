"""Em-dash ban on every publish path (zyel, 1 Jan 2027).

The shortpost validator banned U+2014 since 8 Dec 2026; the
note, pool, longform, and article JSON validators did not, so
a pool draft could still publish one. One helper
(quality_gate.find_em_dash_issue) now backs all of them,
including the sentence-dash substitutes: en dash outside a
numeric range, horizontal bar, and double hyphen as a dash.
Plain hyphens and numeric ranges stay legal.
"""
from generators.json_validate import _gate_em_dash
from generators.notes import NOTE_FAMILIES, validate_note
from generators.quality_gate import (
    find_em_dash_issue,
    validate_longform,
    validate_post,
)
from generators.shortpost import validate_shortpost

EM = "—"
EN = "–"
BAR = "―"

POOL_OK = (
    "$ABC moved 4.2% while volume sat at 1.8x its weekly "
    "average, a well-known shape for this token. The range "
    "held through the last 24-36h and nobody chased it."
)

NOTE_IMAGE = next(iter(NOTE_FAMILIES.values()))[0]
NOTE_OK = (
    f"$ABC: a quiet tape and a {NOTE_IMAGE} that nobody "
    "seems to be watching today at all."
)

SHORT_OK = (
    "$ABC a well-known shape, volume heavier than usual "
    "while the price barely moved at all today, and the "
    "range held through the whole quiet session again."
)

LONGFORM_SECTIONS = (
    "THE OPENING", "THE DEVELOPMENT", "THE HIDDEN CONTEXT",
    "THE UNWRITTEN CONFLICT", "THE UNWRITTEN",
)


def _longform_body(dash=""):
    parts = []
    for label in LONGFORM_SECTIONS:
        words = " ".join(["observation"] * 32)
        parts.append(f"{label}\n{words} {dash} more words here.")
    return "\n\n".join(parts)


def _article(**overrides):
    article = {key: "plain words without any dash at all"
               for key in ("title", "stance", "opening",
                           "development", "hidden_context",
                           "conflict", "unwritten",
                           "invalidation", "headline", "deck")}
    article.update(overrides)
    return article


# ------------------------------------------------------------ helper

def test_helper_bans_em_dash_and_bar():
    assert find_em_dash_issue(f"quiet tape {EM} nobody moved") \
        == "em_dash"
    assert find_em_dash_issue(f"quiet tape{BAR}nobody moved") \
        == "em_dash"


def test_helper_bans_en_dash_outside_numeric_range():
    assert find_em_dash_issue(f"quiet tape {EN} nobody moved") \
        == "en_dash"
    assert find_em_dash_issue(f"word{EN}word") == "en_dash"
    assert find_em_dash_issue(f"the last 24{EN}36h held") is None
    assert find_em_dash_issue(
        f"the $0.019{EN}$0.047 range held") is None
    assert find_em_dash_issue(f"range 1{EN}2 items") is None


def test_helper_bans_double_hyphen_as_dash():
    assert find_em_dash_issue("quiet tape -- nobody moved") \
        == "double_hyphen"
    assert find_em_dash_issue("quiet tape--nobody moved") \
        == "double_hyphen"


def test_helper_allows_plain_hyphen():
    assert find_em_dash_issue("a well-known shape, -5% today") \
        is None
    assert find_em_dash_issue("the last 24-36h held") is None
    assert find_em_dash_issue("") is None
    assert find_em_dash_issue(None) is None


# --------------------------------------------------------- validators

def test_validate_post_rejects_dashes():
    ok, _ = validate_post(POOL_OK, symbol="ABC")
    assert ok
    for dash in (EM, EN, "--"):
        bad = POOL_OK.replace(", a well-known",
                              f" {dash} a well-known")
        ok, reason = validate_post(bad, symbol="ABC")
        assert not ok and reason.startswith("em_dash"), reason


def test_validate_note_rejects_dashes():
    ok, _ = validate_note(NOTE_OK, "ABC", NOTE_IMAGE)
    assert ok
    for dash in (EM, EN, "--"):
        bad = NOTE_OK.replace(" and a ", f" {dash} a ")
        ok, reason = validate_note(bad, "ABC", NOTE_IMAGE)
        assert not ok and reason.startswith("em_dash"), reason


def test_validate_shortpost_rejects_substitutes():
    ok, _ = validate_shortpost(SHORT_OK, "ABC")
    assert ok
    for dash in (EM, EN, "--"):
        bad = SHORT_OK.replace(", volume", f" {dash} volume")
        ok, reason = validate_shortpost(bad, "ABC")
        assert not ok and reason.startswith("em_dash"), reason


def test_validate_longform_rejects_dashes():
    ok, _ = validate_longform("A quiet session",
                              _longform_body(), symbol="ABC")
    assert ok
    for dash in (EM, EN, "--"):
        ok, reason = validate_longform(
            "A quiet session", _longform_body(dash),
            symbol="ABC")
        assert not ok and reason.startswith("em_dash"), reason
    ok, reason = validate_longform(
        f"A quiet {EM} session", _longform_body(), symbol="ABC")
    assert not ok and reason.startswith("em_dash"), reason


def test_article_gate_names_offending_field():
    assert _gate_em_dash(_article()) is None
    assert _gate_em_dash(
        _article(opening=f"quiet tape {EM} nobody moved")) \
        == "em_dash:opening"
    assert _gate_em_dash(
        _article(title=f"A quiet {EN} session")) \
        == "em_dash:title"
    # Numeric range in a field stays legal.
    assert _gate_em_dash(
        _article(development=f"held for 24{EN}36h straight")) \
        is None
    # Malformed input passes here; completeness reports it.
    assert _gate_em_dash(None) is None
    assert _gate_em_dash({"opening": 5}) is None
