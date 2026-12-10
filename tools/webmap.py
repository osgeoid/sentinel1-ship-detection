"""Build the data of the web map (`map/`) from the history.

Usage:
  python tools/webmap.py [--history inputs/history] [--out map/data]     the data, for a preview of map/ alone
  python tools/webmap.py --site _site                                    add the map to a rendered site

The tutorial itself is rendered by Quarto (`python tools/site.py render`), which runs this script with --site after
rendering and before checking. The published site is laid out as (decisions.md D9):

  index.html          sends the reader to en/ or id/ (Quarto)
  en/, id/            the tutorial in English and Indonesian (Quarto)
  en/map/, id/map/    the map, the same page in each language (this script)
  data/               the data of the map, shared by both languages (this script)

All links are relative, so the site works under any address (a user site, a project site, another organisation).

Writes into --out (or <site>/data), rebuilt from the history each time:

  scenes.json            every scene of the history, newest last: time, pass direction, relative orbit, status, number
                         of points, number of recurring points, and the radar image if the history keeps one
  points/<scene>.geojson the points of one scene, with the recurring flag of decisions.md D7 ("Rule for M4") computed on the
                         history as it is now (the window holds only scenes acquired before the scene)
  points_low/<scene>.geojson the points only the lower threshold found (z above 25, no classic point within 100 m), from
                         `low_points.csv` of the history when it is there (decision D13; tutorial Chapters 5 and 6)
  images/<scene>.webp    the radar image of the scene kept in the history (`images.csv`, decision D8), copied as it is

The map draws an image by its four corners in lon/lat. The images are made on Web Mercator, the grid the map draws on,
so the extent kept in `images.csv` places them exactly.
"""
import argparse
import csv
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import history  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BOX = [100.25, 2.35, 101.15, 3.00]  # the sea box (lon/lat): west, south, east, north


NL = chr(10)


def assemble(site: Path) -> None:
    """Put the map pages next to the data already written to <site>/data, in a site Quarto has rendered."""
    other = {"en": "id", "id": "en"}
    html = (ROOT / "map" / "index.html").read_text(encoding="utf-8")
    for lang in ("en", "id"):
        d = site / lang / "map"
        d.mkdir(parents=True, exist_ok=True)
        for f in ("app.js", "i18n.js", "style.css"):
            shutil.copyfile(ROOT / "map" / f, d / f)
        h = html.replace('<html lang="en">', f'<html lang="{lang}">', 1)
        h = h.replace('<meta name="map-data" content="data/">', '<meta name="map-data" content="../../data/">', 1)
        h = h.replace('<meta name="other-lang" content="">', f'<meta name="other-lang" content="../../{other[lang]}/map/">' + NL
                      + f'<meta name="osgeoid:translation" content="../../{other[lang]}/map/">', 1)
        h = h.replace('<meta name="tutorial" content="">', '<meta name="tutorial" content="../">', 1)  # back to this language's tutorial
        if h.count("../../data/") != 1 or f'lang="{lang}"' not in h or 'name="tutorial" content="../"' not in h:
            raise SystemExit("map/index.html: the lang or meta lines are not as tools/webmap.py expects")
        (d / "index.html").write_text(h, encoding="utf-8")
    (site / ".nojekyll").write_text("", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--history", default=str(history.HISTORY))
    ap.add_argument("--out", default=str(ROOT / "map" / "data"))
    ap.add_argument("--site", help="build the whole site in this folder (its data goes to <site>/data)")
    a = ap.parse_args()
    hist, out = Path(a.history), Path(a.site) / "data" if a.site else Path(a.out)
    scenes = sorted(history.read_scenes(hist), key=lambda s: history.when(s["datetime"]))
    pts = history.read_points(hist)
    low_file = hist / "low_points.csv"
    low = list(csv.DictReader(open(low_file, encoding="utf-8"))) if low_file.exists() else []
    for sub in ("points", "points_ml", "points_low", "images"):
        shutil.rmtree(out / sub, ignore_errors=True)
    (out / "points").mkdir(parents=True, exist_ok=True)
    (out / "points_low").mkdir(parents=True, exist_ok=True)

    corners = {}
    for r in history.read_images(hist):
        w, s, e, n = (float(r[k]) for k in ("west", "south", "east", "north"))
        dst = out / "images" / f"{r['scene']}.webp"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(hist / "images" / f"{r['scene']}.webp", dst)
        corners[r["scene"]] = {"url": f"images/{r['scene']}.webp", "coordinates": [[w, n], [e, n], [e, s], [w, s]],
                               "res_m": float(r["res_m"]), "db": [float(r["db_low"]), float(r["db_high"])],
                               "bytes": int(r["bytes"])}

    rows = []
    for s in scenes:
        mine = [p for p in pts if p["scene"] == s["scene"]]
        counts, need, w = history.flag(mine, scenes, pts, s)
        feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(p["lon"], 6), round(p["lat"], 6)]},
                  "properties": {"id": i + 1, "max_z": round(p["max_z"], 1), "peak_vv_db": p["peak_vv_db"],
                                 "peak_vh_db": p["peak_vh_db"], "recur_scenes": c, "recurring": int(c >= need)}}
                 for i, (p, c) in enumerate(zip(mine, counts))]
        if s["status"] == "processed":
            (out / "points" / f"{s['scene']}.geojson").write_text(
                json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")), encoding="utf-8")
        low_new = None
        if any(r["scene"] == s["scene"] for r in low):
            only = [r for r in low if r["scene"] == s["scene"] and r["classic_near"] == "0"]
            lf = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [float(r["lon"]), float(r["lat"])]},
                   "properties": {"id": i + 1, "length_m": float(r["length_m"]), "max_z": float(r["max_z"]),
                                  "p_shape": float(r["p_shape"]) if r.get("p_shape") else None}}
                  for i, r in enumerate(only)]
            (out / "points_low" / f"{s['scene']}.geojson").write_text(
                json.dumps({"type": "FeatureCollection", "features": lf}, separators=(",", ":")), encoding="utf-8")
            low_new = len(only)
        rows.append({"scene": s["scene"], "datetime": s["datetime"], "orbit_state": s["orbit_state"],
                     "relative_orbit": int(s["relative_orbit"]), "status": s["status"], "points": s["points"],
                     "recurring": sum(f["properties"]["recurring"] for f in feats), "need": need, "window": len(w),
                     "image": corners.get(s["scene"]), "low_new": low_new})
    meta = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "box": BOX,
            "rule": {"radius_m": history.RADIUS, "min_scenes": history.MIN_SCENES, "window": history.WINDOW},
            "scenes": rows}
    (out / "scenes.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    if a.site:
        assemble(Path(a.site))
        out = Path(a.site)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"{len(rows)} scenes, {sum(r['points'] for r in rows)} points, {sum(r['recurring'] for r in rows)} recurring, "
          f"{sum(1 for r in rows if r['image'])} images, {sum(r['low_new'] or 0 for r in rows)} lower threshold only points; {out} holds {size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
