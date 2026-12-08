# Skeletons — article + short post

**Sources:** shipped `generators/post_generator.py` (PARTS contracts ~:707–722,
PRINCIPLES ~:680–686, RULES ~:716–722), branch
`refactor/chronicles-article-repetition-d1d7` @ `d964451`, snapshot `bd54418`,
deployed 8 Dec 2026 ~09:00 WIB; `sq-alpha-article-repetition-audit-20261208.md`;
`sq-alpha-prompts-v3-test-20261207.md` / `sq-alpha-prompts-v3-iter1-20261207.md`;
`sq-alpha-deepseek-shortpost-ship-20261208.md`;
`sq-alpha-five-functions-design-20261206-r2.md` (design-only — see §3).

## 1. Article skeleton — "The Chronicle" (SHIPPED, D1–D7 + iter1)

Five sections + a JSON-only invalidation. Total band
`LONGFORM_TARGET_WORDS = (450, 700)` (`config.py:325`, prompt-only, no gate
enforces the total). Header: "Each part has one job; do that job and
nothing else. … Every part MUST be at least 30 words (THE UNWRITTEN at
least 25)". Floor is 350 when the Development takes the short band.

| # | Section | Job | Length band (shipped) | Operative prompt wording (verbatim, short quotes) |
|---|---|---|---|---|
| 1 | THE OPENING | Name the event; name the central tension, in words only | 60–100 words, one paragraph | "the most meaningful or most unusual verified event in the pack — never a mechanical price, percentage, or volume summary. **State no number or figure in the Opening; name the tension in words only (the move, the volume, the market) and let Development state the figures.**" (D2) |
| 2 | THE DEVELOPMENT | Evidence in chronological order from path facts | **120–180 words** when the pack has a full path with distinct events; **40–80 words** when the path is a single move with no distinct events (D3, conditional) | "verified events in chronological order, told from the research pack's path facts — the 24h-ago price, the session low and high with the hours at which each occurred, and the sequence between them. … **Tell the sequence and stop — never stretch a thin sequence to fill the band.**" |
| 3 | THE HIDDEN CONTEXT | The numbers' home (volume vs 7d avg, BTC-relative, range position) + single home for discrepancy / limitation | 100–160 words | "the numbers' home — volume vs its 7-day average, performance vs BTC, and the position in the 24h range — and the single home for any discrepancy or limitation in the record. … Name missing data here, specifically, from the MISSING list in the research pack. No other part names a limitation." |
| 4 | THE UNWRITTEN CONFLICT | Two readings of the SAME evidence, two paragraphs (positive, then cautious) | 120–180 words | "the strongest evidence-supported positive reading AND the strongest evidence-supported cautious reading, developed in prose — no BULL or BEAR headings. … Reuse numbers only as brief pointers, never re-explained. **Both readings must argue from the SAME evidence: name the one fact or figure both readings turn on, state what each reading makes of it, and say what cannot yet be decided about it.** … never label either side as 'the X reading', never rank the interpretations against each other, and never close with an 'on balance' verdict." (D4) |
| 5 | THE UNWRITTEN | Settlement: what unavailable information would change the read, and how | 50–80 words | "state the specific unavailable information that would change the read, and how. Name 1–2 items from the MISSING list, say what each would show, and what it would mean for the stance if it arrived. Do not restate the session's facts and do not close with a summary of the article. No new snapshot numbers. Must end with terminal punctuation — a period, closing on a restrained observation or impression, never a question." (D1) |

**INVALIDATION** — "one sentence, JSON field only — never printed in the
body, and not counted in the parts total: the single condition that would
prove the stance wrong."

**PRINCIPLES (verbatim, shipped):**

- "Every part must add information no earlier part stated."
- "Every paragraph must move the story one step further, never restate a
  fact with different synonyms."
- "Every sentence must carry a fact, a relation, a reading, or an open
  question. A sentence that only restates the stance or the move in
  prettier words is cut — clever phrasing is not information." (D7,
  prompt line only, no gate)
- "A limitation is stated once, in Hidden Context only."
- "Separate fact, interpretation, speculation: a fact is a RESEARCH PACK
  number; an interpretation is a read labeled by its reasons; speculation
  names the unknown and the specific datum that would resolve it. A gap is
  NAMED in Hidden Context; what its resolution would MEAN for the stance
  belongs in The Unwritten." (D1 amendment)
- "State a conclusion when the data supports it: the article argues the
  stance above — the stance is argued in the Conflict; The Unwritten
  states what would change it. The conclusion never lives inside the
  opening, the development, or the hidden context." (D1 amendment)
- "Missing data is named specifically, from the MISSING list in the
  research pack — never 'limited data' in the abstract."

**DATA ROLES (shipped):** "numbers enter the narrative by role, not by
inventory: baseline / turning point / supporting evidence / unresolved
evidence. NOT every number must enter the narrative — a number with no
role stays out of the prose; the key metrics live in the record line, not
in the story." The old "opening fact: the one number that earns
attention" license line was DELETED by D2.

**CHRONICLE CRAFT (shipped):** "Relation over report: let two facts stand
side by side … and let the gap speak." / "Sequence is the plot: what
happened first, what changed, where it ended." / "Concrete over abstract:
one human, physical image per part at most … only if it comes from the
arc. Never decorate." / "Dry wit sparingly. One wry line per article is
enough." / "Restraint: the unwritten part of the story is what the reader
finishes themselves."

**Zyel's five questions (the most important principle, r2 §7):** What
happened? (Opening) / How did it develop? (Development) / What is hidden
behind the numbers? (Hidden Context) / What are the two possible readings?
(Conflict) / What is not yet known to distinguish them? (Unwritten).
"Do not force the word count… Better 430 words with a function than 600
words repeating numbers in a lab coat."

## 2. Short-post skeleton — "The Unwritten Notes" (SHIPPED, v3+iter1 + 8 Dec polish)

Provider order (shipped 8 Dec 2026): DeepSeek (thinking OFF) > Luna >
Groq. Articles stay Luna > Groq; DeepSeek never does articles.

**Shape:** one paragraph, one sentence in the v3 voice (two sentences in
the older enrichment voice — not production). Minimum **25 words**,
maximum **280 characters including ticker**. No em dash "—".

**Working method (v3):**

1. Find the single most specific checkable fact belonging to this token.
2. Ask which human situation the behavior resembles; pick one image;
   leave its meaning unsaid.
3. Fuse fact and image so the data is the metaphor.
4. Cut clauses stating the moral.
5. Test that a stranger gets a mood and a chart-checking reader gets the
   meaning.

**Hard rules (shipped):** at least 25 words, at most 280 characters
including ticker, one paragraph, no headings/labels/commentary, zero or
one number ideal and two at most, only DATA figures, no invented
events/motives/participants/causes, no predictions or recommendations, no
generic disclaimer, no token name or symbol in the reply, no opening with
"It \<verb\>", no explicit moral, no em dash, range position/width are
shape rather than citable amounts, Bitcoin only when divergence is the
note, no report-like writing, no repeated recent structure, no abstract
philosophy unanchored in DATA. The model sees `${SYMBOL}` in the DATA
heading but must not write the name/symbol in the reply.

**Measured shape of the shipped voice** (ship leg, 20 cases, Luna /
DeepSeek): 19/1/0 pass each; retry 21.1% each; median 26 words / 159
chars (Luna), 32 words / 177 chars (DeepSeek). `too_short_words` and
`em_dash` fired 0 times across 47 calls — the prompt instruction alone
moved both medians above the floor on attempt 1.

## 3. Shipped vs design-only — do not confuse them

- **SHIPPED:** D1 settlement Unwritten, D2 figure-free Opening, D3
  conditional Development band + total floor 350, D4 same-evidence
  Conflict + `_HINGE_ALLOW` carve-out, D5 missing-list cap ≤2
  unavailable, D6 repair flow passes one-line summaries, D7 filler
  principle line; iter1: derived-arithmetic acceptance, surgical D5
  repair line, hyphenation fix.
- **DESIGN-ONLY (r2, `sq-alpha-five-functions-design-20261206-r2.md`):**
  "Status: DESIGN ONLY, revision 2 (r2), for zyel's re-review. No code
  changed, no branch created, no push, no deploy. This revision is NOT
  build approval." Its per-section functions + no-overlap prohibitions
  are the design reference; only the D1–D7 subset extracted from it is
  shipped. R2 elements NOT shipped as written: the full five-functions
  contract, frame `hidden_context`/`conflict` lines (open question #1),
  the §5 distinctness test dimension, the sentence-level repair extension
  (deferred). Note: r2's Unwritten (§1.5) still said "return to the
  tension … close the reading … No new facts, no new numbers" — D1
  superseded that with the settlement wording.
- **HELD (zyel: KEEP but NOT DEPLOY):** the 5 Dec editorial refinement
  (`58ef60e` — "name the 1–2 most consequential missing facts, never the
  full catalogue") and the repair-loop experiment (`28cd193`). Their
  deployable content lives on as D5 and D6; the rest stays out unless
  zyel changes the decision.
