# Contract: Camera Markings → Image Type

The single place for maker knowledge (FR-023). `core/makernotes.py` reads the tags,
`core/imagetypes.py` applies these rules in this order; the first matching rule wins. Tag IDs and
values from the ExifTool tag documentation (research T1); "verified" = seen in the user's samples.
Every row is covered by a generated test file (research T12).

## Order of rules

1. In-camera composite marking (result photo) → `COMPOSITE` with subtype and frame count.
2. Bracket marking with a stepping setting or a bracket kind → `SEQUENCE_FRAME` (bracket).
3. Continuous drive / burst without stepping → `PLAIN` (clarification Q3).
4. EXIF CompositeImage = 2 or 3 without a maker marking → `COMPOSITE / GENERAL`.
5. Otherwise `PLAIN`.

## Fujifilm (maker note "FUJIFILM", in JPG and in the JPEG embedded in RAF)

| Tag | Value | Meaning in LAICA | Verified |
|-----|-------|------------------|----------|
| 0x1150 CompositeImageMode | 128 | HDR result; frames = 0x1151 | ✅ HDR samples |
| 0x1150 | 1024 | Multiple exposure result; frames = 0x1151; mode = 0x1037 (1 additive, 2 average, 3 light, 4 dark) | ✅ merge sample |
| 0x1150 | 32 | Panorama result; frames = 0x1151; 0x1154 direction (1 right, 2 left, 3 up, 4 down), 0x1153 angle | ✅ mixed 0585/0586 (PictureMode 0x16, 20 / 38 frames, 120°) |
| 0x1150 | 2 / 1 | Pro Focus / Pro Low-light result (focus stack / low-light stack) | |
| 0x1031 PictureMode | 0x30 / 0x16 / 0x18 / 0x19 | HDR / Panorama / Pro Low-light / Pro Focus (when 0x1150 is absent) | ✅ 0x30 |
| 0x1100 AutoBracketing | 6 | Pixel shift frame; 0x1105 PixelShiftShots | |
| 0x1100 | 1 or 2 with 0x1103 DriveMode (low byte) = 1 / 2 | Continuous low / high burst → plain (0x1100 = 2 seen with CH) | ✅ regular, mixed 0370–0399, 0554–0584 |
| 0x1100 | 1 with DriveMode = 0 | Bracket frame; position 0x1101 (restarts at 1 per bracket); kind by the first matching row below | ✅ mixed 0400–0553 |
| ↳ exposure time / aperture / exposure bias step | AE bracket | | ✅ 0400–0408 (9 frames, ±4 EV) |
| ↳ ISO steps | ISO bracket | | ✅ 0409–0420 |
| ↳ 0x1401 FilmMode differs | Film simulation bracket | | ✅ 0421–0438 |
| ↳ 0x1102 WhiteBalanceBracketing present (≠ 0) | WB bracket (value = step setting) | | ✅ 0439–0447 (767) |
| ↳ 0x140B AutoDynamicRange steps (100 / 200 / 400; 0x1402 = 0) | Dynamic range bracket | | ✅ 0448–0450 |
| ↳ nothing recorded changes | Focus bracket (Fujifilm records no focus-bracket tag) | | ✅ 0451–0553 (25, 26, 30, 11, 11 frames) |
| 0x1032 ExposureCount | > 1 | Result of several exposures (with 0x1150) | ✅ 4 |

## EXIF (any maker)

| Tag | Value | Meaning |
|-----|-------|---------|
| 0xA460 CompositeImage | 2 / 3 | General composite / composite captured while shooting |
| 0xA461 CompositeImageCount | [n, used] | Frame count |

## Canon (maker note: plain IFD)

| Tag | Value | Meaning |
|-----|-------|---------|
| 0x0001 CameraSettings [11] EasyMode | 51, 84, 85, 93 | HDR result |
| 0x0001 CameraSettings [50] FocusBracketing | 1 | Focus bracket frame |
| 0x0004 ShotInfo [16] AutoExposureBracketing | 1–3 / −1 | AE bracket frame (shot n) |
| 0x0093 FileInfo [3] BracketMode | 1 AEB, 2 FEB, 3 ISO, 4 WB | Bracket kind; [5] BracketShotNumber, [4] BracketValue |
| 0x0005 Panorama | present | Panorama frame (PanoramaFrameNumber, direction) |

## Nikon (maker note "Nikon", type 3)

| Tag | Value | Meaning |
|-----|-------|---------|
| 0x0089 ShootingMode | bit 4 / bit 6 / bit 8 | Exposure / WB / D-Lighting bracket frame; 0x0019 ExposureBracketValue |
| 0x0089 | bit 0 only | Continuous → plain |
| 0x0035 HDRInfo [4] HDR | 1, 48 | HDR result |

## Sony (maker note "SONY DSC")

| Tag | Value | Meaning |
|-----|-------|---------|
| 0x200A HDR (high word) | 1 (good), 2, 3 | HDR result |
| 0xB049 ReleaseMode | 5 / 6 / 8 | Exposure / WB / DRO bracket frame; 0xB04A SequenceNumber |
| 0xB049 | 2 | Continuous → plain |
| 0xB023 SceneMode / 0xB041 ExposureMode | 18, 23 / 34 | Sweep panorama result |
| 0x200B MultiFrameNoiseReduction | 1 | Composite (low-light stack) |

## OM System / Olympus (maker note "OLYMPUS" / "OM SYSTEM")

| Tag | Value | Meaning |
|-----|-------|---------|
| 0x2020/0x0804 StackedImage | "5 4", "6 4" | HDR result |
| 0x2020/0x0804 | "9 *" | Focus-stack result |
| 0x2020/0x0804 | "8 8", "11 12", "11 16" | High-resolution (pixel shift) result |
| 0x2020/0x0804 | "1 *" | Live composite (multiple exposure) result |
| 0x0200 SpecialMode [0] | 3 | Panorama frame; [1] sequence |

## Panasonic (maker note "Panasonic")

| Tag | Value | Meaning |
|-----|-------|---------|
| 0x002A BurstMode | 2 / 3 / 8 / 18 | AE / focus / WB / aperture bracket frame; 0x002B SequenceNumber; 0x0045 BracketSettings |
| 0x002A | 1, 4 | Burst → plain |
| 0x009E HDR | ≠ 0 | HDR result; 0x0076 MergedImages = frames |
| 0x00B4 MultiExposure | 2 | Multiple exposure result |
| 0x00BB VideoBurstMode | 0x408 / 0x1001 | Focus stacking / high-resolution result |
| 0x0093 SweepPanoramaDirection | 1–4 | Panorama result |

Unknown makers, unreadable or unexpected maker notes: fall back to EXIF CompositeImage, then
`PLAIN`; never an error (spec edge case).
