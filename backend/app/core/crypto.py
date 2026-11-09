"""AES-256-GCM envelope for exchange credentials and wallet keys.

Token layout: ``v1.<key id>.<nonce>.<ciphertext>``, all parts urlsafe-base64 except the id.

Every value is bound to its owner through associated data, so a ciphertext copied onto
another user's row fails authentication instead of decrypting.
"""

import base64
import binascii
import hashlib
import os
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

_VERSION = "v1"
_NONCE_BYTES = 12


class SecretDecryptionError(Exception):
    """Ciphertext is malformed, tampered with, or bound to a different owner."""


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _decode_key(encoded: str) -> bytes:
    try:
        key = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("encryption key must be valid base64") from exc
    if len(key) != 32:
        raise ValueError("encryption key must decode to exactly 32 bytes (AES-256)")
    return key


def _key_id(key: bytes) -> str:
    return hashlib.sha256(key).hexdigest()[:12]


class SecretCipher:
    def __init__(self, active_key_b64: str, retired_keys_b64: tuple[str, ...] = ()) -> None:
        active = _decode_key(active_key_b64)
        self._active_id = _key_id(active)
        self._keys = {self._active_id: AESGCM(active)}
        for encoded in retired_keys_b64:
            retired = _decode_key(encoded)
            self._keys[_key_id(retired)] = AESGCM(retired)

    def encrypt(self, plaintext: str, context: str) -> str:
        nonce = os.urandom(_NONCE_BYTES)
        sealed = self._keys[self._active_id].encrypt(nonce, plaintext.encode(), context.encode())
        return ".".join((_VERSION, self._active_id, _b64e(nonce), _b64e(sealed)))

    def decrypt(self, token: str, context: str) -> str:
        try:
            version, key_id, nonce, sealed = token.split(".")
            if version != _VERSION:
                raise ValueError(version)
            aead = self._keys[key_id]
            return aead.decrypt(_b64d(nonce), _b64d(sealed), context.encode()).decode()
        except (ValueError, KeyError, InvalidTag, binascii.Error) as exc:
            raise SecretDecryptionError("secret could not be decrypted") from exc

    def needs_rotation(self, token: str) -> bool:
        parts = token.split(".")
        return len(parts) != 4 or parts[1] != self._active_id


@lru_cache
def get_cipher() -> SecretCipher:
    settings = get_settings()
    retired = tuple(k.strip() for k in settings.master_encryption_keys_old.split(",") if k.strip())
    return SecretCipher(settings.master_encryption_key, retired)


def fingerprint(secret: str) -> str:
    """Short, non-reversible identifier that is safe to show in the UI and in logs."""
    return hashlib.sha256(secret.encode()).hexdigest()[:16]


def mask(secret: str, visible: int = 4) -> str:
    if len(secret) <= visible * 2:
        return "*" * len(secret)
    return f"{secret[:visible]}…{secret[-visible:]}"
