"""An image model trained on the expert-labelled tiles of Global Fishing Watch, and the image crops it is tested on.

Chapter 5, section 10 asks whether better labels make the learning help. Global Fishing Watch published the tiles it
trained its vessel presence model on (Paolo et al. 2024, figshare doi 10.6084/m9.figshare.24309469, file
detection_tiles.zip, 142,908,413 bytes): 11,965 Sentinel-1 tiles of 80 by 80 pixels, bands VH and VV, each labelled
vessel present or not. Figshare states no licence for them, so they are not in this repository: download them and
give the folder `detection_tiles_v4.zarr` as `gfw_tiles` in config.yml or in GFW_TILES.

Their values are integers 0 to 255. Nothing published says how they were scaled; Chapter 5 measures it from the
speckle of open sea, whose spread in dB is the same in both products: about 7.9 units per dB in VV (UNITS_PER_DB;
matching the deciles of objects instead gives 6 to 13), and pixels of about 10 m, as ours. The model works on the centre of a tile minus
its background, so the offset of the scaling does not matter, only its slope.

The model: logistic regression on the 32 by 32 pixel centre (320 m) of each tile, both bands, minus the median of the
outer ring of the tile, trained on the GFW training split turned and mirrored 8 ways.

Build the crops of the test scenes once (needs the scene folders of the five test scenes, H:/temp/s1-data/m2):

    python tools/image_model.py --build --m2 H:/temp/s1-data/m2 --out inputs/ml/image_crops.npz
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
TILE, HALF = 80, 16          # GFW tiles are 80 x 80; the model sees the centre 32 x 32
RING = 10                    # the outer 10 rows top and bottom are the background
UNITS_PER_DB = 7.9           # GFW tile units per dB, from the speckle of open sea (Chapter 5, section 10)
FLOOR = 1e-4                 # linear sigma0 below this (noise removed to zero) is set to it, -40 dB


def _ring(t: np.ndarray) -> np.ndarray:
    """Median per band of the outer rows of tiles (n, 80, 80, 2)."""
    n = len(t)
    return np.median(np.concatenate([t[:, :RING].reshape(n, -1, 2), t[:, -RING:].reshape(n, -1, 2)], 1), 1)


def gfw_features(t: np.ndarray) -> np.ndarray:
    """GFW tiles (n, 80, 80, 2), in their units, to model inputs (n, 2048)."""
    t = np.asarray(t, np.float32)
    c = t[:, 40 - HALF:40 + HALF, 40 - HALF:40 + HALF, :] - _ring(t)[:, None, None, :]
    return c.reshape(len(t), -1) / 100


def our_features(centre_db: np.ndarray, background_db: np.ndarray, units_per_db: float = UNITS_PER_DB) -> np.ndarray:
    """Our crops: centre (n, 32, 32, 2) and background (n, 2), in dB, to the same model inputs."""
    c = (np.asarray(centre_db, np.float32) - np.asarray(background_db, np.float32)[:, None, None, :]) * units_per_db
    return c.reshape(len(c), -1) / 100


def cut(vv: np.ndarray, vh: np.ndarray, row: int, col: int):
    """An 80 x 80 tile of our linear sigma0 (noise removed), bands VH and VV as GFW, in dB: (centre, background)."""
    if row < 40 or col < 40 or row + 40 > vv.shape[0] or col + 40 > vv.shape[1]:
        return None
    t = 10 * np.log10(np.clip(np.stack([vh[row - 40:row + 40, col - 40:col + 40],
                                        vv[row - 40:row + 40, col - 40:col + 40]], -1), FLOOR, None))
    if not np.isfinite(t).any():
        return None
    t = np.nan_to_num(t, nan=float(np.nanmedian(t)))
    return t[40 - HALF:40 + HALF, 40 - HALF:40 + HALF, :], _ring(t[None])[0]


def robust_spread(a: np.ndarray) -> float:
    """1.4826 times the median absolute deviation: the standard deviation of a normal sample, robust to outliers."""
    a = np.asarray(a, float).ravel()
    return float(1.4826 * np.median(np.abs(a - np.median(a))))


def ring_values(band: np.ndarray) -> np.ndarray:
    """The pixels of the outer rows of one band (80 x 80)."""
    return np.r_[band[:RING].ravel(), band[-RING:].ravel()]


def blob_px(band: np.ndarray) -> float:
    """Length in pixels of the bright object at the centre of one band (80 x 80): 4 standard deviations along its
    long axis, of the pixels above half way from the background to the peak, joined to the centre."""
    from scipy import ndimage
    ring = np.r_[band[:RING].ravel(), band[-RING:].ravel()]
    bg = np.median(ring)
    lab, _ = ndimage.label(band > bg + 0.5 * (band[36:44, 36:44].max() - bg))
    c = lab[38:42, 38:42]
    c = c[c > 0]
    if c.size == 0:
        return np.nan
    yy, xx = np.nonzero(lab == np.bincount(c).argmax())
    return float(4 * np.sqrt(np.linalg.eigvalsh(np.cov(np.vstack([yy, xx])))[-1])) if len(yy) > 1 else np.nan


SHAPE = ["sharp_vv", "sharp_vh", "area_px", "length_px", "elongation", "fill", "peak_offset_px", "corr_vh_vv",
         "sea_grain_vv", "sea_grain_vh", "clutter_px"]


def shape_numbers(c: np.ndarray) -> list[float]:
    """The 11 shape numbers (SHAPE) of one crop. c: (32, 32, 2) contrast in dB (centre minus background), band 0 VH,
    band 1 VV. Peak sharpness against its 8 neighbours, the VV blob above half the peak (area, length, elongation,
    fill of its ellipse), the distance between the VV and VH peaks, how well VH and VV agree in the inner 12 x 12,
    the spread of the sea around it, and how many other bright pixels lie in the crop."""
    from scipy import ndimage
    vv, vh = c[..., 1], c[..., 0]
    inner = np.zeros((32, 32), bool)
    inner[10:22, 10:22] = True
    out = {}
    for name, b in (("vv", vv), ("vh", vh)):
        i, j = np.unravel_index(np.argmax(np.where(inner, b, -np.inf)), b.shape)
        nb = b[max(i - 1, 0):i + 2, max(j - 1, 0):j + 2]
        out["sharp_" + name] = float(b[i, j] - (nb.sum() - b[i, j]) / (nb.size - 1))
        out["pk_" + name] = (i, j)
    i, j = out.pop("pk_vv")
    k, l = out.pop("pk_vh")
    out["peak_offset_px"] = float(np.hypot(i - k, j - l))
    peak = vv[i, j]
    lab, _ = ndimage.label(vv > max(peak / 2, 1.0))
    m = lab == lab[i, j] if lab[i, j] else np.zeros_like(lab, bool)
    yy, xx = np.nonzero(m)
    out["area_px"] = float(m.sum())
    if len(yy) > 1:
        ev = np.clip(np.linalg.eigvalsh(np.cov(np.vstack([yy, xx]))), 0.08, None)
        out["length_px"] = float(4 * np.sqrt(ev[-1]))
        out["elongation"] = float(np.sqrt(ev[-1] / ev[0]))
        out["fill"] = float(m.sum() / (np.pi * 4 * np.sqrt(ev[0] * ev[-1])))
    else:
        out["length_px"], out["elongation"], out["fill"] = 1.0, 1.0, 1.0
    a, b = vv[inner], vh[inner]
    out["corr_vh_vv"] = float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else 0.0
    out["sea_grain_vv"] = robust_spread(vv[~inner])
    out["sea_grain_vh"] = robust_spread(vh[~inner])
    out["clutter_px"] = float(((lab > 0) & ~m & (vv > max(peak / 2, 1.0))).sum())
    return [out[k] for k in SHAPE]


def open_gfw(path):
    """The GFW tiles and their index of splits (zarr groups)."""
    import zarr
    return zarr.open_group(str(path), mode="r"), zarr.open_group(str(path) + ".index", mode="r")


def eight_ways(t: np.ndarray):
    """The 4 turns of tiles (n, 80, 80, 2), each also mirrored."""
    for k in range(4):
        r = np.rot90(t, k, axes=(1, 2))
        yield r
        yield r[:, :, ::-1]


def train(path, extra_x: np.ndarray | None = None, extra_y: np.ndarray | None = None, extra_weight: float = 1.0):
    """Logistic regression on the GFW training split (8 ways), plus optional rows of our own.

    Returns the model and, for the GFW test split, the labels and the model's p."""
    from sklearn.linear_model import LogisticRegression
    g, ix = open_gfw(path)
    tr, te = np.sort(ix["train/all/train"][:]), np.sort(ix["test/base"][:])
    y = g["presence"][:].astype(int)
    t = g["tiles"].oindex[tr].astype(np.float32)
    x = np.concatenate([gfw_features(r) for r in eight_ways(t)])
    yy = np.tile(y[tr], 8)
    w = np.ones(len(yy))
    if extra_x is not None:
        x, yy = np.concatenate([x, extra_x]), np.concatenate([yy, extra_y])
        w = np.concatenate([w, np.full(len(extra_y), extra_weight)])
    model = LogisticRegression(C=0.01, max_iter=3000).fit(x, yy, sample_weight=w)
    p_test = model.predict_proba(gfw_features(g["tiles"].oindex[te]))[:, 1]
    return model, y[te], p_test


def build(m2: Path, out: Path) -> None:
    """Crops of the rows of inputs/ml/training.csv and of the points judged in checks/ML_crops, five test scenes."""
    from osgeo import gdal
    gdal.UseExceptions()
    rows = []
    with open(ROOT / "inputs" / "ml" / "training.csv", encoding="utf-8") as f:
        rows += [("table", i, r["scene"], float(r["x"]), float(r["y"])) for i, r in enumerate(csv.DictReader(f))]
    with open(ROOT / "checks" / "ML_crops" / "key.csv", encoding="utf-8") as f:
        rows += [("judged", int(r["crop"][1:]), r["scene"], float(r["x"]), float(r["y"]))
                 for r in csv.DictReader(f) if r["kind"] == "point"]
    keep, centre, background = [], [], []
    for s in sorted({r[2] for r in rows}):
        ds = gdal.Open(str(m2 / s / "utm_sigma0_VV.tif"))
        gt = ds.GetGeoTransform()
        vv = ds.ReadAsArray().astype(np.float32)
        vh = gdal.Open(str(m2 / s / "utm_sigma0_VH.tif")).ReadAsArray().astype(np.float32)
        for r in (r for r in rows if r[2] == s):
            c = cut(vv, vh, int((r[4] - gt[3]) / gt[5]), int((r[3] - gt[0]) / gt[1]))
            if c is not None:
                keep.append(r)
                centre.append(np.round(c[0] * 10).astype(np.int16))
                background.append(c[1])
    np.savez_compressed(out, set=np.array([r[0] for r in keep]), index=np.array([r[1] for r in keep]),
                        scene=np.array([r[2] for r in keep]), x=np.array([r[3] for r in keep]),
                        y=np.array([r[4] for r in keep]), centre_db10=np.array(centre),
                        background_db=np.array(background, np.float32))
    print(f"{out}: {len(keep)} crops of {len(rows)} rows ({len(rows) - len(keep)} too near an edge)")


def load_crops(path=ROOT / "inputs" / "ml" / "image_crops.npz") -> dict:
    """The stored crops; centre in dB."""
    d = dict(np.load(path))
    d["centre_db"] = d.pop("centre_db10").astype(np.float32) / 10
    return d


def shape_forest(exclude: str | None = None):
    """The shape score of Chapter 5, section 11: a random forest with the settings of section 6, trained on every row
    of inputs/ml/training.csv that has a stored crop, on log10 of the score and the 11 shape numbers. `exclude` leaves
    out the rows of one scene (yyyymmdd), so a test scene is never scored by a forest that saw its labels."""
    from sklearn.ensemble import RandomForestClassifier
    with open(ROOT / "inputs" / "ml" / "training.csv", encoding="utf-8") as f:
        table = list(csv.DictReader(f))
    cr = load_crops()
    tb = (cr["set"] == "table") & (cr["scene"] != (exclude or ""))
    c = cr["centre_db"][tb] - cr["background_db"][tb][:, None, None, :]
    x = np.c_[[float(table[i]["log10_max_z"]) for i in cr["index"][tb]], [shape_numbers(k) for k in c]]
    y = np.array([int(table[i]["label"]) for i in cr["index"][tb]])
    forest = RandomForestClassifier(n_estimators=500, min_samples_leaf=2, class_weight="balanced", random_state=0)
    return forest.fit(x, y)


def shape_score(forest, vv: np.ndarray, vh: np.ndarray, gt, points) -> np.ndarray:
    """The shape score of points [(x, y, max_z), ...] of one scene, from its linear sigma0 on the UTM grid (gt its
    geotransform). NaN where the point is too near the edge for a crop."""
    rows, idx = [], []
    for k, (x, y, z) in enumerate(points):
        c = cut(vv, vh, int((y - gt[3]) / gt[5]), int((x - gt[0]) / gt[1]))
        if c is not None:  # the centre at 0.1 dB, as the stored crops
            rows.append([np.log10(z)] + shape_numbers(np.round(c[0] * 10) / 10 - c[1][None, None, :]))
            idx.append(k)
    p = np.full(len(points), np.nan)
    if rows:
        p[idx] = forest.predict_proba(np.array(rows))[:, 1]
    return p


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", action="store_true", help="write the crops of the five test scenes")
    ap.add_argument("--m2", type=Path, required=True, help="the folder of the five test scene folders")
    ap.add_argument("--out", type=Path, default=ROOT / "inputs" / "ml" / "image_crops.npz")
    a = ap.parse_args()
    if a.build:
        build(a.m2, a.out)
