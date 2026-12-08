# tests/test_chronicles_v2_worker_a.py — Chronicles v2, Worker A:
# no section labels in the published body, literary closing with a
# JSON-only `invalidation` field, and the "Records of an Unwritten
# Era" identity. (Points 1-3 of the v2 review; arcs, metaphors,
# data roles, range width, validator numbers, and headline casing
# belong to other workers.)
from tests.test_article_redesign import PYR_TOKEN


# ------------------------------------------------------- identity (point 3)
def test_chronicles_identity_constants():
    from generators.chronicles_identity import (
        NAME, PHILOSOPHY, SUBTITLE, TAGLINE)

    assert NAME == "Records of an Unwritten Era"
    assert SUBTITLE == "ZYEL · DATA-DRIVEN LITERARY INTELLIGENCE"
    assert TAGLINE == ("Every movement leaves a record. "
                       "Not every record reveals its meaning.")
    assert PHILOSOPHY == [
        "Data determines what happened.",
        "Context determines what matters.",
        "Narrative determines how it is understood.",
        "Uncertainty determines where the story must stop.",
    ]


class _RecordingDraw:
    """Minimal draw stub for _draw_brand_row: records text calls."""

    def __init__(self):
        self.texts = []

    def text(self, xy, string, **kwargs):
        self.texts.append(string)

    def textlength(self, string, font=None):
        return 0

    def line(self, *args, **kwargs):
        pass


def test_banner_brand_row_renders_identity_name():
    from generators.chronicles_identity import NAME
    from schedulers.banner import _draw_brand_row

    draw = _RecordingDraw()
    _draw_brand_row(draw, "29 Nov 2026")
    assert draw.texts[0] == NAME.upper()
    assert "MARKET INTELLIGENCE" not in draw.texts[0]


def test_longform_prompt_carries_identity_north_star():
    from generators.post_generator import build_longform_prompt

    prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {})
    assert ("NORTH STAR (Records of an Unwritten Era): every movement "
            "leaves a record, and not every record reveals its meaning."
            in prompt)


# ------------------------------------------------------- no labels (point 1)
def test_assembled_body_has_no_section_labels():
    """Assembled body built from a valid 5-part fixture contains
    none of the five labels (each asserted case-insensitively)."""
    import json
    from pathlib import Path

    from generators.post_generator import _assemble_article_body

    with open(Path(__file__).parent / "fixtures"
              / "pyr_chronicle_good.json") as f:
        article = json.load(f)
    body = _assemble_article_body(article)
    for label in ("THE OPENING", "THE DEVELOPMENT",
                  "THE HIDDEN CONTEXT", "THE UNWRITTEN CONFLICT",
                  "THE UNWRITTEN"):
        assert label.lower() not in body.lower(), label
    assert body == "\n\n".join(article[k].strip() for k in
                                ("opening", "development",
                                 "hidden_context", "conflict",
                                 "unwritten"))


def test_assembled_body_parts_still_validate():
    """The parts still validate: the JSON gates pass on the fixture,
    and the text gate passes on the labelled (gate-only) form."""
    import json
    from pathlib import Path

    from generators.json_validate import validate_article_json
    from generators.post_generator import _assemble_labelled_body
    from generators.quality_gate import validate_longform

    fixtures = Path(__file__).parent / "fixtures"
    with open(fixtures / "pyr_article_good.json") as f:
        good = json.load(f)
    with open(fixtures / "pyr_research_pack.json") as f:
        pack = json.load(f)
    assert validate_article_json(good, pack["facts"], pack) == \
        (True, None, None)
    valid, _ = validate_longform(
        good["title"], _assemble_labelled_body(good), symbol="PYR")
    assert valid is True


# ------------------------------------------------------- literary closing
# (point 2): `invalidation` is a validated JSON field, never printed.
def test_invalidation_present_in_json_absent_from_body():
    """The assembled body contains no 'invalidat*' substring at all,
    while the parsed JSON still carries the `invalidation` field."""
    import json
    from pathlib import Path

    from generators.post_generator import _assemble_article_body

    with open(Path(__file__).parent / "fixtures"
              / "pyr_chronicle_good.json") as f:
        article = json.load(f)
    assert article["invalidation"].strip()
    body = _assemble_article_body(article)
    assert "invalidat" not in body.lower()
    assert article["invalidation"] not in body


def test_invalidation_missing_fails_completeness_gate():
    """`invalidation` is validated present: without it the article
    fails gate 6b before any other gate runs."""
    import copy
    import json
    from pathlib import Path

    from generators.json_validate import validate_article_json

    fixtures = Path(__file__).parent / "fixtures"
    with open(fixtures / "pyr_article_good.json") as f:
        good = json.load(f)
    with open(fixtures / "pyr_research_pack.json") as f:
        pack = json.load(f)
    bad = copy.deepcopy(good)
    del bad["invalidation"]
    ok, reason, gate = validate_article_json(bad, pack["facts"], pack)
    assert ok is False
    assert gate == "6b"
    assert reason == "article_missing_field:invalidation"


def test_unwritten_job_is_settlement_not_a_summary():
    """D1: The Unwritten job names the specific unavailable
    information that would change the read and what it would mean
    for the stance — it does not return to the opening tension or
    close with a summary. The invalidation trigger is a JSON-only
    field, never a report instruction in the close."""
    from generators.post_generator import build_longform_prompt

    prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {})
    assert "state the specific unavailable information" in prompt
    assert "Name 1–2 items from the MISSING list" in prompt
    assert "what it would mean for the stance if it arrived" in prompt
    assert "do not close with a summary of the article" in prompt
    assert "No new snapshot numbers" in prompt
    assert "return to the tension the opening raised" not in prompt
    assert "No new facts, no new numbers" not in prompt
    assert ("restate the stance and the single invalidation trigger"
            not in prompt)
    assert "one restrained philosophical observation" not in prompt
    assert '"invalidation":' in prompt
    assert "never printed in the body" in prompt


def test_unwritten_job_is_tersirat_not_inventory():
    """D1 tersirat trial (8 Dec 2026, zyel): the settlement content is
    unchanged — 1–2 missing items, what each would show, what it would
    mean — but the delivery is implication folded into the image or
    the tension, never a listed "X would show Y". The boundary is
    explicit: imply the absence of the key, never a false key."""
    from generators.post_generator import build_longform_prompt

    prompt = build_longform_prompt(PYR_TOKEN, "LOSERS", {})
    assert "in implication rather than inventory" in prompt
    assert "folded into the image or the tension" in prompt
    assert 'never listed as "X would show Y"' in prompt
    assert "Name what is missing by what the record cannot say" in prompt
    assert "imply the absence of the key, never a false key" in prompt
    assert "Never imply a cause the record does not show" in prompt
    # Old listing construction (comma-joined enumeration) is gone.
    assert ("from the MISSING list, say what each would show"
            not in prompt)
