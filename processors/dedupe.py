# processors/dedupe.py
import time
import os
import logging
import hashlib
import re
import threading
import unicodedata
from typing import Dict, List, Tuple
from config import (
    DEDUP_FILE,
    DAILY_POST_TARGET,
    MARKET_CAP_TIERS,
    TOKEN_COOLDOWN_OVERRIDES,
)
from storage.cache_state import NO_WRITE, read_state, update_state, \
    valid_number, valid_timestamp

log = logging.getLogger(__name__)


def get_cooldown_seconds(symbol: str, market_cap: float = 0) -> int:
    """Get cooldown based on market cap and symbol overrides"""
    symbol_upper = symbol.upper()

    # Check specific token override
    if symbol_upper in TOKEN_COOLDOWN_OVERRIDES:
        return TOKEN_COOLDOWN_OVERRIDES[symbol_upper]

    # Check market cap tiers
    cap = valid_number(market_cap, minimum=0.0) or 0.0
    for tier_cap, cooldown in MARKET_CAP_TIERS:
        if cap >= tier_cap:
            return cooldown

    return 24 * 3600  # default 24 jam


# Hook similarity: normalised equivalence class (round 11 A3). The
# old exact md5(lower()) let whitespace/unicode/punctuation variants
# of the same hook evade, re-recording never refreshed expiry, and
# the truncated hook stored by mark_posted was never recognised
# again. Normalisation folds unicode (NFKD + combining-mark strip,
# so full-width/accented forms match), casefolds, drops zero-width
# characters, and collapses every punctuation/whitespace run to a
# single space before hashing.
_ZERO_WIDTH = dict.fromkeys(
    map(ord, "\u200b\u200c\u200d\ufeff"), None)


def _normalise_hook(hook: str) -> str:
    text = unicodedata.normalize("NFKD", hook.translate(_ZERO_WIDTH))
    text = "".join(ch for ch in text
                   if not unicodedata.combining(ch))
    text = text.casefold()
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def _hook_hashes(hook: str) -> List[str]:
    """Hashes for the full hook and its stored truncated form
    (mark_posted persists hook[:100]); either form must recognise
    the other."""
    hashes = []
    for form in (hook, hook[:100]):
        normalised = _normalise_hook(form)
        if not normalised:
            continue
        digest = hashlib.md5(normalised.encode()).hexdigest()[:16]
        if digest not in hashes:
            hashes.append(digest)
    return hashes


# Simple hook similarity cache
_recent_hooks: List[Tuple[str, float]] = []
_hooks_lock = threading.Lock()
_HOOK_TTL_SECONDS = 6 * 3600


def _prune_hooks(now):
    global _recent_hooks
    _recent_hooks = [(h, ts) for h, ts in _recent_hooks
                     if now - ts < _HOOK_TTL_SECONDS]


def is_similar_hook(hook: str) -> bool:
    """Check if similar hook was used recently (last 6 hours)"""
    if not hook or not isinstance(hook, str):
        return False
    hashes = _hook_hashes(hook)
    if not hashes:
        return False
    now = time.time()
    with _hooks_lock:
        _prune_hooks(now)
        # Check only: recording here burned the hook even when the
        # candidate later abstained/failed and never posted. Hooks
        # are recorded in mark_posted (the commitment point).
        return any(h in hashes for h, ts in _recent_hooks)


def record_hook(hook: str, when=None):
    """Record a hook as used. Called only when a post commits.
    Re-recording refreshes the expiry instead of keeping the
    first-seen stamp (round 11 A3)."""
    if not hook or not isinstance(hook, str):
        return
    hashes = _hook_hashes(hook)
    if not hashes:
        return
    now = time.time() if when is None else when
    with _hooks_lock:
        _prune_hooks(now)
        kept = [(h, ts) for h, ts in _recent_hooks if h not in hashes]
        kept.extend((h, now) for h in hashes)
        globals()["_recent_hooks"] = kept


def _sanitise_state(data, now=None):
    """Well-formed dedupe state or empty pieces: posted entries are
    dicts with a finite non-future timestamp, string hook, finite
    market_cap; last_post_time values are valid timestamps. A
    foreign/corrupt entry is dropped, never a crash in
    mark_posted/is_duplicate (round 11 A2 class + LOW). Accepts the
    old flat format (posted dict at top level) for migration."""
    if isinstance(data.get("posted"), dict) or \
            isinstance(data.get("last_post_time"), dict):
        raw_posted = data.get("posted") or {}
        raw_last = data.get("last_post_time") or {}
    else:
        raw_posted, raw_last = data, {}
    posted = {}
    if isinstance(raw_posted, dict):
        for key, entry in raw_posted.items():
            if not isinstance(key, str) or not isinstance(entry, dict):
                continue
            stamp = valid_timestamp(entry.get("timestamp"), now=now)
            if stamp is None:
                continue
            posted[key] = {
                "symbol": entry.get("symbol") if isinstance(
                    entry.get("symbol"), str) else key.split("|")[0],
                "category": entry.get("category") if isinstance(
                    entry.get("category"), str)
                else (key.split("|", 1)[1] if "|" in key else ""),
                "hook": entry.get("hook") if isinstance(
                    entry.get("hook"), str) else "",
                "market_cap": valid_number(
                    entry.get("market_cap"), minimum=0.0) or 0,
                "timestamp": stamp,
            }
    last_post_time = {}
    if isinstance(raw_last, dict):
        for key, value in raw_last.items():
            stamp = valid_timestamp(value, now=now)
            if isinstance(key, str) and stamp is not None:
                last_post_time[key] = stamp
    return {"posted": posted, "last_post_time": last_post_time}


class TokenMemory:
    def __init__(self):
        self.posted: Dict[str, Dict] = {}           # key: symbol|category
        self.last_post_time: Dict[str, float] = {}  # key: symbol uppercase
        self.storage_file = DEDUP_FILE
        self._load()

    def _make_key(self, symbol: str, category: str) -> str:
        return f"{symbol.upper()}|{category}"

    def _refresh(self):
        """Reload sanitised state from disk (another process may
        have marked posts since this instance loaded)."""
        try:
            state = read_state(self.storage_file, _sanitise_state)
        except Exception as e:
            log.warning(f"dedup state read failed: {e}")
            return
        self.posted = state["posted"]
        self.last_post_time = state["last_post_time"]

    def is_duplicate(self, symbol: str, category: str, market_cap: float = 0, hook: str = "") -> bool:
        self._refresh()
        symbol_upper = symbol.upper()
        now = time.time()
        cooldown = get_cooldown_seconds(symbol, market_cap)

        # 1. Hard cooldown (symbol-based)
        last_time = self.last_post_time.get(symbol_upper, 0)
        if now - last_time < cooldown:
            log.debug(f"Cooldown: {symbol} ({cooldown//3600}h)")
            return True

        # 2. Category-specific check (TTL 24 jam per kategori)
        key = self._make_key(symbol, category)
        entry = self.posted.get(key)
        if entry is not None:
            age = (now - entry["timestamp"]) / 3600
            if age < 24:  # 24 jam TTL per kategori
                log.debug(f"Category duplicate: {symbol} in {category}")
                return True

        # 3. Semantic similarity (hook-based)
        if hook and is_similar_hook(hook):
            log.debug(f"Similar hook detected: {hook[:50]}...")
            return True

        return False

    def mark_posted(self, symbol: str, category: str, hook: str = "", market_cap: float = 0):
        now = time.time()
        symbol_upper = symbol.upper()
        key = self._make_key(symbol, category)
        cap = valid_number(market_cap, minimum=0.0) or 0

        def apply(state):
            # Locked read-modify-write on fresh disk state: marks
            # from other processes (distinct keys) survive, and a
            # publish-time mark_posted(sym, cat) with defaults must
            # not overwrite the hook/market_cap recorded at
            # schedule time.
            state["last_post_time"][symbol_upper] = now
            existing = state["posted"].get(key, {})
            state["posted"][key] = {
                "symbol": symbol,
                "category": category,
                "hook": hook[:100] if hook
                else existing.get("hook", ""),
                "market_cap": cap or existing.get("market_cap", 0),
                "timestamp": now
            }
            return state

        try:
            state = update_state(self.storage_file, _sanitise_state,
                                 apply)
            self.posted = state["posted"]
            self.last_post_time = state["last_post_time"]
        except Exception as e:
            log.error(f"Failed to save dedup cache: {e}")
            # Keep the in-memory view consistent with the mark even
            # if persistence failed; the next mark retries the save.
            self.last_post_time[symbol_upper] = now
            existing = self.posted.get(key, {})
            if not isinstance(existing, dict):
                existing = {}
            self.posted[key] = {
                "symbol": symbol,
                "category": category,
                "hook": hook[:100] if hook
                else existing.get("hook", ""),
                "market_cap": cap or existing.get("market_cap", 0),
                "timestamp": now
            }
        if hook:
            record_hook(hook)

    def should_post_today(self) -> bool:
        """Check if we've reached daily target (soft limit)"""
        self._refresh()
        now = time.time()
        today_posts = sum(1 for v in self.posted.values()
                         if now - v.get("timestamp", 0) < 24 * 3600)
        return today_posts < DAILY_POST_TARGET

    def clear_old(self):
        now = time.time()
        cutoff_24h = now - (24 * 3600)
        cutoff_7d = now - (7 * 24 * 3600)

        def clean(state):
            posted = {k: v for k, v in state["posted"].items()
                      if v["timestamp"] >= cutoff_24h}
            last = {t: ts for t, ts in
                    state["last_post_time"].items() if ts >= cutoff_7d}
            removed = (len(state["posted"]) - len(posted),
                       len(state["last_post_time"]) - len(last))
            if not any(removed):
                return (NO_WRITE, (state, removed))
            state["posted"], state["last_post_time"] = posted, last
            return (state, removed)

        try:
            state, (n_posted, n_tokens) = update_state(
                self.storage_file, _sanitise_state, clean)
        except Exception as e:
            log.error(f"dedup clear_old failed: {e}")
            return
        self.posted = state["posted"]
        self.last_post_time = state["last_post_time"]
        if n_posted or n_tokens:
            log.debug(f"Cleaned: {n_posted} entries, {n_tokens} tokens")

    def _load(self):
        if not os.path.exists(self.storage_file):
            self.posted = {}
            self.last_post_time = {}
            return
        self._refresh()
        # Rehydrate recent hooks from persisted (truncated) hook
        # text so similarity survives a restart within the 6h
        # window; the stored form hashes to the same class.
        now = time.time()
        for entry in self.posted.values():
            hook = entry.get("hook", "")
            stamp = entry.get("timestamp", 0)
            if hook and now - stamp < _HOOK_TTL_SECONDS:
                record_hook(hook, when=stamp)

    def _save(self):
        """Persist the in-memory view as a merge (never clobbers
        keys another process wrote after this instance loaded)."""
        snapshot = _sanitise_state({
            "posted": dict(self.posted),
            "last_post_time": dict(self.last_post_time),
        })

        def merge(state):
            for key, entry in snapshot["posted"].items():
                current = state["posted"].get(key)
                if current is None or entry["timestamp"] >= \
                        current["timestamp"]:
                    state["posted"][key] = entry
            for key, stamp in snapshot["last_post_time"].items():
                if stamp >= state["last_post_time"].get(key, 0):
                    state["last_post_time"][key] = stamp
            return state

        try:
            state = update_state(self.storage_file, _sanitise_state,
                                 merge)
            self.posted = state["posted"]
            self.last_post_time = state["last_post_time"]
        except Exception as e:
            log.error(f"Failed to save dedup cache: {e}")


_memory = None
_lock = None


def _get_lock():
    global _lock
    if _lock is None:
        _lock = threading.Lock()
    return _lock


def get_memory():
    global _memory
    if _memory is None:
        with _get_lock():
            if _memory is None:
                _memory = TokenMemory()
    return _memory


def is_duplicate(symbol: str, category: str, market_cap: float = 0, hook: str = "") -> bool:
    return get_memory().is_duplicate(symbol, category, market_cap, hook)


def mark_posted(symbol: str, category: str, hook: str = "", market_cap: float = 0):
    get_memory().mark_posted(symbol, category, hook, market_cap)


def clear_old_entries():
    get_memory().clear_old()


def should_post_today() -> bool:
    return get_memory().should_post_today()


def get_stats() -> dict:
    mem = get_memory()
    mem._refresh()
    return {
        "posted_entries": len(mem.posted),
        "cooldown_entries": len(mem.last_post_time),
        "daily_target": DAILY_POST_TARGET,
        "today_posts": sum(1 for v in mem.posted.values()
                          if time.time() - v.get("timestamp", 0) < 24 * 3600)
    }
