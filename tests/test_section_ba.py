#!/usr/bin/env python3
"""Section BA: the second round after the code audit of 2.5. A page follows the hub for as long as it works (the Lab, the Bench, the Camera, the Workshop), also after it was loaded anew; a build whose line breaks goes on
instead of standing there half; what a paid service still had from before; outages on the health page; and papers that fit every household. The servers are played by this file; nothing real is asked.

    python3 tests/test_section_ba.py
"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-ba-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import bench_link as bench  # noqa: E402
import brainshelf  # noqa: E402
import brainstream  # noqa: E402
import film_link as film  # noqa: E402
import health_link  # noqa: E402
import lab_link as lab  # noqa: E402
import languard  # noqa: E402
import money  # noqa: E402
import name_link  # noqa: E402
import stage_brain  # noqa: E402
import stage_build as builds  # noqa: E402
import stage_page  # noqa: E402
import stage_shelf  # noqa: E402
import standby  # noqa: E402
import tools  # noqa: E402
import workshop_link  # noqa: E402

RESULTS = []
tools.DATA = os.path.join(WORK, "data")
os.makedirs(tools.DATA, exist_ok=True)
languard.ALLOW_CLOUD_MODELS = True                                              # "paid" ones here are played by this file too
quickly = types.SimpleNamespace(**{**vars(time), "sleep": lambda s: time.sleep(min(s, .02))})      # the pauses between tries
brainstream.time = builds.time = quickly
stage_shelf.FOLDER[0] = os.path.join(tools.DATA, "workshop")
builds.HOST["problem"] = lambda: None
workshop_link.problem = lambda: None


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:900]})" if detail and not ok else ""), flush=True)


def until(true, most=10):
    end = time.time() + most
    while time.time() < end:
        if true():
            return True
        time.sleep(.02)
    return False


# ================================================================ servers with habits
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"data": []}')      # noqa: E702

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.asked.append(d)
        text, how = self.server.says(d, len(self.server.asked))
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()      # noqa: E702
        try:
            for i in range(0, len(text), 40):
                self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': text[i:i + 40]}}]})}\n\n".encode()); self.wfile.flush()      # noqa: E702
            if isinstance(how, threading.Event):
                how.wait(20)
                self.wfile.write(b'data: {"choices": [{"delta": {"content": "\\n#end"}}]}\n\n')
            if how == "cut":
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            self.wfile.write(b'data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}\n\ndata: [DONE]\n\n')
        except OSError:
            pass


class Quiet(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *a):
        pass


def serve(says):
    s = Quiet(("127.0.0.1", 0), Handler)
    s.says, s.asked, s.url = says, [], f"http://127.0.0.1:{s.server_port}/v1"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def brain(s, label="The big one", **more):
    return {"label": label, "base_url": s.url, "model": more.pop("model", "m"), "api_key": "k", "context": 100000, "max_output": 20000, "making_effort": "none", **more}


def house(**brains):
    for x in (standby.DOWN, standby.SEEN, standby.TOLD, standby.PAID_OUT, standby.PAID_LAST, brainstream.ONLY, brainstream.ENDS, brainstream.SILENT):
        x.clear()
    cfg = {"brains": brains, "boot_brain": next(iter(brains)), "vision": {"brains": list(brains)}, "workshop": {"local_note": False}}
    for m in (lab, stage_brain, film, workshop_link):
        m.CTX["cfg"] = cfg
    standby.CFG["cfg"] = money.CFG["cfg"] = cfg
    return cfg


# ================================================================ 1. a build whose line breaks
PART = "//@part {0} | The {0}\nW.add(new THREE.Mesh(W.box(1, 1, 1), W.mat('steel'))); // {0} of the lamp\n//@end\n"
part = PART.format
words_of = lambda d: "\n".join(c if isinstance(c, str) else "\n".join(b.get("text") or "" for b in c) for c in (m["content"] for m in d["messages"]))      # noqa: E731


def built(*says, spare=None, known=False):
    """says: what the server says to each question, (text, "cut") or (text, ""). known: it has said before when an answer was over"""
    s = serve(lambda d, n: says[min(n, len(says)) - 1])
    other = serve(lambda d, n: spare or ("", ""))
    house(a=brain(s), **({"b": brain(other, "The spare", model="s")} if spare else {}))
    if known:
        brainstream.ENDS.add(brainstream.habit(stage_brain.CTX["cfg"]["brains"]["a"]))
    b, why = builds.start("a desk lamp")
    until(lambda: b.status in ("live", "error") and not b.busy)
    return b, s, other


names = lambda b: [p["name"] for p in b.parts if p["op"] == "part"]      # noqa: E731
lines = lambda b: [p["text"] for p in b.parts if p["op"] == "say"]      # noqa: E731
b, s, _ = built(("//@title Lamp\n//@say Here we go.\n" + part("base") + "//@part arm | The arm\nW.add(", "cut"), (part("arm") + part("shade") + "//@say Done, sir.", ""))
check("a build whose line breaks goes on after the parts that are whole", b.status == "live" and names(b) == ["base", "arm", "shade"] and lines(b) == ["Here we go.", "Done, sir."], (b.status, names(b), lines(b)))
check("... the same brain is told what stands already, and that the rest is gone", "//@end" in words_of(s.asked[1]) and "broke off" in words_of(s.asked[1]) and "arm | The arm" not in words_of(s.asked[1]), words_of(s.asked[1])[-400:])
check("... and remembers one whole script", b.turns[-1]["role"] == "assistant" and "arm" in str(b.turns[-1]) and str(b.turns[-1]).count("//@part base") == 1 and "W.add(\\n" not in str(b.turns[-1]))
b, s, other = built(("//@title Lamp\n//@say Here we go.\n//@part ba", "cut"), ("//@title Lamp\n//@say Here we go again.\n" + part("base") + "//@part arm", "cut"), spare=(part("arm") + "//@say Done.", ""))
check("when it breaks again another brain at home finishes it", b.status == "live" and names(b) == ["base", "arm"] and len(other.asked) == 1 and b.brain_label == "The spare", (b.status, names(b), len(s.asked), len(other.asked), b.brain_label))
check("... and nothing is said twice", lines(b) == ["Here we go.", "Done."], lines(b))
b, s, _ = built((part("base") + "//@part arm", "cut"), ("//@part arm", "cut"))
check("nobody else is there: what is whole stays, and it says that this isn't all of it", b.status == "live" and names(b) == ["base"] and "broke off" in lines(b)[-1] and len(s.asked) == 3, (names(b), lines(b), len(s.asked)))
b, s, _ = built(("//@title L", "cut"), known=True)
check("nothing whole came at all: it is an error, not an empty stage", b.status == "error" and "stopped in the middle" in b.message, (b.status, b.message))
b, s, _ = built((part("base") + part("arm"), ""), (part("arm") + "//@part sha", "cut"), ("//@part sha", "cut"))
b.heard("make the arm red and the shade blue", sure=True)
until(lambda: b.status == "live" and not b.busy and len(s.asked) > 1)
check("a change that only half arrives is said to be half", "Only a part of that change" in lines(b)[-1] and names(b) == ["base", "arm", "arm"], (names(b), lines(b)))

HTML = "<!doctype html><title>Shop</title><body>" + "<p>word</p>" * 60 + "</body></html>"
for what, says, spare, ok in (("is written again from the top", [(HTML[:300], "cut"), (HTML, "")], None, True), ("is written by another brain when it breaks twice", [(HTML[:300], "cut")], (HTML, ""), True), ("isn't kept when nobody can finish it", [(HTML[:300], "cut")], None, False)):
    s = serve(lambda d, n, says=says: says[min(n, len(says)) - 1])
    house(a=brain(s), **({"b": brain(serve(lambda d, n, spare=spare: spare), "The spare", model="s")} if spare else {}))
    d, _ = stage_page.rebuild(b"\xff\xd8\xff picture")
    p = stage_page.PAGES[d["id"]]
    until(lambda: p.status != "building")
    check(f"a rebuilt page whose line breaks {what}", p.status == ("live" if ok else "error") and (p.html == HTML and stage_page.finished(p.id) == HTML if ok else "broke off" in p.message and stage_page.finished(p.id) is None), (p.status, p.message, len(p.html)))
    if ok:
        n = p.news(150, 1)
        check("... and a browser that had the first piece gets all of the new one", n["chunk"] == HTML and n["turn"] == p.turn > 1 and p.news(150, p.turn)["chunk"] == HTML[150:], (n["turn"], len(n["chunk"])))

# ================================================================ 2. a sentence that takes longer than any request may stay open
CODE = "#title Pendulum\n#say S.\n#code\n" + "\n".join(f"const a{n} = {n};" for n in range(20)) + "\n"


class Page:
    def _json(self, d, code=200):
        self.said, self.code = d, code


def call(link, method, path, body=None):
    h = Page()
    link.handle(h, method, path, {**(body or {}), "person": None})
    return h.said


hold = threading.Event()
s = serve(lambda d, n: (CODE, hold))
house(a=brain(s))
for of, link, seg, code in ((lab.Sim, lab, "/lab/sim/", "const old = 1;\n" * 9), (bench.Part, bench, "/bench/part/", "const width = 40; // mm width\n" * 3)):
    of.ANSWER_WITHIN = .15
    hold.clear()
    x = of(q="x", code=code, title="T")
    x.brain, x.model = "a", "m"
    lab.remember(x); x.save()      # noqa: E702
    n = len(s.asked)
    r = call(link, "POST", f"{seg}{x.id}/say", {"turn": "t1", "text": "make it larger"})
    until(lambda: x.writes_code())
    d = call(link, "GET", seg + x.id)
    check(f"{x.ONE}: the request ends soon, the work goes on, and the server says so", r == {"working": True} and d["status"] == "changing" and d["hearing"] == "t1" and "told" not in d, (r, d))
    check("... somebody else is told to wait; the same sentence again isn't asked again", "still working" in call(link, "POST", f"{seg}{x.id}/say", {"turn": "t2", "text": "red"})["say"] and call(link, "POST", f"{seg}{x.id}/say", {"turn": "t1", "text": "make it larger"}) == {"working": True} and len(s.asked) == n + 1)
    check("... a page that is loaded anew hears of it", [d["id"] for d in call(link, "GET", f"/{link.__name__.split('_')[0]}/shelf")["doing"]] == [x.id])
    hold.set()
    until(lambda: x.status == "live" and x.told["done"].is_set())
    d = call(link, "GET", seg + x.id)
    check("... and the answer waits for whoever asked", d["told"]["turn"] == "t1" and d["told"]["changed"] is True and d["told"]["q"] == "make it larger" and d["status"] == "live" and "const a1" in x.code, d.get("told"))
    hold.clear()
    call(link, "POST", f"{seg}{x.id}/say", {"turn": "t3", "text": "larger still"})
    until(lambda: x.writes_code())
    was = x.code
    call(link, "POST", f"{seg}{x.id}/stop")
    hold.set()
    until(lambda: x.told["done"].is_set())
    check("... a change that is stopped leaves it as it was", x.code == was and "Stopped" in x.told["answer"].get("say", "") and not x.stop, x.told["answer"])
    hold.set()
    r = call(link, "POST", f"{seg}{x.id}/say", {"text": "and one more"})
    check("... a page from before 2.5.0 still gets its answer in one go", "working" not in r and (r.get("changed") or r.get("say")), r)

# ================================================================ 3. the same in a real browser: the desk, with the hub's own code behind it and a stand-in for the room
try:
    from playwright.sync_api import sync_playwright
    exe = next((x for x in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/google-chrome-stable") if os.path.isfile(x)), None)
    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
except Exception as e:  # noqa: BLE001
    browser = None
    print(f"      (the pages were not tried in a browser: {e.__class__.__name__})")
DESK = """<!doctype html><meta charset="utf-8"><body><script>
window.S = { said: [] }; window.__fable = { close() {} }; window.__lostAfter = 700; window.__os = { Graph: { pauseAnimation() {}, resumeAnimation() {}, graphData: () => ({ nodes: [1] }) } };
window.__jarvis = { say: async (t) => { S.said.push(t); }, voice: async () => {}, status(t) { S.status = t; }, ask() {}, post: (path, body) => fetch(path, { method: 'POST', body: JSON.stringify(body) }).then((r) => r.json()).catch(() => null) };
window.hearing = (q) => { const r = (window.__jarvisRoutes || []).find((x) => x.re.test(q)); if (r) r.handler(q); return r?.name; };
</script><script type="module" src="/v8/SCRIPT.js"></script>"""
ROOM = """<!doctype html><body><script>const out = (m) => parent.postMessage({ type: 'lab-room', ...m }, '*'); out({ ev: 'open' }); out({ ev: 'controls', list: [] }); out({ ev: 'ready' });</script>"""
STAGE = """<!doctype html><body><script>const out = (m) => parent.postMessage({ type: 'fable-world', ...m }, '*'); addEventListener('message', (e) => { if (e.data.cmd === 'data') for (const p of e.data.d.parts || []) out({ ev: p.op, ...p, replay: e.data.d.replay }); }); out({ ev: 'ready' });</script>"""
AWAY = [False]


def served(script):
    def route(r):
        path = r.request.url.split("hub.test", 1)[1]
        if path == "/":
            return r.fulfill(content_type="text/html", body=DESK.replace("SCRIPT", script))
        if path.startswith("/v8/"):
            return r.fulfill(content_type="text/javascript", body=name_link.page(open(os.path.join(SRC, "viewer", path[1:].split("?")[0]), encoding="utf-8").read(), "Jarvis"))
        if AWAY[0]:
            return r.abort()
        if path.startswith(("/lab/w/", "/fable/w/")):
            return r.fulfill(content_type="text/html", body=ROOM if path[1] == "l" else STAGE)
        link = {"lab": lab, "film": film, "fable": workshop_link}.get(path.split("/")[1])
        h = Page()
        h.said, h.code = {"error": "?"}, 404
        if link:
            link.handle(h, r.request.method, path, json.loads(r.request.post_data or "{}") if r.request.method == "POST" else None)
        return r.fulfill(status=h.code, json=h.said)
    return route


if browser:
    lab.Sim.ANSWER_WITHIN = .05
    for cls in (lab.Sim, bench.Part, film.Film):
        cls.OPEN.clear()
    x = lab.Sim(q="x", code="const old = 1;\n" * 9, title="Pendulum")
    x.brain, x.model, x.look = "a", "m", "done"
    lab.remember(x); x.save(); hold.clear()      # noqa: E702
    wrong = []

    def desk(script):
        pg = browser.new_page(viewport={"width": 1100, "height": 700})
        pg.on("pageerror", lambda e: wrong.append(str(e)[:200]))
        pg.route("**/*", served(script))
        pg.goto("http://hub.test/")
        pg.wait_for_function("(window.__jarvisRoutes || []).length > 3")
        return pg
    said = lambda pg: pg.evaluate("S.said.splice(0)")      # noqa: E731
    pg = desk("lab")
    pg.evaluate("__lab.open('%s')" % x.id)
    pg.wait_for_function("__lab.current.running"); said(pg)      # noqa: E702
    pg.evaluate("hearing('add a second arm')")
    pg.wait_for_selector("#j-lab .work:not([hidden]) pre")
    check("the page shows that the change is still being written, long after its request ended", "Changing it" in pg.inner_text("#j-lab .work") and "const a19" in pg.inner_text("#j-lab .work pre"), pg.inner_text("#j-lab .work"))
    AWAY[0] = True
    pg.wait_for_function("S.said.some((s) => /can't reach/.test(s))")
    AWAY[0] = False
    pg.wait_for_function("S.said.some((s) => /There we are/.test(s))")
    check("Hearth doesn't answer for a while: that is said once, and so is it when it is back", sum("can't reach" in t for t in said(pg)) == 1)
    v = x.v
    pg.evaluate("__lab.close()")
    pg.wait_for_selector("#j-tray .carried")
    check("closing it makes a card of it", "In the background" in pg.inner_text("#j-tray") and "Pendulum" in pg.inner_text("#j-tray"), pg.inner_text("#j-tray"))
    pg.reload(); pg.wait_for_selector("#j-tray .carried")      # noqa: E702
    pg.click("#j-tray button")
    pg.wait_for_function("__lab.current?.running"); said(pg)      # noqa: E702
    pg.wait_for_selector("#j-lab .work:not([hidden]) pre")
    hold.set()
    pg.wait_for_function("(v) => __lab.current.v > v && __lab.current.running", arg=v)
    check("a page that was loaded anew shows it as it was, then the result, and says so", "S." in said(pg) and pg.evaluate("document.querySelector('#j-lab .work').hidden") and "const a1" in x.code)
    hold.clear()
    pg.evaluate("hearing('and a third one')")
    pg.wait_for_selector("#j-lab .work:not([hidden]) pre")
    lab.Sim.OPEN.clear()                                              # the hub was restarted: it knows only what is on the disk
    pg.wait_for_function("S.said.some((s) => /restarted/.test(s))")
    check("the hub was restarted in the middle: that is said, and the stage can be used again", pg.evaluate("__lab.current.mode") == "live" and pg.evaluate("document.querySelector('#j-lab .work').hidden"))
    hold.set()
    pg.close()

    y = film.Film(q="a wave", title="A wave")
    y.status = "filming"
    lab.remember(y)
    pg = desk("film")
    pg.wait_for_selector("#j-film")
    AWAY[0] = True
    pg.wait_for_function("/Waiting for/.test(document.querySelector('#j-film small').textContent)")
    AWAY[0] = False
    pg.wait_for_function("!/Waiting for/.test(document.querySelector('#j-film small').textContent)")
    film.Film.OPEN.clear()
    pg.wait_for_function("S.said.some((s) => /restarted before the film/.test(s))")
    check("the Camera's card says when Hearth is away, and when a film was lost with a restart", not pg.query_selector("#j-film"))
    pg.close()

    go = threading.Event()

    def slowly(d, n):
        go.wait(20)
        return part("arm") + "//@say All done, sir.", ""
    w = serve(slowly)
    house(a=brain(w))
    b = builds.add(builds.Build(brief="a desk lamp", stage="studio"))
    b.push({"op": "title", "text": "Desk Lamp"}); b.push({"op": "say", "text": "Said long ago."}); b.push({"op": "part", "name": "base", "label": "Base", "code": "W.add()"})      # noqa: E702
    b.do(b.build)
    pg = desk("fable")
    pg.wait_for_selector("#j-tray .carried")
    check("a build that was going on when the page was loaded anew has a card", "Desk Lamp" in pg.inner_text("#j-tray") and "In the background" in pg.inner_text("#j-tray"), pg.inner_text("#j-tray"))
    pg.click("#j-tray button")
    pg.wait_for_function("__fable.current?.host.position.after >= 2")
    pg.evaluate("__fable.close()")
    pg.wait_for_selector("#j-tray .carried")
    check("closing the stage while it is built makes a card again", "Desk Lamp" in pg.inner_text("#j-tray") and not pg.query_selector("body.fable-open"), pg.inner_text("#j-tray"))
    pg.click("#j-tray button")
    pg.wait_for_function("__fable.current?.host.position.after >= 2")
    go.set()
    pg.wait_for_function("S.said.some((s) => /All done/.test(s))")
    check("... it can be looked at, what was said before isn't said again, and the end of it is", not any("long ago" in t for t in said(pg)))
    pg.evaluate("__fable.close(true)")
    go.clear()
    b.status = "building"
    pg.evaluate("__fable.open({ id: '%s', kind: 'studio', stage: 'studio', status: 'building' })" % b.id)
    pg.wait_for_function("__fable.current.host.last")
    builds.ALL.clear(); stage_shelf.remove(b.id)      # noqa: E702
    pg.wait_for_function("S.said.some((s) => /restarted before/.test(s))")
    pg.wait_for_timeout(500)
    check("a build that went with a restart is said to be gone, once", sum("restarted" in t for t in said(pg)) == 1)
    go.set()
    check("no script errors on any of these pages", not wrong, wrong)
    browser.close()
    playwright.stop()

# a restart of the hub in the middle of a build: the parts that are there are kept (2.5.1)
held = threading.Event()
k = serve(lambda d, n: ("//@title Red Kite\n" + part("frame") + part("sail") + "//@note Wind", held))
house(a=brain(k))
b, _ = builds.start("a red kite")
until(lambda: len(b.parts) >= 2 and stage_shelf.read(b.id) and len(stage_shelf.read(b.id)["parts"]) == 2)
shown = Page()
workshop_link._get(shown, ["shelf"], {})
check("while it is being built it isn't on the shelf as a finished one", b.id not in [d["id"] for d in shown.said["builds"]] and [d["id"] for d in shown.said["doing"]] == [b.id], shown.said)
builds.ALL.clear()
again = builds.find(b.id)
check("after a restart the parts are there, and it says that something may be missing", [p["op"] for p in again.parts] == ["part", "part", "say"] and "carry on" in again.parts[-1]["text"] and again.status == "live" and again.title == "Red Kite", again.parts)
check("... the brain knows its own parts when it goes on", again.turns[-1]["role"] == "assistant" and "//@part frame" in again.turns[-1]["content"] and "//@part sail" in again.turns[-1]["content"], again.turns[-1:])
builds.ALL.clear()
check("... and it is said once, not at every opening", [p["op"] for p in builds.find(b.id).parts] == ["part", "part", "say"])
held.set()
until(lambda: b.status == "live" and not b.busy)
builds.ALL.clear()
whole = builds.find(b.id)
check("a build that came to its end is saved as before, with one answer from the brain", [p["op"] for p in whole.parts if p["op"] != "note"] == ["part", "part"] and [t["role"] for t in whole.turns] == ["user", "assistant"], [p["op"] for p in whole.parts])

# ================================================================ 4. what a paid service still had from before
M = 1_000_000
u = {"prompt_tokens": M, "completion_tokens": 0, "prompt_tokens_details": {"cached_tokens": M // 2}}
own, known = {"model": "x", "price": [4, 20, .4]}, {"model": "x", "price": [4, 20]}
check("tokens sent before count at the price that the household has typed", round(money.cost(own, u), 6) == 2.2, money.cost(own, u))
check("without one they count in full, so that no limit comes too late", money.cost(known, u) == 4 and money.cost({"model": "nobody knows"}, u) == 5)
check("other ways of saying it: a hit count, in detail for the input, by the streams", [money.before(d) for d in ({"prompt_tokens": 9, "prompt_cache_hit_tokens": 4}, {"input_tokens": 9, "input_tokens_details": {"cached_tokens": 5}}, {"input_tokens": 9, "cached_tokens": 6})] == [4, 5, 6])
check("nonsense makes nothing cheaper than nothing", money.before({"prompt_tokens": 5, "cached_tokens": 99}) == 5 and money.before({"prompt_tokens": 5, "prompt_tokens_details": None, "cached_tokens": "x"}) == 0 and money.before({"prompt_tokens": 5, "cached_tokens": -3}) == 0)
claude = {"model": "claude-opus-5-6", "api": "anthropic"}
check("Claude reports it apart, and is counted as before", round(money.cost(claude, {"input_tokens": M, "cache_read_input_tokens": M, "output_tokens": 0}), 6) == 4.2 and round(money.cost({**claude, "price": [4, 20, 1]}, {"cache_read_input_tokens": M}), 6) == 1)
b = brainshelf.clean_brain({"label": "x", "base_url": "http://127.0.0.1:9/v1", "model": "m", "price": "4 / 20 / 0,4"})
check("it is typed with the price, and kept", b["price"] == [4, 20, .4] and money.price(b)[:2] == (4, 20), b.get("price"))
for bad in ("4 / 20 / 9", "4 / 20 / 1 / 1", "4"):
    try:
        brainshelf.clean_brain({**b, "price": bad})
        check(f"“{bad}” is no price", False)
    except brainshelf.ShelfError as e:
        check(f"“{bad}” is no price, and it says what one looks like", "4 / 20" in str(e))
s = serve(lambda d, n: ("Hi.", ""))
got = brainstream._unstreamed(False, json.dumps({"choices": [{"message": {"content": "x"}}], "usage": u}))
check("the makers' way to a brain passes it on", got[1]["cached_tokens"] == M // 2, got)

# ================================================================ 5. outages on the health page
cfg = house(a=brain(s), b=brain(s, "The spare", model="s"))
check("nobody is off: it says so", health_link.outages(cfg)["state"] == "ok")
standby.mark(cfg["brains"]["a"], "refused", False)
r = health_link.outages(cfg)
check("one is off: since when, and who answers instead", r["state"] == "warn" and re.fullmatch(r"The big one hasn't answered since \d\d:\d\d; The spare answers instead\.", r["detail"]), r)
mem = {}
health_link.news(mem, [dict(r)], time.time() - 9999)
check("it stands on the page, but nobody's phone rings for it", health_link.news(mem, [dict(r)], time.time() + 9999) == [])
standby.fine(cfg["brains"]["a"])
cfg = house(a=brain(s, where="cloud"))
standby.failed(cfg["brains"]["a"], ConnectionResetError("x"))
check("a paid one that is off is there too, and gone when it is back", health_link.outages(cfg)["state"] == "warn" and (standby.fine(cfg["brains"]["a"]), health_link.outages(cfg)["state"])[1] == "ok")

# ================================================================ 6. papers for every household
OURS = re.compile(r"OFFICE-MAC|GPU-BOX|\bthe Mac Studio\b|\bTrueNAS \(192|tank/apps|gpu-box|VLAN 10|vmbr\d|192\.168\.1\.(?:20[24689]|215|220|230)\b", re.I)
LATER = {"CHANGELOG.md"}      # history
KNOWN = re.compile(r"startswith\(|\"192\.168\.1\.\d+:?\" not in|case \"\$SX\"|http://192\.168\.1\.208:8888\|")      # the template's old addresses, which an installer still has to recognise
try:
    files = subprocess.run(["git", "-C", SRC, "ls-files"], capture_output=True, text=True, timeout=20).stdout.split("\n")
except OSError:
    files = []
files = [f for f in files if f] or [os.path.relpath(os.path.join(d, f), SRC) for d, _, fs in os.walk(SRC) if not re.search(r"/(?:\.git|node_modules|vendor|data|logs|notes|\.venv|voice-cache|backups?)(?:/|$)", d) for f in fs]
found, tools_c = [], False
for f in files:
    if f in LATER or f.startswith("tests/") or f == "config.json" or not f.endswith((".py", ".md", ".sh", ".js", ".html", ".json", ".service", ".txt")) or "/vendor/" in f or f.startswith(("data", "logs", "notes")) or not os.path.isfile(os.path.join(SRC, f)):
        continue
    for n, line in enumerate(open(os.path.join(SRC, f), encoding="utf-8", errors="replace"), 1):
        if OURS.search(line) and not KNOWN.search(line):
            found.append(f"{f}:{n} {line.strip()[:120]}")
check("nothing that everybody gets speaks of one particular house", not found, found[:12])


def parts(name):
    out, now, code = {}, None, False
    path = os.path.join(SRC, "deploy", name)
    for line in open(path, encoding="utf-8") if os.path.isfile(path) else ():
        code ^= line.startswith("```")
        if line.startswith("## ") and not code:
            now = out[line.strip()] = []
        elif now is not None:
            now.append(line.rstrip())
    return {k: "\n".join(v).strip() for k, v in out.items()}


whole = parts("TOOLS-SETUP.md")
folder = os.path.join(SRC, "deploy", "sections")
other = [f"{f}: {h}" for f in sorted(os.listdir(folder) if os.path.isdir(folder) else []) for h, text in parts("sections/" + f).items() if h in whole and whole[h] != text]
check("the setup paper and its sections say the same", not other, other)
import hands_link as hands  # noqa: E402
check("no picture of a screen goes anywhere before the household has named its own server", "//192.0.2." in hands.DEFAULTS["url"])

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.stdout.flush()
os._exit(0 if all(RESULTS) else 1)
