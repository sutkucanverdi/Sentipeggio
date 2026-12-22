"""Non-custodial CEX execution through ccxt.

Every key belongs to one environment: "testnet" (the venue's sandbox, play money) or
"live" (real money). A testnet key always runs against a proven sandbox client; a live
key never does, and live clients exist only while the server runs with
LIVE_TRADING_ENABLED=true. Withdraw-capable keys are refused in both.
"""

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any, TypeVar
from urllib.parse import urlsplit
from uuid import uuid4

import ccxt.async_support as ccxt_async
from ccxt.base.errors import (
    AuthenticationError,
    BaseError,
    ExchangeNotAvailable,
    MarginModeAlreadySet,
    NetworkError,
    NotSupported,
    OrderNotFound,
    PermissionDenied,
    RateLimitExceeded,
    RequestTimeout,
)

from app.core.config import ExecutionMode, get_settings
from app.core.crypto import fingerprint
from app.models.enums import Exchange, OrderRole, SignalDirection
from app.trading.mock_exchange import get_mock_exchange
from app.trading.risk import (
    Bracket,
    DepthAssessment,
    ExecutionStyle,
    PositionSize,
    RiskLimits,
    RiskViolation,
    assess_order_book,
    build_bracket,
    size_position,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")
_TRANSIENT = (NetworkError, ExchangeNotAvailable, RateLimitExceeded, RequestTimeout)
_FILL_POLL_ATTEMPTS = 5
_TERMINAL = ("closed", "canceled", "cancelled", "rejected", "expired")
_ZERO = Decimal(0)


@dataclass(frozen=True, slots=True, repr=False)
class ExchangeCredentials:
    api_key: str
    api_secret: str
    passphrase: str | None = None

    def __repr__(self) -> str:
        return "ExchangeCredentials(***)"


class ExchangeSafetyError(RuntimeError):
    """The client could not be proven to point at the environment its key belongs to."""


TESTNET = "testnet"
LIVE = "live"
ENVIRONMENTS = (TESTNET, LIVE)


class LiveTradingDisabled(ExchangeSafetyError):
    """A live key was used while the server runs without LIVE_TRADING_ENABLED."""


def live_trading_enabled() -> bool:
    return bool(get_settings().live_trading_enabled)


def _client_options(exchange: Exchange) -> dict[str, Any]:
    options: dict[str, Any] = {"defaultType": "swap"}
    if exchange is Exchange.BINANCE:
        # USDT-M futures only: skips the spot and coin-M market lists the bot never uses.
        options["fetchMarkets"] = {"types": ["linear"]}
    return options


def create_exchange_client(
    exchange: Exchange,
    credentials: ExchangeCredentials,
    mode: ExecutionMode,
    environment: str = TESTNET,
) -> Any:
    """A client for one key. ``environment`` is the key's own: "testnet" or "live"."""
    if environment not in ENVIRONMENTS:
        raise ExchangeSafetyError(f"unknown environment {environment!r}")
    if environment == LIVE and not live_trading_enabled():
        raise LiveTradingDisabled("live trading is disabled on this server")

    if mode is ExecutionMode.MOCK:
        mock = get_mock_exchange(exchange.value, fingerprint(credentials.api_key))
        # Lets the mock flow show the rejection path from the UI with a throwaway key.
        mock.can_withdraw = "withdraw" in credentials.api_key.lower()
        mock.auth_valid = "invalid" not in credentials.api_key.lower()
        return mock

    client_cls = getattr(ccxt_async, exchange.value)
    client = client_cls(
        {
            "apiKey": credentials.api_key,
            "secret": credentials.api_secret,
            "password": credentials.passphrase,
            "enableRateLimit": True,
            "timeout": 10_000,
            "options": _client_options(exchange),
        }
    )
    if environment == TESTNET:
        if exchange is Exchange.BINANCE:
            # ccxt dropped Binance's old futures testnet; Demo Trading replaced it.
            client.enable_demo_trading(True)
            if not is_binance_demo(client):
                raise ExchangeSafetyError("binance: demo trading could not be enabled")
            return client
        client.set_sandbox_mode(True)
        if client.isSandboxModeEnabled is not True:
            raise ExchangeSafetyError(f"{exchange.value}: sandbox mode could not be enabled")
        return client

    # Live: the default endpoints. A live key must never be sent to a sandbox, and a
    # client that claims to be a sandbox here is refused rather than trusted.
    if getattr(client, "isSandboxModeEnabled", False) or _demo_flag(client):
        raise ExchangeSafetyError(f"{exchange.value}: live client is in sandbox mode")
    if "testnet" in str(client.urls.get("api")).lower():
        raise ExchangeSafetyError(f"{exchange.value}: live client points at a testnet")
    return client


@dataclass(frozen=True, slots=True)
class ApiPermissions:
    can_trade: bool
    can_withdraw: bool
    verified: bool
    detail: dict


class KeyRejected(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


async def _binance_permissions(client: Any) -> ApiPermissions:
    data = await client.sapi_get_account_apirestrictions()
    # Internal transfers move funds to other accounts, so they count as withdrawal.
    can_withdraw = bool(data.get("enableWithdrawals") or data.get("enableInternalTransfer"))
    can_trade = bool(data.get("enableSpotAndMarginTrading") or data.get("enableFutures"))
    return ApiPermissions(can_trade, can_withdraw, True, dict(data))


def _check_binance_live(permissions: ApiPermissions) -> ApiPermissions:
    """Real money trades USDT-M futures only, so the futures scope itself is required."""
    detail = dict(permissions.detail)
    if not detail.get("enableFutures"):
        raise KeyRejected(
            "futures_disabled",
            "Bu Binance anahtarında vadeli işlem (Futures) izni kapalı. Binance'te API "
            "yönetiminden \"Enable Futures\" iznini açın.",
        )
    if not detail.get("ipRestrict"):
        detail["warning"] = (
            "Anahtar IP kısıtlamasız. Güvenlik için Binance'te bu anahtarı sunucunun IP "
            "adresiyle sınırlayın."
        )
    return ApiPermissions(permissions.can_trade, permissions.can_withdraw, True, detail)


def _demo_flag(client: Any) -> bool:
    options = getattr(client, "options", None)
    return isinstance(options, dict) and options.get("enableDemoTrading") is True


def _all_urls(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [url for item in value.values() for url in _all_urls(item)]
    return []


def is_binance_demo(client: Any) -> bool:
    """A real ccxt Binance client switched to Demo Trading, with every endpoint on it.

    Demo Trading is Binance's play-money venue (demo.binance.com). It has no ``sapi``,
    so key permissions cannot be read there.
    """
    urls = getattr(client, "urls", None)
    if not _demo_flag(client) or not isinstance(urls, dict):
        return False
    endpoints = _all_urls(urls.get("api"))
    return bool(endpoints) and all(_is_demo_endpoint(url) for url in endpoints)


def _is_demo_endpoint(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and host.startswith("demo-") and host.endswith(".binance.com")


def is_test_client(client: Any) -> bool:
    """The client is proven to point at play money: a sandbox or Binance Demo Trading."""
    return getattr(client, "isSandboxModeEnabled", False) is True or is_binance_demo(client)


async def _bybit_permissions(client: Any) -> ApiPermissions:
    result = (await client.private_get_v5_user_query_api())["result"]
    scopes = result.get("permissions") or {}
    flat = [str(value).lower() for values in scopes.values() for value in (values or [])]
    can_withdraw = any("withdraw" in value for value in flat)
    has_trade_scope = any(scopes.get(k) for k in ("ContractTrade", "Spot", "Derivatives"))
    can_trade = int(result.get("readOnly", 1)) == 0 and has_trade_scope
    return ApiPermissions(can_trade, can_withdraw, True, dict(scopes))


async def _okx_permissions(client: Any) -> ApiPermissions:
    config = (await client.private_get_account_config())["data"][0]
    perm = config["perm"]
    scopes = {scope.strip().lower() for scope in str(perm).split(",")}
    detail = {"perm": perm, "acctLv": config.get("acctLv"), "posMode": config.get("posMode")}
    return ApiPermissions("trade" in scopes, "withdraw" in scopes, True, detail)


def _check_okx_account(detail: dict) -> None:
    """Perpetual orders need a derivatives-enabled account in one-way position mode."""
    if str(detail.get("acctLv")) == "1":
        raise KeyRejected(
            "spot_only_account",
            "OKX account is in Spot mode; switch it to Spot and futures mode",
        )
    if detail.get("posMode") == "long_short_mode":
        raise KeyRejected(
            "hedge_position_mode",
            "OKX account is in long/short mode; switch it to one-way (net) mode",
        )


_PERMISSION_READERS: dict[Exchange, Callable[[Any], Awaitable[ApiPermissions]]] = {
    Exchange.BINANCE: _binance_permissions,
    Exchange.BYBIT: _bybit_permissions,
    Exchange.OKX: _okx_permissions,
    # Gate has no documented endpoint that reports a key's withdrawal scope.
}


async def _accept_unverified_sandbox_key(
    client: Any, note: str = "sandbox key, scope unverified"
) -> ApiPermissions:
    """The withdrawal scope stays unknown, but the key must at least work."""
    try:
        await client.fetch_balance()
    except PermissionDenied as exc:  # a subclass of AuthenticationError in ccxt
        raise KeyRejected(
            "futures_disabled", "Bu anahtar vadeli işlem hesabını okuyamıyor."
        ) from exc
    except AuthenticationError as exc:
        raise KeyRejected("invalid_credentials", "exchange rejected the credentials") from exc
    except BaseError as exc:
        raise KeyRejected("validation_failed", "could not verify the key right now") from exc
    return ApiPermissions(True, False, False, {"note": note})


BINANCE_HEDGE_MESSAGE = (
    "Binance vadeli hesabınız Hedge (çift yönlü) pozisyon modunda. Binance Futures → "
    "Ayarlar → Pozisyon Modu bölümünden Tek Yönlü (One-way) moda geçin."
)


async def _check_binance_position_mode(client: Any) -> dict:
    """Brackets use reduce-only orders, which Binance accepts only in one-way mode."""
    if not hasattr(client, "fetch_position_mode"):
        return {}
    try:
        mode = await client.fetch_position_mode()
    except BaseError as exc:
        # Checked again before every entry, so an unreadable mode here is not fatal.
        logger.warning("binance position mode unreadable: %s", type(exc).__name__)
        return {}
    if mode.get("hedged"):
        raise KeyRejected("binance_hedge_mode", BINANCE_HEDGE_MESSAGE)
    return {"position_mode": "one_way"}


async def validate_api_key(
    client: Any,
    exchange: Exchange,
    allow_unverified_sandbox: bool = False,
    environment: str = TESTNET,
) -> ApiPermissions:
    """Accept a key only when it is proven unable to withdraw. Unknown means rejected.

    One exception: Binance Demo Trading has no permission endpoint at all. Its keys
    move play money only, so they are accepted once a futures balance read works.
    Live Binance keys must always pass the permission check.
    """
    if (
        exchange is Exchange.BINANCE
        and environment == TESTNET
        and is_binance_demo(client)
    ):
        permissions = await _accept_unverified_sandbox_key(
            client, "binance demo trading: play money, permissions cannot be read there"
        )
        extra = await _check_binance_position_mode(client)
        return ApiPermissions(True, False, False, {**permissions.detail, **extra})

    reader = _PERMISSION_READERS.get(exchange)
    try:
        if reader is None:
            raise NotSupported(f"{exchange.value} does not expose key permissions")
        permissions = await reader(client)
    except AuthenticationError as exc:
        # OKX 50101: a live key used against demo trading, or the other way round.
        if "50101" in str(exc) or "current environment" in str(exc):
            raise KeyRejected(
                "wrong_environment", "key belongs to a different environment (live vs demo)"
            ) from exc
        raise KeyRejected("invalid_credentials", "exchange rejected the credentials") from exc
    except (NotSupported, PermissionDenied) as exc:
        sandbox = is_test_client(client)
        if allow_unverified_sandbox and sandbox and environment == TESTNET:
            return await _accept_unverified_sandbox_key(client)
        raise KeyRejected(
            "permissions_unverifiable",
            f"{exchange.value}: withdrawal permission cannot be verified, key refused",
        ) from exc
    except BaseError as exc:
        raise KeyRejected("validation_failed", "could not verify the key right now") from exc
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise KeyRejected("validation_failed", "unexpected permission response") from exc

    if permissions.can_withdraw:
        raise KeyRejected(
            "withdraw_enabled", "key has withdrawal permission; create a trade-only key"
        )
    if not permissions.can_trade:
        raise KeyRejected("trade_disabled", "key has no trading permission")
    if exchange is Exchange.OKX:
        _check_okx_account(permissions.detail)
    if exchange is Exchange.BINANCE:
        if environment == LIVE:
            permissions = _check_binance_live(permissions)
        extra = await _check_binance_position_mode(client)
        permissions = ApiPermissions(
            permissions.can_trade,
            permissions.can_withdraw,
            permissions.verified,
            {**permissions.detail, **extra},
        )
    return permissions


async def with_retry(
    call: Callable[[], Awaitable[T]], attempts: int = 3, base_delay: float = 0.25
) -> T:
    """Retry transient failures. Only for reads: order placement must never use this."""
    for attempt in range(1, attempts + 1):
        try:
            return await call()
        except _TRANSIENT:
            if attempt == attempts:
                raise
            await asyncio.sleep(base_delay * 2 ** (attempt - 1))
    raise AssertionError("unreachable")


def client_order_id(idempotency_key: str, role: str) -> str:
    """Deterministic, and valid on all venues: alphanumeric, 24 characters (OKX allows 32)."""
    digest = hashlib.sha256(f"{idempotency_key}:{role}".encode()).hexdigest()
    return f"cp{digest[:22]}"


class ExecutionStatus(StrEnum):
    FILLED = "filled"
    NO_FILL = "no_fill"
    REJECTED = "rejected"
    # Bracket failed and the position was closed again.
    FLATTENED = "flattened"
    # Bracket failed and closing failed too: an open, unprotected position.
    MANUAL_INTERVENTION = "manual_intervention"
    # A limit entry resting on the book; its bracket goes on when it fills.
    PENDING = "pending"


@dataclass(frozen=True, slots=True)
class EntryRequest:
    symbol: str
    direction: SignalDirection
    leverage: int
    limits: RiskLimits
    idempotency_key: str
    quote_currency: str = "USDT"


@dataclass(frozen=True, slots=True)
class PlacedOrder:
    role: OrderRole
    side: str
    order_type: str
    amount: Decimal
    client_order_id: str
    external_id: str | None
    price: Decimal | None = None
    trigger_price: Decimal | None = None
    status: str = "open"
    filled: Decimal = _ZERO
    average: Decimal | None = None


@dataclass(slots=True)
class ExecutionResult:
    status: ExecutionStatus
    reason: str = ""
    equity: Decimal | None = None
    size: PositionSize | None = None
    depth: DepthAssessment | None = None
    bracket: Bracket | None = None
    filled_base: Decimal = _ZERO
    average_price: Decimal | None = None
    orders: list[PlacedOrder] = field(default_factory=list)


def _dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _positive(value: Any) -> Decimal | None:
    """A finite, positive decimal, or None for anything else ("", "0", NaN, junk)."""
    try:
        number = _dec(value)
    except (ArithmeticError, ValueError):
        return None
    return number if number is not None and number.is_finite() and number > 0 else None


# After an exit, the venue's position can take a moment to show the reduction.
EXIT_SETTLE_CHECKS = 3
EXIT_SETTLE_DELAY = 0.1


class CexExecutor:
    def __init__(self, client: Any, exchange: Exchange) -> None:
        self.client = client
        self.exchange = exchange

    async def close(self) -> None:
        await self.client.close()

    async def fetch_equity(self, quote: str = "USDT") -> Decimal:
        balance = await with_retry(self.client.fetch_balance)
        return Decimal(str((balance.get(quote) or {}).get("total") or 0))

    async def account_overview(self, quote: str = "USDT") -> dict[str, Any]:
        """Futures wallet and open positions, as the venue reports them right now."""
        balance = await with_retry(self.client.fetch_balance)
        wallet = balance.get(quote) or {}
        positions = await with_retry(self.client.fetch_positions)
        return {
            "equity": Decimal(str(wallet.get("total") or 0)),
            "available": Decimal(str(wallet.get("free") or 0)),
            "positions": [
                {
                    "symbol": p.get("symbol"),
                    "side": p.get("side"),
                    "contracts": Decimal(str(p.get("contracts") or 0)),
                    "entry_price": _dec(p.get("entryPrice")),
                    "unrealized_pnl": _dec(p.get("unrealizedPnl")),
                }
                for p in positions
                if Decimal(str(p.get("contracts") or 0)) > _ZERO
            ],
        }

    async def fetch_last_price(self, symbol: str) -> Decimal:
        ticker = await with_retry(lambda: self.client.fetch_ticker(symbol))
        return Decimal(str(ticker["last"]))

    async def contract_size(self, symbol: str) -> Decimal:
        await with_retry(self.client.load_markets)
        return self._tick_and_step(symbol)[2]

    def amount_step(self, symbol: str) -> Decimal:
        """Smallest order increment, in contracts. Markets must be loaded."""
        return self._tick_and_step(symbol)[1]

    def _tick_and_step(self, symbol: str) -> tuple[Decimal, Decimal, Decimal]:
        market = self.client.market(symbol)
        precision = market.get("precision") or {}
        return (
            Decimal(str(precision.get("price"))),
            Decimal(str(precision.get("amount"))),
            Decimal(str(market.get("contractSize") or 1)),
        )

    async def open_position(self, request: EntryRequest) -> ExecutionResult:
        """Run depth checks, enter, and attach the stop and take-profits together.

        A position never stays open without its full bracket: if a leg fails, it is closed.
        """
        limits = request.limits
        is_long = request.direction is SignalDirection.LONG
        side = "buy" if is_long else "sell"
        result = ExecutionResult(status=ExecutionStatus.REJECTED)

        try:
            await with_retry(self.client.load_markets)
            tick, step, contract_size = self._tick_and_step(request.symbol)
            if await self.live_contracts(request.symbol) > _ZERO:
                # One-way accounts net orders together: this entry would add to, shrink or
                # flip a position the app does not manage, and its bracket would not fit.
                result.reason = "venue_position_exists"
                return result
            result.equity = await self.fetch_equity(request.quote_currency)
            book = await with_retry(lambda: self.client.fetch_order_book(request.symbol, 50))
            reference = (Decimal(str(book["bids"][0][0])) + Decimal(str(book["asks"][0][0]))) / 2
            size = size_position(
                result.equity, reference, request.leverage, limits, step * contract_size
            )
        except RiskViolation as exc:
            result.reason = exc.code
            return result
        except (IndexError, KeyError):
            result.reason = "order_book_empty"
            return result

        # ccxt expresses swap amounts in contracts, which differ from tokens on OKX and Gate.
        contracts = Decimal(
            self.client.amount_to_precision(request.symbol, size.amount / contract_size)
        )
        result.size = size

        if self._below_min_order(request.symbol, contracts, contract_size, reference):
            result.reason = "size_too_small"
            return result

        depth = assess_order_book(
            book["bids"], book["asks"], is_long, contracts, limits.max_slippage_bps
        )
        result.depth = depth
        if depth.style is ExecutionStyle.REJECT:
            result.reason = f"depth: {depth.reason}"
            return result

        if self.exchange is Exchange.BINANCE:
            refusal = await self._prepare_binance(request.symbol)
            if refusal:
                result.reason = refusal
                return result

        try:
            await self.client.set_leverage(request.leverage, request.symbol)
        except BaseError as exc:
            # Bybit answers "leverage not modified" (110043) when it is already set.
            message = str(exc).lower()
            if "not modified" not in message and "110043" not in message:
                result.reason = f"leverage_failed: {type(exc).__name__}"
                return result

        entry_id = client_order_id(request.idempotency_key, OrderRole.ENTRY.value)
        params: dict[str, Any] = {"clientOrderId": entry_id}
        price = None
        if depth.style is ExecutionStyle.LIMIT:
            price = Decimal(self.client.price_to_precision(request.symbol, depth.limit_price))
            # An unfilled remainder must not rest on the book without a bracket.
            params["timeInForce"] = "IOC"

        try:
            order = await self._submit_entry(request.symbol, depth, side, contracts, price, params)
        except BaseError as exc:
            result.reason = f"entry_failed: {type(exc).__name__}"
            return result
        if order is None:
            result.reason = "entry_state_unknown"
            return result

        order, timed_out = await self._await_terminal(order, request.symbol)
        filled = Decimal(str(order.get("filled") or 0))
        average = _positive(order.get("average")) or price
        if filled > _ZERO and average is None:
            # Filled but the venue never said at what price. Leaving it unbracketed would
            # strand a live position, so size the bracket from the book's mid price.
            logger.warning(
                "entry %s on %s filled without an average price; using the mid price",
                order.get("id"), request.symbol,
            )
            average = reference
        result.orders.append(
            PlacedOrder(
                role=OrderRole.ENTRY,
                side=side,
                order_type=depth.style.value,
                amount=contracts,
                client_order_id=entry_id,
                external_id=order.get("id"),
                price=price,
                status=str(order.get("status")),
                filled=filled,
                average=average,
            )
        )
        if timed_out:
            result.reason = "entry cancelled after a timeout"
            if order.get("status") not in _TERMINAL:
                logger.error("entry %s on %s may still be live", order.get("id"), request.symbol)
                result.reason += " (cancel unconfirmed)"
        if filled <= _ZERO or average is None:
            result.status = ExecutionStatus.NO_FILL
            result.reason = result.reason or "entry did not fill"
            return result

        result.filled_base = filled * contract_size
        result.average_price = average
        return await self._attach_bracket(request, result, filled, average, tick, step)

    async def place_limit_entry(
        self, request: EntryRequest, limit_price: Decimal
    ) -> ExecutionResult:
        """Rest a GTC limit entry on the book.

        Nothing is protected yet because nothing is filled yet. ``resume_limit_entry``
        attaches the stop and take-profits once it fills. Size and bracket are checked
        here against the limit price, so a trade that could not be bracketed is never
        placed.
        """
        limits = request.limits
        side = "buy" if request.direction is SignalDirection.LONG else "sell"
        result = ExecutionResult(status=ExecutionStatus.REJECTED)
        symbol = request.symbol
        try:
            await with_retry(self.client.load_markets)
            tick, step, contract_size = self._tick_and_step(symbol)
            if await self.live_contracts(symbol) > _ZERO:
                result.reason = "venue_position_exists"
                return result
            result.equity = await self.fetch_equity(request.quote_currency)
            price = Decimal(self.client.price_to_precision(symbol, limit_price))
            book = await with_retry(lambda: self.client.fetch_order_book(symbol, 5))
            mid = (Decimal(str(book["bids"][0][0])) + Decimal(str(book["asks"][0][0]))) / 2
            # A limit far through the market would sweep the book like an unchecked
            # market order; the slippage cap bounds how far through it may sit.
            through = (price - mid) / mid if side == "buy" else (mid - price) / mid
            if through > Decimal(limits.max_slippage_bps) / Decimal(10_000):
                result.reason = "limit_through_market"
                return result
            size = size_position(
                result.equity, price, request.leverage, limits, step * contract_size
            )
            contracts = Decimal(
                self.client.amount_to_precision(symbol, size.amount / contract_size)
            )
            result.size = size
            if self._below_min_order(symbol, contracts, contract_size, price):
                result.reason = "size_too_small"
                return result
            build_bracket(request.direction, price, contracts, limits, tick, step)
        except RiskViolation as exc:
            result.reason = exc.code
            return result
        except (IndexError, KeyError):
            result.reason = "order_book_empty"
            return result

        if self.exchange is Exchange.BINANCE:
            refusal = await self._prepare_binance(symbol)
            if refusal:
                result.reason = refusal
                return result
        try:
            await self.client.set_leverage(request.leverage, symbol)
        except BaseError as exc:
            message = str(exc).lower()
            if "not modified" not in message and "110043" not in message:
                result.reason = f"leverage_failed: {type(exc).__name__}"
                return result

        entry_id = client_order_id(request.idempotency_key, OrderRole.ENTRY.value)
        params = {"clientOrderId": entry_id, "timeInForce": "GTC"}
        try:
            order = await self.client.create_order(
                symbol, "limit", side, float(contracts), float(price), params
            )
        except _TRANSIENT:
            order = await self._find_by_client_id(symbol, entry_id)
        except BaseError as exc:
            result.reason = f"entry_failed: {type(exc).__name__}"
            return result
        if order is None:
            result.reason = "entry_state_unknown"
            return result
        result.orders.append(
            PlacedOrder(
                role=OrderRole.ENTRY,
                side=side,
                order_type="limit",
                amount=contracts,
                client_order_id=entry_id,
                external_id=order.get("id"),
                price=price,
                status=str(order.get("status") or "open"),
                filled=Decimal(str(order.get("filled") or 0)),
                average=_positive(order.get("average")),
            )
        )
        result.status = ExecutionStatus.PENDING
        result.reason = "waiting_for_fill"
        return result

    async def resume_limit_entry(
        self,
        request: EntryRequest,
        external_id: str,
        limit_price: Decimal,
        cancel: bool = False,
    ) -> ExecutionResult | None:
        """Settle a resting limit entry, or None while it is still waiting untouched.

        As soon as any of it fills, the rest is cancelled and the filled part gets its
        full bracket, so a fill never waits unprotected for more of the order. With
        ``cancel`` the entry is withdrawn; whatever filled before that is bracketed too.
        """
        symbol = request.symbol
        side = "buy" if request.direction is SignalDirection.LONG else "sell"
        await with_retry(self.client.load_markets)
        tick, step, contract_size = self._tick_and_step(symbol)

        async def read() -> dict:
            try:
                return await with_retry(lambda: self.client.fetch_order(external_id, symbol))
            except OrderNotFound:
                return {"status": "canceled", "filled": 0}

        order = await read()
        filled = Decimal(str(order.get("filled") or 0))
        if order.get("status") not in _TERMINAL:
            if filled <= _ZERO and not cancel:
                return None
            try:
                await self.client.cancel_order(external_id, symbol)
            except BaseError as exc:
                # Also raised when it filled in the meantime; the re-read decides.
                logger.warning("could not cancel limit entry %s: %s", external_id, exc)
            order = await read()
            filled = Decimal(str(order.get("filled") or 0))
            if order.get("status") not in _TERMINAL:
                # Still live: bracketing now could leave a later fill uncovered.
                return None

        average = _positive(order.get("average")) or limit_price
        result = ExecutionResult(
            status=ExecutionStatus.NO_FILL, reason="entry cancelled before it filled"
        )
        result.orders.append(
            PlacedOrder(
                role=OrderRole.ENTRY,
                side=side,
                order_type="limit",
                amount=Decimal(str(order.get("amount") or filled)),
                client_order_id=client_order_id(request.idempotency_key, OrderRole.ENTRY.value),
                external_id=external_id,
                price=limit_price,
                status=str(order.get("status")),
                filled=filled,
                average=average if filled > _ZERO else None,
            )
        )
        if filled <= _ZERO:
            return result

        base = filled * contract_size
        notional = base * average
        result.size = PositionSize(
            margin=notional / request.leverage,
            notional=notional,
            amount=base,
            leverage=request.leverage,
            loss_at_stop=notional * request.limits.stop_loss_pct,
        )
        result.filled_base = base
        result.average_price = average
        return await self._attach_bracket(request, result, filled, average, tick, step)

    def _below_min_order(
        self, symbol: str, contracts: Decimal, contract_size: Decimal, price: Decimal
    ) -> bool:
        """The venue's own minimums (Binance: notional of 100 USDT on BTC, for example).

        Checked before anything is sent, so a too-small trade fails with a clear reason.
        """
        limits = (self.client.market(symbol) or {}).get("limits") or {}
        min_amount = (limits.get("amount") or {}).get("min")
        min_cost = (limits.get("cost") or {}).get("min")
        if contracts <= _ZERO:
            return True
        if min_amount and contracts < Decimal(str(min_amount)):
            return True
        return bool(min_cost) and contracts * contract_size * price < Decimal(str(min_cost))

    async def _prepare_binance(self, symbol: str) -> str | None:
        """One-way position mode is required; isolated margin is preferred.

        Reduce-only stops and take-profits are refused by Binance in hedge mode, so a
        hedge-mode account is refused before any order. Isolated margin keeps a bad
        trade from drawing on the rest of the wallet; when Binance cannot switch (an
        open position or order on that market, or multi-assets mode) the entry still
        goes ahead, because its stop bounds the loss either way.
        """
        try:
            mode = await with_retry(lambda: self.client.fetch_position_mode(symbol))
        except BaseError as exc:
            return f"position_mode_unknown: {type(exc).__name__}"
        if mode.get("hedged"):
            return "binance_hedge_mode"
        try:
            await self.client.set_margin_mode("isolated", symbol)
        except MarginModeAlreadySet:
            pass
        except BaseError as exc:
            message = str(exc).lower()
            if "no need to change" not in message and "-4046" not in message:
                logger.warning(
                    "isolated margin not set on %s (%s); continuing", symbol, type(exc).__name__
                )
        return None

    async def _submit_entry(
        self,
        symbol: str,
        depth: DepthAssessment,
        side: str,
        contracts: Decimal,
        price: Decimal | None,
        params: dict[str, Any],
    ) -> dict | None:
        try:
            return await self.client.create_order(
                symbol, depth.style.value, side, float(contracts),
                float(price) if price is not None else None, params,
            )
        except _TRANSIENT:
            # The venue may or may not have accepted it. Resending could double the
            # position, so look it up by client id instead.
            return await self._find_by_client_id(symbol, params["clientOrderId"])

    async def _find_by_client_id(self, symbol: str, client_id: str) -> dict | None:
        fetchers = (self.client.fetch_open_orders, self.client.fetch_closed_orders)
        for fetch in fetchers:
            orders = await with_retry(lambda fetch=fetch: fetch(symbol))
            for order in orders:
                if order.get("clientOrderId") == client_id:
                    return order
        return None

    async def _await_terminal(self, order: dict, symbol: str) -> tuple[dict, bool]:
        """The entry's final state, and whether it had to be cancelled to get there.

        Market responses on several venues are acknowledgements without fill data. An
        entry still working after the polls is cancelled, so that nothing can fill once
        the bracket has been sized.
        """
        # Binance Demo answers a market order with the fill but no average price, so
        # only a reply that carries both can skip the re-read.
        if (
            order.get("status") in ("closed", "canceled", "rejected")
            and order.get("filled")
            and _positive(order.get("average"))
        ):
            return order, False
        params = {"acknowledged": True} if self.exchange is Exchange.BYBIT else {}
        current = order
        for attempt in range(_FILL_POLL_ATTEMPTS):
            try:
                current = await with_retry(
                    lambda: self.client.fetch_order(order["id"], symbol, params)
                )
            except OrderNotFound:
                pass
            if current.get("status") in _TERMINAL:
                return current, False
            await asyncio.sleep(0.05 * 2**attempt)

        try:
            await self.client.cancel_order(order["id"], symbol)
        except BaseError as exc:
            # Also raised when the order finished in the meantime; the re-read decides.
            logger.warning("could not cancel entry %s: %s", order["id"], exc)
        try:
            current = await with_retry(
                lambda: self.client.fetch_order(order["id"], symbol, params)
            )
        except BaseError as exc:
            logger.warning("could not re-read entry %s: %s", order["id"], exc)
        return current, True

    async def _attach_bracket(
        self,
        request: EntryRequest,
        result: ExecutionResult,
        filled: Decimal,
        average: Decimal,
        tick: Decimal,
        step: Decimal,
    ) -> ExecutionResult:
        symbol = request.symbol
        close_side = "sell" if request.direction is SignalDirection.LONG else "buy"
        try:
            bracket = build_bracket(
                request.direction, average, filled, request.limits, tick, step
            )
        except RiskViolation as exc:
            return await self._flatten_failed(request, result, filled, close_side, exc.code)
        result.bracket = bracket

        legs = [
            (OrderRole.STOP_LOSS, "stop", filled, {"stopLossPrice": bracket.stop_price}),
            (OrderRole.TAKE_PROFIT, "tp1", bracket.take_profits[0].amount,
             {"takeProfitPrice": bracket.take_profits[0].price}),
            (OrderRole.TAKE_PROFIT, "tp2", bracket.take_profits[1].amount,
             {"takeProfitPrice": bracket.take_profits[1].price}),
        ]

        async def place(role: OrderRole, tag: str, amount: Decimal, trigger: dict) -> PlacedOrder:
            return await self._place_leg(
                symbol, close_side, request.idempotency_key, role, tag, amount, trigger
            )

        outcomes = await asyncio.gather(*(place(*leg) for leg in legs), return_exceptions=True)
        failures = [o for o in outcomes if isinstance(o, BaseException)]
        placed = [o for o in outcomes if isinstance(o, PlacedOrder)]
        result.orders.extend(placed)
        if failures:
            logger.error("bracket failed on %s: %s", symbol, failures[0])
            for order in placed:
                await self.cancel_quietly(order.external_id, symbol)
            return await self._flatten_failed(
                request, result, filled, close_side, f"bracket_failed: {type(failures[0]).__name__}"
            )

        result.status = ExecutionStatus.FILLED
        return result

    async def _place_leg(
        self,
        symbol: str,
        close_side: str,
        idempotency_key: str,
        role: OrderRole,
        tag: str,
        amount: Decimal,
        trigger: dict,
    ) -> PlacedOrder:
        client_id = client_order_id(idempotency_key, tag)
        trigger_key, trigger_price = next(iter(trigger.items()))
        response = await self.client.create_order(
            symbol, "market", close_side, float(amount), None,
            {trigger_key: float(trigger_price), "reduceOnly": True, "clientOrderId": client_id},
        )
        return PlacedOrder(
            role=role,
            side=close_side,
            order_type="market",
            amount=amount,
            client_order_id=client_id,
            external_id=response.get("id"),
            trigger_price=trigger_price,
            status=str(response.get("status") or "open"),
        )

    async def live_contracts(self, symbol: str) -> Decimal:
        """Contracts the venue holds on this market right now (0 if none)."""
        positions = await with_retry(lambda: self.client.fetch_positions([symbol]))
        return sum(
            (
                Decimal(str(p.get("contracts") or 0))
                for p in positions
                if p.get("symbol") == symbol
            ),
            _ZERO,
        )

    async def _contracts_after(self, symbol: str, before: Decimal) -> Decimal:
        """The venue position after an exit, rechecked briefly while it has not moved."""
        after = await self.live_contracts(symbol)
        for attempt in range(1, EXIT_SETTLE_CHECKS):
            if after < before:
                break
            await asyncio.sleep(EXIT_SETTLE_DELAY * attempt)
            after = await self.live_contracts(symbol)
        return after

    async def _exit_price(self, symbol: str, order: dict) -> Decimal:
        """Average fill price of an exit that the venue position already confirmed.

        Binance returns it with the order. OKX and Bybit answer a new order with its id
        only, so the order is looked up; if even that fails, the last price is used,
        because the reduction itself is certain and must still be booked.
        """
        average = _positive(order.get("average"))
        if average is not None:
            return average
        order_id = order.get("id")
        if order_id:
            try:
                fetched = await with_retry(lambda: self.client.fetch_order(order_id, symbol))
                average = _positive((fetched or {}).get("average"))
                if average is not None:
                    return average
            except BaseError as exc:
                logger.warning("exit order %s on %s not readable: %s", order_id, symbol, exc)
        logger.warning("exit price on %s unknown; booking it at the last price", symbol)
        return await self.fetch_last_price(symbol)

    async def reduce(
        self, symbol: str, direction: SignalDirection, contracts: Decimal, client_id: str
    ) -> PlacedOrder:
        """Close part of a position at market, reduce-only so it can never flip it.

        An accepted order is not a fill. Success means the venue position really shrank;
        otherwise ``close_unconfirmed`` is raised and the existing reduce-only stop and
        take-profits stay in place. The order's own fill report is not required, because
        OKX and Bybit do not send one when an order is placed.
        """
        before = await self.live_contracts(symbol)
        if before <= _ZERO:
            raise RiskViolation("close_unconfirmed", "the venue holds no position to reduce")
        close_side = "sell" if direction is SignalDirection.LONG else "buy"
        order = await self.client.create_order(
            symbol, "market", close_side, float(contracts), None,
            {"reduceOnly": True, "clientOrderId": client_id},
        )
        after = await self._contracts_after(symbol, before)
        reduced = before - after
        if reduced <= _ZERO:
            raise RiskViolation("close_unconfirmed", "the venue position did not shrink")
        # Never book more than was asked for, nor more than the venue really took off.
        filled = min(reduced, contracts)
        average = await self._exit_price(symbol, order or {})
        return PlacedOrder(
            role=OrderRole.CLOSE,
            side=close_side,
            order_type="market",
            amount=contracts,
            client_order_id=client_id,
            external_id=order.get("id"),
            status=str(order.get("status") or "closed"),
            filled=filled,
            average=average,
        )

    async def place_protection(
        self,
        symbol: str,
        direction: SignalDirection,
        legs: list[tuple[OrderRole, str, Decimal, dict]],
        idempotency_key: str,
    ) -> list[PlacedOrder]:
        """Place a fresh stop and take-profits; all of them or none."""
        close_side = "sell" if direction is SignalDirection.LONG else "buy"
        outcomes = await asyncio.gather(
            *(
                self._place_leg(symbol, close_side, idempotency_key, role, tag, amount, trigger)
                for role, tag, amount, trigger in legs
            ),
            return_exceptions=True,
        )
        placed = [o for o in outcomes if isinstance(o, PlacedOrder)]
        failures = [o for o in outcomes if isinstance(o, BaseException)]
        if failures:
            for order in placed:
                await self.cancel_quietly(order.external_id, symbol)
            raise failures[0]
        return placed

    def trigger_params(self) -> dict[str, Any]:
        """Binance, OKX and Gate keep stops and take-profits in a separate order service."""
        return {} if self.exchange is Exchange.BYBIT else {"trigger": True}

    async def cancel_quietly(self, external_id: str | None, symbol: str) -> None:
        """Cancel a stop or take-profit leg; a failure here must not stop the caller."""
        if external_id is None:
            return
        try:
            await self.client.cancel_order(external_id, symbol, self.trigger_params())
        except BaseError as exc:
            logger.warning("could not cancel %s: %s", external_id, exc)

    async def _flatten_failed(
        self,
        request: EntryRequest,
        result: ExecutionResult,
        contracts: Decimal,
        close_side: str,
        reason: str,
    ) -> ExecutionResult:
        client_id = client_order_id(request.idempotency_key, OrderRole.CLOSE.value)
        last_error: Exception | None = None
        # Reduce-only cannot flip the position, so repeating this attempt is safe.
        for attempt in range(3):
            try:
                await self.reduce(
                    request.symbol, request.direction, contracts, f"{client_id[:22]}r{attempt}"
                )
                if await self.live_contracts(request.symbol) > _ZERO:
                    raise RiskViolation("close_unconfirmed", "emergency exit is not flat")
                result.status = ExecutionStatus.FLATTENED
                result.reason = reason
                return result
            except (BaseError, RiskViolation) as exc:
                last_error = exc
                await asyncio.sleep(0.05 * 2**attempt)
        logger.critical("UNPROTECTED POSITION on %s: %s", request.symbol, last_error)
        result.status = ExecutionStatus.MANUAL_INTERVENTION
        result.reason = f"{reason}; close failed: {type(last_error).__name__}"
        return result

    async def fetch_bracket_order(self, external_id: str, symbol: str) -> dict:
        """Conditional orders are looked up differently from plain ones on several venues."""
        params: dict[str, Any] = {**self.trigger_params()}
        if self.exchange is Exchange.BYBIT:
            params["acknowledged"] = True
        order = await with_retry(lambda: self.client.fetch_order(external_id, symbol, params))
        if self.exchange is Exchange.BINANCE:
            return await self._binance_triggered_fill(order, symbol)
        return order

    async def _binance_triggered_fill(self, order: dict, symbol: str) -> dict:
        """Binance keeps stops and take-profits in its algo service.

        A triggered algo order reports no fill itself: it names the market order it sent
        (``actualOrderId``), and that order carries the fill. Until the fill is known the
        leg is reported as still open, so it is never booked without a price.
        """
        if order.get("status") != "closed" or order.get("average"):
            return order
        info = order.get("info") or {}
        child_id = str(info.get("actualOrderId") or "").strip()
        if child_id in ("", "0"):
            price = _dec(info.get("actualPrice"))
            if price:
                return {**order, "average": float(price), "filled": order.get("amount")}
            return {**order, "status": "open"}
        try:
            child = await with_retry(lambda: self.client.fetch_order(child_id, symbol))
        except OrderNotFound:
            return {**order, "status": "open"}
        filled = child.get("filled") or 0
        if child.get("status") in _TERMINAL and not filled:
            # Triggered, but the reduce-only order found nothing left to close.
            return {**order, "status": "canceled", "filled": 0, "average": None}
        if child.get("status") not in _TERMINAL or not child.get("average"):
            return {**order, "status": "open"}
        return {**order, "filled": filled, "average": child.get("average")}

    async def replace_stop(
        self,
        symbol: str,
        direction: SignalDirection,
        contracts: Decimal,
        old_stop_id: str | None,
        new_stop: Decimal,
        idempotency_key: str,
    ) -> str:
        """Place the new stop first, so the position is never left without one."""
        close_side = "sell" if direction is SignalDirection.LONG else "buy"
        trigger = Decimal(self.client.price_to_precision(symbol, new_stop))
        response = await self.client.create_order(
            symbol, "market", close_side, float(contracts), None,
            {
                "stopLossPrice": float(trigger),
                "reduceOnly": True,
                "clientOrderId": client_order_id(idempotency_key, f"stop:{trigger}"),
            },
        )
        await self.cancel_quietly(old_stop_id, symbol)
        return response["id"]

    def bracket_listing_params(self) -> dict[str, Any]:
        """How to list resting stops and take-profits.

        OKX files them as "conditional" algo orders, which a plain trigger query does not
        return (verified against the OKX demo API).
        """
        if self.exchange is Exchange.OKX:
            return {"ordType": "conditional"}
        return self.trigger_params()

    async def _cancel_all(self, symbol: str) -> None:
        # Conditional orders live in a separate book on several venues.
        for listing, cancel in ({}, {}), (self.bracket_listing_params(), self.trigger_params()):
            try:
                if self.client.has.get("cancelAllOrders"):
                    await self.client.cancel_all_orders(symbol, listing)
                else:
                    for order in await self.client.fetch_open_orders(symbol, params=listing):
                        await self.client.cancel_order(order["id"], symbol, cancel)
            except BaseError as exc:
                logger.warning("cancel-all on %s (%s) failed: %s", symbol, listing, exc)

    async def close_market(self, symbol: str) -> PlacedOrder | None:
        """Close reduce-only, and cancel protection only after the venue is flat.

        Zero/unknown fills and partial exits are unresolved, never a successful full
        close. Existing reduce-only legs remain in place on those failure paths.
        """
        positions = await with_retry(lambda: self.client.fetch_positions([symbol]))
        live = next(
            (
                p
                for p in positions
                if p.get("symbol") == symbol and Decimal(str(p.get("contracts") or 0)) > _ZERO
            ),
            None,
        )
        if live is None:
            await self._cancel_all(symbol)
            return None
        direction = SignalDirection.LONG if live.get("side") == "long" else SignalDirection.SHORT
        contracts = Decimal(str(live["contracts"]))
        closing = await self.reduce(
            symbol, direction, contracts, client_order_id(uuid4().hex, "close")
        )
        if await self.live_contracts(symbol) > _ZERO:
            raise RiskViolation("close_unconfirmed", "position is not fully closed")
        await self._cancel_all(symbol)
        return closing

    async def flatten_all(self) -> dict[str, list[str]]:
        """Kill switch: preserve protection unless each exit is confirmed flat."""
        positions = await with_retry(self.client.fetch_positions)
        closed: list[str] = []
        failed: list[str] = []
        for position in positions:
            contracts = Decimal(str(position.get("contracts") or 0))
            if contracts <= _ZERO:
                continue
            symbol = position["symbol"]
            try:
                await self.close_market(symbol)
                closed.append(symbol)
            except (BaseError, RiskViolation) as exc:
                logger.critical("kill switch could not confirm close of %s: %s", symbol, exc)
                failed.append(symbol)
        return {"closed": closed, "failed": failed}
