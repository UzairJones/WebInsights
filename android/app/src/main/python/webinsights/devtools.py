"""The phone's version of devtools.py: makes the web view of Android look like the browser that the Windows app starts.

Websites are opened in a process of their own (CheckActivity), with a web view that kept nothing from before. It is steered through a
socket that Android only opens for this app. A web view knows fewer commands than a whole browser, and an old one fewer still, so
those about windows, profiles and newer names are answered or translated here. The rest of the engine doesn't notice.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import queue
import secrets
import socket
import struct
import threading
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

log = logging.getLogger("webinsights.devtools")

phone = None            # Phone.kt, or a stand-in for it in a test. Put here by main.start
PAGE = "page"           # the one tab there is
PEER = 17               # SO_PEERCRED: who is on the other end of a socket
LARGEST = 64 * 1024 * 1024


class Refused(Exception):
    """The browser didn't do what was asked. The message is its own."""


class Closed(Refused):
    """The browser is gone."""


class Browser:
    """on_event(session, method, params) is called on the reading thread, so it may post but never call."""

    def __init__(self, program: str, folder: Path, on_event: Callable[[str, str, dict], None], hidden: bool, extra: tuple[str, ...] = ()):
        self.closed = threading.Event()
        self._on_event, self._hidden = on_event, hidden
        self._lock, self._number, self._waiting = threading.Lock(), 0, {}
        self._address, self._frame, self._agent = "", "", {}
        self._socket: Socket | None = None
        self._process = process = phone.openBrowser(hidden)
        if not process:
            raise Refused("the web view didn't open")
        try:
            self._about = json.loads(_get(process, "/json/version"))
            pages = [target for target in json.loads(_get(process, "/json")) if target.get("type") == "page"]
            if not pages:
                raise Refused("the web view has no page")
            self._socket = Socket(process, urlsplit(pages[0]["webSocketDebuggerUrl"]).path)
        except (OSError, ValueError, KeyError) as exc:
            phone.closeBrowser(process)
            raise Refused(f"the web view can't be watched: {exc}") from exc
        except Refused:
            phone.closeBrowser(process)
            raise
        threading.Thread(target=self._read, name="browser", daemon=True).start()

    # ------------------------------------------------------------ asking

    def post(self, method: str, params: dict | None = None, session: str = "", then: Callable[[dict], None] | None = None) -> None:
        """Asks without waiting. The answer goes to then, as {"result": ...} or {"error": ...}."""
        then, params = then or (lambda _: None), params or {}
        if not session:
            return self._whole(method, params, then)
        if method == "Emulation.setUserAgentOverride":
            params = self._agent
        elif method == "Page.addScriptToEvaluateOnNewDocument":
            params = {**params, "source": LIKE_CHROME + params["source"]}
        elif method == "Storage.getStorageKeyForFrame":         # web views before version 101 go by the address instead
            return self._send(method, params, session, lambda answer: then(answer if "result" in answer else {"result": {"storageKey": f"address {self._address}"}}))
        elif method == "DOMStorage.getDOMStorageItems" and params["storageId"].get("storageKey", "").startswith("address "):
            params = {"storageId": {"securityOrigin": params["storageId"]["storageKey"].split(" ", 1)[1], "isLocalStorage": params["storageId"]["isLocalStorage"]}}
        self._send(method, params, session, then)

    def call(self, method: str, params: dict | None = None, session: str = "", timeout: float = 20, stop: threading.Event | None = None) -> dict:
        answer: queue.Queue = queue.Queue()
        self.post(method, params, session, answer.put)
        message, end = None, time.monotonic() + timeout
        while message is None:
            try:
                message = answer.get(timeout=0.2 if stop else timeout)
            except queue.Empty:
                if time.monotonic() >= end or (stop and stop.is_set()):
                    raise Refused(f"{method}: no answer") from None
        if "error" in message:
            raise (Closed if self.closed.is_set() else Refused)(f"{method}: {message['error'].get('message', '')}")
        return message.get("result", {})

    def _whole(self, method: str, params: dict, then: Callable[[dict], None]) -> None:
        """What is meant for the browser as a whole. There is one tab, and it starts empty, so most of it is already so."""
        if method == "Browser.getVersion":
            self._agent = agent_of(self._about.get("User-Agent", ""), json.loads(phone.about()))
            then({"result": {"product": self._about.get("Browser", ""), "userAgent": self._agent["userAgent"]}})
        elif method == "Target.createBrowserContext":
            then({"result": {"browserContextId": PAGE}})
        elif method == "Target.createTarget":
            def found(answer: dict) -> None:
                if "error" in answer:
                    return then(answer)
                self._frame = answer["result"]["frameTree"]["frame"]["id"]
                self._handle("", "Target.attachedToTarget", {"sessionId": PAGE, "targetInfo": {"type": "page", "targetId": self._frame, "browserContextId": PAGE}})
                then({"result": {"targetId": self._frame}})
            self._send("Page.getFrameTree", {}, PAGE, found)
        elif method == "Storage.getCookies":
            self._send("Network.getAllCookies", {}, PAGE, then)
        elif method in ("Target.disposeBrowserContext", "Browser.close"):
            then({"result": {}})
            self.close()
        else:
            then({"result": {}})

    def _send(self, method: str, params: dict, session: str, then: Callable[[dict], None]) -> None:
        with self._lock:
            self._number += 1
            number = self._number
            self._waiting[number] = then
            message = {"id": number, "method": method, "params": params, **({"sessionId": session} if session != PAGE else {})}
            try:
                if self.closed.is_set():
                    raise OSError("closed")
                self._socket.send(json.dumps(message))
                return
            except OSError:
                self._waiting.pop(number, None)
        then({"error": {"message": "the browser is closed"}})

    # ------------------------------------------------------------ what comes back

    def _read(self) -> None:
        try:
            while (text := self._socket.receive()) is not None:
                self._take(text)
        except (OSError, ValueError) as exc:
            log.info("the web view hung up: %s", exc)
        self.closed.set()
        self._socket.close()
        with self._lock:
            waiting, self._waiting = list(self._waiting.values()), {}
        for then in waiting:
            then({"error": {"message": "the browser is closed"}})
        self._handle("", "closed", {})

    def _take(self, text: str) -> None:
        try:
            message = json.loads(text)
        except ValueError:
            return log.warning("the web view sent something unreadable")
        if "id" in message:
            with self._lock:
                then = self._waiting.pop(message["id"], None)
            if then:
                then(message)
            return
        session, method, params = message.get("sessionId", PAGE), message.get("method", ""), message.get("params", {})
        if method == "Page.frameNavigated" and session == PAGE and not params["frame"].get("parentId"):
            parts = urlsplit(params["frame"].get("url", ""))
            self._address = f"{parts.scheme}://{parts.netloc}"
        for name, details in _cookies_of(method, params):
            self._handle(session, name, details)
        self._handle(session, method, params)

    def _handle(self, session: str, method: str, params: dict) -> None:
        try:
            self._on_event(session, method, params)
        except Exception:       # one odd event may not stop the rest
            log.exception("could not handle %s", method)

    def close(self, patience: float = 8) -> None:
        """Closes the web view. Its process ends, and the app deletes everything it kept."""
        if self._socket:
            self._socket.close()
        self.closed.set()
        phone.closeBrowser(self._process)


# Chrome on a phone has these, and a web view doesn't. Without them, a website that asks to send notifications would seem not to, and
# a script that wants the voices would stop there. The answers are those of a visitor who says no.
LIKE_CHROME = """(() => {
  const add = (name, value) => Object.defineProperty(self, name, { value, writable: true, enumerable: false, configurable: true });
  if (!self.document) return;
  if (!self.Notification) add("Notification", class Notification extends EventTarget {
    constructor() { super(); throw new TypeError("Failed to construct 'Notification': Illegal constructor. Use ServiceWorkerRegistration.showNotification() instead."); }
    static get permission() { return "default"; }
    static get maxActions() { return 2; }
    static requestPermission(done) { const no = Promise.resolve("denied"); if (typeof done === "function") no.then(done); return no; }
  });
  if (!self.speechSynthesis) {
    add("SpeechSynthesis", class SpeechSynthesis extends EventTarget { getVoices() { return []; } speak() {} cancel() {} pause() {} resume() {} get speaking() { return false; } get pending() { return false; } get paused() { return false; } });
    add("speechSynthesis", new self.SpeechSynthesis());
  }
})();
"""


def _cookies_of(method: str, params: dict):
    """Web views before version 77 tell about cookies together with the answer. Newer ones do that in an event of its own."""
    answer = params.get("response") if method == "Network.responseReceived" else params.get("redirectResponse") if method == "Network.requestWillBeSent" else None
    for name, value in ((answer or {}).get("headers") or {}).items():
        if name.lower() == "set-cookie":
            yield "Network.responseReceivedExtraInfo", {"requestId": params["requestId"], "headers": {name: value}}
    for name, value in ((answer or {}).get("requestHeaders") or {}).items():
        if name.lower() == "cookie":
            names = [part.split("=")[0].strip() for part in value.split(";")]
            yield "Network.requestWillBeSentExtraInfo", {"requestId": params["requestId"], "associatedCookies": [{"cookie": {"name": part}} for part in names if part]}


def agent_of(agent: str, about: dict) -> dict:
    """A web view calls itself one. Many websites then show something else than a visitor gets, so it says what Chrome on this phone would say."""
    version = agent.split("Chrome/")[-1].split(" ")[0] if "Chrome/" in agent else "0"
    major = version.split(".")[0]
    brands = [("Chromium", major, version), ("Google Chrome", major, version), ("Not.A/Brand", "24", "24.0.0.0")]
    return {"userAgent": agent.replace("; wv)", ")").replace(" Version/4.0", ""), "platform": "Linux armv81", "userAgentMetadata": {
        "brands": [{"brand": b, "version": short} for b, short, _ in brands], "fullVersionList": [{"brand": b, "version": full} for b, _, full in brands], "fullVersion": version,
        "platform": "Android", "platformVersion": about["android"], "architecture": "", "model": about["model"], "mobile": True, "bitness": "", "wow64": False}}


def delete(folder: Path) -> bool:
    """Nothing to delete here: Android keeps what the web view saved, and CheckActivity deletes it."""
    return True


# ---------------------------------------------------------------- the connection

def _connect(process: int) -> socket.socket:
    """A name like this one can be taken by any app, so it is checked who answers."""
    line = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    line.settimeout(10)
    try:
        line.connect(f"\0webview_devtools_remote_{process}")
        owner, user, _ = struct.unpack("3i", line.getsockopt(socket.SOL_SOCKET, PEER, 12))
        if owner != process or user != os.getuid():
            raise OSError("another app answered")
    except BaseException:
        line.close()
        raise
    return line


def _get(process: int, path: str) -> bytes:
    with _connect(process) as line:
        line.sendall(f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
        head, rest = _head(line)
        length = next((int(value) for name, _, value in (row.partition(":") for row in head.split("\r\n")) if name.lower() == "content-length"), 0)
        while len(rest) < min(length, LARGEST):
            part = line.recv(65536)
            if not part:
                raise OSError("the answer was cut off")
            rest += part
        return rest


def _head(line: socket.socket) -> tuple[str, bytes]:
    data = b""
    while b"\r\n\r\n" not in data:
        part = line.recv(4096)
        if not part or len(data) > 65536:
            raise OSError("no answer")
        data += part
    head, _, rest = data.partition(b"\r\n\r\n")
    return head.decode("latin-1"), rest


class Socket:
    """As much of a WebSocket (RFC 6455) as this needs: text both ways."""

    def __init__(self, process: int, path: str):
        self._line, self._sending = _connect(process), threading.Lock()
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        self._line.sendall(f"GET {path} HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        head, rest = _head(self._line)
        self._rest = bytearray(rest)
        if " 101 " not in head.split("\r\n")[0]:
            self.close()
            raise OSError(head.split("\r\n")[0])
        self._line.settimeout(None)

    def send(self, text: str) -> None:
        self._write(1, text.encode())

    def _write(self, kind: int, data: bytes) -> None:
        size, mask = len(data), secrets.token_bytes(4)
        head = bytes([0x80 | kind]) + (bytes([0x80 | size]) if size < 126 else struct.pack(">BH", 0xFE, size) if size < 65536 else struct.pack(">BQ", 0xFF, size))
        hidden = (int.from_bytes(data, "big") ^ int.from_bytes((mask * (size // 4 + 1))[:size], "big")).to_bytes(size, "big")
        with self._sending:
            self._line.sendall(head + mask + hidden)

    def _take(self, size: int) -> bytes:
        while len(self._rest) < size:
            part = self._line.recv(max(65536, size - len(self._rest)))
            if not part:
                raise OSError("closed")
            self._rest += part
        found = bytes(self._rest[:size])
        del self._rest[:size]
        return found

    def receive(self) -> str | None:
        """The next whole message, or None when the other side is done."""
        kept: list[bytes] = []
        while True:
            first, second = self._take(2)
            kind, size = first & 15, second & 127
            size = struct.unpack(">H", self._take(2))[0] if size == 126 else struct.unpack(">Q", self._take(8))[0] if size == 127 else size
            if size > LARGEST or second & 128:
                raise OSError("not a message")
            data = self._take(size)
            if kind == 8:
                return None
            if kind == 9:
                self._write(10, data)
            elif kind in (0, 1, 2):
                kept.append(data)
                if sum(map(len, kept)) > LARGEST:
                    raise OSError("too long")
                if first & 128:
                    return b"".join(kept).decode("utf-8", "replace")

    def close(self) -> None:
        try:
            self._line.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._line.close()
