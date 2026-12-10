"""Turn one polarisation of a Sentinel-1 IW GRD scene into sigma nought, with the thermal noise removed.

Steps 3 and 4 of the pipeline. GDAL reads the image and writes the result, but its SAFE driver does not calibrate GRD
products (ledger L6), so the two tables in the product are applied here:

    sigma0 = max(|DN|^2 - noise, 0) / A^2

- A comes from the calibration table (`sigmaNought`), given every 40 pixels on about 27 lines, and is interpolated
  linearly to every pixel (ESA-EOPG-CSCOP-TN-0002, claims S13).
- noise = range noise x azimuth noise, from the noise table, computed separately for each sub-swath block and
  subtracted from the intensity |DN|^2, with negative results set to 0 (MPC-0392, section 6.1, claims S14).

The input is the zip as downloaded, an unpacked .SAFE folder, or the .SAFE folder on the CDSE object storage, read in
place through GDAL's /vsis3/ (decision D2; the S3 keys come from the environment or .env, see .env.example). The output
is a Float32 GeoTIFF in the geometry of the image (rows and columns as recorded), with the ground control points of the
scene, so that `gdalwarp` can put it on the map in step 5. Pixels with DN 0 (the empty edges of the scene) become NaN.

Examples:
    python tools/calibrate.py H:\\temp\\s1-data\\S1D_..._COG.zip VV --out H:\\temp\\s1-data\\vv_sigma0.tif
    python tools/calibrate.py <zip> VH --out vh.tif --bbox                            only the rows and columns of the sea box
    python tools/calibrate.py <zip> VH --out vh.tif --srcwin 12000 8000 2048 2048     a piece given in pixels
    python tools/calibrate.py <zip> VH --out vh_noisy.tif --keep-noise                calibration without denoising
    python tools/calibrate.py /vsis3/eodata/Sentinel-1/SAR/IW_GRDH_1S-COG/.../<name>.SAFE VH --out vh.tif --bbox

Needs GDAL with Python bindings and numpy.
"""
import argparse
import json
import os
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
from osgeo import gdal

from env_file import load_env
from search_scenes import BOX

gdal.UseExceptions()
STRIP = 512  # lines processed at a time
CDSE_S3 = "eodata.dataspace.copernicus.eu"  # claims S7


def use_cdse_s3() -> None:
    """Give GDAL the CDSE S3 keys and endpoint, for this process only. The keys are not printed."""
    load_env()
    key, secret = os.environ.get("CDSE_S3_ACCESS_KEY"), os.environ.get("CDSE_S3_SECRET_KEY")
    if not key or not secret:
        raise SystemExit("reading from CDSE S3 needs CDSE_S3_ACCESS_KEY and CDSE_S3_SECRET_KEY (see .env.example)")
    for k, v in {"AWS_ACCESS_KEY_ID": key, "AWS_SECRET_ACCESS_KEY": secret, "AWS_S3_ENDPOINT": CDSE_S3,
                 "AWS_VIRTUAL_HOSTING": "FALSE", "AWS_HTTPS": "YES",
                 "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",  # do not list the folder each time a file is opened
                 "CPL_VSIL_NETWORK_STATS_ENABLED": "YES"}.items():
        gdal.SetConfigOption(k, v)


# --- Reading the product ----------------------------------------------------------------------------------------------

class Product:
    """The files of one scene: in a zip, in a folder, or in a folder that GDAL reads over the network (/vsis3/...)."""

    def __init__(self, path: str):
        self.remote = path.startswith("/vs")
        self.zip = None
        if self.remote:
            self.base = path.rstrip("/")
            safe, self.parent = self.base.rsplit("/", 1)[1], self.base.rsplit("/", 1)[0]
            listing = gdal.ReadDirRecursive(self.base)
            if not listing:
                raise SystemExit(f"cannot list {self.base}: wrong path, or the S3 keys are not accepted")
            self.names = [f"{safe}/{n}" for n in listing if not n.endswith("/")]
            self.path = Path(safe)
        else:
            self.path = Path(path)
            if self.path.is_dir():
                self.names = [str(p.relative_to(self.path.parent)).replace("\\", "/") for p in self.path.rglob("*")]
            else:
                self.zip = zipfile.ZipFile(self.path)
                self.names = self.zip.namelist()
        manifest = [n for n in self.names if n.endswith("manifest.safe")]
        if not manifest:
            raise SystemExit(f"no manifest.safe in {path}")
        self.manifest = manifest[0]

    def gdal_path(self, name: str) -> str:
        if self.remote:
            return f"{self.parent}/{name}"
        if self.zip:
            return f"/vsizip/{{{self.path}}}/{name}"
        return str(self.path.parent / name)

    def find(self, kind: str, pol: str) -> str:
        """kind: '' (the product annotation), 'calibration' or 'noise'."""
        pol = pol.lower()
        for n in self.names:
            parts = n.split("/")
            if not n.endswith(".xml") or f"-{pol}-" not in parts[-1]:
                continue
            if kind and parts[-2] == "calibration" and parts[-1].startswith(kind + "-"):
                return n
            if not kind and parts[-2] == "annotation":
                return n
        raise SystemExit(f"no {kind or 'annotation'} file for {pol.upper()}")

    def xml(self, name: str) -> ET.Element:
        if self.remote:
            f = gdal.VSIFOpenL(self.gdal_path(name), "rb")
            try:
                gdal.VSIFSeekL(f, 0, 2)
                size = gdal.VSIFTellL(f)
                gdal.VSIFSeekL(f, 0, 0)
                data = gdal.VSIFReadL(1, size, f)
            finally:
                gdal.VSIFCloseL(f)
        elif self.zip:
            data = self.zip.read(name)
        else:
            data = (self.path.parent / name).read_bytes()
        return ET.fromstring(data)


def numbers(e: ET.Element, tag: str) -> np.ndarray:
    return np.array(e.find(tag).text.split(), dtype="f8")


# --- Interpolation ----------------------------------------------------------------------------------------------------

def along(x: np.ndarray, xp: np.ndarray, fp: np.ndarray) -> np.ndarray:
    """Linear interpolation that continues the first and last segment beyond the ends (MPC-0392 asks for this)."""
    y = np.interp(x, xp, fp)
    if len(xp) > 1:
        lo, hi = x < xp[0], x > xp[-1]
        y[lo] = fp[0] + (x[lo] - xp[0]) * (fp[1] - fp[0]) / (xp[1] - xp[0])
        y[hi] = fp[-1] + (x[hi] - xp[-1]) * (fp[-1] - fp[-2]) / (xp[-1] - xp[-2])
    return y


def between_lines(rows: np.ndarray, lines: np.ndarray, table: np.ndarray) -> np.ndarray:
    """table holds one row per vector at `lines`; give one row for each line in `rows`, linear between vectors."""
    if len(lines) == 1:
        return np.repeat(table, len(rows), axis=0)
    i = np.clip(np.searchsorted(lines, rows, side="right") - 1, 0, len(lines) - 2)
    w = ((rows - lines[i]) / (lines[i + 1] - lines[i]))[:, None]
    return table[i] * (1 - w) + table[i + 1] * w


# --- The two tables ---------------------------------------------------------------------------------------------------

def calibration_table(root: ET.Element, width: int) -> tuple[np.ndarray, np.ndarray]:
    """Lines of the calibration vectors, and sigmaNought on every column for each of them."""
    vecs = root.findall(".//calibrationVector")
    cols = np.arange(width, dtype="f8")
    lines = np.array([float(v.find("line").text) for v in vecs])
    table = np.array([along(cols, numbers(v, "pixel"), numbers(v, "sigmaNought")) for v in vecs])
    return lines, table


class Noise:
    """The noise of one polarisation, block by block as MPC-0392 section 6.1.2 describes."""

    def __init__(self, root: ET.Element):
        self.range = [(float(v.find("line").text), numbers(v, "pixel"), numbers(v, "noiseRangeLut"))
                      for v in root.findall(".//noiseRangeVector")]
        self.blocks = []
        for b in root.findall(".//noiseAzimuthVector"):
            g = {k: int(b.find(k).text) for k in
                 ("firstAzimuthLine", "lastAzimuthLine", "firstRangeSample", "lastRangeSample")}
            g["line"], g["lut"] = numbers(b, "line"), numbers(b, "noiseAzimuthLut")
            g["swath"] = b.find("swath").text
            self.blocks.append(g)

    def strip(self, y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
        """The noise for lines y0..y1-1 and columns x0..x1-1 of the image."""
        out = np.zeros((y1 - y0, x1 - x0))
        for b in self.blocks:
            ly0, ly1 = max(y0, b["firstAzimuthLine"]), min(y1, b["lastAzimuthLine"] + 1)
            sx0, sx1 = max(x0, b["firstRangeSample"]), min(x1, b["lastRangeSample"] + 1)
            if ly0 >= ly1 or sx0 >= sx1:
                continue
            rows = np.arange(ly0, ly1, dtype="f8")
            cols = np.arange(sx0, sx1, dtype="f8")
            # range vectors inside the block; if there are none, the one nearest to its middle
            inside = [r for r in self.range if b["firstAzimuthLine"] <= r[0] <= b["lastAzimuthLine"]]
            if not inside:
                mid = (b["firstAzimuthLine"] + b["lastAzimuthLine"]) / 2
                inside = [min(self.range, key=lambda r: abs(r[0] - mid))]
            vec_lines, vec_rows = [], []
            for line, pixel, lut in inside:
                k = (pixel > b["firstRangeSample"]) & (pixel < b["lastRangeSample"])
                if k.sum() < 2:
                    k = (pixel >= b["firstRangeSample"]) & (pixel <= b["lastRangeSample"])
                vec_lines.append(line)
                vec_rows.append(along(cols, pixel[k], lut[k]))
            rng = between_lines(rows, np.array(vec_lines), np.array(vec_rows))
            az = along(rows, b["line"], b["lut"])[:, None]
            out[ly0 - y0:ly1 - y0, sx0 - x0:sx1 - x0] = rng * az
        return out


# --- Main -------------------------------------------------------------------------------------------------------------

def box_window(src: gdal.Dataset, box: tuple, pad: int = 64) -> tuple[int, int, int, int]:
    """Rows and columns of the image that hold the box (west, south, east, north), found with the image's ground
    control points. The box is turned in the image, so the window is a little larger than the box."""
    tr = gdal.Transformer(src, None, ["SRC_METHOD=GCP_TPS"])
    w, s, e, n = box
    edge = np.linspace(0, 1, 41)
    pts = ([(w + (e - w) * t, s) for t in edge] + [(w + (e - w) * t, n) for t in edge]
           + [(w, s + (n - s) * t) for t in edge] + [(e, s + (n - s) * t) for t in edge])
    res = [tr.TransformPoint(1, x, y, 0) for x, y in pts]  # each: (success, (column, line, height))
    if not all(ok for ok, _ in res):
        raise SystemExit("the ground control points cannot place the box in this image")
    px = np.array([pt[:2] for _, pt in res])
    x0 = max(int(px[:, 0].min()) - pad, 0)
    y0 = max(int(px[:, 1].min()) - pad, 0)
    x1 = min(int(px[:, 0].max()) + pad + 1, src.RasterXSize)
    y1 = min(int(px[:, 1].max()) + pad + 1, src.RasterYSize)
    if x1 <= x0 or y1 <= y0:
        raise SystemExit("the box is not in this scene")
    return x0, y0, x1 - x0, y1 - y0


def calibrate(product: str, pol: str, out: str, srcwin=None, bbox=None, keep_noise: bool = False) -> dict:
    """Write sigma0 of one polarisation to `out`; return what was done, with times and, when the product is read over
    the network, the bytes and requests."""
    t0 = time.perf_counter()
    if product.startswith("/vsis3/"):
        use_cdse_s3()
        gdal.NetworkStatsReset()
    p = Product(product)
    ann = p.xml(p.find("", pol))
    done = ann.findtext(".//thermalNoiseCorrectionPerformed", "false").strip().lower() == "true"
    if done and not keep_noise:
        print("the product says thermal noise is already removed: only calibrating")
        keep_noise = True

    src = gdal.Open(f"SENTINEL1_CALIB:UNCALIB:{p.gdal_path(p.manifest)}:IW_{pol}:AMPLITUDE")
    band = src.GetRasterBand(1)
    W, H = src.RasterXSize, src.RasterYSize
    x0, y0, w, h = box_window(src, bbox) if bbox else (srcwin or (0, 0, W, H))
    if x0 < 0 or y0 < 0 or x0 + w > W or y0 + h > H:
        raise SystemExit(f"the window goes outside the image, which is {W} x {H}")

    cal_lines, cal = calibration_table(p.xml(p.find("calibration", pol)), W)
    cal = cal[:, x0:x0 + w]
    noise = None if keep_noise else Noise(p.xml(p.find("noise", pol)))

    drv = gdal.GetDriverByName("GTiff")
    dst = drv.Create(out, w, h, 1, gdal.GDT_Float32,
                     options=["TILED=YES", "COMPRESS=ZSTD", "PREDICTOR=3", "BIGTIFF=IF_SAFER"])
    gcps = [gdal.GCP(g.GCPX, g.GCPY, g.GCPZ, g.GCPPixel - x0, g.GCPLine - y0) for g in src.GetGCPs()]
    dst.SetGCPs(gcps, src.GetGCPSpatialRef())
    ob = dst.GetRasterBand(1)
    ob.SetNoDataValue(float("nan"))
    ob.SetDescription(f"sigma0 {pol} linear, {'noise kept' if keep_noise else 'thermal noise removed'}")
    dst.SetMetadata({"SOURCE": p.path.name, "POLARISATION": pol, "QUANTITY": "sigma0, linear power",
                     "WINDOW": f"{x0} {y0} {w} {h}", "THERMAL_NOISE_REMOVED": "NO" if keep_noise else "YES",
                     "METHOD": "sigma0 = max(DN^2 - noise, 0) / A^2; ESA-EOPG-CSCOP-TN-0002, MPC-0392"})

    clipped = valid = 0
    for ys in range(y0, y0 + h, STRIP):
        ye = min(ys + STRIP, y0 + h)
        dn = band.ReadAsArray(x0, ys, w, ye - ys).astype("f8")
        power = dn * dn
        if noise:
            power -= noise.strip(ys, ye, x0, x0 + w)
            ok = dn > 0
            clipped += int(((power < 0) & ok).sum())
            power = np.maximum(power, 0)
        amp = between_lines(np.arange(ys, ye, dtype="f8"), cal_lines, cal)
        s0 = (power / (amp * amp)).astype("f4")
        s0[dn == 0] = np.nan
        valid += int((dn > 0).sum())
        ob.WriteArray(s0, 0, ys - y0)
    ob.ComputeStatistics(False)
    dst = None

    r = {"out": out, "window": [x0, y0, w, h], "image": [W, H], "seconds": round(time.perf_counter() - t0, 1),
         "clipped": clipped, "valid": valid}
    if p.remote:
        stats = json.loads(gdal.NetworkStatsGetAsSerializedJSON() or "{}")
        r["network"] = {k: stats.get(k) for k in ("methods", "actions") if k in stats} or stats
        r["bytes"] = sum(v.get("downloaded_bytes", 0) for v in stats.get("methods", {}).values())
        r["requests"] = sum(v.get("count", 0) for v in stats.get("methods", {}).values())
    print(f"written:  {out}  {w} x {h} of {W} x {H}, window from column {x0}, line {y0}, {r['seconds']:.0f} s")
    if "bytes" in r:
        print(f"network:  {r['bytes'] / 1e6:.1f} MB in {r['requests']} requests")
    if noise:
        print(f"pixels where the noise was larger than the signal (set to 0): {clipped} of {valid} "
              f"({100 * clipped / max(valid, 1):.2f} %)")
    return r


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("product", help="the downloaded zip, an unpacked .SAFE folder, or /vsis3/eodata/.../<name>.SAFE")
    ap.add_argument("pol", type=str.upper, choices=["VV", "VH", "HH", "HV"])
    ap.add_argument("--out", required=True, help="the GeoTIFF to write")
    win = ap.add_mutually_exclusive_group()
    win.add_argument("--srcwin", nargs=4, type=int, metavar=("X", "Y", "W", "H"), help="only this piece of the image")
    win.add_argument("--bbox", nargs="*", type=float, metavar="DEG",
                     help="only the rows and columns that hold this box (west south east north); without numbers, "
                          "the sea box of the tutorial")
    ap.add_argument("--keep-noise", action="store_true", help="calibrate only, without removing the thermal noise")
    a = ap.parse_args()
    bbox = None
    if a.bbox is not None:
        if len(a.bbox) not in (0, 4):
            ap.error("--bbox takes no numbers or four")
        bbox = tuple(a.bbox) if a.bbox else BOX
    calibrate(a.product, a.pol, a.out, a.srcwin, bbox, a.keep_noise)


if __name__ == "__main__":
    sys.exit(main())
