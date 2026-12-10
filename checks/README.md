# Checks

Small files that the chapters and the measurement scripts in `tools/` read.

- `M2_frozen.json`: the pipeline frozen for the M2 test (settings, scenes, fingerprints).
  `python tools/check_frozen.py checks/M2_frozen.json` tells whether it is still the same, and every run of
  `tools/run.py` checks it first.
- `M2_labelling.md`: how the M2 scenes are labelled, fixed before any was opened (L32).
- `M2_labels/` and `M2_labels2/`: the tile labels of the two labellers; `M2_crops/`: the key and marks of the precision
  crops, each with `SHA256SUMS` (L34 to L37).
- `ML_crops/`: the machine learning points of the five M2 scenes, their crops' key and the marks of two labellers
  (L77, L78).
- `ML_backfill/`: the machine learning points of the scenes of June to October 2026 (L83, L84).
- `ML_untouched/`: the untouched test of the shape score, with its plan fixed and hashed before any crop was labelled
  (L91, L92).
- `M4_runs/`: the record of one run on GitHub's runner (L79).
- `labels_S1D_20261207.csv` and `.tif`: objects at sea in one scene labelled by eye, below.

The write-ups of milestones M1 to M3 and the audits of the claims in the chapters are kept in the author's working
repository. The ledger rows that name them say what each found, and decisions, milestones and sources are in
`../decisions.md`.

## `labels_S1D_20261207.csv`: objects at sea labelled by eye

The 68 bright objects that `tools/candidates.py` finds in the sea box of scene
`S1D_IW_GRDH_1SDV_20261207T230336_20261207T230401_005805_00B2DD_0745_COG`, beyond the 500 m coastal buffer, in VV or in
VH. Each was labelled by looking at its 64 by 64 pixel crop in VV and VH side by side (the sheets the script writes):

| label | count | meaning |
|---|---|---|
| ship | 30 rows, 23 ships | bright, compact or elongated, in VV and VH, often with cross-shaped sidelobes |
| small | 14 | a faint point, likely a small boat; not certain |
| clutter | 24 | 11 bright cloud-shaped patches; 10 pieces of one long curved bright filament (not identified); 3 rows of bright points off the village of Panipahan, a fixed structure reaching 776 m from the OSM coast |

`labels_S1D_20261207.tif` holds the outline of every object on the 10 m UTM grid of the box (pixel value = `id`),
so a check can count a hit anywhere on an object, not only at its centre (`tools/check_cfar.py --outlines`).

Columns: `id` (number on the sheets), `x`, `y` (centre, UTM zone 47N, EPSG:32647, m), `pixels`, `from_vv`, `from_vh`
(which channel found it), `peak_vv_db`, `peak_vh_db`, `object` (the `id` of the ship a row is part of, so one ship
counts once), `label`, `note`.

Limits:

- Labelled from the image alone, by an AI labeller from the sheets, on 2026-12-09. The author accepted them
  for M1 without reviewing each object. There are no ship positions (AIS) to check them against (D6).
- One ship can be two rows (noted), and one row can be two boats close together (9 to 11).
- Only objects that pass the brightness and contrast rule of `tools/candidates.py` are here. Weaker boats are missing.

To make the sheets again:

```
python tools/candidates.py utm_sigma0_VV.tif utm_sigma0_VH.tif distance.tif --out <folder>
```
