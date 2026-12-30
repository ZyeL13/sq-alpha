# Post patterns — what recurs, how often, and what it means

**Sources:** batch aggregates in `~/workspace/shortpost-opening-diagnostic/`,
`~/workspace/shortpost-shape-check/`, `~/workspace/shortpost-enrichment/`,
`~/workspace/shortpost-enrichment-iter1/`, `~/workspace/prompts-v3-test/`,
`~/workspace/prompts-v3-iter1/`, `~/workspace/deepseek-ship/`,
`~/workspace/article-repetition-d1d7-iter1/`; reports in
`~/workspace/your_files/` (diagnostic, shape-check, enrichment, iter1, v3
test, v3 iter1, DeepSeek bench + ship, D1–D7 test + iter1, growth audit
v2 data memo).

**Dataset note:** every short-post leg below runs the same 20 cases
(`~/workspace/shortpost-retest/`); DRAMB always SKIP (`no_observation`,
pre-LLM). Counts are per 19 passing posts unless noted.

## 1. Batch map — pass / retry / length per leg

| Batch | Provider | Pass/Skip/Fail (of 20) | Retry | Median words / chars | Source |
|---|---|---|---|---|---|
| Opening diagnostic, prompt v2 | Luna | 19/1/0 | 52.6% | — / 91 | diagnostic §Results |
| Opening diagnostic, prompt v2 | Groq | 7/1/12 | 36.8% | — / 95 | diagnostic §Results |
| Shape-check | Luna | 18/1/1 | 47.4% | — / 86 | shape-check, Luna leg |
| Shape-check | Groq | 9/1/10 | 31.6% | — / 99 | shape-check, Groq leg |
| Enrichment (2 sentences, 30–40 words) | Luna | 19/1/0 | 68.4% | 33 / 193 | enrichment §3 |
| Enrichment | Groq | 2/1/17 | 5.3% nominal (leg failed) | 30.0 / 187 (n=2) | enrichment §4 |
| Enrichment iter1 | Luna | 18/1/1 | 31.6% | 32 / 212 | iter1 §3 |
| Enrichment iter1 | Groq | killed at 9/20 by TPD; 2/5 measured pass | not recorded | not recorded | iter1 §4 |
| Prompts v3 | Luna | 19/1/0 | 21.1% | 20 / 117 | v3-test §4(a) |
| Prompts v3 iter1 | Luna | 19/1/0 | 5.3% | 18 / 114 | v3-iter1 §3 |
| DeepSeek bench pre-v3 (thinking OFF) | DeepSeek | 19/1/0 | 73.7% | 31 / — | bench, run 3 |
| DeepSeek bench v3 (thinking OFF) | DeepSeek | 19/1/0 | 15.8% | 26 / 138 | bench, v3 run |
| Ship leg (v3+iter1 + floor + em-dash ban) | Luna | 19/1/0 | 21.1% | 26 / 159 | ship §2 |
| Ship leg | DeepSeek | 19/1/0 | 21.1% | 32 / 177 | ship §2 |
| Article fixture, before (old prompt+gates) | Luna | 4/5 | 2.2 calls/article | 492 words avg (passing) | D1–D7 test §3–§4 |
| Article fixture, after D1–D7 | Luna | 3/5 | 2.6 calls/article | 479 words avg (passing) | D1–D7 test §3–§4 |
| Article fixture, iter1 | Luna | 4/5 | 2.6 calls/article | 440 words avg (passing) | iter1 §3–§4 |

## 2. Device patterns (short posts — ledger buckets, window 3)

Device = the ledger "device" (opening device) recorded per post.

| Batch / leg | direct | btc_contrast_open | range_lead | room_quiet | volume_lead | linger |
|---|---|---|---|---|---|---|
| Diagnostic Luna | 14 | 5 | 0 | 0 | 0 | 0 |
| Diagnostic Groq | 4 | 2 | 0 | 0 | 1 | 0 |
| Shape-check Luna | 14 | 4 | 0 | 0 | 0 | 0 |
| Shape-check Groq | 6 | 2 | 0 | 0 | 0 | 1 |
| Enrichment Luna | 13 | 5 | 0 | 1 | 0 | 0 |
| Enrichment iter1 Luna | 13 | 4 | 0 | 0 | 1 | 0 |
| v3 Luna | 13 | 4 | 1 | 1 | 0 | 0 |
| v3 iter1 Luna | 12 | 5 | 2 | 0 | 0 | 0 |
| Ship Luna | 10 | 4 | 2 | 3 | 0 | 0 |
| Ship DeepSeek | 15 | 0 | 0 | 4 | 0 | 0 |

**Pattern: `direct` dominates every leg (10–15 of ~19).** Second:
`btc_contrast_open` (2–5, Luna only; 0 on the DeepSeek ship leg).
`range_lead` and `room_quiet` are rare (0–4). `volume_lead` and `linger`
appear only on Groq legs (1 each). Enforcement fires are rare:
`device_reused` 1× shape-check Groq (SOL att 2, `volume_lead`), 1× ship
Luna (TRUMP), 2× ship DeepSeek (BMT, MUB `room_quiet`), 1× v3 iter1
Luna (TREE `range_lead`), 2× DeepSeek bench v3 (`room_quiet`).

**Status: watch item, not a failure mode.** `direct` is the residual
bucket — a post that fits no named device lands there. It has never been
fixed; the ledger still cannot tell a fresh `direct` opening from a stale
one.

## 3. Opening shapes (see `hooks.md` for the full story)

SHAPE_B ("It \<word\> \<number\>"): diagnostic Luna 31.6% → shape-check
5.6% → v3 0/19 → ship 0/19. SHAPE_A ("It…"): diagnostic Luna 42.1% →
shape-check 38.9% → v3 0/19. The shape check kills the formula; the v3
ban kills the "It" opening itself. Groq stays higher on both shapes in
every leg (diagnostic 71.4% / 42.9%).

## 4. Image families — convergence counts

| Family | Batch | Count | Verdict |
|---|---|---|---|
| guest and/or door | v3 Luna | 16/19 | Convergence — prompt examples became the default |
| guest | v3 Luna | 11/19 word-boundary (recount) | Convergence |
| door | v3 Luna | 10/19 word-boundary (recount); iter1 report table says 2 (see note) | Convergence |
| guest and/or door | v3 iter1 Luna | 4/19 | Fixed by deleting the two examples |
| promise | Ship Luna | 9/19; "like a promise" 8× | Convergence — floor side effect; one-line fix exists, not done (ship as-is) |
| crowd | DeepSeek bench v3 | 8/19 | DeepSeek default image |
| crowd | Ship DeepSeek | 14/19 | Worse under the 25-word floor |
| debt | Ship DeepSeek | 5/19 (new family) | Watch |
| empty house | v3 iter1 Luna | 3 (setting) | Watch |
| letter | Ship Luna | 3× ("like a letter") | Watch |
| hover | Diagnostic Groq / shape-check Groq | 2 / 3 | Groq habit |
| seven-day average | Enrichment Luna | 18/19 | Refrain — see §5 |
| seven-day | Enrichment iter1 Luna | 12/18 | Refrain, improving |

**Counting note (door):** the v3-iter1 report's comparison table lists v3
door = 2; a word-boundary recount of `prompts-v3-test/aggregate.json`
(8 Dec 2026) finds door in 10/19 and guest in 11/19, either in 16/19.
The "2" appears to count door-without-guest. Combined 16/19 is
consistent in both reports.

**Rule of thumb:** a family above ~25% of a batch is a convergence, not a
coincidence. Re-count after any prompt or floor change.

**Generic market imagery (30 Dec 2026, evolution proposal
20261230-053652):** do not use generic market imagery such as "the
tide"; any image must be specifically derived from this token's data
relation. The eval baseline's only failure was
`editorial_violation:the tide` — a stock image carrying no token
relation is template habit, not observation.

## 5. Number habits

**Raw-float ratios (16-digit volume ratios copied verbatim) — failure
mode, known.** Enrichment iter1 Luna: 6/18 passing posts carry them —
BNB "1.2903418271448432 times", SNDKB "1.4844218465561037 times", HIFI
"0.008419574566509188", BNX "0.011213021794253694", TREE
"2.2976443227990577 times", MUB "2.6118374778483737 times". Cause:
exact-figures instruction + per-sentence budget pushes full-precision
copy. Proposed follow-up (not decided): display rounding ("round ratios
to at most 2 decimals" — validates inside the 1% tolerance). Shipped
article RULES already say "round ratios to 2 decimals — never dump raw
floats like 0.6000000024000001".

**Spelled-out numbers escape validation — known gap, unfixed.**
`_NUMBER_RE` counts digits only, so spelled-out numbers escape the
2-number cap and snapshot matching. CRDOB v3: "Six points deeper than
Bitcoin" — let CRDOB pass in v3 after failing 3/3 in enrichment iter1.
DeepSeek bench v3: spelled-out numbers in 11/19 posts. DeepSeek ship
leg throughout ("A twenty percent climb…", "A sixth of a percent…").
Article side: RWUSD renders range position as "about two-thirds" /
"two-thirds" for 66.7% — accurate, untraced.

**"seven-day" vs "7-day" (Groq digit-counting trap) — failure mode.**
Luna writes "seven-day" spelled out; Groq writes "7-day average" with a
digit, and the "7" counts as a number token — pushing a 2-figure post to
3 and tripping `too_many_numbers`. Example: SNDKB att1 = 0.112% +
1.4844… + "7" = 3. Proposed fix (not implemented): "write seven-day,
never 7-day".

**Bare-negative sign-drop (CRDOB validator gap) — unfixed.**
`_NUMBER_RE` (`generators/shortpost.py:415`) has no leading minus, so a
bare negative figure is extracted as positive and can never match its
negative snapshot value. Only a unit-carrying negative validates
("-9.599%" passes; STRK proves it). CRDOB iter1 Luna, FAIL 3/3: att1
"It fell 7.839%…" (sign-drop: "fell" carries the sign); att2 "…-5.99
points…" (exact, WITH its minus — still fails); att3 "It dropped -7.839
over 24 hours…". Fix is validator-side (optional `-`) or prompt-side
("always attach % to a change figure") — both undecided.

**Invented figures recur — the prompt/data invites specific
fabrications.** Groq: "24.0" in 4 cases (MARSCOIN, SPK, TRUMP, WLFI),
"7.0"/"7%" in 3 (SPK, SNDKB, MUB). Luna/Groq overlap: 11.4% on WLFI,
7.5% on TREE from both. Enrichment Luna att1 inventions: AT 2.5, BMT
2.758%, BNB 29%, ETH 1.153%, HIFI 0.84%, ORDI 1.849%, SOL 1.47%, SPK
1.849%, STRK 9.6%, TREE 7.473%, TRUMP 15%, WLFI 11.4%/45%, BNX 1.12% +
68495034.0 — all converged on att2. V3 Luna att1 inventions: AT 2.5,
MEME 99%, ORDI 20.0, TRUMP 13.0 — all converged att2.

## 6. Retry reasons per batch (counts)

| Batch / leg | too_many_numbers | number_not_in_snapshot | shape_reused | opening_reused | device_reused |
|---|---|---|---|---|---|
| Diagnostic Groq (12 fails) | 9/12 (6× :3, 3× :4) | 3/12 final | 0 | — | 1 fire (SOL att2) |
| Diagnostic Luna | — | 10/19 cases invent on att1, all converge att2 | 0 | 0 | 0 |
| Shape-check Luna | — | STRK fail 3/3 (7.75, then 10%/2%, then 9.599%) | 2 (AT, SPK att1) | 0 | 0 |
| Shape-check Groq | 4/10 fails involve no shape rejection (pure numbers) | same family | 9 | 0 | 1 |
| Enrichment Luna | 0 | 13/13 retries (all `number_not_in_snapshot`) | 0 | 0 | 0 |
| Enrichment Groq (52 reasons) | 34 | 5 | 13 | — | — |
| Enrichment iter1 Luna (9 failed attempts) | 0 | 5 (WLFI 11.409%, ETH 1.153, CRDOB ×3) | 2 (HIFI, MUB) | 2 (BMT, BNX) | 0 |
| v3 Luna (4 retries) | 0 | 4 (all att1, all converge att2) | 0 | 0 | 0 |
| v3 iter1 Luna (1 retry) | 0 | 0 | 0 | 0 | 1 (TREE `range_lead`) |
| DeepSeek bench pre-v3 run 3 | 2 | 14 | 2 | 1 | 0 |
| DeepSeek bench v3 | 0 | 0 | 0 | 2 | 2 (`room_quiet` ×2) |
| Ship Luna (4 retries) | 0 | 4 (CRDOB 5.99, ORDI 20.0 ×2, WLFI 11.4%) | 0 | 0 | 1 (TRUMP) |
| Ship DeepSeek (4 retries) | 0 | 0 | 0 | 2 (CRDOB, TREE) | 2 (BMT, MUB `room_quiet`) |

**Reading:** on Luna the dominant failure is att1 number invention that
converges on att2; on Groq it is `too_many_numbers` that does not
converge (hints ping-pong: fix the shape → the numbers break; fix the
numbers → the shape returns). On DeepSeek v3/ship the retries are
ledger enforcement (`opening_reused`, `device_reused`), not numbers.

## 7. Provider profiles (short posts)

| Provider | Pass rate (best leg) | Dominant failure | Signature habit | Cost |
|---|---|---|---|---|
| Luna (Coarena gpt-6-luna) | 19/19 typical | Att1 number invention, converges att2 | "seven-day" spelled out; "promise" under the floor | ~$0.0008/case (ship leg $0.0128/20) |
| Groq (openai/gpt-oss-120b) | 9/20 shape-check; 2/20 enrichment | `too_many_numbers` (34 in enrichment); hints ping-pong | "7-day" digit; invented "24.0"/"7.0"; second sentence always adds a figure | $0 (free tier, 200k TPD rolling) |
| DeepSeek (deepseek-flash, thinking OFF) | 19/19 (v3 + ship) | Ledger enforcement, not numbers | "crowd" default image (14/19 ship); spelled-out numbers 11/19 | ~$0.0001/case (ship leg ~$0.0019/20) |

**Articles:** Luna only in practice. DeepSeek articles NOT viable
(thinking ON 5/21 combined, OFF 11/21, Luna 6/6 on v3; ON starves when
reasoning eats the 6000-token budget). Groq articles unmeasured on v3.

## 8. Views — what is actually known

**Growth Audit V2 baseline (15–25 Nov 2026, n=146, pre-short-post era):**
median **10.0** views, mean 21.85, 0 replies across 432 post-page
checks on the 146 posts. Max 104 is verified only for the pooled 00–06
UTC block (n=40), not as a confirmed overall max. Time-slot gradient in
that dataset: pooled 00–06 UTC median 51.5 (n=40) vs pooled 08–12 UTC
median 4.0 (n=24) — hour matters more than ticker there. Caveat from the
data memo: `score_24h` is the first check at age ≥24h (actual ages min
24.1h, median 31.4h, max 57.1h) — scores overstate a true 24h window.
Card views vs post-page views differ (median −1). Likes/shares/saves/
followers/post text/headlines/images uncaptured.

**5 Dec 2026 views check (Binance Square, single day):** median **197**,
mean ~199, range 46–400. Sourced only to the shannholmberg reference
doc §1. The "23 posts 2–5 Dec" scope and "15/23 ≥150" split from the
brief were NOT found in any file searched — treat as unverified.

**Success criteria (growth audit v2 §F.1):** primary — median ≥20
across the 14 primary posts (2× baseline median 10); secondary — ≥4 of
14 primary posts earn ≥1 reply (baseline 0 of 146); guardrail — no
primary post in the morning window scores <5 more than twice.

**Scale break — do not compare the two eras as a before/after without
noting this:** the Nov baseline (median 10) is 24h+ post-page scores; the
5 Dec check (median 197) is a single-day Square check. Different
methods, different eras.

**Gap:** no per-post text with view counts is preserved anywhere found.
The top-viewed posts' openings cannot be extracted. This is the
brain's biggest missing piece — the curator ritual's first job is to
start capturing post text + views together.
