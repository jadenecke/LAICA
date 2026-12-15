"""Offering and running the description-model download in the window (feature 010). The network
is never used: the opener is fake and ``model_download.missing`` is patched."""

from __future__ import annotations

import hashlib
import io

import pytest

from laica.imaging import clip_model
from laica.imaging import model_download as md
from laica.ui import model_download as ui_md
from laica.ui.main_window import MainWindow

PAYLOAD = b"fake model " * 500


@pytest.fixture
def missing(monkeypatch: pytest.MonkeyPatch) -> list[md.Source]:
    """One fake file is missing until it has been written to the models folder."""
    monkeypatch.setitem(clip_model.MODEL_SHA256, "fake.onnx", hashlib.sha256(PAYLOAD).hexdigest())
    src = md.Source("fake.onnx", "https://example.invalid/fake.onnx", len(PAYLOAD))
    monkeypatch.setattr(md, "missing", lambda: [] if (clip_model.models_dir() / src.name).is_file() else [src])
    return [src]


def asked(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    calls: list[bool] = []

    class Spy(ui_md.ModelDownloadDialog):
        def exec(self) -> int:
            calls.append(self.never_button is not None)
            return 0  # Escape: "Not now"

    monkeypatch.setattr(ui_md, "ModelDownloadDialog", Spy)
    return calls


def test_startup_asks_only_when_describing_is_on_and_files_are_missing(
        window: MainWindow, missing: list[md.Source], monkeypatch: pytest.MonkeyPatch) -> None:
    calls = asked(window, monkeypatch)
    window.offer_model_download(startup=True)  # describing is off in UI tests
    assert calls == []
    window.store.set_setting("descriptions.enabled", "true")
    window.offer_model_download(startup=True)
    assert calls == [True]  # with "Don't ask again"
    window.store.set_setting("descriptions.download_ask", "false")
    window.offer_model_download(startup=True)
    assert calls == [True]
    window.offer_model_download()  # View menu / Settings: asks anyway, without "Don't ask again"
    assert calls == [True, False]
    assert not window.model_download.running


def test_nothing_is_asked_when_the_models_are_there(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = asked(window, monkeypatch)
    monkeypatch.setattr(md, "missing", lambda: [])
    window.store.set_setting("descriptions.enabled", "true")
    window.offer_model_download(startup=True)
    window.registry.trigger("describe.download")
    assert calls == []


def test_dont_ask_again_is_remembered(window: MainWindow, missing: list[md.Source]) -> None:
    window.store.set_setting("descriptions.enabled", "true")
    window.model_download.answer_override = ui_md.NEVER
    window.offer_model_download(startup=True)
    assert not window.store.get_bool("descriptions.download_ask")
    assert not window.model_download.running


def test_download_then_describing_starts(window: MainWindow, missing: list[md.Source], qtbot,  # noqa: ANN001
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    window.store.set_setting("descriptions.enabled", "true")
    window.descriptions.reload_settings()
    window.descriptions.models_ok = False  # as after the start-up check
    installed: list[bool] = []
    monkeypatch.setattr(window.descriptions, "ready", lambda: installed.append(True) or True)
    started: list[bool] = []
    monkeypatch.setattr(window.descriptions, "start", lambda: started.append(True))
    dl = window.model_download
    dl.answer_override = ui_md.DOWNLOAD
    dl.opener = lambda _url: io.BytesIO(PAYLOAD)
    window.offer_model_download()
    assert dl.running
    dl.wait(5)
    dl.poll()
    assert not dl.running
    assert (clip_model.models_dir() / "fake.onnx").read_bytes() == PAYLOAD
    assert window.descriptions.models_ok is None and installed and started


def test_a_failed_download_is_reported(window: MainWindow, missing: list[md.Source],
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    notes: list[str] = []
    monkeypatch.setattr(window, "notify", lambda text, *_a: notes.append(text))
    dl = window.model_download
    dl.answer_override = ui_md.DOWNLOAD
    dl.opener = lambda _url: io.BytesIO(b"truncated")
    window.offer_model_download()
    dl.wait(5)
    dl.poll()
    assert not (clip_model.models_dir() / "fake.onnx").exists()
    assert any("damaged" in n and "Settings" in n for n in notes)


def test_settings_show_the_models_and_the_download_button(window: MainWindow, missing: list[md.Source],
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    from laica.ui.settings_dialog import SettingsDialog

    offered: list[bool] = []
    dialog = SettingsDialog(window, window.store, on_download_models=lambda: offered.append(True))
    assert "not on this computer" in dialog.models_status.text()
    assert dialog.download_models_button.isEnabled()
    dialog.download_models_button.click()
    assert offered == [True]
    monkeypatch.setattr(md, "missing", lambda: [])
    dialog._show_models_status()  # noqa: SLF001
    assert "installed" in dialog.models_status.text() and not dialog.download_models_button.isEnabled()
    dialog.deleteLater()
