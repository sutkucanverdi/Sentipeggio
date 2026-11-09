"""Market snapshots used by the confirmation gate."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol

import httpx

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
