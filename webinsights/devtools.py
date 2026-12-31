"""Starts an installed browser with an empty profile of its own, and steers it through a private pipe.

A pipe, because a port could be used by any other program on this computer.
"""
from __future__ import annotations

import _winapi
import json
import logging
import msvcrt
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger("webinsights.devtools")

# Edge signs a new profile in with the Windows account by itself. Then a website could know who is visiting.
QUIET = "--disable-features=msImplicitSignin,msEdgeImplicitSignIn,msSingleSignOn"
# Edge blocks many trackers by itself. Then a website would look better than it is, and better than in Chrome.
SETTINGS = {"enhanced_tracking_prevention": {"enabled": False}}
START = ("--no-first-run", "--no-default-browser-check", "--no-startup-window", "--disable-sync", QUIET)


class Refused(Exception):
    """The browser didn't do what was asked. The message is its own."""


class Closed(Refused):
    """The browser is gone."""


class Browser:
    """on_event(session, method, params) is called on the reading thread, so it may post but never call."""

    def __init__(self, program: str, folder: Path, on_event: Callable[[str, str, dict], None], hidden: bool, extra: tuple[str, ...] = ()):
        self.folder, self.closed = folder, threading.Event()
        self._on_event, self._lock, self._number, self._waiting = on_event, threading.Lock(), 0, {}
        self._temporary = folder.with_name(folder.name + "-temporary")      # browsers leave unfinished downloads of their own there
        (folder / "Default").mkdir(parents=True, exist_ok=True)
        self._temporary.mkdir(exist_ok=True)
        (folder / "Default" / "Preferences").write_text(json.dumps(SETTINGS), encoding="utf-8")
        theirs_in, ours_out = _winapi.CreatePipe(None, 0)
        ours_in, theirs_out = _winapi.CreatePipe(None, 0)
        try:
            for handle in (theirs_in, theirs_out):
                os.set_handle_inheritable(handle, True)
            self.process = subprocess.Popen(
                [program, f"--user-data-dir={folder}", "--remote-debugging-pipe", f"--remote-debugging-io-pipes={theirs_in},{theirs_out}",
                 *START, *(("--headless=new", "--mute-audio", "--window-size=1366,900") if hidden else ()), *extra],
                startupinfo=subprocess.STARTUPINFO(lpAttributeList={"handle_list": [theirs_in, theirs_out]}), env=_environment(self._temporary),
                cwd=os.path.dirname(program), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            _winapi.CloseHandle(ours_out)
            _winapi.CloseHandle(ours_in)
            raise Refused(f"Windows could not start the browser: {exc.strerror or exc}") from exc
        finally:
            _winapi.CloseHandle(theirs_in)
            _winapi.CloseHandle(theirs_out)
        self._out = os.fdopen(msvcrt.open_osfhandle(ours_out, 0), "wb", 0)
        self._in = os.fdopen(msvcrt.open_osfhandle(ours_in, os.O_RDONLY), "rb", 0)
        threading.Thread(target=self._read, name="browser", daemon=True).start()

    def post(self, method: str, params: dict | None = None, session: str = "", then: Callable[[dict], None] | None = None) -> None:
        """Asks without waiting. The answer goes to then, as {"result": ...} or {"error": ...}."""
        with self._lock:
            self._number += 1
            message = {"id": self._number, "method": method, "params": params or {}, **({"sessionId": session} if session else {})}
            if then:
                self._waiting[self._number] = then
            try:
                self._out.write(json.dumps(message).encode() + b"\0")
            except (OSError, ValueError):
                self._waiting.pop(self._number, None)
                if then:
                    then({"error": {"message": "the browser is closed"}})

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

    def _read(self) -> None:
        kept: list[bytes] = []
        while True:
            try:
                part = self._in.read(1 << 18)
            except (OSError, ValueError):
                part = b""
            if not part:
                break
            while (end := part.find(b"\0")) >= 0:
                kept.append(part[:end])
                part = part[end + 1:]
                self._take(b"".join(kept))
                kept = []
            kept.append(part)
        self.closed.set()
        with self._lock:
            waiting, self._waiting = list(self._waiting.values()), {}
        for then in waiting:
            then({"error": {"message": "the browser is closed"}})
        self._handle("", "closed", {})

    def _take(self, line: bytes) -> None:
        try:
            message = json.loads(line)
        except ValueError:
            return log.warning("the browser sent something unreadable")
        if "id" in message:
            with self._lock:
                then = self._waiting.pop(message["id"], None)
            if then:
                then(message)
        else:
            self._handle(message.get("sessionId", ""), message.get("method", ""), message.get("params", {}))

    def _handle(self, session: str, method: str, params: dict) -> None:
        try:
            self._on_event(session, method, params)
        except Exception:       # one odd event may not stop the rest
            log.exception("could not handle %s", method)

    def close(self, patience: float = 8) -> None:
        """Closes the browser and deletes everything it saved. What is still in use is deleted at the next start."""
        self.post("Browser.close")
        try:
            self.process.wait(patience)
        except subprocess.TimeoutExpired:
            self.process.kill()
        for pipe in (self._out, self._in):
            try:
                pipe.close()
            except OSError:
                pass
        end = time.monotonic() + 3
        for folder in (self.folder, self._temporary):
            while not delete(folder) and time.monotonic() < end:
                time.sleep(0.1)


def _environment(temporary: Path) -> dict[str, str]:
    """Without what the packaged app and its own window need, and with another folder for temporary files."""
    kept = {name: value for name, value in os.environ.items() if not name.upper().startswith(("_PYI", "_MEI", "WEBVIEW2_", "WEBINSIGHTS_"))}
    return {**kept, "TEMP": str(temporary), "TMP": str(temporary)}


def delete(folder: Path) -> bool:
    """Everything or nothing: Windows doesn't let a folder be renamed while a browser has files open in it."""
    old = folder.with_name(folder.name + "-old")
    try:
        folder.rename(old)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    shutil.rmtree(old, ignore_errors=True)
    return True
