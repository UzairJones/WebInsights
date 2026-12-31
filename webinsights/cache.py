"""Which files a Chromium browser keeps to show websites faster, and for which website each one was fetched.

Only the names and sizes are read, never the files themselves. The format:
https://www.chromium.org/developers/design-documents/network-stack/disk-cache/
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from webinsights.winapi import open_shared

MAGIC = 0xC103CAC3
ENTRY = struct.Struct("<IIIiiiQiI4i4II")
MOST = 300_000


class Unreadable(Exception):
    """The browser keeps its cache in a way that isn't known here."""


@dataclass
class File:
    top: str            # the website it was fetched for
    address: str
    bytes: int
    kept: float         # when, in seconds since 1970


def files(folder: Path) -> Iterator[File]:
    try:
        with open_shared(folder / "index") as file:
            index = file.read(368 + 4 * (1 << 22))
        with open_shared(folder / "data_1") as file:
            blocks = file.read()
    except FileNotFoundError:
        if folder.is_dir() and any(folder.iterdir()):
            raise Unreadable from None
        return
    if len(index) < 368 or struct.unpack_from("<I", index)[0] != MAGIC:
        raise Unreadable
    size = min(struct.unpack_from("<I", index, 28)[0] or 0x10000, (len(index) - 368) // 4)
    seen: set[int] = set()
    for place in struct.unpack_from(f"<{size}I", index, 368):
        while place and place not in seen and len(seen) < MOST:
            seen.add(place)
            start = 8192 + (place & 0xFFFF) * 256
            if (place >> 28) & 7 != 2 or (place >> 16) & 0xFF != 1 or start + 256 > len(blocks):        # entries are all in data_1
                break
            _, following, _, _, _, state, made, length, long_name, *rest = ENTRY.unpack_from(blocks, start)
            if state == 0 and not long_name and 0 < length <= 928:
                name = blocks[start + 96:start + 96 + length].decode("utf-8", "replace")
                top, address = split_name(name)
                if address:
                    yield File(top, address, sum(max(0, part) for part in rest[:4]), made / 1e6 - 11_644_473_600)
            place = following


def split_name(name: str) -> tuple[str, str]:
    """1/0/_dk_https://shop.example https://ads.example https://ads.example/x.js was fetched for shop.example."""
    rest = name.partition("_dk_")[2]
    parts = rest.split(" ")
    if len(parts) < 3:
        return "", ""
    start = parts[0].find("http")
    return (parts[0][start:] if start >= 0 else ""), " ".join(parts[2:])
