"""Photo groups: suggestions and the folder's grouping (feature 003, research G2–G5).

The rules are in ``specs/003-photo-groups/contracts/grouping-rules.md``. In short: within one
day, photos in capture order join the previous photo's group only if they were taken close
together **and** look alike, and they must still look like the group's first photo (the anchor),
so a slow pan does not chain unrelated frames. Until a day's photos are analysed, only photos
taken within ``BURST_GAP`` of each other are joined. Groups the user edited (``USER``) are never
re-segmented and never receive new photos.

Pure Python, no Qt.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any

import numpy as np
from numpy.typing import NDArray

from laica.core.folders import FolderBoundaryError, folder_labels, folder_order_key
from laica.core.models import Group, GroupingChange, GroupOrigin, Item, Stack, validate_group_name
from laica.core.similarity import Descriptor, similarity
from laica.core.subjects import SubjectSign, subject_similarity

FOLDER_NAME_SEP = " - "  # between the folder's name and the rest of a group name (user choice)

GROUPING_VERSION = 6  # 2: calibrated on two real shoots; 3: stacks are units (004); 4: subjects (007, rule 4b);
#                       5: content (011, rule 4c); 6: folders first (012, rule 0; flat folders as 5)

BURST_GAP = 10.0  # s: photos this close may join with the lower similarity bar
HARD_GAP = 120.0  # s: a larger gap always starts a new group
S_BURST = 0.50  # similarity to the previous photo needed within BURST_GAP
S_NEAR = 0.75  # similarity to the previous photo needed above BURST_GAP
S_ANCHOR = 0.30  # similarity to the group's first photo needed always
# Rule 4b (feature 007, specs/007-object-recognition/contracts/subject-rules.md §4)
CHANGE_MAX = 0.15  # subject similarity at or below this: a clear change of subject
SAME_MIN = 0.60  # … at or above this: the same subject
S_CHANGE_LOOK = 0.70  # within BURST_GAP a clear change splits only when the look similarity is below this
S_SAME = 0.60  # above BURST_GAP the same subject joins with this look similarity instead of S_NEAR
# Rule 4c (feature 011, specs/011-content-grouping/contracts/grouping-rules.md): content vectors.
# Calibrated 2026-12-16 on private shoots C, D and E (1,367 photos, 101 series): 154 → 114 corrections.
C_SAME = 0.90  # content similarity to the previous photo at or above which the look bar relaxes …
S_CONTENT_LOOK = 0.50  # … to this look similarity
C_ANCHOR = 0.85  # content similarity to the group's first photo needed for that relaxed join
C_CHANGE = 0.50  # content similarity at or below this: the content clearly changed
C_GAP = HARD_GAP  # s: relaxed content joins up to this gap (a longer one did not help)
C_KEEP = 1.01  # content similarity at or above which a clear change of subject (4b) does not split (> 1: never)

ContentVec = NDArray[np.float32]  # feature 010's unit-length content vector (core.descriptions.Vec)


@dataclass(frozen=True)
class Thresholds:
    """The values the rules use (contracts/grouping-rules.md); the defaults are the constants
    above. ``tests/tools/grouping_report.py --sweep`` compares alternatives on real shoots."""

    burst_gap: float = BURST_GAP
    hard_gap: float = HARD_GAP
    s_burst: float = S_BURST
    s_near: float = S_NEAR
    s_anchor: float = S_ANCHOR
    change_max: float = CHANGE_MAX
    same_min: float = SAME_MIN
    s_change_look: float = S_CHANGE_LOOK
    s_same: float = S_SAME
    c_same: float = C_SAME
    c_anchor: float = C_ANCHOR
    c_change: float = C_CHANGE
    s_content_look: float = S_CONTENT_LOOK
    c_gap: float = C_GAP
    c_keep: float = C_KEEP


DEFAULT_THRESHOLDS = Thresholds()

_LATEST = datetime.max


def _new_id() -> str:
    return uuid.uuid4().hex


def _day(t: datetime | None) -> date | None:
    if t is None:
        return None
    if t.tzinfo is not None:
        t = t.astimezone()  # local calendar day
    return t.date()


def _seconds(a: datetime, b: datetime) -> float:
    if (a.tzinfo is None) != (b.tzinfo is None):  # mixed sources: compare wall-clock times
        a, b = a.replace(tzinfo=None), b.replace(tzinfo=None)
    return abs((b - a).total_seconds())


def _time_key(t: datetime | None) -> datetime:
    if t is None:
        return _LATEST
    return t.replace(tzinfo=None) if t.tzinfo is not None else t


class Grouping:
    """All groups of one folder, in gallery order, plus the ``item key → group`` lookup.

    Members are kept in capture order (then file name); groups are ordered by their first
    member. Groups whose members are all gone are dropped; unknown keys are ignored.
    """

    def __init__(self, groups: Iterable[Group], items: Sequence[Item], by_folder: bool = True) -> None:
        self.items = list(items)
        self.by_folder = by_folder
        self._time = {it.base_key: it.capture_time for it in self.items}
        # Feature 012: the folder comes first in every order (contracts/folder-order.md); with
        # folder separation off (feature 015) every photo counts as being in one folder.
        self._folder = {it.base_key: it.subfolder if by_folder else "" for it in self.items}
        self._folder_key = {f: folder_order_key(f) for f in set(self._folder.values())}
        # Group names start with the subfolder's label when the folder has subfolders with photos.
        # The real subfolders count for the names also when folders are not separated (feature 015).
        self._subfolder = {it.base_key: it.subfolder for it in self.items}
        self._labels = folder_labels(self._subfolder.values()) if any(self._subfolder.values()) else {}
        self.folder_names = True  # the folder's name in front of LAICA's own names (preference)
        present = set(self._time)
        ordered: list[Group] = []
        for g in groups:
            keys = sorted((k for k in dict.fromkeys(g.members) if k in present), key=self.sort_key)
            if keys:
                ordered.append(g if tuple(keys) == g.members else replace(g, members=tuple(keys)))
        ordered.sort(key=lambda g: (self.sort_key(g.members[0]), g.id))
        self.groups: list[Group] = ordered
        self._by_id = {g.id: g for g in ordered}
        self._of: dict[str, str] = {}
        self._index = {g.id: i for i, g in enumerate(ordered)}
        self._day_index: dict[str, int] = {}  # 1-based position among the folder's day's groups
        # Feature 010: group id → content name from the descriptions (set by the window)
        self.content_names: dict[str, str] = {}
        per_day: dict[tuple[str, date | None], int] = {}
        for g in ordered:
            for k in g.members:
                self._of.setdefault(k, g.id)  # an item is in exactly one group
            day = (self.folder_of(g.members[0]), g.day)
            per_day[day] = per_day.get(day, 0) + 1
            self._day_index[g.id] = per_day[day]

    # -- lookups -------------------------------------------------------------------------

    def sort_key(self, key: str) -> tuple[Any, datetime, str]:
        """Gallery order of a photo: its folder (feature 012), capture time, key."""
        folder = self._folder.get(key, "")
        fk = self._folder_key.get(folder)
        if fk is None:
            fk = folder_order_key(folder)
        return fk, _time_key(self._time.get(key)), key

    def folder_of(self, key: str) -> str:
        """The subfolder of a photo ("" for the opened folder's own photos; feature 012)."""
        return self._folder.get(key, "")

    def group_of(self, key: str) -> Group:
        return self._by_id[self._of[key]]

    def find(self, key: str) -> Group | None:
        gid = self._of.get(key)
        return self._by_id[gid] if gid is not None else None

    def by_id(self, gid: str) -> Group | None:
        return self._by_id.get(gid)

    def index(self, group: Group) -> int:
        return self._index[group.id]

    def neighbour(self, group: Group, step: int) -> Group | None:
        i = self.index(group) + step
        return self.groups[i] if 0 <= i < len(self.groups) else None

    def ordered_items(self) -> list[str]:
        """Grouped item keys in gallery order: groups by start time, members by capture time.

        Photos not in a group yet (e.g. just added) are not listed; the gallery places them by
        capture time.
        """
        return [k for g in self.groups for k in g.members]

    def start_time(self, group: Group) -> datetime | None:
        return self._time.get(group.members[0])

    def covers(self, keys: Iterable[str]) -> bool:
        return all(k in self._of for k in keys)

    # -- names (data-model.md Group.name) -----------------------------------------------

    def index_in_day(self, group: Group) -> int:
        """1-based position of ``group`` among the groups of its day in its folder."""
        return self._day_index.get(group.id, 0)

    def folder_label(self, group: Group) -> str | None:
        """The label of the group's subfolder in its names (feature 012), None for the opened
        folder's own photos, when there are no subfolders, or when folder names are switched off
        (data-model.md Folder label). A group spanning folders (separation off) takes the folder of
        its first photo."""
        if not self.folder_names:
            return None
        return self._labels.get(self._subfolder.get(group.members[0], ""))

    def _labelled(self, group: Group, name: str) -> str:
        label = self.folder_label(group)
        return f"{label}{FOLDER_NAME_SEP}{name}" if label else name

    def suggested_name(self, group: Group) -> str:
        start = self.start_time(group)
        if start is None:
            name = "Undated" if group.is_single else f"Undated Series {self.index_in_day(group)}"
        elif group.is_single:
            name = start.strftime("%Y-%m-%d %H-%M-%S")
        else:
            name = f"{start.strftime('%Y-%m-%d %H-%M')} Series {self.index_in_day(group)}"
        return self._labelled(group, name)

    def display_name(self, group: Group) -> str:
        """The user's name, else the content name (feature 010), else date and time; LAICA's own
        names start with the subfolder's label (feature 012), the user's never."""
        if group.name:
            return group.name
        content = self.content_names.get(group.id)
        return self._labelled(group, content) if content else self.suggested_name(group)

    def same_as(self, other: Grouping | None) -> bool:
        return other is not None and other.groups == self.groups

    def replaced(self, removed_ids: Iterable[str], groups: Iterable[Group]) -> Grouping:
        """This grouping with ``removed_ids`` deleted and ``groups`` added or replaced (by id)."""
        gone = set(removed_ids)
        records = list(groups)
        updated = {g.id: g for g in records}
        result = [updated.pop(g.id, g) for g in self.groups if g.id not in gone]
        result.extend(updated.values())
        # Members claimed by the new records leave any other group (keeps "exactly one group").
        claimed = {k for g in records for k in g.members}
        cleaned = []
        new_ids = {g.id for g in records}
        for g in result:
            if g.id in new_ids:
                cleaned.append(g)
                continue
            keys = tuple(k for k in g.members if k not in claimed)
            if keys:
                cleaned.append(g if keys == g.members else replace(g, members=keys))
        replaced = Grouping(cleaned, self.items, self.by_folder)
        replaced.folder_names = self.folder_names
        return replaced

    def day_of(self, key: str) -> date | None:
        return _day(self._time.get(key))


# --------------------------------------------------------------------------------------------
# Suggesting groups (contracts/grouping-rules.md rules 1–8)
# --------------------------------------------------------------------------------------------


class _StackIndex:
    """Feature 004 (research T8): which stack each photo is in, and the stack's cover, which
    represents all its frames when photos are compared."""

    def __init__(self, stacks: Iterable[Stack] = ()) -> None:
        self.of: dict[str, Stack] = {k: s for s in stacks for k in s.members}

    def rep(self, key: str) -> str:
        st = self.of.get(key)
        return st.cover if st is not None else key

    def same(self, a: str, b: str) -> bool:
        sa = self.of.get(a)
        return sa is not None and sa is self.of.get(b)

    def expand(self, keys: Iterable[str]) -> list[str]:
        out: dict[str, None] = {}
        for k in keys:
            st = self.of.get(k)
            out.update(dict.fromkeys(st.members if st is not None else (k,)))
        return list(out)


def _segment(
    run: Sequence[Item], descriptors: Mapping[str, Descriptor | None], refined: bool,
    t: Thresholds = DEFAULT_THRESHOLDS, stacks: _StackIndex | None = None,
    signs: Mapping[str, SubjectSign | None] | None = None,
    content: Mapping[str, ContentVec | None] | None = None,
) -> list[list[Item]]:
    """Split a run of photos (one day, capture order, no user groups) into groups."""
    stacks = stacks or _StackIndex()
    segments: list[list[Item]] = []
    current: list[Item] = []
    for it in run:
        if not current:
            current = [it]
            continue
        prev, anchor = current[-1], current[0]
        if stacks.same(prev.base_key, it.base_key) or stacks.same(anchor.base_key, it.base_key):
            current.append(it)  # never a boundary inside a stack (FR-012)
            continue
        assert prev.capture_time is not None and it.capture_time is not None
        dt = _seconds(prev.capture_time, it.capture_time)
        joins = dt <= t.burst_gap  # rule 3 (time only)
        if refined:
            kp, kb, kf = stacks.rep(prev.base_key), stacks.rep(it.base_key), stacks.rep(anchor.base_key)
            a, b, first = descriptors.get(kp), descriptors.get(kb), descriptors.get(kf)
            if a is not None and b is not None and first is not None:  # rule 4
                s = similarity(a, b)
                c = subject_similarity(signs.get(kp), signs.get(kb)) if signs is not None else None
                near = t.s_near
                if c is not None and c >= t.same_min and dt > t.burst_gap:
                    near = min(near, t.s_same)  # rule 4b: the same subject in other poses / angles
                anchored = similarity(b, first) >= t.s_anchor
                joins = dt <= t.hard_gap and anchored and ((dt <= t.burst_gap and s >= t.s_burst) or s >= near)
                k = _cosine(content, kp, kb)
                if not joins and k is not None and anchored and dt <= t.c_gap and k >= t.c_same \
                        and s >= t.s_content_look:  # rule 4c.1: the same scene in another framing
                    kf_sim = _cosine(content, kb, kf)
                    joins = kf_sim is not None and kf_sim >= t.c_anchor
                subject_change = c is not None and c <= t.change_max and (k is None or k < t.c_keep)
                clear = subject_change or (k is not None and k <= t.c_change)
                if joins and clear:  # rules 4b / 4c.2: a clear change of subject or content
                    joins = dt <= t.burst_gap and s >= t.s_change_look
        if joins:
            current.append(it)
        else:
            segments.append(current)
            current = [it]
    if current:
        segments.append(current)
    return segments


def _cosine(content: Mapping[str, ContentVec | None] | None, a: str, b: str) -> float | None:
    """Content similarity of two photos (rule 4c), None when either vector is missing."""
    if content is None:
        return None
    va, vb = content.get(a), content.get(b)
    if va is None or vb is None:
        return None
    return 1.0 if a == b else float(np.dot(va, vb))


def suggest(
    items: Sequence[Item],
    descriptors: Mapping[str, Descriptor | None],
    keep: Grouping | None = None,
    folder: str = "",
    new_id: Callable[[], str] = _new_id,
    thresholds: Thresholds = DEFAULT_THRESHOLDS,
    stacks: Sequence[Stack] = (),
    subjects: Mapping[str, SubjectSign | None] | None = None,
    content: Mapping[str, ContentVec | None] | None = None,
    by_folder: bool = True,
) -> Grouping:
    """Suggest a grouping of ``items``.

    ``by_folder`` (feature 015): rule 0, photos of different folders never share a group; user
    groups that span folders are split by folder (names kept). Off: as if all were in one folder.

    ``descriptors`` maps each analysed item to its descriptor (``None``: analysed but unreadable);
    a day is refined (rule 4) only when all its photos outside user groups are analysed,
    otherwise it is grouped by time (rule 3), or keeps ``keep``'s suggestion if that covers all
    of them. ``keep``'s user groups stay as they are (rule 5); suggested groups whose members
    are unchanged keep their ids (rule 6). A stack (feature 004) is one unit: no group boundary
    falls inside it, and its cover stands for it when photos are compared. ``subjects`` (feature
    007) maps analysed photos to their subject sign (None: nothing known); a refined day uses the
    subject signal (rule 4b) only when all its photos outside user groups are in it. ``content``
    (feature 011) maps photos to their content vector (None: described but unreadable); likewise a
    refined day uses it (rule 4c) only when all its photos outside user groups are in it.
    """
    index = _StackIndex(stacks)
    by_key = {it.base_key: it for it in items}
    ordered = sorted(by_key.values(), key=lambda it: (folder_order_key(it.subfolder) if by_folder else (),
                                                      _time_key(it.capture_time), it.base_key))
    user_groups: list[Group] = []
    in_user: set[str] = set()
    old_ids: dict[frozenset[str], Group] = {}
    if keep is not None:
        for g in keep.groups:
            if g.is_user:
                keys = tuple(k for k in g.members if k in by_key)
                if not keys:
                    continue
                parts: dict[str, list[str]] = {}
                for k in keys:
                    parts.setdefault(by_key[k].subfolder if by_folder else "", []).append(k)
                for n, part in enumerate(parts.values()):  # the first part keeps the id
                    user_groups.append(replace(g, members=tuple(part)) if n == 0
                                       else replace(g, id=new_id(), members=tuple(part)))
                in_user.update(keys)
            else:
                old_ids[frozenset(g.members)] = g

    # Rule 0 (feature 012): photos of different folders never share a group; days inside a folder.
    days: dict[tuple[str, date | None], list[Item]] = {}
    for it in ordered:
        days.setdefault((it.subfolder if by_folder else "", _day(it.capture_time)), []).append(it)

    segments: list[list[Item]] = []
    for (_folder, day), day_items in days.items():
        if day is None:  # no capture time at all: every photo on its own
            segments.extend([it] for it in day_items if it.base_key not in in_user)
            continue
        free = [it for it in day_items if it.base_key not in in_user]
        if not free:
            continue
        refined = all(it.base_key in descriptors for it in free)
        if not refined and keep is not None:
            stored = _stored_segments(free, keep)
            if stored is not None:
                segments.extend(stored)
                continue
        signs = subjects if subjects is not None and all(it.base_key in subjects for it in free) else None
        vecs = content if content is not None and all(it.base_key in content for it in free) else None
        run: list[Item] = []
        for it in day_items:
            if it.base_key in in_user:  # a user group is a hard boundary
                segments.extend(_segment(run, descriptors, refined, thresholds, index, signs, vecs))
                run = []
            else:
                run.append(it)
        segments.extend(_segment(run, descriptors, refined, thresholds, index, signs, vecs))
    segments = _unite_stacks(segments, index)

    groups: list[Group] = list(user_groups)
    for seg in segments:
        keys = tuple(it.base_key for it in seg)
        old = old_ids.get(frozenset(keys))
        gid = old.id if old is not None else new_id()
        name = old.name if old is not None else None
        groups.append(Group(gid, folder, name, GroupOrigin.SUGGESTED, keys, _day(seg[0].capture_time)))
    return Grouping(groups, list(by_key.values()), by_folder)


def _unite_stacks(segments: list[list[Item]], index: _StackIndex) -> list[list[Item]]:
    """Join segments that share a stack (a stack whose frames are not next to each other)."""
    if not index.of:
        return segments
    owner: dict[str, int] = {}
    merged: list[list[Item] | None] = []
    for seg in segments:
        target = next((owner[s.id] for it in seg if (s := index.of.get(it.base_key)) is not None
                       and s.id in owner), None)
        if target is None:
            merged.append(list(seg))
            target = len(merged) - 1
        else:
            existing = merged[target]
            assert existing is not None
            existing.extend(seg)
        for it in seg:
            st = index.of.get(it.base_key)
            if st is not None:
                owner.setdefault(st.id, target)
    out = [m for m in merged if m]
    for seg in out:
        seg.sort(key=lambda it: (_time_key(it.capture_time), it.base_key))
    return out


def _stored_segments(free: Sequence[Item], keep: Grouping) -> list[list[Item]] | None:
    """``keep``'s suggested groups for these photos, if they cover exactly these photos."""
    keys = {it.base_key for it in free}
    result: list[list[Item]] = []
    seen: set[str] = set()
    by_key = {it.base_key: it for it in free}
    for it in free:
        g = keep.find(it.base_key)
        if g is None or g.is_user:
            return None
        if g.id in seen:
            continue
        if not set(g.members) <= keys:
            return None
        seen.add(g.id)
        result.append([by_key[k] for k in g.members])
    return result


# --------------------------------------------------------------------------------------------
# User edits (US2, data-model.md Group transitions); each returns the new grouping and the
# GroupingChange for the shared history.
# --------------------------------------------------------------------------------------------


def _one_folder(grouping: Grouping, keys: Iterable[str]) -> None:
    if len({grouping.folder_of(k) for k in keys}) > 1:
        raise FolderBoundaryError("Groups stay within their folder")


def _user(g: Group, **changes: object) -> Group:
    return replace(g, origin=GroupOrigin.USER, **changes)  # type: ignore[arg-type]


def _apply(grouping: Grouping, before: Sequence[Group], after: Sequence[Group], label: str
           ) -> tuple[Grouping, GroupingChange]:
    after_ids = {g.id for g in after}
    removed = [g.id for g in before if g.id not in after_ids]
    change = GroupingChange(tuple(before), tuple(after), label)
    return grouping.replaced(removed, after), change


def merge(grouping: Grouping, a: Group, b: Group) -> tuple[Grouping, GroupingChange]:
    """One group from two; the earlier keeps its id, and its name unless only the later has one."""
    if grouping.index(b) < grouping.index(a):
        a, b = b, a
    keys = sorted({*a.members, *b.members}, key=grouping.sort_key)
    _one_folder(grouping, keys)
    name = a.name if a.name is not None or b.name is None else b.name
    merged = _user(a, members=tuple(keys), name=name, day=grouping.day_of(keys[0]))
    return _apply(grouping, (a, b), (merged,), "Merge groups")


def merge_many(grouping: Grouping, groups: Sequence[Group]) -> tuple[Grouping, GroupingChange] | None:
    """One group from several (e.g. the groups of the selected photos); the earliest keeps its id
    and its name, or the first user-given name among the others. ``None`` for fewer than two."""
    unique = sorted({g.id: g for g in groups}.values(), key=grouping.index)
    if len(unique) < 2:
        return None
    first = unique[0]
    keys = sorted({k for g in unique for k in g.members}, key=grouping.sort_key)
    _one_folder(grouping, keys)
    name = first.name if first.name is not None else next((g.name for g in unique if g.name), None)
    merged = _user(first, members=tuple(keys), name=name, day=grouping.day_of(keys[0]))
    return _apply(grouping, unique, (merged,), "Merge groups")


def split(grouping: Grouping, group: Group, at_key: str,
          new_id: Callable[[], str] = _new_id, stacks: Sequence[Stack] = ()) -> tuple[Grouping, GroupingChange]:
    """Two groups: the members before ``at_key`` keep the group, the rest form a new one.

    A split inside a stack moves to the stack's first frame (feature 004: stacks stay whole).
    """
    if at_key not in group.members:
        raise ValueError(f"{at_key!r} is not in the group")
    i = group.members.index(at_key)
    index = _StackIndex(stacks)
    while i > 0 and index.same(group.members[i - 1], group.members[i]):
        i -= 1
    if i == 0:
        raise ValueError("cannot split a group before its first photo")
    first = _user(group, members=group.members[:i])
    second = Group(new_id(), group.folder, None, GroupOrigin.USER, group.members[i:], grouping.day_of(at_key))
    return _apply(grouping, (group,), (first, second), "Split group")


def move(grouping: Grouping, keys: Sequence[str], target: Group | None,
         new_id: Callable[[], str] = _new_id, stacks: Sequence[Stack] = ()) -> tuple[Grouping, GroupingChange] | None:
    """Move photos into ``target`` (``None``: into a new group). ``None`` if nothing changes.

    Moving a frame of a stack moves the whole stack (feature 004).
    """
    keys = [k for k in _StackIndex(stacks).expand(keys) if grouping.find(k) is not None]
    if target is not None:
        keys = [k for k in keys if k not in target.members]
    if not keys:
        return None
    _one_folder(grouping, [*keys, *(target.members if target is not None else ())])
    sources: dict[str, Group] = {}
    for k in keys:
        g = grouping.group_of(k)
        sources.setdefault(g.id, g)
    if target is None and len(sources) == 1:
        (only,) = sources.values()
        if set(only.members) == set(keys):
            return None  # the whole group would just become a new group
    moving = set(keys)
    before: list[Group] = list(sources.values())
    after: list[Group] = []
    for g in sources.values():
        rest = tuple(k for k in g.members if k not in moving)
        if rest:
            after.append(_user(g, members=rest, day=grouping.day_of(rest[0])))
    if target is not None:
        before.append(target)
        members = tuple(sorted({*target.members, *keys}, key=grouping.sort_key))
        after.append(_user(target, members=members, day=grouping.day_of(members[0])))
    else:
        members = tuple(sorted(keys, key=grouping.sort_key))
        folder = next(iter(sources.values())).folder
        after.append(Group(new_id(), folder, None, GroupOrigin.USER, members, grouping.day_of(members[0])))
    return _apply(grouping, before, after, "Move to group")


def rename(grouping: Grouping, group: Group, name: str | None) -> tuple[Grouping, GroupingChange]:
    """Set the group's name (data-model.md Group.name); empty text restores the suggestion."""
    renamed = _user(group, name=validate_group_name(name))
    return _apply(grouping, (group,), (renamed,), "Rename group")


def regroup_all(grouping: Grouping, descriptors: Mapping[str, Descriptor | None],
                stacks: Sequence[Stack] = (), subjects: Mapping[str, SubjectSign | None] | None = None,
                ) -> tuple[Grouping, GroupingChange]:
    """Discard every manual change and name and suggest anew (the user confirmed)."""
    folder = grouping.groups[0].folder if grouping.groups else ""
    fresh = suggest(grouping.items, descriptors, keep=None, folder=folder, stacks=stacks, subjects=subjects,
                    by_folder=grouping.by_folder)
    change = GroupingChange(tuple(grouping.groups), tuple(fresh.groups), "Regroup")
    return fresh, change
