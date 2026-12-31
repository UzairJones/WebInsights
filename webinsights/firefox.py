"""Reads what Firefox keeps for each website. As with the other browsers, nothing is changed, and no values, passwords or history are read."""
from __future__ import annotations

import logging
import re
import sqlite3
import struct
import time
from pathlib import Path
from urllib.parse import unquote

from webinsights.chromium import _size
from webinsights.kept import MAYBE_ID, Reading
from webinsights.sites import host_of, site_of
from webinsights.tables import rows
from webinsights.winapi import in_use, open_shared

log = logging.getLogger("webinsights.firefox")

GIVEN = {"geo": "location", "camera": "camera", "microphone": "microphone", "desktop-notification": "notifications", "screen": "screenshare", "localhost": "local", "local-network": "local"}
SAME_SITE = {0: "None", 1: "Lax", 2: "Strict"}


def read(folder: Path, cache_folder: Path | None = None) -> Reading:
    found = Reading(settings=_settings(folder))
    for part in (_cookies, _access, _storage):
        try:
            part(folder, found)
        except (OSError, ValueError, TypeError, sqlite3.Error) as exc:
            log.warning("%s: %s", part.__name__, type(exc).__name__)
    _cache(cache_folder or folder / "cache2", found)
    return found


def _settings(folder: Path) -> dict:
    """prefs.js only names what was changed. As it comes, Firefox keeps the cookies of others apart for every website."""
    try:
        with open_shared(folder / "prefs.js") as file:
            text = file.read().decode("utf-8", "replace")
    except OSError:
        text = ""
    behaviour = re.search(r'user_pref\("network\.cookie\.cookieBehavior", (\d)\)', text)
    return {"name": "", "others": {"0": "allowed", "1": "blocked", "4": "allowed"}.get(behaviour[1], "apart") if behaviour else "apart",
            "wish": bool(re.search(r'user_pref\("privacy\.(?:donottrackheader|globalprivacycontrol)\.enabled", true\)', text))}


def _top(attributes: str) -> str:
    """^partitionKey=%28https%2Cshop.example%29 -> https://shop.example"""
    key = re.search(r"partitionKey=([^&,]+)", attributes or "")          # its own commas are written as %2C
    parts = unquote(key[1]).strip("()").split(",") if key else []
    return f"{parts[0]}://{parts[1]}" if len(parts) >= 2 else ""


def _cookies(folder: Path, found: Reading) -> None:
    path, now = folder / "cookies.sqlite", time.time()
    mixed = found.settings["others"] == "allowed"           # then cookies of others look just like those of the website itself
    found.cookies = "none" if not path.is_file() else "locked" if in_use(path) else "damaged"
    if found.cookies != "damaged":
        return
    for host, name, attributes, made, until, used, secure, http_only, same_site, size in rows(
            path, "SELECT host, name, originAttributes, creationTime, expiry, lastAccessed, isSecure, isHttpOnly, sameSite, LENGTH(value) FROM moz_cookies ORDER BY lastAccessed DESC"):
        domain, top = host.lstrip(".").lower(), _top(attributes)
        site = found.site(site_of(host_of(top) if top else domain))
        if site:
            ends = until / 1000 if until > 1e11 else until          # newer versions count in thousandths of a second
            site.cookies.append({"name": name[:200], "domain": domain, "days": round(max(0.0, ends - now) / 86400, 2), "size": size, "secure": bool(secure),
                                 "http_only": bool(http_only), "same_site": SAME_SITE.get(same_site, ""), "partitioned": bool(top), "script": False,
                                 "id": size >= MAYBE_ID, "made": made / 1e6, "used": used / 1e6})
            site.used(used / 1e6)
            site.visited |= bool(top) or not mixed
    found.cookies = "read"


def _access(folder: Path, found: Reading) -> None:
    for origin, kind, choice, when in rows(folder / "permissions.sqlite", "SELECT origin, type, permission, modificationTime FROM moz_perms"):
        site = found.of(origin.split("^")[0]) if kind in GIVEN and choice in (1, 2) else None
        if site:
            site.visited = True
            site.access.append({"what": GIVEN[kind], "allowed": choice == 1, "when": when / 1000, "host": host_of(origin.split("^")[0])})


def _storage(folder: Path, found: Reading) -> None:
    for path in (folder / "storage" / "default").glob("http*"):
        name, _, attributes = path.name.partition("^")
        scheme, _, host = name.partition("+++")
        site, top = found.of(f"{scheme}://{host.replace('+', ':')}"), _top("^" + attributes)
        if not site:
            continue
        if top and site_of(host_of(top)) != site.site:
            holder = found.of(top)
            if not holder:
                continue
            holder.other(f"{scheme}://{host.replace('+', ':')}")
            site = holder
        else:
            site.visited |= found.settings["others"] != "allowed"
        for part, what in (("ls", "local"), ("idb", "database"), ("cache", "files")):
            if (path / part).is_dir():
                site.keep(what, _size(path / part))


def _cache(folder: Path, found: Reading) -> None:
    found.cache = "none"
    for turn, path in enumerate((folder / "entries").glob("*")):
        if turn >= 60_000:
            break
        try:
            with open_shared(path) as file:
                size = file.seek(0, 2)
                file.seek(max(0, size - 4))
                start = struct.unpack(">I", file.read(4))[0]
                if start >= size:
                    continue
                file.seek(start)
                about = file.read(1 << 16)
        except (OSError, struct.error):
            continue
        at = 4 + 2 * ((start + (1 << 18) - 1) >> 18)            # skips a checksum of every 256 KB
        if at + 32 > len(about):
            continue
        version, _, fetched, _, _, _, length = struct.unpack_from(">7I", about, at)
        at += 28 + (4 if version >= 2 else 0)
        attributes, _, address = about[at:at + length].decode("utf-8", "replace").partition(":")
        top = found.of(_top(attributes) or address)
        if not top or not host_of(address):
            continue
        found.cache = "read"
        top.used(fetched)
        if site_of(host_of(address)) != top.site:
            top.other(address, 1, start)
        top.fetched(start)
