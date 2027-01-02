"""The phone's version of winapi.py: nothing of Windows is needed here."""
from __future__ import annotations


def in_use(path: object, written: bool = False) -> bool:
    return False
