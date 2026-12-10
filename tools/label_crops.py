"""Make the precision crops of M2 (`checks/M2_labelling.md`, "Precision"): every step 9 point of the scenes,
mixed with an equal number of random sea positions, as numbered crops in random order.

    python tools/label_crops.py --scenes 20260704 ... --dir H:/temp/s1-data/m2/{scene} --out crops/

Each scene folder holds utm_sigma0_VV.tif, utm_sigma0_VH.tif, distance.tif and targets.gpkg (step 9). Decoys are
drawn per scene, as many as that scene has points, uniformly from the pixels that are valid and beyond the coastal
buffer (the same sea that step 8 searches); the seed is taken from the scene id, so the same decoys come back.
Nothing is chosen by hand, and decoys are not kept away from points.

Every crop is drawn the same way as the tiles of `label_tiles.py`: VV (dB -30 to 0) and VH (dB -38 to -8), here
--size pixels across (default 60, 600 m) enlarged --zoom times, with red ticks on the margins at the central
200 m cell. The question for each crop: is there a target in the central cell? Answer target, uncertain or nothing.

--points names the point file in each scene folder (default targets.gpkg, layer targets), and --tag is added to the
seeds of the decoys and of the order, so a second test draws other decoys (default empty: the crops of M2, unchanged).

Writes `crops_NN.png` (numbered C1..CN) and `key.csv` (crop, scene, kind point or decoy, fid, x, y): the key is not
to be opened by a labeller.
"""
import argparse
import csv
import hashlib
from pathlib import Path

import numpy as np
from osgeo import gdal, ogr
from PIL import Image, ImageDraw

from label_tiles import STRETCH, db, sheet

gdal.UseExceptions()
ogr.UseExceptions()
MARGIN = 14


def seed_of(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)


def window(band, gt, x, y, size):
    """size x size pixels centred on map point (x, y); outside the raster is NaN."""
    col = int((x - gt[0]) / gt[1]) - size // 2
    row = int((y - gt[3]) / gt[5]) - size // 2
    out = np.full((size, size), np.nan, dtype="f4")
    c0, r0 = max(col, 0), max(row, 0)
    c1, r1 = min(col + size, band.XSize), min(row + size, band.YSize)
    if c1 > c0 and r1 > r0:
        out[r0 - row:r1 - row, c0 - col:c1 - col] = band.ReadAsArray(c0, r0, c1 - c0, r1 - r0)
    return out


def crop_panel(x: np.ndarray, pol: str, zoom: int, cell: int) -> Image.Image:
    lo, hi = STRETCH[pol]
    g = np.clip((db(np.nan_to_num(x)) - lo) / (hi - lo) * 255, 0, 255).astype("u1")
    im = Image.fromarray(g).resize((g.shape[1] * zoom, g.shape[0] * zoom), Image.NEAREST).convert("RGB")
    out = Image.new("RGB", (im.width + MARGIN, im.height + MARGIN), (255, 255, 255))
    out.paste(im, (MARGIN, MARGIN))
    d = ImageDraw.Draw(out)
    n = x.shape[0]
    for p in ((n - cell) // 2, (n + cell) // 2):
        q = MARGIN + p * zoom
        d.line([(q, 0), (q, MARGIN - 1)], fill=(220, 0, 0), width=2)
        d.line([(0, q), (MARGIN - 1, q)], fill=(220, 0, 0), width=2)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scenes", nargs="+", required=True)
    ap.add_argument("--dir", required=True, help="scene folder, with {scene}")
    ap.add_argument("--buffer", type=float, default=800)
    ap.add_argument("--size", type=int, default=60)
    ap.add_argument("--cell", type=int, default=20)
    ap.add_argument("--zoom", type=int, default=3)
    ap.add_argument("--per-sheet", type=int, default=12)
    ap.add_argument("--cols", type=int, default=3)
    ap.add_argument("--out", required=True)
    ap.add_argument("--points", default="targets.gpkg")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    items = []  # (scene, kind, fid, x, y)
    for s in a.scenes:
        d = Path(a.dir.format(scene=s))
        src = ogr.Open(str(d / a.points))  # keep the dataset referenced while its layer is read
        pts = [(f.GetFID(), float(f.GetField("x")), float(f.GetField("y")))
               for f in src.GetLayerByName("targets")]
        src = None
        items += [(s, "point", fid, x, y) for fid, x, y in pts]
        ds = gdal.Open(str(d / "utm_sigma0_VV.tif"))
        gt = ds.GetGeoTransform()
        dist = gdal.Open(str(d / "distance.tif")).ReadAsArray()
        rng = np.random.default_rng(seed_of(s + " decoys" + a.tag))
        band = ds.GetRasterBand(1)
        got = 0
        while got < len(pts):
            r, c = int(rng.integers(dist.shape[0])), int(rng.integers(dist.shape[1]))
            if dist[r, c] <= a.buffer or not np.isfinite(band.ReadAsArray(c, r, 1, 1)[0, 0]):
                continue
            got += 1
            items.append((s, "decoy", -got, gt[0] + (c + 0.5) * gt[1], gt[3] + (r + 0.5) * gt[5]))
        print(f"{s}: {len(pts)} points, {got} decoys")

    order = np.random.default_rng(seed_of(" ".join(a.scenes) + " crops" + a.tag)).permutation(len(items))
    items = [items[i] for i in order]
    with open(out / "key.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["crop", "scene", "kind", "fid", "x", "y"])
        for k, (s, kind, fid, x, y) in enumerate(items, 1):
            w.writerow([f"C{k}", s, kind, fid, round(x, 1), round(y, 1)])

    open_ds = {}
    cells = []
    for k, (s, kind, fid, x, y) in enumerate(items, 1):
        if s not in open_ds:
            d = Path(a.dir.format(scene=s))
            open_ds[s] = [gdal.Open(str(d / f"utm_sigma0_{p}.tif")) for p in ("VV", "VH")]
        vv_ds, vh_ds = open_ds[s]
        gt = vv_ds.GetGeoTransform()
        cells.append((f"C{k}",
                      crop_panel(window(vv_ds.GetRasterBand(1), gt, x, y, a.size), "VV", a.zoom, a.cell),
                      crop_panel(window(vh_ds.GetRasterBand(1), gt, x, y, a.size), "VH", a.zoom, a.cell)))
    for i in range(0, len(cells), a.per_sheet):
        sheet(cells[i:i + a.per_sheet], a.cols).save(out / f"crops_{i // a.per_sheet + 1:02d}.png")
    print(f"{len(items)} crops on {(len(cells) + a.per_sheet - 1) // a.per_sheet} sheets in {out}; key in key.csv "
          f"(not to be opened by a labeller)")


if __name__ == "__main__":
    main()
