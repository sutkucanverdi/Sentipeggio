"""Market snapshots used by the confirmation gate."""

from collections.abc import Callable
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
