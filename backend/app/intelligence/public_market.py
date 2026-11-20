"""Real market prices from public exchange endpoints, read without any API key.

This client is read-only by construction: it holds no credentials, talks plain HTTP to
public candle endpoints and has no method that could place an order or read a balance.
Trading still goes only to the mock exchange or a testnet. It is kept apart from the
ccxt trading clients on purpose so the two can never be mixed up.
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

import httpx

from app.intelligence.market_data import TIMEFRAMES, Candle, MarketDataError

# Coins that have real public data. Each maps to the spot pair on both venues.
PUBLIC_PAIRS: dict[str, tuple[str, str]] = {
    "BTC": ("BTCUSDT", "BTC-USDT"),
    "ETH": ("ETHUSDT", "ETH-USDT"),
    "SOL": ("SOLUSDT", "SOL-USDT"),
}

# symbol, name, CoinGecko id, perpetual market used by the demo exchange
MAJOR_COINS: tuple[tuple[str, str, str, str], ...] = (
    ("BTC", "Bitcoin", "bitcoin", "BTC/USDT:USDT"),
    ("ETH", "Ethereum", "ethereum", "ETH/USDT:USDT"),
    ("SOL", "Solana", "solana", "SOL/USDT:USDT"),
)

_BINANCE_LIMIT = 1000
_OKX_LIMIT = 300
_OKX_BARS = {"15m": "15m", "1h": "1H", "4h": "4Hutc", "1d": "1Dutc"}


def has_public_data(symbol: str) -> bool:
    return symbol.upper() in PUBLIC_PAIRS


def _decimal(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise MarketDataError("bad number in candle data") from exc


def _parse_binance(rows: object) -> list[Candle]:
    if not isinstance(rows, list):
        raise MarketDataError("unexpected candle payload")
    return [
        Candle(
            time=datetime.fromtimestamp(int(row[0]) / 1000, UTC),
            open=_decimal(row[1]),
            high=_decimal(row[2]),
            low=_decimal(row[3]),
            close=_decimal(row[4]),
            volume=_decimal(row[5]),
        )
        for row in rows
    ]


def _parse_okx(payload: object) -> list[Candle]:
    if not isinstance(payload, dict) or str(payload.get("code")) != "0":
        raise MarketDataError("okx returned an error")
    rows = payload.get("data")
    if not isinstance(rows, list):
        raise MarketDataError("unexpected candle payload")
    candles = [
        Candle(
            time=datetime.fromtimestamp(int(row[0]) / 1000, UTC),
            open=_decimal(row[1]),
            high=_decimal(row[2]),
            low=_decimal(row[3]),
            close=_decimal(row[4]),
            volume=_decimal(row[5]),
        )
        for row in rows
    ]
    # OKX lists the newest candle first.
    return sorted(candles, key=lambda candle: candle.time)


class PublicMarketData:
    """Binance first, OKX as a fallback; answers are cached briefly to stay polite."""

    def __init__(
        self,
        binance_url: str,
        okx_url: str,
        transport: httpx.AsyncBaseTransport | None = None,
        cache_seconds: float = 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._binance_url = binance_url.rstrip("/")
        self._okx_url = okx_url.rstrip("/")
        self._transport = transport
        self._cache_seconds = cache_seconds
        self._clock = clock
        self._cache: dict[tuple[str, str, int], tuple[float, list[Candle]]] = {}

    def _client(self) -> httpx.AsyncClient:
        # A client per call: the inline worker and request handlers may run on
        # different event loops in tests and under Celery.
        return httpx.AsyncClient(
            timeout=10, transport=self._transport, headers={"user-agent": "chainpulse"}
        )

    async def _binance(self, pair: str, timeframe: str, limit: int) -> list[Candle]:
        async with self._client() as client:
            response = await client.get(
                f"{self._binance_url}/api/v3/klines",
                params={"symbol": pair, "interval": timeframe, "limit": min(limit, _BINANCE_LIMIT)},
            )
            response.raise_for_status()
            return _parse_binance(response.json())

    async def _okx(self, pair: str, timeframe: str, limit: int) -> list[Candle]:
        async with self._client() as client:
            response = await client.get(
                f"{self._okx_url}/api/v5/market/candles",
                params={
                    "instId": pair,
                    "bar": _OKX_BARS[timeframe],
                    "limit": min(limit, _OKX_LIMIT),
                },
            )
            response.raise_for_status()
            return _parse_okx(response.json())

    async def candles(self, symbol: str, timeframe: str, limit: int) -> list[Candle]:
        """Oldest first. The last candle is the one still forming."""
        symbol = symbol.upper()
        if symbol not in PUBLIC_PAIRS:
            raise MarketDataError(f"no public data for {symbol}")
        if timeframe not in TIMEFRAMES:
            raise MarketDataError(f"unsupported timeframe {timeframe}")
        key = (symbol, timeframe, limit)
        cached = self._cache.get(key)
        if cached is not None and self._clock() - cached[0] < self._cache_seconds:
            return cached[1]
        binance_pair, okx_pair = PUBLIC_PAIRS[symbol]
        errors: list[str] = []
        for name, fetch, pair in (
            ("binance", self._binance, binance_pair),
            ("okx", self._okx, okx_pair),
        ):
            try:
                rows = await fetch(pair, timeframe, limit)
            except (
                httpx.HTTPError,
                MarketDataError,
                KeyError,
                IndexError,
                ValueError,
                TypeError,
            ) as exc:
                errors.append(f"{name}: {type(exc).__name__}")
                continue
            if rows:
                self._cache[key] = (self._clock(), rows)
                return rows
            errors.append(f"{name}: empty")
        raise MarketDataError("public prices unavailable (" + ", ".join(errors) + ")")

    async def last_price(self, symbol: str) -> Decimal:
        rows = await self.candles(symbol, "15m", 2)
        return rows[-1].close
