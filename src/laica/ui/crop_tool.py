"""The crop tool: a mode of the large view (feature 017, US2, context K).

While it is open the large view shows the whole turned picture (``CropSession.turns``) at fit;
the frame is kept in fractions of that picture and drawn over it. Mouse: drag inside to move, drag a
corner or an edge to resize, drag outside to draw a new frame. Keys: contracts/keyboard-shortcuts.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from laica.core import edits
from laica.core.models import MIN_CROP_PX, CropRect, PhotoEdit
from laica.ui import theme

HANDLE_PX = 10.0  # pointer distance that grabs a corner or an edge
WHOLE = (0.0, 0.0, 1.0, 1.0)


@dataclass
class CropSession:
    """What the crop tool is editing (in memory only)."""

    key: str
    turns: int
    width: int  # the turned picture's pixel size
    height: int
    box: tuple[float, float, float, float] = WHOLE
    aspect: int = 1  # index into edits.ASPECTS (1 = free)
    portrait: bool = False
    drag: str = ""  # "" | "move" | "new" | edges "l", "r", "t", "b" and corners "lt", "rb", …
    drag_from: tuple[float, float] = (0.0, 0.0)
    drag_box: tuple[float, float, float, float] = WHOLE
    _min: float = field(default=0.0, init=False)

    @classmethod
    def start(cls, key: str, edit: PhotoEdit, upright: tuple[int, int]) -> CropSession:
        w, h = edits.turned_size(upright[0], upright[1], edit.turns)
        c = edit.crop
        box = (c.x, c.y, c.w, c.h) if c is not None else WHOLE
        return cls(key, edit.turns, w, h, box, 1, h > w)

    # -- the frame ---------------------------------------------------------------------------

    @property
    def aspect_name(self) -> str:
        name = edits.ASPECTS[self.aspect][0]
        if name in ("Free", "1:1"):
            return name
        if name == "Original":
            return "Original"
        a, b = name.split(":")
        return f"{b}:{a}" if self.portrait else name

    def ratio(self) -> float | None:
        value = edits.ASPECTS[self.aspect][1]
        if value is None:
            return None
        if value == 0.0:
            return self.width / self.height  # original: the picture's own shape
        return 1 / value if self.portrait and value != 1.0 else value

    def constrained(self, box: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        r = edits.constrain(box, self.ratio(), self.width, self.height, MIN_CROP_PX)
        return r.x, r.y, r.w, r.h

    def set_box(self, box: tuple[float, float, float, float]) -> None:
        self.box = self.constrained(box)

    def next_aspect(self) -> None:
        self.aspect = (self.aspect + 1) % len(edits.ASPECTS)
        self.set_box(self.box)

    def flip_orientation(self) -> None:
        self.portrait = not self.portrait
        x, y, w, h = self.box
        cx, cy = x + w / 2, y + h / 2
        nw, nh = h * self.height / self.width, w * self.width / self.height  # same pixels, turned
        self.set_box((cx - nw / 2, cy - nh / 2, nw, nh))

    def move(self, dx: float, dy: float) -> None:
        x, y, w, h = self.box
        self.box = (min(max(x + dx, 0.0), 1.0 - w), min(max(y + dy, 0.0), 1.0 - h), w, h)

    def resize(self, dw: float, dh: float) -> None:
        x, y, w, h = self.box
        nw, nh = max(w + dw, 1e-6), max(h + dh, 1e-6)
        ratio = self.ratio()
        if ratio is not None:  # one value drives both sides
            if dw:
                nh = nw * self.width / (ratio * self.height)
            else:
                nw = nh * ratio * self.height / self.width
        self.set_box((x, y, nw, nh))
        nx, ny, nw, nh = self.box
        self.box = (min(x, 1.0 - nw), min(y, 1.0 - nh), nw, nh)  # keep the top-left corner

    def turn(self, quarter: int) -> None:
        """The photo was turned while cropping: the frame turns with it."""
        x, y, w, h = self.box
        for _ in range(quarter % 4):
            x, y, w, h = 1.0 - y - h, x, h, w
        if quarter % 2:
            self.width, self.height = self.height, self.width
            self.portrait = not self.portrait
        self.turns = (self.turns + quarter) % 4
        self.box = (x, y, w, h)

    def reset(self) -> None:
        self.aspect = 1
        self.box = WHOLE

    def result(self) -> PhotoEdit:
        x, y, w, h = self.box
        if w > 0.999 and h > 0.999:
            return PhotoEdit(self.turns)
        return PhotoEdit(self.turns, CropRect(x, y, w, h))

    # -- pointer -------------------------------------------------------------------------------

    def press(self, pos: QPointF, rect: QRectF) -> None:
        u, v = (pos.x() - rect.x()) / rect.width(), (pos.y() - rect.y()) / rect.height()
        self.drag_from, self.drag_box = (u, v), self.box
        self.drag = self.hit(pos, rect)

    def hit(self, pos: QPointF, rect: QRectF) -> str:
        frame = self.frame_rect(rect)
        near_l = abs(pos.x() - frame.left()) <= HANDLE_PX
        near_r = abs(pos.x() - frame.right()) <= HANDLE_PX
        near_t = abs(pos.y() - frame.top()) <= HANDLE_PX
        near_b = abs(pos.y() - frame.bottom()) <= HANDLE_PX
        inside_x = frame.left() - HANDLE_PX <= pos.x() <= frame.right() + HANDLE_PX
        inside_y = frame.top() - HANDLE_PX <= pos.y() <= frame.bottom() + HANDLE_PX
        edge = ("l" if near_l and inside_y else "r" if near_r and inside_y else "") + (
            "t" if near_t and inside_x else "b" if near_b and inside_x else "")
        if edge:
            return edge
        return "move" if frame.contains(pos) else "new"

    def drag_to(self, pos: QPointF, rect: QRectF) -> None:
        u = min(max((pos.x() - rect.x()) / rect.width(), 0.0), 1.0)
        v = min(max((pos.y() - rect.y()) / rect.height(), 0.0), 1.0)
        u0, v0 = self.drag_from
        x, y, w, h = self.drag_box
        if self.drag == "move":
            self.box = (x, y, w, h)
            self.move(u - u0, v - v0)
            return
        if self.drag == "new":
            box = (min(u0, u), min(v0, v), abs(u - u0), abs(v - v0))
        else:
            left, top, right, bottom = x, y, x + w, y + h
            if "l" in self.drag:
                left = min(u, right - 1e-3)
            if "r" in self.drag:
                right = max(u, left + 1e-3)
            if "t" in self.drag:
                top = min(v, bottom - 1e-3)
            if "b" in self.drag:
                bottom = max(v, top + 1e-3)
            box = (left, top, right - left, bottom - top)
        self.box = self._anchored(box)

    def _anchored(self, box: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        """Constrain a dragged frame, keeping the corner opposite to the grabbed one in place."""
        x, y, w, h = box
        cx, cy, cw, ch = self.constrained(box)
        if self.drag in ("move",):
            return cx, cy, cw, ch
        nx = x + w - cw if "l" in self.drag else x
        ny = y + h - ch if "t" in self.drag else y
        if self.drag == "new":
            nx, ny = x, y
        nx, ny = min(max(nx, 0.0), 1.0 - cw), min(max(ny, 0.0), 1.0 - ch)
        return nx, ny, cw, ch

    def release(self) -> None:
        self.drag = ""

    # -- painting ------------------------------------------------------------------------------

    def frame_rect(self, rect: QRectF) -> QRectF:
        x, y, w, h = self.box
        return QRectF(rect.x() + x * rect.width(), rect.y() + y * rect.height(), w * rect.width(), h * rect.height())

    def paint(self, p: QPainter, rect: QRectF) -> None:
        frame = self.frame_rect(rect)
        p.save()
        outside = QPainterPath()
        outside.addRect(rect)
        inner = QPainterPath()
        inner.addRect(frame)
        p.fillPath(outside.subtracted(inner), QColor(0, 0, 0, 150))
        p.setPen(QPen(QColor(255, 255, 255, 90), 1))
        for i in (1, 2):  # rule of thirds
            x = frame.left() + frame.width() * i / 3
            y = frame.top() + frame.height() * i / 3
            p.drawLine(QPointF(x, frame.top()), QPointF(x, frame.bottom()))
            p.drawLine(QPointF(frame.left(), y), QPointF(frame.right(), y))
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(frame)
        p.setBrush(QColor(theme.ACCENT))
        for cx in (frame.left(), frame.right()):
            for cy in (frame.top(), frame.bottom()):
                p.drawRect(QRectF(cx - 4, cy - 4, 8, 8))
        p.restore()

    def label(self) -> str:
        left, top, right, bottom = edits.crop_pixels(self.result(), self.width, self.height)
        return f"Crop · {self.aspect_name} · {right - left} × {bottom - top}"
