"""Reads names and values from a LevelDB folder, the kind of database Chromium browsers keep website storage in.

Read-only, and only what starts with the asked-for beginning. The format: https://github.com/google/leveldb/tree/main/doc
"""
from __future__ import annotations

import struct
from pathlib import Path
from typing import Iterator

from webinsights.winapi import open_shared

MAGIC = 0xDB4775248B80FB57
BIGGEST = 1 << 26       # bytes in one block; more means the file is damaged


class Damaged(ValueError):
    pass


def _number(data: bytes, at: int) -> tuple[int, int]:
    """Numbers are stored in groups of seven bits. Returns the number and where the next thing starts."""
    value = shift = 0
    while True:
        if at >= len(data) or shift > 63:
            raise Damaged("a number runs past the end")
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, at
        shift += 7


def unsnappy(data: bytes) -> bytes:
    """Undoes Snappy: pieces of text, and references to text that came before."""
    size, at = _number(data, 0)
    if size > BIGGEST:
        raise Damaged("a block is too large")
    out = bytearray()
    while at < len(data):
        tag = data[at]
        at += 1
        if tag & 3 == 0:
            length = tag >> 2
            if length >= 60:
                extra = length - 59
                length = int.from_bytes(data[at:at + extra], "little")
                at += extra
            length += 1
            out += data[at:at + length]
            at += length
        else:
            if tag & 3 == 1:
                length, back = ((tag >> 2) & 7) + 4, ((tag >> 5) << 8) | (data[at] if at < len(data) else 0)
                at += 1
            else:
                wide = 2 if tag & 3 == 2 else 4
                length, back = (tag >> 2) + 1, int.from_bytes(data[at:at + wide], "little")
                at += wide
            if not 0 < back <= len(out):
                raise Damaged("a reference points outside the block")
            start = len(out) - back
            if back >= length:
                out += out[start:start + length]
            else:               # it repeats itself
                piece = bytes(out[start:])
                out += (piece * (length // back + 1))[:length]
        if len(out) > size:
            raise Damaged("a block is longer than it says")
    return bytes(out)


def _entries(block: bytes) -> Iterator[tuple[bytes, bytes]]:
    if len(block) < 4:
        raise Damaged("a block is too short")
    end = len(block) - 4 - 4 * struct.unpack_from("<I", block, len(block) - 4)[0]
    at, name = 0, b""
    while at < end:
        shared, at = _number(block, at)
        own, at = _number(block, at)
        length, at = _number(block, at)
        name = name[:shared] + block[at:at + own]
        at += own
        yield name, block[at:at + length]
        at += length


def _table(path: Path, start: bytes) -> Iterator[tuple[bytes, int, bool, bytes]]:
    with open_shared(path) as file:
        file.seek(0, 2)
        size = file.tell()
        if size < 48:
            return
        file.seek(size - 48)
        footer = file.read(48)
        if struct.unpack_from("<Q", footer, 40)[0] != MAGIC:
            raise Damaged("not a table")

        def block(offset: int, length: int) -> bytes:
            if length > BIGGEST or offset + length + 1 > size:
                raise Damaged("a block lies outside the file")
            file.seek(offset)
            data = file.read(length + 1)
            if data[-1] not in (0, 1):
                raise Damaged("packed in an unknown way")
            return unsnappy(data[:-1]) if data[-1] == 1 else data[:-1]

        _, at = _number(footer, 0)
        _, at = _number(footer, at)
        offset, at = _number(footer, at)
        length, at = _number(footer, at)
        for last, place in _entries(block(offset, length)):
            if last[:-8] < start:           # every name in this block comes before the ones asked for
                continue
            offset, at = _number(place, 0)
            length, _ = _number(place, at)
            for name, value in _entries(block(offset, length)):
                if name.startswith(start) and len(name) >= 8:
                    mark = struct.unpack("<Q", name[-8:])[0]
                    yield name[:-8], mark >> 8, bool(mark & 0xFF), value
            if last[:len(start)] > start:
                return


def _log(path: Path, start: bytes) -> Iterator[tuple[bytes, int, bool, bytes]]:
    """The most recent changes, which aren't sorted yet."""
    with open_shared(path) as file:
        data = file.read()
    at, record = 0, b""
    while at + 7 <= len(data):
        left = 32768 - at % 32768
        if left < 7:
            at += left
            continue
        length, kind = struct.unpack_from("<HB", data, at + 4)
        piece = data[at + 7:at + 7 + length]
        at += 7 + length
        if kind not in (1, 2, 3, 4) or len(piece) < length:
            return
        record = piece if kind in (1, 2) else record + piece
        if kind in (1, 4):
            yield from _batch(record, start)


def _batch(record: bytes, start: bytes) -> Iterator[tuple[bytes, int, bool, bytes]]:
    if len(record) < 12:
        return
    number, count = struct.unpack_from("<QI", record)
    at = 12
    for turn in range(count):
        if at >= len(record):
            return
        kept = record[at] == 1
        length, at = _number(record, at + 1)
        name = record[at:at + length]
        at += length
        value = b""
        if kept:
            length, at = _number(record, at)
            value = record[at:at + length]
            at += length
        if name.startswith(start):
            yield name, number + turn, kept, value


def read(folder: Path, start: bytes) -> dict[bytes, bytes]:
    """Every name that begins with start, with its latest value. A file that can't be read is skipped."""
    latest: dict[bytes, tuple[int, bool, bytes]] = {}
    for path in sorted(folder.glob("*")) if folder.is_dir() else []:
        reader = {".ldb": _table, ".sst": _table, ".log": _log}.get(path.suffix)
        if not reader:
            continue
        try:
            for name, number, kept, value in reader(path, start):
                if name not in latest or number >= latest[name][0]:
                    latest[name] = (number, kept, value)
        except (OSError, Damaged, struct.error):
            continue
    return {name: value for name, (_, kept, value) in latest.items() if kept}
