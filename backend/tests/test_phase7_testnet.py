"""Venue market data and the testnet scenario replay."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from ccxt.base.errors import NetworkError

from app.api import routes
from app.core.config import get_settings
from app.intelligence.analyst import HeuristicAnalyst
from app.intelligence.market_data import ExchangeMarketData, MarketDataError
from app.models import Token
from app.seed_testnet import seed_testnet
from app.services import runtime
from tests.test_phase5_platform import client, signup, tokens  # noqa: F401

NOW = datetime(2026, 11, 10, 12, 30, tzinfo=UTC)


class FakeVenue:
    def __init__(self, last=100.0, candles=None, fail=False):
        self.last, self.candles, self.fail = last, candles, fail
        self.closed = 0
        self.ohlcv_calls: list[tuple] = []

    async def fetch_ticker(self, symbol):
        if self.fail:
            raise NetworkError("down")
        return {"last": self.last, "timestamp": int(NOW.timestamp() * 1000), "quoteVolume": 5}

    async def fetch_ohlcv(self, symbol, timeframe, since=None, limit=None):
        self.ohlcv_calls.append((symbol, timeframe, since, limit))
        if self.fail:
            raise NetworkError("down")
        return self.candles if self.candles is not None else [[since, 90.0, 95, 85, 91, 1]]

    async def close(self):
        self.closed += 1


def _token(market="BTC/USDT:USDT") -> Token:
    return Token(symbol="BTC", name="Bitcoin", cex_symbol=market)


class TestExchangeMarketData:
    async def test_snapshot_uses_the_venue_timestamp(self):
        venue = FakeVenue(last=101.5)
        snapshot = await ExchangeMarketData(lambda: venue).snapshot(_token())
        assert snapshot.price == D("101.5")
        assert snapshot.observed_at == NOW
        assert venue.closed == 1

    async def test_price_at_reads_the_hourly_candle_open(self):
        venue = FakeVenue()
        price = await ExchangeMarketData(lambda: venue).price_at(_token(), NOW)
        assert price == D(90)
        symbol, timeframe, since, _ = venue.ohlcv_calls[0]
        assert (symbol, timeframe) == ("BTC/USDT:USDT", "1h")
        assert since == int(NOW.replace(minute=0).timestamp() * 1000)

    async def test_missing_candles_are_an_error(self):
        venue = FakeVenue(candles=[])
        with pytest.raises(MarketDataError):
            await ExchangeMarketData(lambda: venue).price_at(_token(), NOW)

    @pytest.mark.parametrize("method", ["snapshot", "price_at"])
    async def test_venue_failures_are_typed_and_the_client_is_closed(self, method):
        venue = FakeVenue(fail=True)
        market = ExchangeMarketData(lambda: venue)
        with pytest.raises(MarketDataError):
            if method == "snapshot":
                await market.snapshot(_token())
            else:
                await market.price_at(_token(), NOW)
        assert venue.closed == 1

    async def test_token_without_market_is_refused(self):
        with pytest.raises(MarketDataError, match="no exchange market"):
            await ExchangeMarketData(FakeVenue).snapshot(_token(market=None))


class StubMarket(ExchangeMarketData):
    """Real class, scripted prices: then -> now."""

    def __init__(self, then: str, now: str):
        super().__init__(FakeVenue)
        self.then, self.now = D(then), D(now)

    async def price_at(self, token, when):
        return self.then

    async def snapshot(self, token):
        from app.intelligence.confirmation import MarketSnapshot

        return MarketSnapshot(price=self.now, observed_at=datetime.now(UTC))


@pytest.fixture
def testnet(monkeypatch):
    """Testnet mode with scripted venue prices and the offline analyst."""

    def use(then: str, now: str) -> None:
        market = StubMarket(then, now)
        monkeypatch.setattr(runtime, "get_market_data", lambda: market)
        monkeypatch.setattr(routes, "get_market_data", lambda: market)

    monkeypatch.setenv("EXECUTION_MODE", "testnet")
    monkeypatch.setattr(runtime, "get_analyst", lambda: HeuristicAnalyst())
    get_settings.cache_clear()
    yield use
    monkeypatch.undo()
    get_settings.cache_clear()


async def _replay(http, headers, scenario, hours=24):
    return await http.post(
        "/api/v1/testnet/replay",
        headers=headers,
        json={"scenario": scenario, "symbol": "ARB", "hours": hours},
    )


class TestReplay:
    @pytest.mark.parametrize(
        "path", ["/api/v1/testnet/moves", "/api/v1/testnet/replay"]
    )
    async def test_closed_in_mock_mode(self, client, path):  # noqa: F811
        headers = await signup(client)
        if path.endswith("moves"):
            response = await client.get(path, headers=headers)
        else:
            response = await client.post(
                path, headers=headers, json={"scenario": "dao", "symbol": "ARB"}
            )
        assert response.status_code == 403

    async def test_real_move_of_two_percent_confirms(self, client, tokens, testnet):  # noqa: F811
        testnet("1.00", "0.97")
        response = await _replay(client, await signup(client), "unlock")
        body = response.json()
        assert response.status_code == 201, body
        assert body["status"] == "confirmed"
        assert D(body["baseline_price"]) == D("1.00")
        assert D(body["price_move"]) == D("0.03")
        assert body["source"] == "testnet-replay"

    async def test_smaller_move_waits(self, client, tokens, testnet):  # noqa: F811
        testnet("1.00", "0.99")
        body = (await _replay(client, await signup(client), "unlock")).json()
        assert body["status"] == "awaiting_confirmation"

    async def test_move_against_the_signal_waits(self, client, tokens, testnet):  # noqa: F811
        testnet("1.00", "0.95")
        body = (await _replay(client, await signup(client), "dao")).json()
        assert body["status"] == "awaiting_confirmation"
        assert D(body["price_move"]) < 0

    async def test_moves_report_the_real_change(self, client, tokens, testnet):  # noqa: F811
        testnet("8.00", "8.40")
        rows = (
            await client.get(
                "/api/v1/testnet/moves", headers=await signup(client), params={"hours": 6}
            )
        ).json()
        uni = next(row for row in rows if row["symbol"] == "UNI")
        assert D(uni["move"]) == D("0.05") and uni["hours"] == 6

    async def test_hours_are_bounded(self, client, tokens, testnet):  # noqa: F811
        testnet("1", "1")
        response = await _replay(client, await signup(client), "dao", hours=500)
        assert response.status_code == 422


class TestSeedTestnet:
    async def test_refused_outside_testnet(self):
        with pytest.raises(SystemExit):
            await seed_testnet()


def test_replay_dates_the_event_in_the_past():
    token = Token(symbol="ARB", name="Arbitrum")
    event = routes.scenario_event("dao", token, NOW, "testnet-replay", D("1.23"))
    assert event.reference_price == D("1.23")
    assert event.observed_at == NOW
    assert event.observed_at - timedelta(hours=1) < NOW
