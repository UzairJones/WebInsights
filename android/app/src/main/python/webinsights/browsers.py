"""The phone's version of browsers.py. Android keeps every app's files to itself, so what other browsers keep can't be read here.
The only browser is the web view, which comes with Android and opens the websites that are checked."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Browser:
    id: str
    name: str
    program: str
    checks: bool = True
    open: bool = False
    profiles: list = field(default_factory=list)
    extra: tuple[str, ...] = ()


class StillOpen(Exception):
    """Never happens here."""


def installed() -> list[Browser]:
    return [Browser("webview", "web view", "webview")]
