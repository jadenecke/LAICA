"""Image types and stacks of a folder, for checking and calibrating (feature 004, T004 / T052).

    python -m tests.tools.stack_report /path/to/folder [--expect mixed] [--types]

Reads the photos headless (nothing is written, the catalog is not used), recognises the stacks
the way LAICA does — camera markings, then the suggested panoramas and brackets, with the
panorama shifts measured from 512 px previews — and prints:

* every stack: kind, origin, first / last file, frame count, cover;
* with ``--types`` every photo's type and the camera markings behind it;
* the measured span of each panorama candidate run (for tuning ``PANO_*``);
* with ``--expect mixed`` the differences to the quickstart reference list (testdata/mixed).

The output contains file names and numbers only.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageOps

from laica.core.imagetypes import classify
from laica.core.metadata import read_metadata
from laica.core.models import Item, PanoPair, Stack
from laica.core.panorama import measure_shift, to_grey
from laica.core.scanner import scan_folder
from laica.core.similarity import Descriptor, compute_descriptor
from laica.core.stacks import Frame, pano_pairs_needed, recognise


def _read(folder: Path) -> list[Item]:
    items = scan_folder(folder)
    for it in items:
        meta = read_metadata(it, folder)
        it.capture_time, it.shot = meta.capture_time, meta.shot
    items.sort(key=lambda it: (it.capture_time is None, it.capture_time, it.base_key))
    return items


def _preview(folder: Path, it: Item) -> Image.Image:
    img = Image.open(folder / it.preview_source.name)
    img.draft("RGB", (512, 512))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((512, 512))
    return img


def analyse(folder: Path) -> tuple[list[Item], list[Stack], dict[tuple[str, str], PanoPair]]:
    items = _read(folder)
    by_key = {it.base_key: it for it in items}
    frames = [Frame(it.base_key, it.capture_time, it.display_name, it.shot) for it in items]
    previews: dict[str, Image.Image] = {}

    def preview(key: str) -> Image.Image:
        if key not in previews:
            previews[key] = _preview(folder, by_key[key])
        return previews[key]

    camera = recognise(frames, folder=str(folder), patterns=False)
    pairs: dict[tuple[str, str], PanoPair] = {}
    for a, b in pano_pairs_needed(frames, camera):
        s = measure_shift(to_grey(preview(a)), to_grey(preview(b)))
        pairs[(a, b)] = PanoPair(a, b, "", "", s.dx, s.dy, s.peak)
    descriptors: dict[str, Descriptor | None] = {k: compute_descriptor(preview(k)) for k in by_key}
    found = recognise(frames, folder=str(folder), descriptors=descriptors, pano_pairs=pairs)
    return items, found, pairs


def _name(items: dict[str, Item], key: str) -> str:
    it = items.get(key)
    return it.display_name if it is not None else key


def report(folder: Path, expect: str | None = None, types: bool = False, out=sys.stdout) -> int:  # noqa: ANN001
    items, found, pairs = analyse(folder)
    by_key = {it.base_key: it for it in items}
    print(f"{folder}: {len(items)} photos, {len(found)} stacks", file=out)
    for st in found:
        print(f"  {st.kind.value:<17} {st.origin.value:<9} {_name(by_key, st.members[0])}–"
              f"{_name(by_key, st.members[-1])}  {len(st.members):>3} frames  cover {_name(by_key, st.cover)}",
              file=out)
    if types:
        stack_of = {k: st for st in found for k in st.members}
        for it in items:
            t = classify(it.shot, stack_of.get(it.base_key))
            evidence = "; ".join(it.shot.evidence) if it.shot is not None else ""
            print(f"  {it.display_name:<10} {t.label or '-':<6} {t.description:<40} {evidence}", file=out)
    # Panorama candidate runs: the measured span (calibration of PANO_*).
    runs: list[list[PanoPair]] = []
    for (a, _b), p in pairs.items():
        if runs and runs[-1][-1].b == a:
            runs[-1].append(p)
        else:
            runs.append([p])
    if runs:
        print("panorama candidate runs (span along / across, weakest peak):", file=out)
    for run in runs:
        sx, sy = sum(p.dx for p in run), sum(p.dy for p in run)
        print(f"  {_name(by_key, run[0].a)}–{_name(by_key, run[-1].b)}  {len(run) + 1:>3} frames  "
              f"dx {sx:+.2f}  dy {sy:+.2f}  min peak {min(p.peak for p in run):.3f}", file=out)
    if expect != "mixed":
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from tests.helpers.sample_reference import MIXED_STACKS

    expected = {e.members: e for e in MIXED_STACKS}
    got = {st.members: st for st in found}
    problems = 0
    for members, e in expected.items():
        st = got.get(members)
        if st is None or st.kind is not e.kind or st.origin is not e.origin or (e.cover and st.cover != e.cover):
            problems += 1
            print(f"  MISSING / DIFFERENT: {e.kind.value} {members[0]}–{members[-1]}"
                  + (f" (found {st.kind.value} {st.origin.value} cover {st.cover})" if st else ""), file=out)
    for members, st in got.items():
        if members not in expected:
            problems += 1
            print(f"  EXTRA: {st.kind.value} {st.origin.value} {members[0]}–{members[-1]}", file=out)
    print(f"reference list: {len(expected) - problems if problems <= len(expected) else 0} of {len(expected)} "
          f"stacks as expected, {problems} difference(s)", file=out)
    return 1 if problems else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--expect", choices=["mixed"], default=None)
    parser.add_argument("--types", action="store_true")
    args = parser.parse_args(argv)
    return report(args.folder, args.expect, args.types)


if __name__ == "__main__":
    sys.exit(main())
