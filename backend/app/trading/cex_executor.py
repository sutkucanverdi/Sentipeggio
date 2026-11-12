"""Non-custodial CEX execution through ccxt, restricted to sandbox or mock venues."""

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any, TypeVar

import ccxt.async_support as ccxt_async
from ccxt.base.errors import (
    AuthenticationError,
    BaseError,
    ExchangeNotAvailable,
    NetworkError,
    NotSupported,
    OrderNotFound,
    PermissionDenied,
    RateLimitExceeded,
    RequestTimeout,
)

from app.core.config import ExecutionMode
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
    """The client could not be proven to point at a sandbox."""


def create_exchange_client(
    exchange: Exchange,
    credentials: ExchangeCredentials,
    mode: ExecutionMode,
) -> Any:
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
            "options": {"defaultType": "swap"},
        }
    )
    client.set_sandbox_mode(True)
    if client.isSandboxModeEnabled is not True:
        raise ExchangeSafetyError(f"{exchange.value}: sandbox mode could not be enabled")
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


async def _accept_unverified_sandbox_key(client: Any) -> ApiPermissions:
    """The withdrawal scope stays unknown, but the key must at least work."""
    try:
        await client.fetch_balance()
    except AuthenticationError as exc:
        raise KeyRejected("invalid_credentials", "exchange rejected the credentials") from exc
    except BaseError as exc:
        raise KeyRejected("validation_failed", "could not verify the key right now") from exc
    return ApiPermissions(True, False, False, {"note": "sandbox key, scope unverified"})


async def validate_api_key(
    client: Any, exchange: Exchange, allow_unverified_sandbox: bool = False
) -> ApiPermissions:
    """Accept a key only when it is proven unable to withdraw. Unknown means rejected."""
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
        if allow_unverified_sandbox and getattr(client, "isSandboxModeEnabled", False) is True:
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


class CexExecutor:
    def __init__(self, client: Any, exchange: Exchange) -> None:
        self.client = client
        self.exchange = exchange

    async def close(self) -> None:
        await self.client.close()

    async def fetch_equity(self, quote: str = "USDT") -> Decimal:
        balance = await with_retry(self.client.fetch_balance)
        return Decimal(str((balance.get(quote) or {}).get("total") or 0))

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

        depth = assess_order_book(
            book["bids"], book["asks"], is_long, contracts, limits.max_slippage_bps
        )
        result.depth = depth
        if depth.style is ExecutionStyle.REJECT:
            result.reason = f"depth: {depth.reason}"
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
        average = _dec(order.get("average")) or price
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
        if order.get("status") in ("closed", "canceled", "rejected") and order.get("filled"):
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

    async def reduce(
        self, symbol: str, direction: SignalDirection, contracts: Decimal, client_id: str
    ) -> PlacedOrder:
        """Close part of a position at market, reduce-only so it can never flip it."""
        close_side = "sell" if direction is SignalDirection.LONG else "buy"
        order = await self.client.create_order(
            symbol, "market", close_side, float(contracts), None,
            {"reduceOnly": True, "clientOrderId": client_id},
        )
        average = _dec(order.get("average")) or await self.fetch_last_price(symbol)
        return PlacedOrder(
            role=OrderRole.CLOSE,
            side=close_side,
            order_type="market",
            amount=contracts,
            client_order_id=client_id,
            external_id=order.get("id"),
            status=str(order.get("status") or "closed"),
            filled=_dec(order.get("filled")) or contracts,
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
                await self.client.create_order(
                    request.symbol, "market", close_side, float(contracts), None,
                    {"reduceOnly": True, "clientOrderId": f"{client_id[:22]}r{attempt}"},
                )
                result.status = ExecutionStatus.FLATTENED
                result.reason = reason
                return result
            except BaseError as exc:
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
        return await with_retry(lambda: self.client.fetch_order(external_id, symbol, params))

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
        """Cancel the market's stop and take-profits, then close it reduce-only.

        Returns the closing order, or None when the venue holds no position there
        (a stop or take-profit already closed it). Raises if the close fails.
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
        await self._cancel_all(symbol)
        if live is None:
            return None
        close_side = "sell" if live.get("side") == "long" else "buy"
        contracts = Decimal(str(live["contracts"]))
        order = await self.client.create_order(
            symbol, "market", close_side, float(contracts), None, {"reduceOnly": True}
        )
        average = _dec(order.get("average")) or await self.fetch_last_price(symbol)
        return PlacedOrder(
            role=OrderRole.CLOSE,
            side=close_side,
            order_type="market",
            amount=contracts,
            client_order_id=f"close-{order.get('id')}",
            external_id=order.get("id"),
            status=str(order.get("status") or "closed"),
            filled=contracts,
            average=average,
        )

    async def flatten_all(self) -> dict[str, list[str]]:
        """Kill switch: cancel resting orders and close every position."""
        positions = await with_retry(self.client.fetch_positions)
        closed: list[str] = []
        failed: list[str] = []
        for position in positions:
            contracts = Decimal(str(position.get("contracts") or 0))
            if contracts <= _ZERO:
                continue
            symbol = position["symbol"]
            await self._cancel_all(symbol)
            close_side = "sell" if position.get("side") == "long" else "buy"
            try:
                await self.client.create_order(
                    symbol, "market", close_side, float(contracts), None, {"reduceOnly": True}
                )
                closed.append(symbol)
            except BaseError as exc:
                logger.critical("kill switch could not close %s: %s", symbol, exc)
                failed.append(symbol)
        return {"closed": closed, "failed": failed}
