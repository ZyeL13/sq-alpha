# storage/post_counter.py
import json
import os
import time
from datetime import datetime, timedelta
from config import POST_COUNTER_FILE, DAILY_POST_LIMIT, WIB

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
    if not os.path.exists(POST_COUNTER_FILE):
        return 0
    try:
        with open(POST_COUNTER_FILE, 'r') as f:
            data = json.load(f)
            if data.get("reset_key") == _get_today_key():
                return data.get("square_count", 0)
    except:
        pass
    return 0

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
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None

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

    os.makedirs(os.path.dirname(POST_COUNTER_FILE), exist_ok=True)
    with open(POST_COUNTER_FILE, 'w') as f:
        json.dump(data, f, indent=2)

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
    os.makedirs(os.path.dirname(POST_COUNTER_FILE), exist_ok=True)
    with open(POST_COUNTER_FILE, 'w') as f:
        json.dump(data, f, indent=2)
    print("  🔄 Counter reset to 0")
