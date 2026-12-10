"""Fetch the caption model for feature 010 (T004, research R2). NOT run by the tests.

Run in a separate environment (never the project venv) with ``huggingface_hub`` and
``transformers``::

    <env>/bin/python tests/tools/fetch_florence2.py <out dir>

Downloads from ``onnx-community/Florence-2-base`` (MIT) the int8 ONNX files and the tokenizer,
then writes into ``<out dir>``:

- ``florence2_base_vision.onnx`` (vision_encoder_int8), ``florence2_base_embed.onnx``
  (embed_tokens_int8), ``florence2_base_encoder.onnx`` (encoder_model_int8),
  ``florence2_base_decoder.onnx`` (decoder_model_merged_int8);
- ``florence2_vocab.json``: id → token for byte-level decoding, the ids to drop, and the
  ``<CAPTION>`` prompt's ids ("What does the image describe?");
- ``caption_token_reference.json``: ids and texts for tests/unit/test_caption_tokens.py.

Copy them to ``src/laica/models/`` and check the SHA-256 values in
``laica.imaging.description_models.CAPTION_SHA256`` (contracts/licenses.md).
Choice (T004): int8 at 512 px input — 1.3 s per caption on one CPU core; fp32 5.8 s, q4 6.0 s.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download
from transformers import AutoTokenizer

REPO = "onnx-community/Florence-2-base"
FILES = {
    "florence2_base_vision.onnx": "onnx/vision_encoder_int8.onnx",
    "florence2_base_embed.onnx": "onnx/embed_tokens_int8.onnx",
    "florence2_base_encoder.onnx": "onnx/encoder_model_int8.onnx",
    "florence2_base_decoder.onnx": "onnx/decoder_model_merged_int8.onnx",
}
TOKENIZER = ["vocab.json", "merges.txt", "tokenizer.json", "tokenizer_config.json", "added_tokens.json",
             "special_tokens_map.json", "config.json"]
PROMPT = "What does the image describe?"
REFERENCE_TEXTS = ["A woman standing on a beach at sunset.", "Two dogs playing in the snow.",
                   "café crème 💍 naïve", 'A man\'s "bike" — 2026', "  spaced  out  "]


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    dl = out / "download"
    for name, remote in FILES.items():
        shutil.copy(hf_hub_download(REPO, remote, local_dir=dl), out / name)
    for f in TOKENIZER:
        hf_hub_download(REPO, f, local_dir=dl)
    vocab = json.loads((dl / "vocab.json").read_text(encoding="utf-8"))
    added = json.loads((dl / "added_tokens.json").read_text(encoding="utf-8"))
    n = max(max(vocab.values()), max(added.values())) + 1
    tokens = [""] * n
    for t, i in {**vocab, **added}.items():
        tokens[i] = t
    tok = AutoTokenizer.from_pretrained(dl)
    data = {"tokens": tokens, "skip": sorted({0, 1, 2, 3} | set(added.values())),
            "caption_prompt_ids": tok(PROMPT)["input_ids"], "eos": 2, "decoder_start": 2, "bos": 0}
    (out / "florence2_vocab.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")),
                                              encoding="utf-8")
    ref = {}
    for t in REFERENCE_TEXTS:
        ids = [2, 0, *tok(t)["input_ids"][1:-1], 2]
        ref[t] = {"ids": ids, "text": tok.decode(ids, skip_special_tokens=True)}
    loc = [0, *tok.convert_tokens_to_ids(["<loc_5>"]), *tok("x")["input_ids"][1:]]
    ref["<loc_5>x</s>"] = {"ids": loc, "text": tok.decode(loc, skip_special_tokens=True)}
    (out / "caption_token_reference.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
