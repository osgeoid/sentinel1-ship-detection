"""Build the final labels of one M2 scene from its anchored marks and the review of flagged marks.

Usage:
  python tools/label_final.py anchored.csv review.csv tiles.csv --out final.csv

anchored.csv comes from tools/label_anchor.py. review.csv has the header
tile,cell,decision,reason, one row per mark that was looked at again; decision is one of
  withdrawn               the mark is dropped
  corrected to uncertain  the mark is kept with class uncertain
  merged with <cell>      the mark is dropped: same object as the mark in <cell>
  kept                    the mark is kept as it was (not in the protocol; see ledger L35)
Every flagged mark must have a review row, and every review row must match a mark.

final.csv: tile, cell, class, x, y (map coordinates of the anchor pixel), z_vv, z_vh,
bright_share of the tile (from tiles.csv, for the calm and bright sea split), and
source (first or reviewed).
"""
import argparse
import csv
import sys


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("anchored")
    ap.add_argument("review")
    ap.add_argument("tiles")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.tiles, newline="", encoding="utf-8") as f:
        bright = {r["tile"]: r["bright_share"] for r in csv.DictReader(f)}
    with open(args.review, newline="", encoding="utf-8") as f:
        review = {(r["tile"], r["cell"]): r["decision"] for r in csv.DictReader(f)}
    with open(args.anchored, newline="", encoding="utf-8") as f:
        marks = [r for r in csv.DictReader(f) if r["class"] != "none"]

    seen = set()
    out = []
    counts = {"kept": 0, "withdrawn": 0, "corrected": 0, "merged": 0, "kept after flag": 0}
    for m in marks:
        key = (m["tile"], m["cell"])
        if key in seen:
            raise SystemExit(f"two marks in {key}")
        seen.add(key)
        decision = review.get(key)
        if m["flag"] and decision is None:
            raise SystemExit(f"flagged mark {key} has no review row")
        if decision is None:
            cls, source = m["class"], "first"
            counts["kept"] += 1
        elif decision == "withdrawn":
            counts["withdrawn"] += 1
            continue
        elif decision.startswith("merged with "):
            other = (m["tile"], decision[len("merged with "):])
            if other not in {(x["tile"], x["cell"]) for x in marks}:
                raise SystemExit(f"{key} merged with {other}, which is not a mark")
            counts["merged"] += 1
            continue
        elif decision == "corrected to uncertain":
            cls, source = "uncertain", "reviewed"
            counts["corrected"] += 1
        elif decision == "kept":
            # not in the protocol's list (corrected or withdrawn); offered to labeller 2 and reported (ledger L35)
            cls, source = m["class"], "kept after flag"
            counts["kept after flag"] += 1
        else:
            raise SystemExit(f"{key}: unknown decision {decision!r}")
        out.append({"tile": m["tile"], "cell": m["cell"], "class": cls, "x": m["x"], "y": m["y"],
                    "z_vv": m["z_vv"], "z_vh": m["z_vh"], "bright_share": bright[m["tile"]], "source": source})
    extra = set(review) - seen
    if extra:
        raise SystemExit(f"review rows without a mark: {sorted(extra)}")

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()) if out else
                           ["tile", "cell", "class", "x", "y", "z_vv", "z_vh", "bright_share", "source"])
        w.writeheader()
        w.writerows(out)
    nt = sum(1 for r in out if r["class"] == "target")
    print(f"{len(marks)} marks: kept {counts['kept']}, corrected to uncertain {counts['corrected']}, "
          f"withdrawn {counts['withdrawn']}, merged {counts['merged']}, kept after flag {counts['kept after flag']}; "
          f"final {len(out)} "
          f"({nt} target, {len(out) - nt} uncertain) -> {args.out}")


if __name__ == "__main__":
    sys.exit(main())
