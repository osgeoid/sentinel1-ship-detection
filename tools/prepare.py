"""Prepare the site for Quarto: navigation, chapter tables, placeholder pages, translation status, sources.

Quarto runs this before every render and preview (project: pre-render in _quarto.yml). Running it by hand
is safe and shows what it does: python tools/prepare.py

Everything it writes is generated, gitignored and rewritten on each run:

  _nav.yml                    navbar chapter menus and one sidebar per language, from tutorial.yml
  en/_chapters.md, id/...     the chapter table included by each language's home page
  en/untranslated/<slug>.qmd  a page saying the chapter is not available in this language yet, with a
  id/untranslated/<slug>.qmd  link to the language it does exist in (one per missing chapter)
  _translation-status.json    for each translated chapter: current, stale or unstamped
                              (read by assets/translation-status.lua, which adds a notice to stale pages)
  en/sources.qmd, id/...      the sources page, from ledger.md, when that file exists
"""
import json
import re
import shutil
import sys

import yaml

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from common import LANGS, ROOT, chapters, load_quarto, load_tutorial, rel, translation_status  # noqa: E402

OTHER = {"en": "id", "id": "en"}
TEXT = {
    "en": {
        "chapters": "Chapters", "sources": "Sources", "col_chapter": "Chapter", "col_summary": "What it covers",
        "only": "Indonesian only",
        "ph_title": "Not available in English yet",
        "ph_body": "This chapter has been written in Bahasa Indonesia only so far.",
        "ph_read": "Read it in Bahasa Indonesia",
        "ph_help": "Would you like to translate it? The [contributing guide]({url}) explains how.",
    },
    "id": {
        "chapters": "Bab", "sources": "Sumber", "col_chapter": "Bab", "col_summary": "Isi",
        "only": "hanya bahasa Inggris",
        "ph_title": "Belum tersedia dalam bahasa Indonesia",
        "ph_body": "Sejauh ini bab ini baru ditulis dalam bahasa Inggris.",
        "ph_read": "Baca dalam bahasa Inggris",
        "ph_help": "Ingin membantu menerjemahkannya? [Panduan kontribusi]({url}) menjelaskan caranya.",
    },
}

SOURCES_INTRO = {
    "en": ("Sources and measurements", """Every number and fact in the chapters comes either from a cell output in the same chapter or from a row
of this table. A chapter that writes `ledger L1` points to row L1 below.

Each row has a status:

- **MEASURED**: computed for this tutorial; the row names the command, script or notebook run.
- **CITED**: read in a primary source on the date given; the row links to it.
- **VERIFY**: believed but not yet confirmed. The chapters do not rely on these rows.

The scripts under `tools/` are in this repository. Those the table names under `temp/` were run on the author's
computer and are not published, and the milestone write-ups and audits it names under `checks/` (`M1.md` to
`M3_audit.md`, `M1_audit/` to `M3_audit/`, `final_audit/`) are kept in the author's working repository.

The table is in English on both language versions of this page."""),
    "id": ("Sumber dan pengukuran", """Setiap angka dan fakta dalam bab-bab tutorial berasal dari keluaran sel di bab yang sama atau dari salah
satu baris tabel ini. Bab yang menulis `ledger L1` merujuk ke baris L1 di bawah.

Setiap baris memiliki status:

- **MEASURED**: dihitung untuk tutorial ini; baris itu menyebutkan perintah, skrip, atau eksekusi notebook yang dipakai.
- **CITED**: dibaca dari sumber primer pada tanggal yang tercantum; baris itu menautkannya.
- **VERIFY**: diyakini benar tetapi belum dikonfirmasi. Bab-bab tutorial tidak bergantung pada baris ini.

Skrip di bawah `tools/` ada di repositori ini. Skrip yang disebut tabel ini di bawah `temp/` dijalankan di komputer
penulis dan tidak dipublikasikan, sedangkan laporan tahapan dan audit yang disebutnya di bawah `checks/` (`M1.md`
sampai `M3_audit.md`, `M1_audit/` sampai `M3_audit/`, `final_audit/`) disimpan di repositori kerja penulis.

Tabel ini berbahasa Inggris di kedua versi bahasa halaman ini."""),
}

written = []


def write(path, text: str) -> None:
    """Write only when the content changes, so a running `quarto preview` is not woken for nothing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")
        written.append(rel(path))


def q(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)          # a YAML-safe double-quoted string


def page_for(ch: dict, lang: str) -> str:
    f = ch["files"][lang]
    return rel(f) if f else f"{lang}/untranslated/{ch['slug']}.qmd"


def numbered(ch: dict, lang: str) -> str:
    """'Chapter 1: Title' / 'Bab 1: Judul', as the chapters title themselves."""
    return f"{TEXT[lang]['col_chapter']} {ch['n']}: {ch['title'][lang]}"


def nav_label(ch: dict, lang: str) -> str:
    label = numbered(ch, lang)
    if not ch["files"][lang]:
        label += f' <span class="nav-untranslated">({TEXT[lang]["only"]})</span>'
    return label


def placeholder(ch: dict, lang: str, repo_url: str) -> str:
    t = TEXT[lang]
    real = rel(ch["files"][OTHER[lang]])
    contributing = f"{repo_url.rstrip('/')}/blob/main/CONTRIBUTING.md" if repo_url else "../../index.qmd"
    title = ch["title"][lang]
    return (f"---\ntitle: {q(title)}\nuntranslated-of: {real}\nsearch: false\ntoc: false\nrepo-actions: false\n"
            f"# Written by tools/prepare.py because {real} has no {lang} version yet. Do not edit.\n---\n\n"
            f"# {numbered(ch, lang)}\n\n"
            f"::: {{.callout-note}}\n## {t['ph_title']}\n\n{t['ph_body']}\n\n"
            f"**[{t['ph_read']}](../../{real}){{hreflang=\"{OTHER[lang]}\"}}**\n\n"
            f"{t['ph_help'].format(url=contributing)}\n:::\n")


def sources_pages(has_ledger: bool) -> None:
    for lang in LANGS:
        dest = ROOT / lang / "sources.qmd"
        if not has_ledger:
            dest.unlink(missing_ok=True)
            continue
        text = (ROOT / "ledger.md").read_text(encoding="utf-8")
        text = text[text.index("\n## ") + 1:]          # drop the title and the maintainers' instructions
        out = []
        for line in text.splitlines():
            m = re.match(r"^\| ([A-Z]\d+) \|", line)
            if m:
                line = f"| []{{#{m.group(1).lower()}}}{m.group(1)} |" + line[m.end():]
            elif line.strip().replace(" ", "") == "|---|---|---|---|":
                # dash counts set the column widths Quarto writes for a wide table: ID, Fact, Status, Source
                line = "|" + "|".join("-" * w for w in (6, 50, 18, 26)) + "|"
            out.append(line)
        title, intro = SOURCES_INTRO[lang]
        write(dest, f"---\ntitle: {q(title)}\ntoc: true\ntoc-depth: 2\nbody-classes: sources-page\n"
                    f"# Written by tools/prepare.py from ledger.md. Do not edit.\n---\n\n"
                    f"# {title}\n\n{intro}\n\n" + "\n".join(out) + "\n")


def main() -> None:
    tut, quarto = load_tutorial(), load_quarto()
    repo_url = (quarto.get("website") or {}).get("repo-url", "")
    chs = chapters()
    has_ledger = (ROOT / "ledger.md").exists()

    # Chapter files on disk that tutorial.yml does not list would render but never appear in the menus.
    listed = {ch["slug"] for ch in chs}
    for lang in LANGS:
        for f in sorted((ROOT / lang).glob("[0-9][0-9]-*")):
            if f.suffix in (".ipynb", ".qmd") and f.stem not in listed:
                print(f"prepare: warning: {rel(f)} is not listed in tutorial.yml")

    # Placeholders: one per missing chapter, and none left over from earlier runs.
    for lang in LANGS:
        folder = ROOT / lang / "untranslated"
        keep = set()
        for ch in chs:
            if not ch["files"][lang]:
                path = folder / f"{ch['slug']}.qmd"
                write(path, placeholder(ch, lang, repo_url))
                keep.add(path.name)
        if folder.exists():
            for f in folder.iterdir():
                if f.name not in keep:
                    f.unlink()
            if not keep:
                shutil.rmtree(folder)

    # Navigation.
    left, sidebars = [], []
    for lang in LANGS:
        cls = f"{lang}-only"
        left.append({"href": f"{lang}/index.qmd", "text": f'<span class="{cls}">{tut["title"][lang]}</span>'})
    for lang in LANGS if chs else ():
        left.append({"text": f'<span class="{lang}-only">{TEXT[lang]["chapters"]}</span>',
                     "menu": [{"href": page_for(ch, lang), "text": nav_label(ch, lang)} for ch in chs]})
    if has_ledger:
        for lang in LANGS:
            left.append({"href": f"{lang}/sources.qmd", "text": f'<span class="{lang}-only">{TEXT[lang]["sources"]}</span>'})
    for lang in LANGS:
        contents = [f"{lang}/index.qmd"] + [{"href": page_for(ch, lang), "text": nav_label(ch, lang)} for ch in chs]
        if has_ledger:
            contents.append(f"{lang}/sources.qmd")
        sidebars.append({"id": lang, "style": "floating", "contents": contents})
    nav = {"website": {"navbar": {"left": left}, "sidebar": sidebars}}
    write(ROOT / "_nav.yml", "# Written by tools/prepare.py from tutorial.yml. Do not edit.\n"
          + yaml.safe_dump(nav, allow_unicode=True, sort_keys=False, width=200))

    # Chapter tables for the home pages.
    for lang in LANGS:
        t = TEXT[lang]
        rows = [f"| | {t['col_chapter']} | {t['col_summary']} |", "|---|---|---|"]
        for ch in chs:
            target = page_for(ch, lang)[3:]            # relative to the language folder
            rows.append(f"| {ch['n']} | [{ch['title'][lang]}]({target}) | {ch['summary'][lang]} |")
        write(ROOT / lang / "_chapters.md",
              "<!-- Written by tools/prepare.py from tutorial.yml. Do not edit. -->\n\n" + "\n".join(rows) + "\n")

    # Translation status.
    status = {}
    for ch in chs:
        s = translation_status(ch)
        if s:
            status[s["page"]] = {"status": s["status"], "source": s["source"]}
    write(ROOT / "_translation-status.json", json.dumps(status, indent=2, sort_keys=True) + "\n")

    sources_pages(has_ledger)

    missing = sum(1 for ch in chs for lang in LANGS if not ch["files"][lang])
    stale = sum(1 for s in status.values() if s["status"] != "current")
    print(f"prepare: {len(chs)} chapters, {missing} placeholder pages, {stale} translations not current, "
          f"{'sources page from ledger.md' if has_ledger else 'no ledger.md'}; {len(written)} files updated")


if __name__ == "__main__":
    main()
