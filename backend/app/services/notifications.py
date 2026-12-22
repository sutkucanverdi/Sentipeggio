"""Outbound alerts: HMAC-signed webhooks and Telegram messages."""

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import socket
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import SecretCipher, SecretDecryptionError
from app.models import NotificationChannel
from app.models.enums import NotificationKind

logger = logging.getLogger(__name__)


class UnsafeUrlError(ValueError):
    pass


async def _resolve(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    resolved = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [sockaddr[0] for *_rest, sockaddr in resolved]


async def resolve_public_address(url: str, require_https: bool = True) -> str:
    """Resolve the host once and return an address that is safe to connect to."""
    allowed = {"https"} if require_https else {"https", "http"}
    try:
        parsed = urlparse(url)
        host, port = parsed.hostname, parsed.port
    except ValueError as exc:
        raise UnsafeUrlError("URL must be an absolute https address") from exc
    if parsed.scheme not in allowed or not host:
        raise UnsafeUrlError("URL must be an absolute https address")
    try:
        addresses = await _resolve(host, port or 443)
    except OSError as exc:
        raise UnsafeUrlError("host could not be resolved") from exc
    if not addresses:
        raise UnsafeUrlError("host could not be resolved")
    for address in addresses:
        if not ipaddress.ip_address(address).is_global:
            raise UnsafeUrlError("URL points to a private or reserved address")
    return addresses[0]


async def validate_public_url(url: str, require_https: bool = True) -> str:
    """Refuse URLs that would make the server call into its own network (SSRF)."""
    await resolve_public_address(url, require_https)
    return url


@dataclass(frozen=True, slots=True)
class PinnedRequest:
    """A request aimed at an already vetted address, still presented as the original host."""

    url: httpx.URL
    headers: dict[str, str]
    extensions: dict[str, str]


async def pin_public_url(url: str) -> PinnedRequest:
    """Vet the URL and pin the connection to the vetted address.

    Letting the HTTP client resolve the name again would allow a DNS answer that changed
    after the check (rebinding) to point the request at an internal address. TLS still
    verifies the certificate against the original host name.
    """
    address = await resolve_public_address(url)
    try:
        original = httpx.URL(url)
        pinned = original.copy_with(host=address)
    except httpx.InvalidURL as exc:
        raise UnsafeUrlError("URL must be an absolute https address") from exc
    return PinnedRequest(
        url=pinned,
        headers={"host": original.netloc.decode("ascii")},
        extensions={"sni_hostname": original.host},
    )


def channel_context(user_id: str, kind: str) -> str:
    return f"notify:{user_id}:{kind}"


def seal_channel_target(cipher: SecretCipher, user_id: str, kind: str, value: str) -> str:
    return cipher.encrypt(value, channel_context(user_id, kind))


def sign_payload(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class Notifier:
    def __init__(
        self, cipher: SecretCipher, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.cipher = cipher
        self._client = httpx.AsyncClient(timeout=8, transport=transport, follow_redirects=False)

    async def notify_user(
        self,
        session: AsyncSession,
        user_id: str,
        event: str,
        message: str,
        data: dict | None = None,
    ) -> int:
        """Deliver to every active channel. An alert failure never affects trading."""
        rows = await session.execute(
            select(NotificationChannel).where(
                NotificationChannel.user_id == user_id, NotificationChannel.is_active.is_(True)
            )
        )
        delivered = 0
        for channel in rows.scalars().all():
            try:
                await self._deliver(channel, event, message, data or {})
                delivered += 1
            except (httpx.HTTPError, SecretDecryptionError, UnsafeUrlError) as exc:
                logger.warning("notification channel %s failed: %s", channel.id, type(exc).__name__)
        return delivered

    async def _deliver(
        self, channel: NotificationChannel, event: str, message: str, data: dict
    ) -> None:
        target = self.cipher.decrypt(
            channel.target_enc, channel_context(channel.user_id, channel.kind.value)
        )
        if channel.kind is NotificationKind.TELEGRAM:
            await self._telegram(target, f"Sentipeggio · {message}")
        else:
            await self._webhook(channel, target, event, message, data)

    async def _telegram(self, chat_id: str, text: str) -> None:
        token = get_settings().telegram_bot_token
        if not token:
            raise httpx.TransportError("telegram bot token is not configured")
        # The token is part of the URL path, and httpx puts the URL into its error
        # messages, so failures are re-raised without the original exception attached.
        try:
            response = await self._client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": text[:4000]},
            )
        except httpx.HTTPError as exc:
            raise httpx.HTTPError(f"telegram request failed: {type(exc).__name__}") from None
        if not response.is_success:
            raise httpx.HTTPError(f"telegram request failed: HTTP {response.status_code}")

    async def _webhook(
        self, channel: NotificationChannel, url: str, event: str, message: str, data: dict
    ) -> None:
        # Resolved again at send time, in case DNS changed after registration, and the
        # request goes to exactly the address that passed the check.
        target = await pin_public_url(url)
        body = json.dumps(
            {
                "event": event,
                "message": message,
                "data": data,
                "sent_at": datetime.now(UTC).isoformat(),
            },
            default=str,
        ).encode()
        headers = {"content-type": "application/json", **target.headers}
        if channel.signing_secret_enc:
            secret = self.cipher.decrypt(
                channel.signing_secret_enc,
                channel_context(channel.user_id, "webhook-secret"),
            )
            headers["x-sentipeggio-signature"] = sign_payload(secret, body)
        response = await self._client.post(
            target.url, content=body, headers=headers, extensions=target.extensions
        )
        response.raise_for_status()
