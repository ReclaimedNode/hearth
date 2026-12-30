#!/usr/bin/env python3
"""The tour ("show me around", viewer/v8/tour.js) in real browsers on the real server: Chromium, and Firefox and WebKit (Safari's engine) where they are installed. It comes
once for each person, in a household with accounts too; a child is told nothing about settings; it waits while something is open or somebody types or talks; the card is always
in the window and free of what is lit; and it uses the assistant's own name. Needs Playwright; skipped otherwise.

    python3 tests/test_panels_tour.py
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:300]})" if detail and not ok else ""))


try:
    from playwright.sync_api import sync_playwright
except Exception:  # noqa: BLE001
    print("PASS skipped (Playwright not installed here)")
    print("\n1/1 passed")
    sys.exit(0)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


WORK = tempfile.mkdtemp(prefix="jarvis-tour-")
for f in os.listdir(SRC):
    src = os.path.join(SRC, f)
    if f.endswith(".py") or f in ("bays", "notes", "viewer", "agent", "deploy"):
        (shutil.copytree(src, os.path.join(WORK, f), ignore=shutil.ignore_patterns("__pycache__", "remembered"))
         if os.path.isdir(src) else shutil.copy(src, os.path.join(WORK, f)))

# ---- stub ES modules for the 3D libraries
V = os.path.join(WORK, "viewer")
names = set()
for fn in [os.path.join(V, "index.html")] + [os.path.join(V, "v8", x) for x in os.listdir(os.path.join(V, "v8"))]:
    names |= set(re.findall(r"\bTHREE\.([A-Za-z_]\w*)", open(fn, encoding="utf-8").read()))
STUB = """const H = { get(t, k) { if (k === Symbol.toPrimitive) return () => 0; if (k === 'then') return undefined;
  if (k === Symbol.iterator) return function* () {}; if (k === 'length') return 0; return any(); },
  apply() { return any(); }, construct() { return any(); }, set() { return true; } };
function any() { return new Proxy(function () {}, H); }
"""
ADDONS = {}
esm = os.path.join(V, "vendor", "esm")
os.makedirs(os.path.join(esm, "three", "build"), exist_ok=True)
open(os.path.join(esm, "three", "build", "three.module.js"), "w").write(
    STUB + "".join(f"export const {n} = any();\n" for n in sorted(names)) + "export default any();\n")
for f in ("3d-force-graph.mjs", "three-spritetext.mjs"):
    open(os.path.join(esm, f), "w").write(STUB + "export default any();\n")
for f in os.listdir(os.path.join(V, "v8")):
    for what, where in re.findall(r'import \{([^}]*)\} from "three/addons/([^"]+)"', open(os.path.join(V, "v8", f), encoding="utf-8").read()):
        ADDONS.setdefault(where, set()).update(w.split(" as ")[0].strip() for w in what.split(",") if w.strip())
# (the stubs are test files: VERSIONS.txt is not touched, test J runs on the real tree)

# ---- a fake brain on loopback
BRAIN = []


class Brain(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send({"data": [{"id": "fake-brain"}]})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        BRAIN.append(json.dumps(d.get("messages") or [])[-300:])
        self._send({"choices": [{"message": {"role": "assistant", "content": "Four business hours, sir, same day for business customers [0]."},
                                 "finish_reason": "stop"}], "usage": {}})


bport, jport = free_port(), free_port()
bs = ThreadingHTTPServer(("127.0.0.1", bport), Brain)
threading.Thread(target=bs.serve_forever, daemon=True).start()
cfg = json.load(open(os.path.join(WORK, "deploy", "config.hub.json")))
cfg["notes_dir"] = "notes"
cfg["brand"] = "Smith Family Jarvis"
cfg.pop("database", None)
cfg["reflex"] = {"url": f"http://127.0.0.1:{bport}/v1", "model": "qwen3-1.7b"}   # a LOCAL reflex that answers /models (the fake brain)
for b in cfg["brains"].values():
    if b.get("api") != "anthropic":
        b["base_url"] = f"http://127.0.0.1:{bport}/v1"; b["api_key"] = "none"
cfg["boot_brain"] = "network"
cfg.setdefault("bays", {})["brain"] = "network"
for prof in cfg.get("profiles", {}).values():
    prof.pop("voice", None); prof.pop("hearing", None)
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"), indent=2)
subprocess.run([sys.executable, "build.py"], cwd=WORK, capture_output=True, timeout=120)
log = open(os.path.join(WORK, "server.log"), "w")
srv = subprocess.Popen([sys.executable, "server.py"], cwd=WORK, env=dict(os.environ, KG_PORT=str(jport), KG_HOST="127.0.0.1"),
                       stdout=log, stderr=subprocess.STDOUT)
BASE = f"http://127.0.0.1:{jport}"
for _ in range(80):
    try:
        urllib.request.urlopen(BASE + "/", timeout=1); break
    except Exception:  # noqa: BLE001
        time.sleep(0.5)


sys.path.insert(0, WORK)
import frontdoor  # noqa: E402
import name_link  # noqa: E402

SHOTS = os.environ.get("JARVIS_SHOTS")
LOOK = """() => { const t = document.getElementById('tour'); if (!t) return null; const c = t.querySelector('.card').getBoundingClientRect(), d = t.querySelector('.ring').getAttribute('d') || '', ring = t.querySelector('.ring').getBBox();
  const over = ring.width && c.left < ring.x + ring.width && ring.x < c.right && c.top < ring.y + ring.height && ring.y < c.bottom, holes = (d.match(/M/g) || []).length;
  return { title: txt('tourTitle'), text: txt('tourText'), count: t.querySelector('.count').textContent, inside: c.left >= 0 && c.top >= 0 && c.right <= innerWidth + .5 && c.bottom <= innerHeight + .5, over: holes === 1 && over, holes, top: t.contains(document.elementFromPoint(innerWidth - 40, innerHeight - 20)) }; }"""


def tour(pg):
    """Every stop, one after the other, with Next."""
    out = []
    for _ in range(12):
        pg.wait_for_timeout(330)
        now = pg.evaluate(LOOK)
        if not now:
            break
        out.append(now)
        pg.click("#tour .next")
    return out


def comes(pg, ms=9000):
    try:
        pg.wait_for_function("() => window.__tour?.open()", timeout=ms)
        return True
    except Exception:  # noqa: BLE001
        return False


def household(engine, br):
    errors = []

    def page(name="Sam", role=None, viewing=None, called="Jarvis", size=(1366, 860), touch=False, ctx=None, before=""):
        """role: with accounts, as the front door has it. ctx: the same browser again."""
        ctx = ctx or br.new_context(viewport={"width": size[0], "height": size[1]}, has_touch=touch, **({"permissions": ["microphone"]} if engine == "chromium" else {}))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)[:200]))
        pg.add_init_script("window.__tourAnyway = true; window.txt = (id) => document.getElementById(id)?.textContent || '';" + before)
        if role:
            me = "<script>" + frontdoor.ME_JS.replace("__ME__", json.dumps({"name": name, "role": role, "family": "Smith", "viewing": viewing})) + "</script>"

            def door(r):                                        # first thing in the page, as the front door puts it there
                got = r.fetch()
                r.fulfill(response=got, body=got.text().replace("<head>", "<head>" + me, 1), headers={"content-type": "text/html; charset=utf-8"})
            pg.route(re.compile(re.escape(BASE) + r"/(\?.*)?$"), door)
        elif name:
            pg.add_init_script(f"try {{ localStorage.setItem('kg.person', {json.dumps(name)}); }} catch (e) {{}}")
        if called != "Jarvis":
            def named(r):
                fn = r.request.url.split("?")[0].split(str(jport), 1)[1].lstrip("/") or "index.html"
                got = r.fetch()
                r.fulfill(response=got, body=name_link.page(open(os.path.join(V, fn), encoding="utf-8").read(), called), headers={"content-type": got.headers["content-type"]})
            pg.route(re.compile(re.escape(BASE) + r"/(\?.*)?$"), named); pg.route(re.compile(r"/v8/(?!graph-data)[\w-]+\.js"), named)
        pg.route(re.compile(r"/(?:sim|part)/x1\b"), lambda r: r.fulfill(status=200, content_type="application/json", body='{"id":"x1","status":"writing","title":"x","lines":1}'))
        pg.route("**/three/**/jsm/**", lambda r: r.fulfill(status=200, content_type="text/javascript", body=STUB + "".join(
            f"export const {n} = any();\n" for n in sorted(ADDONS.get(r.request.url.split("/jsm/", 1)[1].split("?")[0], ())))))
        pg.goto(BASE + "/?mute=1", wait_until="load")
        pg.wait_for_function("() => window.__tour && window.__jarvis && window.JarvisPanels", timeout=30000)
        return ctx, pg

    say = lambda what, ok, more="": check(f"{engine}: {what}", ok, more)  # noqa: E731
    ctx, pg = page()
    here = comes(pg)
    say("it comes by itself the first time", here)
    seen = tour(pg) if here else []
    say("eight stops, each one lit, the card inside the window and beside it", len(seen) == 8 and all(s["inside"] and not s["over"] and s["holes"] for s in seen), seen)
    say("without accounts the last one is Help and Settings", seen and seen[-1]["title"] == "Help and Settings" and "Settings has" in seen[-1]["text"], seen[-1:])
    _, again = page(ctx=ctx)
    say("not a second time", not comes(again, 5000))
    again.evaluate("__jarvisAsk('show me around')")
    say("but when somebody asks", comes(again))
    again.keyboard.press("ArrowRight"); again.keyboard.press("ArrowLeft"); again.keyboard.press("Escape")
    say("Escape ends it", not again.evaluate("__tour.open()"))
    again.close()
    _, other = page("Quinn", ctx=ctx)
    say("somebody else in the same browser gets it too", comes(other)); ctx.close()

    ctx, pg = page(name="")
    say("it waits for the answer to “Who's exploring?”", not comes(pg, 4500) and pg.evaluate("document.getElementById('whoDialog').classList.contains('show')"))
    pg.fill("#whoInput", "Robin"); pg.click("#whoForm button")
    say("and comes after it", comes(pg)); ctx.close()

    # with accounts
    ctx, pg = page("Sam", role="adult")
    seen = tour(pg) if comes(pg) else []
    say("with accounts, a grown-up: Settings is in the bar at the bottom, and both are lit", len(seen) == 8 and seen[-1]["title"] == "Help and Settings" and seen[-1]["holes"] == 2, seen[-1:])
    say("the bar at the bottom lies under the dark", seen and all(s["top"] for s in seen), seen)
    _, kid = page("Quinn", role="child", ctx=ctx)
    seen = tour(kid) if comes(kid) else []
    say("a child, after a grown-up in the same browser: once too, and not a word about settings", len(seen) == 8 and seen[-1]["title"] == "Help" and not any("Settings" in s["text"] for s in seen), seen[-1:])
    _, few = page("Avis", role="child", ctx=ctx, before="document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); s.textContent = '.pchip[data-panel=tools]{display:none!important}'; document.head.append(s); });")
    seen = tour(few) if comes(few) else []
    say("whoever has no Tools gets one stop less", len(seen) == 7 and not any(s["title"] == "Tools" for s in seen), [s["title"] for s in seen])
    _, look = page("Sam2", role="adult", viewing="Quinn", ctx=ctx)
    say("not while a grown-up looks at somebody else's", not comes(look, 4500)); ctx.close()

    # not in the middle of something
    for what, on, off in (("the Workshop", "__fable.open({ id: 'x1', kind: 'car', title: 'x' })", "__fable.close(true)"), ("the Lab", "__lab.open('x1')", "__lab.close(true)"), ("the Bench", "__bench.open('x1')", "__bench.close(true)"),
                          ("the player of the Camera", "__film.play({ id: 'x1', title: 'x' })", "__film.stop()"), ("the shelf of saved builds", "__fable.shelf.panel(true)", "__fable.shelf.panel(false)"),
                          ("a panel", "JarvisPanels.show ? JarvisPanels.show('help') : document.querySelector('.pchip[data-panel=help]').click()", "JarvisPanels.close()"),
                          ("a half-written question", "(() => { const i = document.getElementById('j-input'); i.focus(); i.value = 'what about'; })()", "document.getElementById('j-input').value = ''")):
        if engine != "chromium" and what not in ("the Workshop", "a half-written question"):
            continue                                            # what is open is told by the page itself: once is enough
        ctx, pg = page()
        if on.startswith("__"):
            pg.wait_for_function("() => window." + on.split(".")[0], timeout=5000)
        pg.evaluate("() => { " + on + "; }")
        first = comes(pg, 4000)
        pg.evaluate("() => { " + off + "; }")
        say(f"it waits for {what}", not first and comes(pg), first); ctx.close()
    ctx, pg = page()
    pg.evaluate("() => import('/v8/desk.js').then(({ now }) => { window.__talks = true; now.talking = true; setInterval(() => { now.talking = window.__talks; }, 40); })")
    first = comes(pg, 4000)
    pg.evaluate("() => { window.__talks = false; }")
    say("it waits for somebody who is talking", not first and comes(pg), first); ctx.close()

    # another name, and small windows
    ctx, pg = page(called="Hearth")
    seen = tour(pg) if comes(pg) else []
    words = " ".join(s["title"] + " " + s["text"] for s in seen)
    say("a household's own name is in the words", "Hey Hearth" in words and "What Hearth is doing" in words and "Jarvis" not in words, words); ctx.close()
    for size in ((390, 760), (844, 390), (820, 1180), (1728, 1050)) if engine == "chromium" else ((390, 760), (820, 1180)):
        ctx, pg = page(size=size, touch=size[0] < 1000)
        seen = tour(pg) if comes(pg) else []
        if SHOTS and size[0] == 390:
            pg.evaluate("__tour.start()"); pg.wait_for_timeout(400); pg.screenshot(path=os.path.join(SHOTS, f"tour-{engine}.png"))
        say(f"{size[0]} by {size[1]}: the card is in the window and beside the button", len(seen) >= 4 and all(s["inside"] and not s["over"] for s in seen), seen); ctx.close()
    say("no errors on the page", not errors, errors[:3])


try:
    with sync_playwright() as pw:
        for engine in ("chromium", "firefox", "webkit"):
            kind = getattr(pw, engine)
            if engine != "chromium" and not os.path.exists(kind.executable_path):
                print(f"SKIP: {engine} is not installed")
                continue
            br = kind.launch(**({"args": ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]} if engine == "chromium" else {}))
            household(engine, br)
            br.close()
finally:
    srv.terminate(); bs.shutdown(); shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
