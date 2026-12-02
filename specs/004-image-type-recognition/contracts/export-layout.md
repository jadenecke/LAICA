# Contract: Export Layout (feature 004 addition)

Extends [feature 003 export-layout.md](../../003-photo-groups/contracts/export-layout.md); all its
rules (kept photos only, whole stacks of files, no overwrite, verified moves, confirmation) still
apply.

```text
<target>/
├── <group name>/
│   ├── Exposure bracket 09-41-12/      a stack with ≥ 2 kept frames
│   │   ├── DSCF0301.RAF  DSCF0301.JPG
│   │   ├── DSCF0302.RAF  DSCF0302.JPG
│   │   └── DSCF0303.RAF  DSCF0303.JPG
│   ├── DSCF0310.RAF  DSCF0310.JPG      single photos stay loose
│   └── …
└── Singles/
    └── Multiple exposure 17-19-14/     a stack whose group has one item (the stack)
```

- Sub-folder name: "<Kind> <HH-MM-SS>" of the stack's first frame (kinds: Exposure bracket, ISO
  bracket, White balance bracket, Film simulation bracket, Dynamic range bracket, Flash bracket,
  Aperture bracket, Focus bracket, Panorama, HDR, Multiple exposure, Composite, Stack), sanitised
  and made unique within its group folder like group folders.
- A stack with exactly one kept frame: that frame is exported loose.
- A group that consists of one stack counts as a single and goes to `Singles`, with the stack's
  sub-folder inside.
- The overview lists stack sub-folders under their group with photo counts and sizes.
