"""Compare the points of step 9 (targets.gpkg) between runs of the same scene, field by field and point by point.

    python tools/compare_points.py <reference targets.gpkg> <other targets.gpkg> [more ...]

For each other file: the number of points, whether the fields and the coordinate system are the same, the fields
equal in every point, for fields that differ how many points are equal and the largest absolute difference, and how
many point geometries are equal (as WKT). Points are compared in the order they are stored, which step 9 fixes by
object id. Only the first layer of each file is read. Exit code 1 if anything differs, else 0.
"""
import sys

from osgeo import ogr

ogr.UseExceptions()


def load(path: str) -> tuple[list[str], list[dict], str, list[str]]:
    ds = ogr.Open(path)
    layer = ds.GetLayer(0)
    defn = layer.GetLayerDefn()
    names = [defn.GetFieldDefn(i).GetName() for i in range(defn.GetFieldCount())]
    srs = layer.GetSpatialRef().ExportToWkt() if layer.GetSpatialRef() else ""
    rows, geoms = [], []
    for f in layer:
        rows.append({n: f[n] for n in names})
        g = f.GetGeometryRef()
        geoms.append(g.ExportToWkt() if g else "")
    del ds
    return names, rows, srs, geoms


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    ref_names, ref, ref_srs, ref_geoms = load(sys.argv[1])
    print(f"reference: {sys.argv[1]}")
    differ = False
    for path in sys.argv[2:]:
        names, pts, srs, geoms = load(path)
        print(f"== {path}\n   points {len(pts)} vs {len(ref)}; same fields: {names == ref_names}; "
              f"same coordinate system: {srs == ref_srs}")
        if len(pts) != len(ref) or names != ref_names or srs != ref_srs:
            differ = True
            if len(pts) != len(ref) or names != ref_names:
                continue
        equal = {n: 0 for n in names}
        worst = {}
        for a, b in zip(ref, pts):
            for n in names:
                equal[n] += a[n] == b[n]
                if isinstance(a[n], float) and isinstance(b[n], float):
                    worst[n] = max(worst.get(n, 0.0), abs(a[n] - b[n]))
        print("   fields equal in all points:", [n for n in names if equal[n] == len(ref)])
        print("   fields that differ (points equal, largest difference):",
              {n: (equal[n], f"{worst[n]:.3g}" if n in worst else "not a number") for n in names if equal[n] != len(ref)})
        same_geoms = sum(a == b for a, b in zip(ref_geoms, geoms))
        print(f"   geometries equal: {same_geoms} of {len(ref)}")
        differ |= same_geoms != len(ref) or any(equal[n] != len(ref) for n in names)
    sys.exit(1 if differ else 0)


if __name__ == "__main__":
    main()
