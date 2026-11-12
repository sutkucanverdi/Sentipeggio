"""Market snapshots used by the confirmation gate."""

import hashlib
import random
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol

import httpx
from ccxt.base.errors import BaseError

from app.intelligence.confirmation import MarketSnapshot
from app.models import Token


class MarketDataError(RuntimeError):
    pass


class MarketDataProvider(Protocol):
    async def snapshot(self, token: Token) -> MarketSnapshot: ...


TIMEFRAMES: dict[str, int] = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}


@dataclass(frozen=True, slots=True)
class Candle:
    time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


def _bucket_start(now: datetime, seconds: int) -> datetime:
    stamp = int(now.timestamp())
    return datetime.fromtimestamp(stamp - stamp % seconds, UTC)


class MockMarketData:
    """Scripted prices for mock mode and tests."""

    def __init__(self) -> None:
        self._snapshots: dict[str, MarketSnapshot] = {}

    def set_price(
        self,
        symbol: str,
        price: Decimal,
        net_flow: Decimal | None = None,
        observed_at: datetime | None = None,
    ) -> None:
        self._snapshots[symbol] = MarketSnapshot(
            price=price, observed_at=observed_at or datetime.now(UTC), net_flow=net_flow
        )

    async def snapshot(self, token: Token) -> MarketSnapshot:
        known = self._snapshots.get(token.symbol)
        if known is not None:
            # Scripted timestamps matter only when a test set one explicitly.
            return known
        if token.price_usd is None:
            raise MarketDataError(f"no price for {token.symbol}")
        return MarketSnapshot(price=token.price_usd, observed_at=datetime.now(UTC))

    async def candles(self, token: Token, timeframe: str, limit: int) -> list[Candle]:
        """A made-up but stable price path that ends at the current mock price.

        The same token, timeframe and bucket always draw the same path, so the chart
        does not jump between refreshes. It is demo scenery, not market data.
        """
        seconds = TIMEFRAMES[timeframe]
        last = (await self.snapshot(token)).price
        end = _bucket_start(datetime.now(UTC), seconds)
        seed = hashlib.sha256(f"{token.symbol}:{timeframe}:{end.isoformat()}".encode()).digest()
        rng = random.Random(int.from_bytes(seed[:8], "big"))
        step = {"15m": 0.004, "1h": 0.008, "4h": 0.016, "1d": 0.03}[timeframe]
        closes = [float(last)]
        for _ in range(limit - 1):
            closes.append(closes[-1] / (1 + rng.gauss(0, step)))
        closes.reverse()
        rows: list[Candle] = []
        previous = closes[0] * (1 + rng.gauss(0, step / 2))
        for index, close in enumerate(closes):
            wick = abs(rng.gauss(0, step / 2))
            high = max(previous, close) * (1 + wick)
            low = min(previous, close) * (1 - wick)
            rows.append(
                Candle(
                    time=datetime.fromtimestamp(
                        end.timestamp() - (limit - 1 - index) * seconds, UTC
                    ),
                    open=Decimal(str(round(previous, 8))),
                    high=Decimal(str(round(high, 8))),
                    low=Decimal(str(round(low, 8))),
                    close=Decimal(str(round(close, 8))),
                    volume=Decimal(str(round(rng.uniform(0.5, 2) * 1_000_000, 2))),
                )
            )
            previous = close
        # The last candle closes exactly on the live mock price.
        rows[-1] = replace(
            rows[-1], close=last, high=max(rows[-1].high, last), low=min(rows[-1].low, last)
        )
        return rows


class ExchangeMarketData:
    """Prices from the venue the orders go to, read through its public sandbox API.

    A fresh client per call keeps this safe across event loops (Celery runs one per task).
    """

    def __init__(self, client_factory: Callable[[], Any]) -> None:
        self._client_factory = client_factory

    @staticmethod
    def _market(token: Token) -> str:
        if not token.cex_symbol:
            raise MarketDataError(f"{token.symbol} has no exchange market")
        return token.cex_symbol

    async def snapshot(self, token: Token) -> MarketSnapshot:
        symbol = self._market(token)
        client = self._client_factory()
        try:
            ticker = await client.fetch_ticker(symbol)
        except BaseError as exc:
            raise MarketDataError(f"ticker failed: {type(exc).__name__}") from exc
        finally:
            await client.close()
        if ticker.get("last") is None:
            raise MarketDataError(f"no last price for {symbol}")
        stamp = ticker.get("timestamp")
        observed = datetime.fromtimestamp(stamp / 1000, UTC) if stamp else datetime.now(UTC)
        volume = ticker.get("quoteVolume")
        return MarketSnapshot(
            price=Decimal(str(ticker["last"])),
            observed_at=observed,
            volume_24h=None if volume is None else Decimal(str(volume)),
        )

    async def price_at(self, token: Token, when: datetime) -> Decimal:
        """Opening price of the hourly candle that contains ``when``."""
        symbol = self._market(token)
        hour_start = when.replace(minute=0, second=0, microsecond=0)
        client = self._client_factory()
        try:
            candles = await client.fetch_ohlcv(
                symbol, "1h", since=int(hour_start.timestamp() * 1000), limit=2
            )
        except BaseError as exc:
            raise MarketDataError(f"candles failed: {type(exc).__name__}") from exc
        finally:
            await client.close()
        if not candles:
            raise MarketDataError(f"no candles for {symbol} at {hour_start.isoformat()}")
        return Decimal(str(candles[0][1]))

    async def candles(self, token: Token, timeframe: str, limit: int) -> list[Candle]:
        symbol = self._market(token)
        client = self._client_factory()
        try:
            rows = await client.fetch_ohlcv(symbol, timeframe, limit=limit)
        except BaseError as exc:
            raise MarketDataError(f"candles failed: {type(exc).__name__}") from exc
        finally:
            await client.close()
        if not rows:
            raise MarketDataError(f"no candles for {symbol}")
        return [
            Candle(
                time=datetime.fromtimestamp(row[0] / 1000, UTC),
                open=Decimal(str(row[1])),
                high=Decimal(str(row[2])),
                low=Decimal(str(row[3])),
                close=Decimal(str(row[4])),
                volume=Decimal(str(row[5] or 0)),
            )
            for row in rows
        ]


class CoinGeckoMarketData:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = httpx.AsyncClient(base_url=base_url, timeout=15, transport=transport)

    async def snapshot(self, token: Token) -> MarketSnapshot:
        if not token.coingecko_id:
            raise MarketDataError(f"{token.symbol} has no CoinGecko id")
        try:
            response = await self._client.get(
                "/simple/price",
                params={
                    "ids": token.coingecko_id,
                    "vs_currencies": "usd",
                    "include_24hr_vol": "true",
                    "include_last_updated_at": "true",
                },
            )
            response.raise_for_status()
            row = response.json()[token.coingecko_id]
            return MarketSnapshot(
                price=Decimal(str(row["usd"])),
                volume_24h=Decimal(str(row["usd_24h_vol"])),
                observed_at=datetime.fromtimestamp(row["last_updated_at"], UTC),
            )
        except (httpx.HTTPError, KeyError, ValueError, ArithmeticError) as exc:
            raise MarketDataError(f"coingecko failed: {type(exc).__name__}") from exc
