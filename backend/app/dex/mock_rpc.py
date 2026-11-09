"""In-memory JSON-RPC node with an ERC-20, a V2 pair and a V2 router.

It decodes real ABI payloads and recovers real signatures, so web3.py, signing and
contract encoding all run for real; only the chain itself is simulated.
"""

import hashlib
from typing import Any

from eth_abi import decode as abi_decode
from eth_abi import encode as abi_encode
from eth_account import Account
from eth_account.typed_transactions import TypedTransaction
from eth_utils import keccak, to_checksum_address
from hexbytes import HexBytes
from web3.providers.async_base import AsyncBaseProvider

from app.dex.abi import TRANSFER_TOPIC


def _selector(signature: str) -> str:
    return keccak(text=signature)[:4].hex()


S = {
    "decimals": _selector("decimals()"),
    "symbol": _selector("symbol()"),
    "balanceOf": _selector("balanceOf(address)"),
    "allowance": _selector("allowance(address,address)"),
    "approve": _selector("approve(address,uint256)"),
    "getReserves": _selector("getReserves()"),
    "token0": _selector("token0()"),
    "token1": _selector("token1()"),
    "getAmountsOut": _selector("getAmountsOut(uint256,address[])"),
    "swap": _selector("swapExactTokensForTokens(uint256,uint256,address[],address,uint256)"),
}

ZERO_HASH = "0x" + "00" * 32
BLOOM = "0x" + "00" * 256


class RevertError(Exception):
    pass


class MockEvmProvider(AsyncBaseProvider):
    def __init__(
        self,
        chain_id: int,
        token_a: str,
        token_b: str,
        pair: str,
        router: str,
        reserve_a: int,
        reserve_b: int,
    ) -> None:
        super().__init__()
        self.chain_id = chain_id
        self.tokens = {a.lower() for a in (token_a, token_b)}
        self.token_a, self.token_b = token_a.lower(), token_b.lower()
        self.pair, self.router = pair.lower(), router.lower()
        self.reserves = {self.token_a: reserve_a, self.token_b: reserve_b}
        self.balances: dict[tuple[str, str], int] = {}
        self.allowances: dict[tuple[str, str, str], int] = {}
        self.nonces: dict[str, int] = {}
        self.receipts: dict[str, dict] = {}
        self.sent: list[dict] = []
        self.requests: list[str] = []
        self.base_fee = 2 * 10**9
        self.tip = 10**8
        self.block = 1000
        self.quote_multiplier = (1, 1)
        self.revert_simulation = False
        self.revert_on_chain = False
        self.deliver_short = False
        self.pending: list[dict] = []
        self.logs: list[dict] = []
        self.fail_filter_once = False

    # Test helpers -------------------------------------------------------------------
    def fund(self, token: str, owner: str, amount: int) -> None:
        self.balances[(token.lower(), owner.lower())] = amount

    def balance(self, token: str, owner: str) -> int:
        return self.balances.get((token.lower(), owner.lower()), 0)

    def _out(self, amount_in: int, token_in: str, token_out: str) -> int:
        fee_adjusted = amount_in * 997
        return fee_adjusted * self.reserves[token_out] // (
            self.reserves[token_in] * 1000 + fee_adjusted
        )

    # Transport ----------------------------------------------------------------------
    async def is_connected(self, show_traceback: bool = False) -> bool:
        return True

    async def make_request(self, method: str, params: Any) -> dict:
        self.requests.append(method)
        handler = getattr(self, f"_rpc_{method}", None)
        if handler is None:
            return {
                "jsonrpc": "2.0",
                "id": 1,
                "error": {"code": -32601, "message": f"method not found: {method}"},
            }
        try:
            return {"jsonrpc": "2.0", "id": 1, "result": handler(params)}
        except RevertError as exc:
            return {
                "jsonrpc": "2.0",
                "id": 1,
                "error": {"code": 3, "message": f"execution reverted: {exc}", "data": "0x"},
            }

    # Node methods -------------------------------------------------------------------
    def _rpc_eth_chainId(self, _params):  # noqa: N802
        return hex(self.chain_id)

    def _rpc_eth_blockNumber(self, _params):  # noqa: N802
        return hex(self.block)

    def _rpc_eth_getTransactionCount(self, params):  # noqa: N802
        return hex(self.nonces.get(params[0].lower(), 0))

    def _rpc_eth_feeHistory(self, params):  # noqa: N802
        count = int(params[0], 16) if isinstance(params[0], str) else params[0]
        base = hex(self.base_fee)
        return {
            "oldestBlock": hex(self.block - count + 1),
            "baseFeePerGas": [base] * (count + 1),
            "gasUsedRatio": [0.5] * count,
            "reward": [[hex(self.tip // 2), hex(self.tip), hex(self.tip * 2)]] * count,
        }

    def _rpc_eth_estimateGas(self, params):  # noqa: N802
        self._execute(params[0], sender=params[0].get("from"), commit=False)
        return hex(150_000)

    def _rpc_eth_call(self, params):  # noqa: N802
        return self._execute(params[0], sender=params[0].get("from"), commit=False)

    def _rpc_eth_sendRawTransaction(self, params):  # noqa: N802
        raw = bytes.fromhex(params[0][2:])
        sender = Account.recover_transaction(raw).lower()
        transaction = TypedTransaction.from_bytes(HexBytes(raw)).as_dict()
        record = {**transaction, "from": sender}
        self.sent.append(record)
        self.nonces[sender] = self.nonces.get(sender, 0) + 1
        tx_hash = "0x" + keccak(raw).hex()
        status = 1
        try:
            if self.revert_on_chain:
                raise RevertError("reverted on chain")
            self._execute(
                {"to": to_checksum_address(transaction["to"]), "data": transaction["data"]},
                sender=sender,
                commit=True,
            )
        except RevertError:
            status = 0
        self.block += 1
        self.receipts[tx_hash] = {
            "blockHash": "0x" + "ab" * 32,
            "blockNumber": hex(self.block),
            "contractAddress": None,
            "cumulativeGasUsed": hex(120_000),
            "effectiveGasPrice": hex(self.base_fee + self.tip),
            "from": to_checksum_address(sender),
            "gasUsed": hex(120_000),
            "logs": [],
            "logsBloom": BLOOM,
            "status": hex(status),
            "to": to_checksum_address(transaction["to"]),
            "transactionHash": tx_hash,
            "transactionIndex": "0x0",
            "type": "0x2",
        }
        return tx_hash

    def _rpc_eth_getTransactionReceipt(self, params):  # noqa: N802
        return self.receipts.get(params[0])

    def _rpc_eth_newPendingTransactionFilter(self, _params):  # noqa: N802
        return "0x1"

    def _rpc_eth_getFilterChanges(self, _params):  # noqa: N802
        hashes = [tx["hash"] for tx in self.pending]
        return hashes

    def _rpc_eth_uninstallFilter(self, _params):  # noqa: N802
        return True

    def _rpc_eth_getTransactionByHash(self, params):  # noqa: N802
        return next(tx for tx in self.pending if tx["hash"] == params[0])

    def _rpc_eth_getLogs(self, _params):  # noqa: N802
        return self.logs

    # Fixtures for the watchers ------------------------------------------------------
    def add_pending(self, sender: str, to: str, data: bytes) -> str:
        tx_hash = "0x" + hashlib.sha256(data + sender.encode()).hexdigest()
        self.pending.append(
            {
                "hash": tx_hash,
                "from": to_checksum_address(sender),
                "to": to_checksum_address(to),
                "input": "0x" + data.hex(),
                "nonce": "0x1",
                "gas": hex(200_000),
                "gasPrice": hex(10**9),
                "value": "0x0",
                "blockHash": None,
                "blockNumber": None,
                "transactionIndex": None,
                "type": "0x0",
                "chainId": hex(self.chain_id),
                "v": "0x1b",
                "r": "0x" + "11" * 32,
                "s": "0x" + "22" * 32,
            }
        )
        return tx_hash

    def add_transfer_log(self, token: str, sender: str, receiver: str, amount: int) -> None:
        index = len(self.logs)
        self.logs.append(
            {
                "address": to_checksum_address(token),
                "topics": [
                    "0x" + TRANSFER_TOPIC.hex(),
                    "0x" + "00" * 12 + sender[2:].lower(),
                    "0x" + "00" * 12 + receiver[2:].lower(),
                ],
                "data": "0x" + amount.to_bytes(32, "big").hex(),
                "blockNumber": hex(self.block),
                "blockHash": "0x" + "cd" * 32,
                "transactionHash": "0x" + f"{index:02x}" * 32,
                "transactionIndex": "0x0",
                "logIndex": hex(index),
                "removed": False,
            }
        )

    # Contract emulation -------------------------------------------------------------
    def _execute(self, call: dict, sender: str | None, commit: bool) -> str:
        to = call["to"].lower()
        payload = call.get("data") or call.get("input") or "0x"
        if isinstance(payload, bytes | bytearray):
            payload = "0x" + bytes(payload).hex()
        selector, args = payload[2:10], bytes.fromhex(payload[10:])
        sender = (sender or "0x" + "00" * 20).lower()

        if to in self.tokens:
            return self._erc20(to, selector, args, sender, commit)
        if to == self.pair:
            return self._pair(selector)
        if to == self.router:
            return self._router(selector, args, sender, commit)
        raise RevertError(f"no contract at {to}")

    @staticmethod
    def _hex(types: list[str], values: list) -> str:
        return "0x" + abi_encode(types, values).hex()

    def _erc20(self, token: str, selector: str, args: bytes, sender: str, commit: bool) -> str:
        if selector == S["decimals"]:
            return self._hex(["uint8"], [18])
        if selector == S["symbol"]:
            return self._hex(["string"], ["MOCK"])
        if selector == S["balanceOf"]:
            owner = abi_decode(["address"], args)[0].lower()
            return self._hex(["uint256"], [self.balance(token, owner)])
        if selector == S["allowance"]:
            owner, spender = abi_decode(["address", "address"], args)
            amount = self.allowances.get((token, owner.lower(), spender.lower()), 0)
            return self._hex(["uint256"], [amount])
        if selector == S["approve"]:
            spender, amount = abi_decode(["address", "uint256"], args)
            if commit:
                self.allowances[(token, sender, spender.lower())] = amount
            return self._hex(["bool"], [True])
        raise RevertError("unknown erc20 selector")

    def _pair(self, selector: str) -> str:
        if selector == S["getReserves"]:
            values = [self.reserves[self.token_a], self.reserves[self.token_b], 0]
            return self._hex(["uint112", "uint112", "uint32"], values)
        if selector == S["token0"]:
            return self._hex(["address"], [to_checksum_address(self.token_a)])
        if selector == S["token1"]:
            return self._hex(["address"], [to_checksum_address(self.token_b)])
        raise RevertError("unknown pair selector")

    def _router(self, selector: str, args: bytes, sender: str, commit: bool) -> str:
        if selector == S["getAmountsOut"]:
            amount_in, path = abi_decode(["uint256", "address[]"], args)
            token_in, token_out = path[0].lower(), path[1].lower()
            numerator, denominator = self.quote_multiplier
            out = self._out(amount_in, token_in, token_out) * numerator // denominator
            return self._hex(["uint256[]"], [[amount_in, out]])
        if selector == S["swap"]:
            if self.revert_simulation:
                raise RevertError("INSUFFICIENT_OUTPUT_AMOUNT")
            amount_in, min_out, path, to, _deadline = abi_decode(
                ["uint256", "uint256", "address[]", "address", "uint256"], args
            )
            token_in, token_out = path[0].lower(), path[1].lower()
            out = self._out(amount_in, token_in, token_out)
            if commit:
                key = (token_in, sender, self.router)
                if self.allowances.get(key, 0) < amount_in:
                    raise RevertError("TRANSFER_FROM_FAILED")
                if out < min_out:
                    raise RevertError("INSUFFICIENT_OUTPUT_AMOUNT")
                self.allowances[key] -= amount_in
                self.balances[(token_in, sender)] -= amount_in
                self.reserves[token_in] += amount_in
                self.reserves[token_out] -= out
                delivered = out * 9 // 10 if self.deliver_short else out
                receiver = (token_out, to.lower())
                self.balances[receiver] = self.balances.get(receiver, 0) + delivered
            return self._hex(["uint256[]"], [[amount_in, out]])
        raise RevertError("unknown router selector")
