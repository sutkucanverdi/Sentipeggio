import asyncio
import base64
from decimal import Decimal as D

import pytest
from eth_abi import encode as abi_encode
from eth_account import Account

from app.core.crypto import SecretCipher, SecretDecryptionError
from app.dex.abi import SWAP_EXACT_TOKENS_SELECTOR
from app.dex.executor import (
    ChainSafetyError,
    DexExecutor,
    GasTooHighError,
    SwapError,
    SwapRequest,
    Urgency,
    connect_testnet,
    plan_fees,
    read_pool,
)
from app.dex.mock_rpc import MockEvmProvider, S
from app.dex.wallet import (
    NonceManager,
    WalletError,
    WalletSigner,
    address_of,
    generate_wallet,
    seal_private_key,
)
from app.dex.watchers import MempoolListener, decode_router_swap, scan_large_transfers
from app.intelligence.detectors import detect
from app.models.enums import SignalDirection
from app.trading.risk import RiskLimits, RiskViolation

CHAIN = 421614
TOKEN_A = "0x" + "a1" * 20
TOKEN_B = "0x" + "b2" * 20
PAIR = "0x" + "c3" * 20
ROUTER = "0x" + "d4" * 20
# Throwaway key for tests; it has never held funds.
FAKE_KEY = "0x" + "11" * 32
ONE = 10**18
RESERVE = 1_000 * ONE


@pytest.fixture
def node() -> MockEvmProvider:
    provider = MockEvmProvider(CHAIN, TOKEN_A, TOKEN_B, PAIR, ROUTER, RESERVE, RESERVE)
    provider.fund(TOKEN_A, address_of(FAKE_KEY), 100 * ONE)
    return provider


@pytest.fixture
async def executor(node) -> DexExecutor:
    w3 = await connect_testnet(node, CHAIN)
    return DexExecutor(w3, WalletSigner(FAKE_KEY), ROUTER)


def swap_request(amount: int = 10 * ONE, **overrides) -> SwapRequest:
    values = dict(
        token_in=TOKEN_A,
        token_out=TOKEN_B,
        pair=PAIR,
        amount_in=amount,
        limits=RiskLimits(),
    )
    return SwapRequest(**(values | overrides))


def decoded_calldata(record: dict) -> tuple[str, bytes]:
    data = bytes(record["data"]) if not isinstance(record["data"], str) else bytes.fromhex(
        record["data"][2:]
    )
    return data[:4].hex(), data[4:]


class TestChainGuard:
    @pytest.mark.parametrize("chain_id", [1, 10, 56, 137, 8453, 42161])
    async def test_mainnets_are_refused(self, chain_id):
        provider = MockEvmProvider(chain_id, TOKEN_A, TOKEN_B, PAIR, ROUTER, 1, 1)
        with pytest.raises(ChainSafetyError, match="not an allowed testnet"):
            await connect_testnet(provider, chain_id)

    async def test_wrong_testnet_is_refused(self):
        provider = MockEvmProvider(11155111, TOKEN_A, TOKEN_B, PAIR, ROUTER, 1, 1)
        with pytest.raises(ChainSafetyError, match="expected chain"):
            await connect_testnet(provider, CHAIN)

    async def test_expected_testnet_connects(self, node):
        w3 = await connect_testnet(node, CHAIN)
        assert await w3.eth.chain_id == CHAIN


class TestWallet:
    cipher = SecretCipher(base64.b64encode(b"w" * 32).decode())

    def test_generated_wallet_is_valid(self):
        address, key = generate_wallet()
        assert address_of(key) == address

    def test_seal_and_restore(self):
        address, sealed = seal_private_key(self.cipher, "user-1", FAKE_KEY)
        assert FAKE_KEY[2:] not in sealed
        signer = WalletSigner.from_sealed(self.cipher, "user-1", address, sealed)
        assert signer.address == address

    def test_sealed_key_cannot_move_to_another_user(self):
        address, sealed = seal_private_key(self.cipher, "user-1", FAKE_KEY)
        with pytest.raises(SecretDecryptionError):
            WalletSigner.from_sealed(self.cipher, "user-2", address, sealed)

    def test_key_never_appears_in_repr(self):
        assert FAKE_KEY[2:] not in repr(WalletSigner(FAKE_KEY))

    @pytest.mark.parametrize("bad", ["nope", "0x12", ""])
    def test_invalid_key_is_refused(self, bad):
        with pytest.raises(WalletError):
            address_of(bad)

    async def test_nonces_are_sequential_and_resettable(self):
        calls = []

        async def fetch():
            calls.append(1)
            return 7

        manager = NonceManager(fetch)
        assert [await manager.next(), await manager.next()] == [7, 8]
        manager.reset()
        assert await manager.next() == 7
        assert len(calls) == 2


class TestGas:
    @pytest.mark.parametrize(
        ("urgency", "tip"),
        [
            (Urgency.SLOW, 5 * 10**7),
            (Urgency.NORMAL, 10**8),
            (Urgency.FAST, 2 * 10**8),
        ],
    )
    async def test_urgency_selects_the_tip(self, node, urgency, tip):
        w3 = await connect_testnet(node, CHAIN)
        plan = await plan_fees(w3, urgency, D(50))
        assert plan.max_priority_fee_per_gas == tip
        assert plan.max_fee_per_gas == 2 * node.base_fee + tip

    async def test_ceiling_refuses_expensive_blocks(self, node):
        w3 = await connect_testnet(node, CHAIN)
        node.base_fee = 60 * 10**9
        with pytest.raises(GasTooHighError):
            await plan_fees(w3, Urgency.NORMAL, D(50))

    async def test_max_fee_is_clamped_to_the_ceiling(self, node):
        w3 = await connect_testnet(node, CHAIN)
        node.base_fee = 40 * 10**9
        plan = await plan_fees(w3, Urgency.NORMAL, D(50))
        assert plan.max_fee_per_gas == 50 * 10**9


class TestPool:
    async def test_reserves_follow_token_order(self, node):
        node.reserves[node.token_a], node.reserves[node.token_b] = 5, 9
        w3 = await connect_testnet(node, CHAIN)
        forward, backward = await read_pool(w3, PAIR, TOKEN_A), await read_pool(w3, PAIR, TOKEN_B)
        assert (forward.reserve_in, forward.reserve_out) == (5, 9)
        assert (backward.reserve_in, backward.reserve_out) == (9, 5)

    async def test_foreign_token_is_refused(self, node):
        w3 = await connect_testnet(node, CHAIN)
        with pytest.raises(SwapError) as err:
            await read_pool(w3, PAIR, "0x" + "ee" * 20)
        assert err.value.code == "wrong_pool"


class TestSwap:
    async def test_successful_swap(self, node, executor):
        wallet = address_of(FAKE_KEY)
        result = await executor.swap(swap_request())
        assert node.balance(TOKEN_A, wallet) == 90 * ONE
        assert node.balance(TOKEN_B, wallet) == result.amount_out == result.quoted_out
        assert result.min_out == result.quoted_out * 99 // 100
        assert result.approve_tx_hash is not None
        assert result.gas_used == 120_000

    async def test_transactions_are_signed_by_the_wallet_and_eip1559(self, node, executor):
        await executor.swap(swap_request())
        assert len(node.sent) == 2
        for record in node.sent:
            assert record["from"] == address_of(FAKE_KEY).lower()
            assert record["chainId"] == CHAIN
            assert record["maxFeePerGas"] > 0
        assert [record["nonce"] for record in node.sent] == [0, 1]

    async def test_gas_limit_has_a_buffer(self, node, executor):
        await executor.swap(swap_request())
        assert node.sent[0]["gas"] == 180_000

    async def test_approval_is_exact_not_unlimited(self, node, executor):
        await executor.swap(swap_request())
        selector, args = decoded_calldata(node.sent[0])
        assert selector == S["approve"]
        assert int.from_bytes(args[32:64], "big") == 10 * ONE

    async def test_existing_allowance_skips_approval(self, node, executor):
        wallet = address_of(FAKE_KEY).lower()
        node.allowances[(node.token_a, wallet, node.router)] = 50 * ONE
        result = await executor.swap(swap_request())
        assert result.approve_tx_hash is None and len(node.sent) == 1

    async def test_partial_allowance_is_reset_first(self, node, executor):
        wallet = address_of(FAKE_KEY).lower()
        node.allowances[(node.token_a, wallet, node.router)] = 1
        await executor.swap(swap_request())
        amounts = [int.from_bytes(decoded_calldata(r)[1][32:64], "big") for r in node.sent[:2]]
        assert amounts == [0, 10 * ONE]

    async def test_three_percent_of_pool_is_allowed(self, node, executor):
        node.fund(TOKEN_A, address_of(FAKE_KEY), 100 * ONE)
        result = await executor.swap(swap_request(30 * ONE))
        assert result.pool.pool_share == D("0.03")

    async def test_above_three_percent_never_reaches_the_chain(self, node, executor):
        with pytest.raises(RiskViolation) as err:
            await executor.swap(swap_request(30 * ONE + 1))
        assert err.value.code == "pool_share_exceeded"
        assert node.sent == []

    async def test_stricter_user_pool_limit_applies(self, node, executor):
        with pytest.raises(RiskViolation):
            await executor.swap(
                swap_request(limits=RiskLimits(dex_max_pool_share=D("0.005")))
            )

    async def test_insufficient_balance(self, node, executor):
        node.fund(TOKEN_A, address_of(FAKE_KEY), 1)
        with pytest.raises(SwapError) as err:
            await executor.swap(swap_request())
        assert err.value.code == "insufficient_balance"

    async def test_suspicious_quote_is_refused(self, node, executor):
        node.quote_multiplier = (90, 100)
        with pytest.raises(SwapError) as err:
            await executor.swap(swap_request())
        assert err.value.code == "quote_deviation"
        assert node.sent == []

    async def test_failing_simulation_spends_no_gas_on_the_swap(self, node, executor):
        node.revert_simulation = True
        with pytest.raises(SwapError) as err:
            await executor.swap(swap_request())
        assert err.value.code == "simulation_reverted"
        assert all(decoded_calldata(r)[0] != S["swap"] for r in node.sent)

    async def test_onchain_revert_is_reported_with_its_hash(self, node, executor):
        wallet = address_of(FAKE_KEY).lower()
        node.allowances[(node.token_a, wallet, node.router)] = 50 * ONE
        node.revert_on_chain = True
        with pytest.raises(SwapError) as err:
            await executor.swap(swap_request())
        assert err.value.code == "reverted" and err.value.tx_hash

    async def test_gas_ceiling_blocks_before_sending(self, node, executor):
        node.base_fee = 100 * 10**9
        with pytest.raises(GasTooHighError):
            await executor.swap(swap_request())
        assert node.sent == []

    @pytest.mark.parametrize("bps", [0, 501])
    async def test_slippage_tolerance_is_bounded(self, executor, bps):
        with pytest.raises(RiskViolation):
            await executor.swap(swap_request(max_slippage_bps=bps))

    async def test_amount_out_is_measured_not_assumed(self, node, executor):
        node.deliver_short = True
        result = await executor.swap(swap_request())
        assert result.amount_out < result.quoted_out

    async def test_concurrent_swaps_use_distinct_nonces(self, node, executor):
        await asyncio.gather(executor.swap(swap_request()), executor.swap(swap_request(5 * ONE)))
        nonces = [record["nonce"] for record in node.sent]
        assert sorted(nonces) == list(range(len(nonces)))


def swap_calldata(amount_in: int) -> bytes:
    return SWAP_EXACT_TOKENS_SELECTOR + abi_encode(
        ["uint256", "uint256", "address[]", "address", "uint256"],
        [amount_in, 1, [TOKEN_A, TOKEN_B], "0x" + "99" * 20, 123],
    )


class TestMempool:
    def test_decode_swap(self):
        amount_in, min_out, path, deadline = decode_router_swap(swap_calldata(500))
        assert (amount_in, min_out, len(path), deadline) == (500, 1, 2, 123)

    @pytest.mark.parametrize("data", [b"", b"\x00\x01\x02\x03", SWAP_EXACT_TOKENS_SELECTOR + b"x"])
    def test_garbage_is_ignored(self, data):
        assert decode_router_swap(data) is None

    async def test_listener_reports_only_large_router_swaps(self, node):
        w3 = await connect_testnet(node, CHAIN)
        seen = []

        async def on_swap(swap):
            seen.append(swap)

        listener = MempoolListener(w3, {ROUTER}, on_swap, min_amount_in=100)
        node.add_pending("0x" + "01" * 20, ROUTER, swap_calldata(1000))
        node.add_pending("0x" + "02" * 20, ROUTER, swap_calldata(5))
        node.add_pending("0x" + "03" * 20, "0x" + "77" * 20, swap_calldata(1000))
        assert await listener.poll_once() == 1
        assert seen[0].amount_in == 1000

    async def test_listener_never_sends_transactions(self, node):
        w3 = await connect_testnet(node, CHAIN)

        async def on_swap(_swap):
            return None

        listener = MempoolListener(w3, {ROUTER}, on_swap)
        node.add_pending("0x" + "01" * 20, ROUTER, swap_calldata(1000))
        await listener.poll_once()
        assert "eth_sendRawTransaction" not in node.requests

    async def test_listener_stops_on_request(self, node):
        w3 = await connect_testnet(node, CHAIN)

        async def on_swap(_swap):
            return None

        listener = MempoolListener(w3, {ROUTER}, on_swap)
        stop = asyncio.Event()
        task = asyncio.create_task(listener.run(stop, interval=0.01))
        await asyncio.sleep(0.03)
        stop.set()
        await asyncio.wait_for(task, 1)


class TestTransferScanner:
    EXCHANGE = "0x" + "e1" * 20
    TREASURY = "0x" + "f1" * 20
    WHALE = "0x" + "aa" * 20

    async def _scan(self, node, price=D(2)):
        w3 = await connect_testnet(node, CHAIN)
        return await scan_large_transfers(
            w3, "ARB", TOKEN_A, 18, price, 1, 2, {self.EXCHANGE}, {self.TREASURY}
        )

    async def test_treasury_to_exchange_becomes_short_signal(self, node):
        node.add_transfer_log(TOKEN_A, self.TREASURY, self.EXCHANGE, 2_000_000 * ONE)
        events = await self._scan(node)
        assert events[0].value_usd == D(4_000_000) and events[0].is_treasury
        assert detect(events[0]).direction is SignalDirection.SHORT

    async def test_exchange_withdrawal_is_a_long_hint(self, node):
        node.add_transfer_log(TOKEN_A, self.EXCHANGE, self.WHALE, 2_000_000 * ONE)
        assert (await self._scan(node))[0].from_exchange

    async def test_small_and_unlabelled_transfers_are_dropped(self, node):
        node.add_transfer_log(TOKEN_A, self.WHALE, self.EXCHANGE, ONE)
        node.add_transfer_log(TOKEN_A, self.WHALE, self.TREASURY, 9_000_000 * ONE)
        assert await self._scan(node) == []


def test_fake_key_is_not_a_generated_secret():
    assert Account.from_key(FAKE_KEY).address.startswith("0x")
