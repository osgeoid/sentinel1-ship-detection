"""Turn the target pixels of step 8 into one point per object, with its size and brightness (step 9).

A large ship is often hit only at its ends (ledger L25), so the target pixels are not the objects. The script uses two
thresholds on the CFAR score of step 8 (hysteresis): an object is a group of connected pixels with a score above
--z-low that holds at least one target pixel (score above the threshold of step 8). Each object is measured: its pixels,
length and width (the sides of the rectangle with the same second moments), the direction of its long axis, its brightest
and mean sigma0 in VV and VH (from the images with the thermal noise removed), and its highest score. Objects with fewer
than --min-px pixels or longer than --max-length metres are dropped.

With --scene (the zip, SAFE folder or S3 path of the scene) points that are azimuth ambiguities of a much brighter point
are dropped too (`tools/ambiguity.py`, M1 audit A3); --keep-ghosts keeps them, marked in the field `ghost_of`.

    python tools/points.py targets.tif score.tif utm_sigma0_VV.tif utm_sigma0_VH.tif --scene <zip> --out targets.gpkg

With --labels and --outlines it also compares the objects with labelled objects (`checks/`): for each labelled ship,
how many objects lie on it, and which objects lie on clutter or on nothing labelled.

Writes a GeoPackage of points in WGS 84 (layer `targets`). Needs GDAL, numpy and scipy.
"""
import argparse
import csv
from collections import Counter

import numpy as np
from osgeo import gdal, ogr, osr
from scipy import ndimage, sparse
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

gdal.UseExceptions()
ogr.UseExceptions()
osr.UseExceptions()


def objects(targets: np.ndarray, z: np.ndarray, z_low: float, join_px: float = 0) -> tuple[np.ndarray, int]:
    """Label the groups of pixels with z above z_low that hold at least one target pixel.

    With join_px, groups with any two pixel centres at most join_px pixels apart (Euclidean, the same in every
    direction; M1 audit C2) become one object.
    """
    low = np.nan_to_num(z, nan=-np.inf) > z_low
    lab, n = ndimage.label(low | targets, structure=np.ones((3, 3)))
    seeded = np.unique(lab[targets])
    seeded = seeded[seeded > 0]
    keep = np.zeros(n + 1, np.int32)
    keep[seeded] = np.arange(1, len(seeded) + 1)
    lab = keep[lab]
    n = len(seeded)
    if join_px > 0 and n > 1:
        rr, cc = np.nonzero(lab)
        pairs = cKDTree(np.c_[rr, cc]).query_pairs(join_px, output_type="ndarray")
        ids = lab[rr, cc]
        a, b = ids[pairs[:, 0]], ids[pairs[:, 1]]
        graph = sparse.coo_matrix((np.ones(len(a)), (a, b)), shape=(n + 1, n + 1))
        _, comp = connected_components(graph, directed=False)
        groups, inverse = np.unique(comp[1:], return_inverse=True)  # object k -> joined group number
        new = np.zeros(n + 1, np.int32)
        new[1:] = inverse + 1
        return new[lab], len(groups)
    return lab, n


def db(v: float) -> float:
    return float(10 * np.log10(max(v, 1e-6)))


def axes(rr: np.ndarray, cc: np.ndarray) -> tuple[float, float, float]:
    """Length and width (pixels) of the rectangle with the same second moments, and the bearing of its long axis.

    For a filled rectangle sqrt(12 x variance) along an axis is exactly its side.

    The bearing is from north, clockwise, 0 to 180 degrees (an axis has no front or back); rows run south.
    """
    if len(rr) < 2:
        return 1.0, 1.0, 0.0
    cov = np.cov(np.vstack([rr, cc]).astype(float), bias=True) + np.eye(2) / 12  # a pixel has a size
    vals, vecs = np.linalg.eigh(cov)
    dr, dc = vecs[:, 1]  # eigenvector of the largest eigenvalue
    bearing = float(np.degrees(np.arctan2(dc, -dr)) % 180)
    return float(np.sqrt(12 * vals[1])), float(np.sqrt(12 * max(vals[0], 0))), bearing


def measure(lab: np.ndarray, z: np.ndarray, vv: np.ndarray, vh: np.ndarray, gt: tuple) -> list[dict]:
    rows = []
    rr_all, cc_all = np.nonzero(lab)
    ids = lab[rr_all, cc_all]
    order = np.argsort(ids, kind="stable")
    rr_all, cc_all, ids = rr_all[order], cc_all[order], ids[order]
    starts = np.flatnonzero(np.r_[True, ids[1:] != ids[:-1]])
    for s, e in zip(starts, np.r_[starts[1:], len(ids)]):
        rr, cc = rr_all[s:e], cc_all[s:e]
        length, width, bearing = axes(rr, cc)
        rows.append({
            "id": int(ids[s]), "pixels": int(e - s),
            "x": gt[0] + (cc.mean() + 0.5) * gt[1], "y": gt[3] + (rr.mean() + 0.5) * gt[5],
            "length_m": round(float(length) * gt[1], 1),
            "width_m": round(float(width) * gt[1], 1),
            "axis_deg": round(bearing, 1),
            "peak_vv_db": round(db(vv[rr, cc].max()), 1), "mean_vv_db": round(db(vv[rr, cc].mean()), 1),
            "peak_vh_db": round(db(vh[rr, cc].max()), 1), "mean_vh_db": round(db(vh[rr, cc].mean()), 1),
            "max_z": round(float(np.nanmax(z[rr, cc])), 1),
        })
    return rows


def write_gpkg(path: str, rows: list[dict], srs_wkt: str, meta: dict) -> None:
    src = osr.SpatialReference()
    src.ImportFromWkt(srs_wkt)
    src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    dst = osr.SpatialReference()
    dst.ImportFromEPSG(4326)
    dst.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    tr = osr.CoordinateTransformation(src, dst)
    drv = ogr.GetDriverByName("GPKG")
    if gdal.VSIStatL(path) is not None:
        drv.DeleteDataSource(path)  # start from an empty file on a rerun (M1 audit C4)
    ds = drv.CreateDataSource(path)
    layer = ds.CreateLayer("targets", dst, ogr.wkbPoint)
    types = {int: ogr.OFTInteger, float: ogr.OFTReal}
    fields = list(rows[0].keys()) + ["lon", "lat"] if rows else []
    for name in fields:
        sample = rows[0].get(name, 0.0)
        layer.CreateField(ogr.FieldDefn(name, types.get(type(sample), ogr.OFTReal)))
    for r in rows:
        lon, lat, _ = tr.TransformPoint(r["x"], r["y"])
        f = ogr.Feature(layer.GetLayerDefn())
        for k, v in r.items():
            f.SetField(k, v)
        f.SetField("lon", round(lon, 6))
        f.SetField("lat", round(lat, 6))
        g = ogr.Geometry(ogr.wkbPoint)
        g.AddPoint_2D(lon, lat)
        f.SetGeometry(g)
        layer.CreateFeature(f)
    ds.SetMetadata(meta)
    ds = None


def compare(lab: np.ndarray, rows: list[dict], labels: str, outlines: str) -> None:
    o_ds = gdal.Open(outlines)
    pixel = o_ds.GetGeoTransform()[1]
    outline = o_ds.ReadAsArray().astype(np.int32)
    lrows = list(csv.DictReader(open(labels, encoding="utf-8")))
    kind = {int(r["id"]): r["label"] for r in lrows}
    obj = {int(r["id"]): int(r.get("object") or r["id"]) for r in lrows}
    # which labelled objects each point object touches
    pairs = set(zip(lab[(lab > 0) & (outline > 0)].tolist(), outline[(lab > 0) & (outline > 0)].tolist()))
    on = {}
    for o, i in pairs:
        on.setdefault(o, set()).add(obj[i])
    kept = {r["id"] for r in rows}
    per_label = Counter()
    for o in kept:
        for t in on.get(o, ()):
            per_label[t] += 1
    for k in ("ship", "small", "clutter"):
        objs = sorted({obj[i] for i, v in kind.items() if v == k})
        n = [per_label[t] for t in objs]
        print(f"  {k}: {sum(1 for x in n if x)} of {len(objs)} have a point; one point {n.count(1)}, more than one "
              f"{sum(1 for x in n if x > 1)} ({[t for t in objs if per_label[t] > 1]})")
    merged = [o for o in kept if len(on.get(o, ())) > 1]
    free = [r for r in rows if r["id"] not in on]
    print(f"  points on two or more labelled objects: {len(merged)}; points on nothing labelled: {len(free)}, "
          f"pixels {sorted(r['pixels'] for r in free)}")
    # length of each labelled ship (all its parts) against the length of its point object(s)
    out = []
    for t in sorted({obj[i] for i, v in kind.items() if v == "ship"}):
        rr, cc = np.nonzero(np.isin(outline, [i for i in obj if obj[i] == t]))
        lab_len = axes(rr, cc)[0] * pixel
        mine = [r["length_m"] for r in rows if t in on.get(r["id"], ())]
        out.append((t, round(lab_len), mine))
    print("  ship: length of the labelled outline, m -> length of its point object(s), m")
    print("   " + "; ".join(f"{t}: {a} -> {b}" for t, a, b in out))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("targets", help="target pixels of step 8 (1 target, 0 sea, 255 land and buffer)")
    ap.add_argument("score", help="CFAR score of step 8")
    ap.add_argument("vv", help="sigma0 VV, thermal noise removed")
    ap.add_argument("vh", help="sigma0 VH, thermal noise removed")
    ap.add_argument("--z-low", type=float, default=10, help="lower threshold of the score for the extent of an object")
    ap.add_argument("--join-m", type=float, default=100, help="join objects with pixels at most this far apart, m")
    ap.add_argument("--min-px", type=int, default=1)
    ap.add_argument("--max-length", type=float, default=600, help="m")
    ap.add_argument("--scene", help="the scene (zip, SAFE folder or S3 path), to find azimuth ambiguities")
    ap.add_argument("--ghost-db", type=float, default=20,
                    help="a ghost is at least this much weaker than its source, in VV and in VH, dB")
    ap.add_argument("--keep-ghosts", action="store_true", help="keep ambiguities, marked in the field ghost_of")
    ap.add_argument("--out", help="GeoPackage of points")
    ap.add_argument("--labels")
    ap.add_argument("--outlines")
    a = ap.parse_args()

    t_ds = gdal.Open(a.targets)
    targets = t_ds.ReadAsArray() == 1
    z = gdal.Open(a.score).ReadAsArray()
    vv, vh = (np.nan_to_num(gdal.Open(p).ReadAsArray()) for p in (a.vv, a.vh))
    lab, n = objects(targets, z, a.z_low, a.join_m / t_ds.GetGeoTransform()[1])
    rows = measure(lab, z, vv, vh, t_ds.GetGeoTransform())
    kept = [r for r in rows if r["pixels"] >= a.min_px and r["length_m"] <= a.max_length]
    print(f"z low {a.z_low:g}, join {a.join_m:g} m: {n} objects from {targets.sum()} target pixels; kept {len(kept)} "
          f"(at least {a.min_px} px, at most {a.max_length:g} m)")
    if a.scene:
        from ambiguity import Geometry, ghosts
        found = ghosts(rows, Geometry(a.scene, "vv", t_ds.GetProjection()), a.ghost_db)
        for r in rows:
            r["ghost_of"] = found[r["id"]][0] if r["id"] in found else 0
        for g, (src, dist, expected) in sorted(found.items()):
            print(f"  ghost: point {g} lies {dist} m along the flight direction from point {src} (expected {expected} m)")
        if not a.keep_ghosts:
            kept = [r for r in kept if not r["ghost_of"]]
        print(f"  azimuth ambiguities: {len(found)}; points {'kept, marked' if a.keep_ghosts else 'left'}: {len(kept)}")
    if a.labels and a.outlines:
        compare(lab, kept, a.labels, a.outlines)
    if a.out and kept:
        write_gpkg(a.out, kept, t_ds.GetProjection(),
                   {"Z_LOW": str(a.z_low), "JOIN_M": str(a.join_m), "MIN_PX": str(a.min_px), "MAX_LENGTH_M": str(a.max_length),
                    "TARGETS": a.targets, "GHOST_DB": str(a.ghost_db) if a.scene else "not tested"})
        print(f"written: {a.out}")


if __name__ == "__main__":
    main()
