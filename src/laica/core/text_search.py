"""Text search and similar photos over a folder's descriptions (feature 010, research R6,
contracts/search-and-names.md). Pure NumPy; the text vectors come from the caller.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum

import numpy as np

from laica.core.descriptions import DescriptionIndex, Vec, normalise

# Starting values; calibrated on testdata only (T039).
T_MATCH = 0.03  # score: query similarity minus the neutral prompt's
T_RAW = 0.20  # raw query similarity
B_CAPTION = 0.02  # every query word (3+ letters) is in the caption or the detailed description
T_SIMILAR = 0.90  # similar photos: image-to-image cosine (testdata/mixed: nearest photo p50 0.99)
MAX_RESULTS = 500
MAX_SIMILAR = 100
NEUTRAL_PROMPT = "a photo"
SHORT_QUERY_WORDS = 3


class SearchKind(Enum):
    TEXT = "TEXT"
    SIMILAR = "SIMILAR"


@dataclass(frozen=True)
class Search:
    """data-model.md Search."""

    kind: SearchKind
    query: str  # the text as typed, or the item key for SIMILAR
    matches: tuple[tuple[str, float], ...] = ()  # best first
    pending: int = 0  # photos not described yet
    label: str = ""  # what the filter chip shows for the query

    @property
    def keys(self) -> list[str]:
        return [k for k, _s in self.matches]


def prompt_for(query: str) -> str:
    """Short queries read better to the model as "a photo of …" (research R6)."""
    q = " ".join(query.split())
    return f"a photo of {q}" if len(q.split()) <= SHORT_QUERY_WORDS else q


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[^\W\d_]+", text.lower()) if len(w) >= 3]


def _all_in(words: list[str], text: str) -> bool:
    """Every query word starts a word of the text ("dog" in "dogs", not "car" in "carpet")."""
    have = set(_words(text))
    return all(any(h.startswith(w) and len(h) - len(w) <= 2 for h in have) for w in words)


def text_matches(index: DescriptionIndex, text_vec: Vec, neutral_vec: Vec, query: str,
                 order: Mapping[str, int] | None = None, pending: int = 0) -> Search:
    """Matches for ``query`` (contracts/search-and-names.md "Text search")."""
    if len(index) == 0:
        return Search(SearchKind.TEXT, query, (), pending)
    t, n = normalise(text_vec), normalise(neutral_vec)
    raw = index.matrix @ t
    score = raw - index.matrix @ n
    words = _words(query)
    if words:
        bonus = np.array([B_CAPTION if _all_in(words, index.text_of(k)) else 0.0 for k in index.keys],
                         dtype=np.float32)
        score = score + bonus
    ok = (score >= T_MATCH) & (raw >= T_RAW)
    pos = order or {}
    found = [(index.keys[i], float(score[i])) for i in np.flatnonzero(ok)]
    found.sort(key=lambda m: (-m[1], pos.get(m[0], 1 << 30), m[0]))
    return Search(SearchKind.TEXT, query, tuple(found[:MAX_RESULTS]), pending)


def similar_matches(index: DescriptionIndex, key: str, order: Mapping[str, int] | None = None,
                    pending: int = 0) -> Search | None:
    """Photos like ``key``: the photo itself first, then by similarity (None: not described)."""
    v = index.vector_of(key)
    if v is None:
        return None
    sims = index.matrix @ v
    pos = order or {}
    found = [(index.keys[i], float(sims[i])) for i in np.flatnonzero(sims >= T_SIMILAR) if index.keys[i] != key]
    found.sort(key=lambda m: (-m[1], pos.get(m[0], 1 << 30), m[0]))
    return Search(SearchKind.SIMILAR, key, ((key, 1.0), *found[:MAX_SIMILAR - 1]), pending)


@dataclass
class SearchState:
    """The active search of the window (none → active → cleared; data-model.md Search state)."""

    active: Search | None = None
    history: list[str] = field(default_factory=list)

    def set(self, search: Search | None) -> None:
        self.active = search
        if search is not None and search.kind is SearchKind.TEXT and search.query not in self.history:
            self.history.append(search.query)


def gallery_order(keys: Sequence[str]) -> dict[str, int]:
    return {k: i for i, k in enumerate(keys)}
