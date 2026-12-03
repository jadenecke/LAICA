"""The user's camera samples (feature 004, SC-001; opt-in: testdata/ is not committed).

Types (T017) come from the metadata pass; stacks (T032, T047) from ``laica.core.stacks``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from laica.core.imagetypes import TypeKind, classify
from laica.core.metadata import read_metadata
from laica.core.models import Item, ShotInfo, Stack, StackOrigin
from laica.core.scanner import scan_folder
from laica.core.stacks import Frame, recognise
from tests.helpers.sample_reference import MERGE_STACK, MIXED_SINGLES, MIXED_STACKS, ExpectedStack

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


# -- stacks (T032 camera stacks, T047 suggestions) ---------------------------------------------


def _stacks(folder: Path, patterns: bool = False) -> list[Stack]:
    items, _shots = _read(folder)
    frames = [Frame(it.base_key, it.capture_time, it.display_name, it.shot) for it in items]
    return recognise(frames, folder=str(folder), patterns=patterns)


def _check(found: list[Stack], expected: list[ExpectedStack]) -> None:
    by_members = {st.members: st for st in found}
    for exp in expected:
        st = by_members.get(exp.members)
        assert st is not None, f"missing {exp.kind.value} {exp.members[0]}–{exp.members[-1]}"
        assert st.kind is exp.kind and st.origin is exp.origin, (exp.members[0], st.kind, st.origin)
        if exp.cover is not None:
            assert st.cover == exp.cover, (exp.members[0], st.cover)


def test_merge_stack(sample_folder: Folder) -> None:
    found = _stacks(sample_folder("merge"))
    _check(found, [MERGE_STACK])
    assert len(found) == 1


def test_hdr_and_regular_have_no_stacks(sample_folder: Folder) -> None:
    assert _stacks(sample_folder("HDR")) == []
    assert _stacks(sample_folder("regular")) == []


def test_mixed_camera_stacks(sample_folder: Folder) -> None:
    found = _stacks(sample_folder("mixed"))
    camera = [e for e in MIXED_STACKS if e.origin is StackOrigin.CAMERA]
    _check(found, camera)
    assert len(found) == len(camera) == 20
    stacked = {k for st in found for k in st.members}
    assert not stacked & set(MIXED_SINGLES)


def test_mixed_reference_list_with_suggestions(sample_folder: Folder) -> None:
    """T047: the whole quickstart reference list, the hand-held panorama included."""
    from PIL import Image, ImageOps

    from laica.core.models import PanoPair
    from laica.core.panorama import measure_shift, to_grey
    from laica.core.similarity import compute_descriptor
    from laica.core.stacks import pano_pairs_needed

    folder = sample_folder("mixed")
    items, _shots = _read(folder)
    frames = [Frame(it.base_key, it.capture_time, it.display_name, it.shot) for it in items]
    by_key = {it.base_key: it for it in items}
    thumbs: dict[str, Image.Image] = {}

    def thumb(key: str) -> Image.Image:
        if key not in thumbs:
            img = Image.open(folder / by_key[key].preview_source.name)
            img.draft("RGB", (512, 512))
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((512, 512))
            thumbs[key] = img
        return thumbs[key]

    camera = recognise(frames, folder="m", patterns=False)
    pairs = {}
    for a, b in pano_pairs_needed(frames, camera):
        s = measure_shift(to_grey(thumb(a)), to_grey(thumb(b)))
        pairs[(a, b)] = PanoPair(a, b, "", "", s.dx, s.dy, s.peak)
    descriptors = {k: compute_descriptor(thumb(k)) for k in by_key}
    found = recognise(frames, folder="m", descriptors=descriptors, pano_pairs=pairs)
    _check(found, MIXED_STACKS)
    assert len(found) == 21 and sum(len(st.members) for st in found) == 185
    assert len(by_key) - 185 == len(MIXED_SINGLES) == 39
