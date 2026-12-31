# schedulers/orchestrator.py (lengkap dengan logging audit)
import time
import random
import threading
from dataclasses import dataclass
from datetime import datetime
from collections import deque

from collectors.binance import attach_btc_change, fetch_all_binance, fetch_new_listings
from collectors.coingecko import enrich_tokens
from collectors.coinmarketcap import enrich_tokens_cmc
from collectors.rss_news import fetch_all_news, get_catalyst_summary, assign_news_to_tokens, find_big_unmatched, suggest_review_cashtag
import llm
from llm import was_rate_limited_since
from storage.news_dedup import is_news_seen, mark_news_used, clear_old_news_entries
from storage.news_review import queue_for_review
from storage.memory_store import format_memory_block, get_memory, record_memory
from processors.normalize import normalize_token
from processors.classify import classify
from processors.score import score_token
from processors.dedupe import is_duplicate, mark_posted, clear_old_entries
from processors.angle import select_angle
from processors.draft_scoring import (
    pick_winner,
    score_draft,
    score_draft_editorial,
)
from processors.textshape import SIMILARITY_THRESHOLD, max_similarity
from prompts.styles import (
    card_type_angle,
    derive_stance,
    select_card_type,
    select_post_format_with_reason,
    verb_for_change,
)
from prompts.reactions import advance_variant, draw_reaction, record_reaction_used
from generators import post_generator as _post_gen
from generators.post_generator import extract_closing_question, generate_longform, generate_post, select_title_pattern
from generators.shortpost import recent_devices, record_device_use
from storage.post_history import record_post as add_to_recent
from storage.published_texts import recent_published, record_published_text
from schedulers import banner as _banner
from schedulers import experiment as _experiment
from schedulers.card_renderer import CardRenderError, render_card
from schedulers.snapshot import CardSnapshot, build_snapshot, snapshot_dict_for_prompt
from schedulers.poster import DailyLimitReached, post_to_targets
from storage.format_counter import get_format_counts, increment_format_count
from storage import generation_budget
from storage.posts_csv import append_post_row
from config import (
    ARTICLE_PROMPT_VERSION,
    PROCESSOR_WORKERS,
    COINGECKO_ENABLED,
    WIB,
    RSS_ENABLED,
    RSS_REFRESH_INTERVAL,
    RSS_MAX_ARTICLES_PER_SOURCE,
    JIT_SCHEDULING,
    DRAFT_POOL_SIZE,
    SCHEDULE_BUFFER_MAX,
    ABSTAIN_THRESHOLD,
    LONGFORM_MAX_PER_DAY,
    MAX_POOL_ROUNDS_PER_DAY,
    MIN_PUBLISH_GAP_SECONDS,
    PROMPT_VERSION,
    REBUILD_ANGLES,
    REBUILD_SCORING,
    REBUILD_SIMILARITY,
    VISUALS_ENABLED,
)
from schedulers.timing import (
    clamp_to_experiment_window,
    experiment_window_active,
    get_post_delay,
    get_current_session,
    in_experiment_window,
    in_quiet_hours,
    next_experiment_window_start,
    quiet_end,
    quiet_hours_active,
    seconds_until_quiet_end,
    shift_out_of_quiet,
)
from storage.post_counter import can_post, DAILY_POST_LIMIT, get_last_published_at, get_today_posts, get_seconds_until_reset
import logging_config
from storage.persistent_queue import PersistentQueue
from storage.scheduled_post_queue import ScheduledPostQueue

logger = logging_config.get_logger("orchestrator")
data_queue = PersistentQueue()
stop_flag = threading.Event()
# Coordinates the daily-limit reset sleep: exactly one thread sleeps
# until the 07:00 WIB reset, the others wait for it (see check_and_sleep).
_reset_lock = threading.Lock()
_reset_in_progress = threading.Event()

# Setup audit logger
from logging_config import get_audit_logger
audit_logger = get_audit_logger()

# Rate limiter untuk poster
_post_times = deque(maxlen=10)

# News cache (interval & jumlah artikel diambil dari config.py —
# RSS_REFRESH_INTERVAL / RSS_MAX_ARTICLES_PER_SOURCE / RSS_ENABLED).
_news_cache = []
_last_news_refresh = 0


def has_daily_quota(queued: int) -> bool:
    """Quota-aware scheduling gate: posted today + already queued
    must stay under DAILY_POST_LIMIT, so the queue cannot overfill
    past the daily cap and burst-fire at the 07:00 WIB reset."""
    return get_today_posts() + queued < DAILY_POST_LIMIT


def can_post_now(min_interval: int = 10):
    """Check if we can post now (min_interval seconds between posts).

    Publish-gap floor (rebuild spec §4.6): the effective interval
    is max(min_interval, MIN_PUBLISH_GAP_SECONDS) and the last
    publish time is the newer of the in-memory deque and the
    persisted post_counter stamp, so the floor holds across
    restarts and backlog pile-ups. With the floor off (0) this is
    the legacy 10s rate limit, now also restart-surviving."""
    floor = max(min_interval, MIN_PUBLISH_GAP_SECONDS or 0)
    now = time.time()
    last_post = _post_times[-1] if _post_times else None
    persisted = get_last_published_at()
    if persisted is not None and (last_post is None
                                  or persisted > last_post):
        last_post = persisted
    if last_post is not None and now - last_post < floor:
        return False, floor - (now - last_post)
    return True, 0


def check_and_sleep():
    """Check if the daily limit is reached; sleep until reset if so.

    Returns True if the caller should stop, False to keep working.
    When the limit is hit, exactly one thread sleeps until the 07:00 WIB
    reset; the other threads wait for that reset instead of exiting —
    the old _shutdown flag made every other thread break out of its
    loop permanently, so only the sleeping thread survived the reset.
    The sleep is interruptible: a stop request during the wait returns
    True immediately instead of being cleared away afterwards.
    """
    if can_post():
        return False

    with _reset_lock:
        owner = not _reset_in_progress.is_set()
        if owner:
            _reset_in_progress.set()

    if not owner:
        # Another thread is already sleeping until reset; wait for it.
        # Short wait timeout: clearing the event does not wake waiters,
        # so poll frequently instead of sleeping through the reset.
        while _reset_in_progress.is_set():
            if stop_flag.is_set():
                return True
            _reset_in_progress.wait(timeout=1)
        return False

    # This thread owns the reset sleep.
    seconds_until_reset = get_seconds_until_reset()
    hours = seconds_until_reset // 3600
    minutes = (seconds_until_reset % 3600) // 60

    print(f"\n  🛑 DAILY LIMIT REACHED: {get_today_posts()}/{DAILY_POST_LIMIT}")
    print(f"  📅 Reset in {hours}h {minutes}m (7 AM WIB)")
    print(f"  💤 Sleeping {hours}h {minutes}m until reset...\n")

    audit_logger.info(f"DAILY_LIMIT|{get_today_posts()}|sleep_{hours}h{minutes}m")

    stopped = stop_flag.wait(timeout=seconds_until_reset)
    if stopped:
        _reset_in_progress.clear()
        return True

    from storage.post_counter import reset_counter
    reset_counter()

    _reset_in_progress.clear()
    print("  🌅 New day! Resuming pipeline...\n")
    audit_logger.info("DAILY_RESET|resumed")
    return False


def refresh_news_cache():
    """Refresh news cache if needed (no-op when RSS_ENABLED is False)"""
    global _news_cache, _last_news_refresh
    if not RSS_ENABLED:
        return _news_cache
    now = time.time()
    if now - _last_news_refresh > RSS_REFRESH_INTERVAL:
        print("  📰 Refreshing news cache...")
        _news_cache = fetch_all_news(max_per_source=RSS_MAX_ARTICLES_PER_SOURCE)
        _last_news_refresh = now
        print(f"  📰 News cache updated: {len(_news_cache)} articles")
    return _news_cache


def collector_worker():
    """Fetch tokens from Binance + refresh news cache"""
    print("  🧠 Collector started")
    
    while not stop_flag.is_set():
        try:
            if check_and_sleep():
                break

            if JIT_SCHEDULING and \
                    ScheduledPostQueue().get_post_count() >= SCHEDULE_BUFFER_MAX:
                # Buffer full: skip the fetch + queueing cycle (the
                # tokens would sit unread in the PersistentQueue).
                # Wake every 15 min to refresh the news cache only,
                # so generation-time news stays fresh.
                refresh_news_cache()
                stop_flag.wait(timeout=_COLLECTOR_SLEEP_CAP)
                continue

            refresh_news_cache()
            binance_tokens = fetch_all_binance(limit=200)
            new_listings = fetch_new_listings()

            # BTC context for BTC-relative card rules: one attach per
            # batch, carried through the queue like the news fields.
            attach_btc_change(binance_tokens)

            # Enrich market caps (needed for ALPHA classification).
            # CoinGecko first (one cached call for the batch); CoinMarketCap
            # only fills symbols CoinGecko missed, and is a no-op without
            # CMC_API_KEY. Any failure leaves tokens unenriched — classify()
            # then simply skips ALPHA instead of misclassifying.
            try:
                if COINGECKO_ENABLED:
                    binance_tokens = enrich_tokens(binance_tokens)
                binance_tokens = enrich_tokens_cmc(binance_tokens)
            except Exception as e:
                logger.warning(f"Market-cap enrichment failed: {e}")

            # Satu event berita -> satu token paling relevan saja.
            # Artikel yang sudah pernah dipakai sebagai katalis tidak
            # ditempel lagi (feed RSS menampilkan 5 teratas berjam-jam,
            # jadi tanpa ini berita yang sama menempel tiap siklus).
            # Pre-JIT: artikel ditandai "dipakai" saat ditempel di
            # sini, bukan saat post terbit: ini menjamin satu event
            # maksimal satu post. Trade-off yang diterima: kalau
            # token yang mengklaim lalu gagal di score gate/dedupe,
            # event itu hangus dan tidak dicoba ke token lain.
            # JIT: penandaan pindah ke schedule time (spec 5.5) —
            # hanya draft pemenang yang membakar katalisnya; stub
            # artikel minimal ikut antrean supaya processor bisa
            # menandai (dan mengecek ulang) saat schedule.
            news_assignment = assign_news_to_tokens(
                [t.get("symbol", "") for t in binance_tokens], _news_cache)
            # Berita besar yang tidak cocok ke token mana pun masuk
            # antrean review untuk user — tidak auto-post (Langkah 7).
            for article in find_big_unmatched(_news_cache, news_assignment):
                if queue_for_review(article, suggest_review_cashtag(article)):
                    print(f"  👀 Review queue: {article.get('title', '')[:80]}")
            for token in binance_tokens:
                full_symbol = token.get("full_symbol", "")
                symbol = token.get("symbol", "")
                # age_hours comes from first_seen (fetch_all_binance);
                # the exchangeInfo last-30 heuristic used to overwrite
                # it with 12/100 for every token, erasing real ages.
                # Only cap a missing/default age for a likely-new
                # listing, never raise a measured young age.
                if full_symbol in new_listings and \
                        token.get("age_hours", 100) >= 100:
                    token["age_hours"] = 12

                assigned = [a for a in news_assignment.get(symbol, [])
                            if not is_news_seen(a)]
                if assigned:
                    catalyst = get_catalyst_summary(symbol, assigned)
                    if catalyst:
                        token["news_catalyst"] = catalyst
                        # Snapshot harga/volume SAAT berita ditempel —
                        # dipakai di prompt untuk membandingkan dengan
                        # harga/volume saat post di-generate (Langkah 6).
                        token["price_at_news"] = token.get("price", 0)
                        token["volume_at_news"] = token.get("volume_24h", 0)
                        if JIT_SCHEDULING:
                            token["news_article_keys"] = [
                                {"link": a.get("link", ""),
                                 "title": a.get("title", ""),
                                 "source": a.get("source", "")}
                                for a in assigned[:2]
                            ]
                        else:
                            for article in assigned[:2]:
                                mark_news_used(article, symbol)

            queued = 0
            for token in binance_tokens:
                if not check_and_sleep():
                    data_queue.put("binance", token)
                    queued += 1

            logger.info(f"Fetched {len(binance_tokens)} Binance tokens, queued {queued}")
            print(f"  📰 News cache age: {int(time.time() - _last_news_refresh)}s, {len(_news_cache)} articles")

            clear_old_entries()
            clear_old_news_entries()
            time.sleep(60)

        except Exception as e:
            logger.error(f"Collector error: {e}")
            time.sleep(30)


@dataclass
class Draft:
    """One generated post, pre-render.

    prepare_draft produces it (format decision + one generation, no
    rendering); finalize_draft renders the winner's card/cover. The
    pool scores Drafts and finalizes only the winner, so losing
    drafts never cost a render. `reaction` is the reaction NAME
    (the instruction text lives in prompts.reactions.REACTIONS);
    None for long-form articles and for the pre-JIT path.
    `total_score` is the score gate's weighted total, carried for
    the pool's signal component (the per-signal `scores` dict does
    not contain it).
    """

    content: str
    fmt: str
    title: "str | None"
    token: dict
    category: str
    scores: dict
    total_score: float = 0.0
    snapshot: "CardSnapshot | None" = None
    card_type: "str | None" = None
    reaction: "str | None" = None
    angle: "str | None" = None  # drawn angle/reaction echoed by the LLM (JSON "angle")
    article_json: "dict | None" = None  # validated article JSON (longform only)
    research_pack: "dict | None" = None  # research pack (longform only)
    # Experiment day plan (worker C): the mode that produced this
    # draft, the visual the day plan asked for ("banner" / "chart" /
    # "annotated chart" / "sketchnote card", or "none" when the visual
    # could not be built), and the plan's hypothesis / variable, for
    # the CSV row. All None/"" when the experiment is inactive.
    mode: "str | None" = None
    visual: "str | None" = None
    hypothesis: str = ""
    variable_tested: str = ""
    # Rebuild content layer (spec §5/§8.3): the code-selected
    # angle and (longform) title pattern. None when REBUILD_ANGLES
    # is off. Distinct from `angle` above, which is the echoed
    # opening-angle/reaction name.
    rebuild_angle: "str | None" = None
    title_pattern: "str | None" = None


def _rebuild_angle_for(token, snapshot):
    """The candidate's angle (rebuild spec §5.1), or None when
    REBUILD_ANGLES is off. Anti-collapse reads the published
    ledger's angles (recorded winner-only at schedule time under
    REBUILD_SIMILARITY; without it the ledger carries no angles
    and selection is the raw priority table)."""
    if not REBUILD_ANGLES:
        return None
    recent_angles = [u.get("angle")
                     for u in recent_devices(limit=20)]
    return select_angle(token, snapshot, recent_angles)


def _rebuild_title_pattern():
    """The article title pattern (rebuild spec §8.3), or None
    when REBUILD_ANGLES is off. Rotation reads the published
    ledger's last longform pattern."""
    if not REBUILD_ANGLES:
        return None
    recent = [u.get("title_pattern")
              for u in recent_devices(limit=20)
              if u.get("fmt") == "longform"]
    return select_title_pattern(recent)


def prepare_draft(token, category, scores, reaction=None, memory=None,
                  total_score=0.0, avoid_openers=None, mode=None,
                  day_plan=None):
    """Decide the format, generate once. No rendering.

    The format is decided BEFORE generation (spec section 7: no
    extra LLM passes — exactly one generation call per draft, plus
    at most one validation retry inside generate_post).
    Returns a Draft, or None when nothing could be generated.
    Degradation, never drops:
    - image + missing snapshot (klines failed) -> short text draft,
      and no image slot is consumed.
    - image + no matching card type -> short text draft, and no
      image slot is consumed.
    - longform + generation failure -> ONE fallback generate_post
      call, audit-logged; the only path with a second LLM call.
    Render-failure fallbacks live in finalize_draft, which runs
    only for the scheduled winner.

    `reaction` is a tentative (name, instruction) draw from the
    pool; it replaces the opening angle (and the card-type angle
    mapping) for this draft. `memory` is a pre-formatted MEMORY
    block for the prompt, or None. Both default to the pre-JIT
    behavior: angle deck / card-type mapping, no memory block.
    `avoid_openers` is the 5 most recent scheduled post texts (the
    prompt's avoid-list); None means generate_post gets no list.
    generate_post returns the JSON dict; this function unwraps the
    "post" field into Draft.content and the echoed "angle" into
    Draft.angle.

    Experiment (worker C): `day_plan` is the dict from
    experiment.current_day_plan (None when inactive) and `mode` its
    mode (derived from the plan when not passed). When a plan is
    present: deep-signal forces the longform path with
    require_question=True, but only while the daily longform cap
    has room (rebuild spec §4.2 — the rotation used to bypass the
    cap and force ~2/7 of all posts into articles; at cap the
    draft falls to short instead); pulse/contrarian/onchain go through
    generate_post(mode=mode) with closing_question=True; a short
    draft whose visual requires an image is forced through the
    snapshot + card-type selection exactly as the fmt=="image" path
    does (snapshot/card-type unavailable -> short text, visual
    "none", IMAGE_FALLBACK). When day_plan is None every mode
    branch is skipped and behaviour is byte-identical to today.
    """
    format_counts = get_format_counts()
    fmt, justification = select_post_format_with_reason(
        token, category, scores, format_counts)
    symbol = token.get("symbol", "?")
    snapshot = None

    # Experiment plan: mode + visual + the CSV fields. mode defaults
    # to the plan's mode; visual is the plan's visual until a
    # fallback records "none".
    visual = None
    hypothesis = ""
    variable_tested = ""
    if day_plan is not None:
        visual = day_plan.get("visual")
        if mode is None:
            mode = day_plan.get("mode")
        hypothesis = day_plan.get("hypothesis", "") or ""
        variable_tested = day_plan.get("variable_tested", "") or ""
        if mode == "deep-signal":
            if (format_counts.get("longform", 0) or 0) \
                    < LONGFORM_MAX_PER_DAY:
                fmt = "longform"
            else:
                # Cap full: the experiment rotation must not bypass
                # LONGFORM_MAX_PER_DAY (rebuild spec §4.2).
                fmt = "short"
                audit_logger.info(
                    f"LONGFORM_CAP|{symbol}|deep-signal|"
                    f"cap={LONGFORM_MAX_PER_DAY}")
        elif mode in ("pulse", "contrarian", "onchain") \
                and fmt == "longform":
            # The day's format is a short mode, never long-form.
            fmt = "short"

    card_type = None
    if fmt == "image":
        # ONE snapshot for this post: the prompt and the card both
        # read from it, so their numbers can never disagree. No
        # snapshot means no card data — text-only, slot not consumed.
        snapshot = build_snapshot(token)
        if snapshot is None:
            print(f"  ⚠️ No klines for ${symbol}, falling back to short text")
            audit_logger.info(f"IMAGE_FALLBACK|{symbol}|klines_failed")
            fmt = "short"
            if day_plan is not None:
                visual = "none"
        else:
            # The card type is decided BEFORE generation and drives
            # the text (mapped opening angle + closing question on
            # the pre-JIT path; the reaction on the JIT path).
            # No matching type: an ordinary post, slot not consumed.
            card_type = select_card_type(
                change=token.get("price_change_percent", 0) or 0,
                volume_ratio=snapshot.volume_ratio,
                range_width_pct=snapshot.range_width_pct,
                range_position=snapshot.range_position,
                btc_relative=snapshot.btc_relative)
            if card_type is None:
                print(f"  ⚠️ No card type for ${symbol}, falling back to short text")
                audit_logger.info(f"IMAGE_FALLBACK|{symbol}|no_card_type")
                fmt = "short"
                if day_plan is not None:
                    visual = "none"
    elif (day_plan is not None and fmt == "short"
            and visual in _experiment.IMAGE_VISUALS):
        # Forced image: the day plan's visual needs a card/banner,
        # so a short draft goes through the same snapshot +
        # card-type selection as the fmt=="image" path. Unavailable
        # snapshot/card type -> short text, visual "none".
        snapshot = build_snapshot(token)
        if snapshot is None:
            print(f"  ⚠️ No klines for ${symbol}, falling back to short text")
            audit_logger.info(f"IMAGE_FALLBACK|{symbol}|klines_failed")
            visual = "none"
        else:
            card_type = select_card_type(
                change=token.get("price_change_percent", 0) or 0,
                volume_ratio=snapshot.volume_ratio,
                range_width_pct=snapshot.range_width_pct,
                range_position=snapshot.range_position,
                btc_relative=snapshot.btc_relative)
            if card_type is None:
                print(f"  ⚠️ No card type for ${symbol}, falling back to short text")
                audit_logger.info(f"IMAGE_FALLBACK|{symbol}|no_card_type")
                visual = "none"
            else:
                fmt = "image"

    reaction_name = reaction[0] if reaction else None

    if fmt == "longform":
        # The snapshot is built for long-form too: the research pack
        # needs it, and the banner needs its closes. Klines failure
        # -> snapshot None: the article still generates (the pack
        # marks the snapshot fields missing) and finalize publishes
        # coverless. The justification is the editorial angle the
        # pack carries; memory is the pre-formatted MEMORY block.
        snapshot = build_snapshot(token)
        # Rebuild angle + title pattern (spec §5/§8.3): selected
        # once per candidate, passed only when REBUILD_ANGLES is
        # on so the flag-off call is byte-identical.
        rebuild_angle = _rebuild_angle_for(token, snapshot)
        title_pattern = _rebuild_title_pattern()
        longform_extra = {}
        if REBUILD_ANGLES:
            longform_extra = {"angle": rebuild_angle,
                              "title_pattern": title_pattern}
        result = generate_longform(token, category, scores,
                                   snapshot=snapshot,
                                   justification=justification,
                                   memory=memory,
                                   require_question=(mode == "deep-signal"),
                                   **longform_extra)
        if result is None:
            print(f"  ⚠️ Long-form failed for ${symbol}, falling back to short text")
            audit_logger.info(f"LONGFORM_FALLBACK|{symbol}|{category}|generate_failed")
            fmt = "short"
            # Experiment fallback: the day's visual still needs an
            # image when the snapshot supports one; otherwise the
            # fallback is short text and the visual records "none".
            fallback_card_type = None
            fallback_closing_question = False
            if (day_plan is not None
                    and visual in _experiment.IMAGE_VISUALS):
                if snapshot is None:
                    print(f"  ⚠️ No klines for ${symbol}, falling back to short text")
                    audit_logger.info(f"IMAGE_FALLBACK|{symbol}|klines_failed")
                    visual = "none"
                else:
                    fallback_card_type = select_card_type(
                        change=token.get("price_change_percent", 0) or 0,
                        volume_ratio=snapshot.volume_ratio,
                        range_width_pct=snapshot.range_width_pct,
                        range_position=snapshot.range_position,
                        btc_relative=snapshot.btc_relative)
                    if fallback_card_type is None:
                        print(f"  ⚠️ No card type for ${symbol}, falling back to short text")
                        audit_logger.info(f"IMAGE_FALLBACK|{symbol}|no_card_type")
                        visual = "none"
                    else:
                        fmt = "image"
                        fallback_closing_question = True
            snapshot_dict = snapshot_dict_for_prompt(token, snapshot)
            fallback_extra = ({"angle": rebuild_angle}
                              if REBUILD_ANGLES else {})
            generated = generate_post(token, category, scores,
                                      reaction=reaction, memory=memory,
                                      snapshot=snapshot, snapshot_dict=snapshot_dict,
                                      avoid_openers=avoid_openers,
                                      card_type=fallback_card_type,
                                      closing_question=fallback_closing_question,
                                      **fallback_extra)
            if generated is None:
                return None
            return Draft(content=generated["post"], fmt=fmt, title=None, token=token,
                         category=category, scores=scores,
                         total_score=total_score, reaction=reaction_name,
                         angle=generated.get("angle") or reaction_name,
                         snapshot=snapshot, card_type=fallback_card_type,
                         mode=mode, visual=visual,
                         hypothesis=hypothesis,
                         variable_tested=variable_tested,
                         rebuild_angle=rebuild_angle)
        title, content = result
        # Long-form articles carry no opener reaction; the tentative
        # draw (if any) is discarded with the draft's reaction slot.
        # The validated article JSON + research pack ride on the
        # Draft for finalize_draft (banner) and the CSV record.
        meta = _post_gen.LAST_DRAFT_META
        return Draft(content=content, fmt=fmt, title=title, token=token,
                     category=category, scores=scores,
                     total_score=total_score, snapshot=snapshot,
                     article_json=meta.get("article"),
                     research_pack=meta.get("research_pack"),
                     mode=mode, visual=visual,
                     hypothesis=hypothesis,
                     variable_tested=variable_tested,
                     rebuild_angle=rebuild_angle,
                     title_pattern=title_pattern)

    # Image posts generate from the snapshot-enriched token copy so
    # the prompt carries the same derived numbers the card shows,
    # with the card type's mapped opening angle and a closing
    # question the card repeats — or the pool's reaction on the JIT
    # path. Exactly one LLM call, as always.
    gen_token = token
    opening_angle = None
    closing_question = False
    if fmt == "image" and snapshot is not None:
        gen_token = dict(token)
        gen_token["volume_7d_avg"] = snapshot.volume_7d_avg
        gen_token["volume_ratio_7d"] = snapshot.volume_ratio
        gen_token["btc_change_24h"] = snapshot.btc_change
        if reaction is None:
            opening_angle = card_type_angle(card_type)
        closing_question = True
    # Experiment short modes always end with the closing question
    # (the mode instruction + question gate in generate_post).
    if mode in ("pulse", "contrarian", "onchain"):
        closing_question = True

    snapshot_dict = snapshot_dict_for_prompt(gen_token, snapshot)
    # Rebuild angle (spec §5.1): selected once per candidate from
    # the snapshot-enriched token; passed only when REBUILD_ANGLES
    # is on so the flag-off call is byte-identical. Plain short
    # candidates carry no snapshot, so volume-ratio rules fire
    # only when the token itself carries volume_ratio_7d.
    rebuild_angle = _rebuild_angle_for(gen_token, snapshot)
    short_extra = {"angle": rebuild_angle} if REBUILD_ANGLES else {}
    generated = generate_post(gen_token, category, scores,
                              opening_angle=opening_angle,
                              closing_question=closing_question,
                              reaction=reaction, memory=memory,
                              snapshot=snapshot, snapshot_dict=snapshot_dict,
                              avoid_openers=avoid_openers,
                              card_type=card_type,
                              mode=(mode if mode in ("pulse", "contrarian",
                                                    "onchain") else None),
                              **short_extra)
    if generated is None:
        return None
    return Draft(content=generated["post"], fmt=fmt, title=None, token=token,
                 category=category, scores=scores, total_score=total_score,
                 snapshot=snapshot, card_type=card_type,
                 reaction=reaction_name,
                 angle=generated.get("angle") or reaction_name,
                 mode=mode, visual=visual,
                 hypothesis=hypothesis,
                 variable_tested=variable_tested,
                 rebuild_angle=rebuild_angle)


def finalize_draft(draft):
    """Render the winner's card/cover. Returns the
    (content, format, title, image_paths) tuple prepare_post has
    always returned. Render-failure fallbacks (unchanged):
    - image + render failure -> scheduled as short text, and no
      image slot is consumed.
    - longform + render failure -> scheduled as an article without
      a cover (the poster publishes coverless articles by design).
      Scheduling a 600-900-word article as "short" would truncate
      it to 900 chars, so the format is kept.
    """
    content, fmt, title = draft.content, draft.fmt, draft.title
    symbol = draft.token.get("symbol", "?")
    image_paths = None
    if not VISUALS_ENABLED:
        # PIL retired (29 Nov 2026, zyel: "Pensiun total, tanpa PIL"):
        # no bot-generated visuals at all. Short-form publishes
        # text-only (same as the render-failure fallback) and
        # long-form publishes cover-less (same as the cover-failure
        # fallback). The day plan's visual is ignored at render
        # time, so banner/chart arms both publish cleanly.
        if fmt == "image":
            audit_logger.info(f"VISUALS_DISABLED|{symbol}|image_to_text")
            fmt = "short"
        elif fmt == "longform":
            audit_logger.info(f"VISUALS_DISABLED|{symbol}|coverless")
        return content, fmt, title, None
    if fmt == "image":
        if (draft.visual or None) == "banner":
            # Experiment visual switch: the day plan asked for a
            # banner instead of the card. The banner reuses B's
            # module with no new render code: headline = the post's
            # first two lines (space-joined — the banner wraps by
            # width), deck none, stance from the token's 24h change.
            # Snapshot is the draft's, or a fresh build; a banner
            # failure falls back to the card the draft was built
            # for, and a card failure falls back to short text.
            # LAST_BANNER_STYLE is cleared first so a card fallback
            # can never inherit a stale style at schedule time.
            _banner.LAST_BANNER_STYLE = {}
            snapshot = draft.snapshot or build_snapshot(draft.token)
            banner_done = False
            if snapshot is None:
                print(f"  ⚠️ No klines for ${symbol}, falling back to card")
                audit_logger.info(f"IMAGE_FALLBACK|{symbol}|klines_failed")
            else:
                try:
                    lines = [line.strip() for line in
                             (content or "").split("\n") if line.strip()][:2]
                    headline = " ".join(lines)
                    chg = draft.token.get("price_change_percent", 0) or 0
                    stance = derive_stance(chg, draft.category)
                    image_paths = [_banner.render_article_banner(
                        draft.token, snapshot, stance, "", headline,
                        style=None)]
                    banner_done = True
                except _banner.BannerAssertionError as e:
                    print(f"  ⚠️ Banner assertion failed for ${symbol} ({e}), falling back to card")
                    audit_logger.info(f"IMAGE_FALLBACK|{symbol}|banner_mismatch")
                except CardRenderError as e:
                    print(f"  ⚠️ Banner render failed for ${symbol} ({e}), falling back to card")
                    audit_logger.info(f"IMAGE_FALLBACK|{symbol}|cover_render_failed")
            if not banner_done:
                try:
                    image_paths = [render_card(
                        draft.token, snapshot=snapshot,
                        card_type=draft.card_type,
                        question=extract_closing_question(content),
                        reaction=draft.reaction)]
                except CardRenderError as e:
                    print(f"  ⚠️ Card render failed for ${symbol} ({e}), falling back to short text")
                    audit_logger.info(f"IMAGE_FALLBACK|{symbol}|render_failed")
                    fmt = "short"
                    image_paths = None
        else:
            try:
                image_paths = [render_card(
                    draft.token, snapshot=draft.snapshot,
                    card_type=draft.card_type,
                    question=extract_closing_question(content),
                    reaction=draft.reaction)]
            except CardRenderError as e:
                print(f"  ⚠️ Card render failed for ${symbol} ({e}), falling back to short text")
                audit_logger.info(f"IMAGE_FALLBACK|{symbol}|render_failed")
                fmt = "short"
                image_paths = None
    elif fmt == "longform":
        # The article cover is a banner rendered from the research
        # pack + the validated article JSON — never the old plain
        # card. A banner problem never drops the article: render or
        # assertion failure publishes coverless, format kept.
        # LAST_BANNER_STYLE is cleared first so a coverless article
        # can never inherit a stale style at schedule time.
        _banner.LAST_BANNER_STYLE = {}
        if draft.snapshot is None:
            # Klines failed: no closes, no banner — the article
            # still publishes coverless.
            print(f"  ⚠️ No klines for ${symbol}, publishing article without cover")
            audit_logger.info(f"IMAGE_FALLBACK|{symbol}|klines_failed")
            image_paths = None
        else:
            try:
                article = draft.article_json or {}
                headline = (article.get("headline") or "").strip()
                deck = (article.get("deck") or "").strip()
                stance = (article.get("stance") or "").strip().upper()
                chg = draft.token.get("price_change_percent", 0) or 0
                if not headline:
                    # Code-built fallback: {SYMBOL} {VERB} {chg}%.
                    headline = (f"{symbol} {verb_for_change(chg)} "
                                f"{chg:+.1f}%")
                if stance not in ("BEARISH", "BULLISH", "NEUTRAL"):
                    stance = derive_stance(chg, draft.category)
                # AUTO style from the real research pack; the pack's
                # facts carry no closes, so hand the selection the
                # snapshot's closes (copy — the stored pack is not
                # mutated) or style C could never be picked.
                style = None
                pack = draft.research_pack
                if pack is not None:
                    sel_pack = pack
                    closes = draft.snapshot.closes or []
                    if closes:
                        sel_pack = dict(pack)
                        sel_pack["facts"] = {
                            **(pack.get("facts") or {}),
                            "closes": list(closes),
                        }
                    style = _banner.select_banner_style(sel_pack, article)
                image_paths = [_banner.render_article_banner(
                    draft.token, draft.snapshot, stance, deck, headline,
                    style=style)]
            except _banner.BannerAssertionError as e:
                print(f"  ⚠️ Banner assertion failed for ${symbol} ({e}), publishing without cover")
                audit_logger.info(f"IMAGE_FALLBACK|{symbol}|banner_mismatch")
                image_paths = None
            except CardRenderError as e:
                print(f"  ⚠️ Banner render failed for ${symbol} ({e}), publishing without cover")
                audit_logger.info(f"IMAGE_FALLBACK|{symbol}|cover_render_failed")
                image_paths = None
    return content, fmt, title, image_paths


def prepare_post(token, category, scores, reaction=None, memory=None,
                 total_score=0.0, mode=None, day_plan=None):
    """Thin wrapper: draft + finalize. Existing call sites keep
    working unchanged; the pool path calls the two phases
    separately so only the winner is rendered. `mode`/`day_plan`
    thread the experiment plan into prepare_draft (None = inactive,
    today's behaviour)."""
    draft = prepare_draft(token, category, scores, reaction=reaction,
                          memory=memory, total_score=total_score,
                          mode=mode, day_plan=day_plan)
    if draft is None:
        return None
    return finalize_draft(draft)


# ---------------- JIT pool ----------------
# One pool round at a time, even if PROCESSOR_WORKERS ever grows
# past 1: rounds share the reaction deck, the variant cursors, and
# the scheduled queue.
_pool_lock = threading.Lock()

# Buffer-full sleep caps (spec 4.2): the processor wakes when the
# next post fires (+30s) or after 30 min; the collector wakes every
# 15 min to refresh the news cache only. An empty pool round backs
# off 60s so a dry queue or a throttled provider doesn't hot-loop.
_PROCESSOR_SLEEP_CAP = 1800
_COLLECTOR_SLEEP_CAP = 900
_POOL_EMPTY_BACKOFF = 60

# Shared generation budget + abstain backoff (rebuild spec §4.7,
# audit round 8 A1-R). One finite daily budget (unit: pool rounds,
# cap MAX_POOL_ROUNDS_PER_DAY) consumed BEFORE every paid generation
# attempt on BOTH processor paths — JIT pool round and pre-JIT
# legacy prepare_post — whatever JIT_SCHEDULING parses to. Failed,
# abstained, and exception attempts have already consumed their
# round; state persists across restarts and corrupt state fails
# closed (storage/generation_budget.py). Consecutive empty rounds
# back off on the ladder, reset by a scheduled post. The cap is
# finite by construction (config default 48, maximum 144); a
# non-positive value reaching here anyway is treated as 48.
_POOL_BACKOFF_LADDER = (60, 180, 300, 600)


def _pool_round_cap() -> int:
    try:
        cap = int(MAX_POOL_ROUNDS_PER_DAY)
    except (TypeError, ValueError):
        return 48
    return cap if cap > 0 else 48


def _pool_budget_exhausted() -> bool:
    return generation_budget.exhausted(_pool_round_cap())


def _consume_generation_budget() -> bool:
    """Consume one round before a generation attempt (either path).
    False = budget spent/corrupt/unpersistable: do not generate."""
    return generation_budget.try_consume(_pool_round_cap())


def _record_generation_outcome(scheduled: bool):
    generation_budget.record_outcome(scheduled)


def _pool_empty_backoff() -> int:
    """Seconds to wait after an abstain/empty round: ladder
    60->180->300->600 on consecutive empty rounds (§4.7)."""
    _, empty = generation_budget.peek()
    step = min(max(empty - 1, 0), len(_POOL_BACKOFF_LADDER) - 1)
    return _POOL_BACKOFF_LADDER[step]


def _chain_time(last_time, current_time, delay):
    """Chain a new post after the last scheduled one; fall back to
    now + delay when the queue is empty (last_time None) or the last
    post is already due. None-safe by construction."""
    if last_time and last_time > current_time:
        return last_time + delay
    return current_time + delay


def _sleep_until_next_post(scheduled_queue, cap_seconds):
    """Sleep until the earliest scheduled post fires (+30s), capped.
    Interruptible via stop_flag. A 1s sleep when the queue is empty
    (defensive: callers checked the buffer is full first)."""
    next_time = scheduled_queue.get_next_post_time()
    if next_time is None:
        wait = 1.0
    else:
        wait = max(1.0, next_time - time.time() + 30)
    wait = min(wait, cap_seconds)
    print(f"  💤 Buffer full, sleeping {wait:.0f}s until the next slot...")
    stop_flag.wait(timeout=wait)


def _strip_stale_catalyst(token):
    """Drop a catalyst whose article another post already used (the
    article was attached before that post scheduled). The token
    competes on signal alone; nothing is marked."""
    for key in ("news_catalyst", "price_at_news", "volume_at_news",
                "news_article_keys"):
        token.pop(key, None)


def _collect_candidates(worker_id, pool_size):
    """Pull + classify + gate tokens until pool_size candidates or
    the queue is exhausted this cycle (a get() timeout ends the
    collection). Consumed items are gone whether or not they pass
    the gates — same as the pre-JIT processor. Returns a list of
    (token, category, scored, hook)."""
    from prompts.styles import get_hook

    candidates = []
    while len(candidates) < pool_size:
        item = data_queue.get(timeout=5)
        if item is None:
            break
        source, raw = item
        token = normalize_token(raw, source=source)
        cat = classify(token)
        if not cat:
            continue
        scored = score_token(token, cat)
        if not scored["passes"]:
            print(f"  🚫 P{worker_id}: {token['symbol']} → {cat} "
                  f"(score too low: total={scored['total']:.2f}, "
                  f"primary={scored['primary']:.2f})")
            audit_logger.info(
                f"SCORE_REJECTED|{token['symbol']}|{cat}|"
                f"total={scored['total']:.2f}|primary={scored['primary']:.2f}")
            continue
        hook = get_hook(cat) or "default"
        market_cap = token.get("market_cap", 0)
        if is_duplicate(token["symbol"], cat, market_cap, hook):
            continue
        # normalize_token drops these fields, so carry them from the
        # raw queue item like the pre-JIT processor does.
        for key in ("news_catalyst", "price_at_news", "volume_at_news",
                    "btc_change_24h", "news_article_keys"):
            if key in raw:
                token[key] = raw[key]
        # Catalyst re-check: the article may have been used by a
        # post scheduled after this token was queued (schedule-time
        # marking, spec 5.5). A stale catalyst is stripped, never
        # re-marked.
        stubs = token.get("news_article_keys") or []
        if stubs and any(is_news_seen(s) for s in stubs
                         if isinstance(s, dict)):
            _strip_stale_catalyst(token)
        candidates.append((token, cat, scored, hook))
    return candidates


def _provider_meta():
    """Provider/model that answered the last generation, or fallbacks.
    Never hardcoded: both schedule sites read llm.last_call_meta."""
    meta = llm.last_call_meta or {}
    return meta.get("provider") or "unknown", meta.get("model") or ""


def _record_scheduled_post(symbol, angle, card_type, content,
                           format=None, prompt_version=None, mode="",
                           hypothesis="", variable_tested=""):
    """One logs/posts.csv row for a scheduled post. Best-effort:
    a logging failure must never break scheduling. format/mode/
    hypothesis/variable_tested are the experiment columns (spec §7);
    mode/hypothesis/variable_tested stay "" until worker C wires the
    day plan — the CSV columns exist now so rows are joinable."""
    try:
        provider, model = _provider_meta()
        append_post_row(symbol=symbol, angle=angle or "",
                        card_type=card_type or "none",
                        word_count=len((content or "").split()),
                        model=model, provider=provider,
                        prompt_version=prompt_version or PROMPT_VERSION,
                        format=format or "short", mode=mode,
                        hypothesis=hypothesis,
                        variable_tested=variable_tested)
    except Exception as e:
        logger.warning(f"posts.csv write failed for ${symbol}: {e}")


def _record_published(symbol, fmt, title, content, angle=None,
                      title_pattern=None):
    """Winner-only published recording (rebuild spec §7.4/§8.4):
    the extended device/image-family ledger entry, the published
    text for similarity/novelty, and the in-memory history — all
    at schedule time, the commitment point, so pool losers never
    pollute any of them. Caller gates on REBUILD_SIMILARITY.
    Best-effort: a recording failure never breaks scheduling."""
    text = (f"{title}\n\n{content}"
            if fmt == "longform" and title else content)
    try:
        record_device_use(content, symbol, angle=angle, fmt=fmt,
                          title_pattern=title_pattern)
        record_published_text(fmt, text, symbol, angle=angle)
        add_to_recent(text)
    except Exception as e:
        logger.warning(f"published recording failed for "
                       f"${symbol}: {e}")


def _schedule_winner(worker_id, draft, hook, scheduled_queue):
    """Finalize + schedule the pool winner: render, chain the time,
    record every commitment (format cap, dedupe, memory, reaction,
    variant, news). Mirrors the pre-JIT schedule step so queue rows
    stay identical. Returns True."""
    content, fmt, title, image_paths = finalize_draft(draft)
    token = draft.token
    symbol = token["symbol"]
    current_time = time.time()
    delay = get_post_delay()
    scheduled_time = _chain_time(scheduled_queue.get_last_post_time(),
                                 current_time, delay)
    if experiment_window_active():
        # Experiment window: the post may only go out 07:30-09:30
        # WIB — clamp the chained time into the window.
        scheduled_time = clamp_to_experiment_window(scheduled_time)
    if quiet_hours_active():
        # Quiet hours (rebuild spec §4.4): a chained time inside
        # quiet shifts to quiet end + the distributed gap already
        # drawn above — never a pile-up at exactly 06:00:00.
        scheduled_time = shift_out_of_quiet(scheduled_time,
                                            delay_seconds=delay)
    session = get_current_session()
    provider, _model = _provider_meta()
    scheduled_queue.add_post(
        post=content,
        category=draft.category,
        symbol=symbol,
        scheduled_time=scheduled_time,
        hook=hook,
        session=session,
        provider=provider,
        format=fmt,
        title=title,
        image_paths=image_paths,
    )
    if fmt == "longform":
        # The banner style rides in card_type so the experiment log
        # can join style to views; coverless articles record "none".
        if image_paths:
            banner_style = (_banner.LAST_BANNER_STYLE or {}).get("style")
            csv_card_type = (f"banner:{banner_style}"
                             if banner_style else "none")
        else:
            csv_card_type = "none"
    else:
        csv_card_type = draft.card_type
        if (draft.visual or None) == "banner" and image_paths:
            # The banner rendered instead of the card: record it.
            # When the banner failed and the card rendered instead,
            # LAST_BANNER_STYLE is empty (finalize clears it first)
            # and the draft's card type stands.
            banner_style = (_banner.LAST_BANNER_STYLE or {}).get("style")
            if banner_style:
                csv_card_type = f"banner:{banner_style}"
    # Rebuild angle (spec §5.1): the published angle lands in the
    # posts.csv variable_tested column and the audit log, so the
    # distribution is verifiable from logs. It takes the column
    # over the experiment variable while REBUILD_ANGLES is on.
    csv_variable = draft.variable_tested or ""
    if REBUILD_ANGLES and draft.rebuild_angle:
        csv_variable = draft.rebuild_angle
        audit_logger.info(
            f"ANGLE|{symbol}|{draft.rebuild_angle}|{fmt}")
    _record_scheduled_post(symbol, draft.angle or draft.reaction,
                           csv_card_type, content, format=fmt,
                           prompt_version=(ARTICLE_PROMPT_VERSION
                                           if fmt == "longform"
                                           else PROMPT_VERSION),
                           mode=draft.mode or "",
                           hypothesis=draft.hypothesis or "",
                           variable_tested=csv_variable)
    # Scheduling is the commitment point for the per-format daily
    # caps, the dedupe record, the post memory, the reaction deck,
    # the variant rotation, and the news catalyst: losers record
    # none of these.
    if fmt in ("image", "longform"):
        increment_format_count(fmt)
    mark_posted(symbol, draft.category, hook, token.get("market_cap", 0))
    record_memory(symbol, token.get("price_change_percent", 0), content)
    if draft.reaction:
        record_reaction_used(draft.reaction)
        advance_variant(draft.reaction)
    for stub in token.get("news_article_keys") or []:
        if isinstance(stub, dict):
            mark_news_used(stub, symbol)
    # Published ledger + similarity history (rebuild spec
    # §7.4/§8.4): winner only, at schedule time.
    if REBUILD_SIMILARITY:
        _record_published(symbol, fmt, title, content,
                          angle=draft.rebuild_angle,
                          title_pattern=draft.title_pattern)
    wait_min = (scheduled_time - current_time) / 60
    print(f"  ✍️ P{worker_id}: {symbol} → {draft.category} [{fmt}] "
          f"scheduled in {wait_min:.1f} min")
    audit_logger.info(
        f"SCHEDULED|{symbol}|{draft.category}|{hook}|{session}|"
        f"{int(scheduled_time)}|{fmt}")
    logger.info(f"POST_SCHEDULED: {symbol} -> {draft.category} [{fmt}] "
                f"scheduled in {wait_min:.1f} min")
    return True


def _score_pool_drafts(drafts, recent_openers):
    """Score pool drafts, logging DRAFT_SCORED / DRAFT_REJECTED
    per draft. Returns [(draft, hook, DraftScore)] for the drafts
    that survive.

    Flag-off: the legacy 45/30/25 score_draft and log format,
    exactly. REBUILD_SCORING: the editorial scorer (spec §6) with
    its §7 hard rejections — rejected drafts leave the pool, no
    regeneration. REBUILD_SIMILARITY alone: legacy scoring plus
    the similarity hard reject against published texts (§7.3),
    so the levers roll back independently. Published texts and
    the ledger are read once per round, only when a rebuild flag
    needs them."""
    scored = []
    ledger = None
    published_by_group = None
    if REBUILD_SCORING or REBUILD_SIMILARITY:
        ledger = recent_devices(limit=20)
        published_by_group = {
            group: [e["text"] for e in recent_published(fmt=group)]
            for group in ("short", "longform")}
    for draft, hook in drafts:
        symbol = draft.token['symbol']
        group = "longform" if draft.fmt == "longform" else "short"
        similarity_text = (
            f"{draft.title}\n\n{draft.content}"
            if draft.fmt == "longform" and draft.title
            else draft.content)
        if REBUILD_SCORING:
            result = score_draft_editorial(
                draft.content, draft.token, draft.total_score,
                snapshot=draft.snapshot,
                angle=draft.rebuild_angle, fmt=draft.fmt,
                title=draft.title,
                published_texts=published_by_group[group],
                ledger=ledger,
                similarity_text=similarity_text)
        else:
            result = score_draft(draft.content, draft.token,
                                 draft.total_score, recent_openers,
                                 draft.snapshot)
            if result is not None and REBUILD_SIMILARITY:
                sim = max_similarity(
                    similarity_text, published_by_group[group])
                if sim > SIMILARITY_THRESHOLD:
                    audit_logger.info(
                        f"DRAFT_REJECTED|{symbol}|"
                        f"{draft.reaction or '-'}|"
                        f"similarity:{sim:.3f}")
                    continue
        if result is None:
            audit_logger.info(
                f"DRAFT_REJECTED|{symbol}|"
                f"{draft.reaction or '-'}|validate_failed")
            continue
        hard_reject = getattr(result, "hard_reject", None)
        if hard_reject:
            audit_logger.info(
                f"DRAFT_REJECTED|{symbol}|"
                f"{draft.reaction or '-'}|{hard_reject}")
            continue
        audit_logger.info(
            f"DRAFT_SCORED|{symbol}|"
            f"{draft.reaction or '-'}|{result.total:.1f}|"
            f"{result.components_str()}")
        scored.append((draft, hook, result))
    return scored


def _run_pool_round_once(worker_id, scheduled_queue=None):
    """One JIT pool round: collect -> draft -> score -> schedule the
    winner. Returns (scheduled, counted): counted is False for
    the pre-check exits (daily limit, quota, buffer full) that
    never reach candidate collection, so they do not burn the
    §4.7 round budget. Serialized by _pool_lock.

    Rate-limit early-exit: when a draft call hits a 429, the loop
    stops immediately and the winner is picked from the drafts
    already completed; with zero drafts the round ends empty
    (POOL_EMPTY|rate_limited). DRAFT_POOL_SIZE=1 skips scoring and
    finalizes the single draft directly.
    """
    with _pool_lock:
        queue = scheduled_queue or ScheduledPostQueue()
        if not can_post():
            return False, False
        if experiment_window_active() and not has_daily_quota(
                queue.get_post_count()):
            # JIT quota gate (window only): with DAILY_POST_LIMIT=1
            # the JIT path must not queue a second post the day
            # cannot publish. When the window is OFF this gate is
            # not applied — JIT quota behaviour is unchanged there.
            audit_logger.info(
                f"QUOTA_FULL|jit|posted={get_today_posts()}|"
                f"queued={queue.get_post_count()}")
            return False, False
        if queue.get_post_count() >= SCHEDULE_BUFFER_MAX:
            return False, False
        # Consume the shared generation budget BEFORE any draft
        # generation (A1-M3: an exception after generation must not
        # bypass accounting). Pre-check exits above never reach
        # here, so they do not burn budget.
        if not _consume_generation_budget():
            audit_logger.info("POOL_BUDGET|exhausted_at_consume")
            return False, False
        pool_size = DRAFT_POOL_SIZE
        candidates = _collect_candidates(worker_id, pool_size)
        if not candidates:
            print(f"  📭 P{worker_id}: pool round, no candidates")
            audit_logger.info("POOL_EMPTY|no_candidates")
            return False, True
        drafts = []
        rate_limited = False
        # The avoid-list (5 most recent scheduled openers) is fetched
        # once per round and feeds both the prompt (via prepare_draft)
        # and the opener-freshness check below — one snapshot of the
        # queue for the whole round. The experiment day plan is
        # computed once per round the same way, and passed into
        # prepare_draft; when inactive it is None and the draft call
        # is byte-identical to today (no new kwargs — older stubs
        # with the pre-experiment signature keep working).
        recent_openers = queue.get_recent_scheduled_posts(5)
        day_plan = _experiment.current_day_plan()
        draft_extra = {}
        if day_plan is not None:
            draft_extra = {"mode": day_plan.get("mode"),
                           "day_plan": day_plan}
        for token, cat, scored, hook in candidates:
            memory_rec = get_memory(token["symbol"])
            reaction = draw_reaction(token, memory_rec)
            memory_block = format_memory_block(
                memory_rec, token["symbol"],
                token.get("price_change_percent", 0))
            t0 = time.time()
            draft = prepare_draft(token, cat, scored["scores"],
                                  reaction=reaction,
                                  memory=memory_block or None,
                                  total_score=scored["total"],
                                  avoid_openers=recent_openers,
                                  **draft_extra)
            if draft is None:
                if was_rate_limited_since(t0):
                    rate_limited = True
                    print(f"  ⚠️ P{worker_id}: rate limit hit, "
                          "stopping the round early")
                    audit_logger.info("POOL_429|early_exit|"
                                      f"{len(drafts)}_drafts_done")
                    break
                continue
            drafts.append((draft, hook))
        if not drafts:
            reason = "rate_limited" if rate_limited else "all_drafts_failed"
            print(f"  📭 P{worker_id}: pool round empty ({reason})")
            audit_logger.info(f"POOL_EMPTY|{reason}")
            return False, True
        scored_drafts = None
        if pool_size == 1 and not (REBUILD_SCORING
                                   or REBUILD_SIMILARITY):
            # Single-draft pool: skip scoring, finalize directly.
            winner, winner_hook = drafts[0]
        else:
            # Pool-size-1 under a rebuild flag still scores, so
            # the §7 hard rejections apply; the abstain threshold
            # does not (pool-1 semantics preserved below).
            scored_drafts = _score_pool_drafts(drafts, recent_openers)
            if not scored_drafts:
                print(f"  📭 P{worker_id}: pool round empty (all_rejected)")
                audit_logger.info("POOL_EMPTY|all_rejected")
                return False, True
            # Abstain: when even the best draft is weak, schedule
            # nothing — a quiet round beats a weak post. The
            # processor backs off per _pool_empty_backoff (§4.7).
            best_total = max(s.total for _, _, s in scored_drafts)
            if pool_size > 1 and best_total < ABSTAIN_THRESHOLD:
                print(f"  🙅 P{worker_id}: pool round abstains "
                      f"(best {best_total:.1f} < {ABSTAIN_THRESHOLD})")
                audit_logger.info(
                    f"POOL_ABSTAIN|best={best_total:.1f}|"
                    f"threshold={ABSTAIN_THRESHOLD}|"
                    f"n_drafts={len(scored_drafts)}")
                return False, True
            winner, winner_hook, _ = scored_drafts[pick_winner(
                [s for _, _, s in scored_drafts])]
        # Mixed-pool cap enforcement (rebuild spec §4.2): a longform
        # winner while today's article cap is already full falls to
        # the best short draft in the same round instead of dropping
        # the round. The fallback still has to clear the abstain
        # threshold; with no qualifying short the round abstains.
        if winner.fmt == "longform" and (
                (get_format_counts().get("longform", 0) or 0)
                >= LONGFORM_MAX_PER_DAY):
            shorts = [(d, h, s) for d, h, s in (scored_drafts or [])
                      if d.fmt == "short"
                      and s.total >= ABSTAIN_THRESHOLD]
            if shorts:
                best_short = max(shorts, key=lambda item: item[2].total)
                print(f"  📰 P{worker_id}: longform cap full, "
                      f"falling to best short "
                      f"${best_short[0].token['symbol']}")
                audit_logger.info(
                    f"LONGFORM_CAP|{winner.token['symbol']}|"
                    f"pool_winner|fallback="
                    f"{best_short[0].token['symbol']}")
                winner, winner_hook = best_short[0], best_short[1]
            else:
                print(f"  🙅 P{worker_id}: pool round abstains "
                      f"(longform cap full, no qualifying short)")
                audit_logger.info(
                    f"POOL_ABSTAIN|longform_cap|"
                    f"cap={LONGFORM_MAX_PER_DAY}")
                return False, True
        print(f"  🏆 P{worker_id}: pool winner ${winner.token['symbol']} "
              f"({len(drafts)}/{len(candidates)} drafts)")
        return _schedule_winner(worker_id, winner, winner_hook, queue), True



def run_pool_round(worker_id, scheduled_queue=None):
    """One JIT pool round; True when a post was scheduled.

    The round's budget is consumed inside _run_pool_round_once
    before generation; here we only record the outcome streak.
    An exception still records an empty outcome (the round was
    already paid for) and propagates."""
    try:
        scheduled, counted = _run_pool_round_once(
            worker_id, scheduled_queue)
    except Exception:
        _record_generation_outcome(scheduled=False)
        raise
    if counted:
        _record_generation_outcome(scheduled)
    return scheduled

def _drop_quiet_queue(scheduled_queue) -> int:
    """Quiet hours (§4.4): drop queued drafts due before quiet
    ends — their market data is stale by morning, and the 90-min
    stale-drop would remove them anyway; dropping explicitly at
    quiet start makes it logged and order-independent. No-op
    outside quiet hours. Returns the number dropped."""
    end = quiet_end()
    if end is None:
        return 0
    dropped = scheduled_queue.delete_posts_scheduled_before(
        end.timestamp())
    if dropped:
        print(f"  🌙 Dropped {dropped} queued post(s) due in quiet hours")
        audit_logger.info(f"QUIET_DROPPED|{dropped}")
    return dropped


def _processor_quiet_sleep(scheduled_queue) -> bool:
    """Processor quiet enforcement (§4.4): during quiet hours drop
    the due-in-quiet queue, then sleep until quiet end plus a
    0-20 min jitter so the first morning round never starts at
    exactly 06:00:00. Returns True when it slept (caller loops)."""
    if not in_quiet_hours():
        return False
    _drop_quiet_queue(scheduled_queue)
    wait = seconds_until_quiet_end() + random.uniform(0, 20 * 60)
    end = quiet_end()
    print(f"  🌙 Quiet hours, processor sleeping {wait / 60:.0f} min "
          f"(quiet ends {end.strftime('%H:%M')} WIB + jitter)")
    audit_logger.info(
        f"QUIET_SLEEP|until={end.strftime('%Y-%m-%d %H:%M')}|"
        f"wait={int(wait)}")
    stop_flag.wait(timeout=max(1.0, wait))
    return True


def _poster_quiet_hold(scheduled_queue) -> bool:
    """Poster quiet enforcement (§4.4): during quiet hours hold
    WITHOUT claiming — rows scheduled after quiet end stay queued,
    rows due inside quiet are dropped (QUIET_DROPPED). Sleep is
    bounded to 1h slices and interruptible, like the experiment
    window hold. Returns True when it held (caller loops)."""
    if not in_quiet_hours():
        return False
    _drop_quiet_queue(scheduled_queue)
    end = quiet_end()
    wait = seconds_until_quiet_end()
    print(f"  🌙 Quiet hours, poster holding until "
          f"{end.strftime('%H:%M')} WIB")
    audit_logger.info(f"QUIET_HOLD|until={end.strftime('%Y-%m-%d %H:%M')}")
    stop_flag.wait(timeout=max(1.0, min(wait, 3600)))
    return True


def _processor_pool_budget_sleep() -> bool:
    """Round-budget enforcement (§4.7): over budget, sleep until
    the next 07:00 WIB reset window instead of generating more
    drafts. Interruptible via stop_flag. Returns True when it
    slept (caller loops)."""
    if not _pool_budget_exhausted():
        return False
    wait = get_seconds_until_reset()
    rounds, _ = generation_budget.peek()
    print(f"  🛑 Generation budget reached "
          f"({rounds}/{_pool_round_cap()}), "
          f"sleeping {wait / 3600:.1f}h until reset...")
    audit_logger.info(
        f"POOL_BUDGET|rounds={rounds}|"
        f"max={_pool_round_cap()}|sleep={wait}")
    stop_flag.wait(timeout=max(1.0, wait))
    return True


def processor_worker_jit(worker_id: int):
    """JIT processor: pool rounds while a buffer slot is open, sleep
    while the buffer is full. The daily-limit sleep is the shared
    check_and_sleep (until the 07:00 WIB reset)."""
    print(f"  🧠 Processor {worker_id} started (JIT pool)")
    scheduled_queue = ScheduledPostQueue()
    while not stop_flag.is_set():
        try:
            # Quiet hours first: no generation overnight, and the
            # due-in-quiet queue drops at quiet start even when the
            # daily limit is also reached.
            if _processor_quiet_sleep(scheduled_queue):
                continue
            if check_and_sleep():
                break
            if scheduled_queue.get_post_count() >= SCHEDULE_BUFFER_MAX:
                _sleep_until_next_post(scheduled_queue, _PROCESSOR_SLEEP_CAP)
                continue
            if _processor_pool_budget_sleep():
                continue
            if not run_pool_round(worker_id, scheduled_queue):
                # Empty/abstain round (no candidates, all drafts
                # failed, rate-limited, or below threshold): back
                # off so a dry queue or a throttled provider doesn't
                # hot-loop. Legacy fixed 60s; §4.7 ladder while the
                # round budget is on.
                stop_flag.wait(timeout=_pool_empty_backoff())
                continue
            time.sleep(random.uniform(2, 5))
        except Exception as e:
            print(f"  ❌ P{worker_id} error: {e}")
            time.sleep(1)


def _processor_target():
    """The processor entry point for this run: JIT pool rounds, or
    the pre-JIT per-token worker when the kill switch is off."""
    return processor_worker_jit if JIT_SCHEDULING else processor_worker


def processor_worker(worker_id: int):
    """Process tokens: normalize → classify → format-select → generate → schedule post"""
    print(f"  🧠 Processor {worker_id} started")
    
    from prompts.styles import get_hook
    
    while not stop_flag.is_set():
        try:
            if check_and_sleep():
                break
            # Shared generation budget (A1-R): the legacy path parks
            # on the same finite budget as the JIT pool instead of
            # generating unbounded on failure.
            if _processor_pool_budget_sleep():
                continue

            item = data_queue.get(timeout=5)
            if item is None:
                time.sleep(1)
                continue
            
            source, raw = item
            token = normalize_token(raw, source=source)
            cat = classify(token)
            
            if cat and has_daily_quota(ScheduledPostQueue().get_post_count()):
                try:
                    # Score gate: skip tokens whose signal is too weak to
                    # be worth a post (see processors/score.py).
                    scored = score_token(token, cat)
                    if not scored["passes"]:
                        print(f"  🚫 P{worker_id}: {token['symbol']} → {cat} "
                              f"(score too low: total={scored['total']:.2f}, "
                              f"primary={scored['primary']:.2f})")
                        audit_logger.info(
                            f"SCORE_REJECTED|{token['symbol']}|{cat}|"
                            f"total={scored['total']:.2f}|primary={scored['primary']:.2f}")
                        continue

                    hook = get_hook(cat) or "default"
                    market_cap = token.get("market_cap", 0)

                    if is_duplicate(token["symbol"], cat, market_cap, hook):
                        continue

                    if "news_catalyst" in raw:
                        token["news_catalyst"] = raw["news_catalyst"]

                    if "price_at_news" in raw:
                        token["price_at_news"] = raw["price_at_news"]
                    if "volume_at_news" in raw:
                        token["volume_at_news"] = raw["volume_at_news"]

                    # normalize_token drops this field, so carry it
                    # from the raw queue item like the news snapshot.
                    if "btc_change_24h" in raw:
                        token["btc_change_24h"] = raw["btc_change_24h"]

                    # Experiment day plan, computed per token (the
                    # pre-JIT path has no pool round to share one).
                    # Inactive -> None, and prepare_post is called
                    # exactly as today (no new kwargs).
                    day_plan = _experiment.current_day_plan()
                    post_extra = {}
                    if day_plan is not None:
                        post_extra = {"mode": day_plan.get("mode"),
                                      "day_plan": day_plan}
                    exp_mode = (day_plan or {}).get("mode") or ""
                    exp_hypothesis = (day_plan or {}).get("hypothesis") or ""
                    exp_variable = (day_plan or {}).get(
                        "variable_tested") or ""
                    # Consume one shared-budget round BEFORE the
                    # paid generation attempt; failure/exception
                    # below has already paid for it (A1-R/A1-M3).
                    if not _consume_generation_budget():
                        audit_logger.info(
                            f"POOL_BUDGET|legacy_exhausted|"
                            f"{token['symbol']}")
                        continue
                    try:
                        prepared = prepare_post(
                            token, cat, scored["scores"], **post_extra)
                    except Exception:
                        _record_generation_outcome(scheduled=False)
                        raise
                    _record_generation_outcome(
                        scheduled=bool(prepared))
                    if prepared:
                        post, fmt, title, image_paths = prepared
                        current_time = time.time()
                        scheduled_queue = ScheduledPostQueue()

                        last_time = scheduled_queue.get_last_post_time()

                        delay = get_post_delay()
                        if last_time and last_time > current_time:
                            scheduled_time = last_time + delay
                            print(f"  📅 Last post at {last_time:.0f}, scheduling +{delay}s")
                        else:
                            scheduled_time = current_time + delay
                            print(f"  📅 Queue empty, scheduling in {delay}s")

                        if experiment_window_active():
                            scheduled_time = clamp_to_experiment_window(
                                scheduled_time)

                        session = get_current_session()

                        provider, _model = _provider_meta()
                        scheduled_queue.add_post(
                            post=post,
                            category=cat,
                            symbol=token["symbol"],
                            scheduled_time=scheduled_time,
                            hook=hook,
                            session=session,
                            provider=provider,
                            format=fmt,
                            title=title,
                            image_paths=image_paths,
                        )
                        # The card type is not returned by prepare_post
                        # on this path; record image-vs-text only.
                        # The experiment mode/hypothesis/variable ride
                        # from the day plan computed above (blank when
                        # inactive); the visual rides via the image
                        # card_type, as in _schedule_winner.
                        _record_scheduled_post(
                            token["symbol"],
                            _post_gen.LAST_DRAFT_META.get("angle"),
                            "image" if fmt == "image" else "none", post,
                            format=fmt,
                            prompt_version=(ARTICLE_PROMPT_VERSION
                                            if fmt == "longform"
                                            else PROMPT_VERSION),
                            mode=exp_mode,
                            hypothesis=exp_hypothesis,
                            variable_tested=exp_variable)

                        # Scheduling is the commitment point for the
                        # per-format daily caps (see storage/format_counter).
                        if fmt in ("image", "longform"):
                            increment_format_count(fmt)

                        mark_posted(token["symbol"], cat, hook, market_cap)

                        # Published ledger (rebuild spec §7.4):
                        # the pre-JIT path records at its schedule
                        # point too; the angle is not carried by
                        # prepare_post's tuple, so it records None.
                        if REBUILD_SIMILARITY:
                            _record_published(token["symbol"], fmt,
                                              title, post)

                        wait_min = (scheduled_time - current_time) / 60
                        print(f"  ✍️ P{worker_id}: {token['symbol']} → {cat} [{fmt}] scheduled in {wait_min:.1f} min")

                        # AUDIT LOG: Post dijadwalkan
                        audit_logger.info(f"SCHEDULED|{token['symbol']}|{cat}|{hook}|{session}|{int(scheduled_time)}|{fmt}")
                        logger.info(f"POST_SCHEDULED: {token['symbol']} -> {cat} [{fmt}] scheduled in {wait_min:.1f} min")
                        time.sleep(random.uniform(2, 5))
                    else:
                        print(f"  ⚠️ P{worker_id}: {token['symbol']} → {cat} (no post)")
                        # AUDIT LOG: Gagal generate
                        audit_logger.info(f"NO_POST|{token['symbol']}|{cat}|generate_failed")
                        
                except Exception as inner_e:
                    print(f"  ⚠️ P{worker_id}: Error processing {token.get('symbol', '?')}: {inner_e}")
                    audit_logger.info(f"ERROR|{token.get('symbol', '?')}|{cat}|{str(inner_e)[:50]}")
                    continue
            elif cat:
                # Daily quota full (posted + queued): skip before the
                # LLM call so the queue cannot overfill past the cap.
                print(f"  🚫 P{worker_id}: {token['symbol']} → {cat} (daily quota full, skipping)")
                audit_logger.info(f"QUOTA_FULL|{token['symbol']}|{cat}")
            
            time.sleep(random.uniform(0.5, 1))
            
        except Exception as e:
            print(f"  ❌ P{worker_id} error: {e}")
            time.sleep(1)


def poster_worker():
    """Post scheduled posts when they are due"""
    print("  📤 Poster started (waiting for scheduled posts...)")
    
    scheduled_queue = ScheduledPostQueue()
    
    while not stop_flag.is_set():
        try:
            if check_and_sleep():
                break

            # Quiet hours (§4.4): hold without claiming overnight.
            # Before the stale-drop so QUIET_DROPPED, not
            # STALE_DROPPED, accounts for due-in-quiet drafts.
            if _poster_quiet_hold(scheduled_queue):
                continue

            # Rate limit / publish-gap floor (§4.6): hold WITHOUT
            # claiming until the floor is met; the row stays queued.
            # Sleep in <=60s interruptible slices (the floor can be
            # 35 min, far longer than the legacy 10s limit).
            can_post_now_flag, wait_time = can_post_now(10)
            if not can_post_now_flag:
                print(f"  ⏳ Publish gap: waiting {wait_time:.0f}s...")
                stop_flag.wait(timeout=min(wait_time, 60))
                continue
            
            # Drop stale due posts (>90 min past scheduled time) at
            # post time, so a backlog built up while the poster was
            # sleeping at the daily limit cannot burst-fire at reset.
            stale = scheduled_queue.delete_old_posts(5400)
            if stale:
                print(f"  🗑️ Dropped {stale} stale scheduled post(s) (>90 min overdue)")
                audit_logger.info(f"STALE_DROPPED|{stale}|90min")

            # Do not claim a row we cannot post: the claim deletes
            # the row, so re-check the daily limit first (the
            # top-of-loop check may have passed before another
            # process consumed the remaining quota).
            if not can_post():
                if check_and_sleep():
                    break
                continue

            # Experiment window: outside 07:30-09:30 WIB, hold WITHOUT
            # claiming — the row stays queued (the existing stale-drop
            # removes it if the window is missed by >90 min). The
            # sleep is bounded (1h slices) and interruptible via
            # stop_flag. When the window is OFF this branch never runs.
            if experiment_window_active() and not in_experiment_window():
                nxt = next_experiment_window_start()
                wait = (nxt - datetime.now(WIB)).total_seconds()
                print(f"  ⏸️ Outside experiment window, next window "
                      f"{nxt.strftime('%H:%M')} WIB")
                audit_logger.info(
                    f"WINDOW_HOLD|next={nxt.strftime('%Y-%m-%d %H:%M')}")
                stop_flag.wait(timeout=max(1.0, min(wait, 3600)))
                continue

            # Atomic cross-process claim: the row is deleted inside
            # the claim transaction, so a second pipeline process
            # sharing this queue.db can never post the same row.
            claimed = scheduled_queue.claim_due_post()
            due_posts = [claimed] if claimed is not None else []
            
            if not due_posts:
                next_time = scheduled_queue.get_next_post_time()
                if next_time:
                    wait_time = max(1, next_time - time.time())
                    print(f"  ⏳ Next scheduled post in {wait_time:.0f}s")
                    time.sleep(min(wait_time, 30))
                else:
                    time.sleep(10)
                continue
            
            for post_id, post, cat, sym, hook, session, provider, fmt, title, image_paths in due_posts:
                if not can_post():
                    check_and_sleep()
                    break

                print(f"  📝 Posting {sym} as {cat} [{fmt}]...")
                success = post_to_targets(
                    content=post,
                    category=cat,
                    symbol=sym,
                    hook=hook,
                    session=session,
                    llm_provider=provider,
                    format=fmt or "short",
                    title=title,
                    image_paths=image_paths,
                )
                
                if success:
                    mark_posted(sym, cat)
                    print(f"  ✅ {sym} posted")
                    _post_times.append(time.time())
                    # AUDIT LOG: Post berhasil
                    audit_logger.info(f"POSTED|{sym}|{cat}|{hook}|{session}|{provider}")
                    logger.info(f"POST_SUCCESS: {sym} -> {cat} posted successfully")
                else:
                    print(f"  ❌ {sym} failed to post")
                    # AUDIT LOG: Post gagal
                    audit_logger.info(f"FAILED|{sym}|{cat}|post_to_targets_failed")
                
                # No remove_post(): claim_due_post() already deleted
                # the row atomically when it was claimed.
                check_and_sleep()
            
            time.sleep(2)
            
        except DailyLimitReached:
            # Limit hit mid-post: park every worker until the
            # 07:00 WIB reset instead of the poster thread dying
            # while generation kept spending (audit A8).
            if check_and_sleep():
                break
        except Exception as e:
            print(f"  ❌ Poster error: {e}")
            time.sleep(5)


def run_orchestrator():
    """Start the full pipeline"""
    global _last_news_refresh, _news_cache
    
    print(f"\n{'='*50}")
    print("🚀 Starting Pipeline Orchestrator")
    print(f"📅 {datetime.now(WIB).strftime('%Y-%m-%d %H:%M:%S')} WIB")
    print(f"📊 Daily limit: {DAILY_POST_LIMIT} posts/day")
    print(f"🧠 JIT scheduling: {'ON' if JIT_SCHEDULING else 'OFF'} "
          f"(pool {DRAFT_POOL_SIZE}, buffer {SCHEDULE_BUFFER_MAX})")
    print(f"📰 News refresh interval: {RSS_REFRESH_INTERVAL}s")
    print(f"{'='*50}\n")
    
    audit_logger.info(f"PIPELINE_START|{datetime.now(WIB).strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Auto-clean queues
    print("  🧹 Auto-cleaning queues...")
    scheduled_queue = ScheduledPostQueue()
    deleted_posts = scheduled_queue.delete_old_posts(3600)  # 1 hour
    print(f"  🧹 Cleaned {deleted_posts} expired posts")
    
    deleted_tokens = data_queue.delete_old_entries(24)  # 24 hours
    print(f"  🧹 Cleaned {deleted_tokens} old token entries")
    
    # Initialize news cache
    _last_news_refresh = 0
    _news_cache = []
    refresh_news_cache()
    
    # Start workers
    threading.Thread(target=collector_worker, daemon=True).start()

    processor_target = _processor_target()
    for i in range(PROCESSOR_WORKERS):
        threading.Thread(target=processor_target, args=(i+1,), daemon=True).start()
    
    threading.Thread(target=poster_worker, daemon=True).start()
    
    print("✅ All workers started. Press Ctrl+C to stop.\n")
    
    try:
        while not stop_flag.is_set():
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n🛑 Stopping orchestrator...")
        audit_logger.info("PIPELINE_STOP|keyboard_interrupt")
        stop_flag.set()
        time.sleep(2)
        print("👋 Bye!")
