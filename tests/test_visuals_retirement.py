"""PIL retirement (29 Nov 2026, zyel: "Pensiun total, tanpa PIL").

finalize_draft publishes with no bot-generated visuals at all
when VISUALS_ENABLED is off (the default): short-form goes
text-only, long-form goes cover-less, and banner/chart day-plan
arms both publish cleanly. Re-enabling the flag restores the
old rendering (reversibility). Rendering is stubbed to raise
if called, so any render attempt fails the test loudly.
No network, no LLM.
"""
import pytest

import schedulers.orchestrator as orch
from schedulers.snapshot import CardSnapshot


def _token(**overrides):
    token = {
        "symbol": "NOVA",
        "price": 1.29,
        "price_change_percent": 18.4,
        "volume_24h": 3_200_000,
        "high_24h": 1.35,
        "low_24h": 1.08,
        "btc_change_24h": 2.1,
        "timestamp": 1794634800,
    }
    token.update(overrides)
    return token


def _snapshot(token):
    return CardSnapshot(token=token,
                        closes=[1.09 + i * 0.01 for i in range(24)],
                        volume_7d_avg=1_000_000, btc_change=2.1)


def _image_draft(visual, mode):
    token = _token()
    return orch.Draft(
        content="$NOVA test post.",
        fmt="image",
        title=None,
        token=token,
        category="GAINERS",
        scores={},
        snapshot=_snapshot(token),
        card_type="volume_spike",
        reaction="smug",
        mode=mode,
        visual=visual,
    )


def _longform_draft():
    token = _token(symbol="PYR", price=0.021, price_change_percent=-48.8)
    article = {
        "title": "An Idiosyncratic Collapse With Little Confirmation",
        "stance": "BEARISH",
        "headline": "PYR Collapses 48.8%",
        "deck": "No catalyst found in the data.",
        "opening": "Something fell apart.",
        "development": "The token fell.",
        "hidden_context": "Volume was thin.",
        "conflict": "Two readings remain.",
        "unwritten": "What is missing?",
    }
    return orch.Draft(
        content="body", fmt="longform", title=article["title"],
        token=token, category="LOSERS", scores={},
        snapshot=_snapshot(token),
        article_json=article, research_pack=None,
        mode="deep-signal", visual="banner",
    )


def _no_render(monkeypatch):
    """Rendering must never run while visuals are retired."""
    def _boom(*a, **k):
        raise AssertionError("render called while VISUALS_ENABLED is off")
    monkeypatch.setattr(orch, "render_card", _boom)
    monkeypatch.setattr(orch._banner, "render_article_banner", _boom)


@pytest.mark.parametrize("visual,mode", [
    ("sketchnote card", "pulse"),
    ("annotated chart", "contrarian"),
    ("chart", "onchain"),
])
def test_short_form_publishes_text_only_when_retired(monkeypatch,
                                                    visual, mode):
    monkeypatch.setattr(orch, "VISUALS_ENABLED", False)
    _no_render(monkeypatch)
    draft = _image_draft(visual, mode)
    content, fmt, title, paths = orch.finalize_draft(draft)
    assert fmt == "short"
    assert paths is None
    assert content == draft.content


def test_banner_arm_publishes_without_images_when_retired(monkeypatch):
    monkeypatch.setattr(orch, "VISUALS_ENABLED", False)
    _no_render(monkeypatch)
    draft = _image_draft("banner", "pulse")
    content, fmt, title, paths = orch.finalize_draft(draft)
    assert fmt == "short"
    assert paths is None
    assert content == draft.content


def test_longform_publishes_coverless_when_retired(monkeypatch):
    monkeypatch.setattr(orch, "VISUALS_ENABLED", False)
    _no_render(monkeypatch)
    draft = _longform_draft()
    content, fmt, title, paths = orch.finalize_draft(draft)
    assert fmt == "longform"
    assert paths is None
    assert content == draft.content
    assert title == draft.title


def test_short_passthrough_unchanged_when_retired(monkeypatch):
    monkeypatch.setattr(orch, "VISUALS_ENABLED", False)
    _no_render(monkeypatch)
    draft = orch.Draft(content="$NOVA test post.", fmt="short",
                       title=None, token=_token(), category="GAINERS",
                       scores={})
    content, fmt, title, paths = orch.finalize_draft(draft)
    assert (fmt, paths, content) == ("short", None, "$NOVA test post.")


def test_image_renders_again_when_reenabled(monkeypatch):
    """Reversibility: flipping the flag back restores rendering."""
    monkeypatch.setattr(orch, "VISUALS_ENABLED", True)
    monkeypatch.setattr(orch, "render_card",
                        lambda *a, **k: "card.png")
    draft = _image_draft("sketchnote card", "pulse")
    _, fmt, _, paths = orch.finalize_draft(draft)
    assert fmt == "image"
    assert paths == ["card.png"]


def test_longform_cover_renders_again_when_reenabled(monkeypatch):
    """Reversibility: flipping the flag back restores the cover."""
    monkeypatch.setattr(orch, "VISUALS_ENABLED", True)
    monkeypatch.setattr(orch._banner, "render_article_banner",
                        lambda *a, **k: "banner.png")
    draft = _longform_draft()
    _, fmt, _, paths = orch.finalize_draft(draft)
    assert fmt == "longform"
    assert paths == ["banner.png"]
