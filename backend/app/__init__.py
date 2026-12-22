"""Sentipeggio backend."""

import sys

__version__ = "0.1.0"

# ccxt parses exchange answers with orjson when it finds it. Every orjson release so far has
# unfixed memory errors (PYSEC-2026-4403 to 4406), so ccxt is made to use the standard parser,
# also where the package is still installed. Drop this once a fixed release is out.
sys.modules.setdefault("orjson", None)  # type: ignore[arg-type]
