"""Editorial scoring (rebuild spec §6) + hard rejections (§7):
each component, penalties, specificity 15/10/0, continuous
novelty, log format, restatement/anchor/similarity rejects, and
pool wiring. Legacy 45/30/25 is covered by test_draft_scoring."""
import pytest

import processors.draft_scoring as ds
import schedulers.orchestrator as orch
from processors.draft_scoring import (
    anchor_penalty,
    editorial_specificity,
    is_restatement,
    score_draft,
    score_draft_editorial,
    worn_title_penalty,
)
from storage.scheduled_post_queue import ScheduledPostQueue


def _token(**overrides):
    token = {
        "symbol": "NOVA",
        "price": 1.35,
        "price_change_percent": 4.2,
        "volume_24h": 106_000_000,
        "high_24h": 1.42,
        "low_24h": 1.28,
        "btc_change_24h": 2.1,
        "volume_ratio_7d": 3.2,
    }
    token.update(overrides)
    return token


def _post(body):
    text = "$NOVA " + body
    if len(text) < 110:
        text += (" The session stayed orderly and the tape gave "
                 "no reason to look away from the chart today.")
    return text


GOOD = _post("jumped +4.2% while volume ran 3.2x the weekly "
             "pace, yet the close barely held the morning gain.")


# ----------------------------------------------------- components
def test_signal_weight_25():
    s = score_draft_editorial(GOOD, _token(), 0.8)
    assert s.signal == pytest.approx(20.0)
    s = score_draft_editorial(GOOD, _token(), 1.5)
    assert s.signal == 25.0


def test_specificity_15_10_0():
    assert editorial_specificity(0) == 0.0
    assert editorial_specificity(1) == 15.0
    assert editorial_specificity(2) == 25.0
    assert editorial_specificity(3) == 25.0
    assert editorial_specificity(5) == 25.0
    one = score_draft_editorial(
        _post("jumped +4.2% into the close today."), _token(), 0.5)
    assert one.specificity == 15.0
    two = score_draft_editorial(GOOD, _token(), 0.5)
    assert two.specificity == 25.0
    three = score_draft_editorial(
        _post("jumped +4.2% to $1.35 while volume ran 3.2x the "
              "weekly pace into the close."), _token(), 0.5)
    assert len(three.matched) == 3
    assert three.specificity == 25.0


def test_novelty_continuous():
    fresh = score_draft_editorial(GOOD, _token(), 0.5,
                                  published_texts=[])
    assert fresh.novelty == 25.0
    assert fresh.max_similarity == 0.0
    identical = score_draft_editorial(GOOD, _token(), 0.5,
                                      published_texts=[GOOD])
    assert identical.max_similarity == 1.0
    assert identical.novelty == 0.0
    partial = score_draft_editorial(
        GOOD, _token(), 0.5,
        published_texts=[_post("jumped +4.2% while volume ran "
                               "3.2x the weekly pace, and then "
                               "the afternoon went somewhere "
                               "else entirely for a while.")])
    assert 0.0 < partial.novelty < 25.0


def test_angle_fit_per_angle():
    contrarian = score_draft_editorial(GOOD, _token(), 0.5,
                                       angle="contrarian")
    assert contrarian.angle_fit == 15.0
    skeptic = score_draft_editorial(
        _post("pressed the range edge again. No sign of buyers "
              "following through. The tape stays unconvinced."),
        _token(), 0.5, angle="skeptic")
    assert skeptic.angle_fit == 15.0
    skeptic_weak = score_draft_editorial(
        _post("pressed the range edge again and the tape did "
              "not follow through into the close today."),
        _token(), 0.5, angle="skeptic")
    assert skeptic_weak.angle_fit == 7.0
    minimalist = score_draft_editorial(
        _post("jumped +4.2% and the tape went quiet afterwards."),
        _token(), 0.5, angle="minimalist")
    assert minimalist.angle_fit == 15.0
    structuralist = score_draft_editorial(
        _post("sat near the low of a wide range all session, "
              "with turnover thin against its size today."),
        _token(), 0.5, angle="structuralist")
    assert structuralist.angle_fit == 15.0
    observer = score_draft_editorial(GOOD, _token(), 0.5,
                                     angle="observer")
    assert observer.angle_fit == 8.0
    no_angle = score_draft_editorial(GOOD, _token(), 0.5)
    assert no_angle.angle_fit == 8.0


def test_structure_variety():
    ledger = [{"fmt": "short", "sentence_count": 2,
               "opening_class": "a_an"} for _ in range(5)]
    # Same sentence count (2) and same opening class: no points.
    same = score_draft_editorial(
        _post("A quiet tape held the move through the session. "
              "The close arrived without any real change in "
              "character at all today."),
        _token(), 0.5, ledger=ledger)
    assert same.structure == 0.0
    # Different count (1) and different opening: both halves.
    different = score_draft_editorial(
        _post("Volume doubled into the close and the tape "
              "stayed orderly through the whole long session "
              "today without changing character at all."),
        _token(), 0.5, ledger=ledger)
    assert different.structure == 10.0
    # No history earns both halves.
    fresh = score_draft_editorial(GOOD, _token(), 0.5, ledger=[])
    assert fresh.structure == 10.0


def test_anchor_penalty_and_cap():
    assert anchor_penalty(()) == 0.0
    assert anchor_penalty(("hands",)) == -8.0
    assert anchor_penalty(("hands", "crowd", "seven_day")) == -24.0
    assert anchor_penalty(
        ("hands", "crowd", "seven_day", "usual_turnover")) == -24.0
    s = score_draft_editorial(
        _post("changed hands all session while the price barely "
              "moved and the close looked like the open today."),
        _token(), 0.5)
    assert s.anchor_classes == ("hands",)
    assert s.anchor_penalty == -8.0
    assert s.hard_reject is None


def test_worn_title_penalty_articles_only():
    assert worn_title_penalty("Nova Holds Flat Into Close") == -15.0
    assert worn_title_penalty("Nova Drifts Amid Quiet Trading") \
        == -15.0
    assert worn_title_penalty("What Nova's Slide Does Not Show") == 0.0
    article = score_draft_editorial(
        GOOD, _token(), 0.5, fmt="longform",
        title="Nova Drifts Amid Quiet Trading")
    assert article.title_penalty == -15.0
    short = score_draft_editorial(
        GOOD, _token(), 0.5, fmt="short",
        title="Nova Drifts Amid Quiet Trading")
    assert short.title_penalty == 0.0


def test_editorial_log_format_and_total():
    s = score_draft_editorial(GOOD, _token(), 0.8,
                              angle="contrarian")
    text = s.components_str()
    for part in ("signal=", "spec=", "novelty=", "angle_fit=",
                 "structure=", "anchor=", "title_pen=", "sim="):
        assert part in text
    assert "fresh=" not in text
    expected = (s.signal + s.specificity + s.novelty + s.angle_fit
                + s.structure + s.anchor_penalty + s.title_penalty)
    assert s.total == pytest.approx(max(0.0, min(100.0, expected)))
    # Legacy format is untouched.
    legacy = score_draft(GOOD, _token(), 0.8, [])
    assert legacy.components_str().startswith("signal=")
    assert "fresh=" in legacy.components_str()
    assert "novelty=" not in legacy.components_str()


# ------------------------------------------------ hard rejections
def test_restatement_proxy_positive():
    # >=2 matched numbers, no relation marker, no image word,
    # angle not Observer: a bare number list.
    draft = _post("rose +4.2% to $1.35. Volume printed 3.2x. "
                  "The session closed at the recorded level "
                  "for the day. The record stands as printed.")
    assert is_restatement(draft, 3, "contrarian")
    s = score_draft_editorial(draft, _token(), 0.5,
                              angle="contrarian")
    assert s.hard_reject == "restatement"


def test_restatement_fluent_negative_passes_documented():
    # The proxy's stated limit: a fluent-but-empty draft carrying
    # a relation marker ("yet") is NOT caught. Documented in
    # spec §7.1; that territory belongs to a judge, not regex.
    draft = _post("rose +4.2% to $1.35, yet volume printed 3.2x "
                  "and the session closed at the recorded level "
                  "for the day.")
    assert not is_restatement(draft, 3, "contrarian")
    s = score_draft_editorial(draft, _token(), 0.5,
                              angle="contrarian")
    assert s.hard_reject is None


def test_restatement_observer_exempt():
    draft = _post("rose +4.2% to $1.35. Volume printed 3.2x. "
                  "The session closed at the recorded level "
                  "for the day. The record stands as printed.")
    s = score_draft_editorial(draft, _token(), 0.5,
                              angle="observer")
    assert s.hard_reject is None


def test_two_anchor_classes_hard_reject():
    draft = _post("the crowd changed hands all session while "
                  "the price barely moved into the close today.")
    s = score_draft_editorial(draft, _token(), 0.5)
    assert s.hard_reject == "anchor_classes:hands+crowd"


def test_anchor_banned_window():
    ledger = [{"fmt": "short", "anchor_classes": ["seven_day"]}
              for _ in range(3)]
    draft = _post("turnover ran past the seven-day pace while "
                  "the price barely moved into the close today.")
    s = score_draft_editorial(draft, _token(), 0.5, ledger=ledger)
    assert s.hard_reject == "anchor_banned:seven_day"


def test_similarity_hard_reject_needs_flag(monkeypatch):
    monkeypatch.setattr(ds, "REBUILD_SIMILARITY", True)
    s = score_draft_editorial(GOOD, _token(), 0.5,
                              published_texts=[GOOD])
    assert s.hard_reject == "similarity:1.000"
    monkeypatch.setattr(ds, "REBUILD_SIMILARITY", False)
    s = score_draft_editorial(GOOD, _token(), 0.5,
                              published_texts=[GOOD])
    assert s.hard_reject is None
    assert s.novelty == 0.0  # novelty still prices it in


def test_editorial_validate_failure_is_none():
    assert score_draft_editorial("", _token(), 0.5) is None
    assert score_draft_editorial("short", _token(), 0.5) is None


# --------------------------------------------------- pool wiring
def _pool_setup(tmp_path, monkeypatch, drafts):
    audit = []
    monkeypatch.setattr(orch.audit_logger, "info",
                        lambda msg: audit.append(msg))
    monkeypatch.setattr(orch, "can_post", lambda: True)
    monkeypatch.setattr(orch, "DRAFT_POOL_SIZE", 5)
    monkeypatch.setattr(orch, "SCHEDULE_BUFFER_MAX", 3)
    candidates = [(d.token, "GAINERS", {"scores": {}, "total": 0.8},
                   "hook") for d in drafts]
    monkeypatch.setattr(orch, "_collect_candidates",
                        lambda worker_id, pool_size: candidates)
    by_symbol = {d.token["symbol"]: d for d in drafts}
    monkeypatch.setattr(
        orch, "prepare_draft",
        lambda token, cat, scores, **kw: by_symbol[token["symbol"]])
    monkeypatch.setattr(orch, "get_memory", lambda symbol: None)
    monkeypatch.setattr(orch, "draw_reaction",
                        lambda token, mem=None: ("smug", "SMUG"))
    monkeypatch.setattr(orch, "format_memory_block", lambda *a: "")
    monkeypatch.setattr(orch, "get_format_counts",
                        lambda: {"image": 0, "longform": 0})
    monkeypatch.setattr(orch, "recent_devices", lambda limit=20: [])
    monkeypatch.setattr(orch, "recent_published",
                        lambda fmt=None, limit=20: [])
    scheduled = []
    monkeypatch.setattr(
        orch, "_schedule_winner",
        lambda worker_id, draft, hook, queue:
            scheduled.append(draft.token["symbol"]) or True)
    queue = ScheduledPostQueue(db_path=str(tmp_path / "sq.db"))
    return audit, scheduled, queue


def _draft(symbol, content, angle="contrarian"):
    return orch.Draft(content=content, fmt="short", title=None,
                      token=_token(symbol=symbol), category="GAINERS",
                      scores={}, total_score=0.8,
                      reaction="smug", rebuild_angle=angle)


def test_pool_editorial_hard_reject_excluded(tmp_path, monkeypatch):
    monkeypatch.setattr(orch, "REBUILD_SCORING", True)
    monkeypatch.setattr(orch, "REBUILD_SIMILARITY", True)
    monkeypatch.setattr(orch, "ABSTAIN_THRESHOLD", 10.0)
    restated = _draft(
        "REST",
        "$REST rose +4.2% to $1.35. Volume printed 3.2x. "
        "The session closed at the recorded level for the day.")
    good = _draft("NOVA", GOOD)
    audit, scheduled, queue = _pool_setup(
        tmp_path, monkeypatch, [restated, good])
    assert orch.run_pool_round(1, queue)
    assert scheduled == ["NOVA"]
    assert any(a.startswith("DRAFT_REJECTED|REST|")
               and a.endswith("|restatement") for a in audit)
    assert any(a.startswith("DRAFT_SCORED|NOVA|")
               and "novelty=" in a for a in audit)


def test_pool_similarity_only_legacy_scoring(tmp_path, monkeypatch):
    # SIMILARITY on, SCORING off: legacy components in the log,
    # similarity hard reject still applies.
    monkeypatch.setattr(orch, "REBUILD_SCORING", False)
    monkeypatch.setattr(orch, "REBUILD_SIMILARITY", True)
    monkeypatch.setattr(orch, "ABSTAIN_THRESHOLD", 10.0)
    twin = _draft("TWIN", GOOD.replace("$NOVA", "$TWIN"))
    good = _draft("NOVA", _post(
        "drifted sideways through the afternoon while buyers "
        "waited for a reason that never arrived at the close."))
    audit, scheduled, queue = _pool_setup(
        tmp_path, monkeypatch, [twin, good])
    monkeypatch.setattr(
        orch, "recent_published",
        lambda fmt=None, limit=20: (
            [{"text": GOOD, "format": "short"}]
            if fmt == "short" else []))
    assert orch.run_pool_round(1, queue)
    assert scheduled == ["NOVA"]
    assert any(a.startswith("DRAFT_REJECTED|TWIN|")
               and "|similarity:" in a for a in audit)
    assert any(a.startswith("DRAFT_SCORED|NOVA|")
               and "fresh=" in a for a in audit)
