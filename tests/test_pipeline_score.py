# tests/test_pipeline_score.py — pipeline score (audit §6.1).
"""Objective, code-computed pipeline scoring from audit-log lines:
parsing old + new log shapes, the PYR-example failure list from
audit §3.6, rates on a synthetic log, structural-break rate, and
the failure taxonomy split by attempt (attempt-1 vs repair rounds).
The editorial score (§6.2) is a judged rubric and is NOT
implemented — there is nothing to test for it here.
"""
from generators.pipeline_score import (
    compute_pipeline_score,
    format_failure_list,
    parse_failure_list,
    parse_log_lines,
)

# Audit §3.6, verbatim: PYR under the new design, had it still
# failed after round 2.
PYR_LOG = [
    "VALIDATION_FAILED_LONGFORM|PYR|LOSERS|reason=mechanical_opening"
    "|attempt=1|failures=3|failure_list=mechanical_opening@1:opening;"
    "weighing_language:the cautious reading@1:conflict;"
    "headline_all_caps@5:headline",
    "REPAIR_REQUESTED|PYR|LOSERS|round=1"
    "|fields=opening,conflict,headline"
    "|reasons=mechanical_opening;"
    "weighing_language:the cautious reading;headline_all_caps",
    "REPAIR_ROUND|PYR|LOSERS|round=1|result=fail"
    "|fields=opening,conflict,headline"
    "|new_failures=section_repetition:development:conflict@1:conflict"
    "|remaining=section_repetition:development:conflict@1:conflict",
    "REJECTED_LONGFORM|PYR|LOSERS|failures=1"
    "|failure_list=section_repetition:development:conflict@1:conflict",
]

PYR_FAILURES = [
    ("mechanical_opening", "1", "opening"),
    ("weighing_language:the cautious reading", "1", "conflict"),
    ("headline_all_caps", "5", "headline"),
]


def test_parse_failure_list_pyr_example():
    """Audit §3.6's PYR failure_list parses to the 3-tuple list."""
    assert parse_failure_list(
        "mechanical_opening@1:opening;"
        "weighing_language:the cautious reading@1:conflict;"
        "headline_all_caps@5:headline") == PYR_FAILURES


def test_format_parse_roundtrip():
    assert parse_failure_list(format_failure_list(PYR_FAILURES)) \
        == PYR_FAILURES
    assert parse_failure_list("") == []
    assert parse_failure_list("json_invalid@6b:none") == [
        ("json_invalid", "6b", None)]
    # A bare reason with no '@' keeps an unknown gate/field.
    assert parse_failure_list("Empty content") == [
        ("Empty content", None, None)]


def test_parse_new_shape_pyr_log():
    """The §3.6 PYR example parses: attempt-1 failures, repair
    round with a splice-introduced failure, rejection."""
    records = parse_log_lines(PYR_LOG)
    assert len(records) == 1
    rec = records[0]
    assert (rec.symbol, rec.category, rec.index) == ("PYR", "LOSERS", 0)
    assert rec.terminal == "rejected"
    assert rec.attempts[1].failures == PYR_FAILURES
    assert rec.attempts[1].first_reason == "mechanical_opening"
    assert not rec.passed
    assert rec.calls == 2  # attempt 1 + the round-1 repair call
    assert rec.calls_known
    assert len(rec.repair_rounds) == 1
    assert rec.repair_rounds[0].result == "fail"
    assert rec.repair_rounds[0].new_failures == [
        ("section_repetition:development:conflict", "1", "conflict")]


def test_parse_old_shape_lines():
    """Old shape (no failures=/failure_list=) is accepted: the
    single reason is kept, the gate unknown on the validation line
    and enriched from the REJECTED line's gate=."""
    lines = [
        "VALIDATION_FAILED_LONGFORM|DJTB|GAINERS|reason=Empty content"
        "|attempt=1",
        "REJECTED_LONGFORM|DJTB|GAINERS|Empty content|gate=6b",
    ]
    records = parse_log_lines(lines)
    assert len(records) == 1
    rec = records[0]
    assert rec.terminal == "rejected"
    assert rec.attempts[1].failures == [("Empty content", "6b", None)]
    assert rec.calls == 1


def test_parse_attempt1_pass_and_grouping():
    """A GENERATED line with no prior failure is an attempt-1 pass;
    two sequences for the same key group separately, in order."""
    lines = [
        "GENERATED_LONGFORM|ENA|GAINERS|3200_chars",
        "VALIDATION_FAILED_LONGFORM|ENA|GAINERS|reason=mechanical_opening"
        "|attempt=1|failures=1"
        "|failure_list=mechanical_opening@1:opening",
        "REJECTED_LONGFORM|ENA|GAINERS|reason=mechanical_opening"
        "|gate=1|failures=1|failure_list=mechanical_opening@1:opening",
    ]
    records = parse_log_lines(lines)
    assert len(records) == 2
    first, second = records
    assert first.index == 0 and second.index == 1
    assert first.passed_attempt1 and first.calls == 1
    assert not second.passed and second.calls == 1
    # Unrelated lines are ignored.
    assert parse_log_lines(["Pipeline started at 2026-12-02",
                            "GENERATED_LONGFORM|X|Y|1_chars"])[
        0].passed_attempt1


def test_harvest_pass_costs_one_call():
    """§3.8: a harvest that re-validates clean passes on the SAME
    call — the second VALIDATION_FAILED (same attempt) must not
    count as another call."""
    lines = [
        "VALIDATION_FAILED_LONGFORM|DJTB|GAINERS"
        "|reason=article_missing_field:unwritten|attempt=1"
        "|failures=6|failure_list="
        "article_missing_field:unwritten@6b:unwritten;"
        "mechanical_opening@1:opening;headline_all_caps@5:headline;"
        "hidden_context_adds_no_new_numbers@1:hidden_context;"
        "conflict_single_paragraph@1:conflict;"
        "missing_section:unwritten@4:unwritten",
        "HARVESTED|DJTB|GAINERS|missing=unwritten|from_key=The "
        "cautious case is about durability, not a claim that",
        "GENERATED_LONGFORM|DJTB|GAINERS|3400_chars",
    ]
    records = parse_log_lines(lines)
    assert len(records) == 1
    rec = records[0]
    assert rec.passed and rec.calls == 1
    assert rec.attempts[1].harvested
    assert rec.attempts[1].structural_break


def test_structural_break_detection():
    """A section article_missing_field failure is a structural
    break; a gate failure on a present section is not."""
    lines = [
        "VALIDATION_FAILED_LONGFORM|SNDKB|LOSERS"
        "|reason=article_missing_field:unwritten|attempt=2|failures=1"
        "|failure_list=article_missing_field:unwritten@6b:unwritten",
        "REJECTED_LONGFORM|SNDKB|LOSERS"
        "|reason=article_missing_field:unwritten|gate=6b|failures=1"
        "|failure_list=article_missing_field:unwritten@6b:unwritten",
        "VALIDATION_FAILED_LONGFORM|PYR|LOSERS"
        "|reason=mechanical_opening|attempt=1|failures=1"
        "|failure_list=mechanical_opening@1:opening",
        "REJECTED_LONGFORM|PYR|LOSERS|reason=mechanical_opening"
        "|gate=1|failures=1|failure_list=mechanical_opening@1:opening",
    ]
    records = parse_log_lines(lines)
    assert records[0].attempts[2].structural_break
    assert not records[1].attempts[1].structural_break
    score = compute_pipeline_score(records)
    assert score["structural_breaks"] == 1
    assert score["structural_break_replies"] == 2
    assert score["structural_break_rate"] == 0.5


def _synthetic_log():
    """Five articles: A passes attempt 1; B passes after 1 repair;
    C passes after 2 repairs (repair round 2 introduces a failure
    that round 2 then clears — the round-1 new failure is visible
    in the taxonomy); D rejected after 3 calls; E rejected on
    attempt 1 with a structural break."""
    lines = ["GENERATED_LONGFORM|A|GAINERS|3000_chars"]
    # B: attempt 1 fails mechanical_opening, repair round passes.
    lines += [
        "VALIDATION_FAILED_LONGFORM|B|LOSERS|reason=mechanical_opening"
        "|attempt=1|failures=1"
        "|failure_list=mechanical_opening@1:opening",
        "REPAIR_REQUESTED|B|LOSERS|round=1|fields=opening"
        "|reasons=mechanical_opening",
        "REPAIR_ROUND|B|LOSERS|round=1|result=pass|fields=opening"
        "|new_failures=|remaining=",
        "GENERATED_LONGFORM|B|LOSERS|3100_chars",
    ]
    # C: attempt 1 fails on headline; round 1 introduces a
    # repetition failure; round 2 clears it.
    lines += [
        "VALIDATION_FAILED_LONGFORM|C|GAINERS|reason=headline_all_caps"
        "|attempt=1|failures=1"
        "|failure_list=headline_all_caps@5:headline",
        "REPAIR_REQUESTED|C|GAINERS|round=1|fields=headline"
        "|reasons=headline_all_caps",
        "REPAIR_ROUND|C|GAINERS|round=1|result=fail|fields=headline"
        "|new_failures=section_repetition:development:conflict"
        "@1:conflict"
        "|remaining=section_repetition:development:conflict@1:conflict",
        "VALIDATION_FAILED_LONGFORM|C|GAINERS"
        "|reason=section_repetition:development:conflict|attempt=2"
        "|failures=1|failure_list=section_repetition:development"
        ":conflict@1:conflict",
        "REPAIR_REQUESTED|C|GAINERS|round=2|fields=conflict"
        "|reasons=section_repetition:development:conflict",
        "REPAIR_ROUND|C|GAINERS|round=2|result=pass|fields=conflict"
        "|new_failures=|remaining=",
        "GENERATED_LONGFORM|C|GAINERS|3200_chars",
    ]
    # D: fails attempt 1, both repair rounds, rejected.
    lines += [
        "VALIDATION_FAILED_LONGFORM|D|LOSERS|reason=mechanical_opening"
        "|attempt=1|failures=1"
        "|failure_list=mechanical_opening@1:opening",
        "REPAIR_REQUESTED|D|LOSERS|round=1|fields=opening"
        "|reasons=mechanical_opening",
        "REPAIR_ROUND|D|LOSERS|round=1|result=fail|fields=opening"
        "|new_failures=|remaining=mechanical_opening@1:opening",
        "VALIDATION_FAILED_LONGFORM|D|LOSERS|reason=mechanical_opening"
        "|attempt=2|failures=1"
        "|failure_list=mechanical_opening@1:opening",
        "REPAIR_REQUESTED|D|LOSERS|round=2|fields=opening"
        "|reasons=mechanical_opening",
        "REPAIR_ROUND|D|LOSERS|round=2|result=fail|fields=opening"
        "|new_failures=|remaining=mechanical_opening@1:opening",
        "VALIDATION_FAILED_LONGFORM|D|LOSERS|reason=mechanical_opening"
        "|attempt=3|failures=1"
        "|failure_list=mechanical_opening@1:opening",
        "REJECTED_LONGFORM|D|LOSERS|reason=mechanical_opening"
        "|gate=1|failures=1|failure_list=mechanical_opening@1:opening",
    ]
    # E: structural break on attempt 1, fail fast, rejected.
    lines += [
        "VALIDATION_FAILED_LONGFORM|E|LOSERS"
        "|reason=article_missing_field:unwritten|attempt=1|failures=1"
        "|failure_list=article_missing_field:unwritten@6b:unwritten",
        "REJECTED_LONGFORM|E|LOSERS"
        "|reason=article_missing_field:unwritten|gate=6b|failures=1"
        "|failure_list=article_missing_field:unwritten@6b:unwritten",
    ]
    return lines


def test_rates_on_synthetic_log():
    records = parse_log_lines(_synthetic_log())
    assert len(records) == 5
    calls = {r.symbol: r.calls for r in records}
    assert calls == {"A": 1, "B": 2, "C": 3, "D": 3, "E": 1}
    score = compute_pipeline_score(records)
    assert score["articles"] == 5
    assert score["attempt1_pass"] == 1
    assert score["attempt1_pass_rate"] == 0.2
    assert score["repair_pass"] == 2
    assert score["repair_pass_rate"] == 0.4
    assert score["overall_pass"] == 3
    assert score["overall_pass_rate"] == 0.6
    assert score["calls_mean"] == 2.0
    assert score["calls_max"] == 3
    # No cost without a mapping: never invented.
    assert score["cost_total_usd"] is None
    assert score["cost_mean_usd"] is None


def test_taxonomy_split_by_attempt():
    """Attempt-1 failures and repair-round failures are counted
    separately, so a splice-introduced failure is visible as a
    repair-round failure, not a generation failure."""
    records = parse_log_lines(_synthetic_log())
    score = compute_pipeline_score(records)
    assert score["taxonomy_attempt1"] == {
        ("mechanical_opening", "1"): 2,  # B att1, D att1
        ("headline_all_caps", "5"): 1,   # C att1
        ("article_missing_field:unwritten", "6b"): 1,  # E att1
    }
    assert score["taxonomy_repair"] == {
        # C att2 (introduced by the round-1 splice), D att2 + att3.
        ("section_repetition:development:conflict", "1"): 1,
        ("mechanical_opening", "1"): 2,
    }
    assert score["splice_introduced"] == {
        ("section_repetition:development:conflict", "1"): 1,
    }
    assert score["structural_breaks"] == 1
    assert score["structural_break_rate"] == round(1 / 8, 4)


def test_cost_mapping_optional():
    records = parse_log_lines(_synthetic_log())
    costs = {("A", "GAINERS", 0): 0.0018, ("B", "LOSERS", 0): 0.0021,
             ("C", "GAINERS", 0): 0.0023}
    score = compute_pipeline_score(records, costs=costs)
    assert score["cost_total_usd"] == 0.0062
    assert score["cost_mean_usd"] == round(0.0062 / 3, 6)
    # Articles without a cost entry are simply unpriced.
    assert score["calls_mean"] == 2.0


def test_truncated_sequence_is_lower_bound():
    """A sequence with no terminal line counts as not passed, and
    its calls are a lower bound (calls_known False)."""
    lines = [
        "VALIDATION_FAILED_LONGFORM|F|GAINERS|reason=mechanical_opening"
        "|attempt=1|failures=1"
        "|failure_list=mechanical_opening@1:opening",
        "REPAIR_REQUESTED|F|GAINERS|round=1|fields=opening"
        "|reasons=mechanical_opening",
    ]
    records = parse_log_lines(lines)
    assert len(records) == 1
    rec = records[0]
    assert rec.terminal is None and not rec.passed
    assert rec.calls == 2 and not rec.calls_known
    score = compute_pipeline_score(records)
    assert score["overall_pass_rate"] == 0.0
    assert score["calls_mean"] == 2.0


def test_empty_log_scores_none_rates():
    score = compute_pipeline_score(parse_log_lines([]))
    assert score["articles"] == 0
    assert score["attempt1_pass_rate"] is None
    assert score["overall_pass_rate"] is None
    assert score["calls_mean"] is None
    assert score["structural_break_rate"] is None
