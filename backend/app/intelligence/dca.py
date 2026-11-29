""" "What if I had bought a fixed amount every month?" on real past prices.

Regular buying (dollar-cost averaging, DCA) is the plainest strategy for a beginner. This
replays it on daily closing prices. For Turkish lira amounts each purchase is converted
at that day's USDT/TRY rate, and the result is also compared with simply holding dollars,
because in lira terms a rising number can hide a loss against the dollar.
"""

import calendar
import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

from app.intelligence.market_data import Candle

Frequency = Literal["week", "month"]
Currency = Literal["USD", "TRY"]
MAX_POINTS = 120


class DcaError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class DcaPoint:
    date: datetime
    invested: float
    value: float


@dataclass(frozen=True, slots=True)
class DcaResult:
    currency: Currency
    amount: float
    frequency: Frequency
    start: datetime
    buys: int
    invested: float
    coins: float
    value: float
    average_cost: float  # in the chosen currency per coin
    current_price: float  # in the chosen currency
    worst_pct: float  # lowest value / invested - 1 along the way
    lump_sum_value: float  # everything invested on the first day instead
    usd_hold_value: float | None  # TRY only: the same lira kept as dollars
    points: list[DcaPoint] = field(default_factory=list)

    @property
    def profit(self) -> float:
        return self.value - self.invested

    @property
    def profit_pct(self) -> float:
        return self.value / self.invested - 1 if self.invested else 0.0


def _add_month(day: datetime, anchor: int) -> datetime:
    year = day.year + (day.month // 12)
    month = day.month % 12 + 1
    last = calendar.monthrange(year, month)[1]
    return day.replace(year=year, month=month, day=min(anchor, last))


def buy_dates(start: datetime, end: datetime, frequency: Frequency) -> list[datetime]:
    dates: list[datetime] = []
    day = start
    while day <= end:
        dates.append(day)
        day = day + timedelta(days=7) if frequency == "week" else _add_month(day, start.day)
    return dates


class _Series:
    """Closing price on or before a given day."""

    def __init__(self, candles: Sequence[Candle]) -> None:
        rows = sorted(candles, key=lambda candle: candle.time)
        self.times = [row.time for row in rows]
        self.closes = [float(row.close) for row in rows]

    @property
    def first(self) -> datetime:
        return self.times[0]

    def at(self, when: datetime) -> float:
        index = bisect_right(self.times, when) - 1
        if index < 0:
            raise DcaError("no price before this date")
        return self.closes[index]

    @property
    def last(self) -> float:
        return self.closes[-1]


def simulate_dca(
    coin: Sequence[Candle],
    amount: Decimal,
    frequency: Frequency,
    months: int,
    currency: Currency = "USD",
    fx: Sequence[Candle] | None = None,
    now: datetime | None = None,
) -> DcaResult:
    """``coin`` and ``fx`` are daily candles, oldest first; ``fx`` is USDT/TRY."""
    if amount <= 0:
        raise DcaError("amount must be positive")
    if not coin:
        raise DcaError("no price history")
    if currency == "TRY" and not fx:
        raise DcaError("lira needs the USDT/TRY rate")
    now = now or datetime.now(UTC)
    prices = _Series(coin)
    rates = _Series(fx) if currency == "TRY" and fx else None
    wanted = now - timedelta(days=round(months * 30.44))
    earliest = max(prices.first, rates.first) if rates else prices.first
    start = max(wanted, earliest).replace(hour=0, minute=0, second=0, microsecond=0)
    if start < earliest:
        start += timedelta(days=1)

    def rate(day: datetime) -> float:
        return rates.at(day) if rates else 1.0

    per_buy = float(amount)
    coins = invested = dollars = 0.0
    worst = 0.0
    points: list[DcaPoint] = []
    dates = buy_dates(start, now, frequency)
    if not dates:
        raise DcaError("period too short")
    for day in dates:
        usd_price = prices.at(day)
        usd_spent = per_buy / rate(day)
        coins += usd_spent / usd_price
        dollars += usd_spent
        invested += per_buy
        value = coins * usd_price * rate(day)
        worst = min(worst, value / invested - 1)
        points.append(DcaPoint(day, invested, value))

    rate_now = rates.last if rates else 1.0
    price_now = prices.last * rate_now
    value_now = coins * price_now
    worst = min(worst, value_now / invested - 1)
    points.append(DcaPoint(now, invested, value_now))
    first_price = prices.at(dates[0])
    lump_coins = invested / rate(dates[0]) / first_price
    step = max(1, math.ceil(len(points) / MAX_POINTS))
    sampled = points[::step]
    if sampled[-1] is not points[-1]:
        sampled.append(points[-1])
    return DcaResult(
        currency=currency,
        amount=per_buy,
        frequency=frequency,
        start=dates[0],
        buys=len(dates),
        invested=invested,
        coins=coins,
        value=value_now,
        average_cost=invested / coins,
        current_price=price_now,
        worst_pct=worst,
        lump_sum_value=lump_coins * price_now,
        usd_hold_value=dollars * rate_now if rates else None,
        points=sampled,
    )
