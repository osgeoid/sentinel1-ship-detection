"""Decision D2: read only the sea box of a scene from the CDSE object storage, and compare with the downloaded zip.

For each polarisation the box is calibrated twice with tools/calibrate.py: once read in place over S3 (GDAL /vsis3/,
only the image tiles that the box needs), and once from the zip on disk, if one is given. The script reports time,
bytes and requests of the S3 reading, and checks that both ways give the same pixels.

The S3 keys come from the environment or from .env (CDSE_S3_ACCESS_KEY, CDSE_S3_SECRET_KEY; see .env.example).
CDSE allows 2000 S3 requests per minute and 4 connections at a time on a free account (claims S8).

    python tools/read_in_place.py --id S1D_IW_GRDH_1SDV_20261207T230336_..._COG --zip H:\\temp\\s1-data\\<name>.zip --out <folder>
    python tools/read_in_place.py --out <folder>          the newest scene over the box, S3 only
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from osgeo import gdal

from calibrate import BOX, calibrate
from download_scene import find

gdal.UseExceptions()


def s3_safe(item: dict) -> str:
    """The /vsis3/ path of the scene's .SAFE folder, from the catalogue entry."""
    href = item["assets"]["safe_manifest"]["href"]
    if not href.startswith("s3://") or not href.endswith("/manifest.safe"):
        raise SystemExit(f"unexpected manifest address: {href}")
    return "/vsis3/" + href[len("s3://"):-len("/manifest.safe")]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--id", help="the catalogue id of the scene; default the newest over the Malacca point")
    ap.add_argument("--zip", help="the same scene, downloaded, to compare with")
    ap.add_argument("--out", required=True, help="folder for the GeoTIFFs of the box")
    ap.add_argument("--pols", nargs="+", default=["VV", "VH"])
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    item = find(a.id, "malacca")
    if a.zip and item["id"] not in Path(a.zip).name:
        raise SystemExit(f"the zip is not the scene {item['id']}")
    safe = s3_safe(item)
    print(f"scene: {item['id']}\nS3:    {safe}\nbox:   west {BOX[0]} south {BOX[1]} east {BOX[2]} north {BOX[3]}\n")

    total_bytes = total_req = total_s3 = total_zip = 0
    for pol in a.pols:
        print(f"--- {pol}, read in place over S3")
        r = calibrate(safe, pol, str(out / f"box_{pol}_s3.tif"), bbox=BOX)
        total_bytes += r["bytes"]
        total_req += r["requests"]
        total_s3 += r["seconds"]
        share = r["window"][2] * r["window"][3] / (r["image"][0] * r["image"][1])
        print(f"          the window is {100 * share:.1f} % of the image")
        if a.zip:
            print(f"--- {pol}, from the zip on disk")
            z = calibrate(a.zip, pol, str(out / f"box_{pol}_zip.tif"), bbox=BOX)
            total_zip += z["seconds"]
            x = gdal.Open(r["out"]).ReadAsArray()
            y = gdal.Open(z["out"]).ReadAsArray()
            same = x.shape == y.shape and np.array_equal(x, y, equal_nan=True)
            print(f"          same pixels as over S3: {'yes' if same else 'NO'}")
            if not same:
                sys.exit("the two ways give different results")
        print()

    print(f"S3, all polarisations: {total_bytes / 1e6:.1f} MB in {total_req} requests, {total_s3:.0f} s "
          f"({total_req / max(total_s3, 1) * 60:.0f} requests per minute on average)")
    if a.zip:
        mb = Path(a.zip).stat().st_size / 1e6
        print(f"zip on disk: {mb:.0f} MB downloaded once (ledger L4), then the box in {total_zip:.0f} s")
        print(f"reading in place moved {100 * total_bytes / 1e6 / mb:.1f} % of the bytes of the whole zip")


if __name__ == "__main__":
    main()
