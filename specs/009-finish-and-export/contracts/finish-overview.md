# Contract: Finish Overview

What the Finish overview (context F) shows and guarantees. It replaces the Finalize overview
(feature 001) and the Export overview (feature 003); the export layout and safety rules of
`specs/003-photo-groups/contracts/export-layout.md` and feature 004's stack sub-folders still
apply, with the names of [export-names.md](export-names.md).

## Opening

| From | Scope | Focus |
|------|-------|-------|
| `Mod+Enter` (G, L), menu Cull → Finish… | whole folder | Trash part |
| `Mod+E` (G, L), menu File → Finish… | whole folder | export part |
| `Mod+Shift+Enter` (G, L, C), menu Group → Finish this group…, right-click menu | the current photo's group (in C: the compared group) | export part |

- **Finish this group** when the group has undecided photos does not open. It shows "N photos
  of this group are still undecided" and selects the first of them.
- With open suggestions to remove, the overview keeps today's "Review open suggestions" (`R`).

## Layout (top to bottom)

1. Title: "Finish" or "Finish group “<name>”".
2. **Export kept photos** with a switch (`Alt+E`):
   - export folder field and Choose… (`Mod+O`);
   - problems line (not writable, no room, inside the source);
   - folder tree: folder, photos, size, note ("adds to existing folder", "renamed"); expanding a
     folder lists each photo's final file names;
   - switch **Add date and number to file names** (`Alt+N`).
3. **Move rejected photos to the Trash** with a switch (`Alt+T`):
   - every rejected photo with all its files (all frames of affected stacks), tick boxes per
     file (`Space`), take out (`U`);
   - totals: photos, files, size.
4. **Stay in the shoot folder**: "N unmarked photos stay", with **Show unmarked photos**
   (`Mod+U`). This line is not shown for a group scope.
5. One tick box naming what will happen, for example: "Move 120 photos (8.4 GB) to <folder> and
   37 photos (2.1 GB) to the Trash".
6. Buttons: Cancel (`Esc`), **Finish** (`Mod+Enter`; enabled only when the box is ticked and the
   plan is not empty and has no blocking problem).

A part with nothing in it shows "Nothing to export" / "Nothing to move to the Trash" and needs
no switch. If both are empty, the overview shows "Nothing to do" and Finish stays disabled.

## Running

1. Export part (if on and not empty), then the Trash part (if on and not empty), in one
   background job with one progress bar.
2. `Esc` cancels between photos. A cancelled export does not start the Trash part.
3. The Trash part asks before any permanent deletion when the Trash is unavailable, as finalize
   does today.
4. One summary lists:
   - exported (to which folder);
   - moved to the Trash;
   - skipped (changed since the overview);
   - failed, with reasons;
   - left in the shoot folder.

   Buttons: Show export folder, Close.

## After the run

- Exported photos leave the session (export log as today). Trashed photos leave it as after
  finalize. Both leave the undo history.
- The gallery, the culling progress and the groups refresh. A finished group disappears when it
  has no photos left.
- The Finish overview never touches unmarked photos, and never renames a file inside the shoot
  folder.
