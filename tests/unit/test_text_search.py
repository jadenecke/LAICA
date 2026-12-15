"""Text search and similar photos (feature 010, T022, T036; contracts/search-and-names.md)."""

from __future__ import annotations

import numpy as np

from laica.core import text_search as ts
from laica.core.descriptions import Description, DescriptionIndex
from laica.core.text_search import SearchKind, prompt_for, similar_matches, text_matches
from tests.helpers.descriptions import NEUTRAL, axis, photo, toward

Q = axis(7)  # the query's text vector (orthogonal to NEUTRAL)


def _index(rows: dict[str, tuple[np.ndarray, str]]) -> DescriptionIndex:
    idx = DescriptionIndex()
    idx.add(Description(k, "s", v, c) for k, (v, c) in rows.items())
    return idx


def test_short_queries_are_wrapped() -> None:
    assert prompt_for("dog") == "a photo of dog"
    assert prompt_for("  red   car ") == "a photo of red car"
    assert prompt_for("a dog jumping into water") == "a dog jumping into water"


def test_matches_best_first_with_thresholds() -> None:
    idx = _index({
        "strong": (photo(Q, 0.32, 0.20), "A dog."),
        "weak": (photo(Q, 0.25, 0.20), "Grass."),
        "busy": (photo(Q, 0.30, 0.29), "Many things."),  # high raw, but as high as the neutral prompt
        "far": (photo(Q, 0.05, 0.20), "A car."),
    })
    s = text_matches(idx, Q, NEUTRAL, "zzz")
    assert s.kind is SearchKind.TEXT and s.keys == ["strong", "weak"]
    assert s.matches[0][1] > s.matches[1][1]


def test_raw_threshold() -> None:
    idx = _index({"low": (photo(Q, ts.T_RAW - 0.01, 0.0), "x")})
    assert text_matches(idx, Q, NEUTRAL, "zzz").keys == []


def test_caption_words_add_a_bonus() -> None:
    idx = _index({"a": (photo(Q, 0.28, 0.20, other=300), "A red car."),
                  "b": (photo(Q, 0.29, 0.20, other=301), "A bus.")})
    assert text_matches(idx, Q, NEUTRAL, "red car").keys == ["a", "b"]
    assert text_matches(idx, Q, NEUTRAL, "zzz").keys == ["b", "a"]


def test_equal_scores_follow_the_gallery_order_and_the_limit() -> None:
    v = photo(Q, 0.3, 0.2)
    idx = _index({f"k{i}": (v, "") for i in range(ts.MAX_RESULTS + 20)})
    order = {f"k{i}": -i for i in range(ts.MAX_RESULTS + 20)}  # reversed gallery
    s = text_matches(idx, Q, NEUTRAL, "zzz", order, pending=3)
    assert len(s.matches) == ts.MAX_RESULTS and s.keys[0] == f"k{ts.MAX_RESULTS + 19}" and s.pending == 3


def test_a_generic_query_matches_nothing() -> None:
    idx = _index({"a": (photo(NEUTRAL, 0.0, 0.3), "A photo.")})
    assert text_matches(idx, NEUTRAL, NEUTRAL, "photo").keys == []  # "photo" ≈ the neutral prompt


def test_empty_index() -> None:
    assert text_matches(DescriptionIndex(), Q, NEUTRAL, "dog", pending=5).matches == ()


def test_similar_photos() -> None:
    base = axis(50)
    idx = _index({"me": (base, ""), "twin": (toward(base, 0.97, 60), ""), "close": (toward(base, 0.92, 61), ""),
                  "other": (toward(base, 0.85, 62), "")})
    s = similar_matches(idx, "me")
    assert s is not None and s.kind is SearchKind.SIMILAR and s.keys == ["me", "twin", "close"]
    assert similar_matches(idx, "missing") is None


def test_query_words_match_whole_words_of_caption_or_detail() -> None:
    from laica.core.text_search import _all_in

    assert _all_in(["dog"], "Two dogs on a beach.")
    assert not _all_in(["car"], "A close up of a carpet.")
    assert _all_in(["grey", "rug"], "A rug. A grey rug on the floor.")
