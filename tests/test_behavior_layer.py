"""Phase-1 behavior layer (rebuild spec §4): article cap, cadence
profile, quiet hours, publish-gap floor, pool-round budget/backoff.
Every lever is env-gated with legacy/off code defaults, so these
tests opt in explicitly per test. No network, no LLM.
"""
import importlib
import types

import pytest

import config
import llm
import schedulers.orchestrator as orch
import storage.posts_csv as posts_csv
from storage.scheduled_post_queue import ScheduledPostQueue


# ------------------------------------------------- §4.2/§4.5 config env
def _reload_config(monkeypatch, env):
    for key in ("LONGFORM_MAX_PER_DAY", "DAILY_POST_TARGET",
                "MIN_PUBLISH_GAP_SECONDS", "MAX_POOL_ROUNDS_PER_DAY"):
        if key in env:
            monkeypatch.setenv(key, env[key])
        else:
            monkeypatch.delenv(key, raising=False)
    importlib.reload(config)


def test_longform_cap_and_daily_target_env(monkeypatch):
    _reload_config(monkeypatch, {"LONGFORM_MAX_PER_DAY": "2",
                                 "DAILY_POST_TARGET": "10"})
    try:
        assert config.LONGFORM_MAX_PER_DAY == 2
        assert config.DAILY_POST_TARGET == 10
    finally:
        _reload_config(monkeypatch, {})
    # Code defaults stay legacy: cap 1, target 10.
    assert config.LONGFORM_MAX_PER_DAY == 1
    assert config.DAILY_POST_TARGET == 10


def test_longform_cap_and_daily_target_invalid_env(monkeypatch):
    _reload_config(monkeypatch, {"LONGFORM_MAX_PER_DAY": "bukan-angka",
                                 "DAILY_POST_TARGET": "bukan-angka"})
    try:
        assert config.LONGFORM_MAX_PER_DAY == 1
        assert config.DAILY_POST_TARGET == 10
    finally:
        _reload_config(monkeypatch, {})


# ------------------------------------------- §4.2 deep-signal vs cap
def _token(symbol="NOVA", **overrides):
    token = {
        "symbol": symbol,
        "price": 1.29,
        "price_change_percent": 18.4,
        "volume_24h": 3_200_000,
        "high_24h": 1.35,
        "low_24h": 1.08,
        "market_cap": 500_000_000,
        "btc_change_24h": 2.1,
    }
    token.update(overrides)
    return token


@pytest.fixture
def _draft_stubs(monkeypatch):
    calls = {"longform": 0, "short": 0}
    monkeypatch.setattr(orch, "select_post_format_with_reason",
                        lambda *a, **k: ("short", None))
    monkeypatch.setattr(orch, "build_snapshot", lambda t: None)

    def _fake_longform(*a, **k):
        calls["longform"] += 1
        return ("A title", "$NOVA article body.")

    def _fake_generate(*a, **k):
        calls["short"] += 1
        return {"post": "$NOVA short body.", "angle": "smug"}

    monkeypatch.setattr(orch, "generate_longform", _fake_longform)
    monkeypatch.setattr(orch, "generate_post", _fake_generate)
    return calls


_DEEP_SIGNAL = {"mode": "deep-signal", "visual": "none",
                "hypothesis": "", "variable_tested": ""}


def test_deep_signal_forces_longform_under_cap(monkeypatch, _draft_stubs):
    monkeypatch.setattr(orch, "LONGFORM_MAX_PER_DAY", 2)
    monkeypatch.setattr(orch, "get_format_counts",
                        lambda: {"image": 0, "longform": 1})
    draft = orch.prepare_draft(_token(), "GAINERS", {},
                               day_plan=dict(_DEEP_SIGNAL))
    assert draft.fmt == "longform"
    assert _draft_stubs == {"longform": 1, "short": 0}


def test_deep_signal_falls_to_short_at_cap(monkeypatch, _draft_stubs):
    monkeypatch.setattr(orch, "LONGFORM_MAX_PER_DAY", 2)
    monkeypatch.setattr(orch, "get_format_counts",
                        lambda: {"image": 0, "longform": 2})
    draft = orch.prepare_draft(_token(), "GAINERS", {},
                               day_plan=dict(_DEEP_SIGNAL))
    assert draft.fmt == "short"
    assert _draft_stubs == {"longform": 0, "short": 1}


# ------------------------------------- §4.2 pool winner at cap -> short
class _FakeDataQueue:
    def __init__(self, items):
        self.items = list(items)

    def get(self, timeout=5):
        if self.items:
            return ("binance", self.items.pop(0))
        return None


def _content(symbol):
    return (f"${symbol} jumped +4.2% to $1.35 as volume ran 3.2x the "
            "7-day average and the move held into the close with "
            "buyers still active.")


@pytest.fixture
def _pool_harness(tmp_path, monkeypatch):
    """Minimal run_pool_round harness: formats and draft scores are
    controlled per symbol via ns.formats / ns.totals."""
    ns = types.SimpleNamespace()
    ns.queue = ScheduledPostQueue(db_path=str(tmp_path / "sq.db"))
    ns.formats = {}
    ns.totals = {}
    ns.finalize_calls = []
    ns.formats_incremented = []

    monkeypatch.setattr(orch, "can_post", lambda: True)
    monkeypatch.setattr(orch, "normalize_token",
                        lambda raw, source=None: dict(raw))
    monkeypatch.setattr(orch, "classify", lambda token: "GAINERS")
    monkeypatch.setattr(orch, "is_duplicate", lambda *a, **k: False)
    monkeypatch.setattr(orch, "get_memory", lambda symbol: None)
    monkeypatch.setattr(orch, "draw_reaction",
                        lambda token, mem=None: ("smug", "SMUG"))
    monkeypatch.setattr(orch, "format_memory_block", lambda *a: "")
    monkeypatch.setattr(orch, "get_post_delay", lambda: 4800)
    monkeypatch.setattr(orch, "score_token",
                        lambda token, cat: {"passes": True, "total": 0.8,
                                            "primary": 0.7, "scores": {}})
    monkeypatch.setattr(llm, "_RATE_LIMIT_HITS", {})

    def _prepare(token, category, scores, reaction=None, memory=None,
                 total_score=0.0, avoid_openers=None, **kwargs):
        fmt = ns.formats.get(token["symbol"], "short")
        return orch.Draft(
            content=_content(token["symbol"]), fmt=fmt,
            title="A title" if fmt == "longform" else None,
            token=token, category=category, scores=scores,
            total_score=total_score,
            reaction=reaction[0] if reaction else None)
    monkeypatch.setattr(orch, "prepare_draft", _prepare)

    def _score(content, token, total_score, recent, snapshot):
        return types.SimpleNamespace(
            total=ns.totals.get(token["symbol"], 60.0),
            components_str=lambda: "stub")
    monkeypatch.setattr(orch, "score_draft", _score)

    def _finalize(draft):
        ns.finalize_calls.append(draft.token["symbol"])
        return draft.content, draft.fmt, draft.title, None
    monkeypatch.setattr(orch, "finalize_draft", _finalize)
    monkeypatch.setattr(orch, "record_reaction_used", lambda name: None)
    monkeypatch.setattr(orch, "advance_variant", lambda name: None)
    monkeypatch.setattr(orch, "record_memory", lambda *a: None)
    monkeypatch.setattr(orch, "mark_news_used", lambda *a: None)
    monkeypatch.setattr(orch, "mark_posted", lambda *a, **k: None)
    monkeypatch.setattr(
        orch, "increment_format_count",
        lambda fmt: ns.formats_incremented.append(fmt))
    monkeypatch.setattr(posts_csv, "POSTS_CSV_PATH",
                        str(tmp_path / "posts.csv"))
    monkeypatch.setattr(orch, "DRAFT_POOL_SIZE", 5)
    monkeypatch.setattr(orch, "SCHEDULE_BUFFER_MAX", 3)
    monkeypatch.setattr(orch, "ABSTAIN_THRESHOLD", 50.0)
    return ns


def _run_pool(ns, monkeypatch, symbols):
    monkeypatch.setattr(orch, "data_queue",
                        _FakeDataQueue([_token(s) for s in symbols]))
    return orch.run_pool_round(1, ns.queue)


def test_longform_winner_at_cap_falls_to_best_short(
        _pool_harness, monkeypatch):
    ns = _pool_harness
    ns.formats = {"AAA": "longform", "BBB": "short", "CCC": "short"}
    ns.totals = {"AAA": 90.0, "BBB": 70.0, "CCC": 80.0}
    monkeypatch.setattr(orch, "LONGFORM_MAX_PER_DAY", 2)
    monkeypatch.setattr(orch, "get_format_counts",
                        lambda: {"image": 0, "longform": 2})
    assert _run_pool(ns, monkeypatch, ["AAA", "BBB", "CCC"]) is True
    # Best short (CCC 80) scheduled, not the longform winner.
    assert ns.finalize_calls == ["CCC"]
    assert ns.queue.get_post_count() == 1
    assert ns.formats_incremented == []


def test_longform_winner_under_cap_schedules_article(
        _pool_harness, monkeypatch):
    ns = _pool_harness
    ns.formats = {"AAA": "longform", "BBB": "short"}
    ns.totals = {"AAA": 90.0, "BBB": 80.0}
    monkeypatch.setattr(orch, "LONGFORM_MAX_PER_DAY", 2)
    monkeypatch.setattr(orch, "get_format_counts",
                        lambda: {"image": 0, "longform": 1})
    assert _run_pool(ns, monkeypatch, ["AAA", "BBB"]) is True
    assert ns.finalize_calls == ["AAA"]
    assert ns.formats_incremented == ["longform"]


def test_longform_winner_at_cap_no_qualifying_short_abstains(
        _pool_harness, monkeypatch):
    ns = _pool_harness
    # Only short is below the abstain threshold: round abstains
    # rather than scheduling a weak short or breaking the cap.
    ns.formats = {"AAA": "longform", "BBB": "short"}
    ns.totals = {"AAA": 90.0, "BBB": 40.0}
    monkeypatch.setattr(orch, "LONGFORM_MAX_PER_DAY", 2)
    monkeypatch.setattr(orch, "get_format_counts",
                        lambda: {"image": 0, "longform": 2})
    assert _run_pool(ns, monkeypatch, ["AAA", "BBB"]) is False
    assert ns.finalize_calls == []
    assert ns.queue.get_post_count() == 0


# ------------------------------------------------ §4.3 cadence profile
import random as _random

import schedulers.timing as timing


def test_post_gap_legacy_is_default(monkeypatch):
    monkeypatch.delenv("POST_GAP_PROFILE", raising=False)
    assert timing.post_gap_profile() == "legacy"
    for bad in ("", "legacy"):
        monkeypatch.setenv("POST_GAP_PROFILE", bad)
        assert timing.post_gap_profile() == "legacy", bad
        delays = [timing.get_post_delay("asia") for _ in range(200)]
        assert all(900 <= d <= 1200 for d in delays)
    # Invalid non-empty fails closed to the slower human profile.
    for bad in ("human-ish", "fast"):
        monkeypatch.setenv("POST_GAP_PROFILE", bad)
        assert timing.post_gap_profile() == "human", bad


def test_post_gap_human_distribution(monkeypatch):
    monkeypatch.setenv("POST_GAP_PROFILE", "human")
    assert timing.post_gap_profile() == "human"
    _random.seed(20261215)
    # "europe" uses the base weights: 25/40/25/10 over the buckets,
    # mean ~106 minutes, floor 35 minutes, ceiling 5 hours.
    delays = [timing.get_post_delay("europe") for _ in range(20000)]
    assert min(delays) >= 35 * 60
    assert max(delays) <= 300 * 60
    mean_minutes = sum(delays) / len(delays) / 60
    assert 100 <= mean_minutes <= 112
    tight = sum(1 for d in delays if d < 60 * 60) / len(delays)
    assert 0.22 <= tight <= 0.28
    long_pause = sum(1 for d in delays if d >= 180 * 60) / len(delays)
    assert 0.07 <= long_pause <= 0.13


def test_post_gap_human_session_shifts(monkeypatch):
    monkeypatch.setenv("POST_GAP_PROFILE", "human")
    _random.seed(20261215)
    morning = [timing.get_post_delay("asia") for _ in range(20000)]
    _random.seed(20261215)
    late = [timing.get_post_delay("us_late") for _ in range(20000)]
    # Morning slightly tighter, late evening looser; floor holds.
    assert sum(morning) / len(morning) < 100 * 60
    assert sum(late) / len(late) > 112 * 60
    assert min(morning + late) >= 35 * 60


# ---------------------------------------------------- §4.4 quiet hours
from datetime import datetime as _datetime

from config import WIB as _WIB


def _wib(hour, minute=0, day=15):
    return _datetime(2026, 12, day, hour, minute, tzinfo=_WIB)


def test_quiet_hours_parse(monkeypatch):
    monkeypatch.delenv("QUIET_HOURS", raising=False)
    assert timing.quiet_hours_active() is False
    assert timing.in_quiet_hours(_wib(2)) is False
    monkeypatch.setenv("QUIET_HOURS", "")
    assert timing.quiet_hours_active() is False
    assert timing.in_quiet_hours(_wib(2)) is False
    # Invalid non-empty fails closed to production 00:00-06:00.
    for bad in ("0000-0600", "00:00", "25:00-06:00", "00:60-06:00",
                "06:00-06:00", "abc"):
        monkeypatch.setenv("QUIET_HOURS", bad)
        assert timing.quiet_hours_active() is True, bad
        assert timing.in_quiet_hours(_wib(2)) is True, bad
    monkeypatch.setenv("QUIET_HOURS", "00:00-06:00")
    assert timing.quiet_hours_active() is True


def test_quiet_hours_boundaries(monkeypatch):
    monkeypatch.setenv("QUIET_HOURS", "00:00-06:00")
    assert timing.in_quiet_hours(_wib(23, 59)) is False
    assert timing.in_quiet_hours(_wib(0, 0)) is True
    assert timing.in_quiet_hours(_wib(2, 0)) is True
    assert timing.in_quiet_hours(_wib(5, 59)) is True
    assert timing.in_quiet_hours(_wib(6, 0)) is False  # end exclusive
    assert timing.quiet_end(_wib(2, 30)) == _wib(6, 0)
    assert timing.quiet_end(_wib(12, 0)) is None
    assert timing.seconds_until_quiet_end(_wib(2, 30)) == 3.5 * 3600
    assert timing.seconds_until_quiet_end(_wib(12, 0)) == 0.0


def test_quiet_hours_overnight_range(monkeypatch):
    monkeypatch.setenv("QUIET_HOURS", "23:00-06:00")
    assert timing.in_quiet_hours(_wib(22, 59)) is False
    assert timing.in_quiet_hours(_wib(23, 30)) is True
    assert timing.quiet_end(_wib(23, 30)) == _wib(6, 0, day=16)
    assert timing.in_quiet_hours(_wib(5, 0)) is True
    assert timing.quiet_end(_wib(5, 0)) == _wib(6, 0)
    assert timing.in_quiet_hours(_wib(12, 0)) is False


def test_shift_out_of_quiet(monkeypatch):
    monkeypatch.setenv("QUIET_HOURS", "00:00-06:00")
    # Inside quiet: quiet end + distributed gap, never 06:00:00.
    shifted = timing.shift_out_of_quiet(_wib(1, 0).timestamp(),
                                        delay_seconds=3600)
    assert shifted == _wib(7, 0).timestamp()
    other = timing.shift_out_of_quiet(_wib(3, 0).timestamp(),
                                      delay_seconds=2700)
    assert other == _wib(6, 45).timestamp()
    assert shifted != _wib(6, 0).timestamp()
    # Outside quiet and quiet-off are both no-ops.
    assert timing.shift_out_of_quiet(
        _wib(12, 0).timestamp(), delay_seconds=3600) == _wib(12, 0).timestamp()
    monkeypatch.delenv("QUIET_HOURS", raising=False)
    assert timing.shift_out_of_quiet(
        _wib(1, 0).timestamp(), delay_seconds=3600) == _wib(1, 0).timestamp()


def test_schedule_winner_shifts_out_of_quiet(tmp_path, monkeypatch):
    monkeypatch.setenv("QUIET_HOURS", "00:00-06:00")
    monkeypatch.setattr(posts_csv, "POSTS_CSV_PATH",
                        str(tmp_path / "posts.csv"))
    monkeypatch.setattr(orch, "get_post_delay", lambda: 7200)
    monkeypatch.setattr(orch, "record_memory", lambda *a: None)
    monkeypatch.setattr(orch, "mark_posted", lambda *a, **k: None)
    monkeypatch.setattr(llm, "last_call_meta",
                        {"provider": "", "model": ""})
    # Now 23:00 WIB, empty queue: chained 01:00 (inside quiet)
    # shifts to quiet end + gap = 06:00 + 2h = 08:00, not 06:00:00.
    monkeypatch.setattr(orch.time, "time", lambda: _wib(23, 0).timestamp())
    queue = ScheduledPostQueue(db_path=str(tmp_path / "sq.db"))
    draft = orch.Draft(content="$AAA jumped +4.2% to $1.35.",
                       fmt="short", title=None, token={"symbol": "AAA"},
                       category="GAINERS", scores={}, total_score=0.8)
    assert orch._schedule_winner(1, draft, "default", queue) is True
    assert queue.get_last_post_time() == pytest.approx(
        _wib(8, 0, day=16).timestamp())


class _FakeFlag:
    def __init__(self):
        self.waits = []

    def wait(self, timeout=None):
        self.waits.append(timeout)
        return False

    def is_set(self):
        return False


@pytest.fixture
def _quiet_now(monkeypatch):
    """Pin orchestrator quiet state: now 00:30, quiet ends 06:00."""
    audit = []
    monkeypatch.setattr(orch, "in_quiet_hours", lambda now=None: True)
    monkeypatch.setattr(orch, "quiet_end", lambda now=None: _wib(6, 0))
    monkeypatch.setattr(orch, "seconds_until_quiet_end",
                        lambda now=None: 5.5 * 3600)
    monkeypatch.setattr(orch.audit_logger, "info",
                        lambda msg: audit.append(msg))
    flag = _FakeFlag()
    monkeypatch.setattr(orch, "stop_flag", flag)
    return types.SimpleNamespace(audit=audit, flag=flag)


def _seeded_queue(tmp_path):
    queue = ScheduledPostQueue(db_path=str(tmp_path / "sq.db"))
    # Overdue before quiet, due inside quiet, due after quiet end.
    queue.add_post(post="$OLD overdue", category="GAINERS", symbol="OLD",
                   scheduled_time=_wib(23, 30, day=14).timestamp())
    queue.add_post(post="$INQ due in quiet", category="GAINERS",
                   symbol="INQ", scheduled_time=_wib(3, 0).timestamp())
    queue.add_post(post="$MOR morning", category="GAINERS", symbol="MOR",
                   scheduled_time=_wib(7, 0).timestamp())
    return queue


def test_quiet_dropped_counts_and_keeps_morning(tmp_path, _quiet_now):
    queue = _seeded_queue(tmp_path)
    assert orch._drop_quiet_queue(queue) == 2
    assert queue.get_post_count() == 1
    assert queue.get_next_post_time() == pytest.approx(
        _wib(7, 0).timestamp())
    assert "QUIET_DROPPED|2" in _quiet_now.audit
    # Idempotent: a second drop in the same quiet finds nothing.
    assert orch._drop_quiet_queue(queue) == 0


def test_processor_quiet_sleep_jitter(tmp_path, _quiet_now):
    queue = _seeded_queue(tmp_path)
    assert orch._processor_quiet_sleep(queue) is True
    assert queue.get_post_count() == 1  # due-in-quiet dropped first
    assert len(_quiet_now.flag.waits) == 1
    wait = _quiet_now.flag.waits[0]
    # Until quiet end (5.5h) plus 0-20 min first-post jitter.
    assert 5.5 * 3600 <= wait <= 5.5 * 3600 + 20 * 60


def test_poster_quiet_hold_without_claim(tmp_path, _quiet_now):
    queue = _seeded_queue(tmp_path)
    assert orch._poster_quiet_hold(queue) is True
    # Morning row stays queued (never claimed); due-in-quiet dropped.
    assert queue.get_post_count() == 1
    assert queue.get_next_post_time() == pytest.approx(
        _wib(7, 0).timestamp())
    assert "QUIET_DROPPED|2" in _quiet_now.audit
    # Hold sleep is bounded to 1h slices.
    assert _quiet_now.flag.waits == [3600]


def test_quiet_helpers_noop_outside_quiet(tmp_path, monkeypatch):
    monkeypatch.setattr(orch, "in_quiet_hours", lambda now=None: False)
    monkeypatch.setattr(orch, "quiet_end", lambda now=None: None)
    queue = _seeded_queue(tmp_path)
    assert orch._processor_quiet_sleep(queue) is False
    assert orch._poster_quiet_hold(queue) is False
    assert orch._drop_quiet_queue(queue) == 0
    assert queue.get_post_count() == 3


# ---------------------------------------------- §4.6 publish-gap floor
import json as _json
import time as _time
from collections import deque as _deque

import storage.post_counter as post_counter


def test_min_publish_gap_env(monkeypatch):
    _reload_config(monkeypatch, {"MIN_PUBLISH_GAP_SECONDS": "2100"})
    try:
        assert config.MIN_PUBLISH_GAP_SECONDS == 2100
    finally:
        _reload_config(monkeypatch, {})
    assert config.MIN_PUBLISH_GAP_SECONDS == 0  # code default off
    _reload_config(monkeypatch, {"MIN_PUBLISH_GAP_SECONDS": "bukan-angka"})
    try:
        # Invalid fails closed to the production floor, not 0.
        assert config.MIN_PUBLISH_GAP_SECONDS == 2100
    finally:
        _reload_config(monkeypatch, {})


def test_last_published_at_persisted(tmp_path, monkeypatch):
    counter_file = tmp_path / "post_counter.json"
    monkeypatch.setattr(post_counter, "POST_COUNTER_FILE",
                        str(counter_file))
    assert post_counter.get_last_published_at() is None
    post_counter.increment_post_counter(published_at=1_700_000_000)
    assert post_counter.get_last_published_at() == 1_700_000_000
    assert post_counter.get_today_posts() == 1
    # Reset keeps the stamp: the floor spans the 07:00 reset.
    post_counter.reset_counter()
    assert post_counter.get_today_posts() == 0
    assert post_counter.get_last_published_at() == 1_700_000_000
    # A stale reset_key still yields the stamp (read across windows).
    data = _json.loads(counter_file.read_text())
    data["reset_key"] = "2026-12-14_07:00"
    counter_file.write_text(_json.dumps(data))
    assert post_counter.get_today_posts() == 0
    assert post_counter.get_last_published_at() == 1_700_000_000


def test_can_post_now_floor(monkeypatch):
    now = 1_700_000_000.0
    monkeypatch.setattr(orch.time, "time", lambda: now)
    monkeypatch.setattr(orch, "_post_times", _deque(maxlen=10))
    monkeypatch.setattr(orch, "MIN_PUBLISH_GAP_SECONDS", 2100)
    # Published 10 min ago: floor holds for another 25 min.
    monkeypatch.setattr(orch, "get_last_published_at",
                        lambda: now - 600)
    assert orch.can_post_now(10) == (False, 1500)
    # Published past the floor: clear.
    monkeypatch.setattr(orch, "get_last_published_at",
                        lambda: now - 2200)
    assert orch.can_post_now(10) == (True, 0)
    # No publish ever: clear.
    monkeypatch.setattr(orch, "get_last_published_at", lambda: None)
    assert orch.can_post_now(10) == (True, 0)
    # In-memory time newer than the persisted stamp wins.
    orch._post_times.append(now - 60)
    monkeypatch.setattr(orch, "get_last_published_at",
                        lambda: now - 5000)
    assert orch.can_post_now(10) == (False, 2040)


def test_can_post_now_floor_off_is_legacy(monkeypatch):
    now = 1_700_000_000.0
    monkeypatch.setattr(orch.time, "time", lambda: now)
    monkeypatch.setattr(orch, "_post_times", _deque(maxlen=10))
    monkeypatch.setattr(orch, "MIN_PUBLISH_GAP_SECONDS", 0)
    monkeypatch.setattr(orch, "get_last_published_at",
                        lambda: now - 5)
    assert orch.can_post_now(10) == (False, 5)
    monkeypatch.setattr(orch, "get_last_published_at",
                        lambda: now - 60)
    assert orch.can_post_now(10) == (True, 0)


def test_poster_holds_claim_until_floor_met(tmp_path, monkeypatch):
    """One poster iteration with a due post and the floor unmet:
    the row stays queued (never claimed) and the poster waits."""
    monkeypatch.delenv("QUIET_HOURS", raising=False)
    queue = ScheduledPostQueue(db_path=str(tmp_path / "sq.db"))
    queue.add_post(post="$AAA due now", category="GAINERS", symbol="AAA",
                   scheduled_time=_time.time() - 60)
    monkeypatch.setattr(orch, "ScheduledPostQueue", lambda: queue)
    monkeypatch.setattr(orch, "check_and_sleep", lambda: False)
    monkeypatch.setattr(orch, "_post_times", _deque(maxlen=10))
    monkeypatch.setattr(orch, "MIN_PUBLISH_GAP_SECONDS", 2100)
    monkeypatch.setattr(orch, "get_last_published_at",
                        lambda: _time.time() - 600)

    class _OneShotFlag:
        def __init__(self):
            self.waits = []
            self.checks = 0

        def is_set(self):
            self.checks += 1
            return self.checks > 1  # one loop iteration, then stop

        def wait(self, timeout=None):
            self.waits.append(timeout)
            return False

    flag = _OneShotFlag()
    monkeypatch.setattr(orch, "stop_flag", flag)
    orch.poster_worker()
    assert queue.get_post_count() == 1  # still queued, not claimed
    assert flag.waits == [60]  # bounded slice of the ~1500s wait


# ------------------------------------- §4.7 round budget + backoff
def test_max_pool_rounds_env(monkeypatch):
    _reload_config(monkeypatch, {"MAX_POOL_ROUNDS_PER_DAY": "48"})
    try:
        assert config.MAX_POOL_ROUNDS_PER_DAY == 48
    finally:
        _reload_config(monkeypatch, {})
    # Finite code default (audit A1): documented config alone
    # bounds paid pool rounds; typo/0/negative never unlimited.
    assert config.MAX_POOL_ROUNDS_PER_DAY == 48
    for bad in ("bukan-angka", "0", "-5"):
        _reload_config(monkeypatch, {"MAX_POOL_ROUNDS_PER_DAY": bad})
        try:
            assert config.MAX_POOL_ROUNDS_PER_DAY == 48, bad
        finally:
            _reload_config(monkeypatch, {})


@pytest.fixture
def _pool_state(monkeypatch):
    state = {"window_key": None, "rounds": 0, "consecutive_empty": 0}
    monkeypatch.setattr(orch, "_pool_round_state", state)
    monkeypatch.setattr(orch, "get_reset_window_key",
                        lambda now=None: "2026-12-15_07:00")
    return state


def test_backoff_ladder(monkeypatch, _pool_state):
    monkeypatch.setattr(orch, "MAX_POOL_ROUNDS_PER_DAY", 48)
    waits = []
    for _ in range(5):
        orch._record_pool_round(scheduled=False)
        waits.append(orch._pool_empty_backoff())
    assert waits == [60, 180, 300, 600, 600]
    # A scheduled post resets the streak.
    orch._record_pool_round(scheduled=True)
    assert _pool_state["consecutive_empty"] == 0
    assert orch._pool_empty_backoff() == 60
    assert _pool_state["rounds"] == 6


def test_backoff_nonpositive_cap_fails_closed(monkeypatch, _pool_state):
    # A non-positive cap reaching the orchestrator anyway is
    # treated as the finite default 48, never unlimited (A1).
    monkeypatch.setattr(orch, "MAX_POOL_ROUNDS_PER_DAY", 0)
    for _ in range(4):
        orch._record_pool_round(scheduled=False)
    assert orch._pool_empty_backoff() == 600  # ladder, not legacy
    assert orch._pool_budget_exhausted() is False
    _pool_state["rounds"] = 48
    assert orch._pool_budget_exhausted() is True


def test_pool_budget_exhaustion_and_rollover(monkeypatch, _pool_state):
    monkeypatch.setattr(orch, "MAX_POOL_ROUNDS_PER_DAY", 2)
    assert orch._pool_budget_exhausted() is False
    orch._record_pool_round(scheduled=True)
    orch._record_pool_round(scheduled=False)
    assert orch._pool_budget_exhausted() is True
    # Next 07:00 window resets rounds and the empty streak.
    monkeypatch.setattr(orch, "get_reset_window_key",
                        lambda now=None: "2026-12-16_07:00")
    assert orch._pool_budget_exhausted() is False
    assert _pool_state["rounds"] == 0
    assert _pool_state["consecutive_empty"] == 0


def test_processor_pool_budget_sleep(monkeypatch, _pool_state):
    monkeypatch.setattr(orch, "MAX_POOL_ROUNDS_PER_DAY", 48)
    _pool_state.update({"window_key": "2026-12-15_07:00", "rounds": 48})
    monkeypatch.setattr(orch, "get_seconds_until_reset", lambda: 3600)
    audit = []
    monkeypatch.setattr(orch.audit_logger, "info",
                        lambda msg: audit.append(msg))
    flag = _FakeFlag()
    monkeypatch.setattr(orch, "stop_flag", flag)
    assert orch._processor_pool_budget_sleep() is True
    assert flag.waits == [3600]
    assert "POOL_BUDGET|rounds=48|max=48|sleep=3600" in audit
    # Under budget: no sleep.
    _pool_state["rounds"] = 47
    assert orch._processor_pool_budget_sleep() is False
    assert flag.waits == [3600]


def test_pool_rounds_counted_only_when_attempted(
        _pool_harness, monkeypatch, _pool_state):
    ns = _pool_harness
    monkeypatch.setattr(orch, "MAX_POOL_ROUNDS_PER_DAY", 48)
    # Buffer-full pre-check exit: not counted, no budget burned.
    monkeypatch.setattr(orch, "SCHEDULE_BUFFER_MAX", 0)
    assert _run_pool(ns, monkeypatch, ["AAA"]) is False
    assert _pool_state["rounds"] == 0
    # Attempted round that schedules: counted, streak reset.
    monkeypatch.setattr(orch, "SCHEDULE_BUFFER_MAX", 3)
    assert _run_pool(ns, monkeypatch, ["AAA"]) is True
    assert _pool_state["rounds"] == 1
    assert _pool_state["consecutive_empty"] == 0
    # Attempted round with no candidates: counted as empty.
    assert _run_pool(ns, monkeypatch, []) is False
    assert _pool_state["rounds"] == 2
    assert _pool_state["consecutive_empty"] == 1


def test_processor_waits_backoff_ladder(tmp_path, monkeypatch,
                                        _pool_state):
    """One JIT processor iteration after an empty round waits the
    ladder step for the current streak (2 empties -> 180s)."""
    monkeypatch.delenv("QUIET_HOURS", raising=False)
    monkeypatch.setattr(orch, "MAX_POOL_ROUNDS_PER_DAY", 48)
    _pool_state.update({"window_key": "2026-12-15_07:00", "rounds": 2,
                        "consecutive_empty": 2})
    queue = ScheduledPostQueue(db_path=str(tmp_path / "sq.db"))
    monkeypatch.setattr(orch, "ScheduledPostQueue", lambda: queue)
    monkeypatch.setattr(orch, "check_and_sleep", lambda: False)
    monkeypatch.setattr(orch, "run_pool_round",
                        lambda worker_id, q=None: False)

    class _OneShotFlag:
        def __init__(self):
            self.waits = []
            self.checks = 0

        def is_set(self):
            self.checks += 1
            return self.checks > 1

        def wait(self, timeout=None):
            self.waits.append(timeout)
            return False

    flag = _OneShotFlag()
    monkeypatch.setattr(orch, "stop_flag", flag)
    orch.processor_worker_jit(1)
    assert flag.waits == [180]
