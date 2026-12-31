"""Hands the window its own pages, and nothing else.

Whatever page is in the window can use Api, so nobody may be able to take this server's place. pywebview's own server
shares its port with any program that asks; this one takes the port for itself before its address is known.
"""
from __future__ import annotations

import os
import socket
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import ThreadingTCPServer

KINDS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png", ".txt": "text/plain; charset=utf-8"}


class _Server(ThreadingTCPServer):
    daemon_threads = True

    def server_bind(self) -> None:
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Pages:
    """Takes the place of webview.http.BottleServer."""
    running = is_running = True
    js_api_endpoint = None      # the window has its own way to call Api

    def __init__(self, folder: Path):
        self.common_path = str(folder)
        files = {f"/{path.name}": (KINDS[path.suffix], path.read_bytes()) for path in folder.iterdir() if path.suffix in KINDS}

        class Answer(BaseHTTPRequestHandler):
            timeout = 30

            def do_GET(self) -> None:
                # A website can point its own name at this computer; then the browser sends that name along
                known = files.get(self.path) if self.headers.get("Host") == own_name else None
                kind, content = known or (KINDS[".txt"], b"Not found")
                self.send_response(200 if known else 404)
                for name, value in (("Content-Type", kind), ("Content-Length", str(len(content))), ("Cache-Control", "no-store"),
                                    ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
                                    ("Cross-Origin-Resource-Policy", "same-origin")):
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *_) -> None:
                pass

        self._server = _Server(("127.0.0.1", 0), Answer)
        self.port = self._server.server_address[1]
        own_name = f"127.0.0.1:{self.port}"
        self.address = f"http://{own_name}/"
        threading.Thread(target=self._server.serve_forever, name="pages", daemon=True).start()

    @classmethod
    def start_server(cls, urls: list[str], http_port: int | None = None, **_) -> tuple[str, str, "Pages"]:
        """How pywebview starts it. The port is always one that Windows picks."""
        pages = cls(Path(os.path.dirname(urls[0])))
        return pages.address, pages.common_path, pages

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
