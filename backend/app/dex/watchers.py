"""Read-only chain observers: pending router swaps and large ERC-20 transfers.

Both only report what they see. Nothing here signs or submits a transaction, and the
mempool feed is used as a market signal, not to place orders around other users' swaps.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal

from eth_abi import decode as abi_decode
from eth_abi.exceptions import DecodingError
from eth_utils import to_checksum_address
from web3 import AsyncWeb3

from app.dex.abi import SWAP_EXACT_TOKENS_SELECTOR, TRANSFER_TOPIC
from app.intelligence.detectors import TransferEvent

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PendingSwap:
    tx_hash: str
    sender: str
    router: str
    amount_in: int
    amount_out_min: int
    path: tuple[str, ...]
    deadline: int


def decode_router_swap(data: bytes) -> tuple[int, int, tuple[str, ...], int] | None:
    if data[:4] != SWAP_EXACT_TOKENS_SELECTOR:
        return None
    try:
        amount_in, amount_out_min, path, _to, deadline = abi_decode(
            ["uint256", "uint256", "address[]", "address", "uint256"], data[4:]
        )
    except DecodingError:
        return None
    return amount_in, amount_out_min, tuple(to_checksum_address(a) for a in path), deadline


class MempoolListener:
    """Polls a pending-transaction filter and reports swaps sent to known routers."""

    def __init__(
        self,
        w3: AsyncWeb3,
        routers: set[str],
        on_swap: Callable[[PendingSwap], Awaitable[None]],
        min_amount_in: int = 0,
    ) -> None:
        self.w3 = w3
        self.routers = {router.lower() for router in routers}
        self.on_swap = on_swap
        self.min_amount_in = min_amount_in
        self._filter = None

    async def poll_once(self) -> int:
        if self._filter is None:
            self._filter = await self.w3.eth.filter("pending")
        reported = 0
        for tx_hash in await self._filter.get_new_entries():
            transaction = await self.w3.eth.get_transaction(tx_hash)
            if str(transaction.get("to") or "").lower() not in self.routers:
                continue
            decoded = decode_router_swap(bytes(transaction["input"]))
            if decoded is None or decoded[0] < self.min_amount_in:
                continue
            await self.on_swap(
                PendingSwap(
                    tx_hash=tx_hash.to_0x_hex(),
                    sender=transaction["from"],
                    router=transaction["to"],
                    amount_in=decoded[0],
                    amount_out_min=decoded[1],
                    path=decoded[2],
                    deadline=decoded[3],
                )
            )
            reported += 1
        return reported

    async def run(self, stop: asyncio.Event, interval: float = 1.0) -> None:
        while not stop.is_set():
            try:
                await self.poll_once()
            except Exception:  # A dropped node connection must not end the listener.
                logger.exception("mempool poll failed")
                self._filter = None
            try:
                await asyncio.wait_for(stop.wait(), interval)
            except TimeoutError:
                continue


async def scan_large_transfers(
    w3: AsyncWeb3,
    token_symbol: str,
    token_address: str,
    decimals: int,
    price_usd: Decimal,
    from_block: int,
    to_block: int,
    exchange_wallets: set[str],
    treasury_wallets: set[str],
    min_value_usd: Decimal = Decimal(2_000_000),
) -> list[TransferEvent]:
    """Turn labelled ERC-20 Transfer logs into events for the signal detectors."""
    exchanges = {address.lower() for address in exchange_wallets}
    treasuries = {address.lower() for address in treasury_wallets}
    logs = await w3.eth.get_logs(
        {
            "address": to_checksum_address(token_address),
            "fromBlock": from_block,
            "toBlock": to_block,
            "topics": [TRANSFER_TOPIC],
        }
    )
    events: list[TransferEvent] = []
    for log in logs:
        if len(log["topics"]) != 3:
            continue
        sender = "0x" + bytes(log["topics"][1])[-20:].hex()
        receiver = "0x" + bytes(log["topics"][2])[-20:].hex()
        value_usd = Decimal(int.from_bytes(bytes(log["data"]), "big")) / 10**decimals * price_usd
        to_exchange, from_exchange = receiver in exchanges, sender in exchanges
        if value_usd < min_value_usd or to_exchange == from_exchange:
            continue
        events.append(
            TransferEvent(
                token_symbol=token_symbol,
                source="rpc-logs",
                tx_hash=log["transactionHash"].to_0x_hex(),
                value_usd=value_usd,
                to_exchange=to_exchange,
                from_exchange=from_exchange,
                is_treasury=sender in treasuries,
            )
        )
    return events
