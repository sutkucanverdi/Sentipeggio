"""Router swaps, guarded by the pool-share rule, gas limits and pre-flight simulation."""

import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

from web3 import AsyncWeb3
from web3.exceptions import ContractLogicError, TimeExhausted, Web3RPCError

from app.core.constants import TESTNET_CHAIN_IDS
from app.dex.abi import ERC20_ABI, PAIR_ABI, ROUTER_ABI
from app.dex.wallet import NonceManager, WalletSigner, checksum
from app.trading.risk import PoolCheck, RiskLimits, RiskViolation, check_dex_swap

logger = logging.getLogger(__name__)

BPS = 10_000
GWEI = 10**9
GAS_BUFFER_NUMERATOR = 120
GAS_BUFFER_DENOMINATOR = 100
# Router quotes further than this below the pool's own maths suggest a transfer tax or a trap.
MAX_QUOTE_DEVIATION_BPS = 100


class ChainSafetyError(RuntimeError):
    """The endpoint is not the expected testnet."""


class GasTooHighError(RuntimeError):
    pass


class SwapError(RuntimeError):
    def __init__(self, code: str, message: str, tx_hash: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.tx_hash = tx_hash


async def connect_testnet(provider: Any, expected_chain_id: int) -> AsyncWeb3:
    """Open a web3 client only after the endpoint itself proves it is the right testnet."""
    w3 = AsyncWeb3(provider)
    chain_id = await w3.eth.chain_id
    if chain_id not in TESTNET_CHAIN_IDS:
        raise ChainSafetyError(f"chain {chain_id} is not an allowed testnet")
    if chain_id != expected_chain_id:
        raise ChainSafetyError(f"expected chain {expected_chain_id}, endpoint is on {chain_id}")
    return w3


class Urgency(StrEnum):
    SLOW = "slow"
    NORMAL = "normal"
    FAST = "fast"


_REWARD_PERCENTILES = [25, 50, 75]
_URGENCY_INDEX = {Urgency.SLOW: 0, Urgency.NORMAL: 1, Urgency.FAST: 2}


@dataclass(frozen=True, slots=True)
class FeePlan:
    max_fee_per_gas: int
    max_priority_fee_per_gas: int
    base_fee: int


async def plan_fees(w3: AsyncWeb3, urgency: Urgency, max_gas_gwei: Decimal) -> FeePlan:
    """EIP-1559 fees from recent blocks, with a hard user-defined ceiling."""
    history = await w3.eth.fee_history(10, "latest", _REWARD_PERCENTILES)
    base_fee = int(history["baseFeePerGas"][-1])
    column = _URGENCY_INDEX[urgency]
    tips = sorted(int(row[column]) for row in history["reward"] if int(row[column]) > 0)
    tip = tips[len(tips) // 2] if tips else GWEI // 100

    cap = int(max_gas_gwei * GWEI)
    if base_fee + tip > cap:
        raise GasTooHighError(
            f"network needs {(base_fee + tip) / GWEI:.2f} gwei; limit is {max_gas_gwei}"
        )
    # Twice the base fee keeps the transaction valid through a run of full blocks.
    return FeePlan(min(2 * base_fee + tip, cap), tip, base_fee)


@dataclass(frozen=True, slots=True)
class PoolState:
    reserve_in: int
    reserve_out: int


async def read_pool(w3: AsyncWeb3, pair: str, token_in: str) -> PoolState:
    contract = w3.eth.contract(address=checksum(pair), abi=PAIR_ABI)
    reserve0, reserve1, _ = await contract.functions.getReserves().call()
    token0 = await contract.functions.token0().call()
    if token0.lower() == token_in.lower():
        return PoolState(reserve0, reserve1)
    token1 = await contract.functions.token1().call()
    if token1.lower() != token_in.lower():
        raise SwapError("wrong_pool", "token is not part of this pool")
    return PoolState(reserve1, reserve0)


@dataclass(frozen=True, slots=True)
class SwapRequest:
    token_in: str
    token_out: str
    pair: str
    amount_in: int
    limits: RiskLimits
    max_slippage_bps: int = 100
    max_gas_gwei: Decimal = Decimal(50)
    urgency: Urgency = Urgency.NORMAL
    deadline_seconds: int = 120


@dataclass(frozen=True, slots=True)
class SwapResult:
    tx_hash: str
    amount_in: int
    quoted_out: int
    min_out: int
    amount_out: int
    gas_used: int
    pool: PoolCheck
    approve_tx_hash: str | None = None


class DexExecutor:
    def __init__(self, w3: AsyncWeb3, signer: WalletSigner, router_address: str) -> None:
        self.w3 = w3
        self.signer = signer
        self.router = w3.eth.contract(address=checksum(router_address), abi=ROUTER_ABI)
        self.nonces = NonceManager(
            lambda: w3.eth.get_transaction_count(signer.address, "pending")
        )

    def _erc20(self, address: str):  # noqa: ANN202
        return self.w3.eth.contract(address=checksum(address), abi=ERC20_ABI)

    async def swap(self, request: SwapRequest) -> SwapResult:
        token_in, token_out = checksum(request.token_in), checksum(request.token_out)
        if not 0 < request.max_slippage_bps <= 500:
            raise RiskViolation("slippage_limit", "slippage tolerance must be within (0, 5%]")

        # The pool-share rule comes first: nothing else runs if the swap is too large.
        pool = await read_pool(self.w3, request.pair, token_in)
        check = check_dex_swap(
            Decimal(request.amount_in),
            Decimal(pool.reserve_in),
            Decimal(pool.reserve_out),
            request.limits,
        )

        wallet = self.signer.address
        input_token = self._erc20(token_in)
        output_token = self._erc20(token_out)
        balance = await input_token.functions.balanceOf(wallet).call()
        if balance < request.amount_in:
            raise SwapError("insufficient_balance", "wallet balance is too low")

        path = [token_in, token_out]
        amounts = await self.router.functions.getAmountsOut(request.amount_in, path).call()
        quoted = amounts[-1]
        floor = int(check.expected_out) * (BPS - MAX_QUOTE_DEVIATION_BPS) // BPS
        if quoted < floor:
            raise SwapError("quote_deviation", "router quote is far below pool maths")
        min_out = quoted * (BPS - request.max_slippage_bps) // BPS

        fees = await plan_fees(self.w3, request.urgency, request.max_gas_gwei)
        before = await output_token.functions.balanceOf(wallet).call()

        async with self.nonces.lock:
            approve_hash = await self._ensure_allowance(input_token, request.amount_in, fees)
            call = self.router.functions.swapExactTokensForTokens(
                request.amount_in,
                min_out,
                path,
                wallet,
                int(time.time()) + request.deadline_seconds,
            )
            # A swap that would revert must not cost gas.
            try:
                await call.call({"from": wallet})
                gas_estimate = await call.estimate_gas({"from": wallet})
            except (ContractLogicError, Web3RPCError) as exc:
                raise SwapError("simulation_reverted", f"swap would revert: {exc}") from exc
            tx_hash, receipt = await self._send(call, gas_estimate, fees)

        if receipt["status"] != 1:
            raise SwapError("reverted", "swap transaction reverted", tx_hash)
        after = await output_token.functions.balanceOf(wallet).call()
        return SwapResult(
            tx_hash=tx_hash,
            amount_in=request.amount_in,
            quoted_out=quoted,
            min_out=min_out,
            amount_out=after - before,
            gas_used=int(receipt["gasUsed"]),
            pool=check,
            approve_tx_hash=approve_hash,
        )

    async def _ensure_allowance(self, token: Any, amount: int, fees: FeePlan) -> str | None:
        """Approve the exact amount, so a compromised router cannot drain the wallet later."""
        spender = self.router.address
        current = await token.functions.allowance(self.signer.address, spender).call()
        if current >= amount:
            return None
        if current > 0:
            # USDT-style tokens refuse changing a non-zero allowance directly.
            await self._approve(token, 0, fees)
        return await self._approve(token, amount, fees)

    async def _approve(self, token: Any, amount: int, fees: FeePlan) -> str:
        call = token.functions.approve(self.router.address, amount)
        gas = await call.estimate_gas({"from": self.signer.address})
        tx_hash, receipt = await self._send(call, gas, fees)
        if receipt["status"] != 1:
            raise SwapError("approve_failed", "token approval reverted", tx_hash)
        return tx_hash

    async def _send(self, call: Any, gas_estimate: int, fees: FeePlan) -> tuple[str, Any]:
        nonce = await self.nonces.next()
        transaction = await call.build_transaction(
            {
                "from": self.signer.address,
                "nonce": nonce,
                "gas": gas_estimate * GAS_BUFFER_NUMERATOR // GAS_BUFFER_DENOMINATOR,
                "maxFeePerGas": fees.max_fee_per_gas,
                "maxPriorityFeePerGas": fees.max_priority_fee_per_gas,
                "chainId": await self.w3.eth.chain_id,
                "type": 2,
            }
        )
        try:
            sent = await self.w3.eth.send_raw_transaction(self.signer.sign(transaction))
        except Web3RPCError as exc:
            self.nonces.reset()
            raise SwapError("send_failed", f"node refused the transaction: {exc}") from exc
        tx_hash = sent.to_0x_hex()
        try:
            receipt = await self.w3.eth.wait_for_transaction_receipt(sent, timeout=120)
        except TimeExhausted as exc:
            self.nonces.reset()
            raise SwapError("not_mined", "transaction was not mined in time", tx_hash) from exc
        return tx_hash, receipt
