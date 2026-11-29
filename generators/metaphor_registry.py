# generators/metaphor_registry.py — Chronicles v2 metaphor registry.
"""The metaphors an article may use, keyed by market condition —
exactly zyel's table — plus a rotation store so consecutive
articles do not repeat the same opening metaphor.

The prompt receives ONLY the 2-3 metaphors fitting the article's
arc (via `allowed_metaphors`), never the full list. The four
v1-overused phrases ("a passing wave", "the tide", "an unfinished
chapter", "movement versus conviction") are NOT in this registry;
they are banned in prompts/styles.py EDITORIAL_FORBIDDEN so the
text-path gate rejects them if emitted.

Rotation: `choose_metaphor` picks the first allowed metaphor for
an arc and records it in cache/article_metaphors.json (last 8
uses); `allowed_metaphors` excludes recently-used ones, so two
consecutive articles with the same condition get different
metaphors. When every metaphor for an arc was recently used, the
list wraps to the full arc list rather than leaving the prompt
with none — rotation, not exhaustion.
"""
from __future__ import annotations

import json
import logging
import os

from config import CACHE_DIR

logger = logging.getLogger(__name__)

DEFAULT_METAPHORS_PATH = os.path.join(CACHE_DIR, "article_metaphors.json")
MAX_STORED_METAPHORS = 8

# Zyel's table, verbatim — market condition -> metaphors.
METAPHORS = {
    "sharp decline": ["ruin", "erosion", "retreat"],
    "strong rally": ["ascent", "momentum", "resistance"],
    "low activity": ["silence", "stillness", "absence"],
    "unexplained movement": ["mystery", "uncertainty", "unanswered events"],
    "high volatility": ["turbulence", "instability", "shifting ground"],
}

# Arc -> the metaphors fitting that arc (a subset of one condition's
# list where the full list does not fit: "ruin" is a collapse word,
# so unwelcome-arrival — a slide, not a ruin — takes only the
# retreat/erosion half of "sharp decline"). The "chronicle"
# fallback takes none: a plain tape gets plain language, no forced
# device at all.
ARC_METAPHORS = {
    "unwelcome-arrival": ["retreat", "erosion"],
    "silence": list(METAPHORS["low activity"]),
    "weight-of-ascent": list(METAPHORS["strong rally"]),
    "unexplained-advance": list(METAPHORS["unexplained movement"]),
    "fall-beyond-market": list(METAPHORS["sharp decline"]),
    "chronicle": [],
}


def metaphors_for_arc(arc_id: str) -> list:
    """The 2-3 metaphors fitting an arc (a copy; [] for the
    "chronicle" fallback and for unknown arc ids)."""
    return list(ARC_METAPHORS.get(arc_id or "", []))


def _load_recent(path: str) -> list:
    """Stored recent metaphors, or [] when the file is missing or
    corrupt (logged, never raised — a bad store must not block
    publishing)."""
    try:
        with open(path) as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        logger.warning("metaphor_registry: unreadable store %s (%s); "
                       "treating as empty", path, exc)
        return []
    if not isinstance(data, list):
        logger.warning("metaphor_registry: store %s is not a list; "
                       "treating as empty", path)
        return []
    return [m for m in data if isinstance(m, str)]


def recent_metaphors(path=None, limit: int = MAX_STORED_METAPHORS) -> list:
    """Metaphors used in recent articles, most recent last."""
    path = path or DEFAULT_METAPHORS_PATH
    return _load_recent(path)[-limit:]


def record_metaphor_use(metaphor: str, path=None) -> None:
    """Record one metaphor use, keeping only the last 8.

    File errors are logged and swallowed: recording must never
    break a publish.
    """
    if not metaphor:
        return
    path = path or DEFAULT_METAPHORS_PATH
    used = _load_recent(path)
    used.append(metaphor)
    used = used[-MAX_STORED_METAPHORS:]
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w") as f:
            json.dump(used, f, indent=2)
    except OSError as exc:
        logger.warning("metaphor_registry: could not write %s (%s)",
                       path, exc)


def allowed_metaphors(arc_id: str, path=None) -> list:
    """The arc's metaphors minus recently-used ones — the list the
    prompt receives. Wraps to the full arc list when every metaphor
    was recently used, so the prompt never gets an empty list for a
    metaphor-bearing arc."""
    full = metaphors_for_arc(arc_id)
    if not full:
        return []
    recent = set(recent_metaphors(path))
    allowed = [m for m in full if m not in recent]
    return allowed or full


def choose_metaphor(arc_id: str, path=None):
    """Pick the first allowed metaphor for an arc and record it, so
    the next article with the same condition gets a different one.
    Returns None for the "chronicle" fallback (no metaphor)."""
    allowed = allowed_metaphors(arc_id, path)
    if not allowed:
        return None
    metaphor = allowed[0]
    record_metaphor_use(metaphor, path)
    return metaphor
