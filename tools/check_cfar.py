"""Compare the images a CFAR test can use (VV, VH, VV x VH, VV + VH) on labelled objects (step 8 check).

For each image the script computes the CFAR score of `detect.py` and sets its threshold for the same false-alarm rate:
the score that only that share of the sea pixels reaches, leaving out a square of --guard pixels around every object
labelled ship or small, so the ships do not raise the threshold. So every image is allowed the same number of
false pixels, and the question is where they go.

It then counts:
  * labelled objects (column `object`: the parts of one ship count once) with a target pixel on, or next to, the outline
    of one of their parts (--outlines; a large ship is often hit only at its ends): ships, small points, clutter;
  * groups of target pixels (8-connected) that are not near a labelled object, split into those in bright sea and those
    in calm sea, and the same for groups of at least --min-px pixels (step 9 drops smaller ones).
Bright sea: VV averaged over 100 m blocks, then the median of 5 by 5 blocks (so ships do not count), more than --bright-db
above the median of the sea. It covers the bright patches and bands seen in the image of 2026-12-07 (ledger L19).

    python tools/check_cfar.py utm_sigma0n_VV.tif utm_sigma0n_VH.tif distance.tif checks/labels_S1D_20261207.csv \
        --outlines checks/labels_S1D_20261207.tif

Needs GDAL, numpy and scipy.
"""
import argparse
import csv
import time

import numpy as np
from osgeo import gdal
from scipy import ndimage

from detect import CHANNELS, cfar, channel, read

gdal.UseExceptions()


def bright_sea(vv: np.ndarray, sea: np.ndarray, above_db: float, block: int = 10) -> np.ndarray:
    H, W = vv.shape
    h, w = H // block, W // block
    m = vv[:h * block, :w * block].reshape(h, block, w, block).mean(axis=(1, 3))
    m = ndimage.median_filter(m, 5)
    limit = np.median(vv[sea]) * 10 ** (above_db / 10)
    small = m > limit
    full = np.zeros((H, W), bool)
    full[:h * block, :w * block] = np.repeat(np.repeat(small, block, 0), block, 1)
    return full & sea


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("vv")
    ap.add_argument("vh")
    ap.add_argument("distance")
    ap.add_argument("labels", help="CSV with x, y (UTM) and label (ship, small, clutter)")
    ap.add_argument("--buffer", type=float, default=800, help="m; L23 and L24 used 500")
    ap.add_argument("--guard", type=int, default=31)
    ap.add_argument("--outer", type=int, default=61)
    ap.add_argument("--pfa", type=float, nargs="+", default=[1e-4, 1e-5, 1e-6])
    ap.add_argument("--match", type=int, default=3, help="pixels from a labelled centre")
    ap.add_argument("--near", type=int, default=15, help="a group this close (pixels) to a labelled object is not counted")
    ap.add_argument("--min-px", type=int, default=3)
    ap.add_argument("--bright-db", type=float, default=5)
    ap.add_argument("--channels", nargs="+", choices=CHANNELS, default=list(CHANNELS))
    ap.add_argument("--passes", type=int, nargs="+", default=[1, 2])
    ap.add_argument("--grow", type=int, default=2)
    ap.add_argument("--clip-db", nargs="+", default=["6"], help="cap after the first pass, dB; 'none' for no cap")
    ap.add_argument("--outlines", help="raster of the labelled objects (pixel value = id), e.g. checks/labels_S1D_20261207.tif; "
                                       "without it a square of --match pixels around each centre stands in")
    a = ap.parse_args()

    src = gdal.Open(a.vv)
    gt = src.GetGeoTransform()
    vv, vh = read(a.vv), read(a.vh)
    sea = gdal.Open(a.distance).ReadAsArray() > a.buffer
    H, W = vv.shape

    rows = list(csv.DictReader(open(a.labels, encoding="utf-8")))
    rc = np.array([(int((float(r["y"]) - gt[3]) / gt[5]), int((float(r["x"]) - gt[0]) / gt[1])) for r in rows])
    kind = np.array([r["label"] for r in rows])
    obj = np.array([int(r.get("object") or r["id"]) for r in rows])
    ids = np.array([int(r["id"]) for r in rows])
    if a.outlines:
        outline = gdal.Open(a.outlines).ReadAsArray().astype(np.int32)
    else:
        outline = np.zeros((H, W), np.int32)
        outline[rc[:, 0], rc[:, 1]] = ids
        outline = ndimage.grey_dilation(outline, size=(2 * a.match + 1, 2 * a.match + 1))
    near_label = ndimage.distance_transform_edt(outline == 0) <= a.near
    boats = np.isin(outline, ids[kind != "clutter"])
    background = sea & ~ndimage.binary_dilation(boats, np.ones((a.guard, a.guard)))
    bright = bright_sea(vv, sea, a.bright_db)
    n_kind = {k: len(set(obj[kind == k])) for k in ("ship", "small", "clutter")}
    print(f"labels: {n_kind}; sea pixels {sea.sum()}, of them bright sea {bright.sum()} "
          f"({100 * bright.sum() / sea.sum():.1f} %); background for the threshold {background.sum()}")
    print("\nchannel | passes | cap dB | Pfa | threshold z | ships | small | clutter | other groups: bright sea, calm sea | "
          f"of {a.min_px}+ px: bright sea, calm sea | seconds")

    caps = [None if c == "none" else float(c) for c in a.clip_db]
    for name, passes, cap, pfa in [(c, p, k, f) for c in a.channels for p in a.passes for k in caps for f in a.pfa]:
        t0 = time.time()
        z, zt = cfar(channel(vv, vh, name), sea, background, pfa, None, passes, a.grow, cap, a.outer, a.guard)
        hit = np.nan_to_num(z, nan=-np.inf) > zt
        del z
        found = ndimage.maximum(ndimage.binary_dilation(hit), outline, ids).astype(bool)
        lab, n = ndimage.label(hit, structure=np.ones((3, 3)))
        idx = np.arange(1, n + 1)
        if n:
            at_label = ndimage.maximum(near_label, lab, idx).astype(bool)
            in_bright = ndimage.maximum(bright, lab, idx).astype(bool)
            size = ndimage.sum(np.ones_like(lab), lab, idx)
        else:
            at_label = in_bright = size = np.array([])
        other = ~at_label
        big = size >= a.min_px
        cells = [f"{len(set(obj[found & (kind == k)]))}/{n_kind[k]}" for k in ("ship", "small", "clutter")]
        print(f"{name} | {passes} | {cap} | {pfa:g} | {zt:.1f} | " + " | ".join(cells) +
              f" | {(other & in_bright).sum()}, {(other & ~in_bright).sum()}"
              f" | {(other & big & in_bright).sum()}, {(other & big & ~in_bright).sum()} | {time.time() - t0:.0f}")


if __name__ == "__main__":
    main()
