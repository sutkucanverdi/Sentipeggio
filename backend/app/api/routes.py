"""HTTP API."""

import asyncio
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

import httpx
from ccxt.base.errors import AuthenticationError, BaseError, PermissionDenied
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import (
    CurrentUser,
    OperatorUser,
    SessionDep,
    failed_logins,
    limit_login,
    registration_open,
)
from app.api.schemas import (
    AccountPositionOut,
    CandleOut,
    CandlesOut,
    ChannelCreated,
    ChannelIn,
    ChannelOut,
    ClosePositionIn,
    Credentials,
    DemoMoveIn,
    DemoPriceIn,
    DemoSignalIn,
    DexWalletIn,
    DexWalletOut,
    DueDiligenceOut,
    ExchangeAccountOut,
    ExchangeKeyIn,
    ExchangeKeyOut,
    FindingOut,
    IngestResult,
    KillSwitchIn,
    KillSwitchOut,
    ManualTradeIn,
    ManualTradeOut,
    OrderOut,
    PendingEntryOut,
    PnlPoint,
    PnlSummary,
    PositionMark,
    PositionOut,
    ProposalOut,
    RiskFactor,
    RiskProfileIn,
    RiskProfileOut,
    SearchHit,
    SignalOut,
    SimulationIn,
    SystemInfo,
    TestnetMove,
    TestnetReplayIn,
    TextDocumentIn,
    TokenOut,
    TokenResponse,
    UnlockOut,
    UrlDocumentIn,
    UserOut,
    VenuePositionIn,
)
from app.core.config import ExecutionMode, get_settings
from app.core.constants import TESTNET_CHAIN_IDS
from app.core.crypto import fingerprint, get_cipher, mask
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_token,
    hash_password,
    verify_password,
    weak_password,
)
from app.db.base import utcnow
from app.db.session import get_session_factory
from app.dex.wallet import WalletError, checksum, generate_wallet, seal_private_key
from app.intelligence.detectors import AuditEvent, DaoEvent, RawEvent, TransferEvent, UnlockEvent
from app.intelligence.documents import (
    DocumentError,
    extract_html_text,
    extract_pdf_text,
    ingest_document,
    search_chunks,
)
from app.intelligence.embeddings import EmbeddingError
from app.intelligence.market_data import ExchangeMarketData, MarketDataError, MockMarketData
from app.intelligence.public_market import has_public_data
from app.models import (
    AuditFinding,
    AuditLog,
    DaoProposal,
    DexWalletConfig,
    DocumentChunk,
    NotificationChannel,
    Position,
    RiskProfile,
    SignalEvent,
    Token,
    TokenUnlock,
    TradeOrder,
    User,
    UserExchangeKey,
)
from app.models.enums import (
    DocumentSourceType,
    FindingSeverity,
    NotificationKind,
    OrderRole,
    OrderStatus,
    PositionStatus,
    ProposalState,
    SignalDirection,
    SignalStatus,
)
from app.services.notifications import (
    UnsafeUrlError,
    channel_context,
    pin_public_url,
    seal_channel_target,
    validate_public_url,
)
from app.services.orchestrator import (
    LIVE_DISABLED_MESSAGE,
    ManualLevels,
    has_open_trades,
    is_pending_entry,
    seal_credentials,
    user_lock,
)
from app.services.price_sync import sync_real_prices
from app.services.runtime import (
    build_orchestrator,
    build_trading_pipeline,
    get_embedder,
    get_market_data,
    get_notifier,
    get_public_market,
)
from app.trading.cex_executor import (
    LIVE,
    ExchangeCredentials,
    ExchangeSafetyError,
    KeyRejected,
    LiveTradingDisabled,
    create_exchange_client,
    validate_api_key,
)
from app.trading.mock_exchange import move_mock_market
from app.trading.risk import RiskLimits, RiskViolation, simulate_risk

router = APIRouter(prefix="/api/v1")

MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_PAGE_BYTES = 5 * 1024 * 1024


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def _audit(session: AsyncSession, user_id: str, action: str, detail: dict) -> None:
    session.add(
        AuditLog(user_id=user_id, action=action, detail=detail, created_at=datetime.now(UTC))
    )


def signal_out(signal: SignalEvent) -> SignalOut:
    return SignalOut(
        token_symbol=signal.token.symbol,
        **{
            name: getattr(signal, name)
            for name in SignalOut.model_fields
            if name != "token_symbol"
        },
    )


async def _profile(session: AsyncSession, user_id: str) -> RiskProfile:
    profile = await session.get(RiskProfile, user_id)
    if profile is None:
        profile = RiskProfile(user_id=user_id)
        session.add(profile)
        await session.commit()
    return profile


# Auth ---------------------------------------------------------------------------------
@router.post(
    "/auth/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_login), Depends(registration_open)],
)
async def register(body: Credentials, session: SessionDep) -> TokenResponse:
    problem = weak_password(body.password.get_secret_value(), body.email)
    if problem:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, {"code": "weak_password", "message": problem}
        )
    user = User(
        email=body.email.lower(), password_hash=hash_password(body.password.get_secret_value())
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Bu e-posta adresiyle zaten bir hesap var."
        ) from exc
    # Auto trading starts switched off; it is always an explicit user decision.
    session.add(RiskProfile(user_id=user.id, auto_trade_enabled=False))
    await session.commit()
    return TokenResponse(access_token=create_token(user.id))


@router.post("/auth/login", response_model=TokenResponse, dependencies=[Depends(limit_login)])
async def login(body: Credentials, session: SessionDep) -> TokenResponse:
    email = body.email.lower()
    if failed_logins.full(email):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Bu hesap için çok fazla hatalı deneme yapıldı. 15 dakika sonra tekrar deneyin.",
        )
    user = await session.scalar(select(User).where(User.email == email))
    valid = verify_password(
        body.password.get_secret_value(), user.password_hash if user else DUMMY_PASSWORD_HASH
    )
    if user is None or not valid or not user.is_active:
        failed_logins.allow(email)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-posta ya da parola hatalı.")
    failed_logins.forget(email)
    return TokenResponse(access_token=create_token(user.id, user.token_version))


@router.get("/auth/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user


@router.get("/system", response_model=SystemInfo)
async def system_info() -> SystemInfo:
    settings = get_settings()
    return SystemInfo(
        execution_mode=settings.execution_mode.value,
        llm_provider=settings.gemini_model if settings.gemini_api_key else "offline-heuristic",
        live_trading_enabled=settings.live_trading_enabled,
        live_trading_available=settings.live_trading_enabled,
        real_prices=settings.public_market_data,
    )


# Signals ------------------------------------------------------------------------------
@router.get("/signals", response_model=list[SignalOut])
async def list_signals(
    session: SessionDep,
    _user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    signal_status: Annotated[SignalStatus | None, Query(alias="status")] = None,
    symbol: str | None = None,
) -> list[SignalOut]:
    statement = select(SignalEvent).order_by(SignalEvent.created_at.desc()).limit(limit)
    if signal_status is not None:
        statement = statement.where(SignalEvent.status == signal_status)
    if symbol:
        statement = statement.join(Token).where(Token.symbol == symbol.upper())
    return [signal_out(s) for s in (await session.execute(statement)).scalars().all()]


async def signal_updates(
    factory: async_sessionmaker[AsyncSession],
    since: datetime,
    interval: float = 3.0,
    max_cycles: int | None = None,
) -> AsyncIterator[str]:
    """Poll for changed signals, which also sees updates made by other worker processes."""
    cursor = since
    cycles = 0
    while max_cycles is None or cycles < max_cycles:
        async with factory() as session:
            rows = await session.execute(
                select(SignalEvent)
                .where(SignalEvent.updated_at > cursor)
                .order_by(SignalEvent.updated_at)
                .limit(100)
            )
            changed = rows.scalars().all()
        for signal in changed:
            cursor = max(cursor, signal.updated_at)
            yield f"event: signal\ndata: {signal_out(signal).model_dump_json()}\n\n"
        if not changed:
            yield ": keep-alive\n\n"
        cycles += 1
        await asyncio.sleep(interval)


@router.get("/signals/stream")
async def stream_signals(_user: CurrentUser) -> StreamingResponse:
    return StreamingResponse(
        signal_updates(get_session_factory(), utcnow()),
        media_type="text/event-stream",
        headers={"cache-control": "no-store", "x-accel-buffering": "no"},
    )


# Tokens -------------------------------------------------------------------------------
@router.get("/tokens", response_model=list[TokenOut])
async def list_tokens(session: SessionDep, _user: CurrentUser) -> list[Token]:
    rows = await session.execute(
        select(Token).where(Token.is_tracked.is_(True)).order_by(Token.symbol)
    )
    return list(rows.scalars().all())


async def _token_by_symbol(session: AsyncSession, symbol: str) -> Token:
    token = await session.scalar(select(Token).where(Token.symbol == symbol.upper()).limit(1))
    if token is None:
        raise _not_found("token")
    return token


def _risk_factors(
    token: Token, unlocks: list[TokenUnlock], findings: list[AuditFinding]
) -> list[RiskFactor]:
    """Transparent additive score: every point is attributable to a listed reason."""
    factors: list[RiskFactor] = []
    open_findings = [f for f in findings if not f.is_resolved]
    weights = {FindingSeverity.CRITICAL: 40, FindingSeverity.HIGH: 20, FindingSeverity.MEDIUM: 5}
    labels = {
        FindingSeverity.CRITICAL: "kritik",
        FindingSeverity.HIGH: "yüksek",
        FindingSeverity.MEDIUM: "orta",
    }
    for severity, points in weights.items():
        count = sum(f.severity is severity for f in open_findings)
        if count:
            factors.append(
                RiskFactor(
                    label=f"{count} çözülmemiş {labels[severity]} bulgu", points=points * count
                )
            )
    if not findings:
        factors.append(RiskFactor(label="Kayıtlı audit yok", points=25))

    horizon = utcnow() + timedelta(days=30)
    upcoming = sum((u.value_usd for u in unlocks if u.unlock_at <= horizon), Decimal(0))
    if token.market_cap_usd and upcoming:
        share = upcoming / token.market_cap_usd
        if share >= Decimal("0.01"):
            factors.append(
                RiskFactor(
                    label=f"Piyasa değerinin %{share * 100:.1f} kadarı 30 günde açılıyor",
                    points=min(35, int(share * 500)),
                )
            )
    return factors


@router.get("/tokens/{symbol}/candles", response_model=CandlesOut)
async def token_candles(
    symbol: str,
    session: SessionDep,
    _user: CurrentUser,
    timeframe: Annotated[Literal["15m", "1h", "4h", "1d"], Query()] = "1h",
    limit: Annotated[int, Query(ge=20, le=500)] = 120,
) -> CandlesOut:
    token = await _token_by_symbol(session, symbol)
    market = get_market_data()
    public = get_public_market()
    # The chart always shows the real market for the major coins: in mock mode the demo
    # market follows it, and the testnet's own order book is thin and often slow.
    real = public is not None and has_public_data(token.symbol)
    try:
        if real:
            candles = await public.candles(token.symbol, timeframe, limit)
        else:
            candles = await market.candles(token, timeframe, limit)
    except MarketDataError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return CandlesOut(
        symbol=token.symbol,
        timeframe=timeframe,
        simulated=isinstance(market, MockMarketData) and not real,
        candles=[
            CandleOut(
                time=c.time, open=c.open, high=c.high, low=c.low, close=c.close, volume=c.volume
            )
            for c in candles
        ],
    )


@router.get("/tokens/{symbol}/due-diligence", response_model=DueDiligenceOut)
async def due_diligence(symbol: str, session: SessionDep, _user: CurrentUser) -> DueDiligenceOut:
    token = await _token_by_symbol(session, symbol)

    async def fetch(model, order):  # noqa: ANN001, ANN202
        rows = await session.execute(
            select(model).where(model.token_id == token.id).order_by(order)
        )
        return list(rows.scalars().all())

    now = utcnow()
    unlocks = [u for u in await fetch(TokenUnlock, TokenUnlock.unlock_at) if u.unlock_at >= now]
    proposals = await fetch(DaoProposal, DaoProposal.created_at.desc())
    findings = await fetch(AuditFinding, AuditFinding.created_at.desc())
    signals = await session.execute(
        select(SignalEvent)
        .where(SignalEvent.token_id == token.id)
        .order_by(SignalEvent.created_at.desc())
        .limit(10)
    )
    documents = await session.scalar(
        select(func.count()).select_from(DocumentChunk).where(DocumentChunk.token_id == token.id)
    )
    factors = _risk_factors(token, unlocks, findings)
    return DueDiligenceOut(
        token=TokenOut.model_validate(token),
        risk_score=min(100, sum(f.points for f in factors)),
        risk_factors=factors,
        unlocks=[UnlockOut.model_validate(u) for u in unlocks],
        proposals=[ProposalOut.model_validate(p) for p in proposals],
        findings=[FindingOut.model_validate(f) for f in findings],
        recent_signals=[signal_out(s) for s in signals.scalars().all()],
        document_count=documents or 0,
    )


async def _ingest(
    session: AsyncSession, token: Token, text: str, source: str, uri: str, title: str
) -> IngestResult:
    try:
        added = await ingest_document(
            session, get_embedder(), text, DocumentSourceType(source), uri, title, token.id
        )
    except DocumentError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except EmbeddingError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "embedding service failed") from exc
    return IngestResult(chunks_added=added)


@router.post("/tokens/{symbol}/documents/text", response_model=IngestResult)
async def ingest_text(
    symbol: str, body: TextDocumentIn, session: SessionDep, _user: OperatorUser
) -> IngestResult:
    token = await _token_by_symbol(session, symbol)
    return await _ingest(session, token, body.text, body.source_type, "manual", body.title)


def page_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20, follow_redirects=False)


def _is_text_page(content_type: str) -> bool:
    media_type = content_type.split(";", 1)[0].strip().lower()
    return media_type.startswith("text/") or media_type == "application/xhtml+xml"


async def fetch_page_text(url: str) -> str:
    """Download a public text page, bounded in size, from the address that was vetted."""
    try:
        target = await pin_public_url(url)
    except UnsafeUrlError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    too_large = HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "page is too large")
    try:
        async with (
            page_client() as client,
            client.stream(
                "GET", target.url, headers=target.headers, extensions=target.extensions
            ) as response,
        ):
            response.raise_for_status()
            if not _is_text_page(response.headers.get("content-type", "")):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "URL does not serve a text page"
                )
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_PAGE_BYTES:
                raise too_large
            # Counted after decompression, so a small compressed body cannot expand freely.
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_PAGE_BYTES:
                    raise too_large
            encoding = response.charset_encoding or "utf-8"
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "could not fetch the page") from exc
    try:
        return body.decode(encoding, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


@router.post("/tokens/{symbol}/documents/url", response_model=IngestResult)
async def ingest_url(
    symbol: str, body: UrlDocumentIn, session: SessionDep, _user: OperatorUser
) -> IngestResult:
    token = await _token_by_symbol(session, symbol)
    text = await fetch_page_text(body.url)
    return await _ingest(
        session, token, extract_html_text(text), body.source_type, body.url, body.title
    )


@router.post("/tokens/{symbol}/documents/pdf", response_model=IngestResult)
async def ingest_pdf(
    symbol: str,
    session: SessionDep,
    _user: OperatorUser,
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form(max_length=300)] = "",
) -> IngestResult:
    token = await _token_by_symbol(session, symbol)
    data = await file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "PDF is too large")
    try:
        text = await asyncio.to_thread(extract_pdf_text, data)
    except DocumentError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    name = title or file.filename or "audit.pdf"
    return await _ingest(session, token, text, "audit", file.filename or "upload.pdf", name)


@router.get("/tokens/{symbol}/search", response_model=list[SearchHit])
async def search_documents(
    symbol: str,
    session: SessionDep,
    _user: CurrentUser,
    q: Annotated[str, Query(min_length=2, max_length=500)],
) -> list[SearchHit]:
    token = await _token_by_symbol(session, symbol)
    hits = await search_chunks(session, get_embedder(), q, token.id)
    return [
        SearchHit(id=h.id, title=h.title, source_uri=h.source_uri, content=h.content, score=h.score)
        for h in hits
    ]


# Credentials --------------------------------------------------------------------------
@router.get("/exchange-keys", response_model=list[ExchangeKeyOut])
async def list_exchange_keys(session: SessionDep, user: CurrentUser) -> list[UserExchangeKey]:
    rows = await session.execute(
        select(UserExchangeKey).where(UserExchangeKey.user_id == user.id)
    )
    return list(rows.scalars().all())


def _live_disabled() -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        {"code": "live_disabled", "message": LIVE_DISABLED_MESSAGE},
    )


@router.post(
    "/exchange-keys", response_model=ExchangeKeyOut, status_code=status.HTTP_201_CREATED
)
async def add_exchange_key(
    body: ExchangeKeyIn, session: SessionDep, user: CurrentUser
) -> UserExchangeKey:
    settings = get_settings()
    if body.environment == LIVE and not settings.live_trading_enabled:
        _audit(session, user.id, "exchange_key_rejected", {"code": "live_disabled"})
        await session.commit()
        raise _live_disabled()
    credentials = ExchangeCredentials(
        body.api_key.get_secret_value(),
        body.api_secret.get_secret_value(),
        body.passphrase.get_secret_value() if body.passphrase else None,
    )
    try:
        client = create_exchange_client(
            body.exchange, credentials, settings.execution_mode, body.environment
        )
    except LiveTradingDisabled as exc:
        raise _live_disabled() from exc
    try:
        permissions = await validate_api_key(
            client,
            body.exchange,
            settings.allow_unverified_permissions_on_sandbox,
            body.environment,
        )
    except KeyRejected as exc:
        _audit(session, user.id, "exchange_key_rejected", {"code": exc.code})
        await session.commit()
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, {"code": exc.code, "message": exc.message}
        ) from exc
    finally:
        await client.close()

    key = UserExchangeKey(
        user_id=user.id,
        exchange=body.exchange,
        environment=body.environment,
        label=body.label,
        key_fingerprint=fingerprint(credentials.api_key),
        key_preview=mask(credentials.api_key),
        permissions={"verified": permissions.verified, "detail": permissions.detail},
        can_withdraw=False,
        validated_at=utcnow(),
        **seal_credentials(get_cipher(), user.id, body.exchange, credentials),
    )
    session.add(key)
    _audit(
        session,
        user.id,
        "exchange_key_added",
        {"exchange": body.exchange.value, "environment": body.environment},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "this label is already in use") from exc
    return key


# Checked in order: PermissionDenied is a subclass of AuthenticationError in ccxt.
_ACCOUNT_ERRORS: dict[type[BaseError], tuple[str, str]] = {
    PermissionDenied: (
        "futures_permission_missing",
        "Bu anahtarın vadeli işlem (Futures) izni yok. Borsada API anahtarı ayarlarından "
        "vadeli işlem iznini açın.",
    ),
    AuthenticationError: (
        "invalid_credentials",
        "Borsa bu API anahtarını kabul etmedi. Anahtar silinmiş, hatalı kopyalanmış, başka "
        "bir ortama (testnet / gerçek hesap) ait, vadeli işlem izni kapalı ya da IP "
        "kısıtlamasına takılmış olabilir.",
    ),
}


@router.get("/exchange-keys/{key_id}/account", response_model=ExchangeAccountOut)
async def exchange_account(
    key_id: str, session: SessionDep, user: CurrentUser
) -> ExchangeAccountOut:
    """Balance and open positions straight from the venue, for this key's environment."""
    key = await session.get(UserExchangeKey, key_id)
    if key is None or key.user_id != user.id:
        raise _not_found("key")
    orchestrator = build_orchestrator(session)
    try:
        overview = await orchestrator.account_overview(key)
    except (RiskViolation, LiveTradingDisabled) as exc:
        raise _live_disabled() from exc
    except ExchangeSafetyError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {"code": "unsafe_client", "message": "Borsa bağlantısı güvenli kurulamadı."},
        ) from exc
    except BaseError as exc:
        code, message = next(
            (found for kind, found in _ACCOUNT_ERRORS.items() if isinstance(exc, kind)),
            (
                "exchange_unavailable",
                "Borsaya şu an ulaşılamadı ya da borsa isteği reddetti. Biraz sonra tekrar "
                "deneyin.",
            ),
        )
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, {"code": code, "message": message}
        ) from exc
    tracked = await orchestrator.tracked_symbols(user.id, key.id)
    return ExchangeAccountOut(
        exchange=key.exchange,
        environment=key.environment,
        equity_usdt=overview["equity"],
        available_usdt=overview["available"],
        positions=[
            AccountPositionOut(**p, tracked=p["symbol"] in tracked) for p in overview["positions"]
        ],
        checked_at=utcnow(),
    )


@router.post("/exchange-keys/{key_id}/positions/close", status_code=status.HTTP_204_NO_CONTENT)
async def close_venue_position(
    key_id: str, body: VenuePositionIn, session: SessionDep, user: CurrentUser
) -> None:
    """Close a position the exchange reports but the app does not manage."""
    key = await session.get(UserExchangeKey, key_id)
    if key is None or key.user_id != user.id:
        raise _not_found("key")
    try:
        closed = await build_orchestrator(session).close_venue_position(key, body.symbol)
    except RiskViolation as exc:
        raise _risk_error(exc) from exc
    except (BaseError, ExchangeSafetyError) as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {
                "code": "exchange_unavailable",
                "message": "Borsa kapatma isteğini onaylamadı. Pozisyonu borsada kontrol edin.",
            },
        ) from exc
    if not closed:
        raise _not_found("position")


@router.delete("/exchange-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_exchange_key(key_id: str, session: SessionDep, user: CurrentUser) -> None:
    key = await session.get(UserExchangeKey, key_id)
    if key is None or key.user_id != user.id:
        raise _not_found("key")
    async with user_lock(user.id):
        # Without its key a trade can no longer be watched, protected or closed from here.
        if await has_open_trades(session, user.id, key.id):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {
                    "code": "open_trades",
                    "message": "Bu bağlantıyla açılmış işleminiz ya da bekleyen emriniz var. "
                    "Önce onları kapatın.",
                },
            )
        await session.delete(key)
        _audit(session, user.id, "exchange_key_deleted", {"exchange": key.exchange.value})
        await session.commit()


@router.get("/dex-wallets", response_model=list[DexWalletOut])
async def list_wallets(session: SessionDep, user: CurrentUser) -> list[DexWalletConfig]:
    rows = await session.execute(
        select(DexWalletConfig).where(DexWalletConfig.user_id == user.id)
    )
    return list(rows.scalars().all())


@router.post("/dex-wallets", response_model=DexWalletOut, status_code=status.HTTP_201_CREATED)
async def add_wallet(
    body: DexWalletIn, session: SessionDep, user: CurrentUser
) -> DexWalletConfig:
    if body.chain_id not in TESTNET_CHAIN_IDS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "only testnet chains are available"
        )
    try:
        private_key = (
            body.private_key.get_secret_value() if body.private_key else generate_wallet()[1]
        )
        address, sealed = seal_private_key(get_cipher(), user.id, private_key)
        router_address = checksum(body.router_address)
    except WalletError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    wallet = DexWalletConfig(
        user_id=user.id,
        label=body.label,
        chain_id=body.chain_id,
        address=address,
        private_key_enc=sealed,
        router_address=router_address,
        max_slippage_bps=body.max_slippage_bps,
        max_gas_gwei=body.max_gas_gwei,
    )
    session.add(wallet)
    _audit(session, user.id, "dex_wallet_added", {"chain_id": body.chain_id, "address": address})
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "wallet already exists") from exc
    return wallet


@router.delete("/dex-wallets/{wallet_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_wallet(wallet_id: str, session: SessionDep, user: CurrentUser) -> None:
    wallet = await session.get(DexWalletConfig, wallet_id)
    if wallet is None or wallet.user_id != user.id:
        raise _not_found("wallet")
    await session.delete(wallet)
    _audit(session, user.id, "dex_wallet_deleted", {"address": wallet.address})
    await session.commit()


# Risk ---------------------------------------------------------------------------------
@router.get("/risk/profile", response_model=RiskProfileOut)
async def get_risk_profile(session: SessionDep, user: CurrentUser) -> RiskProfile:
    return await _profile(session, user.id)


@router.put("/risk/profile", response_model=RiskProfileOut)
async def update_risk_profile(
    body: RiskProfileIn, session: SessionDep, user: CurrentUser
) -> RiskProfile:
    profile = await _profile(session, user.id)
    if body.auto_trade_enabled and profile.kill_switch_active:
        raise HTTPException(status.HTTP_409_CONFLICT, "release the kill switch first")
    for name, value in body.model_dump().items():
        setattr(profile, name, value)
    _audit(session, user.id, "risk_profile_updated", body.model_dump(mode="json"))
    await session.commit()
    return profile


@router.post("/risk/kill-switch", response_model=KillSwitchOut)
async def kill_switch(
    body: KillSwitchIn, session: SessionDep, user: CurrentUser
) -> KillSwitchOut:
    profile = await _profile(session, user.id)
    if body.active:
        outcome = await build_orchestrator(session).activate_kill_switch(user.id)
        return KillSwitchOut(kill_switch_active=True, **outcome)
    # Release only unblocks; auto trading stays off until it is enabled again on purpose.
    profile.kill_switch_active = False
    profile.kill_switch_at = None
    _audit(session, user.id, "kill_switch_released", {})
    await session.commit()
    return KillSwitchOut(kill_switch_active=False)


@router.post("/risk/simulate")
async def simulate(body: SimulationIn, session: SessionDep, user: CurrentUser) -> dict:
    profile = await _profile(session, user.id)
    limits = RiskLimits.from_profile(profile)
    leverage = min(body.leverage, limits.max_leverage)
    result = await asyncio.to_thread(
        simulate_risk,
        limits,
        body.starting_equity,
        body.tp1_probability,
        body.tp2_given_tp1_probability,
        leverage,
        body.trades,
        body.paths,
        fee_rate=float(get_settings().exchange_fee_rate),
        seed=body.seed,
    )
    return {
        "paths": result.paths,
        "trades_per_path": result.trades_per_path,
        "expected_per_trade_pct": result.expected_per_trade_pct,
        "median_final_equity": result.median_final_equity,
        "p05_final_equity": result.p05_final_equity,
        "p95_final_equity": result.p95_final_equity,
        "median_max_drawdown_pct": result.median_max_drawdown_pct,
        "p95_max_drawdown_pct": result.p95_max_drawdown_pct,
        "probability_of_loss": result.probability_of_loss,
        "probability_of_halving": result.probability_of_halving,
        "curves": result.equity_percentile_curves,
    }


# Trades -------------------------------------------------------------------------------
@router.get("/trades/orders", response_model=list[OrderOut])
async def list_orders(
    session: SessionDep,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    symbol: Annotated[str | None, Query(max_length=64)] = None,
) -> list[TradeOrder]:
    statement = (
        select(TradeOrder)
        .where(TradeOrder.user_id == user.id)
        .order_by(TradeOrder.created_at.desc())
        .limit(limit)
    )
    if symbol is not None:
        statement = statement.where(TradeOrder.symbol == symbol)
    rows = await session.execute(statement)
    return list(rows.scalars().all())


@router.get("/trades/positions/live", response_model=list[PositionMark])
async def live_positions(session: SessionDep, user: CurrentUser) -> list[dict]:
    """Live price and unrealized result (net of fees) of each open position."""
    return await build_orchestrator(session).live_marks(user.id)


@router.get("/trades/positions", response_model=list[PositionOut])
async def list_positions(
    session: SessionDep,
    user: CurrentUser,
    position_status: Annotated[PositionStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[Position]:
    statement = (
        select(Position)
        .where(Position.user_id == user.id)
        .order_by(Position.opened_at.desc())
        .limit(limit)
    )
    if position_status is not None:
        statement = statement.where(Position.status == position_status)
    return list((await session.execute(statement)).scalars().all())


def _risk_error(exc: RiskViolation) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, {"code": exc.code, "message": str(exc)})


@router.post("/trades/manual", response_model=ManualTradeOut)
async def manual_trade(
    body: ManualTradeIn, session: SessionDep, user: CurrentUser
) -> ManualTradeOut:
    """Open a trade by hand. Every risk rule still applies; only the signal gate is skipped."""
    token = await _token_by_symbol(session, body.symbol)
    await _profile(session, user.id)
    # Mock mode: a demo BTC/ETH/SOL trade fills at the real price of this moment.
    await sync_real_prices(session, [token.symbol])
    orchestrator = build_orchestrator(session)
    try:
        outcome = await orchestrator.open_manual(
            user.id,
            token,
            SignalDirection(body.direction),
            body.leverage,
            body.request_id,
            ManualLevels(
                margin_usdt=body.margin_usdt,
                stop_loss_pct=body.stop_loss_pct,
                tp1_pct=body.tp1_pct,
                tp2_pct=body.tp2_pct,
                limit_price=body.limit_price,
            ),
        )
    except RiskViolation as exc:
        raise _risk_error(exc) from exc
    position = await session.get(Position, outcome.position_id) if outcome.position_id else None
    return ManualTradeOut(
        status=outcome.status,
        reason=outcome.reason,
        position=PositionOut.model_validate(position) if position else None,
    )


@router.get("/trades/orders/pending", response_model=list[PendingEntryOut])
async def pending_entries(session: SessionDep, user: CurrentUser) -> list[PendingEntryOut]:
    """Limit entries resting on the exchange; each gets its bracket when it fills."""
    rows = await session.execute(
        select(TradeOrder)
        .where(
            TradeOrder.user_id == user.id,
            TradeOrder.role == OrderRole.ENTRY,
            TradeOrder.status == OrderStatus.OPEN,
            TradeOrder.position_id.is_(None),
        )
        .order_by(TradeOrder.created_at.desc())
    )
    out: list[PendingEntryOut] = []
    for order in rows.scalars().all():
        if not is_pending_entry(order):
            continue
        meta = order.meta
        limits = meta.get("limits") or {}
        out.append(
            PendingEntryOut(
                id=order.id,
                symbol=order.symbol,
                direction=meta["direction"],
                price=order.price,
                amount=order.amount,
                filled_amount=order.filled_amount,
                leverage=int(meta["leverage"]),
                stop_loss_pct=Decimal(limits["stop_loss_pct"]),
                tp1_pct=Decimal(limits["tp1_pct"]),
                tp2_pct=Decimal(limits["tp2_pct"]),
                created_at=order.created_at,
            )
        )
    return out


@router.post("/trades/orders/{order_id}/cancel", response_model=ManualTradeOut)
async def cancel_pending_entry(
    order_id: str, session: SessionDep, user: CurrentUser
) -> ManualTradeOut:
    """Withdraw a resting limit entry; a part that filled first keeps its bracket."""
    try:
        outcome = await build_orchestrator(session).cancel_pending_entry(user.id, order_id)
    except RiskViolation as exc:
        if exc.code == "order_not_found":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "order not found") from exc
        raise _risk_error(exc) from exc
    position = await session.get(Position, outcome.position_id) if outcome.position_id else None
    return ManualTradeOut(
        status=outcome.status,
        reason=outcome.reason,
        position=PositionOut.model_validate(position) if position else None,
    )


@router.post("/trades/positions/{position_id}/close", response_model=PositionOut)
async def close_position(
    position_id: str,
    session: SessionDep,
    user: CurrentUser,
    body: ClosePositionIn | None = None,
) -> Position:
    """Close a position, or part of it; the rest keeps a re-sized stop and take-profits."""
    body = body or ClosePositionIn()
    try:
        return await build_orchestrator(session).reduce_position(
            user.id, position_id, body.fraction, body.request_id
        )
    except LookupError as exc:
        raise _not_found("position") from exc
    except RiskViolation as exc:
        raise _risk_error(exc) from exc


def summarize_pnl(closed: list[Position], open_count: int) -> PnlSummary:
    ordered = sorted(closed, key=lambda p: p.closed_at)
    wins = [p.realized_pnl_usd for p in ordered if p.realized_pnl_usd > 0]
    losses = [p.realized_pnl_usd for p in ordered if p.realized_pnl_usd < 0]
    running, peak, worst = Decimal(0), Decimal(0), Decimal(0)
    curve: list[PnlPoint] = []
    for position in ordered:
        running += position.realized_pnl_usd
        peak = max(peak, running)
        worst = max(worst, peak - running)
        curve.append(PnlPoint(time=position.closed_at, cumulative_pnl=running))
    decided = len(wins) + len(losses)
    gross_loss = -sum(losses, Decimal(0))
    return PnlSummary(
        total_realized_usd=running,
        total_fees_usd=sum((p.fees_usd for p in ordered), Decimal(0)),
        closed_trades=len(ordered),
        wins=len(wins),
        losses=len(losses),
        win_rate=len(wins) / decided if decided else 0.0,
        average_win_usd=sum(wins, Decimal(0)) / len(wins) if wins else Decimal(0),
        average_loss_usd=sum(losses, Decimal(0)) / len(losses) if losses else Decimal(0),
        profit_factor=float(sum(wins, Decimal(0)) / gross_loss) if gross_loss else None,
        max_drawdown_usd=worst,
        open_positions=open_count,
        curve=curve,
    )


@router.get("/trades/pnl", response_model=PnlSummary)
async def pnl(session: SessionDep, user: CurrentUser) -> PnlSummary:
    rows = await session.execute(select(Position).where(Position.user_id == user.id))
    positions = list(rows.scalars().all())
    closed = [p for p in positions if p.status is PositionStatus.CLOSED]
    return summarize_pnl(closed, len(positions) - len(closed))


# Notifications ------------------------------------------------------------------------
@router.get("/notifications", response_model=list[ChannelOut])
async def list_channels(session: SessionDep, user: CurrentUser) -> list[NotificationChannel]:
    rows = await session.execute(
        select(NotificationChannel).where(NotificationChannel.user_id == user.id)
    )
    return list(rows.scalars().all())


@router.post("/notifications", response_model=ChannelCreated, status_code=status.HTTP_201_CREATED)
async def add_channel(body: ChannelIn, session: SessionDep, user: CurrentUser) -> ChannelCreated:
    target = body.target.get_secret_value()
    cipher = get_cipher()
    signing_secret: str | None = None
    if body.kind is NotificationKind.WEBHOOK:
        try:
            await validate_public_url(target)
        except UnsafeUrlError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        signing_secret = secrets.token_urlsafe(32)
    channel = NotificationChannel(
        user_id=user.id,
        kind=body.kind,
        label=body.label,
        target_enc=seal_channel_target(cipher, user.id, body.kind.value, target),
        signing_secret_enc=(
            cipher.encrypt(signing_secret, channel_context(user.id, "webhook-secret"))
            if signing_secret
            else None
        ),
    )
    session.add(channel)
    await session.commit()
    return ChannelCreated(
        id=channel.id,
        kind=channel.kind,
        label=channel.label,
        is_active=channel.is_active,
        signing_secret=signing_secret,
    )


@router.delete("/notifications/{channel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_channel(channel_id: str, session: SessionDep, user: CurrentUser) -> None:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None or channel.user_id != user.id:
        raise _not_found("channel")
    await session.delete(channel)
    await session.commit()


@router.post("/notifications/test")
async def test_channels(session: SessionDep, user: CurrentUser) -> dict:
    delivered = await get_notifier().notify_user(
        session, user.id, "test", "Deneme bildirimi: bu kanal çalışıyor."
    )
    return {"delivered": delivered}


# Demo (mock mode only) ----------------------------------------------------------------
def _require_mock() -> MockMarketData:
    market = get_market_data()
    if get_settings().execution_mode is not ExecutionMode.MOCK or not isinstance(
        market, MockMarketData
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "demo endpoints exist only in mock mode")
    return market


def scenario_event(
    scenario: str,
    token: Token,
    now: datetime,
    source: str,
    reference_price: Decimal | None = None,
) -> RawEvent:
    """The four canned scenarios, shared by the mock simulator and the testnet replay."""
    unique = secrets.token_hex(4)
    common = {"token_symbol": token.symbol, "source": source, "observed_at": now}
    common["reference_price"] = reference_price
    events = {
        "unlock": lambda: UnlockEvent(
            **common,
            unlock_at=now + timedelta(hours=1, seconds=int(unique, 16) % 3000),
            value_usd=Decimal(20_000_000),
            category="team",
            market_cap_usd=token.market_cap_usd,
            exchange_transfer_usd=Decimal(8_000_000),
        ),
        "dao": lambda: DaoEvent(
            **common,
            proposal_id=f"{source}-{unique}",
            title="Activate protocol revenue buyback",
            state=ProposalState.PASSED,
            approval_ratio=Decimal("0.98"),
            category="buyback",
        ),
        "whale": lambda: TransferEvent(
            **common,
            tx_hash=f"0x{source}{unique}",
            value_usd=Decimal(12_000_000),
            to_exchange=True,
        ),
        "audit": lambda: AuditEvent(
            **common,
            finding_id=f"{source}-{unique}",
            auditor="Scenario Auditor",
            severity=FindingSeverity.CRITICAL,
            title="Unprotected upgrade path",
        ),
    }
    return events[scenario]()


async def _process_scenario(session: AsyncSession, event: RawEvent, now: datetime) -> SignalOut:
    signal = await build_trading_pipeline(session).process(event, now)
    if signal is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "event produced no signal")
    return signal_out(signal)


@router.post("/demo/signals", response_model=SignalOut, status_code=status.HTTP_201_CREATED)
async def demo_signal(body: DemoSignalIn, session: SessionDep, _user: OperatorUser) -> SignalOut:
    market = _require_mock()
    token = await _token_by_symbol(session, body.symbol)
    now = utcnow()
    market.set_price(token.symbol, token.price_usd or Decimal(1))
    return await _process_scenario(session, scenario_event(body.scenario, token, now, "demo"), now)


@router.post("/demo/signals/{signal_id}/market-move", response_model=SignalOut)
async def demo_market_move(
    signal_id: str, body: DemoMoveIn, session: SessionDep, _user: OperatorUser
) -> SignalOut:
    """Move the simulated market, then run the same checks the worker runs."""
    market = _require_mock()
    signal = await session.get(SignalEvent, signal_id)
    if signal is None:
        raise _not_found("signal")
    if signal.baseline_price is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "signal has no price baseline")
    sign = 1 if signal.direction is SignalDirection.LONG else -1
    if not body.with_signal:
        sign = -sign
    price = signal.baseline_price * (1 + sign * body.move_pct)
    market.set_price(signal.token.symbol, price)
    if signal.token.cex_symbol:
        move_mock_market(signal.token.cex_symbol, float(price))
    await build_trading_pipeline(session).recheck_pending()
    await session.refresh(signal)
    return signal_out(signal)


# Testnet scenario replay ----------------------------------------------------------------
def _require_testnet() -> ExchangeMarketData:
    market = get_market_data()
    if get_settings().execution_mode is not ExecutionMode.TESTNET or not isinstance(
        market, ExchangeMarketData
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "replay exists only in testnet mode")
    return market


@router.get("/testnet/moves", response_model=list[TestnetMove])
async def testnet_moves(
    session: SessionDep,
    _user: CurrentUser,
    hours: Annotated[int, Query(ge=1, le=168)] = 24,
) -> list[TestnetMove]:
    """Real price change per tracked market, so a replay can be judged before it runs."""
    market = _require_testnet()
    tokens = await session.scalars(
        select(Token).where(Token.is_tracked.is_(True), Token.cex_symbol.is_not(None))
    )
    since = utcnow() - timedelta(hours=hours)

    async def measure(token: Token) -> TestnetMove:
        row = TestnetMove(symbol=token.symbol, cex_symbol=token.cex_symbol, hours=hours)
        try:
            then = await market.price_at(token, since)
            now = (await market.snapshot(token)).price
        except MarketDataError as exc:
            row.error = str(exc)
            return row
        row.price_then, row.price_now, row.move = then, now, (now - then) / then
        return row

    return list(await asyncio.gather(*(measure(token) for token in tokens.all())))


@router.post(
    "/testnet/replay", response_model=SignalOut, status_code=status.HTTP_201_CREATED
)
async def testnet_replay(
    body: TestnetReplayIn, session: SessionDep, _user: OperatorUser
) -> SignalOut:
    """Run a scenario dated ``hours`` ago through the real pipeline.

    The price at that time becomes the baseline, so the 2% rule is judged on what the
    market really did since. Nothing about the rule, the LLM or execution is relaxed.
    """
    market = _require_testnet()
    token = await _token_by_symbol(session, body.symbol)
    now = utcnow()
    try:
        reference = await market.price_at(token, now - timedelta(hours=body.hours))
    except MarketDataError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    event = scenario_event(body.scenario, token, now, "testnet-replay", reference)
    return await _process_scenario(session, event, now)


@router.post("/demo/price")
async def demo_price(body: DemoPriceIn, session: SessionDep, _user: OperatorUser) -> dict:
    market = _require_mock()
    token = await _token_by_symbol(session, body.symbol)
    market.set_price(token.symbol, body.price)
    if token.cex_symbol:
        move_mock_market(token.cex_symbol, float(body.price))
    await build_orchestrator(session).settle_pending_entries()
    managed = await build_orchestrator(session).manage_open_positions()
    return {"managed": managed}

