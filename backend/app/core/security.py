"""Password hashing (scrypt) and session tokens (JWT)."""

import base64
import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import get_settings

_N, _R, _P = 2**14, 8, 1
_ALGORITHM = "HS256"


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = _derive(password, salt, _N, _R, _P)
    encoded = (base64.b64encode(salt).decode(), base64.b64encode(digest).decode())
    return f"scrypt${_N}${_R}${_P}${encoded[0]}${encoded[1]}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _scheme, n, r, p, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        actual = _derive(password, base64.b64decode(salt), int(n), int(r), int(p))
    except ValueError:
        return False
    return hmac.compare_digest(actual, expected)


# Verified against when the account does not exist, so response time reveals nothing.
DUMMY_PASSWORD_HASH = hash_password(os.urandom(16).hex())


_OBVIOUS = ("password", "parola", "sifre", "şifre", "qwerty", "sentipeggio", "admin")
_RUNS = "01234567890123456789" + "abcdefghijklmnopqrstuvwxyz"


def weak_password(password: str, email: str = "") -> str | None:
    """A plain-language problem with a new password, or None when it will do."""
    lowered = password.lower()
    if len(password) < 10:
        return "Parola en az 10 karakter olmalı."
    if len(set(lowered)) < 5 or lowered in _RUNS or lowered[::-1] in _RUNS:
        return "Bu parola çok kolay tahmin edilir. Tekrar eden ya da sıralı karakter kullanmayın."
    name = email.split("@")[0].lower()
    if len(name) >= 4 and name in lowered:
        return "Parola e-posta adresinizi içermesin."
    # A well-known word padded with a few digits is among the first guesses.
    rest = lowered
    for word in _OBVIOUS:
        rest = rest.replace(word, "")
    if rest != lowered and len(rest) < 6:
        return "Bu parola çok yaygın. Birkaç ilgisiz kelimeden oluşan bir parola deneyin."
    return None


def create_token(user_id: str, version: int = 0) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    claims = {
        "sub": user_id,
        "ver": version,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_ttl_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=_ALGORITHM)


def decode_token(token: str) -> tuple[str, int] | None:
    """The user id and session version of a valid token."""
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[_ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
    except jwt.PyJWTError:
        return None
    version = claims.get("ver", 0)
    return (claims["sub"], version) if isinstance(version, int) else None
