"""Beginner sprint: more coins, batch prices, price alerts, DCA and daily forecasts."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.api import alerts as alerts_api
from app.api import outlook as outlook_api
from app.core.coins import COIN_BY_SYMBOL, COINS
from app.core.security import create_token
from app.db.session import get_session
from app.intelligence.dca import DcaError, buy_dates, simulate_dca
from app.intelligence.market_data import Candle, MarketDataError
from app.intelligence.outlook import NewsReading
from app.intelligence.public_market import PUBLIC_PAIRS, PublicMarketData, Ticker
from app.models import Forecast, PriceAlert, Token, User
from app.services import jobs
from app.services.alerts import (
    MAX_ACTIVE_ALERTS,
    alert_message,
    check_price_alerts,
    crossed,
    tr_price,
)
from app.services.outlook import clear_outlook_cache, ensure_major_coins, record_daily_forecasts
from app.trading.mock_exchange import MockExchange, reset_mock_exchanges

NOW = datetime(2026, 11, 24, 12, tzinfo=UTC)


def daily(closes: list[float], end: datetime = NOW) -> list[Candle]:
    first = end.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=len(closes) - 1)
    return [
        Candle(first + timedelta(days=i), D(str(c)), D(str(c)), D(str(c)), D(str(c)), D(1))
        for i, c in enumerate(closes)
    ]


class TickerMarket:
    def __init__(self, prices: dict[str, float], fail: bool = False) -> None:
        self.prices = prices
        self.fail = fail
        self.calls = 0

    async def tickers(self, symbols=None):
        self.calls += 1
        if self.fail:
            raise MarketDataError("down")
        return {s: Ticker(D(str(p)), 0.0) for s, p in self.prices.items()}


class RecordingNotifier:
    def __init__(self, delivered: int = 1, boom: bool = False) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.delivered = delivered
        self.boom = boom

    async def notify_user(self, session, user_id, event, message, data=None):
        if self.boom:
            raise RuntimeError("channel exploded")
        self.sent.append((user_id, event, message))
        return self.delivered


@pytest.fixture(autouse=True)
def _clean():
    clear_outlook_cache()
    reset_mock_exchanges()
    yield
    clear_outlook_cache()
    reset_mock_exchanges()


# --- coins and batch prices -------------------------------------------------------
class TestCoins:
    def test_fifteen_liquid_coins_without_the_demo_tokens(self):
        symbols = [coin.symbol for coin in COINS]
        assert len(symbols) == len(set(symbols)) == 15
        assert {"BTC", "ETH", "SOL", "XRP", "DOGE"} <= set(symbols)
        assert not {"ARB", "UNI", "AAVE", "LDO", "OP"} & set(symbols)
        assert set(PUBLIC_PAIRS) == set(symbols)

    def test_pairs_and_markets(self):
        btc = COIN_BY_SYMBOL["BTC"]
        assert (btc.binance_pair, btc.okx_pair, btc.market) == (
            "BTCUSDT",
            "BTC-USDT",
            "BTC/USDT:USDT",
        )

    @pytest.mark.parametrize(
        ("symbol", "step", "tick"),
        [
            ("BTC", "0.0001", "0.1"),
            ("ETH", "0.001", "0.01"),
            ("LINK", "1", "0.0001"),
            ("DOGE", "10", "0.00001"),
        ],
    )
    def test_order_steps_follow_price_size(self, symbol, step, tick):
        coin = COIN_BY_SYMBOL[symbol]
        assert (coin.amount_step, coin.price_tick) == (step, tick)

    def test_demo_exchange_lists_every_coin(self):
        exchange = MockExchange(exchange_id="bybit")
        for coin in COINS:
            assert coin.market in exchange.markets_config

    async def test_every_coin_becomes_a_token(self, session):
        assert await ensure_major_coins(session) == len(COINS)
        tokens = (await session.execute(select(Token))).scalars().all()
        assert {t.symbol for t in tokens} == {c.symbol for c in COINS}


class TestBatchTickers:
    async def test_one_binance_request_for_all_coins(self):
        seen: list[httpx.Request] = []

        def handler(request):
            seen.append(request)
            asked = json.loads(request.url.params["symbols"])
            return httpx.Response(
                200,
                json=[
                    {"symbol": pair, "lastPrice": "2.5", "priceChangePercent": "-3.5"}
                    for pair in asked
                ],
            )

        market = PublicMarketData("https://b.test", "https://o.test", httpx.MockTransport(handler))
        result = await market.tickers()
        assert len(seen) == 1 and seen[0].url.path == "/api/v3/ticker/24hr"
        assert set(result) == set(PUBLIC_PAIRS)
        assert result["BTC"].price == D("2.5") and result["BTC"].change_24h == pytest.approx(-0.035)
        await market.tickers()
        assert len(seen) == 1  # cached
        assert await market.last_price("ETH") == D("2.5")
        assert len(seen) == 1

    async def test_okx_fallback_computes_the_change(self):
        def handler(request):
            if request.url.host == "b.test":
                return httpx.Response(451)
            assert request.url.params["instType"] == "SPOT"
            data = [
                {"instId": "BTC-USDT", "last": "110", "open24h": "100"},
                {"instId": "PEPE-USDT", "last": "1", "open24h": "1"},
            ]
            return httpx.Response(200, json={"code": "0", "data": data})

        market = PublicMarketData("https://b.test", "https://o.test", httpx.MockTransport(handler))
        result = await market.tickers(["btc", "eth"])
        assert set(result) == {"BTC"}
        assert result["BTC"].change_24h == pytest.approx(0.1)

    async def test_both_down(self):
        market = PublicMarketData(
            "https://b.test", "https://o.test", httpx.MockTransport(lambda r: httpx.Response(500))
        )
        with pytest.raises(MarketDataError):
            await market.tickers()

    async def test_unknown_symbols_cost_nothing(self):
        market = PublicMarketData("https://b.test", "https://o.test")
        assert await market.tickers(["ARB", "NOPE"]) == {}

    async def test_lira_rate_is_readable_but_not_a_coin(self):
        def handler(request):
            assert request.url.params["symbol"] == "USDTTRY"
            return httpx.Response(200, json=[[1_700_000_000_000, "40", "40", "40", "40.5", "1", 0]])

        market = PublicMarketData("https://b.test", "https://o.test", httpx.MockTransport(handler))
        rows = await market.candles("USDTTRY", "1d", 1)
        assert rows[0].close == D("40.5")
        assert "USDTTRY" not in PUBLIC_PAIRS


# --- price alerts -----------------------------------------------------------------
@pytest.fixture
async def user(session):
    account = User(email="alarm@example.com", password_hash="x")
    session.add(account)
    await session.commit()
    return account


def alert(
    user_id: str, direction: str, price: str, symbol: str = "BTC", note: str = ""
) -> PriceAlert:
    return PriceAlert(
        user_id=user_id, symbol=symbol, direction=direction, price=D(price), note=note
    )


class TestAlertLogic:
    def test_turkish_price_format(self):
        assert tr_price(D("59078.5")) == "59.078,50 $"
        assert tr_price(D("0.05514")) == "0,05514 $"
        assert tr_price(D("1")) == "1,00 $"

    def test_crossing(self):
        above, below = alert("u", "above", "100"), alert("u", "below", "100")
        assert crossed(above, D(100)) and crossed(above, D(101)) and not crossed(above, D(99))
        assert crossed(below, D(100)) and crossed(below, D(99)) and not crossed(below, D(101))

    def test_message_reads_plainly(self):
        text = alert_message(alert("u", "below", "55000", note="almayı düşün"), D("54980"))
        assert (
            text == "BTC 55.000,00 $ altına indi. Şu anki fiyat: 54.980,00 $. Notunuz: almayı düşün"
        )

    async def test_fires_once_and_switches_off(self, session, user):
        session.add_all([alert(user.id, "below", "55000"), alert(user.id, "above", "70000")])
        await session.commit()
        notifier = RecordingNotifier(delivered=2)
        market = TickerMarket({"BTC": 54000})
        assert await check_price_alerts(session, market, notifier, now=NOW) == 1
        assert await check_price_alerts(session, market, notifier, now=NOW) == 0
        assert len(notifier.sent) == 1 and notifier.sent[0][1] == "price_alert"
        rows = (
            (await session.execute(select(PriceAlert).order_by(PriceAlert.price))).scalars().all()
        )
        fired, waiting = rows
        assert not fired.is_active and fired.triggered_price == D(54000) and fired.delivered == 2
        assert fired.triggered_at == NOW
        assert waiting.is_active and waiting.triggered_at is None

    async def test_a_broken_channel_still_records_the_alert(self, session, user):
        session.add(alert(user.id, "above", "1", symbol="DOGE"))
        await session.commit()
        await check_price_alerts(session, TickerMarket({"DOGE": 2}), RecordingNotifier(boom=True))
        row = await session.scalar(select(PriceAlert))
        assert not row.is_active and row.delivered == 0

    async def test_no_alerts_no_request(self, session):
        market = TickerMarket({"BTC": 1})
        assert await check_price_alerts(session, market, RecordingNotifier()) == 0
        assert market.calls == 0

    async def test_market_down_leaves_alerts_waiting(self, session, user):
        session.add(alert(user.id, "below", "999999"))
        await session.commit()
        assert (
            await check_price_alerts(session, TickerMarket({}, fail=True), RecordingNotifier()) == 0
        )
        assert (await session.scalar(select(PriceAlert))).is_active

    async def test_worker_tick_checks_alerts(self, session_factory, session, user, monkeypatch):
        session.add(alert(user.id, "above", "10", symbol="SOL"))
        await session.commit()
        notifier = RecordingNotifier()
        monkeypatch.setattr(jobs, "get_public_market", lambda: TickerMarket({"SOL": 11}))
        monkeypatch.setattr(jobs, "get_notifier", lambda: notifier)
        await jobs.run_tick(session_factory)
        assert len(notifier.sent) == 1


@pytest.fixture
async def http(session_factory):
    app = FastAPI()
    app.include_router(alerts_api.router)
    app.include_router(outlook_api.router)

    async def override():
        async with session_factory() as db_session:
            yield db_session

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


def auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_token(user.id)}"}


class TestAlertApi:
    async def test_create_list_delete(self, http, user):
        created = await http.post(
            "/api/v1/alerts",
            headers=auth(user),
            json={"symbol": "eth", "direction": "below", "price": "1500", "note": "  dip  "},
        )
        assert created.status_code == 201
        body = created.json()
        assert body["symbol"] == "ETH" and body["note"] == "dip" and body["is_active"]
        listed = (await http.get("/api/v1/alerts", headers=auth(user))).json()
        assert [a["id"] for a in listed] == [body["id"]]
        assert (
            await http.delete(f"/api/v1/alerts/{body['id']}", headers=auth(user))
        ).status_code == 204
        assert (await http.get("/api/v1/alerts", headers=auth(user))).json() == []

    async def test_requires_login(self, http):
        assert (await http.get("/api/v1/alerts")).status_code == 401

    @pytest.mark.parametrize(
        "payload",
        [
            {"symbol": "ARB", "direction": "above", "price": "1"},
            {"symbol": "BTC", "direction": "sideways", "price": "1"},
            {"symbol": "BTC", "direction": "above", "price": "0"},
            {"symbol": "BTC", "direction": "above", "price": "-5"},
            {"symbol": "BTC", "direction": "above", "price": "1", "note": "x" * 141},
        ],
    )
    async def test_validation(self, http, user, payload):
        response = await http.post("/api/v1/alerts", headers=auth(user), json=payload)
        assert response.status_code == 422

    async def test_active_alerts_are_capped(self, http, session, user):
        session.add_all([alert(user.id, "above", str(100 + i)) for i in range(MAX_ACTIVE_ALERTS)])
        await session.commit()
        response = await http.post(
            "/api/v1/alerts",
            headers=auth(user),
            json={"symbol": "BTC", "direction": "above", "price": "1"},
        )
        assert response.status_code == 422 and "En fazla" in response.json()["detail"]

    async def test_others_cannot_see_or_delete(self, http, session, user):
        other = User(email="other@example.com", password_hash="x")
        session.add(other)
        await session.commit()
        mine = alert(user.id, "above", "1")
        session.add(mine)
        await session.commit()
        assert (await http.get("/api/v1/alerts", headers=auth(other))).json() == []
        assert (
            await http.delete(f"/api/v1/alerts/{mine.id}", headers=auth(other))
        ).status_code == 404
        assert (await http.get("/api/v1/alerts", headers=auth(user))).json()[0]["id"] == mine.id


# --- regular buying ---------------------------------------------------------------
class TestDca:
    def test_monthly_dates_keep_the_day_and_clamp_short_months(self):
        dates = buy_dates(
            datetime(2026, 1, 31, tzinfo=UTC), datetime(2026, 5, 1, tzinfo=UTC), "month"
        )
        assert [d.date().isoformat() for d in dates] == [
            "2026-01-31",
            "2026-02-28",
            "2026-03-31",
            "2026-04-30",
        ]

    def test_weekly_dates(self):
        dates = buy_dates(
            datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 22, tzinfo=UTC), "week"
        )
        assert len(dates) == 4

    def test_dollar_math_on_known_prices(self):
        # Buys land 61, 31 and 0 days before today: at 100, 50 and 200.
        closes = [100.0] * 39 + [50.0] * 31 + [200.0]
        result = simulate_dca(daily(closes), D(100), "month", 2, "USD", now=NOW)
        assert result.buys == 3
        # Bought 1 coin at 100 and 2 coins at 50 and the last buy today at 200 (0.5 coin).
        assert result.invested == 300
        assert result.coins == pytest.approx(3.5)
        assert result.value == pytest.approx(700)
        assert result.profit_pct == pytest.approx(700 / 300 - 1)
        assert result.average_cost == pytest.approx(300 / 3.5)
        assert result.lump_sum_value == pytest.approx(300 / 100 * 200)
        assert result.worst_pct == pytest.approx(-0.25)  # 1.5 coins worth 75 after 150 invested
        assert result.usd_hold_value is None
        assert result.points[-1].value == pytest.approx(700)

    def test_lira_is_converted_each_day_and_compared_with_dollars(self):
        closes = [100.0] * 71
        rates = [30.0] * 39 + [40.0] * 32
        result = simulate_dca(daily(closes), D(3000), "month", 2, "TRY", fx=daily(rates), now=NOW)
        # 3000 TL bought $100 then $75 then $75: 2.5 coins, now worth 2.5 * 100 * 40 TL.
        assert result.invested == 9000
        assert result.coins == pytest.approx(2.5)
        assert result.value == pytest.approx(10_000)
        assert result.current_price == pytest.approx(4000)
        # The same lira simply kept as dollars is worth exactly the same here.
        assert result.usd_hold_value == pytest.approx(10_000)

    def test_start_moves_to_the_first_available_price(self):
        result = simulate_dca(daily([10.0] * 20), D(10), "week", 12, "USD", now=NOW)
        assert result.start == daily([10.0] * 20)[0].time
        assert result.buys == 3

    def test_points_are_capped(self):
        result = simulate_dca(daily([10.0] * 1000), D(1), "week", 32, "USD", now=NOW)
        assert len(result.points) <= 121

    @pytest.mark.parametrize(
        ("kwargs", "message"),
        [
            ({"amount": D(0)}, "positive"),
            ({"coin": []}, "history"),
            ({"currency": "TRY"}, "USDT/TRY"),
        ],
    )
    def test_bad_input(self, kwargs, message):
        args = {
            "coin": daily([1.0] * 10),
            "amount": D(1),
            "frequency": "month",
            "months": 1,
            "currency": "USD",
            "fx": None,
            "now": NOW,
        }
        args.update(kwargs)
        with pytest.raises(DcaError, match=message):
            simulate_dca(**args)


class FakeHistory:
    def __init__(self) -> None:
        self.asked: list[str] = []

    async def candles(self, symbol, timeframe, limit):
        self.asked.append(symbol)
        return daily([40.0] * 1000) if symbol == "USDTTRY" else daily([100.0] * 999 + [150.0])


class TestDcaApi:
    async def test_lira_by_default(self, http, user, monkeypatch):
        market = FakeHistory()
        monkeypatch.setattr(outlook_api, "get_public_market", lambda: market)
        response = await http.get(
            "/api/v1/outlook/btc/dca?amount=1000&months=12", headers=auth(user)
        )
        assert response.status_code == 200
        body = response.json()
        assert body["currency"] == "TRY" and body["frequency"] == "month"
        assert market.asked == ["BTC", "USDTTRY"]
        assert body["profit_pct"] > 0 and body["buys"] >= 12

    async def test_dollars_skip_the_rate(self, http, user, monkeypatch):
        market = FakeHistory()
        monkeypatch.setattr(outlook_api, "get_public_market", lambda: market)
        response = await http.get(
            "/api/v1/outlook/ETH/dca?currency=USD&frequency=week&months=3", headers=auth(user)
        )
        assert response.status_code == 200 and market.asked == ["ETH"]

    @pytest.mark.parametrize("query", ["amount=0", "months=40", "currency=EUR", "frequency=day"])
    async def test_validation(self, http, user, monkeypatch, query):
        monkeypatch.setattr(outlook_api, "get_public_market", FakeHistory)
        response = await http.get(f"/api/v1/outlook/BTC/dca?{query}", headers=auth(user))
        assert response.status_code == 422

    async def test_unknown_coin_and_disabled_data(self, http, user, monkeypatch):
        monkeypatch.setattr(outlook_api, "get_public_market", lambda: None)
        assert (await http.get("/api/v1/outlook/ARB/dca", headers=auth(user))).status_code == 404
        assert (await http.get("/api/v1/outlook/BTC/dca", headers=auth(user))).status_code == 503


# --- daily forecasts --------------------------------------------------------------
class DailyMarket:
    def __init__(self, broken: set[str] = frozenset()) -> None:
        self.broken = broken

    async def candles(self, symbol, timeframe, limit):
        if symbol in self.broken:
            raise MarketDataError("no data")
        import math
        import random

        rng = random.Random(symbol)
        closes = [100.0]
        for _ in range(399):
            closes.append(closes[-1] * math.exp(rng.gauss(0, 0.03)))
        return daily(closes)[-limit:]


class QuietReader:
    async def read(self, symbol, items):
        return NewsReading(score=0, summary="-", model="test")


class TestDailyForecasts:
    async def test_every_coin_gets_one_call_a_day(self, session):
        await ensure_major_coins(session)
        recorded = await record_daily_forecasts(
            session, DailyMarket(), None, QuietReader(), now=NOW
        )
        assert recorded == len(COINS)
        again = await record_daily_forecasts(session, DailyMarket(), None, QuietReader(), now=NOW)
        assert again == 0
        rows = (await session.execute(select(Forecast))).scalars().all()
        assert len(rows) == 2 * len(COINS)

    async def test_a_coin_without_data_does_not_stop_the_rest(self, session):
        await ensure_major_coins(session)
        market = DailyMarket(broken={"SUI"})
        recorded = await record_daily_forecasts(session, market, None, QuietReader(), now=NOW)
        assert recorded == len(COINS) - 1
        symbols = set((await session.execute(select(Forecast.symbol))).scalars())
        assert "SUI" not in symbols and "BTC" in symbols

    async def test_worker_skips_without_real_data(self, session_factory, monkeypatch):
        monkeypatch.setattr(jobs, "get_public_market", lambda: None)
        assert await jobs.daily_forecasts(session_factory) == 0


class RollingMarket(DailyMarket):
    async def tickers(self, symbols=None):
        return {"BTC": Ticker(D("123"), -0.042)}


class TestOutlookUsesTheRollingDayChange:
    async def test_page_and_cards_agree(self, http, session, user, monkeypatch):
        await ensure_major_coins(session)
        monkeypatch.setattr(outlook_api, "get_public_market", RollingMarket)
        monkeypatch.setattr(outlook_api, "get_news_feed", lambda: None)
        monkeypatch.setattr(outlook_api, "get_news_reader", QuietReader)
        body = (await http.get("/api/v1/outlook/BTC", headers=auth(user))).json()
        assert body["facts"]["change_24h"] == pytest.approx(-0.042)
