"""The Finish overview (feature 009, contracts/finish-overview.md).

One overview for the end of culling: the kept photos are exported, the rejected ones moved to the
Trash, the unmarked ones stay. Nothing moves until the user ticks the confirmation box and presses
Finish; the confirmation is created for the plan shown at that moment (constitution III). The
same dialog then shows the progress and the summary.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from laica.core.export import ExportTargetError, PhotoStatus, Renderer, check_target
from laica.core.finish import (
    FinishConfirmation,
    FinishPlan,
    FinishResult,
    FinishScope,
    UndecidedPhotosError,
    execute,
    plan_finish,
)
from laica.core.grouping import Grouping
from laica.core.history import DecisionHistory
from laica.core.models import FolderSession, Mark, Stack
from laica.platform import reveal
from laica.ui import theme
from laica.ui.export_panel import ExportPanel
from laica.ui.qt_util import GuiBridge, run_in_thread
from laica.ui.removal_panel import RemovalPanel, human_size, trash_word
from laica.ui.shortcuts import IS_MAC

F = "F"


def _photos(n: int) -> str:
    return f"{n} photo{'s' if n != 1 else ''}"


class FinishDialog(QDialog):
    shortcut_context = F

    def __init__(
        self,
        parent: QWidget,
        session: FolderSession,
        history: DecisionHistory,
        grouping: Callable[[], Grouping],
        bridge: GuiBridge,
        target: Path,
        *,
        scope: FinishScope,
        title: str = "Finish",
        trash_factory: Callable[[], object],
        thumbnail: Callable[[str], QImage | None] = lambda _k: None,
        stack_label: Callable[[str], str | None] = lambda _k: None,
        stacks: Callable[[], Sequence[Stack]] = lambda: (),
        rename_group: Callable[[str, str], None] = lambda _g, _n: None,
        on_finished: Callable[[FinishPlan, FinishResult], None] = lambda _p, _r: None,
        export_on: bool = True,
        trash_on: bool = True,
        prefix: bool = True,
        open_suggestions: int = 0,
        remember: Callable[[str, bool], None] = lambda _k, _v: None,
        flat: bool = False,
        render: Renderer | None = None,
    ) -> None:
        super().__init__(parent)
        self.crop_renderer = render  # feature 017: writes the cropped JPEGs (in a worker process)
        self.session = session
        self.history = history
        self.grouping = grouping
        self.bridge = bridge
        self.scope = scope
        self.trash_factory = trash_factory
        self.stacks = stacks
        self._on_finished = on_finished
        self._remember = remember
        self.open_suggestions = open_suggestions  # feature 006: not rejected, not removed
        self.review_requested = False
        self.show_unmarked_requested = False
        self.plan: FinishPlan | None = None
        self.problems: list[str] = []
        self.undecided = 0  # group scope: photos taken out of the Trash part in this overview
        self.finish_result: FinishResult | None = None
        self.phase = "overview"  # → "running" → "done"
        self._cancel = threading.Event()
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(820, 760)
        mod = "⌘" if IS_MAC else "Ctrl+"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(8)
        heading = QLabel(title)
        heading.setStyleSheet("font-size: 17px; font-weight: 600;")
        lay.addWidget(heading)
        self.suggestions = QLabel()
        self.suggestions.setWordWrap(True)
        self.suggestions.setStyleSheet(f"color: {theme.SUGGEST};")
        n = open_suggestions
        self.suggestions.setText(f"{n} suggestion{'s' if n != 1 else ''} to remove not decided yet — they stay "
                                 "on disk. Press R to review them first." if n else "")
        self.suggestions.setVisible(bool(n))
        lay.addWidget(self.suggestions)

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        export_box = QWidget()
        ex = QVBoxLayout(export_box)
        ex.setContentsMargins(0, 0, 0, 0)
        self.export_switch = QCheckBox("Export kept photos  (Alt+E)")
        self.export_switch.setStyleSheet("font-weight: 600;")
        self.export_switch.setChecked(export_on)
        self.export_switch.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.export_switch.toggled.connect(lambda on: self._switched("finish.export_on", on))
        ex.addWidget(self.export_switch)
        self.export_panel = ExportPanel(target, rename_group, prefix, flat)
        self.export_panel.changed.connect(self._export_changed)
        ex.addWidget(self.export_panel, 1)
        self.splitter.addWidget(export_box)

        trash_box = QWidget()
        tr = QVBoxLayout(trash_box)
        tr.setContentsMargins(0, 0, 0, 0)
        self.trash_switch = QCheckBox(f"Move rejected photos to the {trash_word()}  (Alt+T)")
        self.trash_switch.setStyleSheet("font-weight: 600;")
        self.trash_switch.setChecked(trash_on)
        self.trash_switch.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.trash_switch.toggled.connect(lambda on: self._switched("finish.trash_on", on))
        tr.addWidget(self.trash_switch)
        self.removal_panel = RemovalPanel(session, history, thumbnail, stack_label)
        self.removal_panel.changed.connect(self.replan)
        tr.addWidget(self.removal_panel, 1)
        self.splitter.addWidget(trash_box)
        lay.addWidget(self.splitter, 1)

        stay = QHBoxLayout()
        self.stay_label = QLabel()
        self.stay_label.setWordWrap(True)
        self.stay_label.setStyleSheet(f"color: {theme.STAR};")
        stay.addWidget(self.stay_label, 1)
        self.show_unmarked_button = QPushButton(f"Show unmarked photos  {mod}U")
        self.show_unmarked_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.show_unmarked_button.clicked.connect(self.show_unmarked)
        stay.addWidget(self.show_unmarked_button)
        lay.addLayout(stay)

        self.confirm_box = QCheckBox()
        self.confirm_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.confirm_box.toggled.connect(lambda _on: self._update_buttons())
        lay.addWidget(self.confirm_box)
        note = QLabel("A finish cannot be undone: files that were moved stay where they are.")
        note.setObjectName("dim")
        lay.addWidget(note)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        lay.addWidget(self.progress)
        self.summary_label = QLabel()
        self.summary_label.setWordWrap(True)
        self.summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.summary_label.hide()
        lay.addWidget(self.summary_label, 1)

        buttons = QHBoxLayout()
        self.reveal_button = QPushButton(reveal.reveal_label())
        self.reveal_button.clicked.connect(self.reveal_target)
        self.reveal_button.hide()
        buttons.addWidget(self.reveal_button)
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Cancel  Esc")
        self.cancel_button.clicked.connect(self.cancel)
        self.finish_button = QPushButton(f"Finish  {mod}Enter")
        self.finish_button.setObjectName("danger")
        self.finish_button.clicked.connect(self.confirm)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.accept)
        self.close_button.hide()
        for b in (self.cancel_button, self.finish_button, self.close_button):
            b.setAutoDefault(False)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            buttons.addWidget(b)
        lay.addLayout(buttons)

        self._prev_on_change = history.on_change
        history.on_change = self._on_history_change
        self.replan()
        self.focus_part("trash")

    # -- plan ------------------------------------------------------------------------------

    @property
    def target(self) -> Path:
        return self.export_panel.target

    def set_target(self, target: Path) -> None:
        self.export_panel.set_target(target)

    def _switched(self, key: str, on: bool) -> None:
        self._remember(key, on)
        self.replan()

    def _export_changed(self) -> None:
        self._remember("finish.prefix", self.export_panel.prefix)
        self._remember("finish.flat", self.export_panel.flat)
        self.replan()

    def replan(self) -> None:
        """Plan again (a switch, tick, rename or the target changed); the confirmation is cleared."""
        if self.phase != "overview":
            return
        export_on = self.export_switch.isChecked()
        trash_on = self.trash_switch.isChecked()
        self.problems = []
        self.undecided = 0
        scope = self.scope

        def make(sc: FinishScope, target: Path | None, export: bool) -> FinishPlan:
            return plan_finish(self.session, self.grouping(), sc, target, export_on=export, trash_on=trash_on,
                               prefix=self.export_panel.prefix, unticked=frozenset(self.removal_panel.unticked),
                               stacks=self.stacks(), flat=self.export_panel.flat)

        try:
            plan = make(scope, self.target, export_on)
        except UndecidedPhotosError as exc:
            # A photo of the group was taken out here: show the rest, but the group cannot finish.
            self.undecided = exc.count
            plan = make(FinishScope(None, scope.keys), self.target, export_on)
        except ExportTargetError as exc:
            self.problems = [str(exc)[0].upper() + str(exc)[1:] + "."]
            plan = make(FinishScope(None, scope.keys), None, False)
        if plan.export is not None:
            self.problems = check_target(self.session.folder_path, self.target, plan.export.total_bytes,
                                         plan.export.extra_bytes)
        self.plan = plan
        self.export_panel.setEnabled(export_on)
        self.export_panel.show_plan(plan.export, self.problems)
        rejected = [it for it in self.session.items
                    if it.base_key in scope.keys and not it.missing and it.mark is Mark.REJECT]
        self.removal_panel.setEnabled(trash_on)
        self.removal_panel.show_plan(plan.removal, rejected if trash_on else [])
        if not trash_on:
            self.removal_panel.summary.setText(f"Switched off: rejected photos stay in the shoot folder "
                                               f"({_photos(len(rejected))}).")
        self._update_texts()

    def _update_texts(self) -> None:
        plan = self.plan
        assert plan is not None
        if not self.export_switch.isChecked():
            self.export_panel.problem_label.setText("Switched off: kept photos stay in the shoot folder.")
            self.export_panel.problem_label.setVisible(True)
        elif plan.export is None and not self.problems:
            self.export_panel.problem_label.setText("Nothing to export: no photo is kept.")
            self.export_panel.problem_label.setVisible(True)
        unmarked = len(plan.unmarked_keys)
        whole = self.scope.group_id is None
        if self.undecided:
            self.stay_label.setText(f"{_photos(self.undecided)} of this group {'is' if self.undecided == 1 else 'are'} "
                                    "now undecided: decide them first, or cancel.")
        else:
            self.stay_label.setText(f"{_photos(unmarked)} unmarked {'stays' if unmarked == 1 else 'stay'} "
                                    "in the shoot folder." if unmarked else "")
        self.stay_label.setVisible(bool(self.undecided) or (whole and bool(unmarked)))
        self.show_unmarked_button.setVisible(whole and bool(unmarked))
        parts = []
        if plan.export is not None:
            parts.append(f"move {_photos(plan.export.photo_count)} ({human_size(plan.export.total_bytes)}) "
                         f"to “{self.target.name}”")
        if plan.removal is not None:
            parts.append(f"{_photos(plan.removal.item_count)} ({human_size(plan.removal.total_bytes)}) "
                         f"to the {trash_word()}")
        if parts:
            text = " and ".join(parts)
            self.confirm_box.setText(text[0].upper() + text[1:])
        else:
            self.confirm_box.setText("Nothing to do")
        self.confirm_box.setChecked(False)
        self.confirm_box.setEnabled(self.can_plan_run())
        self._update_buttons()

    def can_plan_run(self) -> bool:
        return (self.phase == "overview" and self.plan is not None and not self.plan.is_empty
                and not self.undecided and not (self.export_switch.isChecked() and self.problems))

    def can_finish(self) -> bool:
        return self.can_plan_run() and self.confirm_box.isChecked()

    def _update_buttons(self) -> None:
        self.finish_button.setEnabled(self.can_finish())

    def _on_history_change(self, change: object) -> None:
        self._prev_on_change(change)  # type: ignore[arg-type]
        self.replan()

    # -- keys --------------------------------------------------------------------------------

    def focus_part(self, part: str) -> None:
        if part == "export" and self.export_panel.tree.topLevelItemCount():
            self.export_panel.tree.setFocus()
        elif self.removal_panel.tree.topLevelItemCount():
            self.removal_panel.tree.setFocus()
        elif self.export_panel.tree.topLevelItemCount():
            self.export_panel.tree.setFocus()
        else:
            self.setFocus()

    def toggle_export(self) -> None:
        if self.phase == "overview":
            self.export_switch.toggle()

    def toggle_trash(self) -> None:
        if self.phase == "overview":
            self.trash_switch.toggle()

    def toggle_flat(self) -> None:
        if self.phase == "overview":
            self.export_panel.toggle_flat()

    def toggle_prefix(self) -> None:
        if self.phase == "overview":
            self.export_panel.toggle_prefix()

    def choose_target(self) -> None:
        if self.phase == "overview":
            self.export_panel.choose_target()

    def rename_current(self) -> None:
        if self.phase == "overview":
            self.export_panel.rename_current()

    def toggle_current(self) -> None:
        if self.phase == "overview":
            self.removal_panel.toggle_current()

    def take_out_current(self) -> None:
        if self.phase == "overview":
            self.removal_panel.take_out_current()

    def review_suggestions(self) -> None:
        """R: close without changes and go to "Suggested to remove" (feature 006)."""
        if self.phase != "overview" or not self.open_suggestions:
            return
        self.review_requested = True
        self.reject()

    def show_unmarked(self) -> None:
        if self.phase != "overview" or self.plan is None or not self.plan.unmarked_keys:
            return
        self.show_unmarked_requested = True
        self.reject()

    # -- run ---------------------------------------------------------------------------------

    def confirm(self) -> None:
        """Run the plan shown now (the confirmation is bound to it)."""
        if not self.can_finish():
            return
        plan = self.plan
        assert plan is not None
        confirmation = FinishConfirmation.from_user(plan)
        trash = self.trash_factory()
        self.phase = "running"
        self.history.on_change = self._prev_on_change
        for w in (self.export_panel, self.removal_panel, self.export_switch, self.trash_switch, self.confirm_box,
                  self.show_unmarked_button):
            w.setEnabled(False)
        self.finish_button.setEnabled(False)
        total = (plan.export.photo_count if plan.export is not None else 0) + (
            plan.removal.file_count if plan.removal is not None else 0)
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(0)
        self.progress.show()
        bridge, cancel = self.bridge, self._cancel

        def progress(done: int, _total: int) -> None:
            bridge.post(lambda _: self.progress.setValue(done))

        def ask_permanent(paths: list[Path]) -> bool:  # worker thread → ask on the GUI thread
            done = threading.Event()
            answer: dict[str, bool] = {}
            bridge.post(lambda _: self._ask_permanent(paths, answer, done))
            done.wait()
            return answer.get("ok", False)

        run_in_thread(bridge, lambda: execute(plan, confirmation, trash,  # type: ignore[arg-type]
                                              on_trash_unavailable=ask_permanent, progress=progress,
                                              cancelled=cancel.is_set, render=self.crop_renderer),
                      lambda res: self._on_done(plan, res))

    def _ask_permanent(self, paths: list[Path], answer: dict[str, bool], done: threading.Event) -> None:
        try:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle(f"{trash_word()} not available")
            box.setText(f"The {trash_word()} is not available for {len(paths)} file{'s' if len(paths) != 1 else ''} "
                        "on this drive.\n\nDelete them permanently? This cannot be undone.")
            box.setDetailedText("\n".join(str(p) for p in paths))
            delete = box.addButton("Delete permanently", QMessageBox.ButtonRole.DestructiveRole)
            keep = box.addButton("Keep files", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(keep)
            box.setEscapeButton(keep)
            box.exec()
            answer["ok"] = box.clickedButton() is delete
        finally:
            done.set()

    def cancel(self) -> None:
        """Esc: cancel the overview; while running, stop between photos; when done, close."""
        if self.phase == "running":
            self._cancel.set()
            self.cancel_button.setEnabled(False)
            self.cancel_button.setText("Stopping after this photo…")
            return
        if self.phase == "done":
            self.accept()
            return
        self.reject()

    def _on_done(self, plan: FinishPlan, result: object) -> None:
        self.phase = "done"
        self.progress.hide()
        if isinstance(result, Exception):
            self.finish_result = FinishResult()
            self.summary_label.setText(f"Finishing stopped with an error: {result}\n\nPhotos that were already "
                                       "handled stay where they are now.")
        else:
            assert isinstance(result, FinishResult)
            self.finish_result = result
            self._on_finished(plan, result)
            self.summary_label.setText(self.summary_text(plan, result))
        self.summary_label.show()
        self.splitter.hide()
        self.stay_label.hide()
        self.show_unmarked_button.hide()
        self.confirm_box.hide()
        self.suggestions.hide()
        self.finish_button.hide()
        self.cancel_button.hide()
        self.close_button.show()
        self.close_button.setDefault(True)
        self.reveal_button.setVisible(plan.export is not None and plan.export.target.exists())

    @staticmethod
    def summary_text(plan: FinishPlan, result: FinishResult) -> str:
        lines: list[str] = []
        if plan.export is not None and result.export is not None:
            moved = result.export.by_status(PhotoStatus.MOVED)
            lines.append(f"Exported {_photos(len(moved))} into {plan.export.target}:")
            for folder in plan.export.folders:
                n = sum(1 for p in moved if p.folder == folder.name)
                if n:
                    lines.append(f"    {folder.name}: {n}")
            skipped = result.export.by_status(PhotoStatus.SKIPPED_CHANGED)
            failed = result.export.by_status(PhotoStatus.FAILED)
            if skipped:
                lines.append(f"{len(skipped)} skipped because they changed since the overview: "
                             + ", ".join(p.item_key for p in skipped[:8]) + ("…" if len(skipped) > 8 else ""))
            if failed:
                lines.append(f"{len(failed)} could not be moved and stay in the shoot folder:")
                lines.extend(f"    {p.item_key}: {p.reason}" for p in failed[:8])
        if result.cancelled:
            lines.append("Cancelled: the remaining photos stay in the shoot folder"
                         + (f"; nothing was moved to the {trash_word()}." if plan.removal is not None else "."))
        if plan.removal is not None and result.removal is not None:
            r = result.removal
            if r.trashed:
                lines.append(f"{len(r.trashed)} file{'s' if len(r.trashed) != 1 else ''} moved to the {trash_word()}.")
            if r.deleted_permanently:
                lines.append(f"{len(r.deleted_permanently)} deleted permanently.")
            if r.failed:
                lines.append(f"{len(r.failed)} could not be removed and stay on disk:")
                lines.extend(f"    {p.name}: {reason.value.replace('_', ' ')}" for p, reason in r.failed[:8])
        if plan.unmarked_keys:
            lines.append(f"{_photos(len(plan.unmarked_keys))} unmarked stayed in the shoot folder.")
        lines.append("\nUndo cannot move files back. To bring photos back, move them in the file manager "
                     f"or restore them from the {trash_word()}.")
        return "\n".join(lines)

    def reveal_target(self) -> None:
        if self.plan is not None and self.plan.export is not None:
            reveal.reveal(self.plan.export.target)

    def reject(self) -> None:
        if self.phase == "running":
            return  # Esc while running: Cancel stops between photos
        self.history.on_change = self._prev_on_change
        super().reject()

    def accept(self) -> None:
        self.history.on_change = self._prev_on_change
        super().accept()
