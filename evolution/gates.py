"""Deterministic gates for a proposed distilled-brain edit.

A proposal is a list of ops on `content-brain/distilled.md` sections
(``shortpost`` / ``article``). These gates are the hard constraints
from the GEPA pattern, implemented as plain code:

  * schema        — 1-3 ops; each op has a known action/section,
                    non-empty text, a rationale, and a source
                    citation (removes included).
  * source exists — the citation (``rules.md §7``) must resolve to a
                    real heading in the frozen brain file.
  * anchor        — replace/remove must match an existing bullet
                    verbatim (no silent rewrites elsewhere).
  * size budget   — a section may not grow more than GROWTH_WORDS
                    over baseline (and never above MAX_SECTION_WORDS).
  * retention     — at least 80% of the baseline bullets must survive
                    verbatim; the rest may be replaced/removed.
  * duplicates    — a new bullet may not duplicate an existing one.
  * single-line   — new bullet text may not contain a newline or a
                    ``## `` heading: the runtime parser re-parses the
                    rendered digest line by line, so multi-line text
                    could write into another section (or truncate
                    one) while gate accounting sees one bullet (H1).
                    After rendering, gate accounting is also checked
                    against the runtime parser's sections.
  * word counting — words are counted as alphanumeric tokens, not
                    whitespace-separated chunks: any character that
                    is not a letter/number (whitespace, punctuation,
                    zero-width and other invisible joiners) separates
                    tokens, so words packed with invisible joiners
                    count at their true number and the size budget
                    rejects them by arithmetic (audit M2/M2-R). Each
                    new bullet is also capped at MAX_BULLET_WORDS
                    tokens, the documented reflector contract.
                    Duplicate/anchor comparison uses the same token
                    sequence, so joiner variants of an existing
                    bullet are duplicates, not new bullets.

The gates never call a model. If a gate fails, the candidate is
rejected before any evaluation spend.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SECTIONS = ("shortpost", "article")
ACTIONS = ("add_bullet", "replace_bullet", "remove_bullet")
MIN_RETENTION = 0.8
GROWTH_WORDS = 30
MAX_SECTION_WORDS = 260
MAX_OPS = 3
MAX_BULLET_WORDS = 30

_SOURCE_RE = re.compile(
    r"(rules|hooks|skeletons|post-patterns|examples)\.md\s*§\s*(\d+)")


class GateError(ValueError):
    """Raised when a proposal fails a hard gate."""


# ------------------------------------------------------------ digest io
def split_digest(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """Split distilled.md into preamble lines + section body lines."""
    preamble: list[str] = []
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            name = stripped[3:].strip().lower()
            if name in SECTIONS:
                current = name
                sections[current] = []
                continue
            current = None
        if current is None:
            preamble.append(line)
        else:
            sections[current].append(line)
    for name in SECTIONS:
        sections.setdefault(name, [])
    return preamble, sections


def render_digest(preamble: list[str], sections: dict[str, list[str]]) -> str:
    """Rebuild the digest text from preamble + sections."""
    out = list(preamble)
    while out and not out[-1].strip():
        out.pop()
    for name in SECTIONS:
        out.append("")
        out.append(f"## {name}")
        out.append("")
        body = list(sections.get(name, []))
        while body and not body[0].strip():
            body.pop(0)
        while body and not body[-1].strip():
            body.pop()
        out.extend(body)
    return "\n".join(out).rstrip() + "\n"


def parse_bullets(lines: list[str]) -> list[dict[str, Any]]:
    """Bullet blocks: '- ' line plus its indented continuation."""
    bullets: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for i, line in enumerate(lines):
        if line.startswith("- "):
            if cur is not None:
                bullets.append(cur)
            cur = {"start": i, "end": i, "lines": [line],
                   "text": line[2:].strip()}
        elif cur is not None and re.match(r"^(\s{2,}|\t)\S", line):
            cur["end"] = i
            cur["lines"].append(line)
            cur["text"] += " " + line.strip()
        else:
            if cur is not None:
                bullets.append(cur)
                cur = None
    if cur is not None:
        bullets.append(cur)
    return bullets


def _is_token_char(ch: str) -> bool:
    """Letters/numbers are token characters; everything else
    (whitespace, punctuation, symbols, combining/format marks,
    zero-width and other invisible joiners) separates tokens.
    Filler letters (e.g. Hangul fillers, category Lo but invisible)
    are separators too — they exist only to occupy a slot."""
    if unicodedata.category(ch)[0] not in "LN":
        return False
    return "FILLER" not in unicodedata.name(ch, "")


def _tokens(text: str) -> list[str]:
    """Alphanumeric tokens; an apostrophe or hyphen between token
    characters joins (``don't``, ``seven-day`` count once), every
    other non-token character separates — including invisible
    joiners, so packed words count at their true number."""
    tokens: list[str] = []
    cur: list[str] = []
    for i, ch in enumerate(text):
        if _is_token_char(ch):
            cur.append(ch)
        elif (ch in "'\u2019-" and cur and i + 1 < len(text)
              and _is_token_char(text[i + 1])):
            cur.append(ch)
        elif cur:
            tokens.append("".join(cur))
            cur = []
    if cur:
        tokens.append("".join(cur))
    return tokens


def _norm(text: str) -> str:
    """Token-sequence normal form for duplicate/anchor/retention
    comparison: case, punctuation, whitespace and invisible joiners
    do not make a bullet a different bullet."""
    return " ".join(t.lower() for t in _tokens(text))


def word_count(lines: list[str]) -> int:
    return len(_tokens(" ".join(lines)))


# ------------------------------------------------------------ sources
def check_source(source: str, brain_dir: str | Path) -> str | None:
    """Return an error string when the citation does not resolve."""
    m = _SOURCE_RE.search(source or "")
    if not m:
        return (f"source must look like 'rules.md §7' "
                f"(got {source!r})")
    path = Path(brain_dir) / (m.group(1) + ".md")
    if not path.exists():
        return f"source file missing: {m.group(1)}.md"
    heading = re.compile(rf"^#{{1,3}}\s*{m.group(2)}[.\s]", re.M)
    if not heading.search(path.read_text(encoding="utf-8", errors="ignore")):
        return f"source heading §{m.group(2)} not found in {m.group(1)}.md"
    return None


# ------------------------------------------------------------ validation
@dataclass
class GateResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    new_text: str = ""
    baseline_words: dict[str, int] = field(default_factory=dict)
    candidate_words: dict[str, int] = field(default_factory=dict)
    retention: dict[str, float] = field(default_factory=dict)


def _apply_one(section: str, op: dict[str, Any],
               lines: list[str]) -> list[str]:
    bullets = parse_bullets(lines)
    action = op["action"]
    if action == "add_bullet":
        while lines and not lines[-1].strip():
            lines = lines[:-1]
        new_lines = list(lines) + ["", "- " + op["new"].strip()]
        return new_lines
    old = _norm(op.get("old", ""))
    match = next((b for b in bullets if _norm(b["text"]) == old), None)
    if match is None:
        raise GateError(
            f"{section}: bullet to {action} not found verbatim: "
            f"{old[:60]!r}")
    start, end = match["start"], match["end"]
    if action == "replace_bullet":
        return lines[:start] + ["- " + op["new"].strip()] + lines[end + 1:]
    return lines[:start] + lines[end + 1:]


def validate_ops(ops: list[dict[str, Any]], baseline_text: str,
                 brain_dir: str | Path) -> GateResult:
    """Run every gate on ``ops`` applied to ``baseline_text``."""
    errors: list[str] = []
    if not isinstance(ops, list) or not ops:
        return GateResult(False, ["ops must be a non-empty list"])
    if len(ops) > MAX_OPS:
        # Documented contract is 1-3 ops (audit M2); the cap lived
        # only in the reflector prompt, so 12 one-word adds passed.
        return GateResult(
            False,
            [f"ops must contain 1-{MAX_OPS} ops (got {len(ops)})"])
    preamble, sections = split_digest(baseline_text)
    baseline_words = {s: word_count(sections.get(s, [])) for s in SECTIONS}
    baseline_bullets = {s: [_norm(b["text"])
                            for b in parse_bullets(sections.get(s, []))]
                        for s in SECTIONS}
    working = {s: list(lines) for s, lines in sections.items()}

    for i, op in enumerate(ops):
        if not isinstance(op, dict):
            errors.append(f"op {i}: not an object")
            continue
        section = op.get("section")
        action = op.get("action")
        if section not in SECTIONS:
            errors.append(f"op {i}: unknown section {section!r}")
            continue
        if action not in ACTIONS:
            errors.append(f"op {i}: unknown action {action!r}")
            continue
        if action != "remove_bullet" and not str(op.get("new", "")).strip():
            errors.append(f"op {i}: missing 'new' text")
            continue
        if action != "remove_bullet":
            new_text_op = str(op.get("new", ""))
            if ("\n" in new_text_op or "\r" in new_text_op
                    or new_text_op.strip().startswith("## ")):
                errors.append(
                    f"op {i}: 'new' must be a single-line bullet "
                    "(no newline or '## ' heading)")
                continue
            bullet_words = len(_tokens(new_text_op))
            if bullet_words > MAX_BULLET_WORDS:
                # Documented reflector contract (each new bullet at
                # most 30 words), previously prompt-only. Token
                # counting means invisible-joiner packing cannot
                # hide words from this cap or the section budget.
                # No continue: duplicate/source errors still collect.
                errors.append(
                    f"op {i}: 'new' bullet exceeds "
                    f"{MAX_BULLET_WORDS} words "
                    f"({bullet_words} counted)")
        if not str(op.get("rationale", "")).strip():
            errors.append(f"op {i}: missing 'rationale'")
        # Every op needs a citation, removes included (audit M2:
        # uncited removes contradicted the documented contract).
        src_err = check_source(str(op.get("source", "")), brain_dir)
        if src_err:
            errors.append(f"op {i}: {src_err}")
        if action in ("replace_bullet", "remove_bullet") \
                and not str(op.get("old", "")).strip():
            errors.append(f"op {i}: {action} requires 'old'")
            continue
        if action == "add_bullet":
            exists = {_norm(b["text"]) for b in
                      parse_bullets(working[section])}
            if _norm(op["new"]) in exists:
                errors.append(f"op {i}: duplicate bullet")
                continue
        if errors:
            continue
        try:
            working[section] = _apply_one(section, op, working[section])
        except GateError as exc:
            errors.append(str(exc))

    new_text = render_digest(preamble, working)
    candidate_words = {s: word_count(working.get(s, [])) for s in SECTIONS}
    retention: dict[str, float] = {}
    for s in SECTIONS:
        base = baseline_bullets[s]
        cand = {_norm(b["text"]) for b in parse_bullets(working.get(s, []))}
        kept = sum(1 for b in base if b in cand)
        retention[s] = round(kept / len(base), 3) if base else 1.0
        limit = min(MAX_SECTION_WORDS,
                    baseline_words[s] + GROWTH_WORDS)
        if candidate_words[s] > limit:
            errors.append(
                f"{s}: section grew past budget "
                f"({candidate_words[s]} words, baseline "
                f"{baseline_words[s]}, max +{GROWTH_WORDS})")
        if retention[s] < MIN_RETENTION:
            errors.append(
                f"{s}: retention {retention[s]:.0%} < "
                f"{MIN_RETENTION:.0%} (too many baseline bullets lost)")

    # Re-parse the rendered digest with the RUNTIME parser and require
    # it to see exactly what the gates measured (H1): same section
    # bodies, same word counts, same surviving baseline bullets. Any
    # divergence (injected heading, truncation, smuggled bullets)
    # fails the gate instead of reaching the production prompt.
    try:
        from generators.content_brain import _parse_digest
        parsed = _parse_digest(new_text)
        if parsed is None:
            errors.append("rendered digest does not parse as two sections")
        else:
            for s in SECTIONS:
                gate_body = "\n".join(working.get(s, [])).strip()
                if parsed[s] != gate_body:
                    errors.append(
                        f"{s}: rendered digest diverges from gate "
                        "accounting (runtime parser sees different "
                        "section content)")
                    continue
                runtime_words = word_count(parsed[s].splitlines())
                if runtime_words != candidate_words[s]:
                    errors.append(
                        f"{s}: runtime word count "
                        f"{runtime_words} != gate count "
                        f"{candidate_words[s]}")
                parsed_bullets = {_norm(b["text"]) for b in
                                  parse_bullets(parsed[s].splitlines())}
                base = baseline_bullets[s]
                parsed_retention = (
                    round(sum(1 for b in base if b in parsed_bullets)
                          / len(base), 3) if base else 1.0)
                if parsed_retention != retention[s]:
                    errors.append(
                        f"{s}: runtime retention {parsed_retention} "
                        f"!= gate retention {retention[s]}")
    except Exception as exc:  # pragma: no cover - defensive
        errors.append(f"digest parse check failed: {exc}")

    return GateResult(ok=not errors, errors=errors, new_text=new_text,
                      baseline_words=baseline_words,
                      candidate_words=candidate_words,
                      retention=retention)
