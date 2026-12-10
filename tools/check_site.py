"""Check the rendered site: language links, internal links and anchors, ledger links, titles, image text.

Usage: python tools/check_site.py [site folder]   (default _site; tools/site.py render runs it)

- every page under en/ and id/ links to its counterpart in the other language, or, when there is none,
  to a placeholder or the other language's home page (assets/i18n.lua);
- every relative link points to a file in the site, and every #anchor to an element id in that page;
- every "ledger X" link (assets/ledger-links.lua) lands on a row of the sources page;
- every chapter page has a real title, not its file name;
- every image in a page's main content has alternative text, for readers who cannot see it
  (in a notebook, the `#| fig-alt:` line at the top of the cell that draws the figure).
Exit 1 on any problem. Standard library only, so it also runs in the publishing workflow.
"""
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

SITE = Path(sys.argv[1] if len(sys.argv) > 1 else "_site").resolve()


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.ids, self.metas, self.title = [], set(), {}, ""
        self.no_alt, self._in_title, self._main = 0, False, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "main":
            self._main += 1
        if tag in ("a", "link") and a.get("href"):
            self.links.append((tag, a["href"], a.get("class") or ""))
        if tag in ("img", "script") and a.get("src"):
            self.links.append((tag, a["src"], ""))
        if tag == "img" and self._main and not (a.get("alt") or "").strip() and a.get("role") != "presentation":
            self.no_alt += 1
        if tag == "meta" and a.get("name"):
            self.metas[a["name"]] = a.get("content", "")
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "main":
            self._main -= 1

    def handle_data(self, data):
        if self._in_title:
            self.title += data


pages = {}
for f in SITE.rglob("*.html"):
    p = Page()
    p.feed(f.read_text(encoding="utf-8"))
    pages[f] = p

problems = []
ledger_links = placeholders = 0
for f, p in pages.items():
    rel = f.relative_to(SITE).as_posix()
    lang = rel.split("/")[0] if rel.split("/")[0] in ("en", "id") else None
    if lang and not ({"osgeoid:translation", "osgeoid:fallback"} & p.metas.keys()):
        problems.append(f"{rel}: no link to the other language")
    if "/untranslated/" in rel:
        placeholders += 1
    if lang and re.match(r"\d\d-", Path(rel).name) and p.title.strip().lower().startswith(Path(rel).stem):
        problems.append(f"{rel}: title is the file name ({p.title.strip()!r}); give the page a title")
    if p.no_alt:
        problems.append(f"{rel}: {p.no_alt} image(s) without alternative text")
    for tag, href, cls in p.links:
        u = urlparse(href)
        if u.scheme or href.startswith(("//", "mailto:", "javascript:")):
            continue
        target = f if not u.path else (f.parent / unquote(u.path)).resolve()
        if u.path.endswith("/") or (target.exists() and target.is_dir()):
            target = target / "index.html"
        if not target.exists():
            problems.append(f"{rel}: broken {tag} link {href}")
            continue
        if u.fragment and target.suffix == ".html" and target in pages:
            if unquote(u.fragment) not in pages[target].ids:
                problems.append(f"{rel}: anchor #{u.fragment} not found in {target.relative_to(SITE).as_posix()}")
        if "ledger-ref" in cls:
            ledger_links += 1
            if target.name != "sources.html":
                problems.append(f"{rel}: ledger link {href} does not point at sources.html")

chapters = [f for f in pages if re.match(r"\d\d-", f.name)]
print(f"check_site: {len(pages)} pages, {len(chapters)} chapter pages ({placeholders} placeholders), "
      f"{ledger_links} ledger links")
for msg in problems:
    print("  " + msg)
print("check_site: ok" if not problems else f"check_site: {len(problems)} problems")
sys.exit(1 if problems else 0)
