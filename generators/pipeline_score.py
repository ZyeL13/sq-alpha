"""Pipeline score (audit §6.1) — objective, code-computed only.

What it measures: whether the machine can produce a valid article at
all, and how much it costs. Computed from audit-log lines / run
records — no human judgement. The editorial score (§6.2) is a judged
rubric and is deliberately NOT implemented here.

Log shapes parsed (audit §3.6, additive fields):

    VALIDATION_FAILED_LONGFORM|{sym}|{cat}|reason={r}|attempt={n}
        [|failures={k}|failure_list={r1}@{g1}:{f1};{r2}@{g2}:{f2}]
    REPAIR_REQUESTED|{sym}|{cat}|round={k}|fields={f1},{f2}
        |reasons={r1};{r2}
    REPAIR_ROUND|{sym}|{cat}|round={k}|result=pass|fail|fields=...
        |new_failures={...}|remaining={...}
    REJECTED_LONGFORM|{sym}|{cat}|reason={r}|gate={g}
        [|failures={k}|failure_list={...}]
    GENERATED_LONGFORM|{sym}|{cat}|{n}_chars
    HARVESTED|{sym}|{cat}|missing={key}|from_key={garbage[:60]}
    REPAIR_FAILED|{sym}|{cat}|reason={cause}|fields={...}|round={k}

The old shape (no `failures=`/`failure_list=`) is accepted too: the
single `reason=` is kept with an unknown gate/field.

Grouping assumption (documented, kept simple): log lines for one
(symbol, category) key belong to one attempt sequence, in log order,
until a terminal GENERATED_LONGFORM / REJECTED_LONGFORM line; a new
sequence for the same key starts after the terminal line, or when a
`attempt=1` line arrives while a sequence is still open (log
truncated mid-sequence, or a new run appended). Interleaved lines
for different keys are fine; two concurrent runs for the SAME key
interleaved in one log would be mis-grouped — the audit log is
written by one sequential pipeline, so this does not occur in
practice.

The scorer is pure: functions over lines/records, no file I/O in
the core. `load_log_lines` / `main` are the small read/CLI helpers.
The audit log carries no tokens, so cost is an optional per-article
mapping argument (default: calls only, cost None) — token numbers
are never invented.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import dataclass, field as _field

SECTION_KEYS = ("opening", "development", "hidden_context",
                "conflict", "unwritten")

# Failures the loop fixes in code, never with an LLM call (§3.3):
# a GENERATED line right after such a failure list means the pass
# happened in the SAME round, not on a further call.
DETERMINISTIC_FAILURES = {"stance_mismatch",
                          "article_missing_field:stance"}

# A failure tuple: (reason, gate, field); gate/field are None when
# the log line did not carry them (old shape).
Failure = tuple[str, "str | None", "str | None"]


def parse_failure_list(text):
    """Parse a §3.6 `failure_list=` value ('r@g:f;r@g:f') into a
    list of (reason, gate, field) tuples. A 'none' field renders as
    None. Empty text yields []."""
    if not text:
        return []
    out = []
    for item in text.split(";"):
        item = item.strip()
        if not item:
            continue
        reason, _, tail = item.rpartition("@")
        if not _:
            # No '@' — a bare reason with no gate/field.
            out.append((item, None, None))
            continue
        gate, _, field = tail.partition(":")
        out.append((reason, gate or None,
                    None if field in ("", "none") else field))
    return out


def format_failure_list(failures):
    """The §3.6 audit-log form of a failure list (inverse of
    parse_failure_list); used to build synthetic log lines."""
    return ";".join(
        f"{reason}@{gate}:{field if field is not None else 'none'}"
        for reason, gate, field in failures)


@dataclass
class AttemptRecord:
    """One LLM call's validation outcome. `failures` is the final
    failure list for the attempt (the last VALIDATION_FAILED line
    with this attempt number wins — a harvest / deterministic fix
    re-validates in the same round and re-logs); None means the log
    line carried no failure list (old shape) and only `first_reason`
    is known. `harvested` marks a HARVESTED line for this attempt.
    """
    attempt: int
    failures: "list[Failure] | None"
    first_reason: "str | None" = None
    harvested: bool = False

    @property
    def structural_break(self):
        """A reply missing a section key or carrying an unexpected
        key (§6.1): a section `article_missing_field` failure, or a
        harvest (which by construction means exactly one unexpected
        key held the missing section)."""
        if self.harvested:
            return True
        if not self.failures:
            return False
        return any(reason.startswith("article_missing_field:")
                   and reason.split(":", 1)[1] in SECTION_KEYS
                   for reason, _gate, _field in self.failures)


@dataclass
class RepairRoundRecord:
    round: int  # 0-based round_no; attempt == round + 1
    result: str  # "pass" | "fail"
    fields: tuple[str, ...] = ()
    new_failures: list[Failure] = _field(default_factory=list)
    remaining: list[Failure] = _field(default_factory=list)


@dataclass
class ArticleRecord:
    """One article attempt sequence: 1 full generation + up to 2
    repair rounds. `index` counts sequences for the same
    (symbol, category) key in log order (0-based)."""
    symbol: str
    category: str
    index: int
    attempts: dict[int, AttemptRecord] = _field(default_factory=dict)
    repair_rounds: list[RepairRoundRecord] = _field(default_factory=list)
    terminal: "str | None" = None  # "generated" | "rejected" | None
    calls: "int | None" = None
    calls_known: bool = False
    # Event ordering inside the sequence (private bookkeeping for
    # the call estimate): the last HARVESTED line's event number,
    # and the last REPAIR_REQUESTED / REPAIR_ROUND line's.
    _event_no: int = 0
    _harvested_event: "int | None" = None
    _last_repair_event: "int | None" = None
    _requested_round: "int | None" = None
    _repair_failed_round: "int | None" = None

    @property
    def key(self):
        return (self.symbol, self.category, self.index)

    @property
    def passed(self):
        return self.terminal == "generated"

    @property
    def passed_attempt1(self):
        """Passed on the first full generation: generated, and no
        attempt ever failed validation."""
        return self.passed and not self.attempts

    @property
    def passed_with_repair(self):
        """Passed after at least one failed attempt."""
        return self.passed and bool(self.attempts)


def _split_fields(line):
    """Split an audit-log line into (event, {key: value}); a bare
    field (old REJECTED_LONGFORM's positional reason) is kept under
    the key '_bare'. Only fields after symbol/category (parts[3:])
    are parsed — the symbol and category themselves carry no '='."""
    parts = line.rstrip("\n").split("|")
    event = parts[0]
    fields = {}
    for part in parts[3:]:
        if "=" in part:
            key, _, value = part.partition("=")
            fields[key] = value
        else:
            fields.setdefault("_bare", part)
    return event, fields


def _failures_from_fields(fields):
    """The failure list a line carries, or None (old shape)."""
    if "failure_list" in fields:
        return parse_failure_list(fields["failure_list"])
    return None


def parse_log_lines(lines):
    """Parse audit-log lines into per-article records, in log order
    (see the module docstring for the grouping assumption). Lines
    that are not recognised audit events are ignored."""
    records = []
    open_seq = {}  # (symbol, category) -> ArticleRecord
    seq_count = Counter()

    def new_sequence(symbol, category):
        idx = seq_count[(symbol, category)]
        seq_count[(symbol, category)] += 1
        rec = ArticleRecord(symbol=symbol, category=category, index=idx)
        records.append(rec)
        open_seq[(symbol, category)] = rec
        return rec

    def close_sequence(rec):
        open_seq.pop((rec.symbol, rec.category), None)

    for line in lines:
        if not line.strip():
            continue
        event, f = _split_fields(line)
        if event not in ("VALIDATION_FAILED_LONGFORM", "REPAIR_REQUESTED",
                         "REPAIR_ROUND", "REJECTED_LONGFORM",
                         "GENERATED_LONGFORM", "HARVESTED",
                         "REPAIR_FAILED"):
            continue
        # symbol/category are the 2nd/3rd pipe fields.
        parts = line.rstrip("\n").split("|")
        if len(parts) < 3:
            continue
        symbol, category = parts[1], parts[2]
        key = (symbol, category)
        rec = open_seq.get(key)

        if event == "VALIDATION_FAILED_LONGFORM":
            try:
                attempt = int(f.get("attempt", "1"))
            except ValueError:
                attempt = 1
            if rec is None or (attempt == 1 and rec.attempts):
                # Fresh sequence: no open one, or a new attempt-1
                # while the previous sequence never terminated.
                if rec is not None:
                    close_sequence(rec)
                rec = new_sequence(symbol, category)
            failures = _failures_from_fields(f)
            if failures is None and f.get("reason"):
                failures = [(f["reason"], None, None)]
            # Last line per attempt wins (harvest / deterministic
            # re-validation re-logs the same attempt number); a
            # harvest flag on the attempt survives the re-log.
            prev = rec.attempts.get(attempt)
            rec.attempts[attempt] = AttemptRecord(
                attempt=attempt, failures=failures,
                first_reason=f.get("reason"),
                harvested=prev.harvested if prev else False)
        elif event == "HARVESTED":
            if rec is None:
                rec = new_sequence(symbol, category)
            rec._event_no += 1
            rec._harvested_event = rec._event_no
            if rec.attempts:
                latest = rec.attempts[max(rec.attempts)]
                latest.harvested = True
        elif event == "REPAIR_REQUESTED":
            if rec is None:
                rec = new_sequence(symbol, category)
            rec._event_no += 1
            rec._last_repair_event = rec._event_no
            try:
                rec._requested_round = int(f.get("round", "0"))
            except ValueError:
                rec._requested_round = 0
        elif event == "REPAIR_ROUND":
            if rec is None:
                rec = new_sequence(symbol, category)
            rec._event_no += 1
            rec._last_repair_event = rec._event_no
            try:
                rnd = int(f.get("round", "0"))
            except ValueError:
                rnd = 0
            rec.repair_rounds.append(RepairRoundRecord(
                round=rnd, result=f.get("result", ""),
                fields=tuple(x for x in f.get("fields", "").split(",")
                             if x),
                new_failures=parse_failure_list(
                    f.get("new_failures", "")),
                remaining=parse_failure_list(f.get("remaining", ""))))
        elif event == "REPAIR_FAILED":
            if rec is None:
                rec = new_sequence(symbol, category)
            try:
                rec._repair_failed_round = int(f.get("round", "0"))
            except ValueError:
                rec._repair_failed_round = 0
        elif event == "GENERATED_LONGFORM":
            if rec is None:
                rec = new_sequence(symbol, category)
            rec.terminal = "generated"
            _finalise_calls(rec)
            close_sequence(rec)
        elif event == "REJECTED_LONGFORM":
            if rec is None:
                rec = new_sequence(symbol, category)
            rec.terminal = "rejected"
            # Old shape: the REJECTED line carries the gate the
            # VALIDATION_FAILED line lacked — enrich a matching
            # single-failure attempt record with it.
            reason = f.get("reason") or f.get("_bare")
            gate = f.get("gate")
            if (reason and gate and rec.attempts
                    and _failures_from_fields(f) is None):
                latest = rec.attempts[max(rec.attempts)]
                if (latest.failures
                        and len(latest.failures) == 1
                        and latest.failures[0][0] == reason
                        and latest.failures[0][1] is None):
                    latest.failures = [(reason, gate, None)]
            _finalise_calls(rec)
            close_sequence(rec)

    for rec in records:
        if rec.calls is None:
            _finalise_calls(rec)
    return records


def _call_markers(rec):
    """Attempt numbers that consumed an LLM call: every failed
    validation attempt, every requested / run / failed repair round
    (round k is 0-based; attempt == k + 1)."""
    markers = set(rec.attempts)
    for attr in ("_requested_round", "_repair_failed_round"):
        rnd = getattr(rec, attr, None)
        if rnd is not None:
            markers.add(rnd + 1)
    for rr in rec.repair_rounds:
        markers.add(rr.round + 1)
    return markers


def _finalise_calls(rec):
    """Estimate LLM calls for one sequence. A passing call after a
    failed attempt is a further call — unless the pass happened in
    the same round (harvest, or a deterministic stance fix), or the
    passing repair round already logged its own REPAIR_ROUND line.
    Unterminated sequences (log truncated) get a lower bound and
    calls_known=False."""
    markers = _call_markers(rec)
    if rec.terminal == "generated":
        if not markers:
            rec.calls, rec.calls_known = 1, True
        elif any(rr.result == "pass" for rr in rec.repair_rounds):
            # The passing repair round logged its own line.
            rec.calls, rec.calls_known = max(markers), True
        elif (rec._harvested_event is not None
              and (rec._last_repair_event is None
                   or rec._harvested_event > rec._last_repair_event)):
            # Harvested in this round and no repair was requested
            # after it: the pass happened on the harvested article,
            # same call.
            rec.calls, rec.calls_known = max(markers), True
        elif (rec.attempts
              and (last := rec.attempts[max(rec.attempts)]).failures
              and all(r in DETERMINISTIC_FAILURES
                      for r, _g, _f in last.failures)):
            # Stance-only failures are fixed in code; the pass
            # happened on the same call.
            rec.calls, rec.calls_known = max(markers), True
        else:
            rec.calls, rec.calls_known = max(markers) + 1, True
    elif rec.terminal == "rejected":
        rec.calls = max(markers) if markers else 0
        rec.calls_known = True
    else:
        rec.calls = max(markers) if markers else None
        rec.calls_known = False


def compute_pipeline_score(records, costs=None):
    """Score parsed article records (§6.1). `costs`, when given,
    maps an article key (symbol, category, index) to dollars for
    that article; without it cost is None (the audit log carries
    no tokens — cost is never invented).

    Returns a dict: attempt-1 / pass-with-repair / overall pass
    counts and rates (over all articles attempted), failure
    taxonomy by (reason, gate) split by attempt-1 vs repair
    rounds, LLM calls per article (mean + max), structural-break
    rate over replies, splice-introduced failures (REPAIR_ROUND
    new_failures), and a per-article summary.
    """
    articles = list(records)
    n = len(articles)
    attempt1 = sum(1 for r in articles if r.passed_attempt1)
    repair = sum(1 for r in articles if r.passed_with_repair)
    overall = sum(1 for r in articles if r.passed)

    taxonomy_attempt1 = Counter()
    taxonomy_repair = Counter()
    for rec in articles:
        for attempt, att in rec.attempts.items():
            bucket = (taxonomy_attempt1 if attempt == 1
                      else taxonomy_repair)
            for reason, gate, _fld in att.failures or []:
                bucket[(reason, gate)] += 1

    calls = [r.calls for r in articles if r.calls is not None]
    splice_introduced = Counter()
    for rec in articles:
        for rr in rec.repair_rounds:
            for reason, gate, _fld in rr.new_failures:
                splice_introduced[(reason, gate)] += 1

    total_attempts = sum(len(r.attempts) for r in articles)
    # A generated article with no failed attempts still consumed
    # one reply (attempt 1); count it as a reply too.
    total_replies = total_attempts + sum(
        1 for r in articles if r.passed and not r.attempts)
    breaks = sum(1 for r in articles for att in r.attempts.values()
                 if att.structural_break)

    cost_total = cost_mean = None
    if costs is not None:
        priced = [costs[r.key] for r in articles if r.key in costs]
        if priced:
            cost_total = round(sum(priced), 6)
            cost_mean = round(sum(priced) / len(priced), 6)

    def rate(count):
        return round(count / n, 4) if n else None

    return {
        "articles": n,
        "attempt1_pass": attempt1,
        "attempt1_pass_rate": rate(attempt1),
        "repair_pass": repair,
        "repair_pass_rate": rate(repair),
        "overall_pass": overall,
        "overall_pass_rate": rate(overall),
        "taxonomy_attempt1": dict(taxonomy_attempt1),
        "taxonomy_repair": dict(taxonomy_repair),
        "calls_mean": (round(sum(calls) / len(calls), 2)
                       if calls else None),
        "calls_max": max(calls) if calls else None,
        "calls_known_articles": len(calls),
        "structural_breaks": breaks,
        "structural_break_replies": total_replies,
        "structural_break_rate": (round(breaks / total_replies, 4)
                                  if total_replies else None),
        "splice_introduced": dict(splice_introduced),
        "cost_total_usd": cost_total,
        "cost_mean_usd": cost_mean,
        "per_article": [
            {"symbol": r.symbol, "category": r.category,
             "index": r.index, "terminal": r.terminal,
             "calls": r.calls, "calls_known": r.calls_known,
             "attempt1_pass": r.passed_attempt1,
             "repair_pass": r.passed_with_repair}
            for r in articles
        ],
    }


def load_log_lines(path):
    """Read helper: audit-log lines from a file (core stays pure)."""
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines()


def score_log_file(path, costs=None):
    """Parse an audit-log file and score it."""
    return compute_pipeline_score(parse_log_lines(load_log_lines(path)),
                                  costs=costs)


def main(argv=None):
    """CLI: score an audit-log file, print the score as JSON."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: python -m generators.pipeline_score <audit-log>",
              file=sys.stderr)
        return 2
    score = score_log_file(argv[0])
    print(json.dumps(score, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
