# storage/post_counter.py
import json
import os
import time
from datetime import datetime, timedelta
from config import POST_COUNTER_FILE, DAILY_POST_LIMIT, WIB
from storage.atomic_json import (
    atomic_write_json, valid_count, window_key_status)

# Reset hour in WIB (GMT+7)
RESET_HOUR = 7  # jam 7 pagi

def _get_reset_time() -> datetime:
    """Get today's reset time (7 AM WIB, timezone-aware)."""
    now = datetime.now(WIB)
    reset = datetime(now.year, now.month, now.day, RESET_HOUR, 0, 0, tzinfo=WIB)
    if now >= reset:
        return reset
    else:
        return reset - timedelta(days=1)

def get_reset_window_key(now=None) -> str:
    """Key of the current 07:00 WIB reset window (not calendar
    day). Shared by the post/format counters and the pool-round
    budget (rebuild spec §4.7) so every daily budget rolls over
    at the same moment."""
    if now is None:
        reset_time = _get_reset_time()
    else:
        if now.tzinfo is None:
            now = now.replace(tzinfo=WIB)
        else:
            now = now.astimezone(WIB)
        reset_time = datetime(now.year, now.month, now.day,
                              RESET_HOUR, 0, 0, tzinfo=WIB)
        if now < reset_time:
            reset_time -= timedelta(days=1)
    return reset_time.strftime("%Y-%m-%d_%H:%M")

def _get_today_key() -> str:
    """Get key based on reset time (not calendar day)"""
    return get_reset_window_key()

def get_today_posts() -> int:
    """Posts counted in the current window. Missing file or a stale
    reset_key is a fresh window (0). Corrupt state fails CLOSED:
    the daily limit itself, so can_post() is False and the damage
    is visible instead of silently resetting the cap (audit A3)."""
    if not os.path.exists(POST_COUNTER_FILE):
        return 0
    try:
        with open(POST_COUNTER_FILE, 'r') as f:
            data = json.load(f)
    except Exception:
        print("  ⚠️ COUNTER_CORRUPT|post_counter unreadable, "
              "failing closed at daily limit")
        return DAILY_POST_LIMIT
    if not isinstance(data, dict):
        print("  ⚠️ COUNTER_CORRUPT|post_counter not a dict, "
              "failing closed at daily limit")
        return DAILY_POST_LIMIT
    status = window_key_status(data.get("reset_key"),
                                _get_today_key())
    count = data.get("square_count")
    if status == "corrupt" or not valid_count(count):
        # Missing/garbage/future window key or missing count is
        # corrupt state, not a fresh window (audit A3/A4-R).
        print(f"  ⚠️ COUNTER_CORRUPT|reset_key="
              f"{data.get('reset_key')!r} square_count={count!r}, "
              "failing closed at daily limit")
        return DAILY_POST_LIMIT
    if status == "stale":
        return 0
    return count

def _read_counter_data() -> dict:
    if not os.path.exists(POST_COUNTER_FILE):
        return {}
    try:
        with open(POST_COUNTER_FILE, 'r') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def get_last_published_at():
    """Epoch seconds of the last successful publish, or None.

    Persisted in post_counter.json at POSTED time (rebuild spec
    §4.6) so the publish-gap floor survives restarts. Read
    regardless of reset_key: the floor also applies across the
    07:00 WIB reset."""
    value = _read_counter_data().get("last_published_at")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        print(f"  ⚠️ COUNTER_CORRUPT|last_published_at={value!r}, "
              "treating as now")
        return time.time()
    try:
        stamp = float(value)
    except (TypeError, ValueError):
        stamp = float("nan")
    if stamp != stamp or stamp in (float("inf"), float("-inf")) \
            or stamp < 0:
        # Corrupt stamp: fail closed on cadence — treat the last
        # publish as now, so the gap floor applies from here.
        print(f"  ⚠️ COUNTER_CORRUPT|last_published_at={value!r}, "
              "treating as now")
        return time.time()
    return stamp

def increment_post_counter(published_at=None):
    """Count one published post and stamp last_published_at.

    Called by schedulers/poster.py on Square success — that is
    the POSTED moment §4.6 persists. `published_at` (epoch
    seconds) defaults to now and exists for tests."""
    today_key = _get_today_key()
    current = get_today_posts()

    data = {
        "reset_key": today_key,
        "square_count": current + 1,
        "last_updated": datetime.now(WIB).isoformat(),
        "last_published_at": (time.time() if published_at is None
                              else float(published_at)),
    }

    atomic_write_json(POST_COUNTER_FILE, data)

def can_post() -> bool:
    return get_today_posts() < DAILY_POST_LIMIT

def get_seconds_until_reset() -> int:
    """Seconds until next reset (7 AM WIB)"""
    now = datetime.now(WIB)
    reset = datetime(now.year, now.month, now.day, RESET_HOUR, 0, 0, tzinfo=WIB)
    if now >= reset:
        reset += timedelta(days=1)
    return int((reset - now).total_seconds())

def reset_counter():
    """Force reset counter to zero (called after sleep)"""
    today_key = _get_today_key()
    data = {
        "reset_key": today_key,
        "square_count": 0,
        "last_updated": datetime.now(WIB).isoformat()
    }
    # The publish-gap floor (§4.6) spans the reset: keep the last
    # publish stamp instead of wiping it with the count.
    last_published_at = get_last_published_at()
    if last_published_at is not None:
        data["last_published_at"] = last_published_at
    atomic_write_json(POST_COUNTER_FILE, data)
    print("  🔄 Counter reset to 0")


def mark_daily_limit_reached():
    """Record the daily limit as reached (server-side Square
    220009): local count may lag the server, but the limit is real,
    so can_post() goes False everywhere and check_and_sleep parks
    the generator too (audit A8-R). Preserves last_published_at."""
    data = {
        "reset_key": _get_today_key(),
        "square_count": DAILY_POST_LIMIT,
        "last_updated": datetime.now(WIB).isoformat(),
    }
    last_published_at = get_last_published_at()
    if last_published_at is not None:
        data["last_published_at"] = last_published_at
    atomic_write_json(POST_COUNTER_FILE, data)
