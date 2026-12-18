"""Folder helpers (feature 012, contracts/folder-order.md)."""

from __future__ import annotations

from pathlib import Path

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


def test_added_folders_keys_scope_and_order() -> None:
    """Feature 016: photos of added folders have absolute keys; they count only while added."""
    from laica.core.folders import Scope, in_scope, is_added, root_key

    root = root_key("/Volumes/USB/Shoot2")
    assert is_added("/volumes/usb/shoot2/img_1") and is_added("c:/photos/x") and not is_added("card2/img_1")
    assert in_scope("/volumes/usb/shoot2/img_1", Scope.TREE, [root])
    assert in_scope("/volumes/usb/shoot2/sub/img_1", Scope.TREE, [root])
    assert not in_scope("/volumes/usb/shoot2/sub/img_1", Scope.TOP, [root])
    assert not in_scope("/volumes/usb/shoot2/img_1", Scope.TREE, [])  # removed or not connected
    assert in_scope("card2/img_1", Scope.TREE, [])
    assert folder_order_key("") < folder_order_key("Card2") < folder_order_key("/Volumes/USB/Shoot2")


def test_scan_added_gives_absolute_names(tmp_path: Path) -> None:
    from laica.core.scanner import scan_added
    from tests.helpers.trees import Shot, make_tree

    root = make_tree(tmp_path / "Shoot2", [Shot("IMG_1"), Shot("sub/IMG_2")])
    res = scan_added(root)
    base = root.resolve().as_posix()
    assert sorted(it.base_key for it in res.items) == sorted([f"{base.lower()}/img_1", f"{base.lower()}/sub/img_2"])
    it = next(i for i in res.items if i.display_name == "IMG_2")
    assert it.files[0].name == f"{base}/sub/IMG_2.JPG" and it.subfolder == f"{base}/sub"
    assert (tmp_path / "anything" / it.files[0].name) == Path(f"{base}/sub/IMG_2.JPG")  # joins stay valid
    assert res.directories == [base, f"{base}/sub"]
