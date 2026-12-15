# Rules — the living rule list

**Sources:** shipped `generators/post_generator.py` + `generators/json_validate.py`
(branch `refactor/chronicles-article-repetition-d1d7` @ `d964451`, snapshot
`bd54418`, deployed 8 Dec 2026 ~09:00 WIB); reports in
`~/workspace/your_files/` (style contract, growth audit v2, repetition
audit, D1–D7 test + iter1 + ship, DeepSeek ship, enrichment iter1);
`sq-alpha-shannholmberg-reference-20261208.md`.

**This file is also the "forbidden file".** Per the reference doc, every
editorial correction goes into one living forbidden list — that list is
this file (§7 + the bans in §§2–5). Do not start a second file.

**How to add a rule:** one line, one source, one date. If a rule is
superseded, mark it superseded with the date — do not delete the history.

## 1. Voice — Kartu Gaya Menulis

Sourced summary (dual-register, 1–3 short sentences, max 1 emoji;
Threads "saya", X "gue/gwe"). **Gap: the full card text was not located
— only this one-line summary is sourced.** Find the card and paste it
here before treating any voice detail as canonical.

House rules, all formats (growth audit v2 §G): every post ends with ONE
specific question (not "What do you think?" — a question with a number,
a choice, or a falsifiable claim); every post carries one checkable
number and its source; no post without a visual; length follows the
insight, not the template.

## 2. Short-post rules (shipped)

- **25-word floor** (min 25 words). Zyel, 8 Dec 2026 05:46 WIB: "Gas,
  pakai DeepSeek buat short post" + polish "(min 25 words, max 280
  chars, no em dash)". Enforced by validator gate `too_short_words`.
- **280-char cap** (max 280 characters including ticker).
- **Em-dash ban** — no "—" in model output. Enforced by validator gate
  `em_dash`. (The gloss "keliatan slop" was not found verbatim in any
  source read; the ban itself is sourced in the ship report.)
- **One cashtag per post, first line.** Never change the cashtag logic —
  clicks earn the W2E rebate. (Growth audit v2 §G house rules.)
- **No token name or symbol in the reply.** The model sees `${SYMBOL}`
  in the DATA heading but must not write it.
- **No opening with "It \<verb\>".** Prompt ban (v3) + retry hint; the
  validator shape check (`shape_reused:it_word_number`, window 3)
  catches the `It <word> <number>` form.
- **Numbers:** zero or one ideal, two at most, only DATA figures, traced
  to the snapshot with a sign-sensitive matcher. No invented
  events/motives/participants/causes. No predictions or recommendations.
  No generic disclaimer. Range position/width are shape, not citable
  amounts. Bitcoin only when divergence is the note. No explicit moral.
  No report-like writing. No repeated recent structure. No abstract
  philosophy unanchored in DATA.
- **Provider order (shipped 8 Dec):** DeepSeek (thinking OFF) > Luna >
  Groq for short posts. Articles stay Luna > Groq; DeepSeek never does
  articles.
- **Volume comparison without a stock phrase** (rebuild spec §6,
  15 Dec 2026): say "against its weekly average", "heavier turnover
  than usual", or the ratio figure alone — never "seven-day"/"7-day".
  The phrase measured 37% of short drafts (behaviour audit 15 Dec)
  and is an anchor-phrase penalty class in editorial scoring; the
  old digest line ("write seven-day, never 7-day") fought the
  penalty. The "7" still counts as a number, so neither spelling is
  used. Distilled into `distilled.md` §shortpost in the same commit
  (curator rule).

## 3. Article rules — hard bans (shipped RULES, `post_generator.py` ~:716)

- "Use only the RESEARCH PACK above. Never invent numbers, technical
  levels, catalysts, or market sentiment."
- "An interpretation is a view with reasons, not a trade instruction:
  never tell readers to buy, sell, hold, enter, or exit, and never
  present the article as financial advice."
- "No first or second person: no 'i', 'we', 'you'."
- "Do not mention related tokens unless directly relevant to the data."
- "$SYMBOL and all token tickers MUST be uppercase: $XRP not $xrp, $BTC
  not $btc" / "Volume format: use capital M, $106.0M not $106.0m"
- "Format numbers for reading: round percentages to 1 decimal, write
  money with $ and commas ($106.0M for millions), round ratios to 2
  decimals — never dump raw floats like 0.6000000024000001 or
  133.33333333333331%."
- "range_width_pct is (24h high - 24h low) / current price, as a percent
  — state that basis whenever you cite it."
- Headline: Title Case, never all-lowercase, never an ALL-CAPS word;
  never put the ticker in the headline.
- "State the comparison directly: never open a paragraph with a
  meta-sentence about the comparison itself."
- **Banned language (shipped):** "archaic or fake-Shakespearean
  language; forced king, empire, or war references; 'In the
  ever-evolving landscape'; 'That distinction matters'; repeating 'It
  remains to be seen'; and the template habits the text gate rejects:
  'leaves room for', 'size is not explanation', 'in plain terms', 'that
  gap prevents', 'neither can be asserted', 'go beyond the evidence',
  'that makes restraint', 'a lack of analysis'." Weighing/hedging habits
  the validator rejects: "'taken at face value', 'the available data
  suggests', 'a restrained ... interpretation is ... possible', 'the
  evidence supports a ... reading', 'this does not necessarily indicate',
  'on one hand', 'on the other hand'."

## 4. Article rules — D1–D7 (shipped 8 Dec 2026)

Zyel's 7 principles (brief, 8 Dec 2026 07:13 WIB): (1) one fact, one
primary home; (2) every paragraph must advance the argument or be cut;
(3) no forced section completion; (4) conflict needs genuine analytical
tension — why the same evidence supports two readings; (5) Unwritten
must add unresolved information, not a conclusion; (6) remove analytical
filler; (7) preserve factual integrity.

- **D1 — settlement Unwritten.** Unwritten states the specific
  unavailable information that would change the read + what each item
  would mean; no restatement, no summary close, no new snapshot numbers.
  PRINCIPLE amended: a gap is NAMED in Hidden Context; what its
  resolution would MEAN belongs in The Unwritten. "The stance is argued
  in the Conflict; The Unwritten states what would change it."
- **D1 tersirat (settled 8 Dec 2026, shipped).**
  Zyel: when there is no source, use implied meaning instead of stating
  it so to-the-point. Settlement content is UNCHANGED (1–2 missing items
  + what each would show + what it would mean) — only the delivery
  changes: folded into the image or the tension, never listed as "X
  would show Y". Boundary (principle 7): imply the absence of the key,
  never a false key — never imply a cause the record does not show.
  Settled by one Luna leg, 4/5 PASS (10 calls, $0.0158): all five
  Unwrittens name 2 missing items folded into the image/tension with
  two-way consequences and land on a closing image; zero cause
  implication, zero summary close, zero snapshot numbers. Honest
  degree: the checklist structure is gone, but the "would/could show"
  verb survives in 5/5 — the gain is in the landing and the weaving,
  not the verb.
- **D2 — figure-free Opening.** "State no number or figure in the
  Opening; name the tension in words only." DATA ROLES "opening fact"
  license line deleted.
- **D3 — conditional Development band.** 120–180 words for a full path /
  40–80 for a single move; "Tell the sequence and stop — never stretch a
  thin sequence to fill the band." Total floor 350 when the short band
  applies.
- **D4 — same-evidence Conflict.** "Both readings must argue from the
  SAME evidence: name the one fact or figure both readings turn on, state
  what each reading makes of it, and say what cannot yet be decided about
  it." Weighing carve-out `_HINGE_ALLOW` (three verb frames: "both
  readings (stop at|turn on|rest on) the same", "the same … supports two
  readings", "the same … leaves (both|the two) readings open") —
  match-level stripping, so a ranking smuggled into the same sentence is
  still caught.
- **D5 — missing-list cap.** `_gate_missing`: at most 2 UNAVAILABLE
  items may be named in Hidden Context — more is a catalogue
  (`missing_list_catalogue:hidden_context`); FILLABLE items exempt. Gate
  still requires ≥1 item named. Repair line (iter1, surgical): "Name at
  most 2 unavailable items from the MISSING list in Hidden Context.
  **Keep every other sentence of the Hidden Context unchanged; only
  shorten the missing-data sentence to name at most 2 items.**"
- **D6 — repair flow.** `_missing_section_block` passes one-line
  summaries, not full prose. Every block appends: "Do not restate any
  fact already stated in an earlier part; reference it by its value
  only."
- **D7 — filler.** Prompt line only, no gate: "Every sentence must carry
  a fact, a relation, a reading, or an open question. A sentence that
  only restates the stance or the move in prettier words is cut — clever
  phrasing is not information." No cheap deterministic check can judge
  this — stays prompt + human/QA review.

## 5. Derived arithmetic — accepted only if it recomputes (zyel decision (b), 8 Dec 2026)

- **Prompt RULES (verbatim):** "Figures computed from pack numbers are
  allowed only as exact arithmetic on pack numbers: the difference of two
  pack figures, or one pack figure divided by another and stated as a
  percent. A rounded restatement of a pack figure is allowed too
  ($16.76M for a $16,762,895.57 volume, '$16.76 million' spelled out).
  Anything else computed is invented — never compute from a number that
  is not in the pack."
- **Allowed ops (`_derived_match`):** kind "dollar" — value is a − b for
  distinct dollar keys, both present, a > b; kind "pct" — value is
  (a / b) × 100 for distinct dollar keys, b ≠ 0. Any other kind returns
  empty — no derivation accepted by default.
- **Tolerances:** derived dollars 1% relative (tighter than the 2%
  direct match); derived percents max(0.5pp, 1% relative) — 0.5pp covers
  whole-percent rounding (13% for a 13.43% ratio).
- **Excluded:** compound derivations (difference-then-ratio), ratios of
  percents, products, any operation on a non-pack number. A number that
  merely looks derived but matches no recomputation still fails.
- **Direct-first rule:** derived operands are credited only when the
  value matches no direct key (a `$0.47M` direct volume match also
  recomputes as volume-minus-price at 1% tolerance — unconditional credit
  caused a phantom `price` citation; regression test pins it).
- **Live evidence:** BTC $2,335.24 (43,663.35 − 41,328.11), CREAM 13%
  (276,098 / 2,056,406 = 13.4%), COMP "$16.76 million" — all accepted.
  Negatives still rejected ($5,000.00 matching no recomputation;
  $2,400.00 at 2.8% off; 14.5% at 1.07pp off; $3,663.35 from a non-pack
  40,000).

## 6. Validator gates — what they enforce (and must NOT be tightened)

- **Differentiation gate:** ≥5 new content words per part, pairwise
  content-word Jaccard ≤0.45. **Must NOT be tightened** — the fixed ETH
  after scores *worse* on both (Jaccard 0.143 → 0.253; new words down in
  every section) because pointers re-use vocabulary. The gates' job is to
  catch verbatim copying, not to measure argument development.
- **Repetition gate:** fires only on verbatim-ish overlap and on
  disclosure sentences repeated across sections; disclosure budget 0
  outside Hidden Context, ≤2 inside.
- **Progression gate:** ≥5 distinct numbers overall (tracer
  `_cited_number_keys`).
- **Weighing / ranking bans:** `_gate_weighing` — "no weighing language:
  the conflict shows two forces in prose, it does not label or rank
  readings." `_WEIGHING_PATTERNS` include `the evidence supports a [a-z
  ]+? reading`. Iter1 added **"better supported" / "best supported"** to
  `_WEIGHING_PHRASES` (the construction itself was missing, not just its
  hyphenated form). `_match_text` normalizes hyphens to spaces before
  matching (`text.lower().replace("-", " ")`) — "better-supported" is the
  same construction as "better supported". Evidence: the COMP sentence
  "That combination makes the bearish stance the better-supported account
  of this session." is now caught (`weighing_language:better supported` +
  `conclusion_in_body:conflict`).
- **Deliberately NOT built:** a claim-novelty gate (cannot be written
  deterministically and cheaply — the honest check is the fact-inventory
  table at QA time); a filler gate (same reason, D7).

## 7. Known gaps / unfixed — the living forbidden list

Record a gap here the moment it is found. Do not remove an item until it
is fixed in code and measured.

- **Bare-negative validator gap — UNFIXED.** `_NUMBER_RE`
  (`generators/shortpost.py:415`) has no leading minus, so a bare
  negative figure is extracted as positive and can never match its
  negative snapshot value; only "-X%" validates. Fix is validator-side
  (optional `-`); prompt mitigation "always attach % to a change figure".
  (Recorded from the standing record; not re-verified against shipped
  code in the brain build.)
- **Spelled-out numbers escape validation — UNFIXED.** Digits-only
  matching lets "Six", "two-thirds", "twenty percent" escape the
  2-number cap and snapshot matching (DeepSeek bench v3: 11/19 posts).
  Iter1 fixed only the spelled-out *unit* case ("$16.76 million"), not
  spelled-out *numbers*.
- **Raw-float ratios — KNOWN.** 6/18 enrichment-iter1 passes carry
  16-digit ratios. Follow-up (not decided): display rounding ("round
  ratios to 2 decimals", validates inside 1% tolerance). Shipped article
  RULES already say "round ratios to 2 decimals".
- **Catalyst-numbers collision (BTC $49,000) — DECIDED 8 Dec 2026
  (zyel: reword katalis + re-run Luna dulu).** The deck prompt said
  quote the catalyst verbatim; number gates reject any non-snapshot
  number, including numbers inside that verbatim quote ($49,000,
  $42,000 — "I called a $49,000 Bitcoin bottom. It fell below $42,000
  (cryptoslate)"). Chosen: option (b-revised) — name the catalyst's
  claim in words, without any figure from it; paraphrase the claim, do
  not quote its sentences; if the claim cannot be stated without a
  figure, name only the catalyst's topic (e.g. "a bottom call").
  Applied 8 Dec 2026: digest (`distilled.md` article section), deck
  rule + repair instruction (`generators/post_generator.py`), and the
  `deck_catalyst_not_verbatim` gate branch removed (deliberate,
  recorded weakening — the deck rule is prompt-only guidance now;
  gate 1 still blocks any catalyst figure in headline/deck). Bit the
  before leg once and the iter1 leg once; was the binding failure mode
  for BTC-shaped packs. Luna re-run leg (8 Dec 2026, head 2fce9de):
  3/5 PASS, 12 calls, $0.0198 (brain leg 5/5, 10 calls, $0.0172).
  Catalyst outcome: NAMED IN WORDS — the BTC deck named "a bottom
  call" in all 3 attempts (deck + hidden context), zero figure leaks
  ($49,000/$42,000 absent from every raw draft). BTC itself FAILED
  after 3 calls on unrelated gates (editorial "leaves room for",
  weighing language, deck_too_long at 148 chars, limitation outside
  hidden context) — no catalyst gate ever fired. CREAM also failed
  (repair call starved: finish length, content null; attempt-1
  82.6% computed figure rejected by gate 2). Full comparison in
  `~/workspace/your_files/sq-alpha-content-brain-wiring-catalyst-20261208.md`.
- **Soft-ranking variant "favors a bearish account" — UNFIXED.**
  COMP iter1 Conflict P2: "That combination favors a bearish account in
  which selling pressure carried greater weight than the later rebound."
  Slips both gates — weighing phrases are "favor the bearish" (with
  "the") and paragraph markers "favor the"/"favors the" (with "the");
  "favors **a** bearish account" matches neither. Fix candidate: add the
  "favors/favours a \<stance\> account" family to the markers.
- **Repair-round lowercase paragraph starts — KNOWN, cosmetic.**
  ALGO, CREAM, RWUSD iter1 Conflict paragraphs all start lowercase;
  COMP's Conflict — the only one never repaired — starts capitalized.
  Plausible mechanism: the multi-field repair prompt's conflict block
  does not restate the capitalization rule the main prompt's RULES state
  once. Ungated, no pass/fail effect. Fix candidate: restate the
  capitalization rule in the repair blocks.
- **Chronicle-vs-Conflict contradiction — OPEN, needs zyel's call.**
  Chronicle frame says "Do not force a bull-vs-bear conflict"
  (`story_arcs.py:116–118`); Conflict contract mandates two paragraphs,
  positive then cautious, for every article. D4 is the minimal fix (two
  paragraphs argue the same evidence). Fuller fix — single-paragraph
  Conflict or no separate Conflict for chronicle — is a design decision
  (r2 open question #1).
- **Filler gate / claim-novelty gate — CANNOT be written
  deterministically.** See §6. Honest check is the fact-inventory table
  at QA time or a strong-model reviewer.
- **Tracer quirk.** `_cited_number_keys` sees the after Conflict's
  numbers ("0.64 of its average") but not the before's ("0.64 volume
  ratio") — purely on unit phrasing. If the progression gate's "≥5
  distinct numbers" is ever re-interpreted as argument quality, this
  becomes a loophole.
- **D5 repair instruction is a nudge, not a guarantee.** BTC round 2
  carried the surgical line yet returned the full 7-item catalogue; COMP
  round 1 over-trimmed to `missing_data_not_named`. Paraphrase escapes
  verbatim matching in both directions.
- **Conflicts thinning (watch item).** Passing-article length fell 479 →
  440 words avg (before → iter1); shortening concentrates in the
  Conflict (RWUSD 77, CREAM 89 words vs the 120–180 prompt band) —
  prompt bands only, no gate. If conflicts keep thinning, the 120–180
  band may need a floor gate of its own in a later round.
- **Groq short-post numbers — failure mode, not a rule.** Groq cannot
  write a figure-free second sentence; retry hints ping-pong without
  converging (`too_many_numbers` 34 in the enrichment leg). The
  Groq-specific fix ("write seven-day, never 7-day" + per-sentence
  budget) is superseded by the §2 volume-comparison rule (15 Dec
  2026: neither spelling); the narrow-Groq-role decision is still
  open (zyel's call).
- **"direct" device bucket — watch item.** Dominant in every leg
  (10–15/19). A post that fits no named device lands there; the ledger
  cannot tell a fresh `direct` opening from a stale one.

### Trial log

No open trials. (The D1 tersirat trial was settled and moved into §4 D1 on ship, 8 Dec 2026.)

## 8. Superseded rules (history — do not delete)

- **Unwritten as summary close — SUPERSEDED 8 Dec 2026 by D1.** Old
  contract: "return to the tension the opening raised and close the
  reading — No new facts, no new numbers." Replaced by the settlement
  wording (§4 D1).
- **Opening may carry one figure — SUPERSEDED 8 Dec 2026 by D2.** Old
  DATA ROLES line: "opening fact: the one number that earns attention."
  Deleted.
- **Development 120–180 words always — SUPERSEDED 8 Dec 2026 by D3.**
  Now conditional (120–180 full path / 40–80 single move).
- **Missing list: name all items — SUPERSEDED 8 Dec 2026 by D5.** Old
  behaviour: gate required ≥1 with no cap; ETH before named all 7. Now
  capped at 2 unavailable.
- **"Never compute new figures" — REJECTED 8 Dec 2026 (zyel decision
  (b)).** The alternative to §5. Derived figures are accepted when they
  recompute from the pack.
- **Second-figure guidance — DROPPED 8 Dec 2026 (iter1 drop rule).**
  Brain leg: "a second figure is welcome" pushed DeepSeek to invent a
  second figure (retry 21.1% → 52.6%, 3 fails). Iter1 reword ("ONLY
  when you copy it exactly from the DATA; if you are unsure of a
  figure, cite none") cut number invention (number_not_in_snapshot
  9 → 4, too_many_numbers 2 → 0) but retry stayed 42.1% (> ~40%), so
  the line was dropped per the pre-authorized rule and a drop leg
  re-ran to measure whether the specificity gain survives without it.
- **n=2 opening key — REJECTED 6 Dec 2026 (diagnostic).** Would have
  caught only 3/19 Luna at +15.8pp retry. Do not implement.
- **5 Dec editorial refinement (`58ef60e`) — KEEP but NOT DEPLOY (zyel).**
  Its deployable content lives on as D5; the rest stays out unless zyel
  changes the decision. Same for the repair-loop experiment (`28cd193`).
