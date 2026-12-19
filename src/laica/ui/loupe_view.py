"""Large single-item view with zoom and pan (US3: FR-010–FR-010d, research R14; feature 002 US2).

Painting only re-draws from an already decoded ``QImage``, so changing zoom never decodes
(SC-002a). The view keeps zoom and a relative centre between items, for comparing bursts.

Zoom is continuous from fit to 200 % (``core.zoom``). The mouse wheel and trackpad pinch zoom at
the pointer; a two-finger trackpad swipe pans when zoomed in (contracts/pointer-input.md,
research H5). While zooming, frames are painted with fast scaling and one smooth frame follows
150 ms after the last change (research H6).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QInputDevice,
    QMouseEvent,
    QNativeGestureEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from laica.core.edits import display_size
from laica.core.models import NO_EDIT, DevelopState, Item, Mark, PhotoEdit, ViewerState
from laica.core.subjects import SubjectInfo, mask_grid
from laica.core.zoom import (
    carry_over,
    centred_on,
    clamp_center,
    fit_scale,
    image_rect,
    next_stop,
    relative_point,
    toggle,
    zoom_to,
)
from laica.ui import theme
from laica.ui.crop_tool import CropSession
from laica.ui.edit_view import edited_image, map_rect, overlay_transform

PAN_FRACTION = 0.10
QUALITY_THUMB, QUALITY_SCREEN, QUALITY_FULL, QUALITY_DEVELOPED = 1, 2, 3, 4
GESTURE_GAP_S = 0.5  # wheel / pinch steps closer than this (same position) form one gesture
WHEEL_STEP = 2 ** 0.25  # zoom factor per 15° mouse-wheel notch (≈ ×1.19)
TRACKPAD_ZOOM_PX = 400.0  # pixels of Mod+trackpad scroll per doubling of the zoom
NO_PIXEL_PAN_PX = 40.0  # pan per notch for trackpads that report no pixel delta
SETTLE_MS = 150  # smooth repaint this long after the last zoom change
ZOOM_LABEL_MS = 1000


def is_trackpad(event: QWheelEvent) -> bool:
    """Trackpad scrolling, as opposed to a mouse wheel (research H5)."""
    dev = event.pointingDevice()
    if dev is not None and dev.type() == QInputDevice.DeviceType.TouchPad:
        return True
    return event.phase() != Qt.ScrollPhase.NoScrollPhase or not event.pixelDelta().isNull()


def zoom_percent(scale: float) -> str:
    return f"{scale * 100:.0f}%"


class LoupeView(QWidget):
    zoom_changed = Signal()  # scale or position changed by the user (not by switching photos)
    face_clicked = Signal(int, object)  # feature 005: face id, global position of the click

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
        self.crop: CropSession | None = None  # feature 017: the crop tool is open
        self._spinner_phase = 0
        self._spinner = QTimer(self)
        self._spinner.setInterval(80)
        self._spinner.timeout.connect(self._tick)
        self.interacting = False  # fast painting while zooming
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(SETTLE_MS)
        self._settle.timeout.connect(self._on_settled)
        self._zoom_label = QTimer(self)
        self._zoom_label.setSingleShot(True)
        self._zoom_label.setInterval(ZOOM_LABEL_MS)
        self._zoom_label.timeout.connect(self.update)
        # Feature 005 (US5): face frames on request; the window provides (id, box, label, state)
        self.show_faces = False
        self.faces_for: Callable[[str], list[tuple[int, tuple[float, float, float, float], str, str]]] = (
            lambda _key: [])
        self.face_rects: dict[int, QRectF] = {}
        # A continuous wheel / pinch zoom: (view position, photo point, photo key, time of the last step)
        self._gesture: tuple[tuple[float, float], tuple[float, float], str, float] | None = None
        self._press_at: QPointF | None = None
        # Feature 006: the suggestion line, "Show why" and the sharpness mask (set by the window)
        self.suggestion_for: Callable[[str], tuple[tuple[str, ...], bool] | None] = lambda _key: None
        self.details_for: Callable[[str], tuple[list[str], list,  # type: ignore[type-arg]
                                                 tuple[float, float, float, float] | None]] = (
            lambda _key: ([], [], None))
        self.show_details = False
        self.show_mask = False
        self.mask_for: Callable[[str], QImage | None] = lambda _key: None
        self.mask_note: Callable[[str], str | None] = lambda _key: None
        # Feature 007: subjects and objects (frames layer, "Show why" for rule 6b)
        self.subjects_for: Callable[[str], SubjectInfo | None] = lambda _key: None
        self.subject_detail_for: Callable[[str], str | None] = lambda _key: None
        self._subject_paths: dict[str, QPainterPath] = {}

    # -- content -------------------------------------------------------------------------

    @property
    def key(self) -> str | None:
        return self.item.base_key if self.item else None

    def show_item(self, item: Item, image: QImage | None, quality: int) -> None:
        """Switch to ``item``, keeping zoom and centre (FR-010b)."""
        if self.item is None or self.item.base_key != item.base_key:
            self.show_details = False
        self.item = item
        self.image = image
        self.quality = quality if image is not None else 0
        self.full_preview_known = False
        self.message = None
        self.state = carry_over(replace(self.state, develop_state=DevelopState.IDLE,
                                        source_is_full_resolution=True), self.fit())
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
        edit = it.edit if it is not None else NO_EDIT
        if it is not None and it.full_width and it.full_height:
            return display_size(it.full_width, it.full_height, edit)  # feature 017: turned, cropped
        if self.image is not None and not self.image.isNull():
            return display_size(self.image.width(), self.image.height(), edit)
        return 1, 1

    @property
    def edit(self) -> PhotoEdit:
        if self.crop is not None:  # the crop tool shows the whole turned picture
            return PhotoEdit(self.crop.turns)
        return self.item.edit if self.item is not None else NO_EDIT

    def shown_image(self) -> QImage | None:
        """The image as displayed (feature 017: turned and cropped)."""
        if self.image is None or self.image.isNull():
            return self.image
        return edited_image(self.image, self.edit)

    def viewport_size(self) -> tuple[int, int]:
        return max(1, self.width()), max(1, self.height())

    def fit(self) -> float:
        return fit_scale(self.full_size(), self.viewport_size())

    def scale(self) -> float:
        """The scale the photo is shown at (fit resolved)."""
        return self.fit() if self.state.scale is None else self.state.scale

    def image_rect(self) -> QRectF:
        """Where the whole photo is drawn, in widget coordinates."""
        return QRectF(*image_rect(self.state, self.full_size(), self.viewport_size()))

    def _clamp_center(self) -> None:
        if self.state.scale is None:
            return
        self.state.center = clamp_center(self.state.center, self.state.scale, self.full_size(),
                                         self.viewport_size())

    def needs_more_pixels(self) -> bool:
        """The shown scale needs more pixels than the current image has (full-RAW trigger)."""
        if self.image is None or self.image.isNull():
            return True
        shown = self.shown_image()
        fw = self.full_size()[0]
        return shown is None or self.scale() > shown.width() / max(1, fw) * 1.01

    # -- zoom / pan ----------------------------------------------------------------------

    def _pointer(self) -> QPointF | None:
        from PySide6.QtGui import QCursor

        p = self.mapFromGlobal(QCursor.pos())
        return QPointF(p) if self.rect().contains(p) else None

    def _apply(self, state: ViewerState, interactive: bool = False) -> None:
        changed = (state.scale, state.center) != (self.state.scale, self.state.center)
        self.state = state
        if interactive:
            self.interacting = True
            self._settle.start()
        if changed:
            self._zoom_label.start()
        self.update()
        if changed:
            self.zoom_changed.emit()

    def set_scale(self, scale: float | None, anchor: QPointF | None = None) -> None:
        """Zoom to ``scale``; from fit, centre on ``anchor`` (or the pointer) as Z does."""
        pos = anchor if anchor is not None else self._pointer()
        point = (pos.x(), pos.y()) if pos is not None and self.image_rect().contains(pos) else None
        self._apply(centred_on(self.state, scale, point, self.full_size(), self.viewport_size()))

    def zoom_at(self, factor: float, pos: QPointF) -> None:
        if self.crop is not None:
            return  # the crop tool works at fit
        """Gesture/wheel zoom by ``factor``; the photo point under ``pos`` stays put. Within one
        continuous gesture (same position, steps < ``GESTURE_GAP_S`` apart) the first point is kept,
        so a clamp at the photo's edges does not add up over the steps."""
        if self.item is None or factor <= 0:
            return
        import time

        now = time.monotonic()
        at = (pos.x(), pos.y())
        g = self._gesture
        if (g is None or g[2] != self.item.base_key or now - g[3] > GESTURE_GAP_S
                or abs(g[0][0] - at[0]) > 1 or abs(g[0][1] - at[1]) > 1):
            point = relative_point(self.state, at, self.full_size(), self.viewport_size())
        else:
            point = g[1]
        self._gesture = (at, point, self.item.base_key, now)
        target = self.scale() * factor
        new = zoom_to(self.state, target, at, self.full_size(), self.viewport_size(), point)
        self._apply(new, interactive=True)

    def toggle_zoom(self, anchor: QPointF | None = None) -> None:
        target = toggle(self.state.scale, self.fit())
        if target is None and self.state.scale is None:
            return  # fit is already ≥ 100 %
        self.set_scale(target, anchor)

    def step_zoom(self, direction: int) -> None:
        self.set_scale(next_stop(self.state.scale, self.fit(), 1 if direction > 0 else -1))

    def pan(self, dx: float, dy: float) -> None:
        """Pan by fractions of the view (Shift+arrow = 10 %)."""
        vw, vh = self.viewport_size()
        self.pan_pixels(-dx * vw, -dy * vh)

    def pan_pixels(self, dx: float, dy: float) -> None:
        """Move the photo by (dx, dy) screen pixels (drag, trackpad swipe)."""
        if self.state.scale is None:
            return
        fw, fh = self.full_size()
        s = self.state.scale
        cx, cy = self.state.center
        center = clamp_center((cx - dx / (fw * s), cy - dy / (fh * s)), s, self.full_size(),
                              self.viewport_size())
        self._apply(replace(self.state, center=center))

    @property
    def zoomed(self) -> bool:
        return self.state.scale is not None

    @property
    def zoom_label_visible(self) -> bool:
        return self._zoom_label.isActive()

    def _on_settled(self) -> None:
        self.interacting = False
        self.update()

    # -- events --------------------------------------------------------------------------

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.state = carry_over(self.state, self.fit())
        self._clamp_center()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        event.accept()
        if self.item is None or self.crop is not None:
            return
        mod = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if is_trackpad(event):
            px = event.pixelDelta()
            if mod:  # Mod + two-finger scroll zooms proportionally
                dy = px.y() if not px.isNull() else event.angleDelta().y() / 120 * NO_PIXEL_PAN_PX
                self.zoom_at(2 ** (dy / TRACKPAD_ZOOM_PX), event.position())
            elif self.zoomed:  # two-finger swipe pans; nothing at fit
                if px.isNull():
                    a = event.angleDelta()
                    self.pan_pixels(a.x() / 120 * NO_PIXEL_PAN_PX, a.y() / 120 * NO_PIXEL_PAN_PX)
                else:
                    self.pan_pixels(px.x(), px.y())
            return
        notches = event.angleDelta().y() / 120
        if notches:
            self.zoom_at(WHEEL_STEP ** notches, event.position())

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.NativeGesture:
            assert isinstance(event, QNativeGestureEvent)
            if event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
                self.zoom_at(1 + event.value(), event.position())
            event.accept()
            return True
        return super().event(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.crop is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self.crop.press(event.position(), self.image_rect())
                self.update()
            return
        self._press_at = event.position()
        if event.button() == Qt.MouseButton.LeftButton and self.zoomed:
            self._drag_from = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.crop is not None:
            if self.crop.drag:
                self.crop.drag_to(event.position(), self.image_rect())
                self.update()
            return
        if self._drag_from is None:
            return
        delta = event.position() - self._drag_from
        self._drag_from = event.position()
        self.pan_pixels(delta.x(), delta.y())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.crop is not None:
            self.crop.release()
            self.update()
            return
        self._drag_from = None
        self.unsetCursor()
        pressed, self._press_at = self._press_at, None
        if self.show_faces and pressed is not None and (event.position() - pressed).manhattanLength() < 4:
            fid = self.face_at(event.position())
            if fid is not None:
                self.face_clicked.emit(fid, event.globalPosition().toPoint())

    def face_at(self, pos: QPointF) -> int | None:
        for fid, r in self.face_rects.items():
            if r.contains(pos):
                return fid
        return None

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.crop is not None:
            return  # no zoom while cropping (the tool works at fit)
        self.toggle_zoom(event.position())

    # -- painting ------------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not self.interacting)
        if self.item is None:
            return
        rect = self.image_rect()
        shown = self.shown_image()
        if shown is not None and not shown.isNull():
            visible = rect.intersected(QRectF(self.rect()))
            if visible.width() > 0 and visible.height() > 0:
                sx = shown.width() / rect.width()
                sy = shown.height() / rect.height()
                src = QRectF((visible.x() - rect.x()) * sx, (visible.y() - rect.y()) * sy,
                             visible.width() * sx, visible.height() * sy)
                p.drawImage(visible, shown, src)
        else:
            self._note(p, QPointF(self.width() / 2, self.height() / 2),
                       self.message or "Loading…", theme.TEXT_DIM, center=True)
        if self.crop is not None:  # feature 017: only the frame while cropping
            self.crop.paint(p, rect)
            self._note(p, QPointF(self.width() / 2, 24), self.crop.label(), theme.TEXT, center=True)
            return
        self._paint_mask(p, rect)
        self._paint_subjects(p, rect)
        self._paint_faces(p, rect)
        self._paint_details(p, rect)
        self._paint_overlays(p, rect)

    def _paint_mask(self, p: QPainter, rect: QRectF) -> None:
        """Feature 006 (US6): the sharpness mask, drawn into the same rectangle as the photo, so
        it stays aligned at every zoom and position."""
        if not self.show_mask or self.item is None:
            return
        mask = self.mask_for(self.item.base_key)
        if mask is None or mask.isNull():
            return
        mask = edited_image(mask, self.edit)  # feature 017: the mask turns and crops with the photo
        visible = rect.intersected(QRectF(self.rect()))
        if visible.width() <= 0 or visible.height() <= 0:
            return
        sx, sy = mask.width() / rect.width(), mask.height() / rect.height()
        src = QRectF((visible.x() - rect.x()) * sx, (visible.y() - rect.y()) * sy,
                     visible.width() * sx, visible.height() * sy)
        p.drawImage(visible, mask, src)

    def subject_path(self, key: str, info: SubjectInfo) -> QPainterPath | None:
        """The subject's outline in photo fractions (0–1), from its mask cells (cached per photo)."""
        cached = self._subject_paths.get(key)
        if cached is not None:
            return cached
        grid = mask_grid(info)
        if grid is None:
            return None
        n = grid.shape[0]
        path = QPainterPath()
        for r in range(n):
            c = 0
            while c < n:  # one rectangle per run of cells: fewer shapes to unite
                if not grid[r, c]:
                    c += 1
                    continue
                start = c
                while c < n and grid[r, c]:
                    c += 1
                path.addRect(QRectF(start / n, r / n, (c - start) / n, 1 / n))
        path = path.simplified()
        if len(self._subject_paths) > 64:
            self._subject_paths.clear()
        self._subject_paths[key] = path
        return path

    def _draw_subject(self, p: QPainter, rect: QRectF, key: str, info: SubjectInfo, colour: str,
                      label: str | None) -> None:
        path = self.subject_path(key, info)
        if path is None:
            return
        outline = overlay_transform(self.edit, rect).map(path)  # feature 017
        clip = QPainterPath()
        clip.addRect(rect)
        outline = outline.intersected(clip)
        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(colour), 2, Qt.PenStyle.DashLine))
        p.drawPath(outline)
        if label:
            self._tag(p, outline.boundingRect().bottomLeft() + QPointF(0, 3), label, colour)
        p.restore()

    def _tag(self, p: QPainter, at: QPointF, text: str, colour: str) -> QRectF:
        p.save()
        p.setFont(theme.resized_font(p.font(), -1))
        fm = p.fontMetrics()
        tag = QRectF(at.x(), at.y(), fm.horizontalAdvance(text) + 10, fm.height() + 4)
        path = QPainterPath()
        path.addRoundedRect(tag, 4, 4)
        p.fillPath(path, QColor(0, 0, 0, 170))
        p.setPen(QColor(colour))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()
        return tag

    def object_rects(self, rect: QRectF) -> list[tuple[QRectF, str]]:
        """Named objects of the current photo as view rectangles with labels (frames on)."""
        if self.item is None:
            return []
        info = self.subjects_for(self.item.base_key)
        if info is None:
            return []
        out = []
        for o in info.objects:
            r = map_rect(self.edit, rect, o.box)  # feature 017
            if r is not None:
                out.append((r, o.name))
        return out

    def _paint_subjects(self, p: QPainter, rect: QRectF) -> None:
        """Feature 007 (US3): with the frames on, the main subject's outline and the named objects."""
        if not self.show_faces or self.item is None:
            return
        key = self.item.base_key
        info = self.subjects_for(key)
        if info is None:
            return
        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(theme.OBJECT), 1))
        for r, name in self.object_rects(rect):
            p.drawRect(r)
            self._tag(p, QPointF(r.x(), r.y() + 2), name, theme.OBJECT)
        p.restore()
        if info.clear:
            self._draw_subject(p, rect, key, info, theme.SUBJECT,
                               f"subject: {info.subject_name}" if info.subject_name else "subject")
        if not info.clear and not info.objects and not self.faces_for(key):
            self._note(p, QPointF(self.width() / 2, self.height() - 60), "Nothing recognised", theme.TEXT_DIM,
                       center=True)

    def _paint_details(self, p: QPainter, rect: QRectF) -> None:
        """Feature 006 (US3): the checked faces and the sharpest area of a suggested photo."""
        if not self.show_details or self.item is None:
            return
        texts, faces, sharpest = self.details_for(self.item.base_key)

        def box(b: tuple[float, float, float, float]) -> QRectF:
            return map_rect(self.edit, rect, b) or QRectF()  # feature 017

        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(theme.SUGGEST), 2, Qt.PenStyle.DashLine))
        for face in faces:
            b, label = face if len(face) == 2 and isinstance(face[1], str) else (face, "")
            r = box(b)
            p.drawRoundedRect(r, 4, 4)
            if label:
                p.save()
                p.setFont(theme.resized_font(p.font(), -1))
                fm = p.fontMetrics()
                tag = QRectF(r.x(), r.bottom() + 3, fm.horizontalAdvance(label) + 10, fm.height() + 4)
                path = QPainterPath()
                path.addRoundedRect(tag, 4, 4)
                p.fillPath(path, QColor(0, 0, 0, 180))
                p.setPen(QColor(theme.SUGGEST))
                p.drawText(tag, Qt.AlignmentFlag.AlignCenter, label)
                p.restore()
        if sharpest is not None:
            p.setPen(QPen(QColor(theme.KEEP), 2, Qt.PenStyle.DashLine))
            p.drawRect(box(sharpest))
        p.restore()
        subject_label = self.subject_detail_for(self.item.base_key)
        info = self.subjects_for(self.item.base_key) if subject_label else None
        if subject_label and info is not None:
            self._draw_subject(p, rect, self.item.base_key, info, theme.SUGGEST, subject_label)
        y = 60.0
        for text in texts or ["No reason recorded"]:
            r = self._note(p, QPointF(self.width() / 2, y), text, theme.SUGGEST, center=True)
            y = r.bottom() + 6 + r.height() / 2
        self._note(p, QPointF(self.width() / 2, y), "orange: the faces or the subject and their focus · green: sharpest area",
                   theme.TEXT_DIM, center=True)

    def _paint_faces(self, p: QPainter, rect: QRectF) -> None:
        """Face frames with names, "?" for suggestions, "+" for unnamed faces (US5)."""
        self.face_rects = {}
        if not self.show_faces or self.item is None:
            return
        p.save()
        p.setFont(theme.resized_font(p.font(), -1))
        for fid, fbox, label, state in self.faces_for(self.item.base_key):
            mapped = map_rect(self.edit, rect, fbox)  # feature 017
            if mapped is None:
                continue
            r = mapped
            self.face_rects[fid] = r
            colour = QColor(theme.TYPE_SUGGESTED if state == "SUGGESTED" else
                            theme.ACCENT if state in ("NAMED", "CONFIRMED") else theme.TEXT_DIM)
            p.setPen(QPen(colour, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 4, 4)
            text = label + (" ?" if state == "SUGGESTED" else "")
            fm = p.fontMetrics()
            tag = QRectF(r.x(), r.bottom() + 3, fm.horizontalAdvance(text) + 10, fm.height() + 4)
            path = QPainterPath()
            path.addRoundedRect(tag, 4, 4)
            p.fillPath(path, QColor(0, 0, 0, 170))
            p.setPen(colour)
            p.drawText(tag, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()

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
            r = self._note(p, QPointF(x, y), "★" * it.rating + "☆" * (5 - it.rating), theme.STAR)
            x = r.right() + 8
        suggestion = self.suggestion_for(it.base_key)  # feature 006: visibly not a decision
        if suggestion is not None:
            reasons, confirmed = suggestion
            text = ("Rejected from suggestions: " if confirmed else "Suggested to remove: ") + " · ".join(reasons)
            self._note(p, QPointF(x, y), text, theme.TEXT_DIM if confirmed else theme.SUGGEST)
        # Name and zoom, bottom-left.
        level = "Fit" if self.state.scale is None else zoom_percent(self.state.scale)
        label = f"{it.display_name}   {level}"
        self._note(p, QPointF(14, self.height() - 44), label, theme.TEXT)
        if self.zoom_label_visible:  # large percentage while zooming (FR-015)
            p.save()
            p.setFont(theme.resized_font(p.font(), 4))
            self._note(p, QPointF(self.width() / 2, self.height() / 2),
                       zoom_percent(self.scale()), theme.TEXT, center=True)
            p.restore()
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
        if self.show_mask:
            note = self.mask_note(it.base_key)
            if note:
                notices.append((note, theme.TEXT_DIM))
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
