"""What going public asked for: account control, honest bot status and safer edges."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import httpx
import pytest
from sqlalchemy import func, select

from app.api.deps import SlidingWindowLimiter
from app.autotrader.activity import bot_activity
from app.core.crypto import fingerprint
from app.core.security import weak_password
from app.models import AuditLog, NewsArticle, Position, RiskProfile, Token, TradeOrder, User
from app.models.trading import UserExchangeKey
from app.news.analyzer import FALLBACK_MODEL, GeminiAnalyzer, NewsAnalyzer
from app.news.sources import MAX_BACKOFF, RssSource, SourceRegistry, backoff
from app.trading.mock_exchange import MockPosition, get_mock_exchange
from tests.test_phase5_platform import (  # noqa: F401
    API_KEY,
    PASSWORD,
    clean_runtime,
    client,
    signup,
    tokens,
    trader,
)
from tests.test_phase9_manual_trading import manual
from tests.test_phase14_news import article, rss

NEW_PASSWORD = "quiet-lantern-over-water"
ARB = "ARB/USDT:USDT"


def _venue():
    return get_mock_exchange("bybit", fingerprint(API_KEY))


# --- account ------------------------------------------------------------------------------
class TestPasswords:
    @pytest.mark.parametrize(
        "password",
        ["1234567890", "0987654321", "aaaaaaaaaa", "abcdefghij", "password123", "parola2026",
         "ababababab", "short"],
    )
    def test_obvious_ones_are_refused(self, password):
        assert weak_password(password)

    @pytest.mark.parametrize("password", ["correct-horse-battery", "k7Vq!2mZpw", "mavi kuş uçtu 9"])
    def test_reasonable_ones_pass(self, password):
        assert weak_password(password, "someone@example.com") is None

    def test_own_name_is_refused(self):
        assert weak_password("mertcan-2026-xy", "mertcan@example.com")

    async def test_register_explains_a_weak_password(self, client):  # noqa: F811
        response = await client.post(
            "/api/v1/auth/register", json={"email": "a@example.com", "password": "1234567890"}
        )
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "weak_password"

    async def test_an_old_weak_password_can_still_sign_in(self, client, session):  # noqa: F811
        from app.core.security import hash_password

        session.add(User(email="old@example.com", password_hash=hash_password("1234567890")))
        await session.commit()
        response = await client.post(
            "/api/v1/auth/login", json={"email": "old@example.com", "password": "1234567890"}
        )
        assert response.status_code == 200

    async def test_change_signs_out_other_sessions(self, client):  # noqa: F811
        old = await signup(client)
        wrong = await client.post(
            "/api/v1/auth/password",
            headers=old,
            json={"current_password": "not-the-password", "new_password": NEW_PASSWORD},
        )
        assert wrong.status_code == 403
        response = await client.post(
            "/api/v1/auth/password",
            headers=old,
            json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        )
        assert response.status_code == 200, response.text
        new = {"Authorization": f"Bearer {response.json()['access_token']}"}
        assert (await client.get("/api/v1/auth/me", headers=old)).status_code == 401
        assert (await client.get("/api/v1/auth/me", headers=new)).status_code == 200
        login = {"email": "trader@example.com"}
        assert (
            await client.post("/api/v1/auth/login", json=login | {"password": PASSWORD})
        ).status_code == 401
        assert (
            await client.post("/api/v1/auth/login", json=login | {"password": NEW_PASSWORD})
        ).status_code == 200

    async def test_guessing_one_account_is_stopped(self, client):  # noqa: F811
        from app.api.deps import login_limiter

        await signup(client)
        body = {"email": "trader@example.com", "password": "wrong-password"}
        for _ in range(10):
            login_limiter.reset()  # as if every guess came from another address
            assert (await client.post("/api/v1/auth/login", json=body)).status_code == 401
        login_limiter.reset()
        blocked = await client.post("/api/v1/auth/login", json=body | {"password": PASSWORD})
        assert blocked.status_code == 429

    def test_full_does_not_count_and_expires(self):
        limiter = SlidingWindowLimiter(limit=1, window_seconds=10)
        assert not limiter.full("a", now=0)
        limiter.allow("a", now=0)
        assert limiter.full("a", now=5) and not limiter.full("a", now=11)

    async def test_rejected_secrets_are_not_echoed(self, client):  # noqa: F811
        response = await client.post(
            "/api/v1/auth/login", json={"email": "a@example.com", "password": "tiny-pw"}
        )
        assert response.status_code == 422
        assert "tiny-pw" not in response.text


class TestDeleteAccount:
    async def _delete(self, http, headers, password=PASSWORD):
        return await http.post(
            "/api/v1/auth/delete-account", headers=headers, json={"password": password}
        )

    async def test_needs_the_password(self, client):  # noqa: F811
        headers = await signup(client)
        assert (await self._delete(client, headers, "wrong-password")).status_code == 403
        assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200

    async def test_refused_while_a_trade_is_open(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        assert (await manual(client, headers)).json()["status"] == "filled"
        response = await self._delete(client, headers)
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "open_trades"
        key_id = (await client.get("/api/v1/exchange-keys", headers=headers)).json()[0]["id"]
        kept = await client.delete(f"/api/v1/exchange-keys/{key_id}", headers=headers)
        assert kept.status_code == 409

    async def test_removes_everything_of_that_user_only(self, client, tokens, session):  # noqa: F811
        other = await signup(client, "a@example.com")
        headers = await trader(client)
        opened = (await manual(client, headers)).json()["position"]["id"]
        closed = await client.post(f"/api/v1/trades/positions/{opened}/close", headers=headers)
        assert closed.status_code == 200, closed.text
        assert (await self._delete(client, headers)).status_code == 204
        assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
        assert (await client.get("/api/v1/auth/me", headers=other)).status_code == 200
        for model in (Position, TradeOrder, UserExchangeKey, AuditLog):
            assert await session.scalar(select(func.count()).select_from(model)) == 0, model
        assert await session.scalar(select(func.count()).select_from(User)) == 1


# --- positions the app did not open ---------------------------------------------------------
class TestVenuePositions:
    async def _setup(self, http):
        headers = await trader(http)
        key_id = (await http.get("/api/v1/exchange-keys", headers=headers)).json()[0]["id"]
        return headers, key_id

    async def test_no_entry_on_top_of_a_foreign_position(self, client, tokens):  # noqa: F811
        headers, _ = await self._setup(client)
        _venue().positions[ARB] = MockPosition(ARB, "short", D(500), D(1))
        for extra in ({}, {"limit_price": "0.9"}):
            body = (await manual(client, headers, **extra)).json()
            assert (body["status"], body["reason"]) == ("rejected", "venue_position_exists")
        assert _venue().positions[ARB].contracts == D(500)

    async def test_it_is_marked_and_can_be_closed(self, client, tokens):  # noqa: F811
        headers, key_id = await self._setup(client)
        _venue().positions[ARB] = MockPosition(ARB, "short", D(500), D(1))
        account = await client.get(f"/api/v1/exchange-keys/{key_id}/account", headers=headers)
        assert [p["tracked"] for p in account.json()["positions"]] == [False]
        url = f"/api/v1/exchange-keys/{key_id}/positions/close"
        assert (await client.post(url, headers=headers, json={"symbol": ARB})).status_code == 204
        assert ARB not in _venue().positions
        assert (await client.post(url, headers=headers, json={"symbol": ARB})).status_code == 404

    async def test_the_apps_own_trade_is_not_closed_this_way(self, client, tokens):  # noqa: F811
        headers, key_id = await self._setup(client)
        assert (await manual(client, headers)).json()["status"] == "filled"
        response = await client.post(
            f"/api/v1/exchange-keys/{key_id}/positions/close", headers=headers, json={"symbol": ARB}
        )
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "position_tracked"

    async def test_another_users_key_is_hidden(self, client, tokens):  # noqa: F811
        _, key_id = await self._setup(client)
        stranger = await signup(client, "a@example.com")
        response = await client.post(
            f"/api/v1/exchange-keys/{key_id}/positions/close",
            headers=stranger,
            json={"symbol": ARB},
        )
        assert response.status_code == 404

    async def test_kill_switch_also_turns_the_news_bot_off(self, client, tokens, session):  # noqa: F811
        headers, _ = await self._setup(client)
        profile = await session.scalar(select(RiskProfile))
        profile.news_trading_enabled = True
        await session.commit()
        url = "/api/v1/risk/kill-switch"
        await client.post(url, headers=headers, json={"active": True})
        await client.post(url, headers=headers, json={"active": False})
        settings = (await client.get("/api/v1/bot/settings", headers=headers)).json()
        assert settings["news_trading_enabled"] is False


# --- bot activity ----------------------------------------------------------------------------
class TestActivity:
    async def test_each_gate_narrows_the_count(self, session, client):  # noqa: F811
        await signup(client)
        profile = await session.scalar(select(RiskProfile))
        now = datetime.now(UTC)
        session.add(Token(symbol="BTC", name="Bitcoin", cex_symbol="BTC/USDT:USDT"))

        def row(n, **kw):
            base = {
                "title": f"n{n}", "fetched_at": now, "published_at": now - timedelta(minutes=5),
                "analyzed_at": now, "analysis_model": "gemini-test", "impact": 80,
                "direction": "long", "main_coin": "BTC", "coins": ["BTC"],
            }
            return article(**(base | kw))

        session.add_all(
            [
                row(1),
                row(2, impact=65),
                row(3, main_coin="XYZ", coins=["XYZ"]),
                row(4, direction="neutral"),
                row(5, published_at=now - timedelta(hours=5)),
                row(6, analysis_model=FALLBACK_MODEL),
                row(7, analyzed_at=None, impact=None),
                row(8, fetched_at=now - timedelta(hours=30)),
            ]
        )
        await session.commit()
        activity = await bot_activity(session, profile, now)
        assert (
            activity.collected, activity.read_by_ai, activity.fresh, activity.directional,
            activity.tradable, activity.above_threshold,
        ) == (7, 5, 4, 3, 2, 1)
        assert activity.best_impact == 80

    async def test_endpoint(self, client):  # noqa: F811
        headers = await signup(client)
        body = (await client.get("/api/v1/bot/activity", headers=headers)).json()
        assert body["collected"] == 0 and body["best_impact"] is None
        assert (await client.get("/api/v1/bot/activity")).status_code == 401


# --- news: outages and refusals ----------------------------------------------------------------
class TestSecondLook:
    async def test_keyword_readings_are_redone_when_gemini_returns(self, session):
        now = datetime.now(UTC)
        session.add_all(
            [
                article(title="Bitcoin ETF approved", coins=["BTC"], fetched_at=now,
                        published_at=now - timedelta(minutes=20)),
                article(title="Old Bitcoin story", coins=["BTC"], fetched_at=now,
                        published_at=now - timedelta(hours=6)),
            ]
        )
        await session.commit()
        up = False

        def handler(_request: httpx.Request) -> httpx.Response:
            if not up:
                return httpx.Response(503)
            items = [{"index": 1, "impact": 90, "direction": "long", "main_coin": "BTC",
                      "summary_tr": "Onaylandı."}]
            text = json.dumps({"items": items})
            return httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]}
            )

        gemini = GeminiAnalyzer("k", "gemini-test", transport=httpx.MockTransport(handler))
        analyzer = NewsAnalyzer(gemini)
        await analyzer.analyze_pending(session)
        rows = {r.title: r for r in (await session.scalars(select(NewsArticle))).all()}
        assert {r.analysis_model for r in rows.values()} == {FALLBACK_MODEL}
        first_read = rows["Bitcoin ETF approved"].analyzed_at
        # Still down: the reading and its time stay, so nothing looks newly analysed.
        await analyzer.analyze_pending(session)
        assert rows["Bitcoin ETF approved"].analyzed_at == first_read
        up = True
        assert await analyzer.analyze_pending(session) == 1
        assert rows["Bitcoin ETF approved"].analysis_model == "gemini-test"
        assert rows["Bitcoin ETF approved"].impact == 90
        assert rows["Bitcoin ETF approved"].analyzed_at > first_read
        assert rows["Old Bitcoin story"].analysis_model == FALLBACK_MODEL


class TestBackoff:
    def _error(self, code, headers=None):
        request = httpx.Request("GET", "https://a.com")
        response = httpx.Response(code, headers=headers, request=request)
        return httpx.HTTPStatusError("x", request=request, response=response)

    def test_lengths(self):
        now = datetime(2026, 1, 1, tzinfo=UTC)
        assert backoff(httpx.ConnectTimeout("x"), 1, now) == timedelta(minutes=1)
        assert backoff(httpx.ConnectTimeout("x"), 3, now) == timedelta(minutes=4)
        assert backoff(self._error(429), 1, now) == timedelta(minutes=15)
        assert backoff(self._error(429, {"retry-after": "3600"}), 1, now) == timedelta(hours=1)
        assert backoff(self._error(429), 50, now) == MAX_BACKOFF

    async def test_a_refusing_source_is_left_alone_then_retried(self):
        calls, clock = [], [datetime(2026, 1, 1, tzinfo=UTC)]
        allow = False

        def handler(_request: httpx.Request) -> httpx.Response:
            calls.append(1)
            if not allow:
                return httpx.Response(429)
            return httpx.Response(200, content=rss(("BTC up", clock[0], "https://a.com/1")))

        registry = SourceRegistry(
            [RssSource("https://a.com/feed")],
            transport=httpx.MockTransport(handler),
            clock=lambda: clock[0],
        )
        await registry.fetch_all()
        await registry.fetch_all()
        assert len(calls) == 1 and registry.health["a.com"].last_error == "HTTP 429"
        clock[0] += timedelta(minutes=16)
        allow = True
        assert len(await registry.fetch_all()) == 1
        assert registry.health["a.com"].retry_at is None and registry.health["a.com"].failures == 0


# --- one process runs the jobs ------------------------------------------------------------------
def test_the_celery_worker_stays_idle_while_the_api_runs_the_jobs(monkeypatch):
    from app import worker
    from app.core.config import ExecutionMode, get_settings

    ran = []
    monkeypatch.setattr(worker, "_run", lambda job: ran.append(job) or 0)
    settings = get_settings().model_copy(
        update={"execution_mode": ExecutionMode.TESTNET, "run_inline_worker": True}
    )
    monkeypatch.setattr(worker, "get_settings", lambda: settings)
    assert "skipped" in worker.tick()
    assert worker.poll() == 0 and worker.outcomes() == 0 and "skipped" in worker.news()
    assert ran == []
    settings.run_inline_worker = False
    worker.outcomes()
    assert len(ran) == 1



def test_a_headline_scored_by_word_rules_is_not_shown_as_the_models_reading():
    from app.db.base import utcnow
    from app.models import NewsArticle
    from app.news.analyzer import FALLBACK_MODEL
    from app.news.schemas import news_out

    article = NewsArticle(
        id="n1",
        source="example.com",
        title="Exchange hacked",
        fetched_at=utcnow(),
        analyzed_at=utcnow(),
        impact=70,
        direction="short",
        analysis_model=FALLBACK_MODEL,
    )
    assert news_out(article).analyzed is True
    assert news_out(article).read_by_ai is False
    article.analysis_model = "gemini-3.5-flash-lite"
    assert news_out(article).read_by_ai is True
