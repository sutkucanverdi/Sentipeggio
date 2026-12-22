"""Request dependencies: database session, current user, rate limiting."""

import time
from collections import deque
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decode_token
from app.db.session import get_session
from app.models import User

_bearer = HTTPBearer(auto_error=False)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    claims = decode_token(credentials.credentials) if credentials else None
    user = await session.get(User, claims[0]) if claims else None
    if user is None or not user.is_active or user.token_version != claims[1]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authentication required")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


async def operator_user(user: CurrentUser) -> User:
    """Gate for actions that affect every user. An empty operator list denies everyone."""
    operators = get_settings().operator_email_set
    if user.email.lower() not in operators:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Bu işlem yalnızca yönetici hesaplarına açık. Sunucunun .env dosyasındaki "
            "OPERATOR_EMAILS ayarına hesabınızın e-posta adresini ekleyip sunucuyu yeniden "
            "başlatın.",
        )
    return user


OperatorUser = Annotated[User, Depends(operator_user)]


async def registration_open() -> None:
    if not get_settings().registration_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "registration is disabled on this server")


class SlidingWindowLimiter:
    """In-process limiter. Behind several API replicas, enforce limits at the proxy too."""

    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._next_sweep: float | None = None

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        self._sweep(now)
        hits = self._hits.get(key)
        if hits is None:
            hits = deque()
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        self._hits[key] = hits
        return True

    def full(self, key: str, now: float | None = None) -> bool:
        """Whether the key has used up its limit, without counting this look."""
        now = time.monotonic() if now is None else now
        recent = [hit for hit in self._hits.get(key, ()) if now - hit < self.window]
        return len(recent) >= self.limit

    def forget(self, key: str) -> None:
        self._hits.pop(key, None)

    def _sweep(self, now: float) -> None:
        """Drop clients with no hit left in the window, at most once per window."""
        if self._next_sweep is not None and now < self._next_sweep:
            return
        self._next_sweep = now + self.window
        for key in [key for key, hits in self._hits.items() if now - hits[-1] >= self.window]:
            del self._hits[key]

    def reset(self) -> None:
        self._hits.clear()
        self._next_sweep = None


login_limiter = SlidingWindowLimiter(limit=10)
# Wrong passwords per account, whatever address they come from.
failed_logins = SlidingWindowLimiter(limit=10, window_seconds=900)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def limit_login(request: Request) -> None:
    if not login_limiter.allow(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many attempts, slow down")
