# processors/normalize.py
import time
from typing import Dict, Any

from storage.cache_state import valid_number

# Allowlist preservation (round 11 A4): the old {**raw, ...} spread
# let any injected field (score/verified/catalyst/...) ride into
# the token, unvalidated values (age_hours=None) crashed the
# orchestrator/scorer, the gecko branch dropped canonical fields
# the binance branch kept, and a raw "source" could override the
# explicit source argument. Now both branches emit the same
# canonical schema plus a validated allowlist of collector fields;
# everything else is dropped, and every number is finite and
# range-checked or replaced by its safe default.

# Optional collector fields preserved when valid:
#   name -> (minimum, maximum, allow_none)
_NUMERIC_OPTIONALS = {
    "range_position": (0.0, 1.0, False),
    "btc_change_24h": (None, None, True),
    "price_at_news": (0.0, None, False),
    "volume_at_news": (0.0, None, False),
    "coingecko_market_cap": (0.0, None, True),
    "coingecko_price_change": (None, None, True),
    "coingecko_volume": (0.0, None, True),
    "volume_ratio": (0.0, None, False),
    "volume_ratio_7d": (0.0, None, False),
    "range_width_pct": (0.0, None, False),
}
_ENRICHED_BY = ("coingecko", "coinmarketcap")


def _num(raw, key, default, minimum=None, maximum=None):
    value = valid_number(raw.get(key), minimum=minimum,
                         maximum=maximum)
    return default if value is None else value


def _optionals(raw):
    out = {}
    for key, (minimum, maximum, allow_none) in \
            _NUMERIC_OPTIONALS.items():
        if key not in raw:
            continue
        if raw[key] is None and allow_none:
            out[key] = None
            continue
        value = valid_number(raw[key], minimum=minimum,
                             maximum=maximum)
        if value is not None:
            out[key] = value
    # News catalyst attached by the RSS assigner (orchestrator):
    # a bounded string, never an arbitrary injected structure.
    catalyst = raw.get("news_catalyst")
    if isinstance(catalyst, str) and catalyst.strip():
        out["news_catalyst"] = catalyst[:2000]
    keys = raw.get("news_article_keys")
    if isinstance(keys, list):
        clean = []
        for stub in keys[:4]:
            if not isinstance(stub, dict):
                continue
            clean.append({
                field: stub[field][:2000]
                for field in ("link", "title", "source")
                if isinstance(stub.get(field), str)
            })
        if clean:
            out["news_article_keys"] = clean
    if raw.get("enriched_by") in _ENRICHED_BY:
        out["enriched_by"] = raw["enriched_by"]
    return out


def normalize_token(raw: Dict[str, Any], source: str = None) -> Dict[str, Any]:
    """Normalize token data from any source into unified schema.

    The explicit `source` argument wins over any raw field; the
    raw source is only a fallback when no argument is given."""
    if not isinstance(raw, dict):
        raw = {}
    effective = source if isinstance(source, str) and source \
        else raw.get("source")
    if effective not in ("binance", "gecko"):
        effective = effective if isinstance(effective, str) \
            and effective else "unknown"

    symbol = raw.get("symbol")
    symbol = symbol if isinstance(symbol, str) and symbol else "?"
    full_symbol = raw.get("full_symbol")
    if not isinstance(full_symbol, str) or not full_symbol:
        full_symbol = f"{symbol}USDT" if effective == "binance" \
            else symbol

    if effective == "gecko":
        # GeckoTerminal-shaped raw: percentChange1h/volume24h/
        # marketCap/count1h, with canonical names as fallback so
        # an already-canonical token survives this branch too.
        price = _num(raw, "price", 0.0, minimum=0.0)
        change = valid_number(raw.get("percentChange1h"))
        if change is None:
            change = _num(raw, "price_change_percent", 0.0)
        volume = valid_number(raw.get("volume24h"), minimum=0.0)
        if volume is None:
            volume = _num(raw, "volume_24h", 0.0, minimum=0.0)
        mcap = valid_number(raw.get("marketCap"), minimum=0.0)
        if mcap is None:
            mcap = _num(raw, "market_cap", 0.0, minimum=0.0)
        trades = valid_number(raw.get("count1h"), minimum=0.0)
        if trades is None:
            trades = _num(raw, "trade_count", 0, minimum=0.0)
        liquidity = _num(raw, "liquidity", volume, minimum=0.0)
    else:
        price = _num(raw, "price", 0.0, minimum=0.0)
        change = _num(raw, "price_change_percent", 0.0)
        volume = _num(raw, "volume_24h", 0.0, minimum=0.0)
        mcap = _num(raw, "market_cap", 0.0, minimum=0.0)
        trades = _num(raw, "trade_count", 0, minimum=0.0)
        liquidity = _num(raw, "liquidity", volume, minimum=0.0)

    token = {
        "symbol": symbol,
        "full_symbol": full_symbol,
        "price": price,
        "price_change_percent": change,
        "volume_24h": volume,
        "high_24h": _num(raw, "high_24h", 0.0, minimum=0.0),
        "low_24h": _num(raw, "low_24h", 0.0, minimum=0.0),
        "trade_count": int(trades),
        "volume_rank": int(_num(raw, "volume_rank", 999,
                                minimum=1.0)),
        "source": effective,
        # Default old; None/garbage/negative/future-proof: age is
        # always a finite number >= 0 downstream.
        "age_hours": _num(raw, "age_hours", 100.0, minimum=0.0),
        "liquidity": liquidity,
        "market_cap": mcap,
        "timestamp": _num(raw, "timestamp", time.time(),
                          minimum=0.0) or time.time(),
    }
    token.update(_optionals(raw))
    return token


def get_data_summary(token: Dict[str, Any]) -> str:
    """Generate short data string for LLM prompt"""
    sym = token["symbol"]
    price = valid_number(token.get("price"), minimum=0.0) or 0
    vol = (valid_number(token.get("volume_24h"), minimum=0.0)
           or 0) / 1_000_000  # to millions
    chg = valid_number(token.get("price_change_percent")) or 0

    vol_rank = token.get("volume_rank", "?")
    mcap = valid_number(token.get("market_cap"), minimum=0.0) or 0

    parts = [f"${sym} {chg:+.1f}%"]

    if price:
        if price < 0.001:
            parts.append(f"${price:.7f}")
        elif price < 1:
            parts.append(f"${price:.4f}")
        else:
            parts.append(f"${price:.2f}")

    if vol > 0:
        parts.append(f"${vol:.1f}M vol")

    if vol_rank and vol_rank != "?":
        parts.append(f"rank #{vol_rank}")

    if mcap and mcap > 0:
        parts.append(f"mcap ${mcap/1000:.0f}k")

    return " ".join(parts)
