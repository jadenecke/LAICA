# Contract: Licences of Everything LAICA Uses

LAICA will be published as an **open-source, non-commercial project**. Every component below is
open source and may be redistributed; none restricts commercial use by others (so LAICA itself can
carry any OSI licence the owner chooses). Facts read on 2026-12-03 from the installed packages'
metadata and licence files, and for the models from their own pages (research.md F1, F2).

## Runtime components (installed with LAICA)

| Component | Version (dev env) | Licence | Notes |
|-----------|------------------|---------|-------|
| Python | 3.12 | PSF-2.0 | |
| Qt / PySide6 (+ Essentials, Addons, shiboken6) | 6.12.0 | **LGPL-3.0-only** OR GPL-2.0-only OR GPL-3.0-only | LAICA uses Qt under the LGPL-3.0: dynamically linked, not modified; users can replace the Qt libraries |
| rawpy | 0.28.0 | MIT | Wheel bundles **LibRaw: LGPL-2.1 or CDDL-1.0** (LICENSE.LibRaw) |
| Pillow | 13.0.0 | MIT-CMU (HPND) | |
| NumPy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Wheel bundles OpenBLAS (BSD-3-Clause), LAPACK (BSD-3-Clause-Open-MPI), GCC runtime libgfortran (**GPL-3.0-or-later WITH GCC-exception-3.1** — the exception allows use in any program) |
| ExifRead | 3.5.1 | BSD-3-Clause | |
| Send2Trash | 2.2.0 | BSD-3-Clause | |
| platformdirs | 4.14.9 | MIT | |
| **OpenCV** (`opencv-python-headless`) — **new in feature 005** | 5.1.0.95 (≥ 4.10 required) | **Apache-2.0** (OpenCV); opencv-python packaging scripts **MIT** | "All wheels ship with **FFmpeg** licensed under the **LGPLv2.1**" (dynamically linked, not used by LAICA); further bundled parts in the wheel's LICENSE-3RD-PARTY.txt (copied into the licences folder at implementation and listed here) |

## Bundled models (shipped inside LAICA) — new in feature 005

| Model | File | Licence | Copyright / source |
|-------|------|---------|--------------------|
| **YuNet** face detector | `face_detection_yunet_2023mar.onnx` | **MIT** | © 2020 Shiqi Yu; github.com/opencv/opencv_zoo, models/face_detection_yunet (LICENSE in that directory) |
| **SFace** face recognition (int8 variant) | `face_recognition_sface_2021dec_int8.onnx` | **Apache-2.0** | OpenCV model zoo, models/face_recognition_sface (LICENSE in that directory); paper arXiv 2205.12010 |

Training data of both models is not stated on their pages; their licences grant use and
redistribution.

| File (src/laica/models/) | Size | SHA-256 |
|--------------------------|------|---------|
| `face_detection_yunet_2023mar.onnx` | 232,589 bytes | `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4` |
| `face_recognition_sface_2021dec_int8.onnx` | 9,896,933 bytes | `2b0e941e6f16cc048c20aee0c8e31f569118f65d702914540f7bfdc14048d78a` |

The int8 SFace variant was chosen over the fp32 file (38.7 MB): model-card accuracy 99.32 % vs
99.40 % (LFW), a quarter of the size, faster on the CPU (T003, 2026-12-03).

Licence texts shipped with LAICA: `src/laica/licenses/` (index in its `README.txt`). The OpenCV
wheel's own files are copied there: `OpenCV-third-party.txt` (OpenCV, FFmpeg, libvpx, libpng,
zlib, codecs … — about 30 bundled libraries, each with its licence) and `opencv-python-MIT.txt`
(the packaging scripts, MIT).

## Rejected for licence reasons

| Component | Why not |
|-----------|---------|
| InsightFace models (SCRFD, ArcFace, buffalo_*) | "ALL models are available for non-commercial research purposes only" — cannot be redistributed under an open-source licence that permits any use |

## Development tools (not shipped)

| Tool | Version | Licence |
|------|---------|---------|
| pytest | 9.2.0 | MIT |
| pytest-qt | 4.5.0 | MIT |
| pytest-socket | 0.8.1 | MIT |
| ruff | 0.17.6 | MIT |
| mypy | 2.4.1 | MIT |
| Spec Kit (`.specify/`) | 1.4.6.dev0 | MIT (github/spec-kit) — to be confirmed at publication |

## Obligations LAICA fulfils

- **Apache-2.0** (OpenCV, SFace): ship the licence text; keep copyright and NOTICE content →
  `src/laica/licenses/` holds `Apache-2.0.txt` and OpenCV's NOTICE / third-party file; the About
  dialog names both.
- **MIT / BSD / MIT-CMU / PSF**: keep copyright notices and licence texts →
  `src/laica/licenses/`.
- **LGPL** (Qt, LibRaw, FFmpeg): use the libraries unmodified as separate, replaceable shared
  libraries (as installed by pip); name them and their licence in the About dialog and this file;
  a packaged installer (if made later) must keep them as separate files and include the LGPL text.
- **GCC runtime exception** (libgfortran in NumPy): no obligation for LAICA beyond keeping the
  notice.

## Open item for the owner (before publishing)

LAICA's own licence: `pyproject.toml` still says `license = "LicenseRef-Proprietary"`. All
components above are compatible with common open-source licences (e.g. MIT, Apache-2.0,
GPL-3.0-or-later); the choice is the owner's.

## Checks (tests)

- Every runtime dependency in `pyproject.toml` and every file in `src/laica/models/` has a row in
  this file and in the About dialog (`tests/unit/test_licenses.py`).
- Every licence named in the About dialog has its text in `src/laica/licenses/`.
