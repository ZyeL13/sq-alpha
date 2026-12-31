# storage/atomic_json.py — crash-safe JSON state writes.
import json
import os
import stat
import tempfile
from datetime import datetime


def _no_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate key {key!r} in state file")
        obj[key] = value
    return obj


def load_json_strict(path):
    """Parse a state file, or raise. Duplicate keys are corrupt
    (json.load would silently keep the last), and a non-regular
    file (FIFO/device) is corrupt instead of a blocking open
    (audit round 9 LOW: FIFO hang, duplicate-key)."""
    info = os.stat(path)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"state path is not a regular file: {path}")
    with open(path) as f:
        return json.load(f, object_pairs_hook=_no_duplicate_keys)


def atomic_write_json(path, data):
    """Write JSON via temp file + os.replace in the same directory,
    so a crash mid-write never leaves a torn counter/state file."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        # Directory fsync so the rename itself survives power loss.
        # Failure is NOT swallowed (audit round 9 LOW): the caller
        # must know durability was not achieved and fail closed.
        dfd = os.open(directory, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def valid_count(value):
    """A stored count is valid only as a non-negative int (bool is
    not a count). Anything else is corrupt state."""
    return isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0


def window_key_status(key, current_key):
    """Classify a stored 07:00-reset window key ("YYYY-MM-DD_07:00").

    "current" = this window, "stale" = a well-formed past window
    (fresh counts), "corrupt" = missing/garbage/future — corrupt
    state fails closed, never resets counts to zero (audit A3/A4-R:
    a missing/garbage/future key used to read as a fresh window)."""
    if not isinstance(key, str):
        return "corrupt"
    try:
        parsed = datetime.strptime(key, "%Y-%m-%d_%H:%M")
        current = datetime.strptime(current_key, "%Y-%m-%d_%H:%M")
    except ValueError:
        return "corrupt"
    if parsed.hour != current.hour or parsed.minute != current.minute:
        return "corrupt"
    if parsed > current:
        return "corrupt"
    return "current" if parsed == current else "stale"


def date_key_status(key, today):
    """Same classification for UTC date keys ("YYYY-MM-DD")."""
    if not isinstance(key, str):
        return "corrupt"
    try:
        parsed = datetime.strptime(key, "%Y-%m-%d").date()
        current = datetime.strptime(today, "%Y-%m-%d").date()
    except ValueError:
        return "corrupt"
    if parsed > current:
        return "corrupt"
    return "current" if parsed == current else "stale"
