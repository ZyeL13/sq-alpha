# Evolution proposal 20261230-053652 (live)

**Summary:** Add an operational guard against generic market imagery implicated by the current failure.

The persona constitution is untouched. This proposal only edits `content-brain/distilled.md`; the digest still cites frozen brain files, and every deterministic validator ran unchanged.

## Ops

1. `shortpost` / `add_bullet` — source `post-patterns.md §4–§5`
   - new: Do not use generic market imagery such as “the tide”; any image must be specifically derived from this token’s data relation.
   - rationale: The current eval’s only failure is “editorial_violation:the tide”; this makes the existing data-derived-image rule explicit for that generic image.

## Gates

- ok: **True**
- errors: none
- words: baseline {'shortpost': 189, 'article': 215} → candidate {'shortpost': 210, 'article': 215}
- retention: {'shortpost': 1.0, 'article': 1.0}

## Eval (same inputs, same validators, one attempt per case)

| metric | baseline | candidate |
|---|---|---|
| pass rate | 0.92 (11/12) | 1.00 (12/12) |
| mean chars | 158.8 | 150.4 |
| mean words | 26.8 | 25.5 |
| unique openings | 11 | 12 |
| failure reasons | {'editorial_violation': 1} | {} |

**Verdict:** variant (by pass_rate)

**Signature:** HMAC-SHA256 over ops, verdict, pass rates, and the baseline / proposal distilled.md / this REPORT.md hashes, keyed from outside the repo. `apply` refuses unsigned, forged, swapped, or baseline-drifted proposals; `--force` bypasses only the verdict check.

**Blind judge:** variant 9 · baseline 3 · tie 0 · invalid 0

## Loop generations

| gen | pass_rate | gates | decision |
|---|---|---|---|
| 1 | 1.00 | True | variant |

## Human follow-up before merging

- Read the ops above; the rationale must match a frozen brain file's existing rule (the citation is checked).
- If the rule is new in substance, also add it to the cited source file (`content-brain/<file>.md`) so that distilled stays derived, per the curator rule in `content-brain/README.md`.
- Apply with `python -m evolution.loop apply evolution/proposals/20261230-053652` only after reading this report.
