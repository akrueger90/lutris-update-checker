"""Reads the version and the build date out of a Windows .exe or .dll."""
import os
import struct
from typing import Any, Dict, Optional

RT_VERSION = 16


def read(path: str) -> Dict[str, Any]:
    """{ version, built }. Each is None if the file doesn't say, or isn't a Windows program."""
    try:
        with open(path, "rb") as f:
            return _read(f.fileno())
    except (OSError, ValueError, struct.error, IndexError):
        return {"version": None, "built": None}


# Reads only the few bytes it needs, as some programs are hundreds of megabytes
def _unpack(fd: int, layout: str, at: int) -> tuple:
    return struct.unpack(layout, os.pread(fd, struct.calcsize(layout), at))


def _u16(fd: int, at: int) -> int:
    return _unpack(fd, "<H", at)[0]


def _u32(fd: int, at: int) -> int:
    return _unpack(fd, "<I", at)[0]


def _read(fd: int) -> Dict[str, Any]:
    pe = _u32(fd, 0x3C)
    if os.pread(fd, 2, 0) != b"MZ" or os.pread(fd, 4, pe) != b"PE\0\0":
        return {"version": None, "built": None}
    built = _u32(fd, pe + 8)
    optional = pe + 24
    directories = optional + (112 if _u16(fd, optional) == 0x20B else 96)
    try:
        version = _version(fd, pe, optional, _u32(fd, directories + 16))
    except (struct.error, IndexError):
        version = None
    return {"version": version, "built": built}


def _version(fd: int, pe: int, optional: int, resources_rva: int) -> Optional[str]:
    if not resources_rva:
        return None
    sections = optional + _u16(fd, pe + 20)

    def offset(rva: int) -> int:
        for i in range(_u16(fd, pe + 6)):
            size, address, raw_size, raw = _unpack(fd, "<IIII", sections + 40 * i + 8)
            if address <= rva < address + max(size, raw_size):
                return raw + rva - address
        raise IndexError(rva)

    root = offset(resources_rva)

    def entries(at: int):
        for i in range(_u16(fd, at + 12) + _u16(fd, at + 14)):
            yield _unpack(fd, "<II", at + 16 + 8 * i)

    # Type, then name, then language. The first of each will do.
    at = next((o for n, o in entries(root) if n == RT_VERSION), None)
    for _ in range(3):
        if at is None:
            return None
        if not at & 0x80000000:
            break
        at = next((o for _, o in entries(root + (at & 0x7FFFFFFF))), None)
    if at is None or at & 0x80000000:
        return None
    rva, size = _unpack(fd, "<II", root + at)
    start = offset(rva)
    return _best(os.pread(fd, min(size, 1 << 16), start))


def _best(blob: bytes) -> Optional[str]:
    texts = [_text(blob, key) for key in ("ProductVersion", "FileVersion")]
    fixed = blob.find(b"\xbd\x04\xef\xfe")
    if fixed >= 0:
        for at in (fixed + 16, fixed + 8):
            high, low = struct.unpack_from("<II", blob, at)
            texts.append(f"{high >> 16}.{high & 0xFFFF}.{low >> 16}.{low & 0xFFFF}")
    # "1.0.0.0" and "0.0.0.0" are what build tools fill in on their own
    return next((t for t in texts if t and t.strip("0.") and t not in ("1.0.0.0", "1.0.0", "1.0")), None)


def _text(blob: bytes, key: str) -> Optional[str]:
    name = (key + "\0").encode("utf-16-le")
    at = blob.find(name)
    if at < 0:
        return None
    at += len(name)
    at += -at % 4
    end = at
    while end + 1 < len(blob) and blob[end:end + 2] != b"\0\0":
        end += 2
    return blob[at:end].decode("utf-16-le", "replace").strip().replace(", ", ".") or None
