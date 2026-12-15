"""Calibration report for feature 010 (T039): describe a folder of the user's test photos and show
captions, search results with their scores, and the names ``name_from`` gives. testdata only.

    .venv/bin/python -m tests.tools.description_report testdata/mixed --cache <file.json> [--terms a,b,c]

The descriptions are cached in ``--cache`` (outside the photo folder) so that thresholds can be
tried again without describing the photos again. Nothing is written into the photo folder.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import time
from pathlib import Path

import numpy as np

from laica.core import text_search as ts
from laica.core.descriptions import (
    Description,
    DescriptionIndex,
    clean_caption,
    clean_detail,
    name_from,
    pack,
    unpack,
)
from laica.core.scanner import scan_folder
from laica.imaging import description_models as dm
from laica.imaging.decode_pool import DESCRIPTION_EDGE
from laica.imaging.previews import PreviewFailure, load_preview

TERMS = ["person", "dog", "cat", "car", "building", "tree", "flower", "sky", "food", "table", "chair",
         "window", "sofa", "carpet", "book", "plant", "water", "street", "night", "close up"]


def describe(folder: Path, cache: Path) -> dict[str, tuple[np.ndarray, str, str]]:
    data: dict[str, dict[str, str]] = json.loads(cache.read_text()) if cache.is_file() else {}
    items = sorted(scan_folder(folder), key=lambda it: it.base_key)
    t0, n = time.perf_counter(), 0
    for it in items:
        if it.base_key in data and "d" in data[it.base_key]:
            continue
        res = load_preview(it, folder, DESCRIPTION_EDGE)
        if isinstance(res, PreviewFailure):
            continue
        vec, cap, detail = dm.describe(res.image)
        data[it.base_key] = {"v": base64.b64encode(pack(vec)).decode(), "c": cap, "d": detail}
        n += 1
        if n % 20 == 0:
            cache.write_text(json.dumps(data))
            print(f"  {n} described, {(time.perf_counter() - t0) / n:.2f} s each", file=sys.stderr)
    cache.write_text(json.dumps(data))
    if n:
        print(f"described {n} photos, {(time.perf_counter() - t0) / n:.2f} s each", file=sys.stderr)
    return {k: (unpack(base64.b64decode(v["v"])), v["c"], v.get("d", "")) for k, v in data.items()}


def group_names(folder: Path, idx: DescriptionIndex) -> dict[str, tuple[str, str]]:
    """Content names of LAICA's suggested groups of the folder (as the window builds them)."""
    import dataclasses

    from laica.core.descriptions import GroupRef, content_names
    from laica.core.grouping import suggest
    from laica.core.metadata import read_metadata
    from laica.core.similarity import compute_descriptor

    items = [dataclasses.replace(it, capture_time=read_metadata(it, folder).capture_time)
             for it in sorted(scan_folder(folder), key=lambda it: it.base_key)]
    by_key = {it.base_key: it for it in items}
    desc = {}
    for it in items:
        res = load_preview(it, folder, 512)
        desc[it.base_key] = None if isinstance(res, PreviewFailure) else compute_descriptor(res.image)
    refs = []
    for g in suggest(items, desc).groups:
        t = by_key[g.members[0]].capture_time
        refs.append(GroupRef(g.id, tuple(g.members), t.strftime("%Y-%m-%d") if t else "",
                             t.strftime("%H-%M") if t else ""))
    return content_names(refs, idx)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--terms", default=",".join(TERMS))
    ap.add_argument("--captions", action="store_true", help="print every caption, its name and the detail")
    ap.add_argument("--groups", action="store_true", help="the content names of the suggested groups")
    args = ap.parse_args()
    if not str(args.folder.resolve()).startswith(str((Path.cwd() / "testdata").resolve())):
        raise SystemExit("testdata only")
    rows = describe(args.folder, args.cache)
    idx = DescriptionIndex()
    idx.add(Description(k, "", v, clean_caption(c), clean_detail(d)) for k, (v, c, d) in rows.items())
    if args.captions:
        for k in idx.keys:
            print(f"{k}: {idx.captions[k]}  →  {name_from(idx.captions[k])!r}\n      {idx.details[k]}")
    if args.groups:
        names = group_names(args.folder, idx)
        for gid, (name, src) in names.items():
            print(f"group {gid}: {name}  (from {src})")
    neutral = dm.text_vector(ts.NEUTRAL_PROMPT)
    raw_all = []
    for term in args.terms.split(","):
        t = dm.text_vector(ts.prompt_for(term))
        raw = idx.matrix @ t
        score = raw - idx.matrix @ neutral
        raw_all.append(raw)
        order = np.argsort(-score)[:10]
        found = ts.text_matches(idx, t, neutral, term)
        print(f"\n“{term}”: {len(found.matches)} matches (T_MATCH {ts.T_MATCH}, T_RAW {ts.T_RAW})")
        for i in order:
            k = idx.keys[i]
            print(f"   {score[i]:+.3f} raw {raw[i]:.3f}  {k}: {idx.captions[k]}")
    allraw = np.concatenate(raw_all)
    print(f"\nraw similarity over all terms: p50 {np.percentile(allraw, 50):.3f} p90 {np.percentile(allraw, 90):.3f}"
          f" p99 {np.percentile(allraw, 99):.3f}")
    sims = idx.matrix @ idx.matrix.T
    np.fill_diagonal(sims, np.nan)
    nearest = np.nanmax(sims, axis=1)
    print(f"nearest-photo similarity: p10 {np.percentile(nearest, 10):.3f} p50 {np.percentile(nearest, 50):.3f}"
          f" p90 {np.percentile(nearest, 90):.3f}")


if __name__ == "__main__":
    main()
