# Content Brain — distilled digest (derived, not source of truth)

**What this is:** the compact, machine-readable digest of the five brain
files in this folder (`hooks.md`, `skeletons.md`, `post-patterns.md`,
`examples.md`, `rules.md`). The five files are the source of truth; this
file is derived from them by hand. The generator loads THIS file at
runtime (`generators/content_brain.py`) — never the five files directly,
because they are prose with tables and verbatim examples and carry no
stable machine markers.

**Curator rule:** when a brain file changes in a way that affects
generation, re-derive the affected section below in the same commit
(or the same weekly ritual pass). Each bullet cites its brain source
so a re-derivation can be checked line by line. Do not add a line here
without a source in the five files.

**Size budget:** each section stays under ~160 words (~250 tokens).
The short-post prompt is ~966 tokens and the article prompt ~2,921;
the full brain is ~18,500 tokens and must never be injected whole.

## shortpost

Sources: `hooks.md` §6–§7, `post-patterns.md` §4–§5, `examples.md` §1, §6,
`rules.md` §2, §7, `skeletons.md` §2.

- Contrast is mandatory, the metaphor is optional. Zyel's own targets
  drop the poetic close for a sharp, data-grounded close ("More activity,
  almost no movement"). If the fact's contrast is sharp on its own — a
  gain against a falling market, heavy volume with no price move — let
  the contrast carry the note; do not force an image onto it.
- At most one image, and only one derived from THIS token's data
  relation. Never reuse an image from your recent notes.
- Images already worn out across recent batches — do not reuse: guest,
  door, promise, crowd. (Measured convergences: guest/door 16/19 v3
  Luna; promise 9/19 ship Luna; crowd 14/19 ship DeepSeek.)
- Write figures as digits with their unit (20.6%, 2.4x, $46.43), never
  spelled out ("twenty percent" cannot be checked). Two figures at most.
- Round ratios to at most 2 decimals; never dump a raw float.
- Compare volume without a stock phrase: "against its weekly average",
  "heavier turnover than usual", or the ratio alone. Never
  "seven-day"/"7-day".

- Do not use generic market imagery such as “the tide”; any image must be specifically derived from this token’s data relation.

## article

Sources: `examples.md` §4–§5, `rules.md` §4 (D1, D4), §7,
`skeletons.md` §1, `post-patterns.md` §1.

- Conflict hinge: name the one fact or figure both readings turn on —
  then say what each reading makes of it and what cannot yet be decided
  about it. A Conflict that argues two different facts is not a
  same-evidence Conflict.
- The Unwritten must name settlement consequences — but in implication
  rather than inventory: the 1–2 missing items must still be there,
  each with what it would show and what it would mean for the stance,
  folded into the image or the tension, never listed as "X would show
  Y". Never imply a cause the record does not show.
- Hidden Context states the mismatch implication: when a figure's basis
  is odd (a range position measured against extremes the hourly tape
  never recorded), say what the odd basis implies for the read.
- Never rank readings: never write "favors/favours a/an <stance>
  account", "better/best supported", or "the stronger/weaker reading".
  Show the two forces in prose and let them stand.
- Catalyst: name the catalyst's claim in words, without any figure from
  it — paraphrase the claim, do not quote its sentences; if the claim
  cannot be stated without a figure, name only the catalyst's topic
  (e.g. "a bottom call").
