"""Paints one gallery cell: thumbnail, pair-type badge, mark and rating markers, states."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from laica.core.models import Item, Mark, PairType, PreviewState
from laica.imaging.thumbnail_cache import ByteLRU
from laica.ui import theme
from laica.ui.gallery_model import ItemRole, ThumbRole

CELL_PAD = 6
CAPTION_MIN_SIZE = 160

PAIR_LABELS = {PairType.JPEG_RAW: "RAW+JPG", PairType.RAW_ONLY: "RAW", PairType.JPEG_ONLY: "JPG"}


def _pixmap_bytes(p: QPixmap) -> int:
    return p.width() * p.height() * 4


class GalleryDelegate(QStyledItemDelegate):
    def __init__(self, thumb_size: int) -> None:
        super().__init__()
        self.thumb_size = thumb_size
        self._scaled: ByteLRU[tuple[str, int, int], QPixmap] = ByteLRU(96 * 1024 * 1024, _pixmap_bytes)

    # -- geometry ------------------------------------------------------------------------

    def caption_height(self) -> int:
        return 18 if self.thumb_size >= CAPTION_MIN_SIZE else 0

    def cell_size(self) -> QSize:
        return QSize(self.thumb_size + 2 * CELL_PAD, self.thumb_size + 2 * CELL_PAD + self.caption_height())

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> QSize:  # noqa: N802
        return self.cell_size()

    def set_thumb_size(self, size: int) -> None:
        self.thumb_size = size

    def content_rect(self, cell: QRect) -> QRect:
        """The thumbnail's cell, centred in a grid cell that may be wider (centred gallery)."""
        w = self.cell_size().width()
        if cell.width() <= w:
            return QRect(cell)
        return QRect(cell.x() + (cell.width() - w) // 2, cell.y(), w, cell.height())

    def seed(self, key: str, source: QImage, display: QImage) -> None:
        """Use a display-size image prepared on a worker thread (keeps painting cheap)."""
        if display.isNull():
            return
        box = self.thumb_size
        if max(display.width(), display.height()) != box and min(source.width(), source.height()) > 0:
            return  # prepared for another size
        self._scaled.put((key, box, int(source.cacheKey())), QPixmap.fromImage(display))

    # -- painting ------------------------------------------------------------------------

    def _scaled_pixmap(self, it: Item, img: QImage, box: QSize) -> QPixmap:
        key = (it.base_key, box.width(), int(img.cacheKey()))
        pm = self._scaled.get(key)
        if pm is None:
            pm = QPixmap.fromImage(
                img.scaled(box, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
            self._scaled.put(key, pm)
        return pm

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> None:
        it = index.data(ItemRole)
        if not isinstance(it, Item):
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cell = self.content_rect(option.rect)  # type: ignore[attr-defined]
        selected = bool(option.state & QStyle.StateFlag.State_Selected)  # type: ignore[attr-defined]
        current = bool(option.state & QStyle.StateFlag.State_HasFocus)  # type: ignore[attr-defined]

        bg = QRectF(cell.adjusted(2, 2, -2, -2))
        if selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.SURFACE_HI))
            painter.drawRoundedRect(bg, 6, 6)

        box = QRect(cell.x() + CELL_PAD, cell.y() + CELL_PAD, self.thumb_size, self.thumb_size)
        img = index.data(ThumbRole)
        image_rect = QRect(box)
        if isinstance(img, QImage) and not img.isNull():
            pm = self._scaled_pixmap(it, img, box.size())
            # Bottom-aligned, so landscape and portrait thumbnails share one baseline.
            image_rect = QRect(
                box.x() + (box.width() - pm.width()) // 2,
                box.bottom() + 1 - pm.height(),
                pm.width(),
                pm.height(),
            )
            dim = self.dim_for(it)
            if dim < 1.0:
                painter.setOpacity(dim)
            painter.drawPixmap(image_rect, pm)
            painter.setOpacity(1.0)
        else:
            self._paint_placeholder(painter, box, it)

        self._paint_pair_badge(painter, image_rect, it)
        self.paint_mark(painter, image_rect, it)
        self.paint_rating(painter, image_rect, it)
        if it.missing:
            self._paint_center_note(painter, image_rect, "Missing on disk", theme.REJECT)

        if self.caption_height():
            painter.setPen(QColor(theme.TEXT if selected else theme.TEXT_DIM))
            painter.setFont(theme.resized_font(painter.font(), -1))
            cap = QRect(cell.x() + CELL_PAD, box.bottom() + 3, self.thumb_size, self.caption_height())
            text = painter.fontMetrics().elidedText(it.display_name, Qt.TextElideMode.ElideMiddle, cap.width())
            painter.drawText(cap, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)

        if selected or current:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.ACCENT), 2 if selected else 1))
            painter.drawRoundedRect(bg, 6, 6)
        painter.restore()

    # -- parts ---------------------------------------------------------------------------

    def dim_for(self, it: Item) -> float:
        """Rejected items are dimmed but stay visible."""
        return 0.35 if it.mark is Mark.REJECT else 1.0

    def _paint_placeholder(self, painter: QPainter, box: QRect, it: Item) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.SURFACE))
        inner = QRectF(box.adjusted(8, 8, -8, -8))
        painter.drawRoundedRect(inner, 4, 4)
        if it.preview_state is PreviewState.NO_PREVIEW:
            self._paint_center_note(painter, box, "No preview", theme.TEXT_DIM)
        elif it.preview_state is PreviewState.ERROR:
            self._paint_center_note(painter, box, "Cannot read file", theme.REJECT)

    def _paint_center_note(self, painter: QPainter, rect: QRect, text: str, color: str) -> None:
        painter.save()
        painter.setFont(theme.resized_font(painter.font(), -1))
        fm = painter.fontMetrics()
        w = fm.horizontalAdvance(text) + 14
        h = fm.height() + 6
        r = QRectF(rect.center().x() - w / 2, rect.center().y() - h / 2, w, h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 170))
        painter.drawRoundedRect(r, 4, 4)
        painter.setPen(QColor(color))
        painter.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def _badge_font(self, painter: QPainter) -> QFont:
        return theme.resized_font(painter.font(), -2.5 if self.thumb_size < 160 else -1.5, 7.0, bold=True)

    def _paint_pill(self, painter: QPainter, x: float, y: float, text: str, fg: str, bg: QColor) -> QRectF:
        painter.save()
        painter.setFont(self._badge_font(painter))
        fm = painter.fontMetrics()
        w = fm.horizontalAdvance(text) + 8
        h = fm.height() + 2
        r = QRectF(x, y - h, w, h)
        path = QPainterPath()
        path.addRoundedRect(r, 3, 3)
        painter.fillPath(path, bg)
        painter.setPen(QColor(fg))
        painter.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()
        return r

    def _paint_pair_badge(self, painter: QPainter, image_rect: QRect, it: Item) -> None:
        self._paint_pill(
            painter, image_rect.left() + 4, image_rect.bottom() - 3, PAIR_LABELS[it.pair_type],
            "#ffffff", QColor(0, 0, 0, 150),
        )

    def paint_mark(self, painter: QPainter, image_rect: QRect, it: Item) -> None:
        """Keep / reject marker in the top-left corner (data-model.md Item.mark)."""
        if it.mark is Mark.NONE:
            return
        d = 22 if self.thumb_size >= 160 else 18
        r = QRectF(image_rect.left() + 5, image_rect.top() + 5, d, d)
        color = QColor(theme.KEEP if it.mark is Mark.KEEP else theme.REJECT)
        painter.save()
        painter.setPen(QPen(QColor(0, 0, 0, 120), 1))
        painter.setBrush(color)
        painter.drawEllipse(r)
        pen = QPen(QColor("#0d0e10"), 2.2 if d >= 22 else 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        c = r.center()
        s = d * 0.22
        if it.mark is Mark.KEEP:
            path = QPainterPath()
            path.moveTo(c.x() - s, c.y())
            path.lineTo(c.x() - s * 0.25, c.y() + s * 0.8)
            path.lineTo(c.x() + s * 1.1, c.y() - s * 0.8)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
        else:
            painter.drawLine(int(c.x() - s), int(c.y() - s), int(c.x() + s), int(c.y() + s))
            painter.drawLine(int(c.x() - s), int(c.y() + s), int(c.x() + s), int(c.y() - s))
        painter.restore()

    def paint_rating(self, painter: QPainter, image_rect: QRect, it: Item) -> None:
        """Star rating, bottom-right; legible at every size without hiding the image."""
        if not it.rating:
            return
        text = "★" * it.rating
        painter.save()
        painter.setFont(self._badge_font(painter))
        w = painter.fontMetrics().horizontalAdvance(text) + 8
        painter.restore()
        self._paint_pill(painter, image_rect.right() - 4 - w, image_rect.bottom() - 3, text,
                         theme.STAR, QColor(0, 0, 0, 160))
