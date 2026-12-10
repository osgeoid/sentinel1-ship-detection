"""Compare the coast seen by the radar with the coastline of one or more land datasets (decision D3, and a check of step 5).

The radar coast: the warped VH (step 5) averaged over 3 by 3 pixels (30 m), land where VH is above -22 dB (sea is near
-33 dB and land near -14 dB, ledger L8), the coast being the land pixels that touch sea. For every radar coast pixel
the script measures the distance to the coastline of each dataset, signed: positive when the radar coast lies on the
land side of the dataset's coastline, negative when it lies on the sea side. The median shows a shift between the two;
the spread shows how well they agree. Pixels farther than --max-km from the dataset's coastline are counted apart (they
are land in the radar that the dataset does not have, or bright patches at sea).

The radar shows the waterline at the time of the image, and a coastline dataset shows its own idea of the coast, so
a part of any difference is the tide and mud flats, not an error of either.

    python tools/check_coast.py utm_sigma0_VH.tif box_land_osm.gpkg box_land_ne.gpkg --png <folder>

Needs GDAL, numpy and scipy.
"""
import argparse
from pathlib import Path

import numpy as np
from osgeo import gdal, ogr
from scipy import ndimage

gdal.UseExceptions()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("vh", help="warped VH sigma0 (step 5)")
    ap.add_argument("land", nargs="+", help="land polygons in the same projection (GeoPackage, layer 'land')")
    ap.add_argument("--max-km", type=float, default=2.0)
    ap.add_argument("--png", help="folder for a picture of the coasts")
    a = ap.parse_args()

    ds = gdal.Open(a.vh)
    v = ds.GetRasterBand(1).ReadAsArray()
    gt, W, H = ds.GetGeoTransform(), ds.RasterXSize, ds.RasterYSize
    valid = np.isfinite(v)
    vm = ndimage.uniform_filter(np.where(valid, v, 0), 3) / np.maximum(ndimage.uniform_filter(valid.astype("f4"), 3), 1e-6)
    with np.errstate(divide="ignore"):
        radar_land = (10 * np.log10(np.maximum(vm, 1e-12)) > -22) & valid
    radar_coast = radar_land & ndimage.binary_dilation(~radar_land & valid)
    print(f"radar: {100 * radar_land[valid].mean():.2f} % of the box is land, {radar_coast.sum()} coast pixels")

    pictures = []
    for f in a.land:
        mem = gdal.GetDriverByName("MEM").Create("", W, H, 1, gdal.GDT_Byte)
        mem.SetGeoTransform(gt)
        mem.SetProjection(ds.GetProjection())
        src = ogr.Open(f)
        gdal.RasterizeLayer(mem, [1], src.GetLayer("land"), burn_values=[1])
        land = mem.ReadAsArray().astype(bool)
        n = src.GetLayer("land").GetFeatureCount()
        # distance in metres from every pixel to the dataset's coastline, plus on land, minus at sea
        d_in = ndimage.distance_transform_edt(land) * gt[1]
        d_out = ndimage.distance_transform_edt(~land) * gt[1]
        signed = np.where(land, d_in, -d_out)
        s = signed[radar_coast]
        near = np.abs(s) <= a.max_km * 1000
        agree = (land == radar_land)[valid].mean()
        print(f"\n{Path(f).name}: {n} polygons; {100 * land[valid].mean():.2f} % of the box is land; "
              f"land and sea agree with the radar on {100 * agree:.2f} % of the box")
        print(f"  radar coast pixels within {a.max_km} km of this coastline: {near.sum()} of {len(s)}")
        if near.any():
            q = np.percentile(s[near], [5, 25, 50, 75, 95])
            print(f"  signed distance, m (plus: radar coast on the land side): 5 % {q[0]:.0f}, 25 % {q[1]:.0f}, "
                  f"median {q[2]:.0f}, 75 % {q[3]:.0f}, 95 % {q[4]:.0f}; median of the size {np.median(np.abs(s[near])):.0f}")
        pictures.append((Path(f).stem, land))

    if a.png:
        Path(a.png).mkdir(parents=True, exist_ok=True)
        # the south-west part of the box, where the coast is, at full resolution: radar land grey, coastlines in colour
        r0, c1 = H // 2, W // 3
        crop = (slice(r0, H), slice(0, c1))
        rgb = np.zeros((H - r0, c1, 3), "u1")
        rgb[radar_land[crop]] = (120, 120, 120)
        for (name, land), colour in zip(pictures, [(255, 60, 60), (60, 200, 255), (255, 220, 0)]):
            edge = land[crop] & ~ndimage.binary_erosion(land[crop], iterations=2)
            rgb[edge] = colour
        m = gdal.GetDriverByName("MEM").Create("", c1, H - r0, 3, gdal.GDT_Byte)
        for k in range(3):
            m.GetRasterBand(k + 1).WriteArray(rgb[:, :, k])
        small = gdal.Translate("", m, format="MEM", width=c1 // 3, height=(H - r0) // 3, resampleAlg="nearest")
        out = f"{a.png}/coasts.png"
        gdal.Translate(out, small, format="PNG")
        print(f"\npicture: {out} (grey: land in the radar; red, blue, yellow: coastlines in the order given)")


if __name__ == "__main__":
    main()
