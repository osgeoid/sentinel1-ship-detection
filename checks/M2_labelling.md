# M2 labelling protocol

> Written 2026-12-09, before any M2 scene was opened. Its SHA-256 is recorded in the ledger (L32), so a later change
> shows. Labeller: an AI labeller, by the author's decision; a second, independent AI labeller labels the same tiles.
> Neither is a person. This protocol is written to keep the labels to what is visible and to measure how far they can be
> trusted, not to make them look better.

## What a label claims, and what it does not

- A label says only: **"at this place a compact bright target stands out from the sea around it"**. It does not say
  ship, boat, buoy, platform or fish trap: those cannot be told apart from one radar image without other data.
- Classes:
  - `target`: compact (about 2 to 60 pixels), clearly brighter than the sea around it in VV or VH or both, and not part
    of a larger bright shape seen in the same tile.
  - `uncertain`: something bright that might be a target, or might be speckle, a piece of a patch, filament or front.
  - Nothing else is marked. Clutter is not labelled by type.
- Confidence is not a guess at a probability. `uncertain` is the only way to say "not sure", and it is used whenever
  the labeller hesitates.

## Where labels are made: random tiles, not candidates

- Tiles of 200 by 200 pixels (2 by 2 km) on a fixed grid over the box of step 5. A tile is eligible when at least 90 %
  of it is sea beyond the 800 m buffer.
- 100 tiles per scene, a simple random sample without replacement, seeded from the scene id (SHA-256 of the id, first 8
  hex digits as the seed), so anyone can draw the same tiles. No tile is chosen, added or dropped by hand.
- Each tile is recorded with its share of bright sea (the rule of `tools/check_cfar.py`), so results can be split by
  calm and bright sea afterwards. The split is not used to choose tiles.

## How labels are made

1. **Blind.** Steps 3 to 6 are run on the scene (images, land mask). Steps 8 and 9 are not run, and no detection of
   that scene is looked at, until its labels are written and their SHA-256 is recorded in the ledger.
2. **Same display for every tile.** VV (dB -30 to 0) and VH (dB -38 to -8) side by side, at a fixed zoom chosen by the
   visibility test on M1 (L32), with ticks every 20 pixels (200 m) on the margins: columns 0 to 9, rows A to J. No
   contrast is changed per tile.
3. **A mark is a cell.** The labeller gives the tile, the 200 m cell (for example C7), the class and a short note of
   what is seen. It does not give coordinates read off the picture.
4. **Anchored to a measurement.** A script (`tools/label_anchor.py`) finds the brightest pixel of each channel within
   the marked cell and the cells around it, and compares it with the same value at all 100 such places of the tile: a robust z (minus the median, over 1.4826 times the median absolute deviation). A
   fixed contrast in dB would not do: in sea with no target the brightest pixel of a 600 m window is a median of 6.4 dB
   (VV) and 7.1 dB (VH) above the window's median (300 windows of the M1 scene; L32). A mark with z under 3 in both VV and VH is flagged: either the labeller saw something that is not in the
   data, or the mark is in the wrong cell. Flagged marks are looked at again once, recorded as corrected or withdrawn,
   and counted in the report. (No smoothing: on the M1 test a 3 by 3 mean flagged a real 3 pixel point; L32.)
5. **Second labeller.** An independent AI labeller gets the same sheets and this protocol, nothing else: not the first
   labeller's marks, not the detections. Agreement is reported (Cohen's kappa on tiles, matching of marks by cell).
   Disagreements are **not** settled by either labeller; they are reported as disputed.
6. **Repeat test.** 10 tiles per scene, drawn at random, are shown again later in a shuffled sheet with new numbers. The
   first labeller labels them again without looking at its earlier marks. The share of marks repeated measures how
   steady the labelling is.
7. **What cannot be seen is said.** Targets of one or two pixels near the speckle level may not be visible at the
   chosen zoom; the visibility test on M1 says how small a known object can be and still be seen (L32).
8. **Zoom 2**, six tiles to a sheet: on the M1 test every labelled object was seen at this zoom, the faintest 3 pixels
   in one channel only (L32).

## How the detector is scored against them

- A labelled target counts as found when a point of step 9 lies in its cell or a neighbouring cell. One point can find
  one label only (one-to-one, nearest first); a second point on the same label is a duplicate.
- Recall is reported three ways: on marks both labellers made, on marks either made, and on `target` only and
  `target` plus `uncertain`, each with a 95 % Clopper-Pearson interval. Never as "ships found".
- **Precision** is measured separately: every point of step 9 in the five scenes, mixed with an equal number of random
  sea positions, shown as numbered crops in random order; both labellers mark each `target`, `uncertain` or `nothing`
  without knowing which are detections.
- Nothing here is tuned on the test: the pipeline is frozen (`checks/M2_frozen.json`, L31) and the scenes were
  chosen by a rule before they were opened.

## Limits that stay

- The labellers are the same kind of model, with the same blind spots; their agreement is not truth.
- No outside truth is used here. Global Fishing Watch detections (D6) would need the author's account and are a
  separate, later check.
