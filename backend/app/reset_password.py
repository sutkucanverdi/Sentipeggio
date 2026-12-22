"""Set a new password from the server: ``python -m app.reset_password you@example.com``.

There is no mail server, so nobody can be sent a reset link. Whoever runs the server can
run this instead. Every open session of the account is signed out.
"""

import asyncio
import getpass
import sys

from sqlalchemy import select

from app.core.security import hash_password, weak_password
from app.db.session import get_engine, get_session_factory
from app.models import User


async def reset(email: str, password: str) -> bool:
    async with get_session_factory()() as session:
        user = await session.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            return False
        user.password_hash = hash_password(password)
        user.token_version += 1
        await session.commit()
        return True


async def main() -> int:
    if len(sys.argv) != 2:
        print("Kullanım: python -m app.reset_password e-posta@adresiniz")
        return 2
    email = sys.argv[1]
    password = getpass.getpass("Yeni parola: ")
    problem = weak_password(password, email)
    if problem:
        print(problem)
        return 1
    if password != getpass.getpass("Yeni parola (tekrar): "):
        print("Parolalar aynı değil.")
        return 1
    try:
        done = await reset(email, password)
    finally:
        await get_engine().dispose()
    print("Parola değiştirildi." if done else "Bu e-postayla bir hesap yok.")
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
