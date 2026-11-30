# LAICA

Local, assistive photo culling. LAICA shows a shoot as a fast gallery in which every JPG and its
matching RAW are one item. You keep, reject and rate photos entirely from the keyboard, and the
files you reject leave the folder only after you have reviewed and confirmed a list of them.

## Guarantees

- **Strictly local.** No network access, no telemetry. The test suite fails any test that opens
  a socket.
- **You decide.** LAICA never marks, rates or removes anything on its own.
- **No silent deletion.** Reject is only a mark. Files are removed only in **Finalize**, after an
  overview of every file involved (JPG, RAW and `.xmp` sidecars) and an explicit confirmation.
  They go to the system Trash / Recycle Bin. Permanent deletion needs a second confirmation.
  Only one module (`src/laica/core/finalize.py`) may remove files, and a lint rule enforces it.
- **Originals are never modified.** Marks and ratings live in LAICA's own catalog in the per-user
  data folder, not in your photo folders.

## Install

Requires Python 3.12 on Windows, macOS or Linux.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Run

```bash
python -m laica                      # then Ctrl/⌘+O, or drop a folder on the window
python -m laica /path/to/shoot
```

Press `?` at any time for the full list of keyboard shortcuts. The most important ones:

| Action | Key |
|--------|-----|
| Keep / Reject / Clear mark | P / X / U |
| Rate 1–5, clear rating | 1–5, 0 |
| Large view on / off | Enter or Space (Esc to leave) |
| Zoom fit ↔ 100 %, zoom steps | Z, + / − (in the large view) |
| Undo / Redo | Ctrl/⌘+Z, Ctrl/⌘+Shift+Z |
| Filter by mark / minimum rating | Ctrl/⌘+0…3, Shift+1…5 (Esc clears) |
| Finalize (review and remove rejected files) | Ctrl/⌘+Enter |

## Develop

```bash
ruff check .                         # lint, including the file-removal ban
mypy src/laica/core                  # strict typing of the core
pytest                               # unit, integration and UI tests (no network)
pytest tests/perf -m perf            # performance budgets (slow; CPU-only reference machine)
LAICA_REAL_TRASH=1 pytest tests/integration/test_finalize_real_trash.py   # uses the real Trash
python -m tests.tools.make_sample_folder /tmp/laica-sample   # folder for manual checks
```

Design documents for the current feature are in `specs/001-core-culling-gallery/`. The project
rules are in `.specify/memory/constitution.md`.
