"""Reflection step: traces -> proposed edits to the distilled brain.

This is the "reflect" half of the GEPA loop. The reflector (a model,
or a deterministic stub in tests) reads:

  * the current distilled brain,
  * the measured failure reasons of the baseline on the eval set,
  * the real deployment traces collected from `logs/post_audit.log`

and answers with a small list of ops (add / replace / remove one
bullet in the `shortpost` or `article` section), each with a
rationale and a citation to a frozen brain file. It never edits a
file itself — `evolution.gates` validates the ops and the loop
measures the resulting candidate against the baseline.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional

# (system prompt, user prompt) -> raw reply, or None.
ReflectFn = Callable[[str, str], Optional[str]]

STUB_MARKER = "STUB-FIX-MARKER"

REFLECT_SYSTEM = (
    "You are the reflection step of sq-alpha's editorial evolution "
    "harness. sq-alpha is a Binance Square account with the persona "
    "'SQ-Alpha, a skeptical market observer' writing 'Unwritten "
    "Notes': one verifiable fact, one human image fused with it, "
    "meaning left unsaid. The persona and the deterministic validators "
    "are FROZEN and cannot change. You may only propose small edits to "
    "the machine digest `content-brain/distilled.md` (its `shortpost` "
    "or `article` section), and only edits that make the model commit "
    "fewer of the measured failure modes while keeping every existing "
    "rule. Return ONLY JSON with shape "
    '{"summary":"one sentence",'
    '"ops":[{"section":"shortpost|article",'
    '"action":"add_bullet|replace_bullet|remove_bullet",'
    '"old":"<exact existing bullet text, for replace/remove>",'
    '"new":"<new bullet text>",'
    '"source":"<rules.md|hooks.md|skeletons.md|post-patterns.md|'
    'examples.md> §<section number>",'
    '"targets_failure":"<exact failure reason string from the '
    'CURRENT EVAL failure_counts>",'
    '"rationale":"<why, tied to the evidence>"}]}. '
    "Constraints: at most 3 ops; each new bullet at most 30 words; "
    "every op must declare targets_failure naming a failure reason "
    "with count > 0 in the CURRENT EVAL evidence — that eval is "
    "the measured objective. Deployment traces are historical "
    "context only and may predate the current contracts; never "
    "target a failure that appears only in the traces when the "
    "current eval shows a different failure. "
    "a section may grow at most 30 words; never try to remove more "
    "than one existing bullet; prefer an ADD that restates an "
    "already-documented rule in a more operational way when the "
    "evidence shows the model ignoring it. Do not propose new rules "
    "that no frozen brain file supports."
)


def build_reflection_prompt(baseline_text: str,
                            failure_stats: dict[str, Any],
                            failed_cases: list[dict[str, Any]],
                            accepted_history: list[str] | None = None,
                            rejected_history: list[str] | None = None,
                            notes: str = "",
                            eval_summary: dict[str, Any] | None = None
                            ) -> str:
    """Assemble the reflector's user prompt from measured evidence.

    The current eval is the objective the candidate is scored on,
    so its failure counts lead the evidence and every op must
    target one of them. Deployment traces are historical counts
    collected from an older audit log; presented flat beside the
    eval they dwarf it numerically (hundreds vs single digits)
    and the reflector rationally attacks a failure the current
    eval never produced — observed live 30 Dec 2026, when both
    runs targeted number_not_in_snapshot from the traces while
    the eval failures were too_short_words. Traces stay as
    labelled context, never as the target.
    """
    summary = eval_summary or {}
    evidence = {
        "current_eval": {
            "total": summary.get("total"),
            "passed": summary.get("passed"),
            "failure_counts": summary.get("failure_counts", {}),
            "failed_cases": failed_cases[:20],
        },
        "deployment_traces_historical": failure_stats,
        "accepted_before": (accepted_history or [])[-5:],
        "rejected_before": (rejected_history or [])[-5:],
    }
    return (
        "CURRENT DISTILLED BRAIN (the only file you may edit):\n"
        "```markdown\n" + baseline_text.strip() + "\n```\n\n"
        "EVIDENCE (JSON). current_eval is THIS run's measured "
        "baseline on the fixed eval set and is the objective your "
        "edit will be scored against. "
        "deployment_traces_historical are older counts from "
        "logs/post_audit.log, collected under earlier contracts; "
        "use them as context only.\n"
        + json.dumps(evidence, ensure_ascii=False, indent=2)[:12000]
        + ("\n\nNOTES FROM THE OPERATOR:\n" + notes if notes else "")
        + "\n\nPropose the smallest edit that attacks a failure "
          "with count > 0 in current_eval.failure_counts, and "
          "declare it as each op's targets_failure using the "
          "exact reason string. Return only the JSON."
    )


def validate_targets(ops: list[dict[str, Any]],
                     observed_counts: dict[str, Any]) -> list[str]:
    """Reject ops aimed at a failure this run never observed.

    Deterministic counterpart to the prompt instruction: the
    reflector declares ``targets_failure`` per op and it must be
    a reason with count > 0 in the current baseline eval. When
    the baseline had no failures at all there is no observed
    target to enforce (a judge-only improvement is still a
    legitimate proposal), so nothing is rejected.
    """
    observed = {str(reason).split(":")[0]
                for reason, count in (observed_counts or {}).items()
                if isinstance(count, (int, float)) and count > 0}
    if not observed:
        return []
    errors = []
    for i, op in enumerate(ops):
        target = str(op.get("targets_failure", "")).split(":")[0]
        if target not in observed:
            errors.append(
                f"op {i}: targets_failure {target!r} was not "
                f"observed in the current eval "
                f"(observed: {sorted(observed)})")
    return errors


def parse_ops(reply: Optional[str]) -> tuple[list[dict[str, Any]], str]:
    """Tolerant parse of the reflector reply -> (ops, summary)."""
    if not reply or not isinstance(reply, str):
        return [], ""
    text = reply.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\n?|\n?```$", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return [], ""
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return [], ""
    if not isinstance(data, dict):
        return [], ""
    ops = data.get("ops")
    if not isinstance(ops, list):
        return [], ""
    return [op for op in ops if isinstance(op, dict)], str(
        data.get("summary", ""))


def stub_reflect(baseline_text: str, failure_stats: dict[str, Any],
                 failed_cases: list[dict[str, Any]]) -> str:
    """Deterministic stand-in for the reflector (offline proof only).

    Declares as its target the dominant failure actually observed
    in this eval (audit round 6, A4: a hardcoded
    number_not_in_snapshot target gate-failed the offline proof
    whenever the baseline failed some other way). On a clean eval
    nothing is enforced and the historical dominant failure is
    named. The bullet carries STUB_MARKER so the stub generator
    can react to it; a live run uses the real model instead.
    """
    observed = [str(c.get("reason", "")).split(":")[0]
                for c in failed_cases if c.get("reason")]
    target = (max(set(observed), key=observed.count) if observed
              else "number_not_in_snapshot")
    op = {
        "section": "shortpost",
        "action": "add_bullet",
        "new": ("Copy every figure exactly from the DATA block; if the "
                "note reads better without a figure, leave numbers out "
                "entirely rather than invent one. "
                + STUB_MARKER),
        "source": "rules.md §2",
        "targets_failure": target,
        "rationale": (f"Dominant observed failure is {target}; "
                      "restating the existing number rule as an "
                      "operational choice (cite exactly or omit)."),
    }
    return json.dumps({
        "summary": "Clarify the number rule for the model in the "
                   "shortpost digest.",
        "ops": [op],
    })
