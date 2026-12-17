"""Grouping quality report (feature 003, SC-001): your corrected groups vs LAICA's suggestion.

    python -m tests.tools.grouping_report /path/to/shoot [/path/to/other/shoot …] [--sweep]
        [--db path/to/sessions.sqlite3]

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

``--subjects`` (feature 007, SC-002 / FR-009) also uses the cached subjects and objects (rule 4b)
and compares the corrections needed with and without them; with ``--sweep`` it sweeps the rule 4b
thresholds instead.

``--content`` (feature 011, SC-001 / SC-002) also uses the cached content vectors of feature 010
(rule 4c) and compares version 4 (with subjects, if cached) with version 5; with ``--sweep`` it
sweeps the rule 4c thresholds instead. ``--describe-cache FILE`` describes photos that have no
stored vector with the description models and keeps them in FILE (it must lie outside the
repository and the photo folder).

``--sweep`` recomputes the shoots with many candidate thresholds and lists the settings that
need the fewest corrections while (almost) never joining two series, plus the time gaps and
similarities at your series boundaries compared with inside your series.

The output contains file names and numbers only.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from laica.core import grouping as rules
from laica.core.descriptions import MODEL_ID, VECTOR_MODEL_ID
from laica.core.descriptions import unpack as unpack_vector
from laica.core.grouping import DEFAULT_THRESHOLDS, ContentVec, Grouping, Thresholds, suggest
from laica.core.models import FileRole, Group, GroupOrigin, ImageFile, Item
from laica.core.session_store import SessionStore
from laica.core.similarity import DESCRIPTOR_VERSION, Descriptor, similarity
from laica.core.subjects import SUBJECTS_VERSION, SubjectSign, subject_sign, unpack

MAX_LISTED = 25


@dataclass
class Catalog:
    items: list[Item]
    truth: list[Group]
    descriptors: dict[str, Descriptor | None]
    unanalysed: int
    signs: dict[str, SubjectSign | None] | None = None  # feature 007: cached subjects (None: none read)
    content: dict[str, ContentVec | None] | None = None  # feature 011: cached content vectors
    folder: Path | None = None


def _parse_dt(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def _loose(text: str) -> str:
    """Path text compared loosely: one Unicode form (macOS stores "ö" in two ways), any case."""
    return unicodedata.normalize("NFC", text).casefold().rstrip("/\\")


def find_session_key(conn: sqlite3.Connection, folder: Path) -> str | None:
    """The catalog's key for ``folder``: exact, or the same text in another Unicode form or case,
    or a stored folder that is the same folder on disk."""
    stored = [r[0] for r in conn.execute("SELECT folder_path FROM folder_session")]
    fkey = SessionStore.key(folder)
    if fkey in stored:
        return fkey
    want = _loose(fkey)
    for key in stored:
        if _loose(key) == want:
            return key
    for key in stored:
        try:
            if os.path.samefile(key, folder):
                return key
        except OSError:
            continue
    return None


def _no_session(conn: sqlite3.Connection, db: Path, folder: Path) -> SystemExit:
    rows = conn.execute("SELECT folder_path FROM folder_session ORDER BY updated_at DESC").fetchall()
    name = _loose(Path(folder).name)
    similar = [r[0] for r in rows if name and name in _loose(Path(r[0]).name)]
    listed = similar or [r[0] for r in rows[:10]]
    lines = [f"No LAICA session for {folder}",
             f"  looked for:      {SessionStore.key(folder)}",
             f"  in the catalog:  {db}   ({len(rows)} folder(s) in it)"]
    if listed:
        lines.append("  folders in this catalog" + (" with a similar name:" if similar else " (most recent first):"))
        lines += [f"    {p}" for p in listed]
        lines.append("  Pass one of these paths, or open the folder in LAICA first.")
    lines.append("  If LAICA runs with LAICA_DATA_DIR set (e.g. a PyCharm run configuration), pass its catalog: "
                 "--db <that folder>/sessions.sqlite3")
    return SystemExit("\n".join(lines))


def read_catalog(db: Path, folder: Path) -> Catalog:
    """Items, your groups and the cached descriptors of ``folder`` (read-only)."""
    conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        found = find_session_key(conn, folder)
        if found is None:
            raise _no_session(conn, db, folder)
        fkey = found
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
        signs: dict[str, SubjectSign | None] = {}
        try:
            for r in conn.execute("SELECT * FROM item_subjects WHERE folder_path=?", (fkey,)):
                it = by_key.get(r["base_key"])
                if it is None or r["version"] != SUBJECTS_VERSION or r["signature"] != it.signature:
                    continue
                signs[r["base_key"]] = subject_sign(unpack(bytes(r["data"])))
        except sqlite3.OperationalError:  # a catalog from before feature 007
            signs = {}
        content: dict[str, ContentVec | None] = {}
        try:
            for r in conn.execute("SELECT base_key, signature, model, vector FROM item_description "
                                  "WHERE folder_path=?", (fkey,)):
                it = by_key.get(r["base_key"])
                if it is None or r["model"] not in (MODEL_ID, VECTOR_MODEL_ID) or r["signature"] != it.signature:
                    continue
                try:
                    content[r["base_key"]] = unpack_vector(bytes(r["vector"]))
                except ValueError:
                    continue
        except sqlite3.OperationalError:  # a catalog from before feature 010
            content = {}
    finally:
        conn.close()
    unanalysed = sum(1 for it in items if it.base_key not in descriptors)
    return Catalog(items, truth, descriptors, unanalysed, signs, content, folder)


def describe_missing(cat: Catalog, cache: Path) -> int:
    """Feature 011: describe the photos without a stored content vector (cached in ``cache``,
    keyed by base key and signature). Returns how many were described now."""
    import base64
    import json

    from laica.core.descriptions import pack
    from laica.imaging import description_models
    from laica.imaging.decode_pool import DESCRIPTION_EDGE
    from laica.imaging.previews import PreviewFailure, load_preview

    assert cat.folder is not None and cat.content is not None
    repo = Path(__file__).resolve().parents[2]
    where = cache.resolve()
    for root in (repo, cat.folder.resolve()):
        if where == root or root in where.parents:
            raise SystemExit(f"--describe-cache must lie outside {root}")
    data: dict[str, str] = json.loads(cache.read_text()) if cache.is_file() else {}
    done = 0
    from laica.core.similarity import compute_descriptor

    for it in cat.items:
        k = it.base_key
        if k not in cat.descriptors:  # as the window: computed now, or unreadable (None)
            res = load_preview(it, cat.folder, 512)
            cat.descriptors[k] = None if isinstance(res, PreviewFailure) else compute_descriptor(res.image)
        if k in cat.content:
            continue
        tag = f"{k}|{it.signature}"
        if tag not in data:
            res = load_preview(it, cat.folder, DESCRIPTION_EDGE)
            if isinstance(res, PreviewFailure):
                cat.content[k] = None
                continue
            vec, _caption, _detail = description_models.describe(res.image)
            data[tag] = base64.b64encode(pack(vec)).decode()
            done += 1
            if done % 25 == 0:
                cache.write_text(json.dumps(data))
                print(f"  {done} described", file=sys.stderr)
        cat.content[k] = unpack_vector(base64.b64decode(data[tag]))
    cache.write_text(json.dumps(data))
    cat.unanalysed = sum(1 for it in cat.items if it.base_key not in cat.descriptors)
    return done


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
    ap.add_argument("folders", type=Path, nargs="+", help="the shoot(s) you corrected in LAICA")
    ap.add_argument("--db", type=Path, default=None, help="catalog (default: LAICA's per-user catalog)")
    ap.add_argument("--sweep", action="store_true", help="compare candidate thresholds on these shoots")
    ap.add_argument("--subjects", action="store_true", help="feature 007: compare with / without subjects")
    ap.add_argument("--content", action="store_true", help="feature 011: compare with / without content")
    ap.add_argument("--describe-cache", type=Path, default=None,
                    help="feature 011: describe photos without a stored vector, cached in this file "
                         "(outside the repository and the photo folder)")
    a = ap.parse_args(argv)
    db = a.db or default_db()
    if not db.exists():
        print(f"No LAICA catalog at {db}", file=sys.stderr)
        return 2
    return main_multi(a.folders, db, a.sweep, a.subjects, a.content, a.describe_cache)



# --------------------------------------------------------------------------------------------
# Threshold sweep
# --------------------------------------------------------------------------------------------


@dataclass
class Score:
    groups: int = 0
    series: int = 0
    wrong: int = 0  # suggested groups that mix series
    splits_needed: int = 0  # to undo wrong joins
    merges_needed: int = 0  # to join the pieces of split series
    ok: int = 0  # series kept whole or repairable

    def add(self, other: Score) -> None:
        for f in ("groups", "series", "wrong", "splits_needed", "merges_needed", "ok"):
            setattr(self, f, getattr(self, f) + getattr(other, f))

    @property
    def wrong_pct(self) -> float:
        return 100 * self.wrong / max(1, self.groups)

    @property
    def ok_pct(self) -> float:
        return 100 * self.ok / max(1, self.series)

    @property
    def edits(self) -> int:
        return self.splits_needed + self.merges_needed


def score(cat: Catalog, t: Thresholds, with_subjects: bool = False, with_content: bool = False) -> Score:
    truth = Grouping(cat.truth, cat.items)
    series_of = {k: g.id for g in truth.groups for k in g.members}
    for it in cat.items:
        series_of.setdefault(it.base_key, f"single:{it.base_key}")
    suggested = suggest(cat.items, cat.descriptors, keep=None, thresholds=t,
                        subjects=cat.signs if with_subjects else None,
                        content=cat.content if with_content else None)
    index = {g.id: i for i, g in enumerate(suggested.groups)}
    sc = Score(groups=len(suggested.groups), series=len(set(series_of.values())))
    pieces: dict[str, list[int]] = {}
    mixed_series: set[str] = set()
    for g in suggested.groups:
        sids = list(dict.fromkeys(series_of[k] for k in g.members))
        if len(sids) > 1:
            sc.wrong += 1
            sc.splits_needed += len(sids) - 1
            mixed_series.update(sids)
        for sid in sids:
            pieces.setdefault(sid, []).append(index[g.id])
    for sid, idx in pieces.items():
        sc.merges_needed += len(idx) - 1
        if sid not in mixed_series and idx == list(range(idx[0], idx[0] + len(idx))):
            sc.ok += 1
    return sc


def _quantiles(values: list[float]) -> str:
    if not values:
        return "—"
    v = sorted(values)

    def q(p: float) -> float:
        return v[min(len(v) - 1, int(p * (len(v) - 1) + 0.5))]

    return f"min {v[0]:.2f}  10% {q(0.1):.2f}  25% {q(0.25):.2f}  median {q(0.5):.2f}  90% {q(0.9):.2f}"


def boundary_stats(cats: list[Catalog], out: list[str]) -> None:
    """Neighbouring photos in capture order: inside one of your series vs across a boundary."""
    inside: dict[str, list[float]] = {"sim": [], "gap": []}
    across: dict[str, list[float]] = {"sim": [], "gap": []}
    for cat in cats:
        truth = Grouping(cat.truth, cat.items)
        series_of = {k: g.id for g in truth.groups for k in g.members}
        order = sorted((it for it in cat.items if it.capture_time), key=lambda it: (it.capture_time, it.base_key))
        for a, b in zip(order, order[1:], strict=False):
            assert a.capture_time is not None and b.capture_time is not None
            if a.capture_time.date() != b.capture_time.date():
                continue
            da, db_ = cat.descriptors.get(a.base_key), cat.descriptors.get(b.base_key)
            bucket = inside if series_of.get(a.base_key) == series_of.get(b.base_key) else across
            bucket["gap"].append(abs((b.capture_time - a.capture_time).total_seconds()))
            if da and db_:
                bucket["sim"].append(similarity(da, db_))
    out += [
        "",
        "NEIGHBOURING PHOTOS (capture order)",
        f"  inside your series   ({len(inside['gap'])}):  similarity {_quantiles(inside['sim'])}",
        f"                                    gap (s)    {_quantiles(inside['gap'])}",
        f"  across a boundary    ({len(across['gap'])}):  similarity {_quantiles(across['sim'])}",
        f"                                    gap (s)    {_quantiles(across['gap'])}",
    ]


SWEEP = [
    Thresholds(burst_gap=bg, hard_gap=hg, s_burst=sb, s_near=sn, s_anchor=sa)
    for bg in (2.0, 5.0, 10.0, 15.0, 20.0, 30.0)  # "taken close together": the time window
    for hg in (60.0, 120.0, 300.0)
    for sb in (0.70, 0.50, 0.40, 0.0)  # similarity needed inside the time window (0: time alone)
    for sn in (0.85, 0.75, 0.65, 0.55)  # similarity needed beyond it
    for sa in (0.70, 0.50, 0.30, 0.0)  # similarity to the group's first photo (0: no anchor)
]


def sweep(cats: list[Catalog], out: list[str], top: int = 15) -> list[tuple[Thresholds, Score]]:
    rows = []
    for t in SWEEP:
        total = Score()
        for cat in cats:
            total.add(score(cat, t))
        rows.append((t, total))
    current = next(sc for t, sc in rows if t == DEFAULT_THRESHOLDS)
    good = sorted((r for r in rows if r[1].wrong_pct <= 2.0), key=lambda r: (r[1].edits, r[1].wrong))
    near = sorted((r for r in rows if 2.0 < r[1].wrong_pct <= 5.0), key=lambda r: (r[1].edits, r[1].wrong))
    fewest = min(rows, key=lambda r: (r[1].edits, r[1].wrong))

    def line(t: Thresholds, sc: Score, mark: str = " ") -> str:
        return (f" {mark}{t.burst_gap:5.0f} {t.hard_gap:6.0f}  {t.s_burst:4.2f}  {t.s_near:4.2f}  {t.s_anchor:4.2f} "
                f"| {sc.wrong_pct:5.1f} % {sc.ok_pct:6.1f} % {sc.groups:5d}/{sc.series:<4d} "
                f"{sc.merges_needed:6d} {sc.splits_needed:6d}  ({sc.edits})")

    header = ("  burst  hard  s_bst s_near s_anch | wrong   kept/rep groups/series merges splits  (edits)")
    out += ["", f"THRESHOLD SWEEP over {len(cats)} shoot(s), {len(SWEEP)} settings "
                 "(merges / splits: corrections you would still make)", header,
            line(DEFAULT_THRESHOLDS, current, "*") + "   ← current"]
    out.append("  best with wrong joins ≤ 2 %:")
    out += [line(t, sc) for t, sc in good[:top]]
    if near:
        out.append("  for comparison, wrong joins 2–5 %:")
        out += [line(t, sc) for t, sc in near[:5]]
    out.append("  fewest corrections of all (any wrong-join rate):")
    out.append(line(*fewest))
    return rows


SUBJECT_SWEEP = [
    Thresholds(change_max=cm, s_change_look=scl, s_same=ss)
    for cm in (0.0, 0.10, 0.15, 0.25)
    for scl in (0.60, 0.70, 0.80)
    for ss in (0.50, 0.60, 0.75)
]


def subjects_report(cats: list[Catalog], out: list[str], do_sweep: bool) -> None:
    """Rule 4b: corrections needed with and without subjects (SC-002, FR-009)."""
    analysed = sum(len(c.signs or {}) for c in cats)
    total = sum(len(c.items) for c in cats)
    out += ["", f"SUBJECTS (rule 4b): {analysed} of {total} photos have cached subjects"]
    for name, use in (("without subjects", False), ("with subjects", True)):
        sc = Score()
        for cat in cats:
            sc.add(score(cat, DEFAULT_THRESHOLDS, use))
        out.append(f"  {name:17s} wrong {sc.wrong_pct:5.1f} %  kept/rep {sc.ok_pct:5.1f} %  "
                   f"merges {sc.merges_needed}  splits {sc.splits_needed}  (edits {sc.edits}, wrong joins {sc.wrong})")
    if do_sweep:
        out.append("  change_max s_change_look s_same | wrong  merges splits (edits)")
        rows = []
        for t in SUBJECT_SWEEP:
            sc = Score()
            for cat in cats:
                sc.add(score(cat, t, True))
            rows.append((t, sc))
        for t, sc in sorted(rows, key=lambda r: (r[1].wrong, r[1].edits))[:15]:
            out.append(f"  {t.change_max:10.2f} {t.s_change_look:13.2f} {t.s_same:6.2f} | {sc.wrong_pct:5.1f} % "
                       f"{sc.merges_needed:6d} {sc.splits_needed:6d} ({sc.edits})")


CONTENT_SWEEP = [
    Thresholds(c_same=cs, c_anchor=ca, c_change=cc, s_content_look=sl, c_keep=ck)
    for cs in (0.78, 0.80, 0.82, 0.84, 0.86, 0.88, 0.90, 0.94)
    for ca in (0.65, 0.70, 0.75, 0.80, 0.85)
    for cc in (0.0, 0.50, 0.60, 0.70)  # 0: no content split
    for sl in (0.40, 0.50, 0.55, 0.60, 0.65)
    for ck in (1.01, 0.92, 0.88)  # 1.01: a subject change always splits (rule 4b as before)
    if ca <= cs
]


def _content_steps(cats: list[Catalog], out: list[str]) -> None:
    """Content similarity of neighbouring photos inside your series vs across a boundary."""
    inside: list[float] = []
    across: list[float] = []
    for cat in cats:
        content = cat.content or {}
        series_of = {k: g.id for g in Grouping(cat.truth, cat.items).groups for k in g.members}
        order = sorted((it for it in cat.items if it.capture_time), key=lambda it: (it.capture_time, it.base_key))
        for a, b in zip(order, order[1:], strict=False):
            assert a.capture_time is not None and b.capture_time is not None
            va, vb = content.get(a.base_key), content.get(b.base_key)
            if a.capture_time.date() != b.capture_time.date() or va is None or vb is None:
                continue
            same = series_of.get(a.base_key) == series_of.get(b.base_key)
            (inside if same else across).append(float(va @ vb))
    out += [f"  content of neighbours inside your series ({len(inside)}): {_quantiles(inside)}",
            f"  content of neighbours across a boundary  ({len(across)}): {_quantiles(across)}"]


def content_report(cats: list[Catalog], out: list[str], do_sweep: bool, top: int = 15) -> None:
    """Rule 4c (feature 011): corrections with and without content vectors (SC-001, SC-002)."""
    have = sum(sum(v is not None for v in (c.content or {}).values()) for c in cats)
    total = sum(len(c.items) for c in cats)
    subj = all(c.signs for c in cats)
    out += ["", f"CONTENT (rule 4c): {have} of {total} photos have a content vector"
                f"{'' if subj else '  (no cached subjects: compared without rule 4b)'}"]
    _content_steps(cats, out)

    def total_score(t: Thresholds, use: bool) -> Score:
        sc = Score()
        for cat in cats:
            sc.add(score(cat, t, subj, use))
        return sc

    base = total_score(DEFAULT_THRESHOLDS, False)
    for name, sc in (("version 4", base), ("version 5 (content)", total_score(DEFAULT_THRESHOLDS, True))):
        out.append(f"  {name:20s} wrong {sc.wrong_pct:5.1f} %  kept/rep {sc.ok_pct:5.1f} %  merges {sc.merges_needed}"
                   f"  splits {sc.splits_needed}  (edits {sc.edits}, wrong joins {sc.wrong}, groups {sc.groups})")
    if not do_sweep:
        return
    rows = [(t, total_score(t, True)) for t in CONTENT_SWEEP]
    ok = sorted((r for r in rows if r[1].wrong_pct <= 2.0), key=lambda r: (r[1].edits, r[1].wrong))
    out += ["", f"  CONTENT SWEEP: {len(rows)} settings; version 4 needs {base.edits} edits",
            "  c_same c_anch c_chg  s_look c_keep | wrong  kept/rep merges splits (edits)"]
    for t, sc in ok[:top]:
        out.append(f"  {t.c_same:6.2f} {t.c_anchor:6.2f} {t.c_change:5.2f} {t.s_content_look:6.2f} {t.c_keep:6.2f} | "
                   f"{sc.wrong_pct:4.1f} % {sc.ok_pct:6.1f} % {sc.merges_needed:6d} {sc.splits_needed:6d} ({sc.edits})")
    if ok:  # robustness: how good the neighbourhood of the best setting is (research C4)
        best = ok[0][0]
        near = [sc.edits for t, sc in rows if abs(t.c_same - best.c_same) <= 0.021
                and abs(t.c_anchor - best.c_anchor) <= 0.051 and abs(t.c_change - best.c_change) <= 0.051
                and abs(t.s_content_look - best.s_content_look) <= 0.051 and t.c_keep == best.c_keep]
        out.append(f"  neighbourhood of the best ({len(near)} settings): edits {min(near)}–{max(near)}, "
                   f"median {sorted(near)[len(near) // 2]}")


def main_multi(folders: Sequence[Path], db: Path, do_sweep: bool, with_subjects: bool = False,
               with_content: bool = False, describe_cache: Path | None = None) -> int:
    cats = [read_catalog(db, f) for f in folders]
    if describe_cache is not None:
        for cat in cats:
            describe_missing(cat, describe_cache)
    lines: list[str] = [f"catalog: {db}", ""]
    for folder, cat in zip(folders, cats, strict=True):
        lines.append(f"=== {folder.name} ===")
        report(cat, lines)
        lines.append("")
    if with_content:
        content_report(cats, lines, do_sweep)
    elif with_subjects:
        subjects_report(cats, lines, do_sweep)
    elif do_sweep:
        boundary_stats(cats, lines)
        sweep(cats, lines)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
