# Untouched test of the shape score

> Written 2026-12-10, before any crop of this test was made or labelled (asked by the author: "Untouched test
> first"). Its SHA-256 goes into `SHA256SUMS` with the key and the scores, before the labellers start, so a later
> change shows.

## The question

On the 334 blind-judged points above 25 of the five test scenes, a forest on the score and 11 shape numbers ranked
targets better than the score alone (AUC 0.663 against 0.586, `temp/gfw-training-notes.md`). That frame was looked at
after another test had failed, three variants were tried on it, and its points had been chosen by the old forest. This
test asks the same question once, on points nobody has labelled, with everything fixed beforehand.

## The points

- **Pool:** the rows of `inputs/history/low_points.csv` with `classic_near` 0 (what the lower threshold adds to the
  map) in the 21 scenes of the backfill (ledger L83: every scene folder in `H:/temp/s1-data/backfill/` except
  2026-11-01, which was read later for L86). None of these scenes has labels of any kind; the forest's table
  (`inputs/ml/training.csv`) holds only the five test scenes 2026-07-04, 11-13, 11-19, 11-25, 12-01, and the script
  stops if that is not so.
- **Sample:** 400 points, a simple random sample without replacement, NumPy `default_rng` seeded from the SHA-256 of
  "untouched shape test" (first 8 hex digits, as `tools/label_crops.py`). Nothing is chosen by hand. A point too near
  the edge of its scene for the 80 by 80 pixel cut of `tools/image_model.py` is dropped before the crops are made,
  and counted.
- **Decoys:** as many random sea positions as points in each scene, drawn as `tools/label_crops.py` draws them
  (beyond 800 m from land, valid pixel), with the tag " untouched", mixed and shuffled with the points.

## The score, frozen before labelling

- Forest with the settings of Chapter 5 (500 trees, at least 2 rows a leaf, classes balanced, `random_state` 0),
  trained once on every row of `inputs/ml/training.csv` that has an image crop in `inputs/ml/image_crops.npz`, on the
  base-10 logarithm of the score (`log10_max_z`) and the 11 shape numbers of `image_model.shape_numbers`.
- Applied to the sampled points: the logarithm of `max_z` from `low_points.csv` and the shape numbers of their own
  crops, cut from `utm_sigma0_VV.tif` and `utm_sigma0_VH.tif` of each scene folder.
- The probability `p_shape` of every point is written to `scores.csv` and hashed before any crop is labelled. It is
  not changed afterwards.

## The labels

- The crops and sheets of `tools/label_crops.py` (600 m, zoom 3, 12 to a sheet, the central 200 m cell marked), the
  key in `key.csv` (not shown to the labellers).
- Two fresh labelling agents, each given only its own copy of the sheets and the instructions of ledger L78 (counts
  and paths changed), blind to the key, to the scores and to each other.
- A point is a **target** when both labellers call it `target`; anything else (one, `uncertain`, `nothing`) is not.

## The test

- **Primary, pass or fail:** AUC of `p_shape` minus AUC of `max_z`, for target against not, over the sampled points
  that were labelled. 2,000 bootstrap resamples of the points (`default_rng(1)`), 95 % percentile interval. **The
  shape score passes if the lower end of the interval is above 0.** Otherwise it fails.
- **Secondary, reported, no pass or fail:** the share of targets in the best half by `p_shape` and by `max_z`, and its
  difference with the same bootstrap; the same two numbers with "target by either labeller"; the AUC per scene for
  scenes with at least 10 labelled points of both kinds.
- **Labelling check:** decoys called `target` by either labeller. The earlier rounds had 0 of 346 and 0 of 525
  (L37, L78). If more than 2 % of decoys are called target, the labels are flagged as unreliable in the report.
- Agreement of the two labellers is reported as Cohen's kappa over all crops.

## What follows

- **Pass:** the author decides whether the shape score goes into Chapter 5 and onto the map as a confidence for the
  lower-threshold points. Nothing is changed by the result alone.
- **Fail:** recorded as a negative result in the ledger and in `temp/gfw-training-notes.md`. The shape score is not
  tuned and tested again on this sample.
- Either way the frozen pipeline (`checks/M2_frozen.json`) and the scheduled runs of M4 are not touched.
