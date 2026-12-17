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
    '"rationale":"<why, tied to the evidence>"}]}. '
    "Constraints: at most 3 ops; each new bullet at most 30 words; "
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
                            notes: str = "") -> str:
    """Assemble the reflector's user prompt from measured evidence."""
    evidence = {
        "eval_failures": failed_cases[:20],
        "deployment_traces": failure_stats,
        "accepted_before": (accepted_history or [])[-5:],
        "rejected_before": (rejected_history or [])[-5:],
    }
    return (
        "CURRENT DISTILLED BRAIN (the only file you may edit):\n"
        "```markdown\n" + baseline_text.strip() + "\n```\n\n"
        "EVIDENCE (JSON; eval failures are from the fixed eval set, "
        "deployment traces are counts from logs/post_audit.log):\n"
        + json.dumps(evidence, ensure_ascii=False, indent=2)[:12000]
        + ("\n\nNOTES FROM THE OPERATOR:\n" + notes if notes else "")
        + "\n\nPropose the smallest edit that attacks the top evidence. "
          "Return only the JSON."
    )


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

    Attacks the dominant measured failure — numbers that are not in
    the snapshot — with one added bullet sourced from rules.md §2.
    The bullet carries STUB_MARKER so the stub generator can react to
    it; a live run uses the real model instead.
    """
    op = {
        "section": "shortpost",
        "action": "add_bullet",
        "new": ("Copy every figure exactly from the DATA block; if the "
                "note reads better without a figure, leave numbers out "
                "entirely rather than invent one. "
                + STUB_MARKER),
        "source": "rules.md §2",
        "rationale": ("Top deployment failure is number_not_in_snapshot; "
                      "restating the existing number rule as an "
                      "operational choice (cite exactly or omit)."),
    }
    return json.dumps({
        "summary": "Clarify the number rule for the model in the "
                   "shortpost digest.",
        "ops": [op],
    })
