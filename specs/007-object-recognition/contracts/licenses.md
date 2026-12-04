# Contract: Licences (feature 007 additions)

This extends [005 contracts/licenses.md](../../005-face-recognition/contracts/licenses.md). No new
library is added; there are two new bundled models. The facts were read on 2026-12-04 from the
models' own release pages and licence files (research R1, R2).

## Bundled models

| Model | File (src/laica/models/) | Licence | Copyright / source |
|-------|--------------------------|---------|--------------------|
| **YOLOX-tiny** object detector | `object_detection_yolox_tiny.onnx` | **Apache-2.0** | © 2021-2022 Megvii Inc.; github.com/Megvii-BaseDetection/YOLOX, release 0.1.1rc0 (`yolox_tiny.onnx`); paper arXiv 2107.08430 |
| **U²-Net-p** salient object detection | `salient_u2netp.onnx` | **Apache-2.0** (weights and model, github.com/xuebinqin/U-2-Net) | © Xuebin Qin et al., Pattern Recognition 2020; ONNX export by the rembg project (**MIT**, © 2020 Daniel Gatis), release v0.0.0 `u2netp.onnx` |

| File | Size | SHA-256 |
|------|------|---------|
| `object_detection_yolox_tiny.onnx` | 20,219,662 bytes | `427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7` |
| `salient_u2netp.onnx` | 4,574,861 bytes | `309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8` |

**Training data**:
- YOLOX was trained on COCO 2017. The annotations are CC BY 4.0; the images come from Flickr
  under various licences.
- U²-Net was trained on DUTS-TR.

The model licences grant use and redistribution of the weights; the training data is not shipped.

**Excluded** (copyleft):
- Ultralytics YOLOv5 / v8 / v11 (AGPL-3.0);
- YOLOv6, YOLOv7, YOLOv9 (GPL-3.0).

## Library: ONNX Runtime (GPU for the subject models, added 2026-12-05)

| Component | Version (dev env) | Licence | Notes |
|-----------|------------------|---------|-------|
| **onnxruntime** (macOS dependency) | 1.32.0 | **MIT**, © Microsoft Corporation | Includes the Core ML execution provider (GPU / Neural Engine). Bundled third-party parts listed in its ThirdPartyNotices.txt (shipped as `ONNXRuntime-third-party.txt`); no GPL parts |
| onnxruntime-directml (optional extra `gpu-windows`) | — | MIT (ONNX Runtime) | **DirectML redistributable's own licence still to be checked** before it becomes a default dependency on Windows |
| onnxruntime-gpu (optional extra `gpu-cuda`) | — | MIT (ONNX Runtime) | Needs the user's own CUDA installation (NVIDIA licence) |

## Licence texts shipped (`src/laica/licenses/`)

- `Apache-2.0.txt` (exists) covers YOLOX and U²-Net. `README.txt` gets one row per model, with
  copyright lines.
- `rembg-MIT.txt` is **new**: the MIT notice of the ONNX export.
- `ONNXRuntime-MIT.txt` and `ONNXRuntime-third-party.txt` are **new**: ONNX Runtime and its bundled parts.

`tests/unit/test_licenses.py` checks:
- every file in `src/laica/models/` has a README row;
- the SHA-256 values above match `imaging/subject_models.MODEL_SHA256`.
