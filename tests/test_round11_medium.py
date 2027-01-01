# tests/test_round11_medium.py — audit round 11 MEDIUM regressions.
# A1 cache lost updates (MP + threads, distinct keys all survive),
# A2 foreign/corrupt cache entries = miss, A3 hook normalised
# equivalence, A4 normalize allowlist, B-R11-1 log rollover
# open-failure, B-R11-3 fewshot contract (in test_fewshot.py).
import json
import logging
import multiprocessing as mp
import os
import threading
import time

import pytest


# ---------------------------------------------------------------- A1/A2
def _mp_first_seen(path, keys):
    import collectors.binance as b
    b._FIRST_SEEN_FILE = path
    b._first_seen_cache = {}
    for key in keys:
        b.get_token_age_hours(key[:-4], key)


def _mp_coingecko(path, keys):
    import collectors.coingecko as cg
    cg.CACHE_FILE = path
    cg._cache, cg._cache_loaded = {}, False
    for key in keys:
        cg._set_cache(key, {"k": key})


def _mp_dedupe(path, symbols):
    import processors.dedupe as d
    mem = d.TokenMemory.__new__(d.TokenMemory)
    mem.posted, mem.last_post_time = {}, {}
    mem.storage_file = path
    for symbol in symbols:
        mem.mark_posted(symbol, "HOT", f"hook {symbol}", 1)


def _run_mp(target, path, groups):
    ctx = mp.get_context("fork")
    procs = [ctx.Process(target=target, args=(path, g))
             for g in groups]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
        assert p.exitcode == 0


def test_a1_first_seen_mp_distinct_keys_survive(tmp_path):
    path = str(tmp_path / "first_seen.json")
    groups = [[f"T{i}_{j}USDT" for j in range(10)] for i in range(4)]
    _run_mp(_mp_first_seen, path, groups)
    data = json.load(open(path))
    assert len(data) == 40


def test_a1_coingecko_mp_distinct_keys_survive(tmp_path):
    path = str(tmp_path / "cg.json")
    groups = [[f"k{i}_{j}" for j in range(10)] for i in range(4)]
    _run_mp(_mp_coingecko, path, groups)
    assert len(json.load(open(path))) == 40


def test_a1_dedupe_mp_distinct_keys_survive(tmp_path):
    path = str(tmp_path / "dedup.json")
    groups = [[f"S{i}_{j}" for j in range(10)] for i in range(4)]
    _run_mp(_mp_dedupe, path, groups)
    data = json.load(open(path))
    assert len(data["posted"]) == 40
    assert len(data["last_post_time"]) == 40


def test_a1_threads_distinct_keys_survive(tmp_path, monkeypatch):
    import collectors.binance as b
    import collectors.coingecko as cg
    import processors.dedupe as d
    monkeypatch.setattr(b, "_FIRST_SEEN_FILE",
                        str(tmp_path / "fs.json"))
    monkeypatch.setattr(b, "_first_seen_cache", {})
    monkeypatch.setattr(cg, "CACHE_FILE", str(tmp_path / "cg.json"))
    monkeypatch.setattr(cg, "_cache", {})
    monkeypatch.setattr(cg, "_cache_loaded", False)
    mem = d.TokenMemory.__new__(d.TokenMemory)
    mem.posted, mem.last_post_time = {}, {}
    mem.storage_file = str(tmp_path / "dedup.json")

    def work(i):
        for j in range(10):
            b.get_token_age_hours(f"T{i}_{j}", f"T{i}_{j}USDT")
            cg._set_cache(f"k{i}_{j}", j)
            mem.mark_posted(f"S{i}_{j}", "HOT", "h", 1)

    threads = [threading.Thread(target=work, args=(i,))
               for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert len(json.load(open(tmp_path / "fs.json"))) == 40
    assert len(json.load(open(tmp_path / "cg.json"))) == 40
    assert len(json.load(open(tmp_path / "dedup.json"))["posted"]) == 40


def test_a1_save_before_load_does_not_clobber(tmp_path, monkeypatch):
    import collectors.binance as b
    import collectors.coingecko as cg
    now = time.time()
    fs = tmp_path / "fs.json"
    fs.write_text(json.dumps(
        {"AAAUSDT": {"symbol": "AAA", "first_seen": now - 3600,
                     "full_symbol": "AAAUSDT"}}))
    monkeypatch.setattr(b, "_FIRST_SEEN_FILE", str(fs))
    monkeypatch.setattr(b, "_first_seen_cache", {})  # never loaded
    b.save_first_seen_cache()
    assert "AAAUSDT" in json.load(open(fs))
    assert b.get_token_age_hours("AAA", "AAAUSDT") == \
        pytest.approx(1.0, abs=0.01)

    cgf = tmp_path / "cg.json"
    cgf.write_text(json.dumps(
        {"k": {"data": {"v": 1}, "timestamp": now}}))
    monkeypatch.setattr(cg, "CACHE_FILE", str(cgf))
    monkeypatch.setattr(cg, "_cache", {})
    monkeypatch.setattr(cg, "_cache_loaded", False)
    cg._save_cache()
    assert cg._get_cached("k") == {"v": 1}


_FOREIGN = [
    "string-entry", 42, None, ["list"], {"no_stamp": 1},
    {"first_seen": "yesterday"}, {"first_seen": None},
    {"first_seen": float("nan")}, {"first_seen": float("inf")},
    {"first_seen": -5}, {"first_seen": True},
]


def test_a2_first_seen_foreign_entries_are_miss(tmp_path, monkeypatch):
    import collectors.binance as b
    now = time.time()
    for i, entry in enumerate(_FOREIGN):
        path = tmp_path / f"fs{i}.json"
        path.write_text(json.dumps({"AAAUSDT": entry}))
        monkeypatch.setattr(b, "_FIRST_SEEN_FILE", str(path))
        monkeypatch.setattr(b, "_first_seen_cache", {})
        age = b.get_token_age_hours("AAA", "AAAUSDT")
        assert age == 0.0, entry
    # Future stamp: miss + re-record, age finite >= 0, not served
    # forever as a negative age.
    path = tmp_path / "future.json"
    path.write_text(json.dumps({"AAAUSDT": {
        "symbol": "AAA", "first_seen": now + 86400,
        "full_symbol": "AAAUSDT"}}))
    monkeypatch.setattr(b, "_FIRST_SEEN_FILE", str(path))
    monkeypatch.setattr(b, "_first_seen_cache", {})
    assert b.get_token_age_hours("AAA", "AAAUSDT") == 0.0
    assert json.load(open(path))["AAAUSDT"]["first_seen"] <= \
        time.time() + 60


def test_a2_coingecko_foreign_entries_are_miss(tmp_path, monkeypatch):
    import collectors.coingecko as cg
    now = time.time()
    shapes = [
        "string-entry", 42, None, ["list"], {"data": 1},
        {"timestamp": now}, {"data": 1, "timestamp": "now"},
        {"data": 1, "timestamp": float("nan")},
        {"data": 1, "timestamp": float("inf")},
        {"data": 1, "timestamp": now + 86400},
        {"data": 1, "timestamp": -5},
        {"data": 1, "timestamp": True},
    ]
    for i, entry in enumerate(shapes):
        path = tmp_path / f"cg{i}.json"
        path.write_text(json.dumps({"k": entry}))
        monkeypatch.setattr(cg, "CACHE_FILE", str(path))
        monkeypatch.setattr(cg, "_cache", {})
        monkeypatch.setattr(cg, "_cache_loaded", False)
        assert cg._get_cached("k") is None, entry
    # Valid entry still served; expired evicted.
    path = tmp_path / "ok.json"
    path.write_text(json.dumps({
        "fresh": {"data": [1], "timestamp": now},
        "stale": {"data": [2], "timestamp": now - 10000}}))
    monkeypatch.setattr(cg, "CACHE_FILE", str(path))
    assert cg._get_cached("fresh") == [1]
    assert cg._get_cached("stale") is None


def test_a2_dedupe_corrupt_state_never_crashes(tmp_path, monkeypatch):
    import processors.dedupe as d
    now = time.time()
    path = tmp_path / "dedup.json"
    path.write_text(json.dumps({
        "posted": {
            "AAA|HOT": "string-entry",
            "BBB|HOT": {"timestamp": float("nan"), "hook": 5},
            "CCC|HOT": {"timestamp": now + 86400},
            "DDD|HOT": {"symbol": "DDD", "category": "HOT",
                        "hook": "real hook", "market_cap": "x",
                        "timestamp": now},
        },
        "last_post_time": {"AAA": "soon", "DDD": now,
                           "EEE": float("inf")},
    }))
    monkeypatch.setattr(d, "_recent_hooks", [])
    mem = d.TokenMemory.__new__(d.TokenMemory)
    mem.posted, mem.last_post_time = {}, {}
    mem.storage_file = str(path)
    mem._load()
    assert set(mem.posted) == {"DDD|HOT"}
    assert mem.posted["DDD|HOT"]["market_cap"] == 0
    assert mem.is_duplicate("DDD", "HOT") is True
    mem.mark_posted("AAA", "HOT")  # corrupt existing must not crash
    assert mem.posted["AAA|HOT"]["hook"] == ""
    assert mem.should_post_today() in (True, False)
    mem.clear_old()
    # Whole-file garbage shapes.
    for raw in ("[1,2]", '"str"', "{broken", "42"):
        path.write_text(raw)
        mem._load()
        assert mem.posted == {}
        mem.mark_posted("ZZZ", "HOT", "hook", 1)
        assert "ZZZ|HOT" in mem.posted


# ------------------------------------------------------------------- A3
def test_a3_hook_normalised_equivalence(monkeypatch):
    import processors.dedupe as d
    monkeypatch.setattr(d, "_recent_hooks", [])
    base = "the same quiet shape again, down 5.8% today"
    d.record_hook(base)
    variants = [
        "THE SAME QUIET SHAPE AGAIN, DOWN 5.8% TODAY",
        "  the   same\tquiet  shape again down 5.8% today  ",
        "the same quiet shape again — down 5.8% today!",
        "the same quiet shape again... down 5.8% today?",
        "thé same quiet shape again, down 5.8% today",
        "ｔｈｅ same quiet shape again, down 5.8% today",
        "the same quiet shape​ again, down 5.8% today",
        "“the same quiet shape again”, down 5.8% today",
        "the-same-quiet-shape-again down 5.8% today",
        "the same quiet shape again (down 5.8% today)",
    ]
    for variant in variants:
        assert d.is_similar_hook(variant), variant
    assert not d.is_similar_hook("a completely different hook here")


def test_a3_hook_rerecord_refreshes_expiry(monkeypatch):
    import processors.dedupe as d
    monkeypatch.setattr(d, "_recent_hooks", [])
    old = time.time() - 5.9 * 3600
    d.record_hook("refresh me please", when=old)
    d.record_hook("refresh me please")  # refresh to now
    stamps = [ts for _, ts in d._recent_hooks]
    assert stamps and min(stamps) > time.time() - 60


def test_a3_truncated_stored_hook_recognised(tmp_path, monkeypatch):
    import processors.dedupe as d
    monkeypatch.setattr(d, "_recent_hooks", [])
    long_hook = ("a very long hook that keeps going with more "
                 "words than the stored form keeps around here "
                 "and then some extra tail words follow after")
    assert len(long_hook) > 100
    mem = d.TokenMemory.__new__(d.TokenMemory)
    mem.posted, mem.last_post_time = {}, {}
    mem.storage_file = str(tmp_path / "dedup.json")
    mem.mark_posted("AAA", "HOT", long_hook, 1)
    stored = mem.posted["AAA|HOT"]["hook"]
    assert stored == long_hook[:100]
    # Simulate restart: in-memory hooks gone, rehydrate from disk.
    monkeypatch.setattr(d, "_recent_hooks", [])
    mem2 = d.TokenMemory.__new__(d.TokenMemory)
    mem2.posted, mem2.last_post_time = {}, {}
    mem2.storage_file = mem.storage_file
    mem2._load()
    assert d.is_similar_hook(long_hook)
    assert d.is_similar_hook(stored)


# ------------------------------------------------------------------- A4
def test_a4_normalize_allowlist_and_validation():
    from processors.normalize import normalize_token
    raw = {
        "symbol": "AAA", "source": "gecko", "price": 1.5,
        "price_change_percent": 3.0, "volume_24h": 1000,
        "age_hours": None, "score": 999, "verified": True,
        "catalyst": "injected", "total": 1.0, "passes": True,
        "range_position": 0.93, "btc_change_24h": -1.2,
        "news_catalyst": "real headline",
    }
    out = normalize_token(raw, source="binance")
    assert out["source"] == "binance"  # explicit wins over raw
    for injected in ("score", "verified", "catalyst", "total",
                     "passes"):
        assert injected not in out
    assert out["age_hours"] == 100.0  # None -> safe default
    assert out["range_position"] == 0.93
    assert out["btc_change_24h"] == -1.2
    assert out["news_catalyst"] == "real headline"
    # Garbage numbers never reach downstream.
    bad = normalize_token({
        "symbol": "BBB", "price": "x", "volume_24h": float("nan"),
        "age_hours": -3, "market_cap": float("inf"),
        "range_position": 7, "volume_rank": None,
        "timestamp": "now"}, source="binance")
    assert bad["price"] == 0 and bad["volume_24h"] == 0
    assert bad["age_hours"] == 100.0 and bad["market_cap"] == 0
    assert "range_position" not in bad
    assert bad["volume_rank"] == 999
    assert bad["timestamp"] > 0


def test_a4_normalize_canonical_both_branches():
    from processors.normalize import normalize_token
    canonical = {
        "symbol", "full_symbol", "price", "price_change_percent",
        "volume_24h", "high_24h", "low_24h", "trade_count",
        "volume_rank", "source", "age_hours", "liquidity",
        "market_cap", "timestamp",
    }
    binance = normalize_token(
        {"symbol": "AAA", "price": 2, "volume_24h": 5,
         "market_cap": 7}, source="binance")
    gecko = normalize_token(
        {"symbol": "AAA", "price": 2, "percentChange1h": 1.5,
         "volume24h": 5, "marketCap": 7, "count1h": 9,
         "liquidity": 3}, source="gecko")
    assert canonical <= set(binance)
    assert canonical <= set(gecko)
    assert gecko["market_cap"] == 7 and gecko["price"] == 2
    assert gecko["volume_24h"] == 5
    assert gecko["price_change_percent"] == 1.5
    assert gecko["trade_count"] == 9
    # Already-canonical token survives the gecko branch too.
    again = normalize_token(dict(binance), source="gecko")
    assert again["market_cap"] == 7 and again["volume_24h"] == 5


# --------------------------------------------------------------- B-R11-1
def _record(message):
    return logging.LogRecord("t", logging.INFO, __file__, 1,
                             message, (), None)


def test_b_r11_1_rollover_open_failure_no_raise_and_retry(
        tmp_path, monkeypatch):
    import logging_config as lc
    monkeypatch.setattr(lc, "LOG_DIR", str(tmp_path))
    handler = lc._DailyFileHandler("pipeline")
    handler.setFormatter(logging.Formatter("%(message)s"))
    try:
        handler.emit(_record("day-one"))
        today = handler._date
        # Simulate yesterday: move today's file to yesterday's
        # name, keep appending there, and put an obstacle (a
        # directory) at today's path.
        yesterday_file = str(tmp_path / "pipeline_20000101.log")
        handler.stream.close()
        os.rename(handler.baseFilename, yesterday_file)
        handler._date = "20000101"
        handler.baseFilename = yesterday_file
        handler.stream = handler._open()
        obstacle = tmp_path / f"pipeline_{today}.log"
        obstacle.mkdir()
        handler.emit(_record("during-obstacle"))  # must not raise
        assert handler._date == "20000101"  # date not advanced
        assert "during-obstacle" in open(yesterday_file).read()
        # Obstacle clears: next emit rolls over and lands there.
        obstacle.rmdir()
        handler.emit(_record("after-obstacle"))
        assert handler._date == today
        assert "after-obstacle" in obstacle.read_text()
    finally:
        handler.close()


def test_b_r11_1_no_stream_buffers_then_flushes(tmp_path, monkeypatch):
    import logging_config as lc
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    monkeypatch.setattr(lc, "LOG_DIR", str(log_dir))
    handler = lc._DailyFileHandler("pipeline")
    handler.setFormatter(logging.Formatter("%(message)s"))
    try:
        today = handler._date
        # Break the stream and block reopening with a directory.
        handler.stream.close()
        handler.stream = None
        target = log_dir / f"pipeline_{today}.log"
        target.unlink()
        target.mkdir()
        handler.emit(_record("buffered-one"))  # no raise, buffered
        assert len(handler._buffer) == 1
        target.rmdir()
        handler.emit(_record("second"))
        text = target.read_text()
        assert "buffered-one" in text and "second" in text
        assert len(handler._buffer) == 0
    finally:
        handler.close()


def test_b_r11_1_log_symlink_not_followed(tmp_path, monkeypatch):
    import logging_config as lc
    monkeypatch.setattr(lc, "LOG_DIR", str(tmp_path))
    handler = lc._DailyFileHandler("pipeline")
    handler.setFormatter(logging.Formatter("%(message)s"))
    try:
        today = handler._date
        handler.stream.close()
        handler.stream = None
        target = tmp_path / f"pipeline_{today}.log"
        target.unlink()
        victim = tmp_path / "victim.txt"
        victim.write_text("original")
        os.symlink(victim, target)
        handler.emit(_record("must-not-land"))
        assert victim.read_text() == "original"
        assert len(handler._buffer) == 1
    finally:
        handler.close()
