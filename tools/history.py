"""The history of processed scenes and their points, and the recurring-place flag of decisions.md D7.

Usage:
  python tools/history.py show [--history inputs/history]
  python tools/history.py image SCENE utm_sigma0_VV.tif [--history inputs/history]

The history is a folder of two CSV files, committed to the repository (decision D5, ledger L50):

  scenes.csv  one row per scene the pipeline has taken: scene id, acquisition time, pass direction (`sat:orbit_state`
              of the catalogue), relative orbit, status (`processed`, or why not), number of points, time added (UTC)
  points.csv  one row per point of step 9: scene id, x and y on the UTM grid of the box (EPSG:32647), lon and lat,
              max_z, and the peaks in VV and VH

  images.csv  one row per radar image kept (decisions.md D8, ledger L55): scene id, pixel size, the dB range of the grey
              levels, the image's extent in lon/lat (west, south, east, north), its size in bytes, time added (UTC)
  images/     the images: sigma0 VV of step 5 averaged to 80 m on Web Mercator (EPSG:3857), in dB, stretched from -25 to
              -5 dB to grey levels 1 to 255 (no data transparent), WebP quality 75, about 100 to 200 KB each
  low_points.csv  one row per point of the lower threshold (decision D13; tools/low_scene.py, step 10 of the daily run
              since 2026-12-15, ledger L100): scene id, x, y, lon, lat, length, max_z, `classic_near` (1 when a point of
              step 9 lies within 100 m) and the shape score `p_shape` (empty when the point is too near the edge)

Rows are only ever appended, so each commit adds lines and changes none. A scene already in scenes.csv is refused, and
so is a second image of a scene. SCENE of `image` is a scene id of the history or its date (YYYYMMDD).

The flag (decisions.md D7, "Rule for M4"): for a new scene, W is the newest 10 processed scenes of the history with the same pass
direction, acquired before it (scenes without points included). A point of the new scene is `recurring` when, among the
scenes of W and the new scene, those with a point within 150 m of it number at least 3 and at least half of |W| + 1,
rounded up.
"""
import argparse
import csv
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from osgeo import gdal, ogr, osr

gdal.UseExceptions()
ogr.UseExceptions()

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "inputs" / "history"
SCENE_FIELDS = ["scene", "datetime", "orbit_state", "relative_orbit", "status", "points", "added"]
POINT_FIELDS = ["scene", "x", "y", "lon", "lat", "max_z", "peak_vv_db", "peak_vh_db"]
LOW_FIELDS = ["scene", "x", "y", "lon", "lat", "length_m", "max_z", "classic_near", "p_shape"]
IMAGE_FIELDS = ["scene", "res_m", "db_low", "db_high", "west", "south", "east", "north", "bytes", "added"]
IMAGE_RES = 80.0
IMAGE_DB = (-25.0, -5.0)
IMAGE_QUALITY = 75
RADIUS = 150.0
MIN_SCENES = 3
WINDOW = 10


def scene_info(item: dict) -> dict:
    """What the history keeps about a scene, from its catalogue entry."""
    p = item["properties"]
    return {"scene": item["id"], "datetime": p["datetime"], "orbit_state": p["sat:orbit_state"],
            "relative_orbit": p["sat:relative_orbit"]}


def when(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_scenes(folder: Path = HISTORY) -> list[dict]:
    rows = _read(Path(folder) / "scenes.csv")
    for r in rows:
        r["points"] = int(r["points"]) if r["points"] else 0
    return rows


def read_points(folder: Path = HISTORY) -> list[dict]:
    rows = _read(Path(folder) / "points.csv")
    for r in rows:
        for k in POINT_FIELDS[1:]:
            r[k] = float(r[k])
    return rows


def read_targets(path: str) -> list[dict]:
    """The points of step 9 (layer `targets` of tools/points.py)."""
    ds = ogr.Open(path)
    layer = ds.GetLayerByName("targets")
    out = [{k: f[k] for k in POINT_FIELDS[1:]} for f in layer]
    del ds
    return out


def _append(path: Path, fields: list[str], rows: list[dict]) -> None:
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerows(rows)


def add(folder: Path, info: dict, points: list[dict], status: str = "processed") -> int:
    """Append a scene and its points. Refused if the scene is already in the history."""
    folder = Path(folder)
    if info["scene"] in {r["scene"] for r in read_scenes(folder)}:
        raise SystemExit(f"{info['scene']} is already in {folder / 'scenes.csv'}")
    if points:
        _append(folder / "points.csv", POINT_FIELDS, [{"scene": info["scene"], **{k: p[k] for k in POINT_FIELDS[1:]}}
                                                      for p in points])
    _append(folder / "scenes.csv", SCENE_FIELDS,
            [{**{k: info[k] for k in SCENE_FIELDS[:4]}, "status": status, "points": len(points),
              "added": datetime.now(timezone.utc).isoformat(timespec="seconds")}])
    return len(points)


def read_low(folder: Path = HISTORY) -> list[dict]:
    """The points of the lower threshold (decision D13), with their shape score; text values as in the file."""
    return _read(Path(folder) / "low_points.csv")


def add_low(folder: Path, scene: str, rows: list[dict]) -> int:
    """Append the lower-threshold points of one scene (rows of tools/low_scene.py). Refused if the file already holds
    points of that scene. A scene with no point adds nothing."""
    folder = Path(folder)
    if scene in {r["scene"] for r in read_low(folder)}:
        raise ValueError(f"{scene} already has points in {folder / 'low_points.csv'}")
    if any(r["scene"] != scene for r in rows):
        raise ValueError(f"rows of another scene given for {scene}")
    if rows:
        _append(folder / "low_points.csv", LOW_FIELDS, [{k: r[k] for k in LOW_FIELDS} for r in rows])
    return len(rows)


def read_images(folder: Path = HISTORY) -> list[dict]:
    return _read(Path(folder) / "images.csv")


def make_image(src: str, out: Path, res: float = IMAGE_RES, db: tuple = IMAGE_DB, quality: int = IMAGE_QUALITY) -> list:
    """Write the WebP image of a georeferenced sigma0 raster and return its extent (west, south, east, north) in lon/lat.
    It is made on Web Mercator, the grid a web map draws on, so the extent places it exactly."""
    ds = gdal.Warp("", src, format="MEM", dstSRS="EPSG:3857", xRes=res, yRes=res, resampleAlg="average",
                   srcNodata=np.nan, dstNodata=np.nan)
    a = ds.GetRasterBand(1).ReadAsArray()
    ok = np.isfinite(a) & (a > 0)
    lo, hi = db
    grey = np.zeros(a.shape, "uint8")
    grey[ok] = np.clip(1 + (10 * np.log10(a[ok]) - lo) / (hi - lo) * 254, 1, 255).astype("uint8")
    rgba = gdal.GetDriverByName("MEM").Create("", a.shape[1], a.shape[0], 4, gdal.GDT_Byte)  # WebP needs RGBA
    for i in (1, 2, 3):
        rgba.GetRasterBand(i).WriteArray(grey)
    rgba.GetRasterBand(4).WriteArray(np.where(ok, 255, 0).astype("uint8"))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.webp")
    gdal.GetDriverByName("WEBP").CreateCopy(str(tmp), rgba, options=[f"QUALITY={quality}"])
    for aux in out.parent.glob(tmp.name + ".aux.xml"):
        aux.unlink()
    tmp.replace(out)
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    merc, ll = osr.SpatialReference(), osr.SpatialReference()
    merc.ImportFromEPSG(3857)
    ll.ImportFromEPSG(4326)
    ll.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    t = osr.CoordinateTransformation(merc, ll)
    w, n = t.TransformPoint(x0, y0)[:2]
    e, s = t.TransformPoint(x0 + dx * a.shape[1], y0 + dy * a.shape[0])[:2]
    return [round(v, 6) for v in (w, s, e, n)]


def add_image(folder: Path, scene: str, src: str) -> dict:
    """Make the image of a scene of the history and append it to images.csv. Raises ValueError if the scene is not in
    the history or already has an image."""
    folder = Path(folder)
    if scene not in {r["scene"] for r in read_scenes(folder)}:
        raise ValueError(f"{scene} is not in {folder / 'scenes.csv'}")
    if scene in {r["scene"] for r in read_images(folder)}:
        raise ValueError(f"{scene} already has an image in {folder / 'images.csv'}")
    out = folder / "images" / f"{scene}.webp"
    w, s, e, n = make_image(src, out)
    row = {"scene": scene, "res_m": IMAGE_RES, "db_low": IMAGE_DB[0], "db_high": IMAGE_DB[1], "west": w, "south": s,
           "east": e, "north": n, "bytes": out.stat().st_size,
           "added": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _append(folder / "images.csv", IMAGE_FIELDS, [row])
    return row


def find_scene(key: str, scenes: list[dict]) -> str:
    """A scene id of the history from its id or its date (YYYYMMDD)."""
    hits = [s["scene"] for s in scenes if s["scene"] == key or f"_{key}T" in s["scene"]]
    if len(hits) != 1:
        raise SystemExit(f"{key}: {len(hits)} scenes of the history match")
    return hits[0]


def window(scenes: list[dict], info: dict) -> list[dict]:
    """W of the rule: the newest WINDOW processed scenes with the new scene's pass direction, acquired before it."""
    t = when(info["datetime"])
    same = [s for s in scenes if s["status"] == "processed" and s["orbit_state"] == info["orbit_state"]
            and s["scene"] != info["scene"] and when(s["datetime"]) < t]
    return sorted(same, key=lambda s: when(s["datetime"]))[-WINDOW:]


def flag(points: list[dict], scenes: list[dict], hist_points: list[dict], info: dict) -> tuple[list[int], int, list[str]]:
    """For each point of the new scene, the number of scenes of W and the new one with a point within RADIUS m; the
    number a place needs to be `recurring`; and the scene ids of W."""
    w = [s["scene"] for s in window(scenes, info)]
    need = max(MIN_SCENES, math.ceil((len(w) + 1) / 2))
    hist = [r for r in hist_points if r["scene"] in set(w)]
    if not hist:
        return [1] * len(points), need, w
    hx = np.array([r["x"] for r in hist])
    hy = np.array([r["y"] for r in hist])
    hs = np.array([r["scene"] for r in hist])
    counts = []
    for p in points:
        near = np.hypot(hx - p["x"], hy - p["y"]) <= RADIUS
        counts.append(len(set(hs[near].tolist())) + 1)
    return counts, need, w


def write_flag(targets: str, counts: list[int], need: int) -> int:
    """Add the fields recurring (0 or 1) and recur_scenes to the points of step 9, in the order they are read."""
    ds = ogr.Open(targets, update=1)
    layer = ds.GetLayerByName("targets")
    names = [layer.GetLayerDefn().GetFieldDefn(i).GetName() for i in range(layer.GetLayerDefn().GetFieldCount())]
    for name in ("recurring", "recur_scenes"):
        if name not in names:
            layer.CreateField(ogr.FieldDefn(name, ogr.OFTInteger))
    feats = list(layer)
    if len(feats) != len(counts):
        raise SystemExit(f"{len(feats)} points but {len(counts)} counts")
    ds.StartTransaction()
    for f, c in zip(feats, counts):
        f["recur_scenes"] = c
        f["recurring"] = int(c >= need)
        layer.SetFeature(f)
    ds.CommitTransaction()
    del ds
    return sum(c >= need for c in counts)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", choices=["show", "image"])
    ap.add_argument("scene", nargs="?", help="image: scene id or date (YYYYMMDD)")
    ap.add_argument("src", nargs="?", help="image: the georeferenced sigma0 VV of step 5 (utm_sigma0_VV.tif)")
    ap.add_argument("--history", default=str(HISTORY))
    a = ap.parse_args()
    rows = read_scenes(Path(a.history))
    if a.action == "image":
        if not (a.scene and a.src):
            ap.error("image needs SCENE and SRC")
        try:
            r = add_image(Path(a.history), find_scene(a.scene, rows), a.src)
        except ValueError as e:
            raise SystemExit(str(e))
        print(f"image {r['scene']}: {r['bytes'] / 1024:.0f} KB, extent {r['west']} {r['south']} {r['east']} {r['north']}")
        return
    imgs = {r["scene"] for r in read_images(Path(a.history))}
    for r in rows:
        print(f"  {r['scene']}  {r['orbit_state']:<10} orbit {r['relative_orbit']:>3}  {r['status']:<10} "
              f"{r['points']:>4} points{'  image' if r['scene'] in imgs else ''}")
    print(f"{len(rows)} scenes, {sum(r['points'] for r in rows)} points")


if __name__ == "__main__":
    sys.exit(main())
