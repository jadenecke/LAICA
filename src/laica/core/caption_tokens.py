"""Byte-level BPE decoding for the caption model (feature 010, research R5): Florence-2 / BART
token ids → text. Only decoding is needed: the task prompt's ids are precomputed in
``models/florence2_vocab.json``. Pure.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from laica.core.clip_tokens import bytes_to_unicode


class CaptionTokens:
    def __init__(self, tokens: list[str], skip: Sequence[int], prompt_ids: Sequence[int], eos: int = 2,
                 decoder_start: int = 2, bos: int = 0) -> None:
        self.tokens = tokens
        self.skip = frozenset(skip)
        self.prompt_ids = list(prompt_ids)
        self.eos = eos
        self.decoder_start = decoder_start
        self.bos = bos
        self._byte = {c: b for b, c in bytes_to_unicode().items()}

    @classmethod
    def from_file(cls, path: Path) -> CaptionTokens:
        d = json.loads(path.read_text(encoding="utf-8"))
        return cls(d["tokens"], d["skip"], d["caption_prompt_ids"], d.get("eos", 2), d.get("decoder_start", 2),
                   d.get("bos", 0))

    def decode(self, ids: Sequence[int]) -> str:
        """Text of ``ids``; special and added tokens are dropped, decoding stops at the end token
        after the first real token."""
        data = bytearray()
        started = False
        for i in ids:
            if i == self.eos and started:
                break
            if i in self.skip or not 0 <= i < len(self.tokens):
                continue
            started = True
            for ch in self.tokens[i]:
                b = self._byte.get(ch)
                if b is not None:
                    data.append(b)
                else:
                    data.extend(ch.encode("utf-8"))
        return data.decode("utf-8", errors="replace")
