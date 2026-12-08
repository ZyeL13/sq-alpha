# sq-alpha Content Brain

**Status: wired into the generator (8 Dec 2026).** The generator loads
`distilled.md` at runtime (`generators/content_brain.py`); the validator
reads nothing from the brain. The five files are the source of truth;
`distilled.md` is derived from them — re-derive it in the same commit
when a brain file changes in a way that affects generation.
Built 8 Dec 2026 from the Shann Holmberg reference
(`~/workspace/your_files/sq-alpha-shannholmberg-reference-20261208.md`).
This folder lives in the repo at `content-brain/` (moved 8 Dec 2026)
and ships inside the image; a brain edit is picked up at runtime with
no code change and no restart.

## What this is

One living folder of what sq-alpha has actually learned, from real measured
batches — not theory. Every entry has a source. If a claim could not be
sourced, it is listed in [Gaps](#gaps) instead of written as fact.

The Holmberg mapping in one line: **Content brain = hooks + skeletons +
patterns + examples + rules, filled from real performance.** The curator
ritual below is what keeps it alive; without it this folder rots.

## Files

| File | What it is | Use it when |
|---|---|---|
| `hooks.md` | Opening shapes that won/failed, image families that converged, why | Writing or judging an opening; adding a prompt example |
| `skeletons.md` | Article skeleton (Chronicle, D1–D7 shipped) + short-post skeleton (Unwritten Notes v3+iter1) | Checking a draft's structure; changing a length band |
| `post-patterns.md` | Recurring patterns with frequencies: devices, shapes, images, number habits, retry reasons, provider profiles | Diagnosing a weak batch; deciding what to fix next |
| `examples.md` | Best real posts/articles verbatim + anti-examples, each labeled by status | Showing the model (or a reviewer) what "good" looks like |
| `rules.md` | The living rule list — validator rules, editorial corrections, zyel's decisions, known gaps | Checking whether a new rule contradicts an old one; adding a correction |

`rules.md` also covers the reference doc's "forbidden file" idea — there is
one file, not two. Corrections go into `rules.md` (§7), not a separate list.

## How to read the labels

- **LIVE** — text that actually posted (Square), or that zyel wrote/edited
  himself. The strongest evidence.
- **TEST OUTPUT** — text generated in a 20-case diagnostic batch on the same
  `~/workspace/shortpost-retest/` dataset. It passed (or failed) validation,
  but it never posted. Useful for shape; weaker than live for "what works".
- **HAND-WRITTEN EXEMPLAR** — written by hand under the shipped rules to
  demonstrate the shape (the ETH article after-version). Not model output.
- **ZYEL TARGET** — zyel's own target rewrites (style contract, 6 Dec).
  The editorial target, not a formula to force every post into.

## Curator ritual (weekly — manual for now, automation later if it proves out)

From the reference doc, adapted to sq-alpha:

1. **3 winning posts → `examples.md`.** Winning = posted + high views, or a
   test output with the strongest shape. Copy verbatim, note why it worked.
2. **2 misses → `rules.md`.** A miss is a failed validation, a live post
   that underperformed, or a repeated shape. Turn it into a rule or a
   watch item — never just a note.
3. **Re-count the convergences.** Re-run the image-family and shape counts
   on the latest batch; update `post-patterns.md`. A family that crosses
   ~25% of a batch is a convergence, not a coincidence.
4. **Prune.** If a rule is superseded (e.g. r2 design replaced by shipped
   D1–D7), mark it superseded with a date — do not delete the history.

## Sources

- Reports in `~/workspace/your_files/`: growth audit v2, opening
  diagnostic, shape check, enrichment + iter1, prompts v3 test + iter1,
  DeepSeek bench + ship, repetition audit, D1–D7 test + iter1 + ship,
  five-functions design r2, short-post style contract.
- Batch evidence in `~/workspace/`: `shortpost-opening-diagnostic/`,
  `shortpost-shape-check/`, `shortpost-enrichment/`,
  `shortpost-enrichment-iter1/`, `prompts-v3-test/`, `prompts-v3-iter1/`,
  `deepseek-ship/`, `article-repetition-d1d7-iter1/`.
- Shipped code (read-only): `~/workspace/sq-alpha-work`, branch
  `refactor/chronicles-article-repetition-d1d7` @ `d964451`, snapshot
  `bd54418`, VPS `63224ab` (deployed 8 Dec 2026 ~09:00 WIB).
- Baseline numbers: Growth Audit V2 (n=146, 15–25 Nov 2026) and the 5 Dec
  2026 views check — see `post-patterns.md` §6 for the exact figures and
  their caveats.

## Gaps

What this brain does **not** have yet (do not fill by estimation):

1. **No live post text paired with view counts.** The 5 Dec views check
   recorded aggregates only (median 197, mean ~199, range 46–400). The
   top-viewed posts' openings cannot be extracted — their texts were not
   preserved with their view counts. The "23 posts 2–5 Dec" scope and
   "15/23 ≥150" split from the brief were not found in any file; treat
   them as unverified until a source turns up.
2. **No verified live winners with views.** All "winning" short posts in
   `examples.md` are test output or zyel targets, except the handful of
   live posts in the style contract (SOXSB, PAXG, TAO, XAUT — no view
   counts attached).
3. **Full Kartu Gaya Menulis card text not located.** Only the one-line
   summary is sourced (dual-register, 1–3 sentences, max 1 emoji;
   Threads "saya", X "gue/gwe"). The card file itself was not found.
4. **Door-count discrepancy (v3 test).** The v3-iter1 report's table lists
   v3 door = 2; a word-boundary recount of `prompts-v3-test/aggregate.json`
   (8 Dec 2026) finds door in 10/19 and guest in 11/19, either in 16/19.
   The "2" appears to count door-without-guest. Both numbers are recorded
   in `hooks.md` / `post-patterns.md` with the method stated.
5. **Growth Audit V2 max views.** "Max 104" is verified only for the pooled
   00–06 UTC block (n=40), not as a confirmed overall max for n=146.
6. **No passing iter1 BTC article.** BTC failed in iter1 (catalyst
   collision); only failed drafts exist.

## Update log

- 8 Dec 2026 — v1 built from the evidence listed above. No wiring.
