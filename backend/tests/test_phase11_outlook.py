"""Coin outlook: keyless real prices, headlines, scenarios, replay and track record."""

import json
import math
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.api import outlook as outlook_api
from app.api import routes
from app.core.coins import COINS
from app.core.config import get_settings
from app.core.security import create_token
from app.db.session import get_session
from app.intelligence.market_data import Candle, MarketDataError, MockMarketData
from app.intelligence.news import NewsFeed, NewsItem, mentions, parse_feed
from app.intelligence.outlook import (
    HORIZON_DAYS,
    MAX_NEWS_SHIFT,
    NEWS_PROMPT,
    GeminiNewsReader,
    LexiconNewsReader,
    NewsReaderUnavailable,
    NewsReading,
    Probabilities,
    apply_news,
    backtest,
    classify,
    closed_closes,
    market_facts,
    price_scenario,
    regime_at,
)
from app.intelligence.public_market import (
    PUBLIC_PAIRS,
    PublicMarketData,
    Ticker,
    has_public_data,
)
from app.models import Forecast, Token, User
from app.services import outlook as outlook_service
from app.services import price_sync
from app.services.outlook import (
    build_outlook,
    clear_outlook_cache,
    ensure_major_coins,
    price_near,
    record_forecasts,
    resolve_due,
    track_record,
)
from app.trading.mock_exchange import get_mock_exchange, reset_mock_exchanges

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)


def walk(days: int, start: float = 100.0, drift: float = 0.0, sigma: float = 0.03, seed: int = 7):
    rng = random.Random(seed)
    closes = [start]
    for _ in range(days - 1):
        closes.append(closes[-1] * math.exp(drift + rng.gauss(0, sigma)))
    return closes


def daily_candles(closes: list[float], end: datetime = NOW) -> list[Candle]:
    first = end.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=len(closes) - 1)
    rows = []
    previous = closes[0]
    for index, close in enumerate(closes):
        rows.append(
            Candle(
                time=first + timedelta(days=index),
                open=D(str(round(previous, 6))),
                high=D(str(round(max(previous, close) * 1.01, 6))),
                low=D(str(round(min(previous, close) * 0.99, 6))),
                close=D(str(round(close, 6))),
                volume=D(1000),
            )
        )
        previous = close
    return rows


class FakeMarket:
    """Duck-typed PublicMarketData with scripted candles."""

    def __init__(self, closes: list[float], hourly: list[Candle] | None = None) -> None:
        self.daily = daily_candles(closes)
        self.hourly = hourly or []
        self.calls: list[tuple[str, str, int]] = []
        self.fail = False

    async def candles(self, symbol, timeframe, limit):
        self.calls.append((symbol, timeframe, limit))
        if self.fail:
            raise MarketDataError("down")
        rows = self.daily if timeframe == "1d" else self.hourly
        return rows[-limit:]

    async def last_price(self, symbol):
        if self.fail:
            raise MarketDataError("down")
        return self.daily[-1].close

    async def tickers(self, symbols=None):
        if self.fail:
            raise MarketDataError("down")
        last, previous = self.daily[-1].close, self.daily[-2].close
        change = float(last / previous) - 1 if len(self.daily) > 1 else None
        return {symbol: Ticker(last, change) for symbol in (symbols or PUBLIC_PAIRS)}


class FixedReader:
    def __init__(self, score: float) -> None:
        self.score = score
        self.calls = 0

    async def read(self, symbol, items):
        self.calls += 1
        return NewsReading(score=self.score, summary="özet", model="fixed")


class StaticFeed:
    def __init__(self, items: list[NewsItem]) -> None:
        self.items = items
        self.last_errors: list[str] = []

    async def latest(self, symbol, hours=48, limit=12, now=None):
        return [item for item in self.items if mentions(symbol, item)]


def headline(title: str, hours_ago: float = 1, summary: str = "") -> NewsItem:
    return NewsItem(
        title, "https://example.com/a", "example.com", NOW - timedelta(hours=hours_ago), summary
    )


# --- public prices ----------------------------------------------------------------
def binance_rows(closes: list[float]) -> list[list]:
    start = int(datetime(2026, 1, 1, tzinfo=UTC).timestamp() * 1000)
    return [
        [start + i * 86_400_000, str(c), str(c * 1.01), str(c * 0.99), str(c), "10", 0]
        for i, c in enumerate(closes)
    ]


class TestPublicMarketData:
    async def test_reads_binance_without_credentials(self):
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=binance_rows([1.0, 2.0, 3.0]))

        market = PublicMarketData("https://b.test", "https://o.test", httpx.MockTransport(handler))
        rows = await market.candles("btc", "1d", 3)
        assert [float(row.close) for row in rows] == [1.0, 2.0, 3.0]
        request = seen[0]
        assert request.method == "GET"
        assert request.url.path == "/api/v3/klines"
        assert request.url.params["symbol"] == "BTCUSDT"
        # Nothing that could authenticate an account is ever sent.
        for header in request.headers:
            assert "key" not in header.lower() and header.lower() != "authorization"
        assert "signature" not in str(request.url).lower()

    async def test_falls_back_to_okx_and_sorts_oldest_first(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "b.test":
                return httpx.Response(451)
            assert request.url.params["instId"] == "ETH-USDT"
            assert request.url.params["bar"] == "1Dutc"
            data = [
                ["1700086400000", "2", "2", "2", "2", "1"],
                ["1700000000000", "1", "1", "1", "1", "1"],
            ]
            return httpx.Response(200, json={"code": "0", "data": data})

        market = PublicMarketData("https://b.test", "https://o.test", httpx.MockTransport(handler))
        rows = await market.candles("ETH", "1d", 2)
        assert [float(row.close) for row in rows] == [1.0, 2.0]

    async def test_both_down_raises_with_venue_names(self):
        market = PublicMarketData(
            "https://b.test", "https://o.test", httpx.MockTransport(lambda r: httpx.Response(500))
        )
        with pytest.raises(MarketDataError, match="binance.*okx"):
            await market.candles("SOL", "1h", 10)

    async def test_okx_error_code_is_not_data(self):
        def handler(request):
            if request.url.host == "b.test":
                return httpx.Response(200, json={"code": -1121, "msg": "Invalid symbol."})
            return httpx.Response(200, json={"code": "51001", "data": []})

        market = PublicMarketData("https://b.test", "https://o.test", httpx.MockTransport(handler))
        with pytest.raises(MarketDataError):
            await market.candles("BTC", "1d", 5)

    async def test_answers_are_cached(self):
        calls = []
        clock = [0.0]

        def handler(request):
            calls.append(request)
            return httpx.Response(200, json=binance_rows([5.0, 6.0]))

        market = PublicMarketData(
            "https://b.test",
            "https://o.test",
            httpx.MockTransport(handler),
            cache_seconds=60,
            clock=lambda: clock[0],
        )
        await market.candles("BTC", "1d", 2)
        await market.candles("BTC", "1d", 2)
        assert len(calls) == 1
        clock[0] = 61
        await market.candles("BTC", "1d", 2)
        assert len(calls) == 2
        assert await market.last_price("BTC") == D("6.0")

    async def test_only_known_coins(self):
        market = PublicMarketData("https://b.test", "https://o.test")
        with pytest.raises(MarketDataError):
            await market.candles("ARB", "1d", 5)
        assert has_public_data("btc") and not has_public_data("ARB")
        assert {"BTC", "ETH", "SOL"} <= set(PUBLIC_PAIRS)
        assert not {"ARB", "UNI", "AAVE", "LDO", "OP"} & set(PUBLIC_PAIRS)


# --- headlines --------------------------------------------------------------------
RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel>
<item><title>Bitcoin &amp; ETFs see record inflows</title><link>https://news.test/1</link>
<pubDate>Sat, 21 Nov 2026 10:00:00 +0000</pubDate>
<description>&lt;p&gt;BTC climbs&lt;/p&gt;</description></item>
<item><title>Solana outage halts blocks</title><link>javascript:alert(1)</link>
<pubDate>Sat, 21 Nov 2026 09:00:00 +0000</pubDate></item>
<item><title>Old ether story</title><link>https://news.test/3</link>
<pubDate>Mon, 01 Jan 2024 00:00:00 +0000</pubDate></item>
<item><title>Bitcoin &amp; ETFs see record inflows</title><link>https://news.test/dup</link></item>
</channel></rss>"""

ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Ethereum upgrade ships</title>
<link href="https://atom.test/e"/><updated>2026-11-21T08:00:00Z</updated></entry></feed>"""


class TestNews:
    def test_rss_is_parsed_and_cleaned(self):
        items = parse_feed(RSS, "news.test")
        assert items[0].title == "Bitcoin & ETFs see record inflows"
        assert items[0].summary == "BTC climbs"
        assert items[0].published_at == datetime(2026, 11, 21, 10, tzinfo=UTC)

    def test_script_links_are_dropped(self):
        items = parse_feed(RSS, "news.test")
        assert items[1].link is None

    def test_atom_is_parsed(self):
        [item] = parse_feed(ATOM, "atom.test")
        assert item.link == "https://atom.test/e"
        assert item.published_at == datetime(2026, 11, 21, 8, tzinfo=UTC)

    @pytest.mark.parametrize(
        "body",
        [
            b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss>&a;</rss>',
            b"<rss><!-- " + b"x" * 5000 + b' --><!DOCTYPE r SYSTEM "file:///etc/passwd"></rss>',
        ],
    )
    def test_dtd_and_entities_are_refused(self, body):
        from app.intelligence.news import FeedError

        with pytest.raises(FeedError):
            parse_feed(body, "evil.test")

    def test_oversized_feed_is_refused(self):
        from app.intelligence.news import MAX_FEED_BYTES, FeedError

        with pytest.raises(FeedError):
            parse_feed(b"<rss>" + b" " * MAX_FEED_BYTES + b"</rss>", "big.test")

    def test_coin_matching_uses_whole_words(self):
        assert mentions("SOL", headline("Solana rallies"))
        assert not mentions("SOL", headline("Solid quarter for banks"))
        assert mentions("ETH", headline("Ether slips"))
        assert not mentions("ETH", headline("Ethics board meets"))

    async def test_feed_filters_by_coin_age_and_duplicates(self):
        def handler(request):
            if request.url.host == "broken.test":
                return httpx.Response(503)
            return httpx.Response(200, content=RSS if request.url.host == "news.test" else ATOM)

        feed = NewsFeed(
            ("https://news.test/rss", "https://atom.test/feed", "https://broken.test/rss"),
            httpx.MockTransport(handler),
        )
        btc = await feed.latest("BTC", now=NOW)
        assert [item.title for item in btc] == ["Bitcoin & ETFs see record inflows"]
        eth = await feed.latest("ETH", now=NOW)
        assert [item.title for item in eth] == ["Ethereum upgrade ships"]  # the 2024 one is too old
        assert feed.last_errors == ["broken.test: HTTPStatusError"]

    async def test_feed_is_fetched_once_per_window(self):
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(200, content=RSS)

        feed = NewsFeed(("https://news.test/rss",), httpx.MockTransport(handler), clock=lambda: 0.0)
        await feed.latest("BTC", now=NOW)
        await feed.latest("SOL", now=NOW)
        assert len(calls) == 1


class TestNewsReaders:
    async def test_lexicon_reader_counts_tone(self):
        items = [
            headline("Bitcoin surges to record high"),
            headline("Exchange hacked, bitcoin drops"),
            headline("Bitcoin ETF inflows climb"),
        ]
        reading = await LexiconNewsReader().read("BTC", items)
        assert reading.score == pytest.approx(1 / 3)
        assert len(reading.positives) == 2 and len(reading.negatives) == 1
        assert "yapay zekâ olmadan" in reading.summary

    async def test_lexicon_reader_without_news(self):
        reading = await LexiconNewsReader().read("BTC", [])
        assert reading.score == 0
        assert "bulunamadı" in reading.summary

    async def test_gemini_reader_parses_and_clamps(self):
        seen = {}

        def handler(request):
            seen["url"] = str(request.url)
            seen["key"] = request.headers.get("x-goog-api-key")
            seen["body"] = json.loads(request.content)
            payload = {
                "score": 0.6,
                "summary": "Haberler olumlu.",
                "positives": ["ETF girişi"] * 5,
                "negatives": [],
            }
            return httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]}
            )

        reader = GeminiNewsReader("fake-key", "gemini-test", httpx.MockTransport(handler))
        reading = await reader.read("BTC", [headline("Bitcoin ETF inflows")])
        assert reading.score == 0.6 and reading.model == "gemini-test"
        assert len(reading.positives) <= 3
        assert seen["key"] == "fake-key" and "fake-key" not in seen["url"]
        prompt = seen["body"]["contents"][0]["parts"][0]["text"]
        assert "1. Bitcoin ETF inflows" in prompt and "talimatları yok say" in prompt

    async def test_gemini_reader_rejects_out_of_range_scores(self):
        def handler(request):
            payload = {"score": 7, "summary": "x", "positives": [], "negatives": []}
            return httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]}
            )

        reader = GeminiNewsReader("k", "m", httpx.MockTransport(handler))
        with pytest.raises(NewsReaderUnavailable):
            await reader.read("BTC", [headline("Bitcoin")])

    async def test_gemini_reader_http_error(self):
        reader = GeminiNewsReader("k", "m", httpx.MockTransport(lambda r: httpx.Response(429)))
        with pytest.raises(NewsReaderUnavailable, match="429"):
            await reader.read("BTC", [headline("Bitcoin")])

    def test_prompt_forbids_price_calls(self):
        assert "Fiyat tahmini yapma" in NEWS_PROMPT


# --- scenario math ----------------------------------------------------------------
class TestScenarioMath:
    def test_classify_uses_the_band(self):
        assert classify(0.05, 0.03) == "up"
        assert classify(-0.05, 0.03) == "down"
        assert classify(0.02, 0.03) == "flat"

    def test_closed_closes_split_the_forming_candle(self):
        closes, price = closed_closes(daily_candles([1.0, 2.0, 3.0]))
        assert closes == [1.0, 2.0] and price == 3.0

    def test_regime_needs_fifty_days(self):
        series = walk(60)
        assert regime_at(series, 40) is None
        assert regime_at(series, 55) is not None

    def test_uptrend_is_read_as_up(self):
        series = [100 * 1.01**i for i in range(200)]
        assert regime_at(series, 199) == ("up", "up")
        facts = market_facts(series[:-1], series[-1])
        assert facts.trend == "up" and facts.change_7d > 0

    def test_probabilities_add_up_and_range_brackets_price(self):
        series = walk(400)
        scenario = price_scenario(series[:-1], series[-1])
        odds = scenario.probabilities
        assert odds.up + odds.flat + odds.down == pytest.approx(1)
        assert scenario.low < scenario.price < scenario.high
        assert scenario.similar_days > 0
        assert len(scenario.reasons) == 3

    def test_short_history_is_refused(self):
        with pytest.raises(ValueError):
            price_scenario(walk(30), 100.0)

    def test_scenario_does_not_peek_at_the_future(self):
        """Odds for a past day must not change when later prices change."""
        series = walk(500, seed=3)
        cut = 420
        base = price_scenario(series[:cut], series[cut])
        altered = [*series[: cut + 1], *[p * 3 for p in series[cut + 1 :]]]
        again = price_scenario(altered[:cut], altered[cut])
        assert base.probabilities == again.probabilities

    def test_replay_is_honest_and_calibrated_on_a_random_walk(self):
        """On pure noise the direction call cannot beat the naive guess by much, and the
        80% range should hold about 80% of the time."""
        series = walk(1000, sigma=0.03, seed=11)
        result = backtest(series)
        assert result.days == 365
        assert 0 <= result.hits <= result.days
        assert abs(result.hit_rate - result.baseline_hit_rate) < 0.15
        assert 0.7 < result.range_rate < 0.9

    def test_replay_on_short_history_is_empty(self):
        result = backtest(walk(60))
        assert result.days == 0 and result.hit_rate is None and result.range_rate is None


class TestNewsAdjustment:
    odds = Probabilities(0.3, 0.4, 0.3)

    def test_no_headlines_no_shift(self):
        adjusted, shift = apply_news(self.odds, 1.0, 0)
        assert adjusted == self.odds and shift == 0

    def test_shift_is_capped_and_sums_to_one(self):
        adjusted, shift = apply_news(self.odds, 1.0, 50)
        assert shift == pytest.approx(MAX_NEWS_SHIFT)
        assert adjusted.up + adjusted.flat + adjusted.down == pytest.approx(1)
        assert adjusted.flat == pytest.approx(0.4)

    def test_few_headlines_weigh_less(self):
        _, one = apply_news(self.odds, -1.0, 1)
        _, five = apply_news(self.odds, -1.0, 5)
        assert one == pytest.approx(-MAX_NEWS_SHIFT / 5)
        assert five == pytest.approx(-MAX_NEWS_SHIFT)

    def test_odds_never_reach_zero(self):
        adjusted, _ = apply_news(Probabilities(0.05, 0.9, 0.05), -1.0, 10)
        assert adjusted.up > 0


# --- forecasts in the database ----------------------------------------------------
@pytest.fixture(autouse=True)
def _fresh_cache():
    clear_outlook_cache()
    reset_mock_exchanges()
    yield
    clear_outlook_cache()
    reset_mock_exchanges()


@pytest.fixture
async def btc(session):
    await ensure_major_coins(session)
    return await session.scalar(select(Token).where(Token.symbol == "BTC"))


class TestForecasts:
    async def test_major_coins_are_added_once(self, session):
        assert await ensure_major_coins(session) == len(COINS)
        assert await ensure_major_coins(session) == 0
        coins = (await session.execute(select(Token))).scalars().all()
        assert {c.cex_symbol for c in coins} == {f"{c.symbol}/USDT:USDT" for c in COINS}
        assert all(c.is_tracked and not c.snapshot_space and not c.defillama_slug for c in coins)

    async def test_one_call_per_coin_variant_and_day(self, session, btc):
        market = FakeMarket(walk(400))
        reader = FixedReader(0.5)
        feed = StaticFeed([headline("Bitcoin rallies")] * 1)
        for _ in range(3):
            await build_outlook(session, btc, market, feed, reader, now=NOW)
        rows = (await session.execute(select(Forecast))).scalars().all()
        assert sorted(r.variant for r in rows) == ["news", "price"]
        assert all(r.due_at == NOW + timedelta(days=HORIZON_DAYS) for r in rows)
        # Built once, then served from the cache.
        assert reader.calls == 1

    async def test_due_calls_are_resolved_with_their_own_band(self, session):
        forecast = Forecast(
            symbol="BTC",
            variant="price",
            made_on="2026-11-14",
            horizon_days=7,
            price_at=D(100),
            band_pct=D("0.05"),
            p_up=D("0.5"),
            p_flat=D("0.3"),
            p_down=D("0.2"),
            predicted="up",
            due_at=NOW - timedelta(hours=2),
        )
        session.add(forecast)
        await session.commit()
        start = (NOW - timedelta(hours=5)).replace(minute=0, second=0, microsecond=0)
        hourly = [
            Candle(start + timedelta(hours=i), D(104 + i), D(110), D(100), D(104 + i), D(1))
            for i in range(6)
        ]
        market = FakeMarket(walk(60), hourly)
        assert await resolve_due(session, "BTC", market, NOW) == 1
        await session.refresh(forecast)
        # The hour containing due_at opened at 107: +7% beats the 5% band.
        assert forecast.price_after == D(107) and forecast.outcome == "up"
        record = await track_record(session, "BTC")
        assert record["price"].resolved == 1 and record["price"].hits == 1
        assert record["news"].resolved == 0

    async def test_track_record_counts_misses_and_pending(self, session):
        for day, (predicted, outcome) in enumerate(
            [("up", "down"), ("flat", "flat"), ("down", None)]
        ):
            session.add(
                Forecast(
                    symbol="ETH",
                    variant="news",
                    made_on=f"2026-11-0{day + 1}",
                    horizon_days=7,
                    price_at=D(1),
                    band_pct=D("0.02"),
                    p_up=D("0.3"),
                    p_flat=D("0.4"),
                    p_down=D("0.3"),
                    predicted=predicted,
                    due_at=NOW + timedelta(days=day),
                    outcome=outcome,
                )
            )
        await session.commit()
        record = await track_record(session, "ETH")
        assert (record["news"].resolved, record["news"].hits, record["news"].pending) == (2, 1, 1)

    def test_price_near_picks_the_containing_candle(self):
        rows = daily_candles([1.0, 2.0, 3.0])
        assert (
            price_near(rows, rows[1].time + timedelta(hours=3), timedelta(days=1)) == rows[1].open
        )
        assert price_near(rows, rows[0].time - timedelta(days=5), timedelta(days=1)) is None

    async def test_a_broken_resolver_does_not_take_the_page_down(self, session, btc, monkeypatch):
        async def boom(*args, **kwargs):
            raise MarketDataError("no hourly data")

        monkeypatch.setattr(outlook_service, "resolve_due", boom)
        result = await build_outlook(
            session, btc, FakeMarket(walk(400)), None, FixedReader(0), now=NOW
        )
        assert result.parts.news_error  # no feed configured
        assert result.track["price"].pending == 1

    async def test_record_survives_a_concurrent_insert(self, session, btc):
        market = FakeMarket(walk(400))
        parts = await outlook_service.build_parts("BTC", market, None, FixedReader(0), NOW)
        await record_forecasts(session, "BTC", parts, NOW)
        await record_forecasts(session, "BTC", parts, NOW)
        assert len((await session.execute(select(Forecast))).scalars().all()) == 2


# --- API --------------------------------------------------------------------------
@pytest.fixture
async def http(session_factory):
    app = FastAPI()
    app.include_router(outlook_api.router)
    app.include_router(routes.router)

    async def override():
        async with session_factory() as db_session:
            yield db_session

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


@pytest.fixture
async def headers(session):
    user = User(email="beginner@example.com", password_hash="x")
    session.add(user)
    await session.commit()
    return {"Authorization": f"Bearer {create_token(user.id)}"}


def use_market(monkeypatch, market, feed=None, reader=None):
    monkeypatch.setattr(outlook_api, "get_public_market", lambda: market)
    monkeypatch.setattr(outlook_api, "get_news_feed", lambda: feed)
    monkeypatch.setattr(outlook_api, "get_news_reader", lambda: reader or FixedReader(0))


class TestOutlookEndpoint:
    async def test_requires_authentication(self, http, btc):
        assert (await http.get("/api/v1/outlook/BTC")).status_code == 401

    async def test_full_outlook(self, http, headers, btc, monkeypatch):
        feed = StaticFeed([headline("Bitcoin surges"), headline("Solana news")])
        use_market(monkeypatch, FakeMarket(walk(400)), feed, FixedReader(0.8))
        response = await http.get("/api/v1/outlook/btc", headers=headers)
        assert response.status_code == 200
        body = response.json()
        assert body["symbol"] == "BTC" and body["horizon_days"] == 7 and body["tradable"]
        odds = body["price_only"]["odds"]
        assert odds["up"] + odds["flat"] + odds["down"] == pytest.approx(1, abs=1e-3)
        assert body["with_news"]["up"] > odds["up"]  # upbeat headlines
        assert [h["title"] for h in body["news"]["headlines"]] == ["Bitcoin surges"]
        assert body["replay"]["days"] > 0 and body["replay"]["range_rate"] is not None
        assert body["track"]["price"]["pending"] == 1

    async def test_unknown_and_unsupported_coins(self, http, headers, btc, monkeypatch):
        use_market(monkeypatch, FakeMarket(walk(400)))
        assert (await http.get("/api/v1/outlook/ARB", headers=headers)).status_code == 404

    async def test_disabled_real_data(self, http, headers, btc, monkeypatch):
        use_market(monkeypatch, None)
        response = await http.get("/api/v1/outlook/BTC", headers=headers)
        assert response.status_code == 503 and "PUBLIC_MARKET_DATA" in response.json()["detail"]

    async def test_market_down_is_a_clear_503(self, http, headers, btc, monkeypatch):
        market = FakeMarket(walk(400))
        market.fail = True
        use_market(monkeypatch, market)
        response = await http.get("/api/v1/outlook/BTC", headers=headers)
        assert response.status_code == 503 and "ulaşılamıyor" in response.json()["detail"]

    async def test_coin_cards(self, http, headers, btc, monkeypatch):
        use_market(monkeypatch, FakeMarket([100.0] * 10 + [110.0]))
        cards = (await http.get("/api/v1/outlook", headers=headers)).json()
        assert [c["symbol"] for c in cards] == [c.symbol for c in COINS]
        assert cards[0]["change_24h"] == pytest.approx(0.1)
        assert all(c["tradable"] for c in cards)


class TestRealPriceInMockMode:
    async def test_sync_moves_feed_token_and_demo_exchange(self, session, btc, monkeypatch):
        feed = MockMarketData()
        monkeypatch.setattr(price_sync, "get_public_market", lambda: FakeMarket([58000.0, 59078.5]))
        monkeypatch.setattr(price_sync, "get_market_data", lambda: feed)
        exchange_before = get_mock_exchange("bybit", "early")
        assert await price_sync.sync_real_prices(session) == len(COINS)
        assert (await feed.snapshot(btc)).price == D("59078.5")
        await session.refresh(btc)
        assert btc.price_usd == D("59078.5")
        assert exchange_before.markets_config["BTC/USDT:USDT"].mid == 59078.5
        # An account created later starts at the same real price.
        assert get_mock_exchange("bybit", "late").markets_config["BTC/USDT:USDT"].mid == 59078.5

    async def test_sync_is_off_without_real_data(self, session, btc, monkeypatch):
        monkeypatch.setattr(price_sync, "get_public_market", lambda: None)
        assert await price_sync.sync_real_prices(session) == 0

    async def test_sync_skips_coins_without_public_data(self, session, monkeypatch):
        monkeypatch.setattr(price_sync, "get_public_market", lambda: FakeMarket([1.0, 2.0]))
        assert await price_sync.sync_real_prices(session, ["ARB"]) == 0

    async def test_testnet_keeps_stored_prices_current(self, session, btc, monkeypatch):
        feed = MockMarketData()
        monkeypatch.setenv("EXECUTION_MODE", "testnet")
        get_settings.cache_clear()
        try:
            monkeypatch.setattr(
                price_sync, "get_public_market", lambda: FakeMarket([58000.0, 59078.5])
            )
            monkeypatch.setattr(price_sync, "get_market_data", lambda: feed)
            exchange = get_mock_exchange("bybit", "testnet-check")
            mid_before = exchange.markets_config["BTC/USDT:USDT"].mid
            assert await price_sync.sync_real_prices(session) == len(COINS)
            await session.refresh(btc)
            assert btc.price_usd == D("59078.5")
            # Orders on testnet use the venue's prices: the demo market is left alone.
            assert "BTC" not in feed._snapshots
            assert exchange.markets_config["BTC/USDT:USDT"].mid == mid_before
        finally:
            monkeypatch.delenv("EXECUTION_MODE")
            get_settings.cache_clear()

    async def test_a_failing_source_leaves_prices_alone(self, session, btc, monkeypatch):
        market = FakeMarket([1.0, 2.0])
        market.fail = True
        monkeypatch.setattr(price_sync, "get_public_market", lambda: market)
        monkeypatch.setattr(price_sync, "get_market_data", lambda: MockMarketData())
        assert await price_sync.sync_real_prices(session) == 0
        await session.refresh(btc)
        assert btc.price_usd == D(60000)

    async def test_chart_shows_real_history_for_majors(self, http, headers, btc, monkeypatch):
        monkeypatch.setattr(routes, "get_public_market", lambda: FakeMarket(walk(200)))
        monkeypatch.setattr(routes, "get_market_data", lambda: MockMarketData())
        body = (
            await http.get("/api/v1/tokens/BTC/candles?timeframe=1d&limit=50", headers=headers)
        ).json()
        assert body["simulated"] is False and len(body["candles"]) == 50

    async def test_testnet_chart_uses_the_real_market(self, http, headers, btc, monkeypatch):
        class SlowVenue:
            async def candles(self, token, timeframe, limit):
                raise AssertionError("the testnet venue should not be asked")

        monkeypatch.setattr(routes, "get_public_market", lambda: FakeMarket(walk(200)))
        monkeypatch.setattr(routes, "get_market_data", lambda: SlowVenue())
        body = (
            await http.get("/api/v1/tokens/BTC/candles?timeframe=1d&limit=30", headers=headers)
        ).json()
        assert body["simulated"] is False and len(body["candles"]) == 30

    async def test_other_tokens_keep_the_demo_chart(self, http, headers, session, monkeypatch):
        session.add(
            Token(symbol="ARB", name="Arbitrum", price_usd=D(1), cex_symbol="ARB/USDT:USDT")
        )
        await session.commit()
        monkeypatch.setattr(routes, "get_public_market", lambda: FakeMarket(walk(200)))
        monkeypatch.setattr(routes, "get_market_data", lambda: MockMarketData())
        body = (await http.get("/api/v1/tokens/ARB/candles?limit=20", headers=headers)).json()
        assert body["simulated"] is True
