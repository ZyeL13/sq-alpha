# Regression tests for the 8 Antigravity claims verified 1 Jan 2027.
import json
import os



def test_coingecko_cache_is_its_own_file(tmp_path, monkeypatch):
    import collectors.coingecko as cg
    cache_file = str(tmp_path / "coingecko_cache.json")
    monkeypatch.setattr(cg, "CACHE_FILE", cache_file)
    monkeypatch.setattr(cg, "_cache", {})
    monkeypatch.setattr(cg, "_cache_loaded", False)
    cg._set_cache("k", {"v": 1})
    assert json.load(open(cache_file))["k"]["data"] == {"v": 1}
    monkeypatch.setattr(cg, "_cache", {})
    monkeypatch.setattr(cg, "_cache_loaded", False)
    assert cg._get_cached("k") == {"v": 1}


def test_binance_suffix_and_no_exchangeinfo_fallback(monkeypatch):
    import collectors.binance as b
    urls = []

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return [{"symbol": "USDTXUSDT", "lastPrice": "2",
                     "priceChangePercent": "1", "quoteVolume": "10",
                     "highPrice": "3", "lowPrice": "1", "count": 5}]

    def fake_get(url, **kw):
        urls.append(url)
        return Resp()

    monkeypatch.setattr(b.requests, "get", fake_get)
    tokens = b.fetch_binance_tickers(retries=1)
    assert tokens[0]["symbol"] == "USDTX"  # suffix only stripped
    assert all("exchangeInfo" not in u for u in urls)


def test_fetch_new_listings_cached(monkeypatch):
    import collectors.binance as b
    calls = []

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"symbols": [{"symbol": "AAAUSDT", "status": "TRADING"}]}

    def fake_get(url, **kw):
        calls.append(url)
        return Resp()

    monkeypatch.setattr(b.requests, "get", fake_get)
    monkeypatch.setattr(b, "_new_listings_cache", {"at": 0.0, "value": set()})
    assert b.fetch_new_listings() == {"AAAUSDT"}
    assert b.fetch_new_listings() == {"AAAUSDT"}
    assert len(calls) == 1


def test_first_seen_atomic_roundtrip(tmp_path, monkeypatch):
    import collectors.binance as b
    f = str(tmp_path / "first_seen.json")
    monkeypatch.setattr(b, "_FIRST_SEEN_FILE", f)
    monkeypatch.setattr(b, "_first_seen_cache", {})
    assert b.get_token_age_hours("AAA", "AAAUSDT") == 0
    assert json.load(open(f))["AAAUSDT"]["symbol"] == "AAA"


def test_normalize_preserves_range_position():
    from processors.normalize import normalize_token
    raw = {"symbol": "AAA", "source": "binance", "price": 1.0,
           "range_position": 0.93, "btc_change_24h": -1.2,
           "news_catalyst": "x"}
    out = normalize_token(raw, source="binance")
    assert out["range_position"] == 0.93
    assert out["btc_change_24h"] == -1.2
    assert out["news_catalyst"] == "x"


def test_is_duplicate_check_does_not_burn_hook(tmp_path, monkeypatch):
    import processors.dedupe as d
    monkeypatch.setattr(d, "_recent_hooks", [])
    mem = d.TokenMemory.__new__(d.TokenMemory)
    mem.posted, mem.last_post_time = {}, {}
    mem.storage_file = str(tmp_path / "dedup.json")
    assert mem.is_duplicate("AAA", "HOT", 0, "hook-one") is False
    # Checking again must still be False: the check recorded nothing.
    assert mem.is_duplicate("BBB", "HOT", 0, "hook-one") is False
    mem.mark_posted("AAA", "HOT", "hook-one", 123)
    assert mem.is_duplicate("BBB", "HOT", 0, "hook-one") is True
    # Publish-time mark with defaults preserves hook/market_cap.
    mem.mark_posted("AAA", "HOT")
    entry = mem.posted["AAA|HOT"]
    assert entry["hook"] == "hook-one"
    assert entry["market_cap"] == 123


def test_recent_posts_survive_queue_delete(tmp_path):
    from storage.scheduled_post_queue import ScheduledPostQueue
    q = ScheduledPostQueue(db_path=str(tmp_path / "q.db"))
    q.add_post("post A", "HOT", "AAA", scheduled_time=1000)
    q.add_post("post B", "HOT", "BBB", scheduled_time=2000)
    claimed = q.claim_due_post()
    assert claimed is not None
    assert q.get_recent_scheduled_posts(5) == ["post B", "post A"]


def test_daily_log_handler_rolls_at_midnight(tmp_path, monkeypatch):
    import logging_config as lc
    monkeypatch.setattr(lc, "LOG_DIR", str(tmp_path))
    handler = lc._DailyFileHandler("pipeline")
    try:
        assert handler._date in handler.baseFilename
        handler._date = "20000101"  # simulate yesterday
        import logging
        rec = logging.LogRecord("t", logging.INFO, __file__, 1,
                                "hello", (), None)
        handler.emit(rec)
        assert "20000101" not in handler.baseFilename
    finally:
        handler.close()


def test_sigterm_handler_registered():
    src = open(os.path.join(os.path.dirname(__file__), "..", "main.py")).read()
    assert "signal.SIGTERM" in src
