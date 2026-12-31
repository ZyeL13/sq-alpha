# collectors/binance.py
import time
import requests
import os
import certifi
from typing import List, Dict, Any
from config import STABLE_BLACKLIST, FIRST_SEEN_FILE
from storage.atomic_json import atomic_write_json, load_json_strict
from storage.state_lock import state_lock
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


def load_first_seen_cache():
    """Load first seen cache from disk (strict parse; corrupt or
    missing reads as empty, ages then restart from first sight)."""
    global _first_seen_cache
    try:
        with state_lock(_FIRST_SEEN_FILE):
            data = load_json_strict(_FIRST_SEEN_FILE)
        _first_seen_cache = data if isinstance(data, dict) else {}
    except FileNotFoundError:
        _first_seen_cache = {}
    except Exception as e:
        logger.warning(f"first_seen cache unreadable: {e}")
        _first_seen_cache = {}


def save_first_seen_cache():
    """Persist first_seen atomically under the shared state lock:
    a crash mid-write used to tear the file and reset every age."""
    try:
        with state_lock(_FIRST_SEEN_FILE):
            atomic_write_json(_FIRST_SEEN_FILE, _first_seen_cache)
    except Exception as e:
        logger.warning(f"first_seen cache save failed: {e}")


def get_token_age_hours(symbol: str, full_symbol: str) -> float:
    """
    Calculate token age in hours.
    Uses first_seen cache for newly detected tokens.
    """
    global _first_seen_cache
    
    if not _first_seen_cache:
        load_first_seen_cache()
    
    now = time.time()
    key = full_symbol
    
    if key not in _first_seen_cache:
        _first_seen_cache[key] = {
            "symbol": symbol,
            "first_seen": now,
            "full_symbol": full_symbol
        }
        save_first_seen_cache()
        return 0
    
    first_seen = _first_seen_cache[key].get("first_seen", now)
    age_seconds = now - first_seen
    age_hours = age_seconds / 3600
    
    return age_hours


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


def fetch_new_listings() -> set:
    """Last-30 USDT symbols from exchangeInfo, cached 1h.

    exchangeInfo is a multi-MB payload; the collector cycle used to
    refetch it every round. On error the stale cached value is
    returned instead of an empty set."""
    now = time.time()
    if _new_listings_cache["value"] and \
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
        return set(_new_listings_cache["value"])
