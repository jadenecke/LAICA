"""Keyboard contract (T082): contracts/keyboard-shortcuts.md, FR-029, quickstart V15."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent

from laica.ui.main_window import MainWindow
from laica.ui.shortcuts import (
    ActionRegistry,
    B,
    C,
    F,
    G,
    L,
    P,
    R,
    S,
    ShortcutClashError,
    chord,
    chord_from_event,
)

# (context, key spec, action id) for every row of the contract that LAICA handles itself.
CONTRACT = [
    (G, "Mod+O", "file.open"), (L, "Mod+O", "file.open"),
    (G, "Mod+Comma", "settings.open"), (L, "Mod+Comma", "settings.open"),
    (L, "Right", "loupe.next"), (L, "Left", "loupe.prev"), (L, "Home", "loupe.first"), (L, "End", "loupe.last"),
    (G, "P", "cull.keep"), (L, "P", "cull.keep"),
    (G, "X", "cull.reject"), (L, "X", "cull.reject"),
    (G, "U", "cull.clear"), (L, "U", "cull.clear"),
    *[(ctx, str(n), f"rate.{n}") for n in range(1, 6) for ctx in (G, L)],
    (G, "0", "rate.0"), (L, "0", "rate.0"),
    (G, "Mod+Z", "edit.undo"), (L, "Mod+Z", "edit.undo"), (F, "Mod+Z", "edit.undo"),
    (G, "Mod+Shift+Z", "edit.redo"), (L, "Mod+Shift+Z", "edit.redo"), (F, "Mod+Shift+Z", "edit.redo"),
    (G, "A", "cull.auto_advance"), (L, "A", "cull.auto_advance"),
    (G, "Minus", "view.smaller"), (G, "Plus", "view.larger"),
    (G, "Mod+0", "filter.mark_all"), (G, "Mod+1", "filter.mark_kept"),
    (G, "Mod+2", "filter.mark_rejected"), (G, "Mod+3", "filter.mark_unmarked"),
    *[(G, f"Shift+{n}", f"filter.min_{n}") for n in range(0, 6)],
    (G, "Escape", "filter.clear"),
    (G, "Mod+Enter", "cull.finalize"), (L, "Mod+Enter", "cull.finalize"),
    (G, "Enter", "loupe.toggle"), (G, "Space", "loupe.toggle"), (L, "Enter", "loupe.toggle"),
    (L, "Space", "loupe.toggle"), (L, "Escape", "loupe.leave"),
    (L, "Z", "zoom.toggle"), (L, "Plus", "zoom.in"), (L, "Minus", "zoom.out"),
    (L, "Shift+Left", "zoom.pan_left"), (L, "Shift+Right", "zoom.pan_right"),
    (L, "Shift+Up", "zoom.pan_up"), (L, "Shift+Down", "zoom.pan_down"),
    (F, "Space", "finalize.toggle"), (F, "U", "finalize.take_out"), (F, "Delete", "finalize.take_out"),
    (F, "Mod+Enter", "finalize.confirm"), (F, "Escape", "finalize.cancel"),
    (G, "Mod+R", "restore.apply"), (L, "Mod+R", "restore.apply"),
    (G, "Mod+Shift+R", "restore.fresh"), (L, "Mod+Shift+R", "restore.fresh"),
    (R, "Escape", "restore.dismiss"),
    # Feature 002 (specs/002-help-zoom-qol/contracts/keyboard-shortcuts.md)
    *[(ctx, "Mod+Slash", "help.reference") for ctx in (G, L, F, R)],
    *[(ctx, "Shift+F1", "help.quick_start") for ctx in (G, L, F, R)],
    (G, "N", "nav.next_unmarked"), (L, "N", "nav.next_unmarked"),
    (G, "Shift+N", "nav.prev_unmarked"), (L, "Shift+N", "nav.prev_unmarked"),
    (G, "I", "view.sidebar"), (L, "I", "view.sidebar"),
    (G, "Mod+Shift+O", "file.open_recent"), (L, "Mod+Shift+O", "file.open_recent"),
    (G, "F", "view.fullscreen"), (L, "F", "view.fullscreen"),
    (G, "Tab", "view.chrome"), (L, "Tab", "view.chrome"),
    (G, "Mod+Shift+F", "file.reveal"), (L, "Mod+Shift+F", "file.reveal"),
    (G, "Mod+Shift+C", "file.copy_path"), (L, "Mod+Shift+C", "file.copy_path"),
    # Feature 003 (specs/003-photo-groups/contracts/keyboard-shortcuts.md)
    *[(ctx, "Alt+Down", "group.next") for ctx in (G, L)],
    *[(ctx, "Alt+Up", "group.prev") for ctx in (G, L)],
    *[(ctx, "Shift+G", "view.groups") for ctx in (G, L)],
    *[(ctx, "G", "view.group_gallery") for ctx in (G, L)],
    *[(ctx, "Shift+X", "group.reject_rest") for ctx in (G, L)],
    *[(ctx, "Mod+Shift+X", "group.reject_all") for ctx in (G, L)],
    *[(ctx, "H", "view.key_hints") for ctx in (G, L, C)],
    *[(ctx, "Mod+Shift+Backspace", "file.reset_folder") for ctx in (G, L)],
    (G, "M", "group.merge_next"), (G, "Shift+M", "group.merge_prev"), (G, "S", "group.split"),
    (G, "Alt+Right", "group.move_next"), (G, "Alt+Left", "group.move_prev"),
    (G, "Mod+Shift+G", "group.regroup"),
    (G, "F2", "group.rename"), (L, "F2", "group.rename"),
    (G, "J", "group.merge_selected"), (G, "Shift+J", "group.new_from_selection"),
    (G, "Mod+4", "filter.unrated"), (L, "Mod+4", "filter.unrated"),
    # Comparison (context C)
    (G, "C", "compare.open"), (L, "C", "compare.open"),
    (C, "Left", "compare.focus_left"), (C, "Right", "compare.focus_right"),
    (C, "Up", "compare.focus_up"), (C, "Down", "compare.focus_down"),
    (C, "PageDown", "compare.page_next"), (C, "PageUp", "compare.page_prev"),
    (C, "Home", "compare.first"), (C, "End", "compare.last"),
    (C, "X", "compare.remove"), (C, "Delete", "compare.remove"), (C, "Backspace", "compare.remove"),
    (C, "P", "compare.keep"), (C, "U", "compare.clear"),
    *[(C, str(n), f"compare.rate_{n}") for n in range(0, 6)],
    *[(C, f"Shift+{n}", f"compare.threshold_{n}") for n in range(0, 6)],
    (C, "Z", "compare.zoom_toggle"), (C, "Plus", "compare.zoom_in"), (C, "Minus", "compare.zoom_out"),
    (C, "Enter", "compare.finish"), (C, "Escape", "compare.close"),
    (C, "Mod+Z", "edit.undo"), (C, "Mod+Shift+Z", "edit.redo"),
    (C, "I", "view.sidebar"), (C, "Tab", "view.chrome"), (C, "F", "view.fullscreen"),
    (C, "Mod+Slash", "help.reference"),
    # Export: since feature 009 Mod+E opens the Finish overview (context F) with the export part first
    (G, "Mod+E", "file.export"), (L, "Mod+E", "file.export"),
    # Feature 004 (specs/004-image-type-recognition/contracts/keyboard-shortcuts.md)
    (G, "E", "stack.toggle"),
    (G, "Shift+E", "stack.cover"), (L, "Shift+E", "stack.cover"),
    (G, "T", "stack.make"), (G, "Shift+O", "stack.take_out"),
    (G, "Shift+K", "stack.confirm"), (L, "Shift+K", "stack.confirm"),
    (G, "Shift+U", "stack.dissolve"), (L, "Shift+U", "stack.dissolve"),
    (G, "Alt+Shift+Down", "stack.next"), (L, "Alt+Shift+Down", "stack.next"),
    (G, "Alt+Shift+Up", "stack.prev"), (L, "Alt+Shift+Up", "stack.prev"),
    # Feature 017 (specs/017-crop-rotate-export/contracts/keyboard-shortcuts.md)
    (G, "Mod+Alt+Right", "edit.rotate_right"), (L, "Mod+Alt+Right", "edit.rotate_right"),
    (G, "Mod+Alt+Left", "edit.rotate_left"), (L, "Mod+Alt+Left", "edit.rotate_left"),
    (G, "R", "edit.crop"), (L, "R", "edit.crop"),
    ("K", "Enter", "crop.apply"), ("K", "Escape", "crop.cancel"),
    ("K", "Backspace", "crop.reset"), ("K", "Delete", "crop.reset"),
    ("K", "A", "crop.aspect"), ("K", "O", "crop.orientation"),
    ("K", "Left", "crop.move"), ("K", "Shift+Down", "crop.move"),
    ("K", "Alt+Right", "crop.resize"), ("K", "Alt+Shift+Up", "crop.resize"),
    ("K", "Mod+Alt+Right", "crop.rotate_right"), ("K", "Mod+Alt+Left", "crop.rotate_left"),
    (C, "Alt+Plus", "compare.grid_larger"), (C, "Alt+Minus", "compare.grid_smaller"),
    ("F", "Alt+F", "finish.flat_toggle"),
    # Feature 016: more folders in one session
    (G, "Mod+Alt+A", "file.add_folder"), (L, "Mod+Alt+A", "file.add_folder"),
    (G, "Mod+Alt+Shift+A", "file.remove_folder"), (L, "Mod+Alt+Shift+A", "file.remove_folder"),
    # Feature 015 (specs/015-duplicates-and-folders/contracts/keyboard-shortcuts.md)
    (G, "Mod+Shift+E", "view.folder_sections"), (L, "Mod+Shift+E", "view.folder_sections"),
    # Feature 013 (specs/013-anonymous-mode/contracts/keyboard-shortcuts.md)
    (G, "Mod+Alt+O", "file.open_anonymous"), (L, "Mod+Alt+O", "file.open_anonymous"),
    (G, "Mod+Shift+Y", "status.anonymous"), (L, "Mod+Shift+Y", "status.anonymous"),
    (G, "Mod+Alt+Shift+O", "file.open_dataset"), (L, "Mod+Alt+Shift+O", "file.open_dataset"),
    (G, "Mod+Alt+Shift+Delete", "file.delete_dataset"), (L, "Mod+Alt+Shift+Delete", "file.delete_dataset"),
    (G, "Mod+Alt+Shift+R", "app.delete_all_data"), (L, "Mod+Alt+Shift+R", "app.delete_all_data"),
    # Feature 012 (specs/012-subfolders/contracts/keyboard-shortcuts.md)
    (G, "Mod+Alt+Down", "folder.next"), (L, "Mod+Alt+Down", "folder.next"),
    (G, "Mod+Alt+Up", "folder.prev"), (L, "Mod+Alt+Up", "folder.prev"),
    *[(ctx, f"Mod+{n}", f"filter.{name}") for ctx in (G, L)
      for n, name in ((5, "composites"), (6, "brackets"), (7, "panoramas"), (8, "plain"))],
    # Feature 005 (specs/005-face-recognition/contracts/keyboard-shortcuts.md)
    (G, "Shift+P", "people.focus"), (L, "Shift+P", "people.focus"),
    (P, "Enter", "people.filter_this"), (P, "Shift+Enter", "people.filter_add_all"),
    (P, "Alt+Enter", "people.filter_add_any"), (P, "F2", "people.name"), (P, "M", "people.merge_next"), (P, "Shift+M", "people.merge_selected"), (B, "I", "library.data"),
    (P, "Delete", "people.ignore"), (P, "Backspace", "people.ignore"), (P, "Escape", "people.leave"),
    (G, "Mod+F", "people.find"), (L, "Mod+F", "people.find"),
    (G, "Mod+9", "people.filter_toggle"), (L, "Mod+9", "people.filter_toggle"),
    (G, "Y", "people.confirm"), (L, "Y", "people.confirm"),
    (G, "Shift+Y", "people.confirm_person"), (L, "Shift+Y", "people.confirm_person"),
    (P, "Shift+Y", "people.confirm_person"),
    (L, "Shift+F", "people.frames"),
    (G, "Mod+Shift+P", "people.library"), (L, "Mod+Shift+P", "people.library"),
    (B, "F2", "library.rename"), (B, "M", "library.merge"), (B, "Delete", "library.delete"),
    (B, "Enter", "library.open_folder"), (B, "Mod+Shift+Delete", "library.clear_all"),
    *[(ctx, "Mod+Shift+M", "people.board") for ctx in (G, L, P)],
    (S, "M", "board.merge"), (S, "F2", "board.name"), (S, "S", "board.similar"), (S, "O", "board.reorder"),
    (S, "Shift+S", "board.singles"), (S, "Delete", "board.ignore"), (S, "Backspace", "board.ignore"),
    (S, "Mod+Z", "edit.undo"),
    *[(ctx, spec, aid) for ctx in (S, B) for spec, aid in (
        ("V", "people.window_scope"), ("Space", "people.all_faces"), ("A", "people.move_faces"))],
    # Feature 006 (specs/006-reject-suggestions/contracts/keyboard-shortcuts.md)
    *[(ctx, spec, aid) for ctx in (G, L) for spec, aid in (
        ("Shift+R", "rejects.jump"), ("B", "rejects.next"), ("Shift+B", "rejects.prev"),
        ("Mod+Shift+B", "rejects.reject_all"), ("D", "rejects.dismiss"),
        ("Mod+Shift+D", "rejects.group_duplicates"), ("Alt+Shift+X", "rejects.group_reject_marked"),
        ("Alt+B", "filter.suggested"))],
    (L, "Shift+D", "rejects.details"),
    (L, "Shift+S", "view.sharpness_mask"), (C, "Shift+S", "view.sharpness_mask"),
    (F, "R", "finalize.review_suggestions"),
    *[(ctx, spec, aid) for ctx in (G, L) for spec, aid in (
        ("Mod+Shift+L", "status.folder"), ("Mod+Shift+I", "status.progress"), ("Mod+Shift+J", "status.tasks"))],
    # Feature 008 (specs/008-cleanup-polish/contracts/keyboard-shortcuts.md)
    *[(ctx, spec, aid) for ctx in (G, L) for spec, aid in (
        ("Mod+Shift+V", "status.view"), ("Mod+Shift+K", "status.filters"))],
    # Feature 009 (specs/009-finish-and-export/contracts/keyboard-shortcuts.md): the Finish overview
    (F, "Alt+E", "finish.export_toggle"), (F, "Alt+T", "finish.trash_toggle"), (F, "Alt+N", "finish.prefix_toggle"),
    (F, "Mod+O", "finish.choose_target"), (F, "F2", "finish.rename"), (F, "Mod+U", "finish.show_unmarked"),
    (F, "Mod+Slash", "help.reference"),
    (C, "L", "compare.link_zoom"),
    # Feature 010 (specs/010-image-descriptions/contracts/keyboard-shortcuts.md)
    *[(ctx, "Alt+S", "describe.similar") for ctx in (G, L)],
    *[(ctx, "Alt+D", "describe.search_caption") for ctx in (G, L)],
    *[(ctx, "Mod+Shift+Enter", "cull.finish_group") for ctx in (G, L, C)],
    # Feature 007 (specs/007-object-recognition/contracts/keyboard-shortcuts.md): same keys, new labels
    (L, "Shift+F", "people.frames"), (G, "Mod+F", "people.find"), (L, "Mod+F", "people.find"),
    (G, "Mod+9", "people.filter_toggle"), (L, "Mod+9", "people.filter_toggle"),
]

# Feature 007: labels and the switch without a default key (contracts/keyboard-shortcuts.md)
LABELS_007 = {
    "people.frames": "Frames on / off (faces, subjects, objects)",
    "people.find": "Find person, object or description…",  # relabelled by feature 010
    "people.filter_toggle": "Person / object filter on / off",
    "view.subjects_enabled": "Subject and object recognition on / off",
}
# Feature 009: changed labels (contracts/keyboard-shortcuts.md)
LABELS_009 = {
    "cull.finalize": "Finish: export kept, trash rejected…",
    "file.export": "Finish: export kept photos…",
    "finalize.confirm": "Finish (when confirmed)",
    "compare.zoom_toggle": "Zoom: fit ↔ 100%",
    "compare.zoom_in": "Zoom in",
    "compare.zoom_out": "Zoom out",
}
# Feature 010: new labels
LABELS_010 = {
    "describe.similar": "Similar photos",
    "describe.search_caption": "Search for this photo's description",
    "describe.download": "Download description models…",
}


def test_feature_010_labels(window: MainWindow) -> None:
    for aid, title in LABELS_010.items():
        assert window.registry.action(aid).title == title


def test_feature_009_labels_and_no_export_context(window: MainWindow) -> None:
    for aid, title in LABELS_009.items():
        assert window.registry.action(aid).title == title
    ids = {a.id for a in window.registry.actions()}
    assert not {i for i in ids if i.startswith("export.")}
    assert all("E" not in a.contexts for a in window.registry.actions())


# Rows handled natively by the gallery list (listed in the overlay, not dispatched by LAICA).
NATIVE = [(G, "Right"), (G, "Left"), (G, "Down"), (G, "Up"), (G, "Home"), (G, "End"),
          (G, "PageDown"), (G, "PageUp"), (G, "Shift+Right"), (G, "Mod+A")]


@pytest.mark.parametrize(("ctx", "spec", "action_id"), CONTRACT)
def test_contract_binding(window: MainWindow, ctx: str, spec: str, action_id: str) -> None:
    action = window.registry.binding(ctx, chord(spec))
    assert action is not None, f"{spec} is not bound in context {ctx}"
    assert action.id == action_id


def test_feature_007_labels(window: MainWindow) -> None:
    for aid, title in LABELS_007.items():
        assert window.registry.action(aid).title == title
    switch = window.registry.action("view.subjects_enabled")
    assert not switch.chords and set(switch.contexts) == {G, L}


@pytest.mark.parametrize(("ctx", "spec"), NATIVE)
def test_native_rows_listed(window: MainWindow, ctx: str, spec: str) -> None:
    action = window.registry.binding(ctx, chord(spec))
    assert action is not None and action.native


def test_help_overlay_everywhere(window: MainWindow) -> None:
    assert "help.shortcuts" in window.registry.global_actions
    assert {c.key for c in window.registry.action("help.shortcuts").chords} == {"Question", "F1"}


def test_overlay_lists_every_action(window: MainWindow) -> None:
    window.overlay.rebuild()
    from PySide6.QtWidgets import QLabel

    texts = {lbl.text() for lbl in window.overlay.findChildren(QLabel)}
    for action in window.registry.actions():
        if action.contexts and action.chords:
            assert action.title in texts, action.id


def test_menus_show_shortcuts(window: MainWindow) -> None:
    keep = [a for a in window.menus["Cull"].actions() if a.text().startswith("Keep")]
    assert keep and "\tP" in keep[0].text()


def test_clash_is_rejected() -> None:
    r = ActionRegistry()
    r.register("a", "A", ["P"], [G], lambda: None)
    with pytest.raises(ShortcutClashError):
        r.register("b", "B", ["P"], [G], lambda: None)
    r.register("c", "C", ["P"], [L], lambda: None)  # same key, other context: fine


def _event(key: Qt.Key, text: str, mods: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> QKeyEvent:
    return QKeyEvent(QEvent.Type.KeyPress, key, mods, text)


def test_physical_digits() -> None:
    shift = Qt.KeyboardModifier.ShiftModifier
    assert chord_from_event(_event(Qt.Key.Key_3, "3")) == chord("3")
    assert chord_from_event(_event(Qt.Key.Key_Exclam, "!", shift)) == chord("Shift+1")  # US/DE
    assert chord_from_event(_event(Qt.Key.Key_Equal, "=", shift)) == chord("Shift+0")  # DE Shift+0
    assert chord_from_event(_event(Qt.Key.Key_Equal, "=")) == chord("Plus")  # US "=" key
    assert chord_from_event(_event(Qt.Key.Key_Plus, "+", shift)) == chord("Plus")
    assert chord_from_event(_event(Qt.Key.Key_Minus, "-")) == chord("Minus")
    keypad = Qt.KeyboardModifier.KeypadModifier
    assert chord_from_event(_event(Qt.Key.Key_4, "4", keypad)) == chord("4")
    assert chord_from_event(_event(Qt.Key.Key_Question, "?", shift)) == chord("Question")


def test_new_key_names() -> None:
    """T003: keys added by feature 002 (research H2)."""
    mod = Qt.KeyboardModifier.ControlModifier
    shift = Qt.KeyboardModifier.ShiftModifier
    assert chord_from_event(_event(Qt.Key.Key_Slash, "/", mod)) == chord("Mod+Slash")
    # German layout: "/" is Shift+7; with Mod held Qt may report the 7 key or the slash.
    assert chord_from_event(_event(Qt.Key.Key_7, "/", mod | shift)) == chord("Mod+Slash")
    assert chord_from_event(_event(Qt.Key.Key_Slash, "/", mod | shift)) == chord("Mod+Slash")
    assert chord_from_event(_event(Qt.Key.Key_F11, "")) == chord("F11")
    assert chord_from_event(_event(Qt.Key.Key_F1, "", shift)) == chord("Shift+F1")
    assert chord_from_event(_event(Qt.Key.Key_Tab, "\t")) == chord("Tab")
    assert chord_from_event(_event(Qt.Key.Key_N, "n")) == chord("N")
    assert chord_from_event(_event(Qt.Key.Key_N, "N", shift)) == chord("Shift+N")
    assert chord_from_event(_event(Qt.Key.Key_I, "i")) == chord("I")
    assert chord_from_event(_event(Qt.Key.Key_F, "F", mod | shift)) == chord("Mod+Shift+F")


def test_feature_003_key_names() -> None:
    """T013: Alt+arrows and F2 (feature 003 research, contracts/keyboard-shortcuts.md)."""
    alt = Qt.KeyboardModifier.AltModifier
    assert chord_from_event(_event(Qt.Key.Key_Down, "", alt)) == chord("Alt+Down")
    assert chord_from_event(_event(Qt.Key.Key_Up, "", alt)) == chord("Alt+Up")
    assert chord_from_event(_event(Qt.Key.Key_Right, "", alt)) == chord("Alt+Right")
    assert chord_from_event(_event(Qt.Key.Key_F2, "")) == chord("F2")
    assert chord("F2").label() == "F2"


# -- custom shortcuts (registry) --------------------------------------------------------------


def _registry() -> ActionRegistry:
    r = ActionRegistry()
    r.register("a.keep", "Keep", ["P"], [G, L], lambda: None)
    r.register("a.reject", "Reject", ["X"], [G, L], lambda: None)
    r.register("a.native", "Arrows", ["Right"], [G])
    return r


def test_rebind_and_overrides_round_trip() -> None:
    r = _registry()
    r.rebind("a.keep", [chord("K")])
    assert r.binding(G, chord("K")).id == "a.keep" and r.binding(G, chord("P")) is None
    assert r.overrides() == {"a.keep": ["K"]}
    with pytest.raises(ShortcutClashError):
        r.rebind("a.keep", [chord("X")])
    r.rebind("a.keep", [chord("Mod+Shift+X")])
    assert chord("Mod+Shift+X").spec() == "Mod+Shift+X"
    fresh = _registry()
    assert fresh.apply_overrides(r.overrides()) == []
    assert fresh.binding(L, chord("Mod+Shift+X")).id == "a.keep"
    fresh.reset_all()
    assert fresh.binding(G, chord("P")).id == "a.keep" and fresh.overrides() == {}


def test_take_over_moves_the_key() -> None:
    r = _registry()
    assert [a.id for _c, a in r.conflicts("a.keep", chord("X"))] == ["a.reject", "a.reject"]
    r.rebind("a.keep", [chord("X")], take_over=True)
    assert r.binding(G, chord("X")).id == "a.keep"
    assert r.action("a.reject").chords == []
    r.reset("a.reject")  # the old key comes back, taken from the other action again
    assert r.binding(G, chord("X")).id == "a.reject"


def test_native_actions_cannot_be_changed() -> None:
    r = _registry()
    with pytest.raises(ValueError):
        r.rebind("a.native", [chord("Q")])
    assert r.apply_overrides({"a.native": ["Q"], "unknown": ["Q"]}) == ["a.native", "unknown"]
