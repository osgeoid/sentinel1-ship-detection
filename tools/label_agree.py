"""Compare two sets of tile marks: the repeat test and the second labeller (M2).

Usage:
  python tools/label_agree.py A.csv B.csv [--key repeat.csv] [--tiles T1,T2,...]

A and B are marks files with the header tile,cell,class,note (one row per mark, or
"Tn,,none,..." for a tile with nothing). With --key, the tiles of B are renamed
through the key file (columns repeat,tile), so repeat marks R1..R10 can be compared
with the first marks of the same tiles; only the tiles in the key are compared.

Reports, for the tiles compared:
- per tile, whether each set has a target mark, and whether it has any mark;
  agreement and Cohen's kappa for both;
- marks matched one to one when in the same tile and in the same or a neighbouring
  cell (the scoring rule of checks/M2_labelling.md), nearest first; for target
  marks and for all marks.
"""
import argparse
import csv
import sys


def read_marks(path, rename=None):
    """Return {tile: [(row, col, cls), ...]} with every tile that has a row."""
    marks = {}
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        if header[:3] != ["tile", "cell", "class"]:
            raise SystemExit(f"{path}: header is {header}, expected tile,cell,class,note")
        for n, row in enumerate(reader, start=2):
            if not row:
                continue
            if len(row) > len(header):
                raise SystemExit(f"{path} line {n}: {len(row)} fields, header has {len(header)} (comma in a note?)")
            tile, cell, cls = row[0], row[1], row[2]
            if rename is not None:
                if tile not in rename:
                    raise SystemExit(f"{path} line {n}: {tile} is not in the key")
                tile = rename[tile]
            marks.setdefault(tile, [])
            if cls == "none":
                continue
            if cls not in ("target", "uncertain"):
                raise SystemExit(f"{path} line {n}: class {cls!r}")
            r, c = "ABCDEFGHIJ".index(cell[0]), int(cell[1:])
            marks[tile].append((r, c, cls))
    return marks


def kappa(a, b):
    """Cohen's kappa for two lists of booleans."""
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return po, (float("nan") if pe == 1 else (po - pe) / (1 - pe))


def match(ma, mb):
    """One-to-one matching of marks within one cell (Chebyshev distance <= 1), nearest first."""
    pairs = sorted(
        (max(abs(ra - rb), abs(ca - cb)), i, j)
        for i, (ra, ca, _) in enumerate(ma)
        for j, (rb, cb, _) in enumerate(mb)
        if max(abs(ra - rb), abs(ca - cb)) <= 1
    )
    used_a, used_b, out = set(), set(), []
    for _, i, j in pairs:
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            out.append((i, j))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--key", help="CSV repeat,tile to rename the tiles of B")
    args = ap.parse_args()

    rename = None
    if args.key:
        with open(args.key, newline="", encoding="utf-8") as f:
            rename = {r["repeat"]: r["tile"] for r in csv.DictReader(f)}
    A = read_marks(args.a)
    B = read_marks(args.b, rename)
    tiles = sorted(B if rename else set(A) | set(B), key=lambda t: int(t[1:]))
    missing = [t for t in tiles if t not in A or t not in B]
    if missing:
        raise SystemExit(f"tiles without a row in one of the files: {missing}")

    for name, pick in (("target", lambda m: [x for x in m if x[2] == "target"]), ("any mark", lambda m: m)):
        ta = [bool(pick(A[t])) for t in tiles]
        tb = [bool(pick(B[t])) for t in tiles]
        po, k = kappa(ta, tb)
        print(f"tiles with {name}: A {sum(ta)}, B {sum(tb)}, both {sum(x and y for x, y in zip(ta, tb))} "
              f"of {len(tiles)}; agreement {po:.3f}, kappa {k:.3f}")
        na = nb = nm = 0
        for t in tiles:
            ma, mb = pick(A[t]), pick(B[t])
            na, nb, nm = na + len(ma), nb + len(mb), nm + len(match(ma, mb))
        print(f"  {name} marks: A {na}, B {nb}, matched {nm} (A only {na - nm}, B only {nb - nm})")
    for t in tiles:
        if A[t] or B[t]:
            fa = " ".join(f"{'ABCDEFGHIJ'[r]}{c}:{cl[0]}" for r, c, cl in A[t]) or "-"
            fb = " ".join(f"{'ABCDEFGHIJ'[r]}{c}:{cl[0]}" for r, c, cl in B[t]) or "-"
            print(f"  {t}: A {fa} | B {fb}")


if __name__ == "__main__":
    sys.exit(main())
