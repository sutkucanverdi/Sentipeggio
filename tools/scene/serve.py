"""Serves the scene renderer on this computer only, and stores what it renders.

    python tools/scene/serve.py OUTPUT_FOLDER

Then open http://127.0.0.1:8765/render.html?time=dawn&w=2560&samples=12&save=1
"""

import re
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIMIT = 64 * 1024 * 1024


class Handler(SimpleHTTPRequestHandler):
    out: Path

    def do_POST(self) -> None:
        name = re.fullmatch(r"/save/([a-z0-9_-]{1,40})", self.path)
        size = int(self.headers.get("Content-Length") or 0)
        # Only the renderer's own page may store files.
        if not name or not 0 < size <= LIMIT or self.headers.get("Origin") != "http://127.0.0.1:8765":
            self.send_error(400)
            return
        (self.out / f"{name[1]}.png").write_bytes(self.rfile.read(size))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    Handler.out = Path(sys.argv[1]).resolve()
    Handler.out.mkdir(parents=True, exist_ok=True)
    ThreadingHTTPServer(("127.0.0.1", 8765), partial(Handler, directory=str(HERE))).serve_forever()
