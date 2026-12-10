"""How much does the placement of the image on the map depend on the way the ground control points are used?

Step 5 puts the calibrated box on the map with `gdalwarp -tps`: a thin plate spline that passes exactly through every
ground control point (GCP) of the scene. Between the points the position is interpolated. This script compares the
spline with polynomial fits of order 1 to 3 at a grid of pixels in the box, in metres on the ground, and reports the
spacing and the heights of the GCPs (the heights matter, because GRD positions are computed for the height given at
each GCP).

    python tools/check_geolocation.py H:\\temp\\s1-data\\m1\\box_sigma0_VV.tif --png <folder>

The optional picture shows the warped VV and VH in dB, made small, for a look by eye.
"""
import argparse
import math
from pathlib import Path

import numpy as np
from osgeo import gdal, osr

gdal.UseExceptions()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("box", help="calibrated box in image geometry, with GCPs (tools/calibrate.py --bbox)")
    ap.add_argument("--utm", nargs="*", help="warped files to show as small pictures in dB")
    ap.add_argument("--png", help="folder for the pictures")
    a = ap.parse_args()
    ds = gdal.Open(a.box)
    W, H = ds.RasterXSize, ds.RasterYSize
    g = ds.GetGCPs()
    inside = [p for p in g if 0 <= p.GCPPixel <= W and 0 <= p.GCPLine <= H]
    px = sorted({round(p.GCPPixel) for p in g})
    ln = sorted({round(p.GCPLine) for p in g})
    print(f"GCPs: {len(g)} in the scene, {len(inside)} inside the box; spacing about "
          f"{np.median(np.diff(px)):.0f} pixels across and {np.median(np.diff(ln)):.0f} lines along")
    hz = np.array([p.GCPZ for p in inside])
    print(f"GCP heights inside the box: {hz.min():.1f} to {hz.max():.1f} m (median {np.median(hz):.1f})")

    # longitude, latitude order for both, whatever the definitions say
    src = ds.GetGCPSpatialRef()
    src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    utm = osr.SpatialReference()
    utm.ImportFromEPSG(32647)
    utm.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    to_utm = osr.CoordinateTransformation(src, utm)
    cols, rows = np.meshgrid(np.linspace(0, W - 1, 60), np.linspace(0, H - 1, 50))
    pts = list(zip(cols.ravel(), rows.ravel()))

    def place(opts):
        tr = gdal.Transformer(ds, None, opts)
        out = []
        for x, y in pts:
            ok, (lon, lat, _) = tr.TransformPoint(0, float(x), float(y), 0)
            if not ok:
                raise SystemExit(f"cannot place pixel {x:.0f}, {y:.0f}")
            e, n, _ = to_utm.TransformPoint(lon, lat)
            out.append((e, n))
        return np.array(out)

    tps = place(["SRC_METHOD=GCP_TPS"])
    for order in (1, 2, 3):
        d = np.hypot(*(place(["SRC_METHOD=GCP_POLYNOMIAL", f"MAX_GCP_ORDER={order}"]) - tps).T)
        print(f"polynomial order {order} against the spline: median {np.median(d):6.1f} m, 95 % {np.percentile(d, 95):6.1f} m, "
              f"largest {d.max():6.1f} m")

    if a.png and a.utm:
        Path(a.png).mkdir(parents=True, exist_ok=True)
        for f in a.utm:
            u = gdal.Open(f)
            s = gdal.Translate("", u, format="MEM", width=u.RasterXSize // 10, height=u.RasterYSize // 10,
                               resampleAlg="average").ReadAsArray()
            with np.errstate(divide="ignore", invalid="ignore"):
                d = 10 * np.log10(s)
            lo, hi = (-25, 0) if "VV" in f else (-32, -10)
            q = np.clip((d - lo) / (hi - lo) * 255, 0, 255)
            q[~np.isfinite(q)] = 0
            m = gdal.GetDriverByName("MEM").Create("", q.shape[1], q.shape[0], 1, gdal.GDT_Byte)
            m.GetRasterBand(1).WriteArray(q.astype("u1"))
            name = f"{a.png}/{f.replace(chr(92), '/').rsplit('/', 1)[1].replace('.tif', '.png')}"
            gdal.Translate(name, m, format="PNG")
            print(f"picture: {name}")


if __name__ == "__main__":
    main()
