"""Undo of answers to removal suggestions (feature 006, T008): marks and states together."""

from __future__ import annotations

from pathlib import Path

from laica.core.history import DecisionHistory
from laica.core.models import Mark, SuggestionChange, SuggestionState, SuggestionStatus
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import touch_files


def _history(tmp_path: Path) -> tuple[DecisionHistory, SessionStore, Path]:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg", "c.jpg"])
    store = SessionStore(tmp_path / "s.sqlite3")
    session = store.open(folder, scan_folder(folder))
    return DecisionHistory(store, session), store, folder


def _st(state: SuggestionStatus, *reasons: str) -> SuggestionState:
    return SuggestionState(state, reasons, "sig")


def test_reject_all_and_undo(tmp_path: Path) -> None:
    h, store, folder = _history(tmp_path)
    seen: list[tuple[str, bool]] = []
    h.on_suggestion_change = lambda c, undo: seen.append((c.label, undo))
    confirmed = _st(SuggestionStatus.CONFIRMED, "BLACK")
    change = SuggestionChange(("a", "b"), {"a": Mark.NONE, "b": Mark.NONE}, Mark.REJECT,
                              {"a": None, "b": None}, {"a": confirmed, "b": confirmed}, "Reject all suggested")
    h.apply_suggestions(change)
    assert store.stored_marks(folder)["a"][0] is Mark.REJECT
    assert store.suggestion_states(folder) == {"a": confirmed, "b": confirmed}
    assert {it.base_key: it.mark for it in h.session.items}["b"] is Mark.REJECT
    assert h.undo() is change
    assert store.stored_marks(folder)["a"][0] is Mark.NONE and store.suggestion_states(folder) == {}
    h.redo()
    assert store.suggestion_states(folder) == {"a": confirmed, "b": confirmed}
    assert seen == [("Reject all suggested", False), ("Reject all suggested", True), ("Reject all suggested", False)]


def test_dismiss_keeps_marks_and_take_back_from_confirmed(tmp_path: Path) -> None:
    h, store, folder = _history(tmp_path)
    confirmed = _st(SuggestionStatus.CONFIRMED, "BLURRED")
    h.apply_suggestions(SuggestionChange(("a",), {"a": Mark.NONE}, Mark.REJECT, {"a": None}, {"a": confirmed}, "x"))
    dismissed = _st(SuggestionStatus.DISMISSED, "BLURRED")
    h.apply_suggestions(SuggestionChange(("a",), {"a": Mark.REJECT}, Mark.KEEP, {"a": confirmed}, {"a": dismissed},
                                         "Keep"))
    assert store.stored_marks(folder)["a"][0] is Mark.KEEP and store.suggestion_states(folder) == {"a": dismissed}
    h.undo()  # back to CONFIRMED and rejected
    assert store.stored_marks(folder)["a"][0] is Mark.REJECT and store.suggestion_states(folder) == {"a": confirmed}
    h.apply_suggestions(SuggestionChange(("b",), {"b": Mark.NONE}, None, {"b": None}, {"b": dismissed}, "Not a reject"))
    assert store.stored_marks(folder)["b"][0] is Mark.NONE  # mark unchanged


def test_drop_items_forgets_suggestion_changes(tmp_path: Path) -> None:
    h, _store, _folder = _history(tmp_path)
    h.apply_suggestions(SuggestionChange(("a",), {"a": Mark.NONE}, None, {"a": None},
                                         {"a": _st(SuggestionStatus.DISMISSED, "BLACK")}, "x"))
    h.drop_items({"a"})
    assert not h.can_undo
