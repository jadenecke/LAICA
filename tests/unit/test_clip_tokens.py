"""CLIP tokeniser (feature 010, T008): the ids of the reference tokeniser, generated once by
tests/tools/export_clip.py and committed as numbers (research R5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from laica.core.clip_tokens import CONTEXT, ClipTokenizer

REFERENCE = json.loads((Path(__file__).parent / "data" / "clip_token_reference.json").read_text(encoding="utf-8"))
VOCAB = Path(__file__).parents[2] / "src" / "laica" / "models" / "clip_bpe_vocab.json"


@pytest.fixture(scope="module")
def tok() -> ClipTokenizer:
    return ClipTokenizer.from_file(VOCAB)


@pytest.mark.parametrize("text", list(REFERENCE))
def test_matches_the_reference(tok: ClipTokenizer, text: str) -> None:
    assert tok.encode(text) == REFERENCE[text]


def test_shape_and_end_token(tok: ClipTokenizer) -> None:
    ids = tok.encode(" ".join(["word"] * 200))
    assert len(ids) == CONTEXT and ids[0] == tok.sot and ids[-1] == tok.eot
