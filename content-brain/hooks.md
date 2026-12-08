# Hooks — openings that won, openings that failed

**Sources:** `sq-alpha-shortpost-opening-diagnostic-20261206.md`,
`sq-alpha-shortpost-shape-check-20261206.md`,
`sq-alpha-prompts-v3-test-20261207.md`,
`sq-alpha-prompts-v3-iter1-20261207.md`,
`sq-alpha-deepseek-shortpost-ship-20261208.md`;
aggregates in `~/workspace/shortpost-opening-diagnostic/`,
`~/workspace/shortpost-shape-check/`, `~/workspace/prompts-v3-test/`,
`~/workspace/prompts-v3-iter1/`, `~/workspace/deepseek-ship/`.

**Why this file exists:** the opening decides if anyone reads, and the
opening is the known bottleneck (diagnostic, 6 Dec). Everything below is
measured on the same 20-case dataset (`~/workspace/shortpost-retest/`,
DRAMB always SKIP `no_observation`).

## 1. The two shapes

- **SHAPE_A** — first body token is "it" (`It <verb> …`).
- **SHAPE_B** — `It <word> <number>` (`It rose 20.63% …`). The formula
  that produced the live incident pair (§2).

| Batch / leg | SHAPE_A | SHAPE_B | Source |
|---|---|---|---|
| Diagnostic, prompt v2 — Luna | 8/19 (42.1%) | 6/19 (31.6%) | diagnostic §Results |
| Diagnostic, prompt v2 — Groq | 5/7 (71.4%) | 3/7 (42.9%) | diagnostic §Results |
| Shape-check — Luna | 7/18 (38.9%) | 1/18 (5.6%) | shape-check, Luna leg |
| Shape-check — Groq | 6/9 (66.7%) | 1/9 (11.1%) | shape-check, Groq leg |
| Enrichment — Luna | 9/19 (47.4%) | 1/19 (5.3%) | enrichment §3 |
| Enrichment iter1 — Luna | 8/18 (44.4%) | 2/18 (11.1%) | iter1 §3 |
| Prompts v3 — Luna | 0/19 | 0/19 | v3-test §4(a) |
| Prompts v3 iter1 — Luna | 0/19 | 0/19 | v3-iter1 §3 |
| DeepSeek bench v3 | 0/19 | 0/19 | bench report, v3 run |
| Ship leg — Luna | 0/19 | 0/19 | ship §2 |
| Ship leg — DeepSeek | 0/19 | 0/19 | ship §2 |

## 2. What killed SHAPE_B — and what didn't

**What worked:**

- **Validator shape check** (`shape_reused:it_word_number`, window 3):
  SHAPE_B Luna 31.6% → 5.6%, Groq 42.9% → 11.1%, and retry did NOT
  rise (Luna 52.6% → 47.4%, Groq 36.8% → 31.6%). It kills the formula,
  not "it" openings in general — SHAPE_A barely moved (Luna 42.1% →
  38.9%). Surviving SHAPE_B posts were the first in the batch with a
  clean window. Cost on Groq: `shape_reused` fired 9× (vs 2× Luna);
  $AT failed 3/3 attempts on `shape_reused` alone.
- **Prompt v3 "It \<verb\>" ban** (step B image method + "Do not open
  with 'It'" retry hint): both shapes 0/19 on Luna v3/iter1, DeepSeek v3,
  and both ship legs. Caveat: the hint only fires when a SHAPE_B opening
  repeats inside the window — a clean-window "It \<verb\>" opening passes
  validation and never triggers it.

**What didn't work:**

- **n=2 opening key — tested and REJECTED** (diagnostic §b–d). Would have
  caught only 3/19 Luna, 0/7 Groq, at +15.8pp Luna retry rate, and leaves
  SHAPE_A essentially unchanged. Do not implement.
- **Ledger n=4 opening key** did not flag the live incident pair: "it
  jumped 17 1" vs "it jumped 16 2" diverge at token 3.

## 3. The live incident pair (LIVE — the case that triggered the diagnostic)

Groq, 5–6 Dec 2026. Same formula, two posts, ~2 hours apart:

> $SNXXB (5 Dec 22:39): "It jumped 17.1% in 24 h, trading near the top of its range as volume was 1.4 × its weekly average."
>
> $ACT (6 Dec 00:30): "It jumped 16.2% while trading three-quarters up its daily range, and volume was about 2.65 times the weekly average."

Lesson: the formula survives the ledger because the numbers differ. The
shape check, not the ledger key, is what catches it.

## 4. Verbatim SHAPE_B openings (TEST OUTPUT)

- `$MARSCOIN: It rose 20.63% and is sitting just shy of its 24-hour high.` (diagnostic Luna)
- `$HIFI: It rose 6.187% on volume equal to just 0.008419574566509188 of its seven-day average.` (diagnostic Luna — also the raw-float leak, see `post-patterns.md` §4)
- `$AT: it jumped 20.5% near the session high, volume 2.54× the weekly average.` (diagnostic Groq — note lowercase "it")

## 5. Verbatim SHAPE_A (non-B) openings (TEST OUTPUT)

- `$ETH: It fell 0.696 points less than Bitcoin over 24 hours; that was the day's distinction.` (diagnostic Luna)
- `$SOL: It reached 73.99 and is now near the session low.` (diagnostic Luna)
- `$ORDI: It outpaced Bitcoin by 4.635 points as Bitcoin fell.` (diagnostic Luna)
- `$SPCXB: It hovered near the top of its day range, barely nudging above 138.5 with a 0.25% rise.` (diagnostic Groq)
- `$HIFI: It posted a 6.187% rise, landing just above the session midpoint.` (diagnostic Groq — dodges SHAPE_B only because the number lands 4th, not 3rd)

## 6. Image families — when the prompt's example becomes the default

The mechanism, measured three times: **a prompt example becomes the
model's default image.** The fix, measured twice: **delete the example.**

| Family | Batch | Count | What happened | Source |
|---|---|---|---|---|
| guest and/or door | v3 Luna | 16/19 (10/10 of first 10) | Step B examples "a guest who stays", "a door left open" became the default image. Trigrams: "a guest still" 8×, "like a guest" 5×. Dominant form (7–8 of first 10): `[fact clause], like/a guest still …` | v3-test §6 |
| guest | v3 Luna | 11/19 word-boundary (recount, see note) | — | `prompts-v3-test/aggregate.json` |
| door | v3 Luna | 10/19 word-boundary (recount, see note) | — | `prompts-v3-test/aggregate.json` |
| guest and/or door | v3 iter1 Luna | 4/19 (guest 2: BNB, SPK; door 2: ETH, SOL) | Deleting exactly those two examples: 16/19 → 4/19; top image trigram "like a guest" 2× | v3-iter1 §2–§3 |
| promise | Ship Luna | 9/19 word-boundary; "like a promise" 3-gram 8×, "a promise kept" 5× | The 25-word floor lengthened posts; Luna fills the extra words with step B's remaining example ("a promise kept while everyone leaves"). One-line fix exists (remove it) — not done before ship (zyel: ship as-is) | ship §2 finding 1 |
| crowd | DeepSeek bench v3 | 8/19 | "crowd" is DeepSeek's default image under v3 | bench v3 run |
| crowd | Ship DeepSeek | 14/19 (was 8/19 in v3) | The 25-word floor made it worse | ship §2 finding 2 |
| debt | Ship DeepSeek | 5/19 (new family) | — | ship §2 finding 2 |
| empty house | v3 iter1 Luna | 3 (setting; HIFI, SPCXB, SPK) | — | v3-iter1 §3 |
| letter | Ship Luna | 3× ("like a letter") | — | ship §2 |

**Counting note (door):** the v3-iter1 report's comparison table lists v3
door = 2; a word-boundary recount of `prompts-v3-test/aggregate.json`
(8 Dec 2026) finds door in 10/19 and guest in 11/19, either in 16/19.
The "2" appears to count door-without-guest. Combined guest-and/or-door
16/19 is consistent in both reports.

Verbatim guest/door (TEST OUTPUT, v3 Luna):

- `$ETH: The chain built for programmable contracts lost less ground than Bitcoin, like a guest still at the table after the room began to empty.` (24 words)
- `$MEME: A meme coin nearly doubled, yet sits in the lower third of its wide daily range, like a guest who arrived loudly and still waits at the door.` (28 words)
- `$CRDOB: Six points deeper than Bitcoin, with over four times its usual volume: a knock kept at a door no one opens.` (21 words)

Verbatim promise (TEST OUTPUT, ship Luna):

- `$ETH: The fuel of a programmable ledger sits closer to the day's floor than its ceiling, with trade below its weekly habit, like a promise still kept after the house empties.` (30 words)
- `$AT: Near the session high, this gainer's traded volume exceeded twice its seven-day average, like a promise kept at the doorstep after the house has gone dark.`

Verbatim crowd (TEST OUTPUT, ship DeepSeek):

- `$AT: A crowd four times its usual size showed up and the price still stopped shy of the ceiling, the way a letter written to someone already gone gets sent anyway.` (30 words)
- `$MUB: Twice the usual crowd showed up and the price still climbed while the larger market fell, a wide field walked mostly uphill, and no one has said yet who was carrying the weight.` (33 words)
- `$MARSCOIN: A twenty percent climb and a crowd four tenths larger than usual, most of it gathered in the last few feet of the day's range. The loyal keep arriving at the door after the house has already sold.` (38 words)

## 7. Hook rules distilled (each tied to evidence above)

1. **Never open `It <verb> <number>`.** It is the formula that produced
   the live incident pair and 31.6% of diagnostic Luna output. Enforced
   by the shape check + the v3 ban — both measured at 0/19 after.
2. **A prompt example becomes the default image.** Guest/door (v3),
   promise (ship Luna), crowd (ship DeepSeek) all converged the same
   way. Before adding an example to the prompt, expect it to appear in
   ~half the batch. Before removing one, measure the trigram first.
3. **One image, from the data relation — not two.** The strongest posts
   carry one image fused to one fact (see `examples.md` §3). A second
   image is where the filler lives.
4. **"It" alone is not the enemy.** SHAPE_A survived the shape check
   (42.1% → 38.9%) and zyel's own target examples open with "It"
   ("It hovers…", "It's perched…"). What matters is whether the opening
   states a relation or just a number. Zyel, 6 Dec: "Jangan
   mempertahankan frasa 'It hovers' sebagai pola wajib. Itu malah bikin
   masalah repetisi baru. Pertahankan karakter tulisannya, bukan cetakan
   kalimatnya."
5. **Watch the floor.** The 25-word floor lengthened posts and pushed
   convergence up (crowd 8/19 → 14/19; promise 9/19). Length rules have
   image side effects — re-count families after any floor change.
