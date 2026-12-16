"""How much memory the system can still give out (feature 010: describing on idle cores).

``available_bytes()`` asks the operating system for its own view of available memory, without
extra packages:

- macOS: ``kern.memorystatus_level`` (the free percentage that ``memory_pressure`` and the
  kernel's pressure handling use) × ``hw.memsize``;
- Linux: ``MemAvailable`` in ``/proc/meminfo``;
- Windows: ``ullAvailPhys`` of ``GlobalMemoryStatusEx``.

``None`` when it cannot be read (callers then apply no memory limit).
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

MEMINFO = Path("/proc/meminfo")


def available_bytes() -> int | None:
    try:
        if sys.platform == "darwin":
            return _macos()
        if sys.platform == "win32":
            return _windows()
        return parse_meminfo(MEMINFO.read_text())
    except (OSError, ValueError, AttributeError):
        return None


def parse_meminfo(text: str) -> int | None:
    for line in text.splitlines():
        if line.startswith("MemAvailable:"):
            parts = line.split()
            return int(parts[1]) * (1024 if parts[2:3] == ["kB"] else 1)
    return None


def _sysctl_int(libc: ctypes.CDLL, name: str) -> int:
    value = ctypes.c_uint64(0)
    size = ctypes.c_size_t(ctypes.sizeof(value))
    if libc.sysctlbyname(name.encode(), ctypes.byref(value), ctypes.byref(size), None, 0) != 0:
        raise OSError(f"sysctl {name} failed")
    return value.value if size.value == 8 else value.value & 0xFFFFFFFF


def _macos() -> int:
    libc = ctypes.CDLL("/usr/lib/libc.dylib")
    level = _sysctl_int(libc, "kern.memorystatus_level")  # percent free
    if not 0 <= level <= 100:
        raise ValueError(level)
    return _sysctl_int(libc, "hw.memsize") * level // 100


def _windows() -> int:
    class MemoryStatusEx(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = MemoryStatusEx()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
        raise OSError("GlobalMemoryStatusEx failed")
    return int(status.ullAvailPhys)
