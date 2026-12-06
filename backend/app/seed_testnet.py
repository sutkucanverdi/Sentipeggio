"""Real markets for testnet mode: ``python -m app.seed_testnet``.

No demo users, keys or history: only tokens whose perpetual market exists on the
configured venue's sandbox. Safe to run repeatedly.
"""

import asyncio

from sqlalchemy import select

from app.core.config import ExecutionMode, get_settings
from app.db.migrations import migrate
from app.db.session import get_engine, get_session_factory
from app.models import Token
from app.models.enums import Exchange
from app.trading.cex_executor import ExchangeCredentials, create_exchange_client

# symbol, name, coingecko id
TOKENS = [
    ("BTC", "Bitcoin", "bitcoin"),
    ("ETH", "Ethereum", "ethereum"),
    ("SOL", "Solana", "solana"),
    ("ARB", "Arbitrum", "arbitrum"),
    ("OP", "Optimism", "optimism"),
    ("UNI", "Uniswap", "uniswap"),
    ("AAVE", "Aave", "aave"),
    ("LDO", "Lido DAO", "lido-dao"),
]


async def available_markets(exchange: Exchange) -> set[str]:
    client = create_exchange_client(exchange, ExchangeCredentials("", ""), ExecutionMode.TESTNET)
    try:
        markets = await client.load_markets()
    finally:
        await client.close()
    return {symbol for symbol, market in markets.items() if market.get("swap")}


async def seed_testnet() -> list[str]:
    settings = get_settings()
    if settings.execution_mode is not ExecutionMode.TESTNET:
        raise SystemExit("seed_testnet runs only with EXECUTION_MODE=testnet")
    await migrate(get_engine())
    markets = await available_markets(Exchange(settings.market_data_exchange))

    added: list[str] = []
    async with get_session_factory()() as session:
        for symbol, name, coingecko_id in TOKENS:
            market = f"{symbol}/USDT:USDT"
            if market not in markets:
                print(f"skip {symbol}: no {market} perpetual on {settings.market_data_exchange}")
                continue
            if await session.scalar(select(Token.id).where(Token.symbol == symbol)):
                continue
            session.add(
                Token(symbol=symbol, name=name, cex_symbol=market, coingecko_id=coingecko_id)
            )
            added.append(symbol)
        await session.commit()
    return added


async def main() -> None:
    added = await seed_testnet()
    print(f"testnet tokens added: {', '.join(added) or 'none (already present)'}")
    await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
