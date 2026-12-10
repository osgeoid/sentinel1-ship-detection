"""Build or preview the website. Use this instead of calling quarto directly.

  python tools/site.py render                 prepare, check notebook sizes, render to _site/, check the site
  python tools/site.py preview                prepare, then quarto preview (live reload while you write)
  python tools/site.py render --outside DIR   the same render in a copy of the project at DIR

render also adds the web map with tools/webmap.py, which needs GDAL's Python bindings (the chapters' environment).

Quarto lists the project's pages before it runs any of its own hooks, so the generated pages (menus,
placeholders, sources) must exist first: that is what tools/prepare.py does, and why this wrapper exists.

--outside is for a project kept in a cloud-synced folder (OneDrive, Dropbox, Google Drive). Quarto writes
_site/ and its cache .quarto/ inside the project, and a sync client uploading thousands of small files
while Quarto rewrites them is slow at best. DIR must be outside the synced folder; it is overwritten.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {"_site", ".quarto", ".git", "temp", "__pycache__", ".ipynb_checkpoints"}


def run(cmd: list, cwd: Path) -> None:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    r = subprocess.run(cmd, cwd=cwd)
    if r.returncode:
        sys.exit(r.returncode)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["render", "preview"])
    ap.add_argument("--outside", metavar="DIR", help="render in a copy of the project at DIR")
    args = ap.parse_args()

    quarto = shutil.which("quarto")
    if not quarto:
        sys.exit("quarto is not on PATH: install it from https://quarto.org/docs/get-started/")

    here = ROOT
    if args.outside:
        here = Path(args.outside).resolve()
        if here == ROOT or ROOT in here.parents:
            sys.exit("--outside must be a folder outside the project")
        for sub in ("en", "id", "assets", "tools"):          # drop pages deleted since the last copy
            shutil.rmtree(here / sub, ignore_errors=True)
        shutil.copytree(ROOT, here, dirs_exist_ok=True, ignore=lambda d, names: [n for n in names if n in SKIP])
        print(f"copied the project to {here}")

    py = sys.executable
    run([py, "tools/prepare.py"], here)
    run([py, "tools/check_size.py"], here)
    if args.action == "preview":
        run([quarto, "preview"], here)
        return
    run([quarto, "render"], here)
    # This tutorial's web map (en/map/, id/map/, data/) is not a Quarto page: tools/webmap.py builds its data from the
    # history and copies it into the rendered site, before the check, so the links to it are checked too.
    run([py, "tools/webmap.py", "--site", "_site"], here)
    run([py, "tools/check_site.py", "_site"], here)
    print(f"site: {here / '_site' / 'index.html'}")


if __name__ == "__main__":
    main()
