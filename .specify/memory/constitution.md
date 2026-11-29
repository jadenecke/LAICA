# LAICA Constitution

LAICA is an AI- and algorithm-assisted photography culling application. Its purpose is to help
photographers make fast, confident keep/reject decisions over large shoots while leaving every
decision in their hands.

## Core Principles

### I. Strictly Local (NON-NEGOTIABLE)

- All processing, including every AI model and algorithm, MUST run on the user's machine.
- No feature may require network access. Images, thumbnails, metadata, embeddings and usage data
  MUST NOT leave the machine. There is no telemetry and no cloud inference.
- Any optional network action (for example an update check or a model download) MUST be off by
  default, started explicitly by the user, and MUST NOT transmit image content or metadata.
- The application MUST be fully functional on a machine that is offline.

Rationale: photographers' images are private, often under client contract, and shoots happen in
the field without connectivity.

### II. Suggest, Never Decide (NON-NEGOTIABLE)

- Analysis results (blur, closed eyes, exposure problems, duplicates, best-of-burst, etc.) MUST be
  presented only as suggestions, scores or flags.
- The software MUST NOT apply a keep, reject, rating, label or deletion on its own. Every such
  state change MUST originate from an explicit user action.
- A batch action that applies suggestions (e.g. "reject all flagged as blurry") is allowed only
  when the user triggers it, the affected images are shown first, and the action can be undone.
- Every flag MUST be visibly distinguishable from a user decision and MUST state its reason.

Rationale: the algorithms assist judgment; the photographer owns the result.

### III. No Silent Deletion (NON-NEGOTIABLE)

- During culling, "reject" is a reversible mark. It MUST NOT remove, move or alter any file.
- Files are removed from disk only in a separate, explicit finalize step after culling.
- Before any file is removed, the user MUST see a review overview listing every file that will be
  removed, including all members of affected stacks (e.g. both the JPG and RAW of a pair, all
  sidecars), with counts and total size, and MUST confirm explicitly.
- Any operation that removes or moves images out of the user's folders MUST ask for confirmation.
  No code path may delete files without passing through this confirmation.
- Removal SHOULD go to the operating system's trash/recycle bin where available; permanent
  deletion MUST be a separate, clearly labelled choice.
- Original image files MUST never be modified. Culling state is stored in sidecar files or the
  application's own catalog.

Rationale: lost photos cannot be recovered; trust in the tool depends on this guarantee.

### IV. Fast and Responsive

- The UI thread MUST never block on decoding, analysis or file I/O. Long work runs in the
  background, is cancellable, and reports progress.
- The user MUST be able to start culling before analysis has finished; results fill in as they
  become available.
- Initial performance budgets on a typical mid-range laptop without a GPU:
  - Advancing to the next image: displayed in under 100 ms when prefetched, using embedded
    previews before full decodes.
  - Keyboard and mouse input acknowledged in under 50 ms.
  - Opening a folder of 1,000 images: first image browsable in under 3 s.
- Neighbouring images MUST be prefetched so normal forward/backward navigation never waits.
- Features that would break these budgets MUST be redesigned, made lazy, or made optional.

Rationale: culling is a high-volume, repetitive task; latency directly costs the user time and
focus.

### V. CPU-First, GPU-Accelerated

- Every AI model and algorithm MUST run acceptably on a CPU alone and MUST meet Principle IV's
  budgets without a GPU.
- When a supported GPU or accelerator is present (e.g. CUDA, DirectML, Metal/Core ML), it SHOULD
  be used automatically, with transparent fallback to the CPU on failure.
- Model choice MUST favour small, quantizable, efficient models over marginal accuracy gains.
- Analysis results MUST be cached so images are not re-analysed unless their source changes.

Rationale: many photographers work on laptops; acceleration is a bonus, not a requirement.

### VI. Stack-Aware by Default

- The unit of culling is a stack, not a file. A JPG+RAW pair of the same exposure MUST always be
  treated as a single item; a decision on it applies to all of its files.
- The application MUST recognise and handle:
  - single images (JPG only, RAW only, or JPG+RAW),
  - HDR/multi-frame data embedded within a single RAW file,
  - panorama sequences shot as multiple files,
  - exposure, focus and other bracketing sequences shot as multiple files.
- Multi-file groupings (panorama, bracket) MUST be detected as suggestions (Principle II); the user
  can confirm, split, merge or ungroup them.
- The user MUST be able to decide on a whole group at once and to step into a group to decide on
  its members individually.

Rationale: real shoots produce paired and grouped files; handling them as loose files multiplies
work and risks orphaned RAWs or broken sequences.

### VII. Keyboard-First Workflow

- The most important and most frequently used actions (next/previous, keep, reject, rate, label,
  zoom/compare, enter/exit stack, undo/redo, jump to next flagged or undecided) MUST have
  single-key or simple keyboard shortcuts.
- A full culling pass MUST be possible without touching the mouse.
- Shortcuts MUST be discoverable in the UI (e.g. a cheat-sheet overlay and hints in tooltips) and
  SHOULD be customisable.
- Every user decision MUST be undoable.

Rationale: the guiding principle is fast decisions and a smooth flow; the keyboard is the fastest
input.

### VIII. Cross-Platform Portability

- The application MUST run on Windows, macOS and Linux with feature parity.
- Platform-specific code (file dialogs, trash, GPU backends, paths) MUST be isolated behind
  abstractions; core logic MUST be platform-independent.
- File-system behaviour MUST be correct on each platform: case sensitivity, path separators, long
  paths and non-ASCII file names.
- Dependencies MUST be available on all three platforms; a dependency that is not MUST NOT be
  required for core functionality.

Rationale: photographers use all three systems, and their catalogues move between machines.

### IX. Minimal, Modern Design

- The image is the focus. Chrome, panels and controls MUST stay out of the way and be hideable.
- The interface MUST be clean, modern and visually consistent, with a dark theme suited to colour
  judgment as the default.
- Each new UI element MUST justify its place by supporting a faster decision; anything else is
  cut or tucked away.
- Flags and suggestions MUST be glanceable (icons, badges, colour) without obscuring the image.

Rationale: a calm, uncluttered interface keeps attention on the photos and speeds decisions.

## Image Handling & Output Standards

- Supported inputs MUST include JPEG and the common camera RAW formats; file pairing is based on
  matching base names within a folder, with capture metadata (timestamp, sequence) used for
  grouping.
- Output MUST be organised and predictable: decisions are exported to a clearly defined structure
  (for example keepers, rejects-pending-removal and groups such as panoramas or brackets kept
  together), using a documented, user-visible folder and naming scheme.
- Any file move or copy MUST keep all members of a stack together and MUST never overwrite an
  existing file silently.
- Culling decisions and ratings SHOULD be exportable in interoperable form (e.g. XMP sidecars) so
  they carry over to other photo tools.
- Session state MUST persist, so a culling pass can be interrupted and resumed without losing
  decisions.

## Development Workflow & Quality Gates

- Every feature spec and plan MUST include a Constitution Check against Principles I–IX; any
  deviation MUST be documented and justified in the plan.
- Deletion and file-move code paths MUST have automated tests proving that no file is removed,
  moved or overwritten without the confirmation step of Principle III.
- Stack detection (pairs, HDR, panoramas, brackets) MUST be covered by tests using representative
  sample files.
- Performance budgets from Principle IV MUST be checked by repeatable benchmarks on a CPU-only
  configuration before a release.
- Builds and tests MUST run on Windows, macOS and Linux before a release.
- Automated tests MUST verify that the application makes no network connections in its default
  configuration.

## Governance

- This constitution supersedes all other project practices. Where a spec, plan or task conflicts
  with it, the constitution wins until it is amended.
- Amendments require a written proposal stating the change and its rationale, an update to this
  file, and a migration note for any affected specs, plans or code.
- Versioning follows semantic versioning:
  - MAJOR: removal or backward-incompatible redefinition of a principle or governance rule.
  - MINOR: a new principle or section, or materially expanded guidance.
  - PATCH: clarifications, wording and typo fixes with no change in meaning.
- Compliance is reviewed at every spec, plan and code review. Principles marked NON-NEGOTIABLE
  (I, II, III) cannot be waived per feature; changing them requires a MAJOR amendment.
- Runtime development guidance lives in `CLAUDE.md`.

**Version**: 1.0.0 | **Ratified**: 2026-11-29 | **Last Amended**: 2026-11-29
