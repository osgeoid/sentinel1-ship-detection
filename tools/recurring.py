"""Points at places that recur across scenes (probable fixed structures; decisions.md D7, M2 audit A7).

Usage:
  python tools/recurring.py --scenes 20260704 20261113 ... --points "H:/temp/s1-data/m2/{scene}/targets.gpkg"
      [--radius 150] [--key checks/M2_crops/key.csv --marks checks/M2_crops/marks_standin.csv checks/M2_crops/marks_labeller2.csv]
      [--labels "checks/M2_labels/{scene}/final.csv" --tiles "checks/M2_labels/{scene}/tiles.csv"]

A point recurs when a point of another scene lies within --radius metres. Prints the count of recurring points and,
for each, on how many scenes its place has a point. With --key and --marks: how the precision crop labellers judged
recurring and other points (crops matched to points by position, rounded to 1 m). With --labels and --tiles: how many
found targets of the tile labels lie within --radius + 100 m of a point of another scene.
"""
import argparse
import collections
import csv

import numpy as np

import score_m2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", nargs="+", required=True)
    ap.add_argument("--points", required=True)
    ap.add_argument("--radius", type=float, default=150.0)
    ap.add_argument("--key")
    ap.add_argument("--marks", nargs=2)
    ap.add_argument("--labels")
    ap.add_argument("--tiles")
    a = ap.parse_args()

    P = [(sc, x, y) for sc in a.scenes for x, y in score_m2.read_points(a.points.format(scene=sc))]
    xy = np.array([(p[1], p[2]) for p in P])
    S = np.array([p[0] for p in P])
    d = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    nsc = np.array([len(set(S[d[i] <= a.radius])) for i in range(len(P))])
    rec = nsc >= 2
    print(f"{len(P)} points; {rec.sum()} within {a.radius:.0f} m of a point of another scene")
    print("  by number of scenes at the place:", dict(sorted(collections.Counter(nsc[rec].tolist()).items())))

    if a.key and a.marks:
        m = [{r[0]: r[1] for r in csv.reader(open(f, encoding="utf-8"))} for f in a.marks]
        idx = {(P[i][0], round(P[i][1]), round(P[i][2])): i for i in range(len(P))}
        c = collections.Counter()
        for k in csv.DictReader(open(a.key, encoding="utf-8")):
            if k["kind"] != "point":
                continue
            i = idx.get((k["scene"], round(float(k["x"])), round(float(k["y"]))))
            if i is None:
                c["not matched by position"] += 1
                continue
            both = all(mm[k["crop"]] == "target" for mm in m)
            c[("recurring" if rec[i] else "other", "target by both" if both else "not")] += 1
        for kind in ("recurring", "other"):
            t, n = c[(kind, "target by both")], c[(kind, "target by both")] + c[(kind, "not")]
            print(f"  {kind:9s} points called target by both crop labellers: {t} of {n}")
        print(f"  crops not matched to a point by position: {c['not matched by position']}")

    if a.labels and a.tiles:
        n = f = 0
        for sc in a.scenes:
            tiles = {t["tile"]: t for t in score_m2.read_csv(a.tiles.format(scene=sc))}
            pts = score_m2.read_points(a.points.format(scene=sc))
            labs = [r for r in score_m2.read_csv(a.labels.format(scene=sc)) if r["class"] == "target"]
            found, _ = score_m2.find(labs, pts, tiles, 200.0)
            for i in found:
                dd = np.hypot(xy[:, 0] - float(labs[i]["x"]), xy[:, 1] - float(labs[i]["y"]))
                f += 1
                n += bool(set(S[dd <= a.radius + 100]) - {sc})
        print(f"  found targets with a point of another scene within {a.radius + 100:.0f} m: {n} of {f}")


if __name__ == "__main__":
    main()
