"""Seed evaluation set for the evolution harness.

Each case is one generation input: the token snapshot, its category,
and (optionally) the code-selected angle. The fixtures are the same
live inputs the test suite already treats as canonical
(``tests/test_shortpost.py`` HYPE/PYTH/XYZ) plus the demo tokens from
``scripts/demo_editorial_v2.py``. No network, no LLM: ``build_evalset``
only runs the deterministic scoring pre-check so a case that would be
skipped before any model call never enters the set.

The eval set is a *yardstick*, not a training set. It exists so a
proposed brain edit can be measured against the same inputs the
baseline was measured on.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from processors.score import score_token
from prompts.styles import insufficient_insight

# --- Live inputs reconstructed in tests/test_shortpost.py -----------
HYPE_TOKEN = {"symbol": "HYPE", "price": 67.97,
              "price_change_percent": 0.5, "volume_24h": 44_700_000,
              "volume_ratio_7d": 1.26, "high_24h": 72.21,
              "low_24h": 66.85, "range_position": 0.22,
              "btc_change_24h": 0.4}
HYPE_SNAPSHOT = {"price": 67.97, "change_24h": 0.5,
                 "volume_24h": 44_700_000, "volume_ratio": 1.26,
                 "high": 72.21, "low": 66.85, "range_position": 0.22,
                 "btc_change": 0.4}

PYTH_TOKEN = {"symbol": "PYTH", "price": 0.0496,
              "price_change_percent": 6.5, "volume_24h": 2_000_000,
              "high_24h": 0.05034, "low_24h": 0.04582,
              "range_position": 0.93, "btc_change_24h": 0.4}
PYTH_SNAPSHOT = {"price": 0.0496, "change_24h": 6.5,
                 "volume_24h": 2_000_000, "high": 0.05034,
                 "low": 0.04582, "range_position": 0.93,
                 "btc_change": 0.4}

XYZ_TOKEN = {"symbol": "XYZ", "price": 1.50,
             "price_change_percent": 5.0, "volume_24h": 1_000_000,
             "range_position": 0.5}
XYZ_SNAPSHOT = {"change_24h": 5.0, "volume_ratio": 1.0,
                "range_position": 0.5, "range_width_pct": 40.0,
                "btc_relative": 1.0}

# --- Demo tokens from scripts/demo_editorial_v2.py -------------------
KITE_TOKEN = {"symbol": "KITE", "price": 2.40,
              "price_change_percent": 4.2, "volume_24h": 8_500_000,
              "range_position": 0.55}
NOVA_TOKEN = {"symbol": "NOVA", "price": 95.50,
              "price_change_percent": 6.0, "volume_24h": 12_000_000,
              "range_position": 0.6,
              "news_catalyst": "NOVA launches mainnet",
              "price_at_news": 100.0, "volume_at_news": 11_000_000}
ORBIT_TOKEN = {"symbol": "ORBIT", "price": 0.85,
               "price_change_percent": 0.4, "volume_24h": 150_000_000,
               "range_position": 0.5}
MEME_TOKEN = {"symbol": "MEME", "price": 0.0121,
              "price_change_percent": 21.0, "volume_24h": 6_000_000,
              "range_position": 0.5}

# --- Second case per angle (30 Dec 2026) -----------------------------
# One case per angle made the verdict a coin flip: at samples=1 a
# single case is 1/7 of the pass rate, and two live runs both
# turned on one too_short_words case. Two cases per angle (12
# total with the two angle-None seeds) halves that granularity
# and covers each contract on both a gainers and a quiet/losers
# tape. Symbols are fictional demo tokens like KITE/NOVA above.
VELA_TOKEN = {"symbol": "VELA", "price": 3.18,
              "price_change_percent": -8.4, "volume_24h": 9_400_000,
              "volume_ratio_7d": 1.83, "high_24h": 3.52,
              "low_24h": 3.11, "range_position": 0.17,
              "btc_change_24h": -1.2}
TIDE_TOKEN = {"symbol": "TIDE", "price": 0.642,
              "price_change_percent": 1.2, "volume_24h": 21_000_000,
              "volume_ratio_7d": 0.94, "high_24h": 0.668,
              "low_24h": 0.621, "range_position": 0.45,
              "btc_change_24h": 0.3}
BRISK_TOKEN = {"symbol": "BRISK", "price": 12.75,
               "price_change_percent": 9.1, "volume_24h": 4_200_000,
               "volume_ratio_7d": 0.61, "high_24h": 13.02,
               "low_24h": 11.58, "range_position": 0.81,
               "btc_change_24h": 2.1}
STILL_TOKEN = {"symbol": "STILL", "price": 1.04,
               "price_change_percent": 0.3, "volume_24h": 88_000_000,
               "volume_ratio_7d": 1.02, "high_24h": 1.06,
               "low_24h": 1.02, "range_position": 0.5,
               "btc_change_24h": -0.2}
FRAME_TOKEN = {"symbol": "FRAME", "price": 27.40,
               "price_change_percent": -3.1, "volume_24h": 15_600_000,
               "volume_ratio_7d": 1.37, "high_24h": 29.85,
               "low_24h": 26.90, "range_position": 0.17,
               "btc_change_24h": 0.9}


def _snapshot_from_token(token: dict) -> dict:
    """Derive a snapshot dict from token fields that exist."""
    pairs = (("price", token.get("price")),
             ("change_24h", token.get("price_change_percent")),
             ("volume_24h", token.get("volume_24h")),
             ("volume_ratio", token.get("volume_ratio_7d")),
             ("high", token.get("high_24h")),
             ("low", token.get("low_24h")),
             ("range_position", token.get("range_position")),
             ("btc_change", token.get("btc_change_24h")))
    return {k: v for k, v in pairs if v is not None}


# Angles spread across the five live angle contracts plus None
# (pre-rebuild prompt) so a brain edit is measured on every path.
SEED_CASES: tuple[dict[str, Any], ...] = (
    {"id": "HYPE-HOT", "category": "HOT", "angle": None,
     "token": HYPE_TOKEN, "snapshot": HYPE_SNAPSHOT},
    {"id": "PYTH-GAINERS", "category": "GAINERS", "angle": "skeptic",
     "token": PYTH_TOKEN, "snapshot": PYTH_SNAPSHOT},
    {"id": "XYZ-GAINERS", "category": "GAINERS", "angle": None,
     "token": XYZ_TOKEN, "snapshot": XYZ_SNAPSHOT},
    {"id": "KITE-GAINERS", "category": "GAINERS", "angle": "observer",
     "token": KITE_TOKEN, "snapshot": _snapshot_from_token(KITE_TOKEN)},
    {"id": "NOVA-GAINERS", "category": "GAINERS", "angle": "contrarian",
     "token": NOVA_TOKEN, "snapshot": _snapshot_from_token(NOVA_TOKEN)},
    {"id": "ORBIT-HOT", "category": "HOT", "angle": "minimalist",
     "token": ORBIT_TOKEN, "snapshot": _snapshot_from_token(ORBIT_TOKEN)},
    {"id": "MEME-GAINERS", "category": "GAINERS", "angle": "structuralist",
     "token": MEME_TOKEN, "snapshot": _snapshot_from_token(MEME_TOKEN)},
    {"id": "VELA-LOSERS", "category": "LOSERS", "angle": "skeptic",
     "token": VELA_TOKEN, "snapshot": _snapshot_from_token(VELA_TOKEN)},
    {"id": "TIDE-HOT", "category": "HOT", "angle": "observer",
     "token": TIDE_TOKEN, "snapshot": _snapshot_from_token(TIDE_TOKEN)},
    {"id": "BRISK-GAINERS", "category": "GAINERS", "angle": "contrarian",
     "token": BRISK_TOKEN, "snapshot": _snapshot_from_token(BRISK_TOKEN)},
    {"id": "STILL-HOT", "category": "HOT", "angle": "minimalist",
     "token": STILL_TOKEN, "snapshot": _snapshot_from_token(STILL_TOKEN)},
    {"id": "FRAME-LOSERS", "category": "LOSERS", "angle": "structuralist",
     "token": FRAME_TOKEN, "snapshot": _snapshot_from_token(FRAME_TOKEN)},
)


def build_evalset() -> list[dict[str, Any]]:
    """Return the seed cases enriched with deterministic scores.

    Cases the pipeline would skip before any LLM call
    (``insufficient_insight``) are dropped: measuring a prompt on an
    input that never reaches the model would add noise, not signal.
    """
    cases: list[dict[str, Any]] = []
    for seed in SEED_CASES:
        scored = score_token(seed["token"], seed["category"])
        skip = insufficient_insight(seed["token"], scored["scores"])
        if skip:
            continue
        cases.append({
            "id": seed["id"],
            "format": "short",
            "category": seed["category"],
            "angle": seed["angle"],
            "token": seed["token"],
            "snapshot": seed["snapshot"],
            "scores": scored["scores"],
            "total": scored["total"],
        })
    return cases


def save_evalset(cases: list[dict[str, Any]], path: str | Path) -> Path:
    """Write the eval set as JSON Lines (one case per line)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for case in cases:
            fh.write(json.dumps(case, ensure_ascii=False) + "\n")
    return path


def load_evalset(path: str | Path) -> list[dict[str, Any]]:
    """Read a JSON Lines eval set written by ``save_evalset``."""
    cases: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases
