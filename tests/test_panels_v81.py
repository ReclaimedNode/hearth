#!/usr/bin/env python3
"""V8.1's own page (viewer/index.html) on our server, in a real browser (needs Playwright; skipped otherwise).

The 3D libraries are replaced by STUB modules here (the real ones come from setup_vendor.py on the hub, and this
sandbox has no npm): every name the page uses from three / 3d-force-graph / three-spritetext answers harmlessly, so
the page's own code, ours and V8.1's, runs for real. A fake brain answers on loopback. Checks:
  the page loads with the brand from config and every outside request blocked and counted (there must be none),
  the routes V8.1's page calls answer in V8.1's shapes, ask -> answer, the inbox card shows and goes, the filter
  counts, Mic off closes the microphone itself (and is remembered, and Ctrl+Shift+M brings it back), the Running-on
  pill, the Tools panel's setup checklist, the missing-libraries banner, desktop + phone screenshots.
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
import urllib.error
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


WORK = tempfile.mkdtemp(prefix="jarvis-v81-")
SHOTS = os.environ.get("JARVIS_SHOTS") or os.path.join(WORK, "shots")
os.makedirs(SHOTS, exist_ok=True)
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
esm = os.path.join(V, "vendor", "esm")
REAL3D = os.environ.get("HOLO_REAL") and os.path.exists(os.path.join(esm, "3d-force-graph.mjs"))   # debug: keep the real libraries
os.makedirs(os.path.join(esm, "three", "build"), exist_ok=True)
REAL3D or open(os.path.join(esm, "three", "build", "three.module.js"), "w").write(
    STUB + "".join(f"export const {n} = any();\n" for n in sorted(names)) + "export default any();\n")
for f in () if REAL3D else ("3d-force-graph.mjs", "three-spritetext.mjs"):
    open(os.path.join(esm, f), "w").write(STUB + "export default any();\n")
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


def api(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw.decode("utf-8", "ignore"))
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"{}")
        except ValueError:
            return e.code, raw.decode("utf-8", "ignore")


OVERLAP = """() => {
  const sel = ['#j-orb', '#jarvisAvatar', '#j-state-pill', '#j-brain > span', '#avatarPick', '#eyesChip', '#watchChip', '#holoChip', '#focusChip',
    '#reflexChip', '#j-tasks', '#j-inbox', '#rx .top', '#rx .strip', '#rx .banner', '#j-answer', '#j-input', '#j-mic', '#j-mute', '#j-live',
    'header#kgbar .who', '#legend', '#hud', '#side', '#kgOrgans'];
  const box = [];
  for (const s of sel) { const e = document.querySelector(s); if (!e) continue; const cs = getComputedStyle(e);
    if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity === 0) continue;
    if (s === '#kgOrgans' && cs.display === 'contents') continue;
    const r = e.getBoundingClientRect(); if (r.width < 2 || r.height < 2 || r.right <= 0 || r.left >= innerWidth) continue; box.push([s, r]); }
  const same = (a, b) => (a === '#j-input' || a === '#j-mic' || a === '#j-mute' || a === '#j-live') && (b === '#j-input' || b === '#j-mic' || b === '#j-mute' || b === '#j-live')
    || (a === '#j-orb' && b === '#jarvisAvatar') || (a === '#jarvisAvatar' && b === '#j-orb')
    || (a === '#kgOrgans' && /Chip$/.test(b)) || (b === '#kgOrgans' && /Chip$/.test(a))
    || (a.startsWith('#rx') && b.startsWith('#rx'));
  const hits = [];
  for (let i = 0; i < box.length; i++) for (let j = i + 1; j < box.length; j++) {
    const [a, r] = box[i], [b, q] = box[j]; if (same(a, b)) continue;
    const w = Math.min(r.right, q.right) - Math.max(r.left, q.left), h = Math.min(r.bottom, q.bottom) - Math.max(r.top, q.top);
    if (w > 2 && h > 2) hits.push(a + ' x ' + b);
  }
  const off = box.filter(([s, r]) => s !== '#kgOrgans' && (r.left < -1 || r.top < -1 || r.right > innerWidth + 1 || r.bottom > innerHeight + 1)
    && !(s.endsWith('Chip') && document.body.classList.contains('kg-narrow'))).map(([s]) => s);
  return { hits, off, scroll: document.documentElement.scrollWidth <= innerWidth + 1, n: box.length };
}"""
NARROW = """() => {
  const r = (s) => document.querySelector(s) && document.querySelector(s).getBoundingClientRect();
  const orb = r('#j-orb'), pick = r('#avatarPick'), org = r('#kgOrgans'), ans = r('#j-answer'), dock = r('#j-input').top;
  const chips = ['eyesChip', 'holoChip', 'focusChip', 'reflexChip'].map((i) => document.getElementById(i)).filter(Boolean);
  const strip = document.querySelector('#rx .strip');
  return { ringSmallTopRight: orb.width <= 130 && orb.right >= innerWidth - 20 && orb.top < 200,
           pickUnderRing: pick.top >= orb.bottom - 2 && pick.right >= innerWidth - 20,
           organsOneRow: chips.length >= 3 && chips.every((c) => c.parentNode.id === 'kgOrgans') && org.height < 50 && org.bottom <= dock,
           organsScroll: getComputedStyle(document.getElementById('kgOrgans')).overflowX === 'auto',
           reflexPillOnly: !strip || getComputedStyle(strip).display === 'none',
           tasksBehindChip: getComputedStyle(document.getElementById('j-tasks')).display === 'none' && !!document.getElementById('kg-j-tasks-chip')
             && getComputedStyle(document.getElementById('kg-j-tasks-chip')).display !== 'none',
           answerFullWidth: ans.width >= innerWidth - 24 && ans.bottom <= dock + 1,
           dockFits: r('#j-mute').right <= innerWidth && r('#j-input').left >= 0,
           headerOneLine: r('header#kgbar .who').height < 44,
           headerNotClipped: document.querySelector('header#kgbar .who').scrollWidth <= document.querySelector('header#kgbar .who').clientWidth + 1 };
}"""
MIC = """() => ({ live: window.KG.liveMics(), off: !!window.KG.micOff, chip: document.getElementById('earsMute').textContent,
  hf: !!(window.__jarvis && window.__jarvis.hearing && window.__jarvis.hearing()) })"""
# ---- the library installer copies every file the real 3D libraries import (2026-10-30: the controls were missing on
# the hub, so the page stopped at "loading…"). The stubs above import nothing, so check the resolver itself.
sys.path.insert(0, WORK)
import setup_vendor as _sv  # noqa: E402
_fake = tempfile.mkdtemp(prefix="jarvis-esm-")
os.makedirs(os.path.join(_fake, "three", "build")); open(os.path.join(_fake, "three", "build", "three.module.js"), "w").write("export {};")
open(os.path.join(_fake, "3d-force-graph.mjs"), "w").write('import{OrbitControls as o}from"three/examples/jsm/controls/OrbitControls.js";import*as t from"three";')
_gone = _sv.missing_imports(_fake)
check("library check: an import of a file that wasn't copied is caught", _gone == ["three/examples/jsm/controls/OrbitControls.js"], _gone)
os.makedirs(os.path.join(_fake, "three", "examples", "jsm", "controls"))
open(os.path.join(_fake, "three", "examples", "jsm", "controls", "OrbitControls.js"), "w").write('import{X}from"../math/SimplexNoise.js";')
check("library check: relative imports inside three.js are followed too", _sv.missing_imports(_fake) == ["three/examples/jsm/math/SimplexNoise.js"],
      _sv.missing_imports(_fake))
check("library installer copies three.js's controls and math (3d-force-graph and the add-ons need them)",
      {"examples/jsm/controls", "examples/jsm/math"} <= set(_sv.THREE_DIRS), _sv.THREE_DIRS)
shutil.rmtree(_fake, ignore_errors=True)
try:
    # ---- 2.0.4: the self-check knows a page with the household's name in it from a changed file (it put 2.0.3 back on a real hub)
    def served(prep=""):
        code = prep + "import preflight as p; p.check_served_match(); print(p.RESULTS if hasattr(p, 'RESULTS') else '')"
        return subprocess.run([sys.executable, "-c", code], cwd=WORK, env=dict(os.environ, KG_URL=BASE), capture_output=True, text=True, timeout=120).stdout
    page0 = urllib.request.urlopen(BASE + "/", timeout=10)
    out = served()
    check("a named assistant: the self-check says the pages served are the ones on disk", cfg["app"]["name"] == "Hearth"
          and page0.headers.get("X-Assistant-Name") == "Hearth" and "\u2714" in out and "\u2718" not in out, out[-400:])
    out = served("import name_link as n; n.page = lambda t, w: t; ")
    check("... and it still notices when what is served is anything else", "\u2718" in out, out[-300:])
    # ---- the routes V8.1's page calls, in V8.1's shapes
    st, d = api("GET", "/api/brand")
    check("GET /api/brand: the brand from config (never the business name)", st == 200 and d.get("name") == "SMITH FAMILY JARVIS", d)
    import compat_link as _CL
    _keep = _CL.cfg
    try:
        _CL.cfg = lambda: {"business": {"name": "Example Co LLC"}, "owner": {"name": "Riley"}, "family": {"name": "Smith"}}
        _fam = _CL.brand()["name"]
        _CL.cfg = lambda: {"business": {"name": "Example Co LLC"}}
        _solo = _CL.brand()["name"]
        _CL.cfg = lambda: {"app": {"name": "Hearth"}, "owner": {"name": "Riley"}, "family": {"name": "Smith"}}
        _named = _CL.brand()["name"]
    finally:
        _CL.cfg = _keep
    check("the corner names whose Jarvis it is in a family, and plain JARVIS otherwise (not the business)",
          _fam == "RILEY'S JARVIS" and _solo == "JARVIS", (_fam, _solo))
    check("a household that named its assistant sees that name in the corner (2.0.4)", _named == "RILEY'S HEARTH", _named)
    st, js = api("GET", "/v8/graph-data.js")
    g = json.loads(js[js.index("{"):js.rindex("}") + 1]) if st == 200 else {}
    ours = json.loads(open(os.path.join(V, "graph-data.js")).read().split("=", 1)[1].strip().rstrip(";"))
    check("GET /v8/graph-data.js: our notes in V8.1's schema (brand, groups, g/p, s/t), same order as our ids",
          g.get("brand", {}).get("name") and len(g.get("nodes", [])) == len(ours["nodes"]) and g["nodes"][0]["label"] == ours["nodes"][0]["label"]
          and all(n["g"] in g["groups"] for n in g["nodes"]) and g["links"] and {"s", "t"} <= set(g["links"][0]), str(g)[:200])
    for path, keys in (("/api/model", {"model", "default", "brains"}), ("/v8/api/voice", {"name", "default", "voices"}),
                       ("/api/proactive", {"enabled", "time", "due"}), ("/api/inbox", {"cards"}), ("/api/persona", {"skin", "label"}),
                       ("/api/lang?person=Sam", {"code", "spoken"}), ("/focus/state", set()), ("/api/calls", set()), ("/api/pocket", set())):
        st, d = api("GET", path)
        check(f"GET {path} answers ({', '.join(sorted(keys)) or 'json'})", st == 200 and isinstance(d, dict) and keys <= set(d), (st, str(d)[:160]))
    st, d = api("GET", "/api/todo")
    check("GET /api/todo: no Home Assistant here, so the page keeps its own small list", st == 200 and d == {"ready": False, "where": "jarvis"}, (st, d))
    st, d = api("GET", "/api/lists")
    check("GET /api/lists: where the to-do list and the shopping list are kept, and which places are connected",
          st == 200 and d["kinds"]["todo"]["where"] == d["kinds"]["shopping"]["where"] == "jarvis" and d["kinds"]["todo"]["chosen"] is None
          and [(p["id"], p["ready"]) for p in d["places"]] == [("jarvis", True), ("ha", False), ("google", False)] and d["places"][1]["why"], d)
    st, d = api("POST", "/api/lists", {"kind": "todo", "where": "google"})
    check("POST /api/lists: a place that is not connected is refused with the reason, and nothing changes",
          st == 409 and d.get("error") and d["kinds"]["todo"]["chosen"] is None, (st, d))
    st, d = api("POST", "/api/lists", {"kind": "shopping", "where": "jarvis"})
    check("POST /api/lists: a choice is kept", st == 200 and d["kinds"]["shopping"]["chosen"] == "jarvis" and d["kinds"]["todo"]["chosen"] is None, (st, d))
    kept0 = api("GET", "/api/v1/messages?person=Sam")[1].get("latest")
    st, d = api("POST", "/v8/chat", {"question": "what is our support reply goal?", "person": "Sam"})
    unmarked = d
    check("POST /v8/chat: answer, cited nodes only, brain badge", st == 200 and "Four business hours" in d.get("answer", "")
          and d.get("nodes") == [0] and "[0]" not in d["answer"] and d.get("model"), d)
    # ---- 1.15.0: what is asked in the page's question box is kept in the conversation (the History panel, the app)
    before = api("GET", "/api/v1/messages?person=Sam")[1].get("latest")
    check("a turn the page does not mark is not kept (preflight, the drill, the page's own background questions)",
          before == kept0 and "message" not in unmarked, (kept0, before))
    st, d = api("POST", "/v8/chat", {"question": "what is our support reply goal?", "person": "Sam", "keep": True})
    h = api("GET", "/api/v1/messages?person=Sam")[1]
    last = h.get("messages", [])[-2:]
    check("a turn from the question box is kept: the question and the answer, marked as from the page",
          st == 200 and h.get("latest") == (before or 0) + 2 and [m["role"] for m in last] == ["user", "assistant"]
          and all(m["source"] == "page" for m in last) and last[0]["parts"][0]["text"] == "what is our support reply goal?"
          and "Four business hours" in last[1]["parts"][0]["text"] and last[1].get("reply_to") == last[0]["id"]
          and d.get("message") == last[1]["id"] and "action" not in last[1], (st, last))
    st, d = api("POST", "/v8/chat", {"question": "", "person": "Sam", "keep": True})
    check("nothing asked, nothing kept", st == 400 and api("GET", "/api/v1/messages?person=Sam")[1].get("latest") == h.get("latest"))
    st, d = api("POST", "/task", {"text": "call Dana back", "person": "Sam"})
    check("POST /task then /tasks: V8.1's task list", st == 200 and any(t["text"] == "call Dana back" for t in api("POST", "/tasks", {})[1]["tasks"]), d)
    st, d = api("POST", "/inbox_add", {"type": "notify", "title": "Quote ready for Dana", "body": "QUOTE-0042", "speak": False})
    check("POST /inbox_add raises a card the page lists", st == 200 and any(c["title"] == "Quote ready for Dana" for c in d.get("cards", [])), d)
    st, d = api("POST", "/model", {"model": "default", "quiet": 1, "person": "Sam"})
    check("POST /model default (page refresh) is silent", st == 200 and d.get("answer") == "" and d.get("default") is True, d)
    st, d = api("POST", "/focus/start", {"minutes": 1, "person": "Sam"})
    check("POST /focus/start runs V8.1's focus bay", st in (200, 409) and isinstance(d, dict), (st, d))
    api("POST", "/focus/stop", {})
    st, d = api("POST", "/os", {"action": "volume", "value": 30})
    check("POST /os on a machine that isn't a Mac says so plainly", st == 200 and "Mac" in d.get("answer", ""), d)
    req = urllib.request.Request(BASE + "/faces/glass-man.mp4", headers={"Range": "bytes=0-99"})
    with urllib.request.urlopen(req, timeout=10) as r:
        check("the face video is served with HTTP Range (206)", r.status == 206 and len(r.read()) == 100 and "bytes 0-99/" in r.headers.get("Content-Range", ""))
    st, _ = api("GET", "/vendor-holo/vision_bundle.mjs")
    check("/vendor-holo/ serves our patched MediaPipe", st == 200)

    outside, errors, chats = [], [], []
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        ctx = br.new_context(viewport={"width": 1366, "height": 860}, permissions=["microphone"])
        ctx.add_init_script("try { if (!sessionStorage.getItem('t')) { sessionStorage.setItem('t','1'); localStorage.setItem('kg.person', 'Sam'); localStorage.removeItem('kg.earsMuted'); } } catch (e) {}")

        def route(r):
            host = urllib.request.urlparse(r.request.url).hostname or ""
            if host in ("127.0.0.1", "localhost") or r.request.url.startswith(("data:", "blob:")):
                return r.continue_()
            outside.append(r.request.url)
            return r.abort()
        ctx.route("**/*", route)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)[:200]))
        pg.on("request", lambda r: chats.append(r.post_data or "") if r.url.endswith("/v8/chat") else None)
        pg.goto(BASE + "/?mute=1", wait_until="load")
        pg.wait_for_function("() => document.getElementById('j-orb') && document.getElementById('j-orb').style.display === 'block'", timeout=20000)
        pg.wait_for_timeout(2500)
        check("V8.1's page boots on our server (the orb is up, the brand from config is in the corner)",
              "SMITH FAMILY JARVIS" in pg.inner_text("#brandName"), pg.inner_text("#brandName"))
        check("the vendor banner stays away when the libraries are there", pg.locator("#kgVendor").count() == 0)
        c = pg.inner_text("#counts")
        check(f"counts: {c!r}", f"{len(ours['nodes'])} notes" in c, c)
        # the drill's browser half: a page opened with ?drill=<turn> reports what it fetched into that turn
        dreq = urllib.request.Request(BASE + "/drill/start", data=b'{"label":"v81 test"}', method="POST", headers={"Content-Type": "application/json"})
        dturn = json.load(urllib.request.urlopen(dreq, timeout=10))["turn"]
        dp = ctx.new_page(); dp.goto(BASE + f"/?mute=1&drill={dturn}", wait_until="load"); dp.wait_for_timeout(3500)
        dc = json.load(urllib.request.urlopen(BASE + f"/drill/connections?turn={dturn}", timeout=10))
        dhosts = {urllib.request.urlparse(e.get("name", "")).hostname for e in dc.get("browser", [])}
        check("the drill: V8.1's page reports its resource timing (the browser half)", len(dc.get("browser", [])) > 3, dc)
        check("the drill: every URL the page fetched is this server", dhosts <= {"127.0.0.1"}, dhosts)
        dp.close()
        # 2.0.0: our own takeover, language and effects scripts, through the page's own voice routes
        own = pg.evaluate("""async () => {
            const J = window.__jarvis, R = window.__jarvisRoutes, real = { say: J.say, voice: J.voice, post: J.post }, realFetch = window.fetch;
            const said = [], posts = []; let events = [];
            J.say = async (t) => { said.push(String(t)); }; J.voice = async (t) => { said.push(String(t).replace('\\u2063', '')); };
            J.post = async (path, body) => { posts.push([path, body]);
              if (path === '/hands_request') return { confirm_id: 'c1', task: body.task, ask: 'May I take the wheel, sir?' };
              if (path === '/hands_go') return body.confirm_id === 'c1' ? { started: true } : { error: 'ask me first, sir' };
              if (path === '/lang') return { code: /spanish/i.test(body.lang) ? 'es' : 'en', line: 'hecho' };
              return {}; };
            window.fetch = (u, o) => String(u).startsWith('/api/hands') ? Promise.resolve(new Response(JSON.stringify({ active: events.length < 2, total: 2, events })))
              : String(u).startsWith('/api/lang') ? Promise.resolve(new Response(JSON.stringify({ code: window.__jarvisLang ? 'es' : 'en', spoken: ['English', 'Spanish'] }))) : realFetch(u, o);
            const go = async (q) => { const r = R.find((x) => { try { return x.re.test(q); } catch (e) { return false; } }); if (!r) return false; await r.handler(q, q.match(r.re)); return true; };
            const out = {};
            await go('Jarvis, take over and open my settings');
            out.asked = posts.map((p) => p[0]).join() === '/hands_request' && posts[0][1].task === 'open my settings' && said.join().includes('May I take the wheel') && !window.__handsActive;
            await go('not now'); out.declined = posts.length === 1; out.yesIsNotOurs = !R.slice(0, 4).some((r) => r.re.test('yes'));
            await go('fill in this form for me'); events = [{ kind: 'action', text: 'clicked Name' }, { kind: 'done', text: 'The form is filled in, sir.' }];
            await go('yes, go ahead'); await new Promise((r) => setTimeout(r, 400));
            out.confirmed = posts.some((p) => p[0] === '/hands_go' && p[1].confirm_id === 'c1');
            out.finished = said.includes('The form is filled in, sir.') && !window.__handsActive;
            await go('speak Spanish'); out.spanish = window.__jarvisLang === 'es-ES' && window.__jarvisEar === '' && !!document.getElementById('j-lang-holder');
            await go('back to English'); out.english = window.__jarvisLang === '' && !document.getElementById('j-lang-holder');
            out.notALanguage = !['switch to grok', 'how should I respond in Spanish to this client?', 'switch to dark mode'].some((q) => R.some((r) => { try { return /lang/.test('') || (r.handler && /change/.test(String(r.handler)) && r.re.test(q)); } catch (e) { return false; } }));
            window.__fx.wake(); window.__fx.think(true); window.__fx.think(false); window.__fx.audio('error');
            out.effects = window.__fx.state().ready;
            const O = window.__orb, wait = (ms) => new Promise((r) => setTimeout(r, ms)), box = document.getElementById('j-orb');
            out.orb = !!box.querySelector('canvas') && !box.querySelector('svg') && O.choice().look === 'nebula' && O.choice().color === 'cyan';
            document.getElementById('orbStyleBtn').click(); const card = document.getElementById('orbStyle');
            out.orbCard = !card.hidden && card.querySelectorAll('[data-look]').length === 3 && card.querySelectorAll('[data-color]').length === 6;
            card.querySelector('[data-look=geodesic]').click(); card.querySelector('[data-color=amber]').click(); await wait(900);
            const kept = await realFetch('/api/orb?person=' + encodeURIComponent(window.KG.person() || '')).then((r) => r.json());
            out.orbKept = kept.look === 'geodesic' && kept.color === 'amber' && getComputedStyle(box).getPropertyValue('--hud').trim() === '#ffc04d';
            document.getElementById('orbStyleBtn').click(); await go('make the orb green'); out.orbVoice = O.choice().color === 'emerald' && card.hidden;
            const was = box.className; box.className = 'is-speak'; await wait(200); out.orbState = O.state() === 'speaking'; box.className = was;
            const bad = await realFetch('/api/orb', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ look: 'x', color: 'url(evil)' }) }); out.orbSafe = bad.status === 400;
            O.choose({ look: 'nebula', color: 'cyan' }); await wait(600);
            await go('break down the'); await go('reassemble'); out.together = window.__fx.state().laidOut === 0;
            out.noSocial = !['announce it everywhere', 'read me the comments', 'war room'].some((q) => R.some((r) => { try { return r.re.test(q); } catch (e) { return false; } }));
            Object.assign(J, real); window.fetch = realFetch;
            return out; }""")
        check("takeover asks first, a no stops it, a yes starts it with the server's own confirm id, and the result is spoken",
              own["asked"] and own["declined"] and own["yesIsNotOurs"] and own["confirmed"] and own["finished"], own)
        check("the language changes by voice and back, the microphone stays English unless asked, and other 'switch to' words are left alone",
              own["spanish"] and own["english"] and own["notALanguage"], own)
        check("the orb: ours (no old ring), nebula first, look and colour picked on the page or by voice, kept for that person, odd values refused",
              all(own[k] for k in ("orb", "orbCard", "orbKept", "orbVoice", "orbState", "orbSafe")), own)
        check("the effects: ripple, thinking glow, break down and reassemble; no social-media routes", own["effects"] and own["together"] and own["noSocial"], own)
        # 2.0.0: our own teardown panel, from the words to the write-up (the server's answers are made up here)
        td = pg.evaluate(r"""async () => {
            const J = window.__jarvis, real = { say: J.say, post: J.post }, realFetch = window.fetch, said = [], sent = [], out = {}, wait = (ms) => new Promise((r) => setTimeout(r, ms));
            let n = 0; const rel = 'teardowns/example-com.md';
            const result = { host: 'example.com', label: 'Teardown: example.com', rel, summary: 'Plain HTML.', spoken: 'Done with it, sir.', took_s: 12.4, stack: [{ name: '<img src=x onerror=window.__owned=1>', how: 'x' }, { name: 'three.js', version: '0.186' }], counts: { requests: 9, bytes: 250000, scripts: 2, script_bytes: 900 } };
            const md = '# Teardown: example.com\n\n## The answer\nIt is **plain** `HTML` with [[REA]]. <script>window.__owned = 1<' + '/script>\n\n## The stack\n- one\n- two\n\n1. first\n> said\n';
            J.say = async (t) => { said.push(t); };
            J.post = async (u, b) => { sent.push([u, b]); return u === '/teardown' ? { id: 'ab12', ack: 'On it, sir.' } : u === '/teardown/summary' ? { sections: [{ title: 'The answer', say: 'It is plain.' }, { title: 'The stack', say: 'Two things.' }], closing: 'That is all.' } : { ok: true }; };
            window.fetch = async (u, o) => { u = String(u); const j = (d) => new Response(JSON.stringify(d), { headers: { 'Content-Type': 'application/json' } });
              if (u.startsWith('/teardown/status')) { n++; return j(n === 1 ? { id: 'ab12', status: 'running', host: 'example.com', events: [{ step: 'open', state: 'ok', detail: '1 s' }, { step: 'load', state: 'run' }], next: 2 } : { id: 'ab12', status: 'done', host: 'example.com', events: [], next: 2, result }); }
              if (u.startsWith('/teardown/note')) return j({ rel, label: 'Teardown: example.com', markdown: md, assets: 'teardowns/assets/' });
              return realFetch(u, o); };
            const go = async (q) => { const r = window.__jarvisRoutes.find((x) => { try { return x.re.test(q); } catch (e) { return false; } }); if (r) await r.handler(q, q.match(r.re)); return r && r.name; };
            out.route = await go('clone example dot com'); const box = document.getElementById('td');
            out.sent = sent[0][0] === '/teardown' && sent[0][1].target === 'example dot com' && sent[0][1].then_build === true;
            await wait(700); out.steps = box.querySelectorAll('li').length === 8 && box.querySelectorAll('li.ok').length === 1 && box.querySelectorAll('li.run').length === 1;
            await wait(1400); out.done = !!box.querySelector('.read') && box.querySelectorAll('.chips span').length === 2 && said.includes('Done with it, sir.');
            const stars = window.__os.data.nodes.filter((x) => x.label === 'Teardown: example.com').length; await window.__teardownBirth(result);
            out.star = stars === 1 && window.__os.data.nodes.filter((x) => x.label === 'Teardown: example.com').length === 1;
            box.querySelector('.read').click(); await wait(200); const sheet = document.getElementById('td-note');
            out.note = !sheet.hidden && sheet.querySelectorAll('h2').length === 2 && sheet.querySelectorAll('ul li').length === 2 && sheet.querySelectorAll('ol li').length === 1 && sheet.querySelector('strong').textContent === 'plain' && sheet.querySelector('mark').textContent === 'REA';
            out.safe = !window.__owned && !sheet.querySelector('script') && !box.querySelector('.chips img');
            said.length = 0; await go('summarize it'); out.read = said.join('|') === 'It is plain.|Two things.|That is all.';
            await go('close the teardown'); out.closed = box.hidden && sheet.hidden;
            out.left = ['summarize it', 'break down my week. then call mom', 'how is example.com doing', 'take it apart'].filter((q) => window.__jarvisRoutes.some((r) => r.name === 'teardown' && r.re.test(q)));
            Object.assign(J, real); window.fetch = realFetch; return out; }""")
        check("a website teardown: heard (with 'clone' asking for the build too), steps shown, result and one star, the note read out, closed by voice",
              td["route"] == "teardown" and all(td[k] for k in ("sent", "steps", "done", "star", "note", "read", "closed")), td)
        check("nothing in a teardown can run on the page, and ordinary sentences are left alone", td["safe"] and td["left"] == [], td)
        # 2.0.0: our own gestures on a build, with made-up hands
        ge = pg.evaluate("""async () => {
            for (let i = 0; i < 60 && !(window.__holoStage && window.__holoG && window.__fable); i++) await new Promise((r) => setTimeout(r, 250));
            const S = window.__holoStage, hand = window.__holoG.synthHand, F = window.__fable, own = Object.getOwnPropertyDescriptor(F, 'current'), sent = []; let t = performance.now();
            const fake = { kind: 'studio', stage: 'studio', holo: false, host: { cmd: (n, x) => sent.push([n, x]) } };
            const G = window.__fable = Object.create(F, { current: { value: fake }, speak: { value: () => {} }, handling: { value: () => {} } });
            const play = (n, f) => { for (let i = 0; i < n; i++) S.ingest(f(i), t += 33, [false, false]); }, has = (n, ok) => sent.some((m) => m[0] === n && (!ok || ok(m[1]))), out = {};
            const scene = (f) => { S.reset(); sent.length = 0; t += 9000; play(8, () => [hand(.6, .5, 'open'), hand(.4, .5, 'open')]); f(); };
            S.force(true);
            scene(() => play(25, (i) => [hand(.6 + i * .006, .5, 'pinch'), null])); out.turn = has('orbit', (x) => x.dx) && !has('zoomBy');
            scene(() => play(30, () => [hand(.6, .5, 'pinch'), null])); out.zoom = has('zoomBy', (x) => x.k > 1) && !has('orbit', (x) => x.dx);
            scene(() => { play(20, (i) => [hand(.6 + i * .005, .5, 'pinch'), hand(.4 - i * .005, .5, 'pinch')]); play(6, () => [hand(.7, .5, 'open'), hand(.3, .5, 'open')]); }); out.apart = has('apart', (x) => x.rel > .5) && has('apart', (x) => x.end);
            S.onStage('hpick', { on: true, label: 'Fan' });
            scene(() => { play(20, (i) => [hand(.6 + i * .006, .5, 'pinch'), null]); play(6, () => [hand(.72, .5, 'open'), null]); }); out.carry = has('hgrab', (x) => x.on) && has('hgrab', (x) => !x.on);
            scene(() => { for (const p of ['pinch', 'open', 'pinch']) play(9, () => [hand(.6, .5, p), null]); }); out.twice = has('hshow', (x) => x.label === 'Fan');
            S.onStage('hpick', { on: false }); S.onStage('hpower', { has: true, level: .2 });
            scene(() => { play(20, () => [hand(.6, .5, 'fist'), null]); play(20, (i) => [hand(.6, .5 - i * .008, 'fist'), null]); }); out.power = S.powerLevel() > .4 && has('power', (x) => x.grip);
            S.onStage('hpower', { has: false });
            scene(() => play(20, () => [hand(.6, .5, 'peace'), null])); out.reset = has('hreset');
            scene(() => play(70, () => [hand(.75, .5, 'open'), hand(.25, .5, 'open')])); out.holo = has('holo', (x) => x.value === true);
            scene(() => play(60, (i) => [hand(.3 + .4 * Math.abs(Math.sin(i / 6)), .5, 'open'), null])); out.wave = sent.every((m) => m[0] === 'hand');
            S.force(false); window.__fable = F; return out; }""")
        check("hands on a build: turn, zoom, pick up, look close, pull apart, power, hologram, put back; a waving hand does nothing", all(ge.values()) and len(ge) == 9, ge)
        # 2.0.0, 2.1.0: eight faces to pick from
        fc = pg.evaluate("""async () => {
            const J = window.__jarvis, F = window.__faces, real = J.say, said = [], out = {}, wait = (ms) => new Promise((r) => setTimeout(r, ms));
            J.say = async (t) => { said.push(t); }; await F.ready;
            for (let i = 0; i < 60 && !document.querySelector('#facePick button'); i++) await wait(100);
            const srv = () => fetch('/api/face').then((r) => r.json()), card = document.getElementById('orbStyle');
            out.first = F.current().chosen === false && (await srv()).chosen === false;
            document.getElementById('orbStyleBtn').click(); const b = [...document.querySelectorAll('#facePick button')];
            out.all = b.length === 8 && b.every((x) => x.title && x.querySelector('img').alt); await wait(300);
            const r = card.getBoundingClientRect(); out.fits = r.top >= 0 && r.bottom <= innerHeight && r.right <= innerWidth;
            document.querySelector('#facePick [data-face=blue-woman]').click(); await wait(2500);
            let now = await srv(); out.saved = now.face === 'blue-woman' && now.voice === 'woman' && said[0] === 'How do I look, sir?';
            out.marked = document.querySelector('#facePick [aria-pressed=true]').dataset.face === 'blue-woman' && document.querySelector('.brandrow img').src.endsWith('/faces/blue-woman.jpg');
            const m = await F.media(); out.film = m.id === 'blue-woman' && !!(m.video || m.still) && Math.abs(m.anchors.mouth.y - .597) < .01;
            const go = async (q) => { const r = window.__jarvisRoutes.find((x) => { try { return x.re.test(q); } catch (e) { return false; } }); if (!r || r.name !== 'face') return 'other'; await r.handler(q, q.match(r.re)); return F.current().face; };
            out.voice = [await go('switch to the circuit man'), await go('be a woman'), await go('switch to the terminal man'), await go('use the purple woman')].join() === 'circuit-man,circuit-woman,terminal-man,glass-woman';
            out.left = ['who is the man in the photo', 'use the blue one', 'show me the woman who called', 'be a dear and call mom'].every((q) => !window.__jarvisRoutes.some((r) => r.name === 'face' && r.re.test(q)));
            document.getElementById('orbStyleBtn').click(); if (!card.hidden) document.getElementById('orbStyleBtn').click();
            document.querySelector('#avatarPick [data-m=orb]').click(); await wait(400); now = await srv(); out.orb = now.show === 'orb' && now.face === 'glass-woman';
            J.say = real; return out; }""")
        check("the faces: eight pictures in a card that fits, a pick is saved, shown and heard, by voice too; other sentences are left alone", all(fc.values()), fc)
        # 1.18.1: CUBE / FACE in a browser with 3D graphics switched off: one plain line, the ring stays
        pg.wait_for_function("() => window.__jarvis && document.querySelector('#avatarPick [data-m=cube]')", timeout=15000)
        no3d = pg.evaluate("""async () => {
            const said = []; const J = window.__jarvis; const realVoice = J.voice; J.voice = (t) => { said.push(String(t)); };
            const warns = []; const realWarn = console.warn; console.warn = (...a) => { warns.push(a.map((x) => (x && x.stack) || String(x)).join(" ").slice(0, 600)); realWarn.apply(console, a); };
            const real = HTMLCanvasElement.prototype.getContext;
            HTMLCanvasElement.prototype.getContext = function (kind, ...a) { return /webgl/.test(kind) ? null : real.call(this, kind, ...a); };
            const out = {};
            for (const m of ['cube', 'portrait']) {
              said.length = 0;
              document.querySelector(`#avatarPick [data-m=${m}]`).click();
              await new Promise((r) => setTimeout(r, 1500));
              out[m] = { said: said.slice(), jface: document.body.classList.contains('jface'), saved: localStorage.getItem('jarvis-avatar'),
                         ringOn: document.querySelector('#avatarPick [data-m=orb]').getAttribute('aria-pressed') === 'true' };
            }
            HTMLCanvasElement.prototype.getContext = real;
            said.length = 0;
            document.querySelector('#avatarPick [data-m=cube]').click();
            await new Promise((r) => setTimeout(r, 6000));
            out.with3d = { said: said.slice(), jface: document.body.classList.contains('jface'), canvas: !!document.querySelector('#jarvisAvatar canvas'),
                           saved: localStorage.getItem("jarvis-avatar"), three: await import("three").then((T) => typeof T.Scene === "function", () => false), warns: warns.filter((w) => /avatar/.test(w)) };
            said.length = 0;
            document.querySelector('#avatarPick [data-m=orb]').click();
            await new Promise((r) => setTimeout(r, 500));
            out.back = { said: said.slice(), jface: document.body.classList.contains('jface') };
            J.voice = realVoice;
            return out; }""")
        check("3D graphics off: CUBE and FACE each say one plain line (no second line over the top)",
              all(len(no3d[m]["said"]) == 1 and "3D graphics are switched off" in no3d[m]["said"][0] for m in ("cube", "portrait")), no3d)
        check("3D graphics off: the ring stays, on the page and in what is remembered",
              all(not no3d[m]["jface"] and no3d[m]["ringOn"] and no3d[m]["saved"] in (None, "orb") for m in ("cube", "portrait")), no3d)
        w3 = no3d["with3d"]
        if REAL3D:       # the real 3D library is installed (--vendor): the cube forms
            check("3D graphics on: the cube forms and announces itself once", w3["said"] == ["A cube, sir."] and w3["jface"] and w3["canvas"], w3)
        else:                 # no real 3D library on this copy (the test uses a stand-in): it says so once, not after announcing itself
            check("the cube cannot form here (no 3D library): one line, the ring stays and is what is remembered",
                  len(w3["said"]) == 1 and "wouldn't form" in w3["said"][0] and not w3["jface"] and w3["saved"] == "orb", w3)
        check("and the orb answers when picked", not no3d["back"]["jface"]
              and no3d["back"]["said"] == (["The orb again, sir."]), no3d["back"])
        # the inbox card (raised above) and dismissing it
        pg.wait_for_selector("#j-inbox", state="visible", timeout=10000)
        check("the inbox card is on the HUD", "Quote ready for Dana" in pg.inner_text("#j-inbox"))
        pg.locator("#j-inbox .jc-x").first.click(); pg.wait_for_timeout(800)
        check("Got it dismisses it", "Quote ready for Dana" not in (pg.inner_text("#j-inbox") if pg.locator("#j-inbox").is_visible() else ""))
        rows = pg.locator("#legend .row")
        n0 = rows.count()
        if n0:
            rows.nth(0).click(); pg.wait_for_timeout(300)
        check(f"filters: one row per group ({n0}), a click turns it off",
              n0 == len({n["group"] for n in ours["nodes"]}) and n0 and "off" in (rows.nth(0).get_attribute("class") or ""), n0)
        if n0:
            rows.nth(0).click()
        # ask -> answer
        pg.fill("#j-input", "what is our support reply goal?")
        pg.press("#j-input", "Enter")
        pg.wait_for_function("() => /Four business hours/.test(document.getElementById('j-answer').textContent)", timeout=30000)
        check("ask -> answer through /v8/chat, with the person picked on this device",
              any('"person": "Sam"' in x or '"person":"Sam"' in x for x in chats), chats[-1:] if chats else "no chat request")
        pg.screenshot(path=os.path.join(SHOTS, "v81-desktop.png"))
        # ---- 1.15.0: the History panel
        check("the question box marks its turns to be kept", any('"keep":true' in x.replace(" ", "") for x in chats), chats[-1:])
        pg.evaluate("() => window.JarvisPanels.show('history')")
        pg.wait_for_selector("#jpanel.show #hp-list .card", timeout=10000)
        cards = pg.eval_on_selector_all("#hp-list .card", "els => els.map(e => e.innerText)")
        check("the History panel lists what was asked and answered, newest last, marked as from the page",
              len(cards) >= 2 and cards[-2].startswith("You") and "support reply goal" in cards[-2]
              and cards[-1].startswith(("Jarvis", "Hearth")) and "Four business hours" in cards[-1] and "page" in cards[-1], cards[-2:])
        n0 = len(cards)
        api("POST", "/v8/chat", {"question": "what is our support reply goal?", "person": "Sam", "keep": True})
        pg.wait_for_function(f"() => document.querySelectorAll('#hp-list .card').length === {n0 + 2}", timeout=12000)
        check("... and a new turn appears by itself while the panel is open", True)
        pg.screenshot(path=os.path.join(SHOTS, "v81-history.png"))
        pg.reload(wait_until="load"); pg.wait_for_function("() => window.JarvisPanels && document.querySelector('.pchip')", timeout=15000)
        pg.evaluate("() => window.JarvisPanels.show('history')")
        pg.wait_for_selector("#jpanel.show #hp-list .card", timeout=10000)
        check("... and it is all still there after a refresh",
              pg.eval_on_selector_all("#hp-list .card", "els => els.length") == n0 + 2)
        pg.evaluate("() => window.JarvisPanels.close()")
        # Mic: hands-free opens the microphone, Mic off closes it
        pg.click("#j-wake"); pg.wait_for_timeout(1500)
        st1 = pg.evaluate(MIC)
        check("hands-free (👂) opens the microphone (local ears, not Chrome's cloud recogniser)", st1["live"] >= 1 and st1["hf"], st1)
        check("SpeechRecognition is ours (LocalRecognition)", pg.evaluate("() => window.webkitSpeechRecognition === window.SpeechRecognition && /LocalRecognition/.test(String(window.SpeechRecognition))"))
        tracks = pg.evaluate("() => { window.__t = [...window.KG.streams].flatMap(s => s.getAudioTracks()); return window.__t.length; }")
        pg.click("#earsMute"); pg.wait_for_timeout(600)
        st2 = pg.evaluate(MIC)
        ended = pg.evaluate("() => window.__t.every(t => t.readyState === 'ended')")
        check("Mic off closes the microphone itself (every track ended) and hands-free goes off",
              tracks >= 1 and ended and st2["live"] == 0 and not st2["hf"] and st2["off"] and "off" in st2["chip"].lower(), (tracks, ended, st2))
        pg.click("#j-wake"); pg.wait_for_timeout(800)
        st3 = pg.evaluate(MIC)
        check("while off, 👂 cannot reopen it", st3["live"] == 0 and not st3["hf"], st3)
        pg.reload(wait_until="load"); pg.wait_for_timeout(2000)
        st4 = pg.evaluate(MIC)
        check("off is remembered after a reload", st4["off"] and st4["live"] == 0, st4)
        pg.keyboard.press("Control+Shift+M"); pg.wait_for_timeout(400)
        check("Ctrl+Shift+M turns it back on", not pg.evaluate(MIC)["off"])
        r = pg.evaluate("async () => (await window.__kgRoute('Jarvis, stop listening')) && window.KG.micOff")
        check("“stop listening” is Mic off", r)
        pg.keyboard.press("Control+Shift+M")
        # the chips: Running on, Tools
        check("our chip bar is on V8.1's page (person, mic, panels)", pg.locator("header#kgbar .pchip").count() >= 1 and pg.inner_text("#whoName") == "Sam")
        pg.wait_for_timeout(2500)
        check("the transfer pill (Running on) is in the bar", pg.locator("#runPill").count() == 1)
        pg.locator("header#kgbar .pchip", has_text="Tools").first.click()
        pg.wait_for_selector("#jpanel.show", timeout=10000); pg.wait_for_timeout(1500)
        body = pg.inner_text("#jpanel")
        check("the Tools panel shows the setup checklist", ("To do" in body or "Optional" in body or "Ready" in body) and "Computers" in body or "COMPUTERS" in body.upper(), body[:200])
        check("the Tools panel has the Lists choosers: to-do and shopping, with the places that are not connected greyed out",
              pg.locator("#jpanel select.pin").count() == 2 and "Your to-do list" in body and "Your shopping list" in body
              and pg.eval_on_selector_all("#jpanel select.pin >> nth=0 >> option", "os => os.map(o => [o.value, o.disabled])")
              == [["jarvis", False], ["ha", True], ["google", True]], body[:300])
        pg.screenshot(path=os.path.join(SHOTS, "v81-desktop-tools.png"))
        pg.keyboard.press("Escape")
        # ---- the brain picker: click the ◆ brain pill, pick another brain (no voice needed)
        pg.wait_for_timeout(500)
        pg.locator("#j-brain-chip").click()
        pg.wait_for_selector("#j-brain-menu", timeout=5000)
        items = pg.locator("#j-brain-menu button").all_inner_texts()
        cur = [t for t in items if t.startswith("●")]
        other = next((i for i, t in enumerate(items) if t.startswith("○")), None)
        check("the brain pill opens a picker listing the shelf, the current brain marked", len(items) >= 2 and len(cur) == 1, items)
        pg.screenshot(path=os.path.join(SHOTS, "v81-brain-picker.png"))
        before = api("GET", "/api/model?person=Sam")[1].get("brain")
        if other is not None:
            pg.locator("#j-brain-menu button").nth(other).click()
            pg.wait_for_function("() => !document.getElementById('j-brain-menu')", timeout=5000)
            pg.wait_for_timeout(4000)
        after = api("GET", "/api/model?person=Sam")[1].get("brain")
        check("picking one switches the brain (the same switch the voice command uses)", other is not None and after != before, (before, after))
        # ---- 1.13.1: a page refresh keeps the brain he picked (it used to put the boot brain back)
        pg.reload(wait_until="load")
        pg.wait_for_function("() => document.getElementById('j-orb') && document.getElementById('j-orb').style.display === 'block'", timeout=20000)
        pg.wait_for_timeout(2000)
        kept = api("GET", "/api/model?person=Sam")[1].get("brain")
        check("a page refresh keeps the brain that was picked", other is not None and kept == after, (before, after, kept))
        api("POST", "/model", {"model": "default", "quiet": 1, "person": "Sam"})
        # ---- 1.13.1: speech the browser refuses on an untouched page is held, not lost, and plays on the first click
        import struct
        wav = (b"RIFF" + struct.pack("<I", 36 + 16000) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000, 2, 16)
               + b"data" + struct.pack("<I", 16000) + b"\0" * 16000)          # one second of silence
        vp = ctx.new_page(); said = []
        # the test browser plays sound unasked, so the rule a real Chrome applies is put in by hand: no sound until he touches the page
        vp.add_init_script("""(() => { const real = HTMLMediaElement.prototype.play; let touched = false;
            ["mousedown", "keydown", "touchend"].forEach((ev) => window.addEventListener(ev, (e) => { if (e.isTrusted) touched = true; }, true));
            HTMLMediaElement.prototype.play = function () {
              if (!touched) return Promise.reject(new DOMException("play() failed because the user didn't interact with the document first.", "NotAllowedError"));
              return real.apply(this, arguments); }; })()""")
        vp.route("**/tts", lambda r: (said.append(1), r.fulfill(status=200, content_type="audio/wav", headers={"X-Jarvis-Voice": "local:Test"}, body=wav))[1])
        vp.goto(BASE + "/", wait_until="load")
        try:
            vp.wait_for_function("() => /click or press a key/.test(document.getElementById('j-status').textContent)", timeout=15000)
            held = True
        except Exception:  # noqa: BLE001
            held = False
        if True:
            check("untouched page: the greeting is fetched and HELD, the page says how to hear it", held and bool(said), (held, said))
            check("while it is held the orb does not claim SPEAKING", vp.inner_text("#j-state-txt") != "SPEAKING", vp.inner_text("#j-state-txt"))
            vp.wait_for_timeout(8000)                                              # longer than the stall watchdog
            check("it is still held after the stall watchdog's 6.5 s", "click or press a key" in vp.inner_text("#j-status"), vp.inner_text("#j-status"))
            vp.mouse.click(700, 500)
            try:
                vp.wait_for_function("() => document.getElementById('j-state-txt').textContent === 'SPEAKING'", timeout=3000)
                spoke = True
            except Exception:  # noqa: BLE001
                spoke = False
            check("the first click plays it (the orb says SPEAKING, the hint is gone)", spoke and "click or press" not in vp.inner_text("#j-status"), (spoke, vp.inner_text("#j-status")))
            vp.wait_for_function("() => document.getElementById('j-state-txt').textContent !== 'SPEAKING'", timeout=10000)
            check("and it finishes on its own", True)
        vp.close()
        pg.locator("#j-brain-chip").click(); pg.wait_for_selector("#j-brain-menu", timeout=5000)
        pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
        check("Escape closes the picker", pg.locator("#j-brain-menu").count() == 0)
        # ---- the REFLEX strip speaks of OUR local reflex
        rxt = pg.inner_text("#rx") if pg.locator("#rx").count() else ""
        check("REFLEX strip: 'local · qwen3-1.7b', live, $0.00000", "local · qwen3-1.7b" in rxt.lower() and "live" in rxt.lower() and "$0.00000" in rxt, rxt[:200])
        dom = pg.evaluate("() => document.body.innerText")
        check("nothing on the page mentions TypeSafe, Jev or a reflex key", not re.search(r"typesafe|\\bjev\\b|no key", dom, re.I), re.findall(r".{20}(?:typesafe|jev|no key).{20}", dom, re.I)[:3])
        rjs = open(os.path.join(V, "v8", "reflex.js"), encoding="utf-8").read()
        check("an unreachable reflex says 'reflex server not reachable (reflex.url)'", "reflex server not reachable (reflex.url)" in rjs)
        # ---- 2.0.5: no reflex server set up: nothing of it on the page. Set up and silent: the warning. Back again: no warning.
        def reflex_page(answers):
            left = list(answers)
            rp = ctx.new_page()
            rp.on("pageerror", lambda e: errors.append("reflex: " + str(e)[:200]))
            rp.route("**/reflex/diag*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
                {"configured": True, "on": True, "up": True, "model": "m", "filming": False, **(left.pop(0) if len(left) > 1 else left[0])})))
            rp.add_init_script("const st = window.setTimeout; window.setTimeout = (f, ms, ...a) => st(f, ms === 60000 ? 1200 : ms, ...a);")
            rp.goto(BASE + "/?mute=1", wait_until="load"); rp.wait_for_timeout(1000)
            return rp
        seen = "() => ({strip: !!document.getElementById('rx'), chip: !!document.getElementById('reflexChip'), text: document.body.innerText.toLowerCase()})"
        rp = reflex_page([{"configured": False, "up": False}]); rp.wait_for_timeout(1000); g = rp.evaluate(seen)
        check("no reflex server set up: no Reflex panel, no chip, no warning", not g["strip"] and not g["chip"] and "reflex" not in g["text"], re.findall(r".{0,30}reflex.{0,30}", g["text"])[:3])
        rp.fill("#j-input", "what is our support reply goal?"); rp.press("#j-input", "Enter")
        rp.wait_for_function("() => /Four business hours/.test(document.getElementById('j-answer').textContent)", timeout=30000)
        check("... and questions are answered as ever", True); rp.close()
        rp = reflex_page([{"up": False}, {"up": True}]); g = rp.evaluate(seen)
        check("a reflex server that is set up and does not answer: the warning", g["strip"] and g["chip"] and "reflex server not reachable" in g["text"], g["text"][-200:])
        try:
            rp.wait_for_function("() => !document.body.innerText.toLowerCase().includes('not reachable')", timeout=8000); back = True
        except Exception:  # noqa: BLE001
            back = False
        check("... and it goes by itself when the server is back", back); rp.close()
        rp = reflex_page([{"up": False, "on": False}]); g = rp.evaluate(seen)
        check("switched off by the household: the panel says off, no warning", g["strip"] and "not reachable" not in g["text"]); rp.close()

        # ---- 2.0.5: talking over the assistant (hands-free), through the page's own microphone code: a made-up microphone that hears
        # his voice come back from the speakers and somebody talking, and /hear answering with the words that somebody said
        his_line = "The game starts at seven tonight and the lights go down half an hour before it begins."
        MICROPHONE = """(() => {
          let ctx, leak, them;
          const make = () => { ctx = new AudioContext(); const out = ctx.createMediaStreamDestination(), o = ctx.createOscillator();
            leak = ctx.createGain(); them = ctx.createGain(); leak.gain.value = them.gain.value = 0; o.type = 'sawtooth'; o.frequency.value = 170;
            o.connect(leak); o.connect(them); leak.connect(out); them.connect(out); o.start();
            setInterval(() => { leak.gain.value = .22 * (window.__voiceLevel || 0); }, 20); window.__micOut = out; };
          navigator.mediaDevices.getUserMedia = async () => { if (!ctx) make(); await ctx.resume(); return window.__micOut.stream.clone(); };
          window.__person = (ms) => { them.gain.value = .6; return new Promise((r) => setTimeout(() => { them.gain.value = 0; r(); }, ms)); }; })();"""
        import io
        import math
        import struct
        import wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(i * .09) * abs(math.sin(i / 2400)))) for i in range(16000 * 7)))
        import name_link
        for name in ("Jarvis", "Hearth"):
            lc = br.new_context(viewport={"width": 1366, "height": 860}, permissions=["microphone"])
            lc.add_init_script("try { localStorage.setItem('kg.person', 'Sam'); } catch (e) {}")
            lc.add_init_script(MICROPHONE)
            lc.route("**/*", route)
            lp = lc.new_page()
            lp.on("pageerror", lambda e: errors.append("listening: " + str(e)[:200]))

            def named(r):                                       # the pages as the server hands them out in a household with this name
                fn = urllib.request.urlparse(r.request.url).path.lstrip("/") or "index.html"
                r.fulfill(status=200, content_type="text/javascript" if fn.endswith("js") else "text/html; charset=utf-8",
                          body=name_link.page(open(os.path.join(V, fn), encoding="utf-8").read(), name))
            lp.route(re.compile(r"^" + re.escape(BASE) + r"/(\?.*)?$"), named); lp.route(re.compile(r"/v8/(?!graph-data)[\w-]+\.js"), named)
            pauses = []
            lp.on("console", lambda m, p=pauses: p.append(m.text) if "[vad] floor cut" in m.text else None)
            asked, words = [], []
            lp.on("request", lambda r, a=asked: a.append(json.loads(r.post_data)["question"]) if r.method == "POST" and "/v8/chat" in r.url else None)
            lp.route("**/tts*", lambda r: r.fulfill(status=200, content_type="audio/wav", body=buf.getvalue()))
            lp.route("**/hear*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"text": words.pop(0) if words else his_line})))
            lp.goto(BASE + "/", wait_until="load")
            lp.wait_for_function("() => document.getElementById('j-orb') && document.getElementById('j-orb').style.display === 'block'", timeout=20000)
            lp.click("#j-wake"); lp.wait_for_timeout(1500)
            talking = "() => document.getElementById('j-state-txt').textContent === 'SPEAKING'"
            silent = "() => document.getElementById('j-state-txt').textContent !== 'SPEAKING'"

            def over(said, ms):
                """He says his line; two seconds in, somebody talks for ms, and /hear writes down `said`. -> what was asked, is he still talking"""
                asked.clear(); words[:] = [said] if said else []
                t0 = time.time(); lp.evaluate("(t) => { window.__jarvis.say(t); }", his_line); lp.wait_for_function(talking, timeout=8000)
                if said:
                    lp.wait_for_timeout(2000); lp.evaluate("(ms) => window.__person(ms)", ms); lp.wait_for_timeout(1800)
                    if name + ", stop" in said:
                        return list(asked), lp.evaluate(talking), 0
                    lp.wait_for_function(silent, timeout=20000)
                else:
                    lp.wait_for_function(silent, timeout=30000)
                took = time.time() - t0; lp.wait_for_timeout(2500)
                return list(asked), False, took
            alone = over(None, 0)
            check(f"{name}, left alone: he hears his own voice come back, finishes his line without a pause, and does not answer himself", alone[0] == [] and pauses == [], (alone, pauses))
            a = over(f"{name}, what time is the football game?", 1500)
            check(f"{name}, asked something while he talks: he stops and does it", [x.lower().replace(name.lower() + ", ", "") for x in a[0]] == ["what time is the football game?"] and len(pauses) == 1, (a, pauses))
            lp.wait_for_function(silent, timeout=20000)
            a = over("half an hour before it begins turn off the porch light please", 1500)
            check(f"{name}, talked over by somebody who isn't talking to him: he does nothing about it (2.5.2)", a[0] == [], a)
            lp.wait_for_function(silent, timeout=30000)
            lp.evaluate("__jarvisAsk('relaxed mode')"); lp.wait_for_timeout(1500); lp.wait_for_function(silent, timeout=20000)
            a = over("half an hour before it begins turn off the porch light please", 1500)
            check(f"{name}, in the relaxed mode: his own words in front of somebody's are taken off", a[0] == ["turn off the porch light please"], a)
            lp.wait_for_function(silent, timeout=20000)
            a = over(f"{name}, please tell me a very long story about the sea", 5000)
            check(f"{name}: he waits for somebody who takes longer than three seconds", [x.replace(name + ", ", "") for x in a[0]] == ["please tell me a very long story about the sea"], a)
            lp.wait_for_function(silent, timeout=20000)
            a = over(f"{name}, stop.", 700)
            check(f"“{name}, stop” stops him and asks nothing", a[0] == [] and a[1] is False, a)
            lc.close()
        # ---- nothing overlaps, at every size
        api("POST", "/inbox_add", {"type": "notify", "title": "Layout check card", "body": "a card on the HUD", "speak": False})
        for (Wd, Ht, tag) in ((1366, 860, "desktop-1366"), (1440, 900, "desktop-1440"), (1920, 1080, "desktop-1920"),
                              (1280, 720, "desktop-1280"), (768, 1024, "tablet"), (390, 844, "phone")):
            lc = br.new_context(viewport={"width": Wd, "height": Ht}, device_scale_factor=2 if Wd < 800 else 1,
                                is_mobile=Wd < 800, has_touch=Wd < 800)
            lc.add_init_script("try { localStorage.setItem('kg.person', 'Sam'); } catch (e) {}")
            lc.route("**/*", route)
            lp = lc.new_page()
            lp.on("pageerror", lambda e, t=tag: errors.append(t + ": " + str(e)[:200]))
            lp.goto(BASE + "/?mute=1", wait_until="load")
            lp.wait_for_function("() => document.getElementById('j-orb') && document.getElementById('j-orb').style.display === 'block'", timeout=20000)
            lp.wait_for_timeout(1500)
            lp.fill("#j-input", "what is our support reply goal?"); lp.press("#j-input", "Enter")
            lp.wait_for_function("() => /Four business hours/.test(document.getElementById('j-answer').textContent)", timeout=30000)
            lp.wait_for_timeout(2500)
            bad = lp.evaluate(OVERLAP)
            check(f"{tag} {Wd}x{Ht}: no HUD card, tasks box, reflex strip, answer, dock or header overlaps another", not bad["hits"], bad)
            check(f"{tag}: nothing off screen, no sideways scroll", not bad["off"] and bad["scroll"], bad["off"])
            if Wd <= 760:
                n = lp.evaluate(NARROW)
                check(f"{tag}: narrow layout (small ring top right, organs one scrolling row, reflex pill only, tasks behind a chip, "
                      f"answer full width, header one line)", all(n.values()), n)
            lp.screenshot(path=os.path.join(SHOTS, f"v81-{tag}.png"))
            lc.close()
        # phone
        ph = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        ph.add_init_script("try { localStorage.setItem('kg.person', 'Sam'); } catch (e) {}")
        ph.route("**/*", route)
        pp = ph.new_page()
        pp.on("pageerror", lambda e: errors.append("phone: " + str(e)[:200]))
        pp.goto(BASE + "/?mute=1", wait_until="load"); pp.wait_for_timeout(3000)
        wide = pp.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1")
        dock = pp.evaluate("() => { const r = document.getElementById('j-mute').getBoundingClientRect(); return r.right <= innerWidth && r.left >= 0; }")
        check("phone: no sideways scroll, the whole dock (with Mic off) fits", wide and dock, (wide, dock))
        pp.screenshot(path=os.path.join(SHOTS, "v81-phone-idle.png"))
        # the libraries missing: a banner, the assistant still works
        mp = ctx.new_page()
        mp.route("**/vendor/esm/**", lambda r: r.fulfill(status=404, body="missing"))
        mp.goto(BASE + "/?mute=1", wait_until="load"); mp.wait_for_timeout(2500)
        check("libraries missing: a banner points at install.sh --vendor; the assistant still answers",
              mp.locator("#kgVendor").count() == 1 and "--vendor" in mp.inner_text("#kgVendor")
              and mp.evaluate("() => document.getElementById('j-orb').style.display") == "block")
        mp.screenshot(path=os.path.join(SHOTS, "v81-no-vendor.png"))
        # the Stars slider (Display): there, starts at 1.2, remembered after a reload
        sp = ctx.new_page()
        sp.goto(BASE + "/?mute=1", wait_until="domcontentloaded"); sp.wait_for_timeout(2500)
        has = sp.locator("#dStarLvl").count() == 1 and sp.input_value("#dStarLvl") in ("1.2", "1.20")
        sp.fill("#dStarLvl", "1.8"); sp.dispatch_event("#dStarLvl", "input"); sp.wait_for_timeout(200)
        sp.reload(wait_until="domcontentloaded"); sp.wait_for_timeout(2500)
        kept = sp.input_value("#dStarLvl") == "1.8"
        sp.evaluate("() => { try { localStorage.removeItem('kg.starLevel'); } catch (e) {} }")
        check("Display → Stars slider: there, starts at 1.2, remembered after a reload", has and kept, (has, kept))
        sp.close()
        # a young galaxy: a few notes and NO links yet (the hub on day one), then none at all
        gpath = os.path.join(V, "graph-data.js")
        keep = open(gpath, encoding="utf-8").read()
        try:
            for label, nodes in (("3 notes, no links", 3), ("no notes at all", 0)):
                g = {"nodes": [{"id": i, "label": f"Note {i}", "group": "notes", "path": f"n{i}.md", "excerpt": ""} for i in range(nodes)],
                     "links": []}
                open(gpath, "w", encoding="utf-8").write("const GRAPH_DATA = " + json.dumps(g) + ";\n")
                os.utime(gpath, (time.time() + 5 + nodes, time.time() + 5 + nodes))
                yp = ctx.new_page()
                yerr = []
                yp.on("pageerror", lambda e, yerr=yerr: yerr.append(str(e)[:200]))
                yp.goto(BASE + "/?mute=1", wait_until="domcontentloaded"); yp.wait_for_timeout(3000)
                cnt = yp.inner_text("#counts")
                yp.click("#modeHeat"); yp.wait_for_timeout(300)
                heat_on = "on" in (yp.get_attribute("#modeHeat", "class") or "").split()
                check(f"young galaxy ({label}): the page boots, counts “{cnt}”, Heatmap can be picked, no script errors",
                      not yerr and cnt.startswith(f"{nodes} notes") and heat_on, (yerr, cnt, heat_on))
                yp.close()
        finally:
            open(gpath, "w", encoding="utf-8").write(keep)
            os.utime(gpath, (time.time() + 20, time.time() + 20))
        fp = ctx.new_page(); fp.goto(BASE + "/?mute=1", wait_until="load")      # the timer itself: tests/test_panels_focus.py
        fp.wait_for_selector("#focusChip")
        ft = fp.evaluate("""() => { const who = (q) => (window.__jarvisRoutes.find((r) => { try { return r.re.test(q); } catch (_) { return false; } }) || {}).name;
            return [who('thirty minutes on this'), who('stop focus'), window.__focusG.take({ on: true, on_target: true, remain_ms: 60000 }), who('stop focus'), document.getElementById('focusChip').dataset.state]; }""")
        check("FOCUS: on the real page its sentences reach the timer, and \u201cstop focus\u201d ends a session only while one is running",
              ft[0] == "focus:start" and ft[1] != "focus:stop" and ft[3] == "focus:stop" and ft[4] == "1:00", ft)
        fp.close()
        if not REAL3D:                                    # hands need the real galaxy here (where the notes are); tests/test_panels_holo.py has a made-up one
            print("SKIP hands in the real galaxy (needs the real 3D libraries: python3 setup_vendor.py, then HOLO_REAL=1)")
        else:
            hp = ctx.new_page(); herr = []
            hp.on("pageerror", lambda e: herr.append(str(e)[:200]))
            hp.goto(BASE + "/?mute=1", wait_until="load")
            hp.wait_for_function("window.__holoG && window.__os && window.__os.data.nodes[0] && window.__os.data.nodes[0].x != null && document.querySelector('#g canvas')", timeout=60000)
            hp.wait_for_timeout(12000)                    # the notes find their places
            ht = hp.evaluate("""() => { const G = __holoG, os = __os, g = os.Graph, box = document.querySelector('#g canvas').getBoundingClientRect(), did = [], out = {}; let t = performance.now();
                g.controls().autoRotate = false; os.onNodeClick = (n) => did.push(n);
                const at = (n) => { const p = g.graph2ScreenCoords(n.x, n.y, n.z); return { x: p.x + box.left, y: p.y + box.top }; };
                const reach = ({ x, y }, pose) => { const tip = G.synthHand(0, 0, 'open')[8]; return G.synthHand((0.5 - x / innerWidth) / 1.45 + 0.5 - tip.x, (y / innerHeight - 0.5) / 1.45 + 0.5 - tip.y, pose); };
                const play = (n, f) => { for (let i = 0; i < n; i++) G.frame(f(i), t += 33); }, far = () => { const a = g.cameraPosition(), b = g.controls().target; return Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z); };
                const seen = os.data.nodes.find((n) => { const p = at(n); return p.x > 200 && p.x < innerWidth - 200 && p.y > 200 && p.y < innerHeight - 200; });
                play(8, () => [reach(at(seen), 'open'), null]); const ring = G.galaxy.ring; out.ring = !!ring && Math.hypot(at(ring.node).x - at(seen).x, at(ring.node).y - at(seen).y) < 30;
                play(4, () => [reach(at(seen), 'pinch'), null]); play(4, () => [reach(at(seen), 'open'), null]); out.tap = did.length === 1 && did[0] === ring.node;
                play(4, () => [reach(at(seen), 'pinch'), null]); out.card = !!document.getElementById('j-nodecard'); play(4, () => [reach(at(seen), 'open'), null]); os.hideNodeCard(); play(2, () => [null, null]);
                const d = far(); play(5, () => [G.synthHand(.42, .5, 'open'), G.synthHand(.58, .5, 'open')]); play(12, (i) => [G.synthHand(.42 - i * .02, .5, 'pinch'), G.synthHand(.58 + i * .02, .5, 'pinch')]); out.zoom = far() < d * .98; return out; }""")
            check("hands in the real galaxy: the ring, a pinch, the card, zooming with two", all(ht.values()) and len(ht) == 4 and not herr, (ht, herr[:3]))
            hp.close()
        check("the classic view is gone: no page and no link to it (2.0.4)", api("GET", "/classic.html")[0] == 404
              and "classic.html" not in open(os.path.join(SRC, "viewer", "index.html"), encoding="utf-8").read())
        br.close()
    check(f"no request left this machine ({len(outside)} blocked)", not outside, outside[:5])
    check("no script errors on the page", not errors, errors[:5])
    print(f"screenshots: {SHOTS}")
finally:
    srv.terminate()
    try:
        srv.wait(10)
    except Exception:  # noqa: BLE001
        srv.kill()
    bs.shutdown()
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
