# Research: Cleanup and Polish (feature 008)

Facts were collected on 2026-12-05 on `main` at `e5e7673`.

## R1 — Splitting the main window

**Decision**: Split it into **mixin classes** in `src/laica/ui/window/`, one per area, following
the existing `# -- area --` sections (`folder`, `groups`, `stacks`, `viewer`, `decisions`,
`people`, `analysis`, `sidebar`).

- The class becomes `MainWindow(QMainWindow, FolderMixin, GroupsMixin, …)`.
- `__init__`, the layout, the action registry and the event handlers stay in `main_window.py`.
- A `WindowBase` declares the shared attributes (session, model, proxy, jobs, controllers, …)
  for the type checker, under `TYPE_CHECKING`.
- Methods move unchanged; no renames.
- **Target**: no module above ~1,500 lines.

**Rationale**:
- The window has 40 sections in 4,538 lines.
- Tests, dialogs and controllers call about 300 of its methods and attributes. Mixins keep that
  API exactly, so behaviour cannot change and the unchanged test suite proves it (SC-006).
- It is mechanical, so it can be reviewed section by section.

**Alternatives considered**:
- Controller objects (`window.folder.open(...)`): cleaner, but they change every call site and
  test, and the risk is high.
- Leaving it as one file: fails FR-007 / SC-004.

## R2 — Type checks over the whole program

**Decision**: mypy strict over `laica` (pyproject `packages = ["laica"]`), with the 100 findings
fixed. They are:

| Kind | Count | Fix |
|------|-------|-----|
| no-untyped-call | 30 | Missing annotations, mostly in the window |
| misc | 20 | Mostly PySide / Qt enum and slot typing |
| unused-ignore | 10 | Removed |
| assignment, arg-type, others | 40 | Real fixes |

No blanket `ignore_errors`. A targeted `# type: ignore[code]` is allowed only with a reason for
real PySide stub gaps.

**Rationale**: SC-003 asks for 0 findings. Strict typing already pays off in `core`.

**Alternatives considered**: non-strict mypy for `ui` (weaker, and leaves two standards), or
pyright (a new tool).

## R3 — The first large-view steps after opening a folder

**Facts** (perf run 2026-12-05, analysis off):
- After the first one or two steps, next photo takes 31–46 ms (fit and 100 %).
- The first step(s) take 120–320 ms. They start while the folder's grouping analysis has not been
  queued yet ("descriptors pending 1000"), and the neighbours' previews are not ready.
- The budget's p95 over 20 steps is effectively the slowest step.

**Decision**:
1. **Prefetch first.** The similarity analysis (descriptors) starts only once the large view's
   current photo and neighbours are loaded. If the large view is open when the metadata settles,
   the descriptors wait for those previews. The scheduler's `yield_to` already holds started
   background work; this also delays *queuing* the descriptors.
2. **Budget definition.** The constitution's budget is "when prefetched". The P2 / P6 tests wait
   for the neighbours' previews to be *delivered* to the window, not only for the job queue to
   be idle, before each timed step. A truly cold first open stays measured separately as P1 /
   P4.

**Rationale**: it matches the constitution's wording, and in real use the user lands in the large
view before the analysis floods the CPU.

**Alternatives considered**: excluding the first steps from the p95 (hides a real delay), or
delaying all analysis while the large view is open (slows grouping too much).

## R4 — The flaky test

`tests/ui/test_shortcut_reference.py::test_active_context_first` failed once in a full run and
passes alone.

**Decision**:
- Reproduce with a loop (`-p no:randomly`, 20 runs and the whole UI module).
- The likely cause is the shortcut reference reading the active context from the focused window,
  which can still be the previous window or popup in a full run.
- Fix it by making the test wait for the window's context to be the expected one, or by
  passing the context explicitly from the action that opens the reference.
- Then run the whole suite 10× (SC-001).

## R5 — Histogram grid lines

**Decision**: draw the three quarter lines **after** the colour areas, semi-transparent, before
the brightness line. The areas no longer hide them, as with the old blended drawing. Covered by a
pixel test: the line column differs from its neighbours inside a filled area.

## R6 — Finishing with nothing rejected (clarification Q: option B)

**Decision**:
- **When nothing is rejected:**
  - The summary reads "Nothing will be removed. No photo is marked rejected."
  - The confirm button becomes **Finish culling** (not red, enabled, same key `Mod+Enter`;
    action `finalize.confirm` relabelled in that case).
  - Confirming closes the dialog as accepted with an **empty result**. Nothing is called on the
    trash or the file system.
- **Afterwards, in the window:**
  - It shows "Culling finished — nothing removed".
  - It asks "Export the kept photos now?" (Yes / No; Enter = Yes, Esc = No).
  - Yes runs `open_export()` (its overview and its own confirmation). No returns to the gallery.
- **With open suggestions**, the dialog keeps its line saying how many are undecided.
- **No stored state.** `apply_finalize_result` is not called for an empty plan.

**Rationale**: the user's choice, and it keeps constitution III (no file touched; export has its
own confirmation).

## R7 — View and filters in the status bar

**Decision**: two new `StatusItem`s in `StatusPanel`, left of the folder item.

- **View** (`status.view`, `Mod+Shift+V`):
  - Text: e.g. "▦ Groups · 256 px", "◻ Large view · 100 %" or "⊞ Compare".
  - Box: view mode switches (gallery / group gallery / group bands / sort order), the thumbnail
    size slider, type badges and key hints. These are the controls of the old sidebar View
    section, plus its view text.
- **Filter** (`status.filters`, `Mod+Shift+K`):
  - Text: the active filters, e.g. "⏷ ✕ · ≥ 3★ · dog"; dim "⏷ All" when none.
  - Box: the filter chips (marks, rating, unrated, types, suggested), the person / object filter
    with its clear button, and "Clear all" (`Escape`).
  - The existing filter keys (`Mod+0`…`Mod+4`, `Shift+0`…`Shift+5`, `Alt+B`, `Mod+9`, `Escape`)
    are unchanged.
- **Sidebar**: the Filter and View sections are removed. Its stored layout
  (`view.sidebar_layout`, JSON by section title) simply ignores titles that no longer exist.
- **Updates**: the items update where the sidebar sections did (`update_sidebar_view`, filter
  changes). The boxes reuse `StatusPopup`.

**Rationale**: the user asked for it; it matches the status-bar style built for folder, progress
and background work.

**Keys**: `Mod+Shift+V` and `Mod+Shift+K` are free in G and L (checked against the registry). The
registry's clash check confirms it at runtime.

## R8 — Repeatable speed budgets

**Decision**:
- Run the perf suite 3× with the analysis off. All budgets must pass every time, after R3.
- Run it once with `LAICA_PERF_SUBJECTS=1`. Record the results in `validation.md`, listing each
  remaining overrun with its reason as accepted.
- No budget values are loosened.

## R9 — Texts

**Decision**:
- **README**: add suggested rejects with the sharpness mask (006), subjects and objects with
  find-by-object (007), GPU use, the background work and view / filter items in the status bar,
  and Finish culling. Keep the guarantees section accurate (ONNX Runtime and the models are
  local).
- **Quick Start / About**: check against the action registry.
- **One term per concept**: "Suggested to remove", "subject", "objects", "background work",
  "large view", "comparison", "Finish culling".
- **Test**: a new test extracts `{key:…}` placeholders (Quick Start) and action titles named in
  the README's key tables, and checks each exists in the registry.

## R10 — Leftovers

**Decision**:
- **Branches**: delete the local branches merged into `main` (`005-face-recognition`,
  `005-people-window`, `006-reject-suggestions`, `007-object-recognition`; `git branch --merged
  main`). Remote branches are left to the user, since nothing is pushed.
- **Dead code**: find it with ruff, the type checker and a search for unused public helpers
  (functions defined in `ui/` that are never referenced), and remove it. One example is the 006
  "eyes closed" code path, which is kept on purpose: it is licence-gated and hidden, and stays
  documented.
- **Notes**: CLAUDE.md is rewritten for the new window structure.
- **Temporary setting**: `EXAMPLES_STORE_ALL` keeps a clear "temporary until finalization"
  comment.
