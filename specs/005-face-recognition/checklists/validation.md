# Validation: Face Recognition and Person Search

## Calibration data (T050, at the end)

Best: the user's own photos — a few folders of the same people across several shoots (glasses,
profiles, children, groups), with `testdata/people/expected.json` (file → names). Stays local,
never committed.

Public datasets for a first check (checked 2026-12-03; download and use **locally only**, never
commit, never ship — they show identifiable people):

| Dataset | Fit | Terms |
|---------|-----|-------|
| **PIPA** (People In Photo Albums; Zhang et al., CVPR 2015; ~60,000 face instances of ~2,000 people from Flickr albums) | **Closest match**: personal photo albums, the same people across many photos, profiles and non-frontal faces | Photos from Flickr under Creative Commons licences (each photo its own CC licence); no explicit licence for the annotations found. Berkeley stopped distributing it in 2020; the Max Planck Institute for Informatics still offers it. Verify the terms on the download page before use |
| **LFW** (Labeled Faces in the Wild) | Only for a rough threshold check on face pairs (mostly frontal news photos, not shoots) | The original licence is no longer published officially; it is reported to prohibit redistribution. Not recommended |

Rejected: datasets restricted to non-commercial research or withdrawn (e.g. CelebA, VGGFace2,
MS-Celeb-1M, WIDER FACE CC BY-NC-ND) — usable at most privately for a check, never in the project.
