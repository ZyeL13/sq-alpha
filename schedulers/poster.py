# schedulers/poster.py — Stable poster with daily limit
import time
import requests
import re
import sys
import os
import logging  # TAMBAHKAN

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, BINANCE_SQUARE_KEY, BINANCE_SQUARE_URL, ARTICLE_MAX_CHARS
from storage.post_counter import (
    can_post, confirm_reserved_post, get_today_posts,
    mark_daily_limit_reached, release_post_slot,
    try_reserve_post_slot, DAILY_POST_LIMIT)
from utils.performance_logger import log_post
from schedulers.square_media import upload_image


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Setup audit logger
audit_logger = logging.getLogger('post_audit')
if not audit_logger.handlers:
    audit_handler = logging.FileHandler('logs/post_audit.log')
    audit_handler.setFormatter(logging.Formatter('%(asctime)s|%(message)s', datefmt='%Y-%m-%d %H:%M:%S'))
    audit_logger.addHandler(audit_handler)

# Global flag to prevent multiple shutdown messages
_shutdown_done = False


class DailyLimitReached(Exception):
    """Daily Square limit hit. Raised instead of sys.exit: in the
    poster thread sys.exit killed only that thread while the
    generator kept spending (audit whole-branch A8). The poster
    worker catches this and sleeps to the 07:00 WIB reset via the
    shared check_and_sleep, which also parks the processor."""


def _redact(text) -> str:
    """Strip credentials from anything headed to a log/print:
    the Telegram bot token rides in the request URL, so a raw
    requests exception leaks it (audit whole-branch A7)."""
    out = str(text)
    for secret in (TELEGRAM_BOT_TOKEN, BINANCE_SQUARE_KEY):
        if secret:
            out = out.replace(str(secret), "<redacted>")
    out = re.sub(r"bot[^/\s]+/", "bot<redacted>/", out)
    return out


class ArticleTooLongError(Exception):
    """A long-form body over ARTICLE_MAX_CHARS: a publish refusal,
    never a silent cut (spec §6.6c). `length` is the stripped body
    length the poster measured, so the log line can carry it."""

    def __init__(self, length: int):
        self.length = length
        super().__init__(
            f"long-form body {length} chars exceeds "
            f"ARTICLE_MAX_CHARS {ARTICLE_MAX_CHARS}")


def _strip_square_markdown(text: str) -> str:
    """Remove markdown characters that might cause issues."""
    for ch in ('*', '_', '`', '>', '<', '#', '—'):
        text = text.replace(ch, '')
    # Remove multiple newlines (max 2)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def clean_for_square(text: str, format: str = "short") -> str:
    """Clean content for Binance Square API.

    V3: format-aware cap. Short posts keep the historical 900-char
    cap and identical behaviour; articles get ARTICLE_MAX_CHARS
    (Square's 20013 limit is unpublished — probe-tunable). A
    long-form body over the cap is NEVER silently cut: it raises
    ArticleTooLongError (spec §6.6c) and the poster refuses to
    publish it.
    """
    if not text:
        return ""

    text = _strip_square_markdown(text)

    max_chars = ARTICLE_MAX_CHARS if format == "longform" else 900
    if len(text) > max_chars:
        if format == "longform":
            raise ArticleTooLongError(len(text))
        text = text[:max_chars]

    return text


def shutdown_if_limit_reached():
    """Raise DailyLimitReached while the daily limit is reached.

    Every call raises while the limit holds — the latch only
    suppresses the repeated banner, never the refusal (audit
    A8-R: the second call used to publish again). The latch
    clears once posting is possible again (next window)."""
    global _shutdown_done
    if can_post():
        _shutdown_done = False
        return
    if not _shutdown_done:
        _shutdown_done = True
        print(f"\n  🛑 DAILY LIMIT REACHED: {get_today_posts()}/{DAILY_POST_LIMIT} posts to Square")
        print("  📅 Reset at 07:00 WIB")
    raise DailyLimitReached(
        f"{get_today_posts()}/{DAILY_POST_LIMIT}")


def post_to_telegram(text, category):
    """Send post to Telegram channel (optional, not counted)"""
    label_map = {
        "HOT": "🔥 HOT", 
        "GAINERS": "🚀 GAINERS", 
        "LOSERS": "📉 LOSERS",
        "ALPHA": "🐺 ALPHA",
    }
    label = label_map.get(category, category)
    full = f"✍️ *yè writing... - {label}*\n\n{text}"
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"

    # Single attempt only (best-effort, "optional, not counted"):
    # retrying after a timeout can duplicate a message that was
    # actually delivered, which is worse than one missed notification.
    try:
        r = requests.post(url, json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": full,
            "parse_mode": "Markdown"
        }, timeout=15)

        if r.status_code == 200:
            return True
        else:
            print(f"  ⚠️ Telegram: HTTP {r.status_code}")
    except Exception as e:
        print(f"  ⚠️ Telegram: {_redact(e)}")

    return False


def post_to_square(content, format="short", title=None, image_paths=None, symbol=None):
    """Send post to Binance Square (THIS IS WHAT COUNTS).

    V3 formats (official flow, see schedulers/square_media.py):
    - "short": payload is exactly {"bodyTextOnly": cleaned} — the
      historical path, byte-identical. No contentType key.
    - "image": contentType=1 + imageList (max 4 uploaded URLs). Any
      upload failure falls back to the text-only payload; if every
      upload fails the post still goes out as text (logged
      IMAGE_FALLBACK|symbol|reason).
    - "longform": contentType=2 + title + bodyTextOnly; an optional
      single cover image (image_paths[0]) becomes `cover`. A failed
      cover upload publishes the article without a cover.
    HTTP 504 on /content/add is treated as success without a post ID
    (official helper behaviour), logged SQUARE_504_NO_ID.
    """
    if not BINANCE_SQUARE_KEY or not BINANCE_SQUARE_URL:
        print("  ⚠️ Square not configured, skipping")
        return False

    # Check limit BEFORE posting
    shutdown_if_limit_reached()

    # Clean content (format-aware cap)
    cleaned = clean_for_square(content, format=format)
    if len(cleaned) < 20:
        print("  ⚠️ Content too short for Square")
        return False

    # Claim the daily slot atomically BEFORE publishing: parallel
    # publishers cannot exceed the limit, and a persist failure
    # fails closed instead of publishing uncounted (round 9).
    if not try_reserve_post_slot():
        shutdown_if_limit_reached()  # raises DailyLimitReached
        return False
    try:
        return _post_to_square_reserved(
            cleaned, format, title, image_paths, symbol)
    except BaseException:
        release_post_slot()
        raise


def _post_to_square_reserved(cleaned, format, title, image_paths,
                             symbol):
    headers = {
        "X-Square-OpenAPI-Key": BINANCE_SQUARE_KEY,
        "Content-Type": "application/json",
        "clienttype": "binanceSkill"
    }

    if format == "longform":
        cleaned_title = clean_for_square(title or "")
        if not cleaned_title:
            print("  ⚠️ Article title missing, cannot publish long-form")
            return False
        payload = {"contentType": 2, "title": cleaned_title, "bodyTextOnly": cleaned}
        cover_paths = list(image_paths or [])[:1]
        if cover_paths:
            cover_url = upload_image(cover_paths[0])
            if cover_url:
                payload["cover"] = cover_url
            else:
                audit_logger.info(f"IMAGE_FALLBACK|{symbol}|cover_upload_failed")
                print("  ⚠️ Cover upload failed, publishing article without cover")
    elif format == "image":
        paths = list(image_paths or [])[:4]
        if not paths:
            print("  ⚠️ Image format requested but no image paths given, falling back to text")
            audit_logger.info(f"IMAGE_FALLBACK|{symbol}|no_image_paths")
            payload = {"bodyTextOnly": cleaned}
        else:
            uploaded = []
            for path in paths:
                url = upload_image(path)
                if url:
                    uploaded.append(url)
                else:
                    audit_logger.info(f"IMAGE_FALLBACK|{symbol}|upload_failed:{path}")
            if uploaded:
                payload = {"contentType": 1, "bodyTextOnly": cleaned, "imageList": uploaded}
                if len(uploaded) < len(paths):
                    print(f"  ⚠️ {len(paths) - len(uploaded)} image(s) failed, publishing with {len(uploaded)}")
            else:
                print("  ⚠️ All image uploads failed, falling back to text-only")
                payload = {"bodyTextOnly": cleaned}
    else:
        # Short text: historical payload, unchanged.
        payload = {"bodyTextOnly": cleaned}

    try:
        r = requests.post(BINANCE_SQUARE_URL, headers=headers, json=payload, timeout=15)

        # Official helper behaviour: a 504 means the post may exist
        # without an ID/link. Treat as success, never re-post the
        # same content (dedupe already marks it posted).
        if r.status_code == 504:
            audit_logger.info(f"SQUARE_504_NO_ID|{symbol}|{format}")
            print("  ✅ Square posted (504 treated as success, no post ID)")
            confirm_reserved_post()
            return True

        if r.status_code == 200:
            result = r.json()
            if result.get("success"):
                share_link = result.get("data", {}).get("shareLink", "")
                print(f"  ✅ Square posted: {share_link[:60]}...")
                confirm_reserved_post()
                return True
            else:
                # Code may arrive as int or str (220009 narrowness).
                error_code = str(result.get("code"))
                print(f"  ⚠️ Square error {error_code}")

                # 220009 = server-side daily limit reached. Treat
                # exactly like the local limit (A8-R): record it in
                # the counter so can_post() goes False everywhere
                # and check_and_sleep parks the generator, then
                # raise instead of swallowing it as a soft failure.
                if error_code == "220009":
                    audit_logger.info(f"SQUARE_LIMIT|{get_today_posts()}/{DAILY_POST_LIMIT}")
                    mark_daily_limit_reached()
                    shutdown_if_limit_reached()
                # 220014 = daily upload limit reached — the post itself
                # was not published; do not shut down, just fail the slot.
                if error_code == "220014":
                    audit_logger.info(f"SQUARE_UPLOAD_LIMIT|{symbol}|{format}")
                release_post_slot()
                return False
        else:
            print(f"  ⚠️ Square HTTP {r.status_code}")
            release_post_slot()
            return False

    except DailyLimitReached:
        # 220009: slot stays consumed under the limit mark.
        raise
    except Exception as e:
        print(f"  ❌ Square exception: {_redact(e)}")
        release_post_slot()
        return False


def post_to_targets(content, category, symbol=None, hook=None, angle=None, session=None, llm_provider=None,
                    format="short", title=None, image_paths=None):
    """
    Post content to all platforms.
    Counter ONLY increments if Square post succeeds.
    V3: format/title/image_paths are passed through to Square only;
    Telegram reporting is unchanged (full text, same header).
    """
    # Check limit before anything
    shutdown_if_limit_reached()

    # Loud refusal (spec §6.6c): an over-cap article is measured
    # BEFORE Telegram posts anything, so a refused article publishes
    # nowhere — not even to the optional channel.
    if format == "longform":
        try:
            clean_for_square(content, format="longform")
        except ArticleTooLongError as e:
            audit_logger.info(f"ARTICLE_TRUNCATED|{symbol}|{e.length}")
            print(f"  ❌ Article too long ({e.length} chars), refusing to publish")
            return False

    today_posts = get_today_posts()
    remaining = DAILY_POST_LIMIT - today_posts
    print(f"  📊 Square posts today: {today_posts}/{DAILY_POST_LIMIT} (remaining: {remaining})")

    # Square first when configured: a limit refusal there must not
    # leave a partial Telegram publish behind (audit A8-R).
    # Telegram follows a successful Square post; when Square is not
    # configured at all, Telegram still goes out as before.
    # Post to Square (counts toward limit)
    square_success = False
    if BINANCE_SQUARE_KEY and BINANCE_SQUARE_URL:
        try:
            square_success = post_to_square(content, format=format, title=title,
                                            image_paths=image_paths, symbol=symbol)
        except ArticleTooLongError as e:
            # Unreachable after the pre-check above for the same
            # content, but post_to_square is also called directly:
            # the refusal is loud here too, never a silent cut.
            audit_logger.info(f"ARTICLE_TRUNCATED|{symbol}|{e.length}")
            print(f"  ❌ Article too long ({e.length} chars), refusing to publish")
            return False
        if square_success:
            print("  ✅ Square posted (COUNTED)")
            if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
                if post_to_telegram(content, category):
                    print("  ✅ Telegram posted (not counted)")
                else:
                    print("  ⚠️ Telegram failed")

            # AUDIT LOG: Post berhasil ke Square
            audit_logger.info(f"SQUARE_POSTED|{symbol}|{category}|{hook}|{session}|{format}")

            # Log performance data if symbol provided
            if symbol:
                try:
                    log_post(
                        symbol=symbol,
                        category=category,
                        hook=hook or "",
                        angle=angle or "",
                        session=session or "",
                        post_content=content,
                        llm_provider=llm_provider or "",
                        post_id=f"{symbol}_{int(time.time())}",
                        format=format,
                    )
                except Exception as e:
                    print(f"  ⚠️ Failed to log post: {_redact(e)}")

            return True
        else:
            print("  ❌ Square failed (not counted)")
            audit_logger.warning(f"SQUARE_FAILED|{symbol}|{category}")
            return False
    else:
        print("  ⚠️ Square not configured")
        if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
            if post_to_telegram(content, category):
                print("  ✅ Telegram posted (not counted)")
            else:
                print("  ⚠️ Telegram failed")
        return False
