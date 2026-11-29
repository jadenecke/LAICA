"""Main window: menus, gallery / large-view stack, banner slot, status bar."""

from __future__ import annotations

from PySide6.QtGui import QAction, QCloseEvent, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QMenu,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from laica.core.session_store import SessionStore
from laica.ui.shortcut_overlay import ShortcutOverlay
from laica.ui.shortcuts import ALL_CONTEXTS, ActionRegistry, G, L

GALLERY_PAGE, LOUPE_PAGE = 0, 1


class MainWindow(QMainWindow):
    def __init__(self, store: SessionStore, registry: ActionRegistry) -> None:
        super().__init__()
        self.store = store
        self.registry = registry
        self.registry.context_provider = self.active_contexts
        self.setWindowTitle("LAICA")
        self.resize(1280, 820)
        self.setAcceptDrops(True)

        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.banner_slot = QVBoxLayout()
        self.banner_slot.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.banner_slot)
        self.stack = QStackedWidget(central)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.empty_label = QLabel(
            "Open a folder to start culling  ·  Ctrl/⌘+O  ·  or drop a folder here", self.stack
        )
        self.empty_label.setObjectName("dim")
        self.empty_label.setStyleSheet("font-size: 15px;")
        from PySide6.QtCore import Qt

        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.empty_label)

        self.counts_label = QLabel("")
        self.filter_label = QLabel("")
        self.statusBar().addPermanentWidget(self.filter_label)
        self.statusBar().addPermanentWidget(self.counts_label)

        self.overlay = ShortcutOverlay(registry, central)
        self.registry.register(
            "help.shortcuts", "Show keyboard shortcuts", ["Question", "F1"], ALL_CONTEXTS,
            self.overlay.toggle, group="Help", global_=True,
        )
        if self.store.read_only:
            self.statusBar().showMessage(
                "The session database is from a newer LAICA version; changes will not be saved."
            )

        self.menus: dict[str, QMenu] = {}
        for name in ("&File", "&Edit", "&View", "&Cull", "&Help"):
            self.menus[name.replace("&", "")] = self.menuBar().addMenu(name)
        self.add_menu_action("Help", "help.shortcuts")

    # -- contexts ------------------------------------------------------------------------

    def active_contexts(self) -> list[str]:
        modal = QApplication.activeModalWidget()
        if modal is not None:
            ctx = getattr(modal, "shortcut_context", None)
            return [ctx] if ctx else []
        if self.overlay.isVisible():
            return []
        return [L] if self.stack.currentIndex() == LOUPE_PAGE and self.stack.count() > 1 else [G]

    # -- menus ---------------------------------------------------------------------------

    def add_menu_action(self, menu: str, action_id: str) -> QAction:
        action = self.registry.action(action_id)
        label = action.shortcut_label()
        qa = QAction(f"{action.title}\t{label}" if label else action.title, self)
        qa.setToolTip(f"{action.title} ({label})" if label else action.title)
        qa.triggered.connect(lambda _=False, aid=action_id: self.registry.trigger(aid))
        self.menus[menu].addAction(qa)
        return qa

    # -- events --------------------------------------------------------------------------

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.overlay.isVisible():
            parent = self.overlay.parentWidget()
            assert parent is not None
            self.overlay.setGeometry(parent.rect())

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        super().closeEvent(event)
