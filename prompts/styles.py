import random
import threading

# ─────────────────────────────────────────────
# HOOKS
# Data-first. Fewer generic statements.
# ─────────────────────────────────────────────

HOOKS = {
    "HOT": [
        "volume expanded faster than price reacted.",
        "activity jumped while price stayed near current levels.",
        "participation increased without a major breakout.",
        "volume expanded during the session.",
        "activity increased alongside the move.",
        "price and volume changed together.",
        "trading activity remained active.",
        "volume remained a notable part of the session.",
        "volume picked up without a clear catalyst.",
        "more activity than the price move suggests.",
        "participation higher than the chart shows.",
        "volume running ahead of price.",
        "quiet move, but volume wasn't quiet.",
        "price barely moved. volume did.",
        "session activity above recent average.",
    ],

    "GAINERS": [
        "strong move with volume confirmation.",
        "volume stayed elevated after the move.",
        "this rally attracted more participation than recent attempts.",
        "buyers remained active after the initial move.",
        "price advanced while volume continued expanding.",
        "price continued higher during the session.",
        "volume accompanied the advance.",
        "activity remained active during the move.",
        "price and volume expanded together.",
        "the move continued through the session.",
        "move held. volume stayed with it.",
        "buyers didn't leave after the initial push.",
        "price didn't give back much of the gain.",
        "follow-through looks intact so far.",
        "the advance attracted actual participation.",
    ],

    "LOSERS": [
        "drop accelerated despite relatively light volume.",
        "buyers have yet to respond aggressively.",
        "selling pressure remained active throughout the session.",
        "volume expanded while price continued lower.",
        "the pullback attracted more activity than usual.",
        "price continued lower during the session.",
        "volume accompanied the decline.",
        "the move remained tilted to the downside.",
        "activity continued as price moved lower.",
        "price extended the decline during trading.",
        "sellers showed up consistently through the session.",
        "no real bounce attempt yet.",
        "price kept sliding without much resistance.",
        "volume didn't spike, but selling was steady.",
        "the dip wasn't bought quickly.",
        "lower, with volume confirming the direction.",
    ],

    "ALPHA": [
        "volume expanded faster than price reacted.",
        "volume expanded while price stayed mostly unchanged.",
        "interest increased despite limited price movement.",
        "volume moved. price didn't follow yet.",
        "activity picked up in a quiet token.",
        "volume ahead of price, still early.",
        "low cap, measurable volume change.",
        "interest showing up before price reacts.",
        "volume building without a news catalyst.",
        "something shifted in participation.",
        "not a big move, but volume is worth watching.",
    ],

    "NEW": [
        "early trading is establishing the initial range.",
        "price discovery remains in progress.",
        "volume is beginning to establish a baseline.",
        "the first trading sessions remain active.",
        "first sessions are still setting the range.",
        "early volume establishing initial interest levels.",
        "price finding its level in early trading.",
        "participation is building from a low base.",
        "still too early to read the direction.",
        "initial range hasn't broken convincingly yet.",
    ],

    "SIGNAL": [
        "activity increased before price reacted meaningfully.",
        "volume expanded ahead of the move.",
        "participation changed before the chart followed.",
        "activity picked up inside a relatively quiet range.",
    ],
}

HOOKS_COMMENTARY = {
    "COMMENTARY": [
        "semis diverging while mega-cap tech cools.",
        "crypto volume up, price reaction mixed.",
        "rotation looks sector-specific, not broad.",
        "macro data landed, market response was muted.",
        "correlation between BTC and altcoins breaking down this session.",
        "risk appetite looks selective today.",
        "vol up across the board but leaders and laggards swapped.",
        "this kind of divergence usually resolves within a few sessions.",
    ],
    "OPINION": [
        "worth asking: rotation or temporary noise?",
        "is this a sector shift or just a noisy session?",
        "one of those days where the data and the narrative don't match.",
        "volume says one thing, price says another.",
        "not obvious which way this resolves.",
        "the move looks real, follow-through is the question.",
    ],
}

# ─────────────────────────────────────────────
# ANGLES
# Observable interpretation only. Low-confidence language required.
# Use: may, appears, looks, seems, still early
# ─────────────────────────────────────────────

ANGLES = {
    "anomaly": [
        "volume accompanied the move.",
        "trading activity remained active during the session.",
        "price moved alongside measurable volume.",
        "the move occurred with substantial trading activity.",
    ],

    "divergence": [
        "price and volume did not expand at the same pace.",
        "volume changed more noticeably than price.",
        "activity shifted while price remained relatively contained.",
        "price and volume showed different rates of change.",
    ],
    "momentum": [
        "buyers absorbed the move without much pushback.",
        "price held after the initial move, sellers didn't follow through.",
        "the advance didn't reverse quickly, which may suggest demand is real.",
        "volume stayed with the move rather than fading after the initial push.",
        "sellers haven't been able to push price back to where it started.",
        "price isn't giving back the gain at the same pace it was made.",
    ],
    "hesitation": [
        "the move happened, but follow-through is still unclear.",
        "volume and price aren't telling the same story yet.",
        "price moved, but participation didn't expand in proportion.",
        "activity picked up but didn't sustain at the same level.",
        "the reaction looks smaller than the volume might suggest.",
        "neither buyers nor sellers have committed aggressively yet.",
    ],
}

ANGLES_COMPARISON = {
    "comparison": [
        "$TOKEN_A up {chg_a}% while $TOKEN_B moved only {chg_b}%.",
        "$TOKEN_A outperforming $TOKEN_B by a notable margin this session.",
        "$TOKEN_A volume significantly higher than $TOKEN_B despite similar price moves.",
        "momentum in $TOKEN_A appears stronger than $TOKEN_B so far.",
        "$TOKEN_A holding gains while $TOKEN_B pulled back.",
    ],
}
# ─────────────────────────────────────────────
# CTA
# Click encouragement only. No hype, no calls.
# ─────────────────────────────────────────────

CTA_VARIANTS = [
    "tracking ${symbol}.",
    "watching ${symbol}.",
    "${symbol} on watchlist.",
    "monitoring ${symbol}.",
]

# ─────────────────────────────────────────────
# TRANSITIONS
# Use rarely. Factual connectors only.
# ─────────────────────────────────────────────

TRANSITIONS = [
    "worth noting:",
    "for context:",
    "key detail:",
]

# ─────────────────────────────────────────────
# CLOSERS
# Neutral. No edge, no persona.
# ─────────────────────────────────────────────

CLOSERS = [
    "the next few sessions should clarify the move.",
    "follow-through matters from here.",
    "still needs confirmation from price action.",
    "worth watching if activity stays elevated.",
    "momentum looks active for now.",
    "price remains at current levels.",
    "the move is still developing.",
    "activity remains in focus.",
    "trading remains active.",
    "the session is still unfolding.",

]

ANGLES.update(ANGLES_COMPARISON)
# ─────────────────────────────────────────────
# GETTERS
# ─────────────────────────────────────────────

def get_hook(category: str) -> str:
    return random.choice(HOOKS.get(category, HOOKS["HOT"]))

def get_angle(angle_type: str = None) -> str:
    if angle_type and angle_type in ANGLES:
        return random.choice(ANGLES[angle_type])
    pool = [line for values in ANGLES.values() for line in values]
    return random.choice(pool)

def get_cta(symbol: str) -> str:
    return random.choice(CTA_VARIANTS).replace("${symbol}", f"${symbol}")

def get_transition(probability: float = 0.2) -> str:
    if random.random() > probability:
        return ""
    return random.choice(TRANSITIONS)

from config import CLOSER_ENABLED, OPENING_ANGLE_FILE
def get_closer(probability: float = 0.3) -> str:
    if not CLOSER_ENABLED:
        return ""
    if random.random() > probability:
        return ""
    return random.choice(CLOSERS)

# Helper untuk comparison posts (butuh 2 tokens)
def get_comparison_hook(symbol_a: str, chg_a: float, symbol_b: str, chg_b: float) -> str:
    import random
    templates = [
        f"${symbol_a} +{chg_a:.1f}% while ${symbol_b} moved only +{chg_b:.1f}%.",
        f"${symbol_a} outperforming ${symbol_b} by a wide margin today.",
        f"${symbol_a} and ${symbol_b} diverging, same sector, different tape.",
        f"${symbol_a} moved. ${symbol_b} didn't follow.",
    ]
    return random.choice(templates)

# ========== GETTERS (additions) ==========

# Track recent posts for similarity check
recent_posts = []


def generate_data_anchor(symbol: str, price: float, change_24h: float, volume_24h: float) -> str:
    """Generate a factual data anchor with real numbers."""
    vol_m = volume_24h / 1_000_000
    
    # Format price sesuai range
    if price < 0.001:
        price_str = f"{price:.7f}"
    elif price < 1:
        price_str = f"{price:.4f}"
    else:
        price_str = f"{price:.2f}"
    
    templates = [
        f"${symbol} at ${price_str}, {change_24h:+.1f}% with ${vol_m:.1f}M volume.",
        f"${symbol} moved {change_24h:+.1f}% to ${price_str}, volume ${vol_m:.1f}M.",
        f"${symbol} ${vol_m:.1f}M volume, price ${price_str}, {change_24h:+.1f}%.",
        f"${symbol} {change_24h:+.1f}% on ${vol_m:.1f}M volume, price ${price_str}.",
        f"${symbol} at ${price_str}, volume ${vol_m:.1f}M, {change_24h:+.1f}%.",
        f"${symbol} {change_24h:+.1f}%, ${vol_m:.1f}M traded, price ${price_str}.",
        f"price ${price_str}, ${vol_m:.1f}M volume, ${symbol} {change_24h:+.1f}%.",
    ]
    return random.choice(templates)


def is_too_similar(new_post: str, threshold: float = 0.7) -> bool:
    """Check if new_post is too similar to recent posts using Jaccard similarity."""
    if not recent_posts:
        return False

    new_words = set(new_post.lower().split())
    if not new_words:
        return False

    for prev in recent_posts:
        prev_words = set(prev.lower().split())
        if not prev_words:
            continue
        intersection = len(new_words & prev_words)
        union = len(new_words | prev_words)
        similarity = intersection / union if union > 0 else 0
        if similarity > threshold:
            return True
    return False


def add_to_recent(post: str) -> None:
    """Add post to recent_posts, keep max 10 entries."""
    recent_posts.append(post)
    if len(recent_posts) > 10:
        recent_posts.pop(0)


# ========== EDITORIAL v2 — VOICE CALIBRATION ==========
# Few-shot calibration for SQ-Alpha, The Skeptical Market Observer.
# Learn the VOICE below, not the sentence structure: the examples
# illustrate tone, stance and restraint. Do not copy their paragraph
# shape, length, or phrasing from post to post — a model that
# memorizes the examples produces the same template problem this
# calibration exists to prevent.
# =========================================================

VOICE_CALIBRATION = """
VOICE CALIBRATION
- Analytical, skeptical, and composed, with occasional dry wit; state direct conclusions.
- Skepticism does not require disagreement; if the evidence supports the consensus, say so.
- Humor is occasional and secondary to analysis; never manufacture controversy.
- Prefer an honest observation over an impressive-sounding conclusion.
- Sound like a person who trades, not a press release; never open with "in a world where" or "let's dive in".
- Tersirat: imply the absence of a cause, never invent one.
"""

# Generic-AI slop phrases (persona-lock port, 23 Dec 2026): the
# corporate-filler / press-release register the Antigravity branch
# banned on stale main. Kept separate from EDITORIAL_FORBIDDEN
# (template habits) because find_slop_issue() also applies the
# hedge-stack rule. Matched case-insensitively as substrings.
SLOP_PHRASES = (
    "in a world where",
    "let's dive in",
    "lets dive in",
    "delve into",
    "it's important to note",
    "it is important to note",
    "in conclusion",
    "furthermore",
    "moreover",
    "in today's fast-paced",
    "ever-evolving",
    "game-changer",
    "game changer",
    "revolutionize",
    "cutting-edge",
    "state-of-the-art",
    "as an ai",
    "we're excited to announce",
    "we are excited to announce",
    "thrilled to announce",
    "groundbreaking",
    "unlock the potential",
    "harness the power",
    "navigate the landscape",
    "in the realm of",
    "when it comes to",
    "at the end of the day",
    "needless to say",
    "it goes without saying",
    "a testament to",
    "plays a crucial role",
    "plays a vital role",
    "robust ecosystem",
    "vibrant ecosystem",
    "seamless experience",
    "take it to the next level",
    "the future is bright",
    "only time will tell",
)

# Phrases the editorial quality gate rejects. These are the template
# habits Editorial v2 exists to kill, plus the hype phrases the
# system prompt already forbids. Matched case-insensitively.
EDITORIAL_FORBIDDEN = [
    "watching from here",
    "monitoring the session",
    "market participants are closely watching",
    "only time will tell",
    "tracking the move",
    "under the surface",
    "whispers",
    "hidden accumulation",
    "nobody is noticing",
    "smart money",
    "the tape says",
    "market sleeping",
    "secret signal",
    "quiet before the move",
    "surgical rotation",
    "shadow accumulation",
    "silent wallets",
    "insiders loading",
    # Article redesign §3.3: the two observed generic-AI sentences
    # from the PYR article plus the template habits they exemplify.
    # The §6.1 repetition gate is the real mechanism; this list is
    # the backstop (matched case-insensitively, as today).
    "the distinction matters",
    "that makes restraint part of the analysis",
    "size is not explanation",
    "in plain terms",
    "that gap prevents",
    "neither can be asserted",
    "go beyond the evidence",
    "leaves room for",
    "is evidence of what has happened, not proof of what must happen next",
    "that makes restraint",
    "a lack of analysis",
    # Chronicles v2 (Worker B): the four v1-overused metaphors. The
    # v1 prompt recommended them as "preferred devices" and every
    # article reused them until they became a new template. Banned
    # here so the text-path gate (validate_longform /
    # has_editorial_violation) rejects any article that emits them;
    # the prompt now offers only the arc's allowed metaphors instead
    # (generators/metaphor_registry.py). Substring match, as today:
    # "the tide" also catches "the tide beneath it".
    "a passing wave",
    "the tide",
    "an unfinished chapter",
    "movement versus conviction",
]

# ========== ARTICLE REDESIGN — STANCE + VERB SCALE (spec §5.3) ==========
# Stance is code-derived, never LLM-invented (§3.4). Verb scale by
# |change_24h|: the headline verb must match the magnitude band
# (gate §6.5 checks this in generators/json_validate.py).


def derive_stance(change, category=None) -> str:
    """Code-derived article stance: BEARISH / BULLISH / NEUTRAL.

    change <= -10 -> BEARISH; >= +10 -> BULLISH; else NEUTRAL, with
    a category tiebreak when |change| < 3 (LOSERS -> BEARISH,
    GAINERS -> BULLISH). MIXED is not supported in v1 — a mixed read
    is NEUTRAL with the counter-case in the article body.
    """
    try:
        chg = float(change)
    except (TypeError, ValueError):
        chg = 0.0
    if chg <= -10:
        return "BEARISH"
    if chg >= 10:
        return "BULLISH"
    if abs(chg) < 3:
        cat = (category or "").upper()
        if cat == "LOSERS":
            return "BEARISH"
        if cat == "GAINERS":
            return "BULLISH"
    return "NEUTRAL"


# (min |change|, bearish verb, bullish verb). Bands are lower-bound
# inclusive: >= 30, 15-30, 10-15, 5-10, < 5.
VERB_SCALE = (
    (30, "COLLAPSES", "SURGES"),
    (15, "TUMBLES", "JUMPS"),
    (10, "SLIDES", "CLIMBS"),
    (5, "DIPS", "GAINS"),
    (0, "HOLDS FLAT", "EDGES UP"),
)


def verb_for_change(change) -> str:
    """The headline verb for a 24h change, per the §5.3 scale."""
    try:
        chg = float(change)
    except (TypeError, ValueError):
        chg = 0.0
    for floor, bearish, bullish in VERB_SCALE:
        if abs(chg) >= floor:
            return bearish if chg < 0 else bullish
    return "EDGES UP"

# Per-style guidance injected into the prompt. Short on purpose: the
# style name plus its job. The voice itself comes from VOICE_CALIBRATION.
STYLE_GUIDANCE = {
    "analytical": (
        "ANALYTICAL TAKE (default). State what happened, why it matters, "
        "and what evidence would change the read. Calm, direct, no forced edge."
    ),
    "contrarian": (
        "CONTRARIAN VIEW. The tape contradicts the prevailing story. Name "
        "the story, show the specific evidence against it, and say what "
        "would prove the story right after all — in words only, no "
        "numbers: never compute a gap, never restate the volume ratio "
        "as a percent, never invent a threshold. Every number must be "
        "copied verbatim from the SNAPSHOT."
    ),
    "data_observation": (
        "DATA OBSERVATION. Let the numbers lead. One anomaly, stated plainly, "
        "with the comparison that makes it anomalous. No narrative dressing."
    ),
    "dry_humor": (
        "DRY HUMOR. One dry, observational line about an absurd market "
        "moment, then the analysis. Humor is secondary — never the whole post."
    ),
}


def _chg_since_news(token) -> "float | None":
    """Price change (%) between the news snapshot and now.

    Returns None when there is no catalyst or no usable snapshot, so
    callers never treat a missing snapshot as a 0% move.
    """
    if not token.get("news_catalyst"):
        return None
    price_then = token.get("price_at_news", 0) or 0
    price_now = token.get("price", 0) or 0
    if not price_then or not price_now:
        return None
    return (price_now - price_then) / price_then * 100


def _vol_chg_since_news(token) -> "float | None":
    """Volume change (%) between the news snapshot and now, or None."""
    if not token.get("news_catalyst"):
        return None
    vol_then = token.get("volume_at_news", 0) or 0
    vol_now = token.get("volume_24h", 0) or 0
    if not vol_then or not vol_now:
        return None
    return (vol_now - vol_then) / vol_then * 100


def _anomaly(token, scores=None) -> float:
    """Anomaly signal in 0..1. Prefers the pipeline's own anomaly score
    when the caller passes scores; otherwise mirrors the same thresholds
    from the raw fields (see processors/score.py anomaly_score)."""
    if scores:
        value = scores.get("anomaly")
        if value is not None:
            return float(value)
    vol = token.get("volume_24h", 0) or 0
    chg = abs(token.get("price_change_percent", 0) or 0)
    if vol > 100_000_000 and chg < 1.0:
        return 0.9
    if vol > 50_000_000 and chg < 2.0:
        return 0.7
    if vol > 10_000_000 and chg < 3.0:
        return 0.5
    if vol < 1_000_000 and chg > 10:
        return 0.8
    return 0.2


def select_editorial_style(token, scores=None) -> str:
    """Pick the editorial style from the token's own data — never a draw.

    Deterministic priority, first match wins:
    1. data_observation — a real anomaly: anomaly score >= 0.7, or
       volume moved >= 50% since the news landed.
    2. contrarian — the tape since the catalyst contradicts the day's
       story: price moved >= 3% one way since the news while the 24h
       change is >= 3% the other way.
    3. dry_humor — a phenomenon worth satirizing: a >= 15% move with no
       catalyst at all, or a >= 10% move that ended mid-range (a big
       session that went nowhere).
    4. analytical — the default when nothing above applies.

    Randomisation is only for delivery variation, never for this choice.
    """
    chg = token.get("price_change_percent", 0) or 0
    has_news = bool(token.get("news_catalyst"))
    range_pos = token.get("range_position", 0.5)

    vol_chg_news = _vol_chg_since_news(token)
    if _anomaly(token, scores) >= 0.7:
        return "data_observation"
    if vol_chg_news is not None and abs(vol_chg_news) >= 50:
        return "data_observation"

    chg_news = _chg_since_news(token)
    if chg_news is not None and abs(chg_news) >= 3 and abs(chg) >= 3:
        if (chg_news > 0) != (chg > 0):
            return "contrarian"

    if not has_news and abs(chg) >= 15:
        return "dry_humor"
    if abs(chg) >= 10 and 0.3 <= range_pos <= 0.7:
        return "dry_humor"

    return "analytical"


def _range_position(token) -> float:
    """Position of price inside the 24h high/low range, 0..1.

    Derived from the ticker's own high/low/price when available
    (normalize_token drops the collector's range_position field, so
    the live pipeline cannot rely on it); falls back to the token's
    range_position field, then to the midpoint. Same derivation as
    schedulers/card_renderer._range_position, kept separate so
    prompts never imports schedulers.
    """
    high = token.get("high_24h") or 0
    low = token.get("low_24h") or 0
    price = token.get("price") or 0
    if high and low and high > low and price:
        return max(0.0, min(1.0, (price - low) / (high - low)))
    rp = token.get("range_position")
    if rp is not None:
        try:
            return max(0.0, min(1.0, float(rp)))
        except (TypeError, ValueError):
            pass
    return 0.5


def select_post_format_with_reason(token, category, scores=None, counts=None):
    """Like select_post_format, but also returns the long-form
    justification — the editorial angle the research pack carries
    (spec §4.1): "anomaly" / "volume event" / "contrarian" /
    "catalyst follow-through" / "range edge". The justification is
    None when the format is not longform. select_post_format calls
    this and returns only the format, so its behavior is unchanged.
    """
    from config import IMAGE_MAX_PER_DAY, LONGFORM_MAX_PER_DAY

    counts = counts or {}
    image_used = counts.get("image", 0) or 0
    longform_used = counts.get("longform", 0) or 0

    chg = token.get("price_change_percent", 0) or 0
    vol = token.get("volume_24h", 0) or 0
    has_news = bool(token.get("news_catalyst"))
    range_pos = _range_position(token)
    anomaly = _anomaly(token, scores)
    chg_news = _chg_since_news(token)
    vol_chg_news = _vol_chg_since_news(token)

    if longform_used < LONGFORM_MAX_PER_DAY:
        contrarian = (
            chg_news is not None
            and abs(chg_news) >= 3
            and abs(chg) >= 3
            and (chg_news > 0) != (chg > 0)
        )
        catalyst_followthrough = (
            has_news and chg_news is not None and abs(chg_news) >= 5
        )
        range_edge = (range_pos <= 0.10 or range_pos >= 0.90) and abs(chg) >= 5
        volume_event = vol_chg_news is not None and abs(vol_chg_news) >= 50
        if anomaly >= 0.7:
            return "longform", "anomaly"
        if volume_event:
            return "longform", "volume event"
        if contrarian:
            return "longform", "contrarian"
        if catalyst_followthrough:
            return "longform", "catalyst follow-through"
        if range_edge:
            return "longform", "range edge"

    if image_used < IMAGE_MAX_PER_DAY:
        if (
            anomaly >= 0.5
            or abs(chg) >= 10
            or vol > 50_000_000
            or range_pos <= 0.15
            or range_pos >= 0.85
        ):
            return "image", None

    return "short", None


def select_post_format(token, category, scores=None, counts=None) -> str:
    """Decide the publishing format BEFORE generation: "short",
    "image", or "longform".

    The decision is deterministic from the token's own data plus the
    per-format counts already scheduled today — never a draw — and
    reuses the signals and thresholds of select_editorial_style and
    processors/score.py instead of inventing new ones. `category` is
    accepted for symmetry with the (token, category, scores) call
    convention; no rule uses it yet. `counts` is {"image": n,
    "longform": n} (None counts as zeros); caps come from config.

    Long-form is checked first (rarest, strictest) and needs ONE
    justification — spec section 2B: never convert an ordinary
    observation into an article merely to use the feature:
    1. divergence: anomaly >= 0.7 (same bar as data_observation).
    2. volume event: 24h volume moved >= 50% since the news landed
       (same bar as data_observation's second rule).
    3. contradiction: the tape since the catalyst contradicts the
       day's story (same rule as the contrarian style).
    4. catalyst follow-through: a catalyst exists and price moved
       >= 5% since it landed — a story with a second act.
    5. range edge + move: price at <= 0.10 or >= 0.90 of its 24h
       range with a >= 5% move (a market-structure extreme).

    Image needs ONE data-heavy justification (spec section 4: the
    card must carry an observation worth visualising):
    1. anomaly >= 0.5 (volume/price divergence worth showing).
    2. |24h change| >= 10% (a big move — the card carries it).
    3. 24h volume > $50M (liquidity score >= 0.8: a big volume day).
    4. range edge: <= 0.15 or >= 0.85 (the thresholds _data_section
       uses for near-high/low context — the range bar adds info).

    When a format's cap is already used, selection falls through to
    the next format; ordinary tokens always land on "short".
    """
    fmt, _ = select_post_format_with_reason(token, category, scores, counts)
    return fmt


def insufficient_insight(token, scores=None) -> "str | None":
    """Quality-over-quota pre-check, run before any LLM call.

    Returns a short skip reason, or None when the token is worth a post.
    The bar is deliberately low: a real move, a catalyst, or a notable
    volume story is enough. Only genuinely empty tapes are skipped —
    never skip just because the move is small or the market is boring;
    a short honest post beats no post, and a boring market is itself
    an observation for the analytical style.
    """
    price = token.get("price", 0) or 0
    vol = token.get("volume_24h", 0) or 0
    if price <= 0 or vol <= 0:
        return "no_valid_data"

    chg = abs(token.get("price_change_percent", 0) or 0)
    range_pos = token.get("range_position", 0.5)
    has_news = bool(token.get("news_catalyst"))
    if (
        not has_news
        and chg < 1.0
        and 0.3 <= range_pos <= 0.7
        and _anomaly(token, scores) < 0.5
        and vol < 10_000_000
    ):
        return "no_observation"

    return None


# ========== OPENING ANGLES — first-line variety ==========
# Why this exists: Editorial v2 removed forced verbatim hooks, so the
# model improvises every opening — and improvisation converges on the
# most probable opener ("$X slipped N%") for every post in a category.
# The system prompt already forbids repeatedly opening with a price
# move, but a prohibition without a mechanism does not change the
# model's default. These angles supply the mechanism: each post gets
# ONE angle, drawn from a rotating deck, as an instruction — never
# verbatim text. The model still writes the words; the angle only
# decides HOW the post opens. Every angle is data-anchored (it points
# at a relationship inside the DATA block) and contains none of the
# EDITORIAL_FORBIDDEN phrases. Direction-agnostic on purpose: the
# angle describes a way of opening, not what the move was, so the
# same pool serves gainers, losers, flat tapes and anomalies.
# =========================================================

OPENING_ANGLES = {
    "contrast": (
        "Open with a contrast inside the data: the move vs the volume, "
        "the move vs the 24h range, or the move vs the news. Lead with "
        "whichever pair disagrees most."
    ),
    "question": (
        "Open with the one question the data raises — the thing a "
        "reader would want answered before anything else. Pose the "
        "question first; do not answer it in the first line."
    ),
    "cold_number": (
        "Open with the single most surprising number in the data, "
        "stated bare, then explain in the next sentence why it is "
        "surprising."
    ),
    "range_position": (
        "Open with where the token sits in its 24h range, then reveal "
        "how it got there."
    ),
    "aftermath": (
        "Open with what happened AFTER the move: did it hold, fade, "
        "or reverse? The aftermath is the hook, not the move itself."
    ),
    "participation": (
        "Open with who showed up: was this broad participation or a "
        "thin, calm push? Lead with the participation read, then the move."
    ),
    "understatement": (
        "Open by understating the session, then let the actual number "
        "land in the second sentence."
    ),
    "normal_day": (
        "Open by comparing this session to a normal session for this "
        "token: is this an unusual day, or an ordinary day with an "
        "unusual number attached?"
    ),
    "absurdity": (
        "Open with the dry absurdity the data supports: motion that "
        "went nowhere, a big number attached to a small move, or heavy "
        "volume on a flat tape."
    ),
    "absence": (
        "Open with the second-order observation: what did NOT happen — "
        "no bounce, no volume spike, no follow-through — and why the "
        "absence is the interesting part."
    ),
}

# Rotating deck, persistent per posting day: an angle used today is
# never drawn again until the 07:00 WIB reset (same reset window as
# the post counter). Used angles live in a small JSON file in cache/
# (a Docker volume), so the exclusion survives restarts — the
# in-memory deck is only the remainder of the current cycle. When
# all 10 angles are used before the reset (possible above 10
# posts/day), the used list clears and a fresh cycle starts: repeats
# are allowed only after every angle has had its turn. All file
# access is best-effort — a missing/corrupt/unwritable state file
# degrades to the in-memory deck, never a crash. The lock is
# re-entrant: record_angle_used is called both directly and from
# inside next_opening_angle.
_angle_deck: "list[str]" = []
_angle_lock = threading.RLock()
_last_angle: "str | None" = None
# Tests point this at a tmp file; production uses the config path.
ANGLE_STATE_FILE: str = OPENING_ANGLE_FILE


def _today_key() -> str:
    """Reset-window key for the current posting day. Same 07:00 WIB
    window as storage/post_counter.py (RESET_HOUR stays the single
    source of truth there); the computation is duplicated here so
    prompts/ never imports storage/."""
    from datetime import datetime, timedelta

    from storage.post_counter import RESET_HOUR

    from config import WIB

    now = datetime.now(WIB)
    reset = datetime(now.year, now.month, now.day, RESET_HOUR, 0, 0, tzinfo=WIB)
    if now < reset:
        reset -= timedelta(days=1)
    return reset.strftime("%Y-%m-%d_%H:%M")


def _read_used() -> "list[str]":
    """Angles already used today, from the state file. Empty on any
    failure or when the stored day is not today."""
    import json
    import os

    try:
        if not os.path.exists(ANGLE_STATE_FILE):
            return []
        with open(ANGLE_STATE_FILE, "r") as f:
            data = json.load(f)
        if data.get("reset_key") != _today_key():
            return []
        used = data.get("used", [])
        return [u for u in used if u in OPENING_ANGLES]
    except Exception:
        return []


def _write_used(used: "list[str]") -> None:
    """Persist the used list for today. Best-effort; callers hold
    _angle_lock."""
    import json
    import os

    try:
        os.makedirs(os.path.dirname(ANGLE_STATE_FILE), exist_ok=True)
        with open(ANGLE_STATE_FILE, "w") as f:
            json.dump({"reset_key": _today_key(), "used": used}, f)
    except Exception:
        pass


def _refill_deck(rng: "random.Random | None" = None) -> None:
    """Shuffle a fresh deck from the angles not yet used today. The
    first card drawn (deck pops from the end) is never the angle
    drawn last, so no two adjacent posts — even across a cycle
    boundary — share an opening angle. Callers hold _angle_lock."""
    global _angle_deck
    used = _read_used()
    names = [n for n in OPENING_ANGLES if n not in used]
    if not names:
        # Every angle used today: fresh cycle, used list restarts.
        _write_used([])
        names = list(OPENING_ANGLES)
    (rng or random).shuffle(names)
    if _last_angle is not None and len(names) > 1 and names[-1] == _last_angle:
        names[-1], names[0] = names[0], names[-1]
    _angle_deck = names


def record_angle_used(name: str) -> None:
    """Record an angle as used today (no double-record). Used by
    the deck draw and by the card-type mapping, which assigns an
    angle without drawing — later deck draws then skip it."""
    with _angle_lock:
        used = _read_used()
        if name not in used:
            used.append(name)
            _write_used(used)


def next_opening_angle() -> "tuple[str, str]":
    """Draw the next (name, instruction) from the rotating deck,
    recording it as used today."""
    global _last_angle
    with _angle_lock:
        if not _angle_deck:
            _refill_deck()
        name = _angle_deck.pop()
        _last_angle = name
        record_angle_used(name)
    return name, OPENING_ANGLES[name]


def reset_opening_deck(seed: "int | None" = None, clear_file: bool = True) -> None:
    """Empty the deck. Tests pass a seed for a deterministic order.
    clear_file=False keeps the state file (simulates a restart)."""
    global _angle_deck, _last_angle
    with _angle_lock:
        _angle_deck = []
        _last_angle = None
        if clear_file:
            _write_used([])
        if seed is not None:
            _refill_deck(random.Random(seed))


# ========== CARD TYPES — Fase 3 redesign ==========
# The card type is decided BEFORE generation from the snapshot's
# signals (same thresholds as the spec's type table). Priority:
# Relative Weakness > Volume Spike > Range Squeeze > Thin Tape,
# first match wins. A token matching NO type stays a text post —
# the image slot is not consumed. Pure function of explicit
# signals: prompts/ never imports schedulers/, so the caller
# (prepare_post) extracts the signals from the snapshot.
# =========================================================

def select_card_type(*, change: float, volume_ratio=None,
                     range_width_pct=None, range_position: float = 0.5,
                     btc_relative=None):
    """Pick the card type for an image post, or None for text-only.

    - relative_weakness: token change minus BTC change <= -5 pts
      (needs BTC context; unknowable without it).
    - volume_spike: 24h volume >= 2.0x the 7d daily average.
    - range_squeeze: 24h range width < 3% AND range position 0.25-0.75.
    - thin_tape: volume < 0.5x the 7d average AND |change| < 3%.
    """
    if btc_relative is not None and btc_relative <= -5:
        return "relative_weakness"
    if volume_ratio is not None and volume_ratio >= 2.0:
        return "volume_spike"
    if (range_width_pct is not None and range_width_pct < 3
            and 0.25 <= range_position <= 0.75):
        return "range_squeeze"
    if (volume_ratio is not None and volume_ratio < 0.5
            and abs(change) < 3):
        return "thin_tape"
    return None


# Opening angle per card type (spec table). Types with two mapped
# angles prefer the one not yet used today; the mapping wins even
# when both were already used — the card and the text must agree.
CARD_TYPE_ANGLES = {
    "thin_tape": ("absence", "understatement"),
    "volume_spike": ("participation", "contrast"),
    "range_squeeze": ("range_position",),
    "relative_weakness": ("contrast",),
}


def card_type_angle(card_type: str) -> "tuple[str, str]":
    """The (name, instruction) opening angle for a card type.

    Prefers the first mapped angle not yet used today; when every
    mapped angle was already used, the first mapped angle still
    wins over the deck. Callers record the angle via
    record_angle_used (generate_post does this for explicit angles).
    """
    names = CARD_TYPE_ANGLES[card_type]
    with _angle_lock:
        used = _read_used()
    for name in names:
        if name not in used:
            return name, OPENING_ANGLES[name]
    name = names[0]
    return name, OPENING_ANGLES[name]
