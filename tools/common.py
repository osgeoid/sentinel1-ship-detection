"""Shared helpers for the tools: the project layout, chapter files, front matter and translation fingerprints.

Standard library and pyyaml only, so every tool also runs in the publishing workflow.
"""
import hashlib
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
LANGS = ("en", "id")
EXTS = (".ipynb", ".qmd")


def load_tutorial() -> dict:
    return yaml.safe_load((ROOT / "tutorial.yml").read_text(encoding="utf-8"))


def load_quarto() -> dict:
    return yaml.safe_load((ROOT / "_quarto.yml").read_text(encoding="utf-8"))


def chapter_file(lang: str, slug: str) -> Path | None:
    """The chapter's file in one language, or None if it is not written yet."""
    found = [ROOT / lang / f"{slug}{ext}" for ext in EXTS if (ROOT / lang / f"{slug}{ext}").exists()]
    if len(found) > 1:
        raise SystemExit(f"{lang}/{slug}: both a .ipynb and a .qmd exist; keep one")
    return found[0] if found else None


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def _split_qmd(text: str) -> tuple[str, str]:
    m = re.match(r"^---\r?\n(.*?)\r?\n---[ \t]*\r?\n?", text, re.S)
    return (m.group(1), text[m.end():]) if m else ("", text)


def _cells(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["cells"]


def _source(cell: dict) -> str:
    s = cell["source"]
    return "".join(s) if isinstance(s, list) else s


def write_notebook(path: Path, nb: dict) -> None:
    """Save a notebook the way Jupyter does: each cell's source as a list of lines, sorted keys, indent 1.

    Quarto finds a notebook's front matter only when the raw cell's source is stored as lines.
    """
    for cell in nb["cells"]:
        if isinstance(cell["source"], str):
            cell["source"] = cell["source"].splitlines(keepends=True)
    path.write_text(json.dumps(nb, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def front_matter(path: Path) -> dict:
    """YAML front matter: the top of a .qmd, or the first cell of a notebook (raw, or markdown starting with ---)."""
    if path.suffix == ".ipynb":
        cells = _cells(path)
        if cells and (cells[0]["cell_type"] == "raw"
                      or (cells[0]["cell_type"] == "markdown" and _source(cells[0]).lstrip().startswith("---"))):
            head, _ = _split_qmd(_source(cells[0]).strip() + "\n")
            return yaml.safe_load(head) or {}
        return {}
    head, _ = _split_qmd(path.read_text(encoding="utf-8"))
    return (yaml.safe_load(head) or {}) if head else {}


def fingerprint(path: Path) -> str:
    """A short hash of a page's content without its front matter and without notebook outputs.

    A translation records the fingerprint of its source page (`translated-from:`). When the source changes,
    in text or in code, the fingerprint changes and the translation is reported as out of date.
    """
    if path.suffix == ".ipynb":
        cells = _cells(path)
        if cells and cells[0]["cell_type"] == "raw" and _source(cells[0]).lstrip().startswith("---"):
            cells = cells[1:]
        text = "\n\n".join(f"[{c['cell_type']}]\n{_source(c)}" for c in cells)
    else:
        _, text = _split_qmd(path.read_text(encoding="utf-8"))
    text = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n")).strip()
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def chapters() -> list[dict]:
    """tutorial.yml's chapters, each with its number, files, titles and source language filled in."""
    t = load_tutorial()
    default_source = t.get("source-language", "en")
    out = []
    for n, ch in enumerate(t["chapters"], start=1):
        slug = ch["slug"]
        files = {lang: chapter_file(lang, slug) for lang in LANGS}
        if not any(files.values()):
            raise SystemExit(f"tutorial.yml: chapter {slug} has no file in en/ or id/")
        titles = ch.get("title") or {}
        summaries = ch.get("summary") or {}
        title = {lang: titles.get(lang) or next(iter(titles.values()), slug) for lang in LANGS}
        summary = {lang: summaries.get(lang) or next(iter(summaries.values()), "") for lang in LANGS}
        source = ch.get("source", default_source)
        if not files.get(source):                      # written only in the other language so far
            source = next(lang for lang in LANGS if files[lang])
        out.append({"n": n, "slug": slug, "files": files, "title": title, "summary": summary,
                    "source": source, "has_title": {lang: lang in titles for lang in LANGS}})
    return out


def translation_status(ch: dict) -> dict:
    """For a chapter written in both languages: is the translation current, stale or never stamped?"""
    src_lang = ch["source"]
    tr_lang = next(lang for lang in LANGS if lang != src_lang)
    src, tr = ch["files"][src_lang], ch["files"][tr_lang]
    if not (src and tr):
        return {}
    stamp = front_matter(tr).get("translated-from")
    now = fingerprint(src)
    status = "unstamped" if not stamp else ("current" if str(stamp) == now else "stale")
    return {"page": rel(tr), "source": rel(src), "status": status, "stamp": stamp, "fingerprint": now}
