"""Evaluate a distilled-brain variant against the real validators.

For every eval case the harness builds the same prompt the pipeline
builds (`shortpost.build_shortpost_prompt`), asks a generator callable
for a reply (the live LLM in production, a deterministic stub in
tests), inserts the ticker the same way (`insert_ticker`) and runs the
same deterministic validator (`validate_shortpost`). One attempt per
case — the harness measures first-try quality, which is exactly what
the production retry loop is expensive for.

The brain directory is switched with the existing env override
(`SQ_ALPHA_CONTENT_BRAIN_DIR`), so a candidate `distilled.md` is
exercised through the production loader without touching the repo
file.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import generators.content_brain as content_brain
import generators.shortpost as shortpost

# (user prompt, system prompt) -> raw reply body, or None on failure.
GenerateFn = Callable[[str, str], Optional[str]]


@dataclass
class CaseOutcome:
    case_id: str
    ok: bool
    reason: str
    chars: int
    words: int
    opening_key: str
    text: str

    def to_dict(self) -> dict:
        return asdict(self)


@contextmanager
def brain_at(brain_dir: str | Path):
    """Point the production loader at ``brain_dir`` for the block.

    ``brain_dir`` must contain a ``distilled.md`` (the repo's
    ``content-brain/`` does). Restores the previous override and
    reloads the loader on exit so later code never sees the variant.
    """
    key = "SQ_ALPHA_CONTENT_BRAIN_DIR"
    previous = os.environ.get(key)
    os.environ[key] = str(brain_dir)
    content_brain.reload_brain()
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = previous
        content_brain.reload_brain()


def prompt_for_case(case: dict[str, Any]) -> str:
    """The production short-post prompt for one eval case."""
    return shortpost.build_shortpost_prompt(
        case["token"], case.get("snapshot"),
        category=case["category"], angle=case.get("angle"))


def evaluate_case(case: dict[str, Any],
                  generate_fn: GenerateFn) -> CaseOutcome:
    """Run one case: prompt -> reply -> ticker -> real validator.

    The caller is expected to be inside ``brain_at(...)`` so the
    prompt carries the brain being evaluated.
    """
    case_id = case["id"]
    symbol = case["token"]["symbol"]
    prompt = prompt_for_case(case)
    raw = generate_fn(prompt, shortpost.SHORTPOST_SYSTEM_PROMPT)
    if not raw or not isinstance(raw, str) or not raw.strip():
        return CaseOutcome(case_id, False, "empty_reply", 0, 0, "", "")
    candidate = shortpost.insert_ticker(raw.strip(), symbol)
    ok, result = shortpost.validate_shortpost(
        candidate, symbol, case["token"], None,
        case.get("snapshot"), used=None, angle=case.get("angle"))
    text = result if ok else candidate
    body = re.sub(rf"^\${re.escape(symbol)}[: ]\s*", "", text,
                  count=1, flags=re.IGNORECASE)
    return CaseOutcome(
        case_id=case_id,
        ok=bool(ok),
        reason="" if ok else str(result),
        chars=len(text),
        words=len(body.split()),
        opening_key=shortpost.opening_key(text) or "",
        text=text,
    )


def summarize(outcomes: list[CaseOutcome]) -> dict[str, Any]:
    """Aggregate outcomes into the metric vector used for ranking."""
    total = len(outcomes)
    passed = sum(1 for o in outcomes if o.ok)
    reasons = Counter(o.reason.split(":")[0] for o in outcomes
                      if not o.ok and o.reason)
    openings = [o.opening_key for o in outcomes if o.ok and o.opening_key]
    return {
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "failure_reasons": dict(reasons.most_common()),
        "mean_chars": round(sum(o.chars for o in outcomes) / total, 1)
        if total else 0.0,
        "mean_words": round(sum(o.words for o in outcomes) / total, 1)
        if total else 0.0,
        "unique_openings": len(set(openings)),
        "opening_reuse": len(openings) - len(set(openings)),
        "cases": [o.to_dict() for o in outcomes],
    }


def evaluate_brain(cases: list[dict[str, Any]],
                   generate_fn: GenerateFn,
                   brain_dir: str | Path,
                   samples: int = 1) -> dict[str, Any]:
    """Evaluate one brain directory over every case.

    ``samples`` > 1 runs each case several times (temperature 0.75
    is noisy) and aggregates attempt-level pass rate — use 2-3 for a
    live comparison, 1 for the deterministic stub.
    """
    outcomes: list[CaseOutcome] = []
    with brain_at(brain_dir):
        for case in cases:
            for _ in range(max(1, samples)):
                outcomes.append(evaluate_case(case, generate_fn))
    return summarize(outcomes)


def compare(baseline: dict[str, Any], variant: dict[str, Any],
            judge: Optional[dict[str, int]] = None) -> dict[str, Any]:
    """Decide whether the variant is a strict improvement.

    Order of precedence (GEPA-style hard-first ranking):
      1. validator pass rate (the gate is the persona),
      2. blind pairwise judge wins (voice/rubric quality),
      3. opening diversity (no new template collapse).
    A tie keeps the baseline: an edit must earn its place. A variant
    that raises the pass rate while the blind judge prefers the
    baseline (pass_rate+judge) is marked ``mixed`` so a human decides
    — the judge is the voice guard. The guard fails CLOSED (audit
    M1): a pass-rate gain with zero valid judge verdicts (judge
    provider down, replies unparseable, or no judge run at all) is
    ``mixed`` by ``pass_rate_unjudged``, never a clean ``variant`` —
    otherwise a judge outage silently removes the voice guard.
    The same applies to an opening-diversity win with no valid
    judging. "Judged" requires valid verdicts (win, loss, or tie;
    ``invalid`` does not count) on at least half the judged cases:
    1 tie + 6 invalid is not a voice guard, it is a coin flip
    wearing one (audit M1 residual). A judge-only variant win on
    thinner evidence than that is ``mixed`` by ``judge_unjudged``;
    a baseline verdict needs no such floor (conservative side).
    """
    valid = (judge.get("variant", 0) + judge.get("baseline", 0)
             + judge.get("tie", 0)) if judge else 0
    total = valid + (judge.get("invalid", 0) if judge else 0)
    judged = valid > 0 and valid * 2 >= total
    if variant["pass_rate"] != baseline["pass_rate"]:
        if variant["pass_rate"] < baseline["pass_rate"]:
            return {"verdict": "baseline", "by": "pass_rate"}
        if judge and judge.get("baseline", 0) > judge.get("variant", 0):
            return {"verdict": "mixed", "by": "pass_rate+judge"}
        if not judged:
            return {"verdict": "mixed", "by": "pass_rate_unjudged"}
        return {"verdict": "variant", "by": "pass_rate"}
    if judge:
        wins = judge.get("variant", 0)
        losses = judge.get("baseline", 0)
        if wins != losses:
            if wins > losses and not judged:
                return {"verdict": "mixed", "by": "judge_unjudged"}
            verdict = "variant" if wins > losses else "baseline"
            return {"verdict": verdict, "by": "judge"}
    if variant["opening_reuse"] != baseline["opening_reuse"]:
        if variant["opening_reuse"] < baseline["opening_reuse"]:
            if not judged:
                return {"verdict": "mixed",
                        "by": "opening_diversity_unjudged"}
            return {"verdict": "variant", "by": "opening_diversity"}
        return {"verdict": "baseline", "by": "opening_diversity"}
    return {"verdict": "tie", "by": "equal"}
