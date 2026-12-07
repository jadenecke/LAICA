# Contract: Export File Names

Applies when **Add date and number to file names** is on (default). With it off, names follow
feature 003's rules unchanged.

## Form

```text
<YYYY-MM-DD>_<NNNN>_<original file name>
2026-06-01_0001_DSCF1234.RAF
2026-06-01_0001_DSCF1234.JPG
2026-06-01_0001_DSCF1234.RAF.xmp
```

- **Date**: the photo's capture date, or the file's modification date when the photo has none.
- **Number**:
  - at least four digits, zero-padded; more digits once it passes 9999;
  - all files of a photo share date and number.

## Numbering

- One running number per export folder. It does not restart on a new day (clarification
  Q1 = C).
- Start = 1 + the highest number already used in the export folder. The number counts when a
  file name matches `^\d{4}-\d{2}-\d{2}_(\d{4,})_`. It is searched in the export folder itself,
  its sub-folders (groups, `Singles`) and their sub-folders (stacks).
- Within one finish, photos are numbered in capture order (then file name), across all export
  sub-folders.
- Each frame of a stack is a photo and gets its own number.

## Clashes

- A clash can only come from a file not made by LAICA. In that case the whole photo gets the
  existing ` (n)` suffix: `2026-06-01_0001_DSCF1234 (2).RAF`.
- Nothing is ever overwritten.

## Never

- Files in the shoot folder are never renamed.
- The prefix uses only digits, `-` and `_`, so names stay valid on Windows, macOS and Linux.
