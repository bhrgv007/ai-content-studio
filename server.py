"""Local development server mirroring Vercel routes (static public/ + /api/*)."""

from __future__ import annotations

import mimetypes
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from api.index import handler as ApiHandler

PUBLIC_DIR = Path(__file__).resolve().parent / "public"


class LocalHandler(ApiHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            super().do_GET()
            return

        rel = parsed.path.lstrip("/") or "index.html"
        target = (PUBLIC_DIR / rel).resolve()
        if not str(target).startswith(str(PUBLIC_DIR)) or not target.is_file():
            target = PUBLIC_DIR / "index.html"

        data = target.read_bytes()
        mime, _ = mimetypes.guess_type(str(target))
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    port = 8765
    srv = ThreadingHTTPServer(("127.0.0.1", port), LocalHandler)
    print(f"AI Content Studio running at http://127.0.0.1:{port}")
    srv.serve_forever()
