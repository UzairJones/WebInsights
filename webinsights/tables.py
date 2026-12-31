"""Asks questions to a browser's databases, without getting in its way.

A browser that starts wants its cookies for itself. So a file is only open for as long as it takes to read it into memory, and the
question is asked there. Nothing is copied to the disk, because such a copy would hold the values of the cookies.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from webinsights.winapi import open_shared

MOST = 60_000               # answers to one question
LARGEST = 300_000_000       # bytes of one database


def rows(path: Path, question: str) -> list[tuple]:
    if not path.is_file():
        return []
    with open_shared(path) as file:
        image = bytearray(file.read(LARGEST))
    try:
        with open_shared(f"{path}-wal") as file:
            _add_recent(image, file.read(LARGEST))
    except OSError:
        pass
    image[18:20] = b"\1\1"          # says that there is no second file
    base = sqlite3.connect(":memory:")
    try:
        base.deserialize(bytes(image))
        return base.execute(question).fetchmany(MOST)
    finally:
        base.close()


def _add_recent(image: bytearray, recent: bytes) -> None:
    """What was written last can still be in a second file. That holds changed pages one after the other, and those of one change only
    count once its last page is there."""
    size, round_, at, waiting = int.from_bytes(recent[8:12], "big"), recent[16:24], 32, []
    size = 65536 if size == 1 else size
    if size < 512 or size > 65536:
        return
    most = (len(image) + len(recent)) // size + 1
    while at + 24 + size <= len(recent) and recent[at + 8:at + 16] == round_:       # the rest is left over from an earlier round
        waiting.append((int.from_bytes(recent[at:at + 4], "big"), at + 24))
        pages = int.from_bytes(recent[at + 4:at + 8], "big")
        if pages > most:
            return
        if pages:
            image.extend(bytes(max(0, pages * size - len(image))))
            for number, place in waiting:
                if 0 < number <= pages:
                    image[(number - 1) * size:number * size] = recent[place:place + size]
            del image[pages * size:]
            waiting = []
        at += 24 + size
