"""Search the CDSE catalogue for Sentinel-1 IW GRDH scenes over one area, and count them.

This is step 1 of the pipeline ("is there a new scene?") and the measurement for decision D1 of PLAN.md.
Searching needs no account (claims S7). Standard library only, so it runs on a fresh runner without installing anything.

Examples:
    python tools/search_scenes.py natuna --start 2026-06-30 --end 2026-12-08
    python tools/search_scenes.py malacca --start 2026-06-30 --end 2026-12-08 --csv temp/malacca.csv
    python tools/search_scenes.py --point 106.8 -6.0 --start 2026-11-01

An area is a point. A scene counts when its footprint covers the point. One pass of the satellite can give two scenes
that both touch the point (neighbouring slices of the same orbit); the summary counts passes, not scenes, by grouping
on the absolute orbit number.
"""
import argparse
import csv
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone

STAC = "https://stac.dataspace.copernicus.eu/v1/search"
COLLECTION = "sentinel-1-grd"

# Points from the first count of 2026-12-08 (claims S6). Longitude, latitude.
AREAS = {
    "natuna": (107.5, 4.0),
    "malacca": (100.8, 2.8),
    "jakarta": (106.8, -6.0),
}

# The sea box of the tutorial: west, south, east, north in degrees (ledger L10, tools/choose_box.py).
BOX = (100.25, 2.35, 101.15, 3.00)


def post(body: dict, tries: int = 4) -> dict:
    """POST one search request; wait and try again on a network error or a server error."""
    data = json.dumps(body).encode()
    for n in range(tries):
        req = urllib.request.Request(STAC, data=data, headers={"Content-Type": "application/json",
                                                               "Accept": "application/geo+json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise SystemExit(f"search refused: HTTP {e.code} {e.read()[:300]!r}")
            if n == tries - 1:
                raise SystemExit(f"search failed after {tries} tries: {e}")
            time.sleep(5 * (n + 1))


def search(lon: float, lat: float, start: str, end: str) -> list[dict]:
    """All IW GRDH scenes whose footprint covers the point, oldest first."""
    body = {
        "collections": [COLLECTION],
        "intersects": {"type": "Point", "coordinates": [lon, lat]},
        "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z",
        "limit": 100,
        "filter-lang": "cql2-json",
        "filter": {"op": "and", "args": [
            {"op": "=", "args": [{"property": "sar:instrument_mode"}, "IW"]},
            {"op": "=", "args": [{"property": "product:type"}, "IW_GRDH_1S"]},
        ]},
        "sortby": [{"field": "properties.datetime", "direction": "asc"}],
    }
    items = []
    while body:
        page = post(body)
        items += page["features"]
        nxt = [link for link in page.get("links", []) if link["rel"] == "next"]
        body = nxt[0].get("body") if nxt else None
    return items


def row(item: dict) -> dict:
    p = item["properties"]
    return {
        "id": item["id"],
        "datetime": p["datetime"],
        "platform": p.get("platform"),
        "orbit_state": p.get("sat:orbit_state"),
        "relative_orbit": p.get("sat:relative_orbit"),
        "absolute_orbit": p.get("sat:absolute_orbit"),
        "polarizations": "+".join(p.get("sar:polarizations", [])),
        "size_mb": round(p.get("_private", {}).get("product_size", 0) / 1e6, 1),
        "cog": item["id"].endswith("_COG"),
        "timeliness": p.get("product:timeliness_category"),
        "bbox": " ".join(f"{v:.2f}" for v in footprint(item)),
    }


def footprint(item: dict) -> tuple[float, float, float, float]:
    """West, south, east, north of the scene's outline."""
    ring = item["geometry"]["coordinates"][0]
    xs, ys = [c[0] for c in ring], [c[1] for c in ring]
    return min(xs), min(ys), max(xs), max(ys)


FIELDS = ["id", "datetime", "platform", "orbit_state", "relative_orbit", "absolute_orbit", "polarizations", "size_mb",
          "cog", "timeliness", "bbox"]


def when(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def summary(rows: list[dict], name: str, start: str, end: str) -> None:
    print(f"\n{name}: {start} to {end}, IW GRDH scenes covering the point")
    print(f"  scenes: {len(rows)}")
    if not rows:
        return
    passes = {}
    for r in rows:
        passes.setdefault((r["platform"], r["absolute_orbit"]), r)
    p = sorted(passes.values(), key=lambda r: r["datetime"])
    print(f"  passes (one per absolute orbit): {len(p)}")
    print("  by platform:     " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(r["platform"] for r in p).items())))
    print("  by orbit state:  " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(r["orbit_state"] for r in p).items())))
    print("  by relative orbit: " + ", ".join(f"{k} ({s}) {v}" for (k, s), v in
                                             sorted(Counter((r["relative_orbit"], r["orbit_state"]) for r in p).items())))
    for (orbit, state) in sorted({(r["relative_orbit"], r["orbit_state"]) for r in p}):
        last = [r for r in p if r["relative_orbit"] == orbit][-1]
        print(f"  outline of orbit {orbit} ({state}), newest pass, west south east north: {last['bbox']}")
    print("  polarizations:   " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(r["polarizations"] for r in p).items())))
    print("  COG product:     " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(str(r["cog"]) for r in rows).items())))
    sizes = [r["size_mb"] for r in rows if r["size_mb"]]
    if sizes:
        print(f"  size per scene:  {min(sizes):.0f} to {max(sizes):.0f} MB, median {statistics.median(sizes):.0f} MB")
    if len(p) > 1:
        gaps = [(when(b["datetime"]) - when(a["datetime"])).total_seconds() / 86400 for a, b in zip(p, p[1:])]
        print(f"  days between passes: mean {statistics.mean(gaps):.1f}, median {statistics.median(gaps):.1f}, "
              f"min {min(gaps):.1f}, max {max(gaps):.1f}")
        last = (datetime.now(timezone.utc) - when(p[-1]["datetime"])).total_seconds() / 86400
        print(f"  first pass {p[0]['datetime'][:16]}, last pass {p[-1]['datetime'][:16]} ({last:.1f} days before this run)")
    months = Counter((r["datetime"][:7], r["platform"]) for r in p)
    print("  passes per month: " + "; ".join(f"{m} {pl} {n}" for (m, pl), n in sorted(months.items())))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("area", nargs="?", choices=sorted(AREAS), help="a named point")
    ap.add_argument("--point", nargs=2, type=float, metavar=("LON", "LAT"), help="any point instead of a named one")
    ap.add_argument("--start", required=True, help="first day, YYYY-MM-DD (UTC)")
    ap.add_argument("--end", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"), help="last day, default today")
    ap.add_argument("--csv", help="write one row per scene to this file")
    a = ap.parse_args()
    if bool(a.area) == bool(a.point):
        ap.error("give either an area name or --point, not both")
    lon, lat = a.point if a.point else AREAS[a.area]
    name = a.area or f"point {lon} {lat}"
    rows = [row(i) for i in search(lon, lat, a.start, a.end)]
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
    summary(rows, f"{name} (lon {lon}, lat {lat})", a.start, a.end)


if __name__ == "__main__":
    sys.exit(main())
