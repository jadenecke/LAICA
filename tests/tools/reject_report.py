"""Calibration report for suggested rejects (feature 006, T054 / T057).

Measures the photos of one or more folders headless (like the app's background analysis) and
compares the suggestions with a labelled list::

    python -m tests.tools.reject_report testdata/rejects [more folders] --expect testdata/rejects/expected.json

``expected.json`` maps a photo's file stem (e.g. ``"DSCF1234"``) to a list of reasons
(``["BLURRED"]``, ``["BLACK"]``, …) or to ``"keep"`` for a photo that must not be suggested.
Photos not listed are reported but not scored. Prints found / missed / wrongly suggested per
reason for both levels, SC-001 (clear failures found) and SC-002 (kept photos suggested), and a
sweep of the main sharpness limits. Faces and stacks are not used here (single photos only).
Nothing is written anywhere.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

from laica.core import quality as Q
from laica.core import rejects as R
from laica.core.scanner import scan_folder
from laica.imaging.decode_pool import quality_batch_task


def measure_folders(folders: list[Path]) -> dict[str, Q.QualityMeasure]:
    out: dict[str, Q.QualityMeasure] = {}
    for folder in folders:
        items = scan_folder(folder)
        for i in range(0, len(items), 16):
            for key, _sig, blob in quality_batch_task(items[i:i + 16], folder):
                if blob is not None:
                    out[Path(key).stem.lower()] = Q.unpack(blob)
    return out


def score(measures: dict[str, Q.QualityMeasure], expected: dict[str, object], level: R.Level) -> dict[str, float]:
    found = missed = wrong = kept_suggested = kept = failed = 0
    per: Counter[str] = Counter()
    for stem, want in expected.items():
        m = measures.get(stem.lower())
        if m is None:
            continue
        got = {h.reason.value for h in R.judge(m, level=level)}
        if want == "keep":
            kept += 1
            kept_suggested += bool(got)
            for r in got:
                per[f"wrong {r}"] += 1
            continue
        failed += 1
        want_set = set(want) if isinstance(want, list) else {str(want)}
        if got & want_set:
            found += 1
            for r in got & want_set:
                per[f"found {r}"] += 1
        else:
            missed += 1
            for r in want_set:
                per[f"missed {r}"] += 1
        wrong += len(got - want_set)
    print(f"  level {level.value}: failures found {found}/{failed}"
          f" ({100 * found / max(failed, 1):.0f} %, SC-001 ≥ 90 %), kept photos suggested {kept_suggested}/{kept}"
          f" ({100 * kept_suggested / max(kept, 1):.1f} %, SC-002 ≤ 3 %)")
    for k, v in sorted(per.items()):
        print(f"    {k:22s} {v}")
    return {"found": found / max(failed, 1), "kept_suggested": kept_suggested / max(kept, 1)}


def sweep(measures: dict[str, Q.QualityMeasure], expected: dict[str, object]) -> None:
    base = R.LIMITS[R.Level.CAUTIOUS]
    print("\n  sweep of blur_peak (cautious):")
    for v in (0.08, 0.10, 0.12, 0.15, 0.18, 0.22, 0.28):
        R.LIMITS[R.Level.CAUTIOUS] = replace(base, blur_peak=v)
        print(f"   blur_peak {v:.2f}:", end="")
        score(measures, expected, R.Level.CAUTIOUS)
    R.LIMITS[R.Level.CAUTIOUS] = base


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--expect", type=Path, required=True)
    ap.add_argument("--no-sweep", action="store_true")
    args = ap.parse_args()
    expected = json.loads(args.expect.read_text())
    measures = measure_folders(args.folders)
    print(f"{len(measures)} photos measured, {len(expected)} labelled")
    print("\nunlabelled photos LAICA would suggest (cautious):")
    for stem, m in sorted(measures.items()):
        if stem not in {k.lower() for k in expected}:
            hits = R.judge(m)
            if hits:
                print(f"  {stem}: " + "; ".join(f"{h.label} — {h.detail}" for h in hits))
    print()
    for level in (R.Level.CAUTIOUS, R.Level.NORMAL):
        score(measures, expected, level)
    if not args.no_sweep:
        sweep(measures, expected)


if __name__ == "__main__":
    main()
