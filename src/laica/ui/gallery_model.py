"""Gallery model over the session's items, plus the filter proxy (FR-005, FR-019)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QImage

from laica.core.models import Item, Mark, PreviewState, SortOrder
from laica.imaging.thumbnail_cache import ByteLRU

ItemRole = Qt.ItemDataRole.UserRole + 1
ThumbRole = Qt.ItemDataRole.UserRole + 2
KeyRole = Qt.ItemDataRole.UserRole + 3

_MAX_TIME = datetime.max


def _qimage_bytes(img: QImage) -> int:
    return int(img.sizeInBytes())


def sort_items(items: list[Item], order: SortOrder) -> list[Item]:
    if order is SortOrder.FILE_NAME:
        return sorted(items, key=lambda it: it.base_key)
    return sorted(items, key=lambda it: (it.capture_time or _MAX_TIME, it.base_key))


class GalleryModel(QAbstractListModel):
    def __init__(self, memory_bytes: int = 256 * 1024 * 1024) -> None:
        super().__init__()
        self.items: list[Item] = []
        self._rows: dict[str, int] = {}
        self.thumbs: ByteLRU[str, QImage] = ByteLRU(memory_bytes, _qimage_bytes)
        self.request_thumbnail: Callable[[str], None] = lambda _key: None

    # -- Qt model API --------------------------------------------------------------------

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self.items)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or not 0 <= index.row() < len(self.items):
            return None
        it = self.items[index.row()]
        if role == ItemRole:
            return it
        if role == KeyRole:
            return it.base_key
        if role == ThumbRole:
            img = self.thumbs.get(it.base_key)
            if img is None and it.preview_state in (PreviewState.PENDING, PreviewState.READY):
                self.request_thumbnail(it.base_key)
            return img
        if role == Qt.ItemDataRole.DisplayRole:
            return it.display_name
        if role == Qt.ItemDataRole.ToolTipRole:
            names = ", ".join(f.name for f in it.files)
            when = it.capture_time.strftime("%Y-%m-%d %H:%M:%S") if it.capture_time else "unknown time"
            return f"{names}\n{when}"
        return None

    def flags(self, index: QModelIndex | QPersistentModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    # -- content -------------------------------------------------------------------------

    def set_items(self, items: list[Item]) -> None:
        self.beginResetModel()
        self.items = list(items)
        self._reindex()
        self.endResetModel()

    def _reindex(self) -> None:
        self._rows = {it.base_key: i for i, it in enumerate(self.items)}

    def sort_by(self, order: SortOrder) -> None:
        self.layoutAboutToBeChanged.emit()
        old_keys = [it.base_key for it in self.items]
        self.items = sort_items(self.items, order)
        self._reindex()
        for idx in self.persistentIndexList():
            if 0 <= idx.row() < len(old_keys):
                self.changePersistentIndex(idx, self.index(self._rows[old_keys[idx.row()]]))
        self.layoutChanged.emit()

    def row_of(self, key: str) -> int | None:
        return self._rows.get(key)

    def item(self, key: str) -> Item | None:
        row = self._rows.get(key)
        return self.items[row] if row is not None else None

    def item_at(self, row: int) -> Item:
        return self.items[row]

    def keys(self) -> list[str]:
        return [it.base_key for it in self.items]

    def refresh(self, keys: Iterable[str]) -> None:
        for key in keys:
            row = self._rows.get(key)
            if row is not None:
                idx = self.index(row)
                self.dataChanged.emit(idx, idx)

    def refresh_all(self) -> None:
        if self.items:
            self.dataChanged.emit(self.index(0), self.index(len(self.items) - 1))

    def set_thumbnail(self, key: str, img: QImage | None, state: PreviewState) -> None:
        it = self.item(key)
        if it is None:
            return
        it.preview_state = state
        if img is not None:
            self.thumbs.put(key, img)
        self.refresh([key])

    def invalidate_thumbnail(self, key: str) -> None:
        self.thumbs.discard(key)
        it = self.item(key)
        if it is not None:
            it.preview_state = PreviewState.PENDING
        self.refresh([key])

    def counts(self) -> dict[Mark, int]:
        result = {m: 0 for m in Mark}
        for it in self.items:
            result[it.mark] += 1
        return result


class GalleryFilterProxy(QSortFilterProxyModel):
    """Mark and minimum-rating filters (FR-019). Accepts everything until a filter is set."""

    def __init__(self) -> None:
        super().__init__()
        self.mark_filter: Mark | None = None
        self.min_rating = 0
        self.setDynamicSortFilter(False)

    @property
    def active(self) -> bool:
        return self.mark_filter is not None or self.min_rating > 0

    def _refilter(self, apply: Callable[[], None]) -> None:
        if hasattr(self, "beginFilterChange"):  # Qt ≥ 6.10
            self.beginFilterChange()
            apply()
            self.endFilterChange()
        else:  # pragma: no cover - older Qt
            apply()
            self.invalidateFilter()

    def refilter(self) -> None:
        self._refilter(lambda: None)

    def set_mark_filter(self, mark: Mark | None) -> None:
        self._refilter(lambda: setattr(self, "mark_filter", mark))

    def set_min_rating(self, rating: int) -> None:
        self._refilter(lambda: setattr(self, "min_rating", rating))

    def clear_filters(self) -> None:
        def apply() -> None:
            self.mark_filter = None
            self.min_rating = 0

        self._refilter(apply)

    def accepts(self, it: Item) -> bool:
        if self.mark_filter is not None and it.mark is not self.mark_filter:
            return False
        return it.rating >= self.min_rating

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex | QPersistentModelIndex) -> bool:  # noqa: N802
        model = self.sourceModel()
        assert isinstance(model, GalleryModel)
        return self.accepts(model.item_at(source_row))

    def key_at(self, row: int) -> str | None:
        idx = self.index(row, 0)
        if not idx.isValid():
            return None
        return str(idx.data(KeyRole))

    def row_of(self, key: str) -> int | None:
        model = self.sourceModel()
        assert isinstance(model, GalleryModel)
        src = model.row_of(key)
        if src is None:
            return None
        idx = self.mapFromSource(model.index(src))
        return idx.row() if idx.isValid() else None

    def visible_keys(self) -> list[str]:
        return [str(self.index(r, 0).data(KeyRole)) for r in range(self.rowCount())]
