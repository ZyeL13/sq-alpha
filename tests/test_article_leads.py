# tests/test_article_leads.py — cross-article lead gate (Chronicles).
"""record_article_lead / lead_is_unique: Jaccard collision, shared
4-word opening, distinct lead passing, corrupt/missing store fails
safe to unique, store keeps the last 5. No LLM, no network."""
import json

from generators.article_leads import (
    lead_is_unique,
    record_article_lead,
)


def test_distinct_lead_passes(tmp_path):
    path = str(tmp_path / "leads.json")
    record_article_lead(
        "PYR Halves in a Day With No Catalyst Named",
        "Some sessions end with a story the tape can tell on its own. "
        "This one ends with a hole where the story should be.",
        path=path)
    ok, reason = lead_is_unique(
        "VOLT Slides After the Futures Listing",
        "The listing arrived in the morning and the tape spent the "
        "rest of the day giving the gains back.",
        path=path)
    assert (ok, reason) == (True, None)


def test_title_jaccard_collision(tmp_path):
    path = str(tmp_path / "leads.json")
    record_article_lead(
        "PYR Halves in a Day With No Catalyst Named",
        "Some sessions end with a story the tape can tell on its own.",
        path=path)
    ok, reason = lead_is_unique(
        "PYR Halves in a Day With No Catalyst Found",
        "A wholly different opening about another token entirely.",
        path=path)
    assert ok is False
    assert reason == "lead_title_too_similar"


def test_opening_first_sentence_jaccard_collision(tmp_path):
    path = str(tmp_path / "leads.json")
    record_article_lead(
        "An unrelated title about a quiet session",
        "The token slid all day on thin volume.",
        path=path)
    # Same content words in the first sentence (Jaccard 0.5), but a
    # different opening 4-word sequence, so only the sentence
    # Jaccard fires.
    ok, reason = lead_is_unique(
        "Another unrelated title about a dull tape",
        "All session the token slid on thin volume and weak bids. "
        "Nothing else happened worth naming.",
        path=path)
    assert ok is False
    assert reason == "lead_opening_too_similar"


def test_shared_opening_four_words(tmp_path):
    path = str(tmp_path / "leads.json")
    record_article_lead(
        "Harbor lights fade over the empty dock",
        "Some sessions end with a story the tape can tell.",
        path=path)
    # First sentences share only 2/8 content words (Jaccard 0.25),
    # but the opening 4-word sequence is identical.
    ok, reason = lead_is_unique(
        "Copper kettle sings beside the winter stove",
        "Some sessions end with a riot of color and noise. "
        "The market spent the day arguing with itself.",
        path=path)
    assert ok is False
    assert reason == "lead_opening_first_four_words_repeat"


def test_missing_and_corrupt_store_fail_safe_to_unique(tmp_path):
    missing = str(tmp_path / "no-such.json")
    assert lead_is_unique("Any title here", "Any opening here.",
                          path=missing) == (True, None)
    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not json at all")
    assert lead_is_unique("Any title here", "Any opening here.",
                          path=str(corrupt)) == (True, None)
    # Recording over a corrupt store does not raise.
    record_article_lead("A title", "An opening.", path=str(corrupt))
    with open(corrupt) as f:
        assert json.load(f) == [{"title": "A title",
                                 "opening": "An opening."}]


def test_store_keeps_last_five(tmp_path):
    path = str(tmp_path / "leads.json")
    titles = [
        "Harbor lights fade over the empty dock",
        "Copper kettle sings beside the winter stove",
        "Marble statue watches the silent courtyard",
        "Velvet curtain falls on the midnight stage",
        "Silver compass spins above the desert map",
        "Golden harvest waits beneath the autumn sky",
    ]
    openings = [
        "The harbor master counted the missing boats at dawn.",
        "Steam rose while the kettle sang its thin note.",
        "Pigeons circled the statue through the cold afternoon.",
        "The audience held its breath as the curtain dropped.",
        "Sand shifted under the compass needle at noon.",
        "Farmers stacked wheat while the sky turned amber.",
    ]
    for title, opening in zip(titles, openings):
        record_article_lead(title, opening, path=path)
    with open(path) as f:
        stored = json.load(f)
    assert len(stored) == 5
    assert stored[0]["title"] == titles[1]
    assert stored[-1]["title"] == titles[5]
    # The dropped oldest lead no longer blocks a repeat of it.
    ok, _ = lead_is_unique(titles[0], openings[0], path=path)
    assert ok is True
