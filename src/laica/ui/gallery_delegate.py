"""Paints one gallery cell: thumbnail, pair-type badge, mark and rating markers, states.

Feature 003 (research G7): a faint band behind each multi-photo group, joined across neighbouring
cells and rounded at the group's ends, a small name pill on the group's first photo, and the date
plus a thin accent mark on the first photo of each day.
"""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from laica.core.edits import display_size
from laica.core.imagetypes import ImageType
from laica.core.models import NO_EDIT, Item, Mark, PairType, PhotoEdit, PreviewState
from laica.imaging.thumbnail_cache import ByteLRU
from laica.ui import theme
from laica.ui.edit_view import edited_image
from laica.ui.gallery_model import (
    SECTION_TINT,
    GroupInfo,
    GroupRole,
    ItemRole,
    PeopleRole,
    StackInfo,
    StackRole,
    SuggestionInfo,
    SuggestionRole,
    ThumbRole,
    TypeRole,
    is_section,
)

CELL_PAD = 6
CAPTION_MIN_SIZE = 160
BAND_RADIUS = 7
BAND_GAP = 3  # px kept free at a group's ends, so neighbouring groups read as separate
TITLE_H = 27  # extra height per cell for the group's name above the photos (gallery with bands)

PAIR_LABELS = {PairType.JPEG_RAW: "RAW+JPG", PairType.RAW_ONLY: "RAW", PairType.JPEG_ONLY: "JPG"}


def _pixmap_bytes(p: QPixmap) -> int:
    return p.width() * p.height() * 4


class GalleryDelegate(QStyledItemDelegate):
    def __init__(self, thumb_size: int) -> None:
        super().__init__()
        self.thumb_size = thumb_size
        self._scaled: ByteLRU[tuple[str, int, int, int, PhotoEdit], QPixmap] = ByteLRU(96 * 1024 * 1024, _pixmap_bytes)
        # Drag and drop indicator (feature 003): the target group's band brightens, or an accent
        # line marks "new group here" at one side of a cell (row, -1 left / +1 right).
        self.drop_group: str | None = None
        self.drop_line: tuple[int, int] | None = None
        # Where each shown name pill was painted (viewport coordinates): double-click renames.
        self.pill_rects: dict[str, QRectF] = {}
        self.title_rects: dict[str, QRect] = {}  # group id → where its name runs (inline renaming)
        self.group_rows = False  # group gallery: headers instead of bands and pills
        self.band_titles = False  # gallery with bands: a title strip above the thumbnails
        self.current_group: str | None = None  # group of the selected photo (highlighted band)
        self.image_offsets: dict[str, int] = {}  # photo's top within its cell (names sit above it)
        self.image_lefts: dict[str, int] = {}  # photo's left edge within its cell (names start there)
        self.box_ratio = 1.0  # thumbnail box height / width: < 1 for shoots of landscape photos
        # Width of each row's slot (the cell plus its share of the gaps), set by the list's layout:
        # a portrait photo gets a narrower cell, so photos keep the same gap whatever their shape.
        self.slot_widths: list[int] = []
        self.slot_height = 0
        self.show_type_badges = True  # feature 004 (preference view.type_badges)
        self.type_badge_rects: dict[str, QRectF] = {}  # where each type badge was drawn (tests)
        self.stack_tiles: dict[str, str] = {}  # feature 004: key → "closed" / "open" as last painted
        self.people_badges: dict[str, str] = {}  # feature 005: key → badge text as last painted

    # -- geometry ------------------------------------------------------------------------

    def caption_height(self) -> int:
        return 18 if self.thumb_size >= CAPTION_MIN_SIZE else 0

    def title_height(self) -> int:
        return TITLE_H if self.band_titles and not self.group_rows else 0

    def box_height(self) -> int:
        return max(1, round(self.thumb_size * self.box_ratio))

    def cell_size(self) -> QSize:
        return QSize(self.thumb_size + 2 * CELL_PAD,
                     self.box_height() + 2 * CELL_PAD + self.caption_height() + self.title_height())

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> QSize:  # noqa: N802
        row = index.row()
        if 0 <= row < len(self.slot_widths):
            return QSize(self.slot_widths[row], self.slot_height)
        return self.cell_size()

    def image_width(self, it: object) -> int:
        """Width of the photo in the thumbnail box: the full box for landscape photos and photos
        of unknown shape, narrower for portrait ones (from the metadata, so the layout does not
        move while thumbnails arrive)."""
        if not isinstance(it, Item) or not it.full_width or not it.full_height:
            return self.thumb_size
        # Upright (metadata applies the orientation); feature 017: turned and cropped.
        w, h = display_size(it.full_width, it.full_height, it.edit)
        if w >= h and self.box_ratio * w >= h:
            return self.thumb_size  # landscape that fills the box's width (the common case)
        box_h = self.box_height()
        return max(box_h // 2, min(self.thumb_size, round(box_h * w / h)))

    def cell_width(self, it: object) -> int:
        return self.image_width(it) + 2 * CELL_PAD

    def set_thumb_size(self, size: int) -> None:
        self.thumb_size = size

    def content_rect(self, cell: QRect, it: object = None) -> QRect:
        """The photo's cell, centred in its slot (the slot adds its share of the gaps)."""
        w = self.cell_width(it)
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
        if display.height() > self.box_height():
            return  # taller than the box (portrait in a landscape box): scaled when painted
        self._scaled.put((key, box, self.box_height(), int(source.cacheKey()), NO_EDIT), QPixmap.fromImage(display))

    # -- painting ------------------------------------------------------------------------

    def _scaled_pixmap(self, it: Item, img: QImage, box: QSize) -> QPixmap:
        key = (it.base_key, box.width(), box.height(), int(img.cacheKey()), it.edit)
        pm = self._scaled.get(key)
        if pm is None:
            img = edited_image(img, it.edit)  # feature 017: turned and cropped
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
        cell = self.content_rect(option.rect, it)
        width = cell.width() - 2 * CELL_PAD
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        current = bool(option.state & QStyle.StateFlag.State_HasFocus)

        group = index.data(GroupRole)
        prev_info, next_info = self._neighbour_info(index, -1), self._neighbour_info(index, +1)
        if isinstance(group, GroupInfo) and not self.group_rows:
            self._paint_band(painter, self.grid_rect(option), group, prev_info, next_info)
            if self.drop_line is not None and self.drop_line[0] == index.row():
                grid = self.grid_rect(option)
                x = grid.left() + 1 if self.drop_line[1] < 0 else grid.right() - 2
                painter.fillRect(QRect(x, grid.top() + 4, 3, grid.height() - 8), QColor(theme.ACCENT))

        # The selection frame surrounds the photo and its caption, not the group's name above.
        bg = QRectF(cell.adjusted(2, 2 + self.title_height(), -2, -2))
        if selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.SELECTED_CELL))
            painter.drawRoundedRect(bg, 6, 6)

        box = QRect(cell.x() + CELL_PAD, cell.y() + CELL_PAD + self.title_height(), width,
                    self.box_height())
        img = index.data(ThumbRole)
        image_rect = QRect(box)
        if isinstance(img, QImage) and not img.isNull():
            # Scaled for the full box (the size prepared on a worker); only a photo wider than
            # its metadata said is scaled down to its cell.
            pm = self._scaled_pixmap(it, img, QSize(self.thumb_size, self.box_height()))
            if pm.width() > width + 1:
                pm = self._scaled_pixmap(it, img, box.size())
            # Bottom-aligned, so landscape and portrait thumbnails share one baseline.
            image_rect = QRect(
                box.x() + (box.width() - pm.width()) // 2,
                box.bottom() + 1 - pm.height(),
                pm.width(),
                pm.height(),
            )
            dim = self.dim_for(it)
            stack = index.data(StackRole)
            if isinstance(stack, StackInfo) and stack.is_cover and not stack.open:
                self._paint_stack_cards(painter, image_rect, dim)
            if dim < 1.0:
                painter.setOpacity(dim)
            painter.drawPixmap(image_rect, pm)
            painter.setOpacity(1.0)
        else:
            self._paint_placeholder(painter, box, it)

        self.image_offsets[it.base_key] = image_rect.top() - option.rect.top()
        self.image_lefts[it.base_key] = image_rect.left() - option.rect.left()
        self._paint_pair_badge(painter, image_rect, it)
        self.paint_type_badge(painter, image_rect, it.base_key, index.data(TypeRole))
        self.paint_stack(painter, option, image_rect, it.base_key, index.data(StackRole))
        self.paint_people(painter, image_rect, it.base_key, index.data(PeopleRole))
        self.paint_mark(painter, image_rect, it)
        self.paint_suggestion(painter, image_rect, index.data(SuggestionRole))
        self.paint_rating(painter, image_rect, it)
        if it.missing:
            self._paint_center_note(painter, image_rect, "Missing on disk", theme.REJECT)
        self.pill_rects.pop(it.base_key, None)
        if isinstance(group, GroupInfo) and not self.group_rows:
            self._paint_group_marks(painter, self.grid_rect(option), image_rect, group, prev_info, it.base_key)

        if self.caption_height():
            painter.setPen(QColor(theme.TEXT if selected else theme.TEXT_DIM))
            painter.setFont(theme.resized_font(painter.font(), -1))
            # A narrow (portrait) cell lends its name the slot's share of the gaps.
            slot = QRect(option.rect)
            cap_w = max(width, slot.width() - 2 * CELL_PAD)
            cap = QRect(slot.center().x() + 1 - cap_w // 2, box.bottom() + 3, cap_w, self.caption_height())
            text = painter.fontMetrics().elidedText(it.display_name, Qt.TextElideMode.ElideMiddle, cap.width())
            painter.drawText(cap, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)

        if selected or current:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.ACCENT), 2 if selected else 1))
            painter.drawRoundedRect(bg, 6, 6)
        painter.restore()

    # -- groups (feature 003) ------------------------------------------------------------

    @staticmethod
    def grid_rect(option: QStyleOptionViewItem) -> QRect:
        """The item's whole slot (the cell and its share of the gaps), so bands join."""
        return QRect(option.rect)

    @staticmethod
    def _neighbour_info(index: QModelIndex | QPersistentModelIndex, step: int) -> GroupInfo | None:
        model = index.model()
        row = index.row() + step
        if model is None or not 0 <= row < model.rowCount():
            return None
        info = model.index(row, 0).data(GroupRole)
        return info if isinstance(info, GroupInfo) else None

    def _paint_band(self, painter: QPainter, rect: QRect, g: GroupInfo, prev: GroupInfo | None,
                    nxt: GroupInfo | None) -> None:
        """The group's band, joined with the neighbouring cells of the same group."""
        target = self.drop_group is not None and g.group_id == self.drop_group
        current = self.current_group is not None and g.group_id == self.current_group
        if g.tint is None and not target and not current:
            return
        starts = prev is None or prev.group_id != g.group_id
        ends = nxt is None or nxt.group_id != g.group_id
        band = QRectF(rect.adjusted(0, 1, 0, -1))
        left = band.left() + BAND_GAP if starts else band.left() - 2 * BAND_RADIUS
        right = band.right() - BAND_GAP if ends else band.right() + 2 * BAND_RADIUS
        path = QPainterPath()
        path.addRoundedRect(QRectF(left, band.top(), right - left, band.height()), BAND_RADIUS, BAND_RADIUS)
        painter.save()
        painter.setClipRect(rect)
        color = (theme.GROUP_DROP if target else theme.GROUP_CURRENT if current
                 else theme.SECTION_BAND if g.tint == SECTION_TINT
                 else theme.GROUP_TINT_A if g.tint == 0 else theme.GROUP_TINT_B)
        painter.fillPath(path, QColor(color))
        painter.restore()

    @staticmethod
    def day_text(g: GroupInfo, prev: GroupInfo | None) -> str | None:
        """The date, on the first shown photo of each day."""
        if g.day is None or (prev is not None and prev.day == g.day and prev.subfolder == g.subfolder):
            return None
        return g.day.strftime("%a %d %b %Y")

    @staticmethod
    def pill_text(g: GroupInfo, prev: GroupInfo | None) -> str | None:
        """The group's name on its first shown photo (multi-photo groups only).

        A suggested name starts with the date, which the day's first photo already shows; the
        pill leaves it out ("09-41 Series 3").
        """
        if prev is not None and prev.group_id == g.group_id:
            return None
        if is_section(g.group_id):
            return f"{g.name} ({g.size})"
        if g.size < 2:
            return None
        day = g.day.isoformat() if g.day is not None else ""
        if day and g.name.startswith(day + " "):
            return g.name[len(day) + 1:]
        if day and f" - {day} " in g.name:  # feature 012: "Card10 - <date> 14-30 Series 1"
            return g.name.replace(f" - {day} ", " - ", 1)
        return g.name

    def pill_rect(self, font: QFont, image_rect: QRect, text: str, row: int = 0) -> QRectF:
        """Geometry of a pill in the image's top-right corner (``row`` 1 sits below row 0)."""
        from PySide6.QtGui import QFontMetrics

        fm = QFontMetrics(font)
        avail = max(24, image_rect.width() - 36)
        shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, avail - 8)
        w = fm.horizontalAdvance(shown) + 8
        h = fm.height() + 2
        return QRectF(image_rect.right() - 4 - w, image_rect.top() + 4 + row * (h + 2), w, h)

    def _draw_pill(self, painter: QPainter, r: QRectF, text: str, fg: str) -> None:
        shown = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(r.width()) - 7)
        path = QPainterPath()
        path.addRoundedRect(r, 3, 3)
        painter.fillPath(path, QColor(0, 0, 0, 150))
        painter.setPen(QColor(fg))
        painter.drawText(r, Qt.AlignmentFlag.AlignCenter, shown)

    def title_text(self, g: GroupInfo, prev: GroupInfo | None) -> str | None:
        """The band's title on a group's first shown photo; the day's first group adds the date."""
        name = self.pill_text(g, prev)
        day = g.day.strftime("%a %d %b") if g.day is not None and self.day_text(g, prev) else None
        if name and day:
            return f"{day}  ·  {name}"
        return name or day

    def _paint_group_marks(self, painter: QPainter, rect: QRect, image_rect: QRect, g: GroupInfo,
                           prev: GroupInfo | None, key: str = "") -> None:
        day = self.day_text(g, prev)
        if day:
            painter.fillRect(QRect(rect.left() + 1, rect.top() + 6, 2, rect.height() - 12), QColor(theme.ACCENT))
        if self.title_height():
            return  # the list paints the names over the bands (paint_band_title)
        name = self.pill_text(g, prev)
        if not day and not name:
            return
        painter.save()
        font = self._badge_font(painter)
        painter.setFont(font)
        if day:
            self._draw_pill(painter, self.pill_rect(font, image_rect, day), day, theme.TEXT)
        if name:
            r = self.pill_rect(font, image_rect, name, 1 if day else 0)
            self._draw_pill(painter, r, name, theme.TEXT_DIM)
            if key:
                self.pill_rects[key] = QRectF(r)
        painter.restore()

    def paint_band_title(self, painter: QPainter, run: QRect, image_top: int | None, g: GroupInfo,
                         prev: GroupInfo | None, key: str, image_left: int | None = None) -> None:
        """The group's name across ``run`` (its photos in one row), just above the tallest photo."""
        title = self.title_text(g, prev)
        if not title:
            return
        painter.save()
        current = g.group_id == self.current_group
        painter.setFont(theme.resized_font(painter.font(), 2, bold=current))
        fm = painter.fontMetrics()
        h = fm.height()
        y = (image_top if image_top is not None else run.top() + CELL_PAD + TITLE_H) - h - 6
        y = max(run.top() + 3, y)
        left = image_left if image_left is not None else run.left() + BAND_GAP + 8  # flush with the photo
        r = QRect(left, y, max(20, run.right() - BAND_GAP - 8 - left), h)
        self.title_rects[g.group_id] = QRect(r)
        painter.setPen(QColor(theme.TEXT if current else theme.TEXT_DIM))
        shown = fm.elidedText(title, Qt.TextElideMode.ElideRight, r.width())
        painter.drawText(r, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, shown)
        if g.size > 1:
            self.pill_rects[key] = QRectF(r.left(), r.top(), fm.horizontalAdvance(shown), r.height())
        painter.restore()

    def paint_folder_header(self, painter: QPainter, rect: QRect, title: str, detail: str) -> None:
        """Feature 012: a folder's heading across the whole width, above its days and groups."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        line = QRectF(rect.adjusted(4, 3, -4, -3))
        path = QPainterPath()
        path.addRoundedRect(line, 6, 6)
        painter.fillPath(path, QColor(theme.FOLDER_HEADING))
        painter.fillRect(QRectF(line.left(), line.top() + 6, 4, line.height() - 12), QColor(theme.ACCENT))
        font = theme.resized_font(painter.font(), 4, bold=True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        x = int(line.left()) + 16
        avail = max(20, int(line.right()) - x - 12)
        shown = fm.elidedText(title, Qt.TextElideMode.ElideMiddle, int(avail * 0.75))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QRect(x, int(line.top()), avail, int(line.height())),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, shown)
        x += fm.horizontalAdvance(shown) + 14
        painter.setFont(theme.resized_font(painter.font(), -5))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRect(x, int(line.top()), max(0, int(line.right()) - x - 8), int(line.height())),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, detail)
        painter.restore()

    def paint_group_header(self, painter: QPainter, rect: QRect, title: str, detail: str,
                           buttons: list[tuple[str, str]], text_left: int | None = None) -> list[tuple[QRect, str]]:
        """Group gallery header: name, counts, and buttons on the right (returns button rects)."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        line = QRectF(rect.adjusted(6, 4, -6, -4))
        path = QPainterPath()
        path.addRoundedRect(line, 6, 6)
        painter.fillPath(path, QColor(theme.GROUP_TINT_B))
        base = painter.font()
        font = theme.resized_font(base, 2, bold=True)
        small = theme.resized_font(base, -1.5)
        painter.setFont(font)
        fm = painter.fontMetrics()
        x = text_left if text_left is not None else int(line.left()) + 10  # flush with the first photo
        result: list[tuple[QRect, str]] = []
        # Buttons first (right to left), so the text gets what is left.
        painter.setFont(small)
        sfm = painter.fontMetrics()
        right = int(line.right()) - 6
        for action, label in reversed(buttons):
            w = sfm.horizontalAdvance(label) + 16
            r = QRect(right - w, int(line.top()) + 4, w, int(line.height()) - 8)
            if r.left() < x + 120:
                break  # too narrow: buttons drop out, the keys still work
            bpath = QPainterPath()
            bpath.addRoundedRect(QRectF(r), 5, 5)
            painter.fillPath(bpath, QColor(theme.SURFACE_HI))
            painter.setPen(QColor(theme.REJECT if action.startswith("reject") else theme.TEXT))
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter, label)
            result.append((r, action))
            right = r.left() - 6
        painter.setFont(font)
        avail = max(20, right - x - 10)
        title_w = min(fm.horizontalAdvance(title), int(avail * 0.6))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QRect(x, int(line.top()), title_w, int(line.height())),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         fm.elidedText(title, Qt.TextElideMode.ElideRight, title_w))
        painter.setFont(small)
        painter.setPen(QColor(theme.TEXT_DIM))
        dx = x + title_w + 14
        painter.drawText(QRect(dx, int(line.top()), max(0, right - dx - 6), int(line.height())),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         painter.fontMetrics().elidedText(detail, Qt.TextElideMode.ElideRight, max(0, right - dx - 6)))
        painter.restore()
        return result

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

    def paint_type_badge(self, painter: QPainter, image_rect: QRect, key: str, t: object) -> None:
        """Image-type badge, top-right (feature 004, FR-005): only for non-plain photos."""
        self.type_badge_rects.pop(key, None)
        if not self.show_type_badges or not isinstance(t, ImageType) or not t.label:
            return
        painter.save()
        painter.setFont(self._badge_font(painter))
        w = painter.fontMetrics().horizontalAdvance(t.label) + 8
        h = painter.fontMetrics().height() + 2
        painter.restore()
        fg = theme.TYPE_BADGE if t.from_camera else theme.TYPE_SUGGESTED
        self.type_badge_rects[key] = self._paint_pill(
            painter, image_rect.right() - 4 - w, image_rect.top() + 4 + h, t.label, fg, QColor(0, 0, 0, 165))

    def paint_people(self, painter: QPainter, image_rect: QRect, key: str, info: object) -> None:
        """Number of persons in the photo, top-right under the type badge; "?" when every one of
        them is only suggested (feature 005)."""
        self.people_badges.pop(key, None)
        if not self.show_type_badges or not isinstance(info, tuple) or not info[0]:
            return
        n, suggested = info
        text = f"◉{n}{'?' if suggested else ''}"
        painter.save()
        painter.setFont(self._badge_font(painter))
        w = painter.fontMetrics().horizontalAdvance(text) + 8
        h = painter.fontMetrics().height() + 2
        painter.restore()
        y = image_rect.top() + 4 + h + (h + 3 if key in self.type_badge_rects else 0)
        fg = theme.TYPE_SUGGESTED if suggested else theme.TEXT
        self.people_badges[key] = text
        self._paint_pill(painter, image_rect.right() - 4 - w, y, text, fg, QColor(0, 0, 0, 165))

    # -- stacks (feature 004) ----------------------------------------------------------------

    @staticmethod
    def _paint_stack_cards(painter: QPainter, image_rect: QRect, dim: float) -> None:
        """Two cards peeking out behind a closed stack's cover."""
        painter.save()
        painter.setOpacity(min(1.0, dim + 0.2))
        painter.setPen(QPen(QColor(0, 0, 0, 140), 1))
        for i, shade in ((2, "#4a4f57"), (1, "#5d636c")):
            r = QRectF(image_rect).translated(3 * i, -3 * i)
            painter.setBrush(QColor(shade))
            painter.drawRoundedRect(r, 2, 2)
        painter.restore()

    def paint_stack(self, painter: QPainter, option: QStyleOptionViewItem, image_rect: QRect, key: str,
                    info: object) -> None:
        """Frame count and decisions on a closed stack; a joining bar under an open stack's frames."""
        self.stack_tiles.pop(key, None)
        if not isinstance(info, StackInfo):
            return
        if info.open:
            self.stack_tiles[key] = "open"
            grid = self.grid_rect(option)
            bar = QRect(grid.left() + (2 if info.position == 0 else 0), image_rect.bottom() + 4,
                        grid.width() - (2 if info.position == 0 else 0) - (2 if info.position == info.size - 1 else 0),
                        3)
            painter.fillRect(bar, QColor(theme.ACCENT))
            return
        if not info.is_cover:
            return
        self.stack_tiles[key] = "closed"
        painter.save()
        painter.setFont(self._badge_font(painter))
        h = painter.fontMetrics().height() + 2
        painter.restore()
        y = image_rect.bottom() - 3 - h - 3
        r = self._paint_pill(painter, image_rect.left() + 4, y, f"▤ {info.size}", "#ffffff", QColor(0, 0, 0, 170))
        x = r.right() + 3
        if info.kept:
            x = self._paint_pill(painter, x, y, f"✓{info.kept}", theme.KEEP, QColor(0, 0, 0, 170)).right() + 3
        if info.rejected:
            self._paint_pill(painter, x, y, f"✕{info.rejected}", theme.REJECT, QColor(0, 0, 0, 170))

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

    def paint_suggestion(self, painter: QPainter, image_rect: QRect, info: object) -> None:
        """Feature 006: a dashed frame and the reason for a removal suggestion (visibly not a
        reject, FR-009); a rejected suggestion keeps only the reason; a near-duplicate tab names
        the sharper frame."""
        if not isinstance(info, SuggestionInfo):
            return
        painter.save()
        if not info.confirmed:
            pen = QPen(QColor(theme.SUGGEST), 2, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(image_rect).adjusted(1, 1, -1, -1))
        if info.weaker_than:
            text = f"Weaker than {info.weaker_than}"
        else:
            text = info.reasons[0] if info.reasons else ""
            if len(info.reasons) > 1:
                text += f" +{len(info.reasons) - 1}"
        painter.setFont(self._badge_font(painter))
        fm = painter.fontMetrics()
        text = fm.elidedText(text, Qt.TextElideMode.ElideRight, max(20, image_rect.width() - 40))
        w = fm.horizontalAdvance(text) + 8
        fg = theme.TEXT_DIM if info.confirmed else theme.SUGGEST
        painter.restore()
        self._paint_pill(painter, image_rect.center().x() - w / 2, image_rect.top() + 6, text, fg,
                         QColor(0, 0, 0, 190))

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
