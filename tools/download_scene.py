"""Download one Sentinel-1 scene from the Copernicus Data Space Ecosystem (CDSE), and say how long it took.

This is step 2 of the pipeline. Searching needs no account, downloading does (claims S7). The login is CDSE_USERNAME and
CDSE_PASSWORD, taken from the first of these that has them:
1. environment variables (in the workflow they come from GitHub secrets);
2. the file .env in the root of the repository (copy .env.example; .env is in .gitignore and never committed);
3. a question in the terminal, where the password is not shown while it is typed.
The login is never given on the command line, so it does not end up in the shell history, and it is never printed.

Examples (any terminal: cmd, PowerShell or bash):
    python tools/download_scene.py malacca --out C:\\s1-data
    python tools/download_scene.py --id S1D_IW_GRDH_1SDV_..._COG --out C:\\s1-data

Without --id it takes the newest scene over the area of the last 30 days. Keep --out outside OneDrive: one scene is
about 1 GB (ledger L3). A scene that is already complete in --out is not downloaded again.
"""
import argparse
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from env_file import load_env
from search_scenes import AREAS, post, search

TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
TRUSTED = ".dataspace.copernicus.eu"  # the token is only ever sent to hosts that end in this
CHUNK = 8 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects by hand, so the token is never sent to a host we did not check."""

    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def token() -> str:
    load_env()
    user, pw = os.environ.get("CDSE_USERNAME"), os.environ.get("CDSE_PASSWORD")
    if (not user or not pw) and sys.stdin.isatty():
        print("CDSE_USERNAME and CDSE_PASSWORD are not set, nor in .env, so the login is asked for here.")
        try:
            user = user or input("CDSE e-mail: ").strip()
            pw = pw or getpass.getpass("CDSE password (not shown): ")
        except (EOFError, KeyboardInterrupt):
            user = pw = None
    if not user or not pw:
        raise SystemExit("no CDSE login: put CDSE_USERNAME and CDSE_PASSWORD in .env (see .env.example), "
                         "set them as environment variables, or run the script in a terminal")
    data = urllib.parse.urlencode({"grant_type": "password", "username": user, "password": pw,
                                   "client_id": "cdse-public"}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=data), timeout=60) as r:
            return json.load(r)["access_token"]
    except urllib.error.HTTPError as e:
        raise SystemExit(f"login refused: HTTP {e.code}. Check the e-mail and password of the CDSE account") from None


def find(scene_id: str | None, area: str | None) -> dict:
    """The catalogue entry of one scene: the one named, or the newest over the area."""
    if scene_id:
        page = post({"collections": ["sentinel-1-grd"], "ids": [scene_id], "limit": 1})
        if not page["features"]:
            raise SystemExit(f"no scene with id {scene_id}")
        return page["features"][0]
    lon, lat = AREAS[area]
    now = datetime.now(timezone.utc)
    items = search(lon, lat, (now - timedelta(days=30)).strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d"))
    if not items:
        raise SystemExit(f"no scene over {area} in the last 30 days")
    return items[-1]


def get(url: str, tok: str, start: int = 0):
    """Open a download, following up to 5 redirects; the token goes only to CDSE hosts."""
    for _ in range(6):
        host = urllib.parse.urlparse(url).hostname or ""
        req = urllib.request.Request(url)
        if host.endswith(TRUSTED):
            req.add_header("Authorization", f"Bearer {tok}")
        if start:
            req.add_header("Range", f"bytes={start}-")
        try:
            return OPENER.open(req, timeout=120)
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308):
                url = urllib.parse.urljoin(url, e.headers["Location"])
                continue
            if e.code == 416:
                return e  # asked for bytes past the end: the caller checks whether the file is already whole
            raise SystemExit(f"download refused by {host}: HTTP {e.code}") from None
    raise SystemExit("too many redirects")


def total(r) -> int | None:
    """The size of the whole file as the server states it, from Content-Range or Content-Length."""
    cr = r.headers.get("Content-Range", "")
    if "/" in cr and cr.rsplit("/", 1)[1].isdigit():
        return int(cr.rsplit("/", 1)[1])
    cl = r.headers.get("Content-Length")
    return int(cl) if cl and cl.isdigit() and r.status == 200 else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("area", nargs="?", choices=sorted(AREAS), default="malacca")
    ap.add_argument("--id", help="the catalogue id of one scene, instead of the newest")
    ap.add_argument("--out", required=True, help="folder for the zip; keep it outside OneDrive")
    ap.add_argument("--no-test", action="store_true", help="skip reading the zip back to test it")
    a = ap.parse_args()

    item = find(a.id, a.area)
    p = item["properties"]
    size = p.get("_private", {}).get("product_size")
    url = item["assets"]["Product"]["href"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{item['id']}.zip"
    print(f"scene:    {item['id']}")
    print(f"taken:    {p['datetime']}  {p.get('platform')}  {p.get('sat:orbit_state')}  orbit {p.get('sat:relative_orbit')}")
    # The catalogue's product_size is close to, but not the same as, the size of the zip that is sent
    # (9,256 bytes smaller for the scene of 2026-12-07), so it is shown only; the server's own figure decides.
    print(f"size:     {size / 1e6:.1f} MB in the catalogue" if size else "size:     not in the catalogue")
    print(f"file:     {target}")

    if target.exists():  # a zip is renamed from .part only once it is whole
        print("already complete, not downloaded again")
    else:
        part = target.with_suffix(".zip.part")
        done = part.stat().st_size if part.exists() else 0
        t0 = time.perf_counter()
        r = get(url, token(), done)
        whole = total(r)
        if r.status == 416:
            r.close()
            if whole != done:
                raise SystemExit(f"the server has {whole} bytes, the partial file {done}; delete {part} and run again")
            part.replace(target)
            print(f"the partial file was already whole ({done} bytes)")
            r = None
        elif done and r.status != 206:
            done = 0  # the server ignored the range: start again
    if not target.exists():
        with r, open(part, "ab" if done else "wb") as f:
            got = done
            last = t0
            while chunk := r.read(CHUNK):
                f.write(chunk)
                got += len(chunk)
                if time.perf_counter() - last > 10:
                    last = time.perf_counter()
                    print(f"  {got / 1e6:8.0f} MB  {(got - done) / 1e6 / (last - t0):5.1f} MB/s", flush=True)
        secs = time.perf_counter() - t0
        if whole and got != whole:
            raise SystemExit(f"incomplete: {got} of {whole} bytes; run again to continue")
        part.replace(target)
        print(f"download: {(got - done) / 1e6:.1f} MB in {secs:.0f} s, {(got - done) / 1e6 / secs:.1f} MB/s")

    if not a.no_test:
        t0 = time.perf_counter()
        with zipfile.ZipFile(target) as z:
            bad = z.testzip()
            names = z.namelist()
        if bad:
            raise SystemExit(f"damaged zip: {bad}")
        tiffs = [n for n in names if n.endswith((".tiff", ".tif"))]
        print(f"zip test: ok, {len(names)} files, {len(tiffs)} images, {time.perf_counter() - t0:.0f} s")
        for n in tiffs:
            print(f"  {n}")


if __name__ == "__main__":
    sys.exit(main())
