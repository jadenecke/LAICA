"""The user's camera samples (feature 004, SC-001; opt-in: testdata/ is not committed).

Types (T017) come from the metadata pass; stacks (T032, T047) from ``laica.core.stacks``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from laica.core.imagetypes import TypeKind, classify
from laica.core.metadata import read_metadata
from laica.core.models import Item, ShotInfo
from laica.core.scanner import scan_folder
from tests.helpers.sample_reference import MIXED_SINGLES, MIXED_STACKS

pytestmark = pytest.mark.samples

Folder = Callable[[str], Path]


def _read(folder: Path) -> tuple[list[Item], dict[str, ShotInfo]]:
    items = scan_folder(folder)
    shots: dict[str, ShotInfo] = {}
    for it in items:
        meta = read_metadata(it, folder)
        assert meta.shot is not None
        it.capture_time, it.shot = meta.capture_time, meta.shot
        shots[it.base_key] = meta.shot
    items.sort(key=lambda it: (it.capture_time, it.base_key))
    return items, shots


def test_hdr_types(sample_folder: Folder) -> None:
    _items, shots = _read(sample_folder("HDR"))
    assert len(shots) == 2
    for shot in shots.values():
        t = classify(shot)
        assert t.label == "HDR" and t.description == "In-camera HDR · 3 frames"
        assert any("CompositeImageMode" in e for e in shot.evidence)


def test_merge_types(sample_folder: Folder) -> None:
    _items, shots = _read(sample_folder("merge"))
    assert classify(shots["dscf9988"]).description == "Multiple exposure (light) · 4 frames"
    for k in ("dscf9984", "dscf9985", "dscf9986", "dscf9987"):
        assert classify(shots[k]).kind is TypeKind.PLAIN


def test_regular_burst_is_plain(sample_folder: Folder) -> None:
    _items, shots = _read(sample_folder("regular"))
    assert [classify(s).kind for s in shots.values()] == [TypeKind.PLAIN, TypeKind.PLAIN]


def test_mixed_types(sample_folder: Folder) -> None:
    _items, shots = _read(sample_folder("mixed"))
    assert len(shots) == 224
    for key, label in MIXED_SINGLES.items():
        assert classify(shots[key]).label == label, key
    assert classify(shots["dscf0585"]).description == "Panorama · 20 frames"
    assert classify(shots["dscf0586"]).description == "Panorama · 38 frames"
    for st in MIXED_STACKS:
        for key in st.members:
            kind = classify(shots[key]).kind
            # The hand-held panorama was shot as a CL burst: its frames are plain on their own.
            assert kind is (TypeKind.PLAIN if st.kind.value == "PANORAMA" else TypeKind.SEQUENCE_FRAME), key
