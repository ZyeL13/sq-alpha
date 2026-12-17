# Evolution harness (GEPA-lite) — how sq-alpha learns without losing its persona

The persona is a **frozen constitution**. What evolves is the
**distilled content brain** (`content-brain/distilled.md`) — the
runtime-read digest of the five human source files. Every candidate
edit is proposed by a reflection step, checked by deterministic
gates, measured on a fixed eval set with the *unmodified* validators,
and written as a human-reviewable proposal. Nothing auto-applies.

## Frozen vs evolvable

| Layer | Files | Rule |
|---|---|---|
| Constitution (frozen) | `generators/quality_gate.py`, `generators/shortpost.py`, `generators/notes.py`, `generators/json_validate.py`, `generators/chronicles_identity.py`, `processors/angle.py`, `prompts/rebate.py`, `prompts/styles.py`, `prompts/reactions.py`, `content-brain/{README,rules,hooks,skeletons,post-patterns,examples}.md` | SHA-256 checked against `evolution/constitution.json` before every command |
| Evolvable | `content-brain/distilled.md` (`## shortpost`, `## article` sections) | only via a gated proposal + human `apply` |

A change to a frozen file needs a deliberate `python -m evolution.loop
init --force` (a human decision, committed and reviewable).

## Commands

```bash
python -m evolution.loop verify                 # constitution intact?
python -m evolution.loop init                   # write manifest + eval set
python -m evolution.loop collect                # logs/post_audit.log + cache/published_texts.json -> traces/reference
python -m evolution.loop eval --stub            # offline baseline on the eval set (no API calls)
python -m evolution.loop eval --variant <dir>   # compare a brain dir with baseline
python -m evolution.loop loop --generations 1 --stub      # offline end-to-end proof
python -m evolution.loop loop --generations 2            # live (LLM calls)
python -m evolution.loop apply evolution/proposals/<id>  # human apply: writes distilled.md + docs/experiments.md row
```

`--stub` replaces the model with a deterministic stand-in that
reproduces the dominant live failure (`number_not_in_snapshot`) and
flips to a clean body when the candidate brain carries the stub rule.
The stub never touches the network.

## What the loop does

1. **Baseline eval** — every case in `evolution/evalset/cases.jsonl`
   (token snapshot + category + angle) goes through the real prompt
   builder (`build_shortpost_prompt`), the supplied generator (one
   attempt), `insert_ticker`, and the real `validate_shortpost`.
2. **Reflect** — the traces (`evolution/traces/failure_stats.json`,
   collected from `logs/post_audit.log`) + the measured failure
   reasons go to the reflector, which may only propose 1–3 ops
   (`add_bullet` / `replace_bullet` / `remove_bullet`) on the two
   digest sections, each with a `rationale` and a citation like
   `rules.md §2` that must resolve to a real heading.
3. **Gates** — schema, source citation, verbatim anchor for
   replace/remove, size budget (+30 words per section, cap 260),
   retention (≥80% baseline bullets kept verbatim), no duplicates,
   rendered digest still parses. A failing candidate is discarded
   before any eval spend.
4. **Evaluate** — minibatch (first 3 cases) first; a candidate that
   loses there is dropped. Then the full set, then the blind pairwise
   judge (`evolution/judge.py`). Ranking: pass rate → judge wins →
   opening diversity. A tie keeps the baseline. If the pass rate goes
   up but the blind judge prefers the baseline, the verdict is
   `mixed` — `apply` refuses it without `--force`.
5. **Proposal** — `evolution/proposals/<id>/` with `distilled.md`,
   `proposal.json`, `REPORT.md`. **`content-brain/` is untouched.**
6. **Apply (human)** — re-runs the gates and verdict check, writes
   `content-brain/distilled.md`, appends one row to
   `docs/experiments.md`. Commit by hand.

## Known limits (read before trusting it)

- The eval set is **7 seed cases** (the repo's own canonical fixtures),
  not 20–50 human-labelled posts. It is a regression yardstick, not a
  benchmark: a candidate that scores better here is *not proven*
  better on Binance Square — it is only proven not to break the gates.
- `logs/posts.csv` views columns are still empty, so there is no
  performance signal. The only real training signal is validator
  failure traces + the judge.
- Article section mutations are gated (sources/budget/retention) and
  rendered into the article prompt, but the live article generation
  path is not yet part of the eval loop (short posts only).
- One attempt per case: the eval measures first-try quality, not the
  production retry loop's final output.
- The curator rule in `content-brain/README.md` still applies: if a
  proposed bullet is a genuinely new rule, also add it to the cited
  source file so `distilled.md` stays derived. `apply` does not edit
  the frozen source files.
