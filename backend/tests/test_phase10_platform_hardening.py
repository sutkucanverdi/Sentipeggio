"""Platform hardening: secrets in logs, source polling, operator gates, URL ingestion."""

import asyncio
import logging
from decimal import Decimal as D

import httpx
import pytest

from app.api import routes
from app.api.deps import SlidingWindowLimiter
from app.core.config import Settings, get_settings, quiet_http_client_logs
from app.core.crypto import get_cipher
from app.intelligence.sources import DefiLlamaUnlockSource, SnapshotSource
from app.models import NotificationChannel, Token, User
from app.models.enums import NotificationKind
from app.services import jobs, notifications
from app.services.notifications import (
    Notifier,
    UnsafeUrlError,
    pin_public_url,
    seal_channel_target,
)
from tests.test_phase5_platform import (  # noqa: F401
    clean_runtime,
    client,
    signup,
    tokens,
)

BOT_TOKEN = "123456:fake-telegram-bot-token"
LLAMA_KEY = "fake-defillama-key"
PUBLIC_IP = "93.184.216.34"


@pytest.fixture
def configure(monkeypatch):
    """Override settings through the environment, the way the app reads them."""

    def apply(**env: str) -> Settings:
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        get_settings.cache_clear()
        return get_settings()

    yield apply
    monkeypatch.undo()
    get_settings.cache_clear()


def _logged(caplog) -> str:
    """Everything a handler would write, tracebacks included."""
    formatter = logging.Formatter("%(name)s %(message)s")
    return "\n".join(formatter.format(record) for record in caplog.records)


class TestSecretsStayOutOfLogs:
    @pytest.fixture(autouse=True)
    def info_logging(self, caplog):
        # The state a default deployment is in: root at INFO, HTTP client loggers pinned.
        for name in ("httpx", "httpcore"):
            logging.getLogger(name).setLevel(logging.NOTSET)
        caplog.set_level(logging.INFO)
        quiet_http_client_logs()

    async def _telegram_user(self, session) -> User:
        user = User(email="alerts@example.com", password_hash="x")
        session.add(user)
        await session.flush()
        session.add(
            NotificationChannel(
                user_id=user.id,
                kind=NotificationKind.TELEGRAM,
                label="tg",
                target_enc=seal_channel_target(get_cipher(), user.id, "telegram", "12345"),
            )
        )
        await session.commit()
        return user

    def test_http_client_loggers_are_pinned(self):
        assert logging.getLogger("httpx").getEffectiveLevel() == logging.WARNING
        assert logging.getLogger("httpcore").getEffectiveLevel() == logging.WARNING

    async def test_telegram_send_logs_no_token(self, session, configure, caplog):
        configure(TELEGRAM_BOT_TOKEN=BOT_TOKEN)
        seen = []

        def handler(request):
            seen.append(str(request.url))
            return httpx.Response(200, json={"ok": True})

        user = await self._telegram_user(session)
        notifier = Notifier(get_cipher(), httpx.MockTransport(handler))
        assert await notifier.notify_user(session, user.id, "e", "m") == 1
        assert BOT_TOKEN in seen[0]
        assert BOT_TOKEN not in _logged(caplog)

    @pytest.mark.parametrize("failure", ["status", "transport"])
    async def test_telegram_failure_carries_no_token(self, session, configure, caplog, failure):
        configure(TELEGRAM_BOT_TOKEN=BOT_TOKEN)

        def handler(request):
            if failure == "transport":
                raise httpx.ConnectError(f"cannot reach {request.url}", request=request)
            return httpx.Response(500)

        notifier = Notifier(get_cipher(), httpx.MockTransport(handler))
        with pytest.raises(httpx.HTTPError) as raised:
            await notifier._telegram("12345", "hello")
        try:
            raise raised.value
        except httpx.HTTPError:
            logging.getLogger("test").exception("delivery failed")
        assert BOT_TOKEN not in str(raised.value)
        assert "delivery failed" in _logged(caplog) and BOT_TOKEN not in _logged(caplog)

        user = await self._telegram_user(session)
        assert await notifier.notify_user(session, user.id, "e", "m") == 0
        assert BOT_TOKEN not in _logged(caplog)

    async def test_defillama_fetch_logs_no_key(self, caplog):
        seen = []

        def handler(request):
            seen.append(str(request.url))
            return httpx.Response(200, json={"metadata": {"events": []}})

        source = DefiLlamaUnlockSource(
            "https://llama.test", LLAMA_KEY, httpx.MockTransport(handler)
        )
        assert await source.fetch("ARB", "arbitrum", D(1)) == []
        assert LLAMA_KEY in seen[0]
        assert LLAMA_KEY not in _logged(caplog)

    @pytest.mark.parametrize("failure", ["status", "transport", "refused"])
    async def test_defillama_failure_logs_no_key(
        self, session, session_factory, configure, monkeypatch, caplog, failure
    ):
        """Through the real job, which logs source failures with their traceback."""

        def handler(request):
            if failure == "transport":
                raise httpx.ConnectError(f"cannot reach {request.url}", request=request)
            return httpx.Response(403 if failure == "refused" else 500)

        class FailingSource(DefiLlamaUnlockSource):
            def __init__(self, base_url: str, api_key: str) -> None:
                super().__init__(base_url, api_key, httpx.MockTransport(handler))

        monkeypatch.setattr(jobs, "DefiLlamaUnlockSource", FailingSource)
        session.add(Token(symbol="ARB", name="Arbitrum", price_usd=D(1), defillama_slug="arbitrum"))
        await session.commit()
        settings = configure(DEFILLAMA_API_KEY=LLAMA_KEY)

        assert await jobs.poll_sources(session_factory, settings) == 0
        logged = _logged(caplog)
        if failure != "refused":
            assert "source polling failed for ARB" in logged
        assert "DefiLlama" in logged and LLAMA_KEY not in logged


class TestSourcePolling:
    async def _run_worker(self, monkeypatch, configure, ticks: int, clock=None) -> int:
        configure(EXECUTION_MODE="testnet", WORKER_INTERVAL_SECONDS="0")
        stop = asyncio.Event()
        counts = {"ticks": 0, "polls": 0}

        async def fake_tick(_factory):
            counts["ticks"] += 1
            if counts["ticks"] >= ticks:
                stop.set()

        async def fake_poll(_factory, _settings):
            counts["polls"] += 1

        monkeypatch.setattr(jobs, "run_tick", fake_tick)
        monkeypatch.setattr(jobs, "poll_sources", fake_poll)
        worker = jobs.inline_worker(None, stop, clock) if clock else jobs.inline_worker(None, stop)
        await asyncio.wait_for(worker, timeout=5)
        assert counts["ticks"] == ticks
        return counts["polls"]

    def test_default_interval_matches_the_celery_schedule(self):
        from app.worker import celery_app

        assert get_settings().source_poll_interval_seconds == 300
        assert celery_app.conf.beat_schedule["poll-sources"]["schedule"] == 300.0

    async def test_sources_are_polled_once_per_interval(self, monkeypatch, configure):
        assert await self._run_worker(monkeypatch, configure, ticks=6) == 1

    async def test_sources_are_polled_again_after_the_interval(self, monkeypatch, configure):
        now = iter(range(0, 100_000, 200))
        # One reading per check plus one whenever a poll is scheduled, 300 s interval:
        # the checks fall at 200 (poll), 600, 800 (poll), 1200, 1400 (poll), 1800 seconds.
        polls = await self._run_worker(
            monkeypatch, configure, ticks=6, clock=lambda: float(next(now))
        )
        assert polls == 3

    async def test_mock_mode_never_polls(self, monkeypatch, configure):
        stop = asyncio.Event()
        polled = []

        async def fake_tick(_factory):
            stop.set()

        async def fake_poll(_factory, _settings):
            polled.append(1)

        configure(EXECUTION_MODE="mock", WORKER_INTERVAL_SECONDS="0")
        monkeypatch.setattr(jobs, "run_tick", fake_tick)
        monkeypatch.setattr(jobs, "poll_sources", fake_poll)
        await asyncio.wait_for(jobs.inline_worker(None, stop), timeout=5)
        assert polled == []

    @pytest.mark.parametrize("database_fails", [False, True])
    async def test_poll_closes_its_http_clients(
        self, session_factory, monkeypatch, database_fails
    ):
        created = []

        def recording(cls):
            class Recorded(cls):
                def __init__(self, *args, **kwargs) -> None:
                    super().__init__(*args, **kwargs)
                    created.append(self)

            return Recorded

        monkeypatch.setattr(jobs, "SnapshotSource", recording(SnapshotSource))
        monkeypatch.setattr(jobs, "DefiLlamaUnlockSource", recording(DefiLlamaUnlockSource))

        def broken_factory():
            raise RuntimeError("database is down")

        if database_fails:
            with pytest.raises(RuntimeError):
                await jobs.poll_sources(broken_factory, get_settings())
        else:
            assert await jobs.poll_sources(session_factory, get_settings()) == 0
        assert len(created) == 2
        assert all(source._client.is_closed for source in created)


class TestRegistrationSwitch:
    async def test_closed_registration_is_refused(self, client, configure):  # noqa: F811
        existing = await signup(client, "early@example.com")
        configure(REGISTRATION_ENABLED="false")
        response = await client.post(
            "/api/v1/auth/register",
            json={"email": "late@example.com", "password": "correct-horse-battery"},
        )
        assert response.status_code == 403
        assert "registration is disabled" in response.json()["detail"]
        # Existing accounts are unaffected.
        assert (await client.get("/api/v1/auth/me", headers=existing)).status_code == 200
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "early@example.com", "password": "correct-horse-battery"},
        )
        assert login.status_code == 200

    async def test_registration_is_open_by_default(self, client):  # noqa: F811
        assert get_settings().registration_enabled is True
        await signup(client)


class TestOperatorGate:
    TEXT = {"title": "Docs", "text": "Team vesting cliff lasts twelve months."}

    async def _gated_calls(self, http, headers) -> dict[str, int]:
        signal_id = "00000000-0000-0000-0000-000000000000"
        calls = {
            "demo_signal": http.post(
                "/api/v1/demo/signals", headers=headers, json={"scenario": "unlock"}
            ),
            "demo_move": http.post(
                f"/api/v1/demo/signals/{signal_id}/market-move",
                headers=headers,
                json={"move_pct": "0.03"},
            ),
            "demo_price": http.post(
                "/api/v1/demo/price", headers=headers, json={"symbol": "ARB", "price": "1.1"}
            ),
            "replay": http.post(
                "/api/v1/testnet/replay",
                headers=headers,
                json={"scenario": "unlock", "symbol": "ARB"},
            ),
            "text": http.post(
                "/api/v1/tokens/ARB/documents/text", headers=headers, json=self.TEXT
            ),
            "url": http.post(
                "/api/v1/tokens/ARB/documents/url",
                headers=headers,
                json={"title": "x", "url": "https://169.254.169.254/"},
            ),
            "pdf": http.post(
                "/api/v1/tokens/ARB/documents/pdf",
                headers=headers,
                files={"file": ("a.pdf", b"garbage", "application/pdf")},
            ),
        }
        return {name: (await call).status_code for name, call in calls.items()}

    async def test_only_operators_pass_when_the_list_is_set(
        self, client, tokens, configure  # noqa: F811
    ):
        operator = await signup(client, "ops@example.com")
        outsider = await signup(client, "someone@example.com")
        configure(OPERATOR_EMAILS="admin@example.com, OPS@example.com ,")

        refused = await self._gated_calls(client, outsider)
        assert set(refused.values()) == {403}, refused
        detail = await client.post(
            "/api/v1/tokens/ARB/documents/text", headers=outsider, json=self.TEXT
        )
        assert "operators" in detail.json()["detail"]

        # The operator reaches the endpoints' own logic (replay is 403 only by mode).
        assert await self._gated_calls(client, operator) == {
            "demo_signal": 201,
            "demo_move": 404,
            "demo_price": 200,
            "replay": 403,
            "text": 200,
            "url": 422,
            "pdf": 422,
        }

    async def test_replay_is_refused_by_the_gate_not_the_mode(
        self, client, tokens, configure  # noqa: F811
    ):
        """Replay answers 403 outside testnet mode too, so the reason is what tells them apart."""
        outsider = await signup(client, "someone@example.com")
        operator = await signup(client, "ops@example.com")
        configure(OPERATOR_EMAILS="ops@example.com")
        body = {"scenario": "unlock", "symbol": "ARB"}
        refused = await client.post("/api/v1/testnet/replay", headers=outsider, json=body)
        assert refused.status_code == 403 and "operators" in refused.json()["detail"]
        allowed = await client.post("/api/v1/testnet/replay", headers=operator, json=body)
        assert allowed.status_code == 403 and "testnet mode" in allowed.json()["detail"]

    async def test_read_endpoints_stay_open_to_everyone(
        self, client, tokens, configure  # noqa: F811
    ):
        outsider = await signup(client, "someone@example.com")
        configure(OPERATOR_EMAILS="ops@example.com")
        for path in ("/api/v1/signals", "/api/v1/tokens", "/api/v1/tokens/ARB/due-diligence"):
            assert (await client.get(path, headers=outsider)).status_code == 200
        search = await client.get(
            "/api/v1/tokens/ARB/search", headers=outsider, params={"q": "vesting"}
        )
        assert search.status_code == 200

    async def test_empty_list_keeps_everything_open(self, client, tokens):  # noqa: F811
        assert get_settings().operator_email_set == frozenset()
        statuses = await self._gated_calls(client, await signup(client))
        assert statuses["demo_signal"] == 201 and statuses["text"] == 200
        assert statuses["demo_price"] == 200

    async def test_gate_still_requires_a_login(self, client, tokens, configure):  # noqa: F811
        configure(OPERATOR_EMAILS="ops@example.com")
        response = await client.post("/api/v1/tokens/ARB/documents/text", json=self.TEXT)
        assert response.status_code == 401


class TestUrlIngestion:
    URL = "https://docs.example.org/whitepaper?v=2"
    PAGE = b"<html><body><p>Team vesting cliff lasts twelve months.</p></body></html>"

    @pytest.fixture
    def web(self, monkeypatch):
        """A scripted DNS answer and a scripted web server for the page fetch."""
        state = {"answers": [[PUBLIC_IP]], "lookups": [], "requests": []}

        async def resolve(host: str, port: int) -> list[str]:
            state["lookups"].append((host, port))
            answers = state["answers"]
            return answers.pop(0) if len(answers) > 1 else answers[0]

        def handler(request):
            state["requests"].append(request)
            return state["respond"](request)

        state["respond"] = lambda _request: httpx.Response(
            200, content=self.PAGE, headers={"content-type": "text/html; charset=utf-8"}
        )
        monkeypatch.setattr(notifications, "_resolve", resolve)
        monkeypatch.setattr(
            routes,
            "page_client",
            lambda: httpx.AsyncClient(
                transport=httpx.MockTransport(handler), follow_redirects=False
            ),
        )
        return state

    async def _ingest(self, http, url=URL):
        return await http.post(
            "/api/v1/tokens/ARB/documents/url",
            headers=await signup(http),
            json={"title": "Whitepaper", "url": url},
        )

    async def test_page_is_fetched_from_the_vetted_address(self, client, tokens, web):  # noqa: F811
        # A rebinding DNS server answers the check with a public address and would answer
        # the HTTP client's own lookup with an internal one.
        web["answers"] = [[PUBLIC_IP], ["127.0.0.1"]]
        response = await self._ingest(client)
        assert response.status_code == 200 and response.json() == {"chunks_added": 1}
        assert web["lookups"] == [("docs.example.org", 443)]
        request = web["requests"][0]
        assert str(request.url) == f"https://{PUBLIC_IP}/whitepaper?v=2"
        assert request.headers["host"] == "docs.example.org"
        assert request.extensions["sni_hostname"] == "docs.example.org"

    async def test_any_private_answer_refuses_the_url(self, client, tokens, web):  # noqa: F811
        web["answers"] = [[PUBLIC_IP, "10.0.0.5"]]
        assert (await self._ingest(client)).status_code == 422
        assert web["requests"] == []

    async def test_http_urls_are_refused(self, client, tokens, web):  # noqa: F811
        response = await self._ingest(client, "http://docs.example.org/whitepaper")
        assert response.status_code == 422 and web["requests"] == []

    async def test_redirects_are_not_followed(self, client, tokens, web):  # noqa: F811
        web["respond"] = lambda _request: httpx.Response(
            302, headers={"location": "https://169.254.169.254/latest/meta-data"}
        )
        assert (await self._ingest(client)).status_code == 502
        assert len(web["requests"]) == 1

    async def test_oversized_body_is_rejected_while_streaming(
        self, client, tokens, web, monkeypatch  # noqa: F811
    ):
        monkeypatch.setattr(routes, "MAX_PAGE_BYTES", 1000)
        served = []

        async def endless():
            while True:
                served.append(1)
                yield b"a" * 400

        web["respond"] = lambda _request: httpx.Response(
            200, content=endless(), headers={"content-type": "text/plain"}
        )
        assert (await self._ingest(client)).status_code == 413
        assert len(served) == 3

    async def test_declared_oversize_is_rejected_before_reading(
        self, client, tokens, web, monkeypatch  # noqa: F811
    ):
        monkeypatch.setattr(routes, "MAX_PAGE_BYTES", 10)
        assert (await self._ingest(client)).status_code == 413

    async def test_body_at_the_limit_is_accepted(
        self, client, tokens, web, monkeypatch  # noqa: F811
    ):
        monkeypatch.setattr(routes, "MAX_PAGE_BYTES", len(self.PAGE))
        assert (await self._ingest(client)).status_code == 200

    def test_limit_is_five_megabytes(self):
        assert routes.MAX_PAGE_BYTES == 5 * 1024 * 1024

    @pytest.mark.parametrize(
        ("content_type", "expected"),
        [
            ("text/html", 200),
            ("TEXT/PLAIN; charset=iso-8859-1", 200),
            ("application/xhtml+xml", 200),
            ("application/pdf", 422),
            ("application/octet-stream", 422),
            ("image/png", 422),
            (None, 422),
        ],
    )
    async def test_only_text_content_types_are_read(
        self, client, tokens, web, content_type, expected  # noqa: F811
    ):
        headers = {"content-type": content_type} if content_type else {}
        web["respond"] = lambda _request: httpx.Response(200, content=self.PAGE, headers=headers)
        assert (await self._ingest(client)).status_code == expected

    async def test_upstream_error_is_a_bad_gateway(self, client, tokens, web):  # noqa: F811
        web["respond"] = lambda _request: httpx.Response(500)
        assert (await self._ingest(client)).status_code == 502


class TestPinnedRequests:
    async def test_port_and_ipv6_are_preserved(self, monkeypatch):
        async def resolve(_host: str, _port: int) -> list[str]:
            return ["2606:4700:4700::1111"]

        monkeypatch.setattr(notifications, "_resolve", resolve)
        target = await pin_public_url("https://hooks.example.org:8443/in?x=1")
        assert str(target.url) == "https://[2606:4700:4700::1111]:8443/in?x=1"
        assert target.headers == {"host": "hooks.example.org:8443"}
        assert target.extensions == {"sni_hostname": "hooks.example.org"}

    async def test_unresolvable_or_malformed_urls_are_refused(self, monkeypatch):
        async def resolve(_host: str, _port: int) -> list[str]:
            raise OSError("no such host")

        monkeypatch.setattr(notifications, "_resolve", resolve)
        for url in ("https://nowhere.example.org/", "https://example.org:notaport/"):
            with pytest.raises(UnsafeUrlError):
                await pin_public_url(url)

    async def test_webhook_goes_to_the_vetted_address(self, session, monkeypatch):
        answers = [[PUBLIC_IP], ["127.0.0.1"]]

        async def resolve(_host: str, _port: int) -> list[str]:
            return answers.pop(0)

        monkeypatch.setattr(notifications, "_resolve", resolve)
        seen = []

        def handler(request):
            seen.append(request)
            return httpx.Response(200)

        user = User(email="hooks@example.com", password_hash="x")
        session.add(user)
        await session.flush()
        session.add(
            NotificationChannel(
                user_id=user.id,
                kind=NotificationKind.WEBHOOK,
                label="hook",
                target_enc=seal_channel_target(
                    get_cipher(), user.id, "webhook", "https://hooks.example.org/in"
                ),
            )
        )
        await session.commit()
        notifier = Notifier(get_cipher(), httpx.MockTransport(handler))
        assert await notifier.notify_user(session, user.id, "e", "m") == 1
        assert str(seen[0].url) == f"https://{PUBLIC_IP}/in"
        assert seen[0].headers["host"] == "hooks.example.org"
        assert seen[0].extensions["sni_hostname"] == "hooks.example.org"
        assert seen[0].headers["content-type"] == "application/json"


class TestLimiterEviction:
    def test_idle_clients_are_evicted(self):
        limiter = SlidingWindowLimiter(limit=2, window_seconds=60)
        for index in range(500):
            assert limiter.allow(f"10.0.{index // 250}.{index % 250}", now=index * 0.01)
        assert len(limiter._hits) == 500
        # One request after the window has passed sweeps every idle client out.
        assert limiter.allow("203.0.113.9", now=120)
        assert set(limiter._hits) == {"203.0.113.9"}

    def test_active_clients_survive_a_sweep(self):
        limiter = SlidingWindowLimiter(limit=2, window_seconds=60)
        assert limiter.allow("idle", now=0)
        assert limiter.allow("busy", now=50)
        assert limiter.allow("other", now=70)
        assert set(limiter._hits) == {"busy", "other"}
        # The surviving client's earlier hit still counts against its limit.
        assert limiter.allow("busy", now=80)
        assert not limiter.allow("busy", now=90)

    def test_limiting_behaviour_is_unchanged(self):
        limiter = SlidingWindowLimiter(limit=3, window_seconds=60)
        assert [limiter.allow("a", now=t) for t in (0, 1, 2, 3, 59.9)] == [
            True, True, True, False, False,
        ]
        assert limiter.allow("b", now=3)
        assert limiter.allow("a", now=60)
        assert not limiter.allow("a", now=60.5)
        assert limiter.allow("a", now=61)
        limiter.reset()
        assert limiter._hits == {} and limiter.allow("a", now=61)

    def test_refused_requests_leave_no_state_behind(self):
        limiter = SlidingWindowLimiter(limit=0)
        assert not limiter.allow("a", now=0)
        assert limiter._hits == {}
