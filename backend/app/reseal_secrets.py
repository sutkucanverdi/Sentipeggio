"""Re-encrypt every stored secret with the active master key: ``python -m app.reseal_secrets``.

Rotation steps:
1. Move the current ``MASTER_ENCRYPTION_KEY`` into ``MASTER_ENCRYPTION_KEYS_OLD``.
2. Put a fresh key in ``MASTER_ENCRYPTION_KEY``.
3. Run this command once per database. Afterwards the old key can be removed.

Nothing is decrypted to the screen; the command only reports counts. A ciphertext
that no configured key can open is reported and left untouched.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import SecretCipher, SecretDecryptionError, get_cipher
from app.db.session import get_session_factory
from app.dex.wallet import _context as wallet_context
from app.models import DexWalletConfig, NotificationChannel, UserExchangeKey
from app.services.notifications import channel_context
from app.services.orchestrator import key_context


@dataclass
class ResealReport:
    resealed: int = 0
    current: int = 0
    unreadable: list[str] = field(default_factory=list)


def _reseal(
    cipher: SecretCipher, row: object, column: str, context: str, report: ResealReport
) -> None:
    sealed = getattr(row, column)
    if sealed is None:
        return
    if not cipher.needs_rotation(sealed):
        report.current += 1
        return
    try:
        plaintext = cipher.decrypt(sealed, context)
    except SecretDecryptionError:
        report.unreadable.append(f"{type(row).__name__}:{row.id}:{column}")  # type: ignore[attr-defined]
        return
    setattr(row, column, cipher.encrypt(plaintext, context))
    report.resealed += 1


async def reseal_all(session: AsyncSession, cipher: SecretCipher) -> ResealReport:
    report = ResealReport()
    targets: list[tuple[type, Callable[[object], list[tuple[str, str]]]]] = [
        (
            UserExchangeKey,
            lambda k: [
                (col, key_context(k.user_id, k.exchange.value, fld))
                for col, fld in (
                    ("api_key_enc", "key"),
                    ("api_secret_enc", "secret"),
                    ("passphrase_enc", "passphrase"),
                )
            ],
        ),
        (
            DexWalletConfig,
            lambda w: [("private_key_enc", wallet_context(w.user_id, w.address))],
        ),
        (
            NotificationChannel,
            lambda c: [
                ("target_enc", channel_context(c.user_id, c.kind.value)),
                ("signing_secret_enc", channel_context(c.user_id, "webhook-secret")),
            ],
        ),
    ]
    for model, columns in targets:
        for row in (await session.scalars(select(model))).all():
            for column, context in columns(row):
                _reseal(cipher, row, column, context, report)
    await session.commit()
    return report


async def main() -> None:
    async with get_session_factory()() as session:
        report = await reseal_all(session, get_cipher())
    print(f"resealed: {report.resealed}, already current: {report.current}")
    if report.unreadable:
        print("could not decrypt (left untouched):")
        for item in report.unreadable:
            print("  ", item)
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
