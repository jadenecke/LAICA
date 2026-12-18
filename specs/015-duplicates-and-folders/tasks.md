# Tasks: Duplicates and Folder Separation

## Phase 1: Setup
- [X] T001 Baseline in specs/015-duplicates-and-folders/checklists/validation.md

## Phase 2: User Story 1 - Folder separation switch (P1)
- [X] T002 [US1] `by_folder` in src/laica/core/grouping.py (`suggest`, `Grouping`, labels, day index, `sort_key`, boundary checks; on → user groups spanning folders split) and src/laica/core/stacks.py (`recognise`); unit tests in tests/unit/test_grouping.py and tests/unit/test_stacks.py
- [X] T003 [US1] `folder_sections` column in src/laica/core/session_store.py (additive, default 1; load / save with the view state)
- [X] T004 [US1] Gallery: `sort_items(by_folder)` and headings only when on in src/laica/ui/gallery_model.py / gallery_view.py; export numbering and content names follow the flag
- [X] T005 [US1] Action `view.folder_sections` (Mod+Shift+E, View menu, checkable) and the window plumbing (regroup, stacks, split step) in src/laica/ui/main_window.py and src/laica/ui/window/*.py; contract row; UI tests in tests/ui/test_subfolders.py

## Phase 3: User Story 2 - Exact duplicates (P1)
- [X] T006 [US2] src/laica/core/duplicates.py (candidates, confirmation, original) + tests/unit/test_duplicates.py
- [X] T007 [US2] `content_hash_task` in src/laica/imaging/decode_pool.py + tests with renamed / EXIF-stripped / re-dated / orientation-stripped copies
- [X] T008 [US2] `item_content` table and load / save in src/laica/core/session_store.py
- [X] T009 [US2] `Reason.COPY` in src/laica/core/rejects.py; hits from `copy_of` in src/laica/ui/rejects.py
- [X] T010 [US2] src/laica/ui/duplicates.py (`DuplicatesController`: schedule after descriptors, analysis priority, store, recompute) + window wiring + status task; UI test tests/ui/test_duplicates_ui.py

## Phase 4: Polish
- [X] T011 Docs (help, README, CLAUDE.md), full checks, validation record
- [ ] T012 Walkthrough with the user
