#!/usr/bin/env python3
"""Scripts that the browser keeps without asking (2.5.1). Written for this project; standard library only.

Up to 2.5.0 the browser asked about each of the page's hundred files at every visit, only to hear "still the same". Now the page names them with a mark of what is in them (/v8/lab.js?v=3f2a...), and a file that is asked for by its right
mark may be kept for a year: when something in it changes, the page names another address.

  write(html, viewer, salt)   the page on its way out: the addresses of its scripts and styles with their marks, and an import map that says the same to every module, so that no script exists twice under two addresses
  mark(path, salt)            what a file's address has to say. Another one (an open page from before an update) gets the file as it is now, and the browser may not keep it (server.py)

What this can't see (a worker's own imports, a page without an import map) is asked about at every visit, as before: never wrong, only slower. The page itself is always asked about. Nothing here names what is private: only
files that lie in viewer/, and never the notes.
"""
import hashlib
import json
import os
import re
import threading

LOCK = threading.Lock()
SUMS = {}                                              # path -> (_stamp, sha256 of what is in it)
SEEN = {}                                              # path -> (_stamp, what it imports)
DONE = {}                                              # (page, salt) -> (what it was made of, the page)
MAP = re.compile(r'(<script type="importmap">)(.*?)(</script>)', re.S)
TAG = re.compile(r'(<(?:script|link)\b[^>]*?\b(?:src|href)=")(/[^"?#]+)(")')
IMPORTS = re.compile(r"""(?:\bfrom|\bimport)\s*\(?\s*["']([^"'\s]+)["']""")
NEVER = ("graph-data.js",)                             # the notes: made anew at any moment


def _stamp(path):
    s = os.stat(path)
    return s.st_mtime_ns, s.st_size, s.st_ctime_ns, s.st_ino       # (two versions may have the same time and size; the last two then differ)


def content(path):
    """sha256 of what is in a file, read once for as long as nobody touches it."""
    now = _stamp(path)
    was = SUMS.get(path)
    if was and was[0] == now:
        return was[1]
    with open(path, "rb") as f:
        d = hashlib.sha256(f.read()).hexdigest()
    if _stamp(path) == now:                            # not while it is being replaced
        SUMS[path] = (now, d)
    return d


def mark(path, salt):
    """salt: what else decides how it goes out (the assistant's name)."""
    return mark_of(content(path), salt)


def mark_of(inside, salt):
    return hashlib.sha256(f"{inside} {salt}".encode()).hexdigest()[:16]


def _imports(path):
    now = _stamp(path)
    was = SEEN.get(path)
    if not was or was[0] != now:
        with open(path, encoding="utf-8", errors="replace") as f:
            was = SEEN[path] = (now, tuple(dict.fromkeys(IMPORTS.findall(f.read()))))
    return was[1]


def _file(viewer, url):
    """The file behind an address of our own, or None."""
    full = os.path.realpath(os.path.join(viewer, url.split("?")[0].lstrip("/")))
    return full if url.startswith("/") and full.startswith(os.path.realpath(viewer) + os.sep) and os.path.isfile(full) and os.path.basename(full) not in NEVER else None


def _resolve(name, here, imports):
    """An import as the browser reads it -> an address on this server, or None"""
    if name in imports:
        return imports[name]
    if name.startswith("/"):
        return name
    if name.startswith("."):
        return os.path.normpath(os.path.join(os.path.dirname(here), name)).replace(os.sep, "/")
    best = max((k for k in imports if k.endswith("/") and name.startswith(k)), key=len, default=None)
    return imports[best] + name[len(best):] if best else None


def files(html, viewer):
    """Every file that this page loads by a tag or an import, as far as can be read. -> {address: file}, the page's own import map"""
    m = MAP.search(html)
    imports = dict((json.loads(m.group(2)) if m else {}).get("imports") or {})
    out, todo = {}, [(u, "/") for _, u, _ in TAG.findall(html)] + [(n, "/") for n in IMPORTS.findall(MAP.sub("", html))]
    while todo:
        name, here = todo.pop()
        url = _resolve(name, here, imports)
        full = _file(viewer, url) if url and url not in out else None
        if full:
            out[url] = full
            if full.endswith((".js", ".mjs")):
                todo += [(n, url) for n in _imports(full)]
    return out, imports


def write(html, viewer, salt):
    """Only for a page with an import map: without one, a script could be loaded twice, by a tag with its mark and by an import without."""
    if not MAP.search(html):
        return html
    there, imports = files(html, viewer)
    to = {u: f"{u}?v={mark(f, salt)}" for u, f in sorted(there.items())}
    full = {}
    for k, v in imports.items():
        full[k] = to.get(v, v)
        if k.endswith("/"):                            # "three/addons/": each file behind it by itself, because the browser looks a name up only once
            full.update({k + u[len(v):]: t for u, t in to.items() if u.startswith(v)})
    full.update({u: t for u, t in to.items() if u.endswith((".js", ".mjs"))})
    text = json.dumps({"imports": full}, separators=(",", ":")).replace("<", "\\u003c")
    html = TAG.sub(lambda m: m.group(1) + to.get(m.group(2), m.group(2)) + m.group(3), html)
    return MAP.sub(lambda m: m.group(1) + text + m.group(3), html, count=1)


def page(path, viewer, salt, name=lambda text: text):
    """write() for a file, remembered as long as nothing in it or behind it changes. name: puts the assistant's name in."""
    with LOCK:
        key = (path, salt)
        was = DONE.get(key)
        if was and all(os.path.isfile(f) and _stamp(f) == s for f, s in was[0].items()):
            return was[1]
        with open(path, encoding="utf-8") as f:
            html = name(f.read())
        there, _ = files(html, viewer)
        made_of = {f: _stamp(f) for f in (path, *there.values())}
        out = write(html, viewer, salt)
        if len(DONE) > 12:
            DONE.clear()
        DONE[key] = (made_of, out)
        return out
