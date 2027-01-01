# storage/cache_state.py — one correct pattern for every shared
# JSON cache file (first_seen, CoinGecko, TokenMemory dedupe).
# Audit round 11 A1/A2: each cache locked per operation instead of
# across the read-modify-write, so two processes writing distinct
# keys lost one update, a save before any load clobbered the disk,
# and a foreign/corrupt entry shape crashed the collector cycle on
# every read because it stayed persisted. The mechanism is the
# same everywhere:
#   * the whole read-modify-write runs inside state_lock,
#   * state is loaded from disk inside that lock before any save,
#   * entries are sanitised on load: a foreign/corrupt entry is a
#     cache miss (dropped), never a crash,
#   * numbers are finite and range-checked, or the entry is a miss
#     (json.load happily parses NaN/Infinity, and a future
#     timestamp would otherwise be served forever).
import math
import time

from storage.atomic_json import atomic_write_json, load_json_strict
from storage.state_lock import state_lock

# Clock-skew allowance for stored timestamps: a stamp a few seconds
# ahead of this process is clamped, a stamp far in the future is a
# corrupt entry (miss), not an age/TTL that never expires.
FUTURE_SKEW_SECONDS = 60.0


def valid_number(value, minimum=None, maximum=None):
    """Finite real number in range, or None. Bool is not a number,
    NaN/Infinity are not finite, strings are not coerced."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    if minimum is not None and number < minimum:
        return None
    if maximum is not None and number > maximum:
        return None
    return number


def valid_timestamp(value, now=None):
    """A stored epoch timestamp: finite, positive, not (beyond skew)
    in the future. Anything else is a corrupt entry."""
    stamp = valid_number(value, minimum=0.0)
    if stamp is None or stamp == 0.0:
        return None
    if stamp > (time.time() if now is None else now) + FUTURE_SKEW_SECONDS:
        return None
    return stamp


def load_state(path):
    """Load a cache dict from disk. Missing/corrupt/non-dict reads
    as {} — a cache may always restart empty, it may never crash
    the cycle. Caller holds state_lock(path) when the load feeds a
    read-modify-write."""
    try:
        data = load_json_strict(path)
    except FileNotFoundError:
        return {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def read_state(path, sanitise):
    """Fresh sanitised state under the lock (no write)."""
    with state_lock(path):
        return sanitise(load_state(path))


def update_state(path, sanitise, mutator):
    """Locked read-modify-write: load + sanitise from disk, let
    `mutator(state)` change it and return a result, persist
    atomically, all inside state_lock. Concurrent writers (threads
    or processes) serialise, so distinct-key updates all survive
    and a save can never clobber keys this process never loaded.
    Returns mutator's result. A mutator that returns the NO_WRITE
    sentinel pair (NO_WRITE, result) skips the persist."""
    with state_lock(path):
        state = sanitise(load_state(path))
        result = mutator(state)
        if isinstance(result, tuple) and result and result[0] is NO_WRITE:
            return result[1]
        atomic_write_json(path, state)
        return result


class _NoWrite:
    pass


NO_WRITE = _NoWrite()
