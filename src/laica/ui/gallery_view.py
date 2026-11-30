"""The virtualised thumbnail gallery with an adjustable size (FR-007, FR-009).

Feature 002 (FR-018): trackpad pinch and Mod+wheel resize the thumbnails smoothly; the plain wheel
and two-finger swipe keep scrolling. Gesture sizes are applied at most once per frame and saved
when the gesture pauses.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QEvent,
    QItemSelectionModel,
    QModelIndex,
    QPoint,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QNativeGestureEvent, QResizeEvent, QWheelEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListView,
    QSlider,
    QStyle,
    QWidget,
)

from laica.core.models import THUMBNAIL_MAX, THUMBNAIL_MIN, THUMBNAIL_STEP, clamp_thumbnail_size
from laica.ui.gallery_delegate import GalleryDelegate
from laica.ui.gallery_model import GalleryFilterProxy, KeyRole

WHEEL_STEP = 2 ** 0.25  # thumbnail size factor per Mod+wheel notch (as the large view's zoom)
TRACKPAD_ZOOM_PX = 400.0
FRAME_MS = 16
SAVE_DELAY_MS = 300


class GalleryList(QListView):
    visible_changed = Signal()
    zoom_requested = Signal(float)  # thumbnail size factor from a pinch or Mod+wheel

    def __init__(self, delegate: GalleryDelegate) -> None:
        super().__init__()
        self.delegate = delegate
        self.setItemDelegate(delegate)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setLayoutMode(QListView.LayoutMode.Batched)
        self.setBatchSize(200)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSpacing(0)
        self.setWrapping(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._visible_timer = QTimer(self)
        self._visible_timer.setSingleShot(True)
        self._visible_timer.setInterval(30)
        self._visible_timer.timeout.connect(self.visible_changed)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._visible_timer.start())
        self.apply_size()

    def apply_size(self) -> None:
        self.layout_grid()
        self.verticalScrollBar().setSingleStep(max(16, self.delegate.cell_size().height() // 4))

    def layout_grid(self) -> None:
        """Spread the columns evenly over the whole width, so the grid fills it at every size.

        Each grid cell gets an equal share of the viewport's width (the delegate centres the
        thumbnail in it). The width is the one Qt lays out with: while the scroll bar is hidden,
        Qt keeps room for it, and it wraps a row once it would reach the last pixel. This runs
        again whenever the viewport changes size, including when the scroll bar appears or
        disappears.
        """
        cell = self.delegate.cell_size()
        width = self.viewport().width() - 1
        if not self.verticalScrollBar().isVisible():
            width -= self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, self)
        width = max(1, width)
        columns = max(1, width // cell.width())
        grid = QSize(max(cell.width(), width // columns) if width >= cell.width() else cell.width(), cell.height())
        if grid != self.gridSize():
            self.setGridSize(grid)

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

    def visible_rows(self) -> range:
        """Rows currently on screen (first visible row + one page of cells)."""
        model = self.model()
        if model is None or model.rowCount() == 0:
            return range(0)
        first = self.indexAt(QPoint(4, 4))
        start = first.row() if first.isValid() else 0
        end = min(model.rowCount(), start + self._per_page() + self._columns())
        return range(start, end)

    def _columns(self) -> int:
        return max(1, self.viewport().width() // max(1, self.gridSize().width()))

    def _per_page(self) -> int:
        rows = max(1, self.viewport().height() // max(1, self.gridSize().height()) + 1)
        return self._columns() * rows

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

    def __init__(self, proxy: GalleryFilterProxy, thumb_size: int) -> None:
        super().__init__()
        self.delegate = GalleryDelegate(clamp_thumbnail_size(thumb_size))
        self.list = GalleryList(self.delegate)
        self.list.setModel(proxy)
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
        self.list.visible_changed.emit()

    def step_size(self, direction: int) -> None:
        base = self.thumb_size
        # Snap to the 32 px grid, then step.
        snapped = THUMBNAIL_MIN + round((base - THUMBNAIL_MIN) / THUMBNAIL_STEP) * THUMBNAIL_STEP
        self.set_thumb_size(snapped + direction * THUMBNAIL_STEP)

    def current_index(self) -> QModelIndex:
        return self.list.currentIndex()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1000, 700)
