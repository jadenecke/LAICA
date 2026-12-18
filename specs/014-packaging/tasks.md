---
description: "Task list for feature 014: packaging (macOS, first step)"
---

# Tasks: Packaging (macOS, first step)

**Input**: Design documents from `/specs/014-packaging/`

**Tests**: Included for the runtime change (self-check) and the recipe's rules; the build and the
app's self-check run locally and in CI.

## Format: `[ID] [P?] [Story] Description`

- **[Story]**: US1 install and start, US2 models on first start, US3 built automatically

---

## Phase 1: Setup

- [X] T001 Baseline (`ruff check .`, `mypy`, `pytest`) in specs/014-packaging/checklists/validation.md (new)
- [X] T002 [P] `package` extra (`pyinstaller>=6.10`) in pyproject.toml; `build/`, `dist/` in .gitignore; install it in .venv

## Phase 2: Foundational

- [X] T003 Self-check in src/laica/selfcheck.py (contracts/build-and-selfcheck.md: bundled models through the app's own loaders, vocabularies, licences; large models reported as "downloaded on first start") and `--self-check` / `--version` in src/laica/app.py (no window, no network)
- [X] T004 [P] Tests in tests/unit/test_selfcheck.py: passes in the source tree; fails (exit 1) when a bundled model is missing (monkeypatched path); `--version` prints `laica.__version__`; no window and no socket

## Phase 3: User Story 1 - Install and start LAICA on a Mac (P1) 🎯 MVP

- [X] T005 [US1] Launcher packaging/launcher.py (`freeze_support()` first, then `laica.app.main`)
- [X] T006 [US1] Recipe packaging/laica.spec (one-folder windowed app; resources of `laica` minus `EXCLUDED_MODELS`; Info.plist: name, bundle id `app.laica.LAICA`, version from `laica.__version__`, macOS 13, high resolution)
- [X] T007 [US1] Build script packaging/build_macos.sh (clean, PyInstaller, app self-check, dmg with an Applications link and packaging/dmg-readme.txt)
- [X] T008 [P] [US1] Recipe tests in tests/unit/test_packaging.py (excluded models match `clip_model` / `caption_model` file names; no personal name in the spec; one version source)
- [X] T009 [US1] Build locally; run the app's self-check; start the app offscreen-safe (`--version`) and measure start to main window (SC-003); check worker processes spawn without new windows (FR-004); record in validation.md

## Phase 4: User Story 2 - Description models on first start (P1)

- [X] T010 [US2] Confirm the app finds no CLIP / Florence-2 inside and that `model_download.missing()` lists them with empty temporary LAICA folders, and none when they are in the data folder (run the bundled interpreter via the app's self-check output); record in validation.md

## Phase 5: User Story 3 - Built automatically (P2)

- [X] T011 [US3] Workflow .github/workflows/package-macos.yml (tags `v*` + manual; `macos-14`; tag = `v` + version check; build script; upload artifact; `gh release upload --clobber` for tags with `contents: write`)

## Phase 6: Polish

- [X] T012 [P] Docs: README "Install on macOS" (right-click ▸ Open, Apple silicon, models on first start), CLAUDE.md (packaging folder, self-check, excluded models)
- [X] T013 Full checks (`ruff`, `mypy`, `pytest`), record in validation.md
- [ ] T014 Walkthrough K1–K4 of specs/014-packaging/quickstart.md with the user (K4 needs a push by the user)

## Dependencies

Setup → T003/T004 → US1 (T005–T009) → US2 (T010) → US3 (T011) → Polish.
