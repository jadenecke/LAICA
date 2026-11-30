"""The information sidebar: folder, progress, filter, group, the current photo and the view.

Everything LAICA knows about the shoot and the selected photo is shown here, in one place at the
right of the window, instead of in the status bar or as an overlay on the photo. The sidebar never
takes keyboard focus, so culling keys keep working while it is shown.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from laica.ui import theme

WIDTH = 272
PHOTO_LABELS = (
    "File", "Captured", "Camera", "Lens", "Focal length", "Aperture", "Shutter", "ISO", "Exposure",
    "Position", "Mark", "Rating",
)


@dataclass(frozen=True)
class InfoPanelContent:
    """What the sidebar's photo section shows (data-model.md InfoPanelContent)."""

    rows: tuple[tuple[str, str], ...]

    def value(self, label: str) -> str:
        return next(v for k, v in self.rows if k == label)


class ElidedLabel(QLabel):
    """One line of text, shortened with "…" to the available width; the full text is the tooltip."""

    def __init__(self, text: str = "", mode: Qt.TextElideMode = Qt.TextElideMode.ElideRight) -> None:
        super().__init__()
        self._full = text
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(20)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def set_full_text(self, text: str) -> None:
        if text != self._full:
            self._full = text
            self._elide()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        shown = self.fontMetrics().elidedText(self._full, self._mode, max(20, self.width()))
        self.setText(shown)
        self.setToolTip(self._full if shown != self._full else "")


def _heading(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setObjectName("sidebarHeading")
    return label


def _rule() -> QFrame:
    line = QFrame()
    line.setObjectName("sidebarRule")
    line.setFixedHeight(1)
    return line


class Sidebar(QScrollArea):
    def __init__(self, size_slider: QSlider) -> None:
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(WIDTH)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        body = QWidget()
        body.setObjectName("sidebarBody")
        body.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)

        # Folder
        lay.addWidget(_heading("Folder"))
        self.folder_name = ElidedLabel("No folder open")
        self.folder_name.setObjectName("sidebarTitle")
        self.folder_path = ElidedLabel("", Qt.TextElideMode.ElideMiddle)
        self.folder_path.setObjectName("dim")
        self.folder_count = QLabel("")
        self.folder_count.setObjectName("dim")
        for w in (self.folder_name, self.folder_path, self.folder_count):
            lay.addWidget(w)
        lay.addSpacing(8)
        lay.addWidget(_rule())

        # Progress
        lay.addSpacing(6)
        lay.addWidget(_heading("Progress"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(3)
        self.count_labels: dict[str, QLabel] = {}
        for row, (name, symbol, color) in enumerate((
            ("Kept", "✓", theme.KEEP), ("Rejected", "✕", theme.REJECT),
            ("Unmarked", "○", theme.TEXT_DIM), ("Rated", "★", theme.STAR),
        )):
            label = QLabel(f"<span style='color:{color}'>{symbol}</span>&nbsp;&nbsp;{name}")
            value = QLabel("—")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(label, row, 0)
            grid.addWidget(value, row, 1)
            self.count_labels[name] = value
        lay.addLayout(grid)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        lay.addSpacing(4)
        lay.addWidget(self.progress)
        self.progress_text = QLabel("")
        self.progress_text.setObjectName("dim")
        lay.addWidget(self.progress_text)

        # Filter (only while one is active)
        self.filter_box = QWidget()
        fl = QVBoxLayout(self.filter_box)
        fl.setContentsMargins(0, 8, 0, 0)
        fl.setSpacing(4)
        fl.addWidget(_rule())
        fl.addSpacing(6)
        fl.addWidget(_heading("Filter"))
        self.filter_label = QLabel("")
        self.filter_label.setWordWrap(True)
        fl.addWidget(self.filter_label)
        self.filter_box.hide()
        lay.addWidget(self.filter_box)

        # Group (feature 003, FR-038)
        lay.addSpacing(8)
        lay.addWidget(_rule())
        lay.addSpacing(6)
        lay.addWidget(_heading("Group"))
        self.group_name = ElidedLabel("—")
        self.group_name.setObjectName("sidebarTitle")
        self.group_position = QLabel("")
        self.group_counts = QLabel("")
        self.group_counts.setObjectName("dim")
        self.group_note = QLabel("")
        self.group_note.setObjectName("dim")
        self.group_note.setWordWrap(True)
        for w in (self.group_name, self.group_position, self.group_counts, self.group_note):
            lay.addWidget(w)

        # Photo
        lay.addSpacing(8)
        lay.addWidget(_rule())
        lay.addSpacing(6)
        lay.addWidget(_heading("Photo"))
        self.photo_grid = QGridLayout()
        self.photo_grid.setHorizontalSpacing(12)
        self.photo_grid.setVerticalSpacing(3)
        self.photo_grid.setColumnStretch(1, 1)
        self.photo_values: dict[str, ElidedLabel] = {}
        for row, name in enumerate(PHOTO_LABELS):
            label = QLabel(name)
            label.setObjectName("dim")
            value = ElidedLabel("—", Qt.TextElideMode.ElideMiddle if name == "File" else Qt.TextElideMode.ElideRight)
            self.photo_grid.addWidget(label, row, 0, Qt.AlignmentFlag.AlignTop)
            self.photo_grid.addWidget(value, row, 1)
            self.photo_values[name] = value
        lay.addLayout(self.photo_grid)
        self.photo: InfoPanelContent | None = None

        # View
        lay.addSpacing(8)
        lay.addWidget(_rule())
        lay.addSpacing(6)
        lay.addWidget(_heading("View"))
        self.view_label = QLabel("")
        lay.addWidget(self.view_label)
        self.size_row = QWidget()
        sl = QVBoxLayout(self.size_row)
        sl.setContentsMargins(0, 4, 0, 0)
        sl.setSpacing(2)
        size_label = QLabel("Thumbnail size")
        size_label.setObjectName("dim")
        sl.addWidget(size_label)
        size_slider.setFixedWidth(WIDTH - 40)
        sl.addWidget(size_slider)
        lay.addWidget(self.size_row)
        lay.addStretch(1)
        self.setWidget(body)

    # -- content -------------------------------------------------------------------------

    def set_folder(self, name: str | None, path: str = "", count: int = 0) -> None:
        if name is None:
            self.folder_name.set_full_text("No folder open")
            self.folder_path.set_full_text("")
            self.folder_count.setText("")
            return
        self.folder_name.set_full_text(name)
        self.folder_path.set_full_text(path)
        self.folder_count.setText(f"{count} photo{'' if count == 1 else 's'}")

    def set_counts(self, kept: int, rejected: int, unmarked: int, rated: int) -> None:
        total = kept + rejected + unmarked
        for name, n in (("Kept", kept), ("Rejected", rejected), ("Unmarked", unmarked), ("Rated", rated)):
            self.count_labels[name].setText(str(n) if total else "—")
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(kept + rejected)
        self.progress_text.setText(f"{kept + rejected} of {total} decided" if total else "")

    def set_filter(self, text: str | None) -> None:
        self.filter_label.setText(text or "")
        self.filter_box.setVisible(bool(text))

    def set_photo(self, info: InfoPanelContent | None) -> None:
        if info == self.photo:
            return
        self.photo = info
        values = dict(info.rows) if info is not None else {}
        for name, label in self.photo_values.items():
            label.set_full_text(values.get(name, "—"))

    def set_group(self, name: str | None, position: str = "", counts: str = "", note: str = "") -> None:
        """The current photo's group (``name`` None: no group shown, ``note`` says why)."""
        self.group_name.set_full_text(name or "—")
        self.group_position.setText(position)
        self.group_position.setVisible(bool(position))
        self.group_counts.setText(counts)
        self.group_counts.setVisible(bool(counts))
        self.group_note.setText(note)
        self.group_note.setVisible(bool(note))

    def set_view(self, text: str, gallery: bool) -> None:
        self.view_label.setText(text)
        self.size_row.setVisible(gallery)
