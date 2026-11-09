"""Wallet handling. Private keys are encrypted at rest and only held in memory to sign."""

import asyncio

from eth_account import Account
from eth_account.signers.local import LocalAccount
from eth_utils import is_checksum_address, to_checksum_address

from app.core.crypto import SecretCipher


class WalletError(ValueError):
    pass


def _context(user_id: str, address: str) -> str:
    return f"dex-wallet:{user_id}:{address.lower()}"


def generate_wallet() -> tuple[str, str]:
    """Create a fresh burner wallet: the safest way to run an isolated bot balance."""
    account = Account.create()
    return account.address, account.key.hex()


def address_of(private_key: str) -> str:
    try:
        return Account.from_key(private_key).address
    except (ValueError, TypeError) as exc:
        raise WalletError("invalid private key") from exc


def checksum(address: str) -> str:
    try:
        return to_checksum_address(address)
    except (ValueError, TypeError) as exc:
        raise WalletError("invalid address") from exc


def seal_private_key(cipher: SecretCipher, user_id: str, private_key: str) -> tuple[str, str]:
    """Return (address, ciphertext)."""
    address = address_of(private_key)
    return address, cipher.encrypt(private_key, _context(user_id, address))


class WalletSigner:
    """Holds a decrypted key for one operation. Never expose it through repr or logs."""

    def __init__(self, private_key: str) -> None:
        try:
            self._account: LocalAccount = Account.from_key(private_key)
        except (ValueError, TypeError) as exc:
            raise WalletError("invalid private key") from exc

    @classmethod
    def from_sealed(
        cls, cipher: SecretCipher, user_id: str, address: str, sealed: str
    ) -> "WalletSigner":
        signer = cls(cipher.decrypt(sealed, _context(user_id, address)))
        if signer.address.lower() != address.lower():
            raise WalletError("stored key does not match the wallet address")
        return signer

    @property
    def address(self) -> str:
        return self._account.address

    def sign(self, transaction: dict) -> bytes:
        return bytes(self._account.sign_transaction(transaction).raw_transaction)

    def __repr__(self) -> str:
        return f"WalletSigner({self.address})"


class NonceManager:
    """Hands out sequential nonces so concurrent swaps cannot collide."""

    def __init__(self, fetch_pending_count) -> None:  # noqa: ANN001
        self._fetch = fetch_pending_count
        self._next: int | None = None
        self.lock = asyncio.Lock()

    async def next(self) -> int:
        if self._next is None:
            self._next = await self._fetch()
        nonce = self._next
        self._next += 1
        return nonce

    def reset(self) -> None:
        """Called after a failed send, so the next nonce comes from the chain."""
        self._next = None


__all__ = [
    "NonceManager",
    "WalletError",
    "WalletSigner",
    "address_of",
    "checksum",
    "generate_wallet",
    "is_checksum_address",
    "seal_private_key",
]
