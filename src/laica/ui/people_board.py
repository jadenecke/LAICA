"""The "Sort people" board (feature 005 change request): every person, face group and single face
of the open folder as large tiles, look-alikes side by side, to merge many people quickly (a
shoot with 60–100 people).

Context S (contracts/keyboard-shortcuts.md): M merges the selected tiles into one person, F2
names, S puts the look-alikes of the current tile first, O restores the look-alike order,
Shift+S shows / hides single faces, Delete forgets / ignores, Mod+Z undoes. Dragging tiles onto a
tile merges them too. Every edit goes through the folder's undo history, like the People list.

The order stays put while you work: a merged tile takes the place of the tile it was merged
into, and an undone merge brings the tiles back to where they were.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from laica.core import faces as fz
from laica.core.models import Face, FaceState
from laica.ui.people_section import PeopleList, PeopleRow, RowRole

if TYPE_CHECKING:
    from laica.ui.people import PeopleController

TILE = 96
STRIP = 56
STRIP_MAX = 60  # faces shown for the current tile


def single_key(face_id: int) -> str:
    """Board key of a face that is in no group yet."""
    return f"face:{face_id}"


class BoardGrid(PeopleList):
    """The tiles: the People list's selection, drag-to-merge and macOS Ctrl+click, as a grid."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("peopleBoard")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setIconSize(QSize(TILE, TILE))
        self.setGridSize(QSize(TILE + 34, TILE + 52))
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setWordWrap(True)
        self.setUniformItemSizes(True)
        self.setSpacing(4)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(200)


class PeopleBoardDialog(QDialog):
    shortcut_context = "S"

    def __init__(self, parent: QWidget, people: PeopleController,
                 name_prompt: Callable[[str], str | None],
                 menu_add: Callable[..., object] | None = None) -> None:
        super().__init__(parent)
        self.people = people
        self.name_prompt = name_prompt
        self.menu_add = menu_add
        self.order: list[str] = []  # every key seen, in board order (gone keys keep their place)
        self.scores: dict[str, float] = {}  # similarity to the tile "S" was pressed on
        self.singles = True
        self.last_report = ""
        self._anchor: int | None = None  # where tiles made by the last merge / naming go
        self.setWindowTitle("Sort people")
        self.setModal(True)
        self.resize(980, 720)
        lay = QVBoxLayout(self)
        intro = QLabel("Everyone LAICA found in this folder, look-alikes side by side. Select tiles "
                       "(⌘ / Ctrl / Shift + click) and press M to make them one person, or drag tiles onto "
                       "a tile. S brings the look-alikes of the selected tile to the front. Undo works here.")
        intro.setObjectName("dim")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        top = QHBoxLayout()
        self.count = QLabel("")
        top.addWidget(self.count)
        top.addStretch(1)
        self.singles_box = QCheckBox("Single faces  ⇧S")
        self.singles_box.setChecked(True)
        self.singles_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.singles_box.toggled.connect(self._set_singles)
        top.addWidget(self.singles_box)
        lay.addLayout(top)
        self.grid = BoardGrid()
        self.grid.merge_dropped.connect(self.merge_keys)
        self.grid.currentItemChanged.connect(lambda *_: self._show_faces())
        self.grid.itemDoubleClicked.connect(lambda _it: self.name_current())
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._context_menu)
        lay.addWidget(self.grid, 1)
        self.strip_title = QLabel("")
        self.strip_title.setObjectName("dim")
        lay.addWidget(self.strip_title)
        self.strip = QListWidget()
        self.strip.setViewMode(QListView.ViewMode.IconMode)
        self.strip.setFlow(QListView.Flow.LeftToRight)
        self.strip.setWrapping(False)
        self.strip.setIconSize(QSize(STRIP, STRIP))
        self.strip.setFixedHeight(STRIP + 26)
        self.strip.setMovement(QListView.Movement.Static)
        self.strip.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.strip.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay.addWidget(self.strip)
        self.report = QLabel("")
        self.report.setObjectName("dim")
        self.report.setWordWrap(True)
        lay.addWidget(self.report)
        buttons = QHBoxLayout()
        for text, slot in (("Merge  M", self.merge_selected), ("Name  F2", self.name_current),
                           ("Look-alikes first  S", self.similar_first), ("Look-alike order  O", self.reorder),
                           ("Forget faces  Del", self.ignore_current)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(slot)
            buttons.addWidget(b)
        buttons.addStretch(1)
        close = QPushButton("Close  Esc")
        close.setAutoDefault(False)
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self.rebuild()
        if self.grid.count():
            self.grid.setCurrentRow(0)
        self.grid.setFocus()

    # -- content -----------------------------------------------------------------------------

    def tiles(self) -> dict[str, PeopleRow]:
        """Persons and face groups of the folder, plus single faces (when shown)."""
        pc = self.people
        keys: list[str] = []
        for f in pc.faces.values():
            if f.state is FaceState.IGNORED:
                continue
            if f.person_id:
                keys.append(f.person_id)
            elif f.id in pc.cluster_of:
                keys.append(pc.cluster_of[f.id])
            elif self.singles and f.state is FaceState.UNNAMED:
                keys.append(single_key(f.id))
        out: dict[str, PeopleRow] = {}
        for key in dict.fromkeys(keys):
            faces = self.faces_of(key)
            if not faces:
                continue
            best = max(faces, key=lambda f: (f.crop is not None, f.score))
            photos = len({f.item for f in faces})
            suggested = len({f.item for f in faces if f.state is FaceState.SUGGESTED})
            out[key] = PeopleRow(key, self.label(key), photos, best.crop, suggested, key in pc.persons)
        return out

    def faces_of(self, key: str) -> list[Face]:
        return self.people.faces_of(key)

    def label(self, key: str) -> str:
        return self.people.label(key)

    def _centres(self, keys: list[str]) -> list[fz.Vec]:
        return [fz.centroid([f.vector for f in self.faces_of(k)]) for k in keys]

    def rebuild(self) -> None:
        """Show the tiles in board order, keeping the selection and the scroll position."""
        tiles = self.tiles()
        current = self.current_key()
        selected = set(self.selected_keys())
        bar = self.grid.verticalScrollBar().value()
        new = [k for k in tiles if k not in self.order]
        if not self.order:
            keys = list(tiles)
            self.order = [keys[i] for i in fz.lookalike_order(self._centres(keys), [tiles[k].photos for k in keys])]
            new = []
        elif new:
            place = len(self.order)
            if self._anchor is not None:
                place = min(self._anchor, len(self.order))
            self.order[place:place] = new
            self._anchor = None  # consumed (a large folder's merge arrives a little later)
        shown = [k for k in self.order if k in tiles]
        self.grid.blockSignals(True)
        self.grid.clear()
        for key in shown:
            row = tiles[key]
            item = QListWidgetItem(self._text(row))
            item.setData(RowRole, row)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            if row.crop:
                img = QImage.fromData(row.crop)
                if not img.isNull():
                    item.setIcon(QIcon(QPixmap.fromImage(img)))
            item.setToolTip(f"{row.title} · {row.photos} photo{'s' if row.photos != 1 else ''}")
            self.grid.addItem(item)
            if key in selected or key in new:
                item.setSelected(True)
        target = current if current in tiles else (new[0] if new else None)
        if target is not None:
            self.select_key(target, keep_selection=True)
        self.grid.blockSignals(False)
        self.grid.verticalScrollBar().setValue(bar)
        persons = sum(1 for k in shown if k in self.people.persons)
        others = len(shown) - persons
        self.count.setText(f"{persons} in the library · {others} not yet" if shown else "No faces in this folder")
        self._show_faces()

    def _text(self, row: PeopleRow) -> str:
        photos = f"{row.photos} photo{'s' if row.photos != 1 else ''}"
        score = self.scores.get(row.key)
        tail = f" · {score:.2f}" if score is not None else ""
        hint = " · ?" if row.suggested and row.suggested == row.photos else ""
        return f"{row.title}\n{photos}{hint}{tail}"

    def _show_faces(self) -> None:
        key = self.current_key()
        self.strip.clear()
        if key is None:
            self.strip_title.setText("")
            return
        faces = sorted(self.faces_of(key), key=lambda f: -f.score)
        shown = faces[:STRIP_MAX]
        more = f" (first {STRIP_MAX})" if len(faces) > STRIP_MAX else ""
        self.strip_title.setText(f"Faces of {self.label(key)}: {len(faces)}{more}")
        for f in shown:
            item = QListWidgetItem("")
            if f.crop:
                img = QImage.fromData(f.crop)
                if not img.isNull():
                    item.setIcon(QIcon(QPixmap.fromImage(img)))
            item.setToolTip(f"{f.item} · {f.state.value.lower()}")
            self.strip.addItem(item)

    # -- selection -----------------------------------------------------------------------------

    def current_key(self) -> str | None:
        item = self.grid.currentItem()
        return item.data(RowRole).key if item is not None else None

    def selected_keys(self) -> list[str]:
        return [self.grid.item(i).data(RowRole).key for i in range(self.grid.count())
                if self.grid.item(i).isSelected()]

    def select_key(self, key: str, keep_selection: bool = False) -> bool:
        from PySide6.QtCore import QItemSelectionModel

        for i in range(self.grid.count()):
            item = self.grid.item(i)
            if item.data(RowRole).key == key:
                flag = QItemSelectionModel.SelectionFlag.NoUpdate if keep_selection else \
                    QItemSelectionModel.SelectionFlag.ClearAndSelect
                self.grid.setCurrentItem(item, flag)
                if keep_selection:
                    item.setSelected(True)
                self.grid.scrollToItem(item)
                return True
        return False

    # -- commands (context S) -----------------------------------------------------------------

    def _say(self, message: str) -> None:
        self.last_report = message
        self.report.setText(message)

    def merge_keys(self, keys: list[str], into: str) -> None:
        """Tiles dragged onto a tile, or the selection (M): one person, one undoable step."""
        self._anchor = self.order.index(into) if into in self.order else len(self.order)
        self._say(self.people.merge_many(keys, into))
        self.rebuild()

    def merge_selected(self) -> None:
        keys = self.selected_keys()
        if len(keys) < 2:
            self._say("Select two or more tiles (⌘ / Ctrl / Shift + click) to merge them")
            return
        cur = self.current_key()
        into = cur if cur in keys else keys[0]
        self.merge_keys([k for k in keys if k != into], into)

    def name_current(self) -> None:
        key = self.current_key()
        if key is None:
            return
        row = self.grid.currentItem().data(RowRole)
        name = self.name_prompt(row.title if row.is_person and not fz.is_auto_name(row.title) else "")
        if not name:
            return
        self._anchor = self.order.index(key) if key in self.order else len(self.order)
        try:
            self._say(self.people.name(key, name))
        except ValueError as exc:
            self._say(str(exc))
        self.rebuild()

    def similar_first(self) -> None:
        """S: the current tile first, then all others from most to least alike."""
        key = self.current_key()
        if key is None:
            return
        tiles = self.tiles()
        others = [k for k in tiles if k != key]
        if not others:
            return
        ref = self._centres([key])[0]
        sims = {k: float(c @ ref) for k, c in zip(others, self._centres(others), strict=True)}
        ranked = sorted(others, key=lambda k: (-sims[k], others.index(k)))
        rest = [k for k in self.order if k not in tiles]
        self.order = [key, *ranked, *rest]
        self.scores = sims
        self.rebuild()
        self.select_key(key)
        self.grid.scrollToTop()
        self._say(f"Most alike to {self.label(key)} first (the number is how alike: 1 = the same face)")

    def reorder(self) -> None:
        """O: look-alikes side by side again (after merges the order drifts)."""
        self.order = []
        self.scores = {}
        self.rebuild()
        self.grid.scrollToTop()
        self._say("Look-alikes side by side")

    def toggle_singles(self) -> None:
        self.singles_box.setChecked(not self.singles_box.isChecked())

    def _set_singles(self, on: bool) -> None:
        self.singles = on
        self.rebuild()

    def ignore_current(self) -> None:
        keys = self.selected_keys() or ([self.current_key()] if self.current_key() else [])
        messages = [self.people.ignore(k) for k in keys if self.faces_of(k)]
        if messages:
            self._say(messages[0] if len(messages) == 1 else f"Faces of {len(messages)} tiles forgotten / ignored")
        self.rebuild()

    def _context_menu(self, pos: QPoint) -> None:
        if self.grid.ctrl_clicked:
            self.grid.ctrl_clicked = False
            return
        item = self.grid.itemAt(pos)
        if item is None or self.menu_add is None:
            return
        if not item.isSelected():
            self.grid.setCurrentItem(item)
        menu = QMenu(self)
        n = len(self.selected_keys())
        add = self.menu_add
        add(menu, "board.merge", n > 1, f"Merge {n} into one person" if n > 1 else None, self.merge_selected)
        add(menu, "board.name", True, None, self.name_current)
        add(menu, "board.similar", True, None, self.similar_first)
        menu.addSeparator()
        add(menu, "board.ignore", True, None, self.ignore_current)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(self.grid.viewport().mapToGlobal(pos))
