"""Folder helpers (feature 012, contracts/folder-order.md)."""

from __future__ import annotations

from laica.core.folders import (
    folder_labels,
    folder_order_key,
    heading_name,
    natural_key,
    subfolder_of,
)


def test_subfolder_of() -> None:
    assert subfolder_of("IMG_1.JPG") == ""
    assert subfolder_of("B/C/IMG_1.JPG") == "B/C"
    assert subfolder_of("b/c/img_1") == "b/c"


def test_natural_order() -> None:
    assert natural_key("Card2") < natural_key("Card10")
    assert natural_key("card2") == natural_key("Card2")


def test_folder_order_own_photos_first_then_depth_first() -> None:
    paths = ["B", "A/x", "", "Card10", "A", "Card2", "a"]
    ordered = sorted(paths, key=folder_order_key)
    assert ordered[0] == ""
    assert ordered.index("A") < ordered.index("A/x") < ordered.index("B")
    assert ordered.index("Card2") < ordered.index("Card10")
    assert ordered.index("A") < ordered.index("a")  # same natural key: exact name breaks the tie


def test_heading_name() -> None:
    assert heading_name("B/C") == "B › C"
    assert heading_name("", "Shoot") == "Shoot"


def test_labels_last_part_unless_it_clashes() -> None:
    labels = folder_labels(["", "Card10", "Card10/Detail", "Card2/Detail", "Other"])
    assert "" not in labels
    assert labels["Card10"] == "Card10"
    assert labels["Other"] == "Other"
    assert labels["Card10/Detail"] == "Card10 › Detail"
    assert labels["Card2/Detail"] == "Card2 › Detail"


def test_item_subfolder_from_its_first_file() -> None:
    from laica.core.models import FileRole, ImageFile, Item

    own = Item("img_1", "IMG_1", [ImageFile("IMG_1.JPG", FileRole.JPEG, 1, 1)])
    deep = Item("b/c/img_1", "IMG_1", [ImageFile("B/C/IMG_1.JPG", FileRole.JPEG, 1, 1)])
    assert own.subfolder == "" and deep.subfolder == "B/C"
