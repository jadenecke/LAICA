"""Key hints: a small panel in the bottom-left corner with the keys for what you are doing now.

Feature 003 (US7). The gallery shows the keys for fixing groups, the group gallery the keys for
picking the best photo of each group, and the large view and the comparison their own. Labels come
from the action registry, so they always show the keys that really work. The panel never takes
focus or mouse clicks; H hides or shows it.
"""

from __future__ import annotations

import html

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QLabel, QWidget

from laica.ui import theme
from laica.ui.shortcuts import ActionRegistry

MARGIN = 12

# Situation → (action id, short text). An entry with several ids shows their keys joined by " / ".
HINTS: dict[str, list[tuple[tuple[str, ...], str]]] = {
    "gallery": [
        (("view.group_gallery",), "Group gallery: pick the best"),
        (("group.merge_next", "group.merge_prev"), "Merge with next / previous group"),
        (("group.split",), "Split before this photo"),
        (("group.move_next", "group.move_prev"), "Move selection to next / previous group"),
        (("group.rename",), "Rename group"),
        (("cull.keep", "cull.reject"), "Keep / reject"),
        (("help.shortcuts",), "All shortcuts"),
    ],
    "groups": [
        (("cull.keep", "cull.reject"), "Keep / reject"),
        (("group.reject_rest",), "Reject the group's unmarked photos"),
        (("group.reject_all",), "Reject the whole group"),
        (("compare.open",), "Compare the group 2×2"),
        (("group.next", "group.prev"), "Next / previous group"),
        (("loupe.toggle",), "Large view"),
        (("view.group_gallery",), "Back to the gallery (fix groups)"),
    ],
    # Feature 017: the crop tool is open
    "crop": [
        (("crop.apply",), "Apply the crop"),
        (("crop.aspect",), "Aspect ratio"),
        (("crop.orientation",), "Portrait / landscape"),
        (("crop.move",), "Move the frame"),
        (("crop.reset",), "Whole photo"),
        (("crop.cancel",), "Cancel"),
    ],
    "loupe": [
        (("loupe.next", "loupe.prev"), "Next / previous photo"),
        (("cull.keep", "cull.reject"), "Keep / reject"),
        (("group.reject_rest",), "Reject the group's unmarked photos"),
        (("zoom.toggle",), "Zoom fit ↔ 100 %"),
        (("edit.crop",), "Crop"),
        (("edit.rotate_right", "edit.rotate_left"), "Rotate"),
        (("compare.open",), "Compare the group"),
        (("loupe.leave",), "Back"),
    ],
    # Feature 004: on a closed stack, inside an opened stack, on a suggested stack.
    "stack_closed": [
        (("stack.toggle",), "Open the stack"),
        (("cull.keep", "cull.reject"), "Keep / reject all its frames"),
        (("stack.dissolve",), "Dissolve the stack"),
        (("loupe.toggle",), "Large view"),
        (("help.shortcuts",), "All shortcuts"),
    ],
    "stack_suggested": [
        (("stack.confirm",), "Confirm the suggested stack"),
        (("stack.dissolve",), "Not a stack: dissolve"),
        (("stack.toggle",), "Open the stack"),
        (("cull.keep", "cull.reject"), "Keep / reject all its frames"),
    ],
    "stack_open": [
        (("cull.keep", "cull.reject"), "Keep / reject this frame"),
        (("stack.cover",), "Make this frame the cover"),
        (("stack.take_out",), "Take out of the stack"),
        (("compare.open",), "Compare the frames 2×2"),
        (("stack.toggle",), "Close the stack"),
    ],
    # Feature 005: the People list has focus
    "people": [
        (("people.filter_this",), "Show this person's photos"),
        (("people.filter_add_all", "people.filter_add_any"), "Add: together / either"),
        (("people.name",), "Name person"),
        (("people.merge_next",), "Merge with the next"),
        (("people.ignore",), "Ignore these faces"),
        (("people.leave",), "Back to the photos"),
    ],
    # Feature 006: a suggested photo is selected
    "suggested": [
        (("cull.reject",), "Reject (stays in the section)"),
        (("rejects.dismiss",), "Not a reject: back to its group"),
        (("cull.keep",), "Keep: back to its group"),
        (("rejects.next", "rejects.prev"), "Next / previous suggestion"),
        (("rejects.reject_all",), "Reject all suggested"),
        (("rejects.details",), "Show why (large view)"),
    ],
    "compare": [
        (("compare.focus_left", "compare.focus_right"), "Move between photos"),
        (("compare.remove",), "Reject the focused photo"),
        (("compare.keep",), "Keep"),
        (("compare.zoom_toggle",), "Zoom all photos"),
        (("compare.finish",), "Done: keep the rest"),
        (("compare.close",), "Leave without marking"),
    ],
}


class KeyHints(QLabel):
    def __init__(self, registry: ActionRegistry, parent: QWidget) -> None:
        super().__init__(parent)
        self.registry = registry
        self.situation = ""
        self.setObjectName("keyHints")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setStyleSheet(
            f"QLabel#keyHints {{ background: rgba(13, 14, 16, 205); border: 1px solid {theme.BORDER};"
            f" border-radius: 8px; padding: 7px 10px; font-size: 12px; color: {theme.TEXT_DIM}; }}"
        )
        parent.installEventFilter(self)  # stay in the bottom-left corner when the area resizes

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and watched is self.parentWidget():
            self.place()
        return False

    def keys(self, ids: tuple[str, ...]) -> str:
        labels = []
        for aid in ids:
            try:
                label = self.registry.action(aid).chords[0].label() if self.registry.action(aid).chords else ""
            except KeyError:
                label = ""
            if label:
                labels.append(label)
        return " / ".join(labels)

    def rows(self, situation: str) -> list[tuple[str, str]]:
        return [(k, text) for ids, text in HINTS.get(situation, []) if (k := self.keys(ids))]

    def show_for(self, situation: str) -> None:
        """Show the hints for ``situation`` ("gallery", "groups", "loupe", "compare", "stack_closed",
        "stack_suggested", "stack_open", "")."""
        self.situation = situation
        rows = self.rows(situation)
        if not rows:
            self.hide()
            return
        body = "".join(
            f"<tr><td align='right' style='color:{theme.TEXT}; padding-right:8px'><b>{html.escape(k)}</b></td>"
            f"<td>{html.escape(t)}</td></tr>"
            for k, t in rows
        )
        self.setText(f"<table cellspacing='1'>{body}</table>")
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()

    def place(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        self.move(MARGIN, parent.height() - self.height() - MARGIN)
