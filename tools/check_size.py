"""Warn about large notebooks before they reach the repository's history.

Usage: python tools/check_size.py

Chapter notebooks are committed with their outputs, and every figure is stored inside the file. Each
commit of a changed notebook adds its full size to the history for good, so a few large ones make the
repository slow to clone. Above WARN_MB this prints a warning; above FAIL_MB it exits 1, which stops
tools/site.py and the publishing workflow.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WARN_MB, FAIL_MB = 5, 20


def main() -> None:
    worst = 0
    for nb in sorted(ROOT.glob("[ei][nd]/*.ipynb")):
        mb = nb.stat().st_size / 1e6
        if mb > FAIL_MB:
            print(f"check_size: {nb.relative_to(ROOT).as_posix()} is {mb:.1f} MB, above the {FAIL_MB} MB limit")
            worst = 2
        elif mb > WARN_MB:
            print(f"check_size: warning: {nb.relative_to(ROOT).as_posix()} is {mb:.1f} MB (above {WARN_MB} MB); "
                  "smaller figures (lower dpi or size) keep the repository light")
            worst = max(worst, 1)
    if worst < 2:
        print("check_size: ok")
    sys.exit(1 if worst == 2 else 0)


if __name__ == "__main__":
    main()
