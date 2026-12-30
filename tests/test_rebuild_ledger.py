"""Published ledger (rebuild spec §7.3/§7.4/§8.4): published
texts store, extended device-ledger schema + old-entry tolerance,
winner-only recording at schedule, angle audit + variable_tested,
and prepare_draft angle wiring."""
import json

import generators.shortpost as sp
import schedulers.orchestrator as orch
import storage.posts_csv as posts_csv
from generators.shortpost import recent_devices, record_device_use
from storage.published_texts import recent_published, record_published_text
from storage.scheduled_post_queue import ScheduledPostQueue

POST = ("$NOVA: The crowd arrived early and stayed through the "
        "whole session, yet the close looked exactly like the "
        "open and nobody seemed to notice the difference at all.")


# ------------------------------------------------ published texts
def test_published_texts_round_trip_and_format_filter(tmp_path):
    path = str(tmp_path / "published.json")
    assert recent_published(path=path) == []
    record_published_text("short", "$A: one", "A", angle="observer",
                          path=path)
    record_published_text("longform", "Title\n\nbody", "B",
                          angle="skeptic", path=path)
    record_published_text("image", "$C: three", "C", path=path)
    assert [e["symbol"] for e in recent_published(path=path)] == \
        ["A", "B", "C"]
    # Short/image share a group; longform is its own.
    assert [e["symbol"] for e in
            recent_published(fmt="short", path=path)] == ["A", "C"]
    assert [e["symbol"] for e in
            recent_published(fmt="longform", path=path)] == ["B"]


def test_published_texts_keeps_20_per_format(tmp_path):
    path = str(tmp_path / "published.json")
    for i in range(25):
        record_published_text("short", f"$S{i}: text {i}", f"S{i}",
                              path=path)
    record_published_text("longform", "Title\n\nbody", "L", path=path)
    shorts = recent_published(fmt="short", limit=50, path=path)
    assert len(shorts) == 20
    assert shorts[0]["symbol"] == "S5"
    assert len(recent_published(fmt="longform", path=path)) == 1


def test_published_texts_tolerant_reads(tmp_path):
    path = str(tmp_path / "bad.json")
    open(path, "w").write("{not json")
    assert recent_published(path=path) == []
    path = str(tmp_path / "mixed.json")
    json.dump([{"format": "short"}, {"format": "short",
               "text": "$A: ok", "symbol": "A"}], open(path, "w"))
    assert [e["symbol"] for e in recent_published(path=path)] == ["A"]


# ------------------------------------------------- device ledger
def test_ledger_extended_schema_under_similarity(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SIMILARITY", True)
    path = str(tmp_path / "devices.json")
    record_device_use(POST, "NOVA", path, angle="contrarian",
                      fmt="short", title_pattern=None)
    (entry,) = recent_devices(path)
    assert entry["device"] == "direct"
    assert entry["image_family"] == "crowd"
    assert entry["angle"] == "contrarian"
    assert entry["sentence_count"] == 1
    assert entry["opening_class"] == "the"
    assert entry["anchor_classes"] == ["crowd"]
    assert entry["fmt"] == "short"
    assert entry["opening_key"] and entry["closing_key"]


def test_ledger_legacy_schema_and_depth_flag_off(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SIMILARITY", False)
    path = str(tmp_path / "devices.json")
    for _ in range(7):
        record_device_use(POST, "NOVA", path)
    entries = recent_devices(path)
    assert len(entries) == 5
    assert set(entries[0]) == {"device", "opening_key",
                               "closing_key", "symbol", "ts"}


def test_ledger_keeps_20_under_similarity(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SIMILARITY", True)
    path = str(tmp_path / "devices.json")
    for i in range(25):
        record_device_use(POST, f"S{i}", path, angle="observer",
                          fmt="short")
    entries = recent_devices(path)
    assert len(entries) == 20
    assert entries[0]["symbol"] == "S5"


def test_ledger_reads_old_entries(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "REBUILD_SIMILARITY", True)
    path = str(tmp_path / "devices.json")
    json.dump([{"device": "linger", "opening_key": "a b c d",
                "closing_key": "e f g h", "symbol": "OLD",
                "ts": 1.0}], open(path, "w"))
    entries = recent_devices(path)
    assert entries[0]["symbol"] == "OLD"
    assert entries[0].get("angle") is None
    # Recording on top of old entries keeps them readable.
    record_device_use(POST, "NOVA", path, angle="observer",
                      fmt="short")
    assert [e["symbol"] for e in recent_devices(path)] == \
        ["OLD", "NOVA"]


# ------------------------------------------- schedule-time wiring
def _draft(**overrides):
    token = {"symbol": "NOVA", "price_change_percent": 4.2,
             "market_cap": 500_000_000}
    draft = orch.Draft(content=POST, fmt="short", title=None,
                       token=token, category="GAINERS", scores={},
                       total_score=0.8, rebuild_angle="contrarian")
    for key, value in overrides.items():
        setattr(draft, key, value)
    return draft


def _schedule_setup(tmp_path, monkeypatch):
    audit = []
    monkeypatch.setattr(orch.audit_logger, "info",
                        lambda msg: audit.append(msg))
    monkeypatch.setattr(orch, "finalize_draft",
                        lambda d: (d.content, d.fmt, d.title, None))
    monkeypatch.setattr(orch, "get_post_delay", lambda: 4800)
    monkeypatch.setattr(orch, "mark_posted", lambda *a: None)
    monkeypatch.setattr(orch, "record_memory", lambda *a: None)
    monkeypatch.setattr(posts_csv, "POSTS_CSV_PATH",
                        str(tmp_path / "posts.csv"))
    recorded = {"device": [], "published": [], "history": []}
    monkeypatch.setattr(
        orch, "record_device_use",
        lambda post, symbol, **kw: recorded["device"].append(
            (symbol, kw)))
    monkeypatch.setattr(
        orch, "record_published_text",
        lambda fmt, text, symbol, angle=None:
            recorded["published"].append((fmt, symbol, angle)))
    monkeypatch.setattr(
        orch, "add_to_recent",
        lambda text: recorded["history"].append(text))
    queue = ScheduledPostQueue(db_path=str(tmp_path / "sq.db"))
    return audit, recorded, queue


def test_schedule_winner_records_published_and_angle(
        tmp_path, monkeypatch):
    monkeypatch.setattr(orch, "REBUILD_ANGLES", True)
    monkeypatch.setattr(orch, "REBUILD_SIMILARITY", True)
    audit, recorded, queue = _schedule_setup(tmp_path, monkeypatch)
    assert orch._schedule_winner(1, _draft(), "hook", queue)
    assert recorded["device"] == [
        ("NOVA", {"angle": "contrarian", "fmt": "short",
                  "title_pattern": None})]
    assert recorded["published"] == [("short", "NOVA", "contrarian")]
    assert len(recorded["history"]) == 1
    assert "ANGLE|NOVA|contrarian|short" in audit
    rows = open(tmp_path / "posts.csv").read()
    assert "contrarian" in rows  # variable_tested column


def test_schedule_winner_flag_off_records_nothing(
        tmp_path, monkeypatch):
    monkeypatch.setattr(orch, "REBUILD_ANGLES", False)
    monkeypatch.setattr(orch, "REBUILD_SIMILARITY", False)
    audit, recorded, queue = _schedule_setup(tmp_path, monkeypatch)
    assert orch._schedule_winner(1, _draft(), "hook", queue)
    assert recorded == {"device": [], "published": [],
                        "history": []}
    assert not any(a.startswith("ANGLE|") for a in audit)


def test_generate_shortpost_records_nothing_under_similarity(
        tmp_path, monkeypatch):
    # §7.4: pool losers must not pollute the ledger/history —
    # generation records nothing while REBUILD_SIMILARITY is on.
    monkeypatch.setattr(sp, "REBUILD_SIMILARITY", True)
    body = POST.split(": ", 1)[1]
    monkeypatch.setattr(
        sp, "generate",
        lambda prompt, **kw: body)
    recorded = []
    monkeypatch.setattr(sp, "add_to_recent",
                        lambda post: recorded.append(post))
    monkeypatch.setattr(sp, "record_device_use",
                        lambda *a, **kw: recorded.append(a))
    monkeypatch.setattr(sp, "is_similar_to_recent",
                        lambda post: (_ for _ in ()).throw(
                            AssertionError("legacy check ran")))
    result = sp.generate_shortpost(
        _token(), "HOT", {}, snapshot_dict={"symbol": "NOVA"},
        device_store_path=str(tmp_path / "devices.json"))
    assert result is not None
    assert recorded == []


# ------------------------------------------ prepare_draft wiring
def _prepare_setup(monkeypatch):
    seen = {}
    monkeypatch.setattr(orch, "get_format_counts",
                        lambda: {"image": 0, "longform": 0})
    monkeypatch.setattr(orch, "build_snapshot", lambda token: None)
    monkeypatch.setattr(orch, "recent_devices", lambda limit=20: [])

    def fake_generate_post(token, category, scores, **kwargs):
        seen["post_kwargs"] = kwargs
        return {"post": POST, "angle": "shortpost"}

    monkeypatch.setattr(orch, "generate_post", fake_generate_post)
    return seen


def _token(**overrides):
    token = {"symbol": "NOVA", "price": 1.35,
             "price_change_percent": 0.4, "volume_24h": 50_000_000,
             "high_24h": 1.40, "low_24h": 1.30,
             "market_cap": 500_000_000, "volume_ratio_7d": 2.5,
             "btc_change_24h": 0.1}
    token.update(overrides)
    return token


def test_prepare_draft_angle_wiring_flag_on(monkeypatch):
    monkeypatch.setattr(orch, "REBUILD_ANGLES", True)
    seen = _prepare_setup(monkeypatch)
    draft = orch.prepare_draft(_token(), "HOT", {})
    # Volume without price -> contrarian (spec §5.1 row 1).
    assert draft.rebuild_angle == "contrarian"
    assert seen["post_kwargs"]["angle"] == "contrarian"


def test_prepare_draft_no_angle_kwarg_flag_off(monkeypatch):
    monkeypatch.setattr(orch, "REBUILD_ANGLES", False)
    seen = _prepare_setup(monkeypatch)
    draft = orch.prepare_draft(_token(), "HOT", {})
    assert draft.rebuild_angle is None
    assert "angle" not in seen["post_kwargs"]
