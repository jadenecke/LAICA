# Contract: export extras (cropped JPEG, XMP sidecar) and flat export

Extends `specs/003-photo-groups/contracts/export-layout.md`, `specs/009-finish-and-export/
contracts/export-names.md`.

## Which extras

| Kept photo | Extras |
|------------|--------|
| no crop (rotated or not) | none |
| cropped, has a JPEG | `<JPEG stem>_crop.jpg` (from the JPEG, quality 95, ICC + EXIF kept, orientation 1); plus `<RAW stem>.xmp` if it has a RAW |
| cropped, RAW only | `<RAW stem>.xmp` only (no RAW development) |

`<JPEG stem>` = the exported name of the photo's JPEG without extension (prefix and clash suffix
included): `2026-12-01_0042_DSCF0363.JPG` → `2026-12-01_0042_DSCF0363_crop.jpg`.

## Naming and safety

1. Planned with the photo's other names (same `taken` set). JPEG clashes get the clash suffix
   (`…_crop (2).jpg`). An XMP name already taken → no sidecar, `ExportEntry.notes` says so.
2. Written only after all the photo's files were moved successfully, into the same folder.
3. Cropped JPEG: written to `<name>.part` then renamed with a no-clobber check; on failure the `.part` is
   removed (the only removal; inside the target, LAICA's own file) and `extra_errors` reports it.
4. XMP: opened with exclusive create; never overwrites.
5. A failing extra never moves the photo back.
6. The overview shows "N cropped images (≈ X GB), M sidecars"; `check_target` counts their bytes.

## XMP packet

```xml
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
 <rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/"
   xmlns:tiff="http://ns.adobe.com/tiff/1.0/" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"
   xmp:Rating="{rating}" tiff:Orientation="{orientation}"
   crs:HasCrop="True" crs:CropLeft="{l}" crs:CropTop="{t}" crs:CropRight="{r}" crs:CropBottom="{b}"
   crs:CropAngle="0" crs:CropConstrainToWarp="0"/>
</rdf:RDF></x:xmpmeta>
```

Values: 6 decimals; crop in the stored frame (`edits.stored_crop`); UTF-8, no BOM.

## Flat export

`plan_export(..., flat=True)`: one folder `""` = the target; all kept photos in gallery order (folder
order when folders are separated, then capture time); no stack sub-folders; prefix numbering over
all; extras as above. Finish dialog: "All into one folder" (Alt+F, preference `finish.flat`).
