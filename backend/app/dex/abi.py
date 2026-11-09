"""Minimal contract ABIs."""

from eth_utils import keccak


def _fn(name: str, inputs: list[str], outputs: list[str], mutable: bool = False) -> dict:
    return {
        "type": "function",
        "name": name,
        "stateMutability": "nonpayable" if mutable else "view",
        "inputs": [{"name": f"a{i}", "type": t} for i, t in enumerate(inputs)],
        "outputs": [{"name": f"r{i}", "type": t} for i, t in enumerate(outputs)],
    }


ERC20_ABI = [
    _fn("decimals", [], ["uint8"]),
    _fn("symbol", [], ["string"]),
    _fn("balanceOf", ["address"], ["uint256"]),
    _fn("allowance", ["address", "address"], ["uint256"]),
    _fn("approve", ["address", "uint256"], ["bool"], mutable=True),
]

PAIR_ABI = [
    _fn("getReserves", [], ["uint112", "uint112", "uint32"]),
    _fn("token0", [], ["address"]),
    _fn("token1", [], ["address"]),
]

ROUTER_ABI = [
    _fn("getAmountsOut", ["uint256", "address[]"], ["uint256[]"]),
    _fn(
        "swapExactTokensForTokens",
        ["uint256", "uint256", "address[]", "address", "uint256"],
        ["uint256[]"],
        mutable=True,
    ),
]

SWAP_EXACT_TOKENS_SELECTOR = keccak(
    text="swapExactTokensForTokens(uint256,uint256,address[],address,uint256)"
)[:4]
TRANSFER_TOPIC = keccak(text="Transfer(address,address,uint256)")
