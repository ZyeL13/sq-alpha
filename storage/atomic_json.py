# storage/atomic_json.py — crash-safe JSON state writes.
import json
import os
import tempfile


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
