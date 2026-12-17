"""The Trash part of the Finish overview (feature 009, from feature 001's finalize overview).

Lists every rejected photo in scope with all its files (all frames of affected stacks), per-file
ticks, take out, and totals. Unticked files stay on disk. It removes nothing itself: the Finish
dialog builds the plan from ``unticked`` and hands it to ``show_plan``.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QHeaderView,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from laica.core.folders import heading_name
from laica.core.history import DecisionHistory, mark_change
from laica.core.models import FileRole, FolderSession, Item, Mark, RemovalPlan
from laica.ui import theme

KeyRole = Qt.ItemDataRole.UserRole + 1
FileRoleData = Qt.ItemDataRole.UserRole + 2


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def trash_word() -> str:
    return "Recycle Bin" if sys.platform == "win32" else "Trash"


class RemovalPanel(QWidget):
    """Rejected photos and their files, with ticks."""

    changed = Signal()  # ticks changed: plan again

    def __init__(self, session: FolderSession, history: DecisionHistory,
                 thumbnail: Callable[[str], QImage | None],
                 stack_label: Callable[[str], str | None] = lambda _key: None) -> None:
        super().__init__()
        self.session = session
        self.history = history
        self.thumbnail = thumbnail
        self.stack_label = stack_label  # feature 004: "Exposure bracket · frame 2 of 5" per photo
        self.unticked: set[str] = set()
        self.plan: RemovalPlan | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Photo / file", "Size"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setIconSize(QSize(56, 56))
        self.tree.setUniformRowHeights(False)
        self.tree.setRootIsDecorated(True)
        self.tree.itemChanged.connect(self._on_item_changed)
        lay.addWidget(self.tree, 1)
        self.hint = QLabel("Space ticks or unticks a file (on a photo row: all its images) · U / Delete takes a "
                           "photo out · unticked files stay on disk")
        self.hint.setObjectName("dim")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)

    # -- tree ----------------------------------------------------------------------------

    def show_plan(self, plan: RemovalPlan | None, rejected: Sequence[Item]) -> None:
        """``rejected``: the rejected photos in scope, in gallery order (stack frames together)."""
        self.plan = plan
        current = self.tree.currentItem()
        cur_key = (current.data(0, KeyRole), current.data(0, FileRoleData)) if current else None
        removing = {f.name for e in plan.entries for f in e.remove} if plan is not None else set()
        self.tree.blockSignals(True)
        self.tree.clear()
        restore_item: QTreeWidgetItem | None = None
        for it in rejected:
            label = self.stack_label(it.base_key)
            title = f"{it.display_name}  ·  {label}" if label else it.display_name
            if it.subfolder:  # feature 012: which folder the photo is in (its files show the path)
                title += f"  —  in {heading_name(it.subfolder)}"
            top = QTreeWidgetItem([title, ""])
            top.setData(0, KeyRole, it.base_key)
            top.setFlags(top.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            img = self.thumbnail(it.base_key)
            if img is not None and not img.isNull():
                top.setIcon(0, QIcon(QPixmap.fromImage(img.scaled(
                    56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))))
            images = it.image_files
            ticked = [f for f in images if f.name not in self.unticked]
            state = (Qt.CheckState.Checked if len(ticked) == len(images)
                     else Qt.CheckState.PartiallyChecked if ticked else Qt.CheckState.Unchecked)
            top.setCheckState(0, state)
            top.setText(1, human_size(sum(f.size_bytes for f in it.files if f.name in removing)))
            bold = QFont(top.font(0))
            bold.setBold(True)
            top.setFont(0, bold)
            for f in sorted(it.files, key=lambda f: (f.role is FileRole.SIDECAR, f.name.lower())):
                child = QTreeWidgetItem([f.name, human_size(f.size_bytes)])
                child.setData(0, KeyRole, it.base_key)
                child.setData(0, FileRoleData, f.name)
                flags = child.flags() | Qt.ItemFlag.ItemIsUserCheckable
                will_remove = f.name in removing
                if f.role is FileRole.SIDECAR and f.name not in self.unticked and not will_remove:
                    flags &= ~Qt.ItemFlag.ItemIsEnabled
                    child.setToolTip(0, "Stays on disk because the image file it belongs to is kept")
                child.setFlags(flags)
                child.setCheckState(0, Qt.CheckState.Checked if will_remove else Qt.CheckState.Unchecked)
                if not will_remove:
                    child.setText(1, "kept")
                    child.setForeground(0, QBrush(QColor(theme.TEXT_DIM)))
                    child.setForeground(1, QBrush(QColor(theme.KEEP)))
                top.addChild(child)
                if cur_key == (it.base_key, f.name):
                    restore_item = child
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)  # only takes effect once the item is in the tree
            if cur_key == (it.base_key, None):
                restore_item = top
        self.tree.blockSignals(False)
        if restore_item is not None:
            self.tree.setCurrentItem(restore_item)
        elif (first := self.tree.topLevelItem(0)) is not None:
            self.tree.setCurrentItem(first)
        if plan is None or not plan.entries:
            self.summary.setText("Nothing to move to the " + trash_word() + ".")
        else:
            self.summary.setText(
                f"<b>{plan.item_count} photo{'s' if plan.item_count != 1 else ''} · {plan.file_count} "
                f"file{'s' if plan.file_count != 1 else ''} · {human_size(plan.total_bytes)}</b> will be moved "
                f"to the {trash_word()}.")
        self.tree.setVisible(bool(rejected))
        self.hint.setVisible(bool(rejected))

    # -- ticks ---------------------------------------------------------------------------

    def _item_of(self, key: str) -> Item | None:
        return next((it for it in self.session.items if it.base_key == key), None)

    def _on_item_changed(self, node: QTreeWidgetItem, column: int) -> None:
        if column != 0 or not self.isEnabled():
            return
        key = node.data(0, KeyRole)
        name = node.data(0, FileRoleData)
        checked = node.checkState(0) == Qt.CheckState.Checked
        if name is None:
            self._set_item_ticked(key, checked)
        else:
            self._set_file_ticked(key, name, checked)

    def _set_file_ticked(self, key: str, name: str, ticked: bool) -> None:
        if ticked:
            self.unticked.discard(name)
        else:
            self.unticked.add(name)
        it = self._item_of(key)
        if it is not None and all(f.name in self.unticked for f in it.image_files):
            self.take_out(key)  # FR-024: all image files unticked → taken out and unmarked
            return
        self.changed.emit()

    def _set_item_ticked(self, key: str, ticked: bool) -> None:
        it = self._item_of(key)
        if it is None:
            return
        if ticked:
            for f in it.files:
                self.unticked.discard(f.name)
            self.changed.emit()
        else:
            self.take_out(key)

    def toggle_current(self) -> None:
        node = self.tree.currentItem()
        if node is None or not self.isEnabled() or not node.flags() & Qt.ItemFlag.ItemIsEnabled:
            return
        key = node.data(0, KeyRole)
        name = node.data(0, FileRoleData)
        if name is None:
            self._set_item_ticked(key, node.checkState(0) != Qt.CheckState.Checked)
        else:
            self._set_file_ticked(key, name, node.checkState(0) != Qt.CheckState.Checked)

    def take_out_current(self) -> None:
        node = self.tree.currentItem()
        if node is not None and self.isEnabled():
            self.take_out(node.data(0, KeyRole))

    def take_out(self, key: str) -> None:
        """Mark the photo unmarked (undoable) and drop its ticks; the dialog plans again."""
        it = self._item_of(key)
        if it is None:
            return
        for f in it.files:
            self.unticked.discard(f.name)
        self.history.apply(mark_change(self.session, [key], Mark.NONE))
