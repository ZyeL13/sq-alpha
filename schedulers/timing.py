# schedulers/timing.py
import os
import random
import sys
from datetime import datetime, timedelta

from config import WIB

# Experiment post window (14-day experiment charter): when the
# EXPERIMENT_POST_WINDOW env var holds a parseable "HH:MM-HH:MM"
# range (WIB), primary posts may only be scheduled/posted inside
# it; otherwise the window is OFF and all behaviour is byte-identical
# to today. Unparseable values (empty, wrong shape, out-of-range
# hours/minutes, start >= end) mean OFF, never a crash.
EXPERIMENT_WINDOW_ENV = "EXPERIMENT_POST_WINDOW"


def _parse_experiment_window():
    """Parse EXPERIMENT_POST_WINDOW into ((sh, sm), (eh, em)).

    Returns None when the env var is empty or unparseable. Overnight
    windows (start >= end) are not supported and parse as None.
    """
    raw = (os.environ.get(EXPERIMENT_WINDOW_ENV) or "").strip()
    if not raw or "-" not in raw:
        return None
    start_s, end_s = raw.split("-", 1)
    try:
        sh, sm = (int(p) for p in start_s.split(":"))
        eh, em = (int(p) for p in end_s.split(":"))
    except ValueError:
        return None
    if not (0 <= sh < 24 and 0 <= sm < 60 and 0 <= eh < 24 and 0 <= em < 60):
        return None
    if (sh, sm) >= (eh, em):
        return None
    return (sh, sm), (eh, em)


def experiment_window_active() -> bool:
    """True only when EXPERIMENT_POST_WINDOW parses as HH:MM-HH:MM."""
    return _parse_experiment_window() is not None


def _as_wib(now):
    """None -> now (WIB); naive -> assumed WIB; aware -> converted."""
    if now is None:
        return datetime.now(WIB)
    if now.tzinfo is None:
        return now.replace(tzinfo=WIB)
    return now.astimezone(WIB)


def _window_bounds(now):
    """(start, end) datetimes for `now`'s WIB day, or None."""
    parsed = _parse_experiment_window()
    if parsed is None:
        return None
    (sh, sm), (eh, em) = parsed
    start = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
    end = now.replace(hour=eh, minute=em, second=0, microsecond=0)
    return start, end


def in_experiment_window(now=None) -> bool:
    """True when `now` (default: now, WIB) falls inside the window.

    The window end is exclusive: at exactly the end time the window
    has closed. False when the window is inactive.
    """
    now = _as_wib(now)
    bounds = _window_bounds(now)
    if bounds is None:
        return False
    start, end = bounds
    return start <= now < end


def next_experiment_window_start(now=None) -> datetime:
    """The next window start at/after `now` (WIB-aware).

    Today's start when `now` is before it, else tomorrow's start.
    Callers only use this when the window is active; with no window
    configured it returns `now` unchanged.
    """
    now = _as_wib(now)
    bounds = _window_bounds(now)
    if bounds is None:
        return now
    start, _end = bounds
    if now < start:
        return start
    return start + timedelta(days=1)


# Quiet hours (rebuild spec §4.4): QUIET_HOURS="HH:MM-HH:MM" (WIB)
# is a sleep window with no generating, scheduling, or posting —
# production "00:00-06:00". Deliberately separate from the
# experiment window above: experiment_active() turns the rotation
# on with the window, and clamp_to_experiment_window piles every
# shifted post onto the window start. Empty/unparseable = OFF and
# behaviour is byte-identical to today. Unlike the experiment
# window, an overnight range (start > end, e.g. "23:00-06:00") is
# supported; start == end is invalid and means OFF.
QUIET_HOURS_ENV = "QUIET_HOURS"


def _parse_quiet_hours():
    """Parse QUIET_HOURS into ((sh, sm), (eh, em)) or None.

    Empty = off. A non-empty unparseable value fails CLOSED to the
    production window 00:00-06:00 with a loud warning — a typo
    must not silently delete the sleep window (audit A2 class)."""
    raw = (os.environ.get(QUIET_HOURS_ENV) or "").strip()
    if not raw:
        return None
    if "-" not in raw:
        print(f"⚠️ CONFIG|QUIET_HOURS={raw!r} invalid, "
              "using 00:00-06:00", file=sys.stderr)
        return (0, 0), (6, 0)
    start_s, end_s = raw.split("-", 1)
    try:
        sh, sm = (int(p) for p in start_s.split(":"))
        eh, em = (int(p) for p in end_s.split(":"))
    except ValueError:
        print(f"⚠️ CONFIG|QUIET_HOURS={raw!r} invalid, "
              "using 00:00-06:00", file=sys.stderr)
        return (0, 0), (6, 0)
    if not (0 <= sh < 24 and 0 <= sm < 60 and 0 <= eh < 24 and 0 <= em < 60):
        print(f"⚠️ CONFIG|QUIET_HOURS={raw!r} invalid, "
              "using 00:00-06:00", file=sys.stderr)
        return (0, 0), (6, 0)
    if (sh, sm) == (eh, em):
        print(f"⚠️ CONFIG|QUIET_HOURS={raw!r} invalid, "
              "using 00:00-06:00", file=sys.stderr)
        return (0, 0), (6, 0)
    return (sh, sm), (eh, em)


def quiet_hours_active() -> bool:
    """True only when QUIET_HOURS parses as HH:MM-HH:MM."""
    return _parse_quiet_hours() is not None


def _quiet_interval(now):
    """(start, end) datetimes of the quiet interval containing
    `now` (WIB-aware), or None when `now` is outside quiet hours
    or quiet hours are off. End is exclusive."""
    parsed = _parse_quiet_hours()
    if parsed is None:
        return None
    (sh, sm), (eh, em) = parsed
    start = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
    end = now.replace(hour=eh, minute=em, second=0, microsecond=0)
    if (sh, sm) < (eh, em):
        # Same-day window, e.g. 00:00-06:00.
        if start <= now < end:
            return start, end
        return None
    # Overnight window, e.g. 23:00-06:00.
    if now >= start:
        return start, end + timedelta(days=1)
    if now < end:
        return start - timedelta(days=1), end
    return None


def in_quiet_hours(now=None) -> bool:
    """True when `now` (default: now, WIB) is inside quiet hours."""
    return _quiet_interval(_as_wib(now)) is not None


def quiet_end(now=None):
    """End datetime (WIB) of the current quiet interval, or None
    when not currently in quiet hours."""
    interval = _quiet_interval(_as_wib(now))
    return interval[1] if interval else None


def seconds_until_quiet_end(now=None) -> float:
    """Seconds until quiet hours end; 0.0 when not in quiet."""
    now = _as_wib(now)
    interval = _quiet_interval(now)
    if interval is None:
        return 0.0
    return max(0.0, (interval[1] - now).total_seconds())


def shift_out_of_quiet(epoch_seconds, delay_seconds=None) -> float:
    """Shift a scheduled epoch time out of quiet hours (WIB).

    Inside quiet -> quiet end PLUS a distributed gap (the caller's
    already-drawn post delay, or a fresh get_post_delay() draw),
    never exactly the quiet end: clamp_to_experiment_window's
    pile-up on the window start is the pattern this avoids.
    Outside quiet (or quiet off) -> unchanged."""
    moment = datetime.fromtimestamp(epoch_seconds, tz=WIB)
    interval = _quiet_interval(moment)
    if interval is None:
        return epoch_seconds
    if delay_seconds is None:
        delay_seconds = get_post_delay()
    candidate = interval[1].timestamp() + delay_seconds
    # A gap longer than the awake window could land in the next
    # quiet interval; keep shifting (bounded) until clear.
    for _ in range(8):
        interval = _quiet_interval(
            datetime.fromtimestamp(candidate, tz=WIB))
        if interval is None:
            break
        candidate = interval[1].timestamp() + delay_seconds
    return candidate


def clamp_to_experiment_window(epoch_seconds) -> float:
    """Clamp a scheduled epoch time into the experiment window (WIB).

    Before today's window start -> today's start; after the window
    end -> tomorrow's start; inside -> unchanged. No-op when the
    window is inactive.
    """
    if _parse_experiment_window() is None:
        return epoch_seconds
    moment = datetime.fromtimestamp(epoch_seconds, tz=WIB)
    start, end = _window_bounds(moment)
    if moment < start:
        return start.timestamp()
    if moment >= end:
        return (start + timedelta(days=1)).timestamp()
    return epoch_seconds

# WIB (UTC+7)
def get_current_session() -> str:
    """Return current trading session based on WIB time"""
    hour = datetime.now(WIB).hour
    if 7 <= hour < 12:
        return "asia"
    elif 12 <= hour < 17:
        return "europe"
    elif 17 <= hour < 21:
        return "overlap"
    elif 21 <= hour < 24:
        return "us_late"
    else:
        return "night"

# Base delays in seconds. Posts are chained off the last scheduled post
# (orchestrator: scheduled_time = last_time + get_post_delay()), so this
# is also the minimum gap between consecutive posts: 15-20 minutes.
# Gap 15 menit atas instruksi zyel 7 Des 2026 (dulu 50-70 menit): gate
# yang jadi throttle sebenarnya (validator, abstensi pool JIT di bawah
# skor 50, quota gate) - kemarin sempat sampai sore tidak ada post sama
# sekali karena gate yang nahan, bukan gap. Kualitas dijaga gate, bukan
# gap. Ceiling teoritis dari gap saja: 24 jam / 15-20 menit = 72-96
# post/hari; angka sebenarnya ditentukan gate. DAILY_POST_LIMIT tetap
# setelan .env VPS saat deploy, bukan di kode.
# NOTE: base HARUS di tengah range baru (1050): base 3600 x jitter
# 0.85-1.15 = 3060-4140, semuanya di atas MAX 1200, jadi clamp akan
# mengunci delay ke tepat 1200 detik dan randomisasi mati. Dengan base
# 1050, delay acak 900-1200 seperti bentuk lama 50-70 menit.
SESSION_BASE_DELAYS = {
    "asia": 1050,     # 17.5 menit
    "europe": 1050,   # 17.5 menit
    "overlap": 1050,  # 17.5 menit
    "us_late": 1050,  # 17.5 menit
    "night": 1050,    # 17.5 menit
}

MIN_POST_GAP_SECONDS = 900  # 15 menit - kualitas dijaga gate (validator, abstensi pool JIT, quota gate), bukan gap (zyel, 7 Des 2026)
MAX_POST_GAP_SECONDS = 1200  # 20 menit

# Cadence profile (rebuild spec §4.3): POST_GAP_PROFILE=human swaps
# the 15-20 min metronome for a bucketed, human-shaped gap
# distribution (35 min - 5 h, mean ~106 min). Anything else
# (unset, "legacy", garbage) keeps the legacy behaviour exactly.
# Read from the env on each call, like EXPERIMENT_POST_WINDOW
# above; production sets it in .env and restarts.
POST_GAP_PROFILE_ENV = "POST_GAP_PROFILE"

# (low_seconds, high_seconds, base_weight_percent) per bucket.
HUMAN_GAP_BUCKETS = (
    (35 * 60, 60 * 60, 25),     # rapat
    (60 * 60, 110 * 60, 40),    # normal
    (110 * 60, 180 * 60, 25),   # longgar
    (180 * 60, 300 * 60, 10),   # jeda panjang
)
HUMAN_MIN_GAP_SECONDS = HUMAN_GAP_BUCKETS[0][0]    # 35 menit
HUMAN_MAX_GAP_SECONDS = HUMAN_GAP_BUCKETS[-1][1]   # 5 jam

# Light per-session weight shifts (spec §4.3): mornings (asia
# 07:00-12:00 WIB) run slightly tighter, late evening (us_late
# 21:00-24:00) looser. Sessions not listed use the base weights.
# There is no 00:00-06:00 session under quiet hours (§4.4); the
# "night" session (00:00-07:00) keeps base weights for the
# 06:00-07:00 shoulder.
HUMAN_SESSION_WEIGHTS = {
    "asia": (35, 42, 18, 5),
    "us_late": (15, 35, 35, 15),
}


def post_gap_profile() -> str:
    """ "human" when POST_GAP_PROFILE says so; empty/"legacy" is
    legacy; any other non-empty value fails closed to the slower
    human profile with a warning (a typo must not restore the
    faster legacy cadence)."""
    raw = (os.environ.get(POST_GAP_PROFILE_ENV) or "").strip().lower()
    if raw == "human":
        return "human"
    if raw in ("", "legacy"):
        return "legacy"
    print(f"⚠️ CONFIG|POST_GAP_PROFILE={raw!r} invalid, "
          "using human", file=sys.stderr)
    return "human"


def _human_post_delay(session: str) -> int:
    weights = HUMAN_SESSION_WEIGHTS.get(
        session, tuple(bucket[2] for bucket in HUMAN_GAP_BUCKETS))
    low, high, _weight = random.choices(
        HUMAN_GAP_BUCKETS, weights=weights, k=1)[0]
    return int(random.uniform(low, high))


def get_post_delay(session: str = None) -> int:
    """Get randomized delay based on current session.

    Legacy profile: session base ±15% jitter clamped to
    900-1200s, exactly as before. Human profile (§4.3): one
    bucket drawn by session-shifted weights, uniform inside the
    bucket; never below 35 minutes. `session` defaults to the
    current WIB session and exists for tests/callers that already
    know it."""
    if session is None:
        session = get_current_session()
    if post_gap_profile() == "human":
        return _human_post_delay(session)
    base = SESSION_BASE_DELAYS.get(session, 3600)
    jitter = random.uniform(0.85, 1.15)  # ±15% jitter
    delay = int(base * jitter)
    return max(MIN_POST_GAP_SECONDS, min(MAX_POST_GAP_SECONDS, delay))

def get_dynamic_post_limit() -> int:
    """Get post limit based on current session (for soft limiting)"""
    session = get_current_session()
    limits = {
        "asia": 20,
        "europe": 25,
        "overlap": 30,
        "us_late": 15,
        "night": 10,
    }
    return limits.get(session, 20)

def get_weighted_delay() -> int:
    """Alias for get_post_delay"""
    return get_post_delay()
