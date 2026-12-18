"""Folder-wide information in the status bar (change request): compact items on the right, each
with a small detail box on click or by its key.

- Folder: the folder's name; the box shows its path and number of photos.
- Culling progress: symbols and numbers only (✓ kept, ✕ rejected, ○ unmarked, ★ rated,
  ? suggested to remove); the box names them and shows how much is decided.
- Background work: what LAICA is still doing (reading photo details, grouping, panorama shifts,
  faces, photo quality, subjects) with a progress bar; hidden once everything is done. The box
  lists every step of the folder's analysis in order: done (✓), running (with its own bar) and
  still waiting for an earlier step.

- View (feature 008): the view mode and the thumbnail size / zoom; the box has the view text and
  the thumbnail size slider.
- Filter (feature 008): the active filters in short; the box has the filter chips and what is
  shown.

Photo-specific information stays in the sidebar. The detail boxes look like the key hints panel.
The view and filter boxes are built once (their controls keep their state); the others are built
when opened.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from laica.ui import theme
from laica.ui.sidebar import ElidedLabel

COUNTS = (("Kept", "✓", theme.KEEP), ("Rejected", "✕", theme.REJECT), ("Unmarked", "○", theme.TEXT_DIM),
          ("Rated", "★", theme.STAR), ("Suggested to remove", "?", theme.SUGGEST))
# Filter chips (feature 003, research G14; moved from the sidebar in feature 008), in rows.
FILTER_CHIP_ROWS = (("Kept", "Rejected", "Unmarked"), ("★1", "★2", "★3", "★4", "★5"),
                    ("HDR", "Brackets", "Panoramas"), ("Plain", "Suggested"), ("Unrated", "Clear"))
FILTER_CHIPS = tuple(n for row in FILTER_CHIP_ROWS for n in row)
POPUP_STYLE = (f"QFrame#statusPopup {{ background: rgba(13, 14, 16, 235); border: 1px solid {theme.BORDER};"
               f" border-radius: 8px; }} QFrame#statusPopup QLabel {{ padding: 0; }}")
ITEM_STYLE = (f"QLabel#statusItem {{ background: transparent; border: 1px solid transparent; border-radius: 5px;"
              f" padding: 1px 8px; color: {theme.TEXT_DIM}; font-size: 12px; }}"
              f" QLabel#statusItem:hover {{ border-color: {theme.BORDER}; color: {theme.TEXT}; }}")


class StatusPopup(QFrame):
    """A small detail box above the status bar; closes on a click outside or Escape."""

    def __init__(self, parent: QWidget, title: str) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("statusPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setStyleSheet(POPUP_STYLE)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 10, 14, 12)
        self.lay.setSpacing(6)
        heading = QLabel(title.upper())
        heading.setObjectName("sidebarHeading")
        self.lay.addWidget(heading)

    def show_above(self, anchor: QWidget) -> None:
        self.adjustSize()
        pos = anchor.mapToGlobal(QPoint(anchor.width() - self.width(), -self.height() - 6))
        self.move(max(0, pos.x()), pos.y())
        self.show()


class StatusItem(QLabel):
    """A clickable status-bar item (rich text: symbols in colour)."""

    clicked = Signal()

    def __init__(self, tooltip: str) -> None:
        super().__init__("")
        self.setObjectName("statusItem")
        self.setStyleSheet(ITEM_STYLE)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


@dataclass
class Task:
    """One kind of background work: ``total`` grows as work is queued, ``done`` = total − pending."""

    name: str
    total: int = 0
    pending: int = 0

    @property
    def done(self) -> int:
        return max(0, self.total - self.pending)


@dataclass(frozen=True)
class Stage:
    """One step of the folder's analysis as listed in the detail box."""

    name: str
    state: str  # "done", "running" or "waiting"
    done: int = 0
    total: int = 0


class TaskTracker:
    """Follows the pending counts of the background work (polled while anything runs).

    ``waiting`` (optional, per task name): the step will still run for this folder but has not
    started yet (it waits for an earlier step); such steps are listed as waiting."""

    def __init__(self, sources: dict[str, Callable[[], int]],
                 waiting: dict[str, Callable[[], bool]] | None = None,
                 totals: dict[str, Callable[[], int]] | None = None) -> None:
        self.sources = sources
        self.waiting = waiting or {}
        # Optional, per task: the whole amount of work, so earlier sessions' progress counts too
        # (a reopened folder shows 375 of 6,000, not 100 of 5,725).
        self.totals = totals or {}
        self.tasks: dict[str, Task] = {}
        self.finished: dict[str, Task] = {}  # steps that ran and completed since the folder opened

    def update(self) -> list[Task]:
        for name, pending_of in self.sources.items():
            pending = max(0, int(pending_of()))
            task = self.tasks.get(name)
            if pending == 0:
                gone = self.tasks.pop(name, None)
                if gone is not None:
                    prev = self.finished.get(name)
                    total = gone.total + (prev.total if prev is not None and name not in self.totals else 0)
                    self.finished[name] = Task(name, total, 0)
                continue
            if task is None:
                task = self.tasks[name] = Task(name, pending, pending)
            elif pending > task.pending:
                task.total += pending - task.pending  # more work was queued
            task.pending = pending
            total_of = self.totals.get(name)
            whole = int(total_of()) if total_of is not None else 0
            if whole >= pending and whole > 0:  # known: earlier sessions' work counts as done
                task.total = whole
        return [self.tasks[n] for n in self.sources if n in self.tasks]

    def stages(self) -> list[Stage]:
        """Every step in order: running, waiting for an earlier step, or done (since the folder
        opened). Steps that neither ran nor will run are left out."""
        out: list[Stage] = []
        for name in self.sources:
            task = self.tasks.get(name)
            if task is not None:
                out.append(Stage(name, "running", task.done, task.total))
                continue
            wait = self.waiting.get(name)
            if wait is not None and wait():
                out.append(Stage(name, "waiting"))
            elif name in self.finished:
                f = self.finished[name]
                out.append(Stage(name, "done", f.total, f.total))
        return out

    def reset(self) -> None:
        self.tasks.clear()
        self.finished.clear()


class StatusPanel(QWidget):
    """The status bar's right side: view, filter, background work, folder, culling progress."""

    filter_clicked = Signal(str)  # a filter chip's label (FILTER_CHIPS)

    def __init__(self, parent: QWidget, shortcut: Callable[[str], str] = lambda _a: "") -> None:
        super().__init__(parent)
        self.window_ = parent
        self.shortcut = shortcut
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(2)
        # Feature 008: view and filters (moved from the sidebar)
        self.view_item = StatusItem("View (click for details)")
        self.view_item.clicked.connect(self.show_view)
        lay.addWidget(self.view_item)
        self.filter_item = StatusItem("Filter (click for details)")
        self.filter_item.clicked.connect(self.show_filters)
        lay.addWidget(self.filter_item)
        self._build_view_box()
        self._build_filter_box()
        self.tasks_item = StatusItem("Background work (click for details)")
        self.tasks_bar = QProgressBar()
        self.tasks_bar.setTextVisible(False)
        self.tasks_bar.setFixedSize(70, 4)
        self.tasks_item.clicked.connect(self.show_tasks)
        lay.addWidget(self.tasks_bar)
        lay.addWidget(self.tasks_item)
        # Feature 013: shown during an anonymous session
        self.anonymous_item = StatusItem("Anonymous session: stored only in its dataset file (click for details)")
        self.anonymous_item.setText("◐  Anonymous")
        self.anonymous_item.clicked.connect(self.show_anonymous)
        self.anonymous_item.hide()
        lay.addWidget(self.anonymous_item)
        self.dataset_path = ""
        self.folder_item = StatusItem("The open folder (click for details)")
        self.folder_item.clicked.connect(self.show_folder)
        lay.addWidget(self.folder_item)
        self.counts_item = StatusItem("Culling progress (click for details)")
        self.counts_item.clicked.connect(self.show_progress)
        lay.addWidget(self.counts_item)
        # Values (also read by the tests).
        self.folder_name = ElidedLabel("No folder open")
        self.folder_path = ""
        self.folder_count = 0
        self.folder_subfolders: list[tuple[str, int]] = []
        self.folder_unreadable: list[str] = []
        self.counts: dict[str, int] = {name: 0 for name, _s, _c in COUNTS}
        self.count_labels: dict[str, QLabel] = {name: QLabel("—") for name, _s, _c in COUNTS}
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress_text = QLabel("")
        self.task_list: list[Task] = []
        self.stage_list: list[Stage] = []
        self.popup: StatusPopup | None = None
        self.set_folder(None)
        self.set_counts(0, 0, 0, 0)
        self.set_tasks([])

    # -- view and filter boxes (feature 008) ------------------------------------------------------

    def _build_view_box(self) -> None:
        box = StatusPopup(self.window_, "View")
        box.setProperty("kind", "view")
        self.view_box = box
        self.view_label = QLabel("")
        box.lay.addWidget(self.view_label)
        self.size_row = QWidget()
        sl = QVBoxLayout(self.size_row)
        sl.setContentsMargins(0, 4, 0, 0)
        sl.setSpacing(2)
        size_label = QLabel("Thumbnail size")
        size_label.setObjectName("dim")
        sl.addWidget(size_label)
        box.lay.addWidget(self.size_row)
        self._view_note = QLabel("")
        self._view_note.setObjectName("dim")
        box.lay.addWidget(self._view_note)
        box.setMinimumWidth(260)

    def attach_size_slider(self, slider: QSlider) -> None:
        """The gallery's thumbnail size slider lives in the view box."""
        slider.setFixedWidth(220)
        layout = self.size_row.layout()
        assert layout is not None
        layout.addWidget(slider)

    def _build_filter_box(self) -> None:
        box = StatusPopup(self.window_, "Filter")
        box.setProperty("kind", "filters")
        self.filter_box = box
        self.filter_chips: dict[str, QPushButton] = {}
        for names in FILTER_CHIP_ROWS:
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
            box.lay.addLayout(row)
        self.filter_label = QLabel("All photos")
        self.filter_label.setObjectName("dim")
        self.filter_label.setWordWrap(True)
        box.lay.addWidget(self.filter_label)
        self._filter_note = QLabel("")
        self._filter_note.setObjectName("dim")
        box.lay.addWidget(self._filter_note)
        box.setMinimumWidth(280)

    def set_view(self, text: str, gallery: bool, short: str = "") -> None:
        """The view: full text in the box, ``short`` on the item (feature 008)."""
        self.view_label.setText(text)
        self.size_row.setVisible(gallery)
        self.view_item.setText(short or text)
        self.view_item.setVisible(bool(short or text))

    def set_filter(self, text: str | None, active: tuple[str, ...] = (), short: str = "") -> None:
        """What the filter shows (``None``: all photos), which chips are on, the item's short text."""
        self.filter_label.setText(text or "All photos")
        for name, chip in self.filter_chips.items():
            chip.setChecked(name in active)
        if text:
            self.filter_item.setText(f"⏷  {short or text.splitlines()[0]}")
            self.filter_item.setStyleSheet("")
        else:
            self.filter_item.setText("⏷  All")
        self.filter_item.setProperty("active", bool(text))

    def _show_persistent(self, box: StatusPopup, anchor: QWidget, action: str, note: QLabel) -> None:
        if self.popup is not None and self.popup is not box:
            self.popup.close()
        self.popup = box
        key = self.shortcut(action)
        note.setText(f"{key} opens this box · Esc closes" if key else "")
        note.setVisible(bool(key))
        box.show_above(anchor if anchor.isVisible() else self)

    def show_view(self) -> None:
        if self.view_box.isVisible():
            self.view_box.close()
            return
        self._show_persistent(self.view_box, self.view_item, "status.view", self._view_note)

    def show_filters(self) -> None:
        if self.filter_box.isVisible():
            self.filter_box.close()
            return
        self._show_persistent(self.filter_box, self.filter_item, "status.filters", self._filter_note)

    # -- values ----------------------------------------------------------------------------------

    def set_folder(self, name: str | None, path: str = "", count: int = 0,
                   subfolders: list[tuple[str, int]] | None = None, unreadable: list[str] | None = None) -> None:
        """``subfolders`` (feature 012): (heading name, photo count) per folder with photos, in
        gallery order; ``unreadable``: folders that could not be read."""
        self.folder_name.set_full_text(name or "No folder open")
        self.folder_path = path
        self.folder_count = count
        self.folder_subfolders = list(subfolders or [])
        self.folder_unreadable = list(unreadable or [])
        self.folder_item.setText(f"▣  {name}" if name else "No folder open")
        self.folder_item.setVisible(name is not None)

    def set_counts(self, kept: int, rejected: int, unmarked: int, rated: int, suggested: int = 0) -> None:
        values = {"Kept": kept, "Rejected": rejected, "Unmarked": unmarked, "Rated": rated,
                  "Suggested to remove": suggested}
        total = kept + rejected + unmarked
        self.counts = values
        for name, n in values.items():
            self.count_labels[name].setText(str(n) if total else "—")
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(kept + rejected)
        self.progress_text.setText(f"{kept + rejected} of {total} decided" if total else "")
        parts = [f"<span style='color:{c}'>{s}</span> {values[n]}" for n, s, c in COUNTS
                 if n != "Suggested to remove" or values[n]]
        self.counts_item.setText("&nbsp;&nbsp;&nbsp;".join(parts) if total else "")
        self.counts_item.setVisible(bool(total))

    def _counts_label(self) -> QLabel:
        return self.counts_item

    def set_tasks(self, tasks: list[Task], stages: list[Stage] | None = None) -> None:
        self.task_list = tasks
        self.stage_list = stages if stages is not None else [Stage(t.name, "running", t.done, t.total) for t in tasks]
        waiting = [st for st in self.stage_list if st.state == "waiting"]
        busy = bool(tasks) or bool(waiting)
        self.tasks_item.setVisible(busy)
        self.tasks_bar.setVisible(busy)
        if not busy:
            if self.popup is not None and self.popup.isVisible() and self.popup.property("kind") == "tasks":
                self.popup.close()  # all done: the box closes with the item
            return
        total = sum(t.total for t in tasks)
        done = sum(t.done for t in tasks)
        self.tasks_bar.setRange(0, max(1, total))
        self.tasks_bar.setValue(done)
        more_n = len(tasks) - 1 + len(waiting)
        more = f"  +{more_n}" if more_n > 0 else ""
        if tasks:
            first = tasks[0]
            self.tasks_item.setText(f"⟳  {first.name} {first.done}/{first.total}{more}")
        else:
            self.tasks_item.setText(f"⟳  Waiting: {waiting[0].name}{f'  +{len(waiting) - 1}' if len(waiting) > 1 else ''}")
        if self.popup is not None and self.popup.isVisible() and self.popup.property("kind") == "tasks":
            rows = self.popup.property("rows") or []
            if [(name, state) for name, state, _l, _b in rows] == [(st.name, st.state) for st in self.stage_list]:
                for (_n, _s, label, bar), st in zip(rows, self.stage_list, strict=True):  # live, in place
                    label.setText(self._stage_text(st))
                    if bar is not None:
                        bar.setRange(0, max(1, st.total))
                        bar.setValue(st.done)
            else:
                self.show_tasks()

    # -- detail boxes ----------------------------------------------------------------------------

    def _open(self, kind: str, title: str, anchor: QWidget) -> StatusPopup:
        if self.popup is not None:
            self.popup.close()
            if self.popup in (self.view_box, self.filter_box):
                self.popup = None  # the persistent boxes stay (hidden)
        popup = StatusPopup(self.window_, title)
        popup.setProperty("kind", kind)
        self.popup = popup
        return popup

    def _key_note(self, popup: StatusPopup, action: str) -> None:
        key = self.shortcut(action)
        if key:
            note = QLabel(f"{key} opens this box · Esc closes")
            note.setObjectName("dim")
            popup.lay.addWidget(note)

    def show_folder(self) -> None:
        popup = self._open("folder", "Folder", self.folder_item)
        name = QLabel(self.folder_name.full_text())
        name.setObjectName("sidebarTitle")
        popup.lay.addWidget(name)
        path = QLabel(self.folder_path)
        path.setObjectName("dim")
        path.setWordWrap(True)
        path.setMaximumWidth(420)
        path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        popup.lay.addWidget(path)
        n = self.folder_count
        popup.lay.addWidget(QLabel(f"{n} photo{'' if n == 1 else 's'}"))
        if self.folder_subfolders:  # feature 012: the folders with their photos
            grid = QGridLayout()
            grid.setHorizontalSpacing(16)
            for i, (folder, count) in enumerate(self.folder_subfolders):
                grid.addWidget(QLabel(folder), i, 0)
                num = QLabel(str(count))
                num.setAlignment(Qt.AlignmentFlag.AlignRight)
                grid.addWidget(num, i, 1)
            popup.lay.addLayout(grid)
        for folder in self.folder_unreadable:
            note = QLabel(f"Could not be read: {folder}")
            note.setObjectName("dim")
            popup.lay.addWidget(note)
        self._key_note(popup, "status.folder")
        popup.show_above(self.folder_item)

    def set_anonymous(self, dataset: str | None) -> None:
        """Feature 013: the "Anonymous" item while a dataset is open (``None``: normal session)."""
        self.dataset_path = dataset or ""
        self.anonymous_item.setVisible(dataset is not None)

    def show_anonymous(self) -> None:
        if not self.dataset_path:
            return
        popup = self._open("anonymous", "Anonymous session", self.anonymous_item)
        for text, dim in (
            ("Everything about this folder is stored only in its dataset file:", False),
            (self.dataset_path, True),
            ("Nothing goes into LAICA's general catalog, the people database or the thumbnail cache, "
             "and nothing from them is used here. Deleting the dataset file removes what LAICA kept "
             "of this shoot.", True),
        ):
            label = QLabel(text)
            label.setWordWrap(True)
            label.setMaximumWidth(420)
            if dim:
                label.setObjectName("dim")
                label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            popup.lay.addWidget(label)
        self._key_note(popup, "status.anonymous")
        popup.show_above(self.anonymous_item)

    def show_progress(self) -> None:
        popup = self._open("progress", "Culling progress", self.counts_item)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(3)
        for row, (name, symbol, colour) in enumerate(COUNTS):
            grid.addWidget(QLabel(f"<span style='color:{colour}'>{symbol}</span>&nbsp;&nbsp;{name}"), row, 0)
            value = QLabel(self.count_labels[name].text())
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(value, row, 1)
        popup.lay.addLayout(grid)
        bar = QProgressBar()
        bar.setTextVisible(False)
        bar.setFixedHeight(4)
        bar.setRange(self.progress.minimum(), self.progress.maximum())
        bar.setValue(self.progress.value())
        popup.lay.addWidget(bar)
        text = QLabel(self.progress_text.text())
        text.setObjectName("dim")
        popup.lay.addWidget(text)
        self._key_note(popup, "status.progress")
        popup.setMinimumWidth(220)
        popup.show_above(self.counts_item)

    @staticmethod
    def _stage_text(st: Stage) -> str:
        if st.state == "running":
            return f"⟳  {st.name}   {st.done} of {st.total}"
        if st.state == "waiting":
            return f"…  {st.name}   waiting"
        return f"✓  {st.name}   {st.total} done"

    def show_tasks(self) -> None:
        anchor = self.tasks_item if self.tasks_item.isVisible() else self.counts_item
        popup = self._open("tasks", "Background work", anchor)
        if not any(st.state != "done" for st in self.stage_list):
            popup.lay.addWidget(QLabel("Nothing running — all done."))
        rows = []
        for st in self.stage_list:
            label = QLabel(self._stage_text(st))
            if st.state != "running":
                label.setObjectName("dim")
            popup.lay.addWidget(label)
            bar = None
            if st.state == "running":
                bar = QProgressBar()
                bar.setTextVisible(False)
                bar.setFixedHeight(4)
                bar.setRange(0, max(1, st.total))
                bar.setValue(st.done)
                popup.lay.addWidget(bar)
            rows.append((st.name, st.state, label, bar))
        popup.setProperty("rows", rows)
        note = QLabel("Culling keeps working while this runs; results fill in as they arrive.")
        note.setObjectName("dim")
        note.setWordWrap(True)
        note.setMaximumWidth(320)
        popup.lay.addWidget(note)
        self._key_note(popup, "status.tasks")
        popup.setMinimumWidth(280)
        popup.show_above(anchor)
