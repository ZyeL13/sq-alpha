"""Content-brain seven-day line (rebuild spec §6 companion):
the digest, its source rule, and the loader fallback all carry
the volume-comparison wording; the old instruction is gone."""
from pathlib import Path

from generators.content_brain import _FALLBACK_SHORTPOST, reload_brain

BRAIN = Path(__file__).parent.parent / "content-brain"


def test_distilled_volume_comparison_line():
    text = (BRAIN / "distilled.md").read_text()
    assert "against its weekly average" in text
    assert "heavier turnover than usual" in text
    assert 'Write "seven-day", never "7-day"' not in text


def test_rules_source_carries_the_rule():
    text = (BRAIN / "rules.md").read_text()
    assert "Volume comparison without a stock phrase" in text
    assert "against its weekly average" in text


def test_fallback_block_matches():
    assert "against its weekly average" in _FALLBACK_SHORTPOST
    assert 'Write "seven-day"' not in _FALLBACK_SHORTPOST


def test_loader_serves_new_line():
    status = reload_brain()
    assert status["fallback"] is False
    from generators.content_brain import shortpost_brain_block

    block = shortpost_brain_block()
    assert "against its weekly average" in block
    assert 'Write "seven-day", never "7-day"' not in block
