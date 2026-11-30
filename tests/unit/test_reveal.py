"""Show in file manager (US7, research H11; T055). Launchers are patched: nothing is started."""

from __future__ import annotations

from pathlib import Path

import pytest

from laica.platform import reveal as rv


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    log: list[tuple] = []
    monkeypatch.setattr(rv, "_start_detached", lambda prog, args, native_args=None: log.append(
        ("process", prog, tuple(args), native_args)) or True)
    monkeypatch.setattr(rv, "_open_url", lambda url: log.append(("url", url.toLocalFile())) or True)
    return log


def test_macos(calls: list[tuple]) -> None:
    assert rv.reveal(Path("/p/A.JPG"), "darwin")
    assert calls == [("process", "open", ("-R", "/p/A.JPG"), None)]
    assert rv.reveal_label("darwin") == "Show in Finder"


def test_windows(calls: list[tuple]) -> None:
    assert rv.reveal(Path("C:/Photos/A b.JPG"), "win32")
    (_, prog, args, native) = calls[0]
    assert prog == "explorer.exe" and args == ()
    assert native.startswith('/select,"') and native.endswith('A b.JPG"')
    assert rv.reveal_label("win32") == "Show in Explorer"


def test_linux_dbus(calls: list[tuple], monkeypatch: pytest.MonkeyPatch) -> None:
    uris: list[str] = []
    monkeypatch.setattr(rv, "_dbus_show_items", lambda uri: uris.append(uri) or True)
    assert rv.reveal(Path("/p/A.JPG"), "linux")
    assert uris == ["file:///p/A.JPG"] and calls == []
    assert rv.reveal_label("linux") == "Show in File Manager"


def test_linux_fallback_opens_folder(calls: list[tuple], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rv, "_dbus_show_items", lambda uri: False)
    assert rv.reveal(Path("/p/A.JPG"), "linux")
    assert calls == [("url", "/p")]
