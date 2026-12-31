"""Which website an address belongs to. www.shop.co.za and api.shop.co.za are both shop.co.za, because .co.za is an ending that
anyone can register a name under. The list of those endings is the one browsers use: https://publicsuffix.org"""
from __future__ import annotations

import ipaddress
from functools import cache, lru_cache
from pathlib import Path
from urllib.parse import urlsplit

LIST = Path(__file__).with_name("data") / "public_suffix_list.dat"


@cache
def _endings() -> frozenset[str]:
    found = set()
    for line in LIST.read_text(encoding="utf-8").splitlines():
        rule = line.strip()
        if rule and not rule.startswith("//"):
            if not rule.isascii():
                try:
                    rule = rule.encode("idna").decode()
                except UnicodeError:
                    continue
            found.add(rule)
    return frozenset(found)


@lru_cache(maxsize=50_000)
def site_of(host: str) -> str:
    """The name someone registered: news.example.co.uk -> example.co.uk. Addresses in numbers stay as they are."""
    name = host.strip().strip(".").lower()
    if not name or is_number(name):
        return name
    if not name.isascii():
        try:
            name = name.encode("idna").decode()
        except UnicodeError:
            pass
    parts, endings, length = name.split("."), _endings(), 1
    for start in range(len(parts)):
        rest = ".".join(parts[start:])
        if "!" + rest in endings:
            length = len(parts) - start - 1
            break
        if rest in endings or "*." + ".".join(parts[start + 1:]) in endings:
            length = len(parts) - start
            break
    return ".".join(parts[-(length + 1):])


def is_number(name: str) -> bool:
    try:
        ipaddress.ip_address(name.strip("[]"))
        return True
    except ValueError:
        return False


def host_of(address: str) -> str:
    """The computer named in a web address, or "" when it isn't one. blob:https://x/1 was made by x."""
    try:
        parts = urlsplit(address.removeprefix("blob:"))
        return (parts.hostname or "") if parts.scheme in ("http", "https", "ws", "wss") else ""
    except ValueError:
        return ""


def is_local(host: str) -> bool:
    """This computer, or one on the user's own network."""
    if host == "localhost" or host.endswith((".localhost", ".local")):
        return True
    try:
        number = ipaddress.ip_address(host.strip("[]"))
        return number.is_private or number.is_loopback or number.is_link_local
    except ValueError:
        return False


def readable(site: str) -> str:
    """xn--bcher-kva.example -> bücher.example, but only if nothing in it can pass for other letters."""
    if "xn--" not in site:
        return site
    try:
        name = site.encode().decode("idna")
    except UnicodeError:
        return site
    return name if all(c.isascii() or "\u00c0" <= c <= "\u017f" for c in name) else site
