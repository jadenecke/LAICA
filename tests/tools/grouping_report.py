"""Grouping quality report (feature 003, SC-001): your corrected groups vs LAICA's suggestion.

    python -m tests.tools.grouping_report /path/to/shoot [--db path/to/sessions.sqlite3]

Open the shoot in LAICA, let the grouping finish, correct the groups until each one is exactly
one series, close LAICA, then run this. The catalog is opened read-only; nothing is changed.

It reads your groups (the truth), recomputes LAICA's untouched suggestion from the cached
analysis (no photo is decoded), and prints:

* wrongly joined: share of suggested groups that mix photos of two or more of your series
  (target ≤ 2 %);
* kept or repairable: share of your series that the suggestion kept whole, or split only into
  neighbouring pieces that merges repair (target ≥ 80 %);
* every wrong join and the splits, with file names, time gaps, similarity scores and the rule
  that decided, so the thresholds in ``laica.core.grouping`` can be tuned.

The output contains file names and numbers only.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from laica.core import grouping as rules
from laica.core.grouping import Grouping, suggest
from laica.core.models import FileRole, Group, GroupOrigin, ImageFile, Item
from laica.core.session_store import SessionStore
from laica.core.similarity import DESCRIPTOR_VERSION, Descriptor, similarity

MAX_LISTED = 25


@dataclass
class Catalog:
    items: list[Item]
    truth: list[Group]
    descriptors: dict[str, Descriptor | None]
    unanalysed: int


def _parse_dt(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def read_catalog(db: Path, folder: Path) -> Catalog:
    """Items, your groups and the cached descriptors of ``folder`` (read-only)."""
    conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    fkey = SessionStore.key(folder)
    try:
        if conn.execute("SELECT 1 FROM folder_session WHERE folder_path=?", (fkey,)).fetchone() is None:
            raise SystemExit(f"LAICA has no session for {folder} in {db}. Open the folder in LAICA first.")
        files: dict[str, list[ImageFile]] = {}
        for r in conn.execute("SELECT * FROM item_file WHERE folder_path=?", (fkey,)):
            files.setdefault(r["base_key"], []).append(
                ImageFile(r["name"], FileRole(r["role"]), r["size_bytes"], r["mtime_ns"], r["sidecar_of"]))
        items = []
        for r in conn.execute("SELECT * FROM item WHERE folder_path=? AND missing=0", (fkey,)):
            fl = files.get(r["base_key"], [])
            if not any(f.is_image for f in fl):
                continue
            items.append(Item(base_key=r["base_key"], display_name=Path(fl[0].name).stem, files=fl,
                              capture_time=_parse_dt(r["capture_time"])))
        groups: dict[str, list[str]] = {}
        meta: dict[str, sqlite3.Row] = {}
        for r in conn.execute("SELECT * FROM photo_group WHERE folder_path=?", (fkey,)):
            meta[r["id"]] = r
        for r in conn.execute("SELECT group_id, base_key FROM group_member WHERE folder_path=?", (fkey,)):
            groups.setdefault(r["group_id"], []).append(r["base_key"])
        truth = [Group(gid, fkey, meta[gid]["name"], GroupOrigin(meta[gid]["origin"]), tuple(keys),
                       date.fromisoformat(meta[gid]["day"]) if meta[gid]["day"] else None)
                 for gid, keys in groups.items() if gid in meta and keys]
        by_key = {it.base_key: it for it in items}
        descriptors: dict[str, Descriptor | None] = {}
        for r in conn.execute("SELECT * FROM item_descriptor WHERE folder_path=?", (fkey,)):
            it = by_key.get(r["base_key"])
            if it is None or r["version"] != DESCRIPTOR_VERSION:
                continue
            src = it.preview_source
            if r["signature"] != f"{src.name}:{src.size_bytes}:{src.mtime_ns}":
                continue  # the photo changed since it was analysed
            descriptors[r["base_key"]] = Descriptor(Descriptor.unsigned(r["phash"]), bytes(r["grid"]),
                                                    bytes(r["hist"]), r["version"])
    finally:
        conn.close()
    unanalysed = sum(1 for it in items if it.base_key not in descriptors)
    return Catalog(items, truth, descriptors, unanalysed)


# --------------------------------------------------------------------------------------------
# Comparison
# --------------------------------------------------------------------------------------------


@dataclass
class Step:
    """Two neighbouring photos in capture order and what the rules saw between them."""

    a: str
    b: str
    gap: float | None
    sim_prev: float | None
    sim_anchor: float | None
    reason: str


def _step(g: Grouping, descs: dict[str, Descriptor | None], a: str, b: str, anchor: str) -> Step:
    ta, tb = g._time.get(a), g._time.get(b)  # noqa: SLF001 - a tool next to the core
    gap = abs((tb - ta).total_seconds()) if ta and tb else None
    da, db_, dn = descs.get(a), descs.get(b), descs.get(anchor)
    s = similarity(da, db_) if da and db_ else None
    s_anchor = similarity(dn, db_) if dn and db_ else None
    if ta is None or tb is None:
        reason = "no capture time"
    elif ta.date() != tb.date():
        reason = "different day"
    elif s is None or s_anchor is None:
        reason = "not analysed: time only" + (f" (gap > {rules.BURST_GAP:g} s)" if gap and gap > rules.BURST_GAP
                                              else "")
    elif gap is not None and gap > rules.HARD_GAP:
        reason = f"gap > HARD_GAP {rules.HARD_GAP:g} s"
    elif s_anchor < rules.S_ANCHOR:
        reason = f"anchor {s_anchor:.2f} < S_ANCHOR {rules.S_ANCHOR}"
    elif gap is not None and gap <= rules.BURST_GAP and s < rules.S_BURST:
        reason = f"sim {s:.2f} < S_BURST {rules.S_BURST}"
    elif (gap is None or gap > rules.BURST_GAP) and s < rules.S_NEAR:
        reason = f"sim {s:.2f} < S_NEAR {rules.S_NEAR}"
    else:
        reason = "joined"
    return Step(a, b, gap, s, s_anchor, reason)


def _fmt(step: Step, names: dict[str, str]) -> str:
    gap = f"{step.gap:7.1f} s" if step.gap is not None else "      — "
    sp = f"{step.sim_prev:.2f}" if step.sim_prev is not None else "  — "
    sa = f"{step.sim_anchor:.2f}" if step.sim_anchor is not None else "  — "
    return f"    {names[step.a]:>22} → {names[step.b]:<22} gap {gap}  sim {sp}  anchor {sa}  {step.reason}"


def report(cat: Catalog, out: list[str]) -> dict[str, float]:
    items = cat.items
    names = {it.base_key: it.display_name for it in items}
    truth = Grouping(cat.truth, items)
    suggested = suggest(items, cat.descriptors, keep=None)
    series_of = {k: g.id for g in truth.groups for k in g.members}
    ungrouped = [it.base_key for it in items if it.base_key not in series_of]
    for k in ungrouped:  # never grouped by LAICA (should not happen): each its own series
        series_of[k] = f"single:{k}"
    sug_index = {g.id: i for i, g in enumerate(suggested.groups)}

    wrong = [g for g in suggested.groups if len({series_of[k] for k in g.members}) > 1]
    series_groups: dict[str, list[Group]] = {}
    for g in suggested.groups:
        for sid in dict.fromkeys(series_of[k] for k in g.members):
            series_groups.setdefault(sid, []).append(g)
    n_series = len(set(series_of.values()))
    whole = repairable = 0
    split_series: list[tuple[str, list[Group]]] = []
    for sid, pieces in series_groups.items():
        pure = all(len({series_of[k] for k in p.members}) == 1 for p in pieces)
        idx = sorted(sug_index[p.id] for p in pieces)
        contiguous = idx == list(range(idx[0], idx[0] + len(idx)))
        if len(pieces) == 1 and pure:
            whole += 1
        elif pure and contiguous:
            repairable += 1
            split_series.append((sid, pieces))
        elif pure:
            split_series.append((sid, pieces))

    wrong_pct = 100 * len(wrong) / max(1, len(suggested.groups))
    ok_pct = 100 * (whole + repairable) / max(1, n_series)
    days = Counter(it.capture_time.date() for it in items if it.capture_time)
    out += [
        "LAICA grouping report",
        f"  photos: {len(items)} on {len(days)} day(s); analysed: {len(items) - cat.unanalysed}"
        + (f"  ({cat.unanalysed} not analysed: open the folder and let grouping finish)" if cat.unanalysed else ""),
        f"  your series: {n_series}   LAICA's groups: {len(suggested.groups)}"
        f"   thresholds: BURST_GAP {rules.BURST_GAP:g} s, HARD_GAP {rules.HARD_GAP:g} s, "
        f"S_BURST {rules.S_BURST}, S_NEAR {rules.S_NEAR}, S_ANCHOR {rules.S_ANCHOR} (v{rules.GROUPING_VERSION})",
        "",
        f"  wrongly joined:        {len(wrong):4d} of {len(suggested.groups)} groups = {wrong_pct:5.1f} %   "
        f"(target ≤ 2 %)  {'OK' if wrong_pct <= 2 else 'TOO HIGH'}",
        f"  kept or repairable:    {whole + repairable:4d} of {n_series} series = {ok_pct:5.1f} %   "
        f"(target ≥ 80 %) {'OK' if ok_pct >= 80 else 'TOO LOW'}",
        f"     kept whole {whole}, split but repairable by merges {repairable}, "
        f"split and not repairable {len(split_series) - repairable}, "
        f"inside a wrongly joined group {n_series - whole - len(split_series)}",
    ]
    if ungrouped:
        out.append(f"  note: {len(ungrouped)} photo(s) had no stored group and count as single series")

    out += ["", f"WRONG JOINS ({len(wrong)}): a suggested group crosses one of your series boundaries"]
    for g in wrong[:MAX_LISTED]:
        keys = list(g.members)
        out.append(f"  group of {len(keys)} ({names[keys[0]]} … {names[keys[-1]]})")
        for a, b in zip(keys, keys[1:], strict=False):
            if series_of[a] != series_of[b]:
                out.append(_fmt(_step(suggested, cat.descriptors, a, b, keys[0]), names))
    if len(wrong) > MAX_LISTED:
        out.append(f"  … {len(wrong) - MAX_LISTED} more")

    steps = []
    for _sid, pieces in split_series:
        pieces = sorted(pieces, key=lambda p: sug_index[p.id])
        for p, q in zip(pieces, pieces[1:], strict=False):
            steps.append(_step(suggested, cat.descriptors, p.members[-1], q.members[0], p.members[0]))
    out += ["", f"SPLITS INSIDE YOUR SERIES ({len(steps)}): where LAICA started a new group"]
    for st in steps[:MAX_LISTED * 2]:
        out.append(_fmt(st, names))
    if len(steps) > MAX_LISTED * 2:
        out.append(f"  … {len(steps) - MAX_LISTED * 2} more")
    reasons = Counter(st.reason.split(" ")[0] for st in steps)
    if reasons:
        out += ["", "  splits by rule: " + ", ".join(f"{r} {n}" for r, n in reasons.most_common())]
    return {"wrong_pct": wrong_pct, "ok_pct": ok_pct, "series": n_series, "groups": len(suggested.groups)}


def default_db() -> Path:
    from laica.platform.paths import app_data_dir

    return app_data_dir() / "sessions.sqlite3"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="the shoot you corrected in LAICA")
    ap.add_argument("--db", type=Path, default=None, help="catalog (default: LAICA's per-user catalog)")
    a = ap.parse_args(argv)
    db = a.db or default_db()
    if not db.exists():
        print(f"No LAICA catalog at {db}", file=sys.stderr)
        return 2
    lines: list[str] = []
    report(read_catalog(db, a.folder), lines)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
