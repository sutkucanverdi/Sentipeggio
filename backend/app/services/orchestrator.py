"""Connects confirmed signals to user accounts, and manages what is already open."""

import asyncio
import logging
import weakref
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime
from decimal import ROUND_DOWN, Decimal
from typing import Any

from ccxt.base.errors import BaseError, OrderNotFound
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from web3.exceptions import Web3Exception

from app.core.config import ExecutionMode, Settings
from app.core.constants import MIN_CONFIRMATION_MOVE
from app.core.crypto import SecretCipher
from app.db.base import utcnow
from app.dex.abi import ERC20_ABI
from app.dex.executor import DexExecutor, GasTooHighError, SwapError, SwapRequest
from app.dex.wallet import WalletSigner, checksum
from app.intelligence.market_data import MarketDataProvider
from app.models import (
    AuditLog,
    DexWalletConfig,
    Position,
    RiskProfile,
    SignalEvent,
    Token,
    TradeOrder,
    UserExchangeKey,
)
from app.models.enums import (
    Exchange,
    OrderRole,
    OrderSide,
    OrderStatus,
    OrderType,
    PositionStatus,
    SignalDirection,
    SignalStatus,
    VenueType,
)
from app.services import trade_texts
from app.services.notifications import Notifier
from app.trading.cex_executor import (
    LIVE,
    CexExecutor,
    EntryRequest,
    ExchangeCredentials,
    ExchangeSafetyError,
    ExecutionResult,
    ExecutionStatus,
    PlacedOrder,
    client_order_id,
    create_exchange_client,
)
from app.trading.risk import (
    PortfolioState,
    RiskLimits,
    RiskViolation,
    assert_can_open,
    breakeven_stop,
    build_bracket,
    is_stop_hit,
    leverage_for_score,
    pnl_usd,
    trade_fee_usd,
    update_trailing_stop,
)

logger = logging.getLogger(__name__)

# Below this, moving the exchange stop is not worth an API call.
_MIN_STOP_MOVE = Decimal("0.0025")

Web3Factory = Callable[[DexWalletConfig], Awaitable[Any]]
# (exchange, credentials, mode, environment=...) -> ccxt-like client
ClientFactory = Callable[..., Any]

LIVE_DISABLED_MESSAGE = (
    "Gerçek para ile işlem bu sunucuda kapalı. Testnet anahtarı kullanın; gerçek hesap için "
    "sunucu sahibinin LIVE_TRADING_ENABLED=true ayarını açması gerekir."
)

# "Check the portfolio, trade, record it" must not interleave for one user, or two
# requests both pass the checks before either position exists. This guards a single
# process only: several API replicas need a database-level guard as well.
_USER_LOCKS: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()


def user_lock(user_id: str) -> asyncio.Lock:
    """The lock for one user's trading actions. Not re-entrant; never hold two of them."""
    lock = _USER_LOCKS.get(user_id)
    if lock is None:
        lock = _USER_LOCKS[user_id] = asyncio.Lock()
    return lock


async def has_open_trades(session: AsyncSession, user_id: str, key_id: str | None = None) -> bool:
    """Open positions or resting entries of a user, optionally of one exchange key only."""
    positions = select(Position.id).where(
        Position.user_id == user_id, Position.status == PositionStatus.OPEN
    )
    if key_id is not None:
        positions = positions.where(Position.credential_id == key_id)
    if await session.scalar(positions.limit(1)):
        return True
    waiting = await session.scalars(
        select(TradeOrder).where(
            TradeOrder.user_id == user_id,
            TradeOrder.role == OrderRole.ENTRY,
            TradeOrder.status == OrderStatus.OPEN,
        )
    )
    return any(
        is_pending_entry(order) and key_id in (None, (order.meta or {}).get("key_id"))
        for order in waiting.all()
    )


def key_context(user_id: str, exchange: str, field: str) -> str:
    return f"exchange-key:{user_id}:{exchange}:{field}"


def seal_credentials(
    cipher: SecretCipher, user_id: str, exchange: Exchange, credentials: ExchangeCredentials
) -> dict[str, str | None]:
    def seal(field: str, value: str | None) -> str | None:
        return None if value is None else cipher.encrypt(
            value, key_context(user_id, exchange.value, field)
        )

    return {
        "api_key_enc": seal("key", credentials.api_key),
        "api_secret_enc": seal("secret", credentials.api_secret),
        "passphrase_enc": seal("passphrase", credentials.passphrase),
    }


def open_credentials(cipher: SecretCipher, key: UserExchangeKey) -> ExchangeCredentials:
    def unseal(field: str, sealed: str | None) -> str | None:
        return None if sealed is None else cipher.decrypt(
            sealed, key_context(key.user_id, key.exchange.value, field)
        )

    return ExchangeCredentials(
        api_key=unseal("key", key.api_key_enc) or "",
        api_secret=unseal("secret", key.api_secret_enc) or "",
        passphrase=unseal("passphrase", key.passphrase_enc),
    )


@dataclass(frozen=True, slots=True)
class ManualLevels:
    """What a person typed in the manual trade form; None keeps the risk profile's value.

    The levels are distances from the fill, so they follow the real entry price.
    """

    margin_usdt: Decimal | None = None
    stop_loss_pct: Decimal | None = None
    tp1_pct: Decimal | None = None
    tp2_pct: Decimal | None = None
    # Rest a limit entry at this price instead of entering at the market.
    limit_price: Decimal | None = None


_INT_LIMITS = frozenset({"max_leverage", "max_slippage_bps", "max_open_positions"})


def limits_to_meta(limits: RiskLimits) -> dict[str, str | None]:
    """RiskLimits as JSON, kept with a resting entry so its fill is bracketed as chosen."""
    return {
        item.name: None if getattr(limits, item.name) is None else str(getattr(limits, item.name))
        for item in fields(limits)
    }


def limits_from_meta(data: dict[str, Any]) -> RiskLimits:
    values: dict[str, Any] = {}
    for item in fields(RiskLimits):
        if item.name not in data:
            continue
        raw = data[item.name]
        values[item.name] = (
            None if raw is None else int(raw) if item.name in _INT_LIMITS else Decimal(raw)
        )
    return RiskLimits(**values)


def is_pending_entry(order: TradeOrder) -> bool:
    return (
        order.role is OrderRole.ENTRY
        and order.status is OrderStatus.OPEN
        and bool((order.meta or {}).get("pending_entry"))
    )


def apply_manual_levels(limits: RiskLimits, levels: ManualLevels, equity: Decimal) -> RiskLimits:
    """The profile's limits with the user's choices in place.

    Margin may be lower than the per-trade cap, never higher. A stop and the
    take-profits may be set freely within what RiskLimits and the liquidation check
    allow, so a stop can never be removed or pushed past liquidation.
    """
    changes: dict[str, Decimal] = {}
    if levels.margin_usdt is not None:
        if equity <= 0:
            raise RiskViolation("no_equity", "account equity must be positive")
        fraction = levels.margin_usdt / equity
        if fraction > limits.max_capital_per_trade:
            raise RiskViolation(
                "capital_limit",
                f"margin above {limits.max_capital_per_trade:.0%} of equity "
                f"({equity * limits.max_capital_per_trade:.2f} USDT)",
            )
        changes["max_capital_per_trade"] = fraction
    for field in ("stop_loss_pct", "tp1_pct", "tp2_pct"):
        value = getattr(levels, field)
        if value is not None:
            changes[field] = value
    return replace(limits, **changes) if changes else limits


@dataclass(frozen=True, slots=True)
class DispatchOutcome:
    user_id: str
    status: str
    reason: str = ""
    position_id: str | None = None


def _order_status(status: str | None) -> OrderStatus:
    return {
        "open": OrderStatus.OPEN,
        "closed": OrderStatus.FILLED,
        "canceled": OrderStatus.CANCELED,
        "cancelled": OrderStatus.CANCELED,
        "rejected": OrderStatus.REJECTED,
        "expired": OrderStatus.CANCELED,
    }.get(status or "", OrderStatus.PENDING)


class ExecutionOrchestrator:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        cipher: SecretCipher,
        notifier: Notifier | None = None,
        client_factory: ClientFactory = create_exchange_client,
        web3_factory: Web3Factory | None = None,
        market: MarketDataProvider | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.cipher = cipher
        self.notifier = notifier
        self.client_factory = client_factory
        self.web3_factory = web3_factory
        self.market = market

    # Entry --------------------------------------------------------------------------
    async def dispatch(self, signal: SignalEvent) -> list[DispatchOutcome]:
        """Open positions for every eligible user. One user's failure stays theirs."""
        # Checked again here so that no other caller can bypass the hybrid rule.
        if signal.status is not SignalStatus.CONFIRMED:
            raise RiskViolation("unconfirmed_signal", "only confirmed signals can be executed")
        if signal.price_move is None or signal.price_move < MIN_CONFIRMATION_MOVE:
            raise RiskViolation("unconfirmed_signal", "signal lacks the 2% market confirmation")

        user_ids = await self.session.scalars(
            select(RiskProfile.user_id).where(
                RiskProfile.auto_trade_enabled.is_(True),
                RiskProfile.kill_switch_active.is_(False),
            )
        )
        outcomes: list[DispatchOutcome] = []
        for user_id in user_ids.all():
            async with user_lock(user_id):
                try:
                    profile = await self.session.get(
                        RiskProfile, user_id, populate_existing=True
                    )
                    outcome = await self._execute_for_user(signal, profile)
                except Exception:
                    logger.exception("dispatch failed for user %s", user_id)
                    # A rollback expires every loaded object, the signal included.
                    await self.session.rollback()
                    await self.session.refresh(signal)
                    outcome = DispatchOutcome(user_id, "error", "internal error")
            outcomes.append(outcome)

        if any(outcome.position_id for outcome in outcomes):
            signal.status = SignalStatus.EXECUTED
        await self.session.commit()
        return outcomes

    async def _execute_for_user(
        self, signal: SignalEvent, profile: RiskProfile
    ) -> DispatchOutcome:
        user_id = profile.user_id
        if signal.composite_score < profile.min_signal_score:
            return DispatchOutcome(user_id, "skipped", "score below user threshold")

        token = signal.token
        key = await self._active_key(user_id) if token.cex_symbol else None
        if key is not None:
            if not self.environment_allowed(key):
                return DispatchOutcome(user_id, "blocked", "live_disabled")
            return await self._execute_cex(signal, profile, token, key)

        wallet = await self._active_wallet(user_id)
        if (
            wallet is not None
            and signal.direction is SignalDirection.LONG
            and token.dex_pair_address
            and token.contract_address
            and token.dex_quote_address
            and self.web3_factory is not None
        ):
            return await self._execute_dex(signal, profile, token, wallet)
        return DispatchOutcome(user_id, "skipped", "no usable venue")

    async def _portfolio(
        self, profile: RiskProfile, symbol: str, equity: Decimal
    ) -> PortfolioState:
        user_id = profile.user_id
        open_count = await self.session.scalar(
            select(func.count()).select_from(Position).where(
                Position.user_id == user_id, Position.status == PositionStatus.OPEN
            )
        )
        same_symbol = await self.session.scalar(
            select(func.count()).select_from(Position).where(
                Position.user_id == user_id,
                Position.status == PositionStatus.OPEN,
                Position.symbol == symbol,
            )
        )
        # A resting limit entry will become a position; it counts as one already.
        pending = [
            order.symbol for order in await self._pending_entries(user_id)
        ]
        open_count = (open_count or 0) + len(pending)
        same_symbol = (same_symbol or 0) + pending.count(symbol)
        start_of_day = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        closed_today = await self.session.execute(
            select(Position.realized_pnl_usd).where(
                Position.user_id == user_id,
                Position.status == PositionStatus.CLOSED,
                Position.closed_at >= start_of_day,
            )
        )
        return PortfolioState(
            equity=equity,
            realized_pnl_today=sum(closed_today.scalars().all(), Decimal(0)),
            open_positions=open_count,
            has_position_on_symbol=bool(same_symbol),
            kill_switch_active=profile.kill_switch_active,
            auto_trade_enabled=profile.auto_trade_enabled,
        )

    async def _pending_entries(self, user_id: str | None = None) -> list[TradeOrder]:
        statement = select(TradeOrder).where(
            TradeOrder.role == OrderRole.ENTRY,
            TradeOrder.status == OrderStatus.OPEN,
            TradeOrder.position_id.is_(None),
        )
        if user_id is not None:
            statement = statement.where(TradeOrder.user_id == user_id)
        rows = await self.session.execute(statement.order_by(TradeOrder.created_at))
        return [order for order in rows.scalars().all() if is_pending_entry(order)]

    async def _already_processed(self, client_id: str) -> bool:
        return (
            await self.session.scalar(
                select(TradeOrder.id).where(TradeOrder.client_order_id == client_id)
            )
        ) is not None

    def environment_allowed(self, key: UserExchangeKey) -> bool:
        """Testnet keys always; live keys only while the server allows real money."""
        return key.environment != LIVE or bool(self.settings.live_trading_enabled)

    def mode_label(self, key: UserExchangeKey) -> str:
        """What an order row records: "mock", or the key's own "testnet" / "live"."""
        if self.settings.execution_mode is ExecutionMode.MOCK:
            return ExecutionMode.MOCK.value
        return key.environment

    def _executor(self, key: UserExchangeKey) -> CexExecutor:
        """A client for this key's own environment; the factory refuses live when disabled."""
        client = self.client_factory(
            key.exchange,
            open_credentials(self.cipher, key),
            self.settings.execution_mode,
            environment=key.environment,
        )
        return CexExecutor(client, key.exchange)

    async def account_equity(self, user_id: str) -> Decimal | None:
        """USDT equity of the user's active key; None when there is no usable key."""
        key = await self._active_key(user_id)
        if key is None or not self.environment_allowed(key):
            return None
        try:
            executor = self._executor(key)
        except ExchangeSafetyError:
            return None
        try:
            return await executor.fetch_equity()
        except BaseError as exc:
            logger.warning("equity unavailable for user %s: %s", user_id, type(exc).__name__)
            return None
        finally:
            await executor.close()

    async def account_overview(self, key: UserExchangeKey) -> dict[str, Any]:
        """Balance and open positions of one key, read from the venue. Raises on failure."""
        if not self.environment_allowed(key):
            raise RiskViolation("live_disabled", LIVE_DISABLED_MESSAGE)
        executor = self._executor(key)
        try:
            return await executor.account_overview()
        finally:
            await executor.close()

    async def tracked_symbols(self, user_id: str, key_id: str) -> set[str]:
        """Markets where the app itself manages an open position on this key."""
        return {p.symbol for p in await self._open_cex_positions(user_id, key_id)}

    async def close_venue_position(self, key: UserExchangeKey, symbol: str) -> bool:
        """Close a position that exists on the exchange but not in the app.

        False when the exchange holds nothing on that market any more.
        """
        if not self.environment_allowed(key):
            raise RiskViolation("live_disabled", LIVE_DISABLED_MESSAGE)
        async with user_lock(key.user_id):
            if symbol in await self.tracked_symbols(key.user_id, key.id):
                raise RiskViolation("position_tracked", "close this trade from the trades page")
            executor = self._executor(key)
            try:
                closing = await executor.close_market(symbol)
            finally:
                await executor.close()
            if closing is None:
                return False
            self._audit(
                key.user_id,
                "venue_position_closed",
                {"symbol": symbol, "contracts": str(closing.filled)},
            )
            await self.session.commit()
            return True

    async def _execute_cex(
        self, signal: SignalEvent, profile: RiskProfile, token: Token, key: UserExchangeKey
    ) -> DispatchOutcome:
        user_id = profile.user_id
        symbol = token.cex_symbol or ""
        idempotency = f"{signal.id}:{user_id}"
        if await self._already_processed(client_order_id(idempotency, OrderRole.ENTRY.value)):
            return DispatchOutcome(user_id, "duplicate", "already processed")

        limits = RiskLimits.from_profile(profile)
        executor = self._executor(key)
        try:
            equity = await executor.fetch_equity()
            try:
                assert_can_open(await self._portfolio(profile, symbol, equity), limits)
            except RiskViolation as exc:
                self._audit(user_id, "trade_blocked", {"signal": signal.id, "code": exc.code})
                await self.session.commit()
                return DispatchOutcome(user_id, "blocked", exc.code)

            result = await executor.open_position(
                EntryRequest(
                    symbol=symbol,
                    direction=signal.direction,
                    leverage=leverage_for_score(signal.composite_score, limits.max_leverage),
                    limits=limits,
                    idempotency_key=idempotency,
                )
            )
        finally:
            await executor.close()
        return await self._record_cex(
            signal.id, signal.direction, profile, key, symbol, result, limits
        )

    async def _record_cex(
        self,
        signal_id: str | None,
        direction: SignalDirection,
        profile: RiskProfile,
        key: UserExchangeKey,
        symbol: str,
        result: ExecutionResult,
        limits: RiskLimits,
        entry_row: TradeOrder | None = None,
    ) -> DispatchOutcome:
        """Store the outcome. ``entry_row`` is a resting entry recorded earlier."""
        user_id = profile.user_id
        position: Position | None = None
        if result.status is ExecutionStatus.FILLED and result.bracket and result.size:
            filled, average = result.filled_base, result.average_price or Decimal(0)
            position = Position(
                user_id=user_id,
                signal_id=signal_id,
                venue_type=VenueType.CEX,
                venue=key.exchange.value,
                credential_id=key.id,
                symbol=symbol,
                direction=direction,
                entry_price=average,
                amount=filled,
                remaining_amount=filled,
                leverage=result.size.leverage,
                margin_usd=filled * average / result.size.leverage,
                stop_price=result.bracket.stop_price,
                watermark_price=average,
                trailing_stop_pct=limits.trailing_stop_pct,
                tp1_price=result.bracket.take_profits[0].price,
                tp2_price=result.bracket.take_profits[1].price,
                tp1_amount=result.bracket.take_profits[0].amount,
                opened_at=utcnow(),
            )
            self.session.add(position)
            await self.session.flush()

        parent_id: str | None = None
        for placed in result.orders:
            if entry_row is not None and placed.role is OrderRole.ENTRY:
                entry_row.status = _order_status(placed.status)
                entry_row.filled_amount = placed.filled
                entry_row.avg_fill_price = placed.average
                entry_row.position_id = position.id if position else None
                entry_row.error = None if position else result.reason[:500]
                entry_row.meta = {**(entry_row.meta or {}), "pending_entry": False}
                parent_id = entry_row.id
                continue
            order = TradeOrder(
                client_order_id=placed.client_order_id,
                user_id=user_id,
                signal_id=signal_id,
                position_id=position.id if position else None,
                parent_order_id=parent_id,
                venue_type=VenueType.CEX,
                venue=key.exchange.value,
                execution_mode=self.mode_label(key),
                symbol=symbol,
                side=OrderSide(placed.side),
                role=placed.role,
                order_type=OrderType(placed.order_type),
                status=_order_status(placed.status),
                amount=placed.amount,
                price=placed.price,
                trigger_price=placed.trigger_price,
                filled_amount=placed.filled,
                avg_fill_price=placed.average,
                external_order_id=placed.external_id,
                error=None if position else result.reason[:500],
            )
            self.session.add(order)
            await self.session.flush()
            parent_id = parent_id or order.id

        self._audit(
            user_id,
            "trade_" + result.status.value,
            {
                "signal": signal_id,
                "manual": signal_id is None,
                "symbol": symbol,
                "reason": result.reason,
            },
        )
        if result.status is ExecutionStatus.MANUAL_INTERVENTION:
            # New entries stop until a human has dealt with the unprotected position.
            profile.kill_switch_active = True
            profile.kill_switch_at = utcnow()
        await self.session.commit()

        if result.status is ExecutionStatus.FILLED:
            await self._alert(
                user_id, "position_opened", trade_texts.opened(symbol, direction.value)
            )
        elif result.status in (ExecutionStatus.FLATTENED, ExecutionStatus.MANUAL_INTERVENTION):
            await self._alert(
                user_id,
                f"execution_{result.status.value}",
                trade_texts.entry_failed(
                    symbol, result.status is ExecutionStatus.MANUAL_INTERVENTION
                ),
            )
        return DispatchOutcome(
            user_id, result.status.value, result.reason, position.id if position else None
        )

    async def _execute_dex(
        self,
        signal: SignalEvent,
        profile: RiskProfile,
        token: Token,
        wallet: DexWalletConfig,
    ) -> DispatchOutcome:
        """Spot buy through the router. DEX positions are long-only, with software exits."""
        user_id = profile.user_id
        symbol = f"{token.symbol}/DEX"
        entry_id = client_order_id(f"{signal.id}:{user_id}", "dex-entry")
        if await self._already_processed(entry_id):
            return DispatchOutcome(user_id, "duplicate", "already processed")

        limits = RiskLimits.from_profile(profile)
        w3 = await self.web3_factory(wallet)  # type: ignore[misc]
        signer = WalletSigner.from_sealed(
            self.cipher, user_id, wallet.address, wallet.private_key_enc
        )
        quote = w3.eth.contract(address=checksum(token.dex_quote_address), abi=ERC20_ABI)
        decimals = await quote.functions.decimals().call()
        balance = await quote.functions.balanceOf(signer.address).call()
        equity = Decimal(balance) / 10**decimals

        try:
            assert_can_open(await self._portfolio(profile, symbol, equity), limits)
            amount_in = int(Decimal(balance) * limits.max_capital_per_trade)
            swap = await DexExecutor(w3, signer, wallet.router_address).swap(
                SwapRequest(
                    token_in=token.dex_quote_address or "",
                    token_out=token.contract_address or "",
                    pair=token.dex_pair_address or "",
                    amount_in=amount_in,
                    limits=limits,
                    max_slippage_bps=wallet.max_slippage_bps,
                    max_gas_gwei=wallet.max_gas_gwei,
                )
            )
        except RiskViolation as exc:
            self._audit(user_id, "trade_blocked", {"signal": signal.id, "code": exc.code})
            await self.session.commit()
            return DispatchOutcome(user_id, "blocked", exc.code)
        except (SwapError, GasTooHighError, Web3Exception) as exc:
            code = getattr(exc, "code", type(exc).__name__)
            self._audit(user_id, "swap_failed", {"signal": signal.id, "code": code})
            await self.session.commit()
            return DispatchOutcome(user_id, "failed", str(code))

        token_contract = w3.eth.contract(address=checksum(token.contract_address), abi=ERC20_ABI)
        token_decimals = await token_contract.functions.decimals().call()
        spent = Decimal(swap.amount_in) / 10**decimals
        received = Decimal(swap.amount_out) / 10**token_decimals
        entry_price = spent / received
        bracket = build_bracket(SignalDirection.LONG, entry_price, received, limits)

        position = Position(
            user_id=user_id,
            signal_id=signal.id,
            venue_type=VenueType.DEX,
            venue=str(wallet.chain_id),
            credential_id=wallet.id,
            symbol=symbol,
            direction=SignalDirection.LONG,
            entry_price=entry_price,
            amount=received,
            remaining_amount=received,
            leverage=1,
            margin_usd=spent,
            stop_price=bracket.stop_price,
            watermark_price=entry_price,
            trailing_stop_pct=limits.trailing_stop_pct,
            tp1_price=bracket.take_profits[0].price,
            tp2_price=bracket.take_profits[1].price,
            tp1_amount=bracket.take_profits[0].amount,
            opened_at=utcnow(),
        )
        self.session.add(position)
        await self.session.flush()
        self.session.add(
            TradeOrder(
                client_order_id=entry_id,
                user_id=user_id,
                signal_id=signal.id,
                position_id=position.id,
                venue_type=VenueType.DEX,
                venue=str(wallet.chain_id),
                execution_mode=self.settings.execution_mode.value,
                symbol=symbol,
                side=OrderSide.BUY,
                role=OrderRole.ENTRY,
                order_type=OrderType.SWAP,
                status=OrderStatus.FILLED,
                amount=spent,
                filled_amount=received,
                avg_fill_price=entry_price,
                tx_hash=swap.tx_hash,
            )
        )
        self._audit(user_id, "trade_filled", {"signal": signal.id, "symbol": symbol})
        await self.session.commit()
        await self._alert(user_id, "position_opened", trade_texts.opened(symbol, "long"))
        return DispatchOutcome(user_id, "filled", "", position.id)

    # Open positions ------------------------------------------------------------------
    async def manage_open_positions(self) -> int:
        rows = await self.session.execute(
            select(Position.id, Position.user_id).where(Position.status == PositionStatus.OPEN)
        )
        managed = 0
        for position_id, user_id in rows.all():
            async with user_lock(user_id):
                try:
                    # Re-read under the lock: an API close may have finished meanwhile.
                    position = await self.session.get(
                        Position, position_id, populate_existing=True
                    )
                    if position is None or position.status is not PositionStatus.OPEN:
                        continue
                    if position.venue_type is VenueType.CEX:
                        await self._manage_cex(position, close_lost_demo=True)
                    else:
                        await self._manage_dex(position)
                    await self.session.commit()
                    managed += 1
                except Exception:
                    logger.exception("could not manage position %s", position_id)
                    await self.session.rollback()
        return managed

    async def _manage_cex(self, position: Position, close_lost_demo: bool = False) -> None:
        """``close_lost_demo``: background checks only. A user's own close books a
        forgotten demo trade as "manual" through its own fallback."""
        key = await self.session.get(UserExchangeKey, position.credential_id)
        if key is None or not key.is_active:
            return
        if not self.environment_allowed(key):
            # The stop and take-profits keep resting on the venue; only trailing pauses.
            logger.warning("position %s is on a live key while live is disabled", position.id)
            return
        executor = self._executor(key)
        try:
            contract_size = await executor.contract_size(position.symbol)
            rows = await self.session.execute(
                select(TradeOrder).where(
                    TradeOrder.position_id == position.id,
                    TradeOrder.status == OrderStatus.OPEN,
                )
            )
            open_orders = list(rows.scalars().all())
            for order in open_orders:
                try:
                    remote = await executor.fetch_bracket_order(
                        order.external_order_id, position.symbol
                    )
                except OrderNotFound:
                    mock = self.settings.execution_mode is ExecutionMode.MOCK
                    if not (close_lost_demo and mock):
                        raise
                    # The demo exchange lives in memory and forgot this trade when the
                    # server restarted; it would otherwise stay "open" forever.
                    await self._close_lost_demo_position(position, executor, open_orders)
                    return
                status = _order_status(remote.get("status"))
                if status is OrderStatus.OPEN:
                    continue
                order.status = status
                order.filled_amount = Decimal(str(remote.get("filled") or 0))
                average = remote.get("average")
                order.avg_fill_price = None if average is None else Decimal(str(average))

            filled = [
                o for o in open_orders
                if o.status is OrderStatus.FILLED and o.avg_fill_price is not None
            ]
            for order in sorted(filled, key=lambda o: o.role is OrderRole.STOP_LOSS):
                amount = order.filled_amount * contract_size
                self._realize_cex(position, order.avg_fill_price, amount)
                position.remaining_amount = max(position.remaining_amount - amount, Decimal(0))
                if order.role is OrderRole.TAKE_PROFIT:
                    position.tp1_filled = True

            still_open = [o for o in open_orders if o.status is OrderStatus.OPEN]
            stop_filled = any(o.role is OrderRole.STOP_LOSS for o in filled)
            if stop_filled or position.remaining_amount <= 0:
                for order in still_open:
                    await executor.cancel_quietly(order.external_order_id, position.symbol)
                    order.status = OrderStatus.CANCELED
                self._close(position, "stop_loss" if stop_filled else "take_profit")
                await self.session.flush()
                await self._alert(
                    position.user_id,
                    "position_closed",
                    trade_texts.closed(
                        position.symbol, position.close_reason, position.realized_pnl_usd
                    ),
                )
                return

            stop_order = next((o for o in still_open if o.role is OrderRole.STOP_LOSS), None)
            if stop_order is None:
                logger.error("position %s has no working stop", position.id)
                return

            last = await executor.fetch_last_price(position.symbol)
            target = await self._next_stop(position, last, took_profit=bool(filled))
            remaining_contracts = position.remaining_amount / contract_size
            resize = bool(filled)
            if target == position.stop_price and not resize:
                return
            new_id = await executor.replace_stop(
                position.symbol,
                position.direction,
                remaining_contracts,
                stop_order.external_order_id,
                target,
                f"{position.id}:{len(open_orders)}:{position.remaining_amount}",
            )
            stop_order.status = OrderStatus.CANCELED
            position.stop_price = target
            self.session.add(
                TradeOrder(
                    client_order_id=client_order_id(f"{position.id}:{new_id}", "stop"),
                    user_id=position.user_id,
                    signal_id=position.signal_id,
                    position_id=position.id,
                    venue_type=VenueType.CEX,
                    venue=position.venue,
                    execution_mode=self.mode_label(key),
                    symbol=position.symbol,
                    side=stop_order.side,
                    role=OrderRole.STOP_LOSS,
                    order_type=OrderType.MARKET,
                    status=OrderStatus.OPEN,
                    amount=remaining_contracts,
                    trigger_price=target,
                    external_order_id=new_id,
                )
            )
        finally:
            await executor.close()

    async def _next_stop(self, position: Position, last: Decimal, took_profit: bool) -> Decimal:
        stop = position.stop_price
        if took_profit:
            stop = breakeven_stop(position.direction, position.entry_price, stop)
        update = update_trailing_stop(
            position.direction,
            position.watermark_price,
            stop,
            last,
            position.trailing_stop_pct,
        )
        position.watermark_price = update.watermark
        if took_profit:
            return update.stop_price
        change = abs(update.stop_price - position.stop_price) / position.stop_price
        return update.stop_price if change >= _MIN_STOP_MOVE else position.stop_price

    async def _manage_dex(self, position: Position) -> None:
        """DEXes have no resting orders, so stops and targets are enforced here."""
        wallet = await self.session.get(DexWalletConfig, position.credential_id)
        if wallet is None or not wallet.is_active or self.web3_factory is None:
            return
        token = await self.session.scalar(
            select(Token).where(Token.symbol == position.symbol.split("/")[0]).limit(1)
        )
        if token is None:
            return
        price = (await self.market.snapshot(token)).price

        update = update_trailing_stop(
            position.direction,
            position.watermark_price,
            position.stop_price,
            price,
            position.trailing_stop_pct,
        )
        position.watermark_price, position.stop_price = update.watermark, update.stop_price

        if is_stop_hit(position.direction, price, position.stop_price):
            await self._swap_out(position, wallet, token, position.remaining_amount, price)
            self._close(position, "stop_loss")
        elif position.tp2_price and price >= position.tp2_price:
            await self._swap_out(position, wallet, token, position.remaining_amount, price)
            self._close(position, "take_profit")
        elif position.tp1_price and price >= position.tp1_price and not position.tp1_filled:
            await self._swap_out(position, wallet, token, position.tp1_amount or Decimal(0), price)
            position.tp1_filled = True
            position.stop_price = breakeven_stop(
                position.direction, position.entry_price, position.stop_price
            )

    async def _swap_out(
        self,
        position: Position,
        wallet: DexWalletConfig,
        token: Token,
        amount: Decimal,
        price: Decimal,
    ) -> None:
        w3 = await self.web3_factory(wallet)  # type: ignore[misc]
        signer = WalletSigner.from_sealed(
            self.cipher, position.user_id, wallet.address, wallet.private_key_enc
        )
        contract = w3.eth.contract(address=checksum(token.contract_address), abi=ERC20_ABI)
        decimals = await contract.functions.decimals().call()
        profile = await self.session.get(RiskProfile, position.user_id)
        swap = await DexExecutor(w3, signer, wallet.router_address).swap(
            SwapRequest(
                token_in=token.contract_address or "",
                token_out=token.dex_quote_address or "",
                pair=token.dex_pair_address or "",
                amount_in=int(amount * 10**decimals),
                limits=RiskLimits.from_profile(profile),
                max_slippage_bps=wallet.max_slippage_bps,
                max_gas_gwei=wallet.max_gas_gwei,
            )
        )
        # Book what the pool actually paid, fee and slippage included, not the feed price.
        quote = w3.eth.contract(address=checksum(token.dex_quote_address), abi=ERC20_ABI)
        received = Decimal(swap.amount_out or 0) / 10 ** await quote.functions.decimals().call()
        sold = Decimal(swap.amount_in) / 10**decimals
        exit_price = received / sold if received > 0 and sold > 0 else price
        position.realized_pnl_usd += pnl_usd(
            position.direction, position.entry_price, exit_price, amount
        )
        position.remaining_amount -= amount
        self.session.add(
            TradeOrder(
                client_order_id=client_order_id(f"{position.id}:{swap.tx_hash}", "dex-exit"),
                user_id=position.user_id,
                signal_id=position.signal_id,
                position_id=position.id,
                venue_type=VenueType.DEX,
                venue=position.venue,
                execution_mode=self.settings.execution_mode.value,
                symbol=position.symbol,
                side=OrderSide.SELL,
                role=OrderRole.CLOSE,
                order_type=OrderType.SWAP,
                status=OrderStatus.FILLED,
                amount=amount,
                filled_amount=amount,
                avg_fill_price=exit_price,
                tx_hash=swap.tx_hash,
            )
        )

    # Manual trades -------------------------------------------------------------------
    async def open_manual(
        self,
        user_id: str,
        token: Token,
        direction: SignalDirection,
        leverage: int,
        request_id: str,
        levels: ManualLevels | None = None,
    ) -> DispatchOutcome:
        """A trade the user asks for. It skips the signal gates, never the risk rules.

        Position size, the leverage cap, the stop and both take-profits, the open
        position limit, the daily loss limit and the kill switch apply exactly as they
        do to a signal. Only "auto trading on" is not required, because a person chose
        this trade.
        """
        if direction is SignalDirection.NEUTRAL:
            raise RiskViolation("invalid_direction", "choose long or short")
        async with user_lock(user_id):
            return await self._open_manual(
                user_id, token, direction, leverage, request_id, levels or ManualLevels()
            )

    async def _open_manual(
        self,
        user_id: str,
        token: Token,
        direction: SignalDirection,
        leverage: int,
        request_id: str,
        levels: ManualLevels,
    ) -> DispatchOutcome:
        # Re-read under the lock: the kill switch may have been set while waiting for it.
        profile = await self.session.get(RiskProfile, user_id, populate_existing=True)
        if not token.cex_symbol:
            raise RiskViolation("no_market", f"{token.symbol} has no exchange market")
        key = await self._active_key(user_id)
        if key is None:
            raise RiskViolation("no_exchange_key", "connect an exchange account first")
        if not self.environment_allowed(key):
            raise RiskViolation("live_disabled", LIVE_DISABLED_MESSAGE)

        symbol = token.cex_symbol
        idempotency = f"manual:{user_id}:{request_id}"
        if await self._already_processed(client_order_id(idempotency, OrderRole.ENTRY.value)):
            return DispatchOutcome(user_id, "duplicate", "already processed")

        limits = RiskLimits.from_profile(profile)
        executor = self._executor(key)
        try:
            equity = await executor.fetch_equity()
            state = replace(await self._portfolio(profile, symbol, equity), auto_trade_enabled=True)
            try:
                assert_can_open(state, limits)
                limits = apply_manual_levels(limits, levels, equity)
            except RiskViolation as exc:
                self._audit(user_id, "manual_trade_blocked", {"symbol": symbol, "code": exc.code})
                await self.session.commit()
                return DispatchOutcome(user_id, "blocked", exc.code)
            request = EntryRequest(
                symbol=symbol,
                direction=direction,
                leverage=max(1, min(leverage, limits.max_leverage)),
                limits=limits,
                idempotency_key=idempotency,
            )
            if levels.limit_price is not None:
                result = await executor.place_limit_entry(request, levels.limit_price)
            else:
                result = await executor.open_position(request)
        finally:
            await executor.close()
        if result.status is not ExecutionStatus.PENDING:
            return await self._record_cex(None, direction, profile, key, symbol, result, limits)

        placed = result.orders[0]
        entry = TradeOrder(
            client_order_id=placed.client_order_id,
            user_id=user_id,
            venue_type=VenueType.CEX,
            venue=key.exchange.value,
            execution_mode=self.mode_label(key),
            symbol=symbol,
            side=OrderSide(placed.side),
            role=OrderRole.ENTRY,
            order_type=OrderType.LIMIT,
            status=OrderStatus.OPEN,
            amount=placed.amount,
            price=placed.price,
            filled_amount=placed.filled,
            external_order_id=placed.external_id,
            meta={
                "pending_entry": True,
                "key_id": key.id,
                "direction": direction.value,
                "leverage": request.leverage,
                "idempotency": idempotency,
                "limits": limits_to_meta(limits),
            },
        )
        self.session.add(entry)
        self._audit(user_id, "limit_entry_placed", {"symbol": symbol, "price": str(placed.price)})
        await self.session.commit()
        # A limit at or through the market fills at once; bracket it now, not next tick.
        settled = await self._settle_pending(entry)
        if settled is not None:
            return settled
        return DispatchOutcome(user_id, "pending", "waiting_for_fill")

    async def settle_pending_entries(self) -> int:
        """Worker tick: bracket resting limit entries that filled. Returns how many settled."""
        settled = 0
        for order_id, user_id in [(o.id, o.user_id) for o in await self._pending_entries()]:
            async with user_lock(user_id):
                try:
                    order = await self.session.get(TradeOrder, order_id, populate_existing=True)
                    if order is None or not is_pending_entry(order):
                        continue
                    if await self._settle_pending(order) is not None:
                        settled += 1
                except Exception:
                    logger.exception("could not settle limit entry %s", order_id)
                    await self.session.rollback()
        return settled

    async def cancel_pending_entry(self, user_id: str, order_id: str) -> DispatchOutcome:
        """Withdraw a resting limit entry. Anything that filled first is bracketed."""
        async with user_lock(user_id):
            order = await self.session.get(TradeOrder, order_id, populate_existing=True)
            if order is None or order.user_id != user_id:
                raise RiskViolation("order_not_found", "no such order")
            if not is_pending_entry(order):
                raise RiskViolation("not_pending", "this order is no longer waiting")
            outcome = await self._settle_pending(order, cancel=True)
            if outcome is None:
                raise RiskViolation("cancel_unconfirmed", "the exchange did not confirm the cancel")
            return outcome

    async def _settle_pending(
        self, order: TradeOrder, cancel: bool = False
    ) -> DispatchOutcome | None:
        """None while the entry still waits; otherwise it is recorded as filled or not."""
        meta = order.meta or {}
        key = await self.session.get(UserExchangeKey, meta.get("key_id"))
        profile = await self.session.get(RiskProfile, order.user_id)
        if key is None or profile is None:
            raise RiskViolation("no_exchange_key", "the key of this order is gone")
        direction = SignalDirection(meta["direction"])
        limits = limits_from_meta(meta["limits"])
        request = EntryRequest(
            symbol=order.symbol,
            direction=direction,
            leverage=int(meta["leverage"]),
            limits=limits,
            idempotency_key=meta["idempotency"],
        )
        executor = self._executor(key)
        try:
            result = await executor.resume_limit_entry(
                request, order.external_order_id, order.price, cancel=cancel
            )
        finally:
            await executor.close()
        if result is None:
            return None
        return await self._record_cex(
            None, direction, profile, key, order.symbol, result, limits, entry_row=order
        )

    async def close_position(self, user_id: str, position_id: str) -> Position:
        """Close one position now: cancel its stop and take-profits, exit the rest."""
        async with user_lock(user_id):
            return await self._close_position(user_id, position_id)

    async def _owned_open_position(self, user_id: str, position_id: str) -> Position:
        """Read under the user's lock, so a close that just finished is seen."""
        position = await self.session.get(Position, position_id, populate_existing=True)
        if position is None or position.user_id != user_id:
            raise LookupError("position")
        if position.status is not PositionStatus.OPEN:
            raise RiskViolation("position_closed", "position is already closed")
        return position

    async def _close_position(self, user_id: str, position_id: str) -> Position:
        position = await self._owned_open_position(user_id, position_id)
        if position.venue_type is VenueType.CEX:
            await self._close_cex(position)
        else:
            await self._close_dex(position)
        self._audit(
            user_id,
            "position_closed_manually",
            {"position": position.id, "symbol": position.symbol},
        )
        await self.session.commit()
        await self._alert(
            user_id,
            "position_closed",
            trade_texts.closed(position.symbol, "manual", position.realized_pnl_usd),
        )
        return position

    async def _close_cex(self, position: Position) -> None:
        key = await self.session.get(UserExchangeKey, position.credential_id)
        if key is None:
            raise RiskViolation("no_exchange_key", "the exchange key for this position is gone")
        if not self.environment_allowed(key):
            raise RiskViolation("live_disabled", LIVE_DISABLED_MESSAGE)
        executor = self._executor(key)
        try:
            closing = await executor.close_market(position.symbol)
        finally:
            await executor.close()
        exit_price = closing.average if closing else None
        if closing is not None:
            self.session.add(
                self._order_row(position, closing, f"{position.id}:close", self.mode_label(key))
            )
        if exit_price is None:
            # A stop or take-profit already closed it on the venue: book those fills.
            try:
                await self._manage_cex(position)
            except BaseError as exc:
                # The venue knows neither the position nor its orders any more.
                self._audit(
                    position.user_id,
                    "position_missing_on_venue",
                    {"position": position.id, "error": type(exc).__name__},
                )
            if position.status is PositionStatus.CLOSED:
                return
            executor = self._executor(key)
            try:
                exit_price = await executor.fetch_last_price(position.symbol)
            finally:
                await executor.close()
        self._realize_cex(position, exit_price, position.remaining_amount)
        position.remaining_amount = Decimal(0)
        self._close(position, "manual")
        await self._cancel_local_orders(position.id)

    def _order_row(
        self, position: Position, placed: PlacedOrder, key: str, mode: str
    ) -> TradeOrder:
        return TradeOrder(
            client_order_id=client_order_id(key, placed.role.value),
            user_id=position.user_id,
            signal_id=position.signal_id,
            position_id=position.id,
            venue_type=VenueType.CEX,
            venue=position.venue,
            execution_mode=mode,
            symbol=position.symbol,
            side=OrderSide(placed.side),
            role=placed.role,
            order_type=OrderType(placed.order_type),
            status=_order_status(placed.status),
            amount=placed.amount,
            trigger_price=placed.trigger_price,
            filled_amount=placed.filled,
            avg_fill_price=placed.average,
            external_order_id=placed.external_id,
        )

    async def reduce_position(
        self, user_id: str, position_id: str, fraction: Decimal, request_id: str
    ) -> Position:
        """Close part of a position and re-size its stop and take-profits to the rest."""
        async with user_lock(user_id):
            if fraction >= 1:
                return await self._close_position(user_id, position_id)
            return await self._reduce_position(user_id, position_id, fraction, request_id)

    async def _reduce_position(
        self, user_id: str, position_id: str, fraction: Decimal, request_id: str
    ) -> Position:
        position = await self._owned_open_position(user_id, position_id)
        if position.venue_type is not VenueType.CEX:
            raise RiskViolation("partial_close_unsupported", "DEX positions close in full")
        idempotency = f"{position.id}:reduce:{request_id}"
        if await self._already_processed(client_order_id(idempotency, OrderRole.CLOSE.value)):
            return position
        key = await self.session.get(UserExchangeKey, position.credential_id)
        if key is None:
            raise RiskViolation("no_exchange_key", "the exchange key for this position is gone")
        if not self.environment_allowed(key):
            raise RiskViolation("live_disabled", LIVE_DISABLED_MESSAGE)

        executor = self._executor(key)
        try:
            contract_size = await executor.contract_size(position.symbol)
            step = executor.amount_step(position.symbol)
            held = position.remaining_amount / contract_size
            if await executor.live_contracts(position.symbol) < held:
                # A stop or take-profit filled in the meantime: sync instead of guessing.
                raise RiskViolation("position_changed", "the position changed; refresh and retry")
            part = Decimal(executor.client.amount_to_precision(position.symbol, held * fraction))
            rest = held - part
            if part <= 0 or rest <= 0:
                raise RiskViolation("size_too_small", "this part is too small to close separately")

            closing = await executor.reduce(
                position.symbol,
                position.direction,
                part,
                client_order_id(idempotency, OrderRole.CLOSE.value),
            )
            self.session.add(
                self._order_row(position, closing, idempotency, self.mode_label(key))
            )
            closed_base = closing.filled * contract_size
            self._realize_cex(position, closing.average, closed_base)
            position.remaining_amount -= closed_base
            await self.session.flush()

            # A market exit can fill less than requested; protect the actual remainder.
            rest = position.remaining_amount / contract_size
            legs = self._protection_legs(position, rest, step, contract_size)
            try:
                placed = await executor.place_protection(
                    position.symbol, position.direction, legs, f"{idempotency}:protect"
                )
            except Exception as exc:  # noqa: BLE001
                # The old reduce-only legs stay in place and still cover the rest.
                logger.warning("re-sizing the bracket of %s failed: %s", position.id, exc)
                self._audit(
                    user_id,
                    "rebracket_failed",
                    {"position": position.id, "error": type(exc).__name__},
                )
            else:
                rows = await self.session.execute(
                    select(TradeOrder).where(
                        TradeOrder.position_id == position.id,
                        TradeOrder.status == OrderStatus.OPEN,
                    )
                )
                for order in rows.scalars().all():
                    await executor.cancel_quietly(order.external_order_id, position.symbol)
                    order.status = OrderStatus.CANCELED
                for leg in placed:
                    self.session.add(
                        self._order_row(
                            position,
                            leg,
                            f"{idempotency}:{leg.client_order_id}",
                            self.mode_label(key),
                        )
                    )
                take_profits = [leg for leg in placed if leg.role is OrderRole.TAKE_PROFIT]
                if len(take_profits) == 2 and not position.tp1_filled:
                    # Stored in contracts, like the bracket placed at entry.
                    position.tp1_amount = take_profits[0].amount
        finally:
            await executor.close()

        self._audit(
            user_id,
            "position_reduced",
            {"position": position.id, "fraction": str(fraction), "price": str(closing.average)},
        )
        await self.session.commit()
        await self._alert(
            user_id,
            "position_reduced",
            trade_texts.reduced(position.symbol, fraction, position.realized_pnl_usd),
        )
        return position

    @staticmethod
    def _protection_legs(
        position: Position, contracts: Decimal, step: Decimal, contract_size: Decimal
    ) -> list[tuple[OrderRole, str, Decimal, dict]]:
        """A stop for everything left, and the take-profits that have not filled yet."""
        legs: list[tuple[OrderRole, str, Decimal, dict]] = [
            (OrderRole.STOP_LOSS, "stop", contracts, {"stopLossPrice": position.stop_price})
        ]
        if position.tp2_price is None:
            return legs
        if position.tp1_filled or position.tp1_price is None:
            legs.append(
                (OrderRole.TAKE_PROFIT, "tp2", contracts, {"takeProfitPrice": position.tp2_price})
            )
            return legs
        # tp1_amount is in contracts on a CEX; compare it with the entry size in contracts.
        entry_contracts = position.amount / contract_size
        share = (position.tp1_amount or entry_contracts / 2) / entry_contracts
        first = (contracts * share / step).to_integral_value(ROUND_DOWN) * step
        second = contracts - first
        if first <= 0 or second <= 0:
            legs.append(
                (OrderRole.TAKE_PROFIT, "tp1", contracts, {"takeProfitPrice": position.tp1_price})
            )
            return legs
        legs.append((OrderRole.TAKE_PROFIT, "tp1", first, {"takeProfitPrice": position.tp1_price}))
        legs.append(
            (OrderRole.TAKE_PROFIT, "tp2", second, {"takeProfitPrice": position.tp2_price})
        )
        return legs

    async def _mark_price(self, position: Position, executor: CexExecutor | None) -> Decimal | None:
        try:
            if executor is not None:
                return await executor.fetch_last_price(position.symbol)
            token = await self.session.scalar(
                select(Token).where(Token.symbol == position.symbol.split("/")[0]).limit(1)
            )
            if token is None or self.market is None:
                return None
            return (await self.market.snapshot(token)).price
        except Exception:  # noqa: BLE001
            logger.warning("no live price for %s", position.symbol)
            return None

    async def live_marks(self, user_id: str) -> list[dict[str, Any]]:
        """Current price and unrealized result of each open position, net of fees."""
        rows = await self.session.execute(
            select(Position).where(
                Position.user_id == user_id, Position.status == PositionStatus.OPEN
            )
        )
        by_venue: dict[str | None, list[Position]] = {}
        for position in rows.scalars().all():
            by_venue.setdefault(position.credential_id, []).append(position)

        marks: list[dict[str, Any]] = []
        for credential_id, group in by_venue.items():
            key = (
                await self.session.get(UserExchangeKey, credential_id)
                if credential_id and group[0].venue_type is VenueType.CEX
                else None
            )
            # One exchange client per account, reused for all its markets.
            executor = (
                self._executor(key)
                if key is not None and self.environment_allowed(key)
                else None
            )
            try:
                for position in group:
                    last = await self._mark_price(position, executor)
                    marks.append(self._mark(position, last))
            finally:
                if executor is not None:
                    await executor.close()
        return marks

    def _mark(self, position: Position, last: Decimal | None) -> dict[str, Any]:
        if last is None:
            return {"id": position.id, "last_price": None}
        gross = pnl_usd(position.direction, position.entry_price, last, position.remaining_amount)
        fee = trade_fee_usd(
            position.entry_price, last, position.remaining_amount, self.settings.exchange_fee_rate
        )
        unrealized = gross - fee
        total = position.realized_pnl_usd + unrealized
        return {
            "id": position.id,
            "last_price": last,
            "unrealized_pnl_usd": unrealized,
            "total_pnl_usd": total,
            "return_on_margin": total / position.margin_usd if position.margin_usd else None,
        }

    async def _close_dex(self, position: Position) -> None:
        wallet = await self.session.get(DexWalletConfig, position.credential_id)
        token = await self.session.scalar(
            select(Token).where(Token.symbol == position.symbol.split("/")[0]).limit(1)
        )
        if wallet is None or token is None or self.web3_factory is None or self.market is None:
            raise SwapError("no_route", "wallet or token is unavailable")
        price = (await self.market.snapshot(token)).price
        await self._swap_out(position, wallet, token, position.remaining_amount, price)
        self._close(position, "manual")

    # Kill switch ---------------------------------------------------------------------
    async def activate_kill_switch(self, user_id: str) -> dict[str, list[str]]:
        """Block new entries first, then close everything that can be closed."""
        async with user_lock(user_id):
            return await self._activate_kill_switch(user_id)

    async def _activate_kill_switch(self, user_id: str) -> dict[str, list[str]]:
        profile = await self.session.get(RiskProfile, user_id)
        profile.kill_switch_active = True
        profile.kill_switch_at = utcnow()
        profile.auto_trade_enabled = False
        # Both bots stay off after the release until someone turns them on again.
        profile.news_trading_enabled = False
        await self.session.commit()

        closed: list[str] = []
        failed: list[str] = []
        # Withdraw resting entries first, so none can fill after everything is closed.
        # A part that filled already is bracketed and then closed below with the rest.
        for order in await self._pending_entries(user_id):
            try:
                if await self._settle_pending(order, cancel=True) is None:
                    failed.append(order.symbol)
            except Exception:
                logger.exception("kill switch could not cancel limit entry %s", order.id)
                await self.session.rollback()
                failed.append(order.symbol)
        keys = await self.session.execute(
            select(UserExchangeKey).where(
                UserExchangeKey.user_id == user_id, UserExchangeKey.is_active.is_(True)
            )
        )
        for key in keys.scalars().all():
            try:
                executor = self._executor(key)
            except ExchangeSafetyError:
                logger.error("kill switch cannot reach %s: live trading is disabled", key.id)
                failed.append(key.exchange.value)
                continue
            try:
                outcome = await executor.flatten_all()
            except Exception:
                logger.exception("kill switch failed on %s", key.exchange)
                failed.append(key.exchange.value)
                continue
            finally:
                await executor.close()
            closed += outcome["closed"]
            failed += outcome["failed"]

            for position in await self._open_cex_positions(user_id, key.id):
                if position.symbol in outcome["closed"]:
                    executor = self._executor(key)
                    try:
                        last = await executor.fetch_last_price(position.symbol)
                        contracts = position.remaining_amount / await executor.contract_size(
                            position.symbol
                        )
                    finally:
                        await executor.close()
                    await self._cancel_local_orders(position.id)
                    is_long = position.direction is SignalDirection.LONG
                    # Kept in the order history so the exit shows on the chart.
                    self.session.add(
                        self._order_row(
                            position,
                            PlacedOrder(
                                role=OrderRole.CLOSE,
                                side="sell" if is_long else "buy",
                                order_type="market",
                                amount=contracts,
                                client_order_id="",
                                external_id=None,
                                status="closed",
                                filled=contracts,
                                average=last,
                            ),
                            f"{position.id}:kill",
                            self.mode_label(key),
                        )
                    )
                    self._realize_cex(position, last, position.remaining_amount)
                    position.remaining_amount = Decimal(0)
                    self._close(position, "kill_switch")

        await self._close_dex_positions(user_id, closed, failed)
        self._audit(user_id, "kill_switch_activated", {"closed": closed, "failed": failed})
        await self.session.commit()
        await self._alert(user_id, "kill_switch", trade_texts.stopped(closed, failed))
        return {"closed": closed, "failed": failed}

    async def _close_dex_positions(
        self, user_id: str, closed: list[str], failed: list[str]
    ) -> None:
        rows = await self.session.execute(
            select(Position).where(
                Position.user_id == user_id,
                Position.status == PositionStatus.OPEN,
                Position.venue_type == VenueType.DEX,
            )
        )
        for position in rows.scalars().all():
            wallet = await self.session.get(DexWalletConfig, position.credential_id)
            token = await self.session.scalar(
                select(Token).where(Token.symbol == position.symbol.split("/")[0]).limit(1)
            )
            try:
                if wallet is None or token is None or self.web3_factory is None:
                    raise SwapError("no_route", "wallet or token is unavailable")
                price = (await self.market.snapshot(token)).price
                await self._swap_out(position, wallet, token, position.remaining_amount, price)
                self._close(position, "kill_switch")
                closed.append(position.symbol)
            except Exception:
                logger.exception("kill switch could not exit %s", position.symbol)
                failed.append(position.symbol)

    async def _open_cex_positions(self, user_id: str, key_id: str) -> list[Position]:
        rows = await self.session.execute(
            select(Position).where(
                Position.user_id == user_id,
                Position.status == PositionStatus.OPEN,
                Position.credential_id == key_id,
            )
        )
        return list(rows.scalars().all())

    async def _cancel_local_orders(self, position_id: str) -> None:
        rows = await self.session.execute(
            select(TradeOrder).where(
                TradeOrder.position_id == position_id, TradeOrder.status == OrderStatus.OPEN
            )
        )
        for order in rows.scalars().all():
            order.status = OrderStatus.CANCELED

    # Helpers -------------------------------------------------------------------------
    def _realize_cex(self, position: Position, exit_price: Decimal, amount: Decimal) -> None:
        """Book a closed slice net of commission. DEX pool fees are already in the swap."""
        fee = trade_fee_usd(
            position.entry_price, exit_price, amount, self.settings.exchange_fee_rate
        )
        gross = pnl_usd(position.direction, position.entry_price, exit_price, amount)
        position.fees_usd += fee
        position.realized_pnl_usd += gross - fee

    async def _close_lost_demo_position(
        self, position: Position, executor: CexExecutor, open_orders: list[TradeOrder]
    ) -> None:
        """Mock mode only: books the rest of a forgotten demo trade at the demo price."""
        last = await executor.fetch_last_price(position.symbol)
        self._realize_cex(position, last, position.remaining_amount)
        position.remaining_amount = Decimal(0)
        for order in open_orders:
            order.status = OrderStatus.CANCELED
        self._close(position, "demo_reset")
        self._audit(
            position.user_id,
            "demo_position_reset",
            {"position_id": position.id, "symbol": position.symbol, "exit_price": str(last)},
        )
        await self.session.flush()
        await self._alert(
            position.user_id,
            "position_closed",
            f"{position.symbol}: demo borsa yeniden başladı, işlem {last} fiyatından kapatıldı",
        )

    @staticmethod
    def _close(position: Position, reason: str) -> None:
        position.status = PositionStatus.CLOSED
        position.close_reason = reason
        position.closed_at = utcnow()

    def _audit(self, user_id: str | None, action: str, detail: dict) -> None:
        self.session.add(
            AuditLog(user_id=user_id, action=action, detail=detail, created_at=datetime.now(UTC))
        )

    async def _alert(self, user_id: str, event: str, message: str) -> None:
        if self.notifier is not None:
            await self.notifier.notify_user(self.session, user_id, event, message)

    async def _active_key(self, user_id: str) -> UserExchangeKey | None:
        return await self.session.scalar(
            select(UserExchangeKey)
            .where(UserExchangeKey.user_id == user_id, UserExchangeKey.is_active.is_(True))
            .order_by(UserExchangeKey.created_at)
            .limit(1)
        )

    async def _active_wallet(self, user_id: str) -> DexWalletConfig | None:
        return await self.session.scalar(
            select(DexWalletConfig)
            .where(DexWalletConfig.user_id == user_id, DexWalletConfig.is_active.is_(True))
            .order_by(DexWalletConfig.created_at)
            .limit(1)
        )

