"""Gallery model over the session's items, plus the filter proxy (FR-005, FR-019).

Feature 003: when grouping is shown, the items are in group order (groups by start time, members
by capture time) and ``GroupRole`` describes each item's group for the delegate's bands.

Feature 004 (research T7): the model keeps one row per item. ``TypeRole`` is the item's image
type, ``StackRole`` its stack; the proxy hides the frames of a closed stack except its cover, so a
closed stack is one tile and an opened stack shows its frames in place.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QImage

from laica.core.faces import PersonFilter
from laica.core.folders import folder_order_key
from laica.core.grouping import Grouping
from laica.core.imagetypes import ImageType, TypeKind, classify
from laica.core.models import Item, Mark, PreviewState, SortOrder, Stack, StackKind
from laica.imaging.thumbnail_cache import ByteLRU

ItemRole = Qt.ItemDataRole.UserRole + 1
ThumbRole = Qt.ItemDataRole.UserRole + 2
KeyRole = Qt.ItemDataRole.UserRole + 3
GroupRole = Qt.ItemDataRole.UserRole + 4
TypeRole = Qt.ItemDataRole.UserRole + 5
StackRole = Qt.ItemDataRole.UserRole + 6
PeopleRole = Qt.ItemDataRole.UserRole + 7  # feature 005: (number of persons, only suggested?)
SuggestionRole = Qt.ItemDataRole.UserRole + 8  # feature 006: SuggestionInfo or None
SECTION_PREFIX = "rejects:"  # GroupInfo.group_id of the "Suggested to remove" headings
SECTION_TINT = 2  # GroupInfo.tint of the section's bands

# Feature 004 type filters (FR-019): what each shows.
TYPE_FILTERS = {"composites": "Composites / HDR", "brackets": "Brackets", "panoramas": "Panoramas",
                "plain": "Plain photos"}


@dataclass(frozen=True)
class StackInfo:
    """An item's stack as the gallery shows it (feature 004)."""

    stack: Stack
    is_cover: bool
    open: bool
    size: int
    position: int  # 0-based index of the item within the stack (shooting order)
    kept: int
    rejected: int
    unmarked: int


@dataclass(frozen=True)
class GroupInfo:
    """An item's group as the gallery shows it (feature 003, research G7)."""

    group_id: str
    name: str  # display name: the user's or the suggested one
    tint: int | None  # 0 / 1 alternating among multi-photo groups; None for singles
    size: int
    position: int  # 0-based index of the item within its group
    day: date | None
    day_start: bool  # first photo of its day in gallery order
    subfolder: str = ""  # feature 012 (data-model.md GroupInfo.subfolder)
    folder_start: bool = False  # first shown photo of its subfolder (data-model.md GroupInfo.folder_start)

@dataclass(frozen=True)
class SuggestionInfo:
    """Feature 006: a tile's removal suggestion as the delegate shows it."""

    reasons: tuple[str, ...]  # labels, in section order
    confirmed: bool  # rejected from the section
    weaker_than: str | None = None  # near-duplicate tab: the sharper frame's display name


def is_section(group_id: str | None) -> bool:
    return bool(group_id) and str(group_id).startswith(SECTION_PREFIX)


_MAX_TIME = datetime.max


def _qimage_bytes(img: QImage) -> int:
    return int(img.sizeInBytes())


def _time_key(it: Item, by_folder: bool = True) -> tuple[Any, datetime, str]:
    """Folder first (feature 012, contracts/folder-order.md; not when folders are not separated,
    feature 015), then capture time, then key."""
    t = it.capture_time
    if t is not None and t.tzinfo is not None:
        t = t.replace(tzinfo=None)
    return (folder_order_key(it.subfolder) if by_folder else (), t or _MAX_TIME, it.base_key)


def sort_items(items: list[Item], order: SortOrder, by_folder: bool = True) -> list[Item]:
    if order is SortOrder.FILE_NAME:
        if not by_folder:  # one folder: by file name, wherever the file is
            return sorted(items, key=lambda it: (it.display_name.lower(), it.base_key))
        return sorted(items, key=lambda it: (folder_order_key(it.subfolder), it.base_key))
    return sorted(items, key=lambda it: _time_key(it, by_folder))


def sort_items_into(ordered: list[Item], rest: list[Item], by_folder: bool = True) -> list[Item]:
    """Insert ``rest`` (photos not grouped yet) into the grouped order by capture time."""
    result = list(ordered)
    for it in rest:
        key = _time_key(it, by_folder)
        pos = next((i for i, o in enumerate(result) if _time_key(o, by_folder) > key), len(result))
        result.insert(pos, it)
    return result


class GalleryModel(QAbstractListModel):
    def __init__(self, memory_bytes: int = 256 * 1024 * 1024) -> None:
        super().__init__()
        self.by_folder = True  # feature 015: subfolders separated (headings, folder-first order)
        self.items: list[Item] = []
        self._rows: dict[str, int] = {}
        self.thumbs: ByteLRU[str, QImage] = ByteLRU(memory_bytes, _qimage_bytes)
        self.request_thumbnail: Callable[[str], None] = lambda _key: None
        self.sort_order = SortOrder.CAPTURE_TIME
        self.grouping: Grouping | None = None
        self.groups_enabled = True  # bands in the gallery (Shift+G)
        self.group_rows = False  # the group gallery (G) shows groups even with bands off
        self._group_info: dict[str, GroupInfo] = {}
        # Feature 004: stacks by id, each item's stack, and the stacks shown opened.
        self.stacks: dict[str, Stack] = {}
        self._stack_of: dict[str, str] = {}
        self.open_stacks: set[str] = set()
        # Feature 005: who is in a photo, set by the window: key → (persons, all only suggested)
        self.people_of: Callable[[str], tuple[int, bool]] = lambda _key: (0, False)
        # Feature 006: the "Suggested to remove" section (keys in section order, after all groups),
        # its headings, the tiles' suggestions and the near-duplicate tabs.
        self.section: list[str] = []
        self._section_set: set[str] = set()
        self._section_heading: dict[str, tuple[str, str, int, bool]] = {}
        self.dup_of: dict[str, str] = {}
        self.suggestion_of: Callable[[str], SuggestionInfo | None] = lambda _key: None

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
        if role == GroupRole:
            return self._group_info.get(it.base_key)
        if role == TypeRole:
            return self.type_of(it.base_key)
        if role == StackRole:
            return self.stack_info(it.base_key)
        if role == PeopleRole:
            return self.people_of(it.base_key)
        if role == SuggestionRole:
            return self.suggestion_of(it.base_key)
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
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled

    # -- content -------------------------------------------------------------------------

    def set_items(self, items: list[Item], order: SortOrder | None = None) -> None:
        if order is not None:
            self.sort_order = order
        self.beginResetModel()
        self.items = self._arranged(list(items))
        self._reindex()
        self._update_group_info()
        self.endResetModel()

    def _reindex(self) -> None:
        self._rows = {it.base_key: i for i, it in enumerate(self.items)}

    @property
    def groups_shown(self) -> bool:
        """Groups are shown when enabled (or in the group gallery), known, and the gallery is sorted
        by capture time."""
        return ((self.groups_enabled or self.group_rows) and self.grouping is not None
                and self.sort_order is SortOrder.CAPTURE_TIME)

    def _arranged(self, items: list[Item]) -> list[Item]:
        """Group order (or the sort order), then the "Suggested to remove" section (feature 006)."""
        arranged = self._arranged_groups(items)
        if not self._section_set:
            return arranged
        by_key = {it.base_key: it for it in arranged}
        tail = [by_key[k] for k in self.section if k in by_key]
        return [it for it in arranged if it.base_key not in self._section_set] + tail

    def _arranged_groups(self, items: list[Item]) -> list[Item]:
        if self.groups_shown:
            assert self.grouping is not None
            by_key = {it.base_key: it for it in items}
            ordered = [by_key[k] for k in self.grouping.ordered_items() if k in by_key]
            if len(ordered) == len(by_key):
                return ordered
            seen = {it.base_key for it in ordered}
            rest = sort_items([it for it in items if it.base_key not in seen], self.sort_order, self.by_folder)
            return sort_items_into(ordered, rest, self.by_folder)
        return sort_items(items, self.sort_order, self.by_folder)

    def _rearrange(self) -> None:
        """Re-order in place, keeping persistent indexes (selection, current item)."""
        new = self._arranged(self.items)
        if [it.base_key for it in new] == [it.base_key for it in self.items]:
            self._update_group_info()
            self.refresh_all()
            return
        self.layoutAboutToBeChanged.emit()
        old_keys = [it.base_key for it in self.items]
        self.items = new
        self._reindex()
        self._update_group_info()
        for idx in self.persistentIndexList():
            if 0 <= idx.row() < len(old_keys):
                self.changePersistentIndex(idx, self.index(self._rows[old_keys[idx.row()]]))
        self.layoutChanged.emit()

    def sort_by(self, order: SortOrder) -> None:
        self.sort_order = order
        self._rearrange()

    def set_grouping(self, grouping: Grouping | None, enabled: bool | None = None) -> None:
        """Show ``grouping`` (feature 003); ``enabled`` switches the grouped display."""
        self.grouping = grouping
        if enabled is not None:
            self.groups_enabled = enabled
        self._rearrange()

    def set_section(self, keys: list[str], headings: dict[str, tuple[str, str, int, bool]],
                    dup_of: dict[str, str]) -> None:
        """Feature 006: show ``keys`` after the last group, under their reason headings."""
        same = keys == self.section and headings == self._section_heading
        changed_tabs = set(dup_of.items()) ^ set(self.dup_of.items())
        self.dup_of = dict(dup_of)
        if same:
            if changed_tabs:
                self.refresh({k for k, _ref in changed_tabs})
            return
        self.section = list(keys)
        self._section_set = set(keys)
        self._section_heading = dict(headings)
        self._rearrange()

    def in_section(self, key: str) -> bool:
        return key in self._section_set

    def section_heading(self, group_id: str) -> tuple[str, list[str]] | None:
        """The label and keys of the section heading ``group_id`` (``rejects:<REASON>``)."""
        keys = [k for k in self.section if (h := self._section_heading.get(k)) is not None and h[0] == group_id]
        if not keys:
            return None
        return self._section_heading[keys[0]][1], keys

    def _update_group_info(self) -> None:
        self._group_info = {}
        self._update_section_info()
        if not self.groups_shown:
            return
        g = self.grouping
        assert g is not None
        tint = 0
        last_day: date | None = None
        last_folder: str | None = None
        first_day = True
        for grp in g.groups:
            shade: int | None = None
            if not grp.is_single:
                shade = tint
                tint ^= 1
            name = g.display_name(grp)
            folder = g.folder_of(grp.members[0])
            new_folder = folder != last_folder
            for i, key in enumerate(grp.members):
                # A new folder starts its days again (feature 012).
                day_start = i == 0 and (first_day or grp.day != last_day or new_folder)
                self._group_info[key] = GroupInfo(grp.id, name, shade, len(grp.members), i, grp.day,
                                                  day_start, folder, i == 0 and new_folder)
            first_day = False
            last_day = grp.day
            last_folder = folder
        self._update_section_info()

    def _update_section_info(self) -> None:
        """Section tiles get a heading per reason instead of their group (the group itself is
        unchanged: taking a photo back shows it there again, research R8)."""
        position: dict[str, int] = {}
        for key in self.section:
            heading = self._section_heading.get(key)
            if heading is None:
                continue
            gid, label, size, _confirmed = heading
            i = position.get(gid, 0)
            position[gid] = i + 1
            self._group_info[key] = GroupInfo(gid, label, SECTION_TINT, size, i,
                                              None, False)

    def group_info(self, key: str) -> GroupInfo | None:
        return self._group_info.get(key)

    @property
    def has_subfolders(self) -> bool:
        """Feature 012: some photo is in a subfolder, so folders get headings (FR-005)."""
        return any("/" in it.base_key for it in self.items)

    # -- stacks (feature 004) --------------------------------------------------------------

    def set_stacks(self, stacks: Iterable[Stack]) -> None:
        """Show ``stacks``; opened stacks that still exist stay open."""
        self.stacks = {s.id: s for s in stacks}
        self._stack_of = {k: s.id for s in self.stacks.values() for k in s.members}
        self.open_stacks &= set(self.stacks)
        self.refresh_all()

    def stack_of(self, key: str) -> Stack | None:
        sid = self._stack_of.get(key)
        return self.stacks.get(sid) if sid is not None else None

    def stack_info(self, key: str) -> StackInfo | None:
        st = self.stack_of(key)
        if st is None:
            return None
        marks = [m.mark for m in (self.item(k) for k in st.members) if m is not None]
        return StackInfo(st, key == st.cover, st.id in self.open_stacks, len(st.members),
                         st.members.index(key), marks.count(Mark.KEEP), marks.count(Mark.REJECT),
                         marks.count(Mark.NONE))

    def is_hidden_frame(self, key: str) -> bool:
        """A frame of a closed stack other than its cover: not shown in the gallery."""
        sid = self._stack_of.get(key)
        if sid is None or sid in self.open_stacks:
            return False
        return self.stacks[sid].cover != key

    def type_of(self, key: str) -> ImageType:
        it = self.item(key)
        return classify(it.shot if it is not None else None, self.stack_of(key))

    def type_group(self, key: str) -> str:
        """Which type filter shows the photo: composites, brackets, panoramas, plain (or
        "mixed" for a stack the user made of different kinds)."""
        st = self.stack_of(key)
        if st is not None:
            if st.kind is StackKind.PANORAMA:
                return "panoramas"
            if st.kind is StackKind.COMPOSITE:
                return "composites"
            return "mixed" if st.kind is StackKind.MIXED else "brackets"
        t = self.type_of(key)
        if t.kind is TypeKind.PLAIN:
            return "plain"
        if t.subtype == "PANORAMA":
            return "panoramas"
        return "composites" if t.kind is TypeKind.COMPOSITE else "brackets"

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
    """Mark, minimum-rating and unrated filters (FR-019, feature 003 FR-039).

    Accepts everything until a filter is set. ``unrated_only`` and ``min_rating`` exclude each
    other (setting one clears the other); either combines with ``mark_filter``.
    """

    def __init__(self) -> None:
        super().__init__()
        self.mark_filter: Mark | None = None
        self.min_rating = 0
        self.unrated_only = False
        self.collapse_stacks = True  # feature 004: a closed stack shows only its cover
        self.type_filter: str | None = None  # feature 004: a key of TYPE_FILTERS
        self.person_filter: PersonFilter | None = None  # feature 005
        self.suggested_only = False  # feature 006: only the "Suggested to remove" section
        self.text_matches: list[str] | None = None  # feature 010: a search's matches, best first
        self._rank: dict[str, int] = {}
        self.persons_of: Callable[[str], set[str]] = lambda _key: set()
        self.setDynamicSortFilter(False)

    @property
    def active(self) -> bool:
        return (self.mark_filter is not None or self.min_rating > 0 or self.unrated_only
                or self.type_filter is not None or self.person_filter is not None or self.suggested_only
                or self.text_matches is not None)

    def set_text_matches(self, keys: Sequence[str] | None) -> None:
        """Feature 010: only ``keys``, in that order (None: no search). Group bands are hidden
        while a search is shown (its order is the match order, not the groups')."""
        def apply() -> None:
            self.text_matches = list(keys) if keys is not None else None
            self._rank = {k: i for i, k in enumerate(keys)} if keys is not None else {}

        self._refilter(apply)
        if keys is not None:
            self.sort(0)
        else:
            self.sort(-1)  # back to the gallery's own order

    def lessThan(self, left: QModelIndex | QPersistentModelIndex,  # noqa: N802
                 right: QModelIndex | QPersistentModelIndex) -> bool:
        if not self._rank:
            return left.row() < right.row()
        big = len(self._rank)
        return (self._rank.get(str(left.data(KeyRole)), big), left.row()) < \
            (self._rank.get(str(right.data(KeyRole)), big), right.row())

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if role == GroupRole and self.text_matches is not None:
            return None  # no group bands in a search's order
        return super().data(index, role)

    def set_person_filter(self, flt: PersonFilter | None) -> None:
        self._refilter(lambda: setattr(self, "person_filter", flt))

    def set_type_filter(self, name: str | None) -> None:
        self._refilter(lambda: setattr(self, "type_filter", name))

    def set_suggested_only(self, on: bool) -> None:
        self._refilter(lambda: setattr(self, "suggested_only", on))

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
        def apply() -> None:
            self.min_rating = rating
            if rating > 0:
                self.unrated_only = False

        self._refilter(apply)

    def set_unrated_only(self, on: bool) -> None:
        def apply() -> None:
            self.unrated_only = on
            if on:
                self.min_rating = 0

        self._refilter(apply)

    def clear_filters(self) -> None:
        def apply() -> None:
            self.mark_filter = None
            self.min_rating = 0
            self.unrated_only = False
            self.type_filter = None
            self.person_filter = None
            self.suggested_only = False
            self.text_matches = None
            self._rank = {}

        self._refilter(apply)
        self.sort(-1)

    def accepts(self, it: Item) -> bool:
        if self.mark_filter is not None and it.mark is not self.mark_filter:
            return False
        if self.unrated_only:
            return it.rating == 0
        return it.rating >= self.min_rating

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex | QPersistentModelIndex) -> bool:  # noqa: N802
        model = self.sourceModel()
        assert isinstance(model, GalleryModel)
        it = model.item_at(source_row)
        if self.collapse_stacks and model.is_hidden_frame(it.base_key):
            return False
        if self.type_filter is not None and model.type_group(it.base_key) != self.type_filter:
            return False
        if self.person_filter is not None and not self.person_filter.matches(self.persons_of(it.base_key)):
            return False
        if self.suggested_only and not model.in_section(it.base_key):
            return False
        if self.text_matches is not None and it.base_key not in self._rank:
            return False
        return self.accepts(it)

    def layout_rows(self) -> list[tuple[Item, str]]:
        """Each shown row's item and group id ("" = none), as the gallery's layout needs them
        (straight from the source model: much cheaper than ``data()`` per row)."""
        model = self.sourceModel()
        assert isinstance(model, GalleryModel)
        no_groups = self.text_matches is not None  # no group bands in a search's order
        n = self.rowCount()
        if n == model.rowCount() and not self._rank:  # nothing filtered or re-sorted: same rows
            items = list(model.items)
        else:
            items = [model.items[self.mapToSource(self.index(r, 0)).row()] for r in range(n)]
        if no_groups:
            return [(it, "") for it in items]
        info = model._group_info
        return [(it, g.group_id if (g := info.get(it.base_key)) is not None else "") for it in items]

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
