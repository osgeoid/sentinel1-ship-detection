"""Per-scene numbers for the M2 report: denoised zeros and bright tiles.

Usage:
  python tools/scene_stats.py <scene folder> [<scene folder> ...]

Each folder holds box_sigma0_VV.tif and box_sigma0_VH.tif (step 3, noise removed, in the
radar geometry of the box) and labels/tiles.csv (tools/label_tiles.py). Prints, per scene:
- the share of valid pixels that are exactly 0 after the noise is removed, VV and VH
  (calibrate.py clips |DN|^2 - noise at 0, so 0 means the noise was above the signal);
- the number of the 100 tiles with a bright-sea share above 0.1, and the largest share.
"""
import csv
import os
import sys

import numpy as np
from osgeo import gdal

gdal.UseExceptions()


def zero_share(path):
    ds = gdal.Open(path)
    band = ds.GetRasterBand(1)
    nd = band.GetNoDataValue()
    zeros = valid = 0
    bx, by = 4096, 1024
    for y in range(0, ds.RasterYSize, by):
        h = min(by, ds.RasterYSize - y)
        a = band.ReadAsArray(0, y, ds.RasterXSize, h)
        ok = np.isfinite(a)
        if nd is not None:
            ok &= a != nd
        valid += int(ok.sum())
        zeros += int((a[ok] == 0).sum())
    return zeros / valid, valid


def main():
    for folder in sys.argv[1:]:
        zv, nv = zero_share(os.path.join(folder, "box_sigma0_VV.tif"))
        zh, _ = zero_share(os.path.join(folder, "box_sigma0_VH.tif"))
        with open(os.path.join(folder, "labels", "tiles.csv"), newline="", encoding="utf-8") as f:
            shares = [float(r["bright_share"]) for r in csv.DictReader(f)]
        nb = sum(s > 0.1 for s in shares)
        print(f"{os.path.basename(os.path.normpath(folder))}: valid pixels {nv:,}; zero after denoising "
              f"VV {100 * zv:.2f} %, VH {100 * zh:.2f} %; tiles with bright share > 0.1: {nb} of {len(shares)} "
              f"(max {max(shares):.3f})")


if __name__ == "__main__":
    main()
