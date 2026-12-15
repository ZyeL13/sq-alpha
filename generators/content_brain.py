"""Runtime loader for content-brain/distilled.md.

The brain lives in ``content-brain/`` at the repo root (the five prose
files are the human source of truth; ``distilled.md`` is the compact
digest derived from them, with one section per generation path).
This module is the ONLY code that reads the brain: the prompt builders
call :func:`shortpost_brain_block` / :func:`article_brain_block` and
paste the returned text into the prompt. The validator reads nothing
from the brain — its gates stay deterministic code (see the wiring
report for the reasoning).

Reads are runtime reads, not baked-in: the file is re-read whenever
its mtime/size changes, so a brain edit is picked up by the next
generation with no code change and no restart. If the file is
missing, empty, or unparseable, the loader falls back to built-in
default blocks (short versions of the same guidance) and
:func:`brain_status` reports ``fallback: True`` — generation never
crashes on a brain-file problem.

``SQ_ALPHA_CONTENT_BRAIN_DIR`` overrides the brain directory (tests
and local runs against a different brain checkout).
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

_DEFAULT_DIR = Path(__file__).resolve().parent.parent / "content-brain"
_DIGEST_NAME = "distilled.md"

# Fallback blocks: the same guidance as distilled.md, shortened.
# Used ONLY when the digest cannot be read — brain_status() flags it.
_FALLBACK_SHORTPOST = (
    "- Contrast is mandatory, the metaphor is optional: if the fact's "
    "contrast is sharp on its own, let the contrast carry the note; "
    "do not force an image onto it.\n"
    "- At most one image, derived from THIS token's data relation; "
    "never reuse an image from your recent notes.\n"
    "- Write figures as digits with their unit (20.6%, 2.4x), never "
    "spelled out; two figures at most, only from the DATA.\n"
    "- Compare volume without a stock phrase: \"against its weekly "
    "average\", \"heavier turnover than usual\", or the ratio alone. "
    "Never \"seven-day\"/\"7-day\"."
)
_FALLBACK_ARTICLE = (
    "- Conflict hinge: name the one fact or figure both readings turn "
    "on, say what each reading makes of it, and what cannot yet be "
    "decided about it.\n"
    "- The Unwritten must name settlement consequences — but in "
    "implication rather than inventory: the 1–2 missing items must "
    "still be there, each with what it would show and what it "
    "would mean for the stance, folded into the image "
    "or the tension, never listed as \"X would show Y\".\n"
    "- Never rank readings: never write \"favors a <stance> account\" "
    "or \"better/best supported\"."
)

_lock = threading.Lock()
_cache: dict = {"key": None, "sections": None, "fallback": False,
                "exists": False}


def brain_dir() -> Path:
    """The brain directory (env override, else repo-root content-brain)."""
    override = os.environ.get("SQ_ALPHA_CONTENT_BRAIN_DIR")
    if override:
        return Path(override)
    return _DEFAULT_DIR


def _parse_digest(text: str) -> "dict[str, str] | None":
    """Split distilled.md into {"shortpost": ..., "article": ...}.

    Sections are the ``## shortpost`` / ``## article`` headings
    (case-insensitive); the bullet text under each, stripped. Returns
    None when either section is missing or empty.
    """
    sections: dict[str, list[str]] = {}
    current: "str | None" = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            name = stripped[3:].strip().lower()
            current = name if name in ("shortpost", "article") else None
            if current is not None:
                sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(line)
    out = {}
    for name in ("shortpost", "article"):
        body = "\n".join(sections.get(name, [])).strip()
        if not body:
            return None
        out[name] = body
    return out


def _load() -> dict:
    """Load (or reload on change) the digest; thread-safe.

    Returns the cache dict: {"sections", "fallback", "exists"}.
    Fallback is True exactly when the digest file did not yield
    usable sections (missing, unreadable, or unparseable).
    """
    path = brain_dir() / _DIGEST_NAME
    try:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        key = (str(path), None, None)
    with _lock:
        if _cache["key"] == key and _cache["sections"] is not None:
            return _cache
        sections = None
        exists = key[1] is not None
        if exists:
            try:
                sections = _parse_digest(
                    path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                sections = None
        fallback = sections is None
        if fallback:
            sections = {"shortpost": _FALLBACK_SHORTPOST,
                        "article": _FALLBACK_ARTICLE}
        _cache.update({"key": key, "sections": sections,
                       "fallback": fallback, "exists": exists})
        return _cache


def shortpost_brain_block() -> str:
    """The distilled short-post guidance (digest, or fallback)."""
    return _load()["sections"]["shortpost"]


def article_brain_block() -> str:
    """The distilled article guidance (digest, or fallback)."""
    return _load()["sections"]["article"]


def brain_status() -> dict:
    """Diagnostics: dir, digest presence, fallback state, sizes."""
    loaded = _load()
    sections = loaded["sections"]
    return {
        "dir": str(brain_dir()),
        "digest": _DIGEST_NAME,
        "exists": loaded["exists"],
        "fallback": loaded["fallback"],
        "shortpost_chars": len(sections["shortpost"]),
        "article_chars": len(sections["article"]),
    }


def reload_brain() -> dict:
    """Force a re-read on the next block request (tests / curator)."""
    with _lock:
        _cache["key"] = None
        _cache["sections"] = None
    return brain_status()
