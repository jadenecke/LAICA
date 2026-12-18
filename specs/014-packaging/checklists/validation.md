# Validation: Packaging (feature 014)

App runs for checks used temporary LAICA folders (`LAICA_DATA_DIR` / `LAICA_CACHE_DIR`) and
`QT_QPA_PLATFORM=offscreen` (no window on the screen).

## Baseline (T001, 2026-12-18, branch `014-packaging` at main 30fd466)

- `ruff check .`: all checks passed · `mypy`: no issues (107 files) · `pytest`: 1385 passed, 2 skipped

## Build (T009, T010; Apple silicon, PyInstaller 6.22.3)

- `packaging/build_macos.sh`: 1 min 20 s; `LAICA.app` 300 MB, dmg 133 MB (SC-001 < 400 MB ✅)
- Bundle: only the four small models inside (no CLIP / Florence-2); id `app.laica.LAICA`,
  version 0.1.0, ad-hoc signature
- App self-check inside the bundle: all checks pass, incl. the worker process (SC-002 ✅)
- Start (offscreen, temporary folders, a test folder of 12 photos): catalog after 1.2 s, first
  thumbnail on disk after 2.2 s (SC-003 < 5 s ✅); 5 workers + resource tracker as child processes,
  no further LAICA (FR-004 ✅)
- Found and fixed: after a forced quit the workers stayed alive (also in the source version).
  Workers now watch their parent and exit; after killing the built app all processes ended within
  0.5 s; test `test_workers_end_when_laica_is_killed` fails without the fix
- Models (US2): empty data folder → "6 file(s) downloaded on first start"; models in the data
  folder → "present" ✅

## Checks (T013)

- `ruff check .`: all checks passed · `mypy`: no issues (108 files)
- `pytest`: 1393 passed, 2 skipped, 19 deselected
- Workflow `.github/workflows/package-macos.yml`: not run yet (needs a push by the user; K4)
- Walkthrough K1–K4: open — to do with the user
