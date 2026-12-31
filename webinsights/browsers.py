"""Which browsers are installed, who uses them, and how to get at cookies that an open browser keeps to itself."""
from __future__ import annotations

import configparser
import logging
import os
import re
import subprocess
import winreg
from dataclasses import dataclass, field
from pathlib import Path

from webinsights import chromium, firefox, winapi
from webinsights.kept import Reading

log = logging.getLogger("webinsights.browsers")

LOCAL, ROAMING = "LOCALAPPDATA", "APPDATA"


@dataclass(frozen=True)
class Kind:
    name: str
    program: str            # under one of the program folders
    base: str               # LOCALAPPDATA or APPDATA
    folder: str
    checks: bool = False    # whether websites can be checked with it. Others block things by themselves, which would hide them.


KINDS = {
    "chrome": Kind("Google Chrome", r"Google\Chrome\Application\chrome.exe", LOCAL, r"Google\Chrome\User Data", True),
    "edge": Kind("Microsoft Edge", r"Microsoft\Edge\Application\msedge.exe", LOCAL, r"Microsoft\Edge\User Data", True),
    "firefox": Kind("Firefox", r"Mozilla Firefox\firefox.exe", ROAMING, r"Mozilla\Firefox"),
    "brave": Kind("Brave", r"BraveSoftware\Brave-Browser\Application\brave.exe", LOCAL, r"BraveSoftware\Brave-Browser\User Data"),
    "opera": Kind("Opera", r"Programs\Opera\opera.exe", ROAMING, r"Opera Software\Opera Stable"),
    "operagx": Kind("Opera GX", r"Programs\Opera GX\opera.exe", ROAMING, r"Opera Software\Opera GX Stable"),
    "vivaldi": Kind("Vivaldi", r"Vivaldi\Application\vivaldi.exe", LOCAL, r"Vivaldi\User Data"),
    "chromium": Kind("Chromium", r"Chromium\Application\chrome.exe", LOCAL, r"Chromium\User Data"),
}


@dataclass
class Profile:
    key: str            # chrome/Default
    name: str
    folder: Path
    cache: Path


@dataclass
class Browser:
    id: str
    name: str
    program: str        # "" when only its data was found
    folder: Path
    version: str = ""
    checks: bool = False
    profiles: list[Profile] = field(default_factory=list)
    extra: tuple[str, ...] = ()     # what else to start it with

    @property
    def lock(self) -> Path:
        """A file that is there, and in use, as long as the browser runs."""
        return self.folder / "lockfile"

    @property
    def open(self) -> bool:
        if self.id == "firefox":
            return any(winapi.in_use(profile.folder / "parent.lock", written=True) for profile in self.profiles)
        return winapi.in_use(self.lock, written=True)


def _program(kind: Kind) -> str:
    """Where a browser is installed: for everyone, or only for this user."""
    name = kind.program.rsplit("\\", 1)[1]
    if name not in ("chrome.exe", "opera.exe"):         # several browsers use these names
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                path = winreg.QueryValue(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}").strip('"')
                if os.path.isfile(path):
                    return path
            except OSError:
                pass
    for base in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA"):
        path = os.path.join(os.environ.get(base) or "-", kind.program)
        if os.path.isfile(path):
            return path
    return ""


def _profiles(id_: str, folder: Path) -> list[Profile]:
    if id_ == "firefox":
        return _firefox_profiles(folder)
    found = []
    places = [folder, *sorted(folder.glob("*"), key=lambda p: (p.name != "Default", len(p.name), p.name))] if folder.is_dir() else []
    for place in places:
        if place.name in ("System Profile", "Guest Profile") or not (place / "Preferences").is_file():
            continue
        try:
            name = str(chromium.settings(place).get("profile", {}).get("name", ""))[:60]
        except (OSError, ValueError, AttributeError):
            name = ""
        inside = place / "Cache" / "Cache_Data"
        if id_.startswith("opera"):
            inside = Path(os.environ.get(LOCAL, "")) / "Opera Software" / place.relative_to(folder.parent) / "Cache" / "Cache_Data"
        found.append(Profile(f"{id_}/{place.name}", name or place.name, place, inside))
    return found


def _firefox_profiles(folder: Path) -> list[Profile]:
    list_ = configparser.ConfigParser(interpolation=None)
    try:
        list_.read(folder / "profiles.ini", encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError):
        return []
    found = []
    for section in list_.sections():
        path = list_.get(section, "Path", fallback="")
        if section.startswith("Profile") and path:
            inside = list_.get(section, "IsRelative", fallback="1") == "1"
            place = folder / path if inside else Path(path)
            if (place / "prefs.js").is_file() or (place / "cookies.sqlite").is_file():
                near = Path(os.environ.get(LOCAL, "")) / "Mozilla" / "Firefox" / path if inside else place
                found.append(Profile(f"firefox/{place.name}", list_.get(section, "Name", fallback=place.name)[:60], place, near / "cache2"))
    return found


def installed() -> list[Browser]:
    found = []
    for id_, kind in KINDS.items():
        folder = Path(os.environ.get(kind.base) or "-") / kind.folder
        program, profiles = _program(kind), _profiles(id_, folder)
        if program or profiles:
            found.append(Browser(id_, kind.name, program, folder, winapi.file_version(program) if program else "", kind.checks and bool(program), profiles))
    return found


def read(profile: Profile) -> Reading:
    reader = firefox if profile.key.startswith("firefox/") else chromium
    return reader.read(profile.folder, profile.cache)


def has_windows(browser: Browser) -> bool:
    """Edge often runs without a window, so that it opens faster."""
    owners = set(winapi.users_of(browser.lock))
    return any(owner in owners and kind.startswith("Chrome_WidgetWin") and title for _, owner, kind, title in winapi.windows())


class StillOpen(Exception):
    """The browser didn't close."""


def close(browser: Browser, patience: float = 15) -> bool:
    """Closes a browser as Windows does before an update, so it can bring back its windows. Returns whether it had any."""
    windows = has_windows(browser)
    if not winapi.close_users_of(browser.lock) or not winapi.wait_until(lambda: not browser.open, patience):
        raise StillOpen
    return windows


def reopen(browser: Browser, windows: bool) -> None:
    """With the windows and tabs it had, or in the background as before."""
    how = ["--restore-last-session" if windows else "--no-startup-window"]
    if windows and len(browser.profiles) > 1 and browser.id != "edge":
        how.append("about:blank")       # otherwise it first asks who is using it, and brings back only that person's windows
    subprocess.Popen([browser.program, *browser.extra, *how], cwd=os.path.dirname(browser.program),
                     env={name: value for name, value in os.environ.items() if not re.match(r"_PYI|_MEI|WEBVIEW2_|WEBINSIGHTS_", name, re.IGNORECASE)},
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.DETACHED_PROCESS)
