"""Central, context-routed action registry (contracts/keyboard-shortcuts.md, research R13).

* Contexts: ``G`` gallery, ``L`` large view, ``C`` comparison (feature 003), ``F`` Finish
  overview (feature 009: export + Trash; it replaced the export overview ``E``), ``R`` restore banner.
* Each chord has exactly one meaning per context; registering a clash raises.
* Number keys are matched by *physical* key (main row and numpad), so Shift+1 works on US, DE and
  FR layouts.
* "Mod" is Ctrl on Windows/Linux and Cmd on macOS (Qt maps both to ``ControlModifier``).

The registry filters key presses on the native windows it is attached to (the main window and
its modal dialogs, see ``attach``), and never acts while a text field has focus (research H1). An
application-wide filter would see every event of every object; besides the cost, PySide then
builds wrappers for objects that are being destroyed, which can crash. Actions without a callback are
"native" (handled by the focused Qt widget, e.g. arrow keys in the gallery list) and are only
listed in the overlay.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QLineEdit,
    QPlainTextEdit,
    QTextEdit,
    QWidget,
)

G, L, C, F, R = "G", "L", "C", "F", "R"
P, B = "P", "B"  # feature 005: the sidebar's People list, the person library dialog
S = "S"  # feature 005: the "Sort people" board
K = "K"  # feature 017: the crop tool in the large view
ALL_CONTEXTS = (G, L, C, F, R, P, B, S, K)
CONTEXT_TITLES = {G: "Gallery", L: "Large view", C: "Comparison", F: "Finish overview",
                  R: "Restore banner", P: "People list", B: "Person library",
                  S: "Sort people", K: "Crop tool"}

IS_MAC = sys.platform == "darwin"
_TEXT_INPUTS = (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)


@dataclass(frozen=True)
class Chord:
    key: str  # e.g. "P", "1", "Plus", "Left", "Enter", "Escape", "Comma"
    mod: bool = False
    shift: bool = False
    alt: bool = False
    meta: bool = False  # the Control key on macOS (Qt's MetaModifier); used for Ctrl+Cmd+F only

    def label(self) -> str:
        parts = []
        if self.meta:
            parts.append("⌃" if IS_MAC else "Meta")
        if self.mod:
            parts.append("⌘" if IS_MAC else "Ctrl")
        if self.shift:
            parts.append("⇧" if IS_MAC else "Shift")
        if self.alt:
            parts.append("⌥" if IS_MAC else "Alt")
        parts.append(_KEY_LABELS.get(self.key, self.key))
        return "".join(parts) if IS_MAC else "+".join(parts)

    def spec(self) -> str:
        """``"Mod+Shift+Z"``-style text (stored for custom shortcuts; ``chord(spec)`` reads it)."""
        mods = [name for name, on in (("Meta", self.meta), ("Mod", self.mod), ("Shift", self.shift),
                                      ("Alt", self.alt)) if on]
        return "+".join([*mods, self.key])


_KEY_LABELS = {
    "Left": "←", "Right": "→", "Up": "↑", "Down": "↓", "Plus": "+", "Minus": "−",
    "Enter": "Enter", "Space": "Space", "Escape": "Esc", "Delete": "Delete",
    "PageUp": "PgUp", "PageDown": "PgDn", "Question": "?", "Comma": ",", "Slash": "/",
}


def chord(spec: str) -> Chord:
    """Parse ``"Mod+Shift+Z"``-style specs."""
    parts = spec.split("+")
    key = parts[-1] if parts[-1] else "Plus"
    mods = {p.lower() for p in parts[:-1]}
    return Chord(key=key, mod="mod" in mods, shift="shift" in mods, alt="alt" in mods, meta="meta" in mods)


@dataclass
class Action:
    id: str
    title: str
    chords: list[Chord]
    contexts: frozenset[str]
    callback: Callable[[], object] | None = None
    enabled: Callable[[], bool] = field(default=lambda: True)
    group: str = "General"
    default_chords: list[Chord] = field(default_factory=list)

    @property
    def customised(self) -> bool:
        return self.chords != self.default_chords

    @property
    def native(self) -> bool:
        return self.callback is None

    def shortcut_label(self) -> str:
        return " / ".join(c.label() for c in self.chords)


# -- physical key normalisation ------------------------------------------------------------

_DIGIT_KEYS = {getattr(Qt.Key, f"Key_{d}"): str(d) for d in range(10)}
# Only 0–5 are bound (ratings and filters); limiting the symbol tables to them avoids clashes
# with keys such as "-" that share a physical key with 6 on AZERTY layouts.
# Shifted symbols of the digit row on US and DE layouts (Shift held).
_SHIFTED_DIGITS = {"!": "1", "@": "2", '"': "2", "#": "3", "§": "3", "$": "4", "%": "5",
                   ")": "0", "=": "0"}
# Unshifted symbols of the digit row on French/Belgian AZERTY layouts.
_AZERTY_DIGITS = {"&": "1", "é": "2", '"': "3", "'": "4", "(": "5", "à": "0"}
# macOS virtual key codes of the ANSI digit row (positional, layout independent).
_MAC_VK_DIGITS = {0x12: "1", 0x13: "2", 0x14: "3", 0x15: "4", 0x17: "5", 0x1D: "0"}
_WIN_VK_DIGITS = {0x30 + d: str(d) for d in range(6)}
_NAMED = {
    Qt.Key.Key_Left: "Left", Qt.Key.Key_Right: "Right", Qt.Key.Key_Up: "Up", Qt.Key.Key_Down: "Down",
    Qt.Key.Key_Home: "Home", Qt.Key.Key_End: "End", Qt.Key.Key_PageUp: "PageUp",
    Qt.Key.Key_PageDown: "PageDown", Qt.Key.Key_Return: "Enter", Qt.Key.Key_Enter: "Enter",
    Qt.Key.Key_Space: "Space", Qt.Key.Key_Escape: "Escape", Qt.Key.Key_Delete: "Delete",
    Qt.Key.Key_Backspace: "Backspace", Qt.Key.Key_Plus: "Plus", Qt.Key.Key_Equal: "Plus",
    Qt.Key.Key_Minus: "Minus", Qt.Key.Key_Underscore: "Minus", Qt.Key.Key_Question: "Question",
    Qt.Key.Key_F1: "F1", Qt.Key.Key_F2: "F2", Qt.Key.Key_F11: "F11", Qt.Key.Key_Comma: "Comma", Qt.Key.Key_Tab: "Tab",
    Qt.Key.Key_Backtab: "Tab", Qt.Key.Key_Slash: "Slash",
}
# Keys whose Shift state is part of typing the symbol, not a modifier of the shortcut.
_SHIFT_INSENSITIVE = {"Plus", "Question", "Slash"}


def _azerty_layout() -> bool:
    from PySide6.QtGui import QGuiApplication

    try:
        name = QGuiApplication.inputMethod().locale().name().lower()
    except Exception:  # noqa: BLE001
        return False
    return name.startswith("fr") or name.endswith("_be")


def physical_digit(event: QKeyEvent) -> str | None:
    key = event.key()
    mods = event.modifiers()
    if mods & Qt.KeyboardModifier.KeypadModifier:
        return _DIGIT_KEYS.get(Qt.Key(key)) if key in _DIGIT_KEYS else None
    vk = event.nativeVirtualKey()
    if vk:
        if IS_MAC and vk in _MAC_VK_DIGITS:
            return _MAC_VK_DIGITS[vk]
        if sys.platform == "win32" and vk in _WIN_VK_DIGITS:
            return _WIN_VK_DIGITS[vk]
    if key in _DIGIT_KEYS:
        return _DIGIT_KEYS[Qt.Key(key)]
    text = event.text()
    if mods & Qt.KeyboardModifier.ShiftModifier:
        return _SHIFTED_DIGITS.get(text)
    if text in _AZERTY_DIGITS and _azerty_layout():
        return _AZERTY_DIGITS[text]
    return None


def chord_from_event(event: QKeyEvent) -> Chord | None:
    mods = event.modifiers()
    mod = bool(mods & Qt.KeyboardModifier.ControlModifier)
    shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
    alt = bool(mods & Qt.KeyboardModifier.AltModifier)
    meta = bool(mods & Qt.KeyboardModifier.MetaModifier)
    key = event.key()
    name: str | None = None
    # "/" is matched by what the key types, so it works where "/" needs Shift (e.g. Shift+7 on
    # German layouts); this check comes before the digit row (research H2).
    digit = None if event.text() == "/" else physical_digit(event)
    if key == Qt.Key.Key_Slash or event.text() == "/":
        name = "Slash"
    elif digit is not None:
        name = digit
    elif key in _NAMED:
        name = _NAMED[Qt.Key(key)]
    elif Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
        name = chr(key)
    if name is None:
        if event.text() == "?":
            name = "Question"
        else:
            return None
    if name in _SHIFT_INSENSITIVE:
        shift = False
    return Chord(name, mod=mod, shift=shift, alt=alt, meta=meta)


class ShortcutClashError(ValueError):
    pass


_INPUT_EVENTS = frozenset({QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel,
                           QEvent.Type.NativeGesture})


class ActionRegistry(QObject):
    """Holds every action and dispatches key presses to the active context.

    Users may change the keys of any action that LAICA handles itself (``rebind``); the changes
    are kept as ``overrides()`` and restored with ``apply_overrides``.
    """

    bindings_changed = Signal()

    def __init__(self, context_provider: Callable[[], list[str]] | None = None) -> None:
        super().__init__()
        self._actions: dict[str, Action] = {}
        self.last_chord: Chord | None = None  # the key whose dispatch is running (None otherwise)
        self._bindings: dict[tuple[str, Chord], str] = {}
        self.context_provider: Callable[[], list[str]] = context_provider or (lambda: [G])
        self.global_actions: set[str] = set()  # e.g. the "?" overlay, active in every context
        self.on_input: Callable[[], None] = lambda: None  # any key, click or scroll in a window

    # -- registration --------------------------------------------------------------------

    def register(
        self,
        id: str,
        title: str,
        keys: Iterable[str],
        contexts: Iterable[str],
        callback: Callable[[], object] | None = None,
        *,
        enabled: Callable[[], bool] | None = None,
        group: str = "General",
        global_: bool = False,
    ) -> Action:
        if id in self._actions:
            raise ShortcutClashError(f"action {id!r} registered twice")
        action = Action(
            id=id,
            title=title,
            chords=[chord(k) for k in keys],
            contexts=frozenset(contexts),
            callback=callback,
            enabled=enabled or (lambda: True),
            group=group,
        )
        action.default_chords = list(action.chords)
        for ctx in action.contexts:
            for ch in action.chords:
                other = self._bindings.get((ctx, ch))
                if other is not None:
                    raise ShortcutClashError(
                        f"{ch.label()} in context {ctx} is used by both {other!r} and {id!r}"
                    )
        for ctx in action.contexts:
            for ch in action.chords:
                self._bindings[(ctx, ch)] = id
        self._actions[id] = action
        if global_:
            self.global_actions.add(id)
        return action

    # -- custom shortcuts ------------------------------------------------------------------

    def conflicts(self, id: str, ch: Chord) -> list[tuple[str, Action]]:
        """(context, other action) pairs that already use ``ch`` where action ``id`` applies."""
        action = self._actions[id]
        result = []
        for ctx in action.contexts:
            other = self._bindings.get((ctx, ch))
            if other is not None and other != id:
                result.append((ctx, self._actions[other]))
        return result

    def _unbind(self, action: Action) -> None:
        for ctx in action.contexts:
            for ch in action.chords:
                if self._bindings.get((ctx, ch)) == action.id:
                    del self._bindings[(ctx, ch)]

    def _bind(self, action: Action) -> None:
        for ctx in action.contexts:
            for ch in action.chords:
                self._bindings[(ctx, ch)] = action.id

    def rebind(self, id: str, chords: Iterable[Chord], *, take_over: bool = False, notify: bool = True) -> None:
        """Give action ``id`` new keys. A key used by another action where this one applies
        raises ``ShortcutClashError``, or with ``take_over`` is removed from that action."""
        action = self._actions[id]
        if action.native:
            raise ValueError(f"{id!r} is handled by the view itself and cannot be changed")
        new = list(dict.fromkeys(chords))
        clashes = [(ctx, other) for ch in new for ctx, other in self.conflicts(id, ch)]
        if clashes and not take_over:
            ctx, other = clashes[0]
            raise ShortcutClashError(f"already used by {other.id!r} in context {ctx}")
        for _ctx, other in clashes:
            self._unbind(other)
            other.chords = [c for c in other.chords if c not in new]
            self._bind(other)
        self._unbind(action)
        action.chords = new
        self._bind(action)
        if notify:
            self.bindings_changed.emit()

    def reset(self, id: str) -> None:
        self.rebind(id, self._actions[id].default_chords, take_over=True)

    def reset_all(self) -> None:
        for action in self._actions.values():
            self._unbind(action)
        for action in self._actions.values():
            action.chords = list(action.default_chords)
            self._bind(action)
        self.bindings_changed.emit()

    def overrides(self) -> dict[str, list[str]]:
        return {a.id: [c.spec() for c in a.chords] for a in self._actions.values() if a.customised}

    def apply_overrides(self, data: dict[str, list[str]]) -> list[str]:
        """Restore saved custom keys; returns the ids that could not be applied."""
        skipped = []
        for aid, specs in data.items():
            if aid not in self._actions or self._actions[aid].native:
                skipped.append(aid)
                continue
            try:
                self.rebind(aid, [chord(sp) for sp in specs], take_over=True, notify=False)
            except (ValueError, ShortcutClashError):
                skipped.append(aid)
        self.bindings_changed.emit()
        return skipped

    def action(self, id: str) -> Action:
        return self._actions[id]

    def actions(self) -> list[Action]:
        return list(self._actions.values())

    def binding(self, context: str, ch: Chord) -> Action | None:
        aid = self._bindings.get((context, ch))
        return self._actions[aid] if aid else None

    def trigger(self, id: str) -> bool:
        action = self._actions[id]
        if action.callback is None or not action.enabled():
            return False
        action.callback()
        return True

    # -- dispatch ------------------------------------------------------------------------

    def dispatch(self, event: QKeyEvent) -> bool:
        ch = chord_from_event(event)
        if ch is None:
            return False
        contexts = self.context_provider()
        for ctx in contexts:
            action = self.binding(ctx, ch)
            if action is None:
                continue
            if action.native:
                return False  # let the focused widget handle it
            if not action.enabled():
                continue
            assert action.callback is not None
            self.last_chord = ch
            try:
                action.callback()
            finally:
                self.last_chord = None
            return True
        for aid in self.global_actions:
            action = self._actions[aid]
            if ch in action.chords and action.callback and action.enabled():
                action.callback()
                return True
        return False

    def attach(self, widget: QWidget) -> None:
        """Handle key presses of ``widget``'s native window (main window, modal dialogs).

        Key presses reach the native window before the focused widget, so the registry sees
        them first; other windows (menus, the shortcut reference) are never affected.
        """
        widget.winId()  # creates the native window if needed
        handle = widget.windowHandle()
        if handle is not None:
            handle.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        kind = event.type()
        if kind in _INPUT_EVENTS:
            self.on_input()  # the user is active (background work uses fewer cores)
        if kind != QEvent.Type.KeyPress:
            return False
        if isinstance(QApplication.focusWidget(), _TEXT_INPUTS):
            return False  # typing in a text field
        assert isinstance(event, QKeyEvent)
        if self.dispatch(event):
            event.accept()
            return True
        return False
