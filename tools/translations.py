"""Which chapters exist in which language, and which translations are out of date.

  python tools/translations.py                    list every chapter and the state of its translation
  python tools/translations.py start id/03-maps   copy the source chapter to id/ as a starting point
  python tools/translations.py stamp id/03-maps   record that id/03-maps is up to date with its source

A chapter's source is the language it is written in first (tutorial.yml: source-language, or the
chapter's own `source:`). Its translation carries `translated-from: <fingerprint>` in its front matter,
the fingerprint of the source when the translation was last brought up to date. The fingerprint covers
the source's text and code, not its outputs, so running a notebook again does not make its translation
stale; changing a sentence or a line of code does.

States: current, stale (the source changed since the stamp), unstamped (never stamped), and
missing (only one language exists; the website shows a placeholder page in the other).
`--strict` exits 1 when any translation is stale or unstamped.
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import LANGS, ROOT, chapters, fingerprint, rel, translation_status, write_notebook  # noqa: E402


def find(arg: str) -> tuple[dict, str]:
    """The chapter and language named by a path such as id/03-maps or id/03-maps.ipynb."""
    m = re.match(r"^(en|id)[\\/]([^\\/]+?)(\.ipynb|\.qmd)?$", arg)
    if not m:
        sys.exit(f"{arg}: give a chapter as en/<slug> or id/<slug>")
    lang, slug = m.group(1), m.group(2)
    for ch in chapters():
        if ch["slug"] == slug:
            return ch, lang
    sys.exit(f"{slug} is not listed in tutorial.yml")


def set_front_matter_key(path: Path, key: str, value: str) -> None:
    """Add or replace one `key: value` line in the front matter, leaving everything else as it is."""
    def edit(head: str) -> str:
        line = f"{key}: {value}"
        if re.search(rf"^{key}:.*$", head, re.M):
            return re.sub(rf"^{key}:.*$", line, head, count=1, flags=re.M)
        return head.rstrip("\n") + "\n" + line

    if path.suffix == ".ipynb":
        nb = json.loads(path.read_text(encoding="utf-8"))
        cell = nb["cells"][0] if nb["cells"] else None
        src = "".join(cell["source"]) if cell and isinstance(cell["source"], list) else (cell or {}).get("source", "")
        if not cell or cell["cell_type"] != "raw" or not src.lstrip().startswith("---"):
            sys.exit(f"{rel(path)}: the first cell must be a raw cell holding the front matter (--- ... ---)")
        m = re.match(r"^(\s*---\n)(.*?)(\n---\s*)$", src, re.S)
        cell["source"] = m.group(1) + edit(m.group(2)) + m.group(3)
        write_notebook(path, nb)
    else:
        text = path.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---", text, re.S)
        if not m:
            sys.exit(f"{rel(path)}: no front matter")
        path.write_text("---\n" + edit(m.group(1)) + "\n---" + text[m.end():], encoding="utf-8")


def report(strict: bool) -> None:
    bad = 0
    print(f"{'chapter':32} {'source':7} {'en':12} {'id':12}")
    for ch in chapters():
        s = translation_status(ch)
        state = {}
        for lang in LANGS:
            if not ch["files"][lang]:
                state[lang] = "missing"
            elif lang == ch["source"]:
                state[lang] = "source"
            else:
                state[lang] = s["status"]
                bad += s["status"] != "current"
        print(f"{ch['slug']:32} {ch['source']:7} {state['en']:12} {state['id']:12}")
    if strict and bad:
        sys.exit(f"{bad} translation(s) not current")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", nargs="?", choices=["list", "start", "stamp"], default="list")
    ap.add_argument("chapter", nargs="?", help="en/<slug> or id/<slug>")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    if args.action == "list":
        report(args.strict)
        return
    if not args.chapter:
        sys.exit(f"{args.action}: name the translation, e.g. id/03-maps")
    ch, lang = find(args.chapter)
    if lang == ch["source"]:
        sys.exit(f"{lang}/{ch['slug']} is the source of this chapter, not a translation")
    src = ch["files"][ch["source"]]
    if args.action == "start":
        if ch["files"][lang]:
            sys.exit(f"{rel(ch['files'][lang])} already exists")
        dest = ROOT / lang / src.name
        shutil.copyfile(src, dest)
        set_front_matter_key(dest, "translated-from", '""')
        print(f"copied {rel(src)} to {rel(dest)}: translate its text, then run "
              f"python tools/translations.py stamp {lang}/{ch['slug']}")
        return
    tr = ch["files"][lang]
    if not tr:
        sys.exit(f"{lang}/{ch['slug']} does not exist yet: start it with `start`")
    fp = fingerprint(src)
    set_front_matter_key(tr, "translated-from", fp)
    print(f"stamped {rel(tr)}: translated from {rel(src)} at {fp}")


if __name__ == "__main__":
    main()
