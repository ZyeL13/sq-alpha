"""One-line record footer for Chronicles articles (v2).

`format_record_line(token, snapshot_dict)` renders a snapshot's key
metrics as a single compact line — the record the article argues
from, kept out of the narrative so the body never has to dump
numbers like a table moved into paragraphs:

    Record: $0.0210 · -48.8% · $0.5M vol · 7.1% of range

The coordinator wires this line in at integration (footer, not
body); this module only formats it, and never assembles it into
article text itself. `snapshot_dict` (the research pack's facts)
wins over `token` for every metric; a missing metric is omitted
rather than invented, and a snapshot with no metrics at all yields
an empty string (nothing to wire in).
"""


def _fmt_price(price: float) -> str:
    """Same precision as generators.post_generator._fmt_price."""
    if price < 0.001:
        return f"${price:.7f}"
    if price < 1:
        return f"${price:.4f}"
    return f"${price:.2f}"


def _fmt_money(value: float) -> str:
    """Compact money: $0.5M / $45.0K / $800. Millions from $100K so
    a $500K volume reads $0.5M, as in the PYR example line."""
    if value >= 100_000:
        return f"${value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"${value / 1_000:.1f}K"
    return f"${value:.0f}"


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def format_record_line(token, snapshot_dict) -> str:
    """One compact record line: price · change · volume · range
    position, in that order, omitting any metric that is missing
    from both `snapshot_dict` and `token`.

    Range position is a 0..1 fraction in the snapshot (converted to
    a percent here); a value above 1 is already a percent and is
    used as-is, mirroring _article_numbers.
    """
    snap = snapshot_dict or {}
    tok = token or {}

    price = _as_float(snap.get("price"))
    if price is None:
        price = _as_float(tok.get("price"))
    change = _as_float(snap.get("change_24h"))
    if change is None:
        change = _as_float(tok.get("price_change_percent"))
    volume = _as_float(snap.get("volume_24h"))
    if volume is None:
        volume = _as_float(tok.get("volume_24h"))
    position = _as_float(snap.get("range_position"))
    if position is None:
        position = _as_float(tok.get("range_position"))
    if position is not None and position <= 1:
        position *= 100

    parts = []
    if price is not None:
        parts.append(_fmt_price(price))
    if change is not None:
        parts.append(f"{change:+.1f}%")
    if volume is not None:
        parts.append(f"{_fmt_money(volume)} vol")
    if position is not None:
        parts.append(f"{position:.1f}% of range")
    if not parts:
        return ""
    return "Record: " + " · ".join(parts)
