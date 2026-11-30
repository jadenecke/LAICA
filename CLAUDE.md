# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

LAICA is a local, AI/algorithm-assisted photo culling desktop app (Python 3.12, PySide6). The
governing rules are in `.specify/memory/constitution.md`; feature designs live in `specs/`
(Spec Kit). Feature 001 (core culling gallery) is implemented.

## Environment and commands

- Virtualenv at `.venv/` (PyCharm interpreter "Python 3.12 (LAICA)"). Use `.venv/bin/python`,
  `.venv/bin/pip`, `.venv/bin/pytest`, `.venv/bin/ruff`, `.venv/bin/mypy`.
- Install: `.venv/bin/pip install -e ".[dev]"`
- Run: `.venv/bin/python -m laica [folder]`
- Checks: `ruff check .`, `mypy src/laica/core`, `pytest` (runs with sockets disabled).
- Performance budgets: `pytest tests/perf -m perf` (slow, opt-in).
- `.idea/` holds PyCharm settings. Don't edit it by hand.

## Architecture (src/laica)

- `core/` is pure Python with no Qt: models, scanner (JPG+RAW pairing), metadata (exifread plus
  own CR3/RAF readers), fingerprint (moved-folder matching), zoom, session_store (SQLite WAL in
  the per-user data dir), history (undo/redo) and finalize.
- `imaging/`: previews (embedded RAW preview or paired JPEG, Pillow draft decoding), thumbnail
  cache, prefetch (prioritised `JobScheduler`), raw_develop (opt-in full RAW in a subprocess).
- `platform/`: per-user paths and the trash backend.
- `ui/`: main window, gallery model/delegate/view, loupe (large view), finalize dialog, restore
  banner, settings, and the context-routed shortcut registry (`shortcuts.py`).
- Layering: `ui → imaging/core/platform`, `imaging → core`; `core` never imports Qt or `ui`.

## Rules that are easy to break

- Only `core/finalize.py` may remove or move files (ruff `banned-api`, plus
  `tests/unit/test_removal_isolation.py`). Never write into the user's photo folders.
- Every user action needs a shortcut registered in `ui/shortcuts.py`'s registry (one meaning per
  context). `tests/ui/test_shortcut_contract.py` mirrors `contracts/keyboard-shortcuts.md`.
- Worker results reach the GUI through `GuiBridge` (time-boxed draining). Never block the GUI
  thread with I/O or decoding.
- Tests generate synthetic RAW fixtures (`tests/helpers/raw_fixtures.py`); there are no binary
  fixtures in the repo.
