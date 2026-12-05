"""Export overview and summary (feature 003 US4, contracts/export-layout.md).

The overview lists every sub-folder that will be created or added to, with its final name, photo
count and size; warns about unmarked photos; explains what happens; and moves nothing until the
user ticks "Move N photos (X) out of <folder>" and presses Move. The confirmation is created for
the plan shown at that moment. Afterwards the same dialog shows the summary.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from laica.core.export import (
    SINGLES,
    ExportConfirmation,
    ExportPlan,
    ExportResult,
    ExportTargetError,
    PhotoStatus,
    check_target,
    execute,
    plan_export,
)
from laica.core.grouping import Grouping
from laica.core.models import FolderSession, Stack
from laica.platform import reveal
from laica.ui import theme
from laica.ui.finalize_dialog import human_size
from laica.ui.qt_util import GuiBridge, run_in_thread
from laica.ui.shortcuts import IS_MAC

E = "E"
GroupIdsRole = Qt.ItemDataRole.UserRole + 1

HOW_IT_WORKS = (
    "Kept photos are moved — with their RAW, JPG and sidecar files — into one folder per group of "
    "two or more photos; photos that are alone in their group go into “Singles”. Rejected and "
    "unmarked photos stay where they are. Nothing is ever overwritten: a name that is already "
    "taken gets “ (2)”. Moves to another drive are copied, checked and only then removed from "
    "the source."
)


class ExportDialog(QDialog):
    shortcut_context = E

    def __init__(
        self,
        parent: QWidget,
        session: FolderSession,
        grouping: Callable[[], Grouping],
        bridge: GuiBridge,
        target: Path,
        *,
        rename_group: Callable[[str, str], None],
        show_unmarked: Callable[[], None],
        on_exported: Callable[[ExportPlan, ExportResult], None],
        stacks: Callable[[], Sequence[Stack]] = lambda: (),
    ) -> None:
        super().__init__(parent)
        self.stacks = stacks  # feature 004: stacks get their own sub-folders
        self.session = session
        self.grouping = grouping
        self.bridge = bridge
        self.target = target
        self._rename_group = rename_group
        self._show_unmarked = show_unmarked
        self._on_exported = on_exported
        self.plan: ExportPlan | None = None
        self.problems: list[str] = []
        self.export_result: ExportResult | None = None  # (not ``result``: that is QDialog.result())
        self.phase = "overview"  # → "running" → "done"
        self._cancel = threading.Event()
        self._rebuilding = False
        self.setWindowTitle("Export kept photos")
        self.setModal(True)
        self.resize(760, 600)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        title = QLabel("Export kept photos by group")
        title.setStyleSheet("font-size: 17px; font-weight: 600;")
        lay.addWidget(title)

        row = QHBoxLayout()
        row.addWidget(QLabel("Export folder"))
        self.target_edit = QLineEdit(str(target))
        self.target_edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # keys go to the folder list first
        self.target_edit.editingFinished.connect(lambda: self.set_target(Path(self.target_edit.text()).expanduser()))
        row.addWidget(self.target_edit, 1)
        self.choose_button = QPushButton("Choose…")
        self.choose_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.choose_button.clicked.connect(self.choose_target)
        row.addWidget(self.choose_button)
        lay.addLayout(row)
        self.problem_label = QLabel()
        self.problem_label.setWordWrap(True)
        self.problem_label.setStyleSheet(f"color: {theme.REJECT};")
        lay.addWidget(self.problem_label)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Folder", "Photos", "Size", "Note"])
        self.tree.setRootIsDecorated(False)
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                  | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.tree.itemChanged.connect(self._on_item_changed)
        lay.addWidget(self.tree, 1)

        warn = QHBoxLayout()
        self.unmarked_label = QLabel()
        self.unmarked_label.setWordWrap(True)
        self.unmarked_label.setStyleSheet(f"color: {theme.STAR};")
        warn.addWidget(self.unmarked_label, 1)
        mod = "⌘" if IS_MAC else "Ctrl+"
        self.show_unmarked_button = QPushButton(f"Show unmarked photos  {mod}U")
        self.show_unmarked_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.show_unmarked_button.clicked.connect(self.show_unmarked)
        warn.addWidget(self.show_unmarked_button)
        lay.addLayout(warn)

        how = QLabel(HOW_IT_WORKS + "  F2 renames the selected folder (and its group).")
        how.setObjectName("dim")
        how.setWordWrap(True)
        lay.addWidget(how)

        self.confirm_box = QCheckBox()
        self.confirm_box.toggled.connect(lambda _on: self._update_buttons())
        lay.addWidget(self.confirm_box)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        lay.addWidget(self.progress)
        self.summary_label = QLabel()
        self.summary_label.setWordWrap(True)
        self.summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.summary_label.hide()
        lay.addWidget(self.summary_label)

        buttons = QHBoxLayout()
        self.reveal_button = QPushButton(reveal.reveal_label())
        self.reveal_button.clicked.connect(self.reveal_target)
        self.reveal_button.hide()
        buttons.addWidget(self.reveal_button)
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Cancel  Esc")
        self.cancel_button.clicked.connect(self.cancel)
        self.move_button = QPushButton(f"Move  {mod}Enter")
        self.move_button.setObjectName("danger")
        self.move_button.clicked.connect(self.move_photos)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.accept)
        self.close_button.hide()
        for b in (self.cancel_button, self.move_button, self.close_button):
            b.setAutoDefault(False)
            buttons.addWidget(b)
        lay.addLayout(buttons)
        self.replan()
        self.tree.setFocus()

    # -- plan ------------------------------------------------------------------------------

    def set_target(self, target: Path) -> None:
        if self.phase != "overview":
            return
        self.target = target
        if self.target_edit.text() != str(target):
            self.target_edit.setText(str(target))
        self.replan()

    def choose_target(self) -> None:
        start = str(self.target if self.target.exists() else self.target.parent)
        folder = QFileDialog.getExistingDirectory(self, "Export folder", start)
        if folder:
            self.set_target(Path(folder))

    def replan(self) -> None:
        """Plan again (target or names changed); the confirmation tick is cleared."""
        try:
            self.plan = plan_export(self.session, self.grouping(), self.target, stacks=self.stacks())
            self.problems = check_target(self.session.folder_path, self.target, self.plan.total_bytes)
        except ExportTargetError as exc:
            self.plan = None
            self.problems = [str(exc)[0].upper() + str(exc)[1:] + "."]
        self.confirm_box.setChecked(False)
        self._rebuild()

    def _rebuild(self) -> None:
        self._rebuilding = True
        self.tree.clear()
        plan = self.plan
        if plan is not None:
            for folder in plan.folders:
                notes = []
                if folder.exists:
                    notes.append("adds to existing folder")
                if folder.renamed:
                    notes.append("renamed: name already used")
                node = QTreeWidgetItem([folder.name, str(len(folder.entries)), human_size(folder.size_bytes),
                                        ", ".join(notes)])
                node.setData(0, GroupIdsRole, list(folder.group_ids))
                flags = node.flags()
                if folder.name != SINGLES and folder.group_ids:
                    flags |= Qt.ItemFlag.ItemIsEditable
                node.setFlags(flags)
                node.setToolTip(0, "\n".join(e.display_name for e in folder.entries))
                self.tree.addTopLevelItem(node)
                for sub, n, size in folder.stack_folders:  # feature 004: a sub-folder per stack
                    child = QTreeWidgetItem([sub, str(n), human_size(size), "stack"])
                    child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    node.addChild(child)
                node.setExpanded(True)
            if (first := self.tree.topLevelItem(0)) is not None:
                self.tree.setCurrentItem(first)
        self._rebuilding = False
        self.problem_label.setText("\n".join(self.problems))
        self.problem_label.setVisible(bool(self.problems))
        unmarked = plan.unmarked_count if plan is not None else 0
        if unmarked:
            s = "s are" if unmarked != 1 else " is"
            self.unmarked_label.setText(f"{unmarked} photo{s} still unmarked and will stay in the source folder.")
        self.unmarked_label.setVisible(bool(unmarked))
        self.show_unmarked_button.setVisible(bool(unmarked))
        n = plan.photo_count if plan is not None else 0
        size_text = human_size(plan.total_bytes) if plan is not None else "0 B"
        self.confirm_box.setText(f"Move {n} photo{'s' if n != 1 else ''} ({size_text}) out of “{self.session.folder_path.name}”"
                                 if n else "No photo is marked Keep: nothing to export")
        self.confirm_box.setEnabled(bool(n) and not self.problems)
        self._update_buttons()

    def can_move(self) -> bool:
        return (self.phase == "overview" and self.plan is not None and self.plan.photo_count > 0
                and not self.problems and self.confirm_box.isChecked())

    def _update_buttons(self) -> None:
        self.move_button.setEnabled(self.can_move())

    # -- rename (F2) -----------------------------------------------------------------------

    def rename_current(self) -> None:
        item = self.tree.currentItem()
        if self.phase == "overview" and item is not None and item.flags() & Qt.ItemFlag.ItemIsEditable:
            self.tree.editItem(item, 0)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._rebuilding or column != 0:
            return
        ids = item.data(0, GroupIdsRole) or []
        name = item.text(0).strip()
        if ids and name:
            self._rename_group(str(ids[0]), name)
        QTimer.singleShot(0, self.replan)  # not while the tree is still handling this item

    # -- actions ---------------------------------------------------------------------------

    def show_unmarked(self) -> None:
        if self.phase != "overview" or self.plan is None or not self.plan.unmarked_count:
            return
        self.reject()
        self._show_unmarked()

    def move_photos(self) -> None:
        """Move the photos of the plan shown now (the confirmation is bound to it)."""
        if not self.can_move():
            return
        plan = self.plan
        assert plan is not None
        confirmation = ExportConfirmation.from_user(plan)
        self.phase = "running"
        for w in (self.tree, self.target_edit, self.choose_button, self.confirm_box, self.show_unmarked_button):
            w.setEnabled(False)
        self.move_button.setEnabled(False)
        self.progress.setRange(0, plan.photo_count)
        self.progress.setValue(0)
        self.progress.show()
        bridge, cancel = self.bridge, self._cancel

        def progress(done: int, _total: int) -> None:
            bridge.post(lambda _: self.progress.setValue(done))

        run_in_thread(bridge, lambda: execute(plan, confirmation, progress, cancel.is_set),
                      lambda res: self._on_done(plan, res))

    def cancel(self) -> None:
        if self.phase == "running":
            self._cancel.set()
            self.cancel_button.setEnabled(False)
            self.cancel_button.setText("Stopping after this photo…")
            return
        if self.phase == "done":
            self.accept()
            return
        self.reject()

    def _on_done(self, plan: ExportPlan, result: object) -> None:
        self.phase = "done"
        self.progress.hide()
        if isinstance(result, Exception):
            self.export_result = ExportResult()
            self.summary_label.setText(f"The export stopped with an error: {result}\n\nPhotos that were "
                                       "already moved are in the export folder.")
        else:
            assert isinstance(result, ExportResult)
            self.export_result = result
            self._on_exported(plan, result)
            self.summary_label.setText(self.summary_text(plan, result))
        self.summary_label.show()
        self.tree.hide()
        self.unmarked_label.hide()
        self.confirm_box.hide()
        self.move_button.hide()
        self.cancel_button.hide()
        self.close_button.show()
        self.close_button.setDefault(True)
        self.reveal_button.setVisible(plan.target.exists())

    @staticmethod
    def summary_text(plan: ExportPlan, result: ExportResult) -> str:
        moved = result.by_status(PhotoStatus.MOVED)
        lines = [f"Moved {len(moved)} photo{'s' if len(moved) != 1 else ''} into {plan.target}:"]
        for folder in plan.folders:
            n = sum(1 for p in moved if p.folder == folder.name)
            if n:
                lines.append(f"    {folder.name}: {n}")
        skipped = result.by_status(PhotoStatus.SKIPPED_CHANGED)
        failed = result.by_status(PhotoStatus.FAILED)
        if result.cancelled:
            lines.append("\nCancelled: the remaining photos stay in the source folder.")
        if skipped:
            lines.append(f"\n{len(skipped)} skipped because they changed since the overview: "
                         + ", ".join(p.item_key for p in skipped[:8]) + ("…" if len(skipped) > 8 else ""))
        if failed:
            lines.append(f"\n{len(failed)} could not be moved and stay in the source folder:")
            lines.extend(f"    {p.item_key}: {p.reason}" for p in failed[:8])
        lines.append("\nUndo cannot move files back. To bring photos back, move them in the file manager.")
        return "\n".join(lines)

    def reveal_target(self) -> None:
        if self.plan is not None:
            reveal.reveal(self.plan.target)

    def reject(self) -> None:
        if self.phase == "running":
            return  # Esc while moving: use Cancel, which stops between photos
        super().reject()
