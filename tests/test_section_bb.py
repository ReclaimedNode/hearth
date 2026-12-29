#!/usr/bin/env python3
"""Section BB: pages that load faster (2.5.1). A connection stays open for the next request, so every answer has to say how long it is, and nothing of one request may be left for the next; and scripts that the browser keeps
without asking, by an address that changes with what is in them: an update never leaves an old script beside a new page.

    python3 tests/test_section_bb.py
"""
import gzip
import http.client
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import types

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-bb-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import name_link  # noqa: E402
import pagekeep  # noqa: E402
import server  # noqa: E402
import standby  # noqa: E402
import webguard  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:900]})" if detail and not ok else ""), flush=True)


VIEW = os.path.join(WORK, "viewer")
shutil.copytree(os.path.join(SRC, "viewer"), VIEW, ignore=shutil.ignore_patterns("mediapipe", "*.mp4", "graph-data.js"))
# the 3D libraries are not in the repository: small ones of the same shape do
ESM = os.path.join(VIEW, "vendor", "esm")
shutil.rmtree(ESM, ignore_errors=True)
for path, text in {"three/build/three.module.js": 'export * from "./three.core.js"; ' + "/* */" * 300, "three/build/three.core.js": "globalThis.CORE = (globalThis.CORE || 0) + 1; export const core = 1; export class Controls {}",
                   "three/examples/jsm/controls/OrbitControls.js": 'import { Controls } from "three"; export class OrbitControls extends Controls {}', "3d-force-graph.mjs": 'import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js"; import "../esm/three/build/three.core.js"; export default OrbitControls;',
                   "three-spritetext.mjs": 'import * as T from "three"; export default T;'}.items():
    os.makedirs(os.path.dirname(os.path.join(ESM, path)), exist_ok=True)
    open(os.path.join(ESM, path), "w").write(text)
server.VIEWER = VIEW


class Odd(types.ModuleType):
    """Routes that answer the way a careless module might."""

    def handle(self, h, method, path, payload):
        if path == "/odd/endless":                             # says nothing about its length
            h.send_response(200); h.send_header("Content-Type", "text/plain"); h.end_headers(); h.wfile.write(b"some words")      # noqa: E702
        elif path == "/odd/twice":                             # breaks in the middle of its answer: a second one follows
            h.send_response(200); h.send_header("Content-Length", "50"); h.end_headers(); h.wfile.write(b"half")      # noqa: E702
            raise RuntimeError("broke")
        elif path == "/odd/none":
            h.send_response(204); h.end_headers()      # noqa: E702
        elif path == "/odd/leave":
            server.TURN.sink, standby.TURN.news, server.tools_mod.CURRENT.client_ip = "left", {"by": "left"}, "192.168.1.9"
            h._json({"ok": True})
        elif path == "/odd/find":
            h._json({"left": [getattr(server.TURN, "sink", None), getattr(standby.TURN, "news", None), server.tools_mod.CURRENT.get("client_ip")], "thread": threading.get_ident()})
        else:
            return False
        return True


server.LOADED_TOOL_MODULES["odd"] = Odd("odd")
cfg = json.load(open(os.path.join(SRC, "deploy", "config.hub.json"), encoding="utf-8"))
cfg["people"] = ["Sam"]
name_link.name = lambda c=None: "Jarvis"
httpd = webguard.Server(("127.0.0.1", 0), server.Handler)
httpd.cfg = cfg
threading.Thread(target=httpd.serve_forever, daemon=True).start()
PORT = httpd.server_port
sys.stderr = open(os.path.join(WORK, "log"), "w")              # (one line for each request)


class Line:
    """One connection, for as long as the server keeps it."""

    def __init__(self):
        self.c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=8)

    def __call__(self, path, method="GET", body=None, **headers):
        if self.c.sock is None:
            self.c.connect()
        self.sock = self.c.sock
        self.c.request(method, path, body=body, headers={k.replace("_", "-"): v for k, v in headers.items()})
        r = self.c.getresponse()
        data = r.read()
        return types.SimpleNamespace(code=r.status, head={k.lower(): v for k, v in r.getheaders()}, data=data, version=r.version, kept=self.c.sock is self.sock and not r.will_close)


# ================================================================ 1. a connection that stays open
ask = Line()
first = [ask(p) for p in ("/", "/v8/lab.js", "/api/people", "/api/state", "/nothing", "/jarvis-face.png", "/api/jobs?job=x", "/desk.css", "/odd/none", "/odd/find")]
check("ten requests go over one connection, each answer with its length", [r.code for r in first] == [200, 200, 200, 200, 404, 200, 404, 200, 204, 200] and first[0].version == 11 and [r.kept for r in first] == [True] * 4 + [False] + [True] * 5, [(r.code, r.kept) for r in first])
r = ask("/v8/lab.js", If_None_Match=first[1].head["etag"])
check("“still the same” needs no length and no new connection", r.code == 304 and r.kept and ask("/api/people").code == 200)
r = ask("/odd/endless")
check("an answer without a length ends its connection, so that nobody waits for more", r.data == b"some words" and not r.kept and r.head["connection"] == "close")
raw = socket.create_connection(("127.0.0.1", PORT), 8)
raw.sendall(b"GET /odd/twice HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\nGET /api/people HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
got = b""
while piece := raw.recv(9000):
    got += piece
check("after an answer that broke in the middle nothing more comes over that connection", got.count(b"HTTP/1.1 200") == 1 and b'"people"' not in got, got[-300:])
r = [ask("/api/people", "GET", b"x" * 10, Content_Type="application/json"), ask("/feedback", "POST", b"{}" * 40, Content_Type="text/plain")]
check("a body that nobody read is not taken for the next request", not r[0].kept and r[1].code == 415 and not r[1].kept, [(x.code, x.kept) for x in r])
r = ask("/forget", "POST", b'{"path": "../x"}', Content_Type="application/json")
check("one that was read leaves the connection as it is", r.kept and ask("/api/people").code == 200, (r.code, r.head))
r = ask("/v8/lab.js", "HEAD")
check("a question for the head alone", r.code == 200 and r.data == b"" and ask("/api/people").code == 200)
raw = socket.create_connection(("127.0.0.1", PORT), 8)
raw.sendall(b"GET /api/people HTTP/1.0\r\n\r\n")
got = b""
while piece := raw.recv(9000):
    got += piece
check("a caller that speaks the old way gets one answer and the end", b"200 OK" in got and b'"people"' in got)
ask = Line()
before = json.loads(ask("/odd/find").data)["thread"]
ask("/odd/leave")
now = json.loads(ask("/odd/find").data)
check("nothing of one request is left for the next on the same connection", now == {"left": [None, None, None], "thread": before}, now)
t = time.time()
[ask("/api/people") for _ in range(50)]
check("small answers don't wait for a receipt: fifty in well under two seconds", time.time() - t < 1.2, time.time() - t)

# ================================================================ 2. scripts that the browser keeps
page = ask("/")
html = page.data.decode()
urls = dict(re.findall(r'(?:src|href)="(/[^"?]+)\?v=([0-9a-f]{16})"', html))
imports = json.loads(pagekeep.MAP.search(html).group(2))["imports"]
check("the page names its scripts and styles by what is in them, itself never", {"/v8/guard.js", "/v8/lab.js", "/desk.css", "/vendor/esm/three/build/three.core.js"} <= set(urls) and page.head["cache-control"] == "no-cache" and len(urls) > 30, len(urls))
r = ask(f"/v8/lab.js?v={urls['/v8/lab.js']}")
check("by that address a script may be kept for a year", r.head["cache-control"] == "private, max-age=31536000, immutable" and b"The Lab on the desk" in r.data, r.head)
check("by another or none it may not", all(ask(p).head["cache-control"] == "no-cache" for p in ("/v8/lab.js", "/v8/lab.js?v=0123456789abcdef", "/v8/lab.js?v=" + urls["/v8/guard.js"])))
mark = lambda u: u.split("?v=")[-1] if "?v=" in u else None      # noqa: E731
check("every script has one address only, whether a tag or an import asks", all(mark(imports.get(u, "")) == v for u, v in urls.items() if u.endswith((".js", ".mjs"))), [u for u, v in urls.items() if u.endswith(".js") and mark(imports.get(u, "")) != v])
check("... also by its short name, and by a name with a folder in it", imports["three"] == imports["/vendor/esm/three/build/three.module.js"] and imports["three/addons/controls/OrbitControls.js"] == imports["three/examples/jsm/controls/OrbitControls.js"] == imports["/vendor/esm/three/examples/jsm/controls/OrbitControls.js"]
      and imports["three/addons/"] == "/vendor/esm/three/examples/jsm/")
check("the parts that only scripts import are there too", {"/v8/tray.js", "/v8/phrases.js", "/v8/workshop-shelf.js", "/vendor/esm/three/examples/jsm/controls/OrbitControls.js"} <= set(imports))
check("the notes are never kept", "graph-data" not in json.dumps(imports) and 'src="/v8/graph-data.js"' in html)
hashes = page.head["content-security-policy"].split("script-src ")[1].split(";")[0]
check("the policy allows exactly the page's own import map", server.script_hashes(page.data).split()[0] in hashes and "'unsafe-inline'" not in hashes)
r = ask(f"/v8/lab.js?v={urls['/v8/lab.js']}", Accept_Encoding="gzip")
check("packed too", r.head["content-encoding"] == "gzip" and "immutable" in r.head["cache-control"] and b"The Lab on the desk" in gzip.decompress(r.data))

lab = os.path.join(VIEW, "v8", "lab.js")
was, text = os.stat(lab), open(lab, encoding="utf-8").read()


def change(new):
    """An update that leaves the size alone, and the time to the second."""
    with open(lab + ".new", "w", encoding="utf-8") as f:
        f.write(new)
    os.utime(lab + ".new", ns=(was.st_atime_ns, was.st_mtime_ns + 1))
    os.replace(lab + ".new", lab)


change(text.replace("The Lab on the desk", "The Lab on the DESK"))
urls2 = dict(re.findall(r'(?:src|href)="(/[^"?]+)\?v=([0-9a-f]{16})"', ask("/").data.decode()))
r = ask(f"/v8/lab.js?v={urls['/v8/lab.js']}")
check("after an update the page names a new address, for what changed and nothing else", {u for u in urls if urls[u] != urls2.get(u)} == {"/v8/lab.js"}, [u for u in urls if urls[u] != urls2.get(u)])
check("a page that was open asks by the old one: it gets the new script, and it isn't kept under that address", r.head["cache-control"] == "no-cache" and b"on the DESK" in r.data)
check("the new address may be kept", "immutable" in ask(f"/v8/lab.js?v={urls2['/v8/lab.js']}").head["cache-control"])
change(text)
check("back to the version before: its address is the old one again, and right", dict(re.findall(r'src="(/[^"?]+)\?v=([0-9a-f]{16})"', ask("/").data.decode()))["/v8/lab.js"] == urls["/v8/lab.js"] and b"on the desk" in ask(f"/v8/lab.js?v={urls['/v8/lab.js']}").data)

name_link.name = lambda c=None: "Hearth"
named = ask("/")
urls3 = dict(re.findall(r'(?:src|href)="(/[^"?]+)\?v=([0-9a-f]{16})"', named.data.decode()))
r = ask(f"/v8/lab.js?v={urls3['/v8/lab.js']}")
check("another name for the assistant is another address, with that name in it", urls3["/v8/lab.js"] != urls["/v8/lab.js"] and "immutable" in r.head["cache-control"] and "immutable" not in ask(f"/v8/lab.js?v={urls['/v8/lab.js']}").head["cache-control"]
      and b"<title>Hearth</title>" in named.data and server.script_hashes(named.data).split()[0] in named.head["content-security-policy"])
name_link.name = lambda c=None: "Jarvis"
import preflight  # noqa: E402
check("the self-check still finds the page to be the file on disk, and would notice a changed one", preflight.unmarked(page.data) == preflight.unmarked(open(os.path.join(VIEW, "index.html"), "rb").read()) != preflight.unmarked(page.data.replace(b"ONLINE", b"online")))
check("a page without an import map is left alone", ask("/lab-open.html").data == open(os.path.join(VIEW, "lab-open.html"), "rb").read())

try:
    from playwright.sync_api import sync_playwright
    exe = next((x for x in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/google-chrome-stable") if os.path.isfile(x)), None)
    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
except Exception as e:  # noqa: BLE001
    browser = None
    print(f"      (not tried in a browser: {e.__class__.__name__})")
if browser:
    open(os.path.join(VIEW, "small.html"), "w").write(pagekeep.MAP.search(open(os.path.join(VIEW, "index.html"), encoding="utf-8").read()).group(0)
                                                      + '<script type="module" src="/v8/one.js"></script><script type="module" src="/v8/two.js"></script>')
    one = os.path.join(VIEW, "v8", "one.js")
    open(one, "w").write('globalThis.RUN = (globalThis.RUN || []).concat("one 1"); import { OrbitControls } from "three/addons/controls/OrbitControls.js"; import { Controls } from "three"; globalThis.SAME = new OrbitControls() instanceof Controls;')
    open(os.path.join(VIEW, "v8", "two.js"), "w").write('import "/v8/one.js"; import "3d-force-graph"; import "./phrases.js"; globalThis.READY = 1;')
    ctx = browser.new_context()

    def visit(pg):
        asked = []
        pg.on("response", lambda r: None if r.from_service_worker else asked.append(r))
        pg.goto(f"http://127.0.0.1:{PORT}/small.html")
        pg.wait_for_function("globalThis.READY")
        return pg.evaluate("[globalThis.RUN, globalThis.CORE, globalThis.SAME, performance.getEntriesByType('resource').filter((e) => e.transferSize > 0).length]")
    pg = ctx.new_page()
    a = visit(pg)
    b = visit(ctx.new_page())
    check("in a browser every script runs once, whoever imports it", a[:3] == [["one 1"], 1, True] and a[3] >= 6, a)
    check("the second visit asks for none of them", b == [["one 1"], 1, True, 0], b)
    open(one, "a").write('\nglobalThis.RUN[0] = "one 2";')
    c = visit(ctx.new_page())
    check("after an update only the changed one travels, and the new one runs", c == [["one 2"], 1, True, 1], c)
    browser.close()
    playwright.stop()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.stdout.flush()
os._exit(0 if all(RESULTS) else 1)
