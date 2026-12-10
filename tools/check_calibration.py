"""Check the output of tools/calibrate.py over sea: levels, and the steps at the sub-swath edges.

Thermal noise is different in each sub-swath, so over calm sea it shows as a step in brightness where two sub-swaths
meet (MPC-0392, section 1). After the noise is removed the step should be smaller. This script measures it.

Arguments: sigma0 VV and VH with the noise removed, VH with the noise kept (all from tools/calibrate.py on the whole
scene), and the columns where the sub-swaths meet (firstRangeSample of IW2 and IW3 in the noise table).
    python tools/check_calibration.py sigma0_VV.tif sigma0_VH.tif sigma0_VH_noise_kept.tif 8526 17336 --png <folder>

Sea here means VV below -14 dB, land-like VV above -10 dB, both on averages of 32 x 32 pixels (or 50 lines by 150
columns at the edges). These thresholds only sort pixels for this check; they are not the land mask of step 6.
"""
import argparse
import warnings

import numpy as np
from osgeo import gdal

gdal.UseExceptions()
warnings.simplefilter("ignore", RuntimeWarning)  # empty blocks at the edges of the scene give NaN, as they should


def db(x):
    return 10 * np.log10(x)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("vv")
    ap.add_argument("vh")
    ap.add_argument("vh_noise_kept")
    ap.add_argument("edges", nargs="+", type=int, help="columns where one sub-swath ends and the next begins")
    ap.add_argument("--png", help="folder for small pictures in dB, for a look by eye")
    a = ap.parse_args()
    ds = {"VV": gdal.Open(a.vv), "VH": gdal.Open(a.vh), "VH noise kept": gdal.Open(a.vh_noise_kept)}
    H = ds["VV"].RasterYSize

    def colmean(k, c0, c1, n=50):
        x = ds[k].GetRasterBand(1).ReadAsArray(c0, 0, c1 - c0, H)
        h = H // n * n
        return np.nanmean(x[:h].reshape(-1, n, x.shape[1]), axis=(1, 2))

    for edge in a.edges:
        left, right = (edge - 160, edge - 10), (edge + 10, edge + 160)
        sea = (db(colmean("VV", *left)) < -14) & (db(colmean("VV", *right)) < -14)
        print(f"edge at column {edge}: {sea.sum()} of {H // 50} blocks of 50 lines over sea on both sides")
        for k in ("VH", "VH noise kept", "VV"):
            lv, rv = colmean(k, *left)[sea].mean(), colmean(k, *right)[sea].mean()
            print(f"  {k:14s} left {db(lv):6.2f} dB, right {db(rv):6.2f} dB, step {db(rv) - db(lv):+5.2f} dB")

    small = {k: gdal.Translate("", d, format="MEM", width=d.RasterXSize // 32, height=d.RasterYSize // 32,
                               resampleAlg="average").ReadAsArray() for k, d in ds.items()}
    sea, land = db(small["VV"]) < -14, db(small["VV"]) > -10
    print(f"blocks of 32 x 32 pixels: sea {100 * sea.mean():.0f} %, land-like {100 * land.mean():.0f} %")
    for k, x in small.items():
        print(f"  {k:14s} sea median {np.nanmedian(db(x[sea])):7.2f} dB, land-like median {np.nanmedian(db(x[land])):7.2f} dB")

    if a.png:
        for k, (lo, hi) in (("VV", (-25, 0)), ("VH", (-32, -10)), ("VH noise kept", (-32, -10))):
            q = np.clip((db(small[k]) - lo) / (hi - lo) * 255, 0, 255)
            q[~np.isfinite(q)] = 0
            m = gdal.GetDriverByName("MEM").Create("", q.shape[1], q.shape[0], 1, gdal.GDT_Byte)
            m.WriteArray(q.astype("u1"))
            gdal.Translate(f"{a.png}/quicklook_{k.replace(' ', '_')}.png", m, format="PNG")
        print(f"pictures written to {a.png}")


if __name__ == "__main__":
    main()
