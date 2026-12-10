"""Export the CLIP model for feature 010 (T003, research R1). NOT run by the tests.

Run in a separate environment (never the project venv) with ``torch``, ``open_clip_torch``,
``onnx`` and ``onnxruntime``::

    <env>/bin/python tests/tools/export_clip.py <out dir>

Writes into ``<out dir>``:

- ``clip_vitb32_image.onnx``: input ``image`` 1×3×224×224 float32 → ``vector`` 1×512, L2-normalised;
- ``clip_vitb32_text.onnx``: input ``tokens`` 1×77 int64 → ``vector`` 1×512, L2-normalised;
  both with 8-bit weights in blocks of 32 (weight-only, activations stay float: dynamic int8
  lost too much, text cosine 0.91–0.96); the text model's token table in fp16;
- ``clip_bpe_vocab.json``: the BPE merges (the vocabulary follows from them, research R5);
- ``clip_token_reference.json``: token ids of fixed texts, for tests/unit/test_clip_tokens.py.

Then checks the int8 models against PyTorch (cosine ≥ 0.99 on synthetic inputs).
"""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import open_clip
import torch
from onnx import TensorProto, helper, numpy_helper
from onnxruntime.quantization.matmul_nbits_quantizer import (
    DefaultWeightOnlyQuantConfig,
    MatMulNBitsQuantizer,
)

MODEL = "ViT-B-32"
PRETRAINED = "datacomp_xl_s13b_b90k"

REFERENCE_TEXTS = [
    "a photo of a dog",
    "Two people walking on a beach at sunset.",
    "RED CAR at night!!!",
    "don't stop, it's 2026",
    "café crème",
    "rings on hands 💍",
    "a b c d e f g",
    "   spaces    everywhere   ",
    "hyphen-ated words and under_scores",
    "numbers 1234567890",
    "",
    " ".join(["word"] * 100),
]


class _Image(torch.nn.Module):
    def __init__(self, model: torch.nn.Module) -> None:
        super().__init__()
        self.model = model

    def forward(self, image: torch.Tensor) -> torch.Tensor:
        return self.model.encode_image(image, normalize=True)


class _Text(torch.nn.Module):
    def __init__(self, model: torch.nn.Module) -> None:
        super().__init__()
        self.model = model

    def forward(self, tokens: torch.Tensor) -> torch.Tensor:
        return self.model.encode_text(tokens, normalize=True)


def _export(module: torch.nn.Module, example: torch.Tensor, name: str, path: Path) -> None:
    torch.onnx.export(module, (example,), str(path), input_names=[name], output_names=["vector"],
                      opset_version=17, dynamo=False)


def _quantise(src: Path, dst: Path) -> None:
    cfg = DefaultWeightOnlyQuantConfig(block_size=32, is_symmetric=True, bits=8)
    q = MatMulNBitsQuantizer(onnx.load(str(src)), algo_config=cfg)
    q.process()
    model = q.model.model
    inits = {i.name: i for i in model.graph.initializer}
    for node in list(model.graph.node):  # the token table (49408 × 512) as fp16 plus a Cast
        w = inits.get(node.input[0]) if node.op_type == "Gather" else None
        if w is None or len(w.dims) != 2 or w.dims[0] < 40000:
            continue
        w.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(w).astype(np.float16), w.name))
        out = node.output[0]
        node.output[0] = out + "_f16"
        cast = helper.make_node("Cast", [out + "_f16"], [out], to=TensorProto.FLOAT, name=node.name + "_cast")
        model.graph.node.insert(list(model.graph.node).index(node) + 1, cast)
    onnx.save(model, str(dst))


def _cos(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a.reshape(-1), b.reshape(-1)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    model, _, _ = open_clip.create_model_and_transforms(MODEL, pretrained=PRETRAINED)
    model.eval()
    tokenizer = open_clip.get_tokenizer(MODEL)

    tmp = out / "fp32"
    tmp.mkdir(exist_ok=True)
    img = torch.randn(1, 3, 224, 224)
    tok = tokenizer(["a photo of a dog"])
    with torch.no_grad():
        _export(_Image(model), img, "image", tmp / "image.onnx")
        _export(_Text(model), tok, "tokens", tmp / "text.onnx")
    for src, dst in (("image.onnx", "clip_vitb32_image.onnx"), ("text.onnx", "clip_vitb32_text.onnx")):
        _quantise(tmp / src, out / dst)

    # check the int8 models against PyTorch
    rng = np.random.default_rng(1)
    si = ort.InferenceSession(str(out / "clip_vitb32_image.onnx"), providers=["CPUExecutionProvider"])
    st = ort.InferenceSession(str(out / "clip_vitb32_text.onnx"), providers=["CPUExecutionProvider"])
    worst = 1.0
    with torch.no_grad():
        for _ in range(5):
            low = torch.from_numpy(rng.standard_normal((1, 3, 14, 14)).astype(np.float32))
            x = torch.nn.functional.interpolate(low, size=224, mode="bilinear").numpy()  # image-like
            ref = model.encode_image(torch.from_numpy(x), normalize=True).numpy()
            worst = min(worst, _cos(ref, si.run(None, {"image": x})[0]))
        for text in REFERENCE_TEXTS[:5]:
            t = tokenizer([text])
            ref = model.encode_text(t, normalize=True).numpy()
            worst = min(worst, _cos(ref, st.run(None, {"tokens": t.numpy().astype(np.int64)})[0]))
    print(f"worst cosine 8-bit vs PyTorch: {worst:.5f}")
    if worst < 0.99:
        raise SystemExit("8-bit models differ too much")

    # vocabulary: the merges of open_clip's bpe file (header line skipped, as CLIP does)
    bpe = Path(open_clip.tokenizer.default_bpe())
    with gzip.open(bpe) as f:
        lines = f.read().decode("utf-8").split("\n")
    merges = lines[1:49152 - 256 - 2 + 1]
    (out / "clip_bpe_vocab.json").write_text(json.dumps({"merges": merges}, ensure_ascii=False))
    ref_ids = {text: [int(i) for i in tokenizer([text])[0].tolist()] for text in REFERENCE_TEXTS}
    (out / "clip_token_reference.json").write_text(json.dumps(ref_ids, ensure_ascii=False))
    for f in sorted(tmp.glob("*")):
        f.unlink()
    tmp.rmdir()
    for f in sorted(out.glob("*.*")):
        print(f.name, f.stat().st_size)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
