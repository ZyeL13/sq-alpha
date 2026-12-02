"""Per-post CSV log (step 1): one row per scheduled post, written at
schedule time, model/provider from llm.last_call_meta (never
hardcoded). No network, no LLM.
"""
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import llm
import schedulers.orchestrator as orch
import storage.posts_csv as posts_csv
from storage.scheduled_post_queue import ScheduledPostQueue


def test_append_post_row_writes_header_once(tmp_path):
    path = str(tmp_path / "posts.csv")
    posts_csv.append_post_row(
        symbol="AAA", angle="smug", card_type="none", word_count=42,
        model="gpt-6-luna", provider="coarena_luna",
        prompt_version="json-v1", csv_path=path)
    posts_csv.append_post_row(
        symbol="BBB", angle="question", card_type="volume_spike",
        word_count=55, model="openai/gpt-oss-120b", provider="groq",
        prompt_version="json-v1", csv_path=path)
    with open(path) as f:
        rows = list(csv.reader(f))
    assert rows[0] == posts_csv.COLUMNS
    assert len(rows) == 3  # header + 2 rows, header written once
    assert rows[1][1] == "AAA"
    assert rows[1][2] == "smug"
    assert rows[1][4] == "42"
    assert rows[1][5] == "gpt-6-luna"
    assert rows[1][6] == "coarena_luna"
    assert rows[1][7] == "json-v1"
    assert rows[1][8] == "" and rows[1][9] == ""  # views/replies blank
    assert rows[2][1] == "BBB"


def test_schedule_winner_writes_csv_row_from_last_call_meta(
        tmp_path, monkeypatch):
    queue = ScheduledPostQueue(db_path=str(tmp_path / "sq.db"))
    monkeypatch.setattr(posts_csv, "POSTS_CSV_PATH",
                        str(tmp_path / "posts.csv"))
    monkeypatch.setattr(orch, "get_post_delay", lambda: 4800)
    monkeypatch.setattr(orch, "record_reaction_used", lambda name: None)
    monkeypatch.setattr(orch, "advance_variant", lambda name: None)
    monkeypatch.setattr(orch, "record_memory", lambda *a: None)
    monkeypatch.setattr(orch, "mark_posted", lambda *a, **k: None)
    monkeypatch.setattr(orch, "mark_news_used", lambda *a: None)
    monkeypatch.setattr(llm, "last_call_meta", {
        "provider": "coarena_luna", "model": "gpt-6-luna", "usage": {}})

    content = ("$AAA jumped +4.2% to $1.35 as volume ran 3.2x the 7-day "
               "average and the move held into the close.")
    draft = orch.Draft(content=content, fmt="short", title=None,
                       token={"symbol": "AAA"}, category="GAINERS",
                       scores={}, total_score=0.8, reaction="smug",
                       angle="smug")
    assert orch._schedule_winner(1, draft, "default", queue) is True
    assert queue.get_post_count() == 1
    with open(str(tmp_path / "posts.csv")) as f:
        rows = list(csv.reader(f))
    assert len(rows) == 2
    row = dict(zip(posts_csv.COLUMNS, rows[1]))
    assert row["symbol"] == "AAA"
    assert row["angle"] == "smug"
    assert row["card_type"] == "none"
    assert row["word_count"] == str(len(content.split()))
    assert row["model"] == "gpt-6-luna"
    assert row["provider"] == "coarena_luna"  # from last_call_meta, not hardcoded
    assert row["prompt_version"] == "json-v1"
    assert row["views_1h"] == "" and row["replies_1h"] == ""
    # Experiment columns (spec §7): appended at the end, blank by
    # default at write time; format defaults to "short".
    assert row["format"] == "short"
    assert row["mode"] == "" and row["hypothesis"] == ""
    assert row["variable_tested"] == ""
    assert row["views_6h"] == "" and row["age_h"] == ""
    assert row["replies_24h"] == ""


def test_schedule_winner_longform_csv_row(tmp_path, monkeypatch):
    import schedulers.banner as banner
    from schedulers.snapshot import CardSnapshot

    queue = ScheduledPostQueue(db_path=str(tmp_path / "sq.db"))
    monkeypatch.setattr(posts_csv, "POSTS_CSV_PATH",
                        str(tmp_path / "posts.csv"))
    monkeypatch.setattr(orch, "get_post_delay", lambda: 4800)
    monkeypatch.setattr(orch, "record_reaction_used", lambda name: None)
    monkeypatch.setattr(orch, "advance_variant", lambda name: None)
    monkeypatch.setattr(orch, "record_memory", lambda *a: None)
    monkeypatch.setattr(orch, "mark_posted", lambda *a, **k: None)
    monkeypatch.setattr(orch, "mark_news_used", lambda *a: None)
    # Rendering test opts into visuals (default off since PIL retirement).
    monkeypatch.setattr(orch, "VISUALS_ENABLED", True)
    monkeypatch.setattr(orch._banner, "select_banner_style",
                        lambda pack, article: "B")

    def _fake_render(*a, **k):
        banner.LAST_BANNER_STYLE.clear()
        banner.LAST_BANNER_STYLE.update({"style": "B"})
        return str(tmp_path / "banner.png")

    monkeypatch.setattr(orch._banner, "render_article_banner", _fake_render)
    monkeypatch.setattr(llm, "last_call_meta", {
        "provider": "coarena_luna", "model": "gpt-6-luna", "usage": {}})

    token = {"symbol": "PYR", "price": 0.021,
             "price_change_percent": -48.8, "volume_24h": 500_000,
             "high_24h": 0.047, "low_24h": 0.019,
             "btc_change_24h": -1.7, "timestamp": 1794634800}
    snapshot = CardSnapshot(token=dict(token),
                            closes=[0.0408 + i * -0.0008 for i in range(24)],
                            volume_7d_avg=833333.33, btc_change=-1.7)
    article = {"headline": "PYR COLLAPSES 48.8% WITH NO EXPLANATION",
               "deck": "Half the value gone in a day.",
               "stance": "BEARISH"}
    pack = {"facts": {"symbol": "PYR", "change_24h": -48.8},
            "stance": "BEARISH", "angle": "anomaly", "catalyst": None,
            "missing": {"fillable": [], "unavailable": []}}
    body = "THESIS\n\n$PYR collapsed 48.8% to $0.0210. " + "More. " * 100
    draft = orch.Draft(content=body, fmt="longform", title="PYR Halves",
                       token=token, category="LOSERS", scores={},
                       total_score=0.8, snapshot=snapshot,
                       article_json=article, research_pack=pack)
    assert orch._schedule_winner(1, draft, "default", queue) is True
    assert queue.get_post_count() == 1
    with open(str(tmp_path / "posts.csv")) as f:
        rows = list(csv.reader(f))
    assert len(rows) == 2
    row = dict(zip(posts_csv.COLUMNS, rows[1]))
    assert row["symbol"] == "PYR"
    assert row["format"] == "longform"
    assert row["prompt_version"] == "article-v2"
    assert row["card_type"] == "banner:B"
    assert row["mode"] == "" and row["hypothesis"] == ""
    assert row["variable_tested"] == ""
    path = str(tmp_path / "posts.csv")
    posts_csv.append_post_row(
        symbol="PYR", angle="", card_type="banner:B", word_count=583,
        model="gpt-6-luna", provider="coarena_luna",
        prompt_version="article-v1", csv_path=path, format="longform")
    with open(path) as f:
        rows = list(csv.reader(f))
    # rows[2] is the row append_post_row just wrote (rows[1] is the
    # scheduler row above): the writer echoes the version it is
    # passed verbatim, it does not stamp the current config.
    row = dict(zip(posts_csv.COLUMNS, rows[2]))
    assert row["format"] == "longform"
    assert row["prompt_version"] == "article-v1"
    assert row["card_type"] == "banner:B"


def _write_old_header_csv(path):
    """A posts.csv with the OLD 10-column header: one plain 10-field
    row and two 17-field experiment rows carrying the values
    positionally (the live VPS file's shape). Returns the rows as
    written, for byte-level comparison after migration."""
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(posts_csv.COLUMNS[:10])  # old header
        plain = ["2026-11-27 19:41:25", "HBAR", "smug", "none", "81",
                 "gpt-6-luna", "coarena_luna", "json-v1", "", ""]
        writer.writerow(plain)
        rows = [plain]
        for symbol, fmt in (("TFUEL", "image"), ("SOPH", "short")):
            row = [""] * len(posts_csv.COLUMNS)
            row[0] = "2026-11-28 08:02:05"
            row[1] = symbol
            row[2] = "smug" if symbol == "TFUEL" else "disbelief"
            row[3] = "volume_spike" if symbol == "TFUEL" else "none"
            row[4] = "73" if symbol == "TFUEL" else "60"
            row[5] = "gpt-6-luna"
            row[6] = "coarena_luna"
            row[7] = "json-v1"
            row[10] = fmt
            row[11] = "deep-signal"
            row[12] = "new long-form + specific question earns replies"
            row[13] = "format=Deep Signal"
            writer.writerow(row)
            rows.append(row)
    return rows


def test_append_post_row_migrates_old_header(tmp_path):
    path = str(tmp_path / "posts.csv")
    original = _write_old_header_csv(path)
    posts_csv.append_post_row(
        symbol="NEW", angle="smug", card_type="none", word_count=42,
        model="gpt-6-luna", provider="coarena_luna",
        prompt_version="json-v1", csv_path=path, mode="pulse")
    # A backup of the pre-migration file sits next to it.
    backups = [p for p in os.listdir(tmp_path)
               if p.startswith("posts.csv.bak-")]
    assert len(backups) == 1
    with open(tmp_path / backups[0]) as f:
        assert f.readline().rstrip("\n") == ",".join(
            posts_csv.COLUMNS[:10])
    with open(path) as f:
        rows = list(csv.reader(f))
    assert rows[0] == posts_csv.COLUMNS
    assert len(rows) == 5  # header + 3 old rows + 1 new row
    # Plain old row: first 10 fields untouched, padded to 17.
    assert rows[1][:10] == original[0]
    assert len(rows[1]) == len(posts_csv.COLUMNS)
    assert rows[1][10:] == [""] * 7
    # Experiment rows: byte-identical apart from nothing — they
    # already had all 17 fields, so every field is unchanged.
    assert rows[2] == original[1]
    assert rows[3] == original[2]
    # New row appended under the full header, in the right columns.
    assert rows[4][1] == "NEW" and rows[4][11] == "pulse"
    # Second append: no second migration, no second backup.
    posts_csv.append_post_row(
        symbol="NEW2", angle="", card_type="none", word_count=1,
        model="", provider="", prompt_version="json-v1", csv_path=path)
    assert len([p for p in os.listdir(tmp_path)
                if p.startswith("posts.csv.bak-")]) == 1
    with open(path) as f:
        assert len(list(csv.reader(f))) == 6


def test_migrate_header_noop_on_current_or_unknown_header(tmp_path):
    # Fresh file via append: full header, no backup created.
    path = str(tmp_path / "posts.csv")
    posts_csv.append_post_row(
        symbol="AAA", angle="", card_type="none", word_count=1,
        model="", provider="", prompt_version="json-v1", csv_path=path)
    assert os.listdir(tmp_path) == ["posts.csv"]
    migrated, backup = posts_csv.migrate_header(path)
    assert migrated is False and backup is None
    # Unknown header shape: left untouched, no backup.
    weird = str(tmp_path / "weird.csv")
    with open(weird, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["foo", "bar", "baz"])
        writer.writerow(["1", "2", "3"])
    migrated, backup = posts_csv.migrate_header(weird)
    assert migrated is False and backup is None
    with open(weird) as f:
        assert list(csv.reader(f)) == [["foo", "bar", "baz"],
                                       ["1", "2", "3"]]
    # Missing / empty file: no-op, no crash.
    assert posts_csv.migrate_header(
        str(tmp_path / "nope.csv")) == (False, None)
    empty = str(tmp_path / "empty.csv")
    open(empty, "w").close()
    assert posts_csv.migrate_header(empty) == (False, None)


def test_migrate_header_on_vps_evidence_copy(tmp_path):
    """The real live file (read-only evidence copy): 92 lines, old
    10-column header, TFUEL + SOPH experiment rows at the end.
    Skipped where the evidence copy is not present."""
    import shutil

    import pytest
    import schedulers.experiment as exp

    evidence = "/tmp/sqalpha-fix/vps-posts.csv"
    if not os.path.exists(evidence):
        pytest.skip("VPS evidence copy not present")
    path = str(tmp_path / "posts.csv")
    shutil.copyfile(evidence, path)
    with open(path) as f:
        before = list(csv.reader(f))
    assert len(before) == 92  # header + 91 rows
    assert before[0] == posts_csv.COLUMNS[:10]
    assert exp.experiment_post_count(path) == 2
    migrated, backup = posts_csv.migrate_header(path)
    assert migrated is True and backup is not None
    assert os.path.exists(backup)
    with open(path) as f:
        after = list(csv.reader(f))
    assert len(after) == 92  # no row lost or gained
    assert after[0] == posts_csv.COLUMNS
    # Every old row survives: first 10 fields identical, experiment
    # rows (already 17 fields) identical in full.
    for old, new in zip(before[1:], after[1:]):
        assert new[:10] == old[:10]
        if len(old) == len(posts_csv.COLUMNS):
            assert new == old
    assert after[-2][1] == "TFUEL" and after[-2][11] == "deep-signal"
    assert after[-1][1] == "SOPH" and after[-1][11] == "deep-signal"
    # Count still reads 2 on the migrated file.
    assert exp.experiment_post_count(path) == 2
    # And an append after migration lands under the full header.
    posts_csv.append_post_row(
        symbol="NEW", angle="", card_type="none", word_count=1,
        model="", provider="", prompt_version="json-v1", csv_path=path,
        mode="pulse")
    assert exp.experiment_post_count(path) == 3
    with open(path) as f:
        assert len(list(csv.reader(f))) == 93
