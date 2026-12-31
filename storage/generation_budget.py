# storage/generation_budget.py — shared daily generation budget.
#
# One budget for every paid generation attempt, whichever processor
# path runs (JIT pool round or pre-JIT per-token legacy) and whatever
# JIT_SCHEDULING parses to (audit round 8 A1-R: a typo'd/empty/false
# JIT flag selected the legacy path, which had no budget at all).
# Unit = one pool round; a legacy prepare_post attempt consumes one
# round too, so the two paths share MAX_POOL_ROUNDS_PER_DAY instead
# of summing two separate caps. Production (JIT on, cap 48) is
# unchanged.
#
# Accounting is recorded BEFORE the attempt and persisted atomically
# (A1-M2 restart reset, A1-M3 exception bypass): a failed, abstained,
# or exception-raising attempt has already consumed its round.
# Corrupt/missing-key/future-window state fails CLOSED (exhausted),
# never resets to zero (A3/A4-R class). A persist failure also fails
# closed: no attempt runs unaccounted.
import os

from config import GENERATION_BUDGET_FILE
from storage.atomic_json import (
    atomic_write_json, load_json_strict, valid_count,
    window_key_status)
from storage.post_counter import get_reset_window_key
from storage.state_lock import state_lock

_EXHAUSTED = 10 ** 9


def _load():
    """(rounds, consecutive_empty) for the current window.

    Missing file = fresh window (0, 0). A valid stale window key is
    a fresh window too. Anything else unreadable — corrupt JSON,
    non-dict, missing/garbage/future window key, missing/invalid
    counts — fails closed at _EXHAUSTED rounds."""
    if not os.path.exists(GENERATION_BUDGET_FILE):
        return 0, 0
    try:
        data = load_json_strict(GENERATION_BUDGET_FILE)
    except Exception:
        data = None
    if not isinstance(data, dict):
        print("  ⚠️ COUNTER_CORRUPT|generation_budget unreadable, "
              "failing closed at cap")
        return _EXHAUSTED, 0
    status = window_key_status(data.get("window_key"),
                                get_reset_window_key())
    rounds = data.get("rounds")
    empty = data.get("consecutive_empty")
    if status == "corrupt" or not valid_count(rounds) \
            or not valid_count(empty):
        print("  ⚠️ COUNTER_CORRUPT|generation_budget state "
              f"window_key={data.get('window_key')!r} "
              f"rounds={rounds!r}, failing closed at cap")
        return _EXHAUSTED, 0
    if status == "stale":
        return 0, 0
    return rounds, empty


def _persist(rounds, consecutive_empty):
    atomic_write_json(GENERATION_BUDGET_FILE, {
        "window_key": get_reset_window_key(),
        "rounds": rounds,
        "consecutive_empty": consecutive_empty,
    })


def peek():
    """(rounds, consecutive_empty) currently consumed."""
    with state_lock(GENERATION_BUDGET_FILE):
        return _load()


def exhausted(cap) -> bool:
    rounds, _ = peek()
    return rounds >= cap


def try_consume(cap) -> bool:
    """Consume one generation round BEFORE the attempt.

    Returns False (attempt must not run) when the budget is spent,
    the state is corrupt, or the accounting cannot be persisted."""
    # Lock acquisition failure also fails closed.
    try:
        return _try_consume_locked(cap)
    except Exception as e:
        print(f"  ⚠️ GENERATION_BUDGET_LOCK_FAILED|"
              f"{type(e).__name__}, failing closed")
        return False


def _try_consume_locked(cap) -> bool:
    with state_lock(GENERATION_BUDGET_FILE):
        rounds, empty = _load()
        if rounds >= cap:
            return False
        try:
            _persist(rounds + 1, empty)
        except Exception as e:
            print(f"  ⚠️ GENERATION_BUDGET_PERSIST_FAILED|"
                  f"{type(e).__name__}, failing closed")
            return False
        return True


def record_outcome(scheduled: bool) -> None:
    """Update the consecutive-empty streak after an attempt whose
    round was already consumed. Best-effort: the round itself is
    already accounted, so a persist failure here only loses the
    backoff streak, never budget."""
    try:
        _record_outcome_locked(scheduled)
    except Exception as e:
        print(f"  ⚠️ GENERATION_BUDGET_LOCK_FAILED|"
              f"{type(e).__name__} (outcome streak only)")


def _record_outcome_locked(scheduled: bool) -> None:
    with state_lock(GENERATION_BUDGET_FILE):
        rounds, empty = _load()
        if rounds >= _EXHAUSTED:
            return
        try:
            _persist(rounds, 0 if scheduled else empty + 1)
        except Exception as e:
            print(f"  ⚠️ GENERATION_BUDGET_PERSIST_FAILED|"
                  f"{type(e).__name__} (outcome streak only)")
