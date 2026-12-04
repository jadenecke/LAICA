"""Calibration report for subjects and objects (feature 007, T044 / T045).

Analyses the photos of one or more folders headless (like the app's background analysis) and
compares them with a labelled list::

    python -m tests.tools.subject_report testdata/subjects [more folders] --expect testdata/subjects/expected.json

Only folders inside the project's ``testdata/`` are accepted (never private photo folders).

``expected.json`` maps a photo's file stem to an object::

    {"DSCF1234": {"subject": "soft", "objects": ["dog"]},
     "DSCF1235": {"subject": "sharp"},
     "DSCF1236": {"subject": "none"}}

``subject``: ``"soft"`` (a non-person subject out of focus while something else is sharp — should
be suggested), ``"sharp"`` (must not be suggested), ``"none"`` (no clear subject). ``objects``:
the kinds clearly visible (≥ a tenth of the width). Prints SC-001 (soft subjects found, sharp ones
suggested), SC-003 (objects found, photos with a wrong object) and sweeps ``subject_soft``. Nothing
is written anywhere.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import replace
from pathlib import Path

from laica.core import quality as Q
from laica.core import rejects as R
from laica.core import subjects as S
from laica.core.scanner import scan_folder
from laica.imaging.decode_pool import quality_batch_task, subject_batch_task, subject_focus_task

ROOT = Path(__file__).resolve().parents[2]


def _inside_testdata(folder: Path) -> bool:
    try:
        folder.resolve().relative_to((ROOT / "testdata").resolve())
        return True
    except ValueError:
        return False


Row = tuple[Q.QualityMeasure, S.SubjectInfo, float | None]


def analyse(folders: list[Path]) -> dict[str, Row]:
    out: dict[str, Row] = {}
    for folder in folders:
        items = scan_folder(folder)
        by_key = {it.base_key: it for it in items}
        measures = {k: Q.unpack(b) for k, _s, b in quality_batch_task(items, folder) if b is not None}
        for key, _sig, blob in subject_batch_task(items, folder):
            if blob is None or key not in measures:
                continue
            info = S.unpack(blob)
            focus = None
            if info.clear and info.box is not None:
                res = subject_focus_task(by_key[key], folder, info.box,
                                         info.mask)
                focus = res[2] if res is not None else None
            out[Path(key).stem.lower()] = (measures[key], info, focus)
    return out


def _judge(row: Row, level: R.Level) -> set[str]:
    m, info, focus = row
    subject = (R.SubjectBox(info.box, info.subject_name, focus)
               if info.clear and info.box is not None else None)
    return {h.reason.value for h in R.judge(m, level=level, subject=subject)}


def score(rows: dict[str, Row], expected: dict[str, dict[str, object]], level: R.Level) -> None:
    soft = soft_found = sharp = sharp_flagged = 0
    for stem, want in expected.items():
        row = rows.get(stem.lower())
        if row is None:
            continue
        got = _judge(row, level)
        if want.get("subject") == "soft":
            soft += 1
            soft_found += "SUBJECT_SOFT" in got
        elif want.get("subject") in ("sharp", "none"):
            sharp += 1
            sharp_flagged += bool(got & {"SUBJECT_SOFT", "BLURRED"})
    print(f"  level {level.value}: soft subjects found {soft_found}/{soft} ({100 * soft_found / max(soft, 1):.0f} %,"
          f" SC-001 ≥ 80 %), sharp / no subject suggested {sharp_flagged}/{sharp}"
          f" ({100 * sharp_flagged / max(sharp, 1):.1f} %, SC-001 ≤ 3 %)")


def objects_score(rows: dict[str, Row], expected: dict[str, dict[str, object]]) -> None:
    wanted = found = photos = wrong_photos = 0
    for stem, want in expected.items():
        row = rows.get(stem.lower())
        objs = want.get("objects")
        if row is None or not isinstance(objs, list):
            continue
        photos += 1
        names = {o.name for o in row[1].objects}
        wanted += len(objs)
        found += len(set(objs) & names)
        wrong_photos += bool(names - set(objs))
    print(f"  objects found {found}/{wanted} ({100 * found / max(wanted, 1):.0f} %, SC-003 ≥ 85 %), "
          f"photos with a wrong object {wrong_photos}/{photos} ({100 * wrong_photos / max(photos, 1):.1f} %, < 5 %)")


def sweep(rows: dict[str, Row], expected: dict[str, dict[str, object]]) -> None:
    base = R.LIMITS[R.Level.CAUTIOUS]
    print("\n  sweep of subject_soft (cautious):")
    for v in (0.20, 0.25, 0.30, 0.35, 0.40, 0.45):
        R.LIMITS[R.Level.CAUTIOUS] = replace(base, subject_soft=v)
        print(f"   subject_soft {v:.2f}:", end="")
        score(rows, expected, R.Level.CAUTIOUS)
    R.LIMITS[R.Level.CAUTIOUS] = base


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--expect", type=Path, required=True)
    ap.add_argument("--no-sweep", action="store_true")
    args = ap.parse_args()
    outside = [f for f in args.folders if not _inside_testdata(f)]
    if outside:
        print(f"Only folders inside {ROOT / 'testdata'} are allowed: {', '.join(map(str, outside))}", file=sys.stderr)
        return 2
    expected = json.loads(args.expect.read_text())
    rows = analyse(args.folders)
    print(f"{len(rows)} photos analysed, {len(expected)} labelled\n")
    for stem, (_m, info, focus) in sorted(rows.items()):
        subj = (f"{info.subject_name or 'subject'} {info.area:.2f}" if info.clear else "no subject")
        f = "—" if focus is None or math.isnan(focus) else f"{focus:.2f}"
        print(f"  {stem}: {subj}, focus {f}, objects {info.counts()}, reasons {sorted(_judge(rows[stem], R.Level.CAUTIOUS))}")
    print()
    for level in (R.Level.CAUTIOUS, R.Level.NORMAL):
        score(rows, expected, level)
    objects_score(rows, expected)
    if not args.no_sweep:
        sweep(rows, expected)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
