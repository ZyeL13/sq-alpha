# processors/textshape.py — deterministic text-shape classifiers
# for the rebuild content layer (spec §6-§8, 15 Dec 2026).
#
# One home for the shape checks several layers share — sentence
# count, opening-word class, anchor-phrase classes, image family,
# relation markers, and the char-3-gram similarity metric — so
# generators/shortpost.py (which imports processors.draft_scoring)
# and processors/draft_scoring.py can both use them without a
# circular import. Everything here is pure string work: no LLM, no
# I/O, no flag reads. Callers gate on the REBUILD_* env flags.
import re

# Similarity hard-reject threshold (spec §7.3): a draft whose
# max Jaccard char-3-gram similarity against the last 20 published
# posts of the same format exceeds this is rejected at pool
# scoring. Starting value; the fixture leg calibrates it.
SIMILARITY_THRESHOLD = 0.62

_CASHTAG_PREFIX_RE = re.compile(r"^\$[A-Za-z0-9]+[: ]\s*")
_CASHTAG_RE = re.compile(r"\$[a-z0-9]+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")


def strip_cashtag_prefix(text: str) -> str:
    """Post text after the leading '$SYMBOL: ' / '$SYMBOL ' prefix.
    The cashtag itself is never touched or re-derived here — this
    only reads past it for shape classification."""
    return _CASHTAG_PREFIX_RE.sub("", text or "", count=1)


def sentence_count(text: str) -> int:
    """Sentences in the body (cashtag prefix excluded). Splits on
    terminal punctuation + whitespace, so decimals ("4.2%") never
    split. A body with no terminal punctuation counts as one."""
    body = strip_cashtag_prefix(text).strip()
    if not body:
        return 0
    parts = [p for p in _SENTENCE_SPLIT_RE.split(body)
             if re.search(r"[A-Za-z0-9]", p)]
    return len(parts) or 1


# Opening-word classes (spec §8.2): A/An, The, pronoun, number,
# verb, other noun. The verb class is a heuristic — a list of the
# opening verbs this generator actually produces plus the regular
# past-tense -ed shape — because no POS tagger is available and
# the class only feeds a variety ban/penalty, never a factual gate.
_PRONOUNS = {
    "it", "this", "that", "there", "they", "he", "she", "we",
    "you", "i", "one", "some", "nobody", "everyone", "someone",
    "nothing", "everything",
}
_OPENING_VERBS = {
    "rose", "fell", "climbed", "slipped", "jumped", "held", "sat",
    "stood", "waited", "moved", "drifted", "surged", "dropped",
    "gained", "lost", "traded", "opened", "closed", "ran", "kept",
    "stayed", "lingered", "hovered", "hovering", "lingering",
    "waiting", "holding", "trading", "sitting", "standing",
    "watching",
}
# -ed words that open as adjectives/nouns, not verbs.
_ED_NON_VERBS = {"crowded", "listed", "named", "recorded"}


def opening_word(text: str) -> str:
    """First content word of the body, lowercased ('' when none)."""
    words = _WORD_RE.findall(strip_cashtag_prefix(text).lower())
    return words[0] if words else ""


def classify_opening_word(word: str) -> str:
    """Opening class for one already-extracted first word. Lets
    ledger readers classify stored opening keys (first words only)
    with the same rules as full text."""
    word = (word or "").lower()
    if not word:
        return "other_noun"
    if word in ("a", "an"):
        return "a_an"
    if word == "the":
        return "the"
    if word in _PRONOUNS:
        return "pronoun"
    if word[0].isdigit():
        return "number"
    if word in _OPENING_VERBS:
        return "verb"
    if len(word) > 3 and word.endswith("ed") \
            and word not in _ED_NON_VERBS:
        return "verb"
    return "other_noun"


def opening_class(text: str) -> str:
    """Opening-word class of a post body (spec §8.2). A body
    opening on a figure ("$1.35 was...") is the number class even
    though the word extractor skips the '$'."""
    body = strip_cashtag_prefix(text).lstrip()
    if body and (body[0].isdigit()
                 or (body[0] == "$" and len(body) > 1
                     and body[1].isdigit())):
        return "number"
    return classify_opening_word(opening_word(text))


# Anchor-phrase classes (spec §6): the measured template phrases.
# One class in a draft costs score; two or more hard-reject; a
# class in >=3 of the last 10 published is temporarily banned.
# Class names are stable snake_case — they appear in validator
# reasons (anchor_banned:<class>) and audit logs.
ANCHOR_PATTERNS = (
    ("seven_day", re.compile(r"\b(?:seven|7)-day\b", re.IGNORECASE)),
    ("hands", re.compile(r"\bhands\b", re.IGNORECASE)),
    ("crowd", re.compile(r"\bcrowds?\b", re.IGNORECASE)),
    ("usual_turnover",
     re.compile(r"\busual\s+turnover\b", re.IGNORECASE)),
    ("held_its_ground",
     re.compile(r"\b(?:held|holds|holding)\s+its\s+ground\b",
                re.IGNORECASE)),
)


def anchor_classes(text: str) -> tuple:
    """Anchor-phrase classes present in the text, in the defined
    class order (each at most once)."""
    if not text:
        return ()
    return tuple(name for name, pattern in ANCHOR_PATTERNS
                 if pattern.search(text))


# Image families (spec §8.4): the metaphor families the ledger
# tracks so one image cannot repeat within the last 3 published.
# Priority is the spec's list order — the first family with a word
# in the text wins; a text with none is "none" (never a reuse).
# Iteration (15 Dec 2026): coverage widened for the verb forms the
# prompt's own step B seeds (waiting -> waits/waited, inheritance
# -> inherited, owing) plus knock/welcome at the threshold; the
# first fixture leg's winners read as image-free partly because
# only the -ing/noun forms matched.
IMAGE_FAMILY_PATTERNS = (
    ("hands", re.compile(r"\bhands?\b", re.IGNORECASE)),
    ("crowd", re.compile(r"\bcrowd\w*\b", re.IGNORECASE)),
    ("room", re.compile(r"\b(?:room|quiet|quieter|silence)\b",
                        re.IGNORECASE)),
    ("door_guest",
     re.compile(r"\b(?:doors?|guests?|visitors?|thresholds?|"
                r"knock\w*|welcome\w*)\b", re.IGNORECASE)),
    ("promise_debt",
     re.compile(r"\b(?:promis\w*|debts?|ow(?:e|es|ed|ing)|"
                r"inherit\w*)\b", re.IGNORECASE)),
    ("ledger_queue",
     re.compile(r"\b(?:ledger|queue|line|wait\w*)\b",
                re.IGNORECASE)),
    ("tide_weather",
     re.compile(r"\b(?:tides?|storms?|winds?|shore)\b",
                re.IGNORECASE)),
)


def classify_image_family(text: str) -> str:
    """Single image-family label for a post (spec §8.4)."""
    if not text:
        return "none"
    for name, pattern in IMAGE_FAMILY_PATTERNS:
        if pattern.search(text):
            return name
    return "none"


# Relation/contrast markers (spec §7.1): a draft citing >=2 matched
# numbers with none of these and no image-family word is a bare
# restatement of the dataset. The list is the spec's, verbatim.
RELATION_MARKERS = (
    "while", "against", "despite", "yet", "but", "without",
    "no", "not", "still", "even as",
)
_RELATION_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(m) for m in RELATION_MARKERS)
    + r")\b", re.IGNORECASE)


def has_relation_marker(text: str) -> bool:
    """True when the text carries any relation/contrast marker."""
    return bool(text) and bool(_RELATION_RE.search(text))


def normalize_for_similarity(text: str) -> str:
    """Similarity normalisation (spec §7.3): lowercase, cashtag
    stripped, digits -> '#', punctuation stripped, whitespace
    collapsed. Digits collapse so the same sentence frame with
    different figures still reads as the same frame."""
    lowered = (text or "").lower()
    lowered = _CASHTAG_RE.sub(" ", lowered)
    lowered = re.sub(r"\d", "#", lowered)
    lowered = re.sub(r"[^a-z#\s]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def char_ngrams(text: str, n: int = 3) -> set:
    """Char n-grams of the normalised text (spaces included, so
    word-boundary shapes count). Short texts yield the whole
    normalised string as the single gram."""
    normalized = normalize_for_similarity(text)
    if not normalized:
        return set()
    if len(normalized) < n:
        return {normalized}
    return {normalized[i:i + n]
            for i in range(len(normalized) - n + 1)}


def jaccard_similarity(a: str, b: str) -> float:
    """Jaccard similarity over char-3-gram sets, 0..1."""
    grams_a = char_ngrams(a)
    grams_b = char_ngrams(b)
    if not grams_a or not grams_b:
        return 0.0
    return len(grams_a & grams_b) / len(grams_a | grams_b)


def max_similarity(text: str, others) -> float:
    """Highest similarity of `text` against each of `others`
    (0.0 when there is nothing to compare against)."""
    best = 0.0
    grams = char_ngrams(text)
    if not grams:
        return 0.0
    for other in others or []:
        other_grams = char_ngrams(other)
        if not other_grams:
            continue
        sim = len(grams & other_grams) / len(grams | other_grams)
        if sim > best:
            best = sim
    return best
