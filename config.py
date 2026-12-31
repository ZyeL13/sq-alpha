# config.py — Central configuration
import math
import os
import sys
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

load_dotenv()

# Fail-closed env parsing (audit whole-branch A1/A2): a typo'd or
# ambiguous value must never silently open spend, publish volume, or
# a feature. Invalid values fall back to the safe value for that
# knob and warn loudly on stderr; they never parse as "on" or
# "unlimited" by accident.
_TRUE_VALUES = ("true", "1", "yes", "on")
_FALSE_VALUES = ("false", "0", "no", "off")


def _warn_env(name, raw, fallback):
    print(f"⚠️ CONFIG|{name}={raw!r} invalid, using {fallback!r}",
          file=sys.stderr)


def _env_bool(name, default=False):
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in _TRUE_VALUES:
        return True
    if value in _FALSE_VALUES:
        return False
    # Ambiguous (e.g. "flase", or empty/whitespace): fail closed,
    # never on, and never silently (audit round 8 LOW: empty used
    # to turn default-on flags off with no warning).
    _warn_env(name, raw, False)
    return False


def _env_int(name, default, *, minimum=None, maximum=None,
             invalid=None):
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw.strip())
    except (ValueError, AttributeError):
        fallback = default if invalid is None else invalid
        _warn_env(name, raw, fallback)
        return fallback
    if minimum is not None and value < minimum:
        fallback = default if invalid is None else invalid
        _warn_env(name, raw, fallback)
        return fallback
    if maximum is not None and value > maximum:
        _warn_env(name, raw, maximum)
        return maximum
    return value


def _env_float(name, default, *, minimum=None, maximum=None):
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = float(raw.strip())
    except (ValueError, AttributeError):
        _warn_env(name, raw, default)
        return default
    if not math.isfinite(value):
        _warn_env(name, raw, default)
        return default
    if minimum is not None and value < minimum:
        _warn_env(name, raw, default)
        return default
    if maximum is not None and value > maximum:
        _warn_env(name, raw, maximum)
        return maximum
    return value

# All human-facing times (daily reset, sessions, log dates) are WIB.
# The code used to call naive datetime.now(), which follows the server's
# local timezone — on a UTC host the "7 AM WIB" reset fired at 7 AM UTC.
WIB = ZoneInfo("Asia/Jakarta")

# ========== API KEYS ==========
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID")
BINANCE_SQUARE_KEY = os.getenv("BINANCE_SQUARE_KEY")
BINANCE_SQUARE_URL = os.getenv("BINANCE_SQUARE_URL")
GROQ_API_KEY       = os.getenv("GROQ_API_KEY")
CMC_API_KEY        = os.getenv("CMC_API_KEY")
DEEPSEEK_API_KEY   = os.getenv("DEEPSEEK_API_KEY")
NVIDIA_NIM_API_KEY = os.getenv("NVIDIA_NIM_API_KEY")
COARENA_API_KEY    = os.getenv("COARENA_API_KEY")
INFERWAY_API_KEY   = os.getenv("INFERWAY_API_KEY")
ADAPTION_API_KEY   = os.getenv("ADAPTION_API_KEY")

# Temporary article provider switch (zyel, 16 Dec 2026): while
# Coarena (Luna) is in 503 maintenance, articles try Inferway
# Qwen4 35B-A3B Uncensored first, then Luna, then Groq — an
# explicit provider list in generate_longform, so short posts
# and notes never see it. Default off = legacy weight rotation
# (Luna > Groq). Revert when Coarena returns: set
# ARTICLE_QWEN4_ENABLED=false in .env + recreate, no redeploy.
ARTICLE_QWEN4_ENABLED = _env_bool("ARTICLE_QWEN4_ENABLED", False)

# Adaption Labs Qwen4 primary switch (zyel, 31 Dec 2026): while
# credits last, qwen4-35b-a3b is the FIRST provider for short
# posts and articles, Luna second, the existing chain behind
# them. Explicit provider lists only (enabled: False entry, the
# DeepSeek pattern), so notes/rotation never pick it. Default
# off = behaviour exactly as before; rollback is flag off +
# recreate. The key is entered by zyel into the VPS .env
# directly, never via chat; no key = provider skipped cleanly.
ADAPTION_QWEN4_ENABLED = _env_bool("ADAPTION_QWEN4_ENABLED", False)

# ========== PATHS ==========
BASE_DIR = os.path.dirname(__file__)
CACHE_DIR = os.path.join(BASE_DIR, "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

# Cache files
DEDUP_FILE = f"{CACHE_DIR}/dedup_cache.json"
NEWS_DEDUP_FILE = f"{CACHE_DIR}/news_dedup.json"
NEWS_REVIEW_FILE = f"{CACHE_DIR}/news_review.json"
POST_COUNTER_FILE = f"{CACHE_DIR}/post_counter.json"
FORMAT_COUNTER_FILE = f"{CACHE_DIR}/format_counter.json"
GENERATION_BUDGET_FILE = f"{CACHE_DIR}/generation_budget.json"
OPENING_ANGLE_FILE = f"{CACHE_DIR}/opening_angles.json"
REACTIONS_FILE = f"{CACHE_DIR}/reactions_used.json"
POST_MEMORY_FILE = f"{CACHE_DIR}/post_memory.json"
REACTION_VARIANTS_FILE = f"{CACHE_DIR}/reaction_variants.json"

# Reaction illustrations: 8 reactions x 4 variants, named
# <reaction>_<variant>.jpg (see assets/illustrations/README.md).
# Delivered to the VPS at deploy time (binaries can't ride the
# snapshot push); missing files degrade to no illustration.
ILLUSTRATIONS_DIR = os.getenv(
    "ILLUSTRATIONS_DIR", os.path.join(BASE_DIR, "assets", "illustrations"))
PUBLISHED_TEXTS_FILE = f"{CACHE_DIR}/published_texts.json"
FIRST_SEEN_FILE = f"{CACHE_DIR}/first_seen.json"
COINGECKO_CACHE_FILE = f"{CACHE_DIR}/coingecko_cache.json"
LLM_CACHE_FILE = f"{CACHE_DIR}/llm_cache.json"

# ========== BLACKLISTS ==========
STABLE_BLACKLIST = {
    "USDC", "BUSD", "TUSD", "USDP", "DAI", "FDUSD",
    "PAX", "HUSD", "USDN", "UST", "VAI", "USDD", "FRAX",
    "RLUSD", "USD1", "USDE", "U", "XUSD",
    "EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "CNY", "HKD", "SGD",
    "DOWN", "UP", "BEAR", "BULL", "SHORT", "LONG", "EURI", "WBTC", "WBETH",
    "HIGH",
}

# ========== MULTI LLM PROVIDERS ==========
# Priority: Luna (Coarena, free tier) > Groq (free).
# DeepSeek is OFF until topped up. Providers with an empty api_key are
# skipped automatically (llm._get_providers_by_priority), so DeepSeek
# also stays out of the rotation while its key is empty.
LLM_PROVIDERS = {
    # Coarena gpt-6-luna — free tier ($1/day account allowance, shared
    # with Dialectica; 10 req/min). Weight 7 puts Luna first, ahead of
    # Groq (5). Key goes in the VPS .env directly, never
    # via chat (the Dialectica hsurr: surrogate path does not transfer
    # to the VPS). Empty key -> skipped by _get_providers_by_priority.
    "coarena_luna": {
        "api_key": COARENA_API_KEY,
        "api_url": "https://coarena.ai/api/v1/chat/completions",
        "model": "gpt-6-luna",
        "max_tokens": 1200,
        "temperature": 0.5,
        "top_p": 0.9,
        "requests_per_minute": 10,
        "enabled": True,
        "weight": 7,
    },
    # Groq Free plan (no card) — openai/gpt-oss-120b,
    # 30 RPM / 1,000 RPD / 200k tokens/day. llama-3.3-70b-versatile was
    # decommissioned by Groq on 2026-08-16 (404 model_not_found).
    # gpt-oss is a reasoning model: its reasoning tokens come out of the
    # same max_tokens budget as the answer, so 600 starved it and Groq
    # returned empty content ("Invalid content type" in llm.py).
    # reasoning_effort=low + 1800 budget leaves room for the answer;
    # include_reasoning=false keeps the reasoning trace out of the reply.
    "groq": {
        "api_key": GROQ_API_KEY,
        "api_url": "https://api.groq.com/openai/v1/chat/completions",
        "model": "openai/gpt-oss-120b",
        "max_tokens": 1800,
        "temperature": 0.69,
        "top_p": 0.85,
        "requests_per_minute": 10,
        "reasoning_effort": "low",
        "include_reasoning": False,
        "enabled": True,
        "weight": 5,
    },
    # DeepSeek deepseek-flash (V4.1 Flash). NOT free — pay per
    # token, ~$0.15 in / $0.60 out per 1M tokens off-peak (~$0.0004/post).
    # Funded 8 Dec 2026 ($2.00 top-up); key in the app .env.
    # Thinking (api-docs.deepseek.com/guides/thinking_mode/): ON
    # by default at effort high, so the config default below is an
    # EXPLICIT disabled — build_payload always sends the field,
    # and the short-post path passes thinking="disabled" per call.
    # enabled stays False ON PURPOSE: the default weight rotation
    # (articles) must never pick DeepSeek — the short-post path
    # lists it explicitly and allow_disabled lets it through.
    # deepseek-v4-flash is a legacy alias; deepseek-flash is canonical.
    "deepseek": {
        "api_key": DEEPSEEK_API_KEY,
        "api_url": "https://api.deepseek.com/v1/chat/completions",
        "model": "deepseek-flash",
        "max_tokens": 600,
        "temperature": 0.69,
        "top_p": 0.9,
        "thinking": {"type": "disabled"},
        "reasoning_effort": "high",
        # 30/min, not 10 — the local 10/min guard is for shared
        # free tiers; the paid DeepSeek API has no 10 RPM limit
        # and 30 still throttles runaway loops (bench, 8 Dec 2026).
        "requests_per_minute": 30,
        "enabled": False,
        "weight": 4,
    },
    # Inferway Qwen4 35B-A3B Uncensored — TEMPORARY article
    # provider while Coarena (Luna) is in 503 maintenance
    # (zyel, 16 Dec 2026). Reasoning model with UNBOUNDED
    # thinking on article prompts: the 17 Dec fixture leg
    # burned all 6000 max_tokens on reasoning, empty content,
    # both attempts. Thinking is therefore DISABLED via
    # chat_template_kwargs (probe 17 Dec: enable_thinking=false
    # -> reasoning_tokens=0, content flows). Articles pass
    # LONGFORM_MAX_TOKENS=6000 per call, repairs 4000 while
    # the flag is on. Free tier 2M tokens/day.
    # enabled stays False ON PURPOSE (DeepSeek pattern): the
    # default weight rotation (notes) must never pick it —
    # generate_longform lists it explicitly behind
    # ARTICLE_QWEN4_ENABLED, allow_disabled lets it through.
    # Model id verified against GET /v1/models 16 Dec 2026.
    "inferway_qwen4": {
        "api_key": INFERWAY_API_KEY,
        "api_url": "https://api.inferway.ai/v1/chat/completions",
        "model": "qwen/qwen4-35b-a3b-uncensored",
        "max_tokens": 6000,
        "temperature": 0.6,
        "top_p": 0.9,
        "requests_per_minute": 10,
        "chat_template_kwargs": {"enable_thinking": False},
        # ~450-word article can run past the 30s Luna/Groq
        # timeout; 180s is headroom, not a wait.
        "timeout": 180,
        "enabled": False,
        "weight": 8,
    },
    # Adaption Labs qwen4-35b-a3b — primary while credits last
    # (zyel, 31 Dec 2026), behind ADAPTION_QWEN4_ENABLED.
    # Reasoning MUST stay off: with the long production prompt
    # reasoning ate the WHOLE budget (31 Dec live: 11 of 14
    # rounds finish_reason=length, reasoning_tokens =
    # 2000/4000/6000 = full max_tokens, empty content; the
    # short-prompt test avg ~171 hid this). reasoning_effort
    # "none" is supported (live probe 31 Dec: reasoning 0,
    # latency 1.59s, format compliant; chat_template_kwargs
    # is a 400 on this API). Shorts pass 2000 max_tokens per
    # call and articles 6000/4000 — ceilings, content stops
    # naturally with reasoning off; the 800 default here
    # covers any other explicit caller. Timeout 180 covers
    # long article generations; only 1 of 14 rounds timed out.
    # enabled stays False ON PURPOSE: explicit lists only.
    "adaption_qwen4": {
        "api_key": ADAPTION_API_KEY,
        "api_url": "https://api.prod.adaptionlabs.ai/api/v1/chat/completions",
        "model": "qwen4-35b-a3b",
        "reasoning_effort": "none",
        "max_tokens": 800,
        "temperature": 0.7,
        "top_p": 0.9,
        "requests_per_minute": 10,
        "timeout": 180,
        "enabled": False,
        "weight": 9,
    },
    # NVIDIA NIM free tier (nvapi- key, no card).
    # meta/llama-3.3-70b-instruct retired 2026-08-26 (HTTP 410 Gone).
    # DISABLED until a replacement is verified against the live list:
    #   curl https://integrate.api.nvidia.com/v1/models \
    #     -H "Authorization: Bearer $NVIDIA_NIM_API_KEY"
    # then set "model" to an ID from that output and flip enabled on.
    # (Candidate seen in NVIDIA's Nov-2026 free-tier listing:
    # nvidia/nemotron-3-ultra-550b-a55b — NOT live-verified, do not
    # enable on that basis alone.)
    "nvidia_nim": {
        "api_key": NVIDIA_NIM_API_KEY,
        "api_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "model": "nvidia/nemotron-3-ultra-550b-a55b",
        "max_tokens": 600,
        "temperature": 0.69,
        "top_p": 0.85,
        "requests_per_minute": 10,
        "enabled": False,
        "weight": 3,
    },
}

# Category to preferred provider (tried first, then weight order).
# Step 1 (spec §5.2): emptied — weight order governs now, so Luna
# (weight 7) is tried first on every category. The name stays:
# generate() reads it via .get(), so an empty dict is safe.
CATEGORY_PREFERRED = {}

# ========== POST MODE ==========
POST_MODE = "rebate"

# ========== PIPELINE SETTINGS ==========
PROCESSOR_WORKERS = 1        # number of processor threads
# Operator target: max 10/day (Binance API ceiling is 100). Tunable via
# .env (DAILY_POST_LIMIT=25) for temporary tests; a non-numeric value
# falls back to the default instead of crashing the import.
DAILY_POST_LIMIT = _env_int("DAILY_POST_LIMIT", 10, minimum=1,
                            maximum=100)  # Binance API ceiling

# Step 1 (spec §2.5): abstain when the best pool draft scores below
# this. Starting value from a single dry-run pool; calibrate from
# production DRAFT_SCORED lines, record changes in docs/experiments.md.
ABSTAIN_THRESHOLD = _env_float(
    "ABSTAIN_THRESHOLD", 50.0, minimum=0.0, maximum=100.0)

# Publish-gap floor (rebuild spec §4.6): minimum seconds between
# two published posts, enforced poster-side so a backlog can never
# burst-fire. Default 0 = off (legacy 10s rate limit only);
# production sets 2100 (35 min, the cadence bucket floor).
# Invalid/negative -> the production floor 2100 (fail closed on
# cadence); an explicit 0 stays 0 (documented legacy off).
MIN_PUBLISH_GAP_SECONDS = _env_int(
    "MIN_PUBLISH_GAP_SECONDS", 0, minimum=0, maximum=86400,
    invalid=2100)

# Pool-round budget (rebuild spec §4.7): max JIT pool rounds per
# 07:00 WIB reset window, with the abstain backoff ladder
# (60->180->300->600s) active while the budget is on. Finite
# default 48 (the production value) so documented config alone
# bounds paid spend; 0/negative/non-numeric -> 48 with a loud
# warning, never unlimited (audit whole-branch A1).
MAX_POOL_ROUNDS_PER_DAY = _env_int(
    "MAX_POOL_ROUNDS_PER_DAY", 48, minimum=1, maximum=144)

# Step 1 (spec §5.4): max Coarena (Luna) calls sq-alpha makes per UTC
# day. Call-count cap, not dollars — Luna's per-token price is not
# published, so usage can't be priced at runtime. 100 = ~2x the
# expected ~50 calls/day (pool 5 x 10 posts + retries).
COARENA_SQALPHA_DAILY_CALLS = _env_int(
    "COARENA_SQALPHA_DAILY_CALLS", 100, minimum=1, maximum=1000)

# ========== JIT SCHEDULING (draft pool) ==========
# Kill switch: JIT_SCHEDULING=false restores the pre-JIT processor
# path exactly (per-token quota check, immediate scheduling, old
# opening angles). Read at import; a .env change needs a container
# restart (docker compose up -d, no rebuild).
JIT_SCHEDULING = _env_bool("JIT_SCHEDULING", True)
# Drafts generated per pool round (1-10). Pool 5 fits the Groq free
# tier at 10 posts/day; at the temporary 25/day limit use 3. A
# non-numeric value falls back to the default like DAILY_POST_LIMIT.
DRAFT_POOL_SIZE = _env_int(
    "DRAFT_POOL_SIZE", 5, minimum=1, maximum=10)
# Max scheduled posts waiting ahead (the next post + runway). The
# processor/collector sleep when the buffer is full instead of
# churning; scheduling stays chained 51-69 min apart.
SCHEDULE_BUFFER_MAX = _env_int(
    "SCHEDULE_BUFFER_MAX", 3, minimum=1, maximum=20)

# ========== COINGECKO CONFIG ==========
COINGECKO_ENABLED = True

# ========== RSS NEWS CONFIG ==========
RSS_ENABLED = True
RSS_MAX_ARTICLES_PER_SOURCE = 5
RSS_REFRESH_INTERVAL = 120   # seconds (3 sumber x tiap 2 mnt = ~90 req/jam, aman untuk RSS)

# ========== CLASSIFICATION THRESHOLDS ==========
# HOT: low perform, kurangi porsi
HOT_VOLUME_RANK_MAX = 30
HOT_PRICE_CHANGE_MAX = 1.5

# GAINERS/LOSERS
GAINER_THRESHOLD = 3.0
LOSER_THRESHOLD = -3.0

# ALPHA: fokus utama (perbesar threshold)
ALPHA_MAX_MCAP = 5_000_000
ALPHA_MIN_VOLUME = 50_000

# ========== SCORING WEIGHTS ==========
# Used by processors/score.py total_score(). Weights sum to 1.0.
MOMENTUM_WEIGHT = 0.25
ANOMALY_WEIGHT = 0.30
WALLET_WEIGHT = 0.20
LIQUIDITY_WEIGHT = 0.15
FRESHNESS_WEIGHT = 0.10

# Minimum score to generate a post (see processors/score.py score_token).
# Calibrated on sample tokens: HOT ~0.63, GAINERS ~0.43, ALPHA ~0.38,
# new listing ~0.53, junk low-volume flat ~0.30 (rejected).
MIN_TOTAL_SCORE = 0.35
MIN_PRIMARY_SCORE = 0.60

# ========== COOLDOWN CONFIG ==========
# Single source of truth — processors/dedupe.py imports these.
# Values are the ones dedupe.py actually ran with (its own copies
# differed: 3h/5h/8h/12h here vs 4h/8h/24h there).
# Market cap tiers (in USD)
MARKET_CAP_TIERS = [
    (10_000_000_000, 4 * 3600),   # > $10B → 4 jam
    (1_000_000_000, 8 * 3600),    # > $1B → 8 jam
    (0, 24 * 3600),               # default → 24 jam
]

# Specific token overrides
TOKEN_COOLDOWN_OVERRIDES = {
    "BTC": 4 * 3600,
    "ETH": 4 * 3600,
    "SOL": 6 * 3600,
    "BNB": 6 * 3600,
    "XRP": 8 * 3600,
    "DOGE": 8 * 3600,
}

# ========== DAILY TARGET ==========
# Soft limit (generation stops here; DAILY_POST_LIMIT above is the
# hard backstop). Env-able (rebuild spec §4.5: production sets 10,
# same as the code default); a non-numeric value falls back to 10
# instead of crashing the import, like DAILY_POST_LIMIT.
DAILY_POST_TARGET = _env_int("DAILY_POST_TARGET", 10, minimum=1,
                             maximum=100)

# ========== V3 (EDITORIAL + VISUAL) SETTINGS ==========
# Phase 1 (2026-11-12): API plumbing for image posts + long-form
# articles. Phase 2 (2026-11-15): conditional format selection wires
# these caps into the processor (see prompts.styles.select_post_format
# and storage.format_counter). Caps are per-day format budgets for
# the experiment split (6 text / 3 +image / 1 long-form targets);
# a slot stays empty when no material justifies it.
# Env-able (rebuild spec §4.2: production sets 2; code default
# stays 1 so flag-off behaviour is unchanged). Read at import; a
# .env change needs a container restart. Non-numeric -> default.
LONGFORM_MAX_PER_DAY = _env_int(
    "LONGFORM_MAX_PER_DAY", 1, minimum=0, maximum=10)
IMAGE_MAX_PER_DAY = 3
# Card style for image posts: "sketchnote" (default, Fase 3
# notebook-paper card) or "plain" (dark V3 snapshot card).
# "annotated" is deferred and falls back to plain with a warning;
# unknown values fall back to sketchnote with a warning (see
# schedulers/card_renderer._resolve_style).
CARD_STYLE = os.getenv("CARD_STYLE", "sketchnote").strip().lower()
V3_IMAGE_PROVIDER = "local"  # "local" only in Phase 1/2; "gemini" is a Phase 3 option
ARTICLE_MAX_CHARS = 6000  # probe-tunable; Square's 20013 limit is unpublished
# Long-form-only LLM budget. gpt-oss-120b spends reasoning tokens out
# of the same max_tokens, so the short-form 1800 would starve a
# 600-900-word article; watch finish_reason=length, fall back to
# short text when the article fails validation.
# Raised 3500 -> 6000 (29 Nov): the VPS 28-29 Nov truncated replies
# were cut at 263-433 words (~350-580 content tokens) while a
# passing 583-word article needs ~835 tokens — ~2,900 tokens of the
# budget went to non-content (reasoning) tokens, so a good article
# needs ~3,750 in total, just over 3500. 6000 covers the article +
# the observed hidden consumption with ~2,250 margin; the "500 words
# max" retry stays as the fallback if a provider still truncates.
LONGFORM_MAX_TOKENS = 6000
# Field-targeted repair (Chronicles): a retry that fixes ONE failed
# JSON field needs only a short reply ({"<field>": "..."}), never a
# full article — but 400 was too small: the r3 VOLT re-test (29 Nov)
# cut BOTH repair calls at finish_reason=length because Luna spent
# 400, then 336, completion tokens on reasoning alone, before any
# content. A full opening needs that reasoning + ~150-250 content
# tokens, so 2000 gives ~4-5x headroom over the observed spend at
# ~$0.001-0.003 per repair call; still a third of a full article.
LONGFORM_REPAIR_MAX_TOKENS = 2000
# Short-form budget for the long experiment formats (contrarian /
# onchain, generate_post). The 5-field JSON
# (event/fact/interpretation/angle/post) carries a 150-300-word
# (contrarian) or 120-250-word (onchain) post — ~500-700 content
# tokens — but Luna spends completion tokens on reasoning first,
# so 1200 truncated the reply mid-object on Day 3 (30 Nov): 32 of
# 87 cached VPS responses cut -> 64x json_invalid, zero valid
# drafts in 138 attempts. 2000 mirrors the long-form repair
# budget (400 -> 2000, same reasoning-starvation cause) and
# leaves ~2-3x headroom over the observed reasoning spend.
# Pulse (40-90 words) stays at the inline 1200 — it validates
# fine there.
SHORTFORM_LONG_FORMAT_MAX_TOKENS = 2000
# Article prompt target (words) — Chronicles: 450-700, down from
# the old inline 550-750 (the 4-part bands sum to 440-650, so the
# total sits inside the prompt's own range).
LONGFORM_TARGET_WORDS = (450, 700)
# Banner style override for articles ("AUTO" = deterministic pick;
# worker B reads this). Default AUTO.
ARTICLE_BANNER_STYLE = os.environ.get("ARTICLE_BANNER_STYLE", "AUTO")

# ========== VISUALS (PIL retirement) ==========
# Kill switch: VISUALS_ENABLED=false (default) retires ALL
# bot-generated visuals — article banners, sketchnote/reaction
# cards, annotated charts. finalize_draft publishes short-form
# as text-only and long-form cover-less; zyel adds his Nano
# Banana avatar image by manual edit in the Binance app.
# Set VISUALS_ENABLED=true to restore pre-retirement rendering.
# Read at import; a .env change needs a container restart
# (docker compose up -d, no rebuild).
VISUALS_ENABLED = _env_bool("VISUALS_ENABLED", False)

# ========== UNWRITTEN NOTES (short-form) ==========
# Kill switch: NOTES_ENABLED=true (default false) routes the
# experiment short-form modes (pulse / contrarian / onchain)
# through the Unwritten Notes generator instead of the JSON
# short-form path. Rotation is untouched — the day plan still
# picks the mode; only the generation changes. Long-form is
# never affected, and Notes publish text-only (PIL is retired;
# the visual is zyel's manual avatar edit). The experiment's
# question-per-post and checkable-number rules do NOT apply to
# Notes (owner decision 2 Dec 2026, "coba pake style baru").
# Read at import; a .env change needs a container restart
# (docker compose up -d, no rebuild).
NOTES_ENABLED = _env_bool("NOTES_ENABLED", False)

# ========== DEDICATED SHORT POSTS (Zyel storytelling identity) ==========
# Kill switch: SHORTPOST_ENABLED=true (default true) routes ALL
# short-form generation through generators/shortpost.py instead
# of the JSON short-form path (and, while true, ahead of Notes).
# The owner brief of 3 Dec 2026 supersedes Notes' strictest rule:
# Notes forbids ALL numbers, while the brief allows one number
# when it materially strengthens the narrative — so the live
# engine is now the dedicated short-post path. Notes is NOT
# deleted: it stays reachable through generate_note and through
# generate_post when this flag is off, and its framework prompt
# stays verbatim. Flip this flag to false to restore Notes as
# the engine (with the experiment flag below on, the rotation
# modes still reach the Notes branch). Read at import; a .env
# change needs a container restart (docker compose up -d, no
# rebuild).
SHORTPOST_ENABLED = _env_bool("SHORTPOST_ENABLED", True)

# ========== EXPERIMENT DECOUPLING (root cause, 2 Dec 2026) ==========
# EXPERIMENT_ACTIVE=true (default false) keeps the experiment
# (rotation + day plan) alive even when no post window is
# configured. Before this flag, experiment_active() WAS the
# window check — removing EXPERIMENT_POST_WINDOW from .env on
# 2 Dec ~12:05 to open posting hours silently killed the
# rotation, the mode, and the Notes routing, and every pool
# draft fell through to the old JSON short-form path (HYPE 374
# chars, PYTH 400 chars, both live that evening). The flag
# defaults to false so the experiment stays opt-in (existing
# tests assert inactive-when-no-window); the DEPLOY step is to
# set EXPERIMENT_ACTIVE=true in the VPS .env. Read at import;
# a .env change needs a container restart (docker compose up -d,
# no rebuild).
EXPERIMENT_ACTIVE = _env_bool("EXPERIMENT_ACTIVE", False)

# Step 1 experiment variable (spec §1.8): stamped into logs/posts.csv
# so each row joins to its experiment row in docs/experiments.md.
PROMPT_VERSION = "json-v1"

# Article experiment variable (article redesign, spec §4.2/§7):
# stamped on long-form rows so they join to the article experiment.
ARTICLE_PROMPT_VERSION = "article-v2"

# ========== CONTENT REBUILD (spec 15 Dec 2026, §5-§8) ==========
# Three independent levers, all default OFF (flag-off is exactly
# the pre-rebuild behaviour); production enables them via .env.
# Read at import; a .env change needs a container restart
# (docker compose up -d, no rebuild).
# - REBUILD_ANGLES: deterministic angle selection (processors/
#   angle.py) + per-angle prompt contracts + title-pattern
#   rotation. Off = prompts exactly as before.
# - REBUILD_SCORING: editorial draft scoring (signal/specificity/
#   novelty/angle-fit/structure minus anchor/title penalties) +
#   score-based hard rejections (restatement proxy, >=2 anchor
#   classes, anchor temporary ban, worn-title ban + repair).
#   Off = the legacy 45/30/25 score and log format, exactly.
# - REBUILD_SIMILARITY: char-3-gram similarity vs the last 20
#   published posts of the same format (cache/published_texts.json)
#   + the published ledger recorded winner-only at schedule time
#   (device/image-family/angle/opening/title-pattern/anchors).
#   Off = legacy generate-time recording + in-memory history.
def _rebuild_flag(name):
    return _env_bool(name, False)


REBUILD_ANGLES = _rebuild_flag("REBUILD_ANGLES")
REBUILD_SCORING = _rebuild_flag("REBUILD_SCORING")
REBUILD_SIMILARITY = _rebuild_flag("REBUILD_SIMILARITY")

# ========== CLOSER SETTINGS ==========
CLOSER_ENABLED = False  # True untuk aktif, False untuk mati
