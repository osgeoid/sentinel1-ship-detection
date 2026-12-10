"""Draw random sea tiles of a scene and make picture sheets for labelling by eye (M2, `checks/M2_labelling.md`).

Tiles of --tile pixels on a fixed grid over the box; a tile is eligible when at least 90 % of it is sea beyond the
coastal buffer. --n tiles are drawn at random without replacement, with the seed taken from the scene id (first 8 hex
digits of its SHA-256), so the same scene always gives the same tiles. Nothing is chosen by hand.

Every tile is drawn the same way: VV (dB -30 to 0) and VH (dB -38 to -8) side by side, enlarged --zoom times, with ticks
every 20 pixels (200 m) on the margins: columns 0 to 9 along the top, rows A to J down the side. A mark is given as
tile and cell (e.g. "T12 C7"), never as coordinates read off the picture.

    python tools/label_tiles.py utm_sigma0_VV.tif utm_sigma0_VH.tif distance.tif --scene-id <id> --out labels/

Writes `tiles.csv` (tile, grid row and column, upper-left corner in map coordinates, share of sea, share of bright sea)
and `sheet_NN.png`. With --repeat K it also draws K of the tiles again, at random, as `repeat.png` numbered R1..RK,
for the repeat test; their numbers are in `repeat.csv`. With --tiles it draws only the tiles given (grid row,col pairs),
for tests. Needs GDAL, numpy, scipy and Pillow.
"""
import argparse
import csv
import hashlib
from pathlib import Path

import numpy as np
from osgeo import gdal
from PIL import Image, ImageDraw

from check_cfar import bright_sea

gdal.UseExceptions()
STRETCH = {"VV": (-30.0, 0.0), "VH": (-38.0, -8.0)}
TICK = 20  # pixels, 200 m on the 10 m grid
MARGIN = 14


def seed_of(scene_id: str) -> int:
    return int(hashlib.sha256(scene_id.encode()).hexdigest()[:8], 16)


def db(x: np.ndarray) -> np.ndarray:
    return 10 * np.log10(np.maximum(x, 1e-6))


def panel(x: np.ndarray, pol: str, zoom: int) -> Image.Image:
    lo, hi = STRETCH[pol]
    g = np.clip((db(x) - lo) / (hi - lo) * 255, 0, 255).astype("u1")
    im = Image.fromarray(g).resize((g.shape[1] * zoom, g.shape[0] * zoom), Image.NEAREST).convert("RGB")
    out = Image.new("RGB", (im.width + MARGIN, im.height + MARGIN), (255, 255, 255))
    out.paste(im, (MARGIN, MARGIN))
    d = ImageDraw.Draw(out)
    n = g.shape[0] // TICK
    for k in range(n + 1):
        p = MARGIN + k * TICK * zoom
        d.line([(p, MARGIN - 4), (p, MARGIN - 1)], fill=(200, 0, 0))
        d.line([(MARGIN - 4, p), (MARGIN - 1, p)], fill=(200, 0, 0))
        if k < n:
            c = MARGIN + (k + 0.5) * TICK * zoom
            d.text((c - 3, 1), str(k), fill=(0, 0, 0))
            d.text((2, c - 6), "ABCDEFGHIJKLMNOPQRST"[k], fill=(0, 0, 0))
    return out


def sheet(cells: list[tuple[str, Image.Image, Image.Image]], cols: int) -> Image.Image:
    w = cells[0][1].width + cells[0][2].width + 6
    h = cells[0][1].height + 18
    rows = (len(cells) + cols - 1) // cols
    out = Image.new("RGB", (cols * w + (cols - 1) * 12, rows * h + (rows - 1) * 12), (255, 255, 255))
    d = ImageDraw.Draw(out)
    for k, (name, a, b) in enumerate(cells):
        x0, y0 = (k % cols) * (w + 12), (k // cols) * (h + 12)
        d.rectangle([x0, y0, x0 + 60, y0 + 14], fill=(255, 220, 0))
        d.text((x0 + 3, y0 + 1), f"{name}  VV | VH", fill=(0, 0, 0))
        out.paste(a, (x0, y0 + 18))
        out.paste(b, (x0 + a.width + 6, y0 + 18))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("vv")
    ap.add_argument("vh")
    ap.add_argument("distance")
    ap.add_argument("--scene-id", required=True)
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--tile", type=int, default=200)
    ap.add_argument("--buffer", type=float, default=800)
    ap.add_argument("--zoom", type=int, default=2)
    ap.add_argument("--per-sheet", type=int, default=6)
    ap.add_argument("--cols", type=int, default=2)
    ap.add_argument("--repeat", type=int, default=0)
    ap.add_argument("--tiles", nargs="*", help="only these tiles, as row,col of the tile grid")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    src = gdal.Open(a.vv)
    gt = src.GetGeoTransform()
    vv = np.nan_to_num(src.ReadAsArray())
    vh = np.nan_to_num(gdal.Open(a.vh).ReadAsArray())
    sea = gdal.Open(a.distance).ReadAsArray() > a.buffer
    sea &= np.isfinite(src.ReadAsArray())
    bright = bright_sea(vv, sea, 5.0)
    T = a.tile
    nr, nc = vv.shape[0] // T, vv.shape[1] // T
    share = sea[:nr * T, :nc * T].reshape(nr, T, nc, T).mean(axis=(1, 3))
    bshare = bright[:nr * T, :nc * T].reshape(nr, T, nc, T).mean(axis=(1, 3))
    eligible = [(r, c) for r in range(nr) for c in range(nc) if share[r, c] >= 0.9]
    if a.tiles:
        chosen = [tuple(int(v) for v in s.split(",")) for s in a.tiles]
    else:
        rng = np.random.default_rng(seed_of(a.scene_id))
        chosen = [eligible[i] for i in rng.choice(len(eligible), size=min(a.n, len(eligible)), replace=False)]
    print(f"{a.scene_id}: {len(eligible)} eligible tiles of {T} px; drawn {len(chosen)} (seed {seed_of(a.scene_id)})")

    with open(out / "tiles.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tile", "grid_row", "grid_col", "x_ul", "y_ul", "sea_share", "bright_share"])
        for k, (r, c) in enumerate(chosen, 1):
            w.writerow([f"T{k}", r, c, gt[0] + c * T * gt[1], gt[3] + r * T * gt[5],
                        round(float(share[r, c]), 3), round(float(bshare[r, c]), 3)])

    def cell(name: str, r: int, c: int):
        win = np.s_[r * T:(r + 1) * T, c * T:(c + 1) * T]
        return name, panel(vv[win], "VV", a.zoom), panel(vh[win], "VH", a.zoom)

    cells = [cell(f"T{k}", r, c) for k, (r, c) in enumerate(chosen, 1)]
    for s in range(0, len(cells), a.per_sheet):
        name = out / f"sheet_{s // a.per_sheet + 1:02d}.png"
        sheet(cells[s:s + a.per_sheet], a.cols).save(name)
    print(f"sheets: {(len(cells) + a.per_sheet - 1) // a.per_sheet} in {out}")
    if a.repeat:
        rng = np.random.default_rng(seed_of(a.scene_id) + 1)
        pick = rng.choice(len(chosen), size=min(a.repeat, len(chosen)), replace=False)
        with open(out / "repeat.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["repeat", "tile"])
            for j, i in enumerate(pick, 1):
                w.writerow([f"R{j}", f"T{i + 1}"])
        rep = [cell(f"R{j}", *chosen[i]) for j, i in enumerate(pick, 1)]
        for s in range(0, len(rep), a.per_sheet):
            sheet(rep[s:s + a.per_sheet], a.cols).save(out / f"repeat_{s // a.per_sheet + 1:02d}.png")
        print(f"repeat sheets for {len(rep)} tiles; key in repeat.csv (not to be opened by the labeller)")


if __name__ == "__main__":
    main()
