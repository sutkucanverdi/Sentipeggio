"""Risk engine: pure functions with no I/O, so every rule is directly testable.

"Capital per trade" means the margin committed to one position. Accounts start at 2% of
equity and 3x leverage; the user may loosen that up to the hard ceilings (5% and 5x).
"""

import random
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR, Decimal
from enum import StrEnum

from app.core.constants import (
    DEFAULT_DAILY_LOSS_LIMIT_PCT,
    DEFAULT_EXCHANGE_FEE_RATE,
    DEFAULT_MAX_CAPITAL_PER_TRADE,
    DEFAULT_MAX_LEVERAGE,
    DEFAULT_MAX_OPEN_POSITIONS,
    DEFAULT_STOP_LOSS_PCT,
    DEFAULT_TP1_FRACTION,
    DEFAULT_TP1_PCT,
    DEFAULT_TP2_PCT,
    HARD_MAX_CAPITAL_PER_TRADE,
    HARD_MAX_DEX_POOL_SHARE,
    HARD_MAX_LEVERAGE,
)
from app.models.enums import SignalDirection

ZERO = Decimal(0)
ONE = Decimal(1)
BPS = Decimal(10_000)
# Maintenance margin assumed when estimating the distance to liquidation.
MAINTENANCE_MARGIN = Decimal("0.005")


class RiskViolation(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class RiskLimits:
    # Defaults are what a new account starts with; __post_init__ enforces the ceilings.
    max_capital_per_trade: Decimal = DEFAULT_MAX_CAPITAL_PER_TRADE
    max_leverage: int = DEFAULT_MAX_LEVERAGE
    stop_loss_pct: Decimal = DEFAULT_STOP_LOSS_PCT
    tp1_pct: Decimal = DEFAULT_TP1_PCT
    tp2_pct: Decimal = DEFAULT_TP2_PCT
    tp1_fraction: Decimal = DEFAULT_TP1_FRACTION
    trailing_stop_pct: Decimal | None = Decimal("0.02")
    max_slippage_bps: int = 50
    daily_loss_limit_pct: Decimal = DEFAULT_DAILY_LOSS_LIMIT_PCT
    max_open_positions: int = DEFAULT_MAX_OPEN_POSITIONS
    dex_max_pool_share: Decimal = HARD_MAX_DEX_POOL_SHARE

    def __post_init__(self) -> None:
        if not ZERO < self.max_capital_per_trade <= HARD_MAX_CAPITAL_PER_TRADE:
            raise RiskViolation(
                "capital_limit",
                f"capital per trade must be within (0, {HARD_MAX_CAPITAL_PER_TRADE:.0%}]",
            )
        if not 1 <= self.max_leverage <= HARD_MAX_LEVERAGE:
            raise RiskViolation(
                "leverage_limit", f"leverage must be between 1x and {HARD_MAX_LEVERAGE}x"
            )
        if not ZERO < self.dex_max_pool_share <= HARD_MAX_DEX_POOL_SHARE:
            raise RiskViolation("pool_share_limit", "DEX pool share must be within (0, 3%]")
        if self.stop_loss_pct <= ZERO:
            raise RiskViolation("stop_required", "a stop-loss is mandatory")
        if not ZERO < self.tp1_pct < self.tp2_pct:
            raise RiskViolation("take_profit_order", "take-profit levels must ascend")
        if not ZERO < self.tp1_fraction < ONE:
            raise RiskViolation("tp_fraction", "TP1 fraction must be between 0 and 1")

    @classmethod
    def from_profile(cls, profile) -> "RiskLimits":  # noqa: ANN001
        return cls(
            max_capital_per_trade=profile.max_capital_per_trade,
            max_leverage=profile.max_leverage,
            stop_loss_pct=profile.stop_loss_pct,
            tp1_pct=profile.tp1_pct,
            tp2_pct=profile.tp2_pct,
            tp1_fraction=profile.tp1_fraction,
            trailing_stop_pct=profile.trailing_stop_pct,
            max_slippage_bps=profile.max_slippage_bps,
            daily_loss_limit_pct=profile.daily_loss_limit_pct,
            max_open_positions=profile.max_open_positions,
            dex_max_pool_share=profile.dex_max_pool_share,
        )


@dataclass(frozen=True, slots=True)
class PositionSize:
    margin: Decimal
    notional: Decimal
    amount: Decimal
    leverage: int
    loss_at_stop: Decimal


def leverage_for_score(score: int, max_leverage: int) -> int:
    """Only the strongest signals earn leverage; the user's limit always wins."""
    tier = 3 if score >= 85 else 2 if score >= 70 else 1
    return min(tier, max_leverage)


def round_step(value: Decimal, step: Decimal | None, rounding: str = ROUND_DOWN) -> Decimal:
    if not step:
        return value
    return (value / step).to_integral_value(rounding=rounding) * step


def size_position(
    equity: Decimal,
    entry_price: Decimal,
    leverage: int,
    limits: RiskLimits,
    amount_step: Decimal | None = None,
) -> PositionSize:
    if equity <= ZERO:
        raise RiskViolation("no_equity", "account equity must be positive")
    if entry_price <= ZERO:
        raise RiskViolation("bad_price", "entry price must be positive")
    if not 1 <= leverage <= limits.max_leverage:
        raise RiskViolation("leverage_limit", f"leverage {leverage}x exceeds the configured limit")

    liquidation_distance = ONE / Decimal(leverage) - MAINTENANCE_MARGIN
    if limits.stop_loss_pct >= liquidation_distance:
        raise RiskViolation("stop_beyond_liquidation", "stop-loss sits beyond liquidation price")

    amount = round_step(
        equity * limits.max_capital_per_trade * leverage / entry_price, amount_step
    )
    if amount <= ZERO:
        raise RiskViolation("size_too_small", "position is below the minimum order size")
    notional = amount * entry_price
    return PositionSize(
        margin=notional / leverage,
        notional=notional,
        amount=amount,
        leverage=leverage,
        loss_at_stop=notional * limits.stop_loss_pct,
    )


@dataclass(frozen=True, slots=True)
class TakeProfitLevel:
    price: Decimal
    amount: Decimal


@dataclass(frozen=True, slots=True)
class Bracket:
    stop_price: Decimal
    take_profits: tuple[TakeProfitLevel, TakeProfitLevel]


def build_bracket(
    direction: SignalDirection,
    entry_price: Decimal,
    amount: Decimal,
    limits: RiskLimits,
    price_tick: Decimal | None = None,
    amount_step: Decimal | None = None,
) -> Bracket:
    """Round the stop towards entry, so tick rounding can never widen the risk."""
    if direction is SignalDirection.LONG:
        stop = round_step(entry_price * (ONE - limits.stop_loss_pct), price_tick, ROUND_CEILING)
        tp1 = round_step(entry_price * (ONE + limits.tp1_pct), price_tick, ROUND_FLOOR)
        tp2 = round_step(entry_price * (ONE + limits.tp2_pct), price_tick, ROUND_FLOOR)
    elif direction is SignalDirection.SHORT:
        stop = round_step(entry_price * (ONE + limits.stop_loss_pct), price_tick, ROUND_FLOOR)
        tp1 = round_step(entry_price * (ONE - limits.tp1_pct), price_tick, ROUND_CEILING)
        tp2 = round_step(entry_price * (ONE - limits.tp2_pct), price_tick, ROUND_CEILING)
    else:
        raise RiskViolation("no_direction", "a neutral signal cannot be traded")

    tp1_amount = round_step(amount * limits.tp1_fraction, amount_step)
    tp2_amount = amount - tp1_amount
    if tp1_amount <= ZERO or tp2_amount <= ZERO:
        raise RiskViolation("size_too_small", "position too small to split across take-profits")
    return Bracket(stop, (TakeProfitLevel(tp1, tp1_amount), TakeProfitLevel(tp2, tp2_amount)))


class ExecutionStyle(StrEnum):
    MARKET = "market"
    LIMIT = "limit"
    REJECT = "reject"


@dataclass(frozen=True, slots=True)
class DepthAssessment:
    style: ExecutionStyle
    reason: str
    limit_price: Decimal | None = None
    expected_price: Decimal | None = None
    slippage_bps: Decimal | None = None
    spread_bps: Decimal | None = None
    fillable_in_band: Decimal = ZERO


Level = Sequence[Decimal | float | str | int]


def _levels(raw: Sequence[Level]) -> list[tuple[Decimal, Decimal]]:
    return [(Decimal(str(level[0])), Decimal(str(level[1]))) for level in raw]


def assess_order_book(
    bids: Sequence[Level],
    asks: Sequence[Level],
    is_buy: bool,
    amount: Decimal,
    max_slippage_bps: int,
    max_spread_bps: int = 100,
    min_limit_fill_ratio: Decimal = Decimal("0.5"),
) -> DepthAssessment:
    """Decide how an order may reach the book.

    MARKET when the whole size clears inside the slippage budget, LIMIT when only part
    of it does but enough liquidity sits inside the band, otherwise REJECT.
    """
    bid_levels, ask_levels = _levels(bids), _levels(asks)
    if not bid_levels or not ask_levels:
        return DepthAssessment(ExecutionStyle.REJECT, "order book is empty")
    if amount <= ZERO:
        return DepthAssessment(ExecutionStyle.REJECT, "order amount must be positive")

    best_bid, best_ask = bid_levels[0][0], ask_levels[0][0]
    if best_bid >= best_ask:
        return DepthAssessment(ExecutionStyle.REJECT, "order book is crossed")
    mid = (best_bid + best_ask) / 2
    spread_bps = (best_ask - best_bid) / mid * BPS
    if spread_bps > max_spread_bps:
        return DepthAssessment(
            ExecutionStyle.REJECT, "spread is too wide", spread_bps=spread_bps
        )

    budget = Decimal(max_slippage_bps) / BPS
    band_edge = mid * (ONE + budget) if is_buy else mid * (ONE - budget)

    remaining, cost, in_band, worst_in_band = amount, ZERO, ZERO, None
    for price, size in ask_levels if is_buy else bid_levels:
        if (price <= band_edge) if is_buy else (price >= band_edge):
            in_band += size
            worst_in_band = price
        taken = min(remaining, size)
        cost += taken * price
        remaining -= taken
        if remaining == ZERO and not ((price < band_edge) if is_buy else (price > band_edge)):
            break

    if remaining == ZERO:
        average = cost / amount
        slippage = (average - mid if is_buy else mid - average) / mid * BPS
        if slippage <= max_slippage_bps:
            return DepthAssessment(
                ExecutionStyle.MARKET,
                "depth is sufficient",
                expected_price=average,
                slippage_bps=slippage,
                spread_bps=spread_bps,
                fillable_in_band=in_band,
            )

    if worst_in_band is not None and in_band >= amount * min_limit_fill_ratio:
        return DepthAssessment(
            ExecutionStyle.LIMIT,
            "thin book: capped with a limit order",
            limit_price=worst_in_band,
            expected_price=worst_in_band,
            spread_bps=spread_bps,
            fillable_in_band=in_band,
        )
    return DepthAssessment(
        ExecutionStyle.REJECT,
        "insufficient depth inside the slippage budget",
        spread_bps=spread_bps,
        fillable_in_band=in_band,
    )


@dataclass(frozen=True, slots=True)
class PoolCheck:
    pool_share: Decimal
    expected_out: Decimal
    price_impact_bps: Decimal


def constant_product_out(
    amount_in: Decimal, reserve_in: Decimal, reserve_out: Decimal, fee_bps: int = 30
) -> Decimal:
    in_after_fee = amount_in * (BPS - fee_bps) / BPS
    return in_after_fee * reserve_out / (reserve_in + in_after_fee)


def check_dex_swap(
    amount_in: Decimal,
    reserve_in: Decimal,
    reserve_out: Decimal,
    limits: RiskLimits,
    fee_bps: int = 30,
) -> PoolCheck:
    if amount_in <= ZERO:
        raise RiskViolation("bad_amount", "swap amount must be positive")
    if reserve_in <= ZERO or reserve_out <= ZERO:
        raise RiskViolation("empty_pool", "pool has no liquidity")
    share = amount_in / reserve_in
    if share > limits.dex_max_pool_share:
        raise RiskViolation(
            "pool_share_exceeded",
            f"swap is {share:.2%} of the pool; limit is {limits.dex_max_pool_share:.2%}",
        )
    expected = constant_product_out(amount_in, reserve_in, reserve_out, fee_bps)
    spot_out = amount_in * reserve_out / reserve_in
    return PoolCheck(share, expected, (spot_out - expected) / spot_out * BPS)


@dataclass(frozen=True, slots=True)
class PortfolioState:
    equity: Decimal
    realized_pnl_today: Decimal
    open_positions: int
    has_position_on_symbol: bool
    kill_switch_active: bool
    auto_trade_enabled: bool


def assert_can_open(state: PortfolioState, limits: RiskLimits) -> None:
    """Account-level gates. The kill switch is checked first and overrides everything."""
    if state.kill_switch_active:
        raise RiskViolation("kill_switch", "kill switch is active")
    if not state.auto_trade_enabled:
        raise RiskViolation("auto_trade_off", "auto trading is disabled")
    if state.has_position_on_symbol:
        raise RiskViolation("duplicate_position", "a position on this market is already open")
    if state.open_positions >= limits.max_open_positions:
        raise RiskViolation("max_positions", "maximum number of open positions reached")
    if state.equity > ZERO and state.realized_pnl_today <= -(
        state.equity * limits.daily_loss_limit_pct
    ):
        raise RiskViolation("daily_loss_limit", "daily loss limit reached")


@dataclass(frozen=True, slots=True)
class TrailingUpdate:
    watermark: Decimal
    stop_price: Decimal
    moved: bool


def update_trailing_stop(
    direction: SignalDirection,
    watermark: Decimal,
    stop_price: Decimal,
    price: Decimal,
    trailing_pct: Decimal | None,
) -> TrailingUpdate:
    """Advance the stop with the best price seen. A stop only ever tightens."""
    if direction is SignalDirection.LONG:
        best = max(watermark, price)
        candidate = best * (ONE - trailing_pct) if trailing_pct else stop_price
        new_stop = max(stop_price, candidate)
    else:
        best = min(watermark, price)
        candidate = best * (ONE + trailing_pct) if trailing_pct else stop_price
        new_stop = min(stop_price, candidate)
    return TrailingUpdate(best, new_stop, new_stop != stop_price)


def breakeven_stop(direction: SignalDirection, entry: Decimal, stop_price: Decimal) -> Decimal:
    """After TP1 the rest of the position must not turn into a loss."""
    if direction is SignalDirection.LONG:
        return max(stop_price, entry)
    return min(stop_price, entry)


def is_stop_hit(direction: SignalDirection, price: Decimal, stop_price: Decimal) -> bool:
    return price <= stop_price if direction is SignalDirection.LONG else price >= stop_price


def pnl_usd(
    direction: SignalDirection, entry: Decimal, exit_price: Decimal, amount: Decimal
) -> Decimal:
    move = exit_price - entry if direction is SignalDirection.LONG else entry - exit_price
    return move * amount


def trade_fee_usd(
    entry: Decimal, exit_price: Decimal, amount: Decimal, fee_rate: Decimal
) -> Decimal:
    """Commission on both sides of the closed amount: (entry + exit) x amount x rate."""
    return (entry + exit_price) * amount * fee_rate


@dataclass(frozen=True, slots=True)
class SimulationResult:
    paths: int
    trades_per_path: int
    expected_per_trade_pct: float
    median_final_equity: float
    p05_final_equity: float
    p95_final_equity: float
    median_max_drawdown_pct: float
    p95_max_drawdown_pct: float
    probability_of_loss: float
    probability_of_halving: float
    equity_percentile_curves: dict[str, list[float]]


def simulate_risk(
    limits: RiskLimits,
    starting_equity: float,
    tp1_probability: float,
    tp2_given_tp1_probability: float,
    leverage: int,
    trades: int = 200,
    paths: int = 2_000,
    fee_rate: float = float(DEFAULT_EXCHANGE_FEE_RATE),
    seed: int | None = None,
) -> SimulationResult:
    """Monte Carlo over the bracket's three possible endings.

    Trades end at the stop, at TP1 then breakeven on the rest, or at TP1 then TP2.
    Trailing stops are ignored, which makes the estimate slightly conservative.
    """
    if not 0 <= tp1_probability <= 1 or not 0 <= tp2_given_tp1_probability <= 1:
        raise RiskViolation("bad_probability", "probabilities must be between 0 and 1")
    if not 1 <= leverage <= limits.max_leverage:
        raise RiskViolation("leverage_limit", "leverage exceeds the configured limit")

    rng = random.Random(seed)  # noqa: S311
    capital = float(limits.max_capital_per_trade)
    stop, tp1, tp2 = float(limits.stop_loss_pct), float(limits.tp1_pct), float(limits.tp2_pct)
    fraction = float(limits.tp1_fraction)
    exposure = capital * leverage
    round_trip_fees = 2 * fee_rate

    outcome_stop = -exposure * (stop + round_trip_fees)
    outcome_tp1 = exposure * (fraction * tp1 - round_trip_fees)
    outcome_tp2 = exposure * (fraction * tp1 + (1 - fraction) * tp2 - round_trip_fees)

    final_values: list[float] = []
    drawdowns: list[float] = []
    curves: list[list[float]] = []
    for _ in range(paths):
        equity = peak = starting_equity
        worst = 0.0
        curve = [equity]
        for _ in range(trades):
            if rng.random() >= tp1_probability:
                change = outcome_stop
            elif rng.random() < tp2_given_tp1_probability:
                change = outcome_tp2
            else:
                change = outcome_tp1
            equity *= 1 + change
            peak = max(peak, equity)
            worst = max(worst, (peak - equity) / peak)
            curve.append(equity)
        final_values.append(equity)
        drawdowns.append(worst)
        curves.append(curve)

    final_values.sort()
    drawdowns.sort()

    def percentile(ordered: list[float], q: float) -> float:
        return ordered[min(int(q * len(ordered)), len(ordered) - 1)]

    expected = (1 - tp1_probability) * outcome_stop + tp1_probability * (
        tp2_given_tp1_probability * outcome_tp2
        + (1 - tp2_given_tp1_probability) * outcome_tp1
    )
    step_count = max(1, trades // 40)
    labels = {"p05": 0.05, "p50": 0.5, "p95": 0.95}
    percentile_curves = {
        label: [
            percentile(sorted(curve[index] for curve in curves), q)
            for index in range(0, trades + 1, step_count)
        ]
        for label, q in labels.items()
    }
    return SimulationResult(
        paths=paths,
        trades_per_path=trades,
        expected_per_trade_pct=expected * 100,
        median_final_equity=statistics.median(final_values),
        p05_final_equity=percentile(final_values, 0.05),
        p95_final_equity=percentile(final_values, 0.95),
        median_max_drawdown_pct=statistics.median(drawdowns) * 100,
        p95_max_drawdown_pct=percentile(drawdowns, 0.95) * 100,
        probability_of_loss=sum(v < starting_equity for v in final_values) / paths,
        probability_of_halving=sum(v <= starting_equity / 2 for v in final_values) / paths,
        equity_percentile_curves=percentile_curves,
    )
