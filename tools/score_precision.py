"""Score the precision crops of M2 (`tools/label_crops.py`) against their key.

Usage:
  python tools/score_precision.py key.csv marks1.csv [marks2.csv]

marks files: crop,class,note with class target, uncertain or nothing, one row per crop.
For the detector's points: precision = share of points whose central cell holds a target, for target only and
target plus uncertain, per labeller and for both (both said so) and either; with a 95 % Clopper-Pearson interval;
all scenes and per scene. For the decoys the same shares, which say how often a labeller calls random sea a target.
"""
import csv
import sys

from scipy.stats import beta


def cp(k, n):
    if n == 0:
        return float("nan"), float("nan")
    return (0.0 if k == 0 else beta.ppf(0.025, k, n - k + 1)), (1.0 if k == n else beta.ppf(0.975, k + 1, n - k))


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    if rows[0][:2] != ["crop", "class"]:
        raise SystemExit(f"{path}: header {rows[0]}")
    out = {}
    for n, r in enumerate(rows[1:], start=2):
        if not r:
            continue
        if len(r) > len(rows[0]):
            raise SystemExit(f"{path} line {n}: {len(r)} fields (comma in a note?)")
        if r[1] not in ("target", "uncertain", "nothing"):
            raise SystemExit(f"{path} line {n}: class {r[1]!r}")
        if r[0] in out:
            raise SystemExit(f"{path} line {n}: {r[0]} twice")
        out[r[0]] = r[1]
    return out


def main():
    key = list(csv.DictReader(open(sys.argv[1], newline="", encoding="utf-8")))
    marks = [read(p) for p in sys.argv[2:]]
    for i, m in enumerate(marks, 1):
        missing = [k["crop"] for k in key if k["crop"] not in m]
        if missing:
            raise SystemExit(f"labeller {i}: {len(missing)} crops without a row, e.g. {missing[:5]}")
    scenes = sorted({k["scene"] for k in key})
    for classes in (("target",), ("target", "uncertain")):
        print(f"== {' plus '.join(classes)}")
        whos = [(f"labeller {i}", lambda c, i=i: marks[i - 1][c] in classes) for i in range(1, len(marks) + 1)]
        if len(marks) == 2:
            whos += [("both", lambda c: marks[0][c] in classes and marks[1][c] in classes),
                     ("either", lambda c: marks[0][c] in classes or marks[1][c] in classes)]
        for kind in ("point", "decoy"):
            for name, yes in whos:
                for sc in ["all"] + scenes:
                    sel = [k["crop"] for k in key if k["kind"] == kind and sc in ("all", k["scene"])]
                    n, kk = len(sel), sum(yes(c) for c in sel)
                    lo, hi = cp(kk, n)
                    print(f"  {kind:5s} {name:10s} {sc:8s} {kk:3d} of {n:3d}  share {kk / n:.3f}  95 % CI {lo:.3f} to {hi:.3f}")
    if len(marks) == 2:
        same = sum(marks[0][k["crop"]] == marks[1][k["crop"]] for k in key)
        print(f"labellers give the same class on {same} of {len(key)} crops")


if __name__ == "__main__":
    main()
