# storage/published_texts.py — published-post texts for the
# similarity check (rebuild spec §7.3, 15 Dec 2026).
#
# The last 20 published posts per format group (longform vs
# short/image), persisted in cache/published_texts.json and
# recorded winner-only at schedule time (schedulers/orchestrator
# ._schedule_winner) under REBUILD_SIMILARITY. This replaces the
# in-memory storage/post_history deque on the rebuild path: the
# deque was polluted by pool losers (recorded at generate time)
# and lost on restart. The legacy deque stays for the
# non-rebuild path.
#
# Same tolerant-store pattern as the device ledger
# (generators/shortpost.py): a bad store reads as empty and never
# blocks a publish; writes are atomic (temp + os.replace) under
# a sidecar lock.
import json
import logging
import os
import time

try:
    import fcntl
except ImportError:  # pragma: no cover - non-Unix platforms
    fcntl = None

from config import PUBLISHED_TEXTS_FILE

logger = logging.getLogger(__name__)

# Window per format group (spec §7.3): similarity and novelty
# compare against the last 20 published of the same format.
MAX_PUBLISHED_PER_FORMAT = 20

DEFAULT_PUBLISHED_TEXTS_PATH = PUBLISHED_TEXTS_FILE


def format_group(fmt) -> str:
    """Similarity format group: articles compare with articles,
    short/image text with short/image text (an image post is a
    short text with a card)."""
    return "longform" if fmt == "longform" else "short"


def _load_published(path: str) -> list:
    try:
        with open(path) as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        logger.warning("published_texts: unreadable store %s "
                       "(%s); treating as empty", path, exc)
        return []
    if not isinstance(data, list):
        logger.warning("published_texts: store %s is not a list; "
                       "treating as empty", path)
        return []
    return [e for e in data
            if isinstance(e, dict)
            and isinstance(e.get("text"), str)
            and isinstance(e.get("format"), str)]


def recent_published(fmt=None, limit: int = MAX_PUBLISHED_PER_FORMAT,
                     path=None) -> list:
    """Recent published entries, most recent last. With `fmt`,
    only that format group; the limit applies after filtering."""
    path = path or DEFAULT_PUBLISHED_TEXTS_PATH
    entries = _load_published(path)
    if fmt is not None:
        group = format_group(fmt)
        entries = [e for e in entries
                   if format_group(e.get("format")) == group]
    return entries[-limit:]


def record_published_text(fmt, text, symbol, angle=None,
                          path=None) -> None:
    """Record one published (scheduled) post's text, keeping the
    last 20 per format group. File errors are logged and
    swallowed: recording must never break scheduling."""
    path = path or DEFAULT_PUBLISHED_TEXTS_PATH
    entry = {
        "format": fmt or "short",
        "text": text,
        "symbol": symbol,
        "angle": angle,
        "ts": time.time(),
    }
    tmp_path = f"{path}.{os.getpid()}.tmp"
    lock_f = None
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if fcntl is not None:
            lock_f = open(path + ".lock", "a+")
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
        entries = _load_published(path)
        entries.append(entry)
        # Prune to the last 20 per format group, order preserved.
        kept_reversed = []
        counts = {}
        for existing in reversed(entries):
            group = format_group(existing.get("format"))
            if counts.get(group, 0) >= MAX_PUBLISHED_PER_FORMAT:
                continue
            counts[group] = counts.get(group, 0) + 1
            kept_reversed.append(existing)
        entries = list(reversed(kept_reversed))
        with open(tmp_path, "w") as f:
            json.dump(entries, f)
        os.replace(tmp_path, path)
    except OSError as exc:
        logger.warning("published_texts: cannot record in %s "
                       "(%s)", path, exc)
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    finally:
        if lock_f is not None:
            try:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            lock_f.close()
