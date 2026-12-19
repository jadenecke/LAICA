"""Comparison grid: pick the best photos of a group (feature 003 US3, research G9, G10).

``ComparisonSession`` holds the candidates and what is shown (no Qt). ``CompareView`` paints up to
four of them in a 2×2 grid (one or two remaining: side by side, larger). Feature 009: each photo
zooms on its own (``ComparisonSession.views``); with **Link zoom** on, all photos share one zoom — a
scale relative to each photo's full size and a relative centre, each tile clamped to its own photo
(specs/009-finish-and-export/contracts/comparison-zoom.md).

Pointer input: the wheel and a two-finger swipe over a photo at fit slide through the candidates;
Mod+wheel and pinch zoom the photo under the pointer; a swipe or drag pans that photo while it is
zoomed; a click focuses a photo; a double-click toggles that photo fit ↔ 100 %. Zoom keys act on
the focused photo.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QMouseEvent,
    QNativeGestureEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from laica.core.edits import display_size
from laica.core.models import NO_EDIT, Item, Mark, PhotoEdit, ViewerState
from laica.core.zoom import clamp_center, fit_scale, image_rect, next_stop, toggle, zoom_to
from laica.ui import theme
from laica.ui.edit_view import edited_image
from laica.ui.loupe_view import (
    NO_PIXEL_PAN_PX,
    SETTLE_MS,
    TRACKPAD_ZOOM_PX,
    WHEEL_STEP,
    is_trackpad,
    zoom_percent,
)

PAGE = 4  # the default page size
GRID_SIZES = (1, 2, 4, 6, 9, 12, 16)  # feature 017: photos per page (contracts/compare-grid.md)


def grid_layout(n: int, shape: float) -> tuple[int, int]:
    """(columns, rows) that show ``n`` photos largest; ``shape`` = (area width / height) divided by
    the photos' width / height. Up to four photos keep the familiar 2×2 / 2×1 / 1×1."""
    if n <= 0:
        return 0, 0
    if n <= 4:
        return (2, 2) if n >= 3 else (2, 1) if n == 2 else (1, 1)
    best, best_size = (1, n), -1.0
    for cols in range(1, n + 1):
        rows = -(-n // cols)
        size = min(shape / cols, 1.0 / rows)  # photo height in units of the area height
        if size > best_size + 1e-9:
            best, best_size = (cols, rows), size
    return best
SWIPE_PAGE_PX = 120.0  # two-finger swipe distance per page at fit (research G10)
GAP = 6
TOP_BAR = 30


class Source(StrEnum):
    """How the candidates were chosen (data-model.md ComparisonSession.source, research G9)."""

    SELECTION = "SELECTION"
    STARS = "STARS"
    KEPT = "KEPT"
    ALL = "ALL"


@dataclass
class ComparisonSession:
    """data-model.md ComparisonSession (in memory only)."""

    group_id: str
    source: Source
    threshold: int
    candidates: list[str]
    first: int = 0
    focus: int = 0
    removed: dict[str, int] = field(default_factory=dict)  # key → index it had (undo restores it there)
    # Feature 009 (data-model.md ComparisonSession): a zoom per photo, or one shared when linked.
    views: dict[str, ViewerState] = field(default_factory=dict)  # a missing key = fit
    linked: bool = False
    shared: ViewerState = field(default_factory=ViewerState)
    per_page: int = PAGE  # feature 017: photos per page (GRID_SIZES)
    shape: float = 1.5  # area aspect ÷ photo aspect, set by the view (grid_layout)

    # -- zoom state --------------------------------------------------------------------------

    def view_of(self, key: str | None) -> ViewerState:
        if self.linked:
            return self.shared
        return self.views.get(key, ViewerState()) if key is not None else ViewerState()

    @property
    def view(self) -> ViewerState:
        """The focused photo's zoom (the shared one when linked)."""
        return self.view_of(self.focus_key)

    def set_view(self, key: str, state: ViewerState) -> None:
        if self.linked:
            self.shared = state
        else:
            self.views[key] = state

    def set_linked(self, on: bool) -> None:
        """On: every photo takes the focused photo's zoom. Off: each keeps the zoom it shows."""
        if on == self.linked:
            return
        if on:
            self.shared = self.view_of(self.focus_key)
        else:
            self.views = {k: self.shared for k in self.candidates}
        self.linked = on

    # -- building --------------------------------------------------------------------------

    @staticmethod
    def pick(members: Sequence[str], items: Mapping[str, Item], selection: Sequence[str],
             threshold: int, source: Source | None = None) -> tuple[Source, list[str]]:
        """Candidates in gallery order: the selection (2+ photos), else ≥ threshold stars, else
        kept, else all; rejected photos never (research G9). ``source`` forces one rule."""
        alive = [k for k in members if k in items and items[k].mark is not Mark.REJECT]
        if source is None or source is Source.SELECTION:
            chosen = [k for k in selection if k in items and items[k].mark is not Mark.REJECT]
            if len(chosen) > 1 or source is Source.SELECTION:
                return Source.SELECTION, chosen
        if source in (None, Source.STARS):
            stars = [k for k in alive if items[k].rating >= max(1, threshold)]
            if stars or source is Source.STARS:
                return Source.STARS, stars
        if source in (None, Source.KEPT):
            kept = [k for k in alive if items[k].mark is Mark.KEEP]
            if kept or source is Source.KEPT:
                return Source.KEPT, kept
        return Source.ALL, alive

    def set_candidates(self, source: Source, candidates: list[str], focus_key: str | None = None) -> None:
        self.source = source
        self.candidates = list(candidates)
        self.removed.clear()
        self.first = 0
        self.focus = 0
        if focus_key in self.candidates:
            self.focus = self.candidates.index(focus_key)
            self._show_focus()

    # -- what is shown ---------------------------------------------------------------------

    @property
    def focus_key(self) -> str | None:
        return self.candidates[self.focus] if self.candidates else None

    def shown(self) -> list[str]:
        return self.candidates[self.first:self.first + self.per_page]

    def layout(self) -> tuple[int, int]:
        """(columns, rows): 2×2 for three or four shown, 2×1 for two, 1×1 for one; larger pages
        by ``grid_layout`` (feature 017)."""
        return grid_layout(len(self.shown()), self.shape)

    @property
    def row(self) -> int:
        """Photos per row of the grid at this page size."""
        return max(1, grid_layout(self.per_page, self.shape)[0]) if self.per_page > 1 else 1

    def set_per_page(self, n: int) -> None:
        """A new page size; the page starts at a multiple of it, with the focused photo on it."""
        self.per_page = max(1, n)
        self.first = (self.focus // self.per_page) * self.per_page
        self._show_focus()

    def counter(self) -> str:
        n, total = len(self.shown()), len(self.candidates)
        if total == 0:
            return "No photos"
        if n == 1:
            return f"{self.first + 1} of {total}"
        return f"{self.first + 1}–{self.first + n} of {total}"

    def _show_focus(self) -> None:
        """Slide by rows until the focused photo is shown."""
        if not self.candidates:
            self.first = self.focus = 0
            return
        self.focus = max(0, min(self.focus, len(self.candidates) - 1))
        step = self.row
        while self.focus < self.first:
            self.first = max(0, self.first - step)
        while self.focus >= self.first + self.per_page:
            self.first += step

    # -- moving ----------------------------------------------------------------------------

    def page(self, step: int) -> bool:
        """Slide by one page; the focus moves to the first shown photo."""
        first = max(0, self.first + step * self.per_page)
        if first >= len(self.candidates) or first == self.first:
            return False
        self.first = first
        self.focus = first
        return True

    def move_focus(self, dx: int, dy: int) -> None:
        """Arrows: left/right by one, up/down by a row; the grid slides at its edges."""
        if not self.candidates:
            return
        self.focus = max(0, min(len(self.candidates) - 1, self.focus + dx + self.row * dy))
        self._show_focus()

    def home_end(self, end: bool) -> None:
        if not self.candidates:
            return
        self.focus = len(self.candidates) - 1 if end else 0
        if end:
            self.first = max(0, len(self.candidates) - self.per_page)
        else:
            self.first = 0

    # -- removing and restoring ------------------------------------------------------------

    def remove(self, key: str) -> bool:
        """Drop a candidate (it was rejected); the next one moves up, the order stays."""
        if key not in self.candidates:
            return False
        i = self.candidates.index(key)
        self.candidates.pop(i)
        self.removed[key] = i
        if i < self.focus:
            self.focus -= 1
        self.focus = max(0, min(self.focus, len(self.candidates) - 1))
        if len(self.candidates) - self.first < self.per_page:
            self.first = max(0, min(self.first, len(self.candidates) - self.per_page))
        self._show_focus()
        return True

    def restore(self, key: str) -> bool:
        """Put a removed candidate back at its place (undo)."""
        if key not in self.removed or key in self.candidates:
            return False
        i = min(self.removed.pop(key), len(self.candidates))
        self.candidates.insert(i, key)
        self.focus = i
        self._show_focus()
        return True


@dataclass
class _Tile:
    key: str
    rect: QRect
    full: tuple[int, int]
    state: ViewerState


class CompareView(QWidget):
    """The comparison page (context C)."""

    view_changed = Signal()  # slide, focus or zoom changed by the user
    focus_changed = Signal(str)
    grid_changed = Signal(int)  # feature 017: photos per page

    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.session: ComparisonSession | None = None
        self.items: Callable[[str], Item | None] = lambda _k: None
        self.title = ""
        self._images: dict[str, QImage] = {}
        self._quality: dict[str, int] = {}
        self._swipe = 0.0
        self._drag_from: QPointF | None = None
        self.interacting = False
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(SETTLE_MS)
        self._settle.timeout.connect(self._on_settled)
        # Feature 006 (US6): the sharpness mask per tile, provided by the window
        self.show_mask = False
        self.mask_for: Callable[[str], QImage | None] = lambda _k: None

    # -- content -----------------------------------------------------------------------------

    def start(self, session: ComparisonSession, title: str) -> None:
        self.session = session
        self.title = title
        self._images.clear()
        self._quality.clear()
        self._swipe = 0.0
        self.update()

    def stop(self) -> None:
        self.session = None
        self._images.clear()
        self._quality.clear()

    def shown_keys(self) -> list[str]:
        return self.session.shown() if self.session is not None else []

    def counter_text(self) -> str:
        return self.session.counter() if self.session is not None else ""

    def image_for(self, key: str) -> QImage | None:
        return self._images.get(key)

    def offer_image(self, key: str, image: QImage | None, quality: int) -> bool:
        """Use ``image`` for ``key`` if it is better than what the tile has."""
        if image is None or image.isNull() or quality < self._quality.get(key, -1):
            return False
        self._images[key] = image
        self._quality[key] = quality
        if key in self.shown_keys():
            self.update()
        return True

    def changed(self) -> None:
        """The session changed (keys, removal, undo): repaint and tell the window."""
        self.update()
        self.view_changed.emit()
        if self.session is not None and self.session.focus_key is not None:
            self.focus_changed.emit(self.session.focus_key)

    # -- geometry ----------------------------------------------------------------------------

    def _update_shape(self) -> None:
        """Feature 017: the area's shape relative to the photos' (median aspect), for the grid."""
        s = self.session
        if s is None:
            return
        area = self.rect().adjusted(GAP, TOP_BAR, -GAP, -GAP)
        aspects = sorted(w / h for w, h in (self._full_size(k) for k in s.shown()) if h)
        photo = aspects[len(aspects) // 2] if aspects else 1.5
        s.shape = (max(1, area.width()) / max(1, area.height())) / max(photo, 1e-3)

    def tile_rects(self) -> list[QRect]:
        if self.session is None:
            return []
        self._update_shape()
        cols, rows = self.session.layout()
        if not cols:
            return []
        area = self.rect().adjusted(GAP, TOP_BAR, -GAP, -GAP)
        w = (area.width() - (cols - 1) * GAP) // cols
        h = (area.height() - (rows - 1) * GAP) // rows
        n = len(self.session.shown())
        return [QRect(area.x() + (i % cols) * (w + GAP), area.y() + (i // cols) * (h + GAP), w, h)
                for i in range(n)]

    def _full_size(self, key: str) -> tuple[int, int]:
        it = self.items(key)
        edit = it.edit if it is not None else NO_EDIT
        if it is not None and it.full_width and it.full_height:
            return display_size(it.full_width, it.full_height, edit)  # feature 017: turned, cropped
        img = self._images.get(key)
        if img is not None and not img.isNull():
            return display_size(img.width(), img.height(), edit)
        return 1, 1

    def _edit(self, key: str) -> PhotoEdit:
        it = self.items(key)
        return it.edit if it is not None else NO_EDIT

    def _tile_state(self, key: str, full: tuple[int, int], rect: QRect) -> ViewerState:
        """The photo's zoom (or the linked one) applied to its tile, clamped to its photo."""
        assert self.session is not None
        shared = self.session.view_of(key)
        vp = (max(1, rect.width()), max(1, rect.height()))
        if shared.scale is None or shared.scale <= fit_scale(full, vp):
            return replace(shared, scale=None)
        return replace(shared, center=clamp_center(shared.center, shared.scale, full, vp))

    def tiles(self) -> list[_Tile]:
        result = []
        for key, rect in zip(self.shown_keys(), self.tile_rects(), strict=True):
            full = self._full_size(key)
            result.append(_Tile(key, rect, full, self._tile_state(key, full, rect)))
        return result

    def tile_at(self, pos: QPointF) -> tuple[int, _Tile] | None:
        for i, t in enumerate(self.tiles()):
            if t.rect.contains(pos.toPoint()):
                return i, t
        return None

    def tile_scale(self, i: int) -> float:
        t = self.tiles()[i]
        vp = (t.rect.width(), t.rect.height())
        return fit_scale(t.full, vp) if t.state.scale is None else t.state.scale

    def tile_relative_center(self, i: int) -> tuple[float, float]:
        t = self.tiles()[i]
        return t.state.center

    # -- zoom and slide ----------------------------------------------------------------------

    @property
    def zoomed(self) -> bool:
        """The focused photo is zoomed in."""
        return self.session is not None and self.session.view.scale is not None

    def zoomed_at(self, pos: QPointF) -> bool:
        hit = self.tile_at(pos)
        return hit is not None and hit[1].state.scale is not None

    def _set_view(self, key: str, state: ViewerState, interactive: bool = False) -> None:
        assert self.session is not None
        self.session.set_view(key, state)
        if interactive:
            self.interacting = True
            self._settle.start()
        self.changed()

    def _focus_tile(self) -> tuple[int, _Tile] | None:
        tiles = self.tiles()
        if self.session is None or not tiles:
            return None
        i = self.session.focus - self.session.first
        return (i, tiles[i]) if 0 <= i < len(tiles) else (0, tiles[0])

    def _focus_or(self, pos: QPointF | None) -> tuple[tuple[int, _Tile] | None, QPointF | None]:
        """Keys act on the focused photo; ``pos`` only anchors when it is over that photo."""
        hit = self._focus_tile()
        if hit is None or pos is None or not hit[1].rect.contains(pos.toPoint()):
            return hit, None
        return hit, pos

    def zoom_at(self, factor: float, pos: QPointF) -> None:
        """Mod+wheel, pinch: the photo under the pointer (the focused one if none)."""
        hit = self.tile_at(pos) or self._focus_tile()
        if hit is None or factor <= 0:
            return
        _i, t = hit
        vp = (t.rect.width(), t.rect.height())
        current = fit_scale(t.full, vp) if t.state.scale is None else t.state.scale
        local = (pos.x() - t.rect.x(), pos.y() - t.rect.y())
        new = zoom_to(t.state, current * factor, local, t.full, vp)
        self._set_view(t.key, new, interactive=True)

    def _scale_tile(self, t: _Tile, scale: float | None, pos: QPointF | None) -> None:
        vp = (t.rect.width(), t.rect.height())
        if scale is None:
            self._set_view(t.key, replace(t.state, scale=None))
            return
        anchor = (pos.x() - t.rect.x(), pos.y() - t.rect.y()) if pos is not None else (vp[0] / 2, vp[1] / 2)
        if t.state.scale is None:
            from laica.core.zoom import centred_on

            new = centred_on(t.state, scale, anchor, t.full, vp)
        else:
            new = zoom_to(t.state, scale, None, t.full, vp)
        self._set_view(t.key, new)

    def set_scale(self, scale: float | None, pos: QPointF | None = None) -> None:
        """The focused photo (``pos`` anchors when it is over it)."""
        hit, pos = self._focus_or(pos)
        if hit is not None:
            self._scale_tile(hit[1], scale, pos)

    def toggle_zoom(self, pos: QPointF | None = None) -> None:
        """Z: the focused photo, fit ↔ 100 %."""
        hit, pos = self._focus_or(pos)
        if hit is None:
            return
        t = hit[1]
        self._scale_tile(t, toggle(t.state.scale, fit_scale(t.full, (t.rect.width(), t.rect.height()))), pos)

    def toggle_zoom_at(self, pos: QPointF) -> None:
        """Double-click: the photo under the pointer, fit ↔ 100 % at the point."""
        hit = self.tile_at(pos)
        if hit is None or self.session is None:
            return
        i, t = hit
        self.session.focus = self.session.first + i  # a double-click is a click too
        self._scale_tile(t, toggle(t.state.scale, fit_scale(t.full, (t.rect.width(), t.rect.height()))), pos)

    def step_zoom(self, direction: int) -> None:
        hit = self._focus_tile()
        if hit is None:
            return
        t = hit[1]
        fit = fit_scale(t.full, (t.rect.width(), t.rect.height()))
        self._scale_tile(t, next_stop(t.state.scale, fit, 1 if direction > 0 else -1), None)

    def pan_pixels(self, dx: float, dy: float, pos: QPointF | None = None) -> None:
        """Pan the photo under ``pos`` (the focused one without a position)."""
        hit = (self.tile_at(pos) if pos is not None else None) or self._focus_tile()
        if hit is None or hit[1].state.scale is None:
            return
        t = hit[1]
        s = t.state.scale
        assert s is not None
        fw, fh = t.full
        cx, cy = t.state.center
        center = clamp_center((cx - dx / (fw * s), cy - dy / (fh * s)), s, t.full, (t.rect.width(), t.rect.height()))
        self._set_view(t.key, replace(t.state, center=center))

    def set_linked(self, on: bool) -> None:
        if self.session is not None:
            self.session.set_linked(on)
            self.changed()

    def slide(self, step: int) -> None:
        if self.session is not None and self.session.page(step):
            self.changed()

    def _on_settled(self) -> None:
        self.interacting = False
        self.update()

    # -- events ------------------------------------------------------------------------------

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        event.accept()
        if self.session is None:
            return
        mod = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if is_trackpad(event):
            px = event.pixelDelta()
            if mod:
                dy = px.y() if not px.isNull() else event.angleDelta().y() / 120 * NO_PIXEL_PAN_PX
                self.zoom_at(2 ** (dy / TRACKPAD_ZOOM_PX), event.position())
                return
            if px.isNull():
                a = event.angleDelta()
                dx, dy = a.x() / 120 * NO_PIXEL_PAN_PX, a.y() / 120 * NO_PIXEL_PAN_PX
            else:
                dx, dy = float(px.x()), float(px.y())
            if self.zoomed_at(event.position()):
                self.pan_pixels(dx, dy, event.position())
                return
            # At fit a swipe slides: one page per SWIPE_PAGE_PX in either direction.
            self._swipe += dx if abs(dx) >= abs(dy) else dy
            if abs(self._swipe) >= SWIPE_PAGE_PX:
                self.slide(1 if self._swipe < 0 else -1)
                self._swipe = 0.0
            if event.phase() in (Qt.ScrollPhase.ScrollEnd, Qt.ScrollPhase.ScrollBegin):
                self._swipe = 0.0
            return
        notches = event.angleDelta().y() / 120
        if not notches:
            return
        if mod:
            self.zoom_at(WHEEL_STEP ** notches, event.position())
        else:
            self.slide(1 if notches < 0 else -1)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.NativeGesture:
            assert isinstance(event, QNativeGestureEvent)
            if event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
                self.zoom_at(1 + event.value(), event.position())
            event.accept()
            return True
        return super().event(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self.session is None:
            return
        minus, _label, plus = self.grid_controls()
        pos = event.position().toPoint()
        if minus.contains(pos) or plus.contains(pos):
            self.step_grid(+1 if plus.contains(pos) else -1)
            return
        hit = self.tile_at(event.position())
        if hit is not None:
            i, _t = hit
            if self.session.first + i != self.session.focus:
                self.session.focus = self.session.first + i
                self.changed()
        if self.zoomed_at(event.position()):
            self._drag_from = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_from is None:
            return
        delta = event.position() - self._drag_from
        self._drag_from = event.position()
        self.pan_pixels(delta.x(), delta.y())  # the pressed photo is the focused one

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._drag_from = None
        self.unsetCursor()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.toggle_zoom_at(event.position())

    # -- painting ----------------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not self.interacting)
        s = self.session
        if s is None:
            return
        self._paint_header(p, s)
        if not s.candidates:
            p.setPen(QColor(theme.TEXT_DIM))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No photos left to compare")
            return
        for i, t in enumerate(self.tiles()):
            self._paint_tile(p, t, s.first + i == s.focus)

    def _paint_header(self, p: QPainter, s: ComparisonSession) -> None:
        p.save()
        p.setPen(QColor(theme.TEXT_DIM))
        level = "Fit" if s.view.scale is None else zoom_percent(s.view.scale)
        if s.linked:
            level += " (linked)"
        rule = {Source.SELECTION: "selection", Source.STARS: f"≥ {s.threshold}★", Source.KEPT: "kept",
                Source.ALL: "all photos"}[s.source]
        text = f"{self.title}   ·   {s.counter()}   ·   {rule}   ·   {level}"
        p.drawText(QRect(GAP, 0, self.width() - 2 * GAP, TOP_BAR), Qt.AlignmentFlag.AlignCenter, text)
        # Feature 017: photos per page, "−  n  +" at the right (click, or Alt+Minus / Alt+Plus)
        minus, label, plus = self.grid_controls()
        p.setPen(QColor(theme.TEXT))
        p.drawText(minus, Qt.AlignmentFlag.AlignCenter, "−")
        p.drawText(plus, Qt.AlignmentFlag.AlignCenter, "+")
        p.setPen(QColor(theme.TEXT_DIM))
        p.drawText(label, Qt.AlignmentFlag.AlignCenter, f"{s.per_page} per page")
        p.restore()

    def grid_controls(self) -> tuple[QRect, QRect, QRect]:
        """Where the page-size stepper is drawn: (minus, label, plus)."""
        right = self.width() - GAP
        plus = QRect(right - 22, 4, 22, TOP_BAR - 8)
        label = QRect(plus.left() - 84, 4, 84, TOP_BAR - 8)
        minus = QRect(label.left() - 22, 4, 22, TOP_BAR - 8)
        return minus, label, plus

    def step_grid(self, direction: int) -> int | None:
        """Next larger / smaller page size; returns the new size (None at the end)."""
        s = self.session
        if s is None:
            return None
        sizes = GRID_SIZES
        if direction > 0:
            bigger = [n for n in sizes if n > s.per_page]
            new = bigger[0] if bigger else None
        else:
            smaller = [n for n in sizes if n < s.per_page]
            new = smaller[-1] if smaller else None
        if new is None:
            return None
        s.set_per_page(new)
        self.grid_changed.emit(new)
        self.changed()
        return new

    def _paint_tile(self, p: QPainter, t: _Tile, focused: bool) -> None:
        p.save()
        p.setClipRect(t.rect)
        p.fillRect(t.rect, QColor(theme.SURFACE))
        img = self._images.get(t.key)
        if img is not None:
            img = edited_image(img, self._edit(t.key))  # feature 017
        x, y, w, h = image_rect(t.state, t.full, (t.rect.width(), t.rect.height()))
        dest = QRectF(t.rect.x() + x, t.rect.y() + y, w, h)
        if img is not None and not img.isNull():
            visible = dest.intersected(QRectF(t.rect))
            if visible.width() > 0 and visible.height() > 0:
                sx, sy = img.width() / dest.width(), img.height() / dest.height()
                src = QRectF((visible.x() - dest.x()) * sx, (visible.y() - dest.y()) * sy,
                             visible.width() * sx, visible.height() * sy)
                p.drawImage(visible, img, src)
                mask = self.mask_for(t.key) if self.show_mask else None
                if mask is not None and not mask.isNull():
                    mask = edited_image(mask, self._edit(t.key))  # same rectangle: aligned at any zoom
                    mx, my = mask.width() / dest.width(), mask.height() / dest.height()
                    p.drawImage(visible, mask, QRectF((visible.x() - dest.x()) * mx, (visible.y() - dest.y()) * my,
                                                      visible.width() * mx, visible.height() * my))
        else:
            p.setPen(QColor(theme.TEXT_DIM))
            p.drawText(t.rect, Qt.AlignmentFlag.AlignCenter, "Loading…")
        it = self.items(t.key)
        if it is not None:
            self._paint_badges(p, t.rect, it)
        p.restore()
        if focused:
            p.save()
            p.setPen(QPen(QColor(theme.ACCENT), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(t.rect).adjusted(1.5, 1.5, -1.5, -1.5))
            p.restore()

    def _badge(self, p: QPainter, x: float, y: float, text: str, color: str) -> QRectF:
        fm = p.fontMetrics()
        r = QRectF(x, y, fm.horizontalAdvance(text) + 14, fm.height() + 6)
        path = QPainterPath()
        path.addRoundedRect(r, 5, 5)
        p.fillPath(path, QColor(0, 0, 0, 170))
        p.setPen(QColor(color))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        return r

    def _paint_badges(self, p: QPainter, rect: QRect, it: Item) -> None:
        x, y = rect.x() + 10.0, rect.y() + 10.0
        if it.mark is not Mark.NONE:
            color = theme.KEEP if it.mark is Mark.KEEP else theme.REJECT
            r = self._badge(p, x, y, "✓ Keep" if it.mark is Mark.KEEP else "✕ Reject", color)
            x = r.right() + 6
        if it.rating:
            self._badge(p, x, y, "★" * it.rating, theme.STAR)
        fm = p.fontMetrics()
        self._badge(p, rect.x() + 10.0, rect.bottom() - fm.height() - 14.0, it.display_name, theme.TEXT)
