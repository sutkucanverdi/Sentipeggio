"""Sandbox permission exception, central Gemini route, and commission accounting."""

import json
import re
from decimal import Decimal as D
from functools import partial
from unittest.mock import AsyncMock

import httpx
import pytest
from ccxt.base.errors import AuthenticationError
from sqlalchemy import select

from app.core.config import ExecutionMode, Settings, get_settings
from app.intelligence.analyst import AnalystUnavailable, GeminiAnalyst, UnavailableAnalyst
from app.intelligence.detectors import detect
from app.intelligence.documents import ingest_document, search_chunks
from app.intelligence.embeddings import GeminiEmbedder, HashingEmbedder
from app.main import app
from app.models import DocumentChunk
from app.models.enums import DocumentSourceType, Exchange
from app.services import runtime
from app.trading.cex_executor import (
    CexExecutor,
    ExchangeCredentials,
    KeyRejected,
    create_exchange_client,
    validate_api_key,
)
from app.trading.mock_exchange import MockExchange
from app.trading.risk import RiskLimits, simulate_risk, trade_fee_usd
from app.worker import poll, tick
from tests.test_phase3_signals import gemini_reply, unlock_event
from tests.test_phase5_platform import (  # noqa: F401
    RISK,
    add_key,
    clean_runtime,
    client,
    confirmed_signal,
    positions,
    set_price,
    signup,
    tokens,
    trader,
)

FAKE = ExchangeCredentials("fake-key", "fake-secret")
SYMBOL = "ARB/USDT:USDT"
BASE_SETTINGS = {"master_encryption_key": "x", "jwt_secret": "y" * 40}


class TestSandboxPermissionException:
    async def test_binance_testnet_key_is_refused_when_its_balance_fails(self):
        # The futures testnet has no permission endpoint; a key that cannot even read
        # its futures balance is refused (no network: the balance call is faked).
        venue = create_exchange_client(Exchange.BINANCE, FAKE, ExecutionMode.TESTNET)
        venue.fetch_balance = AsyncMock(side_effect=AuthenticationError("-2015"))
        venue.sapi_get_account_apirestrictions = AsyncMock()
        try:
            with pytest.raises(KeyRejected) as err:
                await validate_api_key(venue, Exchange.BINANCE)
            assert err.value.code == "invalid_credentials"
            venue.sapi_get_account_apirestrictions.assert_not_awaited()
        finally:
            await venue.close()

    async def test_a_working_binance_testnet_key_is_accepted_without_the_flag(self):
        venue = create_exchange_client(Exchange.BINANCE, FAKE, ExecutionMode.TESTNET)
        venue.fetch_balance = AsyncMock(return_value={"USDT": {"total": 1000}})
        venue.fetch_position_mode = AsyncMock(return_value={"hedged": False})
        try:
            permissions = await validate_api_key(venue, Exchange.BINANCE)
        finally:
            await venue.close()
        assert permissions.verified is False
        assert permissions.can_withdraw is False
        venue.fetch_balance.assert_awaited_once()

    async def test_flag_is_ignored_on_a_non_sandbox_client(self):
        venue = MockExchange(exchange_id="gate")
        venue.isSandboxModeEnabled = False
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(venue, Exchange.GATE, allow_unverified_sandbox=True)
        assert err.value.code == "permissions_unverifiable"

    async def test_flag_still_refuses_invalid_credentials(self):
        venue = MockExchange(exchange_id="gate", auth_valid=False)
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(venue, Exchange.GATE, allow_unverified_sandbox=True)
        assert err.value.code == "invalid_credentials"

    async def test_flag_never_overrides_a_known_withdraw_permission(self):
        venue = MockExchange(exchange_id="bybit", can_withdraw=True)
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(venue, Exchange.BYBIT, allow_unverified_sandbox=True)
        assert err.value.code == "withdraw_enabled"

    def test_flag_defaults_to_off(self, monkeypatch):
        monkeypatch.delenv("ALLOW_UNVERIFIED_PERMISSIONS_ON_SANDBOX", raising=False)
        settings = Settings(_env_file=None, **BASE_SETTINGS)
        assert settings.allow_unverified_permissions_on_sandbox is False

    def test_flag_reads_the_requested_env_name(self, monkeypatch):
        monkeypatch.setenv("ALLOW_UNVERIFIED_PERMISSIONS_ON_SANDBOX", "True")
        settings = Settings(_env_file=None, **BASE_SETTINGS)
        assert settings.allow_unverified_permissions_on_sandbox is True


class TestConditionalOrderParams:
    def _executor(self, exchange: Exchange) -> tuple[MockExchange, CexExecutor]:
        venue = MockExchange(exchange_id=exchange.value)
        venue.cancel_order = AsyncMock()
        venue.fetch_order = AsyncMock(return_value={})
        return venue, CexExecutor(venue, exchange)

    @pytest.mark.parametrize("exchange", [Exchange.BINANCE, Exchange.OKX, Exchange.GATE])
    async def test_algo_venues_get_the_trigger_flag(self, exchange):
        venue, executor = self._executor(exchange)
        await executor.cancel_quietly("1", SYMBOL)
        await executor.fetch_bracket_order("1", SYMBOL)
        assert venue.cancel_order.await_args.args[2] == {"trigger": True}
        assert venue.fetch_order.await_args.args[2] == {"trigger": True}

    async def test_okx_kill_switch_lists_conditional_orders(self):
        venue, executor = self._executor(Exchange.OKX)
        venue.fetch_open_orders = AsyncMock(return_value=[{"id": "algo-1"}])
        await executor._cancel_all(SYMBOL)
        listed_with = [call.kwargs["params"] for call in venue.fetch_open_orders.await_args_list]
        assert listed_with == [{}, {"ordType": "conditional"}]
        assert venue.cancel_order.await_args_list[-1].args == ("algo-1", SYMBOL, {"trigger": True})

    @pytest.mark.parametrize("exchange", [Exchange.BINANCE, Exchange.GATE])
    async def test_other_venues_list_brackets_with_the_trigger_flag(self, exchange):
        _, executor = self._executor(exchange)
        assert executor.bracket_listing_params() == {"trigger": True}

    async def test_bybit_uses_its_own_lookup_flag(self):
        venue, executor = self._executor(Exchange.BYBIT)
        await executor.cancel_quietly("1", SYMBOL)
        await executor.fetch_bracket_order("1", SYMBOL)
        assert venue.cancel_order.await_args.args[2] == {}
        assert venue.fetch_order.await_args.args[2] == {"acknowledged": True}


CACHED = (get_settings, runtime.get_analyst, runtime.get_embedder)


def _clear_caches() -> None:
    for cached in CACHED:
        cached.cache_clear()


@pytest.fixture
def live_gemini(monkeypatch):
    """A configured server key, with only Google's network endpoint replaced."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "fake-server-key"
        assert "fake-server-key" not in str(request.url)
        calls.append(request.url.path)
        body = json.loads(request.content)
        if request.url.path.endswith(":batchEmbedContents"):
            return httpx.Response(
                200, json={"embeddings": [{"values": [1.0] * 768} for _ in body["requests"]]}
            )
        prompt = body["contents"][0]["parts"][0]["text"]
        return gemini_reply(
            {
                "sentiment": -82,
                "risk_level": "high",
                "summary": "Ekip satış baskısı yaratabilir.",
                "cited_chunk_ids": re.findall(r'document id="([^"]+)"', prompt),
            }
        )

    transport = httpx.MockTransport(handler)
    monkeypatch.setenv("GEMINI_API_KEY", "fake-server-key")
    monkeypatch.setattr(runtime, "GeminiAnalyst", partial(GeminiAnalyst, transport=transport))
    monkeypatch.setattr(runtime, "GeminiEmbedder", partial(GeminiEmbedder, transport=transport))
    _clear_caches()
    yield calls
    monkeypatch.undo()
    _clear_caches()


class TestCentralGeminiRoute:
    async def test_server_key_drives_analysis_and_scoring_in_mock_mode(
        self, client, tokens, live_gemini  # noqa: F811
    ):
        headers = await signup(client)
        await add_key(client, headers)
        await client.put("/api/v1/risk/profile", headers=headers, json=RISK)
        system = (await client.get("/api/v1/system")).json()
        assert system["llm_provider"] == get_settings().gemini_model

        created = await client.post(
            "/api/v1/demo/signals", headers=headers, json={"scenario": "unlock"}
        )
        body = created.json()
        assert body["llm_sentiment"] == -82
        assert body["llm_summary"] == "Ekip satış baskısı yaratabilir."
        assert body["payload"]["llm_model"] == get_settings().gemini_model
        assert any(path.endswith(":generateContent") for path in live_gemini)

        moved = await client.post(
            f"/api/v1/demo/signals/{body['id']}/market-move", headers=headers, json={}
        )
        assert moved.json()["status"] == "executed"
        assert moved.json()["composite_score"] > 0

    async def test_documents_are_embedded_and_cited_through_gemini(
        self, client, tokens, live_gemini  # noqa: F811
    ):
        headers = await signup(client)
        await client.post(
            "/api/v1/tokens/ARB/documents/text",
            headers=headers,
            json={"title": "Docs", "text": "Ekip vesting takvimi."},
        )
        created = await client.post(
            "/api/v1/demo/signals", headers=headers, json={"scenario": "unlock"}
        )
        assert any(path.endswith(":batchEmbedContents") for path in live_gemini)
        assert created.json()["llm_sentiment"] == -82

    async def test_gemini_outage_never_confirms(self, client, tokens, monkeypatch):  # noqa: F811
        transport = httpx.MockTransport(lambda _r: httpx.Response(404, json={}))
        monkeypatch.setenv("GEMINI_API_KEY", "fake-server-key")
        monkeypatch.setattr(runtime, "GeminiAnalyst", partial(GeminiAnalyst, transport=transport))
        monkeypatch.setattr(
            runtime, "GeminiEmbedder", partial(GeminiEmbedder, transport=transport)
        )
        _clear_caches()
        try:
            headers = await trader(client)
            created = await client.post(
                "/api/v1/demo/signals", headers=headers, json={"scenario": "unlock"}
            )
            moved = await client.post(
                f"/api/v1/demo/signals/{created.json()['id']}/market-move",
                headers=headers,
                json={},
            )
            assert moved.json()["status"] == "awaiting_confirmation"
            assert moved.json()["llm_sentiment"] is None
            assert await positions(client, headers) == []
        finally:
            monkeypatch.undo()
            _clear_caches()

    async def test_http_status_is_reported(self):
        transport = httpx.MockTransport(lambda _r: httpx.Response(404, json={}))
        with pytest.raises(AnalystUnavailable, match="HTTP 404"):
            await GeminiAnalyst("k", "m", transport).assess(detect(unlock_event()), [])

    async def test_multi_part_responses_are_joined(self):
        payload = json.dumps(
            {"sentiment": -5, "risk_level": "low", "summary": "s", "cited_chunk_ids": []}
        )
        parts = [{"text": payload[:9]}, {"text": payload[9:]}]
        reply = {"candidates": [{"content": {"parts": parts}}]}
        transport = httpx.MockTransport(lambda _r: httpx.Response(200, json=reply))
        result = await GeminiAnalyst("k", "m", transport).assess(detect(unlock_event()), [])
        assert result.sentiment == -5

    def test_no_api_surface_accepts_a_gemini_key(self):
        spec = json.dumps(app.openapi()).lower()
        assert "gemini" not in spec and "llm_api_key" not in spec

    def test_testnet_without_key_cannot_confirm(self, monkeypatch):
        monkeypatch.setenv("EXECUTION_MODE", "testnet")
        _clear_caches()
        try:
            assert isinstance(runtime.get_analyst(), UnavailableAnalyst)
        finally:
            monkeypatch.undo()
            _clear_caches()


class _OtherModel(HashingEmbedder):
    model_id = "other-model"


class TestEmbeddingModelIsolation:
    async def test_search_ignores_vectors_from_another_model(self, session):
        await ingest_document(
            session, HashingEmbedder(768), "vesting schedule", DocumentSourceType.AUDIT, "u"
        )
        assert await search_chunks(session, _OtherModel(768), "vesting schedule") == []

    async def test_same_document_can_be_embedded_by_a_new_model(self, session):
        args = ("vesting schedule", DocumentSourceType.AUDIT, "u")
        assert await ingest_document(session, HashingEmbedder(768), *args) == 1
        assert await ingest_document(session, _OtherModel(768), *args) == 1
        assert await ingest_document(session, _OtherModel(768), *args) == 0
        models = await session.scalars(select(DocumentChunk.embedding_model))
        assert sorted(models.all()) == ["offline-hashing-v1", "other-model"]


class TestCommission:
    def test_formula_charges_both_sides(self):
        assert trade_fee_usd(D(100), D(110), D(2), D("0.00075")) == D("0.315")

    def test_default_rate_is_seven_and_a_half_bps(self):
        assert get_settings().exchange_fee_rate == D("0.00075")

    async def test_stop_loss_is_booked_net_of_fees(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        await confirmed_signal(client, headers, "dao")
        [opened] = await positions(client, headers)
        entry, amount = D(opened["entry_price"]), D(opened["amount"])
        exit_price = D(opened["stop_price"]) - D("0.001")

        await set_price(client, headers, "ARB", exit_price)

        [closed] = await positions(client, headers)
        fee = trade_fee_usd(entry, exit_price, amount, D("0.00075"))
        gross = (exit_price - entry) * amount
        assert abs(D(closed["fees_usd"]) - fee) < D("0.0000001")
        assert abs(D(closed["realized_pnl_usd"]) - (gross - fee)) < D("0.0000001")

        summary = (await client.get("/api/v1/trades/pnl", headers=headers)).json()
        assert D(summary["total_fees_usd"]) == D(closed["fees_usd"])

    async def test_each_take_profit_slice_pays_its_own_fee(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        await confirmed_signal(client, headers, "dao")
        [opened] = await positions(client, headers)
        await set_price(client, headers, "ARB", D(opened["tp1_price"]) + D("0.001"))
        [partial_fill] = await positions(client, headers)
        await set_price(client, headers, "ARB", D(opened["tp2_price"]) + D("0.001"))
        [done] = await positions(client, headers)
        assert 0 < D(partial_fill["fees_usd"]) < D(done["fees_usd"])

    async def test_kill_switch_close_pays_fees(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        await confirmed_signal(client, headers)
        await client.post("/api/v1/risk/kill-switch", headers=headers, json={"active": True})
        [closed] = await positions(client, headers)
        assert D(closed["fees_usd"]) > 0

    def test_simulator_uses_the_commission(self):
        limits = RiskLimits()
        free = simulate_risk(limits, 10_000, 0.0, 0.0, 1, 10, 10, fee_rate=0.0, seed=1)
        charged = simulate_risk(limits, 10_000, 0.0, 0.0, 1, 10, 10, fee_rate=0.00075, seed=1)
        assert charged.expected_per_trade_pct < free.expected_per_trade_pct


class TestCeleryInMockMode:
    def test_tick_is_skipped(self):
        assert "skipped" in tick()

    def test_polling_is_skipped(self):
        assert poll() == 0
