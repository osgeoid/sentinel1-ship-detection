"""Anchor labels made by eye to the data, and flag marks the data do not support (M2, `checks/M2_labelling.md`).

A mark is a tile and a 200 m cell (for example "T12 C7", from the sheets of `label_tiles.py`). For each mark the script
takes the brightest pixel of VV and of VH within the cell and the cells around it (optionally after a box mean,
--smooth), and compares it with the same value at all 100 such places of the tile: z = (value - median) / (1.4826 x median absolute
deviation), in dB. A mark with z under --min-z in both channels is flagged: the eye saw something the data do not show
there, or the mark is in the wrong cell. The position of the brightest pixel becomes the label's position.

    python tools/label_anchor.py marks.csv tiles.csv utm_sigma0_VV.tif utm_sigma0_VH.tif --out anchored.csv

marks.csv: tile, cell, class, note (class target, uncertain or none; cell empty for none).
Writes the marks with x, y (map coordinates of the brightest pixel), z_vv, z_vh and flag. Needs GDAL, numpy and scipy.
"""
import argparse
import csv

import numpy as np
from osgeo import gdal
from scipy import ndimage

gdal.UseExceptions()
ROWS = "ABCDEFGHIJKLMNOPQRST"
TICK = 20


def window_peaks(m: np.ndarray) -> np.ndarray:
    """Brightest value within each cell and its neighbours, for every cell of the tile (cells of TICK pixels)."""
    n = m.shape[0] // TICK
    cell_max = m[:n * TICK, :n * TICK].reshape(n, TICK, n, TICK).max(axis=(1, 3))
    return ndimage.maximum_filter(cell_max, size=3, mode="nearest")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("marks")
    ap.add_argument("tiles")
    ap.add_argument("vv")
    ap.add_argument("vh")
    ap.add_argument("--tile", type=int, default=200)
    ap.add_argument("--min-z", type=float, default=3.0)
    ap.add_argument("--smooth", type=int, default=1, help="pixels of a box mean before the peak is taken; 1 (none) passed the M1 test, 3 flagged a real 3 px point (L32)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    src = gdal.Open(a.vv)
    gt = src.GetGeoTransform()
    chans = {"vv": np.nan_to_num(src.ReadAsArray()), "vh": np.nan_to_num(gdal.Open(a.vh).ReadAsArray())}
    tiles = {r["tile"]: (int(r["grid_row"]), int(r["grid_col"])) for r in csv.DictReader(open(a.tiles))}
    rows_out, flagged = [], 0
    for m in csv.DictReader(open(a.marks, encoding="utf-8")):
        if None in m:
            raise SystemExit(f"{a.marks}: a row has more fields than the header (quote notes that hold commas): {m}")
        row = dict(m, x="", y="", z_vv="", z_vh="", flag="")
        if m["class"] in ("target", "uncertain") and m["cell"]:
            gr, gc = tiles[m["tile"]]
            r0, c0 = gr * a.tile, gc * a.tile
            cr, cc = ROWS.index(m["cell"][0]), int(m["cell"][1:])
            best = None
            for name, x in chans.items():
                sm = 10 * np.log10(np.maximum(ndimage.uniform_filter(x[r0:r0 + a.tile, c0:c0 + a.tile], a.smooth), 1e-6))
                peaks = window_peaks(sm)
                med = np.median(peaks)
                mad = 1.4826 * np.median(np.abs(peaks - med))
                row[f"z_{name}"] = round(float((peaks[cr, cc] - med) / max(mad, 1e-6)), 1)
                # brightest pixel in the cell and its neighbours, for the position
                win = sm[max(cr - 1, 0) * TICK:(cr + 2) * TICK, max(cc - 1, 0) * TICK:(cc + 2) * TICK]
                i, j = np.unravel_index(np.argmax(win), win.shape)
                pr, pc = max(cr - 1, 0) * TICK + i, max(cc - 1, 0) * TICK + j
                if best is None or row[f"z_{name}"] > best[0]:
                    best = (row[f"z_{name}"], pr, pc)
            row["x"] = round(gt[0] + (c0 + best[2] + 0.5) * gt[1])
            row["y"] = round(gt[3] + (r0 + best[1] + 0.5) * gt[5])
            if max(row["z_vv"], row["z_vh"]) < a.min_z:
                row["flag"] = "not supported by the data"
                flagged += 1
        rows_out.append(row)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_out[0].keys()))
        w.writeheader()
        w.writerows(rows_out)
    n = sum(1 for r in rows_out if r["x"] != "")
    print(f"{n} marks anchored, {flagged} flagged (z under {a.min_z:g} in VV and VH): {a.out}")
    for r in rows_out:
        if r["x"] != "":
            print(f"  {r['tile']} {r['cell']} {r['class']}: z VV {r['z_vv']}, VH {r['z_vh']} {r['flag']}")


if __name__ == "__main__":
    main()
