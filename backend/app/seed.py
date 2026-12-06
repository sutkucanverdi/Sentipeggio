"""Demo data for mock mode: ``python -m app.seed``. Every number here is fictional."""

import asyncio
import random
from datetime import timedelta
from decimal import Decimal as D

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import ExecutionMode, get_settings
from app.core.constants import DEFAULT_EXCHANGE_FEE_RATE
from app.core.crypto import SecretDecryptionError, fingerprint, get_cipher, mask
from app.core.security import hash_password
from app.db.base import new_id, utcnow
from app.db.migrations import migrate
from app.db.session import get_engine, get_session_factory
from app.intelligence.documents import ingest_document
from app.models import (
    AuditFinding,
    DaoProposal,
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
    Exchange,
    FindingSeverity,
    OrderRole,
    OrderSide,
    OrderStatus,
    OrderType,
    PositionStatus,
    ProposalState,
    RiskLevel,
    SignalDirection,
    SignalEventType,
    SignalStatus,
    VenueType,
)
from app.services.orchestrator import open_credentials, seal_credentials
from app.services.outlook import ensure_major_coins
from app.services.runtime import get_embedder
from app.trading.cex_executor import ExchangeCredentials

DEMO_EMAIL = "demo@chainpulse.ai"
DEMO_PASSWORD = "demo-password-123"  # noqa: S105  (mock-mode demo account only)

TOKENS = [
    ("ARB", "Arbitrum", D("1.00"), D(4_200_000_000), "ARB/USDT:USDT"),
    ("UNI", "Uniswap", D("8.00"), D(4_800_000_000), "UNI/USDT:USDT"),
    ("AAVE", "Aave", D("180.00"), D(2_700_000_000), "AAVE/USDT:USDT"),
    ("LDO", "Lido DAO", D("1.60"), D(1_400_000_000), "LDO/USDT:USDT"),
    ("OP", "Optimism", D("1.90"), D(2_100_000_000), "OP/USDT:USDT"),
]

FINDINGS = {
    "ARB": [
        (FindingSeverity.HIGH, "Sequencer fee rounding can be abused", False),
        (FindingSeverity.MEDIUM, "Missing event on parameter update", True),
    ],
    "UNI": [(FindingSeverity.LOW, "Gas optimisation in hook dispatch", True)],
    "AAVE": [
        (FindingSeverity.MEDIUM, "Oracle staleness window is too long", False),
        (FindingSeverity.INFO, "Unused storage slot", True),
    ],
    "LDO": [(FindingSeverity.CRITICAL, "Unprotected withdrawal queue upgrade", False)],
}

PROPOSALS = [
    ("ARB", "Activate treasury-funded buyback", ProposalState.PASSED, "buyback", D("0.98")),
    ("ARB", "Extend security council terms", ProposalState.ACTIVE, "other", D("0.61")),
    ("UNI", "Enable the protocol fee switch", ProposalState.PASSED, "fee_switch", D("0.93")),
    (
        "AAVE",
        "Share surplus revenue with stakers",
        ProposalState.PASSED,
        "revenue_share",
        D("0.96"),
    ),
    ("LDO", "Adjust node operator rewards", ProposalState.REJECTED, "other", D("0.38")),
    ("OP", "Retroactive funding round budget", ProposalState.ACTIVE, "other", D("0.72")),
]

DOCUMENT = """{name} tokenomics overview.

Team and investor allocations vest over four years with a one year cliff. Monthly unlocks
follow the cliff, and transfers from vesting contracts to exchange deposit wallets are
monitored as an early indicator of selling pressure.

Protocol governance can direct treasury revenue to buybacks or to staking rewards through
an on-chain proposal, subject to quorum and a timelock."""


async def _seed_tokens(session: AsyncSession) -> list[Token]:
    now = utcnow()
    tokens: list[Token] = []
    rng = random.Random(7)  # noqa: S311
    for symbol, name, price, cap, market in TOKENS:
        token = Token(
            symbol=symbol,
            name=name,
            price_usd=price,
            market_cap_usd=cap,
            circulating_supply=cap / price,
            cex_symbol=market,
        )
        session.add(token)
        await session.flush()
        tokens.append(token)

        for month in range(1, 9):
            for category, weight in (("team", 1.0), ("investors", 0.7), ("community", 0.4)):
                amount = D(rng.randint(8_000_000, 40_000_000)) * D(str(weight)) / price
                session.add(
                    TokenUnlock(
                        token_id=token.id,
                        unlock_at=now + timedelta(days=month * 21 - 12, hours=rng.randint(0, 20)),
                        category=category,
                        amount_tokens=amount,
                        value_usd=amount * price,
                        source="demo",
                    )
                )
        for severity, title, resolved in FINDINGS.get(symbol, []):
            session.add(
                AuditFinding(
                    token_id=token.id,
                    auditor="Demo Audit Labs",
                    severity=severity,
                    title=title,
                    description=f"Demo finding for {name}.",
                    is_resolved=resolved,
                )
            )
        await ingest_document(
            session,
            get_embedder(),
            DOCUMENT.format(name=name),
            DocumentSourceType.GITBOOK,
            f"demo://{symbol.lower()}/tokenomics",
            f"{name} tokenomics",
            token.id,
        )

    by_symbol = {token.symbol: token for token in tokens}
    for index, (symbol, title, state, category, approval) in enumerate(PROPOSALS):
        session.add(
            DaoProposal(
                token_id=by_symbol[symbol].id,
                external_id=f"demo-proposal-{index}",
                title=title,
                summary="Demo governance proposal.",
                state=state,
                category=category,
                approval_ratio=approval,
                ends_at=now + timedelta(days=index - 2),
            )
        )
    await session.flush()
    return tokens


def _moved_price(price: D, direction: SignalDirection, move: D | None) -> D:
    if move is None:
        return price
    return price * (1 + move) if direction is SignalDirection.LONG else price * (1 - move)


def _demo_signals(tokens: dict[str, Token]) -> list[SignalEvent]:
    now = utcnow()
    rows = [
        ("ARB", SignalEventType.TOKEN_UNLOCK, SignalDirection.SHORT, SignalStatus.EXECUTED,
         "ARB: $20.0M ekip kilit açılımı, $8.0M borsaya aktarıldı", 84, -78, RiskLevel.HIGH, 79,
         D("0.027"), None, 14),
        ("UNI", SignalEventType.DAO_PROPOSAL, SignalDirection.LONG, SignalStatus.CONFIRMED,
         "UNI: önerge %93 ile kabul edildi: Enable the protocol fee switch", 86, 71,
         RiskLevel.MEDIUM, 69, D("0.021"), None, 38),
        ("AAVE", SignalEventType.DAO_PROPOSAL, SignalDirection.LONG,
         SignalStatus.AWAITING_CONFIRMATION,
         "AAVE: önerge %96 ile kabul edildi: Share surplus revenue with stakers", 88, 66,
         RiskLevel.MEDIUM, 62, D("0.008"), None, 52),
        ("LDO", SignalEventType.AUDIT_FINDING, SignalDirection.SHORT, SignalStatus.REJECTED,
         "LDO: çözülmemiş kritik bulgu: Unprotected withdrawal queue upgrade", 75, 12,
         RiskLevel.CRITICAL, 30, None, "llm does not support the direction", 95),
        ("OP", SignalEventType.WHALE_TRANSFER, SignalDirection.SHORT, SignalStatus.EXPIRED,
         "OP: Balina $6.4M borsaya aktardı", 51, -44, RiskLevel.MEDIUM, 38, D("0.006"),
         "no market confirmation before expiry", 210),
        ("ARB", SignalEventType.TOKEN_UNLOCK, SignalDirection.NEUTRAL, SignalStatus.DETECTED,
         "ARB: $11.2M topluluk kilit açılımı", 45, None, None, 45, None, None, 260),
    ]
    signals: list[SignalEvent] = []
    for index, row in enumerate(rows):
        symbol, event, direction, status, title, rule, sentiment, risk = row[:8]
        score, move, reason, age = row[8:]
        created = now - timedelta(minutes=age)
        signals.append(
            SignalEvent(
                dedupe_key=f"demo-seed-{index}",
                token_id=tokens[symbol].id,
                event_type=event,
                direction=direction,
                status=status,
                source="demo",
                title=title,
                payload={"llm_model": "offline-heuristic"},
                rule_score=rule,
                llm_sentiment=sentiment,
                llm_risk_level=risk,
                llm_summary=None if sentiment is None else "Demo assessment; no LLM was used.",
                composite_score=score,
                baseline_price=tokens[symbol].price_usd,
                last_price=_moved_price(tokens[symbol].price_usd, direction, move),
                price_move=move,
                confirmed_at=created if status in (
                    SignalStatus.CONFIRMED, SignalStatus.EXECUTED
                ) else None,
                expires_at=created + timedelta(minutes=90),
                rejection_reason=reason,
                created_at=created,
                updated_at=created,
            )
        )
    return signals


def _demo_history(user_id: str, key: UserExchangeKey, tokens: list[Token]) -> list:
    rng = random.Random(21)  # noqa: S311
    now = utcnow()
    rows: list = []
    for index in range(36):
        token = rng.choice(tokens)
        direction = rng.choice([SignalDirection.LONG, SignalDirection.SHORT])
        entry = token.price_usd * D(str(round(rng.uniform(0.92, 1.08), 3)))
        margin = D(str(round(rng.uniform(120, 200), 2)))
        leverage = rng.choice([1, 2, 3])
        amount = margin * leverage / entry
        roll = rng.random()
        if roll < 0.42:
            pnl, reason = -(margin * leverage * D("0.03")), "stop_loss"
        elif roll < 0.72:
            pnl, reason = margin * leverage * D("0.025"), "stop_loss"
        else:
            pnl, reason = margin * leverage * D("0.075"), "take_profit"
        fees = margin * leverage * 2 * DEFAULT_EXCHANGE_FEE_RATE
        closed_at = now - timedelta(hours=(36 - index) * 19, minutes=rng.randint(0, 50))
        opened_at = closed_at - timedelta(hours=rng.randint(1, 16))
        sign = 1 if direction is SignalDirection.LONG else -1
        position = Position(
            id=new_id(),
            user_id=user_id,
            venue_type=VenueType.CEX,
            venue=key.exchange.value,
            credential_id=key.id,
            symbol=token.cex_symbol or token.symbol,
            direction=direction,
            status=PositionStatus.CLOSED,
            entry_price=entry,
            amount=amount,
            remaining_amount=D(0),
            leverage=leverage,
            margin_usd=margin,
            stop_price=entry * (1 - sign * D("0.03")),
            watermark_price=entry,
            realized_pnl_usd=pnl - fees,
            fees_usd=fees,
            close_reason=reason,
            opened_at=opened_at,
            closed_at=closed_at,
        )
        rows.append(position)
        rows.append(_entry_order(index, user_id, key, position, sign, opened_at))
    return rows


def _entry_order(
    index: int, user_id: str, key: UserExchangeKey, position: Position, sign: int, opened_at
) -> TradeOrder:
    return TradeOrder(
        client_order_id=f"demo{index:04d}",
        user_id=user_id,
        position_id=position.id,
        venue_type=VenueType.CEX,
        venue=key.exchange.value,
        execution_mode="mock",
        symbol=position.symbol,
        side=OrderSide.BUY if sign == 1 else OrderSide.SELL,
        role=OrderRole.ENTRY,
        order_type=OrderType.MARKET,
        status=OrderStatus.FILLED,
        amount=position.amount,
        filled_amount=position.amount,
        avg_fill_price=position.entry_price,
        created_at=opened_at,
    )


DEMO_CREDENTIALS = ExchangeCredentials("demo-mock-api-key", "demo-mock-api-secret")


async def _repair_demo_key(session: AsyncSession, user_id: str) -> bool:
    """Re-seal the fake demo key if the master key changed without a rotation.

    The demo key's plaintext is public, so it can always be rebuilt. Real keys are
    never touched here; they go through ``python -m app.reseal_secrets``.
    """
    cipher = get_cipher()
    repaired = False
    for key in await session.scalars(
        select(UserExchangeKey).where(UserExchangeKey.user_id == user_id)
    ):
        try:
            open_credentials(cipher, key)
        except SecretDecryptionError:
            for column, value in seal_credentials(
                cipher, user_id, key.exchange, DEMO_CREDENTIALS
            ).items():
                setattr(key, column, value)
            repaired = True
    await session.commit()
    return repaired


async def seed(session: AsyncSession) -> bool:
    """Returns False when demo data already exists."""
    existing = await session.scalar(select(User.id).where(User.email == DEMO_EMAIL))
    if existing:
        if await _repair_demo_key(session, existing):
            print("demo exchange key re-sealed with the current master key")
        return False

    tokens = await _seed_tokens(session)
    user = User(email=DEMO_EMAIL, password_hash=hash_password(DEMO_PASSWORD))
    session.add(user)
    await session.flush()
    session.add(RiskProfile(user_id=user.id, auto_trade_enabled=True, min_signal_score=40))

    credentials = DEMO_CREDENTIALS
    key = UserExchangeKey(
        user_id=user.id,
        exchange=Exchange.BYBIT,
        label="Mock Bybit",
        key_fingerprint=fingerprint(credentials.api_key),
        key_preview=mask(credentials.api_key),
        permissions={"verified": True, "detail": {"ContractTrade": ["Order", "Position"]}},
        validated_at=utcnow(),
        **seal_credentials(get_cipher(), user.id, Exchange.BYBIT, credentials),
    )
    session.add(key)
    await session.flush()

    session.add_all(_demo_signals({token.symbol: token for token in tokens}))
    session.add_all(_demo_history(user.id, key, tokens))
    await session.commit()
    return True


async def main() -> None:
    if get_settings().execution_mode is not ExecutionMode.MOCK:
        raise SystemExit("demo data is only available in mock mode")
    await migrate(get_engine())
    async with get_session_factory()() as session:
        created = await seed(session)
        await ensure_major_coins(session)
    print("demo data created" if created else "demo data already present")
    await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
