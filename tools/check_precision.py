"""Does the precision of the ring sums change the detection? The frozen detector against the same detector in float64.

`tools/detect.py` computes the ring statistics in 32-bit floats, as differences of box sums: the variance is the sum
of x^2 over the 61 by 61 square minus the sum over the 31 by 31 guard square. When a very bright pixel lies in both
squares (a pixel within 15 pixels of it), its x^2 dominates both sums and the small sum of the ring is lost to
rounding (cancellation), so the ring's standard deviation can come out at its floor of 1e-15 and the score explodes.
This script runs the same two-pass CFAR with every ring sum in 64-bit floats and compares score, target pixels and
objects with the frozen `score.tif` of a scene folder of the daily run (or of `checks/M2_frozen.json`).

    python tools/check_precision.py H:/temp/s1-data/m2/20261125

Reads utm_sigma0n_VV.tif, utm_sigma0n_VH.tif, distance.tif and score.tif in the folder. Needs about 5 GB of memory.
"""
import sys, time
import numpy as np
from osgeo import gdal
from scipy import ndimage
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import detect, points
folder = sys.argv[1]
vv, vh = (detect.read(f"{folder}/{f}") for f in ("utm_sigma0n_VV.tif", "utm_sigma0n_VH.tif"))
x = detect.channel(vv, vh, "vvvh"); del vv, vh
sea = gdal.Open(f"{folder}/distance.tif").ReadAsArray() > 800
frozen = gdal.Open(f"{folder}/score.tif").ReadAsArray()

def ring_stats64(x, w, outer, guard):
    def ring_sum(a):
        return (ndimage.uniform_filter(a, outer, mode="constant") * outer * outer
                - ndimage.uniform_filter(a, guard, mode="constant") * guard * guard)
    xw = np.where(w, x, 0).astype("f8")
    count = np.rint(ring_sum(w.astype("f8")))
    n = np.maximum(count, 1)
    mu = ring_sum(xw) / n
    sd = np.sqrt(np.maximum(ring_sum(xw * xw) / n - mu * mu, 1e-30))
    return mu, sd, count

orig = detect.ring_stats
detect.ring_stats = ring_stats64
t0 = time.time(); z64, zt = detect.cfar(x.astype("f8"), sea, sea, None, 80); print(f"f64 cfar {time.time()-t0:.0f} s")
detect.ring_stats = orig
f = np.isfinite(frozen) & np.isfinite(z64)
print("frozen score: pixels with z > 1e6:", int((frozen[f] > 1e6).sum()), " f64:", int((z64[f] > 1e6).sum()))
t32, t64 = np.nan_to_num(frozen, nan=-np.inf) > 80, np.nan_to_num(z64, nan=-np.inf) > 80
print("target pixels frozen", int(t32.sum()), "f64", int(t64.sum()), "both", int((t32 & t64).sum()))
rel = np.abs(z64[f] - frozen[f]) / np.maximum(np.abs(z64[f]), 1)
print("pixels whose score differs by more than 1 %:", int((rel > 0.01).sum()), "of", int(f.sum()))
for name, zz, tt in (("frozen", frozen, t32), ("f64", z64, t64)):
    lab, n = points.objects(tt, zz, 10, 10)
    sizes = np.bincount(lab.ravel())[1:]
    print(f"{name}: {n} objects, pixels per object median {np.median(sizes):.0f}, max {sizes.max()}, total {sizes.sum()}")
