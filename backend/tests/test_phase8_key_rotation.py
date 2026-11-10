"""Master-key rotation: stored secrets move to the new key and stay readable."""

import base64

from sqlalchemy import select

from app.core.crypto import SecretCipher
from app.dex.wallet import WalletSigner, generate_wallet, seal_private_key
from app.models import DexWalletConfig, NotificationChannel, User, UserExchangeKey
from app.models.enums import Exchange, NotificationKind
from app.reseal_secrets import reseal_all
from app.services.notifications import channel_context, seal_channel_target
from app.services.orchestrator import open_credentials, seal_credentials
from app.trading.cex_executor import ExchangeCredentials

OLD = base64.b64encode(b"o" * 32).decode()
NEW = base64.b64encode(b"n" * 32).decode()
CREDS = ExchangeCredentials("api-key-123", "api-secret-456", "pass-789")


async def _seed(session, cipher: SecretCipher) -> str:
    user = User(email="rotate@example.com", password_hash="x")
    session.add(user)
    await session.flush()
    session.add(
        UserExchangeKey(
            user_id=user.id,
            exchange=Exchange.OKX,
            **seal_credentials(cipher, user.id, Exchange.OKX, CREDS),
            key_fingerprint="f" * 16,
            key_preview="api-…-123",
        )
    )
    address, private_key = generate_wallet()
    _, sealed = seal_private_key(cipher, user.id, private_key)
    session.add(
        DexWalletConfig(
            user_id=user.id,
            chain_id=11155111,
            address=address,
            private_key_enc=sealed,
            router_address="0x" + "1" * 40,
        )
    )
    session.add(
        NotificationChannel(
            user_id=user.id,
            kind=NotificationKind.WEBHOOK,
            label="hook",
            target_enc=seal_channel_target(cipher, user.id, "webhook", "https://example.com/h"),
            signing_secret_enc=cipher.encrypt("whsec", channel_context(user.id, "webhook-secret")),
        )
    )
    await session.commit()
    return user.id


async def test_reseal_moves_every_secret_to_the_new_key(session):
    user_id = await _seed(session, SecretCipher(OLD))
    rotated = SecretCipher(NEW, (OLD,))

    report = await reseal_all(session, rotated)
    assert report.resealed == 6 and report.current == 0 and not report.unreadable

    # The new key alone now opens everything.
    only_new = SecretCipher(NEW)
    key = await session.scalar(select(UserExchangeKey))
    assert open_credentials(only_new, key) == CREDS
    wallet = await session.scalar(select(DexWalletConfig))
    assert WalletSigner.from_sealed(only_new, user_id, wallet.address, wallet.private_key_enc)
    channel = await session.scalar(select(NotificationChannel))
    assert only_new.decrypt(channel.target_enc, channel_context(user_id, "webhook")) == (
        "https://example.com/h"
    )

    again = await reseal_all(session, rotated)
    assert again.resealed == 0 and again.current == 6


async def test_unreadable_secrets_are_reported_and_left_alone(session):
    await _seed(session, SecretCipher(OLD))
    before = (await session.scalar(select(UserExchangeKey))).api_key_enc

    report = await reseal_all(session, SecretCipher(NEW))  # old key not supplied
    assert report.resealed == 0 and len(report.unreadable) == 6
    assert (await session.scalar(select(UserExchangeKey))).api_key_enc == before


async def test_demo_seed_repairs_a_key_sealed_with_a_lost_master_key(session):
    from app.core.crypto import get_cipher
    from app.seed import DEMO_CREDENTIALS, seed

    assert await seed(session) is True
    key = await session.scalar(select(UserExchangeKey))
    # Simulate an .env recreated with a different master key.
    for column, value in seal_credentials(
        SecretCipher(OLD), key.user_id, key.exchange, DEMO_CREDENTIALS
    ).items():
        setattr(key, column, value)
    await session.commit()

    assert await seed(session) is False
    key = await session.scalar(select(UserExchangeKey))
    assert open_credentials(get_cipher(), key) == DEMO_CREDENTIALS
