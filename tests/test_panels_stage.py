#!/usr/bin/env python3
"""The Workshop's stage page (workshop/world.html) in a real browser, inside a frame sandboxed like the real one, with a stand-in for the 3D
kit that only writes down what it is asked to do: parts in their order, parts that fail or never end, saying things in between, a model that
rises out of a picture, every command of the desk, and what is reported back. The real kit is tested in Section P (it needs setup_vendor.py).
Needs Playwright; skipped otherwise.

    python3 tests/test_panels_stage.py
"""
import base64
import os
import re
import sys

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:500]})" if detail and not ok else ""))


try:
    from playwright.sync_api import sync_playwright
except Exception:  # noqa: BLE001
    print("PASS skipped (Playwright not installed here)\n\n1/1 passed")
    sys.exit(0)

KIT = """<script>window.DID = []; window.__WORKSHOP_KIT = { THREE: { made: 'three' }, createWorld(el, o) {
  if (NO3D) throw new Error('no WebGL here');
  const parts = new Map(); window.ON = o;
  const own = { env: {}, controls: {}, exploded: 0, holo: false, has: (n) => parts.has(n), remove: (n) => { DID.push(['remove', n]); parts.delete(n); }, _facade: (n) => ({ add: () => parts.set(n, 1), did: (x) => DID.push([n, x]) }),
    _holo: (on, how) => { DID.push(['_holo', on, how]); own.holo = on; }, snapshot: (w) => { DID.push(['snapshot', w]); return 'data:image/jpeg;base64,SHOT'; }, _beauty: () => 'data:image/jpeg;base64,BEAUTY', _stats: () => ({ parts: parts.size }),
    exportSTL: () => [{ name: 'a', bytes: new Uint8Array(70000).fill(65) }], _power: (m) => (DID.push(['_power', m.level]), m.level), _what: () => ({ label: 'Stem' }), _handState: (full) => ({ full }), _soundProbe: async (speed) => ({ speed }) };
  return window.W = new Proxy(own, { get: (t, k) => (k in t ? t[k] : (...a) => { DID.push([k, ...a]); }) }); } };</script>"""
DESK = """<!doctype html><body style="margin:0"><script>window.GOT = []; const f = document.createElement('iframe'); f.setAttribute('sandbox', 'allow-scripts allow-pointer-lock'); f.src = '/w' + location.search;
f.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;border:0'; document.body.append(f); addEventListener('message', (e) => { if (e.source === f.contentWindow) GOT.push(e.data); });
window.cmd = (cmd, x) => f.contentWindow.postMessage({ type: 'fable-cmd', cmd, ...x }, '*');</script>"""
sys.path.insert(0, SRC)
import sealed  # noqa: E402
from workshop_link import STAGE_POLICY as CSP  # noqa: E402
PAGE = open(os.path.join(SRC, "workshop", "world.html"), encoding="utf-8").read()
PIC = base64.b64encode(b"not looked at").decode()


def route(r):
    path = r.request.url.split("hub.test", 1)[1]
    if path.startswith("/w"):
        page = PAGE.replace("<!--STAGE-KIT-->", "<script>const NO3D = %s;</script>" % ("true" if "no3d" in path else "false") + KIT, 1)
        return r.fulfill(content_type="text/html", headers={"Content-Security-Policy": sealed.policy(CSP, page)}, body=page)
    if path.startswith("/?"):
        return r.fulfill(content_type="text/html", body=DESK)
    return r.fulfill(status=404, body="")


def part(n, name, code="W.add()", **more):
    return dict(op="part", n=n, name=name, label=name.title(), code=code, **more)


with sync_playwright() as p:
    b = p.chromium.launch()
    errors, asked = [], []

    class Stage:
        def __init__(self, query="kind=studio&stage=studio&mute=1", w=1440, h=900):
            self.pg = b.new_page(viewport={"width": w, "height": h})
            self.pg.on("pageerror", lambda e: errors.append(str(e)))
            self.pg.on("request", lambda q: asked.append(q.url) if not re.search(r"hub\.test/(\?|w)", q.url) and not q.url.startswith("data:") else None)
            self.pg.route("**/*", route)
            self.pg.goto("http://hub.test/?" + query)
            self.pg.wait_for_function("GOT.length")
            self.f = next(f for f in self.pg.frames if "/w?" in f.url)

        def news(self, status="building", wait=120, **d):
            self.pg.evaluate("(d) => cmd('data', { d })", {"status": status, "stats": {}, "parts": [], **d}); self.pg.wait_for_timeout(wait)

        def cmd(self, name, wait=40, **x):
            self.pg.evaluate("([c, x]) => cmd(c, x)", [name, x]); self.pg.wait_for_timeout(wait)

        def got(self, *evs):
            return self.pg.evaluate("(evs) => GOT.filter((m) => !evs.length || evs.includes(m.ev))", list(evs))

        def did(self):
            return self.f.evaluate("DID.splice(0).map((x) => JSON.parse(JSON.stringify(x)))")

        def sees(self, selector):
            return self.f.locator(selector).is_visible()

        def close(self):
            self.pg.close()

    # ---- the parts
    s = Stage()
    check("it reports that it is ready", s.got()[0]["ev"] == "ready" and s.got()[0]["type"] == "fable-world", s.got())
    s.news(title="A Lamp", brain_label="The big one", stats={"elapsed": 65, "out": 1500}, writing={"name": "shade", "label": "Writing the shade"},
           parts=[part(1, "base", "await new Promise((r) => setTimeout(r, 200)); W.did('first'); W.add()"), dict(op="note", n=2, text="Half way."), part(3, "stem", "W.did(THREE.made); W.add()")], wait=500)
    check("parts run one after the other, each with THREE and its own W, and what is said in between keeps its place",
          [x for x in s.did() if x[0] in ("base", "stem")] == [["base", "first"], ["stem", "three"]] and [m["ev"] for m in s.got("part", "note")] == ["part", "note", "part"], s.got())
    check("the page says what is built, by whom, for how long, and how much was written", [s.f.inner_text(x) for x in ("#title", "#builder", "#clock", "#tokens")] == ["A Lamp", "The big one", "1:05", "1.5K tokens"])
    check("the list shows the parts that are done and the one being written", s.f.locator("#steps li").all_inner_texts() == ["Base", "Stem", "Writing the shade"] and s.f.locator("#steps li.making").count() == 1)
    n = len(s.got("part"))
    s.news(parts=[part(1, "base"), part(3, "stem")])
    check("a part that comes twice is made once", len(s.got("part")) == n)
    s.news(parts=[part(4, "bad", "throw new Error('no such thing')"), part(5, "typo", "const = 1"), part(6, "good")])
    check("a part that fails is reported, and the next one is made", [(m["name"], m["message"]) for m in s.got("error")][0] == ("bad", "no such thing") and s.got("error")[1]["name"] == "typo" and s.got("part")[-1]["name"] == "good", s.got("error"))
    s.f.evaluate("for (let i = 0; i < 60; i++) ON.onError('stem', new Error('in its animation'), 'tick'); ON.onError('@stage', new Error('render'), 'loop')"); s.pg.wait_for_timeout(60)
    check("one that fails later, in every frame, is reported once; the stage's own trouble goes to the log and not to the brain", len(s.got("error")) == 3 and s.got("error")[-1]["where"] == "tick" and "render" in s.got("log")[-1]["text"], s.got("error", "log"))
    s.news(title="<img src=x onerror=parent.postMessage('x','*')>", parts=[part(7, "<b>x</b>", "throw 1") | {"label": "<i>y</i>"}])
    check("titles and names are text, never HTML", s.f.locator("h1 img, #steps i, #steps b").count() == 0 and "<i>y</i>" in s.f.inner_text("#steps"))
    s.did(); s.news("live", hint="Say pull it apart")
    check("finished: it says so, and the kit may settle", s.f.inner_text("#doing") == "Built" and s.did()[-1] == ["_busy", False, True] and s.f.locator("#hint.on").count() == 1)
    s.news("editing", parts=[part(8, "good", edit=True), dict(op="remove", n=9, name="base", edit=True), dict(op="ack", n=10, text="Done.", told=True, edit=True)])
    did = s.did()
    check("a change replaces a part of the same name, and a removed part leaves the list too", ["remove", "good"] in did and ["remove", "base"] in did and "Base" not in s.f.inner_text("#steps") and s.got("part")[-1].get("removed") and s.got("ack")[-1]["told"] is True, did)
    s.close()

    s = Stage()
    s.news(parts=[part(1, "endless", "await new Promise(() => {})"), part(2, "after")], wait=8000)
    early = s.got("error"); s.pg.wait_for_function("GOT.some((m) => m.ev === 'part')", timeout=8000)
    check("a part that never ends is given up after nine seconds, and the rest goes on", not early and "9 seconds" in s.got("error")[0]["message"] and s.got("part")[0]["name"] == "after", s.got("error"))
    s.close()

    # ---- an explanation
    s = Stage("kind=explain&stage=studio&mute=1")
    s.news(kind="explain", parts=[part(1, "one", narrate="This is first."), part(2, "two", narrate="Then this.")])
    check("an explanation waits for the voice after each step", [m["text"] for m in s.got("beat")] == ["This is first."] and s.f.inner_text("#caption") == "This is first.")
    s.cmd("beatDone", wait=150)
    check("...and goes on when it was said", [m["text"] for m in s.got("beat")] == ["This is first.", "Then this."] and s.f.inner_text("#caption") == "Then this.")
    s.cmd("beatDone", wait=1500)
    check("the last sentence goes away", s.f.locator("#caption.on").count() == 0)
    s.close()

    # ---- a model out of a picture
    s = Stage("kind=bench&stage=studio&mute=1")
    s.news("waiting", kind="bench", hint="Drop a picture")
    check("the empty bench shows no steps and says what to do", not s.sees("#steps") and not s.sees("#facts") and s.f.inner_text("#title") == "The workshop" and s.f.locator("#hint.on").count() == 1)
    s.news("building", kind="plan", sketch=PIC, sketch_v=1, sketch_label="Your plan", parts=[part(1, "house")]); did = s.did()
    check("the picture lies on the bench and the model rises as a hologram", ["_holo", True, {"flash": False}] in did and any(x[0] == "_reference" and x[1].startswith("data:image/jpeg;base64,") for x in did), did)
    s.news("live", kind="plan", sketch_v=1, parts=[part(2, "roof")], wait=2400); did = s.did()
    check("when all parts are in it turns solid, says so, and takes the roof off", ["_holo", False, None] in did and did.index(["_roof", False]) > did.index(["_holo", False, None]) and len(s.got("solid")) == 1, did)
    check("the picture stands beside it", s.sees("#source") and s.f.inner_text("#source") == "Your plan")
    s.news("live", kind="plan", sketch_v=2)
    check("a picture that is withdrawn goes away", not s.sees("#source") and ["_reference", None] in s.did())
    s.close()
    s = Stage("kind=bench&stage=studio&mute=1&lobby=card"); s.news("waiting", kind="bench", hint="Drop a picture")
    check("with the desk's own card on the bench the hint is left out", s.f.locator("#hint.on").count() == 0)
    s.close()

    # ---- what the desk may ask for
    s = Stage(); s.news("live", parts=[part(1, "a")]); s.did()
    ASKS = [("time", {"value": "night"}, ["time", "night", 4.5]), ("time", {"value": "noon", "secs": 0}, ["time", "noon", 0]), ("weather", {"value": "rain"}, ["weather", "rain"]), ("mood", {"value": "sunset"}, ["_mood", "sunset"]),
            ("explode", {}, ["explode", 1]), ("explode", {"value": 0}, ["explode", 0]), ("holo", {"value": True}, ["_holo", True, None]), ("labels", {"value": False}, ["_labels", False]), ("roof", {}, ["_roof", True]),
            ("keepout", {"rect": [1, 2, 3, 4]}, ["_keepout", [1, 2, 3, 4]]), ("flow", {}, ["_flow", True]), ("psound", {"on": False}, ["_sound", False]), ("hgrab", {"hand": 1}, ["_grab", True, 1]), ("hshow", {"label": "Stem"}, ["_show", "Stem"]),
            ("hhome", {}, ["_home"]), ("handsOff", {}, ["_handsOff"]), ("hreset", {}, ["_handReset"]), ("orbit", {"dx": 3, "end": 1}, ["_orbitBy", 3, 0, True]), ("zoomBy", {}, ["_zoomBy", 1]), ("apart", {"rel": .5}, ["_apart", {"begin": False, "rel": .5, "end": False}])]
    ASKS += [(c, {"x": 1}, [k, {"type": "fable-cmd", "cmd": c, "x": 1}]) for c, k in (("look", "_look"), ("view", "_view"), ("fx", "_fx"), ("beautyView", "_beautyView"), ("hand", "_hands"), ("gest", "_gest"), ("hsize", "_size"))]
    wrong = []
    for name, x, want in ASKS:
        s.cmd(name, wait=15, **x); did = s.did()
        if did != [want]:
            wrong.append((name, did, want))
    check(f"every command reaches the kit as it should ({len(ASKS)})", not wrong, wrong)
    s.cmd("voice", value=.5); s.cmd("power", level=.6, tell="x"); s.cmd("hwhat"); s.cmd("hstate", full=1); s.cmd("soundprobe", speed=.5); s.cmd("snapshot", width=300, thumb=True); s.cmd("snapshot", beauty=True, az=0); s.cmd("stl")
    by = {m["ev"]: m for m in s.got()}
    check("voice, power, and what the hands ask are answered", s.f.evaluate("W.env.voiceIn") == .5 and by["hpower"]["level"] == .6 and by["hpower"]["said"] == "x" and by["hwhat"]["label"] == "Stem" and by["hstate"]["full"] is True and by["hsound"]["speed"] == .5, by)
    shots = s.got("shot")
    check("pictures of it come back without their address in front, and say what they are", [(m["image"], m["thumb"], m["beauty"]) for m in shots] == [("SHOT", True, False), ("BEAUTY", False, True)], shots)
    check("print files come back whole", base64.b64decode(by["stl"]["files"][0]["data"]) == b"A" * 70000)
    s.did(); s.cmd("nonsense"); s.cmd("toString"); s.cmd("constructor")
    s.f.evaluate("postMessage({ type: 'fable-cmd', cmd: 'mood', value: 'night' }, '*')"); s.pg.wait_for_timeout(60)
    check("words it does not know, and commands that do not come from the desk, do nothing", s.did() == [])

    # ---- what somebody does on it
    s.pg.evaluate("GOT.length = 0"); s.pg.mouse.click(700, 400); s.pg.mouse.click(710, 400); s.pg.keyboard.press("Escape"); s.pg.wait_for_timeout(60)
    check("the desk hears once that the model was touched, and hears Escape", [m["ev"] for m in s.got()] == ["touch", "escape"], s.got())
    s.f.evaluate("""async () => { const c = document.createElement('canvas'); c.width = 4000; c.height = 1000; const t = new DataTransfer(); t.items.add(new File([await new Promise((r) => c.toBlob(r))], 'a.png', { type: 'image/png' }));
        dispatchEvent(new DragEvent('drop', { dataTransfer: t, cancelable: true })); const u = new DataTransfer(); u.items.add(new File(['x'], 'a.txt', { type: 'text/plain' })); dispatchEvent(new DragEvent('drop', { dataTransfer: u, cancelable: true })); }""")
    s.pg.wait_for_function("GOT.some((m) => m.ev === 'drop')", timeout=10000)
    size = s.pg.evaluate("async () => { const i = new Image(); i.src = 'data:image/jpeg;base64,' + GOT.find((m) => m.ev === 'drop').image; await i.decode(); return [i.width, i.height, GOT.filter((m) => m.ev === 'drop').length]; }")
    check("a dropped picture goes to the desk as a JPEG of 3,200 at most; another kind of file does not", size == [3200, 800, 1], size)
    s.f.click("#hide"); hidden = s.sees("#steps"); s.f.click("#show")
    check("the steps can be hidden and shown", not hidden and s.sees("#steps"))
    s.close()

    # ---- when it cannot work
    s = Stage("kind=studio&no3d=1"); s.pg.wait_for_timeout(100)
    check("a browser without 3D says so, here and to the desk", "3D graphics" in s.f.inner_text("#trouble") and "no WebGL" in s.got("failed")[0]["message"], s.got())
    errors[:] = [e for e in errors if "no WebGL here" not in e]
    s.close()
    s = Stage(); s.news("error", message="No brain is free.")
    check("a build that stopped before its first part says why", s.f.inner_text("#trouble") == "No brain is free." and s.f.inner_text("#doing") == "Stopped")
    s.close()

    s = Stage("kind=plan&stage=studio&mute=1", 390, 844)
    s.news("building", kind="plan", title="A house with a long name to it", brain_label="The big one", stats={"elapsed": 700, "out": 21000}, sketch=PIC, sketch_v=1, sketch_label="Your plan", parts=[part(i, f"part {i}") for i in range(1, 9)], wait=1200)
    boxes = {x: s.f.locator(x).bounding_box() for x in ("header", "#source", "#steps")}
    apart = lambda a, c: a["y"] + a["height"] <= c["y"] or c["y"] + c["height"] <= a["y"] or a["x"] + a["width"] <= c["x"] or c["x"] + c["width"] <= a["x"]      # noqa: E731
    check("on a phone everything is on the screen and nothing lies on anything else", all(a and a["x"] >= 0 and a["x"] + a["width"] <= 390 and a["y"] + a["height"] <= 844 for a in boxes.values())
          and apart(boxes["header"], boxes["#source"]) and apart(boxes["#source"], boxes["#steps"]) and apart(boxes["header"], boxes["#steps"]), boxes)
    s.close()
    check("the page asked for nothing, anywhere", not asked, asked[:5])
    check("no errors on any page", not errors, errors[:5])
    b.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
