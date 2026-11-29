# generators/story_arcs.py — Chronicles v2 story-arc classifier.
"""Choose an article's story arc from the data, in code — never
freely chosen by the LLM (Chronicles v2 review: v1 forced the same
bull-vs-bear pattern on every article).

`classify_arc` takes a research pack (as built by
`build_research_pack`) or a flat snapshot/facts dict plus the token
dict, and returns (arc_id, frame). The frame tells the prompt what
the story is about and what NOT to force, so the LLM narrates the
arc the data supports instead of inventing one.

Thresholds (defensible, documented — each rule names its numbers):
- silence: |change_24h| <= 1.0% AND volume_ratio < 0.5x. A tape
  that barely moved on thin volume; the story is what did NOT
  happen, so the frame forbids manufactured conflict and forced
  drama outright.
- fall-beyond-market: change_24h <= -20% AND btc_relative <= -20
  pts. A collapse far beyond BTC's move — damage the general
  market cannot explain.
- weight-of-ascent: change_24h >= +20% AND volume_ratio >= 1.5x
  AND range_position >= 0.85. A large gain on real participation
  ending near the range top: strength not yet tested by time.
- unexplained-advance: change_24h >= +3% AND btc_relative >= +3
  pts AND no catalyst identified. Movement with evidence but no
  explanation — the advance is real, its cause is unknown.
- unwelcome-arrival: volume_ratio >= 2.0x AND change_24h < 0 AND
  range_position <= 0.25. A volume surge that ends weak, near the
  range floor: participation arrived and the price still slid.
- chronicle (fallback): no archetype matches; a plain chronological
  account with no forced arc.

Precedence (first match wins — the archetypes overlap by design):
silence, fall-beyond-market, weight-of-ascent, unexplained-advance,
unwelcome-arrival, chronicle. The order matters: SSV (+51.6%,
btc_relative +51.1, no catalyst) matches both weight-of-ascent and
unexplained-advance, and the tested-by-time reading is the sharper
one; PYR (-48.8%, btc_relative -47.1) is a market-beating collapse
first and a weak close second.

A missing input field fails that rule only (never the whole
classification): a pack without volume_ratio simply cannot match
a volume rule. A pack without change_24h at all falls through to
the "chronicle" fallback.
"""
from __future__ import annotations

# Arc ids (stable strings — the prompt and the metaphor registry
# key off these).
ARC_CHRONICLE = "chronicle"
ARC_UNWELCOME_ARRIVAL = "unwelcome-arrival"
ARC_SILENCE = "silence"
ARC_WEIGHT_OF_ASCENT = "weight-of-ascent"
ARC_UNEXPLAINED_ADVANCE = "unexplained-advance"
ARC_FALL_BEYOND_MARKET = "fall-beyond-market"

# Thresholds (see the module docstring for the reasoning).
_SILENCE_MAX_ABS_CHANGE = 1.0      # %  — "near-zero move"
_SILENCE_MAX_VOLUME_RATIO = 0.5    # x  — "thin volume"
_FALL_MAX_CHANGE = -20.0           # %  — "collapse"
_FALL_MAX_BTC_RELATIVE = -20.0     # pts — "far beyond BTC"
_ASCENT_MIN_CHANGE = 20.0          # %  — "large gain"
_ASCENT_MIN_VOLUME_RATIO = 1.5     # x  — "above-average volume"
_ASCENT_MIN_RANGE_POSITION = 0.85  #    — "near range top"
_ADVANCE_MIN_CHANGE = 3.0          # %  — a real gain, not noise
_ADVANCE_MIN_BTC_RELATIVE = 3.0    # pts — outperforming BTC
_ARRIVAL_MIN_VOLUME_RATIO = 2.0    # x  — "volume well above average"
_ARRIVAL_MAX_RANGE_POSITION = 0.25  #   — "near range bottom"

# The narrative frame per arc: what the story is about, and what
# the article must NOT force onto the data.
_ARC_FRAMES = {
    ARC_UNWELCOME_ARRIVAL: {
        "about": ("A surge of participation arrived and the price "
                  "still ended weak, near the bottom of its range — "
                  "the story is the arrival that did not lift it."),
        "do_not_force": ("Do not frame the volume as demand or "
                         "support: heavy trading that ends at the "
                         "floor is not buying conviction."),
    },
    ARC_SILENCE: {
        "about": ("Almost nothing happened: a near-zero move on "
                  "thin volume. The story is what did NOT happen — "
                  "no breakout, no capitulation, no event."),
        "do_not_force": ("Do NOT force manufactured conflict or "
                         "forced drama. No bull-vs-bear battle, no "
                         "turning point, no hidden tension — a quiet "
                         "tape is the observation, not a mystery "
                         "to solve."),
    },
    ARC_WEIGHT_OF_ASCENT: {
        "about": ("A large gain on above-average volume ending near "
                  "the top of its range — strength that has not yet "
                  "been tested by time."),
        "do_not_force": ("Do not declare a breakout or a new trend: "
                         "a gain this fast, this high in its range, "
                         "is untested until it holds."),
    },
    ARC_UNEXPLAINED_ADVANCE: {
        "about": ("The price advanced and outperformed BTC, and no "
                  "catalyst was identified — movement with evidence "
                  "but no explanation."),
        "do_not_force": ("Do not invent a cause. The absence of an "
                         "explanation IS the story; never fill it "
                         "with a guessed catalyst or sentiment."),
    },
    ARC_FALL_BEYOND_MARKET: {
        "about": ("A collapse far beyond BTC's move — damage the "
                  "general market cannot explain."),
        "do_not_force": ("Do not blame general market conditions: "
                         "BTC's move is far smaller, so the fall "
                         "belongs to this token, not the market."),
    },
    ARC_CHRONICLE: {
        "about": ("No archetype matches this tape — tell it plainly, "
                  "in chronological order, without forcing an arc."),
        "do_not_force": ("Do not force a bull-vs-bear conflict or a "
                         "dramatic frame onto a tape that supports "
                         "neither."),
    },
}


def frame_for_arc(arc_id: str) -> dict:
    """The narrative frame for an arc id (a copy; the "chronicle"
    frame for an unknown id)."""
    return dict(_ARC_FRAMES.get(arc_id or "", _ARC_FRAMES[ARC_CHRONICLE]))


def _facts_and_catalyst(pack_or_facts, token):
    """Split the classifier input into (facts, catalyst_present).

    Accepts a research pack ({"facts": {...}, "catalyst": ...}) or a
    flat snapshot/facts dict. Catalyst presence comes from the
    pack's "catalyst" key, falling back to the token's
    "news_catalyst" field.
    """
    if isinstance(pack_or_facts, dict) and isinstance(
            pack_or_facts.get("facts"), dict):
        facts = pack_or_facts["facts"]
        catalyst = pack_or_facts.get("catalyst")
    else:
        facts = pack_or_facts if isinstance(pack_or_facts, dict) else {}
        catalyst = None
    if catalyst is None and isinstance(token, dict):
        catalyst = token.get("news_catalyst")
    return facts, catalyst is not None


def _num(facts, key):
    """The facts value as a float, or None when absent/unparseable."""
    try:
        value = facts.get(key)
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def classify_arc(pack_or_facts, token=None):
    """Classify the story arc from the data.

    Returns (arc_id, frame) where frame is {"about": ..., "do_not_force": ...}.
    Precedence: silence, fall-beyond-market, weight-of-ascent,
    unexplained-advance, unwelcome-arrival, then the "chronicle"
    fallback.
    """
    facts, has_catalyst = _facts_and_catalyst(pack_or_facts, token)
    chg = _num(facts, "change_24h")
    vol = _num(facts, "volume_ratio")
    pos = _num(facts, "range_position")
    btc_rel = _num(facts, "btc_relative")

    arc = ARC_CHRONICLE
    if (chg is not None and vol is not None
            and abs(chg) <= _SILENCE_MAX_ABS_CHANGE
            and vol < _SILENCE_MAX_VOLUME_RATIO):
        arc = ARC_SILENCE
    elif (chg is not None and btc_rel is not None
          and chg <= _FALL_MAX_CHANGE
          and btc_rel <= _FALL_MAX_BTC_RELATIVE):
        arc = ARC_FALL_BEYOND_MARKET
    elif (chg is not None and vol is not None and pos is not None
          and chg >= _ASCENT_MIN_CHANGE
          and vol >= _ASCENT_MIN_VOLUME_RATIO
          and pos >= _ASCENT_MIN_RANGE_POSITION):
        arc = ARC_WEIGHT_OF_ASCENT
    elif (chg is not None and btc_rel is not None
          and chg >= _ADVANCE_MIN_CHANGE
          and btc_rel >= _ADVANCE_MIN_BTC_RELATIVE
          and not has_catalyst):
        arc = ARC_UNEXPLAINED_ADVANCE
    elif (chg is not None and vol is not None and pos is not None
          and vol >= _ARRIVAL_MIN_VOLUME_RATIO
          and chg < 0
          and pos <= _ARRIVAL_MAX_RANGE_POSITION):
        arc = ARC_UNWELCOME_ARRIVAL
    return arc, dict(_ARC_FRAMES[arc])
