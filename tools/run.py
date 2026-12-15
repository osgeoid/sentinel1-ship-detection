"""One run of the pipeline: search for new scenes, read each one's sea box over S3, and write its ship points (steps 1
to 9), with the recurring-place flag, and the points of the lower threshold with their shape score (step 10).

Usage:
  python tools/run.py --work <folder> [--id <scene id>] [--days 40] [--max-scenes 3] [--history inputs/history]
                      [--add-to-history] [--low-only] [--reuse] [--dry-run]

Step 1 searches the CDSE catalogue for scenes over the Malacca point in the last --days days (no account needed). Without
--id, the scenes to process are all those newer than the newest scene in the history, oldest first, at most
--max-scenes; none means there is nothing new, and the run stops with exit code 0. With --id, only that scene. A scene
whose outline does not hold the whole sea box is not processed; with --add-to-history it is written to the history as
such, so it is not taken again. If a scene fails, the run stops with exit code 1 and the scenes after it wait for the
next run, so none is skipped.

Each scene is processed in its own folder <work>/<scene id>/, by the steps frozen for M2 (`checks/M2_frozen.json`; the
run stops if `tools/check_frozen.py` does not say so):
  2-4  calibrate the sea box of VV and VH over S3 (`/vsis3/`, keys CDSE_S3_ACCESS_KEY and CDSE_S3_SECRET_KEY from the
       environment or .env; decision D2), with the thermal noise removed and kept
  5    georeference to UTM 47N at 10 m (gdalwarp -tps)
  6    land mask from inputs/land_osm.geojson and distance from land
  7    no speckle filter
  8    detect (VV x VH, z 80)
  9    points, azimuth ghosts dropped. Step 9 reads the scene's annotation over S3 too; tools/ambiguity.py does not give
       GDAL the S3 keys itself, so they are passed, with the endpoint, in the environment of that step only (ledger L43)
  10   the lower threshold (score above 25, ghosts dropped by the rule of step 9) and the shape score of its points
       (tools/low_scene.py; decision D13, tutorial Chapter 5, sections 9 and 11; in the daily run since 2026-12-15,
       ledger L100). Needs scikit-learn. It is extra: if it fails, the run goes on and the scene has no such points
then the recurring-place flag of decisions.md D7 (rule for M4, tools/history.py), and with --add-to-history the scene and its
points are appended to the history, so the next scene of the same run already counts it, with an 80 m radar image of
the box for the map (decision D8; if the image fails, the run goes on without it), and the points of step 10 are
appended to low_points.csv.

--low-only, with --id of a scene already in the history that has no points of step 10, runs steps 2 to 10 for it and,
with --add-to-history, appends only those points: for a scene added before step 10 existed, or whose step 10 failed.
Without --add-to-history it takes any scene of the history and only leaves low.csv in the scene's folder, to compare
with the points of the history.

--reuse skips a step whose output is in the scene's folder, but only if that folder's record names the same scene and
shows the step ended with exit code 0. A step that fails has its output deleted, so a half-written file is never reused.
--dry-run stops after step 1 and prints the scenes that would be processed; it reads nothing over S3.

Records: <work>/<scene id>/run.json for each scene (time of each step, size of the work folder after each step, free
disk), and <work>/run.json for the whole run (scenes, versions of Python, GDAL, numpy, scipy and scikit-learn). An existing record is
renamed with its start time, not overwritten. No secret is written to them or printed.
"""
import argparse
import csv
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import numpy as np
import scipy
from osgeo import gdal, ogr

import history
from calibrate import CDSE_S3
from env_file import load_env
from search_scenes import AREAS, BOX, search
from read_in_place import s3_safe

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
GRID = ["-te", "638910", "259800", "739100", "331830", "-tr", "10", "10"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def folder_mb(p: Path) -> float:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1e6


def keep_old(record: Path) -> dict:
    """Rename an existing record with its start time, and return what it held."""
    if not record.exists():
        return {}
    old = json.loads(record.read_text(encoding="utf-8"))
    stamp = old.get("started", "unknown").replace(":", "").replace("+0000", "Z")
    target, n = record.with_name(f"{record.stem}-{stamp}.json"), 1
    while target.exists():  # two records started in the same second
        n += 1
        target = record.with_name(f"{record.stem}-{stamp}-{n}.json")
    record.rename(target)
    return old


class Record:
    """A run record written to disk after every change, so a run that is killed still leaves one."""

    def __init__(self, path: Path, **fields):
        self.path = path
        self.rec = {"started": now(), **fields}
        self.t0 = time.time()

    def save(self):
        self.rec["seconds_total"] = round(time.time() - self.t0, 1)
        self.path.write_text(json.dumps(self.rec, indent=1), encoding="utf-8")


class Scene(Record):
    """The steps of one scene, in its own folder."""

    def __init__(self, folder: Path, scene: str, reuse: bool):
        folder.mkdir(parents=True, exist_ok=True)
        old = keep_old(folder / "run.json")
        self.folder = folder
        self.done = set()
        if reuse and old.get("scene") == scene:
            self.done = {s["output"] for s in old.get("steps", []) if s.get("output") and s.get("exit") == 0}
            self.done |= {s["reused"] for s in old.get("steps", []) if s.get("reused")}
        super().__init__(folder / "run.json", scene=scene, steps=[])

    def step(self, name: str, cmd: list[str], output: str = None, env: dict = None):
        if output and output in self.done and (self.folder / output).exists():
            self.rec["steps"].append({"step": name, "reused": output})
            self.save()
            print(f"--- {name}: reused {output}", flush=True)
            return
        print(f"--- {name}: {' '.join(c if ' ' not in c else repr(c) for c in cmd)}", flush=True)
        s = time.time()
        r = subprocess.run(cmd, cwd=self.folder, env={**os.environ, **env} if env else None)
        took = round(time.time() - s, 1)
        if r.returncode and output and (self.folder / output).exists():
            (self.folder / output).unlink()
        self.rec["steps"].append({"step": name, "output": output, "seconds": took,
                                  "work_mb": round(folder_mb(self.folder), 1),
                                  "free_gb": round(shutil.disk_usage(self.folder).free / 1e9, 1),
                                  "exit": r.returncode})
        self.save()
        print(f"    {took} s, folder {self.rec['steps'][-1]['work_mb']} MB", flush=True)
        if r.returncode:
            raise RuntimeError(f"step '{name}' failed with exit code {r.returncode}")


def covers(item: dict) -> bool:
    """Whether the scene's outline holds the whole sea box."""
    outline = ogr.CreateGeometryFromJson(json.dumps(item["geometry"]))
    w, s, e, n = BOX
    box = ogr.CreateGeometryFromWkt(f"POLYGON(({w} {s},{e} {s},{e} {n},{w} {n},{w} {s}))")
    return outline.Contains(box)


def s3_env() -> dict:
    load_env()
    key, secret = os.environ.get("CDSE_S3_ACCESS_KEY"), os.environ.get("CDSE_S3_SECRET_KEY")
    if not key or not secret:
        raise RuntimeError("reading over S3 needs CDSE_S3_ACCESS_KEY and CDSE_S3_SECRET_KEY (see .env.example)")
    return {"AWS_ACCESS_KEY_ID": key, "AWS_SECRET_ACCESS_KEY": secret, "AWS_S3_ENDPOINT": CDSE_S3,
            "AWS_VIRTUAL_HOSTING": "FALSE", "AWS_HTTPS": "YES", "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR"}


def process(sc: Scene, item: dict, s3: dict) -> Path:
    """Steps 2 to 9 for one scene, in its folder. Returns the points file."""
    py = sys.executable
    safe = s3_safe(item)
    print(f"    S3    {safe}", flush=True)
    for pol in ("VV", "VH"):
        sc.step(f"2-4 calibrate {pol}", [py, str(TOOLS / "calibrate.py"), safe, pol, "--bbox",
                                         "--out", f"box_sigma0_{pol}.tif"], f"box_sigma0_{pol}.tif")
        sc.step(f"2-4 calibrate {pol}, noise kept", [py, str(TOOLS / "calibrate.py"), safe, pol, "--bbox", "--keep-noise",
                                                     "--out", f"box_sigma0n_{pol}.tif"], f"box_sigma0n_{pol}.tif")
    for f in ("sigma0_VV", "sigma0_VH", "sigma0n_VV", "sigma0n_VH"):
        sc.step(f"5 georeference {f}",
                ["gdalwarp", "-q", "-overwrite", "-tps", "-t_srs", "EPSG:32647", *GRID, "-r", "near",
                 "-dstnodata", "nan", "-multi", "-wo", "NUM_THREADS=ALL_CPUS", "-co", "TILED=YES",
                 "-co", "COMPRESS=ZSTD", "-co", "PREDICTOR=3", f"box_{f}.tif", f"utm_{f}.tif"], f"utm_{f}.tif")
    sc.step("6 land to UTM", ["ogr2ogr", "-overwrite", "-f", "GPKG", "land_utm.gpkg",
                              str(ROOT / "inputs" / "land_osm.geojson"), "-nln", "land", "-t_srs", "EPSG:32647"],
            "land_utm.gpkg")
    sc.step("6 land mask", ["gdal_rasterize", "-q", "-burn", "1", "-init", "0", "-a_nodata", "255", "-ot", "Byte", *GRID,
                            "-co", "TILED=YES", "-co", "COMPRESS=ZSTD", "-l", "land", "land_utm.gpkg", "land.tif"],
            "land.tif")
    proximity = "gdal_proximity" if shutil.which("gdal_proximity") else "gdal_proximity.py"
    sc.step("6 distance from land", [proximity, "-q", "land.tif", "distance.tif", "-values", "1", "-distunits", "GEO",
                                     "-maxdist", "10000", "-ot", "UInt16", "-co", "TILED=YES", "-co", "COMPRESS=ZSTD"],
            "distance.tif")
    sc.step("8 detect", [py, str(TOOLS / "detect.py"), "utm_sigma0n_VV.tif", "utm_sigma0n_VH.tif", "distance.tif",
                         "--channel", "vvvh", "--z", "80", "--out", "targets.tif", "--score-out", "score.tif"],
            "score.tif")
    gpkg = sc.folder / "targets.gpkg"
    if gpkg.exists():
        gpkg.unlink()
    sc.step("9 points", [py, str(TOOLS / "points.py"), "targets.tif", "score.tif", "utm_sigma0_VV.tif",
                         "utm_sigma0_VH.tif", "--scene", safe, "--out", "targets.gpkg"], env=s3)
    # Step 10 is extra (decision D13): if it fails, its output is deleted and the scene goes on without it.
    try:
        sc.step("10 lower threshold and shape score", [py, str(TOOLS / "low_scene.py"), "--scene", safe,
                                                      "--id", sc.rec["scene"], "--out", "low.csv"], "low.csv", env=s3)
    except RuntimeError as e:
        print(f"    WARNING: {e}; the scene goes on without the points of the lower threshold", flush=True)
    return gpkg


def read_low(sc: Scene) -> list[dict] | None:
    """The rows of step 10, or None when it did not finish."""
    f = sc.folder / "low.csv"
    if not f.exists():
        return None
    with open(f, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def sklearn_version() -> str | None:
    try:
        return version("scikit-learn")
    except PackageNotFoundError:
        return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--work", required=True, help="folder for this run (about 2.4 GB for each scene)")
    ap.add_argument("--id", help="process this scene only")
    ap.add_argument("--days", type=int, default=40, help="how far back to search, days")
    ap.add_argument("--max-scenes", type=int, default=3, help="at most this many new scenes in one run")
    ap.add_argument("--history", default=str(history.HISTORY), help="folder of scenes.csv, points.csv, images.csv and images/")
    ap.add_argument("--add-to-history", action="store_true")
    ap.add_argument("--low-only", action="store_true",
                    help="with --id of a history scene: steps 2 to 10, and only the points of step 10 (see above)")
    ap.add_argument("--reuse", action="store_true", help="skip steps whose output is in the scene folder (see above)")
    ap.add_argument("--dry-run", action="store_true", help="stop after step 1 and list the scenes to process")
    a = ap.parse_args()
    work = Path(a.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    hist_dir = Path(a.history)
    keep_old(work / "run.json")
    run = Record(work / "run.json", machine={"system": platform.platform(), "cpus": os.cpu_count(),
                                             "python": platform.python_version(), "gdal": gdal.__version__,
                                             "numpy": np.__version__, "scipy": scipy.__version__,
                                             "scikit-learn": sklearn_version()}, scenes=[])

    def stop(why: str, code: int):
        run.rec["stopped"] = why
        run.rec["exit"] = code
        run.save()
        print(why, flush=True)
        sys.exit(code)

    r = subprocess.run([sys.executable, str(TOOLS / "check_frozen.py"), str(ROOT / "checks" / "M2_frozen.json")])
    if r.returncode:
        stop("the pipeline is not the one frozen for M2: not run", 1)

    # step 1
    s = time.time()
    end = datetime.now(timezone.utc)
    items = search(*AREAS["malacca"], (end - timedelta(days=a.days)).strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"))
    items = [i for i in items if i["id"].endswith("_COG")]
    run.rec["search"] = {"seconds": round(time.time() - s, 1), "days": a.days, "scenes_found": len(items)}
    print(f"--- 1 search: {len(items)} COG scenes over the Malacca point in the last {a.days} days", flush=True)
    scenes = history.read_scenes(hist_dir)
    known = {r["scene"] for r in scenes}
    if a.id:
        todo = [i for i in items if i["id"] == a.id]
        if not todo:
            stop(f"scene {a.id} not found in the last {a.days} days", 1)
        if a.low_only:
            if a.id not in known:
                stop(f"scene {a.id} is not in the history: --low-only refused", 1)
            if a.add_to_history and a.id in {r["scene"] for r in history.read_low(hist_dir)}:
                stop(f"scene {a.id} already has points of the lower threshold: --low-only refused", 1)
        elif a.add_to_history and a.id in known:
            stop(f"scene {a.id} is already in the history: --add-to-history refused", 1)
    elif a.low_only:
        stop("--low-only needs --id", 1)
    else:
        newest = max((history.when(r["datetime"]) for r in scenes), default=None)
        todo = [i for i in items if i["id"] not in known
                and (newest is None or history.when(i["properties"]["datetime"]) > newest)]
        if not todo:
            stop("nothing new: no scene newer than the newest in the history", 0)
        if len(todo) > a.max_scenes:
            print(f"    {len(todo)} new scenes; this run takes the oldest {a.max_scenes}, the next run the rest")
            todo = todo[:a.max_scenes]
    for i in todo:
        print(f"    to process: {i['id']} ({i['properties']['sat:orbit_state']})", flush=True)
    if a.dry_run:
        run.rec["scenes"] = [{"scene": i["id"], "planned": True} for i in todo]
        stop("dry run: stopped after the search", 0)

    s3 = None
    for item in todo:
        info = history.scene_info(item)
        entry = {"scene": info["scene"], "datetime": info["datetime"], "orbit_state": info["orbit_state"]}
        run.rec["scenes"].append(entry)
        print(f"=== {info['scene']}", flush=True)
        if not covers(item):
            entry["status"] = f"outline does not hold the sea box {BOX}"
            print(f"    not processed: {entry['status']}", flush=True)
            if a.low_only:
                stop(f"{info['scene']}: no box, so no points of the lower threshold", 1)
            if a.add_to_history:
                history.add(hist_dir, info, [], status="no box")
            run.save()
            continue
        sc = Scene(work / info["scene"], info["scene"], a.reuse)
        try:
            s3 = s3 or s3_env()
            gpkg = process(sc, item, s3)
        except RuntimeError as e:
            entry["status"] = f"failed: {e}"
            stop(f"{info['scene']}: {e}; the run stops here, the next run tries this scene again", 1)
        low = read_low(sc)
        entry["low_points"] = len(low) if low is not None else "step 10 failed"
        if a.low_only:
            if low is None:
                stop(f"{info['scene']}: step 10 failed", 1)
            if a.add_to_history:
                history.add_low(hist_dir, info["scene"], low)
                entry["added_to_history"] = True
                print(f"--- history: added {len(low)} points of the lower threshold of {info['scene']}", flush=True)
            sc.rec.update(low_points=len(low), finished=now())
            sc.save()
            run.save()
            continue
        pts = history.read_targets(str(gpkg)) if gpkg.exists() else []
        entry.update(status="processed", points=len(pts))
        if pts:
            counts, need, w = history.flag(pts, history.read_scenes(hist_dir), history.read_points(hist_dir), info)
            n_rec = history.write_flag(str(gpkg), counts, need)
            entry["recurring"] = {"points": n_rec, "scenes_needed": need, "window": w}
            print(f"--- D7 flag: {n_rec} of {len(pts)} points recurring (window: {len(w)} earlier {info['orbit_state']} "
                  f"scene(s) and this one; a place needs {need})", flush=True)
        if a.add_to_history:
            history.add(hist_dir, info, pts)
            entry["added_to_history"] = True
            print(f"--- history: added {info['scene']} with {len(pts)} points", flush=True)
            # The radar image for the map (D8). It is extra: if it fails, the run goes on and the scene has no image.
            try:
                r = history.add_image(hist_dir, info["scene"], str(sc.folder / "utm_sigma0_VV.tif"))
                entry["image"] = {"bytes": r["bytes"], "res_m": r["res_m"]}
                print(f"--- history: image {r['bytes'] / 1024:.0f} KB at {r['res_m']:.0f} m", flush=True)
            except Exception as e:  # noqa: BLE001
                entry["image"] = f"not made: {e}"
                print(f"    WARNING: no image for {info['scene']}: {e}", flush=True)
            if low is not None:
                try:
                    history.add_low(hist_dir, info["scene"], low)
                    print(f"--- history: {len(low)} points of the lower threshold", flush=True)
                except ValueError as e:
                    entry["low_points"] = f"not added: {e}"
                    print(f"    WARNING: {e}", flush=True)
        sc.rec.update(points=len(pts), finished=now(), work_mb_peak=max(st.get("work_mb", 0) for st in sc.rec["steps"]))
        sc.save()
        run.save()
        print(f"done: {len(pts)} points in {gpkg}; {sc.rec['seconds_total']} s", flush=True)
    run.rec["finished"] = now()
    run.rec["exit"] = 0
    run.save()
    print(f"run done: {len(todo)} scene(s); record {run.path}", flush=True)


if __name__ == "__main__":
    main()
