# storage/format_counter.py — per-format daily counts (V3 Phase 2).
#
# Mirrors storage/post_counter.py: a small JSON file in cache/ (a
# Docker volume, so counts survive restarts), keyed by the same
# 07:00 WIB reset window. Counts are incremented when a post of
# that format is SCHEDULED — scheduling is the commitment point.
# Queue rows are deleted on claim, so queue-only counting would
# undercount; a scheduled post that later gets stale-dropped still
# consumed its slot, which is acceptable and simpler.
#
# Only "image" and "longform" are counted; "short" is the default
# and is bounded by DAILY_POST_LIMIT instead. A stale reset_key
# reads as zero for both formats, so no explicit reset call is
# needed at the 07:00 rollover.
import os
from datetime import datetime, timedelta

from config import FORMAT_COUNTER_FILE, WIB
from storage.atomic_json import (
    atomic_write_json, load_json_strict, valid_count,
    window_key_status)
from storage.post_counter import RESET_HOUR
from storage.state_lock import state_lock

_FORMATS = ("image", "longform")


def _get_today_key() -> str:
    """Same reset-window key as post_counter: the 07:00 WIB reset
    that started the current posting day. RESET_HOUR stays the
    single source of truth in storage/post_counter.py."""
    now = datetime.now(WIB)
    reset = datetime(now.year, now.month, now.day, RESET_HOUR, 0, 0, tzinfo=WIB)
    if now < reset:
        reset -= timedelta(days=1)
    return reset.strftime("%Y-%m-%d_%H:%M")


def get_format_counts() -> dict:
    """Today's scheduled per-format counts: {"image": n, "longform": n}."""
    counts = {fmt: 0 for fmt in _FORMATS}
    if not os.path.exists(FORMAT_COUNTER_FILE):
        return counts
    try:
        data = load_json_strict(FORMAT_COUNTER_FILE)
    except Exception:
        data = None
    if not isinstance(data, dict):
        # Corrupt state fails CLOSED: caps read as exhausted
        # instead of silently resetting to zero (audit A3).
        print("  ⚠️ COUNTER_CORRUPT|format_counter unreadable, "
              "format caps failing closed")
        return {fmt: 10 ** 9 for fmt in _FORMATS}
    status = window_key_status(data.get("reset_key"),
                                _get_today_key())
    if status == "corrupt" or any(
            not valid_count(data.get(fmt)) for fmt in _FORMATS):
        # Missing/garbage/future window key or missing count is
        # corrupt state, not a fresh window (audit A3/A4-R).
        print("  ⚠️ COUNTER_CORRUPT|format_counter state "
              f"reset_key={data.get('reset_key')!r}, "
              "format caps failing closed")
        return {f: 10 ** 9 for f in _FORMATS}
    if status == "current":
        for fmt in _FORMATS:
            counts[fmt] = data[fmt]
    return counts


def increment_format_count(fmt: str) -> None:
    """Record one scheduled post of format fmt. No-op for "short"
    and unknown formats. The cross-process state lock serialises
    the read-modify-write across threads AND processes (audit
    round 9); persist failure raises, never swallowed."""
    if fmt not in _FORMATS:
        return
    with state_lock(FORMAT_COUNTER_FILE):
        counts = get_format_counts()
        counts[fmt] += 1
        data = {
            "reset_key": _get_today_key(),
            "last_updated": datetime.now(WIB).isoformat(),
            **counts,
        }
        atomic_write_json(FORMAT_COUNTER_FILE, data)
