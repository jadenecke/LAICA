"""The information sidebar: folder, progress, filter, group, the current photo and the view.

Everything LAICA knows about the shoot and the selected photo is shown here, in one place at the
right of the window, instead of in the status bar or as an overlay on the photo. The sidebar never
takes keyboard focus, so culling keys keep working while it is shown.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from laica.ui import theme

WIDTH = 272
# Filter chips (feature 003, research G14): label → what it filters.
FILTER_CHIPS = ("Kept", "Rejected", "Unmarked", "Unrated", "Clear", "★1", "★2", "★3", "★4", "★5")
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


class GroupNameEdit(QLineEdit):
    """The current group's name, editable in place (feature 003 US5, FR-035).

    It takes focus only by F2, a click, or a double-click on the gallery's name pill (never by
    Tab), so culling keys keep working. Enter, or leaving the field in any other way (a click
    elsewhere, Tab, a window switch), emits ``committed`` once if the text changed (empty text:
    back to the suggested name); Esc restores the name and emits ``cancelled``.
    """

    committed = Signal(str)
    cancelled = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("groupName")
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setFrame(False)
        self.setToolTip("Group name — F2 or click to rename, Enter saves, Esc cancels")
        self._full = ""
        self.group_id: str | None = None  # the group being shown
        self.editing_group: str | None = None  # the group whose name is being edited
        self._closing = False

    def full_text(self) -> str:
        return self._full

    def set_full_text(self, text: str) -> None:
        self._full = text
        if not self.hasFocus():
            self.setText(text)
            self.setCursorPosition(0)

    def start(self) -> None:
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self.selectAll()

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.editing_group = self.group_id
        self._closing = False

    def _commit(self) -> None:
        if self._closing:
            return
        self._closing = True
        text = self.text().strip()
        if text != self._full.strip():
            self.committed.emit(text)
        else:
            self.cancelled.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._commit()
            self.clearFocus()
            return
        if event.key() == Qt.Key.Key_Escape:
            self._closing = True
            self.setText(self._full)
            self.clearFocus()
            self.cancelled.emit()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self._commit()  # leaving the field keeps the new name (nothing if Enter/Esc already did)
        self.setCursorPosition(0)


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
    filter_clicked = Signal(str)  # a filter chip's label (FILTER_CHIPS)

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

        # Filter: clickable chips (feature 003, FR-040) and what is shown
        self.filter_box = QWidget()
        fl = QVBoxLayout(self.filter_box)
        fl.setContentsMargins(0, 8, 0, 0)
        fl.setSpacing(4)
        fl.addWidget(_rule())
        fl.addSpacing(6)
        fl.addWidget(_heading("Filter"))
        self.filter_chips: dict[str, QPushButton] = {}
        for names in (FILTER_CHIPS[:3], FILTER_CHIPS[5:], FILTER_CHIPS[3:5]):
            row = QHBoxLayout()
            row.setSpacing(4)
            for name in names:
                chip = QPushButton(name)
                chip.setObjectName("chip")
                chip.setCheckable(name != "Clear")
                chip.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # culling keys keep working
                chip.setCursor(Qt.CursorShape.PointingHandCursor)
                chip.clicked.connect(lambda _checked=False, n=name: self.filter_clicked.emit(n))
                row.addWidget(chip)
                self.filter_chips[name] = chip
            row.addStretch(1)
            fl.addLayout(row)
        self.filter_label = QLabel("All photos")
        self.filter_label.setObjectName("dim")
        self.filter_label.setMinimumHeight(2 * self.filter_label.fontMetrics().lineSpacing() + 4)
        fl.addWidget(self.filter_label)
        lay.addWidget(self.filter_box)

        # Group (feature 003, FR-038)
        lay.addSpacing(8)
        lay.addWidget(_rule())
        lay.addSpacing(6)
        lay.addWidget(_heading("Group"))
        self.group_name = GroupNameEdit()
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

    def set_filter(self, text: str | None, active: tuple[str, ...] = ()) -> None:
        """What the filter shows (``None``: all photos) and which chips are on."""
        self.filter_label.setText(text or "All photos")
        for name, chip in self.filter_chips.items():
            chip.setChecked(name in active)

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
        self.group_name.setEnabled(name is not None)
        self.group_position.setText(position)
        self.group_position.setVisible(bool(position))
        self.group_counts.setText(counts)
        self.group_counts.setVisible(bool(counts))
        self.group_note.setText(note)
        self.group_note.setVisible(bool(note))

    def set_view(self, text: str, gallery: bool) -> None:
        self.view_label.setText(text)
        self.size_row.setVisible(gallery)
