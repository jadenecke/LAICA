"""The information sidebar: folder, progress, filter, group, the current photo and the view.

Everything LAICA knows about the shoot and the selected photo is shown here, in one place at the
right of the window, instead of in the status bar or as an overlay on the photo. The sidebar never
takes keyboard focus, so culling keys keep working while it is shown.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from laica.ui import theme
from laica.ui.histogram import Histogram, HistogramWidget
from laica.ui.people_section import PeopleSection

WIDTH = 272
PEOPLE_HEIGHT = 240  # the People section's height until the user drags it
# Filter chips (feature 003, research G14): label → what it filters.
FILTER_CHIPS = ("Kept", "Rejected", "Unmarked", "Unrated", "Clear", "★1", "★2", "★3", "★4", "★5",
                "HDR", "Brackets", "Panoramas", "Plain",  # feature 004: type chips
                "Suggested")  # feature 006: "Suggested to remove"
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


class _Grip(QWidget):
    """The separator below a section: drag it to make the section taller or smaller,
    double-click it for the section's natural height."""

    def __init__(self, area: _SectionArea, on_change: Callable[[], None]) -> None:
        super().__init__()
        self.area = area
        self.on_change = on_change
        self.setFixedHeight(11)
        self.setCursor(Qt.CursorShape.SplitVCursor)
        self.setToolTip("Drag to resize · double-click: natural size")
        self._hover = False
        self._start: tuple[float, int] | None = None

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = (event.globalPosition().y(), self.area.height())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._start is not None:
            y0, h0 = self._start
            self.area.set_height(round(h0 + event.globalPosition().y() - y0))

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:  # noqa: N802
        if self._start is not None:
            self._start = None
            self.on_change()

    def mouseDoubleClickEvent(self, _event: QMouseEvent) -> None:  # noqa: N802
        self._start = None
        self.area.set_height(None)
        self.on_change()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        y = self.height() // 2
        p.fillRect(16, y - (1 if self._hover else 0), self.width() - 32, 2 if self._hover else 1,
                   QColor(theme.ACCENT if self._hover else theme.BORDER))
        p.end()


class _SectionArea(QScrollArea):
    """One section. At its natural height it shows all of its content; given a height (dragged),
    it keeps it and scrolls its content when that is taller."""

    def __init__(self, body: QWidget, minimum: int, natural: int | None = None) -> None:
        super().__init__()
        self.setObjectName("sidebarSectionArea")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidget(body)
        body.installEventFilter(self)
        self.minimum = minimum
        self.natural = natural  # a default height instead of the content's (People)
        self.custom: int | None = None

    def set_height(self, height: int | None) -> None:
        self.custom = None if height is None else max(self.minimum, height)
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802
        body = self.widget()
        h = self.custom if self.custom is not None else self.natural if self.natural is not None \
            else body.sizeHint().height() if body is not None else self.minimum
        return QSize(WIDTH, max(self.minimum, h))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # No minimum width: the section must fit beside the sidebar's own scroll bar, or its
        # scroll bar would be pushed out of sight (and the content cut off at the right).
        return QSize(0, self.sizeHint().height())

    def _update_bar(self) -> None:
        """The scroll bar shows exactly when the content is taller than the section."""
        body = self.widget()
        taller = body is not None and body.minimumSizeHint().height() > self.height()
        policy = Qt.ScrollBarPolicy.ScrollBarAlwaysOn if taller else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        if self.verticalScrollBarPolicy() != policy:
            self.setVerticalScrollBarPolicy(policy)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_bar()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.LayoutRequest:
            if self.custom is None:
                self.updateGeometry()  # the content changed: follow its natural height
            self._update_bar()
        return super().eventFilter(watched, event)


class Sidebar(QScrollArea):
    """Sections one below the other; dragging the separator below a section sets its height (its
    content scrolls when taller), the sidebar scrolls as a whole. ``sizes_changed`` reports the
    dragged heights (title → px) for the preferences; ``restore_layout`` applies them."""

    filter_clicked = Signal(str)  # a filter chip's label (FILTER_CHIPS)
    sizes_changed = Signal(dict)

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
        self._lay = QVBoxLayout(body)
        self._lay.setContentsMargins(0, 8, 0, 8)
        self._lay.setSpacing(0)
        self.sections: dict[str, _SectionArea] = {}

        # Folder
        lay = self._section("Folder")
        self.folder_name = ElidedLabel("No folder open")
        self.folder_name.setObjectName("sidebarTitle")
        self.folder_path = ElidedLabel("", Qt.TextElideMode.ElideMiddle)
        self.folder_path.setObjectName("dim")
        self.folder_count = QLabel("")
        self.folder_count.setObjectName("dim")
        for w in (self.folder_name, self.folder_path, self.folder_count):
            lay.addWidget(w)

        # Progress
        lay = self._section("Progress")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(3)
        self.count_labels: dict[str, QLabel] = {}
        for row, (name, symbol, color) in enumerate((
            ("Kept", "✓", theme.KEEP), ("Rejected", "✕", theme.REJECT),
            ("Unmarked", "○", theme.TEXT_DIM), ("Rated", "★", theme.STAR),
            ("Suggested to remove", "?", theme.SUGGEST),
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
        fl = self._section("Filter")
        self.filter_box = self.sections["Filter"]
        self.filter_chips: dict[str, QPushButton] = {}
        for names in (FILTER_CHIPS[:3], FILTER_CHIPS[5:10], FILTER_CHIPS[10:], FILTER_CHIPS[3:5]):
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

        # Group (feature 003, FR-038)
        lay = self._section("Group")
        self.group_name = ElidedLabel("—")
        self.group_name.setObjectName("sidebarTitle")
        self.group_name.setToolTip("F2 or a double-click on the group's name in the gallery renames it")
        self.group_position = QLabel("")
        self.group_counts = QLabel("")
        self.group_counts.setObjectName("dim")
        self.group_note = QLabel("")
        self.group_note.setObjectName("dim")
        self.group_note.setWordWrap(True)
        for w in (self.group_name, self.group_position, self.group_counts, self.group_note):
            lay.addWidget(w)

        # People (feature 005): the folder's persons and unnamed face clusters; takes the extra
        # height when the window grows
        lay = self._section("People", stretch=True)
        self.people = PeopleSection()
        lay.addWidget(self.people, 1)

        # Type (feature 004, FR-005): what the photo is and what the camera recorded
        lay = self._section("Type")
        self.type_title = ElidedLabel("—")
        self.type_origin = QLabel("")
        self.type_origin.setObjectName("dim")
        self.type_evidence = QLabel("")
        self.type_evidence.setObjectName("dim")
        self.type_evidence.setWordWrap(True)
        for w in (self.type_title, self.type_origin, self.type_evidence):
            lay.addWidget(w)

        # Histogram of the current photo (feature 006 change request)
        lay = self._section("Histogram")
        self.histogram = HistogramWidget()
        lay.addWidget(self.histogram)
        self.histogram_note = QLabel("")
        self.histogram_note.setObjectName("dim")
        lay.addWidget(self.histogram_note)

        # Photo
        lay = self._section("Photo")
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
        lay = self._section("View")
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
        self._lay.addStretch(1)
        self.setWidget(body)

    def _section(self, title: str, stretch: bool = False) -> QVBoxLayout:
        """One resizable section (its heading and content) and the separator below it."""
        body = QWidget()
        body.setObjectName("sidebarSection")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(16, 4, 16, 4)
        lay.setSpacing(6)
        heading = _heading(title)
        lay.addWidget(heading)
        out = QVBoxLayout()
        out.setContentsMargins(0, 0, 0, 0)
        out.setSpacing(6)
        lay.addLayout(out, 1 if stretch else 0)
        if not stretch:
            lay.addStretch(1)
        area = _SectionArea(body, heading.sizeHint().height() + 8, PEOPLE_HEIGHT if stretch else None)
        self._lay.addWidget(area)
        self._lay.addWidget(_Grip(area, self._changed))
        self.sections[title] = area
        return out

    def _changed(self) -> None:
        self.sizes_changed.emit(self.layout_sizes())

    def layout_sizes(self) -> dict[str, int]:
        """The dragged heights (sections at their natural height are left out)."""
        return {t: a.custom for t, a in self.sections.items() if a.custom is not None}

    def restore_layout(self, sizes: dict[str, int]) -> None:
        for title, area in self.sections.items():
            h = sizes.get(title)
            area.set_height(int(h) if isinstance(h, int | float) else None)

    def reset_layout(self) -> None:
        """Every section at its natural height again."""
        self.restore_layout({})
        self._changed()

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

    def set_counts(self, kept: int, rejected: int, unmarked: int, rated: int, suggested: int = 0) -> None:
        total = kept + rejected + unmarked
        for name, n in (("Kept", kept), ("Rejected", rejected), ("Unmarked", unmarked), ("Rated", rated),
                        ("Suggested to remove", suggested)):
            self.count_labels[name].setText(str(n) if total else "—")
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(kept + rejected)
        self.progress_text.setText(f"{kept + rejected} of {total} decided" if total else "")

    def set_filter(self, text: str | None, active: tuple[str, ...] = ()) -> None:
        """What the filter shows (``None``: all photos) and which chips are on."""
        self.filter_label.setText(text or "All photos")
        for name, chip in self.filter_chips.items():
            chip.setChecked(name in active)

    def set_histogram(self, data: Histogram | None) -> None:
        self.histogram.set_data(data)
        if data is None:
            self.histogram_note.setText("")
            return
        parts = []
        if data.shadows >= 0.005:
            parts.append(f"shadows clipped {data.shadows * 100:.1f} %")
        if data.highlights >= 0.005:
            parts.append(f"highlights clipped {data.highlights * 100:.1f} %")
        self.histogram_note.setText(" · ".join(parts) if parts else "no clipping")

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

    def set_type(self, title: str | None, origin: str = "", evidence: tuple[str, ...] = ()) -> None:
        """The current photo's type (feature 004): description, origin and the camera's markings."""
        self.type_title.set_full_text(title or "—")
        self.type_origin.setText(origin)
        self.type_origin.setVisible(bool(origin))
        self.type_evidence.setText("\n".join(evidence))
        self.type_evidence.setVisible(bool(evidence))

    def set_view(self, text: str, gallery: bool) -> None:
        self.view_label.setText(text)
        self.size_row.setVisible(gallery)
