from decimal import Decimal as D

import pytest

from app.models.enums import SignalDirection as Dir
from app.trading.risk import (
    ExecutionStyle,
    PortfolioState,
    RiskLimits,
    RiskViolation,
    assert_can_open,
    assess_order_book,
    breakeven_stop,
    build_bracket,
    check_dex_swap,
    is_stop_hit,
    leverage_for_score,
    pnl_usd,
    simulate_risk,
    size_position,
    update_trailing_stop,
)

LIMITS = RiskLimits()


class TestLimits:
    @pytest.mark.parametrize(
        "kwargs",
        [
            {"max_capital_per_trade": D("0.051")},
            {"max_capital_per_trade": D("0")},
            {"max_leverage": 6},
            {"max_leverage": 0},
            {"dex_max_pool_share": D("0.031")},
            {"stop_loss_pct": D("0")},
            {"tp1_pct": D("0.1"), "tp2_pct": D("0.05")},
            {"tp1_fraction": D("1")},
        ],
    )
    def test_invalid_limits_are_refused(self, kwargs):
        with pytest.raises(RiskViolation):
            RiskLimits(**kwargs)


class TestSizing:
    def test_margin_is_two_percent_of_equity(self):
        size = size_position(D(10_000), D(2), 1, LIMITS)
        assert size.margin == D(200)
        assert size.amount == D(100)

    def test_leverage_scales_notional_not_margin(self):
        size = size_position(D(10_000), D(2), 3, LIMITS)
        assert (size.margin, size.notional, size.amount) == (D(200), D(600), D(300))
        assert size.loss_at_stop == D(18)

    def test_stricter_user_limit_applies(self):
        strict = RiskLimits(max_capital_per_trade=D("0.01"))
        assert size_position(D(10_000), D(1), 1, strict).margin == D(100)

    def test_rounding_never_exceeds_the_capital_limit(self):
        size = size_position(D(10_000), D("3.33"), 3, LIMITS, D("0.1"))
        assert size.margin <= D(200)

    @pytest.mark.parametrize("leverage", [0, 4, 10])
    def test_leverage_outside_limits_is_refused(self, leverage):
        with pytest.raises(RiskViolation) as err:
            size_position(D(10_000), D(1), leverage, LIMITS)
        assert err.value.code == "leverage_limit"

    def test_user_leverage_limit_is_lower_than_hard_cap(self):
        with pytest.raises(RiskViolation):
            size_position(D(10_000), D(1), 3, RiskLimits(max_leverage=2))

    def test_zero_equity_is_refused(self):
        with pytest.raises(RiskViolation) as err:
            size_position(D(0), D(1), 1, LIMITS)
        assert err.value.code == "no_equity"

    def test_too_small_after_rounding_is_refused(self):
        with pytest.raises(RiskViolation) as err:
            size_position(D(10), D(60_000), 1, LIMITS, D("0.001"))
        assert err.value.code == "size_too_small"

    def test_stop_beyond_liquidation_is_refused(self):
        wide = RiskLimits(stop_loss_pct=D("0.40"))
        with pytest.raises(RiskViolation) as err:
            size_position(D(10_000), D(1), 3, wide)
        assert err.value.code == "stop_beyond_liquidation"

    @pytest.mark.parametrize(
        ("score", "cap", "expected"),
        [(50, 3, 1), (70, 3, 2), (85, 3, 3), (99, 2, 2), (99, 1, 1)],
    )
    def test_leverage_tiers(self, score, cap, expected):
        assert leverage_for_score(score, cap) == expected


class TestBracket:
    def test_long_bracket_levels(self):
        bracket = build_bracket(Dir.LONG, D(100), D(10), LIMITS)
        assert bracket.stop_price == D(97)
        assert [tp.price for tp in bracket.take_profits] == [D(105), D(110)]
        assert [tp.amount for tp in bracket.take_profits] == [D(5), D(5)]

    def test_short_bracket_levels(self):
        bracket = build_bracket(Dir.SHORT, D(100), D(10), LIMITS)
        assert bracket.stop_price == D(103)
        assert [tp.price for tp in bracket.take_profits] == [D(95), D(90)]

    def test_take_profit_amounts_sum_to_position(self):
        bracket = build_bracket(Dir.LONG, D(100), D("0.007"), LIMITS, amount_step=D("0.001"))
        assert sum(tp.amount for tp in bracket.take_profits) == D("0.007")

    @pytest.mark.parametrize(
        ("direction", "bound"), [(Dir.LONG, "ge"), (Dir.SHORT, "le")]
    )
    def test_tick_rounding_never_widens_the_stop(self, direction, bound):
        bracket = build_bracket(direction, D("1.2345"), D(10), LIMITS, price_tick=D("0.01"))
        exact = D("1.2345") * (D("0.97") if direction is Dir.LONG else D("1.03"))
        assert bracket.stop_price >= exact if bound == "ge" else bracket.stop_price <= exact

    def test_neutral_direction_cannot_be_bracketed(self):
        with pytest.raises(RiskViolation):
            build_bracket(Dir.NEUTRAL, D(100), D(10), LIMITS)


BIDS = [[99.95, 100], [99.9, 100], [99.5, 1000]]
ASKS = [[100.05, 100], [100.1, 100], [100.5, 1000]]


class TestOrderBook:
    def test_deep_book_allows_market(self):
        result = assess_order_book(BIDS, ASKS, True, D(50), 50)
        assert result.style is ExecutionStyle.MARKET
        assert result.expected_price == D("100.05")

    def test_sell_walks_bids(self):
        result = assess_order_book(BIDS, ASKS, False, D(150), 50)
        assert result.style is ExecutionStyle.MARKET
        assert result.expected_price < D("99.95")

    def test_slippage_over_budget_falls_back_to_limit(self):
        # Clearing 300 reaches 100.5; only 200 of it is inside a 15 bps band.
        result = assess_order_book(BIDS, ASKS, True, D(300), 15)
        assert result.style is ExecutionStyle.LIMIT
        assert result.limit_price == D("100.1")
        assert result.fillable_in_band == D(200)

    def test_thin_book_is_rejected(self):
        result = assess_order_book(BIDS, ASKS, True, D(1000), 15)
        assert result.style is ExecutionStyle.REJECT

    def test_book_too_short_for_size_uses_limit_when_band_is_deep_enough(self):
        result = assess_order_book([[99.95, 10]], [[100.05, 10]], True, D(15), 50)
        assert result.style is ExecutionStyle.LIMIT

    def test_empty_book_is_rejected(self):
        assert assess_order_book([], ASKS, True, D(1), 50).style is ExecutionStyle.REJECT

    def test_wide_spread_is_rejected(self):
        result = assess_order_book([[90, 1000]], [[110, 1000]], True, D(1), 500)
        assert result.style is ExecutionStyle.REJECT
        assert result.reason == "spread is too wide"

    def test_crossed_book_is_rejected(self):
        result = assess_order_book([[101, 10]], [[100, 10]], True, D(1), 50)
        assert result.reason == "order book is crossed"


class TestDexGuard:
    def test_exactly_three_percent_is_allowed(self):
        check = check_dex_swap(D(30), D(1000), D(1000), LIMITS)
        assert check.pool_share == D("0.03")

    def test_above_three_percent_is_blocked(self):
        with pytest.raises(RiskViolation) as err:
            check_dex_swap(D("30.01"), D(1000), D(1000), LIMITS)
        assert err.value.code == "pool_share_exceeded"

    def test_constant_product_quote(self):
        check = check_dex_swap(D(10), D(1000), D(2000), LIMITS, fee_bps=0)
        assert check.expected_out == D(10) * D(2000) / D(1010)
        assert check.price_impact_bps > 0

    @pytest.mark.parametrize(("r_in", "r_out"), [(0, 100), (100, 0)])
    def test_empty_pool_is_blocked(self, r_in, r_out):
        with pytest.raises(RiskViolation) as err:
            check_dex_swap(D(1), D(r_in), D(r_out), LIMITS)
        assert err.value.code == "empty_pool"


def _state(**overrides) -> PortfolioState:
    values = dict(
        equity=D(10_000),
        realized_pnl_today=D(0),
        open_positions=0,
        has_position_on_symbol=False,
        kill_switch_active=False,
        auto_trade_enabled=True,
    )
    return PortfolioState(**(values | overrides))


class TestPortfolioGates:
    def test_clean_state_passes(self):
        assert_can_open(_state(), LIMITS)

    @pytest.mark.parametrize(
        ("overrides", "code"),
        [
            ({"kill_switch_active": True}, "kill_switch"),
            ({"auto_trade_enabled": False}, "auto_trade_off"),
            ({"has_position_on_symbol": True}, "duplicate_position"),
            ({"open_positions": 5}, "max_positions"),
            ({"realized_pnl_today": D(-500)}, "daily_loss_limit"),
        ],
    )
    def test_each_gate_blocks(self, overrides, code):
        with pytest.raises(RiskViolation) as err:
            assert_can_open(_state(**overrides), LIMITS)
        assert err.value.code == code

    def test_kill_switch_has_priority_over_other_failures(self):
        with pytest.raises(RiskViolation) as err:
            assert_can_open(_state(kill_switch_active=True, auto_trade_enabled=False), LIMITS)
        assert err.value.code == "kill_switch"


class TestTrailing:
    def test_long_stop_follows_price_up(self):
        update = update_trailing_stop(Dir.LONG, D(100), D(97), D(110), D("0.02"))
        assert (update.watermark, update.stop_price, update.moved) == (D(110), D("107.8"), True)

    def test_long_stop_never_loosens(self):
        update = update_trailing_stop(Dir.LONG, D(110), D("107.8"), D(104), D("0.02"))
        assert (update.stop_price, update.moved) == (D("107.8"), False)

    def test_short_stop_follows_price_down(self):
        update = update_trailing_stop(Dir.SHORT, D(100), D(103), D(90), D("0.02"))
        assert (update.watermark, update.stop_price) == (D(90), D("91.8"))

    def test_short_stop_never_loosens(self):
        update = update_trailing_stop(Dir.SHORT, D(90), D("91.8"), D(96), D("0.02"))
        assert update.moved is False

    def test_disabled_trailing_keeps_the_stop(self):
        update = update_trailing_stop(Dir.LONG, D(100), D(97), D(150), None)
        assert (update.stop_price, update.moved, update.watermark) == (D(97), False, D(150))

    def test_breakeven(self):
        assert breakeven_stop(Dir.LONG, D(100), D(97)) == D(100)
        assert breakeven_stop(Dir.LONG, D(100), D(103)) == D(103)
        assert breakeven_stop(Dir.SHORT, D(100), D(103)) == D(100)

    def test_stop_hit(self):
        assert is_stop_hit(Dir.LONG, D(97), D(97))
        assert not is_stop_hit(Dir.LONG, D("97.1"), D(97))
        assert is_stop_hit(Dir.SHORT, D(103), D(103))

    def test_pnl(self):
        assert pnl_usd(Dir.LONG, D(100), D(110), D(2)) == D(20)
        assert pnl_usd(Dir.SHORT, D(100), D(110), D(2)) == D(-20)


class TestSimulator:
    def test_is_reproducible_with_a_seed(self):
        first = simulate_risk(LIMITS, 10_000, 0.5, 0.5, 2, trades=50, paths=200, seed=7)
        second = simulate_risk(LIMITS, 10_000, 0.5, 0.5, 2, trades=50, paths=200, seed=7)
        assert first == second

    def test_certain_stop_only_loses(self):
        result = simulate_risk(LIMITS, 10_000, 0.0, 0.0, 1, trades=10, paths=10, seed=1)
        assert result.probability_of_loss == 1.0
        assert result.expected_per_trade_pct < 0

    def test_certain_winner_only_gains(self):
        result = simulate_risk(LIMITS, 10_000, 1.0, 1.0, 1, trades=10, paths=10, seed=1)
        assert result.probability_of_loss == 0.0
        assert result.median_max_drawdown_pct == 0

    def test_percentiles_are_ordered_and_curves_cover_the_run(self):
        result = simulate_risk(LIMITS, 10_000, 0.45, 0.5, 3, trades=80, paths=300, seed=3)
        assert result.p05_final_equity <= result.median_final_equity <= result.p95_final_equity
        assert len(result.equity_percentile_curves["p50"]) == 41

    def test_two_percent_rule_makes_ruin_practically_impossible(self):
        result = simulate_risk(LIMITS, 10_000, 0.2, 0.2, 3, trades=200, paths=300, seed=5)
        assert result.probability_of_halving == 0.0

    def test_leverage_is_bound_by_limits(self):
        with pytest.raises(RiskViolation):
            simulate_risk(LIMITS, 10_000, 0.5, 0.5, 4)
