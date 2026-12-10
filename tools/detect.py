"""Find bright targets at sea with a CFAR test (step 8 of the pipeline).

For every sea pixel the test compares the pixel with the sea in a ring around it: a square of --outer pixels without the
square of --guard pixels in its centre, so a ship does not count in its own background. Land and the coastal buffer
(step 6) are left out of every ring. The score is

    z = (pixel - mean of the ring) / standard deviation of the ring

and a pixel is a target when z is above a threshold. This is a two-parameter, CFAR-type score: sea clutter is not
Gaussian, so a fixed z does not give a fixed false-alarm rate (M1 audit A1). The threshold is either given (--z) or
taken from the scene (--pfa): the score that only that share of sea pixels reaches, ships included. No speckle filter
is used (ledger L20). A pixel whose ring holds less than --min-ring of a full ring's pixels at sea gets no score: its
background is too small to trust. Outside the image counts as not sea.

With --passes 2 (the default) the test runs twice. The targets of the first pass, grown by --grow pixels, are left out
of every ring in the second pass. Without this, a large ship, its sidelobes or a ship close by fall into the ring of a
ship, raise the standard deviation there and hide it. In the second pass every ring pixel is also capped at --clip-db
above the ring mean of the first pass, for the sidelobes too faint to be targets themselves.

The image tested can be VV, VH, their product VV x VH, or their sum. Ships are bright in both channels; the product
makes a target stand out only where both are bright.

    python tools/detect.py utm_sigma0_VV.tif utm_sigma0_VH.tif distance.tif --channel vvvh --pfa 1e-5 --out targets.tif

Writes a GeoTIFF on the grid of the inputs: 1 for a target pixel, 0 for sea, 255 for land and buffer. Needs GDAL,
numpy and scipy.
"""
import argparse

import numpy as np
from osgeo import gdal
from scipy import ndimage

gdal.UseExceptions()

CHANNELS = ("vv", "vh", "vvvh", "sum")


def read(path: str) -> np.ndarray:
    x = gdal.Open(path).ReadAsArray().astype("f4")
    return np.where(np.isfinite(x), x, 0)


def channel(vv: np.ndarray, vh: np.ndarray, name: str) -> np.ndarray:
    """The image to test: one channel, the product, or the sum."""
    return {"vv": lambda: vv, "vh": lambda: vh, "vvvh": lambda: vv * vh, "sum": lambda: vv + vh}[name]()


def ring_stats(x: np.ndarray, w: np.ndarray, outer: int, guard: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Mean, standard deviation and number of pixels of x over the ring, counting only pixels where w is true.

    Box sums use mode 'constant': outside the image is not sea. The default 'reflect' would mirror a target near the
    edge into its own ring (M1 audit C1).
    """
    def ring_sum(a: np.ndarray) -> np.ndarray:
        return (ndimage.uniform_filter(a, outer, mode="constant") * outer * outer
                - ndimage.uniform_filter(a, guard, mode="constant") * guard * guard)
    xw = np.where(w, x, 0).astype("f4")
    count = np.rint(ring_sum(w.astype("f4")))
    n = np.maximum(count, 1)
    mu = ring_sum(xw) / n
    sd = np.sqrt(np.maximum(ring_sum(xw * x) / n - mu * mu, 1e-30))
    return mu, sd, count


def score(x: np.ndarray, sea: np.ndarray, outer: int = 61, guard: int = 31, leave_out: np.ndarray | None = None,
          min_ring: float = 0.25) -> np.ndarray:
    """CFAR score of every pixel; NaN outside the sea and where the ring has too few sea pixels."""
    w = sea if leave_out is None else sea & ~leave_out
    mu, sd, count = ring_stats(x, w, outer, guard)
    z = (x - mu) / sd
    z[~sea | (count < min_ring * (outer * outer - guard * guard))] = np.nan
    return z


def threshold(z: np.ndarray, background: np.ndarray, pfa: float) -> float:
    """The score that only the share pfa of the background pixels reaches."""
    return float(np.nanquantile(z[background], 1 - pfa))


def cfar(x: np.ndarray, sea: np.ndarray, background: np.ndarray, pfa: float | None = None, z_fixed: float | None = None,
         passes: int = 2, grow: int = 2, clip_db: float | None = 6.0, outer: int = 61,
         guard: int = 31, min_ring: float = 0.25) -> tuple[np.ndarray, float]:
    """Score and threshold, in one or more passes.

    After a pass, its targets (grown by `grow` pixels) are left out of the rings, and every other pixel is capped at
    `clip_db` above the ring mean of that pass, so that sidelobes and neighbours too faint to be targets do not raise
    the standard deviation of the ring either.
    """
    if passes > 1 and grow < 1:
        raise ValueError("grow must be at least 1 (binary_dilation with 0 iterations grows until nothing changes)")
    w, xr = sea, x
    for k in range(passes):
        mu, sd, count = ring_stats(xr, w, outer, guard)
        z = (x - mu) / sd
        z[~sea | (count < min_ring * (outer * outer - guard * guard))] = np.nan
        zt = z_fixed if z_fixed is not None else threshold(z, background, pfa)
        if k < passes - 1:
            w = sea & ~ndimage.binary_dilation(np.nan_to_num(z, nan=-np.inf) > zt, iterations=grow)
            if clip_db is not None:
                xr = np.minimum(x, mu * np.float32(10 ** (clip_db / 10)))
        del mu, sd, count
    return z, zt


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("vv")
    ap.add_argument("vh")
    ap.add_argument("distance", help="distance from land in metres (step 6)")
    ap.add_argument("--channel", choices=CHANNELS, default="vvvh")
    ap.add_argument("--buffer", type=float, default=800, help="coastal buffer, m (ledger L17, L25)")
    ap.add_argument("--outer", type=int, default=61, help="ring outer size, pixels")
    ap.add_argument("--guard", type=int, default=31, help="ring inner (guard) size, pixels")
    ap.add_argument("--passes", type=int, default=2)
    ap.add_argument("--grow", type=int, default=2, help="pixels added around first-pass targets before leaving them out")
    ap.add_argument("--clip-db", type=float, default=6.0, help="cap for ring pixels after the first pass, dB over the ring mean")
    ap.add_argument("--min-ring", type=float, default=0.25,
                    help="least share of a full ring that must be sea for a pixel to get a score (M1 audit C3)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pfa", type=float, help="false-alarm rate per sea pixel; threshold taken from the scene")
    g.add_argument("--z", type=float, help="fixed threshold of the score")
    ap.add_argument("--out", required=True, help="GeoTIFF of target pixels")
    ap.add_argument("--score-out", help="GeoTIFF of the score z (Float32), for step 9")
    a = ap.parse_args()

    src = gdal.Open(a.vv)
    sea = gdal.Open(a.distance).ReadAsArray() > a.buffer
    x = channel(read(a.vv), read(a.vh), a.channel)
    if a.grow < 1:
        ap.error("--grow must be at least 1")
    z, zt = cfar(x, sea, sea, a.pfa, a.z, a.passes, a.grow, a.clip_db, a.outer, a.guard, a.min_ring)
    hit = np.nan_to_num(z, nan=-np.inf) > zt
    _, groups = ndimage.label(hit, structure=np.ones((3, 3)))
    unscored = int((sea & np.isnan(z)).sum())
    print(f"{a.channel}: threshold z = {zt:.2f}; {hit.sum()} target pixels in {groups} groups; "
          f"{unscored} sea pixels without a score (ring under {a.min_ring:g} sea)")

    out = np.where(sea, hit, 255).astype("u1")
    ds = gdal.GetDriverByName("GTiff").Create(a.out, src.RasterXSize, src.RasterYSize, 1, gdal.GDT_Byte,
                                              ["TILED=YES", "COMPRESS=ZSTD"])
    ds.SetGeoTransform(src.GetGeoTransform())
    ds.SetProjection(src.GetProjection())
    band = ds.GetRasterBand(1)
    band.WriteArray(out)
    band.SetNoDataValue(255)
    meta = {"CLIP_DB": str(a.clip_db), "CHANNEL": a.channel, "THRESHOLD_Z": f"{zt:.4f}", "BUFFER_M": str(a.buffer),
            "RING": f"{a.outer}/{a.guard}", "PASSES": str(a.passes), "GROW": str(a.grow), "MIN_RING": str(a.min_ring)}
    if a.pfa is not None:
        meta["PFA"] = str(a.pfa)
    ds.SetMetadata(meta)
    ds = None
    print(f"written: {a.out}")
    if a.score_out:
        ds = gdal.GetDriverByName("GTiff").Create(a.score_out, src.RasterXSize, src.RasterYSize, 1, gdal.GDT_Float32,
                                                  ["TILED=YES", "COMPRESS=ZSTD", "PREDICTOR=3"])
        ds.SetGeoTransform(src.GetGeoTransform())
        ds.SetProjection(src.GetProjection())
        ds.GetRasterBand(1).WriteArray(z.astype("f4"))
        ds.GetRasterBand(1).SetNoDataValue(float("nan"))
        ds.SetMetadata({"CHANNEL": a.channel, "THRESHOLD_Z": f"{zt:.4f}"})
        ds = None
        print(f"written: {a.score_out}")


if __name__ == "__main__":
    main()
