"""The coins that follow real public prices, in one place.

Shared by the keyless price reader, the demo exchange and the outlook page, so adding a
coin is a one-line change here.
"""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Coin:
    symbol: str
    name: str
    coingecko_id: str
    # Rough price used only until the first real price arrives, and to size the
    # demo market's order steps.
    placeholder: Decimal

    @property
    def binance_pair(self) -> str:
        return f"{self.symbol}USDT"

    @property
    def okx_pair(self) -> str:
        return f"{self.symbol}-USDT"

    @property
    def market(self) -> str:
        """Perpetual market in ccxt notation, used by the demo exchange and testnets."""
        return f"{self.symbol}/USDT:USDT"

    @property
    def amount_step(self) -> str:
        price = self.placeholder
        if price >= 10_000:
            return "0.0001"
        if price >= 1_000:
            return "0.001"
        if price >= 100:
            return "0.01"
        if price >= 10:
            return "0.1"
        if price >= 1:
            return "1"
        return "10"

    @property
    def price_tick(self) -> str:
        price = self.placeholder
        if price >= 10_000:
            return "0.1"
        if price >= 100:
            return "0.01"
        if price >= 10:
            return "0.001"
        if price >= 1:
            return "0.0001"
        return "0.00001"


# Large, liquid coins, read from Binance first and OKX as a fallback (OKX has no TON).
# The five demo tokens (ARB, UNI, AAVE, LDO, OP) are left out on purpose: their demo
# signals run on scripted prices.
COINS: tuple[Coin, ...] = (
    Coin("BTC", "Bitcoin", "bitcoin", Decimal(60000)),
    Coin("ETH", "Ethereum", "ethereum", Decimal(1700)),
    Coin("SOL", "Solana", "solana", Decimal(70)),
    Coin("XRP", "XRP", "ripple", Decimal("0.9")),
    Coin("BNB", "BNB", "binancecoin", Decimal(550)),
    Coin("DOGE", "Dogecoin", "dogecoin", Decimal("0.055")),
    Coin("ADA", "Cardano", "cardano", Decimal("0.15")),
    Coin("TRX", "TRON", "tron", Decimal("0.3")),
    Coin("AVAX", "Avalanche", "avalanche-2", Decimal("6.5")),
    Coin("LINK", "Chainlink", "chainlink", Decimal(9)),
    Coin("DOT", "Polkadot", "polkadot", Decimal("0.65")),
    Coin("LTC", "Litecoin", "litecoin", Decimal(40)),
    Coin("BCH", "Bitcoin Cash", "bitcoin-cash", Decimal(200)),
    Coin("TON", "Toncoin", "the-open-network", Decimal("1.6")),
    Coin("SUI", "Sui", "sui", Decimal("0.65")),
)

COIN_BY_SYMBOL: dict[str, Coin] = {coin.symbol: coin for coin in COINS}
