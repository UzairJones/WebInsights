"""Reads what Chrome, Edge and other browsers of that family keep for each website.

Nothing is changed. The files with passwords, history and typed text are never opened, and neither is the one with the key to the
cookies: of a cookie only the name, the dates and the length are taken.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import struct
import time
from pathlib import Path

from webinsights import cache, leveldb
from webinsights.kept import MAYBE_ID, Reading
from webinsights.sites import host_of, site_of
from webinsights.tables import rows
from webinsights.winapi import in_use, open_shared

log = logging.getLogger("webinsights.chromium")

GIVEN = {"geolocation": "location", "media_stream_camera": "camera", "media_stream_mic": "microphone", "notifications": "notifications", "clipboard": "clipboard",
         "usb_chooser_data": "hardware", "bluetooth_chooser_data": "hardware", "hid_chooser_data": "hardware", "serial_chooser_data": "hardware", "idle_detection": "idle",
         "local_network_access": "local", "local_network": "local", "loopback_network": "local"}
SAME_SITE = {0: "None", 1: "Lax", 2: "Strict"}
SCRAMBLED = 63          # bytes that protecting a cookie adds to its value


def unix(moment: int | str) -> float:
    """These browsers count millionths of a second since 1601."""
    return max(0.0, int(moment or 0) / 1e6 - 11_644_473_600)


def read(folder: Path, cache_folder: Path | None = None) -> Reading:
    found = Reading()
    for part in (_settings, _cookies, _storage, _databases, _files):
        try:
            part(folder, found)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error, struct.error) as exc:      # one damaged file doesn't hide the rest
            log.warning("%s: %s", part.__name__, type(exc).__name__)
    _cache(cache_folder or folder / "Cache" / "Cache_Data", found)
    return found


def settings(folder: Path) -> dict:
    with open_shared(folder / "Preferences") as file:
        known = json.loads(file.read())
    return known if isinstance(known, dict) else {}


def _settings(folder: Path, found: Reading) -> None:
    known = settings(folder)
    profile = known.get("profile", {})
    kinds = profile.get("content_settings", {}).get("exceptions", {})
    mode = profile.get("cookie_controls_mode")
    found.settings = {"name": str(profile.get("name", ""))[:60], "wish": bool(known.get("enable_do_not_track")),
                      "others": "blocked" if mode == 1 or profile.get("block_third_party_cookies") else "private" if mode == 2 else "allowed"}
    protection = known.get("enhanced_tracking_prevention")
    if isinstance(protection, dict):
        found.settings["protection"] = {0: "off", 1: "basic", 2: "balanced", 3: "strict"}.get(protection.get("user_pref"), "balanced") if protection.get("enabled", True) else "off"
    for kind, what in GIVEN.items():
        entries = kinds.get(kind)
        for pattern, entry in entries.items() if isinstance(entries, dict) else ():
            address = _address(pattern)
            site = found.of(address)
            choice = entry.get("setting") if isinstance(entry, dict) else None
            if site and choice in (1, 2) or site and isinstance(choice, dict) and choice.get("chosen-objects"):
                site.visited = True
                site.access.append({"what": what, "allowed": choice != 2, "when": unix(entry.get("last_modified", 0)), "host": host_of(address)})
    for pattern, entry in (kinds.get("site_engagement") or {}).items():
        site = found.of(_address(pattern))
        if site and isinstance(entry.get("setting"), dict):
            site.visited = True
            site.used(unix(int(entry["setting"].get("lastEngagementTime") or 0)))


def _address(pattern: str) -> str:
    """https://shop.example:443,* or [*.]shop.example,* -> https://shop.example"""
    first = pattern.split(",")[0].replace("[*.]", "")
    return first if "://" in first else "https://" + first


def _cookies(folder: Path, found: Reading) -> None:
    path = next((p for p in (folder / "Network" / "Cookies", folder / "Cookies") if p.is_file()), None)
    if path is None:
        found.cookies = "none"
        return
    if in_use(path):
        found.cookies = "locked"
        return
    found.cookies = "damaged"
    now = time.time()
    for host, name, top, made, until, used, secure, http_only, same_site, lasting, source, size in rows(
            path, "SELECT host_key, name, top_frame_site_key, creation_utc, expires_utc, last_access_utc, is_secure, is_httponly, samesite, has_expires, source_type, "
                  "MAX(LENGTH(value), LENGTH(encrypted_value)) FROM cookies ORDER BY last_access_utc DESC"):
        domain = host.lstrip(".").lower()
        site = found.site(site_of(host_of(top) if top else domain))         # one that is tied to a website is kept for that website
        if site:
            length = max(0, size - SCRAMBLED)
            site.cookies.append({"name": name[:200], "domain": domain, "days": round(max(0.0, unix(until) - now) / 86400, 2) if lasting else None, "size": length,
                                 "secure": bool(secure), "http_only": bool(http_only), "same_site": SAME_SITE.get(same_site, ""), "partitioned": bool(top),
                                 "script": source == 2, "id": length >= MAYBE_ID, "made": unix(made), "used": unix(used)})
            if not top:
                site.used(unix(used))
    found.cookies = "read"


def _owner(key: str) -> tuple[str, str]:
    """Whose storage it is, and the website it is tied to if that is another one: https://ads.example/^0https://shop.example"""
    parts = key.split("^")
    return parts[0], next((part[1:] for part in parts[1:] if part[:1] == "0"), "")


def _keep(found: Reading, key: str, what: str, amount: int, when: float = 0) -> None:
    address, top = _owner(key)
    site = found.of(address)
    if not site:
        return
    if top and site_of(host_of(top)) != site.site:
        holder = found.of(top)
        if holder:
            holder.other(address)
            holder.keep(what, amount)
    else:
        site.visited = True         # one that only comes along with others gets storage per website it was on
        site.keep(what, amount)
        site.used(when)


def _storage(folder: Path, found: Reading) -> None:
    for name, value in leveldb.read(folder / "Local Storage" / "leveldb", b"META:").items():
        numbers = _fields(value)
        _keep(found, name[5:].decode("latin-1"), "local", numbers.get(2, 0), unix(numbers.get(1, 0)))
    for name in leveldb.read(folder / "Service Worker" / "Database", b"INITDATA_UNIQUE_ORIGIN:"):
        _keep(found, name[23:].decode("latin-1"), "background", 1)


def _fields(value: bytes) -> dict[int, int]:
    """The whole numbers in a small message."""
    at, out = 0, {}
    while at < len(value):
        tag, at = leveldb._number(value, at)
        if tag & 7:
            break
        out[tag >> 3], at = leveldb._number(value, at)
    return out


def _size(folder: Path, most: int = 50_000) -> int:
    total, open_ = 0, [folder]
    while open_ and most > 0:
        try:
            with os.scandir(open_.pop()) as entries:
                for entry in entries:
                    most -= 1
                    if entry.is_dir(follow_symlinks=False):
                        open_.append(entry.path)
                    else:
                        total += entry.stat(follow_symlinks=False).st_size
        except OSError:
            continue
    return total


def _databases(folder: Path, found: Reading) -> None:
    for path in (folder / "IndexedDB").glob("*.indexeddb.*"):
        scheme, _, rest = path.name.partition("_")
        host, _, port = rest.split(".indexeddb.")[0].rpartition("_")
        if scheme in ("http", "https") and host:
            _keep(found, f"{scheme}://{host}" + (f":{port}" if port not in ("", "0") else ""), "database", _size(path))
    quota = folder / "WebStorage" / "QuotaManager"
    for number, key, when in rows(quota, "SELECT id, storage_key, MAX(last_accessed, last_modified) FROM buckets"):
        inside = folder / "WebStorage" / str(int(number))
        if inside.is_dir():
            _keep(found, key, "database", _size(inside), unix(when))
        elif (site := found.sites.get(site_of(host_of(_owner(key)[0])))) and not _owner(key)[1]:
            site.used(unix(when))


def _files(folder: Path, found: Reading) -> None:
    for path in (folder / "Service Worker" / "CacheStorage").glob("*/index.txt"):
        with open_shared(path) as file:
            origin = re.search(rb"https?://[^\x00-\x20\x7f-\xff]+", file.read(1 << 20))
        if origin:
            _keep(found, origin[0].decode("latin-1"), "files", _size(path.parent))


def _cache(folder: Path, found: Reading) -> None:
    found.cache = "none"
    try:
        for file in cache.files(folder):
            found.cache = "read"
            top = found.of(file.top)
            if not top:
                continue
            top.used(file.kept)
            if site_of(host_of(file.address)) != top.site:
                top.other(file.address, 1, file.bytes)
            top.fetched(file.bytes)
    except (cache.Unreadable, OSError, struct.error):
        found.cache = "unknown"
