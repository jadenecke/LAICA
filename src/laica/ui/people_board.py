"""The People window (feature 005 change requests): one window for the people of the open folder
("This folder", formerly the "Sort people" board) and for the person library of all folders
("All folders", formerly the person-library dialog), in the board's large-tile style.

This folder (context S): every person, face group and single face of the folder as tiles,
look-alikes side by side; M merges, F2 names, S puts look-alikes first, O restores the order,
Shift+S shows / hides single faces, Delete forgets; edits are in the folder's undo history.

All folders (context B): every person of the library; F2 renames, M merges (all folders, not
undoable), I shows the stored data, Delete deletes a person, Enter opens a folder of the person
filtered to them, Mod+Shift+Delete clears all people data.

In both: V switches between the two, Space (or a double-click) opens all faces of the tile in a
window of its own, and the faces below the tiles (drag the divider for more rows) are sorted from
most to least alike, so faces of a person merged in by mistake gather at the end. Selected faces
can be moved to another person (A).
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable, Sequence
from functools import partial
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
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
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from laica.core import faces as fz
from laica.core.models import ExampleFace, Face, FaceState, Person
from laica.ui.face_image import face_image
from laica.ui.people_section import PeopleList, PeopleRow, RowRole

if TYPE_CHECKING:
    from laica.ui.people import PeopleController

TILE = 96
STRIP = 64  # faces under the tiles
BIG = 112  # faces in the faces window
FOLDER, LIBRARY = "folder", "library"
FolderRole = Qt.ItemDataRole.UserRole + 2
FaceRole = Qt.ItemDataRole.UserRole + 3
SPLIT_KEY = "view.people_split"  # preference: [tiles, faces] heights of the People window


def _placeholder() -> QIcon:
    """The tile of a person without a face crop: a grey disc with a question mark."""
    from PySide6.QtGui import QColor, QFont, QPainter

    from laica.ui import theme

    pm = QPixmap(TILE, TILE)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(theme.SURFACE_HI))
    p.setPen(QColor(theme.BORDER))
    p.drawEllipse(8, 8, TILE - 16, TILE - 16)
    f = QFont(p.font())
    f.setPointSize(28)
    p.setFont(f)
    p.setPen(QColor(theme.TEXT_DIM))
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "?")
    p.end()
    return QIcon(pm)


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
        # Every tile gets its size explicitly: a cached uniform size from before the icon size was
        # set made the tiles 48 px high (face cut off, name hidden).
        self.setUniformItemSizes(False)
        self.setSpacing(4)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(120)


class FacesView(QListWidget):
    """Face crops, most alike first, wrapping into as many rows as there is room for; several can
    be selected (Mod / Shift + click, Mod+A) and moved to another person."""

    def __init__(self, edge: int) -> None:
        super().__init__()
        self.setObjectName("peopleFaces")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setIconSize(QSize(edge, edge))
        self.setGridSize(QSize(edge + 12, edge + 24))
        self.edge = edge
        self.setUniformItemSizes(False)
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumHeight(edge + 30)

    def set_faces(self, faces: Sequence[Face], label: Callable[[Face], str]) -> None:
        """``faces`` in any order: shown from most to least like the group's typical face."""
        keep = {f.id for f in self.selected_faces()}
        self.clear()
        for i, sim in fz.by_similarity([f.vector for f in faces]):
            f = faces[i]
            item = QListWidgetItem(f"{sim:.2f}")
            item.setData(FaceRole, f)
            item.setSizeHint(QSize(self.edge + 8, self.edge + 22))
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            img = face_image(f.crop)
            if not img.isNull():
                item.setIcon(QIcon(QPixmap.fromImage(img)))
            item.setToolTip(f"{label(f)} · how alike: {sim:.2f}")
            self.addItem(item)
            if f.id in keep:
                item.setSelected(True)

    def faces(self) -> list[Face]:
        return [self.item(i).data(FaceRole) for i in range(self.count())]

    def selected_faces(self) -> list[Face]:
        return [self.item(i).data(FaceRole) for i in range(self.count()) if self.item(i).isSelected()]


class FacesWindow(QDialog):
    """All faces of one tile, large (double-click / Space in the People window)."""

    def __init__(self, parent: PeopleWindow, key: str, title: str) -> None:
        super().__init__(parent)
        self.board = parent
        self.key = key
        self.setWindowTitle(f"Faces of {title}")
        self.setModal(True)
        self.resize(900, 640)
        lay = QVBoxLayout(self)
        self.note = QLabel("")
        self.note.setObjectName("dim")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.view = FacesView(BIG)
        lay.addWidget(self.view, 1)
        buttons = QHBoxLayout()
        move = QPushButton("Move selected to another person…  A")
        move.setAutoDefault(False)
        move.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        move.clicked.connect(self.board.move_faces)
        buttons.addWidget(move)
        buttons.addStretch(1)
        close = QPushButton("Close  Esc")
        close.setAutoDefault(False)
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self.refresh()
        self.view.setFocus()

    @property
    def shortcut_context(self) -> str:  # the People window's keys (A moves the faces selected here)
        return self.board.shortcut_context

    def refresh(self) -> None:
        faces = self.board.faces_of(self.key)
        self.view.set_faces(faces, self.board.face_label)
        n = len(faces)
        self.note.setText(f"{n} face{'s' if n != 1 else ''}, most alike first — faces that do not belong "
                          "gather at the end. Select them (Shift + click, ⌘ / Ctrl + click) and press A.")


class PeopleWindow(QDialog):
    def __init__(self, parent: QWidget, people: PeopleController,
                 name_prompt: Callable[[str], str | None] | None = None,
                 menu_add: Callable[..., object] | None = None, scope: str = FOLDER) -> None:
        super().__init__(parent)
        self.people = people
        self.window_ = parent
        self.name_prompt: Callable[[str], str | None] = (
            name_prompt or getattr(parent, "_name_prompt", None) or (lambda _c: None))
        self.menu_add = menu_add
        self.scope = scope
        self.order: list[str] = []  # every key seen, in board order (gone keys keep their place)
        self.scores: dict[str, float] = {}  # similarity to the tile "S" was pressed on
        self.singles = True
        self.last_report = ""
        self.last_data = ""
        self.open_folder: tuple[str, str] | None = None  # (folder, person id) to open after closing
        self.faces_window: FacesWindow | None = None
        self._anchor: int | None = None  # where tiles made by the last merge / naming go
        self._lib_faces: dict[str, list[Face]] = {}
        self._lib_examples: dict[str, list[ExampleFace]] = {}
        self._lib_folders: dict[str, list[tuple[str, int]]] = {}
        self.setModal(True)
        self.resize(1040, 760)
        lay = QVBoxLayout(self)
        self.intro = QLabel("")
        self.intro.setObjectName("dim")
        self.intro.setWordWrap(True)
        lay.addWidget(self.intro)
        top = QHBoxLayout()
        self.scope_buttons: dict[str, QPushButton] = {}
        for value, text in ((FOLDER, "This folder"), (LIBRARY, "All folders")):
            b = QPushButton(text)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _c=False, v=value: self.set_scope(v))
            top.addWidget(b)
            self.scope_buttons[value] = b
        hint = QLabel("V switches")
        hint.setObjectName("dim")
        top.addWidget(hint)
        top.addSpacing(16)
        self.count = QLabel("")
        top.addWidget(self.count)
        top.addStretch(1)
        self.singles_box = QCheckBox("Single faces  ⇧S")
        self.singles_box.setChecked(True)
        self.singles_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.singles_box.toggled.connect(self._set_singles)
        top.addWidget(self.singles_box)
        lay.addLayout(top)

        self.split = QSplitter(Qt.Orientation.Vertical)
        upper = QWidget()
        up = QHBoxLayout(upper)
        up.setContentsMargins(0, 0, 0, 0)
        self.grid = BoardGrid()
        self.grid.merge_dropped.connect(self.merge_keys)
        self.grid.currentItemChanged.connect(lambda *_: self._current_changed())
        self.grid.itemDoubleClicked.connect(lambda _it: self.show_all_faces())
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._context_menu)
        up.addWidget(self.grid, 3)
        self.folders = QListWidget()  # "All folders": where the person is (Enter opens it filtered)
        self.folders.setMaximumWidth(320)
        self.folders.itemDoubleClicked.connect(lambda _it: self.open_current_folder())
        up.addWidget(self.folders, 1)
        self.split.addWidget(upper)
        lower = QWidget()
        low = QVBoxLayout(lower)
        low.setContentsMargins(0, 4, 0, 0)
        self.strip_title = QLabel("")
        self.strip_title.setObjectName("dim")
        low.addWidget(self.strip_title)
        self.strip = FacesView(STRIP)
        low.addWidget(self.strip, 1)
        self.split.addWidget(lower)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 1)
        self.split.splitterMoved.connect(lambda *_: self._save_split())
        lay.addWidget(self.split, 1)
        self._restore_split()

        self.report = QLabel("")
        self.report.setObjectName("dim")
        self.report.setWordWrap(True)
        lay.addWidget(self.report)
        self.buttons = QHBoxLayout()
        lay.addLayout(self.buttons)
        self.set_scope(scope, initial=True)

    # -- scope ---------------------------------------------------------------------------------

    @property
    def shortcut_context(self) -> str:
        return "S" if self.scope == FOLDER else "B"

    def switch_scope(self) -> None:
        """V: this folder ⇄ all folders."""
        self.set_scope(LIBRARY if self.scope == FOLDER else FOLDER)

    def set_scope(self, scope: str, initial: bool = False) -> None:
        if scope == self.scope and not initial:
            self.scope_buttons[scope].setChecked(True)
            return
        self.scope = scope
        for value, b in self.scope_buttons.items():
            b.setChecked(value == scope)
        folder = scope == FOLDER
        self.setWindowTitle("People — this folder" if folder else "People — all folders")
        self.intro.setText(
            "Everyone LAICA found in this folder, look-alikes side by side. Select tiles (⌘ / Ctrl / Shift + "
            "click) and press M to make them one person, or drag tiles onto a tile. Undo works here."
            if folder else
            "Everyone in the person library, shared by all folders (“Unnamed person …” until you rename them). "
            "Merging, deleting and clearing here cover all folders and cannot be undone. The data stays on "
            "this computer.")
        self.singles_box.setVisible(folder)
        self.folders.setVisible(not folder)
        self._build_buttons()
        self.order = []
        self.scores = {}
        self.rebuild()
        if self.grid.count():
            self.grid.setCurrentRow(0)
        self.grid.setFocus()

    def _build_buttons(self) -> None:
        while self.buttons.count():
            item = self.buttons.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.deleteLater()
        spec: tuple[tuple[str, Callable[[], None]], ...]
        if self.scope == FOLDER:
            spec = (("Merge  M", self.merge_selected), ("Name  F2", self.name_current),
                    ("Look-alikes first  S", self.similar_first), ("Look-alike order  O", self.reorder),
                    ("Forget faces  Del", self.ignore_current))
        else:
            spec = (("Rename  F2", self.rename_current), ("Merge  M", self.merge_selected),
                    ("Stored data…  I", self.show_data), ("Open folder  Enter", self.open_current_folder),
                    ("Delete…  Del", self.delete_current), ("Clear all people data…", self.clear_all))
        for text, slot in (*spec, ("All faces  Space", self.show_all_faces),
                           ("Move faces…  A", self.move_faces)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(slot)
            self.buttons.addWidget(b)
        self.buttons.addStretch(1)
        close = QPushButton("Close  Esc")
        close.setAutoDefault(False)
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(self.accept)
        self.buttons.addWidget(close)

    def _restore_split(self) -> None:
        store = getattr(self.window_, "store", None)
        try:
            sizes = json.loads((store.get_setting(SPLIT_KEY) if store is not None else None) or "[]")
        except (ValueError, TypeError):
            sizes = []
        if isinstance(sizes, list) and len(sizes) == 2 and all(isinstance(v, int) and v > 0 for v in sizes):
            self.split.setSizes(sizes)
        else:
            self.split.setSizes([520, STRIP + 60])

    def _save_split(self) -> None:
        store = getattr(self.window_, "store", None)
        if store is not None and not store.read_only:
            with contextlib.suppress(Exception):  # a view preference; never fail on it
                store.set_setting(SPLIT_KEY, json.dumps(self.split.sizes()))

    # -- content -----------------------------------------------------------------------------

    def tiles(self) -> dict[str, PeopleRow]:
        return self._folder_tiles() if self.scope == FOLDER else self._library_tiles()

    def _folder_tiles(self) -> dict[str, PeopleRow]:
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

    def _library_tiles(self) -> dict[str, PeopleRow]:
        """Every person of the library (all folders)."""
        store = self.people.store

        def read() -> tuple[list[Person], dict[str, int], dict[str, list[tuple[str, int]]], dict[str, bytes | None],
                            dict[str, list[ExampleFace]]]:
            persons = store.persons()
            return (persons, store.face_counts(), {p.id: store.person_folders(p.id) for p in persons},
                    {p.id: store.person_crop(p.id) for p in persons}, store.examples())

        persons, counts, folders, crops, examples = self.people.sync(read)
        self._lib_examples = examples
        self._lib_faces = {}
        self._lib_folders = folders
        out: dict[str, PeopleRow] = {}
        for p in persons:
            out[p.id] = PeopleRow(p.id, p.name, counts.get(p.id, 0), crops.get(p.id), 0, True)
        return out

    def faces_of(self, key: str) -> list[Face]:
        if self.scope == FOLDER:
            return self.people.faces_of(key)
        if key not in self._lib_faces:
            store = self.people.store
            self._lib_faces[key] = self.people.sync(lambda: store.person_faces(key))
        return self._lib_faces[key]

    def label(self, key: str) -> str:
        if self.scope == LIBRARY:
            person = next((p for p in self.people.sync(self.people.store.persons) if p.id == key), None)
            return person.name if person is not None else key
        return self.people.label(key)

    def face_label(self, f: Face) -> str:
        where = f.folder.rsplit("/", 1)[-1] if f.folder != self.people.folder else "this folder"
        return f"{f.item} · {where}"

    def _vectors(self, key: str) -> list[bytes]:
        if self.scope == LIBRARY:
            ex = self._lib_examples.get(key)
            if ex:
                return [e.vector for e in ex]
        return [f.vector for f in self.faces_of(key)]

    def _centres(self, keys: list[str]) -> list[fz.Vec]:
        return [fz.centroid(self._vectors(k)) if self._vectors(k) else fz.centroid([b"\0" * 512]) for k in keys]

    def rebuild(self) -> None:
        """Show the tiles in board order, keeping the selection and the scroll position."""
        tiles = self.tiles()
        current = self.current_key()
        selected = set(self.selected_keys())
        bar = self.grid.verticalScrollBar().value()
        new = [k for k in tiles if k not in self.order]
        if not self.order:
            keys = [k for k in tiles if self._vectors(k) and (self.scope == FOLDER or tiles[k].photos)]
            rest = [k for k in tiles if k not in keys]
            self.order = [keys[i] for i in fz.lookalike_order(self._centres(keys), [tiles[k].photos for k in keys])]
            self.order += rest
            new = []
        elif new:
            place = len(self.order)
            if self._anchor is not None:
                place = min(self._anchor, len(self.order))
                self._anchor = None  # consumed (a large folder's merge arrives a little later)
            self.order[place:place] = new
        shown = [k for k in self.order if k in tiles]
        self.grid.blockSignals(True)
        self.grid.clear()
        for key in shown:
            row = tiles[key]
            item = QListWidgetItem(self._text(row))
            item.setData(RowRole, row)
            item.setSizeHint(QSize(TILE + 30, TILE + 48))
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            img = face_image(row.crop)
            item.setIcon(QIcon(QPixmap.fromImage(img)) if not img.isNull() else _placeholder())
            item.setToolTip(row.title if row.photos else f"{row.title}: no faces in any folder any more "
                            "(kept for recognising them; delete with Del)")
            self.grid.addItem(item)
            if key in selected or key in new:
                item.setSelected(True)
        target = current if current in tiles else (new[0] if new else None)
        if target is not None:
            self.select_key(target, keep_selection=True)
        self.grid.blockSignals(False)
        self.grid.verticalScrollBar().setValue(bar)
        if self.scope == FOLDER:
            persons = sum(1 for k in shown if k in self.people.persons)
            others = len(shown) - persons
            self.count.setText(f"{persons} in the library · {others} not yet" if shown else "No faces in this folder")
        else:
            self.count.setText(f"{len(shown)} person{'s' if len(shown) != 1 else ''} in the library")
        self._current_changed()
        if self.faces_window is not None:
            self.faces_window.refresh()

    def _text(self, row: PeopleRow) -> str:
        if self.scope == LIBRARY:
            n = len(self._lib_folders.get(row.key, []))
            detail = f"{row.photos} face{'s' if row.photos != 1 else ''} · {n} folder{'s' if n != 1 else ''}"
            return f"{row.title}\n{detail}"
        photos = f"{row.photos} photo{'s' if row.photos != 1 else ''}"
        score = self.scores.get(row.key)
        tail = f" · {score:.2f}" if score is not None else ""
        hint = " · ?" if row.suggested and row.suggested == row.photos else ""
        return f"{row.title}\n{photos}{hint}{tail}"

    def _current_changed(self) -> None:
        self._show_faces()
        self._show_folders()

    def _show_faces(self) -> None:
        key = self.current_key()
        if key is None:
            self.strip.clear()
            self.strip_title.setText("")
            return
        faces = self.faces_of(key)
        self.strip.set_faces(faces, self.face_label)
        self.strip_title.setText(f"Faces of {self.label(key)}: {len(faces)}, most alike first — select faces "
                                 "and press A to move them to another person; drag the divider for more rows")

    def _show_folders(self) -> None:
        self.folders.clear()
        key = self.current_key()
        if self.scope != LIBRARY or key is None:
            return
        for folder, n in self._lib_folders.get(key, []):
            item = QListWidgetItem(f"{folder.rstrip('/').rsplit('/', 1)[-1]}\n{n} photo{'s' if n != 1 else ''}")
            item.setData(FolderRole, folder)
            item.setToolTip(folder)
            self.folders.addItem(item)
        if self.folders.count():
            self.folders.setCurrentRow(0)

    # -- selection -----------------------------------------------------------------------------

    @property
    def persons(self) -> BoardGrid:  # the library's former person list
        return self.grid

    def current_key(self) -> str | None:
        item = self.grid.currentItem()
        key: str | None = item.data(RowRole).key if item is not None else None
        return key

    def current_person(self) -> str | None:
        key = self.current_key()
        return key if key is not None and self.scope == LIBRARY else (
            key if key is not None and key in self.people.persons else None)

    def selected_keys(self) -> list[str]:
        return [self.grid.item(i).data(RowRole).key for i in range(self.grid.count())
                if self.grid.item(i).isSelected()]

    def selected_persons(self) -> list[str]:
        return self.selected_keys()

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

    # -- shared commands -------------------------------------------------------------------------

    def _say(self, message: str) -> None:
        self.last_report = message
        self.report.setText(message)

    def _confirm(self, title: str, text: str) -> bool:
        confirm = getattr(self.window_, "_confirm", None)
        return bool(confirm(title, text)) if confirm is not None else False

    def show_all_faces(self) -> None:
        """Space / double-click: all faces of the tile, large, in a window of their own."""
        if self.faces_window is not None:  # Space again closes it (it does not open another one)
            self.faces_window.accept()
            self.faces_window = None
            return
        key = self.current_key()
        if key is None:
            return
        self.faces_window = FacesWindow(self, key, self.label(key))
        registry = getattr(self.window_, "registry", None)
        if registry is not None:
            registry.attach(self.faces_window)
        try:
            if getattr(self.window_, "_faces_window_no_exec", False):  # tests drive it without a loop
                self.faces_window.show()
                return
            self.faces_window.exec()
        finally:
            if not getattr(self.window_, "_faces_window_no_exec", False):
                self.faces_window = None

    def move_faces(self) -> None:
        """A: the selected faces (faces window, else the faces below the tiles) are another person."""
        view = self.faces_window.view if self.faces_window is not None else self.strip
        faces = view.selected_faces()
        if not faces:
            self._say("Select the faces that belong to someone else first (Shift / ⌘ / Ctrl + click)")
            return
        name = self.name_prompt("")
        if not name:
            return
        elsewhere = [f for f in faces if f.folder != self.people.folder]
        if elsewhere and not self._confirm(
                "Move faces of other folders?",
                f"{len(elsewhere)} of these faces are in other folders. Moving them to {name} cannot be undone "
                "(faces of the open folder can)."):
            return
        current = self.current_key()
        self._anchor = self.order.index(current) + 1 if current is not None and current in self.order else None
        try:
            self._say(self.people.move_faces_to(faces, name))
        except ValueError as exc:
            self._say(str(exc))
        self.rebuild()

    def merge_keys(self, keys: list[str], into: str) -> None:
        """Tiles dragged onto a tile, or the selection (M)."""
        if self.scope == LIBRARY:
            self._merge_library(into, [k for k in keys if k != into])
            return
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
        if self.scope == LIBRARY:
            self.rename_current()
            return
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

    # -- this folder (context S) ---------------------------------------------------------------

    def similar_first(self) -> None:
        """S: the current tile first, then all others from most to least alike."""
        key = self.current_key()
        if key is None:
            return
        tiles = self.tiles()
        others = [k for k in tiles if k != key and self._vectors(k)]
        if not others or not self._vectors(key):
            return
        ref = self._centres([key])[0]
        sims = {k: float(c @ ref) for k, c in zip(others, self._centres(others), strict=True)}
        ranked = sorted(others, key=lambda k: (-sims[k], others.index(k)))
        rest = [k for k in self.order if k not in ranked and k != key]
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
        if self.scope == FOLDER:
            self.rebuild()

    def ignore_current(self) -> None:
        if self.scope == LIBRARY:
            self.delete_current()
            return
        current = self.current_key()
        keys = self.selected_keys() or ([current] if current else [])
        messages = [self.people.ignore(k) for k in keys if self.faces_of(k)]
        if messages:
            self._say(messages[0] if len(messages) == 1 else f"Faces of {len(messages)} tiles forgotten / ignored")
        self.rebuild()

    # -- all folders (context B) -----------------------------------------------------------------

    def rename_current(self) -> None:
        pid = self.current_person()
        if pid is None:
            return
        current = self.label(pid)
        name = self.name_prompt("" if fz.is_auto_name(current) else current)
        if not name:
            return
        store = self.people.store
        existing = self.people.sync(lambda: store.person_by_name(name))
        if existing is not None and existing.id != pid:
            self._merge_library(existing.id, [pid])
            return
        person = next((p for p in self.people.sync(store.persons) if p.id == pid), None)
        if person is not None:
            # Undoable when the person is in the open folder's history; otherwise saved directly.
            if not self.people.apply(fz.rename_person(person, name)):
                self.people.sync(lambda: store.save_persons([type(person)(pid, name)]))
                self.people.persons[pid] = type(person)(pid, name)
            self.people.sync(lambda: None)
            self._say(f"Renamed to {name}")
        self.rebuild()

    def _merge_library(self, keep: str, others: list[str]) -> None:
        others = [o for o in others if o != keep]
        if not others:
            return
        names = ", ".join(self.label(p) for p in others)
        if not self._confirm("Merge persons?", f"{names} will be merged into {self.label(keep)} in all "
                             "folders. This cannot be undone (faces can be moved back with A)."):
            return
        store = self.people.store
        examples = self.people.sync(store.examples)
        pool: list[ExampleFace] = [e for pid in (keep, *others) for e in examples.get(pid, [])]
        unique = list({e.vector: e for e in pool}.values())
        chosen = [ExampleFace(keep, e.vector, e.year, e.source) for e in fz.stored_examples(unique)]
        moved = 0
        for other in others:
            moved += self.people.sync(partial(store.merge_person, keep, other, chosen))
        self.people.reload_library()
        self._say(f"Merged into {self.label(keep)} ({moved} faces)")
        self.rebuild()

    def delete_current(self) -> None:
        pid = self.current_person()
        if pid is None or self.scope != LIBRARY:
            return
        store = self.people.store
        folders = self.people.sync(lambda: store.person_folders(pid))
        faces = self.people.sync(store.face_counts).get(pid, 0)
        name = self.label(pid)
        if not self._confirm(f"Delete {name}?",
                             f"{name}, the face data that identifies them ({faces} faces in {len(folders)} "
                             "folders) and their example faces are removed from this computer. The photos "
                             "are not touched. This cannot be undone."):
            return
        counts = self.people.sync(lambda: store.delete_person(pid))
        self.people.drop_person(pid)
        self._say(f"{name} deleted ({counts['faces']} faces in {counts['folders']} folders removed)")
        self.rebuild()

    def clear_all(self) -> None:
        if not self._confirm("Clear all people data?",
                             "All persons, all faces of all folders and all example faces are removed from "
                             "this computer. The photos are not touched. This cannot be undone."):
            return
        store = self.people.store
        counts = self.people.sync(store.clear_all)
        self.people.clear_everything()
        self._say(f"{counts['persons']} persons and {counts['faces']} faces removed")
        self.rebuild()

    def show_data(self) -> None:
        """Everything stored about the selected person (not the photos they are in)."""
        pid = self.current_person()
        if pid is None:
            return
        from laica.ui.person_data import PersonDataDialog, person_report

        store = self.people.store
        text = person_report(self.people.sync(lambda: store.person_record(pid)))
        self.last_data = text
        if getattr(self.window_, "_confirm_override", None) is not None:  # tests: no modal dialog
            return
        PersonDataDialog(self, self.label(pid), text).exec()

    def open_current_folder(self) -> None:
        item = self.folders.currentItem()
        pid = self.current_person()
        if item is None or pid is None or self.scope != LIBRARY:
            return
        self.open_folder = (item.data(FolderRole), pid)
        self.accept()

    # -- menu ------------------------------------------------------------------------------------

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
        if self.scope == FOLDER:
            add(menu, "board.merge", n > 1, f"Merge {n} into one person" if n > 1 else None, self.merge_selected)
            add(menu, "board.name", True, None, self.name_current)
            add(menu, "board.similar", True, None, self.similar_first)
            menu.addSeparator()
            add(menu, "board.ignore", True, None, self.ignore_current)
        else:
            add(menu, "library.rename", True, None, self.rename_current)
            add(menu, "library.merge", n > 1, f"Merge {n} persons" if n > 1 else None, self.merge_selected)
            add(menu, "library.data", True, None, self.show_data)
            menu.addSeparator()
            add(menu, "library.delete", True, None, self.delete_current)
        menu.addSeparator()
        add(menu, "people.all_faces", True, None, self.show_all_faces)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(self.grid.viewport().mapToGlobal(pos))


PeopleBoardDialog = PeopleWindow  # the former name ("Sort people")
