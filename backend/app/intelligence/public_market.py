"""Real market prices from public exchange endpoints, read without any API key.

This client is read-only by construction: it holds no credentials, talks plain HTTP to
public candle endpoints and has no method that could place an order or read a balance.
Trading still goes only to the mock exchange or a testnet. It is kept apart from the
ccxt trading clients on purpose so the two can never be mixed up.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

import httpx

from app.core.coins import COINS
from app.intelligence.market_data import TIMEFRAMES, Candle, MarketDataError

# Coins that have real public data: symbol -> (Binance pair, OKX pair).
PUBLIC_PAIRS: dict[str, tuple[str, str]] = {
    coin.symbol: (coin.binance_pair, coin.okx_pair) for coin in COINS
}
# Exchange rates that are read the same way but are not shown as coins.
FX_PAIRS: dict[str, tuple[str, str]] = {"USDTTRY": ("USDTTRY", "USDT-TRY")}
_ALL_PAIRS = {**PUBLIC_PAIRS, **FX_PAIRS}


@dataclass(frozen=True, slots=True)
class Ticker:
    price: Decimal
    change_24h: float | None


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
        self._ticker_cache: dict[tuple[str, str], tuple[float, dict[str, Ticker]]] = {}

    def _client(self) -> httpx.AsyncClient:
        # A client per call: the inline worker and request handlers may run on
        # different event loops in tests and under Celery.
        return httpx.AsyncClient(
            timeout=10, transport=self._transport, headers={"user-agent": "sentipeggio"}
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
        if symbol not in _ALL_PAIRS:
            raise MarketDataError(f"no public data for {symbol}")
        if timeframe not in TIMEFRAMES:
            raise MarketDataError(f"unsupported timeframe {timeframe}")
        key = (symbol, timeframe, limit)
        cached = self._cache.get(key)
        if cached is not None and self._clock() - cached[0] < self._cache_seconds:
            return cached[1]
        binance_pair, okx_pair = _ALL_PAIRS[symbol]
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
        symbol = symbol.upper()
        if symbol in PUBLIC_PAIRS:
            try:
                # One request covers every coin, so syncing all of them stays cheap.
                ticker = (await self.tickers()).get(symbol)
            except MarketDataError:
                ticker = None
            if ticker is not None:
                return ticker.price
        rows = await self.candles(symbol, "15m", 2)
        return rows[-1].close

    async def _binance_tickers(self, symbols: list[str]) -> dict[str, Ticker]:
        pairs = {PUBLIC_PAIRS[s][0]: s for s in symbols}
        async with self._client() as client:
            response = await client.get(
                f"{self._binance_url}/api/v3/ticker/24hr",
                params={"symbols": json.dumps(sorted(pairs), separators=(",", ":"))},
            )
            response.raise_for_status()
            rows = response.json()
        if not isinstance(rows, list):
            raise MarketDataError("unexpected ticker payload")
        result: dict[str, Ticker] = {}
        for row in rows:
            if not isinstance(row, dict):
                raise MarketDataError("unexpected ticker payload")
            symbol = pairs.get(row.get("symbol"))
            if symbol is None:
                continue
            change = row.get("priceChangePercent")
            result[symbol] = Ticker(
                price=_decimal(row["lastPrice"]),
                change_24h=None if change is None else float(change) / 100,
            )
        return result

    async def _okx_tickers(self, symbols: list[str]) -> dict[str, Ticker]:
        pairs = {PUBLIC_PAIRS[s][1]: s for s in symbols}
        async with self._client() as client:
            response = await client.get(
                f"{self._okx_url}/api/v5/market/tickers", params={"instType": "SPOT"}
            )
            response.raise_for_status()
            payload = response.json()
        if not isinstance(payload, dict) or str(payload.get("code")) != "0":
            raise MarketDataError("okx returned an error")
        result: dict[str, Ticker] = {}
        for row in payload.get("data") or []:
            if not isinstance(row, dict):
                raise MarketDataError("unexpected ticker payload")
            symbol = pairs.get(row.get("instId"))
            if symbol is None:
                continue
            last = _decimal(row["last"])
            opened = row.get("open24h")
            change = float(last / _decimal(opened)) - 1 if opened and _decimal(opened) else None
            result[symbol] = Ticker(price=last, change_24h=change)
        return result

    async def tickers(self, symbols: list[str] | None = None) -> dict[str, Ticker]:
        """Latest price and 24-hour change for many coins in a single request."""
        wanted = sorted({s.upper() for s in (symbols or PUBLIC_PAIRS)} & set(PUBLIC_PAIRS))
        if not wanted:
            return {}
        key = ("tickers", ",".join(wanted))
        cached = self._ticker_cache.get(key)
        if cached is not None and self._clock() - cached[0] < self._cache_seconds:
            return cached[1]
        errors: list[str] = []
        for name, fetch in (("binance", self._binance_tickers), ("okx", self._okx_tickers)):
            try:
                result = await fetch(wanted)
            except (httpx.HTTPError, MarketDataError, KeyError, ValueError, TypeError) as exc:
                errors.append(f"{name}: {type(exc).__name__}")
                continue
            if result:
                self._ticker_cache[key] = (self._clock(), result)
                return result
            errors.append(f"{name}: empty")
        raise MarketDataError("public prices unavailable (" + ", ".join(errors) + ")")
