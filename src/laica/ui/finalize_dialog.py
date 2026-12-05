"""Finalize overview (US5): every file that will be removed, per-file ticks, totals, confirm.

Nothing is removed until the user confirms here; a confirmation is tied to the exact plan shown.
If the trash is unavailable, a second, explicit confirmation is required for permanent deletion.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from laica.core.finalize import RemovalConfirmation, execute, plan_removal
from laica.core.history import DecisionHistory, mark_change
from laica.core.models import FileRole, FolderSession, Item, Mark, RemovalPlan, RemovalResult
from laica.ui import theme
from laica.ui.qt_util import GuiBridge, run_in_thread
from laica.ui.shortcuts import IS_MAC

F = "F"
KeyRole = Qt.ItemDataRole.UserRole + 1
FileRoleData = Qt.ItemDataRole.UserRole + 2


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


class FinalizeDialog(QDialog):
    shortcut_context = F

    def __init__(
        self,
        parent: QWidget,
        session: FolderSession,
        history: DecisionHistory,
        trash_factory: Callable[[], object],
        thumbnail: Callable[[str], QImage | None],
        bridge: GuiBridge,
        stack_label: Callable[[str], str | None] = lambda _key: None,
        open_suggestions: int = 0,
    ) -> None:
        super().__init__(parent)
        self.open_suggestions = open_suggestions  # feature 006: not rejected, not removed (FR-017)
        self.review_requested = False
        self.stack_label = stack_label  # feature 004: "Exposure bracket · frame 2 of 5" per photo
        self.session = session
        self.history = history
        self.trash_factory = trash_factory
        self.thumbnail = thumbnail
        self.bridge = bridge
        self.unticked: set[str] = set()
        self.plan: RemovalPlan = plan_removal(session)
        self.removal_result: RemovalResult | None = None  # (not ``result``: that is QDialog.result())
        self.suppress_result_dialog = False  # tests / the window: no message box after removing
        self.finished_without_removal = False  # feature 008: "Finish culling" with nothing rejected
        self._executing = False
        self.setWindowTitle("Finalize")
        self.setModal(True)
        self.resize(760, 560)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        title = QLabel("Review files to remove")
        title.setStyleSheet("font-size: 17px; font-weight: 600;")
        lay.addWidget(title)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        self.unmarked = QLabel()
        self.unmarked.setObjectName("dim")
        lay.addWidget(self.unmarked)
        self.suggestions = QLabel()
        self.suggestions.setWordWrap(True)
        self.suggestions.setStyleSheet(f"color: {theme.SUGGEST};")
        n = open_suggestions
        self.suggestions.setText(
            f"{n} suggestion{'s' if n != 1 else ''} to remove not decided yet — they stay on disk. "
            "Press R to review them first." if n else "")
        self.suggestions.setVisible(bool(n))
        lay.addWidget(self.suggestions)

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

        hint = QLabel(
            "Space ticks or unticks a file (on a photo row: all its images) · U / Delete takes a photo out "
            "· unticked files stay on disk"
        )
        hint.setObjectName("dim")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        lay.addWidget(self.progress)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        mod = self._mod = "⌘" if IS_MAC else "Ctrl+"
        self.cancel_button = QPushButton("Cancel  Esc")
        self.cancel_button.clicked.connect(self.reject)
        self.confirm_button = QPushButton(f"Move to Trash  {mod}Enter")
        self.confirm_button.setObjectName("danger")
        self.confirm_button.clicked.connect(self.confirm)
        for b in (self.cancel_button, self.confirm_button):
            b.setAutoDefault(False)
            b.setDefault(False)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            buttons.addWidget(b)
        lay.addLayout(buttons)

        self._prev_on_change = history.on_change
        history.on_change = self._on_history_change
        self.rebuild()
        self.tree.setFocus()
        first = self.tree.topLevelItem(0)
        if first is not None:
            self.tree.setCurrentItem(first)

    def review_suggestions(self) -> None:
        """R: close without changes and go to "Suggested to remove" (feature 006)."""
        if not self.open_suggestions:
            return
        self.review_requested = True
        self.reject()

    # -- tree ----------------------------------------------------------------------------

    def _rejected_items(self) -> list[Item]:
        """Rejected photos in gallery order; frames of a stack stay together (feature 004)."""
        return [it for it in self.session.items if it.mark is Mark.REJECT]

    def rebuild(self) -> None:
        current = self.tree.currentItem()
        cur_key = (current.data(0, KeyRole), current.data(0, FileRoleData)) if current else None
        self.plan = plan_removal(self.session, frozenset(self.unticked))
        removing = {f.name for e in self.plan.entries for f in e.remove}
        self.tree.blockSignals(True)
        self.tree.clear()
        restore_item: QTreeWidgetItem | None = None
        for it in self._rejected_items():
            label = self.stack_label(it.base_key)
            top = QTreeWidgetItem([f"{it.display_name}  ·  {label}" if label else it.display_name, ""])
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
            size = sum(f.size_bytes for f in it.files if f.name in removing)
            top.setText(1, human_size(size))
            bold = QFont(top.font(0))
            bold.setBold(True)
            top.setFont(0, bold)
            for f in sorted(it.files, key=lambda f: (f.role is FileRole.SIDECAR, f.name.lower())):
                child = QTreeWidgetItem([f.name, human_size(f.size_bytes)])
                child.setData(0, KeyRole, it.base_key)
                child.setData(0, FileRoleData, f.name)
                flags = child.flags() | Qt.ItemFlag.ItemIsUserCheckable
                will_remove = f.name in removing
                shared_blocked = (f.role is FileRole.SIDECAR and f.name not in self.unticked and not will_remove)
                if shared_blocked:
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
        self._update_summary()

    def _update_summary(self) -> None:
        p = self.plan
        trash_word = "Recycle Bin" if self._is_windows() else "Trash"
        if not p.entries:
            self.summary.setText("<b>Nothing will be removed.</b> No photo is marked rejected.")
            self._set_confirm(f"Finish culling  {self._mod}Enter", danger=False)
            self.confirm_button.setEnabled(not self._executing)
        else:
            self._set_confirm(f"Move to Trash  {self._mod}Enter", danger=True)
            self.summary.setText(
                f"<b>{p.item_count} photo{'s' if p.item_count != 1 else ''} · {p.file_count} "
                f"file{'s' if p.file_count != 1 else ''} · {human_size(p.total_bytes)}</b> will be moved "
                f"to the {trash_word}. Kept and unmarked photos are not touched."
            )
            self.confirm_button.setEnabled(not self._executing)
        self.unmarked.setText(
            f"{p.unmarked_count} unmarked photo{'s' if p.unmarked_count != 1 else ''} will stay in place."
        )

    def _set_confirm(self, text: str, danger: bool) -> None:
        """The confirm button: red "Move to Trash", or a plain "Finish culling" (feature 008)."""
        name = "danger" if danger else ""
        self.confirm_button.setText(text)
        if self.confirm_button.objectName() != name:
            self.confirm_button.setObjectName(name)
            style = self.confirm_button.style()
            style.unpolish(self.confirm_button)
            style.polish(self.confirm_button)

    @staticmethod
    def _is_windows() -> bool:
        import sys

        return sys.platform == "win32"

    def _item_of(self, key: str) -> Item | None:
        for it in self.session.items:
            if it.base_key == key:
                return it
        return None

    def _on_item_changed(self, node: QTreeWidgetItem, column: int) -> None:
        if column != 0 or self._executing:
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
        self.rebuild()

    def _set_item_ticked(self, key: str, ticked: bool) -> None:
        it = self._item_of(key)
        if it is None:
            return
        if ticked:
            for f in it.files:
                self.unticked.discard(f.name)
            self.rebuild()
        else:
            self.take_out(key)

    def toggle_current(self) -> None:
        node = self.tree.currentItem()
        if node is None or self._executing:
            return
        if not node.flags() & Qt.ItemFlag.ItemIsEnabled:
            return
        key = node.data(0, KeyRole)
        name = node.data(0, FileRoleData)
        if name is None:
            fully = node.checkState(0) == Qt.CheckState.Checked
            self._set_item_ticked(key, not fully)
        else:
            self._set_file_ticked(key, name, node.checkState(0) != Qt.CheckState.Checked)

    def take_out_current(self) -> None:
        node = self.tree.currentItem()
        if node is not None and not self._executing:
            self.take_out(node.data(0, KeyRole))

    def take_out(self, key: str) -> None:
        """Mark the photo unmarked (undoable) and drop its ticks."""
        it = self._item_of(key)
        if it is None:
            return
        for f in it.files:
            self.unticked.discard(f.name)
        self.history.apply(mark_change(self.session, [key], Mark.NONE))  # rebuild via on_change

    def _on_history_change(self, change: object) -> None:
        self._prev_on_change(change)  # type: ignore[arg-type]
        if not self._executing:
            self.rebuild()

    # -- confirm / execute ---------------------------------------------------------------

    def confirm(self) -> None:
        if self._executing:
            return
        if not self.plan.entries:
            # Feature 008: nothing to remove — finish without touching any file (constitution III).
            self.finished_without_removal = True
            self.history.on_change = self._prev_on_change
            self.done(QDialog.DialogCode.Accepted)
            return
        plan = self.plan
        confirmation = RemovalConfirmation.from_user(plan)
        trash = self.trash_factory()
        self._executing = True
        self.progress.show()
        self.confirm_button.setEnabled(False)
        self.cancel_button.setEnabled(False)
        self.tree.setEnabled(False)

        def ask_permanent(paths: list[Path]) -> bool:  # worker thread → ask on the GUI thread
            done = threading.Event()
            answer: dict[str, bool] = {}
            self.bridge.post(lambda _: self._ask_permanent(paths, answer, done))
            done.wait()
            return answer.get("ok", False)

        run_in_thread(
            self.bridge,
            lambda: execute(plan, confirmation, trash, ask_permanent),  # type: ignore[arg-type]
            self._on_executed,
        )

    def _ask_permanent(self, paths: list[Path], answer: dict[str, bool], done: threading.Event) -> None:
        try:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("Trash not available")
            box.setText(
                f"The Trash is not available for {len(paths)} file{'s' if len(paths) != 1 else ''} "
                "on this drive.\n\nDelete them permanently? This cannot be undone."
            )
            box.setDetailedText("\n".join(str(p) for p in paths))
            delete = box.addButton("Delete permanently", QMessageBox.ButtonRole.DestructiveRole)
            keep = box.addButton("Keep files", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(keep)
            box.setEscapeButton(keep)
            box.exec()
            answer["ok"] = box.clickedButton() is delete
        finally:
            done.set()

    def _on_executed(self, result: object) -> None:
        self._executing = False
        self.progress.hide()
        self.history.on_change = self._prev_on_change
        if isinstance(result, Exception):
            QMessageBox.critical(self, "Finalize failed", f"Nothing more was removed.\n\n{result}")
            self.done(QDialog.DialogCode.Rejected)
            return
        assert isinstance(result, RemovalResult)
        self.removal_result = result
        self._show_result(result)
        self.done(QDialog.DialogCode.Accepted)

    def _show_result(self, result: RemovalResult) -> None:
        if getattr(self, "suppress_result_dialog", False):
            return
        lines = []
        if result.trashed:
            lines.append(f"{len(result.trashed)} file{'s' if len(result.trashed) != 1 else ''} moved to the Trash.")
        if result.deleted_permanently:
            lines.append(f"{len(result.deleted_permanently)} deleted permanently.")
        if not result.removed:
            lines.append("No file was removed.")
        box = QMessageBox(self)
        box.setWindowTitle("Finalize complete")
        if result.failed:
            box.setIcon(QMessageBox.Icon.Warning)
            lines.append(f"{len(result.failed)} could not be removed and stay on disk:")
            box.setDetailedText("\n".join(f"{p.name}: {r.value.replace('_', ' ')}" for p, r in result.failed))
            box.setInformativeText(
                "\n".join(f"• {p.name} — {r.value.replace('_', ' ')}" for p, r in result.failed[:8])
                + ("\n…" if len(result.failed) > 8 else "")
            )
        else:
            box.setIcon(QMessageBox.Icon.Information)
        box.setText("\n".join(lines))
        box.exec()

    def reject(self) -> None:
        if self._executing:
            return
        self.history.on_change = self._prev_on_change
        super().reject()
