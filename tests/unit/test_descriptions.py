"""Descriptions: packing, the index, captions and content names (feature 010, T032)."""

from __future__ import annotations

import numpy as np
import pytest

from laica.core.descriptions import (
    Description,
    DescriptionIndex,
    GroupRef,
    clean_caption,
    clean_detail,
    content_names,
    name_from,
    pack,
    unpack,
)
from tests.helpers.descriptions import axis, toward


def test_pack_round_trip_and_size() -> None:
    v = toward(axis(5), 0.6)
    assert len(pack(v)) == 1024 and float(unpack(pack(v)) @ v) > 0.999
    with pytest.raises(ValueError):
        pack(np.ones(10))


def test_index_add_and_replace() -> None:
    idx = DescriptionIndex()
    idx.add([Description("a", "s", axis(1), "A."), Description("b", "s", axis(2), "B.")])
    idx.add([Description("a", "s2", axis(3), "A2.")])
    assert idx.keys == ["a", "b"] and idx.matrix.shape == (2, 512)
    assert float(idx.vector_of("a") @ axis(3)) == pytest.approx(1.0)  # type: ignore[operator]
    assert idx.caption_of("a") == "A2." and "b" in idx and "c" not in idx


@pytest.mark.parametrize(("raw", "clean"), [
    ("a dog on a beach", "A dog on a beach."),
    ("  two  cats</s> ", "Two cats."),
    ("", ""),
    ("What is this?", "What is this?"),
])
def test_clean_caption(raw: str, clean: str) -> None:
    assert clean_caption(raw) == clean


@pytest.mark.parametrize(("caption", "name"), [
    ("A woman standing on a beach at sunset.", "Woman on a beach at sunset"),
    ("Two dogs playing in the snow.", "Two dogs playing in the snow"),
    ("A man is riding a bike down a street.", "Man riding a bike down a street"),
    ("There is a red car parked on the street.", "Red car parked on the street"),
    ("The image shows a wedding cake with flowers.", "Wedding cake with flowers"),
    ("A close up of a flower.", "Flower"),
    ("A group of people sitting at a table, eating.", "Group of people at a table"),
    ("A bride and groom dancing.", "Bride and groom dancing"),
    ("A plate of food on a table.", "Plate of food on a table"),
    ("A city skyline at night.", "City skyline at night"),
    ("A bird flying over the ocean while the sun sets.", "Bird flying over the ocean"),
    ("A mountain landscape with a lake and trees in the background.", "Mountain landscape with a lake and trees"),
    ("A.", ""),
    ("The.", ""),
    ("", ""),
])
def test_name_from(caption: str, name: str) -> None:
    assert name_from(caption) == name


def _index(rows: dict[str, tuple[np.ndarray, str]]) -> DescriptionIndex:
    idx = DescriptionIndex()
    idx.add(Description(k, "s", v, c) for k, (v, c) in rows.items())
    return idx


def test_content_names_use_the_most_typical_photo_and_wait_for_all() -> None:
    beach = axis(10)
    idx = _index({
        "a1": (toward(beach, 0.95, 20), "A woman on a beach."),
        "a2": (toward(beach, 0.99, 21), "A beach at sunset."),
        "a3": (toward(beach, 0.90, 22), "A dog running."),
        "b1": (axis(30), "A wedding cake."),
    })
    groups = [GroupRef("g1", ("a1", "a2", "a3"), "d", "09-00"), GroupRef("g2", ("b1", "b2"), "d", "10-00")]
    names = content_names(groups, idx)
    assert names == {"g1": ("Beach at sunset", "a2")}  # g2: b2 not described yet


def test_content_names_wait_for_the_sentences_of_every_member() -> None:
    """Feature 011, two passes: a member with only its vector has no sentence yet; no name."""
    idx = _index({"a1": (axis(10), "A beach at sunset.")})
    idx.add([Description("a2", "s", axis(10), None)])
    groups = [GroupRef("g1", ("a1", "a2"), "d", "09-00")]
    assert content_names(groups, idx) == {}
    idx.set_caption("a2", "A beach.", "")
    assert content_names(groups, idx)["g1"][0] in {"Beach at sunset", "Beach"}


def test_equal_names_get_the_time_when_no_word_tells_them_apart() -> None:
    idx = _index({"a": (axis(1), "A beach."), "b": (axis(1), "The beach."), "c": (axis(1), "A beach.")})
    groups = [GroupRef("g1", ("a",), "d1", "09-00"), GroupRef("g2", ("b",), "d1", "10-00"),
              GroupRef("g3", ("c",), "d2", "11-00")]
    names = content_names(groups, idx)
    # unique in the whole folder, also across days and when not neighbours
    assert [names[g][0] for g in ("g1", "g2", "g3")] == ["Beach · 09-00", "Beach · 10-00", "Beach · 11-00"]


def test_equal_names_get_a_distinguishing_word_from_the_detailed_descriptions() -> None:
    idx = DescriptionIndex()
    idx.add([
        Description("a1", "s", axis(1), "A rug on a wooden floor.", "A rug with a checkered pattern on a floor."),
        Description("a2", "s", axis(1), "A rug on a wooden floor.", "A checkered rug in a room."),
        Description("b1", "s", axis(1), "A rug on a wooden floor.", "A grey rug with a dog lying on it."),
        Description("b2", "s", axis(1), "A rug on a wooden floor.", "A dog sleeping on a grey rug."),
        Description("c1", "s", axis(1), "A rug on a wooden floor.", "A rug on a floor."),
    ])
    groups = [GroupRef("g1", ("a1", "a2"), "d", "09-00"), GroupRef("g2", ("b1", "b2"), "d", "10-00"),
              GroupRef("g3", ("c1",), "d", "11-00")]
    names = {g: n for g, (n, _src) in content_names(groups, idx).items()}
    assert names["g1"] == "Rug on a wooden floor · checkered"
    assert names["g2"] == "Rug on a wooden floor · grey"  # in both photos, first in the description
    assert names["g3"] == "Rug on a wooden floor · 11-00"  # nothing of its own


def test_names_that_still_repeat_are_numbered() -> None:
    idx = _index({"a": (axis(1), "A beach."), "b": (axis(1), "A beach.")})
    groups = [GroupRef("g1", ("a",), "d1", "09-00"), GroupRef("g2", ("b",), "d2", "09-00")]
    names = content_names(groups, idx)
    assert names["g1"][0] == "Beach · 09-00" and names["g2"][0] == "Beach · 09-00 (2)"


def test_clean_detail_drops_the_image_shows() -> None:
    assert clean_detail("The image shows a close up of a rug.  The rug is grey") == "A close up of a rug. The rug is grey."
    assert clean_detail("") == ""
    assert clean_detail("A dog.") == "A dog."


def test_index_keeps_the_detail() -> None:
    idx = DescriptionIndex()
    idx.add([Description("a", "s", axis(1), "A rug.", "A grey rug on a floor.")])
    assert idx.detail_of("a") == "A grey rug on a floor." and "grey" in idx.text_of("a")
    assert idx.detail_of("b") is None


def test_equal_names_in_different_folders_stay_plain() -> None:
    """Feature 012: names are unique per folder; the folder label in front tells folders apart."""
    idx = _index({"a/x": (axis(1), "A beach."), "b/y": (axis(1), "A beach."), "b/z": (axis(1), "A beach.")})
    groups = [GroupRef("g1", ("a/x",), "d", "09-00"), GroupRef("g2", ("b/y",), "d", "10-00"),
              GroupRef("g3", ("b/z",), "d", "11-00")]
    names = content_names(groups, idx)
    assert names["g1"][0] == "Beach"  # alone in its folder
    assert {names["g2"][0], names["g3"][0]} == {"Beach · 10-00", "Beach · 11-00"}
