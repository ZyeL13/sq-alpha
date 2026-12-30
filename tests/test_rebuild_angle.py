"""Angle selection (rebuild spec §5.1): the priority table on
synthetic tokens, one row per condition, plus anti-collapse."""
from processors.angle import ANGLES, matching_angles, select_angle


def _token(**overrides):
    # A plain mid-range gainer: no rule fires, Observer floor.
    token = {
        "symbol": "NOVA",
        "price": 1.35,
        "price_change_percent": 4.2,
        "volume_24h": 106_000_000,
        "high_24h": 1.42,
        "low_24h": 1.28,
        "market_cap": 500_000_000,
        "btc_change_24h": 2.1,
    }
    token.update(overrides)
    return token


def test_observer_is_the_floor():
    assert select_angle(_token()) == "observer"
    assert matching_angles(_token()) == ["observer"]


def test_contrarian_opposite_btc():
    # Token up, BTC down, relative gap >= 3 points.
    token = _token(price_change_percent=2.0, btc_change_24h=-1.5)
    assert select_angle(token) == "contrarian"


def test_contrarian_opposite_btc_needs_relative_gap():
    token = _token(price_change_percent=1.0, btc_change_24h=-0.5)
    assert select_angle(token) != "contrarian"


def test_contrarian_volume_without_price():
    token = _token(price_change_percent=0.4, volume_ratio_7d=2.5)
    assert select_angle(token) == "contrarian"


def test_contrarian_price_without_volume():
    token = _token(price_change_percent=6.0, volume_ratio_7d=0.4)
    assert select_angle(token) == "contrarian"


def test_contrarian_news_without_move():
    token = _token(price_change_percent=0.2,
                   news_catalyst="Nova Labs ships v2.")
    assert select_angle(token) == "contrarian"


def test_skeptic_catalyst_with_move():
    token = _token(price_change_percent=5.0,
                   news_catalyst="Nova Labs ships v2.")
    assert select_angle(token) == "skeptic"


def test_skeptic_range_edge_without_volume():
    # Price at the session high, volume ratio under 0.8.
    token = _token(price=1.60, volume_ratio_7d=0.6)
    assert select_angle(token) == "skeptic"


def test_structuralist_range_edge():
    # At the high but volume confirms: no skeptic, shape wins.
    token = _token(price=1.60, volume_ratio_7d=1.0)
    assert select_angle(token) == "structuralist"


def test_structuralist_wide_range():
    token = _token(high_24h=1.80, low_24h=1.20)  # width ~44%
    assert select_angle(token) == "structuralist"


def test_structuralist_extreme_turnover_low():
    token = _token(volume_24h=1_000_000, market_cap=500_000_000,
                   high_24h=1.40, low_24h=1.30)
    assert select_angle(token) == "structuralist"


def test_structuralist_extreme_turnover_high():
    token = _token(volume_24h=400_000_000, market_cap=500_000_000,
                   high_24h=1.40, low_24h=1.30)
    assert select_angle(token) == "structuralist"


def test_minimalist_quiet_tape():
    token = _token(price_change_percent=0.8, volume_ratio_7d=1.0,
                   high_24h=1.39, low_24h=1.31,
                   volume_24h=50_000_000)
    assert select_angle(token) == "minimalist"


def test_minimalist_fires_on_shape_without_volume_ratio():
    # Iteration (15 Dec 2026): plain shorts never carry
    # volume_ratio, so Minimalist reads the quiet-tape shape
    # (small move, narrow range, mid-range, no catalyst) instead.
    token = _token(price_change_percent=0.8,
                   high_24h=1.39, low_24h=1.31,
                   volume_24h=50_000_000)
    assert select_angle(token) == "minimalist"


def test_minimalist_blocked_by_catalyst():
    token = _token(price_change_percent=0.8,
                   high_24h=1.39, low_24h=1.31,
                   volume_24h=50_000_000,
                   news_catalyst="Nova Labs ships v2.")
    assert "minimalist" not in matching_angles(token)


def test_minimalist_blocked_by_wide_range():
    token = _token(price_change_percent=0.8,
                   high_24h=1.45, low_24h=1.25,
                   volume_24h=50_000_000)
    assert "minimalist" not in matching_angles(token)


def test_minimalist_blocked_at_range_edge():
    # Price pressed to the session high: shape story, not quiet.
    token = _token(price=1.385, price_change_percent=0.8,
                   high_24h=1.39, low_24h=1.31,
                   volume_24h=50_000_000)
    assert "minimalist" not in matching_angles(token)


def test_minimalist_blocked_by_extreme_volume_ratio():
    # Ratio present and extreme: the original band still applies
    # (article selection unchanged by the iteration).
    token = _token(price_change_percent=0.8, volume_ratio_7d=2.5,
                   high_24h=1.39, low_24h=1.31,
                   volume_24h=50_000_000)
    assert "minimalist" not in matching_angles(token)


def test_contrarian_heavy_turnover_without_price():
    # No volume_ratio (short path): turnover >= 0.30 of market cap
    # with a flat price is volume without price.
    token = _token(price_change_percent=0.4,
                   volume_24h=250_000_000, market_cap=500_000_000)
    assert select_angle(token) == "contrarian"


def test_contrarian_thin_turnover_price_without_volume():
    token = _token(price_change_percent=6.0,
                   volume_24h=10_000_000, market_cap=500_000_000)
    assert select_angle(token) == "contrarian"


def test_skeptic_range_edge_thin_turnover():
    token = _token(price=1.415, price_change_percent=4.2,
                   volume_24h=20_000_000, market_cap=500_000_000)
    assert select_angle(token) == "skeptic"


def test_turnover_proxy_inactive_when_volume_ratio_present():
    # Ratio present and ordinary: heavy turnover alone must not
    # fire the contrarian volume rule (articles unchanged).
    token = _token(price_change_percent=0.4, volume_ratio_7d=1.0,
                   volume_24h=250_000_000, market_cap=500_000_000)
    assert select_angle(token) == "observer"


def test_priority_contrarian_beats_skeptic():
    token = _token(price_change_percent=0.2, volume_ratio_7d=3.0,
                   news_catalyst="Nova Labs ships v2.")
    assert matching_angles(token)[:2] == ["contrarian", "skeptic"]
    assert select_angle(token) == "contrarian"


def test_snapshot_object_and_dict_both_read():
    class Snap:
        volume_ratio = 2.5
        btc_change = 2.1
        btc_relative = -1.7
        range_position = 0.5
        range_width_pct = 5.0

    token = _token(price_change_percent=0.4)
    assert select_angle(token, Snap()) == "contrarian"
    assert select_angle(token, {"volume_ratio": 2.5}) == "contrarian"


def test_anti_collapse_skips_to_next_matching_rule():
    token = _token(price_change_percent=0.2, volume_ratio_7d=3.0,
                   news_catalyst="Nova Labs ships v2.")
    recent = ["contrarian"] * 4 + ["observer"] * 6
    assert select_angle(token, recent_angles=recent) == "skeptic"


def test_anti_collapse_observer_floor_always_available():
    token = _token(price_change_percent=0.2, volume_ratio_7d=3.0,
                   news_catalyst="Nova Labs ships v2.")
    recent = ["contrarian"] * 4 + ["skeptic"] * 4 + ["observer"] * 2
    assert select_angle(token, recent_angles=recent) == "observer"


def test_anti_collapse_window_is_last_ten_only():
    token = _token(price_change_percent=0.2, volume_ratio_7d=3.0)
    # Four contrarians, but all older than the last 10 published.
    recent = ["contrarian"] * 4 + ["observer"] * 10
    assert select_angle(token, recent_angles=recent) == "contrarian"


def test_anti_collapse_ignores_unknown_angles():
    token = _token(price_change_percent=0.2, volume_ratio_7d=3.0)
    recent = ["historian"] * 10
    assert select_angle(token, recent_angles=recent) == "contrarian"


def test_no_historian_angle_exists():
    assert "historian" not in ANGLES
