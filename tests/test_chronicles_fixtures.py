# tests/test_chronicles_fixtures.py — Chronicles fixture tokens.
"""Four fixture tokens for the Chronicles test-generation harness,
following the PYR pattern in tests/test_article_redesign.py
(PYR_TOKEN / PYR_CLOSES): a token dict + 24 hourly closes +
a CardSnapshot built from them.

Each fixture is internally consistent by construction:
- high_24h / low_24h are exactly max / min of the closes;
- the last close is the current price, and the 24h change implied
  by closes[0] matches price_change_percent to ~0.05 pts;
- volume_ratio (volume_24h / volume_7d_avg) is exact;
- range_position is (price - low) / (high - low).

The expected stance per fixture is derive_stance(change, category),
recorded as a comment next to each fixture.
"""
from schedulers.snapshot import CardSnapshot

# ---------------------------------------------------------------- GALA
# Slow drift up: +5.1% across the session on ~1.09x average volume,
# BTC +0.5. Mid-session peak $0.001412 (index 18), close $0.0014.
# Expected stance: derive_stance(+5.1, "GAINERS") == "NEUTRAL"
# (+5.1 is below the +/-10 stance band and above the <3 tiebreak,
# so the category does not tip it).
GALA_TOKEN = {
    "symbol": "GALA",
    "price": 0.0014,
    "price_change_percent": 5.1,
    "high_24h": 0.001412,
    "low_24h": 0.001332,
    "volume_24h": 600_000,
    "range_position": 0.85,
}
GALA_CLOSES = [
    0.001332, 0.001333, 0.001337, 0.00134, 0.001345, 0.001347,
    0.001351, 0.001351, 0.001355, 0.001357, 0.00136, 0.001365,
    0.001366, 0.001369, 0.001374, 0.001377, 0.001378, 0.001383,
    0.001412, 0.001386, 0.001392, 0.001395, 0.001396, 0.0014,
]
GALA_CATEGORY = "GAINERS"
GALA_VOLUME_7D_AVG = 550_000
GALA_BTC_CHANGE = 0.5
# The code-derived selector returns no long-form justification for
# GALA (anomaly 0.2, range position 0.85 < the 0.90 range-edge bar);
# the fixture pins "anomaly" as its test angle.
GALA_JUSTIFICATION = "anomaly"

# ------------------------------------------------------------------ SSV
# Big gainer, SSV-like: +51.6% on 2.76x average volume, BTC +0.5.
# Steep exponential rise, low $1.53 at the open, peak $2.35 two
# hours before the close, close $2.32.
# Expected stance: derive_stance(+51.6, "GAINERS") == "BULLISH".
SSV_TOKEN = {
    "symbol": "SSV",
    "price": 2.32,
    "price_change_percent": 51.6,
    "high_24h": 2.35,
    "low_24h": 1.53,
    "volume_24h": 5_800_000,
    "range_position": 0.9634,
}
SSV_CLOSES = [
    1.53, 1.5579, 1.5864, 1.6154, 1.6449, 1.6749,
    1.7055, 1.7367, 1.7684, 1.8007, 1.8336, 1.8671,
    1.9012, 1.9359, 1.9712, 2.0073, 2.0439, 2.0812,
    2.1193, 2.158, 2.1974, 2.35, 2.2784, 2.32,
]
SSV_CATEGORY = "GAINERS"
SSV_VOLUME_7D_AVG = 2_100_000
SSV_BTC_CHANGE = 0.5
# Code-derived: "range edge" (range position 0.96 >= 0.90, |chg| >= 5).
SSV_JUSTIFICATION = "range edge"

# ----------------------------------------------------------------- FLAT
# Flat / thin tape: +0.4% on 0.30x average volume, BTC +0.5. The
# closes wobble ~0.6% around $0.0420 with no direction.
# Expected stance: derive_stance(+0.4, "HOT") == "NEUTRAL".
FLAT_TOKEN = {
    "symbol": "FLAT",
    "price": 0.0420,
    "price_change_percent": 0.4,
    "high_24h": 0.04205,
    "low_24h": 0.04178,
    "volume_24h": 45_000,
    "range_position": 0.8148,
}
FLAT_CLOSES = [
    0.04183, 0.04178, 0.04187, 0.04178, 0.04187, 0.04185,
    0.0418, 0.04188, 0.04182, 0.04189, 0.04184, 0.04185,
    0.04191, 0.04198, 0.04187, 0.0419, 0.04197, 0.04203,
    0.04198, 0.04195, 0.04205, 0.04191, 0.04205, 0.042,
]
FLAT_CATEGORY = "HOT"
FLAT_VOLUME_7D_AVG = 150_000
FLAT_BTC_CHANGE = 0.5
# The code-derived selector returns no long-form justification for
# FLAT (nothing anomalous about a flat tape); the fixture pins
# "anomaly" as its test angle — the angle under test is "a flat
# tape is itself the observation".
FLAT_JUSTIFICATION = "anomaly"

# ----------------------------------------------------------------- VOLT
# With catalyst: -12.0% on 2.83x average volume, BTC -1.0. The
# exchange lists perpetual futures at index 12 (12 hours ago,
# price $0.950, 24h volume then $1.8M); the closes drift gently
# before the news and fall hardest in the hours after it.
# Expected stance: derive_stance(-12.0, "LOSERS") == "BEARISH".
VOLT_TOKEN = {
    "symbol": "VOLT",
    "price": 0.85,
    "price_change_percent": -12.0,
    "high_24h": 0.966,
    "low_24h": 0.85,
    "volume_24h": 3_400_000,
    "range_position": 0.0,
    "news_catalyst": "Exchange lists perpetual futures for the token",
    "price_at_news": 0.950,
    "volume_at_news": 1_800_000,
}
VOLT_CLOSES = [
    0.966, 0.9647, 0.9633, 0.962, 0.9607, 0.9593,
    0.958, 0.9567, 0.9553, 0.954, 0.9527, 0.9513,
    0.95, 0.9409, 0.9318, 0.9227, 0.9136, 0.9045,
    0.8955, 0.8864, 0.8773, 0.8682, 0.8591, 0.85,
]
VOLT_CATEGORY = "LOSERS"
VOLT_VOLUME_7D_AVG = 1_200_000
VOLT_BTC_CHANGE = -1.0
# Code-derived: "volume event" (+88.9% volume since the news).
VOLT_JUSTIFICATION = "volume event"


def _snapshot(token, closes, volume_7d_avg, btc_change):
    return CardSnapshot(
        token=dict(token),
        closes=list(closes),
        volume_7d_avg=volume_7d_avg,
        btc_change=btc_change,
    )


def gala_snapshot():
    return _snapshot(GALA_TOKEN, GALA_CLOSES, GALA_VOLUME_7D_AVG,
                     GALA_BTC_CHANGE)


def ssv_snapshot():
    return _snapshot(SSV_TOKEN, SSV_CLOSES, SSV_VOLUME_7D_AVG,
                     SSV_BTC_CHANGE)


def flat_snapshot():
    return _snapshot(FLAT_TOKEN, FLAT_CLOSES, FLAT_VOLUME_7D_AVG,
                     FLAT_BTC_CHANGE)


def volt_snapshot():
    return _snapshot(VOLT_TOKEN, VOLT_CLOSES, VOLT_VOLUME_7D_AVG,
                     VOLT_BTC_CHANGE)


FIXTURES = {
    "GALA": {
        "token": GALA_TOKEN,
        "closes": GALA_CLOSES,
        "category": GALA_CATEGORY,
        "volume_7d_avg": GALA_VOLUME_7D_AVG,
        "btc_change": GALA_BTC_CHANGE,
        "justification": GALA_JUSTIFICATION,
        "expected_stance": "NEUTRAL",
        "snapshot": gala_snapshot,
    },
    "SSV": {
        "token": SSV_TOKEN,
        "closes": SSV_CLOSES,
        "category": SSV_CATEGORY,
        "volume_7d_avg": SSV_VOLUME_7D_AVG,
        "btc_change": SSV_BTC_CHANGE,
        "justification": SSV_JUSTIFICATION,
        "expected_stance": "BULLISH",
        "snapshot": ssv_snapshot,
    },
    "FLAT": {
        "token": FLAT_TOKEN,
        "closes": FLAT_CLOSES,
        "category": FLAT_CATEGORY,
        "volume_7d_avg": FLAT_VOLUME_7D_AVG,
        "btc_change": FLAT_BTC_CHANGE,
        "justification": FLAT_JUSTIFICATION,
        "expected_stance": "NEUTRAL",
        "snapshot": flat_snapshot,
    },
    "VOLT": {
        "token": VOLT_TOKEN,
        "closes": VOLT_CLOSES,
        "category": VOLT_CATEGORY,
        "volume_7d_avg": VOLT_VOLUME_7D_AVG,
        "btc_change": VOLT_BTC_CHANGE,
        "justification": VOLT_JUSTIFICATION,
        "expected_stance": "BEARISH",
        "snapshot": volt_snapshot,
    },
}


def get_fixture(name):
    """The registry entry for a fixture name (case-insensitive)."""
    try:
        return FIXTURES[name.upper()]
    except KeyError:
        raise KeyError(
            f"unknown Chronicles fixture: {name!r} "
            f"(known: {sorted(FIXTURES)})") from None


def fixture_snapshot(name):
    """The CardSnapshot for a fixture name."""
    return get_fixture(name)["snapshot"]()


# ------------------------------------------------------------------- ENA
# Live-article regression fixture (5-part refactor, 2 Dec 2026):
# the first published Chronicles article ($ENA, posted 2 Dec
# 08:33:25 WIB) read like "a repetitive market audit in literary
# costume". Its exact research pack and exact published article
# were RECOVERED (not reconstructed) from Coarena's request
# records — see ~/workspace/ena-refactor/ena_pack.json and
# ena_article_published.json. The copies in tests/fixtures/ are
# verbatim; the pack is the permanent regression fixture for the
# 5-part contract (facts / stance / missing / catalyst / angle
# verbatim — never refresh its market data). The published article
# is the 4-part original: it validates TRUE under the old gates
# and MUST fail the new ones (weighing language + the
# one-disclosure rule).
import json as _json
from pathlib import Path as _Path

_FIXTURE_DIR = _Path(__file__).parent / "fixtures"


def ena_pack():
    """The recovered ENA research pack (verbatim copy)."""
    with open(_FIXTURE_DIR / "ena_pack.json") as f:
        return _json.load(f)


def ena_published_article():
    """The published 4-part ENA article (verbatim copy)."""
    with open(_FIXTURE_DIR / "ena_article_published.json") as f:
        return _json.load(f)


def ena_new_article():
    """The 5-part ENA article regenerated 2 Dec 2026 in the
    refactor re-test (gpt-6-luna, attempt 1, $0.0025) from the
    recovered pack above — the first article the new contract
    produced. Verbatim copy of
    ~/workspace/ena-refactor/ena_article_new.json."""
    with open(_FIXTURE_DIR / "ena_article_new.json") as f:
        return _json.load(f)
