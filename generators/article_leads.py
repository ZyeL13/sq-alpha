# generators/article_leads.py — cross-article lead uniqueness (Chronicles).
"""Record + check article leads (title + opening) so consecutive
articles do not open the same way.

Pure stdlib, no LLM, no network. The store is a JSON list of the
last 5 leads, [{"title", "opening"}], at cache/article_leads.json
by default. A missing or corrupt store fails safe to "unique" —
publishing is never blocked by this file (the failure is logged).
"""
import json
import logging
import os
import re

from config import CACHE_DIR

logger = logging.getLogger(__name__)

DEFAULT_LEADS_PATH = os.path.join(CACHE_DIR, "article_leads.json")
MAX_STORED_LEADS = 5
LEAD_JACCARD_THRESHOLD = 0.45

# Content words for the lead Jaccard: lowercased word tokens minus
# stopwords (same notion as the article repetition gate, local copy
# so this module stays independent of the JSON validator).
_LEAD_STOPWORDS = frozenset("""
a an the is are was were be been being of to in on for with by at from as
and or but it its this that these those than then so such no not nor if
when while which who whom what how all any each every both few more most
other some own same too very can could may might must shall should will
would do does did done have has had having i we you he she they them his
her their our your my me him us it there here now today yesterday
""".split())

_WORD_RE = re.compile(r"[a-z0-9][a-z0-9\-']*")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def _content_words(text: str) -> set:
    return {w for w in _WORD_RE.findall((text or "").lower())
            if w not in _LEAD_STOPWORDS}


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _first_sentence(text: str) -> str:
    parts = _SENTENCE_RE.split((text or "").strip())
    return parts[0] if parts else ""


def _first_four_words(text: str) -> tuple:
    return tuple(_WORD_RE.findall((text or "").lower())[:4])


def _load_leads(path: str) -> list:
    """Stored leads, or [] when the file is missing/corrupt (logged,
    never raised — a bad leads file must not block publishing)."""
    try:
        with open(path) as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        logger.warning("article_leads: unreadable store %s (%s); "
                       "treating as empty", path, exc)
        return []
    if not isinstance(data, list):
        logger.warning("article_leads: store %s is not a list; "
                       "treating as empty", path)
        return []
    return [d for d in data
            if isinstance(d, dict)
            and isinstance(d.get("title"), str)
            and isinstance(d.get("opening"), str)]


def record_article_lead(title: str, opening: str, path=None) -> None:
    """Append a lead to the store, keeping only the last 5.

    File errors are logged and swallowed: recording a lead must
    never break a publish.
    """
    path = path or DEFAULT_LEADS_PATH
    leads = _load_leads(path)
    leads.append({"title": title, "opening": opening})
    leads = leads[-MAX_STORED_LEADS:]
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w") as f:
            json.dump(leads, f, indent=2)
    except OSError as exc:
        logger.warning("article_leads: could not write %s (%s)", path, exc)


def lead_is_unique(title: str, opening: str,
                   path=None) -> "tuple[bool, str | None]":
    """True (with None) when the lead is distinct from every stored
    lead, else (False, reason).

    NOT unique when the new title or the new opening's first
    sentence has content-word Jaccard > 0.45 vs any stored lead, or
    when the new opening shares its opening 4-word sequence with
    any stored lead. A missing/corrupt store fails safe to unique.
    """
    path = path or DEFAULT_LEADS_PATH
    leads = _load_leads(path)
    title_words = _content_words(title)
    first_words = _content_words(_first_sentence(opening))
    first_four = _first_four_words(opening)
    for stored in leads:
        if _jaccard(title_words, _content_words(stored["title"])) \
                > LEAD_JACCARD_THRESHOLD:
            return (False, "lead_title_too_similar")
        if _jaccard(first_words,
                    _content_words(_first_sentence(stored["opening"]))) \
                > LEAD_JACCARD_THRESHOLD:
            return (False, "lead_opening_too_similar")
        stored_four = _first_four_words(stored["opening"])
        if len(first_four) == 4 and first_four == stored_four:
            return (False, "lead_opening_first_four_words_repeat")
    return (True, None)
