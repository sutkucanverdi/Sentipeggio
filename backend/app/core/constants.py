"""Hard limits of the platform.

These are ceilings, not defaults: user settings may be stricter but can never exceed them.
They are enforced in the risk engine, in API validation and in database CHECK constraints.
"""

from decimal import Decimal

# Share of equity a single trade may commit as margin.
HARD_MAX_CAPITAL_PER_TRADE = Decimal("0.05")
HARD_MAX_LEVERAGE = 5

# What a new account starts with; the user may loosen up to the hard ceilings above.
DEFAULT_MAX_CAPITAL_PER_TRADE = Decimal("0.02")
DEFAULT_MAX_LEVERAGE = 3
DEFAULT_MAX_OPEN_POSITIONS = 3
DEFAULT_DAILY_LOSS_LIMIT_PCT = Decimal("0.05")

# A signal needs at least this directional market move before any order can fire.
MIN_CONFIRMATION_MOVE = Decimal("0.02")

# A DEX swap may not exceed this share of the pool's input-side reserve.
HARD_MAX_DEX_POOL_SHARE = Decimal("0.03")

DEFAULT_STOP_LOSS_PCT = Decimal("0.03")
DEFAULT_TP1_PCT = Decimal("0.05")
DEFAULT_TP2_PCT = Decimal("0.10")
DEFAULT_TP1_FRACTION = Decimal("0.5")

# Maker/taker commission charged on each side of a CEX trade.
DEFAULT_EXCHANGE_FEE_RATE = Decimal("0.00075")

# Testnets only. Mainnet chain ids are deliberately absent, so an RPC endpoint that
# reports a mainnet chain id is refused at connection time.
TESTNET_CHAIN_IDS: dict[int, str] = {
    11155111: "ethereum-sepolia",
    421614: "arbitrum-sepolia",
    84532: "base-sepolia",
    31337: "local-anvil",
}
