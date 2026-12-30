"""Blind pairwise judge for two short-post drafts.

The deterministic gates measure *compliance*. The judge measures the
part of the persona a regex cannot: is this an Unwritten Note in the
SQ-Alpha voice (skeptical market observer, fact as scaffolding,
meaning left unwritten) rather than a report? A and B are assigned
deterministically from the texts so the same pair always gets the
same order — a judge call is reproducible and cacheable.

The judge never sees which draft came from the baseline brain or the
candidate; it only receives the case's DATA facts and the two posts.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Callable, Optional

# (system prompt, user prompt) -> raw reply string, or None.
JudgeFn = Callable[[str, str], Optional[str]]

JUDGE_SYSTEM = (
    "You are the blind editorial judge for the Binance Square account "
    "SQ-Alpha, a skeptical market observer. You receive two drafts "
    "(A and B) for the same token data and nothing else about their "
    "origin. Score each draft 0-10 on how well it is an Unwritten "
    "Note, then pick the winner. Return ONLY JSON: "
    '{"scores":{"A":<int 0-10>,"B":<int 0-10>},'
    '"winner":"A"|"B"|"tie","notes":"<one short sentence>"}. '
    "Unwritten Note quality: (1) anchored in one verifiable fact from "
    "the DATA, not a summary of it; (2) one human image fused with "
    "that fact, meaning left unsaid; (3) contrast is sharp; (4) no "
    "moral, no lesson, no advice, no forecast; (5) not report voice "
    "(no 'The token is at X on Y volume'), no hype, no stock phrases; "
    "(6) identifies the token by its nature, never by name; (7) reads "
    "like a person noticing something, not a template."
)


def _order(case_id: str, baseline_text: str,
           variant_text: str) -> bool:
    """True when baseline is A (variant is B)."""
    digest = hashlib.sha256(
        f"{case_id}\x00{baseline_text}\x00{variant_text}".encode()
    ).hexdigest()
    return int(digest[:8], 16) % 2 == 0


def build_judge_prompt(case: dict[str, Any], text_a: str,
                       text_b: str) -> str:
    data_lines = [f"- {k}: {v}" for k, v in (case.get("snapshot") or {}).items()
                  if v is not None]
    return (
        "DATA:\n" + "\n".join(data_lines)
        + "\n\nDRAFT A:\n" + text_a
        + "\n\nDRAFT B:\n" + text_b
        + "\n\nScore both drafts and pick the winner as JSON only.")


def _valid_score(raw: Any) -> Optional[float]:
    """A judge score is a finite JSON number in [0, 10]. Booleans,
    numeric strings, NaN/Infinity (which Python's json accepts as
    literals) and out-of-range values are invalid replies, not
    scores — NaN comparisons fall through to tie, so accepting
    them manufactures ties (audit M1 residual)."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = float(raw)
    if not math.isfinite(value) or not 0.0 <= value <= 10.0:
        return None
    return value


def _parse_reply(reply: Optional[str]) -> Optional[dict]:
    if not reply or not isinstance(reply, str):
        return None
    text = reply.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\n?|\n?```$", "", text).strip()
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    scores = data.get("scores")
    if not isinstance(scores, dict):
        return None
    a = _valid_score(scores.get("A"))
    b = _valid_score(scores.get("B"))
    if a is None or b is None:
        return None
    # The winner field must agree with the scores; a missing,
    # malformed or contradicting winner is an invalid reply, not
    # something to silently override with the scores.
    expected = "A" if a > b else "B" if b > a else "tie"
    if data.get("winner") != expected:
        return None
    return {"A": a, "B": b, "winner": expected,
            "notes": data.get("notes", "")}


def judge_pair(case: dict[str, Any], baseline_text: str,
               variant_text: str,
               judge_fn: JudgeFn) -> Optional[int]:
    """Return +1 when the variant wins, -1 baseline, 0 tie/invalid."""
    baseline_is_a = _order(case["id"], baseline_text, variant_text)
    text_a, text_b = ((baseline_text, variant_text) if baseline_is_a
                      else (variant_text, baseline_text))
    parsed = _parse_reply(
        judge_fn(JUDGE_SYSTEM, build_judge_prompt(case, text_a, text_b)))
    if parsed is None:
        return None
    if parsed["A"] > parsed["B"]:
        winner_is_a = True
    elif parsed["B"] > parsed["A"]:
        winner_is_a = False
    else:
        return 0
    variant_won = (winner_is_a == (not baseline_is_a))
    return 1 if variant_won else -1


def tally(results: list[Optional[int]]) -> dict[str, int]:
    """Aggregate judge_pair results into wins/losses/ties."""
    out = {"variant": 0, "baseline": 0, "tie": 0, "invalid": 0}
    for r in results:
        if r is None:
            out["invalid"] += 1
        elif r > 0:
            out["variant"] += 1
        elif r < 0:
            out["baseline"] += 1
        else:
            out["tie"] += 1
    return out
