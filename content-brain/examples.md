# Examples — best real posts and articles, verbatim

**How to read the labels** (see README): **LIVE** = actually posted or
written/edited by zyel. **TEST OUTPUT** = generated in a 20-case
diagnostic batch; passed (or failed) validation, never posted.
**HAND-WRITTEN EXEMPLAR** = written by hand under the shipped rules to
demonstrate the shape. **ZYEL TARGET** = zyel's own target rewrites.

**Sources:** `sq-alpha-shortpost-style-contract.md`,
`sq-alpha-article-repetition-audit-20261208.md`,
`sq-alpha-article-repetition-d1d7-iter1-20261208.md`,
`sq-alpha-shortpost-opening-diagnostic-20261206.md`,
`sq-alpha-shortpost-enrichment-20261207.md`,
`sq-alpha-shortpost-enrichment-iter1-20261207.md`,
`sq-alpha-prompts-v3-iter1-20261207.md`,
`sq-alpha-deepseek-shortpost-ship-20261208.md`;
batch aggregates in `~/workspace/`.

## 1. Zyel's six target examples (ZYEL TARGET — style contract §2, 6 Dec 12:19 WIB)

"The editorial TARGET — not a formula to force every post into."
Target: feel like an analyst's observation, not a bot reading a
dashboard. Short, with contrast, each post with a different rhythm.

1. **GAINERS — $ASTER** (new target example, not a live post):
   > A 12.6% gain has brought it close to its 24-hour high, with little of the advance given back so far.
2. **GAINERS — $SOXSB** (the live 6 Dec 02:36 post, verbatim):
   > It's perched just a third of the way up from the day's low, yet still logged a 2.38% rise to 46.43.
3. **HOT — $PAXG** (zyel's edited target version of the live 5 Dec post):
   > It hovers near the top of a narrow range. Price barely moved, up 0.5%, while volume climbed to almost twice its weekly norm. More activity, almost no movement.
4. **HOT — $TAO** (zyel's target version, near-verbatim of the live post):
   > Volume reached roughly 1.6 times its 7-day average, but price gained just 0.554%. Lots of activity, little distance.
5. **HOT — $XAUT** (zyel's edited target version of the live 5 Dec post):
   > It remains just shy of its daily ceiling, up 0.8% as trading volume approaches twice its weekly norm. The broader market slipped sharply, but this one barely budged.
6. **ALPHA — $SOXSB** (same SOXSB data as the GAINERS post, different reading):
   > It's only a third of the way above its daily low, despite gaining 2.38% to 46.43. The move is positive, but its position in the range tells a quieter story.

**What to preserve (contract §2):** "The opening can be position,
movement, or activity. There is a relationship between the data, not just
a list of numbers. The close can be sharp, like 'Lots of activity, little
distance.' Not every post needs a metaphor or a poetic sentence."

**Pattern (observed, not assumed):** zyel's edited PAXG and XAUT versions
both DROP the poetic close ("a quiet crowd that refuses to disperse",
"The silence at the top feels oddly persistent") and replace it with a
sharp, data-grounded close ("More activity, almost no movement", "The
broader market slipped sharply, but this one barely budged"). **The
metaphor is optional; the contrast is mandatory.**

Reference forms (same four posts in their live/earlier forms, with the
poetic closes): PAXG — "$PAXG: it hovers near the top of a narrow band,
its price barely nudged up 0.5% while volume swells to almost double the
weekly norm, a quiet crowd that refuses to disperse." XAUT — "$XAUT: It
hovers just shy of its daily ceiling, a modest 0.8% rise while trading
hands swell to nearly double the weekly norm. The silence at the top feels
oddly persistent." TAO — "$TAO: Volume was about 1.6 times its 7-day
average; the price gained just 0.554%. Lots of activity, little distance."
SOXSB — "$SOXSB: It's perched just a third of the way up from the day's
low, yet still logged a 2.38% rise to 46.43." Compatibility check: none
of the four is SHAPE_B, so the shape check rejects none of them.

## 2. Live incident pair — the anti-example (LIVE)

Groq, 5–6 Dec 2026 — the formula that triggered the opening diagnostic
(see `hooks.md` §3):

> $SNXXB (5 Dec 22:39): "It jumped 17.1% in 24 h, trading near the top of its range as volume was 1.4 × its weekly average."
>
> $ACT (6 Dec 00:30): "It jumped 16.2% while trading three-quarters up its daily range, and volume was about 2.65 times the weekly average."

## 3. Zyel's five ALGO article examples (ZYEL TARGET — r2 §7, 6 Dec 12:19 WIB)

- **01 Opening — The Event:** "$ALGO's advance stands out against Bitcoin's fall, and the record gives no reason for it."
- **02 Development — The Price Path:** "Twenty-four hours ago the token traded at $0.0949. It then slipped to $0.0921 before recovering to a high of $0.1169."
- **03 Hidden Context — What the Numbers Reveal:** "Volume reached 2.48 times its seven-day average. That confirms unusually high participation, but the record contains no holder-flow data to show which side drove it."
- **04 Conflict — Two Readings, One Evidence:** "The elevated volume and position near the top of the range could describe a move with genuine participation. But the same wide range and elevated activity could also describe a sharp spike whose direction of flow remains unknown."
- **05 Unwritten — What Remains Unknown:** "A confirmed catalyst could explain the move; holder-flow data could reveal whether the activity was accumulation. Until then, the advance is visible, but its driver remains unresolved."

Editorial character table (zyel): Language — Natural, analytical, not
stiff; Narrative — Observation-first, developing gradually; Numbers —
Have a function, not decoration; Interpretation — Appears in Conflict;
Ending — Leaves a fact-based question; Repetition — Each section brings
new information.

## 4. ETH article — the article exemplar (HAND-WRITTEN EXEMPLAR)

Source: `sq-alpha-article-repetition-audit-20261208.md` §5.1. Written by
hand under D1–D7. The before version (the production article posted
06:44:12 WIB 8 Dec 2026, recovered from the VPS LLM cache) is in the
audit report §1.2 — read it there for the contrast; it is not repeated
here. Measured comparison: 502 → **483 words** (−4%); paragraphs adding
new information **3/6 → 6/6**; 4 new analytical claims; filler sentences
1 → 0; all 16 snapshot facts preserved; both pass all production gates.
Title: "The Token Edges Up, but Its Session High Recedes" · Stance:
NEUTRAL · Headline: "The Token Edges Up as Its Earlier High Recedes" ·
Deck: "A small advance on thin volume, with the session high already
hours behind the close."

**Opening (67 words):** "$ETH's session ends higher than it began, and
the price gave back part of its climb before the snapshot. The gain is
real and small; what it means depends on reading the thin volume right,
and the record offers two ways to read it. The market rose further than
the token did, so the advance belongs to a session that moved with the
market rather than ahead of it."

**Development (59 words):** "Twenty-four hours ago the token stood at
$1,431.62. Its low arrived at that same price twenty-three hours ago, and
the high reached $1,504.27 fifteen hours ago before the price settled at
$1,454.88. The total move over the day is 1.3%. The low equal to the
start is the session's one clean fact: the token never traded below where
it began."

**Hidden Context (140 words):** "Volume over the 24 hours was $832.6M,
0.64 of the seven-day average of $1.3B: the session was traded, but below
its usual participation. Against Bitcoin's 3.3% gain the token's 1.3%
leaves it 2.0 points behind, so the advance belongs to a market that rose
further, not to the token alone. At $1,454.88 the token sat 37.5% of the
way from the 24-hour low of $1,416.83 to the high of $1,518.35, but those
extremes are not the path's: the session low and high were $1,431.62 and
$1,504.27, so the range position is measured against moves the hourly
tape never recorded. What the record does not contain matters here. No
catalyst is identified. No holder-flow data shows whether the thin volume
was buying or selling, and no order-book depth shows whether the retreat
from the high met active selling or thin bids."

**Conflict, paragraph 1 — positive (62 words):** "On the thin side, the
volume reads as a session that was not chased. The low held at the
starting price and the high at $1,504.27 stands as the session's own
crest, reached without the market's full attention; the endpoint at
$1,454.88 remains above the start. A rise that keeps its floor and keeps
its gain, on volume at 0.64 of its average, is a quiet tape, not a forced
one."

**Conflict, paragraph 2 — cautious (75 words):** "On the same evidence,
the volume reads as a session that was not backed. The token lagged
Bitcoin by 2.0 points and sits below its session high, and its 37.5%
range position is measured against extremes the hourly tape never
recorded, so the position cannot settle whether the token is nearer its
floor or its ceiling. Both readings stop at the same thin volume, and
neither can claim it: the record shows the volume was low, not what the
low volume was."

**Unwritten (80 words):** "What the record cannot settle is what the thin
volume was. Holder-flow data would show whether it was selling into the
rise or buying too little to matter; selling into the rise makes the
endpoint a pause, buying too little makes it a gain without a base.
Order-book depth would show whether the retreat from the session high met
active selling or simply thin bids. Until one of those arrives, the
advance is a fact and its meaning is not."

**Invalidation (JSON only, unchanged):** "A decisive move above the
reported 24-hour high, accompanied by volume exceeding its 7-day average,
would prove the neutral stance wrong."

**Why it works:** every paragraph does a job no other paragraph does —
Opening frames the tension in words only; Development states the sequence
and stops at 59 words; Hidden Context adds the mismatch *implication*
(37.5% measured against moves the tape never recorded); Conflict argues
both readings from the same thin volume with an explicit hinge; Unwritten
names two settlement consequences instead of summarizing. The four new
analytical claims (audit §5.3): (1) low==start as evidence for the
positive reading; (2) the mismatch implication; (3) the hinge; (4) the
two settlement consequences.

## 5. Iter1 fixture paragraphs — D1–D7 shape, model-written (TEST OUTPUT)

Source: `~/workspace/article-repetition-d1d7-iter1/after/articles/`
(iter1 leg: 4/5 PASS, real Luna). Each article's word count + outcome in
`post-patterns.md` §1.

**ALGO — same-evidence Conflict, paragraph 2 (456 words, PASS):**
> The same 99.2% position can also describe a snapshot close to the range's upper extreme, rather than a level the token has shown it can hold. From that figure alone, it cannot yet be decided whether the move is continuing or the sequence has simply paused near its top.
Note: lowercase start — the known repair-round lowercase issue (see
`rules.md` §7).

**COMP — same-evidence Conflict, paragraph 2 (509 words, PASS):**
> The same 6.38-times-average turnover can instead be read beside the reported -26.4% decline and the token's underperformance of Bitcoin: heavy activity accompanied a steep loss, and the recovery stopped below its earlier mark. That combination favors a bearish account in which selling pressure carried greater weight than the later rebound. The turnover figure records intensity, but by itself cannot decide whether the burst marked buying meeting supply or selling overwhelming bids.
Note: carries the UNFIXED soft-ranking variant "favors a bearish
account" (see `rules.md` §7) — the paragraph is otherwise the intended
shape, which is why it is kept here with the flaw flagged, not hidden.

**RWUSD — same-evidence Conflict, paragraph 2 (406 words, PASS):**
> The same 2.16-times-average turnover can also reflect heavy two-sided trading, with elevated circulation but no clear directional pressure implied by volume alone. Whether that activity represented net demand or simply more exchange remains undecided.

**CREAM — settlement Unwritten (389 words, PASS):**
> Order-book depth would show whether the advance met substantial resting liquidity or moved through a shallow book; the former would strengthen the bullish interpretation, while the latter would make the price signal less durable. Holder flows would show whether ownership was accumulating or distributing during the move. Evidence of accumulation would reinforce the stance; distribution alongside the advance would weaken it. Participation would answer more than another label for the cause.

## 6. Winning short posts (TEST OUTPUT)

All pass validation; observation-first, contrast-driven, varied openings.
Word counts = body words; chars = full post incl. `$SYM:`.

**$SPK — enrichment iter1, Luna (2 calls, 37 words, 216 chars):**
> $SPK: It outpaced Bitcoin by 6.925 points as the benchmark fell, a clean split behind its daily gain. The price remains near the lower end of its day's range, making the gain less emphatic than its headline suggests.
Why strong: sentence 1 carries one fact (BTC-relative outperformance);
sentence 2 adds genuinely new info (range position) instead of
restating. Cited in iter1 report §5 as "Good". Note: opens "It \<verb\>"
(SHAPE_A, not SHAPE_B — no number in 3rd position).

**$MEME — enrichment iter1, Luna (39 words, 236 chars):**
> $MEME: A near-doubling still left it below the midpoint of its wide daily range, whose high reached 0.0011. The price's position leaves the gain looking less complete than its scale suggests, with more of the day's range still above it.
Why strong: contrast between the scale of the gain and the range
position; sentence 2 extends the observation rather than repeating it.
"A near-doubling" avoids the invented-precision trap (no fake %); the one
figure (0.0011) is a real snapshot high.

**$STRK — enrichment iter1, Luna (1 call, 28 words, 174 chars):**
> $STRK: The 24-hour change stands at -9.599%, leaving it near its session low. Turnover is running well above its seven-day norm, so the retreat is anything but thinly traded.
Why strong: the "-X%" form that validates (see `rules.md` §7
bare-negative gap); two-sentence contrast (sharp fall + heavy turnover
= not a thin retreat). Passed in 1 call — the only 1-call pass singled
out in that report's editorial read.

**$ETH — ship leg, Luna (30 words, 174 chars):**
> $ETH: The fuel of a programmable ledger sits closer to the day's floor than its ceiling, with trade below its weekly habit, like a promise still kept after the house empties.
Why strong: position + activity contrast in one sentence, no "It"
opening, identifiable ("programmable ledger" → ETH) without naming the
token. Weakness: one of the 9/19 ship-Luna "promise" convergences —
strong alone, samey in a feed.

**$SPCXB — ship leg, DeepSeek (33 words, 185 chars):**
> $SPCXB: A held line near the top while the broader market fell: the loyal guest who stays at the table after everyone else has left, still seated, still certain the evening is not over.
Why strong: contrast (held line vs falling market) carried by one image;
no number invention, no "It" opening. Weakness: "guest" image — the
family v3 iter1 removed from Luna's prompt survives as DeepSeek's
default.

**Also strong (v3 iter1 Luna, short-form 1-sentence voice):**

- `$MEME: A joke minted into a coin nearly doubled, then settled nearer the day's floor than its ceiling, like a firework's paper shell after the burst.` — 25 words, 149 chars. Identifiable-category opening ("a joke minted into a coin") without naming.
- `$BNX: The game-world token's daily trade was a sliver of its weekly norm, a save point still lit in an empty level.` — 21 words, 115 chars. "Sliver" is exact (volume ratio 0.011) — same device as enrichment BNX ("only a sliver of its seven-day average").

## 7. Failed hooks — anti-examples (TEST OUTPUT, failed attempts)

**Groq enrichment $MEME — `too_many_numbers` 3/3:**

- att1 (6 numbers): "It surged 98.6% in 24 h, climbing from a low of 0.000288 to a high of 0.0011, while Bitcoin fell 1.8%. Its 24 h volume was 6.75 times the 7-day average, a rare spike."
- att2 (3 numbers): "It surged 98.6% in 24 h as volume spiked to roughly 6.75 times its 7-day average. The price still sits in the lower third of its daily range."
- att3 (3 numbers): "It surged 98.6% in 24 h, yet its price stayed in the lower third of a 138%-wide session range. Volume spiked to roughly 6.8 × the seven-day average."
- Failure: even after the hint, sentence 2 always adds one more figure.
  Groq cannot write a figure-free second sentence. Source: enrichment
  report §4, "Exhibits".

**Groq enrichment $AT — shape → numbers → shape ping-pong:**

- att1 (`shape_reused`): "It surged 20.5% in 24 h, pushing price to 87% of the day's range near the high. Meanwhile volume was 2.54 times the 7-day average, outpacing Bitcoin's 1.8% drop by 22.4 points."
- att2 (`too_many_numbers:5`): "The token surged 20.5% in 24 hours, climbing to 0.0581 and ending at 87% of the day's range, barely below the high. Its trading volume was 2.54 times the 7-day average."
- att3 (`shape_reused`): "It surged 20.5% while staying near the top of its 20.5%-wide session range. Its 24-hour volume was 2.54 times the 7-day average, a clear spike in activity."
- Failure: fix the shape → the numbers break; fix the numbers → the
  shape returns. Retry hints do not converge on Groq. Source:
  enrichment report §4.

**Groq enrichment $STRK — shape → numbers → shape + invented absolute volume:**

- att1 (`shape_reused`): "It slid 9.6% in 24h, ending near the session low at 0.02618, while its price range spanned just over 13% of the level. Meanwhile volume surged to 1.8 times its 7-day average, reaching about 4.33 million." ("4.33 million" is not in the snapshot — the DATA carries ratios, not absolute volume.)
- att2 (`too_many_numbers:5`): "The token traded just above its 24-hour low, holding at 0.02618 while shedding 9.6% in a day. Meanwhile, 24-hour volume was 1.79 times the weekly average, overall outpacing the broader sell-off."
- att3 (`shape_reused`): "It slipped 9.6% in 24h, landing just above the session low despite a modest price range. Its volume was 1.79 × the 7-day average, a slight uptick against a broader sell-off."
- Source: enrichment report §4.

**Luna enrichment retry pattern (modal failure, not one verbatim fail):**
attempt-1 invented figure by rounding/re-derivation (`-9.599` → `9.6%`,
`-14.946` → `15%`), fixed on attempt 2 every time. Source: enrichment
report §3.
