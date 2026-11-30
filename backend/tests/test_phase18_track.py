"""The news bot's track record: which headlines are recorded, how prices are read, the report."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.api import bot as bot_api
from app.autotrader import jobs as bot_jobs
from app.autotrader.track import (
    MIN_RESULTS,
    Stats,
    price_from,
    record_new,
    resolve_open,
    stats,
    track_report,
    update_outcomes,
    verdict,
    wilson,
)
from app.core.security import create_token
from app.db.session import get_session
from app.intelligence.market_data import Candle, MarketDataError
from app.models import BotDecision, NewsArticle, NewsOutcome, RiskProfile, User
from app.news.analyzer import FALLBACK_MODEL
from app.services import jobs

NOW = datetime(2026, 11, 20, 12, 7, tzinfo=UTC)
FEE = D("0.00075")


def article(key: str, **fields) -> NewsArticle:
    values = {
        "dedupe_key": key,
        "source": "coindesk.com",
        "title": f"Headline {key}",
        "fetched_at": NOW,
        "published_at": NOW - timedelta(minutes=10),
        "coins": ["BTC"],
        "analyzed_at": NOW,
        "impact": 80,
        "direction": "long",
        "main_coin": "BTC",
        "analysis_model": "gemini-test",
    }
    values.update(fields)
    return NewsArticle(**values)


def candles(start: datetime, prices: list[float], step=timedelta(minutes=15)) -> list[Candle]:
    """One candle per price; each opens at that price."""
    return [
        Candle(
            time=start + step * index,
            open=D(str(price)),
            high=D(str(price)),
            low=D(str(price)),
            close=D(str(price)),
            volume=D(1),
        )
        for index, price in enumerate(prices)
    ]


class FakeMarket:
    def __init__(self, rows: dict[str, list[Candle]] | None = None, fail: bool = False):
        self.rows = rows or {}
        self.fail = fail
        self.asked: list[str] = []

    async def candles(self, symbol, timeframe, limit):
        self.asked.append(symbol)
        if self.fail:
            raise MarketDataError("down")
        return self.rows.get(symbol, [])


def path(start_price: float, hours: int, drift_per_candle: float) -> list[float]:
    count = hours * 4 + 1
    return [start_price + drift_per_candle * index for index in range(count)]


# --- which headlines are recorded ---------------------------------------------------------
class TestRecording:
    async def test_only_headlines_the_bot_could_trade(self, session):
        session.add_all(
            [
                article("ok"),
                article("rules", analysis_model=FALLBACK_MODEL),
                article("weak", impact=40),
                article("neutral", direction="neutral"),
                article("unknown-coin", main_coin="ZZZ"),
                article("no-coin", main_coin=None),
                article("stale", published_at=NOW - timedelta(hours=5)),
                article("untagged", main_coin="BNB", coins=["IBS"]),
                article("unanalysed", analyzed_at=None),
            ]
        )
        await session.commit()
        assert await record_new(session, NOW) == 1
        [row] = (await session.scalars(select(NewsOutcome))).all()
        assert row.title == "Headline ok"
        assert row.entry_at == NOW and row.status == "open" and row.entry_price is None

    async def test_each_headline_is_recorded_once(self, session):
        session.add(article("once"))
        await session.commit()
        assert await record_new(session, NOW) == 1
        assert await record_new(session, NOW + timedelta(minutes=15)) == 0

    async def test_the_record_outlives_the_article(self, session):
        row = article("gone")
        session.add(row)
        await session.commit()
        await record_new(session, NOW)
        await session.delete(row)
        await session.commit()
        [kept] = (await session.scalars(select(NewsOutcome))).all()
        assert kept.title == "Headline gone" and kept.symbol == "BTC"


# --- reading prices -----------------------------------------------------------------------
class TestPrices:
    def test_the_next_candle_open_never_an_earlier_one(self):
        rows = candles(datetime(2026, 11, 20, 12, 0, tzinfo=UTC), [100, 101, 102])
        # 12:07 falls inside the 12:00 candle; its open was before the news, so 12:15's is used.
        assert price_from(rows, NOW) == D(101)
        assert price_from(rows, datetime(2026, 11, 20, 12, 15, tzinfo=UTC)) == D(101)
        assert price_from(rows, datetime(2026, 11, 20, 13, 0, tzinfo=UTC)) is None

    async def test_prices_fill_in_as_they_become_known(self, session):
        session.add(article("fill"))
        await session.commit()
        await record_new(session, NOW)
        start = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
        market = FakeMarket({"BTC": candles(start, path(100, 30, 0.1))})

        await resolve_open(session, market, NOW + timedelta(minutes=30))
        [row] = (await session.scalars(select(NewsOutcome))).all()
        assert row.entry_price == D("100.1")  # the 12:15 open
        assert row.price_1h is None and row.status == "open"

        await resolve_open(session, market, NOW + timedelta(hours=5))
        await session.refresh(row)
        assert row.price_1h == D("100.5") and row.price_4h == D("101.7")
        assert row.price_24h is None and row.status == "open"

        await resolve_open(session, market, NOW + timedelta(hours=25))
        await session.refresh(row)
        assert row.price_24h == D("109.7") and row.status == "done"
        assert row.resolved_at == NOW + timedelta(hours=25)

    async def test_a_price_still_forming_waits(self, session):
        session.add(article("forming"))
        await session.commit()
        await record_new(session, NOW)
        start = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
        market = FakeMarket({"BTC": candles(start, [100])})  # only the 12:00 candle so far
        await resolve_open(session, market, NOW + timedelta(minutes=5))
        [row] = (await session.scalars(select(NewsOutcome))).all()
        assert row.entry_price is None and row.status == "open"

    async def test_a_market_outage_leaves_rows_open_then_gives_up(self, session):
        session.add(article("outage"))
        await session.commit()
        await record_new(session, NOW)
        await resolve_open(session, FakeMarket(fail=True), NOW + timedelta(hours=2))
        [row] = (await session.scalars(select(NewsOutcome))).all()
        assert row.status == "open"
        await resolve_open(session, FakeMarket(fail=True), NOW + timedelta(days=10))
        await session.refresh(row)
        assert row.status == "expired"

    async def test_one_request_per_coin(self, session):
        session.add_all([article("a"), article("b"), article("c", main_coin="ETH", coins=["ETH"])])
        await session.commit()
        market = FakeMarket()
        await update_outcomes(session, market, NOW + timedelta(hours=1))
        assert sorted(market.asked) == ["BTC", "ETH"]


# --- statistics ---------------------------------------------------------------------------
def outcome(direction: str, entry: float, after: float) -> NewsOutcome:
    return NewsOutcome(
        symbol="BTC",
        direction=direction,
        impact=80,
        title="t",
        source="s",
        entry_at=NOW,
        entry_price=D(str(entry)),
        price_1h=D(str(after)),
        price_4h=D(str(after)),
        price_24h=D(str(after)),
    )


class TestStats:
    def test_a_hit_must_beat_the_fees(self):
        fee = 0.0015
        rows = [
            (outcome("long", 100, 101), "long"),  # +1%: a hit
            (outcome("short", 100, 99), "short"),  # +1% for a short: a hit
            (outcome("long", 100, 100.1), "long"),  # right way, but +0.1% < fees: not a hit
            (outcome("long", 100, 98), "long"),  # wrong way
        ]
        result = stats(rows, "4h", fee)
        assert (result.count, result.hits) == (4, 2)
        assert result.hit_rate == pytest.approx(0.5)
        assert result.avg_return == pytest.approx((0.01 + 0.01 + 0.001 - 0.02) / 4 - fee)
        # "Always buy" on the same moments: +1%, -1%, +0.1%, -2%.
        assert result.always_long_return == pytest.approx((0.01 - 0.01 + 0.001 - 0.02) / 4 - fee)

    def test_rows_without_the_price_are_left_out(self):
        row = outcome("long", 100, 101)
        row.price_24h = None
        assert stats([(row, "long")], "24h", 0.0).count == 0
        assert stats([(row, "long")], "4h", 0.0).count == 1

    def test_wilson_is_wide_for_small_samples(self):
        low, high = wilson(3, 3)
        assert low < 0.5 < high == 1.0
        low, high = wilson(70, 100)
        assert 0.6 < low < 0.7 < high < 0.8
        assert wilson(0, 0) == (0.0, 1.0)


def summary(count: int, hits: int, avg: float, always_long: float) -> Stats:
    low, high = wilson(hits, count)
    return Stats(count, hits, hits / count if count else None, low, high, avg, always_long)


class TestVerdict:
    def test_waits_for_enough_results(self):
        level, text = verdict(summary(MIN_RESULTS - 1, MIN_RESULTS - 1, 0.02, 0.0), 70)
        assert level == "waiting"
        assert f"en az {MIN_RESULTS}" in text

    def test_a_good_looking_rate_inside_chance_is_no_edge(self):
        level, text = verdict(summary(20, 12, 0.004, 0.001), 70)
        assert level == "no_edge"
        assert "belirgin şekilde iyi değil" in text and "kazanç" in text

    def test_beating_the_market_is_required(self):
        # Clearly above half, but "always buy" did even better on the same moments.
        level, _ = verdict(summary(100, 70, 0.004, 0.006), 70)
        assert level == "no_edge"

    def test_edge_needs_a_rate_clearly_above_half_and_a_better_return(self):
        level, text = verdict(summary(100, 70, 0.006, 0.001), 70)
        assert level == "edge"
        assert "garanti etmez" in text

    def test_losses_are_named(self):
        _, text = verdict(summary(30, 10, -0.004, 0.0), 70)
        assert "zarar" in text


# --- the report and the API ---------------------------------------------------------------
async def add_user(session, min_impact: int = 70) -> str:
    user = User(email="track@example.com", password_hash="x")
    session.add(user)
    await session.flush()
    session.add(RiskProfile(user_id=user.id, min_news_impact=min_impact))
    await session.commit()
    return user.id


async def resolved(session, key: str, direction: str, entry: float, after: float, impact=80):
    row = article(key, direction=direction, impact=impact)
    session.add(row)
    await session.commit()
    session.add(
        NewsOutcome(
            article_id=row.id,
            symbol="BTC",
            direction=direction,
            impact=impact,
            title=row.title,
            source=row.source,
            entry_at=NOW,
            entry_price=D(str(entry)),
            price_1h=D(str(after)),
            price_4h=D(str(after)),
            price_24h=D(str(after)),
            status="done",
        )
    )
    await session.commit()
    return row


class TestReport:
    async def test_groups_follow_the_threshold_and_the_bot(self, session):
        user = await add_user(session, min_impact=70)
        strong = await resolved(session, "strong", "long", 100, 102, impact=85)
        weak = await resolved(session, "weak", "short", 100, 101, impact=55)
        skipped = await resolved(session, "skip", "long", 100, 97, impact=75)
        session.add_all(
            [
                BotDecision(
                    user_id=user, article_id=strong.id, symbol="BTC", direction="long",
                    status="executed",
                ),
                BotDecision(
                    user_id=user, article_id=skipped.id, symbol="BTC", direction="none",
                    status="skipped",
                ),
            ]
        )  # fmt: skip
        await session.commit()
        report = await track_report(session, user, 70, FEE)
        groups = {group.key: group.horizons["4h"] for group in report.groups}
        assert groups["threshold"].count == 2  # 85 and 75; the 55 is below the threshold
        assert groups["all"].count == 3
        assert (groups["traded"].count, groups["traded"].hits) == (1, 1)
        # The skipped headline said "long" and the price fell 3%: skipping was right.
        assert (groups["skipped"].count, groups["skipped"].hits) == (1, 0)
        assert report.verdict_level == "waiting"
        assert report.fee_round_trip == pytest.approx(0.0015)
        assert report.recorded == 3 and report.pending == 0
        assert {item.title for item in report.recent} == {
            strong.title,
            weak.title,
            skipped.title,
        }

    async def test_other_users_decisions_do_not_count(self, session):
        user = await add_user(session)
        other = User(email="other@example.com", password_hash="x")
        session.add(other)
        await session.flush()
        row = await resolved(session, "theirs", "long", 100, 102)
        session.add(
            BotDecision(
                user_id=other.id, article_id=row.id, symbol="BTC", direction="long",
                status="executed",
            )
        )  # fmt: skip
        await session.commit()
        report = await track_report(session, user, 70, FEE)
        traded = next(group for group in report.groups if group.key == "traded")
        assert traded.horizons["4h"].count == 0


@pytest.fixture
async def http(session_factory):
    app = FastAPI()
    app.include_router(bot_api.router)

    async def override():
        async with session_factory() as db_session:
            yield db_session

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


class TestApi:
    async def test_track_record_endpoint(self, http, session):
        user = await add_user(session)
        await resolved(session, "api", "long", 100, 102)
        response = await http.get(
            "/api/v1/bot/track-record", headers={"Authorization": f"Bearer {create_token(user)}"}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["min_impact"] == 70 and body["verdict_level"] == "waiting"
        assert [group["key"] for group in body["groups"]] == [
            "threshold",
            "all",
            "traded",
            "skipped",
        ]
        four = body["groups"][0]["horizons"]["4h"]
        assert four["count"] == 1 and four["hits"] == 1
        assert body["recent"][0]["moves"]["4h"] == pytest.approx(0.02)

    async def test_requires_login(self, http):
        assert (await http.get("/api/v1/bot/track-record")).status_code == 401


# --- wiring -------------------------------------------------------------------------------
async def test_the_job_needs_real_prices(session_factory, monkeypatch):
    monkeypatch.setattr(bot_jobs, "get_public_market", lambda: None)
    assert await bot_jobs.update_news_outcomes(session_factory) == 0


async def test_the_job_records_and_prices(session_factory, monkeypatch):
    async with session_factory() as session:
        session.add(article("job"))
        await session.commit()
    start = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(
        bot_jobs, "get_public_market", lambda: FakeMarket({"BTC": candles(start, path(100, 2, 1))})
    )
    later = NOW + timedelta(hours=2)
    changed = await bot_jobs.update_news_outcomes(session_factory, clock=lambda: later)
    assert changed == 2  # recorded, then priced
    async with session_factory() as session:
        [row] = (await session.scalars(select(NewsOutcome))).all()
    assert row.entry_price == D(101) and row.price_1h == D(105)


async def test_the_worker_runs_the_outcome_job(monkeypatch):
    import asyncio

    ran = []

    async def fake_tick(_factory):
        return None

    async def fake_outcomes(_factory):
        ran.append("outcomes")
        stop.set()
        return 0

    async def nothing(*_args, **_kwargs):
        return 0

    stop = asyncio.Event()
    monkeypatch.setattr(jobs, "run_tick", fake_tick)
    monkeypatch.setattr(jobs, "news_and_bot", nothing)
    monkeypatch.setattr(jobs, "daily_reports", nothing)
    monkeypatch.setattr(jobs, "daily_forecasts", nothing)
    monkeypatch.setattr(jobs, "poll_sources", nothing)
    monkeypatch.setattr(jobs, "update_news_outcomes", fake_outcomes)
    await asyncio.wait_for(jobs.inline_worker(None, stop), timeout=5)
    assert ran == ["outcomes"]
