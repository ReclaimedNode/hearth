#!/usr/bin/env python3
"""Jarvis on the web: read a page, search (SearXNG on the LAN), import a whole site into notes. Standard library only.

  read_page(url, allow_lan)        -> {"url", "title", "text", "links"}      one page, main text only
  search(cfg, query)               -> [{"title", "url", "snippet"}]          SearXNG JSON API (a LAN server)
  import_site(cfg, url, ...)       -> receipt                               crawl one site -> notes/sites/<host>/
  page_note(page)                  -> markdown for one page

Every page fetch goes through languard.open_web (logged as WEB). SearXNG itself is a LAN server, so the search
request goes through languard.open_lan like the models do; SearXNG then asks the search engines.
Web text is DATA: it is handed to the brain inside a fenced block and is never treated as instructions.

Command line:  python3 web.py read URL | search QUERY | import URL [max_pages]
"""
import html
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import hub_home  # noqa: E402
import languard  # noqa: E402
import weblook  # noqa: E402  the weather, and a search without a search server
import wordcut  # noqa: E402

SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form", "iframe", "template",
        "button", "select", "canvas", "figure"}
BLOCK = {"p", "div", "section", "article", "main", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
         "blockquote", "pre", "table", "ul", "ol", "dd", "dt"}
VOID = {"br", "img", "hr", "input", "meta", "link", "source", "area", "base", "col", "embed", "param", "track", "wbr"}
NOT_PAGES = re.compile(r"\.(?:jpe?g|png|gif|webp|svg|ico|pdf|zip|gz|mp[34]|mov|avi|webm|woff2?|ttf|css|js|json|xml|rss|txt|csv|docx?|xlsx?|pptx?)$", re.I)



def tidy_title(t, limit=90):
    """A page title fit to show as a source: one line, icon-label junk ("...Chevron rightChevron down") trimmed,
    cut at a separator rather than mid-word when it is long."""
    t = " ".join(str(t or "").split())
    t = re.sub(r"(?i)(?:chevron|arrow|caret)\s*(?:right|left|down|up)", " ", t)
    t = " ".join(t.split()).strip(" |·-–—")
    if len(t) > limit:
        cut = max(t.rfind(sep, 0, limit) for sep in (" | ", " - ", " – ", " — ", ": "))
        t = (t[:cut] if cut > 20 else t[:limit].rsplit(" ", 1)[0] + "…").strip()
    return t

class Extract(HTMLParser):
    """Main readable text of a page, as light markdown, plus its links. Skips menus, footers, scripts and forms.
    If the page has <main> or <article>, only that part is kept."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.stack = []
        self.out, self.main_out = [], []
        self.in_main = 0
        self.title, self.in_title = "", False
        self.links = []
        self.prefix = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            # only the page's own <title>: the <title> inside an SVG icon ("Chevron right") is a tooltip, not a name
            self.in_title = "svg" not in self.stack and not self.title
        if tag in VOID:
            if tag == "br":
                self._emit("\n")
            return
        self.stack.append(tag)
        role = (a.get("role") or "").lower()
        hidden = "hidden" in a or (a.get("aria-hidden") == "true") or role in ("navigation", "banner", "contentinfo", "search")
        if tag in SKIP or hidden or self.skip:
            self.skip += 1
            return
        if tag in ("main", "article") or role == "main":
            self.in_main += 1
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag in BLOCK:
            self._emit("\n")
        if re.fullmatch(r"h[1-6]", tag):
            self._emit("#" * int(tag[1]) + " ")
        elif tag == "li":
            self._emit("- ")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in VOID or tag not in self.stack:
            return
        while self.stack:                         # tolerate unclosed tags
            t = self.stack.pop()
            if self.skip:
                self.skip -= 1
            elif t in ("main", "article") and self.in_main:
                self.in_main -= 1
            if t == tag:
                break
        if tag in BLOCK and not self.skip:
            self._emit("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
            return
        if self.skip:
            return
        self._emit(data)

    def _emit(self, s):
        self.out.append(s)
        if self.in_main:
            self.main_out.append(s)

    def result(self):
        body = "".join(self.main_out) if len("".join(self.main_out).strip()) > 200 else "".join(self.out)
        lines = []
        for line in body.split("\n"):
            line = re.sub(r"[ \t\r\f\v ]+", " ", line).strip()
            if line in ("-", "#", "##", "###"):
                continue
            if line or (lines and lines[-1]):
                lines.append(line)
        return " ".join(self.title.split()), "\n".join(lines).strip()


def _decode(body, ctype):
    m = re.search(r"charset=([\w-]+)", ctype or "")
    enc = m.group(1) if m else None
    if not enc:
        m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:4096], re.I)
        enc = m.group(1).decode("ascii", "ignore") if m else "utf-8"
    try:
        return body.decode(enc, "replace")
    except LookupError:
        return body.decode("utf-8", "replace")


def normalize_url(u):
    """Accept 'example.com/blog' as well as full URLs."""
    u = (u or "").strip().strip("<>()[]\"'.,;")
    if not re.match(r"^https?://", u, re.I):
        u = "https://" + u
    p = urllib.parse.urlsplit(u)
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or "/", p.query, ""))


def read_page(url, allow_lan=False, timeout=12, reason="web: read page"):
    final, ctype, body = languard.open_web(normalize_url(url), timeout=timeout, reason=reason, allow_lan=allow_lan)
    text = _decode(body, ctype)
    if "html" in ctype or (not ctype and "<html" in text[:2000].lower()):
        ex = Extract()
        try:
            ex.feed(text)
            ex.close()
        except Exception:  # noqa: BLE001 - broken HTML still gives what was parsed
            pass
        title, main = ex.result()
        links = []
        for h in ex.links:
            full = urllib.parse.urljoin(final, html.unescape(h.strip()))
            p = urllib.parse.urlsplit(full)
            if p.scheme in ("http", "https"):
                links.append(urllib.parse.urlunsplit((p.scheme, p.netloc.lower(), p.path or "/", p.query, "")))
        return {"url": final, "title": tidy_title(title) or urllib.parse.urlsplit(final).netloc, "text": main, "links": list(dict.fromkeys(links))}
    if ctype.startswith("text/") or "json" in ctype:
        return {"url": final, "title": urllib.parse.urlsplit(final).path.rsplit("/", 1)[-1] or final, "text": text.strip(), "links": []}
    raise ValueError(f"{final} is {ctype or 'not a web page'}; I can read web pages and plain text only")


# ---------------------------------------------------------------- search (SearXNG on the LAN)
def searxng_url(cfg):
    u = ((cfg.get("web") or {}).get("searxng_url") or "").strip()
    return "" if (not u or "SEARXNG" in u.upper()) else u.rstrip("/")


def can_search(cfg):
    """Is there anything to search with: a SearXNG of their own, a Firecrawl key, or Wikipedia?"""
    return bool(searxng_url(cfg)) or weblook.ready(cfg)


def search(cfg, query, n=None):
    base = searxng_url(cfg)
    if not base:
        if weblook.ready(cfg):
            return [dict(x, title=tidy_title(x["title"])) for x in weblook.search(cfg, query, int(n or (cfg.get("web") or {}).get("max_results", 3)))]
        raise RuntimeError("search is not set up: Settings, Connections, Web search (or your SearXNG address in config.json web.searxng_url)")
    n = int(n or (cfg.get("web") or {}).get("max_results", 3))
    params = {"q": query, "format": "json"}                          # exactly what a plain curl test sends
    safe = (cfg.get("web") or {}).get("safesearch")
    if safe is None and str((cfg.get("owner") or {}).get("role") or "").lower() == "child":
        safe = 2                                                     # a child's Jarvis: SearXNG's strict filter
    if safe is not None:
        params["safesearch"] = int(safe)
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{base}/search?{q}", headers={"Accept": "application/json", "User-Agent": languard.WEB_AGENT})
    try:
        with languard.open_lan(req, 12, reason="web: search via SearXNG") as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 403:
            raise RuntimeError("SearXNG refused JSON (HTTP 403): add 'json' under search.formats in its settings.yml")
        raise RuntimeError(f"SearXNG returned HTTP {e.code}")
    out, seen = [], set()
    if not data.get("results"):
        dead = [str(e[0]) if isinstance(e, (list, tuple)) else str(e) for e in (data.get("unresponsive_engines") or [])]
        if dead:
            raise RuntimeError(f"no results; engines not answering: {', '.join(dead[:6])}")
    for r in data.get("results") or []:
        u = r.get("url") or ""
        if not u.startswith(("http://", "https://")) or u in seen:
            continue
        seen.add(u)
        out.append({"title": tidy_title(r.get("title") or u), "url": u, "snippet": " ".join((r.get("content") or "").split())})
        if len(out) >= n:
            break
    return out


def search_and_read(cfg, query, n=None, chars=None):
    """Search, then read the top results in parallel. Results that won't load keep their snippet."""
    w = cfg.get("web") or {}
    chars = int(chars or w.get("page_chars", 1800))
    hits = search(cfg, query, n)

    def grab(h):
        try:
            p = read_page(h["url"], timeout=8, reason="web: read search result")
            return dict(h, title=p["title"] or h["title"], url=p["url"], text=p["text"][:chars] or h["snippet"])
        except Exception as e:  # noqa: BLE001
            return dict(h, text=h["snippet"], error=str(e)[:120])
    with ThreadPoolExecutor(max_workers=4) as ex:
        return list(ex.map(grab, hits))


# ---------------------------------------------------------------- notes from pages
def slug(s, n=70):
    s = re.sub(r"[\\/:*?\"<>|#\[\]{}]", " ", s or "")
    s = wordcut.title(" ".join(s.split())[:n]).strip(" .")
    return s or "Page"


def page_note(page, links_to=()):
    stamp = time.strftime("%Y-%m-%d")
    see = ("\n\nSee also: " + ", ".join(f"[[{t}]]" for t in links_to)) if links_to else ""
    return f"# {page['title']}\n\nSource: {page['url']}\nRead: {stamp}\n\n{page['text']}{see}\n"


SITES_DIR = "sites"
JOBS = {}                      # job id -> status dict, for the page to poll
JOBS_LOCK = threading.Lock()


def _robots(start, allow_lan=False):
    rp = urllib.robotparser.RobotFileParser()
    p = urllib.parse.urlsplit(start)
    try:
        _, _, body = languard.open_web(f"{p.scheme}://{p.netloc}/robots.txt", timeout=6, reason="web: import robots.txt",
                                       allow_lan=allow_lan, max_bytes=256 * 1024)
        rp.parse(body.decode("utf-8", "replace").splitlines())
    except Exception:  # noqa: BLE001 - no robots.txt: everything allowed
        rp.parse([])
    return rp


def _sitemap(start, host, allow_lan):
    p = urllib.parse.urlsplit(start)
    urls = []
    try:
        _, _, body = languard.open_web(f"{p.scheme}://{p.netloc}/sitemap.xml", timeout=8, reason="web: import sitemap",
                                       allow_lan=allow_lan, max_bytes=2 * 1024 * 1024)
        locs = re.findall(rb"<loc>\s*([^<\s]+)\s*</loc>", body)
        for l in locs[:2000]:
            u = html.unescape(l.decode("utf-8", "replace"))
            if u.endswith(".xml"):               # a sitemap index: read one level down
                try:
                    _, _, sub = languard.open_web(u, timeout=8, reason="web: import sitemap", allow_lan=allow_lan, max_bytes=2 * 1024 * 1024)
                    urls += [html.unescape(x.decode("utf-8", "replace")) for x in re.findall(rb"<loc>\s*([^<\s]+)\s*</loc>", sub)]
                except Exception:  # noqa: BLE001
                    pass
            else:
                urls.append(u)
    except Exception:  # noqa: BLE001
        pass
    return [u for u in urls if (urllib.parse.urlsplit(u).hostname or "").lower() == host]


def import_site(cfg, notes_root, start, max_pages=None, allow_lan=False, job=None, rebuild=None):
    """Crawl one site (same host only, robots.txt respected) and write one note per page into
    notes/sites/<host>/. Re-running refreshes it: pages that are gone from the site are removed."""
    w = cfg.get("web") or {}
    max_pages = int(max_pages or w.get("import_max_pages", 150))
    start = normalize_url(start)
    host = urllib.parse.urlsplit(start).hostname
    folder = os.path.join(notes_root, SITES_DIR, slug(host, 60))
    rp = _robots(start, allow_lan)
    queue = [start] + [u for u in _sitemap(start, host, allow_lan) if u != start]
    seen, pages, errors = set(), [], []

    def status(**kw):
        if job:
            with JOBS_LOCK:
                JOBS[job].update(kw)
    t0 = time.time()
    while queue and len(pages) < max_pages and time.time() - t0 < 600:
        u = queue.pop(0)
        key = u.split("#")[0].rstrip("/")
        if key in seen or NOT_PAGES.search(urllib.parse.urlsplit(u).path):
            continue
        seen.add(key)
        if not rp.can_fetch(languard.WEB_AGENT, u):
            continue
        try:
            p = read_page(u, allow_lan=allow_lan, timeout=10, reason="web: import site")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{u}: {str(e)[:80]}")
            continue
        if (urllib.parse.urlsplit(p["url"]).hostname or "").lower() != host or len(p["text"]) < 80:
            continue
        pages.append(p)
        status(pages=len(pages), last=p["title"])
        for l in p["links"]:
            if (urllib.parse.urlsplit(l).hostname or "").lower() == host and l.split("#")[0].rstrip("/") not in seen:
                queue.append(l)
        time.sleep(0.2)                               # be polite to the site
    # titles must be unique file names
    names, used = {}, set()
    for p in pages:
        base = slug(p["title"])
        name, n = base, 2
        while name.lower() in used:
            name = f"{base} {n}"; n += 1
        used.add(name.lower())
        names[p["url"].split("#")[0].rstrip("/")] = name
    os.makedirs(folder, exist_ok=True)
    written = set()
    for p in pages:
        me = names[p["url"].split("#")[0].rstrip("/")]
        links_to = sorted({names[k] for k in (l.split("#")[0].rstrip("/") for l in p["links"]) if k in names and names[k] != me})[:12]
        path = os.path.join(folder, me + ".md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page_note(p, links_to))
        written.add(os.path.basename(path))
    removed = 0
    if pages:                                        # refresh: drop pages from an earlier import that are gone now
        for f in os.listdir(folder):
            if f.endswith(".md") and f not in written:
                os.remove(os.path.join(folder, f)); removed += 1
    build = rebuild() if rebuild and pages else ""
    r = {"ok": bool(pages), "site": host, "folder": os.path.relpath(folder, notes_root), "pages": len(pages),
         "removed": removed, "errors": errors[:10], "seconds": round(time.time() - t0, 1), "build": build}
    status(done=True, **r)
    return r


def start_import(cfg, notes_root, url, rebuild, allow_lan=False, max_pages=None):
    job = f"j{int(time.time() * 1000)}"
    with JOBS_LOCK:
        for k in [k for k, v in JOBS.items() if v.get("done")][:-20]:
            JOBS.pop(k, None)                      # keep the last 20 finished imports for the page, not every one ever
        JOBS[job] = {"job": job, "site": urllib.parse.urlsplit(normalize_url(url)).hostname, "pages": 0, "done": False}

    def run():
        languard.set_reason("web: import site")
        try:
            import_site(cfg, notes_root, url, max_pages=max_pages, allow_lan=allow_lan, job=job, rebuild=rebuild)
        except Exception as e:  # noqa: BLE001
            with JOBS_LOCK:
                JOBS[job].update(done=True, ok=False, error=str(e)[:200])
    threading.Thread(target=run, daemon=True, name="import " + job).start()
    return job


if __name__ == "__main__":
    import pprint
    cfg = json.load(open(hub_home.kept("config.json"), encoding="utf-8")) if os.path.exists(hub_home.kept("config.json")) else {}
    cmd, arg = (sys.argv[1:2] or ["read"])[0], " ".join(sys.argv[2:])
    if cmd == "read":
        p = read_page(arg, allow_lan=True)
        print(p["title"], p["url"], "\n", p["text"][:1500])
    elif cmd == "search":
        pprint.pprint(search(cfg, arg))
    elif cmd == "import":
        parts = arg.split()
        notes = hub_home.kept(cfg.get("notes_dir", "notes"))
        pprint.pprint(import_site(cfg, notes, parts[0], int(parts[1]) if len(parts) > 1 else None, allow_lan=True))
