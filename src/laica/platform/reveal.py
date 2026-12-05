"""Show a file in the system file manager (feature 002 US7, research H11).

Each call starts a process or sends a D-Bus message and returns at once; nothing waits on the
GUI thread, nothing is written and nothing leaves the machine.

* macOS: ``open -R <file>`` (Finder, file selected).
* Windows: ``explorer.exe /select,"<file>"`` (Explorer, file selected).
* Linux: the freedesktop ``org.freedesktop.FileManager1.ShowItems`` D-Bus call (Nautilus,
  Dolphin, Nemo, Caja, Thunar); if no file manager offers it, the folder is opened instead,
  without a selection.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QProcess, QUrl
from PySide6.QtGui import QDesktopServices

_FM_SERVICE = "org.freedesktop.FileManager1"
_FM_PATH = "/org/freedesktop/FileManager1"


def reveal_label(platform: str = sys.platform) -> str:
    if platform == "darwin":
        return "Show in Finder"
    if platform == "win32":
        return "Show in Explorer"
    return "Show in File Manager"


def _start_detached(program: str, args: list[str], native_args: str | None = None) -> bool:
    proc = QProcess()
    proc.setProgram(program)
    proc.setArguments(args)
    if native_args is not None and hasattr(proc, "setNativeArguments"):
        proc.setNativeArguments(native_args)  # Windows: explorer needs /select,"path" verbatim
    ok, _pid = proc.startDetached()
    return bool(ok)


def _dbus_show_items(uri: str) -> bool:
    """Fire-and-forget ShowItems call; False if no file manager provides the interface."""
    try:
        from PySide6.QtDBus import QDBusConnection, QDBusMessage
    except ImportError:
        return False
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return False
    iface = bus.interface()
    if iface is None:
        return False
    registered = iface.isServiceRegistered(_FM_SERVICE)
    available = bool(getattr(registered, "value", lambda: registered)())
    if not available:
        names = iface.activatableServiceNames()
        found: Any = getattr(names, "value", lambda: names)()
        available = _FM_SERVICE in list(found or [])
    if not available:
        return False
    msg = QDBusMessage.createMethodCall(_FM_SERVICE, _FM_PATH, _FM_SERVICE, "ShowItems")
    msg.setArguments([[uri], ""])
    return bool(bus.send(msg))


def _open_url(url: QUrl) -> bool:
    return bool(QDesktopServices.openUrl(url))


def reveal(path: Path, platform: str = sys.platform) -> bool:
    """Show ``path`` selected in the file manager; returns whether something was started."""
    path = Path(path)
    if platform == "darwin":
        return _start_detached("open", ["-R", str(path)])
    if platform == "win32":
        return _start_detached("explorer.exe", [], native_args=f'/select,"{path}"')
    if _dbus_show_items(QUrl.fromLocalFile(str(path)).toString()):
        return True
    return _open_url(QUrl.fromLocalFile(str(path.parent)))
