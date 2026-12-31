"""The Windows calls WebInsights needs that Python has no module for."""
from __future__ import annotations

import ctypes
import msvcrt
import os
import struct
import time
import uuid
import zlib
from contextlib import contextmanager
from ctypes import wintypes
from typing import BinaryIO, Iterator

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
ole32 = ctypes.WinDLL("ole32")
version_dll = ctypes.WinDLL("version", use_last_error=True)
restarts = ctypes.WinDLL("rstrtmgr")

INVALID_HANDLE = ctypes.c_void_p(-1).value

kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
kernel32.CreateFileW.restype = wintypes.HANDLE


# ---------------------------------------------------------------- files and folders

def open_shared(path: str | os.PathLike, sharing: int = 0x7) -> BinaryIO:
    """Opens a file for reading without getting in the way of the program that is using it. Python's own open() would refuse,
    because it doesn't allow others to delete the file meanwhile."""
    handle = kernel32.CreateFileW(str(path), 0x80000000, sharing, None, 3, 0x80, None)      # GENERIC_READ, OPEN_EXISTING
    if handle == INVALID_HANDLE or handle is None:
        raise ctypes.WinError(ctypes.get_last_error())
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY), "rb")


def in_use(path: str | os.PathLike, written: bool = False) -> bool:
    """Whether another program keeps this file to itself. With written, also when it only has the file open to write in."""
    try:
        open_shared(path, 0x5 if written else 0x7).close()      # without 2, Windows refuses if someone is writing
        return False
    except FileNotFoundError:
        return False
    except OSError as exc:
        return exc.winerror in (5, 32, 33)      # denied, or shared with nobody


def documents_folder() -> str:
    """Where the user keeps documents, which may be inside OneDrive."""
    found, documents = ctypes.c_wchar_p(), uuid.UUID("fdd39ad0-238f-46af-adb4-6c85480369c7").bytes_le
    try:
        if shell32.SHGetKnownFolderPath(documents, 0, None, ctypes.byref(found)) == 0 and found.value:
            return found.value
        return os.path.expanduser("~")
    finally:
        ole32.CoTaskMemFree(found)


# ---------------------------------------------------------------- closing a browser the way Windows does before an update

class _Process(ctypes.Structure):
    _fields_ = [("id", wintypes.DWORD), ("started", wintypes.FILETIME)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("process", _Process), ("name", wintypes.WCHAR * 256), ("service", wintypes.WCHAR * 64), ("kind", ctypes.c_int),
                ("status", wintypes.ULONG), ("session", wintypes.DWORD), ("restartable", wintypes.BOOL)]


@contextmanager
def _restart_session() -> Iterator[int]:
    number, key = wintypes.DWORD(), ctypes.create_unicode_buffer(33)
    if error := restarts.RmStartSession(ctypes.byref(number), 0, key):
        raise ctypes.WinError(error)
    try:
        yield number.value
    finally:
        restarts.RmEndSession(number.value)


def _users(session: int) -> list[_ProcessInfo]:
    needed, count, why = wintypes.UINT(), wintypes.UINT(0), wintypes.DWORD()
    for _ in range(5):          # programs can start while this is asked
        found = (_ProcessInfo * max(1, count.value))()
        error = restarts.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), found, ctypes.byref(why))
        if error != 234:        # ERROR_MORE_DATA
            return list(found[:count.value]) if not error else []
        count.value = needed.value + 2
    return []


def users_of(path: str | os.PathLike) -> list[int]:
    """The processes that have a file open."""
    with _restart_session() as session:
        if restarts.RmRegisterResources(session, 1, (wintypes.LPCWSTR * 1)(str(path)), 0, None, 0, None):
            return []
        return [info.process.id for info in _users(session)]


def close_users_of(path: str | os.PathLike) -> bool:
    """Asks the programs that have a file open to close, as Windows does before it installs an update. A browser then remembers its
    windows and tabs. Nothing is forced: a program may refuse."""
    with _restart_session() as session:
        if restarts.RmRegisterResources(session, 1, (wintypes.LPCWSTR * 1)(str(path)), 0, None, 0, None):
            return False
        return bool(_users(session)) and restarts.RmShutdown(session, 0, None) == 0


# ---------------------------------------------------------------- version details of a program file

version_dll.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
version_dll.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
version_dll.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)]


def file_version(path: str) -> str:
    size = version_dll.GetFileVersionInfoSizeW(path, None)
    data, pointer, length = ctypes.create_string_buffer(max(size, 1)), ctypes.c_void_p(), wintypes.UINT()
    if not size or not version_dll.GetFileVersionInfoW(path, 0, size, data) or not version_dll.VerQueryValueW(data, "\\", ctypes.byref(pointer), ctypes.byref(length)):
        return ""
    high, low = struct.unpack_from("<II", ctypes.string_at(pointer.value, length.value), 16)       # dwProductVersionMS and LS
    return f"{high >> 16}.{high & 0xffff}.{low >> 16}.{low & 0xffff}"


# ---------------------------------------------------------------- icons

class _IconInfo(ctypes.Structure):
    _fields_ = [("icon", wintypes.BOOL), ("x", wintypes.DWORD), ("y", wintypes.DWORD), ("mask", wintypes.HBITMAP), ("color", wintypes.HBITMAP)]


class _BitmapHeader(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG), ("planes", wintypes.WORD), ("bits", wintypes.WORD),
                ("compression", wintypes.DWORD), ("image_size", wintypes.DWORD), ("xppm", wintypes.LONG), ("yppm", wintypes.LONG),
                ("used", wintypes.DWORD), ("important", wintypes.DWORD)]


user32.PrivateExtractIconsW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.UINT), wintypes.UINT, wintypes.UINT]
user32.GetIconInfo.argtypes = [wintypes.HICON, ctypes.POINTER(_IconInfo)]
user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]


def png(width: int, height: int, rgba: bytes) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    rows = b"".join(b"\0" + rgba[y * width * 4:(y + 1) * width * 4] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def icon_png(path: str, size: int = 96) -> bytes | None:
    """The program's own icon, or None if it has none. It is asked for in one size, because the usual one depends on the screen."""
    icon, number = wintypes.HICON(), wintypes.UINT()
    if user32.PrivateExtractIconsW(path, 0, size, size, ctypes.byref(icon), ctypes.byref(number), 1, 0) != 1 or not icon:
        return None
    info, dc = _IconInfo(), None
    try:
        if not user32.GetIconInfo(icon, ctypes.byref(info)) or not info.color:
            return None
        header = _BitmapHeader(size=40, width=size, height=-size, planes=1, bits=32)
        pixels = ctypes.create_string_buffer(size * size * 4)
        dc = user32.GetDC(None)
        if not gdi32.GetDIBits(dc, info.color, 0, size, pixels, ctypes.byref(header), 0):
            return None
        data = bytearray(pixels.raw)
        data[0::4], data[2::4] = data[2::4], data[0::4]  # BGRA to RGBA
        if not any(data[3::4]):
            data[3::4] = b"\xff" * (size * size)
        return png(size, size, bytes(data))
    finally:
        if dc:
            user32.ReleaseDC(None, dc)
        for bitmap in (info.color, info.mask):
            if bitmap:
                gdi32.DeleteObject(bitmap)
        user32.DestroyIcon(icon)


# ---------------------------------------------------------------- windows

_VisitWindow = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [_VisitWindow, wintypes.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowTextW.argtypes = user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = user32.SetForegroundWindow.argtypes = [wintypes.HWND]


def windows() -> list[tuple[int, int, str, str]]:
    """(window, process id, kind, title) of every window that can be seen."""
    found = []

    def visit(window, _):
        title, kind, owner = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(128), wintypes.DWORD()
        if user32.IsWindowVisible(window):
            user32.GetWindowTextW(window, title, 256)
            user32.GetClassNameW(window, kind, 128)
            user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
            found.append((window, owner.value, kind.value, title.value))
        return True

    user32.EnumWindows(_VisitWindow(visit), 0)
    return found


def find_window(title: str) -> int | None:
    """A WebInsights window. A folder of the same name open in Explorer has the same title, so the kind counts too."""
    return next((window for window, _, kind, text in windows() if text == title and kind.startswith("WindowsForms")), None)


def wait_until(ready, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not ready():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True
