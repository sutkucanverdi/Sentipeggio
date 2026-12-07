"""Testnet API on its own port and database: ``python -m app.run_testnet``.

Keeps the mock demo (port 8000) untouched. Values already set in the environment win.
"""

import asyncio
import os

os.environ.setdefault("EXECUTION_MODE", "testnet")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./sentipeggio_testnet.db")
os.environ.setdefault("RUN_INLINE_WORKER", "true")

import uvicorn  # noqa: E402

from app.seed_testnet import seed_testnet  # noqa: E402


def main() -> None:
    added = asyncio.run(seed_testnet())
    if added:
        print(f"testnet tokens added: {', '.join(added)}")
    port = int(os.environ.get("TESTNET_PORT", "8001"))
    uvicorn.run("app.main:app", host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
