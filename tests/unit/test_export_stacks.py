"""Export with stacks (feature 004 US4, T054; contracts/export-layout.md)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from laica.core.export import SINGLES, ExportConfirmation, PhotoStatus, execute, plan_export
from laica.core.grouping import Grouping
from laica.core.models import FolderSession, Group, GroupOrigin, Mark, Stack, StackKind, StackOrigin
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import touch_files

D = date(2026, 11, 30)
T0 = datetime(2026, 11, 30, 9, 41, 12)


def _shoot(tmp_path: Path) -> tuple[FolderSession, Grouping, list[Stack]]:
    """Group "Lake": a bracket b1–b3 (RAF+JPG), single s; group of one stack: multi m1–m3 (+ result r);
    a bracket with one keeper k1–k2."""
    folder = tmp_path / "shoot"
    names = ["b1.JPG", "b1.RAF", "b2.JPG", "b2.RAF", "b3.JPG", "b3.RAF", "s.JPG",
             "m1.RAF", "m2.RAF", "r.JPG", "k1.JPG", "k2.JPG"]
    touch_files(folder, names, size=64)
    store = SessionStore(tmp_path / "s.sqlite3")
    session = store.open(folder, scan_folder(folder))
    times = {"b1": 0, "b2": 0.3, "b3": 0.6, "s": 5, "m1": 600, "m2": 610, "r": 615, "k1": 900, "k2": 901}
    for it in session.items:
        it.capture_time = T0 + timedelta(seconds=times[it.base_key])
        it.mark = Mark.REJECT if it.base_key == "k2" else Mark.KEEP
    grouping = Grouping([
        Group("g1", "/f", "Lake", GroupOrigin.USER, ("b1", "b2", "b3", "s"), D),
        Group("g2", "/f", None, GroupOrigin.SUGGESTED, ("m1", "m2", "r"), D),
        Group("g3", "/f", "Duck", GroupOrigin.USER, ("k1", "k2"), D),
    ], session.items)
    stacks = [
        Stack("st1", "/f", StackKind.EXPOSURE_BRACKET, ("b1", "b2", "b3"), "b2", StackOrigin.CAMERA),
        Stack("st2", "/f", StackKind.COMPOSITE, ("m1", "m2", "r"), "r", StackOrigin.CAMERA),
        Stack("st3", "/f", StackKind.FOCUS_BRACKET, ("k1", "k2"), "k1", StackOrigin.CAMERA),
    ]
    store.close()
    return session, grouping, stacks


def _layout(plan) -> dict[str, list[tuple[str | None, str]]]:  # noqa: ANN001
    return {f.name: [(e.stack_folder, e.item_key) for e in f.entries] for f in plan.folders}


def test_stack_sub_folders(tmp_path: Path) -> None:
    session, grouping, stacks = _shoot(tmp_path)
    plan = plan_export(session, grouping, tmp_path / "out", stacks=stacks,
                       stack_names={"st2": "Multiple exposure"})
    assert _layout(plan) == {
        "Lake": [("Exposure bracket 09-41-12", "b1"), ("Exposure bracket 09-41-12", "b2"),
                 ("Exposure bracket 09-41-12", "b3"), (None, "s")],
        # A group that is one stack is a single; a stack with one kept frame (k1) is loose.
        SINGLES: [("Multiple exposure 09-51-12", "m1"), ("Multiple exposure 09-51-12", "m2"),
                  ("Multiple exposure 09-51-12", "r"), (None, "k1")],
    }


def test_sub_folder_names_are_unique_and_safe(tmp_path: Path) -> None:
    session, grouping, stacks = _shoot(tmp_path)
    for it in session.items:  # two brackets started in the same second
        if it.base_key == "s":
            it.capture_time = T0
    twin = Stack("st4", "/f", StackKind.EXPOSURE_BRACKET, ("s", "b3"), "s", StackOrigin.USER)
    stacks = [Stack("st1", "/f", StackKind.EXPOSURE_BRACKET, ("b1", "b2"), "b1", StackOrigin.CAMERA), twin]
    plan = plan_export(session, grouping, tmp_path / "out", stacks=stacks, stack_names={"st4": "A/B: bracket"})
    names = {e.stack_folder for f in plan.folders for e in f.entries if e.stack_folder}
    assert names == {"Exposure bracket 09-41-12", "A-B- bracket 09-41-12"}


def test_execute_moves_whole_frames_into_the_sub_folder(tmp_path: Path) -> None:
    session, grouping, stacks = _shoot(tmp_path)
    out = tmp_path / "out"
    plan = plan_export(session, grouping, out, stacks=stacks)
    result = execute(plan, ExportConfirmation.from_user(plan))
    assert all(p.status is PhotoStatus.MOVED for p in result.photos)
    sub = out / "Lake" / "Exposure bracket 09-41-12"
    assert sorted(p.name for p in sub.iterdir()) == ["b1.JPG", "b1.RAF", "b2.JPG", "b2.RAF", "b3.JPG", "b3.RAF"]
    assert (out / "Lake" / "s.JPG").exists()
    assert sorted(p.name for p in (out / SINGLES / "Composite 09-51-12").iterdir()) == ["m1.RAF", "m2.RAF", "r.JPG"]
