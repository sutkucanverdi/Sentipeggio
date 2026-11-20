"""Wires concrete providers according to the configured execution mode."""

from datetime import timedelta
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession
from web3 import AsyncHTTPProvider

from app.core.config import ExecutionMode, get_settings
from app.core.crypto import get_cipher
from app.dex.executor import ChainSafetyError, connect_testnet
from app.intelligence.analyst import Analyst, GeminiAnalyst, HeuristicAnalyst, UnavailableAnalyst
from app.intelligence.embeddings import EmbeddingProvider, GeminiEmbedder, HashingEmbedder
from app.intelligence.market_data import (
    ExchangeMarketData,
    MarketDataProvider,
    MockMarketData,
)
from app.intelligence.news import NewsFeed
from app.intelligence.outlook import GeminiNewsReader, LexiconNewsReader, NewsReader
from app.intelligence.pipeline import OnConfirmed, PipelineConfig, SignalPipeline
from app.intelligence.public_market import PublicMarketData
from app.intelligence.qa import Answerer, GeminiAnswerer, OfflineAnswerer
from app.models import DexWalletConfig
from app.models.enums import Exchange
from app.services.notifications import Notifier
from app.services.orchestrator import ExecutionOrchestrator
from app.trading.cex_executor import ExchangeCredentials, create_exchange_client


@lru_cache
def get_market_data() -> MarketDataProvider:
    settings = get_settings()
    if settings.execution_mode is ExecutionMode.MOCK:
        return MockMarketData()
    venue = Exchange(settings.market_data_exchange)
    # Public endpoints only: the client carries no credentials.
    return ExchangeMarketData(
        lambda: create_exchange_client(venue, ExchangeCredentials("", ""), ExecutionMode.TESTNET)
    )


@lru_cache
def get_public_market() -> PublicMarketData | None:
    """Keyless, read-only real prices; None when turned off."""
    settings = get_settings()
    if not settings.public_market_data:
        return None
    return PublicMarketData(settings.binance_public_url, settings.okx_public_url)


@lru_cache
def get_news_feed() -> NewsFeed | None:
    feeds = get_settings().news_feed_list
    return NewsFeed(feeds) if feeds else None


@lru_cache
def get_news_reader() -> NewsReader:
    settings = get_settings()
    if settings.gemini_api_key:
        return GeminiNewsReader(settings.gemini_api_key, settings.gemini_model)
    return LexiconNewsReader()


@lru_cache
def get_analyst() -> Analyst:
    settings = get_settings()
    if settings.gemini_api_key:
        return GeminiAnalyst(settings.gemini_api_key, settings.gemini_model)
    if settings.execution_mode is ExecutionMode.MOCK:
        return HeuristicAnalyst()
    return UnavailableAnalyst()


@lru_cache
def get_answerer() -> Answerer:
    settings = get_settings()
    if settings.gemini_api_key:
        return GeminiAnswerer(settings.gemini_api_key, settings.gemini_model)
    return OfflineAnswerer()


@lru_cache
def get_embedder() -> EmbeddingProvider:
    settings = get_settings()
    if settings.gemini_api_key:
        return GeminiEmbedder(
            settings.gemini_api_key, settings.gemini_embedding_model, settings.embedding_dim
        )
    return HashingEmbedder(settings.embedding_dim)


@lru_cache
def get_notifier() -> Notifier:
    return Notifier(get_cipher())


async def testnet_web3(wallet: DexWalletConfig):  # noqa: ANN201
    settings = get_settings()
    if not settings.evm_rpc_url:
        raise ChainSafetyError("EVM_RPC_URL is not configured")
    return await connect_testnet(AsyncHTTPProvider(settings.evm_rpc_url), wallet.chain_id)


def build_orchestrator(session: AsyncSession) -> ExecutionOrchestrator:
    settings = get_settings()
    return ExecutionOrchestrator(
        session,
        settings,
        get_cipher(),
        get_notifier(),
        web3_factory=None if settings.execution_mode is ExecutionMode.MOCK else testnet_web3,
        market=get_market_data(),
    )


def build_pipeline(
    session: AsyncSession, on_confirmed: OnConfirmed | None = None
) -> SignalPipeline:
    settings = get_settings()
    return SignalPipeline(
        session,
        get_analyst(),
        get_embedder(),
        get_market_data(),
        PipelineConfig(
            confirmation_mode=settings.confirmation_mode,
            market_data_max_age=timedelta(seconds=settings.market_data_max_age_seconds),
            signal_ttl=timedelta(minutes=settings.signal_ttl_minutes),
        ),
        on_confirmed=on_confirmed,
    )


def build_trading_pipeline(session: AsyncSession) -> SignalPipeline:
    orchestrator = build_orchestrator(session)

    async def on_confirmed(signal) -> None:  # noqa: ANN001
        await orchestrator.dispatch(signal)

    return build_pipeline(session, on_confirmed)
