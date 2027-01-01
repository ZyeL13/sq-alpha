# generators/quality_gate.py
import re
from collections import defaultdict
from storage.post_history import get_recent_posts
from prompts.styles import EDITORIAL_FORBIDDEN, SLOP_PHRASES

# Patterns that indicate reasoning/planning (HARUS ditolak)
REJECT_PATTERNS = [
    r"(?i)^(okay|alright|sure|let\'s|let me|i need|i will|i\'m going|first,|so,|now,)",
    r"(?i)(let me (think|draft|write|craft|analyze|see|check|try))",
    r"(?i)(i need to (write|create|craft|produce|make|do))",
    r"(?i)(the user (wants|asked|gave|provided|said))",
    r"(?i)^draft",
    r"(?i)^let\'s see",
    r"(?i)^wait[, ]",
    r"(?i)^the user",
    r"(?i)\(example says\)",
    r"(?i)^got it",
    r"(?i)^let\'s start",
    r"(?i)^hmm",
    r"(?i)let me check",
    r"(?i)hold on",
    # Demo 2026-11-09: chain-of-thought returned as
    # the "post" and passed the old gate. These cover its exact shapes:
    # "We need to produce a short post...", "I need to find an anomaly...",
    # "Let's draft:", "First line: ...", "Let's count approximate...",
    # and the echoed output rules ("No explanations, no reasoning...").
    r"(?i)(we need to (produce|write|create|craft|draft|make|do))",
    r"(?i)(i need to (find|figure out|check|identify|look|see))",
    r"(?i)(let'?s (draft|count|try|start|write|plan))",
    r"(?i)(first line:|paragraph \d|word count|let'?s count)",
    r"(?i)no (explanations|analysis notes|reasoning|drafts)",
    # A bullet list is planning notes, never a post (posts are 1-2
    # prose paragraphs, no lists).
    r"(?m)^\s*[-•]\s",
    # A numbered list ("Word count check:\n1. $ORBIT\n2. traded...") is
    # planning notes, never a post — demo 2, 2026-11-09.
    r"(?m)^\s*\d+[.)]\s",
    # Echoed style guidance ("Data observation style: Let numbers
    # lead...") and meta-commentary about the rules themselves.
    r"(?i)(analytical|contrarian|data observation|dry humor)\s+style\s*:",
    r"(?i)(the rules say|i can say something like)",
]

# For tracking reject reasons
_reject_reasons = defaultdict(int)


# V3 long-form: article sections may use lists and headings, which
# the short-form gate rejects as planning notes. The two list
# patterns are the only ones dropped for articles; every other
# reasoning-leak marker still applies, and the first-word heuristic
# in is_reasoning_leak() is not used for articles at all (a section
# heading is not a planning word).
_LONGFORM_EXCLUDED_PATTERNS = {
    r"(?m)^\s*[-•]\s",
    r"(?m)^\s*\d+[.)]\s",
}
LONGFORM_REJECT_PATTERNS = [
    p for p in REJECT_PATTERNS if p not in _LONGFORM_EXCLUDED_PATTERNS
]

# Minimum article body length (chars). Short posts reject below 100;
# an article below this is a truncated generation, not an article.
LONGFORM_MIN_BODY_CHARS = 600
LONGFORM_MAX_TITLE_CHARS = 200
# Article redesign §6.4/§6.5: per-section word minimums for the
# section-completeness check, and the headline cap (also enforced by
# the JSON validator, gate 5).
LONGFORM_MIN_SECTION_WORDS = 30
LONGFORM_MIN_CONCLUSION_WORDS = 25
LONGFORM_MAX_HEADLINE_CHARS = 90
# The 5 article part labels, in order (Chronicles, 5-part
# refactor). Shared by the text-path completeness check here and
# the JSON validator.
LONGFORM_SECTIONS = (
    "THE OPENING",
    "THE DEVELOPMENT",
    "THE HIDDEN CONTEXT",
    "THE UNWRITTEN CONFLICT",
    "THE UNWRITTEN",
)


def split_longform_sections(content: str) -> dict:
    """Split a text article body into {LABEL: prose} by its
    uppercase section-label lines. Text before the first label
    (e.g. the prepended $SYMBOL first line) is ignored. Labels not
    present are absent from the dict."""
    sections = {}
    current = None
    for line in (content or "").split("\n"):
        stripped = line.strip()
        if stripped in LONGFORM_SECTIONS:
            current = stripped
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _section_word_count(text: str) -> int:
    return len((text or "").split())


# The killed opening skeleton (Chronicles): an opening that leads
# with the tape summary instead of the tension — $SYMBOL + a move +
# a price/volume figure, or a first sentence that IS a
# price/percentage/volume summary. The prompt forbids it ("never a
# mechanical price, percentage, or volume summary"); this gate
# catches the shape when the model writes it anyway. A literary
# opening leads with the tension, not the tape, so a first sentence
# that only names the move and its numbers is mechanical even when
# it does not start with the cashtag.
_MECHANICAL_MOVE_RE = re.compile(
    r"\b(?:fell|rose|dropped|climbed|collapsed|surged|plunged|soared|"
    r"slid|gained|lost|tumbled|jumped|halved|doubled|declined|advanced|"
    r"retreated|sank|rallied|slumped|edged|moved|collapse|crash|rally|"
    r"slide|drop|gain|loss|fall|rise|climb|jump|surge|plunge|tumble|"
    r"down|up)\b",
    re.IGNORECASE)
_MECHANICAL_FIGURE_RE = re.compile(
    r"\$\s*[\d,]+(?:\.\d+)?|\d[\d,]*\.?\d*\s*%|\d[\d,]*\.?\d*\s*x\b",
    re.IGNORECASE)
_MECHANICAL_VOLUME_RE = re.compile(r"\bvolume\b", re.IGNORECASE)


def _first_sentence(text: str) -> str:
    stripped = (text or "").strip()
    if not stripped:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", stripped)
    return parts[0] if parts else stripped


def is_mechanical_opening(opening: str, symbol: str = None) -> bool:
    """True when the opening is the killed skeleton: it opens with
    $SYMBOL + an up/down move + a price/volume summary, or its
    first sentence is a price/percentage/volume summary."""
    text = (opening or "").strip()
    if not text:
        return False
    first = _first_sentence(text)
    has_move = bool(_MECHANICAL_MOVE_RE.search(first))
    has_figure = bool(_MECHANICAL_FIGURE_RE.search(first))
    has_volume = bool(_MECHANICAL_VOLUME_RE.search(first))
    # Killed skeleton: $SYMBOL first, then a move and a price or
    # volume figure in the same opening sentence.
    if symbol and text.lower().startswith(f"${symbol.lower()}"):
        if has_move and (has_figure or has_volume):
            return True
    # Price/percentage/volume summary as the first sentence: a move
    # with a figure, or a volume figure.
    if has_move and has_figure:
        return True
    if has_volume and has_figure:
        return True
    return False


def _has_leak_patterns(content: str, patterns) -> bool:
    """Pattern-only reasoning-leak scan (no first-word heuristic)."""
    content_lower = content.lower().strip()
    for pattern in patterns:
        if re.search(pattern, content_lower):
            return True
    return False


def is_reasoning_leak(content: str) -> bool:
    """Check if content contains reasoning/planning language."""
    if not content:
        return True

    content_lower = content.lower().strip()
    # Scan the WHOLE content, not just the first 400 chars. Demo 2
    # (2026-11-09) proved the window too narrow: the ORBIT leak looked
    # clean for 400 chars while "Let's draft:" sat at char 711 and
    # "Word count check:" at char 1077. Posts are short (40-120 words)
    # and these markers never occur in a legit post anywhere.
    if _has_leak_patterns(content, REJECT_PATTERNS):
        return True

    if content_lower.startswith('$'):
        return False

    valid_starts = [
        'volume', 'price', 'the', 'a', 'an', 'this', 'that', 'these',
        'watching', 'tracking', 'worth', 'market', 'crypto', 'token',
        'activity', 'momentum', 'sellers', 'buyers', 'trade', 'flow',
        'early', 'low', 'more', 'some', 'strong', 'clean', 'no',
        'buying', 'selling', 'dip', 'pump', 'dump', 'bleed',
        'green', 'red', 'flat', 'range', 'move', 'session',
        'chip', 'gold', 'oil', 'equity', 'sector', 'commodities',
        'holding', 'declining', 'rising', 'down', 'up', 'mixed',
        'consistent', 'notable', 'unusual', 'relative',
        'bid', 'ask', 'spread', 'order', 'book', 'depth',
        'resistance', 'support', 'break', 'reject', 'test',
        'entry', 'exit', 'position', 'size', 'risk',
    ]

    first_word = content_lower.split()[0] if content_lower.split() else ''
    if first_word in valid_starts:
        return False

    # Reasoning often opens with a first-person/planning word that the
    # blanket lowercase pass below would otherwise let through
    # ("We need to produce a short post..." — demo 2026-11-09), or with
    # a fragment of the echoed output rules ("tags" — the tail of
    # "<post> tags", demo 2 ORBIT).
    if first_word in ("we", "i", "let", "lets", "let's", "tags", "tag"):
        return True

    if len(first_word) <= 10 and re.match(r'^[a-z]+$', first_word):
        return False

    return True


# Explicit buy/sell advice and guaranteed-outcome prediction
# (round 11 B-R11-3): the shortpost gate already bans this class,
# but validate_post (JSON pool path) let "buy now" / "will double"
# through. Word-boundary matched so "buyers" stays legal.
_ADVICE_PREDICTION_RE = re.compile(
    r"\b(buy now|buy the dip|sell now|get positioned|"
    r"get in (?:while|before|now|early)|will double|will triple|"
    r"matter of time)\b",
    re.IGNORECASE)


def has_editorial_violation(content: str) -> str | None:
    """Editorial v2 check: reject template habits and hype phrases.

    Returns the offending phrase, or None when the content is clean.
    This is what the week-one KPI "0 editorial violations" counts:
    a post that trips this never reaches the queue.
    """
    if not content:
        return None
    lowered = content.lower()
    for phrase in EDITORIAL_FORBIDDEN:
        if phrase in lowered:
            return phrase
    advice = _ADVICE_PREDICTION_RE.search(content)
    if advice:
        return advice.group(0).lower()
    return None


# Hedge words: one is honest uncertainty, two or more in one post
# is the hedge-stack that reads as generic AI caution. Whole-word
# match so "might" inside another word never counts. Verified
# 23 Dec 2026: no good fewshot post carries even one, so the >=2
# bar cannot false-positive on the calibration set (the shrug
# fewshot failed the Antigravity run; here it passes).
_HEDGE_WORDS = (
    "perhaps", "maybe", "might", "potentially", "possibly",
    "arguably", "seemingly", "probably",
)
_HEDGE_RE = re.compile(
    r"\b(?:" + "|".join(_HEDGE_WORDS) + r")\b", re.IGNORECASE)

# Press-release openers: only slop when they open the post, so
# they are checked against the first sentence, not the whole text.
_SLOP_OPENERS = (
    "in a groundbreaking",
    "we're excited",
    "we are excited",
    "thrilled to announce",
    "in a world where",
    "let's dive in",
    "lets dive in",
)


def find_slop_issue(content: str) -> str | None:
    """Anti-slop gate (persona-lock port): corporate filler,
    press-release openers, "as an AI", and hedge-stacks.

    Returns a short reason string, or None when clean. Wired into
    every production validator — validate_shortpost and
    validate_note (the generation paths, whose retry loops
    re-roll on any validation failure) as well as validate_post
    and validate_longform (the pool/article backstop) — so no
    draft reaches the pool carrying slop, whatever the pool
    size. Phrase matching is word-boundary based: a substring
    match false-positived on "as an airdrop" via "as an ai"
    (audit round 6, B1). Curly apostrophes are normalised so
    "let’s dive in" cannot slip past the straight-quote phrase.
    """
    if not content:
        return None
    lowered = content.lower().replace("\u2019", "'")
    for phrase in SLOP_PHRASES:
        if re.search(rf"\b{re.escape(phrase)}\b", lowered):
            return f"slop phrase: {phrase}"
    first = _first_sentence(content).lower().replace("\u2019", "'")
    for opener in _SLOP_OPENERS:
        if first.startswith(opener):
            return f"slop opener: {opener}"
    hedges = _HEDGE_RE.findall(content)
    if len(hedges) >= 2:
        return f"hedge stack: {', '.join(h.lower() for h in hedges)}"
    return None


# Causal-claim gate (31 Dec 2026): tersirat means never invent a
# cause the snapshot does not name. Strong attribution phrases
# always count; bare "because"/"karena" only when the clause
# after them names a market actor/event (an abstract "because
# the size is also the risk" is voice, not a causal claim about
# the move). A negated marker ("not because", "bukan karena")
# is the tersirat move itself and passes. With a named catalyst
# in the snapshot the claim is supported and the gate is off,
# mirroring article gate 2 (causal_claim_without_catalyst).
_CAUSAL_STRONG = (
    "driven by", "caused by", "triggered by", "sparked by",
    "fueled by", "fuelled by", "due to", "thanks to",
    "on the back of", "on news of",
    "didorong oleh", "disebabkan oleh", "disebabkan",
    "gara-gara", "soalnya", "berkat", "jadi ada",
)
_CAUSAL_WEAK = ("because", "karena")
_CAUSAL_ACTORS = (
    "buyer", "buyers", "seller", "sellers", "whale", "whales",
    "etf", "inflow", "inflows", "outflow", "outflows", "news",
    "listing", "hack", "exploit", "rally", "profit-taking",
    "profit taking", "liquidity", "demand", "accumulation",
    "distribution", "liquidation", "liquidations", "shorts",
    "longs", "institutions", "institutional", "retail",
    "pembeli", "penjual", "berita", "kabar",
)
_CAUSAL_NEGATORS = (
    "not", "no", "never", "without", "bukan", "tidak",
    "nggak", "gak", "tanpa",
)


def find_causal_claim(content: str,
                      catalyst: bool = False) -> str | None:
    """Return the unsupported causal phrase, or None when clean.

    `catalyst` says the snapshot named one; a causal claim
    pointing at a named catalyst is supported, not invented.
    """
    if not content or catalyst:
        return None
    lowered = content.lower().replace("\u2019", "'")
    for phrase in _CAUSAL_STRONG + _CAUSAL_WEAK:
        for m in re.finditer(rf"\b{re.escape(phrase)}\b", lowered):
            before = lowered[:m.start()].split()[-4:]
            if any(w.strip(".,;:!?") in _CAUSAL_NEGATORS
                   for w in before):
                continue
            if phrase in _CAUSAL_WEAK:
                after = " ".join(
                    lowered[m.end():].split()[:8])
                if not any(re.search(rf"\b{re.escape(a)}\b", after)
                           for a in _CAUSAL_ACTORS):
                    continue
            return phrase
    return None


# Em-dash gate (1 Jan 2027, zyel: "Buat em dash jadi
# terlarang"). The shortpost path banned U+2014 since 8 Dec
# 2026, but validate_note / validate_post / validate_longform
# and the article JSON gates never did, so a pool draft could
# still publish one (fewshot fixture, 1 Jan 2027). One helper,
# wired into every validator that can reach publish, same
# pattern as find_slop_issue / find_causal_claim.
#
# Banned, as sentence-dash substitutes: the em dash U+2014 and
# horizontal bar U+2015 anywhere; the en dash U+2013 anywhere
# except between two digits, where it is a numeric range
# ("24–36h" stays legal); and the double hyphen "--" used as
# a dash (next to a letter or space), the typewriter em dash.
# The plain hyphen is never banned: "well-known", "-5%", and
# "24-36h" all pass.
_EM_DASH_CHARS = ("—", "―")
_EN_DASH = "–"
_DOUBLE_HYPHEN_RE = re.compile(r"(?<=[A-Za-z\s])--(?=[A-Za-z\s])")


def find_em_dash_issue(content: str) -> str | None:
    """Return the banned dash variant, or None when clean.

    "em_dash" for U+2014/U+2015, "en_dash" for a non-range
    U+2013, "double_hyphen" for "--" as a sentence dash.
    """
    if not content:
        return None
    if any(ch in content for ch in _EM_DASH_CHARS):
        return "em_dash"
    for m in re.finditer(_EN_DASH, content):
        before = content[m.start() - 1] if m.start() > 0 else ""
        after = content[m.end():m.end() + 2]
        # Numeric range, not a sentence dash: "24–36h",
        # "$0.019–$0.047".
        if before.isdigit() and re.match(r"\$?\d", after):
            continue
        return "en_dash"
    if _DOUBLE_HYPHEN_RE.search(content):
        return "double_hyphen"
    return None


def em_dash_reason(variant: str) -> str:
    """Validator reason for a banned dash, doubling as the
    retry hint the generation loops feed back to the model.
    The plain em dash keeps the historical bare "em_dash"
    reason the shortpost tests and hints pin."""
    if variant == "em_dash":
        return "em_dash"
    return (f"em_dash:{variant} (the em dash and its "
            "substitutes are banned; rewrite with a comma, "
            "a period, or the word \"and\")")


def has_double_symbol(content: str, symbol: str) -> bool:
    """Check if symbol appears more than twice"""
    if not content or not symbol:
        return False
    
    target = f"${symbol.upper()}"
    count = content.upper().count(target)
    
    return count > 2


def clean_redundant_symbol_references(content: str, symbol: str) -> str:
    """Keep the cashtag exactly once (first occurrence).

    Every later $SYMBOL becomes "the token" instead of being deleted,
    so sentences stay grammatical ("volume on the token is high",
    "price of the token stayed") instead of breaking ("volume on is
    high"). Only the post's own symbol is touched — other tickers
    (e.g. $BTC in a comparison) are left alone.
    """
    if not content or not symbol:
        return content

    import re
    symbol_upper = symbol.upper()
    pattern = re.compile(rf"\${re.escape(symbol_upper)}\b", re.IGNORECASE)
    matches = list(pattern.finditer(content))

    if len(matches) <= 1:
        return content

    first_end = matches[0].end()
    head, tail = content[:first_end], content[first_end:]
    return head + pattern.sub("the token", tail)

def proofread_post(content: str, symbol: str, range_position=None) -> str:
    """Clean up formatting, remove redundant phrases, ensure consistent CTA.

    `range_position` (optional): the snapshot's 0-1 range-position
    ratio. When given, a bare decimal that is a rounded rendering
    of it is left alone by step 5 — it is a ratio, not a price
    (Bug 2, 30 Nov $ROBO). Callers that do not pass it keep the old
    behaviour: every bare 4+-decimal number gets $.
    """
    import re
    
    if not content or not symbol:
        return content
    
    symbol_upper = symbol.upper()
    
    # 1. Hapus "RULES: -" dan sejenisnya di akhir
    content = re.sub(r'RULES:\s*-.*$', '', content, flags=re.IGNORECASE)
    content = re.sub(r'\s*RULES.*$', '', content, flags=re.IGNORECASE)
    
    # 2. Hapus "the price of $X" → "$X price"
    content = re.sub(rf'the price of \${symbol_upper}', rf'${symbol_upper} price', content, flags=re.IGNORECASE)
    content = re.sub(rf'current price of \${symbol_upper}', rf'${symbol_upper} price', content, flags=re.IGNORECASE)
    
    # 3. Hapus CTA ganda di akhir
    content = re.sub(rf'tracking \${symbol_upper}.*$', '', content, flags=re.IGNORECASE)
    content = re.sub(rf'monitoring \${symbol_upper}.*$', '', content, flags=re.IGNORECASE)
    content = re.sub(rf'watching \${symbol_upper}.*$', '', content, flags=re.IGNORECASE)
    
    # 4. Hapus double dollar $$ → $ (tapi jangan sentuh $10M)
    content = re.sub(r'\$\$(\d+)', r'$\1', content)
    
    # 5. Format angka harga dengan $ dan desimal yang sesuai
    # SKIP jika angka diikuti huruf (seperti 10M) atau sudah ada $
    def format_price(match):
        num_str = match.group(1)
        # Cek apakah angka diikuti huruf (volume seperti 10M)
        next_char_pos = match.end()
        if next_char_pos < len(content) and content[next_char_pos].isalpha():
            return match.group(0)  # Biarkan saja (ini volume)
        # Angka diikuti % adalah persentase, bukan harga — jangan
        # beri $ (mis. +10.5885% harus tetap +10.5885%).
        if next_char_pos < len(content) and content[next_char_pos] == '%':
            return match.group(0)
        # Bug 2 (30 Nov, $ROBO): a bare decimal that is a rounded
        # rendering of the snapshot's range_position (a 0-1 ratio,
        # e.g. 0.2146 for 0.21463414634146338) is NOT a price — do
        # not $ it, or the post-proofread safety net rejects the
        # draft on the phantom "$0.2146". Rounding-equality, NOT a
        # tolerance band: round(snapshot, N cited decimals) must
        # equal the cited value, so a real sub-$1 price that merely
        # sits near range_position (e.g. 0.2147) still gets $.
        if range_position is not None:
            try:
                rp = float(range_position)
                decimals = len(num_str.split(".")[1])
                if round(rp, decimals) == float(num_str):
                    return match.group(0)
            except (TypeError, ValueError):
                pass
        try:
            num = float(num_str)
            if num < 0.001:
                return f"${num:.7f}"
            elif num < 1:
                return f"${num:.4f}"
            else:
                return f"${num:.2f}"
        except:
            return match.group(0)

    # Cari angka dengan 4+ desimal, lewati yang sudah ada $ di depannya.
    # Bug 1 (29 Nov): (?<!\$) saja tidak cukup — di dalam
    # "$1,292,224.53505" substring "224.53505" didahului "," (bukan
    # "$"), jadi ikut ter-format menjadi "$224.54" dan merusak angka
    # ("$1,292,$224.54"). Lookbehind juga menolak "," dan digit, jadi
    # grup digit yang merupakan bagian dari angka berkoma (atau dari
    # angka yang lebih panjang) tidak pernah cocok.
    # Bug 2 (30 Nov): a bare decimal that rounds to range_position
    # is skipped inside format_price above (range_position kwarg).
    content = re.sub(r'(?<![\$,0-9])(\d+\.\d{4,})', format_price, content)
    
    # 6. Jika tidak ada blank line, pecah berdasarkan kalimat
    if '\n\n' not in content:
        # Split berdasarkan titik, tanda tanya, atau seru diikuti spasi
        sentences = re.split(r'(?<=[.!?])\s+', content)
        if len(sentences) > 1:
            # Jika ada kalimat yang terlalu panjang (>100 kata), split juga berdasarkan ","
            # Gabungkan 2 kalimat per paragraf
            paragraphs = []
            for i in range(0, len(sentences), 2):
                para = ' '.join(sentences[i:i+2])
                paragraphs.append(para)
            content = '\n\n'.join(paragraphs)

    # 7. Konsisten: 1 blank line antar paragraf
    content = re.sub(r'\n{3,}', '\n\n', content)
    content = re.sub(r'\n{2,}', '\n\n', content)
    
    # 8. Tambahkan $SYMBOL di awal hanya jika tidak ada sama sekali.
    # (Kalau ticker sudah ada di tengah, jangan tambah lagi di depan —
    # cleaner di atas sudah memastikan ticker cuma muncul sekali.)
    if f"${symbol_upper}" not in content.upper():
        content = f"${symbol_upper} " + content

    # 9. No forced sign-off. Editorial v2 forbids template closers
    # ("watching from here", "monitoring the session", "tracking the
    # move"): a post ends where its observation ends. The old code
    # appended "tracking the move." here — removed.
    content = content.strip()
    # 10. Perbaiki spasi ganda
    content = re.sub(r' {2,}', ' ', content)
    
    # 11. Pastikan ada blank line antar paragraf
    # Jika masih tidak ada blank line, split berdasarkan ". "
    if '\n\n' not in content:
        parts = content.split('. ')
        if len(parts) > 3:
            # Kelompokkan 2-3 kalimat per paragraf
            new_parts = []
            for i in range(0, len(parts), 2):
                new_parts.append('. '.join(parts[i:i+2]))
            content = '.\n\n'.join(new_parts)
            if not content.endswith('.'):
                content += '.'
    return content.strip()

def validate_post(content: str, symbol: str = None) -> tuple[bool, str]:
    """Validate post content."""
    if not content:
        return False, "Empty content"

    if symbol and has_double_symbol(content, symbol):
        return False, "Double symbol detected"
    
    if is_reasoning_leak(content):
        return False, "Reasoning leak detected"

    violation = has_editorial_violation(content)
    if violation:
        return False, f"Editorial violation: {violation}"

    slop = find_slop_issue(content)
    if slop:
        return False, f"Slop violation: {slop}"

    causal = find_causal_claim(content)
    if causal:
        return False, f"Causal claim: {causal}"

    dash = find_em_dash_issue(content)
    if dash:
        return False, em_dash_reason(dash)

    if len(content) < 100:
        return False, "Content too short"

    content = re.sub(r'\$([A-Z]+)[\'"]?s\b', r'$\1', content)

    return True, content


def validate_longform(title: str, content: str, symbol: str = None) -> tuple[bool, str]:
    """Validate a long-form article (title + body) — V3 Phase 1.

    Same no-fabrication / no-advice / editorial rules as short posts,
    but article sections may use lists and headings, so the two list
    patterns and the first-word heuristic of the short-form gate do
    NOT apply here. The exactly-1-cashtag rule is enforced by the
    caller (clean_redundant_symbol_references); this gate rejects a
    cashtag in the title, which would break the count.
    Returns (True, cleaned_body) or (False, reason).
    """
    if not title or not title.strip():
        return False, "Missing title"
    title = title.strip()
    if len(title) > LONGFORM_MAX_TITLE_CHARS:
        return False, "Title too long"
    if "$" in title:
        return False, "Cashtag in title"

    if not content:
        return False, "Empty content"
    content = content.strip()
    if len(content) < LONGFORM_MIN_BODY_CHARS:
        return False, f"Article too short ({len(content)} chars)"

    if symbol and has_double_symbol(content, symbol):
        return False, "Double symbol detected"

    # Section completeness (article redesign §6.4/§6.6b, text path):
    # all 5 labels present, each part meets its word minimum
    # (THE UNWRITTEN >= 25, the others >= 30), and THE UNWRITTEN
    # ends with a period and carries no "?" — a cut article must
    # never pass this gate.
    sections = split_longform_sections(content)
    for label in LONGFORM_SECTIONS:
        text = sections.get(label, "")
        words = _section_word_count(text)
        if not text:
            return False, f"Missing section: {label}"
        if label == "THE UNWRITTEN":
            if words < LONGFORM_MIN_CONCLUSION_WORDS:
                return False, "THE UNWRITTEN too short"
            if "?" in text:
                return False, "THE UNWRITTEN has question"
            if not text.rstrip().endswith("."):
                return False, "THE UNWRITTEN incomplete"
        elif words < LONGFORM_MIN_SECTION_WORDS:
            return False, f"{label} too short"

    # Pattern-only leak scan (filtered list); no first-word heuristic:
    # a section heading is legitimate in an article.
    if _has_leak_patterns(content, LONGFORM_REJECT_PATTERNS):
        return False, "Reasoning leak detected"

    violation = has_editorial_violation(content)
    if violation:
        return False, f"Editorial violation: {violation}"

    slop = find_slop_issue(content)
    if slop:
        return False, f"Slop violation: {slop}"

    dash = find_em_dash_issue(title) or find_em_dash_issue(content)
    if dash:
        return False, em_dash_reason(dash)

    content = re.sub(r'\$([A-Z]+)[\'"]?s\b', r'$\1', content)

    return True, content


def finalize_post(content: str, symbol: str) -> str:
    """Final cleanup and add symbol if missing."""
    content = content.strip()

    if content.startswith(f'${symbol}'):
        content = content[len(f'${symbol}'):].lstrip()
        content = re.sub(r'^[.,\s]+', '', content)

    content = f"${symbol} " + content
    content = re.sub(r' {2,}', ' ', content)
    content = re.sub(r'\n{3,}', '\n\n', content)
    content = re.sub(r'\.\s*$', '.', content)
#    content = re.sub(r'(?<!\$)\b(\d+\.\d{2})\b', r'$\1', content)
    return content


def is_similar_to_recent(content: str, threshold: float = 0.85) -> bool:
    """Check if content is too similar to recent posts."""
    if not get_recent_posts():
        return False

    words = set(content.lower().split())
    for prev in get_recent_posts()[-5:]:
        prev_words = set(prev.lower().split())
        if not words or not prev_words:
            continue
        intersection = words.intersection(prev_words)
        similarity = len(intersection) / max(len(words), len(prev_words))
        if similarity > threshold:
            return True
    return False


# ------------------------------------------------------- experiment modes
# Mode-validation helpers (worker C, audit §G). ADDITIVE ONLY: these
# are called by generate_post when a mode is set; validate_post /
# validate_longform behaviour is unchanged. Every helper returns a
# plain predicate; validate_mode_post combines them per mode and
# reports the first failure as (False, reason).

MODE_NAMES = ("pulse", "contrarian", "onchain")

# Contrarian falsifiability phrases (audit §G.3: "what would prove
# the author wrong"). Case-insensitive substring match.
FALSIFIABILITY_PHRASES = (
    "wrong if",
    "would prove",
    "changes my mind",
    "invalidate",
    "unless",
    "prove me wrong",
)

# A unit-carrying number: a $ amount, a percent, a multiple (x), a
# K/M/B-suffixed figure, or a spelled-out million/billion/trillion.
# A bare number ("40,000") is NOT unit-carrying — it cites nothing
# checkable on its own. Word boundaries keep "3 months" / "5 days"
# from matching as a unit.
_UNIT_NUMBER_RE = re.compile(
    r"\$\s*\d"
    r"|\d[\d,]*\.?\d*\s*(%|[xX]\b|[KMB]\b|million\b|billion\b|trillion\b)",
    re.IGNORECASE)

# The word "watch" as a whole word (not "watching" / "watchlist").
_WATCH_RE = re.compile(r"\bwatch\b", re.IGNORECASE)

MAX_HEADLINE_LINE_CHARS = 90


def ends_with_question(post: str) -> bool:
    """True when the post's last non-blank character is '?'. The
    question gate (audit §G.5): every experiment post ends with
    ONE specific question."""
    return bool((post or "").strip().endswith("?"))


def has_falsifiability_phrase(post: str) -> bool:
    """True when the post names what would prove the author wrong."""
    lowered = (post or "").lower()
    return any(phrase in lowered for phrase in FALSIFIABILITY_PHRASES)


def has_unit_number(post: str) -> bool:
    """True when the post carries >= 1 unit-carrying number."""
    return bool(_UNIT_NUMBER_RE.search(post or ""))


def has_watch_clause(post: str) -> bool:
    """True when the word "watch" appears in the last two sentences
    (audit §G.4: "what to watch next")."""
    sentences = [s.strip() for s in
                 re.split(r"(?<=[.!?])\s+", (post or "").strip()) if s.strip()]
    tail = " ".join(sentences[-2:])
    return bool(_WATCH_RE.search(tail))


def _headline_lines(post: str) -> list:
    """Non-empty lines of the post's first paragraph (the headline
    block): text before the first blank line."""
    first = re.split(r"\n\s*\n", (post or "").strip(), maxsplit=1)[0]
    return [line.strip() for line in first.split("\n") if line.strip()]


def check_pulse_headline(post: str, symbol: str = None) -> tuple:
    """Market Pulse headline rule (audit §G.2): the headline block
    is at most 2 lines, each <= 90 chars, and the second line
    exists and is non-empty. Line 1 starting with $SYMBOL is NOT
    checked here — validate_draft_json already enforces it
    ("cashtag_not_first") before this runs; duplicating it would
    double-report the same failure. Returns (True, "") or
    (False, reason)."""
    lines = _headline_lines(post)
    if len(lines) < 2:
        return (False, "mode_pulse_headline_missing_second_line")
    if len(lines) > 2:
        return (False, "mode_pulse_headline_too_many_lines")
    for line in lines[:2]:
        if len(line) > MAX_HEADLINE_LINE_CHARS:
            return (False, "mode_pulse_headline_too_long")
    return (True, "")


def validate_mode_post(post: str, symbol: str, mode: str) -> tuple:
    """Mode checks for one generated post. Question gate first
    (all modes: the post must end with '?'), then the per-mode
    check. Returns (True, "") or (False, reason); the caller
    retries once with the reason, then skips. The numbers the post
    cites were already matched to the snapshot by
    validate_draft_json before this runs — the onchain check here
    only adds the >= 1 unit-carrying number presence check, which
    validate_draft_json passes vacuously with none."""
    if mode not in MODE_NAMES:
        return (False, f"mode_unknown:{mode}")
    if not ends_with_question(post):
        return (False, "mode_question_missing")
    if mode == "pulse":
        return check_pulse_headline(post, symbol)
    if mode == "contrarian":
        if not has_falsifiability_phrase(post):
            return (False, "mode_contrarian_no_falsifiability")
        return (True, "")
    # onchain
    if not has_unit_number(post):
        return (False, "mode_onchain_no_number")
    if not has_watch_clause(post):
        return (False, "mode_onchain_no_watch_clause")
    return (True, "")





