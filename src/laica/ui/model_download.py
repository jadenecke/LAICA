"""Offer to download the description models (feature 010) and run the download.

At start-up LAICA asks once per start (unless the user chose "Don't ask again") when describing
photos is on and model files are missing; Settings ▸ AI and people and View ▸ "Download
description models…" ask on demand. The download only starts after the user agreed
(constitution I). It runs on a plain thread (network I/O only, no Qt); the GUI polls its
progress, and the background-work box shows the megabytes still to come. Enter downloads,
Escape declines (native dialog keys).
"""

from __future__ import annotations

import math
import threading
from collections.abc import Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from laica.imaging import model_download as md

if TYPE_CHECKING:
    from laica.ui.main_window import MainWindow

DOWNLOAD, LATER, NEVER = "download", "later", "never"
POLL_MS = 300


def explanation(sources: Sequence[md.Source]) -> str:
    mb = math.ceil(md.total_bytes(sources) / 1e6)
    return (
        "<h3>Download the description models?</h3>"
        "<p>To describe your photos in a sentence and find them by text, LAICA needs two AI models "
        f"that are not on this computer yet (about <b>{mb} MB</b>).</p>"
        "<ul>"
        "<li>The files come from GitHub (search model, OpenCLIP) and Hugging Face (caption model, "
        "Florence-2), and are checked before they are used.</li>"
        "<li>Nothing about your photos is sent. After the download, everything runs only on this "
        "computer, also offline.</li>"
        "<li>The models are stored in LAICA's own data folder, never in your photo folders.</li>"
        "</ul>"
    )


class ModelDownloadDialog(QDialog):
    """Returns ``answer``: DOWNLOAD, LATER or NEVER (only offered at start-up)."""

    def __init__(self, parent: QWidget | None, sources: Sequence[md.Source], startup: bool) -> None:
        super().__init__(parent)
        self.answer = LATER
        self.setWindowTitle("Description models")
        self.setModal(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        text = QLabel(explanation(sources))
        text.setWordWrap(True)
        text.setTextFormat(Qt.TextFormat.RichText)
        text.setMinimumWidth(460)
        lay.addWidget(text)
        row = QHBoxLayout()
        self.never_button: QPushButton | None = None
        if startup:
            self.never_button = QPushButton("Don't ask again")
            self.never_button.setToolTip("Settings ▸ AI and people can still download them")
            self.never_button.clicked.connect(lambda: self._answer(NEVER))
            row.addWidget(self.never_button)
        row.addStretch(1)
        self.later_button = QPushButton("Not now  Esc")
        self.later_button.clicked.connect(self.reject)
        self.download_button = QPushButton("Download  Enter")
        self.download_button.setDefault(True)
        self.download_button.clicked.connect(lambda: self._answer(DOWNLOAD))
        row.addWidget(self.later_button)
        row.addWidget(self.download_button)
        lay.addLayout(row)

    def _answer(self, answer: str) -> None:
        self.answer = answer
        self.accept()


class ModelDownloadController:
    def __init__(self, window: MainWindow) -> None:
        self.w = window
        self.answer_override: str | None = None  # tests answer the dialog
        self.opener = md._open  # noqa: SLF001  (tests replace the network)
        self.received = 0
        self.total = 0
        self._thread: threading.Thread | None = None
        self._cancel = False
        self._outcome: list[str] | BaseException | None = None
        self._timer = QTimer()
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)

    @property
    def running(self) -> bool:
        return self._thread is not None

    def remaining_mb(self) -> int:
        """For the background-work box (0 = nothing to download)."""
        return math.ceil(max(0, self.total - self.received) / 1e6) if self.running else 0

    # -- asking --------------------------------------------------------------------------------

    def offer(self, startup: bool = False) -> None:
        w = self.w
        if self.running:
            if not startup and w._confirm("Stop the download?",  # noqa: SLF001
                                          "The description models are being downloaded. Stop now? "
                                          "Files already complete are kept."):
                self._cancel = True
            return
        if startup and not (w.store.get_bool("descriptions.enabled")
                            and w.store.get_bool("descriptions.download_ask")):
            return
        sources = md.missing()
        if not sources:
            if not startup:
                w.notify("The description models are already installed", 3000)
            return
        answer = self.answer_override
        if answer is None:
            dialog = ModelDownloadDialog(w, sources, startup)
            w.registry.attach(dialog)
            dialog.exec()
            answer = dialog.answer if dialog.result() == QDialog.DialogCode.Accepted else LATER
        if answer == NEVER:
            w.store.set_setting("descriptions.download_ask", "false")
            w.notify("LAICA won't ask again; Settings ▸ AI and people can download the models", 5000)
        elif answer == DOWNLOAD:
            self.start(sources)

    # -- downloading ---------------------------------------------------------------------------

    def start(self, sources: Sequence[md.Source]) -> None:
        if self.running:
            return
        self.received, self.total = 0, md.total_bytes(sources)
        self._cancel = False
        self._outcome = None
        opener = self.opener

        def progress(n: int) -> None:
            self.received += n

        def run() -> None:
            try:
                self._outcome = md.download(sources, progress, lambda: self._cancel, opener=opener)
            except BaseException as exc:  # noqa: BLE001  (reported on the GUI thread)
                self._outcome = exc

        self._thread = threading.Thread(target=run, name="laica-model-download", daemon=True)
        self._thread.start()
        self._timer.start()
        self.w.notify(f"Downloading the description models ({math.ceil(self.total / 1e6)} MB)…", 4000)
        self.w._update_tasks()  # noqa: SLF001

    def cancel(self) -> None:
        self._cancel = True

    def wait(self, timeout: float | None = None) -> None:
        """Tests: until the thread has finished (then ``poll`` handles the outcome)."""
        if self._thread is not None:
            self._thread.join(timeout)

    def _poll(self) -> None:
        thread = self._thread
        if thread is None or thread.is_alive():
            return
        self._timer.stop()
        self._thread = None
        outcome, self._outcome = self._outcome, None
        w = self.w
        if isinstance(outcome, md.Cancelled):
            w.notify("Download stopped", 3000)
        elif isinstance(outcome, md.DownloadError):
            w.notify(f"{outcome} — try again from Settings ▸ AI and people", 8000)
        elif isinstance(outcome, BaseException):
            w.notify(f"The download failed: {outcome}", 8000)
        elif md.missing():
            w.notify("Some description models are still missing", 6000)
        else:
            w.models_installed()
        w._update_tasks()  # noqa: SLF001

    poll = _poll
