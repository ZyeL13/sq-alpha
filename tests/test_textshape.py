"""Text-shape classifiers (rebuild spec §6-§8): sentence count,
opening class, anchor classes, image family, relation markers,
and the char-3-gram similarity metric."""
from processors.textshape import (
    anchor_classes,
    classify_image_family,
    classify_opening_word,
    has_relation_marker,
    jaccard_similarity,
    max_similarity,
    normalize_for_similarity,
    opening_class,
    sentence_count,
)


def test_sentence_count():
    assert sentence_count("$NOVA: One fact here.") == 1
    assert sentence_count("$NOVA: One fact. Another beside it.") == 2
    assert sentence_count("One. Two! Three?") == 3
    assert sentence_count("$NOVA: No terminal punctuation") == 1
    assert sentence_count("") == 0


def test_sentence_count_decimals_do_not_split():
    assert sentence_count("$NOVA: It rose 4.2% to $1.35 today.") == 1


def test_opening_classes():
    assert opening_class("$NOVA: A quiet tape held the move.") == "a_an"
    assert opening_class("$NOVA: An old promise resurfaced.") == "a_an"
    assert opening_class("$NOVA: The tape went quiet.") == "the"
    assert opening_class("$NOVA: It rose on heavy volume.") == "pronoun"
    assert opening_class("$NOVA: 4.2% higher, and nobody chased.") \
        == "number"
    assert opening_class("$NOVA: $1.35 was the whole story.") == "number"
    assert opening_class("$NOVA: Rose into the close, then stopped.") \
        == "verb"
    assert opening_class("$NOVA: Volume doubled into the close.") \
        == "other_noun"
    assert opening_class("$NOVA: Crowded trades unwound slowly.") \
        == "other_noun"


def test_classify_opening_word_from_ledger_key():
    # Stored opening keys carry the first word only.
    assert classify_opening_word("a") == "a_an"
    assert classify_opening_word("the") == "the"
    assert classify_opening_word("it") == "pronoun"
    assert classify_opening_word("volume") == "other_noun"
    assert classify_opening_word("") == "other_noun"


def test_anchor_classes():
    assert anchor_classes("volume ran 3.2x the seven-day average") \
        == ("seven_day",)
    assert anchor_classes("volume ran 3.2x the 7-day average") \
        == ("seven_day",)
    assert anchor_classes("coins changed hands twice") == ("hands",)
    assert anchor_classes("the crowd arrived late") == ("crowd",)
    assert anchor_classes("heavier than the usual turnover") \
        == ("usual_turnover",)
    assert anchor_classes("the price held its ground") \
        == ("held_its_ground",)
    assert anchor_classes("a plain observation about the tape") == ()
    # Order is the defined class order, each class once.
    assert anchor_classes("the crowd changed hands on a seven-day "
                          "tape, hands again") == \
        ("seven_day", "hands", "crowd")


def test_image_families():
    assert classify_image_family("coins changed hands") == "hands"
    assert classify_image_family("the crowd thinned out") == "crowd"
    assert classify_image_family("a quiet room after the move") == "room"
    assert classify_image_family("a guest who stayed past close") \
        == "door_guest"
    assert classify_image_family("a promise kept while others left") \
        == "promise_debt"
    assert classify_image_family("waiting in line at the ledger") \
        == "ledger_queue"
    assert classify_image_family("the tide went out slowly") \
        == "tide_weather"
    assert classify_image_family("the move held into the close") == "none"
    assert classify_image_family("") == "none"
    # Iteration coverage: verb forms of the seeded image words.
    assert classify_image_family("the price waited all session") \
        == "ledger_queue"
    assert classify_image_family("nobody knocked twice") \
        == "door_guest"
    assert classify_image_family("an inherited position, untouched") \
        == "promise_debt"
    assert classify_image_family("owing the move an answer") \
        == "promise_debt"
    # "own" is not owing.
    assert classify_image_family("its own session, balanced") == "none"


def test_relation_markers():
    assert has_relation_marker("volume rose while price sat still")
    assert has_relation_marker("a gain against a falling market")
    assert has_relation_marker("even as buyers left")
    assert not has_relation_marker("price rose 4.2% on 3.2x volume")
    # Word boundaries: "notebook" is not the marker "no"/"not".
    assert not has_relation_marker("a notebook entry about volume")


def test_normalize_for_similarity():
    assert normalize_for_similarity("$NOVA: Rose 4.2%, held!") \
        == "rose # # held"
    assert normalize_for_similarity("  Multiple   spaces  ") \
        == "multiple spaces"


def test_similarity_identical_and_disjoint():
    text = "$NOVA: A quiet tape held the move into the close."
    assert jaccard_similarity(text, text) == 1.0
    other = "Completely different words about another subject entirely."
    assert jaccard_similarity(text, other) < 0.3


def test_similarity_same_frame_different_figures():
    a = "$NOVA: A quiet tape held the move, up 4.2% into the close."
    b = "$KITE: A quiet tape held the move, up 9.7% into the close."
    # Cashtag and digits normalise away: the frame is identical.
    assert jaccard_similarity(a, b) > 0.9


def test_max_similarity():
    text = "$NOVA: A quiet tape held the move into the close."
    assert max_similarity(text, []) == 0.0
    assert max_similarity(text, ["unrelated words here", text]) == 1.0
