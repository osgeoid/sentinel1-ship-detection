"""Check that the pipeline is still the one frozen for a milestone test, or write a new freeze record.

Before the scenes of a test are opened, every setting of the pipeline is written down in `checks/<milestone>_frozen.json`
together with a fingerprint (SHA-256) of each script and input file the pipeline runs. The settings are the scripts'
defaults, so the fingerprints cover them too. During the test this script tells whether anything has changed since:

    python tools/check_frozen.py checks/M2_frozen.json            # check: exit 1 if a file differs
    python tools/check_frozen.py checks/M2_frozen.json --write    # write the fingerprints of the files listed

Line endings are made \\n before hashing, so a checkout on another system gives the same fingerprint.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("record", help="checks/<milestone>_frozen.json")
    ap.add_argument("--write", action="store_true", help="write the fingerprints into the record")
    a = ap.parse_args()
    path = Path(a.record)
    record = json.loads(path.read_text(encoding="utf-8"))
    files = record["files"]
    if a.write:
        record["files"] = {name: fingerprint(ROOT / name) for name in files}
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"written: {len(files)} fingerprints into {path}")
        return
    changed = [name for name, digest in files.items() if not (ROOT / name).exists() or fingerprint(ROOT / name) != digest]
    for name in files:
        print(f"  {'CHANGED' if name in changed else 'same   '}  {name}")
    if changed:
        print(f"{len(changed)} of {len(files)} files differ from the freeze of {record['frozen']}: results are not of the "
              "frozen pipeline; see the rules in the record")
        sys.exit(1)
    print(f"all {len(files)} files as frozen on {record['frozen']}")


if __name__ == "__main__":
    main()
