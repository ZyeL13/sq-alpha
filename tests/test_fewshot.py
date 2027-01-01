# tests/test_fewshot.py — per-reaction few-shot example files + loader.
#
# Every prompts/fewshot/<reaction>.json must parse, hold 3-4 good +
# 2 bad items, and every GOOD post must satisfy the hard rules the
# prompt builder relies on: 40-90 words, cashtag-first, exactly one
# cashtag, no EDITORIAL_FORBIDDEN phrase. The "why" field is
# reviewer-only and is never returned by the loader.

import json
import random
import re
from pathlib import Path

import pytest

from prompts.fewshot import load_fewshot_examples
from prompts.styles import EDITORIAL_FORBIDDEN

FEWSHOT_DIR = Path(__file__).resolve().parent.parent / "prompts" / "fewshot"

REACTIONS = (
    "surprise",
    "dejavu",
    "shrug",
    "disbelief",
    "question",
    "contrast",
    "caution",
    "smug",
)

CASHTAG_RE = re.compile(r"\$[A-Z]+")


def _load(reaction):
    with open(FEWSHOT_DIR / f"{reaction}.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("reaction", REACTIONS)
def test_file_parses_with_good_and_bad(reaction):
    data = _load(reaction)
    assert 3 <= len(data["good"]) <= 4, reaction
    assert len(data["bad"]) == 2, reaction
    for kind in ("good", "bad"):
        for item in data[kind]:
            assert isinstance(item["post"], str) and item["post"].strip()
            assert isinstance(item["why"], str) and item["why"].strip()


@pytest.mark.parametrize("reaction", REACTIONS)
def test_good_posts_follow_hard_rules(reaction):
    data = _load(reaction)
    for item in data["good"]:
        post = item["post"]
        words = post.split()
        assert 40 <= len(words) <= 90, f"{reaction}: {len(words)} words"
        assert re.match(r"^\$[A-Z0-9]+", post), f"{reaction}: not cashtag-first"
        assert len(CASHTAG_RE.findall(post)) == 1, (
            f"{reaction}: {CASHTAG_RE.findall(post)}"
        )
        lowered = post.lower()
        for phrase in EDITORIAL_FORBIDDEN:
            assert phrase not in lowered, f"{reaction}: forbidden {phrase!r}"


def test_loader_returns_default_subset_for_one_reaction():
    result = load_fewshot_examples("question")
    kinds = [kind for kind, _ in result]
    assert kinds.count("good") == 2
    assert kinds.count("bad") == 1
    assert all(isinstance(post, str) and post for _, post in result)


def test_loader_pools_all_files_when_no_reaction():
    result = load_fewshot_examples()
    kinds = [kind for kind, _ in result]
    assert kinds.count("good") == 2
    assert kinds.count("bad") == 1


def test_loader_seeded_rng_is_deterministic():
    first = load_fewshot_examples(rng=random.Random(1))
    second = load_fewshot_examples(rng=random.Random(1))
    assert first == second


def test_loader_unknown_reaction_returns_empty():
    assert load_fewshot_examples("not_a_reaction") == []


def test_loader_never_returns_why():
    result = load_fewshot_examples("question")
    data = _load("question")
    whys = {item["why"] for kind in ("good", "bad") for item in data[kind]}
    for _, post in result:
        assert post not in whys


# Refresh 1 Jan 2027 (Unwritten Notes voice): good examples must pass
# the live gate of their consuming path (validate_post, the JSON
# pool path) and carry the current contract, not the old template:
# 2-3 sentences, at most 2 figures, no em dash, no seven-day
# phrasing, no worn images, lowercase except cashtags. Bad examples
# must fail for the class their "why" labels: the live gate where it
# covers the class, otherwise the class pattern itself (buy advice /
# prediction / seven-day template are prompt-contract violations the
# deterministic gate does not scan for).
from generators.quality_gate import validate_post

_FIGURE_RE = re.compile(r"\d+(?:\.\d+)?")
_WORN_IMAGES = ("the tide", "guest", "door", "promise", "crowd")
_ADVICE_RE = re.compile(
    r"\b(buy now|get in|will double|will continue|only the beginning|"
    r"matter of time|starts now|chasing|positioned|positioning)\b",
    re.IGNORECASE)


@pytest.mark.parametrize("reaction", REACTIONS)
def test_good_posts_pass_live_gate_and_voice_contract(reaction):
    for item in _load(reaction)["good"]:
        post = item["post"]
        symbol = re.match(r"\$([A-Z0-9]+)", post).group(1)
        ok, reason = validate_post(post, symbol=symbol)
        assert ok, f"{reaction}: good example fails gate: {reason}"
        assert len(_FIGURE_RE.findall(post)) <= 2, reaction
        sentences = re.split(r"(?<=[.!?])\s+", post.strip())
        assert 2 <= len(sentences) <= 3, f"{reaction}: {len(sentences)} sentences"
        assert "\u2014" not in post, reaction
        lowered = post.lower()
        assert "seven-day" not in lowered and "7-day" not in lowered
        for image in _WORN_IMAGES:
            assert not re.search(rf"\b{image}\b", lowered), (
                f"{reaction}: worn image {image!r}")
        # Prompt rule: lowercase everything except $SYMBOL / tickers.
        body = re.sub(r"\$[A-Z0-9]+", "", post)
        body = re.sub(r"\bBTC\b", "", body)
        assert body == body.lower(), f"{reaction}: not lowercase: {post[:60]}"


@pytest.mark.parametrize("reaction", REACTIONS)
def test_bad_posts_fail_for_their_labelled_class(reaction):
    # Round 11 B-R11-3: every bad example must fail the LIVE gate
    # itself (buy-advice/prediction is now a gate class), not just
    # match a test-side pattern.
    for item in _load(reaction)["bad"]:
        post = item["post"]
        symbol = re.search(r"\$([A-Z0-9]+)", post).group(1)
        ok, reason = validate_post(post, symbol=symbol)
        assert not ok, (
            f"{reaction}: bad example passes live gate: {post[:80]}")


# Round 11 B-R11-3: good examples must satisfy the prompt contract
# they teach (post_generator opening/person rules), executed here:
# cashtag first, reaction voice after it, NOT a plain price-move
# sentence (price verb + figure up front), no "you"/"we", and no
# spelled-out quantities evading the figure cap.
_PRICE_VERBS = (
    "gained|climbed|rose|fell|dropped|jumped|surged|moved|drifted|"
    "ended|traded|slipped|is|was|has|have")
_MECHANICAL_OPENING_RE = re.compile(
    rf"^\$[A-Z0-9]+ (?:{_PRICE_VERBS})\b[^.]*?\d", re.IGNORECASE)
_SPELLED_NUMBER_RE = re.compile(
    r"\b(two|three|four|five|six|seven|eight|nine|ten)\s+"
    r"(times|sessions|weeks|days|points|hours)\b"
    r"|\b(double|twice)\b|\ba (third|half|quarter)\b",
    re.IGNORECASE)


@pytest.mark.parametrize("reaction", REACTIONS)
def test_good_posts_satisfy_opening_and_person_contract(reaction):
    for item in _load(reaction)["good"]:
        post = item["post"]
        assert not _MECHANICAL_OPENING_RE.match(post), (
            f"{reaction}: mechanical price-move opening: {post[:80]}")
        # The first figure must not arrive in the opening clause's
        # first words: reaction first, number as evidence after.
        first_sentence = post.split(".")[0]
        words_before_figure = re.split(r"\d", first_sentence)[0].split()
        assert len(words_before_figure) >= 6, (
            f"{reaction}: figure before reaction voice: {post[:80]}")
        lowered = post.lower()
        assert not re.search(r"\byou\b", lowered), reaction
        assert not re.search(r"\bwe\b", lowered), reaction
        assert not _SPELLED_NUMBER_RE.search(post), (
            f"{reaction}: spelled-out quantity: {post[:80]}")
