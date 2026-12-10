"""Find the sea box for the tutorial: the largest box that one scene of every pass covers, and that is nearly all sea.

Measurement for the box edges of decision D1. Two conditions, measured separately:

1. Covered on every pass. The outlines of all scenes over the Malacca point in the period (both orbits) are
   intersected; the box must lie inside that intersection, so that one scene of any pass holds the whole box.
2. Sea. A calibrated VH image (tools/calibrate.py) is put on a map with its ground control points and averaged to
   cells of 0.0025 degrees; a cell is sea when VH is below -22 dB. Sea is near -33 dB and land near -14 dB in VH
   (ledger L8), so the threshold sits between them. This is only for choosing the box; it is not the land mask.

Box edges are searched on a grid of --step degrees. Of the boxes with land below --max-land, the largest wins.

    python tools/choose_box.py H:\\temp\\s1-data\\sigma0_VH.tif --start 2026-06-30 --end 2026-12-08 --out <folder>

The outlines, the intersection and the chosen box are written to <folder>/box.gpkg, and a picture to <folder>/box.png.
"""
import argparse
import json
import math
import warnings
from pathlib import Path

import numpy as np
from osgeo import gdal, ogr, osr

from search_scenes import AREAS, search

gdal.UseExceptions()
ogr.UseExceptions()
warnings.simplefilter("ignore", RuntimeWarning)
RES = 0.0025  # degrees, cells of the sea picture


def covered(items: list[dict]) -> ogr.Geometry:
    """The part of the earth that every one of the scenes covers."""
    common = None
    for it in items:
        g = ogr.CreateGeometryFromJson(json.dumps(it["geometry"]))
        common = g if common is None else common.Intersection(g)
    return common


def sea_picture(sigma0: str) -> tuple[np.ndarray, tuple]:
    """VH on a lon/lat grid: 1 sea, 0 land, NaN outside the scene; and the grid's geotransform."""
    w = gdal.Warp("", sigma0, format="MEM", dstSRS="EPSG:4326", xRes=RES, yRes=RES, tps=True,
                  resampleAlg="average", targetAlignedPixels=True, dstNodata=float("nan"))
    v = w.ReadAsArray()
    pic = np.where(np.isfinite(v), (10 * np.log10(v) < -22).astype("f4"), np.nan)
    return pic, w.GetGeoTransform()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sigma0_vh", help="calibrated VH of one scene over the area")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--step", type=float, default=0.05, help="grid for the box edges, degrees")
    ap.add_argument("--max-land", type=float, default=0.05, help="largest share of land allowed in the box")
    ap.add_argument("--out", required=True, help="folder for box.gpkg and box.png")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    lon, lat = AREAS["malacca"]
    items = search(lon, lat, a.start, a.end)
    orbits = sorted({it["properties"]["sat:relative_orbit"] for it in items})
    common = covered(items)
    x0, x1, y0, y1 = common.GetEnvelope()
    print(f"{len(items)} scenes of orbits {orbits}; area covered by all of them: {common.Area():.3f} square degrees, "
          f"west {x0:.3f} east {x1:.3f} south {y0:.3f} north {y1:.3f}")

    pic, gt = sea_picture(a.sigma0_vh)
    # cells of the box grid: how many sea cells, how many cells with data, and whether the cell lies inside `common`
    gx = np.arange(math.ceil(x0 / a.step) * a.step, x1, a.step)
    gy = np.arange(math.ceil(y0 / a.step) * a.step, y1, a.step)
    nx, ny = len(gx) - 1, len(gy) - 1
    sea = np.zeros((ny, nx))
    data = np.zeros((ny, nx))
    inside = np.zeros((ny, nx), bool)
    for j in range(ny):
        for i in range(nx):
            c = ogr.CreateGeometryFromWkt(f"POLYGON(({gx[i]} {gy[j]},{gx[i+1]} {gy[j]},{gx[i+1]} {gy[j+1]},"
                                          f"{gx[i]} {gy[j+1]},{gx[i]} {gy[j]}))")
            inside[j, i] = c.Within(common)
            c0, c1 = int((gx[i] - gt[0]) / gt[1]), int((gx[i + 1] - gt[0]) / gt[1])
            r0, r1 = int((gy[j + 1] - gt[3]) / gt[5]), int((gy[j] - gt[3]) / gt[5])
            block = pic[max(r0, 0):max(r1, 0), max(c0, 0):max(c1, 0)]
            data[j, i] = np.isfinite(block).sum()
            sea[j, i] = np.nansum(block)
    full = inside & (data >= 0.95 * (a.step / RES) ** 2)  # inside every scene and inside the picture

    def table(x):  # summed-area table with a zero row and column in front
        return np.pad(x, ((1, 0), (1, 0))).cumsum(0).cumsum(1)

    S, D, F = table(sea), table(data), table(full.astype(int))
    best = []
    for j0 in range(ny):
        for j1 in range(j0 + 1, ny + 1):
            for i0 in range(nx):
                for i1 in range(i0 + 1, nx + 1):
                    n = (j1 - j0) * (i1 - i0)
                    if F[j1, i1] - F[j0, i1] - F[j1, i0] + F[j0, i0] < n:
                        continue
                    d = D[j1, i1] - D[j0, i1] - D[j1, i0] + D[j0, i0]
                    s = S[j1, i1] - S[j0, i1] - S[j1, i0] + S[j0, i0]
                    land = 1 - s / d
                    if land <= a.max_land:
                        km_x = (i1 - i0) * a.step * 111.32 * math.cos(math.radians((gy[j0] + gy[j1]) / 2))
                        km_y = (j1 - j0) * a.step * 110.57
                        best.append((km_x * km_y, land, gx[i0], gy[j0], gx[i1], gy[j1], km_x, km_y))
    if not best:
        raise SystemExit("no box meets the conditions; allow more land or a finer step")
    best.sort(reverse=True)
    print(f"boxes with at most {100 * a.max_land:.0f} % land, largest first (west south east north):")
    for b in best[:5]:
        print(f"  {b[2]:.2f} {b[3]:.2f} {b[4]:.2f} {b[5]:.2f}: {b[6]:.0f} x {b[7]:.0f} km, {b[0]:.0f} km2, "
              f"land {100 * b[1]:.1f} %")
    km2, land, bx0, by0, bx1, by1, *_ = best[0]

    # a file to look at the result in QGIS, and a small picture
    ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(out / "box.gpkg"))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    for name, geoms in (("outlines", [ogr.CreateGeometryFromJson(json.dumps(it["geometry"])) for it in items]),
                        ("covered_by_all", [common]),
                        ("box", [ogr.CreateGeometryFromWkt(f"POLYGON(({bx0} {by0},{bx1} {by0},{bx1} {by1},{bx0} {by1},{bx0} {by0}))")])):
        lyr = ds.CreateLayer(name, srs, ogr.wkbPolygon)
        for g in geoms:
            f = ogr.Feature(lyr.GetLayerDefn())
            f.SetGeometry(g)
            lyr.CreateFeature(f)
    ds = None
    rgb = np.zeros(pic.shape + (3,), "u1")
    rgb[pic == 1] = (20, 40, 90)
    rgb[pic == 0] = (190, 180, 150)
    for (xa, ya, xb, yb), colour in (((bx0, by0, bx1, by1), (255, 60, 60)), ((x0, y0, x1, y1), (255, 255, 255))):
        c0, c1 = int((xa - gt[0]) / gt[1]), int((xb - gt[0]) / gt[1])
        r0, r1 = int((yb - gt[3]) / gt[5]), int((ya - gt[3]) / gt[5])
        c0, c1 = np.clip([c0, c1], 0, pic.shape[1] - 1)
        r0, r1 = np.clip([r0, r1], 0, pic.shape[0] - 1)
        rgb[r0:r1 + 1, [c0, c1]] = colour
        rgb[[r0, r1], c0:c1 + 1] = colour
    m = gdal.GetDriverByName("MEM").Create("", pic.shape[1], pic.shape[0], 3, gdal.GDT_Byte)
    for k in range(3):
        m.GetRasterBand(k + 1).WriteArray(rgb[:, :, k])
    gdal.Translate(str(out / "box.png"), m, format="PNG")
    print(f"written: {out / 'box.gpkg'} and {out / 'box.png'} (red: the box; white: envelope of the area covered by all)")


if __name__ == "__main__":
    main()
