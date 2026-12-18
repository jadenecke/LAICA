"""The virtualised thumbnail gallery with an adjustable size (FR-007, FR-009).

Feature 002 (FR-018): trackpad pinch and Mod+wheel resize the thumbnails smoothly; the plain wheel
and two-finger swipe keep scrolling. Gesture sizes are applied at most once per frame and saved
when the gesture pauses.

Feature 003 (FR-013, research G8): selected photos can be dragged onto another group (joins it) or
onto the boundary between two groups (a new group there). Folders dragged in from the file manager
still open (the list ignores them, so the main window gets them).

Group gallery (feature 003 US7): the same list, with every group starting on its own row below a
header (name, counts and buttons).

Items are always placed explicitly (free movement, ``flow_slots``): each photo's cell is as wide as
the photo (a portrait one is narrower), the gaps within a row are equal, and full rows are spread
over the width. Selection, keyboard navigation, thumbnails and all actions work on that layout.
"""

from __future__ import annotations

import bisect
import json
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import (
    QEvent,
    QItemSelectionModel,
    QMimeData,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QContextMenuEvent,
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QMouseEvent,
    QNativeGestureEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHBoxLayout,
    QLabel,
    QListView,
    QSlider,
    QStyle,
    QWidget,
)

from laica.core.folders import heading_name, subfolder_of
from laica.core.models import (
    THUMBNAIL_MAX,
    THUMBNAIL_MIN,
    THUMBNAIL_STEP,
    Item,
    clamp_thumbnail_size,
)
from laica.ui.gallery_delegate import CELL_PAD as CELL_PAD_X
from laica.ui.gallery_delegate import GalleryDelegate
from laica.ui.gallery_model import GalleryFilterProxy, GroupInfo, GroupRole, ItemRole, KeyRole
from laica.ui.group_name_edit import GroupNameEdit

WHEEL_STEP = 2 ** 0.25  # thumbnail size factor per Mod+wheel notch (as the large view's zoom)
TRACKPAD_ZOOM_PX = 400.0
FRAME_MS = 16
SAVE_DELAY_MS = 300
ITEM_MIME = "application/x-laica-items"
GROUP_MIME = "application/x-laica-group"  # a whole group dragged by its name: merge on drop
BOUNDARY = 0.25  # outer quarter of a cell at a group boundary: "new group here"
AUTOSCROLL_MARGIN = 28
HEADER_H = 40  # group gallery: header line above each group
GROUP_HGAP = 20  # gallery with bands: extra horizontal space at a group boundary
GROUP_GAP = 10  # group gallery: space between one group's last row and the next header
FOLDER_HEADER_H = 40  # feature 012: a subfolder's heading line
FOLDER_GAP = 14  # space above a folder heading that follows another folder


@dataclass(frozen=True)
class Slot:
    """Where a row's item goes: its line, left edge and width (the cell plus its share of the
    gaps; the cell is centred in it)."""

    line: int
    x: int
    width: int


def flow_slots(cells: list[int], groups: list[str], width: int, *, boundary_gap: int = 0,
               group_lines: bool = False, nominal: float = 0.0, folders: list[str] | None = None) -> list[Slot]:
    """Lay out cells of the given widths in lines of ``width``, like justified text.

    Every cell gets the same extra space in its line (half on each side), so the gap between two
    photos is the same whatever their shape. A full line shares out the space left at its end; a
    group's or the list's last line keeps the extra of the line before (``nominal`` at first),
    so it does not spread out. ``boundary_gap`` is added between two groups in the same line;
    ``group_lines`` starts every group on a new line (group gallery). A change of ``folders``
    (feature 012) always starts a new line and ends the block before it.
    """
    lines: list[list[tuple[int, int]]] = []  # (row, gap before it)
    line: list[tuple[int, int]] = []
    used, last = 0, None
    breaks: list[bool] = []  # per line: the next line belongs to the same block (justify)
    for r, (c, g) in enumerate(zip(cells, groups, strict=True)):
        boundary = r > 0 and g != last
        if folders is not None and r > 0 and folders[r] != folders[r - 1] and line:
            lines.append(line)
            breaks.append(False)
            line, used = [], 0
        if group_lines and boundary and line:
            lines.append(line)
            breaks.append(False)
            line, used = [], 0
        gap = boundary_gap if boundary and line else 0
        if line and used + gap + c > width:
            lines.append(line)
            breaks.append(True)
            line, used, gap = [], 0, 0
        line.append((r, gap))
        used += gap + c
        last = g
    if line:
        lines.append(line)
        breaks.append(False)
    slots: list[Slot] = [Slot(0, 0, 0)] * len(cells)
    extra = max(0.0, nominal)
    for n, (row_items, full) in enumerate(zip(lines, breaks, strict=True)):
        used = sum(cells[r] + gap for r, gap in row_items)
        share = max(0.0, (width - used) / len(row_items))
        extra = share if full else min(extra, share)
        x = 0.0
        for r, gap in row_items:
            x += gap
            left, right = round(x), round(x + cells[r] + extra)
            slots[r] = Slot(n, left, right - left)
            x += cells[r] + extra
    return slots


@dataclass(frozen=True)
class FolderHeader:
    """A subfolder's heading line (feature 012; content coordinates)."""

    rect: QRect
    folder: str
    first_row: int
    count: int


@dataclass(frozen=True)
class GroupHeader:
    """A group's header in the group gallery (content coordinates)."""

    rect: QRect
    group_id: str
    first_row: int


@dataclass(frozen=True)
class DropTarget:
    """Where dragged photos would go: into ``group_id``, or a new group beside ``row``."""

    row: int
    group_id: str | None
    new_group: bool
    side: int = 0  # new group: -1 before the cell at ``row``, +1 after it


class GalleryList(QListView):
    visible_changed = Signal()
    zoom_requested = Signal(float)  # thumbnail size factor from a pinch or Mod+wheel
    group_drop_requested = Signal(list, object)  # item keys, DropTarget
    rename_requested = Signal(str)  # double-click on a group's name pill (feature 003 US5)
    group_merge_requested = Signal(str, str)  # (dragged group id, target group id)
    context_menu_requested = Signal(QPoint)  # global position of a right-click on the gallery
    rename_committed = Signal(str, str)  # (group id, new name; "" = back to the suggestion)
    rename_cancelled = Signal()
    header_action = Signal(str, str)  # group gallery: (group id, "compare" | "reject_rest" | "reject_all")
    open_requested = Signal(str)  # double-click elsewhere on a photo: large view

    def __init__(self, delegate: GalleryDelegate) -> None:
        super().__init__()
        self.delegate = delegate
        self.folder_key = ""  # dragged photos are only accepted within the same folder
        self.can_drag_groups: Callable[[], bool] = lambda: False
        self.can_merge_groups: Callable[[], bool] = lambda: False
        self.group_of_key: Callable[[str], str | None] = lambda _k: None
        self.drop_target: DropTarget | None = None
        self._group_press: tuple[str, QPoint] | None = None  # pressed on a group's name (drag merges)
        # Renaming happens in place, over the group's name (US5).
        self.name_editor = GroupNameEdit(self.viewport())
        self.name_editor.setObjectName("groupNameInline")
        self.name_editor.hide()
        self.name_editor.committed.connect(self._on_name_committed)
        self.name_editor.cancelled.connect(self._on_name_cancelled)
        # Group gallery (US7): one group per row block, with headers.
        self.group_rows = False
        self.group_flow = False  # gallery with bands: free layout with a gap at group boundaries
        self.columns = 1
        self.flow_width = 1
        self.header_text: Callable[[str], tuple[str, str]] = lambda _gid: ("", "")
        self.header_buttons: Callable[[], list[tuple[str, str]]] = lambda: []  # (action, label)
        self._row_tops: list[int] = []
        self._headers: list[GroupHeader] = []
        self._folder_headers: list[FolderHeader] = []  # feature 012
        self._folders: list[str] = []  # each row's subfolder while folders have headings
        self.folder_sections = True  # feature 015: off = no headings, no folder boundaries
        self.folder_title: Callable[[str], str] = lambda path: heading_name(path)
        self._button_rects: list[tuple[QRect, str, str]] = []  # (viewport rect, group id, action)
        self.setItemDelegate(delegate)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(False)  # cells are as wide as their photos (flow_slots)
        self.setMovement(QListView.Movement.Free)
        self.setLayoutMode(QListView.LayoutMode.SinglePass)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSpacing(0)
        self.setWrapping(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)  # drag events arrive at the viewport
        self.setDropIndicatorShown(False)
        self._visible_timer = QTimer(self)
        self._visible_timer.setSingleShot(True)
        self._visible_timer.setInterval(30)
        self._visible_timer.timeout.connect(self.visible_changed)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._visible_timer.start())
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._end_rename_on_scroll())
        self.apply_size()

    def apply_size(self) -> None:
        self.layout_grid()
        self.verticalScrollBar().setSingleStep(max(16, self.delegate.cell_size().height() // 4))

    def layout_grid(self) -> None:
        """The width the rows fill, and how many landscape photos fit in one.

        While the scroll bar is hidden, room is kept for it (so rows do not change when it
        appears). This runs again whenever the viewport changes size; a changed width lays the
        items out again.
        """
        cell = self.delegate.cell_size()
        width = self.viewport().width() - 1
        if not self.verticalScrollBar().isVisible():
            width -= self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, self)
        width = max(1, width)
        changed = width != self.flow_width
        self.flow_width = width
        self.columns = max(1, width // cell.width())
        if changed:
            self.scheduleDelayedItemsLayout()

    def nominal_extra(self) -> float:
        """The extra space per cell when landscape photos fill a line (the gap of a short line)."""
        cell = self.delegate.cell_size().width()
        return max(0.0, self.flow_width / max(1, self.flow_width // cell) - cell)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.layout_grid()
        self._visible_timer.start()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            px = event.pixelDelta()
            if not px.isNull():
                self.zoom_requested.emit(2 ** (px.y() / TRACKPAD_ZOOM_PX))
            elif event.angleDelta().y():
                self.zoom_requested.emit(WHEEL_STEP ** (event.angleDelta().y() / 120))
            event.accept()
            return
        super().wheelEvent(event)

    def viewportEvent(self, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self.layout_grid()
        if event.type() == QEvent.Type.NativeGesture:
            assert isinstance(event, QNativeGestureEvent)
            if event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
                self.zoom_requested.emit(1 + event.value())
            event.accept()
            return True
        return super().viewportEvent(event)

    # -- group gallery (US7) ------------------------------------------------------------------

    def update_current_group(self) -> None:
        """Highlight the band of the selected photo's group (gallery with bands)."""
        idx = self.currentIndex()
        info = idx.data(GroupRole) if idx.isValid() else None
        gid = info.group_id if isinstance(info, GroupInfo) else None
        if gid != self.delegate.current_group:
            self.delegate.current_group = gid
            self.viewport().update()

    def set_group_rows(self, on: bool) -> None:
        """Switch between the gallery (one flowing grid) and the group gallery (a row per group)."""
        if on == self.group_rows:
            return
        current = self.currentIndex()
        self.group_rows = on
        self.delegate.group_rows = on
        self._apply_layout_mode()
        self.doItemsLayout()
        if current.isValid():
            self.scrollTo(current, QAbstractItemView.ScrollHint.PositionAtCenter)
        self.viewport().update()
        self._visible_timer.start()

    def _apply_layout_mode(self) -> None:
        """Items are always placed by ``doItemsLayout`` (kept for callers)."""

    def doItemsLayout(self) -> None:  # noqa: N802
        slots, groups = self._slots()
        self.delegate.slot_widths = [s.width for s in slots]
        self.delegate.slot_height = self.delegate.cell_size().height()
        super().doItemsLayout()
        if self.group_rows:
            self._place_rows(slots, groups)
        else:
            self._place_flow(slots)

    def _slots(self) -> tuple[list[Slot], list[str]]:
        model = self.model()
        self._headers = []
        self._folders = []
        if model is None or model.rowCount() == 0:
            return [], []
        if isinstance(model, GalleryFilterProxy):
            rows = model.layout_rows()
        else:
            rows = []
            for r in range(model.rowCount()):
                idx = model.index(r, 0)
                info = idx.data(GroupRole)
                rows.append((idx.data(ItemRole), info.group_id if isinstance(info, GroupInfo) else ""))
        cell_width = self.delegate.cell_width
        cells = [cell_width(it) for it, _g in rows]
        groups = [g for _it, g in rows]
        # Feature 012: folder headings, unless every photo is in the opened folder itself or a
        # search shows its matches in match order.
        searching = isinstance(model, GalleryFilterProxy) and model.text_matches is not None
        folders = [it.subfolder if isinstance(it, Item) else "" for it, _g in rows]
        self._folders = folders if not searching and self.folder_sections and any(folders) else []
        return flow_slots(cells, groups, max(1, self.flow_width),
                          boundary_gap=GROUP_HGAP if self.group_flow and not self.group_rows else 0,
                          group_lines=self.group_rows, nominal=self.nominal_extra(),
                          folders=self._folders or None), groups

    def _folder_header(self, y: int, row: int) -> int:
        """Add the heading of the folder that starts at ``row`` at ``y``; returns the y below it."""
        folder = self._folders[row]
        end = row
        while end < len(self._folders) and self._folders[end] == folder:
            end += 1
        if row:
            y += FOLDER_GAP
        self._folder_headers.append(FolderHeader(QRect(0, y, self.flow_width, FOLDER_HEADER_H), folder, row,
                                                 end - row))
        return y + FOLDER_HEADER_H

    def _folder_starts(self, row: int) -> bool:
        return bool(self._folders) and (row == 0 or self._folders[row] != self._folders[row - 1])

    def _place_flow(self, slots: list[Slot]) -> None:
        """Lines of photos (``flow_slots``); with bands, a gap at every group boundary; a heading
        above every folder (feature 012)."""
        model = self.model()
        self._row_tops = []
        self._folder_headers = []
        gh = max(1, self.delegate.cell_size().height())
        y, line = 0, -1
        for r, slot in enumerate(slots):
            if slot.line != line:
                if line >= 0:
                    y += gh
                if self._folder_starts(r):
                    y = self._folder_header(y, r)
                line = slot.line
            self.setPositionForIndex(QPoint(slot.x, y), model.index(r, 0))
            self._row_tops.append(y)

    def _place_rows(self, slots: list[Slot], groups: list[str]) -> None:
        """Every group starts a new line below its header; lines wrap at the current width."""
        model = self.model()
        self._row_tops = []
        self._folder_headers = []
        gh = max(1, self.delegate.cell_size().height())
        y, line, last = 0, -1, None
        for r, (slot, gid) in enumerate(zip(slots, groups, strict=True)):  # gid "": not grouped yet
            idx = model.index(r, 0)
            folder_start = self._folder_starts(r)
            if folder_start:  # feature 012: the folder's heading above its first group
                y = self._folder_header(y + (gh if r else 0), r)
                last = None
            if gid != last:
                if r and not folder_start:
                    y += gh + GROUP_GAP
                if gid:
                    self._headers.append(GroupHeader(QRect(0, y, self.flow_width, HEADER_H), gid, r))
                    y += HEADER_H
                last = gid
            elif slot.line != line:
                y += gh
            line = slot.line
            self.setPositionForIndex(QPoint(slot.x, y), idx)
            self._row_tops.append(y)

    def header_rects(self) -> list[GroupHeader]:
        return list(self._headers)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._folder_headers:
            self._paint_folder_headers()
        if self.group_flow and not self.group_rows:
            self._paint_titles()
            return
        if not self.group_rows or not self._headers:
            return
        painter = QPainter(self.viewport())
        dy, dx = -self.verticalOffset(), -self.horizontalOffset()
        self._button_rects = []
        top, bottom = -dy, -dy + self.viewport().height()
        i = max(0, bisect.bisect_right([h.rect.top() for h in self._headers], top) - 1)
        for h in self._headers[i:]:
            if h.rect.top() > bottom:
                break
            rect = h.rect.translated(dx, dy)
            title, detail = self.header_text(h.group_id)
            first = self.model().index(h.first_row, 0)
            key = str(first.data(KeyRole))
            text_left = self.visualRect(first).left() + self.delegate.image_lefts.get(key, CELL_PAD_X)
            buttons = self.delegate.paint_group_header(painter, rect, title, detail, self.header_buttons(),
                                                       text_left)
            self._button_rects.extend((r, h.group_id, action) for r, action in buttons)
        painter.end()

    def _paint_folder_headers(self) -> None:
        painter = QPainter(self.viewport())
        dy, dx = -self.verticalOffset(), -self.horizontalOffset()
        top, bottom = -dy, -dy + self.viewport().height()
        for h in self._folder_headers:
            if h.rect.bottom() < top or h.rect.top() > bottom:
                continue
            detail = f"{h.count} photo{'s' if h.count != 1 else ''}"
            self.delegate.paint_folder_header(painter, h.rect.translated(dx, dy), self.folder_title(h.folder), detail)
        painter.end()

    def folder_header_rects(self) -> list[FolderHeader]:
        return list(self._folder_headers)

    def _folder_header_at(self, pos: QPoint) -> FolderHeader | None:
        content = pos + QPoint(self.horizontalOffset(), self.verticalOffset())
        return next((h for h in self._folder_headers if h.rect.contains(content)), None)

    def _paint_titles(self) -> None:
        """Group names at the top of the bands, across the group's photos in a row (after the
        cells are painted, so a long name is not covered by the next cell)."""
        model = self.model()
        rows = list(self.visible_rows())
        if model is None or not rows:
            return
        painter = QPainter(self.viewport())
        self.delegate.pill_rects.clear()
        i = 0
        while i < len(rows):
            r = rows[i]
            idx = model.index(r, 0)
            info = idx.data(GroupRole)
            prev = model.index(r - 1, 0).data(GroupRole) if r > 0 else None
            if not isinstance(info, GroupInfo) or (isinstance(prev, GroupInfo) and prev.group_id == info.group_id):
                i += 1
                continue
            # The run of this group's photos in the same visual row.
            top = self.visualRect(idx).top()
            run = [r]
            while (i + len(run) < len(rows) and self.visualRect(model.index(rows[i + len(run)], 0)).top() == top
                   and getattr(model.index(rows[i + len(run)], 0).data(GroupRole), "group_id", None) == info.group_id):
                run.append(rows[i + len(run)])
            first_rect = self.visualRect(model.index(run[0], 0))
            last_rect = self.visualRect(model.index(run[-1], 0))
            left, right = first_rect.left(), last_rect.right() + 1
            keys = [str(model.index(k, 0).data(KeyRole)) for k in run]
            # Offsets inside the cell, so names stay right after scrolling (only part of the view
            # is repainted then).
            image_tops = [self.visualRect(model.index(k, 0)).top() + self.delegate.image_offsets[key]
                          for k, key in zip(run, keys, strict=True) if key in self.delegate.image_offsets]
            image_left = first_rect.left() + self.delegate.image_lefts.get(keys[0], CELL_PAD_X)
            self.delegate.paint_band_title(painter, QRect(left, top, right - left, first_rect.height()),
                                           min(image_tops) if image_tops else None, info,
                                           prev if isinstance(prev, GroupInfo) else None, keys[0], image_left)
            i += len(run)
        painter.end()

    def _header_at(self, pos: QPoint) -> tuple[GroupHeader | None, str | None]:
        for r, gid, action in self._button_rects:
            if r.contains(pos):
                return next((h for h in self._headers if h.group_id == gid), None), action
        content = pos + QPoint(self.horizontalOffset(), self.verticalOffset())
        for h in self._headers:
            if h.rect.contains(content):
                return h, None
        return None, None

    def group_name_at(self, pos: QPoint) -> str | None:
        """The group whose name (band title, or group-gallery header) is at ``pos``."""
        if self.group_rows:
            header, action = self._header_at(pos)
            return header.group_id if header is not None and action is None else None
        for key, rect in self.delegate.pill_rects.items():
            if rect.contains(pos.toPointF()):
                row = self._key_row(key)
                info = self.model().index(row, 0).data(GroupRole) if row is not None else None
                return info.group_id if isinstance(info, GroupInfo) else None
        return None

    def _key_row(self, key: str) -> int | None:
        model = self.model()
        for r in self.visible_rows():
            if str(model.index(r, 0).data(KeyRole)) == key:
                return r
        return None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._group_press = None
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            folder = self._folder_header_at(pos)
            if folder is not None:  # feature 012: a heading is not a photo; it selects the first
                self.select_row(folder.first_row)
                event.accept()
                return
            gid = self.group_name_at(pos) if self.can_merge_groups() else None
            if gid is not None:
                self._group_press = (gid, pos)  # a drag from here moves the whole group
            if self.group_rows:
                header, action = self._header_at(pos)
                if header is not None:
                    self.select_row(header.first_row)
                    if action is not None:
                        self.header_action.emit(header.group_id, action)
                    event.accept()
                    return
            elif gid is not None:
                self.select_row(self._key_row(next(k for k, r in self.delegate.pill_rects.items()
                                                   if r.contains(event.position()))) or 0)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._group_press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            gid, start = self._group_press
            if (event.position().toPoint() - start).manhattanLength() >= QApplication.startDragDistance():
                self._group_press = None
                drag = QDrag(self)
                mime = QMimeData()
                mime.setData(GROUP_MIME, json.dumps({"folder": self.folder_key, "group": gid}).encode())
                drag.setMimeData(mime)
                drag.exec(Qt.DropAction.MoveAction)
                self.set_drop_target(None)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._group_press = None
        super().mouseReleaseEvent(event)

    # -- renaming in place (US5) ---------------------------------------------------------------

    def _name_rect(self, group_id: str) -> QRect | None:
        if self.group_rows:
            header = next((h for h in self._headers if h.group_id == group_id), None)
            if header is None:
                return None
            r = header.rect.translated(-self.horizontalOffset(), -self.verticalOffset())
            return QRect(r.left() + 12, r.top() + 5, max(220, r.width() // 2), r.height() - 10)
        rect = self.delegate.title_rects.get(group_id)
        if rect is None:
            return None
        return QRect(rect.left() - 4, rect.top() - 3, max(220, rect.width() + 8), rect.height() + 6)

    def start_rename(self, group_id: str, name: str, first_row: int) -> bool:
        """Open the name field over the group's name (scrolling to it first)."""
        model = self.model()
        if model is None or not 0 <= first_row < model.rowCount():
            return False
        self.scrollTo(model.index(first_row, 0), QAbstractItemView.ScrollHint.EnsureVisible)
        self.delegate.title_rects.clear()
        self.viewport().repaint()  # the name's place is known once painted
        rect = self._name_rect(group_id)
        if rect is None:
            return False
        ed = self.name_editor
        ed.group_id = group_id
        ed.set_full_text(name)
        ed.setText(name)
        ed.setGeometry(rect.intersected(self.viewport().rect().adjusted(2, 0, -2, 0)))
        ed.show()
        ed.raise_()
        ed.start()
        return True

    @property
    def renaming(self) -> bool:
        return self.name_editor.isVisible()

    def _on_name_committed(self, text: str) -> None:
        gid = self.name_editor.editing_group or self.name_editor.group_id or ""
        self.name_editor.hide()
        self.rename_committed.emit(gid, text)

    def _on_name_cancelled(self) -> None:
        self.name_editor.hide()
        self.rename_cancelled.emit()

    def _end_rename_on_scroll(self) -> None:
        if self.name_editor.isVisible() and self.name_editor.hasFocus():
            self.setFocus()  # leaving the field keeps the new name

    # -- merging by dragging a group's name ---------------------------------------------------

    def group_from(self, mime: QMimeData | None) -> str | None:
        if mime is None or not mime.hasFormat(GROUP_MIME):
            return None
        try:
            data = json.loads(bytes(mime.data(GROUP_MIME).data()).decode())
        except ValueError:
            return None
        return str(data["group"]) if data.get("folder") == self.folder_key and data.get("group") else None

    def group_target_at(self, pos: QPoint, dragged: str) -> str | None:
        """The other group under ``pos`` (a photo of it, or its header), or None."""
        gid: str | None = None
        if self.group_rows:
            header, _action = self._header_at(pos)
            gid = header.group_id if header is not None else None
        if gid is None:
            row = self._row_at(pos)
            info = self.model().index(row, 0).data(GroupRole) if row is not None else None
            gid = info.group_id if isinstance(info, GroupInfo) else None
        return gid if gid is not None and gid != dragged else None

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        """Right-click: the photo under the pointer joins the selection's focus (it is selected
        unless it already is part of the selection), then the window shows its menu."""
        idx = self.indexAt(event.pos())
        if idx.isValid() and not self.selectionModel().isSelected(idx):
            self.select_row(idx.row())
        elif idx.isValid():
            self.selectionModel().setCurrentIndex(idx, QItemSelectionModel.SelectionFlag.NoUpdate)
        self.context_menu_requested.emit(event.globalPos())
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(event)
            return
        pos = event.position().toPoint()
        if self.group_rows:  # group gallery: a double-click on a header's name renames the group
            header, action = self._header_at(pos)
            if header is not None:
                if action is None:
                    self.select_row(header.first_row)
                    self.rename_requested.emit(str(self.model().index(header.first_row, 0).data(KeyRole)))
                event.accept()
                return
        elif self.group_name_at(pos) is not None:  # a band title outside the photo's cell
            key = next(k for k, r in self.delegate.pill_rects.items() if r.contains(event.position()))
            row = self._key_row(key)
            if row is not None:
                self.select_row(row)
            self.rename_requested.emit(key)
            event.accept()
            return
        idx = self.indexAt(pos)
        if not idx.isValid():
            super().mouseDoubleClickEvent(event)
            return
        key = str(idx.data(KeyRole))
        self.select_row(idx.row())
        pill = self.delegate.pill_rects.get(key)
        if pill is not None and pill.contains(event.position()):
            self.rename_requested.emit(key)
        else:
            self.open_requested.emit(key)
        event.accept()

    # -- drag and drop between groups (feature 003) ----------------------------------------

    def mime_for(self, keys: list[str]) -> QMimeData:
        mime = QMimeData()
        mime.setData(ITEM_MIME, json.dumps({"folder": self.folder_key, "keys": keys}).encode())
        return mime

    def keys_from(self, mime: QMimeData | None) -> list[str] | None:
        if mime is None or not mime.hasFormat(ITEM_MIME):
            return None
        try:
            data = json.loads(bytes(mime.data(ITEM_MIME).data()).decode())
        except ValueError:
            return None
        if data.get("folder") != self.folder_key or not isinstance(data.get("keys"), list):
            return None
        return [str(k) for k in data["keys"]]

    def startDrag(self, supportedActions: Qt.DropAction) -> None:  # noqa: N802, N803
        keys = self.selected_keys()
        if not keys or not self.can_drag_groups():
            return
        drag = QDrag(self)
        drag.setMimeData(self.mime_for(keys))
        drag.exec(Qt.DropAction.MoveAction)
        self.set_drop_target(None)

    def _row_at(self, pos: QPoint) -> int | None:
        idx = self.indexAt(pos)
        if idx.isValid():
            return idx.row()
        model = self.model()
        for row in self.visible_rows():
            rect = self.visualRect(model.index(row, 0))
            gap = GROUP_HGAP if self.group_flow else 0  # the gap at a boundary belongs to both sides
            if rect.left() - gap <= pos.x() <= rect.right() + gap and rect.top() <= pos.y() <= rect.bottom():
                return row
        return None

    def target_at(self, pos: QPoint, keys: list[str]) -> DropTarget | None:
        """The drop target under ``pos`` (research G8); ``None`` where a drop changes nothing."""
        model = self.model()
        row = self._row_at(pos)
        if model is None or row is None:
            return None

        def info(r: int) -> GroupInfo | None:
            if not 0 <= r < model.rowCount():
                return None
            value = model.index(r, 0).data(GroupRole)
            return value if isinstance(value, GroupInfo) else None

        me = info(row)
        if me is None:
            return None
        # Feature 012: groups stay within their folder, so another folder's group is no target.
        here = subfolder_of(str(model.index(row, 0).data(KeyRole)))
        if self.folder_sections and any(subfolder_of(k) != here for k in keys):
            return None
        rect = self.visualRect(model.index(row, 0))
        fx = (pos.x() - rect.left()) / max(1, rect.width())
        for side, other in ((-1, info(row - 1)), (1, info(row + 1))):
            near = fx < BOUNDARY if side < 0 else fx > 1 - BOUNDARY
            if near and other is not None and other.group_id != me.group_id:
                return DropTarget(row, None, True, side)
        if all(self.group_of_key(k) == me.group_id for k in keys):
            return None  # the photos are already in that group
        return DropTarget(row, me.group_id, False)

    def set_drop_target(self, target: DropTarget | None) -> None:
        if target == self.drop_target:
            return
        self.drop_target = target
        self.delegate.drop_group = target.group_id if target is not None and not target.new_group else None
        self.delegate.drop_line = (target.row, target.side) if target is not None and target.new_group else None
        self.viewport().update()

    def _autoscroll(self, pos: QPoint) -> None:
        bar = self.verticalScrollBar()
        if pos.y() < AUTOSCROLL_MARGIN:
            bar.setValue(bar.value() - bar.singleStep())
        elif pos.y() > self.viewport().height() - AUTOSCROLL_MARGIN:
            bar.setValue(bar.value() + bar.singleStep())

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if self.group_from(event.mimeData()) is not None:
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
            return
        if self.keys_from(event.mimeData()) is None:
            event.ignore()  # e.g. a folder from the file manager: the main window opens it
            return
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:  # noqa: N802
        dragged = self.group_from(event.mimeData())
        if dragged is not None:
            pos = event.position().toPoint()
            self._autoscroll(pos)
            group_target = self.group_target_at(pos, dragged)
            self.set_drop_target(DropTarget(-1, group_target, False) if group_target else None)
            if group_target is None:
                event.ignore()
            else:
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
            return
        keys = self.keys_from(event.mimeData())
        if keys is None:
            event.ignore()
            return
        pos = event.position().toPoint()
        self._autoscroll(pos)
        target = self.target_at(pos, keys)
        self.set_drop_target(target)
        if target is None:
            event.ignore()
        else:
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802
        self.set_drop_target(None)
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        dragged = self.group_from(event.mimeData())
        if dragged is not None:
            group_target = self.group_target_at(event.position().toPoint(), dragged)
            self.set_drop_target(None)
            if group_target is None:
                event.ignore()
                return
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
            self.group_merge_requested.emit(dragged, group_target)
            return
        keys = self.keys_from(event.mimeData())
        if keys is None:
            event.ignore()
            return
        target = self.target_at(event.position().toPoint(), keys)
        self.set_drop_target(None)
        if target is None:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()
        self.group_drop_requested.emit(keys, target)

    def visible_rows(self) -> range:
        """Rows currently on screen (first visible row + one page of cells)."""
        model = self.model()
        if model is None or model.rowCount() == 0:
            return range(0)
        if not self._row_tops:
            return range(0)
        gh = self.delegate.cell_size().height()
        top = self.verticalOffset()
        start = max(0, bisect.bisect_left(self._row_tops, top - gh))
        end = bisect.bisect_right(self._row_tops, top + self.viewport().height())
        return range(start, min(model.rowCount(), end))

    def visible_keys(self) -> list[str]:
        model = self.model()
        if model is None:
            return []
        return [str(model.index(r, 0).data(KeyRole)) for r in self.visible_rows()]

    def current_key(self) -> str | None:
        idx = self.currentIndex()
        return str(idx.data(KeyRole)) if idx.isValid() else None

    def selected_keys(self) -> list[str]:
        sm = self.selectionModel()
        if sm is None:
            return []
        rows = sorted(i.row() for i in sm.selectedIndexes())
        model = self.model()
        return [str(model.index(r, 0).data(KeyRole)) for r in rows]

    def select_row(self, row: int, extend: bool = False) -> None:
        model = self.model()
        if model is None or not 0 <= row < model.rowCount():
            return
        idx = model.index(row, 0)
        sm = self.selectionModel()
        flags = QItemSelectionModel.SelectionFlag.ClearAndSelect
        if extend:
            flags = QItemSelectionModel.SelectionFlag.Select
        sm.setCurrentIndex(idx, flags)
        self.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)


class GalleryView(QWidget):
    """The gallery list plus a thumbnail-size control."""

    size_changed = Signal(int)
    size_shown = Signal(int)  # every size change (keys, slider, pinch), saved or not (feature 008)

    def __init__(self, proxy: GalleryFilterProxy, thumb_size: int) -> None:
        super().__init__()
        self.delegate = GalleryDelegate(clamp_thumbnail_size(thumb_size))
        self.list = GalleryList(self.delegate)
        self.list.setModel(proxy)
        self.list.selectionModel().currentChanged.connect(lambda _c, _p: self.list.update_current_group())
        self.proxy = proxy
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.list)

        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(THUMBNAIL_MIN, THUMBNAIL_MAX)
        self.size_slider.setSingleStep(THUMBNAIL_STEP)
        self.size_slider.setPageStep(THUMBNAIL_STEP)
        self.size_slider.setValue(self.delegate.thumb_size)
        self.size_slider.setFixedWidth(140)
        self.size_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.size_slider.setToolTip("Thumbnail size (− / +)")
        self.size_slider.valueChanged.connect(self.set_thumb_size)
        self.size_label = QLabel("Size")
        self.size_label.setObjectName("dim")
        # Gesture resizing: sizes accumulate as floats, are applied once per frame, saved later.
        self._zoom_size: float | None = None
        self._zoom_frame = QTimer(self)
        self._zoom_frame.setSingleShot(True)
        self._zoom_frame.setInterval(FRAME_MS)
        self._zoom_frame.timeout.connect(self.flush_zoom)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_DELAY_MS)
        self._save_timer.timeout.connect(lambda: self.size_changed.emit(self.thumb_size))
        self.list.zoom_requested.connect(self.zoom_by)

    @property
    def thumb_size(self) -> int:
        return self.delegate.thumb_size

    def zoom_by(self, factor: float) -> None:
        """Pinch / Mod+wheel: scale the thumbnail size; applied at most once per frame."""
        base = self._zoom_size if self._zoom_size is not None else float(self.thumb_size)
        self._zoom_size = max(float(THUMBNAIL_MIN), min(float(THUMBNAIL_MAX), base * factor))
        if not self._zoom_frame.isActive():
            self.flush_zoom()
            self._zoom_frame.start()

    def flush_zoom(self) -> None:
        """Apply a pending gesture size now (also used by tests)."""
        if self._zoom_size is None:
            return
        size = round(self._zoom_size)
        if size != self.thumb_size:
            self.set_thumb_size(size, save=False)
            self._save_timer.start()

    def flush_pending_save(self) -> None:
        """Save a gesture size that is still waiting for the gesture to pause (at shutdown)."""
        if self._save_timer.isActive():
            self._save_timer.stop()
            self.size_changed.emit(self.thumb_size)

    def set_thumb_size(self, size: int, save: bool = True) -> None:
        if save:
            self._zoom_size = None
        size = clamp_thumbnail_size(int(size))
        if size == self.delegate.thumb_size:
            return
        current = self.list.currentIndex()
        self.delegate.set_thumb_size(size)
        self.list.apply_size()
        self.list.doItemsLayout()
        if self.size_slider.value() != size:
            self.size_slider.blockSignals(True)
            self.size_slider.setValue(size)
            self.size_slider.blockSignals(False)
        if current.isValid():
            self.list.scrollTo(current, QAbstractItemView.ScrollHint.PositionAtCenter)
        if save:
            self.size_changed.emit(size)
        self.size_shown.emit(size)
        self.list.visible_changed.emit()

    def set_box_ratio(self, ratio: float) -> None:
        """Thumbnail box height / width (landscape shoots get shorter cells, no empty space).

        Called once the metadata is read: the photos' shapes are known now, so the cells are laid
        out again even when the box stays the same. The layout runs on the next turn of the event
        loop, not in the same step as the re-sort that follows the metadata (perf P4)."""
        ratio = max(0.5, min(1.0, ratio))
        if abs(ratio - self.delegate.box_ratio) < 0.01:
            self.list.scheduleDelayedItemsLayout()  # with any other pending layout, once
            return
        current = QPersistentModelIndex(self.list.currentIndex())
        self.delegate.box_ratio = ratio
        self.list.apply_size()
        self.list.scheduleDelayedItemsLayout()

        def keep_current() -> None:
            if current.isValid():
                self.list.scrollTo(self.list.model().index(current.row(), 0))
            self.list.visible_changed.emit()

        QTimer.singleShot(0, keep_current)

    def set_band_titles(self, on: bool) -> bool:
        """Gallery with bands: names above the photos (cells grow by a line) and a gap at every
        group boundary. True when the items were laid out again."""
        if on == self.delegate.band_titles and on == self.list.group_flow:
            return False
        current = self.list.currentIndex()
        self.delegate.band_titles = on
        self.list.group_flow = on
        self.list.apply_size()
        self.list._apply_layout_mode()
        self.list.doItemsLayout()
        if current.isValid():
            self.list.scrollTo(current)
        self.list.visible_changed.emit()
        return True

    def step_size(self, direction: int) -> None:
        base = self.thumb_size
        # Snap to the 32 px grid, then step.
        snapped = THUMBNAIL_MIN + round((base - THUMBNAIL_MIN) / THUMBNAIL_STEP) * THUMBNAIL_STEP
        self.set_thumb_size(snapped + direction * THUMBNAIL_STEP)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1000, 700)
