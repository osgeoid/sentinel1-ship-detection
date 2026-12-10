"""Collect bright objects at sea from VV or VH for labelling by eye (step 8 check).

An object is a group of sea pixels (beyond the coastal buffer) that, in VV or in VH, are both above the --percentile of
that channel's sea and --contrast-db above the mean of a ring around them (61 by 61 pixels without the central 31 by 31,
the ring of step 8). Brightness alone picks the bright patches at sea and contrast alone picks patch edges in very dark
water (ledger L19), so both are needed. The two channels are joined, so the list does not favour either.

Writes `candidates.csv` (number, UTM position, size, the channel(s) that found it, peak dB in each), `candidates.tif`
(the outline of every object on the grid of the inputs, pixel value = its number; GDAL can read it, QGIS can show it)
and numbered picture
sheets: VV (dB -30 to 0) and VH (dB -38 to -8) side by side, 64 by 64 pixels each. Copy the CSV, add a column `label`
(ship, small, clutter) and a `note`, by looking at the sheets.

    python tools/candidates.py utm_sigma0_VV.tif utm_sigma0_VH.tif distance.tif --out <folder>

Needs GDAL, numpy, scipy and Pillow.
"""
import argparse
import csv
from pathlib import Path

import numpy as np
from osgeo import gdal
from PIL import Image, ImageDraw
from scipy import ndimage

gdal.UseExceptions()
T = 64


def ring_mean(x: np.ndarray, w: np.ndarray, outer: int = 61, guard: int = 31) -> np.ndarray:
    """Mean of x over the ring (outer square without guard square), counting only pixels where w is true."""
    def box_sum(a: np.ndarray, n: int) -> np.ndarray:
        return ndimage.uniform_filter(a, n, mode="constant") * n * n  # outside the image is not sea
    xw, wf = np.where(w, x, 0).astype("f4"), w.astype("f4")
    return (box_sum(xw, outer) - box_sum(xw, guard)) / np.maximum(box_sum(wf, outer) - box_sum(wf, guard), 1)


def read(path: str) -> np.ndarray:
    x = gdal.Open(path).ReadAsArray().astype("f4")
    return np.where(np.isfinite(x), x, 0)


def db(v: np.ndarray) -> np.ndarray:
    return 10 * np.log10(np.maximum(v, 1e-6))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("vv")
    ap.add_argument("vh")
    ap.add_argument("distance", help="distance from land in metres (step 6)")
    ap.add_argument("--buffer", type=float, default=500)
    ap.add_argument("--percentile", type=float, default=99.99)
    ap.add_argument("--contrast-db", type=float, default=10)
    ap.add_argument("--min-px", type=int, default=3)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    ds = gdal.Open(a.vv)
    gt = ds.GetGeoTransform()
    sea = gdal.Open(a.distance).ReadAsArray() > a.buffer
    chans, found = {}, []
    for name, path in (("VV", a.vv), ("VH", a.vh)):
        x = read(path)
        chans[name] = x
        t = np.percentile(x[sea], a.percentile)
        bright = ndimage.binary_closing((x > np.maximum(t, ring_mean(x, sea) * 10 ** (a.contrast_db / 10))) & sea)
        lab, n = ndimage.label(bright, structure=np.ones((3, 3)))
        size = ndimage.sum(np.ones_like(lab), lab, np.arange(1, n + 1))
        found.append(np.isin(lab, np.flatnonzero(size >= a.min_px) + 1))
        print(f"{name}: above {db(t):.1f} dB and {a.contrast_db:g} dB over the ring: {(size >= a.min_px).sum()} objects")

    lab, n = ndimage.label(found[0] | found[1], structure=np.ones((3, 3)))
    idx = np.arange(1, n + 1)
    centre = np.array(ndimage.center_of_mass(np.ones_like(lab), lab, idx))
    size = ndimage.sum(np.ones_like(lab), lab, idx)
    by_vv, by_vh = ndimage.maximum(found[0], lab, idx), ndimage.maximum(found[1], lab, idx)
    peak_vv, peak_vh = db(ndimage.maximum(chans["VV"], lab, idx)), db(ndimage.maximum(chans["VH"], lab, idx))
    with open(out / "candidates.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "x", "y", "pixels", "from_vv", "from_vh", "peak_vv_db", "peak_vh_db"])
        for i in range(n):
            r, c = centre[i]
            w.writerow([i + 1, round(gt[0] + (c + 0.5) * gt[1]), round(gt[3] + (r + 0.5) * gt[5]), int(size[i]),
                        int(by_vv[i]), int(by_vh[i]), round(float(peak_vv[i]), 1), round(float(peak_vh[i]), 1)])
    ds = gdal.GetDriverByName("GTiff").Create(str(out / "candidates.tif"), lab.shape[1], lab.shape[0], 1,
                                              gdal.GDT_UInt16, ["TILED=YES", "COMPRESS=ZSTD"])
    ds.SetGeoTransform(gt)
    ds.SetProjection(gdal.Open(a.vv).GetProjection())
    ds.GetRasterBand(1).WriteArray(lab.astype("u2"))
    ds.GetRasterBand(1).SetNoDataValue(0)
    ds = None
    print(f"{n} candidates: {int((by_vv & ~by_vh).sum())} from VV only, {int((by_vh & ~by_vv).sum())} from VH only, "
          f"{int((by_vv & by_vh).sum())} from both; {out / 'candidates.csv'}")

    def tile(x: np.ndarray, r: float, c: float, lo: float, hi: float) -> np.ndarray:
        r0 = int(np.clip(r - T // 2, 0, x.shape[0] - T))
        c0 = int(np.clip(c - T // 2, 0, x.shape[1] - T))
        return np.clip((db(x[r0:r0 + T, c0:c0 + T]) - lo) / (hi - lo) * 255, 0, 255).astype("u1")

    per_sheet = 24
    for s0 in range(0, n, per_sheet):
        cells = []
        for i in range(s0, min(s0 + per_sheet, n)):
            r, c = centre[i]
            pair = np.hstack([tile(chans["VV"], r, c, -30, 0), np.full((T, 2), 255, "u1"), tile(chans["VH"], r, c, -38, -8)])
            im = Image.fromarray(pair).resize((pair.shape[1] * 2, T * 2), Image.NEAREST).convert("RGB")
            draw = ImageDraw.Draw(im)
            draw.rectangle([0, 0, 30, 14], fill=(255, 255, 0))
            draw.text((2, 1), str(i + 1), fill=(0, 0, 0))
            cells.append(np.asarray(im))
        while len(cells) % 4:
            cells.append(np.full_like(cells[0], 255))
        rows = [np.hstack([np.pad(c, ((3, 3), (3, 3), (0, 0)), constant_values=255) for c in cells[k:k + 4]])
                for k in range(0, len(cells), 4)]
        name = out / f"candidates_{s0 // per_sheet + 1:02d}.png"
        Image.fromarray(np.vstack(rows)).save(name)
        print(f"sheet: {name}")


if __name__ == "__main__":
    main()
