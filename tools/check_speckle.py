"""Compare speckle filters with no filter, by how well targets stand out from the sea (step 7).

For each filter the script computes, for every sea pixel, the score that a CFAR test uses (step 8): the pixel minus the
mean of the sea in a ring around it, divided by the standard deviation of that ring. The ring is a square of --outer
pixels without the square of --guard pixels in its centre, so a ship does not count in its own background. Land and the
coastal buffer are left out of every ring.

  * The threshold of the score is taken from the sea itself, for a chosen false-alarm rate: the score that only that
    share of sea pixels (away from the targets) reaches.
  * Targets: objects in an unfiltered image (--targets-from, VV by default the same file) of at least --min-px pixels
    that are both above the --percentile of the sea and --contrast-db above the mean of their ring. Both are needed:
    brightness alone picks the bright patches at sea, and contrast alone picks patch edges in very dark water. The list
    is made once, without a filter, so it does not favour one; it is checked by eye (`--sheet`), not a list of ships.
  * For each target the script keeps the highest score inside it (and one pixel around it, since a filter spreads it),
    divided by the threshold: above 1 the target is found, and the higher the number the larger the margin.
  * Detections: groups of sea pixels above the threshold. Those that touch no target are weak ships or false alarms.
  * ENL (equivalent number of looks) of the sea: mean squared over variance in the ring, the median over the sea.

The filters are the ones `gdal raster neighbors` can do (mean and median; numpy gives the same values, checked on a
crop) and the Lee filter, which GDAL cannot do, as a reference.

    python tools/check_speckle.py utm_sigma0_VV.tif distance.tif --buffer 500 --sheet targets_VV.png
    python tools/check_speckle.py utm_sigma0_VH.tif distance.tif --buffer 500 --targets-from utm_sigma0_VV.tif

Needs GDAL, numpy and scipy, and about 4 GB of memory for the sea box.
"""
import argparse
import time

import numpy as np
from osgeo import gdal
from scipy import ndimage

gdal.UseExceptions()


def lee(x: np.ndarray, size: int, looks: float) -> np.ndarray:
    """Lee filter: the local mean, plus a part of the difference that grows where the variance exceeds speckle alone."""
    m = ndimage.uniform_filter(x, size)
    v = np.maximum(ndimage.uniform_filter(x * x, size) - m * m, 1e-20)
    k = np.clip(1 - m * m / (looks * v), 0, 1)
    return m + k * (x - m)


def ring_stats(f: np.ndarray, w: np.ndarray, outer: int, guard: int) -> tuple[np.ndarray, np.ndarray]:
    """Mean and standard deviation of f over the ring (outer square without guard square), only where w is true."""
    fw = np.where(w, f, 0).astype("f4")
    sums = []
    for a in (w.astype("f4"), fw, fw * f):
        # mode constant: outside the image counts as not sea (the default 'reflect' would mirror a target into its ring)
        so = ndimage.uniform_filter(a, outer, mode="constant") * outer * outer
        sg = ndimage.uniform_filter(a, guard, mode="constant") * guard * guard
        sums.append(so - sg)
    n = np.maximum(sums[0], 1)
    mu = sums[1] / n
    sd = np.sqrt(np.maximum(sums[2] / n - mu * mu, 1e-20))
    return mu, sd


def sheet(y: np.ndarray, tlab: np.ndarray, nt: int, out: str) -> None:
    """Write a PNG of 64 by 64 pixel crops around every target, 8 in a row, dB from -30 to 0."""
    centres = np.array(ndimage.center_of_mass(np.ones_like(tlab), tlab, np.arange(1, nt + 1))).astype(int)
    tiles = []
    for r, c in centres:
        r0 = int(np.clip(r - 32, 0, y.shape[0] - 64))
        c0 = int(np.clip(c - 32, 0, y.shape[1] - 64))
        db = 10 * np.log10(np.maximum(y[r0:r0 + 64, c0:c0 + 64], 1e-6))
        tiles.append(np.clip((db + 30) / 30 * 255, 0, 255).astype("u1"))
    while len(tiles) % 8:
        tiles.append(np.full((64, 64), 255, "u1"))
    rows = [np.hstack([np.pad(t, 2, constant_values=255) for t in tiles[i:i + 8]]) for i in range(0, len(tiles), 8)]
    img = np.vstack(rows)
    m = gdal.GetDriverByName("MEM").Create("", img.shape[1], img.shape[0], 1, gdal.GDT_Byte)
    m.GetRasterBand(1).WriteArray(img)
    gdal.Translate(out, m, format="PNG", width=img.shape[1] * 2, height=img.shape[0] * 2)
    print(f"picture of the targets: {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sigma0", help="warped sigma0 (step 5)")
    ap.add_argument("distance", help="distance from land in metres (step 6)")
    ap.add_argument("--buffer", type=float, default=500)
    ap.add_argument("--outer", type=int, default=61, help="ring outer size, pixels")
    ap.add_argument("--guard", type=int, default=31, help="ring inner (guard) size, pixels")
    ap.add_argument("--percentile", type=float, default=99.99, help="targets: above this percentile of the sea")
    ap.add_argument("--contrast-db", type=float, default=10, help="targets: this much above the mean of their ring")
    ap.add_argument("--min-px", type=int, default=3, help="targets: at least this many pixels")
    ap.add_argument("--targets-from", help="unfiltered image to take the targets from (default: sigma0)")
    ap.add_argument("--sheet", help="PNG with a 64 by 64 pixel crop of every target, dB from -30 to 0")
    ap.add_argument("--pfa", type=float, nargs="+", default=[1e-4, 1e-5])
    a = ap.parse_args()

    x = gdal.Open(a.sigma0).ReadAsArray().astype("f4")
    d = gdal.Open(a.distance).ReadAsArray()
    sea = (d > a.buffer) & np.isfinite(x)
    x = np.where(np.isfinite(x), x, 0)

    y = x if not a.targets_from else gdal.Open(a.targets_from).ReadAsArray().astype("f4")
    y = np.where(np.isfinite(y), y, 0)
    t = np.percentile(y[sea], a.percentile)
    y_mu, _ = ring_stats(y, sea, a.outer, a.guard)
    bright = (y > np.maximum(t, y_mu * 10 ** (a.contrast_db / 10))) & sea
    del y_mu
    lab, n = ndimage.label(ndimage.binary_closing(bright), structure=np.ones((3, 3)))
    size = ndimage.sum(np.ones_like(lab), lab, np.arange(1, n + 1))
    keep = np.flatnonzero(size >= a.min_px) + 1
    targets = np.isin(lab, keep)
    tlab, nt = ndimage.label(targets, structure=np.ones((3, 3)))
    tsize = ndimage.sum(np.ones_like(tlab), tlab, np.arange(1, nt + 1))
    near_target = ndimage.binary_dilation(targets, iterations=a.guard)
    background = sea & ~near_target
    print(f"{a.sigma0}: {sea.sum()} sea pixels beyond {a.buffer:.0f} m; targets from {a.targets_from or a.sigma0}: "
          f"above {10 * np.log10(t):.1f} dB ({a.percentile} percentile) and {a.contrast_db:g} dB above their ring; "
          f"{nt} targets of {a.min_px} pixels or more (median {np.median(tsize):.0f} px, smallest quarter up to "
          f"{np.percentile(tsize, 25):.0f} px); {background.sum()} sea pixels away from them for the false-alarm rate")
    if a.sheet:
        sheet(y, tlab, nt, a.sheet)
    del y

    sea_mu, sea_sd = ring_stats(x, sea, a.outer, a.guard)
    looks = float(np.median((sea_mu * sea_mu / (sea_sd * sea_sd))[background]))
    del sea_mu, sea_sd
    filters = {
        "none": lambda v: v,
        "mean 3x3": lambda v: ndimage.uniform_filter(v, 3),
        "mean 5x5": lambda v: ndimage.uniform_filter(v, 5),
        "median 3x3": lambda v: ndimage.median_filter(v, 3),
        "median 5x5": lambda v: ndimage.median_filter(v, 5),
        "Lee 5x5": lambda v: lee(v, 5, looks),
    }
    print(f"ENL of the unfiltered sea: {looks:.2f} (used by the Lee filter)\n")
    head = " | ".join(f"Pfa {p:g}: threshold, found, of small, median margin, weakest quarter, detections, not targets"
                      for p in a.pfa)
    print(f"filter | ENL | seconds | {head}")
    small = tsize <= np.percentile(tsize, 25)
    grow = ndimage.binary_dilation(targets)
    glab = np.where(grow, ndimage.label(grow, structure=np.ones((3, 3)))[0], 0)
    # the grown target that holds each target
    gid = ndimage.maximum(glab, tlab, np.arange(1, nt + 1)).astype(int)
    for name, fn in filters.items():
        t0 = time.time()
        f = fn(x).astype("f4")
        secs = time.time() - t0
        mu, sd = ring_stats(f, sea, a.outer, a.guard)
        enl = float(np.median((mu * mu / (sd * sd))[background]))
        z = (f - mu) / sd
        del mu, sd, f
        zbg = z[background]
        parts = []
        for p in a.pfa:
            zt = float(np.quantile(zbg, 1 - p))
            peak = ndimage.maximum(z, glab, np.arange(1, glab.max() + 1))[gid - 1]
            margin = peak / zt
            found = margin > 1
            det = (z > zt) & sea
            dlab, nd = ndimage.label(det, structure=np.ones((3, 3)))
            hit = ndimage.maximum(grow, dlab, np.arange(1, nd + 1)) if nd else np.array([])
            parts.append(f"{zt:.1f}, {found.sum()}/{nt}, {found[small].sum()}/{small.sum()}, {np.median(margin):.2f}, "
                         f"{np.percentile(margin, 25):.2f}, {nd}, {int((hit == 0).sum())}")
        print(f"{name} | {enl:.2f} | {secs:.0f} | " + " | ".join(parts))
        del z, zbg


if __name__ == "__main__":
    main()
