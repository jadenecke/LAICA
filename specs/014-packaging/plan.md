# Implementation Plan: Packaging (macOS, first step)

**Branch**: `014-packaging` | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

## Summary

PyInstaller builds `LAICA.app` (one-folder bundle, windowed) from a versioned spec
(`packaging/laica.spec`); `packaging/build_macos.sh` runs it and wraps the app in a dmg with
`hdiutil`. The spec collects the `laica` package's resources except the CLIP and Florence-2 ONNX
files (they are downloaded on first start, as today). `laica.app.main` gains `--self-check`
(loads the bundled models through the normal loaders, checks licences and vocabularies, exits
without a window). `.github/workflows/package-macos.yml` builds on `macos-14` for `v*` tags and
manual runs, self-checks, uploads the dmg and attaches it to the release ([research](research.md)).

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: PyInstaller 6.x (build only: new `package` extra); `hdiutil` (macOS)

**Storage**: unchanged (per-user folders, FR-003)

**Testing**: pytest (unit: self-check passes in the source tree and fails without a model;
packaging recipe: excluded files, bundle id without personal names, version from one place);
the build itself and the app's self-check run in CI and locally (not in the pytest suite)

**Target Platform**: macOS 13+ on Apple silicon (arm64)

**Project Type**: desktop app

**Performance Goals**: start to the main window < 5 s (SC-003); dmg < 400 MB (SC-001)

**Constraints**: no network during build of the app's content except pip; no network at runtime
without consent (constitution I); spawn-based workers must work frozen (FR-004); no personal names
in bundle metadata (FR-008)

**Scale/Scope**: build recipe, one CLI flag, one workflow, docs

## Constitution Check

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | The app makes no network access except the existing, consented model download; the self-check is offline | ✅ |
| II. Suggest, Never Decide | Unchanged | ✅ |
| III. No Silent Deletion | Unchanged | ✅ |
| IV. Fast and Responsive | Same code; start time measured (SC-003) | ✅ |
| V. CPU-First | Core ML / CPU as in the source version | ✅ |
| VI. Stack-Aware | Unchanged | ✅ |
| VII. Keyboard-First | No new user action | ✅ |
| VIII. Portability | macOS first; the PyInstaller recipe is the base for Windows / Linux later | ✅ (partial by design) |
| IX. Minimal Design | Unchanged | ✅ |

## Design

- `packaging/laica.spec`: entry `packaging/launcher.py` (calls `multiprocessing.freeze_support()`
  then `laica.app.main`); `collect_data_files("laica")` minus the large model files
  (`EXCLUDED_MODELS`, the names from `clip_model` / `caption_model`); hidden imports found by the
  self-check; `BUNDLE` with name LAICA, bundle id `app.laica.LAICA`, version from
  `laica.__version__`, `NSHighResolutionCapable`, minimum macOS 13.
- `packaging/build_macos.sh`: clean `build/` and `dist/`, run PyInstaller, run
  `LAICA.app/Contents/MacOS/LAICA --self-check`, create
  `dist/LAICA-<version>-macOS-arm64.dmg` (`hdiutil create -format UDZO` from a folder with the app,
  an Applications link and a short "Read me first.txt").
- `laica/app.py`: `--self-check` (also `--version`): `laica/selfcheck.py` loads YuNet + SFace
  (OpenCV), YOLOX + U²-Net (ONNX Runtime), checks vocabularies and licences, reports CLIP /
  Florence-2 as "download on first start" when missing; prints a summary; exit status.
- `pyproject.toml`: `package = ["pyinstaller>=6.10"]` extra; version stays in one place
  (`laica.__version__`, `pyproject` dynamic version).
- `.github/workflows/package-macos.yml`: on `push: tags: ["v*"]` and `workflow_dispatch`;
  `macos-14`; checks the tag equals `v` + `laica.__version__`; builds; uploads the artifact;
  `softprops/action-gh-release` (or `gh release upload`) attaches it for tags; `permissions:
  contents: write`.
- Docs: README "Install on macOS" (right-click ▸ Open), CLAUDE.md, `.gitignore` (`build/`,
  `dist/`).

## Project Structure

```text
packaging/
├── launcher.py          # frozen entry point
├── laica.spec           # PyInstaller recipe
├── build_macos.sh       # app + dmg
└── dmg-readme.txt       # "Read me first" inside the dmg
src/laica/
├── app.py               # --self-check, --version
└── selfcheck.py         # what the self-check loads
.github/workflows/package-macos.yml
tests/unit/test_packaging.py
```

**Structure Decision**: Build files live in `packaging/` (not shipped); the only runtime change is
the self-check, which also serves CI.

## Complexity Tracking

None.
