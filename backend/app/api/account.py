"""The signed-in person's own account: change the password, or delete everything."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete

from app.api.deps import CurrentUser, SessionDep, limit_login
from app.api.schemas import TokenResponse
from app.core.security import create_token, hash_password, verify_password, weak_password
from app.models import AuditLog, User
from app.services.orchestrator import has_open_trades, user_lock

router = APIRouter(prefix="/api/v1")


class PasswordChangeIn(BaseModel):
    current_password: SecretStr = Field(min_length=1, max_length=128)
    new_password: SecretStr = Field(min_length=10, max_length=128)


class AccountDeleteIn(BaseModel):
    password: SecretStr = Field(min_length=1, max_length=128)


def _check_password(user: User, password: SecretStr) -> None:
    if not verify_password(password.get_secret_value(), user.password_hash):
        # Not a 401: the session itself is fine, and the panel signs out on a 401.
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"code": "wrong_password", "message": "Mevcut parola hatalı."},
        )


@router.post(
    "/auth/password",
    response_model=TokenResponse,
    dependencies=[Depends(limit_login)],
)
async def change_password(
    body: PasswordChangeIn, session: SessionDep, user: CurrentUser
) -> TokenResponse:
    """Sets a new password and signs out every other session."""
    _check_password(user, body.current_password)
    new = body.new_password.get_secret_value()
    problem = weak_password(new, user.email)
    if problem:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, {"code": "weak_password", "message": problem}
        )
    user.password_hash = hash_password(new)
    user.token_version += 1
    await session.commit()
    return TokenResponse(access_token=create_token(user.id, user.token_version))


@router.post(
    "/auth/delete-account",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(limit_login)],
)
async def delete_account(
    body: AccountDeleteIn, session: SessionDep, user: CurrentUser
) -> None:
    """Removes the account with its keys, trades, alerts, channels and log entries."""
    _check_password(user, body.password)
    user_id = user.id
    async with user_lock(user_id):
        # Without the stored key nobody could manage these any more.
        if await has_open_trades(session, user_id):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {
                    "code": "open_trades",
                    "message": "Açık işleminiz ya da bekleyen emriniz var. Önce onları kapatın.",
                },
            )
        # Log rows outlive an account by default; here the person asked for them to go.
        await session.execute(delete(AuditLog).where(AuditLog.user_id == user_id))
        await session.execute(delete(User).where(User.id == user_id))
        await session.commit()
