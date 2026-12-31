"""The WebInsights window: python -m webinsights"""
from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlsplit

from webinsights import TITLE, winapi
from webinsights.store import Store, data_folder

WEB = Path(__file__).with_name("web")
ICON = Path(__file__).with_name("webinsights.ico")
WEBVIEW2 = "https://developer.microsoft.com/microsoft-edge/webview2/"
log = logging.getLogger("webinsights")


def tell(text: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x10 | 0x10000)     # MB_ICONERROR, MB_SETFOREGROUND


class OneInstance:
    """A second start shows the window that is already open."""

    def __init__(self, folder: Path):
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self._kernel32.CreateMutexW.restype = wintypes.HANDLE
        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._name = ("WebInsights-" + "".join(c if c.isalnum() else "_" for c in str(folder).lower()))[-200:]
        self.first = self._claim()

    def _claim(self) -> bool:
        self._handle = self._kernel32.CreateMutexW(None, False, self._name)
        if ctypes.get_last_error() != 183:      # ERROR_ALREADY_EXISTS
            return True
        self.release()
        return False

    def release(self) -> None:
        self._kernel32.CloseHandle(self._handle)

    def show_other(self, patience: float = 15) -> bool:
        """Without a window, the other one is still opening or closing. False once it has closed, so this one can open."""
        end = time.monotonic() + patience
        while time.monotonic() < end:
            window = winapi.find_window(TITLE)
            if window:
                winapi.user32.ShowWindow(wintypes.HWND(window), 9)      # SW_RESTORE
                winapi.user32.SetForegroundWindow(wintypes.HWND(window))
                return True
            if self._claim():
                return False
            time.sleep(0.2)
        return True


def stay_on_own_pages(window) -> None:
    """pywebview gives whatever page is in the window access to Api, so it may never show another site."""
    from System import Action

    view = window.native.browser.webview
    home = urlsplit(window.get_current_url() or "").netloc

    def starting(_, args):
        if urlsplit(str(args.Uri)).netloc != home:
            args.Cancel = True

    def new_window(_, args):
        args.Handled = True

    def attach():
        view.CoreWebView2.NavigationStarting += starting
        view.CoreWebView2.NewWindowRequested -= window.native.browser.on_new_window_request
        view.CoreWebView2.NewWindowRequested += new_window

    view.Invoke(Action(attach))


def main() -> int:
    folder = data_folder()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "webinsights.log", maxBytes=500_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    instance = OneInstance(folder)
    if not instance.first and instance.show_other():
        return 0
    try:
        return show(folder)
    except Exception as exc:
        log.exception("WebInsights stopped")
        hint = f"\n\nIt needs the Microsoft WebView2 runtime: {WEBVIEW2}" if "WebView" in repr(exc) else ""
        tell(f"WebInsights could not start: {exc}{hint}\n\nDetails are in {folder / 'webinsights.log'}")
        return 1


def show(folder: Path) -> int:
    import webview

    from webinsights.api import Api
    from webinsights.core import Core
    from webinsights.pages import Pages

    store = Store(folder / "history.db")
    core = Core(store, folder)
    api = Api(core)
    webview.settings["ALLOW_DOWNLOADS"] = False
    webview.settings["ALLOW_FILE_URLS"] = False
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    window = webview.create_window(TITLE, url=str(WEB / "index.html"), js_api=api, width=1240, height=800, min_size=(900, 600), background_color="#000000", text_select=True)
    api._window = window

    def ready():
        window.events.loaded.wait(30)
        try:
            stay_on_own_pages(window)
        except Exception:
            log.exception("could not lock the window to its own pages")
            window.destroy()

    core.start()
    try:
        webview.start(ready, private_mode=True, icon=str(ICON), server=Pages)
    finally:
        core.stop()
        store.close()
    return 0
