# Contract: Trace Guarantees (feature 013)

## During an anonymous session

| Store / place | Read | Write |
|---|---|---|
| Dataset file | yes | yes (everything about the folder) |
| General catalog `sessions.sqlite3` | settings only, except `recent.folders`, `export.last_target_parent` | **never** |
| `people.sqlite3` | **never** | **never** |
| Thumbnail cache `thumbs-v1/` | **never** | **never** |
| `coreml/`, `models/` | yes | yes (model files only; no shoot data) |
| Photo folder | yes (photos) | **never** (Finish moves files only as confirmed by the user, as in normal mode) |
| Recent folders, reopen-last, moved-folder restore, person library | **not used** | **never** |

The window never opens the general catalog for writing while anonymous: the general
`SessionStore` stays open (the app owns it) but every write path checks the session mode
(`MainWindow.anonymous`), and the dataset store is the one handed to features.

## After the session

- Closing an anonymous session writes nothing outside the dataset.
- Normal sessions never see anonymous data (different files).

## Test obligations

1. Trace test (A8): data and cache folders byte-identical before/after a full anonymous session,
   apart from model files; folder path and photo names not found in them.
2. Inflow test: a folder with general decisions, groups, faces and named people opens anonymously
   with none of them; the dataset contains no general rows.
3. Single-file test: after closing, the dataset directory holds only the dataset file.
4. Delete test: after `delete_dataset`, the file and journal are gone.
5. Every future writer to the data or cache folders must be added to this table and to the trace
   test.

## Audit (T014, 2026-12-18)

Writers outside the open session, searched in `src/laica` (`SessionStore(`, `PeopleStore(`,
`set_setting(`, `QSettings`, `saveGeometry`, `app_data_dir`, `app_cache_dir`, `thumb_cache_dir`):

- All preferences (thumbnail size, keys, switches, sidebar layout, `export.last_target_parent`,
  `descriptions.download_ask` …) are written through the window's current `store`, which is the
  dataset during an anonymous session; controllers read `window.store` at call time.
- The people controller's store is swapped with the session (`_switch_stores`).
- Thumbnails: `thumb_cache_dir` is `dataset:<path>`; workers store them in the dataset's
  `dataset_thumb` table (revised 2026-12-18; nothing in the cache folder).
- No `QSettings`, no saved window geometry, no log files, no temporary files.
- Writers to `models/` (model download) and `coreml/` (compiled models) hold no shoot data.
- File dialogs of the anonymous actions: Qt's own dialog with empty history (research A7); a probe
  showed no write to Qt's settings.
