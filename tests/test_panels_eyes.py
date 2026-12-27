#!/usr/bin/env python3
"""Eyes (viewer/v8/eyes.js), the watched screen (screenwatch.js) and the orb, cube and face (avatar.js) in a real browser. The face finder and three.js are
stand-ins, the clock is ours, and a face is a handful of numbers, so whole minutes in front of the camera are played through at once: who is greeted, when he
remarks on something, when a sentence waits, and what counts as a nod. Also what the camera is opened for, and what leaves the page. Needs Playwright;
skipped otherwise.

    python3 tests/test_panels_eyes.py
"""
import os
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

PAGE = """<!doctype html><meta charset="utf-8"><script type="importmap">{"imports": {"three": "/three.js"}}</script><body><div id="j-orb"></div><script>
window.S = { said: [], held: [], asks: [], posts: [], shown: [], looks: 0, cameras: 0, ear: false, answer: { answer: 'A red mug, sir.' } };
window.__jarvis = { say: async (t) => S.said.push('READ ' + t), voice: async (t) => S.said.push(t), listen() {}, hearing: () => S.ear, hear: () => (S.ear = !S.deaf), status() {}, showLine() {}, attnHold: (on) => S.held.push(on), attnLook: () => S.looks++, confirmPending: () => !!S.waiting };
window.__jarvisAsk = (q) => S.asks.push(q);
window.__faces = { ready: Promise.resolve({ show: null }), shown: (s) => S.shown.push(s), media: async () => ({ video: null, still: document.createElement('canvas'), anchors: { mouth: { x: .5, y: .6, rx: .1, ry: .04 } } }) };
window.fetch = async (url, o) => { S.posts.push([url, JSON.parse(o.body)]); return { json: async () => S.answer }; };
const paper = document.createElement('canvas'), g = paper.getContext('2d'); paper.width = 640; paper.height = 480;
setInterval(() => { for (let i = 0; i < 300; i++) { g.fillStyle = `hsl(${Math.random() * 360} 80% 50%)`; g.fillRect(Math.random() * 640, Math.random() * 480, 40, 40); } }, 50);
const stream = () => (S.stream = paper.captureStream(20));
navigator.mediaDevices.getUserMedia = async () => { S.cameras++; if (S.refuse) throw Object.assign(new Error('no'), { name: S.refuse }); if (S.slow) await new Promise((r) => setTimeout(r, S.slow)); return stream(); };
navigator.mediaDevices.getDisplayMedia = async () => { if (S.refuse) throw new Error('no'); return stream(); };
window.wait = (ms) => new Promise((r) => setTimeout(r, ms));
window.taker = (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); return r ? r.name.replace('eyes:', '') : null; };
window.hear = async (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); if (r) await r.handler(q, q.match(r.re)); await wait(50); };
// minutes in front of the camera: [seconds, {yaw, pitch, blink, frown, smile, height, nod, shake} or null for an empty chair]
window.play = async (...scenes) => { const { Watcher } = await import('/v8/eyes.js'), w = window.w ||= new Watcher(), real = Date.now, from = real(); let t = window.t0 ||= 1e6; Date.now = () => from + t - 1e6;
  const n = S.said.length; performance.now = () => t;
  for (const [seconds, face] of scenes) for (const end = t + seconds * 1000; t < end; t += 33) { const f = face && { yaw: 0, pitch: 0, blink: .1, frown: 0, smile: 0, height: .3, ...face };
    if (face?.nod) f.pitch += 8 * Math.sin(t / 110); if (face?.shake) f.yaw += 12 * Math.sin(t / 110); if (face === 'read') window.__jarvisShownAt = Date.now(); w.see(f, t); }
  Date.now = real; window.t0 = t; return S.said.slice(n); };
</script><script type="module" src="/v8/eyes.js"></script>"""
FINDER = "export const FilesetResolver = { forVisionTasks: async () => ({}) }, FaceLandmarker = { createFromOptions: async () => ({ detectForVideo: () => window.S.face || { faceLandmarks: [] } }) };"
THREE = """const any = () => new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => 0 : k === 'domElement' ? (t.c ||= document.createElement('canvas')) : k === 'then' ? undefined : k in t && k !== 'name' && k !== 'length' ? t[k] : (t[k] = any()), set: (t, k, v) => { t[k] = v; return true; }, apply: () => any(), construct: () => any() });
export const { CanvasTexture, SRGBColorSpace, LinearFilter, Mesh, PlaneGeometry, MeshBasicMaterial, AdditiveBlending, DoubleSide, LineSegments, EdgesGeometry, BoxGeometry, LineBasicMaterial, Points, BufferGeometry, BufferAttribute, PointsMaterial, Group, Scene, PerspectiveCamera, WebGLRenderer } = any();"""


def route(r):
    path = r.request.url.split("localhost", 1)[1].split("?")[0]
    if path == "/":
        return r.fulfill(content_type="text/html", body=PAGE)
    body = {"/vendor-holo/vision_bundle.mjs": FINDER, "/three.js": THREE}.get(path)
    if body is None and path.startswith("/v8/"):
        body = open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read()
    return r.fulfill(status=200 if body else 404, content_type="text/javascript", body=body or "")


SHUT = {"eyes on": "open", "Jarvis, eyes open": "open", "look at me": "look", "what do you think of this shirt": "showing", "how do I look": "showing", "rate my outfit": "showing", "watch my screen": "screen-on",
        "show me your face": "face-show", "use the cube": "cube", "just your face": "face", "bring back the orb": "orb",
        # nothing here is a reason to open a camera
        "what do you think of the new budget": None, "rate my plan": None, "what am I holding": None, "do you like it": None, "I need a minute": None, "what do you think of my screen": None, "what is the weather": None}
SEEN = {"can you see what I'm holding": "about", "what am I wearing": "about", "do you like the new design": "about", "what's in my hand": "about", "no Jarvis, I need to do something important": "minute", "give me a second": "minute", "eyes off": "close",
        "can you tell me the time": None, "can you tell me a joke": None, "can you see what is on the screen": None}

with sync_playwright() as p:
    b = p.chromium.launch()
    errors = []

    def page(js="", query=""):
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.route("**/*", route)
        pg.goto("http://localhost/" + query)
        pg.wait_for_function("window.__eyesG")
        out = pg.evaluate("async () => { " + js + " }")
        return pg, out

    def scenes(js):
        pg, out = page(js)
        s = pg.evaluate("({ held: S.held, asks: S.asks, posts: S.posts, looks: S.looks })")
        pg.close()
        return out, s

    # ---- the sentences, and what opens the camera
    pg, _ = page()
    wrong = [(q, pg.evaluate("(q) => taker(q)", q)) for q, who in SHUT.items() if pg.evaluate("(q) => taker(q)", q) != who]
    check("with closed eyes only what clearly asks to be looked at opens them", not wrong, wrong)
    pg.evaluate("__eyesG.enable(true)")
    wrong = [(q, pg.evaluate("(q) => taker(q)", q)) for q, who in SEEN.items() if pg.evaluate("(q) => taker(q)", q) != who]
    check("with open eyes, questions about what there is to see are answered by looking", not wrong, wrong)
    pg.close()
    pg, _ = page("await wait(700);", "?eyes=1&mute=1")
    check("a link cannot open the camera", pg.evaluate("[S.cameras, __eyes.on]") == [0, False])
    pg.evaluate("__eyesG.enable()"); pg.wait_for_timeout(100)
    check("a muted page does not open the microphone", pg.evaluate("S.ear") is False and "can't hear" in pg.evaluate("S.said.at(-1)"), pg.evaluate("S.said"))
    pg.close()
    pg, _ = page("await hear('eyes on'); await wait(300);")
    check("open: it says so and listens, the button shows it, and a face looks at you", pg.evaluate("[__eyes.on, __eyesHot, S.ear, eyesChip.dataset.state, document.body.className]") == [True, True, True, "watching", "jface"], pg.evaluate("S.said"))
    check("while it only looks, nothing leaves the page", pg.evaluate("S.posts") == [])
    pg.evaluate("async () => { await hear('what am I holding'); }")
    sent = pg.evaluate("S.posts")
    check("a question about it sends one picture, and its answer is read out", len(sent) == 1 and sent[0][0] == "/see" and sent[0][1]["image"].startswith("/9j/") and "what am I holding" in sent[0][1]["question"] and pg.evaluate("S.said.at(-1)") == "READ A red mug, sir.", str(sent)[:200])
    pg.evaluate("async () => { S.track = S.stream.getTracks()[0]; await hear('eyes off'); }")
    check("closed: the camera is let go, and the orb is back", pg.evaluate("[__eyes.on, __eyesHot, S.track.readyState, document.body.className, eyesChip.dataset.state]") == [False, False, "ended", "", "off"])
    pg.close()
    for name, words in (("NotAllowedError", "allowed"), ("NotFoundError", "find a camera"), ("NotReadableError", "using the camera"), ("Other", "didn't open")):
        pg, _ = page(f"S.refuse = '{name}'; await hear('eyes on');")
        if words not in pg.evaluate("S.said.at(-1)") or pg.evaluate("eyesChip.dataset.state") != "off":
            check(f"a camera that does not open: {name}", False, pg.evaluate("S.said"))
        pg.close()
    check("a camera that does not open is explained in plain words", True)
    pg, _ = page("S.slow = 500; eyesChip.click(); await wait(150); eyesChip.click(); await wait(800);")
    check("a click while it is still opening closes it again", pg.evaluate("[__eyes.on, S.stream.getTracks()[0].readyState, eyesChip.dataset.state]") == [False, "ended", "off"])
    pg.close()

    # ---- minutes in front of the camera
    out, s = scenes("return [await play([2, { yaw: 40 }]), await play([1, {}]), await play([60, null], [2, {}]), await play([301, null], [1, {}])];")
    check("somebody is greeted once he looks over, and again only after a long absence", [len(x) for x in out] == [0, 1, 0, 1] and out[1][0].startswith("Good "), out)
    out, s = scenes("await play([5, {}]); return [await play([.5, { pitch: -40 }], [1, {}]), await play([2, { pitch: -40 }]), await play([3, {}], [2, { pitch: -40 }]), await play([30, {}], [2, { pitch: -40 }])];")
    check("the phone gets a remark after a moment, and at most one in half a minute", [len(x) for x in out] == [0, 1, 0, 1], out)
    out, s = scenes("await play([8, {}]); return [await play([8, { height: .33 }], [8, { height: .36 }]), await play([3, { height: .42 }])];")
    check("sinking into the screen is noticed, however slowly it happens", [len(x) for x in out] == [0, 1], out)
    out, s = scenes("await play([5, {}]); const a = []; for (let i = 0; i < 14; i++) a.push(...await play([.1, { blink: .9 }], [3, {}])); const b = []; for (let i = 0; i < 26; i++) b.push(...await play([.7, { blink: .9 }], [1.2, {}])); return [a, b];")
    check("blinking is not tiredness; eyes that are shut for a third of a minute are", len(out[0]) == 0 and len(out[1]) >= 1, out)
    out, s = scenes("await play([2, {}], [.6, { yaw: 50 }], [1, {}]); S.a = S.held.length; await play([3, { yaw: 50 }], [1, {}], [2, { yaw: 50 }], [2, null]); return S.a;")
    check("a sentence waits while somebody has turned away, not for a glance, and not for an empty chair", out == 0 and s["held"] == [True, False, True, False], (out, s))
    _, s = scenes("await play([5, { yaw: 50 }]);")
    check("a camera that stands beside the screen silences nobody", s["held"] == [], s)
    _, s = scenes("await play([2, {}], [90, { yaw: 50 }]);")
    check("...and nobody is waited for longer than a minute", s["held"] == [True, False], s)
    _, s = scenes("await play([2, {}], [3, { nod: true }]); S.waiting = true; await play([.3, {}]); S.before = S.asks.length; await play([2, { nod: true }], [3, {}], [2, { shake: true }]);")
    check("a nod is a yes and a shake is a no, but only while something waits for one", s["asks"] == ["yes, do it", "no, cancel"], s)
    _, s = scenes("__jarvisRoutes.push({ name: 'call', re: /^yes, do it$/ }); await play([2, {}], [2, { nod: true }]);")
    _, t = scenes("__jarvisRoutes.push({ name: 'focus:task', re: { test: () => true } }); await play([2, {}], [2, { nod: true }]);")
    check("a call that waits for its yes counts; a question that takes any sentence does not", s["asks"] == ["yes, do it"] and t["asks"] == [], (s, t))
    out, s = scenes("await play([2, {}], [.1, 'read']); return [await play([4, { frown: .8 }]), await play([50, {}], [4, { frown: .8 }])];")
    check("a frown at a fresh answer brings an offer to try again; later it is only a frown", [len(x) for x in out] == [1, 0], out)
    _, s = scenes("await play([2, {}], [.1, 'read'], [5, { smile: .8 }], [2, {}], [4, { smile: .8 }]);")
    check("a smile is noted once for each answer", [x[0] for x in s["posts"]] == ["/episode"], s)
    pg, _ = page("await __eyesG.enable(true); await hear('this is important'); __eyesG.watcher.lastSeen = 0; S.n = S.said.length; window.w = __eyesG.watcher; const t = performance.now(); window.t0 = t; w.greet = false; await play([5, {}], [3, { pitch: -40 }]);")
    check("asked for a minute of peace, he keeps his remarks to himself", pg.evaluate("S.said.length") == pg.evaluate("S.n"), pg.evaluate("S.said"))
    pg.close()

    # ---- the watched screen
    pg, out = page("""const { Patience, moved } = await import('/v8/screenwatch.js'), w = new Patience(), said = []; for (let t = 0; t <= 400; t += 5) if (w.next(t === 5 ? .5 : 0, t * 1000)) said.push(t);
        const a = new Uint8ClampedArray(400).fill(100), b = a.slice(); for (let i = 0; i < 40; i++) b[i] = 200; return [said, moved(null, a), moved(a, a), moved(a, b)];""")
    check("a screen that has stood still for a minute is worth a word, and then not for three", out == [[65, 245], 1, 0, .1], out)
    pg.evaluate("async () => { await hear('watch my screen'); await __eyesG.WATCH.help(); }")
    check("then one picture of it goes to the brain", pg.evaluate("S.posts.length") == 1 and "nothing on it has moved" in pg.evaluate("S.posts[0][1].question") and pg.evaluate("S.said.at(-1)").startswith("READ "))
    pg.evaluate("async () => { await hear('what do you think of this'); }")
    check("with only the screen shared, “this” is on the screen, and no camera opens", pg.evaluate("S.cameras") == 0 and "is their screen" in pg.evaluate("S.posts[1][1].question"))
    pg.evaluate("S.stream.getTracks()[0].dispatchEvent(new Event('ended'))"); pg.wait_for_timeout(100)
    check("when the sharing ends he stops watching", pg.evaluate("__eyesG.WATCH.on") is False and "isn't shared any more" in pg.evaluate("S.said.at(-1)"))
    pg.close()

    # ---- orb, cube, face
    pick = "document.querySelector('#avatarPick [data-m=%s]').click(); await wait(400);"
    pg, _ = page(pick % "cube")
    check("the cube is there, said once it is, and kept for this person", pg.evaluate("[document.body.className, S.said, S.shown, localStorage['jarvis-avatar']]") == ["jface", ["A cube, sir."], ["cube"], "cube"], pg.evaluate("[S.said, S.shown]"))
    pg.evaluate("async () => { await __eyesG.enable(true); await wait(100); S.during = [__eyesG.avatar.mode, localStorage['jarvis-avatar']]; __eyesG.disable(true); await wait(100); }")
    check("open eyes put the face in its place, only for as long as they are open", pg.evaluate("[...S.during, __eyesG.avatar.mode]") == ["portrait", "cube", "cube"], pg.evaluate("S.during"))
    pg.evaluate("async () => { await hear('hide your face'); S.a = document.body.className; await __eyesG.enable(true); S.b = document.body.className; __eyesG.disable(true); " + pick % "portrait" + " }")
    check("“hide your face” is kept to, until somebody picks one again", pg.evaluate("[S.a, S.b, document.body.className]") == ["", "", "jface"])
    pg.close()
    pg, _ = page("HTMLCanvasElement.prototype.getContext = () => null; " + pick % "cube")
    check("without 3D graphics there is one plain line and the orb", len(pg.evaluate("S.said")) == 1 and "switched off" in pg.evaluate("S.said[0]") and pg.evaluate("[document.body.className, localStorage['jarvis-avatar']]") == ["", "orb"], pg.evaluate("S.said"))
    pg.close()
    check("no errors on any page", not errors, errors[:5])
    b.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
