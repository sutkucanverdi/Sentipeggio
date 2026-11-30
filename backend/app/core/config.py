"""Application settings, loaded from the environment or a local .env file."""

import logging
from decimal import Decimal
from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.constants import DEFAULT_EXCHANGE_FEE_RATE

BACKEND_ROOT = Path(__file__).resolve().parents[2]
_RELATIVE_SQLITE = "sqlite+aiosqlite:///./"


class ExecutionMode(StrEnum):
    """MOCK is the in-memory venue used by the test suite; TESTNET means real exchanges.

    Whether a real exchange account trades play money or real money is decided per key
    (``UserExchangeKey.environment``), and "live" keys work only with LIVE_TRADING_ENABLED.
    """

    MOCK = "mock"
    TESTNET = "testnet"


class ConfirmationMode(StrEnum):
    # The price must move in the signal's direction; net flow must not contradict it.
    PRICE_REQUIRED = "price_required"
    # Either a directional price move or directional net flow is enough.
    PRICE_OR_FLOW = "price_or_flow"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", extra="ignore")

    app_name: str = "ChainPulse AI"
    environment: str = "development"
    log_level: str = "INFO"

    # A fresh file for real data; the old demo database (chainpulse.db) is left untouched.
    database_url: str = "sqlite+aiosqlite:///./chainpulse_live.db"
    redis_url: str = "redis://localhost:6379/0"

    # base64 of 32 random bytes. No default on purpose: the app must not start with a
    # key that is known to anyone reading the source.
    master_encryption_key: str
    # Comma separated retired keys, kept only so older ciphertexts stay readable.
    master_encryption_keys_old: str = ""

    jwt_secret: str = Field(min_length=32)
    jwt_ttl_minutes: int = 60 * 12

    # Real venues by default; the test suite switches to mock.
    execution_mode: ExecutionMode = ExecutionMode.TESTNET
    # Binance testnet and Gate expose no key-permission endpoint, so such keys are refused.
    # This opens an exception for development and is honoured only on a proven sandbox client.
    allow_unverified_permissions_on_sandbox: bool = False
    exchange_fee_rate: Decimal = Field(default=DEFAULT_EXCHANGE_FEE_RATE, ge=0, le=Decimal("0.01"))

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 768

    confirmation_mode: ConfirmationMode = ConfirmationMode.PRICE_REQUIRED
    market_data_max_age_seconds: int = 120
    signal_ttl_minutes: int = 90

    evm_rpc_url: str = ""
    evm_chain_id: int = 421614
    evm_router_address: str = ""

    # Testnet prices come from this venue's public sandbox API, i.e. where orders go.
    market_data_exchange: str = "okx"
    coingecko_base_url: str = "https://api.coingecko.com/api/v3"
    # DefiLlama serves emission schedules on its paid API only.
    defillama_base_url: str = "https://pro-api.llama.fi"
    defillama_api_key: str = ""
    snapshot_graphql_url: str = "https://hub.snapshot.org/graphql"

    telegram_bot_token: str = ""

    # Real-money trading is off unless the server owner turns it on here. Keys marked
    # "live" are refused while this is false; testnet keys always work.
    live_trading_enabled: bool = False
    # Free developer key from cryptopanic.com; empty skips that source.
    cryptopanic_api_key: str = ""
    news_poll_interval_seconds: int = Field(default=60, ge=15)
    # How long a trade proposal waits for the user's approval before it expires.
    approval_ttl_minutes: int = Field(default=15, ge=1, le=240)

    # Real prices for BTC, ETH and SOL from public endpoints, read with no API key. They
    # power the coin outlook and, in mock mode, move the demo market to the real price.
    # Orders still go only to the mock exchange or a testnet.
    public_market_data: bool = True
    binance_public_url: str = "https://api.binance.com"
    okx_public_url: str = "https://www.okx.com"
    # Comma separated RSS feeds for headlines. Empty turns headlines off.
    news_feeds: str = (
        "https://www.coindesk.com/arc/outboundfeeds/rss/,"
        "https://cointelegraph.com/rss,https://decrypt.co/feed"
    )

    # True runs the signal and position loops inside the API process. Turn it off when
    # Celery workers are deployed.
    run_inline_worker: bool = True
    worker_interval_seconds: int = 15
    # External sources (Snapshot, DefiLlama) are rate limited; they are not polled per tick.
    source_poll_interval_seconds: int = Field(default=300, ge=1)

    # False closes sign-up; existing accounts keep working.
    registration_enabled: bool = True
    # Comma separated. When set, only these accounts may create scenario signals (which
    # reach every auto-trading user) or add to the shared document base. Empty: nobody.
    operator_emails: str = ""

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Per IP, across all /api routes. One panel page load sends about 30 requests (twice
    # that in the dev server), and every browser tab on one machine shares the IP, so the
    # limit has to leave room for quick refreshes. Logins have their own, stricter limit.
    rate_limit_per_minute: int = 1200

    @field_validator("database_url")
    @classmethod
    def _anchor_sqlite_path(cls, value: str) -> str:
        """A relative path would point to a different database per working directory."""
        if value.startswith(_RELATIVE_SQLITE):
            relative = value.removeprefix(_RELATIVE_SQLITE)
            return f"sqlite+aiosqlite:///{(BACKEND_ROOT / relative).as_posix()}"
        return value

    @field_validator("execution_mode", mode="before")
    @classmethod
    def _refuse_live(cls, value: object) -> object:
        if isinstance(value, str) and value.lower() in {"live", "mainnet", "production"}:
            raise ValueError(
                "EXECUTION_MODE has no live value: use EXECUTION_MODE=testnet, set "
                "LIVE_TRADING_ENABLED=true and add a key marked as a real account"
            )
        return value

    @model_validator(mode="after")
    def _refuse_public_secrets(self) -> "Settings":
        # Development is not an exemption: the quickstart uses real exchange clients.
        if self.execution_mode is ExecutionMode.MOCK or self.environment == "test":
            return self
        examples = {
            "JWT_SECRET": (self.jwt_secret, "fake-development-jwt-secret-change-me-please"),
            "MASTER_ENCRYPTION_KEY": (
                self.master_encryption_key,
                "Y2hhaW5wdWxzZS1kZXYtb25seS1mYWtlLWtleS0wMDA=",
            ),
        }
        for name, (value, example) in examples.items():
            if value.strip() == example:
                raise ValueError(f"{name} must be replaced: public .env.example secret")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def news_feed_list(self) -> tuple[str, ...]:
        return tuple(url.strip() for url in self.news_feeds.split(",") if url.strip())

    @property
    def operator_email_set(self) -> frozenset[str]:
        emails = (email.strip().lower() for email in self.operator_emails.split(","))
        return frozenset(email for email in emails if email)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


def quiet_http_client_logs() -> None:
    """httpx logs every request URL at INFO, and some URLs carry a secret in the path."""
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
