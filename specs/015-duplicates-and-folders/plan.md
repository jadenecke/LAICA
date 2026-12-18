# Implementation Plan: Duplicates and Folder Separation

**Branch**: `015-duplicates-and-folders` | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

## Summary

**Folder separation** becomes a per-folder switch (`folder_session.folder_sections`, additive
column, default 1) with an action `view.folder_sections` (Mod+Shift+E, View menu). A `by_folder`
flag flows into the pure code that feature 012 made folder-aware: `sort_items`, `Grouping`
(`sort_key`, day index, labels, boundary checks), `suggest` (rule 0 only when on; on → user groups
spanning folders are split), `stacks.recognise`, export numbering and content names; the list shows
headings only when on.

**Duplicates**: `core/duplicates.py` (pure) finds candidate sets from descriptors (perceptual hash
Hamming ≤ 4 within buckets of equal image dimensions, orientation ignored; numpy pairwise per
bucket), confirms them with content hashes, and picks the original (most complete). Hashes come
from `decode_pool.content_hash_task` (JPEG: full decode, SHA-256 of mode, size and pixels; RAW:
rawpy `raw_image_visible` + shape), run at analysis priority only for candidates, stored in an
additive table `item_content` by file signature. `ui/duplicates.py` (`DuplicatesController`)
schedules them after the descriptors and hands `copy_of` to the rejects controller, which adds a
new section reason `COPY` ("Duplicate", hit text "same picture as …").

## Technical Context

Python 3.12, PySide6, numpy, Pillow, rawpy; storage: catalog (additive table and column, schema
version unchanged so LAICA 0.1.0 still opens it read-write); tests: pytest (unit: candidates,
confirmation, original choice, hashing of copies with changed names/dates/EXIF/orientation, grouping
with `by_folder` off; UI: toggle, persistence, split on re-enable, duplicate suggestions).

## Constitution Check

| Principle | Check | Status |
|---|---|---|
| I. Local | Local hashing only | ✅ |
| II. Suggest | Duplicates are suggestions; the user rejects or takes back | ✅ |
| III. No silent deletion | Nothing removed; Finish as before | ✅ |
| IV. Fast | Candidates from stored descriptors (numpy); full reads only for candidates, at analysis priority off the GUI thread | ✅ |
| V. CPU-first | Hashing on CPU | ✅ |
| VI. Stack-aware | Stacks follow the separation switch; a duplicate inside a stack is judged per tile as today | ✅ |
| VII. Keyboard-first | `view.folder_sections` has a key | ✅ |
| VIII. Portable | pure Python / numpy / rawpy | ✅ |
| IX. Minimal | One menu switch, one suggestion reason | ✅ |

## Project Structure

```text
src/laica/core/duplicates.py        # candidates, confirmation, original
src/laica/core/rejects.py           # Reason.COPY
src/laica/core/grouping.py          # by_folder
src/laica/core/stacks.py            # by_folder
src/laica/core/session_store.py     # item_content, folder_sections
src/laica/imaging/decode_pool.py    # content_hash_task
src/laica/ui/duplicates.py          # DuplicatesController
src/laica/ui/rejects.py             # copy_of → hits
src/laica/ui/gallery_model.py, gallery_view.py, window/*.py, main_window.py
tests/unit/test_duplicates.py, tests/ui/test_duplicates_ui.py, tests/ui/test_subfolders.py
```

## Complexity Tracking

None.
