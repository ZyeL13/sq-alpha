# sq-alpha

An automated poster for **Binance Square + Telegram** that turns live market
data into short posts and long-form market chronicles — one `$cashtag` on
the first line of every post, always.

> **Status: a living experiment, not a finished product.** The system posts
> live every day and is being tuned in the open. Article generation passes
> its pipeline checks 4 out of 5 times on the latest re-test (2 Dec 2026);
> first-draft quality — mostly mechanical openings — is the known weak
> point, and editorial quality is judged separately from pipeline success.
> See [Experiment](#experiment-14-day-growth-test) for the current state.

## What it does

1. **Collect** — Binance tickers + RSS news (CoinDesk, CoinTelegraph,
   Decrypt, The Block, CryptoSlate), refreshed every 120 s. News older
   than 1 hour is dropped; each article attaches to at most one token.
2. **Classify & score** — every token lands in one category and is scored
   before anything is written.

   | Category | Rule |
   |---|---|
   | HOT | top-30 volume, move within ±1.5% |
   | GAINERS | up ≥ 3% in 24 h |
   | LOSERS | down ≥ 3% in 24 h |
   | ALPHA | market cap < $5M and volume > $50k |

   A post is generated when the weighted score is ≥ 0.35, or the
   category's primary signal is ≥ 0.60. Weak tokens are skipped.
3. **Draft pool (JIT)** — up to 5 drafts are generated per round, scored,
   and the best one is scheduled. If the best draft scores below 50 the
   round abstains instead of posting something weak.
4. **Post** — posts go out 51–69 minutes apart (60 min base ±15% jitter),
   chained off the last post. The daily counter resets at **07:00 WIB**;
   state (queue, dedupe, counters, cache, logs) lives in Docker volumes,
   so a container restart never loses it or double-posts.

Every post carries exactly one `$cashtag`, first line — the Binance Square
W2E rebate model. The cleaner keeps the first occurrence and the validator
rejects anything else.

## LLM providers

Priority: **Luna → Groq**. A provider returning HTTP 404/410 (dead model)
is disabled until restart; HTTP 429 marks a rate-limit hit. Each request
times out after 30 s.

| Provider | Model | Status |
|---|---|---|
| **Luna** (Coarena, free tier) | `gpt-6-luna` | First, weight 7. $1/day account allowance shared with Dialectica, 10 req/min. On allowance exhaustion (HTTP 402) it is skipped until 00:00 UTC and drafts go straight to Groq. |
| **Groq** (free plan) | `openai/gpt-oss-120b` | Fallback, weight 5. Reasoning model: `reasoning_effort=low` + `max_tokens=1800` so reasoning doesn't eat the whole budget; `include_reasoning=false` keeps the trace out of replies. |
| DeepSeek | `deepseek-flash` | Off — pay per token, disabled until topped up. |
| NVIDIA NIM | — | Off — no live-verified replacement model yet. |

Providers with an empty API key are skipped automatically. Keys go in
`.env` (see `.env.example`); never commit `.env`.

## Editorial system

### Long-form: *Records of an Unwritten Era*

Articles are data-driven literary chronicles, not analyst reports —
450–700 words in five sections, each with one job:

| Section | Job |
|---|---|
| Opening | The event / anomaly that catches attention |
| Development | Chronology of the market movement |
| Hidden Context | Volume, BTC comparison, supporting data — and the *single* proportional disclosure when the data disagrees with itself |
| Conflict | Bull vs bear as prose, numbers as pointers only |
| The Unwritten | Editorial conclusion. Ends on an impression (`.`), never a question |

Factual integrity is non-negotiable: every number must come from the
research pack, no invented catalysts or causes. Generation runs through
a **repair pipeline**: all ten validation gates are collected first,
then one repair call per round fixes *all* known failures (max 1 full
draft + 2 repair rounds). A **lead-uniqueness gate** keeps the last 5
article openings distinct (content-word Jaccard ≤ 0.45, no shared
opening 4-word sequence).

No footer: the trailing `Record:` line and series signature were retired
on 2 Dec 2026. No bot-generated images: PIL rendering was retired on
29 Nov 2026 — articles publish cover-less and short posts text-only.
The only visual is the avatar image added by hand in the Binance app.

### Short-form: *The Unwritten Notes*

Cryptic, philosophical observations — at most **280 characters**,
one central metaphor, never explained, meaning drawn from verified
market conditions. Notes never state prices, percentages, statistics,
or direction. A metaphor registry picks one of six imagery families
from the data relationship, with avoid-lists (family not repeated
within 3, image not within 5):

| Family | Images |
|---|---|
| Architecture | foundation, pillar, ruin |
| Nature | root, storm, season, soil |
| Time | clock, waiting, passing season |
| Human condition | ambition, patience, trust |
| Physics | gravity, pressure, balance |
| Civilization | kingdom, legacy, civilization |

The ticker is inserted **in code** (first, exactly one `$cashtag`) —
never left to the model. Notes are text-only and are exempt from the
experiment's question-per-post and checkable-number rules (owner
decision, 2 Dec 2026). Kill switch: `NOTES_ENABLED` (default off).

### Formats

The rotation is count-based on `logs/posts.csv`, so a restart can't
lose it: **Deep Signal** (long-form) → **Market Pulse** (40–90 words,
headline fact + hook) → **Contrarian View** (opinion + falsifiable
question) → **On-chain Watch** (numbers-first). Short-form posts close
on one specific discussion question; long-form closes on an impression.
Phase 2 format is a human decision via the `EXPERIMENT_FORMAT` env var
— no winner logic lives in code.

## Experiment: 14-day growth test

Started 28 Nov 2026. Baseline (146 posts, 15–25 Nov): median **10 views**,
**0 replies**. Success criteria, set before starting: median ≥ 20 across
the 14 primary posts, ≥ 4 of 14 earning ≥ 1 reply.

**Current live configuration (owner decision, 2 Dec 2026):**

- `DAILY_POST_LIMIT=10` — posts flow through the day at ~80-minute gaps.
- No morning window — the original `07:30–09:30 WIB` window was removed
  the same day.

The original design (1 post/day inside the morning window) ran 28 Nov –
2 Dec. The Day-14 evaluation must split results at that change: pre-split
(1/day + window) vs post-split (10/day, no window) — they are different
regimes, not one dataset. The banner-vs-chart comparison is void (no
bot visuals since 29 Nov); avatar-image coverage is recorded instead.

Honest status, 2 Dec 2026: the 5-character re-test passed the pipeline
gate (4/5 overall, 0 structural breaks) with editorial 2/5 pass; the
lead gate was tested live the same day (5/5 pass) but does not catch
shared 3-word openers like "On the chart,". A Haiku A/B the same day
lost to Luna (1/4 vs 4/5 overall) — Haiku's hidden reasoning shares
its completion budget and truncates. GPT Sol was tested as an
article-only model (on par with Luna, ~12× slower); its wrapper is
not built yet.

Full charter and log: `sq-alpha-experiment-14day.md` in the workspace
(not in this repo).

## Configuration

| Setting | Default | Notes |
|---|---|---|
| `DAILY_POST_LIMIT` | 10 | Hard daily cap; reset 07:00 WIB |
| `NOTES_ENABLED` | `false` | Route short-form through Notes |
| `VISUALS_ENABLED` | `false` | `true` restores PIL rendering (retired) |
| `JIT_SCHEDULING` | `true` | `false` restores the pre-JIT path |
| `DRAFT_POOL_SIZE` | 5 | Drafts per pool round (1–10) |
| `SCHEDULE_BUFFER_MAX` | 3 | Max scheduled posts waiting ahead |
| `ABSTAIN_THRESHOLD` | 50.0 | Best draft below this → no post |
| `COARENA_SQALPHA_DAILY_CALLS` | 100 | Luna call-count cap per UTC day |
| `EXPERIMENT_FORMAT` | — | Override the rotation format |
| `LONGFORM_MAX_TOKENS` | 6000 | Full-article budget |
| `LONGFORM_REPAIR_MAX_TOKENS` | 2000 | Per field-repair round |
| `ARTICLE_PROMPT_VERSION` | `article-v2` | Stamped on long-form rows |

Env changes need a container restart (`docker compose up -d`, no rebuild).
`.env.example` documents every key.

## Quickstart

```bash
cp .env.example .env   # fill in your API keys first
docker compose up -d --build
docker compose logs -f
```

One container runs the whole pipeline (collector, processor, and poster
are threads inside a single process). State lives in the `./storage`,
`./cache`, and `./logs` bind mounts. `.env` is passed via `env_file`
and never copied into the image. Rollback is a backup restore +
`docker compose up -d` — backups live next to the repo on the host
(`~/sq-alpha-backup-<date>-<what>`).

Local run:

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in your API keys first
python main.py test      # test one post (dry-run)
python main.py pipeline  # run full pipeline
```

## Development

```bash
pip install -r requirements-dev.txt
python -m pytest tests/ -q        # full suite (venv)
ruff check --select F              # lint gate (F only; plain ruff has
                                   # pre-existing repo-wide findings)
```

Conventions: one step per commit, tests green at each step; no major
version upgrades without confirmation; never change the cashtag logic.
`/tmp` on the dev box is small — run pytest with
`TMPDIR=~/workspace/.pytest-tmp` if it fills up.
