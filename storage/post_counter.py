# storage/post_counter.py
import os
import time
from datetime import datetime, timedelta
from config import POST_COUNTER_FILE, DAILY_POST_LIMIT, WIB
from storage.atomic_json import (
    atomic_write_json, load_json_strict, valid_count,
    window_key_status)
from storage.state_lock import state_lock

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
        data = load_json_strict(POST_COUNTER_FILE)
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
    if data.get("limit_marked") is True:
        # Server-side limit mark (220009): survives stale
        # increments/releases, which must never erase it (A8-R2).
        return max(count, DAILY_POST_LIMIT)
    return count

def _read_counter_data() -> dict:
    if not os.path.exists(POST_COUNTER_FILE):
        return {}
    try:
        data = load_json_strict(POST_COUNTER_FILE)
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

def _write_counter(count, limit_marked=False, published_at=None):
    """Persist counter state. Caller holds the state lock.
    Persist failure raises: a swallowed failure re-grants the
    slot on restart (audit round 9 post-counter)."""
    data = {
        "reset_key": _get_today_key(),
        "square_count": count,
        "limit_marked": bool(limit_marked),
        "last_updated": datetime.now(WIB).isoformat(),
    }
    stamp = (float(published_at) if published_at is not None
             else get_last_published_at())
    if stamp is not None:
        data["last_published_at"] = stamp
    atomic_write_json(POST_COUNTER_FILE, data)


def _limit_marked() -> bool:
    data = _read_counter_data()
    return (window_key_status(data.get("reset_key"),
                               _get_today_key()) == "current"
            and data.get("limit_marked") is True)


def increment_post_counter(published_at=None):
    """Count one published post and stamp last_published_at.

    Legacy direct increment (tests, non-reserving callers). The
    read-modify-write runs under the cross-process state lock so
    parallel increments conserve exactly, and a limit mark is
    preserved, never erased by a stale increment (A8-R2)."""
    with state_lock(POST_COUNTER_FILE):
        current = get_today_posts()
        _write_counter(current + 1, _limit_marked(),
                       published_at=(time.time()
                                     if published_at is None
                                     else published_at))


def try_reserve_post_slot() -> bool:
    """Atomically claim one daily slot BEFORE publishing.

    Parallel publishers (threads or processes) cannot exceed
    DAILY_POST_LIMIT: the count, reservations included, is
    incremented under the state lock before any publish attempt.
    Confirm on success, release on failure. Persist/lock failure
    fails closed (False: do not publish)."""
    try:
        with state_lock(POST_COUNTER_FILE):
            current = get_today_posts()
            if current >= DAILY_POST_LIMIT:
                return False
            _write_counter(current + 1, _limit_marked())
            return True
    except Exception as e:
        print(f"  ⚠️ POST_COUNTER_RESERVE_FAILED|"
              f"{type(e).__name__}, failing closed")
        return False


def confirm_reserved_post(published_at=None) -> None:
    """Stamp last_published_at for a reserved slot that published.
    The count was already taken at reservation. Best-effort: the
    slot accounting itself is already persisted."""
    try:
        with state_lock(POST_COUNTER_FILE):
            _write_counter(get_today_posts(), _limit_marked(),
                           published_at=(time.time()
                                         if published_at is None
                                         else published_at))
    except Exception as e:
        print(f"  ⚠️ POST_COUNTER_CONFIRM_FAILED|{type(e).__name__}")


def release_post_slot() -> None:
    """Give back a reserved slot whose publish failed. Never
    erases a limit mark: while marked, the count stays at the
    limit (A8-R2 stale-increment class)."""
    try:
        with state_lock(POST_COUNTER_FILE):
            if _limit_marked():
                _write_counter(max(get_today_posts(),
                                   DAILY_POST_LIMIT), True)
                return
            _write_counter(max(0, get_today_posts() - 1), False)
    except Exception as e:
        print(f"  ⚠️ POST_COUNTER_RELEASE_FAILED|{type(e).__name__}")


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
    """Force reset counter to zero (called after sleep). The
    publish-gap floor (§4.6) spans the reset: _write_counter
    keeps the last publish stamp."""
    with state_lock(POST_COUNTER_FILE):
        _write_counter(0, False)
    print("  🔄 Counter reset to 0")


def mark_daily_limit_reached():
    """Record the daily limit as reached (server-side Square
    220009): local count may lag the server, but the limit is real,
    so can_post() goes False everywhere and check_and_sleep parks
    the generator too (audit A8-R). Preserves last_published_at."""
    with state_lock(POST_COUNTER_FILE):
        _write_counter(max(get_today_posts(), DAILY_POST_LIMIT),
                       True)
