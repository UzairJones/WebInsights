"""The phone's engine on a computer: the same files that go into the app, a stand-in for Android, and one for its web view."""
import json
import re
import shutil
import socket
import struct
import sys
import tempfile
import threading
from pathlib import Path

import pytest

ANDROID = Path(__file__).resolve().parents[1]

# As the build does it: the shared parts of the Windows app, and then the phone's own
ENGINE = Path(tempfile.mkdtemp(prefix="webinsights-phone-"))
shutil.copytree(ANDROID / "app" / "src" / "main" / "python", ENGINE, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
SHARED = re.findall(r'"([^"]+)"', re.search(r'into\("webinsights"\)\s+include\((.*?)\)', (ANDROID / "app" / "build.gradle.kts").read_text(encoding="utf-8")).group(1))
for name in SHARED:
    for file in (ANDROID.parent / "webinsights").glob(name):
        target = ENGINE / "webinsights" / file.relative_to(ANDROID.parent / "webinsights")
        assert not target.exists(), f"{name} is there twice"
        target.parent.mkdir(exist_ok=True)
        shutil.copy(file, target)
shutil.copy(ANDROID / "NOTICE", ENGINE / "notice.txt")
sys.path.insert(0, str(ENGINE))

AGENT = "Mozilla/5.0 (Linux; Android 10; Karoo One Build/QP1A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/91.0.4472.114 Mobile Safari/537.36"


def pytest_unconfigure():
    shutil.rmtree(ENGINE, ignore_errors=True)


class FakePhone:
    """Answers like Phone.kt, about a made-up phone, and remembers what it was asked to do."""

    def __init__(self):
        self.done, self.view = [], None

    def about(self):
        return json.dumps({"version": "1.0.0", "android": "10", "model": "Karoo One", "agent": AGENT, "screen": [360, 780]})

    def openBrowser(self, hidden):
        self.done.append(("open", hidden))
        return 4321 if self.view else 0

    def closeBrowser(self, process):
        self.done.append(("close", process))

    def shared(self):
        return ""

    def tell(self, line):
        self.done.append(("tell", line))

    def openLink(self, address):
        self.done.append(("link", address))
        return True

    def save(self, path, name, kind):
        self.done.append(("save", Path(path).read_text(encoding="utf-8-sig"), name, kind))
        return True


class FakeView:
    """A web view's developer tools: a few lines of HTTP, and then a WebSocket."""

    def __init__(self, answers=None):
        self.asked, self.pongs, self.answers, self.line = [], [], answers or {}, None

    def connect(self, process):
        near, far = socket.socketpair()
        near.settimeout(10)
        threading.Thread(target=self._serve, args=(far,), daemon=True).start()
        return near

    def _serve(self, line):
        head = b""
        while b"\r\n\r\n" not in head:
            head += line.recv(4096)
        path = head.split(b" ")[1].decode()
        if path.startswith("/json"):
            body = {"/json/version": {"Browser": "Chrome/91.0.4472.114", "User-Agent": AGENT}, "/json": [{"type": "other"}, {"type": "page", "webSocketDebuggerUrl": "ws://localhost/devtools/page/A1"}]}[path]
            data = json.dumps(body).encode()
            line.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(data) + data)
            return
        self.line = line
        line.sendall(b"HTTP/1.1 101 Switching Protocols\r\n\r\n")
        try:
            while True:
                kind, data = self._frame(line)
                if kind != 1:
                    self.pongs.append(data)
                    continue
                message = json.loads(data)
                self.asked.append(message)
                answer = self.answers.get(message["method"], {})
                if answer is not None:
                    self.say({"id": message["id"], **(answer if "error" in answer else {"result": answer})})
        except (OSError, ValueError):
            line.close()

    def _frame(self, line):
        def take(size):
            data = b""
            while len(data) < size:
                part = line.recv(size - len(data))
                if not part:
                    raise OSError("closed")
                data += part
            return data
        first, second = take(2)
        size = second & 127
        size = struct.unpack(">H", take(2))[0] if size == 126 else struct.unpack(">Q", take(8))[0] if size == 127 else size
        assert second & 128, "a client has to mask what it sends"
        mask = take(4)
        return first & 15, bytes(byte ^ mask[n % 4] for n, byte in enumerate(take(size)))

    def say(self, message, pieces=1):
        data = message if isinstance(message, bytes) else json.dumps(message).encode()
        step = -(-len(data) // pieces)
        for n in range(pieces):
            part = data[n * step:(n + 1) * step]
            head = bytes([(0x80 if n == pieces - 1 else 0) | (1 if n == 0 else 0)])
            self.line.sendall(head + (bytes([len(part)]) if len(part) < 126 else struct.pack(">BH", 126, len(part)) if len(part) < 65536 else struct.pack(">BQ", 127, len(part))) + part)


@pytest.fixture(scope="session")
def main(tmp_path_factory):
    import main
    main.start(FakePhone(), str(tmp_path_factory.mktemp("data") / "webinsights"))
    return main


@pytest.fixture
def phone(main, monkeypatch):
    from webinsights import api, devtools
    fake = FakePhone()
    monkeypatch.setattr(devtools, "phone", fake)
    monkeypatch.setattr(main.pages, "_phone", fake)
    monkeypatch.setattr(api.webbrowser, "open", fake.openLink)
    return fake
