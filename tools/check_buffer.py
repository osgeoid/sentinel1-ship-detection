"""Measure how far from the land the sea stays brighter than open sea (step 6: width of the coastal buffer).

Inputs are on the same grid: the warped sigma0 (step 5) and the distance from land in metres made by
`gdal_proximity` from the rasterised OSM land (0 on land, 65535 beyond --maxdist). For each polarisation the script
averages sigma0 over 3 by 3 pixels (30 m), takes a threshold from the open sea (the given percentile of the pixels
farther than --open-km from land), and counts, for each band of distance from the coast, the share of sea pixels above
that threshold. Close to the coast the share is high: the coast in the radar is not where the OSM line is (tide, mud
flats, geolocation), and piers, moored boats and fish traps are bright. The buffer is wide enough when the share has
come down to the level of the open sea. Ships are part of both counts, so the open-sea level is not zero.

    python tools/check_buffer.py distance.tif utm_sigma0_VV.tif utm_sigma0_VH.tif

Needs GDAL, numpy and scipy.
"""
import argparse
from pathlib import Path

import numpy as np
from osgeo import gdal
from scipy import ndimage

gdal.UseExceptions()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("distance", help="distance from land in metres (gdal_proximity, -distunits GEO)")
    ap.add_argument("sigma0", nargs="+", help="warped sigma0 on the same grid")
    ap.add_argument("--open-km", type=float, default=5.0, help="sea farther than this from land is open sea")
    ap.add_argument("--percentile", type=float, default=99.9, help="threshold: this percentile of the open sea")
    ap.add_argument("--step", type=int, default=50, help="width of a distance band, m")
    ap.add_argument("--upto", type=int, default=3000, help="last distance shown, m")
    a = ap.parse_args()

    d = gdal.Open(a.distance).ReadAsArray().astype("f4")
    sea = d > 0
    open_sea = d > a.open_km * 1000
    edges = np.arange(0, a.upto + a.step, a.step)
    print(f"sea pixels: {sea.sum()}, open sea (> {a.open_km} km from land): {open_sea.sum()}")

    for f in a.sigma0:
        ds = gdal.Open(f)
        v = ds.GetRasterBand(1).ReadAsArray()
        valid = np.isfinite(v)
        m = ndimage.uniform_filter(np.where(valid, v, 0), 3) / np.maximum(ndimage.uniform_filter(valid.astype("f4"), 3), 1e-6)
        with np.errstate(divide="ignore"):
            db = 10 * np.log10(np.maximum(m, 1e-12))
        ok = sea & valid
        t = np.percentile(db[open_sea & valid], a.percentile)
        base = (db[open_sea & valid] > t).mean()
        print(f"\n{Path(f).name}: threshold {t:.1f} dB (the {a.percentile} percentile of the open sea, 30 m mean); "
              f"open-sea share above it {100 * base:.3f} %")
        print("  distance from land, m | sea pixels | above threshold, % | times the open sea")
        last_high = None
        for lo, hi in zip(edges[:-1], edges[1:]):
            sel = ok & (d > lo) & (d <= hi)
            n = sel.sum()
            share = (db[sel] > t).mean() if n else np.nan
            ratio = share / base if base else np.nan
            if ratio > 2:
                last_high = hi
            print(f"  {lo:>5} to {hi:<5} | {n:>8} | {100 * share:7.3f} | {ratio:7.1f}")
        print(f"  last band more than twice the open sea: up to {last_high} m")


if __name__ == "__main__":
    main()
