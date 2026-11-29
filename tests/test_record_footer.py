# tests/test_record_footer.py — the Chronicles record line (v2).
"""format_record_line renders the snapshot's key metrics as one
compact footer line (price · change · volume · range position),
for the coordinator to wire in at integration. It never assembles
itself into article text."""
import json
from pathlib import Path

from generators.record_footer import format_record_line

FIXTURES = Path(__file__).parent / "fixtures"


def _pack_facts():
    with open(FIXTURES / "pyr_research_pack.json") as f:
        return json.load(f)["facts"]


def test_record_line_pyr_example():
    """The task's example shape, from the PYR research pack."""
    assert format_record_line({}, _pack_facts()) == (
        "Record: $0.0210 · -48.8% · $0.5M vol · 7.1% of range")


def test_record_line_ssv():
    """SSV fixture numbers (high $2.35, low $1.53, price $2.32)."""
    ssv = {"price": 2.32, "change_24h": 51.6, "volume_24h": 5_800_000,
           "range_position": 0.963}
    assert format_record_line({}, ssv) == (
        "Record: $2.32 · +51.6% · $5.8M vol · 96.3% of range")


def test_record_line_token_fallback_and_snapshot_wins():
    """Token fills gaps; snapshot facts win when both are present."""
    token = {"price": 0.021, "price_change_percent": -48.8,
             "volume_24h": 500_000, "range_position": 0.0714}
    assert format_record_line(token, {}) == (
        "Record: $0.0210 · -48.8% · $0.5M vol · 7.1% of range")
    assert format_record_line(token, {"price": 0.030}) == (
        "Record: $0.0300 · -48.8% · $0.5M vol · 7.1% of range")


def test_record_line_omits_missing_metrics():
    """A missing metric is omitted, never invented; nothing at all
    yields an empty string (nothing to wire in)."""
    assert format_record_line({}, {"price": 2.32}) == "Record: $2.32"
    assert format_record_line({}, {"change_24h": -48.8,
                                   "volume_24h": 45_000}) == (
        "Record: -48.8% · $45.0K vol")
    assert format_record_line({}, {}) == ""
    assert format_record_line(None, None) == ""


def test_record_line_range_position_already_percent():
    """A range position above 1 is already a percent, used as-is
    (same convention as _article_numbers)."""
    assert format_record_line({}, {"price": 2.32,
                                   "range_position": 96.3}) == (
        "Record: $2.32 · 96.3% of range")


def test_record_line_small_price_precision():
    """Sub-cent prices keep the anchor precision (7 decimals below
    $0.001), matching the prompt's number formatting."""
    assert format_record_line({}, {"price": 0.0001234}) == (
        "Record: $0.0001234")
