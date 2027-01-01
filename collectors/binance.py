# collectors/binance.py
import threading
import time
import requests
import os
import certifi
from typing import List, Dict, Any
from config import STABLE_BLACKLIST, FIRST_SEEN_FILE
from storage.cache_state import NO_WRITE, read_state, update_state, \
    valid_timestamp
import logging_config

TERMUX_CERT = "/data/data/com.termux/files/usr/etc/tls/cert.pem"

def _ssl_verify():
    if os.path.exists(TERMUX_CERT):
        return TERMUX_CERT
    try:
        return certifi.where()
    except Exception as e:
        # Never fall back to unverified TLS: fail loudly instead of
        # silently sending requests over an untrusted connection.
        raise RuntimeError("No CA bundle available for SSL verification") from e

_VERIFY = _ssl_verify()

logger = logging_config.get_logger("binance")

_first_seen_cache = {}
_FIRST_SEEN_FILE = FIRST_SEEN_FILE


def _sanitise_first_seen(data, now=None):
    """Keep only well-formed entries: dict with a finite, non-future
    first_seen. A foreign/corrupt entry is a miss (dropped), never
    a crash repeated every collector cycle (round 11 A2)."""
    clean = {}
    for key, entry in data.items():
        if not isinstance(key, str) or not isinstance(entry, dict):
            continue
        stamp = valid_timestamp(entry.get("first_seen"), now=now)
        if stamp is None:
            continue
        clean[key] = {
            "symbol": entry.get("symbol") if isinstance(
                entry.get("symbol"), str) else key,
            "first_seen": stamp,
            "full_symbol": entry.get("full_symbol") if isinstance(
                entry.get("full_symbol"), str) else key,
        }
    return clean


def load_first_seen_cache():
    """Load first_seen from disk (sanitised; corrupt reads empty)."""
    global _first_seen_cache
    try:
        _first_seen_cache = read_state(
            _FIRST_SEEN_FILE, _sanitise_first_seen)
    except Exception as e:
        logger.warning(f"first_seen cache unreadable: {e}")
        _first_seen_cache = {}


def save_first_seen_cache():
    """Persist first_seen as a locked read-modify-write merge: keys
    another process wrote (or this process never loaded) survive,
    and per key the earliest first_seen wins. A bare save of the
    in-memory dict used to clobber the disk (round 11 A1)."""
    global _first_seen_cache
    snapshot = _sanitise_first_seen(dict(_first_seen_cache))

    def merge(state):
        for key, entry in snapshot.items():
            current = state.get(key)
            if current is None or \
                    entry["first_seen"] < current["first_seen"]:
                state[key] = entry
        return dict(state)

    try:
        _first_seen_cache = update_state(
            _FIRST_SEEN_FILE, _sanitise_first_seen, merge)
    except Exception as e:
        logger.warning(f"first_seen cache save failed: {e}")


def get_token_age_hours(symbol: str, full_symbol: str) -> float:
    """
    Calculate token age in hours.
    Uses first_seen cache for newly detected tokens.
    """
    global _first_seen_cache
    now = time.time()
    key = full_symbol

    # Fast path: a valid in-memory entry is immutable (first_seen
    # never moves later), so its age needs no disk round-trip.
    entry = _sanitise_first_seen(
        {key: _first_seen_cache.get(key)}, now=now).get(key)
    if entry is not None:
        return max(0.0, (now - entry["first_seen"]) / 3600)

    # Miss (absent or corrupt): locked read-modify-write against
    # fresh disk state, so a key another process just recorded is
    # found instead of overwritten, and distinct keys all survive.
    def resolve(state):
        current = state.get(key)
        if current is not None:
            return (NO_WRITE,
                    max(0.0, (now - current["first_seen"]) / 3600))
        state[key] = {
            "symbol": symbol,
            "first_seen": now,
            "full_symbol": full_symbol,
        }
        return 0.0

    try:
        age = update_state(_FIRST_SEEN_FILE, _sanitise_first_seen,
                           resolve)
    except Exception as e:
        logger.warning(f"first_seen cache update failed: {e}")
        return 0.0
    # Refresh the mirror so later fast paths see merged state.
    load_first_seen_cache()
    return age


def fetch_binance_tickers(retries: int = 3) -> List[Dict[str, Any]]:
    """Fetch 24hr ticker data from Binance with retry and certifi SSL"""
    # Only the ticker endpoint: the old exchangeInfo "fallback"
    # returns a dict, not a ticker list, so iterating it raised on
    # every retry and burned ~30s before returning [] anyway.
    urls = [
        "https://data-api.binance.vision/api/v3/ticker/24hr",
    ]
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json",
        "Accept-Language": "en-US,en;q=0.9",
    }
    
    for url in urls:
        for attempt in range(retries):
            try:
                resp = requests.get(url, timeout=30, headers=headers, verify=_VERIFY)
                resp.raise_for_status()
                data = resp.json()
                
                usdt_tokens = []
                for d in data:
                    symbol = d['symbol']
                    if not symbol.endswith('USDT'):
                        continue
                    base = symbol[:-len('USDT')]  # suffix only, not every 'USDT' inside
                    if base in STABLE_BLACKLIST:
                        continue
                    if base.endswith(('DOWN', 'UP', 'BEAR', 'BULL', 'SHORT', 'LONG')):
                        continue
                    
                    usdt_tokens.append({
                        "symbol": base,
                        "full_symbol": symbol,
                        "price": float(d['lastPrice']),
                        "price_change_percent": float(d['priceChangePercent']),
                        "volume_24h": float(d['quoteVolume']),
                        "high_24h": float(d['highPrice']),
                        "low_24h": float(d['lowPrice']),
                        "trade_count": int(d['count']),
                        "source": "binance",
                        "timestamp": time.time(),
                        "range_position": round(
                            (float(d['lastPrice']) - float(d['lowPrice'])) / 
                            (float(d['highPrice']) - float(d['lowPrice'])), 
                            2
                        ) if (float(d['highPrice']) - float(d['lowPrice'])) > 0 else 0.5,

                    })
                
                usdt_tokens.sort(key=lambda x: x['volume_24h'], reverse=True)
                for i, t in enumerate(usdt_tokens):
                    t['volume_rank'] = i + 1
                
                logger.info(f"Fetched {len(usdt_tokens)} Binance tokens from {url}")
                return usdt_tokens
            
            except requests.exceptions.Timeout:
                logger.warning(f"Timeout on {url} (attempt {attempt+1})")
                time.sleep(5 * (attempt + 1))
            except requests.exceptions.SSLError as e:
                logger.error(f"SSL Error on {url}: {e}")
                # Do NOT retry with verification disabled: an SSL failure
                # means the connection cannot be trusted. Let the retry
                # loop try again with verification still enabled.
                time.sleep(5)
            except Exception as e:
                logger.error(f"Error on {url}: {e}")
                time.sleep(3)
        
        logger.warning(f"All retries failed for {url}, trying next endpoint...")
    
    logger.error("All Binance endpoints failed")
    return []


def attach_btc_change(tokens: List[Dict[str, Any]]):
    """Attach BTCUSDT's 24h change to every token as btc_change_24h.

    BTC is fetched with all tickers, so the collector calls this
    once per batch and the processor can compute BTC-relative
    performance without a second request. Returns the BTC change,
    or None when BTC is absent from the batch (fetch anomaly) —
    tokens then carry None and BTC-relative rules treat the
    context as missing instead of as 0%.
    """
    btc = next((t for t in tokens if t.get("symbol") == "BTC"), None)
    change = None
    if btc is not None:
        try:
            change = float(btc.get("price_change_percent"))
        except (TypeError, ValueError):
            change = None
    for token in tokens:
        token["btc_change_24h"] = change
    return change


def fetch_all_binance(limit: int = None) -> List[Dict[str, Any]]:
    """Main entry point - fetch and add age_hours"""
    tokens = fetch_binance_tickers()
    max_tokens = limit or 200
    
    for token in tokens[:max_tokens]:
        full_symbol = token.get("full_symbol", f"{token['symbol']}USDT")
        token["age_hours"] = get_token_age_hours(token["symbol"], full_symbol)
    
    return tokens[:max_tokens]


_new_listings_cache = {"at": 0.0, "value": set()}
NEW_LISTINGS_TTL_SECONDS = 3600
# On fetch error the stale value is served, but not forever: past
# this age it reads as unknown (empty) instead of a frozen list.
NEW_LISTINGS_STALE_MAX_SECONDS = 4 * NEW_LISTINGS_TTL_SECONDS
_new_listings_lock = threading.Lock()


def fetch_new_listings() -> set:
    """Last-30 USDT symbols from exchangeInfo, cached 1h.

    exchangeInfo is a multi-MB payload; the collector cycle used to
    refetch it every round. An empty result is cached too (the old
    truthiness check refetched every cycle), concurrent callers
    share one fetch instead of stampeding, and on error the stale
    cached value is returned only within a bounded stale window."""
    now = time.time()
    if _new_listings_cache["at"] and \
            now - _new_listings_cache["at"] < NEW_LISTINGS_TTL_SECONDS:
        return set(_new_listings_cache["value"])
    with _new_listings_lock:
        # Re-check inside the lock: another thread may have just
        # refreshed while this one waited.
        now = time.time()
        if _new_listings_cache["at"] and \
                now - _new_listings_cache["at"] < NEW_LISTINGS_TTL_SECONDS:
            return set(_new_listings_cache["value"])
        url = "https://data-api.binance.vision/api/v3/exchangeInfo?permissions=SPOT"
        try:
            resp = requests.get(url, timeout=60, verify=_VERIFY)  # 60s, file besar
            resp.raise_for_status()
            data = resp.json()
            all_usdt = [
                s['symbol'] for s in data['symbols']
                if s['symbol'].endswith('USDT') and s['status'] == 'TRADING'
            ]
            value = set(all_usdt[-30:])
            _new_listings_cache.update(at=now, value=value)
            return set(value)
        except Exception as e:
            logger.error(f"ExchangeInfo error: {e}")
            if _new_listings_cache["at"] and now - \
                    _new_listings_cache["at"] < \
                    NEW_LISTINGS_STALE_MAX_SECONDS:
                return set(_new_listings_cache["value"])
            return set()
