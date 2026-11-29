"""Tiny HTTP server for the fixture sites (see fixtures/README.md)."""

from __future__ import annotations

import gzip
import mimetypes
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

SITES = Path(__file__).parent / "fixtures" / "sites"
TEXT_TYPES = (".html", ".txt", ".xml", ".json", ".js")


class FixtureSite:
    def __init__(self, name: str) -> None:
        self.root = SITES / name
        self.requests: list[str] = []
        self.base = ""

    def handler(self) -> type[BaseHTTPRequestHandler]:
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:  # quiet
                pass

            def do_GET(self) -> None:
                path = unquote(urlparse(self.path).path)
                site.requests.append(path)
                target = (site.root / path.lstrip("/")).resolve()
                if site.root.resolve() not in target.parents and target != site.root.resolve():
                    return self._send(404, b"not found", "text/plain")
                if target.is_dir():
                    if not path.endswith("/"):
                        self.send_response(301)
                        self.send_header("Location", path + "/")
                        self.end_headers()
                        return None
                    target = target / "index.html"
                gzip_it = False
                if (
                    not target.exists()
                    and target.suffix == ".gz"
                    and target.with_suffix("").exists()
                ):
                    target, gzip_it = target.with_suffix(""), True
                if not target.is_file():
                    return self._send(404, b"<h1>Not found</h1>", "text/html")
                body = target.read_bytes()
                if target.suffix in TEXT_TYPES:
                    body = body.replace(b"__BASE__", site.base.encode())
                ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                if target.suffix == ".html":
                    ctype = "text/html; charset=utf-8"
                if gzip_it:
                    body, ctype = gzip.compress(body), "application/gzip"
                return self._send(200, body, ctype)

            def _send(self, code: int, body: bytes, ctype: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        return Handler


@contextmanager
def serve(name: str) -> Iterator[FixtureSite]:
    site = FixtureSite(name)
    server = ThreadingHTTPServer(("127.0.0.1", 0), site.handler())
    site.base = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield site
    finally:
        server.shutdown()
        server.server_close()
