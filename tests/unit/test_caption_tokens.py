"""Caption token decoding (feature 010, T009): ids and texts from the reference tokeniser, generated
once with tests/tools/fetch_florence2.py and committed (research R5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from laica.core.caption_tokens import CaptionTokens

REFERENCE = json.loads((Path(__file__).parent / "data" / "caption_token_reference.json").read_text(encoding="utf-8"))
VOCAB = Path(__file__).parents[2] / "src" / "laica" / "models" / "florence2_vocab.json"


@pytest.fixture(scope="module")
def tok() -> CaptionTokens:
    return CaptionTokens.from_file(VOCAB)


@pytest.mark.parametrize("text", list(REFERENCE))
def test_decodes_like_the_reference(tok: CaptionTokens, text: str) -> None:
    assert tok.decode(REFERENCE[text]["ids"]) == REFERENCE[text]["text"]


def test_stops_at_the_end_token_and_has_the_prompt(tok: CaptionTokens) -> None:
    ids = REFERENCE["Two dogs playing in the snow."]["ids"]
    assert tok.decode([*ids, 9058, 3678]) == "Two dogs playing in the snow."
    assert tok.prompt_ids[0] == 0 and tok.prompt_ids[-1] == 2
