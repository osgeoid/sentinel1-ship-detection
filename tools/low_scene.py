"""Step 10 of the daily run: the lower threshold (decision D13, tutorial Chapter 5, section 9) and its shape score
(section 11) for one scene, as rows of inputs/history/low_points.csv.

    python tools/low_scene.py --folder <scene folder> --scene <scene for the ghost rule> --id <scene id> --out low.csv

The folder holds what steps 8 and 9 leave (score.tif, utm_sigma0_VV.tif, utm_sigma0_VH.tif, targets.gpkg). --scene is
the scene as step 9 reads it (zip, SAFE folder or S3 path; over S3 the keys come from the environment, as in step 9),
for the radar geometry of the ghost rule. The points are those of `low_detect.detect_scene` (score above 25, ghosts
dropped, `classic_near` 1 when a point of step 9 lies within 100 m); the shape score is that of the forest trained on
the whole table of inputs/ml (`image_model.shape_forest`), the same forest that scored every history scene but the
five test scenes (ledger L92). This is what temp/low_history.py and temp/low_shape.py did offline, for one scene.

Writes the CSV with the columns of low_points.csv (scene, x, y, lon, lat, length_m, max_z, classic_near, p_shape),
with a header even when there is no point. Needs scikit-learn.
"""
import argparse
import csv
from pathlib import Path

import numpy as np
from osgeo import gdal, osr

import ambiguity
import image_model
import low_detect

gdal.UseExceptions()
osr.UseExceptions()
FIELDS = ["scene", "x", "y", "lon", "lat", "length_m", "max_z", "classic_near", "p_shape"]


def low_rows(folder: Path, scene: str, scene_id: str, forest=None) -> tuple[list[dict], int]:
    """The rows of one scene, and the number of ghosts dropped."""
    wkt = gdal.Open(str(folder / "score.tif")).GetProjection()
    rep = {}
    pts = low_detect.detect_scene(folder, geom=ambiguity.Geometry(scene, "vv", wkt), report=rep)
    utm, wgs = osr.SpatialReference(), osr.SpatialReference()
    utm.ImportFromWkt(wkt)
    wgs.ImportFromEPSG(4326)
    for s in (utm, wgs):
        s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    tr = osr.CoordinateTransformation(utm, wgs)
    rows = []
    for r in pts:
        lon, lat = tr.TransformPoint(r["x"], r["y"])[:2]
        rows.append({"scene": scene_id, "x": round(r["x"], 1), "y": round(r["y"], 1), "lon": round(lon, 6),
                     "lat": round(lat, 6), "length_m": r["length_m"], "max_z": r["max_z"],
                     "classic_near": r["classic_near"], "p_shape": ""})
    rows.sort(key=lambda r: (r["x"], r["y"]))
    if rows:
        ds = gdal.Open(str(folder / "utm_sigma0_VV.tif"))
        vv = ds.ReadAsArray().astype(np.float32)
        vh = gdal.Open(str(folder / "utm_sigma0_VH.tif")).ReadAsArray().astype(np.float32)
        p = image_model.shape_score(forest or image_model.shape_forest(), vv, vh, ds.GetGeoTransform(),
                                    [(float(r["x"]), float(r["y"]), float(r["max_z"])) for r in rows])
        for r, q in zip(rows, p):
            r["p_shape"] = "" if np.isnan(q) else f"{q:.3f}"
    return rows, rep["ghosts"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--folder", default=".", help="the scene folder (default: the current folder)")
    ap.add_argument("--scene", required=True, help="the scene for the ghost rule (zip, SAFE or S3 path)")
    ap.add_argument("--id", required=True, help="the scene id written in the rows")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows, ghosts = low_rows(Path(a.folder), a.scene, a.id)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    new = sum(r["classic_near"] == 0 for r in rows)
    print(f"{len(rows)} points with a score above {low_detect.Z_KEEP:g}, {new} with no classic point within 100 m, "
          f"{ghosts} ghosts dropped, {sum(r['p_shape'] == '' for r in rows)} without a shape score", flush=True)


if __name__ == "__main__":
    main()
