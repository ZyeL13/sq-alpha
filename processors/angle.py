# processors/angle.py — deterministic angle selection (rebuild
# spec §5, 15 Dec 2026).
#
# Five angles chosen from the character of the data, priority
# order Contrarian > Skeptic > Structuralist > Minimalist >
# Observer. Historian is excluded by design: the snapshot holds
# 24h data plus a 7-day volume average, nothing a historian could
# cite without inventing. The angle only steers the prompt
# contract (generators/shortpost.py, generators/post_generator.py)
# behind REBUILD_ANGLES; selection itself is pure and flag-free so
# it can be unit-tested and fixture-measured directly.
#
# Anti-collapse: an angle appearing >=4 times in the last 10
# published posts is skipped for the next matching rule; Observer
# is always available as the floor. recent_angles is the published
# ledger's angle list, most recent last (recorded at schedule time
# in schedulers/orchestrator.py, spec §7.4/§8.4).
#
# Iteration (15 Dec 2026, fixture leg 1): plain short candidates
# never carry volume_ratio (normalize drops it; only image/
# longform snapshots enrich it), so every volume_ratio rule —
# Minimalist included — was structurally dead on shorts. The
# rules below now read turnover (volume_24h / market_cap, both
# carried by shorts) as the volume-intensity proxy ONLY when
# volume_ratio is absent; when the ratio is present (articles)
# the original §5.1 conditions apply unchanged. Minimalist is
# redefined on the quiet-tape shape shorts can actually show:
# small move, narrow range, mid-range position, no catalyst.

ANGLES = ("contrarian", "skeptic", "structuralist", "minimalist",
          "observer")

# Anti-collapse window/threshold (spec §5.1).
ANTI_COLLAPSE_WINDOW = 10
ANTI_COLLAPSE_MAX = 4


def _f(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _snapshot_field(snapshot, name):
    """One field from a CardSnapshot-like object or a plain dict."""
    if snapshot is None:
        return None
    if isinstance(snapshot, dict):
        return snapshot.get(name)
    return getattr(snapshot, name, None)


def _range_position(token, snapshot):
    """Price position in the 24h range, 0..1, or None when the
    data cannot say. Derived from high/low/price first (the live
    pipeline drops the collector's range_position field), then
    the snapshot/token field. No midpoint default: missing data
    must not trigger a range rule."""
    high = _f(token.get("high_24h"))
    low = _f(token.get("low_24h"))
    price = _f(token.get("price"))
    if high and low and high > low and price:
        return max(0.0, min(1.0, (price - low) / (high - low)))
    rp = _f(_snapshot_field(snapshot, "range_position"))
    if rp is None:
        rp = _f(token.get("range_position"))
    if rp is not None:
        return max(0.0, min(1.0, rp))
    return None


def _range_width_pct(token, snapshot):
    """24h range width as a % of price, or None."""
    width = _f(_snapshot_field(snapshot, "range_width_pct"))
    if width is not None:
        return width
    width = _f(token.get("range_width_pct"))
    if width is not None:
        return width
    high = _f(token.get("high_24h"))
    low = _f(token.get("low_24h"))
    price = _f(token.get("price"))
    if high and low and high > low and price:
        return (high - low) / price * 100
    return None


def _volume_ratio(token, snapshot):
    """24h volume vs the 7-day average, or None. Present on the
    snapshot (image/longform candidates) or as the enriched token
    field; plain short candidates carry neither, and the volume
    rules below fall back to the turnover proxy then."""
    ratio = _f(_snapshot_field(snapshot, "volume_ratio"))
    if ratio is None:
        ratio = _f(token.get("volume_ratio_7d"))
    if ratio is None:
        ratio = _f(token.get("volume_ratio"))
    return ratio


def matching_angles(token, snapshot=None) -> list:
    """Every angle whose §5.1 condition the data meets, in
    priority order. Observer always matches (the floor)."""
    token = token or {}
    chg = _f(token.get("price_change_percent")) or 0.0
    btc_chg = _f(_snapshot_field(snapshot, "btc_change"))
    if btc_chg is None:
        btc_chg = _f(token.get("btc_change_24h"))
    btc_relative = _f(_snapshot_field(snapshot, "btc_relative"))
    if btc_relative is None and btc_chg is not None:
        btc_relative = chg - btc_chg
    volume_ratio = _volume_ratio(token, snapshot)
    range_position = _range_position(token, snapshot)
    range_width = _range_width_pct(token, snapshot)
    catalyst = bool(token.get("news_catalyst"))
    volume_24h = _f(token.get("volume_24h"))
    market_cap = _f(token.get("market_cap"))
    turnover = None
    if volume_24h is not None and market_cap:
        turnover = volume_24h / market_cap

    # Volume-intensity reads. With volume_ratio present (article/
    # image snapshot) the §5.1 conditions apply as written. Without
    # it (plain shorts) turnover proxies intensity: >=0.30 of the
    # market cap changing hands in 24h is heavy churn, <=0.03 is a
    # thin tape, <=0.05 at a range edge is unconfirmed. Thresholds
    # set from the fixture case distribution (15 Dec iteration);
    # turnover is None when market_cap is missing/zero and the
    # proxy rules simply do not fire then.
    if volume_ratio is not None:
        heavy_volume = volume_ratio >= 2
        thin_volume = volume_ratio <= 0.5
        unconfirmed_volume = volume_ratio < 0.8
    elif turnover is not None:
        heavy_volume = turnover >= 0.30
        thin_volume = turnover <= 0.03
        unconfirmed_volume = turnover <= 0.05
    else:
        heavy_volume = thin_volume = unconfirmed_volume = False

    matches = []

    # 1. Contrarian: two facts that do not agree.
    opposite_btc = (
        btc_chg is not None and btc_relative is not None
        and ((chg > 0 > btc_chg) or (chg < 0 < btc_chg))
        and abs(btc_relative) >= 3)
    volume_without_price = heavy_volume and abs(chg) < 1
    price_without_volume = thin_volume and abs(chg) >= 5
    news_without_move = catalyst and abs(chg) < 1
    if (opposite_btc or volume_without_price
            or price_without_volume or news_without_move):
        matches.append("contrarian")

    # 2. Skeptic: a claim the tape has not confirmed.
    edge_without_volume = (
        range_position is not None
        and (range_position >= 0.9 or range_position <= 0.1)
        and unconfirmed_volume)
    if catalyst or edge_without_volume:
        matches.append("skeptic")

    # 3. Structuralist: the shape of the market is the story.
    range_edge = (
        range_position is not None
        and (range_position <= 0.15 or range_position >= 0.85))
    wide_range = range_width is not None and range_width >= 12
    extreme_turnover = (
        turnover is not None and (turnover < 0.01 or turnover > 0.5))
    if range_edge or wide_range or extreme_turnover:
        matches.append("structuralist")

    # 4. Minimalist: a quiet tape, one fact, sparingly. Redefined
    # (15 Dec iteration) on the shape shorts actually carry: small
    # move, narrow range, mid-range position, no catalyst. When
    # volume_ratio is present it must also be ordinary (the
    # original §5.1 band), so article selection is unchanged;
    # shorts, which never carry the ratio, fire on shape alone.
    quiet_shape = (
        abs(chg) < 1.5 and not catalyst
        and range_width is not None and range_width <= 6.5
        and range_position is not None
        and 0.3 <= range_position <= 0.7)
    ordinary_volume = (volume_ratio is None
                       or 0.7 <= volume_ratio <= 1.3)
    if quiet_shape and ordinary_volume:
        matches.append("minimalist")

    # 5. Observer: the floor.
    matches.append("observer")
    return matches


def select_angle(token, snapshot=None, recent_angles=None) -> str:
    """The angle for one candidate (spec §5.1): the highest
    priority matching rule that has not collapsed the recent
    distribution (>=4 of the last 10 published). Observer is
    never skipped."""
    recent = [a for a in (recent_angles or []) if a in ANGLES]
    window = recent[-ANTI_COLLAPSE_WINDOW:]
    for angle in matching_angles(token, snapshot):
        if angle == "observer":
            return angle
        if window.count(angle) < ANTI_COLLAPSE_MAX:
            return angle
    return "observer"
