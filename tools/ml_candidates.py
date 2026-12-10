"""Candidates and their features for the machine learning detector (decision D10, Chapter 5).

The classic detector keeps objects whose CFAR score z (step 8) reaches 80. The machine learning detector starts lower:
every object with z above --z-cand (default 10) is a candidate, grouped as in step 9 (`points.objects`: pixels above
z-low holding a pixel above z-cand, joined within 100 m). Each candidate is described by a few measurements:

    log10_max_z     the best score of the object
    pixels, length_m, width_m          its size (`points.measure`)
    peak_vv_db, peak_vh_db, mean_vv_db, mean_vh_db   brightness, noise removed (`points.measure`)
    sea_vv_db, sea_vh_db               median sigma0 of the sea in a ring around it (61 by 61 pixels without the middle
                                       31 by 31, sea beyond the buffer only), noise kept
    contrast_vv_db, contrast_vh_db     brightest pixel of the object, noise kept, minus that median
    distance_km                        distance from land at its centre, 10 at most

With --build it writes the training table from the scene folders of milestone M2 and their labels (checks/): a
candidate inside a labelled tile is 1 when it lies in the cell, or a neighbouring cell, of a `target` mark of either
labeller, 0 when it lies near no mark at all, and is left out when it lies near `uncertain` marks only. A classic point
outside the tiles takes the label of its crop (checks/M2_crops): 1 when both labellers called it `target`, 0 when
either called it `nothing`, left out otherwise.

    python tools/ml_candidates.py --build --m2 H:/temp/s1-data/m2 --out inputs/ml/training.csv

Needs GDAL, numpy and scipy. Every scene folder needs score.tif, distance.tif and the four warped images of step 5.
"""
import argparse
import csv
import sys
from pathlib import Path

import numpy as np
from osgeo import gdal
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import points    # noqa: E402
import score_m2  # noqa: E402

gdal.UseExceptions()
ROOT = Path(__file__).resolve().parents[1]
FEATURES = ["log10_max_z", "pixels", "length_m", "width_m", "peak_vv_db", "peak_vh_db", "mean_vv_db", "mean_vh_db",
            "sea_vv_db", "sea_vh_db", "contrast_vv_db", "contrast_vh_db", "distance_km"]
SCENES = ["20260704", "20261113", "20261119", "20261125", "20261201"]


def candidates(z: np.ndarray, z_cand: float = 10, z_low: float = 10, join_px: float = 10) -> tuple[np.ndarray, int]:
    """Objects seeded by pixels with z above z_cand, as `points.objects` makes them."""
    seeds = np.nan_to_num(z, nan=-np.inf) > z_cand
    return points.objects(seeds, z, min(z_low, z_cand), join_px)


def features(lab: np.ndarray, z: np.ndarray, vv_n: np.ndarray, vh_n: np.ndarray, vv: np.ndarray, vh: np.ndarray,
             distance: np.ndarray, gt: tuple, buffer: float = 800, outer: int = 61, guard: int = 31) -> list[dict]:
    """One row of measurements per candidate. vv_n, vh_n with the noise kept; vv, vh with it removed."""
    rows = points.measure(lab, z, vv, vh, gt)
    ids = np.array([r["id"] for r in rows])
    if len(ids) == 0:
        return rows
    top_vv = ndimage.maximum(vv_n, lab, ids)
    top_vh = ndimage.maximum(vh_n, lab, ids)
    sea = distance > buffer
    h, g = outer // 2, guard // 2
    H, W = z.shape
    for r, tv, th in zip(rows, top_vv, top_vh):
        row = int((gt[3] - r["y"]) / -gt[5])           # the pixel holding the centre
        col = int((r["x"] - gt[0]) / gt[1])
        r0, r1, c0, c1 = max(row - h, 0), min(row + h + 1, H), max(col - h, 0), min(col + h + 1, W)
        ring = sea[r0:r1, c0:c1].copy()
        ring[max(row - g - r0, 0):row + g + 1 - r0, max(col - g - c0, 0):col + g + 1 - c0] = False
        sv = np.median(vv_n[r0:r1, c0:c1][ring]) if ring.any() else np.nan
        sh = np.median(vh_n[r0:r1, c0:c1][ring]) if ring.any() else np.nan
        r["log10_max_z"] = round(float(np.log10(max(r["max_z"], 1e-3))), 4)
        r["sea_vv_db"], r["sea_vh_db"] = round(points.db(sv), 2), round(points.db(sh), 2)
        r["contrast_vv_db"] = round(points.db(tv) - r["sea_vv_db"], 2)
        r["contrast_vh_db"] = round(points.db(th) - r["sea_vh_db"], 2)
        r["distance_km"] = round(min(float(distance[min(row, H - 1), min(col, W - 1)]), 10000) / 1000, 3)
    return rows


def read_scene(folder: Path) -> dict:
    """The arrays of one scene folder of the daily run (or of M2)."""
    def arr(name):
        return np.nan_to_num(gdal.Open(str(folder / name)).ReadAsArray().astype("f4"))
    ds = gdal.Open(str(folder / "score.tif"))
    return {"z": ds.ReadAsArray(), "gt": ds.GetGeoTransform(), "wkt": ds.GetProjection(),
            "vv_n": arr("utm_sigma0n_VV.tif"), "vh_n": arr("utm_sigma0n_VH.tif"),
            "vv": arr("utm_sigma0_VV.tif"), "vh": arr("utm_sigma0_VH.tif"),
            "distance": gdal.Open(str(folder / "distance.tif")).ReadAsArray()}


def in_box(x: float, y: float, box: tuple) -> bool:
    x0, x1, y0, y1 = box
    return x0 <= x < x1 and y0 < y <= y1


def label_scene(scene: str, rows: list[dict], lab: np.ndarray, gt: tuple, checks: Path) -> list[dict]:
    """Labels for the candidates of one M2 scene: tiles first, then crops of classic points outside the tiles."""
    tiles = {t["tile"]: t for t in score_m2.read_csv(checks / "M2_labels" / scene / "tiles.csv")}
    marks = []
    for who in ("M2_labels", "M2_labels2"):
        marks += score_m2.read_csv(checks / who / scene / "final.csv")
    boxes = [(m["class"], score_m2.cell_box(tiles[m["tile"]], m["cell"], 200)) for m in marks]

    def tile_of(x, y):
        for t in tiles.values():
            if float(t["x_ul"]) <= x < float(t["x_ul"]) + 2000 and float(t["y_ul"]) - 2000 < y <= float(t["y_ul"]):
                return t["tile"]
        return None

    out, by_id = [], {r["id"]: r for r in rows}
    for r in rows:
        t = tile_of(r["x"], r["y"])
        if t is None:
            continue
        near = {c for c, b in boxes if in_box(r["x"], r["y"], b)}
        y = 1 if "target" in near else (0 if not near else None)
        if y is not None:
            out.append({**r, "scene": scene, "source": "tile", "tile": t, "label": y})

    key = [k for k in score_m2.read_csv(checks / "M2_crops" / "key.csv") if k["scene"] == scene and k["kind"] == "point"]
    marks_c = [{m["crop"]: m["class"] for m in score_m2.read_csv(checks / "M2_crops" / f"marks_{who}.csv")}
               for who in ("labeller2", "standin")]
    used = {r["id"] for r in out}
    for k in key:
        x, y = float(k["x"]), float(k["y"])
        if tile_of(x, y) is not None:
            continue
        row = int((gt[3] - y) / -gt[5])
        col = int((x - gt[0]) / gt[1])
        cid = int(lab[row, col])
        if cid == 0:   # the point's own pixel is not in an object: nearest candidate within 100 m
            d = [((r["x"] - x) ** 2 + (r["y"] - y) ** 2, r["id"]) for r in rows]
            dmin, cid = min(d)
            if dmin > 100 ** 2:
                continue
        classes = [m[k["crop"]] for m in marks_c]
        y_ = 1 if all(c == "target" for c in classes) else (0 if "nothing" in classes else None)
        if y_ is None or cid in used:
            continue
        used.add(cid)
        out.append({**by_id[cid], "scene": scene, "source": "crop", "tile": k["crop"], "label": y_})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", action="store_true", help="write the training table from the M2 scenes")
    ap.add_argument("--m2", default="H:/temp/s1-data/m2", help="folder with one folder per M2 scene (YYYYMMDD)")
    ap.add_argument("--checks", default=str(ROOT / "checks"))
    ap.add_argument("--z-cand", type=float, default=10)
    ap.add_argument("--out", default=str(ROOT / "inputs" / "ml" / "training.csv"))
    a = ap.parse_args()
    if not a.build:
        ap.error("nothing to do: use --build")
    table = []
    for scene in SCENES:
        s = read_scene(Path(a.m2) / scene)
        lab, n = candidates(s["z"], a.z_cand)
        rows = features(lab, s["z"], s["vv_n"], s["vh_n"], s["vv"], s["vh"], s["distance"], s["gt"])
        labelled = label_scene(scene, rows, lab, s["gt"], Path(a.checks))
        k = {(src, y): sum(1 for r in labelled if r["source"] == src and r["label"] == y)
             for src in ("tile", "crop") for y in (0, 1)}
        print(f"{scene}: {n} candidates (z > {a.z_cand:g}); labelled: tiles {k[('tile', 1)]} target, "
              f"{k[('tile', 0)]} nothing; crops {k[('crop', 1)]} target, {k[('crop', 0)]} nothing", flush=True)
        table += labelled
    cols = ["scene", "source", "tile", "id", "x", "y", "label", "max_z"] + FEATURES
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in table:
            w.writerow({**r, "x": round(r["x"], 1), "y": round(r["y"], 1)})
    print(f"written: {a.out}, {len(table)} rows, {sum(r['label'] for r in table)} labelled target")


if __name__ == "__main__":
    main()
