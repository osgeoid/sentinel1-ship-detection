"""The lower threshold (decisions.md D13, tutorial Chapter 5): the classic score of step 8, with a lower threshold.

Objects are grown as `points.objects` grows them, from seed pixels with z above --z (default 25) down to z = 10, and
joined within 100 m; objects longer than 600 m are dropped. Azimuth ambiguities ("ghosts") are dropped by the rule of
step 9 (`ambiguity.ghosts`: a point at least 20 dB brighter in VV and VH at the expected offset along the flight
direction, within 10 %, and within 300 m across it), applied to the objects of the lower threshold. Without this a ghost
that step 9 removed from the classic points comes back here as a new point (audit of 2026-12-10, ledger L97). This replaced the random forest of Chapter 5, which on the
labelled tiles did no better than the score alone at the same number of points (ledger L89).

    python tools/low_detect.py --scene-dir H:/temp/s1-data/m2/{scene} --scenes 20260704 ... --table low.csv \
        --annotation H:/temp/s1-data/m2/{zip}.zip

--annotation is the scene as `calibrate.py` reads it (zip, SAFE folder or S3), for the radar geometry of the ghost
rule. The zip of another scene of the same relative orbit gives the same expected offsets to within 0.03 % (302 ghosts
of the backfill logs, ledger L97), against the 10 % the rule allows. Without --annotation ghosts are kept, with a warning.

Each scene folder holds what steps 8 and 9 leave (score.tif, utm_sigma0_VV/VH.tif, targets.gpkg). Writes one CSV of
the points of all scenes: scene, the fields of step 9, and `classic_near` (1 when a point of the classic detector,
`targets.gpkg`, lies within --near metres).

In the daily run since 2026-12-15, through tools/low_scene.py (step 10 of tools/run.py, ledger L100).
"""
import argparse
import csv
from pathlib import Path

import numpy as np
from osgeo import gdal, ogr

import ambiguity
import ml_candidates
import points

gdal.UseExceptions()
ogr.UseExceptions()
Z_KEEP = 25.0     # chosen on the labelled tiles of Chapter 5 (ledger L89): the lowest whose cost stays under the forest's
KEEP = ["id", "pixels", "x", "y", "length_m", "width_m", "axis_deg", "peak_vv_db", "peak_vh_db", "max_z"]


def classic_xy(folder: Path) -> np.ndarray:
    ds = ogr.Open(str(folder / "targets.gpkg"))
    xy = np.array([[f.GetField("x"), f.GetField("y")] for f in ds.GetLayerByName("targets")], dtype=float)
    ds = None
    return xy.reshape(-1, 2)


def detect_scene(folder: Path, z_keep=Z_KEEP, max_len=600.0, near=100.0, geom=None, ghost_db=20.0,
                 report: dict | None = None) -> list[dict]:
    """The points of one scene folder. geom: `ambiguity.Geometry` of the scene (or of a scene of the same relative
    orbit); with it, azimuth ambiguities are dropped as in step 9. report, when given, receives the number of ghosts."""
    def arr(name):
        return np.nan_to_num(gdal.Open(str(folder / name)).ReadAsArray().astype("f4"))
    ds = gdal.Open(str(folder / "score.tif"))
    z, gt = ds.ReadAsArray(), ds.GetGeoTransform()
    lab, _ = ml_candidates.candidates(z, z_cand=z_keep)
    cl = classic_xy(folder)
    rows = points.measure(lab, z, arr("utm_sigma0_VV.tif"), arr("utm_sigma0_VH.tif"), gt)
    found = ambiguity.ghosts(rows, geom, ghost_db) if geom is not None else {}
    if report is not None:
        report["ghosts"] = sum(1 for r in rows if r["id"] in found and r["length_m"] <= max_len)
    out = []
    for r in rows:
        if r["length_m"] > max_len or r["id"] in found:
            continue
        d = np.hypot(cl[:, 0] - r["x"], cl[:, 1] - r["y"]).min() if len(cl) else np.inf
        out.append({**{k: r[k] for k in KEEP}, "classic_near": int(d <= near)})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scene-dir", required=True, help="scene folder, with {scene}")
    ap.add_argument("--scenes", nargs="+", required=True)
    ap.add_argument("--z", type=float, default=Z_KEEP)
    ap.add_argument("--near", type=float, default=100.0)
    ap.add_argument("--table", required=True, help="CSV of every point of every scene")
    ap.add_argument("--annotation", help="the scene for the ghost rule (zip, SAFE or S3 path), with {scene}")
    a = ap.parse_args()
    if not a.annotation:
        print("warning: no --annotation, azimuth ambiguities are kept")
    table = []
    for scene in a.scenes:
        folder = Path(a.scene_dir.format(scene=scene))
        geom = None
        if a.annotation:
            wkt = gdal.Open(str(folder / "score.tif")).GetProjection()
            geom = ambiguity.Geometry(a.annotation.format(scene=scene), "vv", wkt)
        rep = {}
        pts = detect_scene(folder, a.z, near=a.near, geom=geom, report=rep)
        new = sum(not r["classic_near"] for r in pts)
        print(f"{scene}: {len(pts)} points, {len(pts) - new} within {a.near:g} m of a classic point, {new} new"
              + (f", {rep['ghosts']} ghosts dropped" if geom is not None else ""))
        table += [{"scene": scene, **r} for r in pts]
    with open(a.table, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)
    print(f"{len(table)} points in {a.table}")


if __name__ == "__main__":
    main()
