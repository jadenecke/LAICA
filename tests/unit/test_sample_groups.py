"""The quickstart grouping sample (feature 003, T055): the rules give the groups in groups.json."""

from __future__ import annotations

import json
from pathlib import Path

from laica.core.grouping import suggest
from laica.core.metadata import read_metadata
from laica.core.scanner import scan_folder
from laica.core.similarity import Descriptor
from laica.imaging.decode_pool import descriptor_batch_task
from tests.tools.make_sample_folder import make_groups_folder


def test_sample_folder_groups_as_documented(tmp_path: Path) -> None:
    folder = make_groups_folder(tmp_path / "groups", size=(480, 320))
    expected = json.loads((folder / "groups.json").read_text())["groups"]
    items = scan_folder(folder)
    for it in items:
        it.capture_time = read_metadata(it, folder).capture_time
    rows = descriptor_batch_task(items, folder, str(tmp_path / "cache"))
    descs = {k: Descriptor.from_bytes(b) if b else None for k, _sig, b in rows}
    groups = [list(g.members) for g in suggest(items, descs).groups]
    assert groups == expected
    sizes = [len(g) for g in expected]
    assert sizes[:4] == [12, 6, 4, 3]
    assert len([g for g in expected if g[0].startswith("pan")]) > 1  # the pan does not chain
    assert sum(1 for g in expected if g[0].startswith("single")) == 8
    assert expected[-1][0].startswith("duck")
