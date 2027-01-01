"""Content-brain wiring tests.

Covers the loader (generators/content_brain.py) and the prompt
injection (build_shortpost_prompt / build_longform_prompt), plus two
pins that the validator is UNCHANGED by this branch:

- the 19 passing DeepSeek ship-leg posts still validate;
- the 4 passing iter1 fixture articles still collect zero gate
  failures under the current gates — including the iter1 COMP
  article, whose Conflict carries the soft-ranking variant
  "favors a bearish account" that the new article prompt bans
  but no gate catches yet (rules.md §7, follow-up, not this
  branch).

The two pins read the recorded evidence dirs and skip when they
are absent (they are measurement evidence, not repo fixtures).
"""
import json
from pathlib import Path

import pytest

from generators import content_brain as cb

REPO_ROOT = Path(__file__).resolve().parent.parent
BRAIN_DIR = REPO_ROOT / "content-brain"
BRAIN_FILES = ("README.md", "hooks.md", "skeletons.md",
               "post-patterns.md", "examples.md", "rules.md",
               "distilled.md")
SHIP_CASES = Path.home() / "workspace" / "deepseek-ship" / "batches" \
    / "deepseek-ship" / "cases"
ARTICLE_DIR = Path.home() / "workspace" / "article-repetition-d1d7-iter1" \
    / "after" / "articles"
PACK_DIR = Path.home() / "workspace" / "article-refinement" \
    / "five-char" / "packs"


@pytest.fixture(autouse=True)
def _reset_brain_env(monkeypatch):
    monkeypatch.delenv("SQ_ALPHA_CONTENT_BRAIN_DIR", raising=False)
    cb.reload_brain()
    yield
    monkeypatch.delenv("SQ_ALPHA_CONTENT_BRAIN_DIR", raising=False)
    cb.reload_brain()


def _write_digest(tmp_path, shortpost="SHORTPOST GUIDANCE",
                  article="ARTICLE GUIDANCE"):
    tmp_path.joinpath("distilled.md").write_text(
        f"## shortpost\n\n{shortpost}\n\n## article\n\n{article}\n",
        encoding="utf-8")
    return tmp_path


def test_brain_files_present_in_repo():
    """The five brain files + the digest ship in content-brain/."""
    for name in BRAIN_FILES:
        assert (BRAIN_DIR / name).is_file(), name


def test_digest_sections_nonempty():
    status = cb.brain_status()
    assert status["exists"] is True
    assert status["fallback"] is False
    assert status["shortpost_chars"] > 500
    assert status["article_chars"] > 500
    assert "guest" in cb.shortpost_brain_block()
    assert "settlement consequences" in cb.article_brain_block()
    # Digest lines wrap; normalize whitespace before phrase checks.
    article_block = " ".join(cb.article_brain_block().split())
    assert "in implication rather than inventory" in article_block
    assert ("for each missing item, say what it would show AND what it "
            "would mean" not in article_block)


def test_loader_reads_tmp_digest(monkeypatch, tmp_path):
    _write_digest(tmp_path, "alpha-one", "beta-two")
    monkeypatch.setenv("SQ_ALPHA_CONTENT_BRAIN_DIR", str(tmp_path))
    cb.reload_brain()
    assert cb.shortpost_brain_block() == "alpha-one"
    assert cb.article_brain_block() == "beta-two"
    assert cb.brain_status()["fallback"] is False


def test_loader_falls_back_when_dir_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("SQ_ALPHA_CONTENT_BRAIN_DIR",
                       str(tmp_path / "no-such-dir"))
    cb.reload_brain()
    status = cb.brain_status()
    assert status["exists"] is False
    assert status["fallback"] is True
    # Fallback still carries the same guidance intent.
    assert "metaphor is optional" in cb.shortpost_brain_block()
    assert "settlement consequences" in cb.article_brain_block()


def test_loader_falls_back_when_digest_unparseable(monkeypatch, tmp_path):
    tmp_path.joinpath("distilled.md").write_text(
        "# no sections here\n\njust prose\n", encoding="utf-8")
    monkeypatch.setenv("SQ_ALPHA_CONTENT_BRAIN_DIR", str(tmp_path))
    cb.reload_brain()
    assert cb.brain_status()["fallback"] is True
    assert cb.shortpost_brain_block()


def test_loader_reloads_on_edit(monkeypatch, tmp_path):
    _write_digest(tmp_path, "version-one", "article-one")
    monkeypatch.setenv("SQ_ALPHA_CONTENT_BRAIN_DIR", str(tmp_path))
    assert cb.shortpost_brain_block() == "version-one"
    _write_digest(tmp_path, "version-two", "article-one")
    # No reload_brain() call: the mtime-keyed cache must pick it up.
    assert cb.shortpost_brain_block() == "version-two"


def test_shortpost_prompt_carries_brain_block():
    from generators.shortpost import build_shortpost_prompt

    token = {"symbol": "ETH"}
    snapshot = {"price": 1454.88, "change_24h": 1.3,
                "volume_ratio": 0.64}
    prompt = build_shortpost_prompt(token, snapshot, category="HOT")
    assert "CONTENT BRAIN" in prompt
    assert "worn out across recent batches" in prompt
    assert prompt.index("CONTENT BRAIN") < prompt.index("DATA — verified")


def test_shortpost_prompt_uses_fallback_when_brain_missing(
        monkeypatch, tmp_path):
    from generators.shortpost import build_shortpost_prompt

    monkeypatch.setenv("SQ_ALPHA_CONTENT_BRAIN_DIR",
                       str(tmp_path / "no-such-dir"))
    cb.reload_brain()
    prompt = build_shortpost_prompt({"symbol": "ETH"}, {},
                                    category="HOT")
    assert "CONTENT BRAIN" in prompt
    assert "metaphor is optional" in prompt


def test_shortpost_prompt_does_not_carry_full_brain():
    """The whole brain (~18.5k tokens) must never be injected:
    a long verbatim example line from examples.md stays out."""
    from generators.shortpost import build_shortpost_prompt

    prompt = build_shortpost_prompt({"symbol": "ETH"}, {},
                                    category="HOT")
    assert "It jumped 17.1% in 24 h" not in prompt
    assert "a quiet crowd that refuses to disperse" not in prompt
    assert len(prompt) < 7000  # chars; production prompt ~3.9k


def test_longform_prompt_carries_brain_block():
    from generators.post_generator import build_longform_prompt

    pack = json.loads((PACK_DIR / "bullish_breakout_ALGO_pack_used.json")
                      .read_text()) if PACK_DIR.exists() else None
    if pack is None:
        pytest.skip("article fixture packs absent")
    prompt = build_longform_prompt(
        {"symbol": "ALGO",
         "price_change_percent": pack["facts"].get("change_24h")},
        "GAINERS", research_pack=pack)
    assert "CONTENT BRAIN" in prompt
    assert "settlement consequences" in prompt
    assert prompt.index("CONTENT BRAIN") < prompt.index("DATA ROLES")


@pytest.mark.skipif(not SHIP_CASES.exists(),
                    reason="deepseek-ship evidence absent")
def test_validator_unchanged_on_ship_leg_posts():
    """The 19 passing DeepSeek ship-leg posts still validate."""
    from types import SimpleNamespace

    from generators.shortpost import validate_shortpost

    checked = 0
    for path in sorted(SHIP_CASES.glob("*_deepseek.json")):
        rec = json.loads(path.read_text())
        if rec.get("outcome") != "PASS":
            continue
        snap = SimpleNamespace(
            volume_ratio=rec["snapshot_dict"].get("volume_ratio"),
            range_position=rec["snapshot_dict"].get("range_position"),
            btc_change=rec["snapshot_dict"].get("btc_change"))
        ok, _reason = validate_shortpost(
            rec["post"], rec["symbol"], rec["token"], snap,
            rec["snapshot_dict"])
        assert ok, f"{rec['symbol']}: {_reason}"
        checked += 1
    assert checked == 19


@pytest.mark.skipif(not ARTICLE_DIR.exists(),
                    reason="article iter1 evidence absent")
def test_validator_unchanged_on_iter1_articles():
    """The 4 passing iter1 fixture articles still collect no
    failures — including COMP, whose 'favors a bearish account'
    the new prompt bans but no gate catches yet. Sole exception
    since 1 Jan 2027: the em-dash gate reports RWUSD's opening,
    a verbatim record that predates the ban."""
    from generators.json_validate import collect_article_failures

    stems = ("bullish_breakout_ALGO", "bearish_collapse_COMP",
             "sideways_accumulation_RWUSD", "conflicting_signals_CREAM")
    for stem in stems:
        article = json.loads(
            (ARTICLE_DIR / f"{stem}_article.json").read_text())
        pack = json.loads(
            (PACK_DIR / f"{stem}_pack_used.json").read_text())
        failures = collect_article_failures(article, pack["facts"], pack)
        if stem == "sideways_accumulation_RWUSD":
            assert failures == [("em_dash:opening", "1", "opening")]
        else:
            assert failures == [], f"{stem}: {failures}"
    # The gap itself, documented: the soft-ranking variant is
    # present in the COMP text and uncaught by the gates.
    comp = json.loads(
        (ARTICLE_DIR / "bearish_collapse_COMP_article.json").read_text())
    assert "favors a bearish account" in comp["conflict"]
