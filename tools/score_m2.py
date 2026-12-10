"""Score the step 9 points of M2 against the tile labels (checks/M2_labelling.md, "How the detector is scored").

Usage:
  python tools/score_m2.py --scenes 20260704 20261113 ... --points H:/temp/s1-data/m2/{scene}/targets.gpkg
         --labels checks/M2_labels/{scene}/final.csv [--labels2 checks/M2_labels2/{scene}/final.csv]
         --tiles checks/M2_labels/{scene}/tiles.csv [--tile 200] [--cell 20] [--res 10]

A label is found when a point (fields x, y of targets.gpkg, EPSG:32647) lies in the label's 200 m cell or
one of the eight around it. One point finds one label only: pairs are taken nearest first (distance from the
point to the label's anchor pixel x, y). Recall is given with a 95 % Clopper-Pearson interval:
- target only, and target plus uncertain;
- labeller 1, labeller 2, marks both made (matched one to one between labellers by the same neighbour rule,
  with the class filter applied to each first) and marks either made;
- all tiles, and split by calm (bright share <= 0.1) and bright sea tiles.
Also printed: points inside the sampled tiles, and how many of them found no label of either labeller
(target plus uncertain). That is not precision: precision is measured separately on crops.
"""
import argparse
import csv
import sys

from osgeo import ogr
from scipy.stats import beta

ogr.UseExceptions()
ROWS = "ABCDEFGHIJ"


def cp(k, n):
    if n == 0:
        return float("nan"), float("nan")
    lo = 0.0 if k == 0 else beta.ppf(0.025, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(0.975, k + 1, n - k)
    return lo, hi


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_points(path):
    ds = ogr.Open(path)  # kept referenced while the layer is read
    pts = [(float(f.GetField("x")), float(f.GetField("y"))) for f in ds.GetLayerByName("targets")]
    ds = None
    return pts


def cell_box(tile, cell, cellsize):
    """Map box (x0, x1, y0, y1) of the cell and its eight neighbours."""
    r, c = ROWS.index(cell[0]), int(cell[1:])
    x0 = float(tile["x_ul"]) + c * cellsize
    ytop = float(tile["y_ul"]) - r * cellsize
    return x0 - cellsize, x0 + 2 * cellsize, ytop - 2 * cellsize, ytop + cellsize


def neighbours(a, b):
    ra, ca = ROWS.index(a["cell"][0]), int(a["cell"][1:])
    rb, cb = ROWS.index(b["cell"][0]), int(b["cell"][1:])
    return a["tile"] == b["tile"] and max(abs(ra - rb), abs(ca - cb)) <= 1


def match_labels(A, B):
    """One-to-one matches between two label lists, nearest anchor first."""
    pairs = sorted(
        ((float(a["x"]) - float(b["x"])) ** 2 + (float(a["y"]) - float(b["y"])) ** 2, i, j)
        for i, a in enumerate(A) for j, b in enumerate(B) if neighbours(a, b)
    )
    ua, ub, out = set(), set(), []
    for _, i, j in pairs:
        if i not in ua and j not in ub:
            ua.add(i)
            ub.add(j)
            out.append((i, j))
    return out


def find(labels, points, tiles, cellsize):
    """Return the set of label indices found, one point per label, nearest first."""
    pairs = []
    for i, lab in enumerate(labels):
        x0, x1, y0, y1 = cell_box(tiles[lab["tile"]], lab["cell"], cellsize)
        for j, (px, py) in enumerate(points):
            if x0 <= px < x1 and y0 < py <= y1:
                pairs.append(((px - float(lab["x"])) ** 2 + (py - float(lab["y"])) ** 2, i, j))
    ui, uj = set(), set()
    for _, i, j in sorted(pairs):
        if i not in ui and j not in uj:
            ui.add(i)
            uj.add(j)
    return ui, uj


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenes", nargs="+", required=True)
    ap.add_argument("--points", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--labels2")
    ap.add_argument("--tiles", required=True)
    ap.add_argument("--tile", type=float, default=2000.0, help="tile size in metres")
    ap.add_argument("--cell", type=float, default=200.0, help="cell size in metres")
    args = ap.parse_args()

    # results[(classes, set name, sea)] = [found, total]
    results = {}
    in_tiles = unmatched = 0
    for s in args.scenes:
        tiles = {t["tile"]: t for t in read_csv(args.tiles.format(scene=s))}
        points = read_points(args.points.format(scene=s))
        tile_pts = [p for p in points if any(
            float(t["x_ul"]) <= p[0] < float(t["x_ul"]) + args.tile and
            float(t["y_ul"]) - args.tile < p[1] <= float(t["y_ul"]) for t in tiles.values())]
        L1 = read_csv(args.labels.format(scene=s))
        L2 = read_csv(args.labels2.format(scene=s)) if args.labels2 else None
        for classes in (("target",), ("target", "uncertain")):
            a = [r for r in L1 if r["class"] in classes]
            sets = {"labeller 1": a}
            if L2 is not None:
                b = [r for r in L2 if r["class"] in classes]
                m = match_labels(a, b)
                mb = {j for _, j in m}
                sets["labeller 2"] = b
                sets["both"] = [a[i] for i, _ in m]
                sets["either"] = a + [r for j, r in enumerate(b) if j not in mb]
            for name, labs in sets.items():
                found, used = find(labs, points, tiles, args.cell)
                if name == ("either" if L2 is not None else "labeller 1") and classes == ("target", "uncertain"):
                    in_tiles += len(tile_pts)
                    _, used_t = find(labs, tile_pts, tiles, args.cell)
                    unmatched += len(tile_pts) - len(used_t)
                for i, lab in enumerate(labs):
                    sea = "bright" if float(lab["bright_share"]) > 0.1 else "calm"
                    for key in ((classes, name, "all"), (classes, name, sea), (classes, name, s)):
                        v = results.setdefault(key, [0, 0])
                        v[0] += i in found
                        v[1] += 1

    for classes in (("target",), ("target", "uncertain")):
        print(f"== {' plus '.join(classes)}")
        names = ["labeller 1"] + (["labeller 2", "both", "either"] if args.labels2 else [])
        for name in names:
            for sea in ["all", "calm", "bright"] + args.scenes:
                k, n = results.get((classes, name, sea), [0, 0])
                lo, hi = cp(k, n)
                rate = f"{k / n:.3f}" if n else "  -  "
                print(f"  {name:10s} {sea:8s} found {k:3d} of {n:3d}  recall {rate}  95 % CI {lo:.3f} to {hi:.3f}")
    print(f"points inside the sampled tiles: {in_tiles}; on no label (target plus uncertain, "
          f"{'either labeller' if args.labels2 else 'labeller 1'}): {unmatched}")


if __name__ == "__main__":
    sys.exit(main())
