"""Face recognition quality on real photos, for calibration (feature 005, T047 / T050).

    python -m tests.tools.people_report testdata/people [--train 1] [--sweep]

Expects ``<root>/expected.json``: ``{"<folder>/<file name>": ["Anna", "Ben"], ...}`` (relative to
``<root>``; photos not listed are taken to show nobody of interest). Folders are the direct
sub-folders of ``<root>`` in name order. The first ``--train`` folders are named from the list
(as the user would name clusters); the others are recognised and compared with the list.

Runs headless in memory; nothing is written to LAICA's data or to the photo folders. Prints numbers and file names only.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from laica.core import faces as fz
from laica.core.metadata import read_metadata
from laica.core.models import ExampleFace, Face, FaceState, Person
from laica.core.scanner import scan_folder
from laica.imaging.decode_pool import face_batch_task


def analyse(folder: Path) -> list[tuple[str, list[Face]]]:
    """Faces per photo (file name of the preview source → faces)."""
    items = scan_folder(folder)
    for it in items:
        it.orientation = read_metadata(it, folder).orientation
    out = []
    n = 0
    for key, signature, found in face_batch_task(items, folder):
        it = next(i for i in items if i.base_key == key)
        faces = []
        for f in found or []:
            n += 1
            faces.append(Face(n, str(folder), key, signature, f.box, f.landmarks, f.score, f.vector, f.crop))
        out.append((it.preview_source.name, faces))
    return out


def name_from_list(photos: list[tuple[str, list[Face]]], folder: str, expected: dict[str, list[str]]
                   ) -> dict[str, list[bytes]]:
    """Training: a photo with exactly one expected person and one face names that face."""
    vectors: dict[str, list[bytes]] = defaultdict(list)
    for name, faces in photos:
        who = expected.get(f"{folder}/{name}", [])
        if len(who) == 1 and len(faces) == 1:
            vectors[who[0]].append(faces[0].vector)
    return vectors


def evaluate(photos: list[tuple[str, list[Face]]], folder: str, expected: dict[str, list[str]],
             examples: dict[str, list[ExampleFace]], names: dict[str, str]) -> dict[str, list[int]]:
    """Per person: [correct photos, missed photos, wrong photos]."""
    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    all_faces = [f for _n, fs in photos for f in fs]
    suggested = {f.id: f for f in fz.suggest(all_faces, examples, set())}
    for name, faces in photos:
        truth = set(expected.get(f"{folder}/{name}", []))
        got = {names[s.person_id] for f in faces if (s := suggested.get(f.id)) is not None
               and s.state is FaceState.SUGGESTED and s.person_id}
        for person in truth | got:
            if person in truth and person in got:
                stats[person][0] += 1
            elif person in truth:
                stats[person][1] += 1
            else:
                stats[person][2] += 1
    return stats


def report(root: Path, train: int = 1, sweep: bool = False, out=sys.stdout) -> int:  # noqa: ANN001
    expected: dict[str, list[str]] = json.loads((root / "expected.json").read_text())
    folders = sorted(p for p in root.iterdir() if p.is_dir())
    if len(folders) <= train:
        print("Need more folders than --train", file=out)
        return 2
    analysed = {f.name: analyse(f) for f in folders}
    total_faces = sum(len(fs) for photos in analysed.values() for _n, fs in photos)
    print(f"{len(folders)} folders, {total_faces} faces found", file=out)
    vectors: dict[str, list[bytes]] = defaultdict(list)
    for f in folders[:train]:
        for person, vs in name_from_list(analysed[f.name], f.name, expected).items():
            vectors[person].extend(vs)
    persons = {name: Person(f"p{i}", name) for i, name in enumerate(sorted(vectors))}
    names = {p.id: name for name, p in persons.items()}
    examples = {persons[name].id: [ExampleFace(persons[name].id, vs[i])
                                   for i in fz.choose_examples(vs)] for name, vs in vectors.items()}
    print(f"trained on {', '.join(f.name for f in folders[:train])}: "
          + ", ".join(f"{n} ({len(v)} faces)" for n, v in sorted(vectors.items())), file=out)

    def run() -> tuple[int, int, int]:
        c = m = w = 0
        for f in folders[train:]:
            for _person, (a, b, d) in evaluate(analysed[f.name], f.name, expected, examples, names).items():
                c, m, w = c + a, m + b, w + d
        return c, m, w

    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for f in folders[train:]:
        for person, s in evaluate(analysed[f.name], f.name, expected, examples, names).items():
            for i in range(3):
                stats[person][i] += s[i]
    for person, (c, m, w) in sorted(stats.items()):
        print(f"  {person:<20} correct {c:>4}  missed {m:>4}  wrong {w:>4}", file=out)
    c, m, w = run()
    found = c / (c + m) if c + m else 0.0
    wrong = w / (c + w) if c + w else 0.0
    print(f"found {found:.0%} (target ≥ 90 %), wrong {wrong:.1%} (target ≤ 2 %)", file=out)
    if sweep:
        print("sweep MATCH_SIM × MATCH_MARGIN → found / wrong:", file=out)
        old = (fz.MATCH_SIM, fz.MATCH_MARGIN)
        try:
            for sim in np.arange(0.35, 0.66, 0.05):
                cells = []
                for margin in (0.0, 0.04, 0.08, 0.12):
                    fz.MATCH_SIM, fz.MATCH_MARGIN = float(sim), margin
                    c, m, w = run()
                    cells.append(f"{(c / (c + m) if c + m else 0):.0%}/{(w / (c + w) if c + w else 0):.1%}")
                print(f"  sim {sim:.2f}: " + "  ".join(f"m{mg:.2f} {cell}" for mg, cell in
                                                     zip((0.0, 0.04, 0.08, 0.12), cells, strict=True)), file=out)
        finally:
            fz.MATCH_SIM, fz.MATCH_MARGIN = old
    return 0 if found >= 0.9 and wrong <= 0.02 else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path)
    parser.add_argument("--train", type=int, default=1)
    parser.add_argument("--sweep", action="store_true")
    args = parser.parse_args(argv)
    return report(args.root, args.train, args.sweep)


if __name__ == "__main__":
    sys.exit(main())
