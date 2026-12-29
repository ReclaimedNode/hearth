#!/usr/bin/env python3
"""The Lab on the desk (viewer/v8/lab.js) in a real browser, with a stand-in server and a stand-in room: which sentences it takes and which it leaves alone, the controls, the
conversation, mistakes that are put right, and the shelf. The room itself is tested in Section AS. Needs Playwright; skipped otherwise.

    python3 tests/test_panels_lab.py
"""
import json
import os
import sys

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:500]})" if detail and not ok else ""))


try:
    from playwright.sync_api import sync_playwright
except Exception:  # noqa: BLE001
    print("PASS skipped (Playwright not installed here)\n\n1/1 passed")
    sys.exit(0)
import name_link  # noqa: E402

PAGE = """<!doctype html><meta charset="utf-8"><body style="margin:0;background:#000"><div id="g">galaxy</div><div id="legend">Filter</div><div id="rx" style="position:fixed;z-index:9;bottom:80px">strip</div><div id="j-orb" style="position:fixed;z-index:61;right:34px;top:0;width:200px;height:200px"></div><div id="j-answer" style="backdrop-filter:blur(10px);transition:opacity .6s">hello</div><script>
window.S = { said: [], asks: [], graph: [] };
window.__os = { Graph: { pauseAnimation() { S.graph.push('pause'); }, resumeAnimation() { S.graph.push('go'); } } };
window.__fable = { close() { S.fable = true; } };
window.__jarvis = { say: async (t) => { S.said.push(t); }, status(t) { S.status = t; }, ask: (q) => S.asks.push(q) };
window.wait = (ms) => new Promise((r) => setTimeout(r, ms));
window.taker = (q) => { const r = (window.__jarvisRoutes || []).find((x) => x.re.test(q)); return r ? r.name.replace('lab:', '') : null; };
window.hearing = async (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); if (r) await Promise.race([r.handler(q), wait(4000)]); await wait(60); return r ? r.name.replace('lab:', '') : null; };
</script><script type="module" src="/v8/lab.js"></script>"""
ROOM = """<!doctype html><body><script>const out = (m) => parent.postMessage({ type: 'lab-room', ...m }, '*'); let list = LIST;
addEventListener('message', (e) => { if (e.data.type !== 'lab-cmd') return; out({ ev: 'caption', text: JSON.stringify(e.data) }); const c = list.find((x) => x.name === e.data.name); if (c && e.data.cmd === 'set') { c.value = e.data.value; out({ ev: 'controls', list }); }
  if (e.data.cmd === 'shot') out({ ev: 'shot', image: 'abc', tag: e.data.tag }); });
out({ ev: 'open' }); out({ ev: 'controls', list }); out({ ev: 'numbers', list: [{ label: '<b>Speed</b>', value: '3 km/s' }] }); AFTER</script>"""
LIST = [{"kind": "slider", "name": "g", "label": "Gravity", "min": 0, "max": 10, "step": .5, "value": 1, "unit": "g"}, {"kind": "toggle", "name": "trails", "label": "Trails", "value": True},
        {"kind": "choice", "name": "star", "label": "Star", "options": ["Sun", "Red giant"], "value": "Sun"}, {"kind": "button", "name": "again", "label": "Start again"},
        {"kind": "slider", "name": "bad", "label": "Bad", "min": 5, "max": 1, "step": 1, "value": 1}, {"kind": "html", "name": "x"}, {"kind": "button", "name": "evil", "label": "<img src=x onerror=S.evil=1>"}]
A, B = "a" * 12, "b" * 12
SIM = {}
POSTS, REPLY = [], {}


def fresh(**more):
    SIM.clear()
    SIM.update({"id": A, "status": "live", "title": "Double Pendulum", "say": "Here it swings, sir.", "try": [], "message": "", "v": 2, "brain_label": "Test", "secs": 9, "lines": 90, "undo": 0, **more})
    POSTS.clear(); REPLY.clear()


SHELF = [{"id": A, "title": "Double Pendulum", "q": "simulate a double pendulum", "at": 2, "shot": True}, {"id": B, "title": "<i>Black</i> Hole Lensing", "q": "x", "at": 1, "shot": False}]
MISTAKE = [False]


def route(r):
    path = r.request.url.split("hub.test", 1)[1].split("?")[0]
    if path == "/":
        return r.fulfill(content_type="text/html", body=PAGE)
    if path.startswith("/v8/"):
        return r.fulfill(content_type="text/javascript", body=name_link.page(open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read(), "Jarvis"))
    if path.startswith("/lab/w/"):
        after = "out({ ev: 'error', message: 'nope is not defined', line: 7 });" if MISTAKE[0] else "out({ ev: 'ready' });"
        return r.fulfill(content_type="text/html", body=ROOM.replace("LIST", json.dumps(LIST).replace("<", "\\u003c")).replace("AFTER", after))
    if path == "/lab/writers" and r.request.method == "GET":
        return r.fulfill(json={"now": "", "usual": "The big one", "brains": [{"name": "a", "label": "The big one", "model": "m", "cloud": False, "why": ""}, {"name": "b", "label": "<b>Cloud</b>", "model": "c", "cloud": True, "why": ""}, {"name": "t", "label": "Tiny", "model": "t", "cloud": False, "why": "too small"}]})
    if path == "/lab/shelf":
        return r.fulfill(json={"simulations": SHELF})
    if r.request.method == "POST":
        what = path.split("/")[-1]
        POSTS.append((what, json.loads(r.request.post_data or "{}")))
        if what == "delete":
            SHELF[:] = [s for s in SHELF if s["id"] not in path]
        got = REPLY.get(what, {"ok": True})
        return r.fulfill(json=got() if callable(got) else got)
    if path.startswith("/lab/sim/"):
        return r.fulfill(json=SIM)
    return r.fulfill(status=404, body="")


TAKES = ["simulate a double pendulum", "Jarvis, can you simulate how a black hole bends light?", "show me a simulation of the tides", "build me a simulation of our solar system", "run a simulation of a bouncing ball",
         "show me what happens when two galaxies collide", "make a simulation of an ant colony"]
LEAVES = ["simulate my budget for next year", "write a simulation game in python", "what's the weather", "show me my calendar", "what is a simulation", "build me a jet engine", "simulate a sales call with me",
          "run the unit tests", "what happens when I miss a loan payment", "show me how a watch works", "simulate a job interview", "turn on the lights", "simulation"]

with sync_playwright() as p:
    exe = next((x for x in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/google-chrome-stable") if os.path.isfile(x)), None)
    b = p.chromium.launch(args=["--no-sandbox"], executable_path=exe) if exe else p.chromium.launch(args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 1280, "height": 760})
    wrong = []
    pg.on("pageerror", lambda e: wrong.append(str(e)[:200]))
    pg.route("**/*", route)
    fresh()
    pg.goto("http://hub.test/")
    pg.wait_for_function("(window.__jarvisRoutes || []).length > 0")
    pg.wait_for_function("__lab.saved.length === 2")
    ask = lambda q: pg.evaluate("q => taker(q)", q)      # noqa: E731
    said = lambda: pg.evaluate("S.said.splice(0)")       # noqa: E731
    hearing = lambda q: pg.evaluate("q => hearing(q)", q)      # noqa: E731
    check("it takes what is about a simulation", all(ask(q) == "new" for q in TAKES), [q for q in TAKES if ask(q) != "new"])
    check("and leaves money, software, games and everything else alone", all(ask(q) is None for q in LEAVES), [(q, ask(q)) for q in LEAVES if ask(q)])
    check("the shelf by name", ask("pull up the pendulum simulation") == "shelf-open" and ask("open the black hole simulation again") == "shelf-open" and ask("pull up the pendulum") is None and ask("open the volcano simulation") is None)
    check("the shelf as a whole", ask("show me my simulations") == "shelf" and ask("open the lab") == "shelf")

    REPLY["new"] = lambda: SIM
    fresh(status="writing", steps=["the view", "gravity"], step=1, tail=["const a = 1;", "<b>x"], lines=2, title="")
    REPLY["new"] = dict(SIM)
    hearing("simulate a double pendulum")
    pg.wait_for_selector("#j-lab .work li.now")
    seen = pg.evaluate("({ now: document.querySelector('#j-lab .work li.now').textContent, code: document.querySelector('#j-lab pre').textContent, bold: !!document.querySelector('#j-lab pre b'), graph: S.graph, fable: S.fable, posts: 0 })")
    check("while it is written one sees the part it is on and the code, and the galaxy rests", seen["now"] == "gravity" and "<b>x" in seen["code"] and not seen["bold"] and seen["graph"] == ["pause"] and seen["fable"], seen)
    check("nothing of the galaxy is left behind the stage", pg.evaluate("getComputedStyle(document.getElementById('g')).visibility") == "hidden")
    check("the legend is unseen but keeps its place, because the orb is put below it", pg.evaluate("(() => { const c = getComputedStyle(document.getElementById('legend')); return [c.visibility, c.opacity]; })()") == ["visible", "0"])
    check("nor of anything else that lies behind it", pg.evaluate("[getComputedStyle(document.getElementById('rx')).opacity, getComputedStyle(document.getElementById('j-orb')).opacity]") == ["0", "1"])
    pg.wait_for_timeout(900)
    check("the orb never lies on the buttons", pg.evaluate("(() => { const b = [...document.querySelectorAll('#j-lab nav button')].filter((x) => x.offsetWidth); return b.length > 1 && b.every((x) => { const r = x.getBoundingClientRect(); return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === x; }); })()"))
    check("nothing over it blurs or fades", pg.evaluate("(() => { const c = getComputedStyle(document.getElementById('j-answer')); return [c.backdropFilter, c.transitionDuration]; })()") == ["none", "0s"])
    check("the sentence went to the server", POSTS and POSTS[0] == ("new", {"q": "simulate a double pendulum"}), POSTS)
    check("a sentence meanwhile waits", hearing("make it red") == "talk" and any("still working" in s for s in said()))
    fresh()
    pg.wait_for_function("__lab.current.running")
    check("then it runs, and says its line once", said()[-1:] == ["Here it swings, sir."] and pg.evaluate("document.querySelector('#j-lab .work').hidden") and pg.evaluate("document.querySelector('#j-lab h1').textContent") == "Double Pendulum")
    box = pg.evaluate("document.querySelector('#j-lab iframe').getAttribute('sandbox')")
    check("in a frame that may run scripts and nothing else", box == "allow-scripts allow-pointer-lock", box)
    got = pg.evaluate("[...document.querySelectorAll('#j-lab .controls > *')].map((x) => x.className + ':' + x.textContent)")
    check("the controls are drawn here; impossible ones are left out, and names are only text", len(got) == 5 and got[0] == "slider:Gravity1.0 g" and "<img" in got[4] and not pg.evaluate("S.evil") and not pg.evaluate("!!document.querySelector('#j-lab .numbers b')"), got)
    value = lambda: pg.evaluate("__lab.current.controls.map((c) => c.value)")      # noqa: E731
    pg.evaluate("(() => { const i = document.querySelector('#j-lab .slider input'); i.value = 7; i.dispatchEvent(new Event('input')); })()"); pg.wait_for_timeout(80)
    check("moving one reaches the simulation", value()[0] == 7, value())
    pg.click("#j-lab .choice button:nth-child(2)"); pg.wait_for_timeout(80)
    check("so does a choice", value()[2] == "Red giant" and pg.evaluate("document.querySelector('#j-lab .choice .on').textContent") == "Red giant")
    POSTS.clear(); said()
    done = [hearing("set the gravity to 2.5"), value()[0], hearing("hide the trails"), value()[1], hearing("start again")]
    check("simple orders are done here, without a brain", done == ["talk", 2.5, "talk", False, "talk"] and not POSTS, (done, POSTS))
    REPLY["say"] = {"set": {"Gravity": 9, "nothing": 1}, "say": "Nine, sir.", "changed": False, "v": 2}
    hearing("a lot more gravity"); pg.wait_for_timeout(80)
    sent = POSTS[-1][1]
    check("others go to the server with the values and numbers of now", sent["text"] == "a lot more gravity" and "g = 2.5 (Gravity, 0 to 10 g)" in sent["controls"] and "3 km/s" in sent["numbers"] and value()[0] == 9 and said()[-1] == "Nine, sir.", sent)
    REPLY["say"] = {"pass": True}
    hearing("what's on my calendar tomorrow")
    check("what is not about it is handed back, and not taken twice", pg.evaluate("S.asks") == ["what's on my calendar tomorrow"] and ask("what's on my calendar tomorrow") is None)
    check("pause, go on, the middle", [hearing("pause it"), pg.evaluate("__lab.current.paused"), hearing("continue"), pg.evaluate("__lab.current.paused"), hearing("center it")] == ["pause", True, "go", False, "center"])
    check("a new one may be asked for while one is there; a change to it is no new one", ask("simulate a volcano") == "new" and ask("make the simulation slower") == "talk")

    # a change that breaks it: repaired, and when that fails too, taken back
    pg.evaluate("S.least = 9; (function f() { S.least = Math.min(S.least, document.querySelectorAll('#j-lab iframe.on').length); if (!S.enough) requestAnimationFrame(f); })()")
    REPLY["say"] = {"set": {}, "say": "Done.", "changed": True, "v": 3}; REPLY["fix"] = {"trying": False}; REPLY["undo"] = {"ok": True}
    fresh_v = dict(SIM); SIM.update(v=3, undo=1); MISTAKE[0] = True; POSTS.clear(); said()

    def undone():
        MISTAKE[0] = False
        SIM.update(v=4, undo=0)
        return {"ok": True}
    REPLY["undo"] = undone
    hearing("add a third arm")
    pg.wait_for_function("__lab.current.v === 4 && __lab.current.running")
    check("a change that breaks it is taken back by itself", [w for w, _ in POSTS] == ["say", "fix", "undo"] and POSTS[1][1] == {"message": "nope is not defined", "line": 7} and any("put it back" in s for s in said()), POSTS)
    check("the last picture stays until the next one is there", pg.evaluate("(S.enough = true, S.least)") >= 1, pg.evaluate("S.least"))
    pg.wait_for_timeout(400)
    check("and then only one is left", pg.evaluate("document.querySelectorAll('#j-lab iframe').length") == 1)
    # ---- the second look: two pictures go to the brain, the first version runs on, and what the user moved stays moved
    fresh(v=20, look="wanted")

    def looks():
        SIM.update(look="looking", draft=True, thinking=75, minutes=10, home=True, harder=False)
        return {"looking": True}
    REPLY["look"] = looks
    pg.evaluate("__lab.open('%s')" % A)
    pg.wait_for_function("__lab.current.running")
    pg.evaluate("(() => { const i = document.querySelector('#j-lab .slider input'); i.value = 7; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    pg.wait_for_function("__lab.notes().some((n) => n.what === 'a second look')", timeout=12000)
    sent = [b for w, b in POSTS if w == "look"]
    check("after some seconds the brain gets two pictures of a new one", len(sent) == 1 and sent[0]["images"] == ["abc", "abc"] and "3 km/s" in sent[0]["numbers"], sent)
    check("meanwhile it goes on running", pg.evaluate("[__lab.current.v, __lab.current.running]") == [20, True])
    check("one can see that it is being worked on", "Thinking it over, 1 min 15 s" in pg.inner_text("#j-lab .hint") and "stops after 10 minutes" in pg.inner_text("#j-lab .hint"), pg.inner_text("#j-lab .hint"))
    SIM.update(look="done", v=21, undo=1, draft=False, thinking=0, harder=True)
    pg.wait_for_function("__lab.current.v === 21 && __lab.current.running")
    pg.wait_for_timeout(300)
    check("then the better one takes its place, and a slider that was moved stays there", pg.evaluate("document.querySelector('#j-lab .slider input').value") == "7", pg.evaluate("document.querySelector('#j-lab .slider input').value"))
    POSTS.clear(); SIM.update(look="done"); pg.wait_for_function("!__lab.current.harder.hidden")

    def again():
        SIM.update(look="done")
        return {"looking": True}
    REPLY["look"] = again
    said(); took = hearing("think harder")
    pg.wait_for_function("__lab.notes().some((n) => n.what === 'thinking harder')", timeout=9000)
    sent = [b for w, b in POSTS if w == "look"]
    check("it can be asked to think harder, with two fresh pictures", took == "harder" and len(sent) == 1 and sent[0]["harder"] is True and len(sent[0]["images"]) == 2, (took, sent))
    pg.wait_for_function("S.said.some((s) => /nothing better/.test(s))", timeout=5000)
    check("and it says so when nothing better came of it", True)
    check("other words for it", all(ask(q) == "harder" for q in ("think it over", "try harder", "Jarvis, take your time with it", "think longer about it")) and ask("think about dinner") != "harder", [ask(q) for q in ("think it over", "try harder", "Jarvis, take your time with it", "think longer about it", "think about dinner")])
    fresh(v=5); MISTAKE[0] = True

    def better():
        MISTAKE[0] = False
        SIM.update(v=6)
        return {"trying": True}
    REPLY["fix"] = better
    pg.evaluate("__lab.open('%s')" % A)
    pg.wait_for_function("__lab.current.v === 6 && __lab.current.running")
    check("a mistake at the start is put right without a word", [w for w, _ in POSTS] == ["fix"] and not any("can't" in s for s in said()))
    pg.evaluate("S.graph.length = 0; __lab.open('%s')" % A)
    check("from one to the next the galaxy never comes back in between", pg.evaluate("[S.graph.includes('go'), document.querySelectorAll('#j-lab').length, getComputedStyle(document.querySelector('#j-lab')).opacity]") == [False, 1, "0.999"], pg.evaluate("S.graph"))
    pg.wait_for_function("__lab.current.running")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
    check("Escape closes it and the galaxy goes on", pg.evaluate("!__lab.current && !document.querySelector('#j-lab') && S.graph.at(-1) === 'go' && !document.body.classList.contains('fable-open') && getComputedStyle(document.getElementById('g')).visibility === 'visible' && !document.querySelector('.lab-behind')"))
    check("with nothing on the stage the small orders are not the Lab's", all(ask(q) is None for q in ("pause it", "undo that", "close it", "faster", "continue")))

    hearing("show me my simulations")
    cards = pg.evaluate("[...document.querySelectorAll('#wk-shelf .wk-build strong')].map((x) => x.textContent)")
    check("the shelf shows them all, as text", cards == ["Double Pendulum", "<i>Black</i> Hole Lensing"] and not pg.evaluate("!!document.querySelector('#wk-shelf i')"), cards)
    POSTS.clear()
    REPLY["writers"] = {"ok": True, "now": "b"}
    pg.select_option(".lab-writer select", "b"); pg.wait_for_timeout(200)
    check("one can choose who writes them", POSTS[-1:] == [("writers", {"brain": "b", "force": False})] and "Saved" in pg.inner_text(".lab-writer small") and "costs money" in pg.inner_text(".lab-writer select option:nth-child(3)") and pg.evaluate("document.querySelector('.lab-writer option[value=t]').disabled")
          and not pg.evaluate("!!document.querySelector('.lab-writer b')"), POSTS[-1:])
    REPLY["writers"] = {"ok": False, "refused": "This brain hasn't been checked for that yet.", "now": ""}
    pg.select_option(".lab-writer select", "b"); pg.wait_for_timeout(200)
    note = pg.inner_text(".lab-writer small")
    REPLY["writers"] = {"ok": True, "now": "b"}
    pg.click(".lab-writer small button"); pg.wait_for_timeout(200)
    check("one that wasn't checked is refused, until one says so", "hasn't been checked" in note and POSTS[-1] == ("writers", {"brain": "b", "force": True}) and "Saved" in pg.inner_text(".lab-writer small"), (note, POSTS[-1:]))
    POSTS.clear()
    pg.click("#wk-shelf .wk-kept:nth-child(2) .wk-bin"); once = list(POSTS)
    pg.click("#wk-shelf .wk-kept:nth-child(2) .wk-bin"); pg.wait_for_timeout(150)
    check("deleting asks first", not once and [w for w, _ in POSTS] == ["delete"] and pg.evaluate("document.querySelectorAll('#wk-shelf .wk-build').length") == 1)
    fresh(); pg.click("#wk-shelf .wk-build"); pg.wait_for_function("__lab.current?.running")
    check("a click opens one", pg.evaluate("__lab.current.id") == A and not pg.evaluate("!!document.querySelector('#wk-shelf')"))
    small = b.new_page(viewport={"width": 390, "height": 760}); small.route("**/*", route); small.goto("http://hub.test/"); small.wait_for_function("!!window.__lab"); small.evaluate("__lab.open('%s')" % A); small.wait_for_function("__lab.current.running")
    over = small.evaluate("(() => { const r = (s) => document.querySelector(s).getBoundingClientRect(), n = r('#j-lab nav'), h = r('#j-lab h1'), c = r('#j-lab .controls'); return [n.left >= 0 && n.right <= 390, h.top >= n.bottom - 1, c.right <= 390 && c.bottom <= 760]; })()")
    check("on a phone everything has its place", all(over), over)
    check("no mistakes on the page", not wrong, wrong)
    fresh(status="writing", steps=["the view"], step=0, tail=["a"], lines=1, title="Tides")
    REPLY["new"] = dict(SIM)
    pg.evaluate("__lab.close(true)"); hearing("simulate the tides of the sea"); pg.wait_for_selector("#j-lab .work li.now"); said(); POSTS.clear()
    took = hearing("put it in the background")
    pg.wait_for_selector("#j-tray .carried")
    check("while it is being written it can go into the background, and isn't stopped", took == "later" and pg.query_selector("#j-lab.on") is None and not [x for x in POSTS if x[0] == "stop"] and "In the background" in pg.inner_text("#j-tray"), (took, POSTS))
    pg.screenshot(path="/tmp/tray.png")
    fresh(title="Tides")
    pg.wait_for_selector("#j-tray .ready")
    check("he says when it is ready", any("Your simulation is ready, sir: Tides" in s for s in said()))
    check("and \"open it\" opens it", hearing("open it") in ("tray:open", "open") and pg.query_selector("#j-tray .carried") is None and pg.evaluate("__lab.current.id") == A)
    fresh(status="writing", title="Tides")
    pg.evaluate("__lab.close(true)"); pg.evaluate("void __tray.carry({ kind: 'lab', seg: 'sim', id: '%s', title: 'Tides', name: 'simulation', open() {} })" % A); pg.wait_for_selector("#j-tray .carried"); POSTS.clear()
    pg.click("#j-tray .carried button:nth-child(2)"); pg.wait_for_timeout(200)
    check("its card can stop it", [x[0] for x in POSTS] == ["stop"] and pg.query_selector("#j-tray .carried") is None, POSTS)
    b.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
