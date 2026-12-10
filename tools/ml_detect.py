"""The machine learning detector (decisions.md D10, tutorial Chapter 5): candidates of the step 8 score above z = 10,
13 measurements each (`ml_candidates.py`), a random forest trained on `inputs/ml/training.csv`, points kept at
p >= 0.5 and at most 600 m long.

    python tools/ml_detect.py --scene-dir H:/temp/s1-data/m2/{scene} --scenes 20260704 ... [--exclude-own]
        [--train inputs/ml/training.csv] [--out H:/temp/s1-data/m2/{scene}]

Each scene folder holds what step 8 and 9 leave (score.tif, utm_sigma0[n]_VV/VH.tif, distance.tif, targets.gpkg).
With --exclude-own the forest of each scene is trained without that scene's rows (leave one scene out), so a scene
whose labels are in the table is not judged by a forest that has seen them. Writes, per scene:

- `ml_targets.gpkg`: every point, layer `targets`, the fields of step 9 plus `p_target` and `classic_near` (1 when a
  point of the classic detector, `targets.gpkg`, lies within --near metres);
- `ml_new.gpkg`: the points with `classic_near` 0, the ones the classic detector does not have.

With --table, also one CSV of the points of all scenes (scene, the fields above), for checks that need no rasters.

Not part of the scheduled run during milestone M4.
"""
import argparse
import csv
import re
from pathlib import Path

import numpy as np
from osgeo import ogr
from sklearn.ensemble import RandomForestClassifier

import ml_candidates
import points

ogr.UseExceptions()
KEEP = ["id", "pixels", "x", "y", "length_m", "width_m", "axis_deg", "peak_vv_db", "peak_vh_db", "max_z"]


def forest() -> RandomForestClassifier:
    """The forest of Chapter 5, settings fixed before testing (ledger L75)."""
    return RandomForestClassifier(n_estimators=500, min_samples_leaf=2, class_weight="balanced", random_state=0)


def read_table(path: Path):
    with open(path, encoding="utf-8") as f:
        t = list(csv.DictReader(f))
    X = np.array([[float(r[k]) for k in ml_candidates.FEATURES] for r in t])
    return X, np.array([int(r["label"]) for r in t]), np.array([r["scene"] for r in t])


def classic_xy(folder: Path) -> np.ndarray:
    ds = ogr.Open(str(folder / "targets.gpkg"))
    xy = np.array([[f.GetField("x"), f.GetField("y")] for f in ds.GetLayerByName("targets")], dtype=float)
    ds = None
    return xy.reshape(-1, 2)


def detect_scene(folder: Path, model, p_keep=0.5, max_len=600.0, near=100.0) -> tuple[list[dict], dict]:
    s = ml_candidates.read_scene(folder)
    lab, n = ml_candidates.candidates(s["z"], z_cand=10)
    rows = ml_candidates.features(lab, s["z"], s["vv_n"], s["vh_n"], s["vv"], s["vh"], s["distance"], s["gt"])
    p = model.predict_proba(np.array([[r[k] for k in ml_candidates.FEATURES] for r in rows]))[:, 1]
    cl = classic_xy(folder)
    out = []
    for r, pr in zip(rows, p):
        if pr < p_keep or r["length_m"] > max_len:
            continue
        d = np.hypot(cl[:, 0] - r["x"], cl[:, 1] - r["y"]).min() if len(cl) else np.inf
        out.append({**{k: r[k] for k in KEEP}, "p_target": round(float(pr), 3), "classic_near": int(d <= near)})
    return out, {"candidates": n, "classic": len(cl), "wkt": s["wkt"]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scene-dir", required=True, help="scene folder, with {scene}")
    ap.add_argument("--scenes", nargs="+", required=True)
    ap.add_argument("--train", default=str(Path(__file__).resolve().parents[1] / "inputs" / "ml" / "training.csv"))
    ap.add_argument("--exclude-own", action="store_true")
    ap.add_argument("--out", help="output folder, with {scene}; default the scene folder")
    ap.add_argument("--near", type=float, default=100.0)
    ap.add_argument("--table", help="CSV of every point of every scene")
    a = ap.parse_args()
    X, y, sc = read_table(Path(a.train))
    shared = None if a.exclude_own else forest().fit(X, y)
    table = []
    for scene in a.scenes:
        folder = Path(a.scene_dir.format(scene=scene))
        out = Path((a.out or a.scene_dir).format(scene=scene))
        out.mkdir(parents=True, exist_ok=True)
        # A scene of the table named another way (a product id for a table date) would not be left out: stop instead
        # (final audit A18).
        date = re.search(r"_(\d{8})T", scene)
        if a.exclude_own and date and date.group(1) in set(sc) and scene not in set(sc):
            raise SystemExit(f"{scene} is in the training table as {date.group(1)}: name it so for --exclude-own")
        trained_on = sorted(set(sc) - {scene}) if a.exclude_own else sorted(set(sc))
        model = shared or forest().fit(X[sc != scene], y[sc != scene])
        pts, info = detect_scene(folder, model, near=a.near)
        meta = {"METHOD": "machine learning", "Z_CAND": "10", "P_KEEP": "0.5", "TRAINED_ON": " ".join(trained_on)}
        new = [r for r in pts if not r["classic_near"]]
        points.write_gpkg(str(out / "ml_targets.gpkg"), pts, info["wkt"], meta)
        points.write_gpkg(str(out / "ml_new.gpkg"), new, info["wkt"], meta)
        table += [{"scene": scene, **r} for r in pts]
        print(f"{scene}: {info['candidates']:,} candidates, {len(pts)} points, {len(pts) - len(new)} within "
              f"{a.near:g} m of one of the {info['classic']} classic points, {len(new)} new")
    if a.table:
        with open(a.table, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(table[0]))
            w.writeheader()
            w.writerows(table)
        print(f"{len(table)} points in {a.table}")


if __name__ == "__main__":
    main()
