"""Large single-item view with zoom and pan (US3: FR-010–FR-010d, research R14).

Painting only re-draws from an already decoded ``QImage``, so changing zoom never decodes
(SC-002a). The view keeps zoom and a relative centre between items, for comparing bursts.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QWidget

from laica.core.models import DevelopState, Item, Mark, ViewerState, ZoomLevel
from laica.core.zoom import available_levels, carry_over, fit_scale, step, toggle
from laica.ui import theme

PAN_FRACTION = 0.10
QUALITY_THUMB, QUALITY_SCREEN, QUALITY_FULL, QUALITY_DEVELOPED = 1, 2, 3, 4
ZOOM_LABELS = {ZoomLevel.FIT: "Fit", ZoomLevel.Z50: "50%", ZoomLevel.Z75: "75%", ZoomLevel.Z100: "100%"}


class LoupeView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.item: Item | None = None
        self.image: QImage | None = None
        self.quality = 0
        self.state = ViewerState()
        self.full_preview_known = False  # a full-size preview was loaded for this item
        self.message: str | None = None
        self._drag_from: QPointF | None = None
        self._spinner_phase = 0
        self._spinner = QTimer(self)
        self._spinner.setInterval(80)
        self._spinner.timeout.connect(self._tick)

    # -- content -------------------------------------------------------------------------

    @property
    def key(self) -> str | None:
        return self.item.base_key if self.item else None

    def show_item(self, item: Item, image: QImage | None, quality: int) -> None:
        """Switch to ``item``, keeping zoom and centre (FR-010b)."""
        self.item = item
        self.image = image
        self.quality = quality if image is not None else 0
        self.full_preview_known = False
        self.message = None
        self.state = carry_over(replace(self.state, develop_state=DevelopState.IDLE,
                                        source_is_full_resolution=True), self.levels())
        self._clamp_center()
        self._update_spinner()
        self.update()

    def offer_image(self, key: str, image: QImage, quality: int, is_full_resolution: bool | None = None) -> bool:
        """Use ``image`` if it is for the current item and better than what is shown."""
        if self.item is None or key != self.item.base_key or quality < self.quality:
            return False
        self.image = image
        self.quality = quality
        if quality >= QUALITY_FULL and is_full_resolution is not None:
            self.full_preview_known = True
            self.state.source_is_full_resolution = is_full_resolution or quality == QUALITY_DEVELOPED
        if quality == QUALITY_DEVELOPED:
            self.state.develop_state = DevelopState.READY
            self.state.source_is_full_resolution = True
        self._update_spinner()
        self.update()
        return True

    def set_message(self, text: str | None) -> None:
        self.message = text
        self.update()

    def set_develop_state(self, state: DevelopState) -> None:
        self.state.develop_state = state
        self._update_spinner()
        self.update()

    def clear(self) -> None:
        self.item = None
        self.image = None
        self.quality = 0
        self.update()

    # -- geometry ------------------------------------------------------------------------

    def full_size(self) -> tuple[int, int]:
        it = self.item
        if it is not None and it.full_width and it.full_height:
            return it.full_width, it.full_height
        if self.image is not None and not self.image.isNull():
            return self.image.width(), self.image.height()
        return 1, 1

    def viewport_size(self) -> tuple[int, int]:
        return max(1, self.width()), max(1, self.height())

    def levels(self) -> list[ZoomLevel]:
        return available_levels(self.full_size(), self.viewport_size())

    def scale(self) -> float:
        s = self.state.zoom.scale
        if s is None:
            return fit_scale(self.full_size(), self.viewport_size())
        return s

    def image_rect(self) -> QRectF:
        """Where the whole photo is drawn, in widget coordinates."""
        fw, fh = self.full_size()
        s = self.scale()
        dw, dh = fw * s, fh * s
        vw, vh = self.viewport_size()
        if self.state.zoom is ZoomLevel.FIT:
            return QRectF((vw - dw) / 2, (vh - dh) / 2, dw, dh)
        cx, cy = self.state.center
        x = (vw - dw) / 2 if dw <= vw else vw / 2 - cx * dw
        y = (vh - dh) / 2 if dh <= vh else vh / 2 - cy * dh
        return QRectF(x, y, dw, dh)

    def _clamp_center(self) -> None:
        fw, fh = self.full_size()
        s = self.scale()
        dw, dh = fw * s, fh * s
        vw, vh = self.viewport_size()
        cx, cy = self.state.center

        def clamp(c: float, d: float, v: float) -> float:
            if d <= v:
                return 0.5
            half = v / (2 * d)
            return max(half, min(1 - half, c))

        self.state.center = (clamp(cx, dw, vw), clamp(cy, dh, vh))

    # -- zoom / pan ----------------------------------------------------------------------

    def _relative_point(self, pos: QPointF | None) -> tuple[float, float]:
        rect = self.image_rect()
        if pos is None or not rect.contains(pos) or rect.width() <= 0:
            return 0.5, 0.5
        return (pos.x() - rect.x()) / rect.width(), (pos.y() - rect.y()) / rect.height()

    def _pointer(self) -> QPointF | None:
        from PySide6.QtGui import QCursor

        p = self.mapFromGlobal(QCursor.pos())
        return QPointF(p) if self.rect().contains(p) else None

    def set_zoom(self, zoom: ZoomLevel, anchor: QPointF | None = None) -> None:
        levels = self.levels()
        if zoom not in levels:
            return
        if self.state.zoom is ZoomLevel.FIT and zoom is not ZoomLevel.FIT:
            self.state.center = self._relative_point(anchor if anchor is not None else self._pointer())
        self.state.zoom = zoom
        self._clamp_center()
        self.update()

    def toggle_zoom(self, anchor: QPointF | None = None) -> None:
        target = toggle(self.state.zoom)
        if target not in self.levels():
            return  # fit is already ≥ 100 %
        self.set_zoom(target, anchor)

    def step_zoom(self, direction: int) -> None:
        self.set_zoom(step(self.levels(), self.state.zoom, 1 if direction > 0 else -1))

    def pan(self, dx: float, dy: float) -> None:
        """Pan by fractions of the view (Shift+arrow = 10 %)."""
        if self.state.zoom is ZoomLevel.FIT:
            return
        fw, fh = self.full_size()
        s = self.scale()
        vw, vh = self.viewport_size()
        cx, cy = self.state.center
        self.state.center = (cx + dx * vw / (fw * s), cy + dy * vh / (fh * s))
        self._clamp_center()
        self.update()

    @property
    def zoomed(self) -> bool:
        return self.state.zoom is not ZoomLevel.FIT

    # -- events --------------------------------------------------------------------------

    def resizeEvent(self, event) -> None:  # noqa: N802, ANN001
        super().resizeEvent(event)
        self.state = carry_over(self.state, self.levels())
        self._clamp_center()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.zoomed:
            self._drag_from = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_from is None:
            return
        delta = event.position() - self._drag_from
        self._drag_from = event.position()
        fw, fh = self.full_size()
        s = self.scale()
        cx, cy = self.state.center
        self.state.center = (cx - delta.x() / (fw * s), cy - delta.y() / (fh * s))
        self._clamp_center()
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._drag_from = None
        self.unsetCursor()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.toggle_zoom(event.position())

    # -- painting ------------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.item is None:
            return
        rect = self.image_rect()
        if self.image is not None and not self.image.isNull():
            visible = rect.intersected(QRectF(self.rect()))
            if visible.width() > 0 and visible.height() > 0:
                sx = self.image.width() / rect.width()
                sy = self.image.height() / rect.height()
                src = QRectF((visible.x() - rect.x()) * sx, (visible.y() - rect.y()) * sy,
                             visible.width() * sx, visible.height() * sy)
                p.drawImage(visible, self.image, src)
        else:
            self._note(p, QPointF(self.width() / 2, self.height() / 2),
                       self.message or "Loading…", theme.TEXT_DIM, center=True)
        self._paint_overlays(p, rect)

    def _note(self, p: QPainter, at: QPointF, text: str, color: str, center: bool = False,
              right: bool = False) -> QRectF:
        """A rounded label; ``at`` is its top-left, centre, or top-right corner."""
        p.save()
        p.setFont(theme.resized_font(p.font(), 0.5))
        fm = p.fontMetrics()
        w, h = fm.horizontalAdvance(text) + 18, fm.height() + 10
        if center:
            r = QRectF(at.x() - w / 2, at.y() - h / 2, w, h)
        elif right:
            r = QRectF(at.x() - w, at.y(), w, h)
        else:
            r = QRectF(at.x(), at.y(), w, h)
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.fillPath(path, QColor(0, 0, 0, 170))
        p.setPen(QColor(color))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()
        return r

    def _paint_overlays(self, p: QPainter, rect: QRectF) -> None:
        it = self.item
        assert it is not None
        # Mark + rating, top-left.
        x, y = 14.0, 14.0
        if it.mark is not Mark.NONE:
            color = theme.KEEP if it.mark is Mark.KEEP else theme.REJECT
            r = self._note(p, QPointF(x, y), "✓ Keep" if it.mark is Mark.KEEP else "✕ Reject", color)
            x = r.right() + 8
        if it.rating:
            self._note(p, QPointF(x, y), "★" * it.rating + "☆" * (5 - it.rating), theme.STAR)
        # Name and zoom, bottom-left.
        label = f"{it.display_name}   {ZOOM_LABELS[self.state.zoom]}"
        self._note(p, QPointF(14, self.height() - 44), label, theme.TEXT)
        # Notices, top-right.
        notices: list[tuple[str, str]] = []
        if self.zoomed and self.full_preview_known and not self.state.source_is_full_resolution:
            notices.append(("Preview resolution — not full size", theme.STAR))
        if self.state.develop_state is DevelopState.RUNNING:
            dots = "." * (1 + self._spinner_phase % 3)
            notices.append((f"Processing RAW{dots}", theme.ACCENT))
        elif self.state.develop_state is DevelopState.FAILED:
            notices.append(("Could not process RAW", theme.REJECT))
        if self.message and self.image is not None:
            notices.append((self.message, theme.TEXT_DIM))
        y = 14.0
        for text, color in notices:
            r = self._note(p, QPointF(self.width() - 14, y), text, color, right=True)
            y = r.bottom() + 6
        if self.zoomed:
            # Small position indicator, bottom-right.
            vw, vh = self.viewport_size()
            mini = QRectF(self.width() - 104, self.height() - 74, 90, 60)
            p.setPen(QPen(QColor(255, 255, 255, 90), 1))
            p.setBrush(QColor(0, 0, 0, 120))
            p.drawRect(mini)
            if rect.width() > 0 and rect.height() > 0:
                vx = (0 - rect.x()) / rect.width()
                vy = (0 - rect.y()) / rect.height()
                p.setBrush(QColor(255, 255, 255, 60))
                p.drawRect(QRectF(mini.x() + max(0, vx) * mini.width(), mini.y() + max(0, vy) * mini.height(),
                                  min(1, vw / rect.width()) * mini.width(), min(1, vh / rect.height()) * mini.height()))

    # -- spinner -------------------------------------------------------------------------

    def _update_spinner(self) -> None:
        if self.state.develop_state is DevelopState.RUNNING:
            self._spinner.start()
        else:
            self._spinner.stop()

    def _tick(self) -> None:
        self._spinner_phase += 1
        self.update()
