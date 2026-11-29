"""End-to-end check of a sandbox exchange account: ``python -m app.check_exchange binance``.

Reads ``<EXCHANGE>_TESTNET_API_KEY`` / ``<EXCHANGE>_TESTNET_SECRET_KEY`` (or the older
``<EXCHANGE>_DEMO_*`` names) and, for OKX, ``<EXCHANGE>_DEMO_PASSPHRASE`` from backend/.env
or the environment. Keys are never printed. The client is always forced into sandbox
mode (Binance: the USDT-M futures testnet, testnet.binancefuture.com); nothing here can
reach a live account.

Steps: key check, balance, a small bracketed position, stop replacement, then the kill
switch. Whatever happens, the account is flattened at the end.
"""

import argparse
import asyncio
import os
import sys
from decimal import Decimal

from ccxt.base.errors import BaseError
from dotenv import dotenv_values

from app.core.config import BACKEND_ROOT, ExecutionMode
from app.models.enums import Exchange, OrderRole, SignalDirection
from app.trading.cex_executor import (
    TESTNET,
    CexExecutor,
    EntryRequest,
    ExchangeCredentials,
    ExecutionStatus,
    KeyRejected,
    create_exchange_client,
    validate_api_key,
)
from app.trading.risk import RiskLimits


def _credentials(exchange: Exchange) -> ExchangeCredentials:
    values = {**dotenv_values(BACKEND_ROOT / ".env"), **os.environ}
    name = exchange.value.upper()
    for prefix in (f"{name}_TESTNET_", f"{name}_DEMO_"):
        key, secret = values.get(prefix + "API_KEY"), values.get(prefix + "SECRET_KEY")
        if key and secret:
            passphrase = (values.get(prefix + "PASSPHRASE") or "").strip() or None
            return ExchangeCredentials(key.strip(), secret.strip(), passphrase)
    raise SystemExit(
        f"{name}_TESTNET_API_KEY and {name}_TESTNET_SECRET_KEY (or {name}_DEMO_*) must be "
        "set in backend/.env"
    )


def _step(name: str, ok: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""))
    return ok


async def run(exchange: Exchange, symbol: str, allow_unverified: bool, leverage: int) -> int:
    client = create_exchange_client(
        exchange, _credentials(exchange), ExecutionMode.TESTNET, TESTNET
    )
    executor = CexExecutor(client, exchange)
    try:
        sandbox = client.isSandboxModeEnabled is True
        if exchange is Exchange.BINANCE:
            futures_url = str(client.urls["api"].get("fapiPrivate"))
            sandbox = sandbox and futures_url.startswith("https://testnet.binancefuture.com")
            _step("sandbox enforced", sandbox, futures_url)
        else:
            _step("sandbox enforced", sandbox)
        if not sandbox:
            await executor.close()
            return 1
        try:
            permissions = await validate_api_key(client, exchange, allow_unverified, TESTNET)
        except KeyRejected as exc:
            _step("key accepted", False, f"{exc.code}: {exc.message}")
            await executor.close()
            return 1
    except BaseException:
        await executor.close()
        raise
    _step("key accepted", True, f"verified={permissions.verified}, {permissions.detail}")
    # From here on positions may exist, so the account is always flattened afterwards.
    return await _trade_cycle(client, executor, symbol, leverage)


async def _trade_cycle(  # noqa: ANN001
    client, executor: CexExecutor, symbol: str, leverage: int
) -> int:
    failures = 0
    try:
        equity = await executor.fetch_equity()
        _step("balance", equity > 0, f"{equity} USDT")
        if equity <= 0:
            return 1

        result = await executor.open_position(
            EntryRequest(
                symbol=symbol,
                direction=SignalDirection.LONG,
                leverage=leverage,
                limits=RiskLimits(),
                idempotency_key=f"check-{os.urandom(4).hex()}",
            )
        )
        opened = _step(
            "bracketed entry",
            result.status is ExecutionStatus.FILLED,
            f"{result.status.value} {result.reason} filled={result.filled_base} "
            f"avg={result.average_price} margin={result.size.margin if result.size else None}",
        )
        failures += not opened
        for order in result.orders:
            print(
                f"       {order.role.value:<11} {order.side:<4} {order.amount} "
                f"trigger={order.trigger_price} status={order.status} id={order.external_id}"
            )
        if not opened:
            return 1
        if executor.exchange is Exchange.BINANCE:
            # Informational: isolated is preferred, cross is tolerated (see the executor).
            try:
                mode = (await client.fetch_margin_mode(symbol)).get("marginMode")
            except BaseError as exc:
                mode = f"unreadable ({type(exc).__name__})"
            _step("isolated margin", mode == "isolated", str(mode))

        legs = [o for o in result.orders if o.role is not OrderRole.ENTRY]
        statuses = []
        for leg in legs:
            remote = await executor.fetch_bracket_order(leg.external_id or "", symbol)
            statuses.append(remote.get("status"))
        visible = all(status == "open" for status in statuses)
        failures += not _step("bracket visible on exchange", visible, str(statuses))
        listed = await client.fetch_open_orders(symbol, params=executor.bracket_listing_params())
        failures += not _step(
            "bracket found by the kill switch query",
            len(listed) >= len(legs),
            f"{len(listed)} of {len(legs)} listed",
        )

        stop = next(o for o in legs if o.role is OrderRole.STOP_LOSS)
        tighter = (result.average_price or Decimal(0)) * Decimal("0.985")
        new_id = await executor.replace_stop(
            symbol, SignalDirection.LONG, stop.amount, stop.external_id, tighter, "check-stop"
        )
        old = await executor.fetch_bracket_order(stop.external_id or "", symbol)
        new = await executor.fetch_bracket_order(new_id, symbol)
        failures += not _step(
            "stop replaced",
            old.get("status") == "canceled" and new.get("status") == "open",
            f"old={old.get('status')} new={new.get('status')} trigger={tighter:.4f}",
        )
    finally:
        try:
            outcome = await executor.flatten_all()
            positions = [
                p for p in await client.fetch_positions() if float(p.get("contracts") or 0) > 0
            ]
            flat = not positions and not outcome["failed"]
            failures += not _step("kill switch flattened", flat, str(outcome))
            resting = await client.fetch_open_orders(symbol)
            resting += await client.fetch_open_orders(
                symbol, params=executor.bracket_listing_params()
            )
            failures += not _step("no orders left resting", not resting, f"{len(resting)} open")
        except Exception as exc:  # Report, never hide: the account may still hold a position.
            failures += not _step("kill switch flattened", False, f"{type(exc).__name__}: {exc}")
        finally:
            await executor.close()
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("exchange", choices=[e.value for e in Exchange])
    parser.add_argument("--symbol", default="BTC/USDT:USDT")
    parser.add_argument("--allow-unverified", action="store_true")
    # Margin = 2% of equity; the leverage makes the notional large enough for the venue's
    # minimum order (Binance BTC: 100 USDT, and two take-profits of at least 0.001 BTC).
    parser.add_argument("--leverage", type=int, default=RiskLimits().max_leverage)
    args = parser.parse_args()
    return asyncio.run(
        run(Exchange(args.exchange), args.symbol, args.allow_unverified, args.leverage)
    )


if __name__ == "__main__":
    sys.exit(main())
