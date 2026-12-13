"""In-memory exchange exposing the subset of the ccxt async interface the executor uses.

Selected with EXECUTION_MODE=mock and used throughout the test suite. It never opens a
network connection, and it answers the same implicit permission endpoints as the real
venues, so the permission parsers are exercised against realistic payloads.
"""

from dataclasses import dataclass, field
from decimal import ROUND_DOWN, Decimal
from itertools import count
from typing import Any

from ccxt.base.errors import InsufficientFunds, NetworkError, OrderNotFound

from app.core.coins import COINS


@dataclass
class MockPosition:
    symbol: str
    side: str
    contracts: Decimal
    entry_price: Decimal


def _dec(value: Any) -> Decimal:
    return Decimal(str(value))


def default_book(mid: float, depth_tokens: float = 1_000_000, spread_bps: float = 4) -> dict:
    """Ten levels per side, 5 bps apart."""
    half = mid * spread_bps / 20_000
    per_level = depth_tokens / 10
    step = mid * 0.0005
    return {
        "bids": [[mid - half - step * i, per_level] for i in range(10)],
        "asks": [[mid + half + step * i, per_level] for i in range(10)],
    }


@dataclass
class MockMarket:
    mid: float
    contract_size: float = 1.0
    amount_step: str = "0.001"
    price_tick: str = "0.0001"


@dataclass
class MockExchange:
    exchange_id: str = "bybit"
    balance: Decimal = Decimal(10_000)
    can_withdraw: bool = False
    can_trade: bool = True
    markets_config: dict[str, MockMarket] = field(default_factory=dict)
    fail_roles: set[str] = field(default_factory=set)
    # Each entry makes one upcoming create_order raise; "ambiguous" means it was accepted.
    network_faults: list[str] = field(default_factory=list)
    auth_valid: bool = True
    okx_account_level: str = "2"
    okx_position_mode: str = "net_mode"
    # Fills only this share of an entry and leaves the order "open", like a slow venue.
    stuck_entry_fill: Decimal | None = None
    # Binance USDT-M specifics: hedge (dual-side) position mode, key restrictions.
    hedge_mode: bool = False
    ip_restrict: bool = True
    internal_transfer: bool = False
    futures_enabled: bool | None = None

    def __post_init__(self) -> None:
        self.markets_config = self.markets_config or {
            "ARB/USDT:USDT": MockMarket(mid=1.0),
            "UNI/USDT:USDT": MockMarket(mid=8.0),
            # Coins that follow the real price in mock mode (see app.core.coins).
            **{
                coin.market: MockMarket(
                    mid=float(coin.placeholder),
                    amount_step=coin.amount_step,
                    price_tick=coin.price_tick,
                )
                for coin in COINS
            },
            "AAVE/USDT:USDT": MockMarket(mid=180.0, price_tick="0.01"),
            "LDO/USDT:USDT": MockMarket(mid=1.6),
            "OP/USDT:USDT": MockMarket(mid=1.9),
        }
        self.has = {"cancelAllOrders": self.exchange_id != "okx"}
        self.books = {s: default_book(m.mid) for s, m in self.markets_config.items()}
        self.orders: dict[str, dict] = {}
        self.positions: dict[str, MockPosition] = {}
        self.leverage: dict[str, int] = {}
        self.margin_modes: dict[str, str] = {}
        self.created: list[dict] = []
        self._ids = count(1)
        self.closed = False
        self.isSandboxModeEnabled = True  # noqa: N815 (ccxt attribute name)

    # Metadata -----------------------------------------------------------------------
    async def load_markets(self, reload: bool = False) -> dict:  # noqa: ARG002
        return {symbol: self.market(symbol) for symbol in self.markets_config}

    def market(self, symbol: str) -> dict:
        config = self.markets_config[symbol]
        return {
            "symbol": symbol,
            "contractSize": config.contract_size,
            "precision": {"amount": float(config.amount_step), "price": float(config.price_tick)},
            "limits": {"amount": {"min": float(config.amount_step)}, "cost": {"min": 1.0}},
            "active": True,
        }

    def amount_to_precision(self, symbol: str, amount: Any) -> str:
        step = _dec(self.markets_config[symbol].amount_step)
        return format((_dec(amount) / step).to_integral_value(ROUND_DOWN) * step, "f")

    def price_to_precision(self, symbol: str, price: Any) -> str:
        tick = _dec(self.markets_config[symbol].price_tick)
        return format((_dec(price) / tick).to_integral_value(ROUND_DOWN) * tick, "f")

    # Permission endpoints -----------------------------------------------------------
    def _check_auth(self) -> None:
        if not self.auth_valid:
            from ccxt.base.errors import AuthenticationError

            raise AuthenticationError("invalid api key")

    async def sapi_get_account_apirestrictions(self, params: dict | None = None) -> dict:
        self._check_auth()
        futures = self.can_trade if self.futures_enabled is None else self.futures_enabled
        return {
            "enableWithdrawals": self.can_withdraw,
            "enableInternalTransfer": self.internal_transfer,
            "enableReading": True,
            "enableSpotAndMarginTrading": self.can_trade,
            "enableFutures": futures,
            "ipRestrict": self.ip_restrict,
        }

    async def private_get_v5_user_query_api(self, params: dict | None = None) -> dict:
        self._check_auth()
        return {
            "retCode": 0,
            "result": {
                "readOnly": 0 if self.can_trade else 1,
                "permissions": {
                    "ContractTrade": ["Order", "Position"] if self.can_trade else [],
                    "Spot": ["SpotTrade"] if self.can_trade else [],
                    "Wallet": ["AccountTransfer", "Withdraw"] if self.can_withdraw else [],
                },
            },
        }

    async def private_get_account_config(self, params: dict | None = None) -> dict:
        self._check_auth()
        scopes = ["read_only"]
        if self.can_trade:
            scopes.append("trade")
        if self.can_withdraw:
            scopes.append("withdraw")
        return {
            "code": "0",
            "data": [
                {
                    "perm": ",".join(scopes),
                    "acctLv": self.okx_account_level,
                    "posMode": self.okx_position_mode,
                }
            ],
        }

    # Account ------------------------------------------------------------------------
    async def fetch_balance(self, params: dict | None = None) -> dict:
        self._check_auth()
        free = float(self.balance)
        return {"USDT": {"free": free, "used": 0.0, "total": free}}

    async def fetch_order_book(self, symbol: str, limit: int | None = None) -> dict:
        return self.books[symbol]

    async def fetch_ticker(self, symbol: str) -> dict:
        book = self.books[symbol]
        return {"last": (book["bids"][0][0] + book["asks"][0][0]) / 2}

    async def set_leverage(self, leverage: int, symbol: str, params: dict | None = None) -> dict:
        self.leverage[symbol] = leverage
        return {"leverage": leverage}

    async def fetch_position_mode(self, symbol: str | None = None, params=None) -> dict:
        self._check_auth()
        return {"info": {"dualSidePosition": self.hedge_mode}, "hedged": self.hedge_mode}

    async def set_margin_mode(self, mode: str, symbol: str | None = None, params=None) -> dict:
        if self.margin_modes.get(symbol) == mode:
            from ccxt.base.errors import BadRequest

            raise BadRequest('binance {"code":-4046,"msg":"No need to change margin type."}')
        self.margin_modes[symbol] = mode
        return {"code": 200, "msg": "success"}

    # Orders -------------------------------------------------------------------------
    def _role_of(self, params: dict) -> str:
        if "stopLossPrice" in params:
            return "stop_loss"
        if "takeProfitPrice" in params:
            return "take_profit"
        return "close" if params.get("reduceOnly") else "entry"

    async def create_order(
        self,
        symbol: str,
        type: str,  # noqa: A002 (ccxt signature)
        side: str,
        amount: Any,
        price: Any = None,
        params: dict | None = None,
    ) -> dict:
        params = params or {}
        role = self._role_of(params)
        self._check_auth()

        accepted_despite_error = False
        if self.network_faults:
            fault = self.network_faults.pop(0)
            if fault == "lost":
                raise NetworkError("connection reset before the order was accepted")
            accepted_despite_error = True

        if role in self.fail_roles:
            from ccxt.base.errors import ExchangeError

            raise ExchangeError(f"simulated rejection of {role}")

        client_id = params.get("clientOrderId")
        order_id = f"mock-{next(self._ids)}"
        order = {
            "id": order_id,
            "clientOrderId": client_id,
            "symbol": symbol,
            "type": type,
            "side": side,
            "amount": float(amount),
            "price": float(price) if price is not None else None,
            "triggerPrice": params.get("stopLossPrice") or params.get("takeProfitPrice"),
            "reduceOnly": bool(params.get("reduceOnly")),
            "status": "open",
            "filled": 0.0,
            "average": None,
            "role": role,
            "params": params,
        }
        self.orders[order_id] = order
        self.created.append(order)

        if role in ("entry", "close"):
            self._fill_from_book(order, params)
        if accepted_despite_error:
            raise NetworkError("timeout after the order was accepted")
        return dict(order)

    def _fill_from_book(self, order: dict, params: dict) -> None:
        book = self.books[order["symbol"]]
        contract_size = _dec(self.markets_config[order["symbol"]].contract_size)
        levels = book["asks"] if order["side"] == "buy" else book["bids"]
        limit = None if order["type"] == "market" else _dec(order["price"])
        remaining, filled, cost = _dec(order["amount"]), Decimal(0), Decimal(0)
        held_back = Decimal(0)
        if order["role"] == "entry" and self.stuck_entry_fill is not None:
            share = remaining * self.stuck_entry_fill
            fillable = _dec(self.amount_to_precision(order["symbol"], share))
            held_back, remaining = remaining - fillable, fillable
        for level_price, level_size in levels:
            price = _dec(level_price)
            if limit is not None and (price > limit if order["side"] == "buy" else price < limit):
                break
            taken = min(remaining, _dec(level_size))
            filled += taken
            cost += taken * price
            remaining -= taken
            if remaining == 0:
                break
        remaining += held_back

        if filled > 0 and order["role"] == "entry":
            leverage = self.leverage.get(order["symbol"], 1)
            margin = cost * contract_size / leverage
            if margin > self.balance:
                order["status"] = "rejected"
                del self.orders[order["id"]]
                raise InsufficientFunds("insufficient margin")

        order["filled"] = float(filled)
        order["average"] = float(cost / filled) if filled else None
        tif_cancels_rest = params.get("timeInForce") == "IOC"
        order["status"] = "closed" if remaining == 0 or tif_cancels_rest else "open"
        if tif_cancels_rest and remaining > 0:
            order["status"] = "canceled"
        if held_back > 0:
            order["status"] = "open"
        if filled > 0:
            self._apply_fill(order["symbol"], order["side"], filled, cost / filled)

    def _apply_fill(self, symbol: str, side: str, contracts: Decimal, price: Decimal) -> None:
        position_side = "long" if side == "buy" else "short"
        current = self.positions.get(symbol)
        if current is None:
            self.positions[symbol] = MockPosition(symbol, position_side, contracts, price)
        elif current.side == position_side:
            total = current.contracts + contracts
            current.entry_price = (
                current.entry_price * current.contracts + price * contracts
            ) / total
            current.contracts = total
        else:
            current.contracts -= contracts
            if current.contracts <= 0:
                del self.positions[symbol]

    async def fetch_order(self, order_id: str, symbol: str | None = None, params=None) -> dict:
        if order_id not in self.orders:
            raise OrderNotFound(order_id)
        return dict(self.orders[order_id])

    async def fetch_open_orders(self, symbol: str | None = None, params=None) -> list[dict]:
        return [
            dict(o)
            for o in self.orders.values()
            if o["status"] == "open" and (symbol is None or o["symbol"] == symbol)
        ]

    async def fetch_closed_orders(self, symbol: str | None = None, params=None) -> list[dict]:
        return [
            dict(o)
            for o in self.orders.values()
            if o["status"] != "open" and (symbol is None or o["symbol"] == symbol)
        ]

    async def cancel_order(self, order_id: str, symbol: str | None = None, params=None) -> dict:
        if order_id not in self.orders:
            raise OrderNotFound(order_id)
        self.orders[order_id]["status"] = "canceled"
        return dict(self.orders[order_id])

    async def cancel_all_orders(self, symbol: str | None = None, params=None) -> list[dict]:
        canceled = []
        for order in self.orders.values():
            if order["status"] == "open" and (symbol is None or order["symbol"] == symbol):
                order["status"] = "canceled"
                canceled.append(dict(order))
        return canceled

    async def fetch_positions(self, symbols: list[str] | None = None, params=None) -> list[dict]:
        return [
            {
                "symbol": p.symbol,
                "side": p.side,
                "contracts": float(p.contracts),
                "entryPrice": float(p.entry_price),
            }
            for p in self.positions.values()
            if symbols is None or p.symbol in symbols
        ]

    def set_mark(self, symbol: str, price: float) -> None:
        """Move the market and fill any stop or take-profit the new price reaches."""
        self.markets_config[symbol].mid = price
        self.books[symbol] = default_book(price)
        for order in list(self.orders.values()):
            if order["status"] != "open" or order["symbol"] != symbol:
                continue
            if order["role"] == "entry" and order["type"] == "limit":
                limit = float(order["price"])
                if price <= limit if order["side"] == "buy" else price >= limit:
                    rest = _dec(order["amount"]) - _dec(order["filled"])
                    order["status"] = "closed"
                    order["filled"] = order["amount"]
                    order["average"] = limit
                    self._apply_fill(symbol, order["side"], rest, _dec(limit))
                continue
            if not order["triggerPrice"]:
                continue
            trigger = float(order["triggerPrice"])
            closes_long = order["side"] == "sell"
            hit = (
                (price <= trigger if closes_long else price >= trigger)
                if order["role"] == "stop_loss"
                else (price >= trigger if closes_long else price <= trigger)
            )
            if not hit or symbol not in self.positions:
                continue
            amount = min(_dec(order["amount"]), self.positions[symbol].contracts)
            order["status"] = "closed"
            order["filled"] = float(amount)
            order["average"] = price
            self._apply_fill(symbol, order["side"], amount, _dec(price))

    async def close(self) -> None:
        self.closed = True


_REGISTRY: dict[tuple[str, str], MockExchange] = {}
# Latest price per market, so an account created later opens at the same price.
_MARKS: dict[str, float] = {}


def get_mock_exchange(exchange_id: str, account: str) -> MockExchange:
    """One simulated account per key, so positions persist between requests."""
    key = (exchange_id, account)
    exchange = _REGISTRY.get(key)
    if exchange is None:
        exchange = _REGISTRY[key] = MockExchange(exchange_id=exchange_id)
        for symbol, price in _MARKS.items():
            if symbol in exchange.markets_config:
                exchange.set_mark(symbol, price)
    return exchange


def move_mock_market(symbol: str, price: float) -> None:
    _MARKS[symbol] = price
    for exchange in _REGISTRY.values():
        if symbol in exchange.markets_config:
            exchange.set_mark(symbol, price)


def reset_mock_exchanges() -> None:
    _REGISTRY.clear()
    _MARKS.clear()
