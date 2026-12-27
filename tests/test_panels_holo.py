#!/usr/bin/env python3
"""Gesture control on the page (viewer/v8/holo.js, handtracker.js, handshape.js, galaxyhands.js) in a real browser. The galaxy is a small made-up one with a
real camera in front of it, the hands are made of 21 numbers, and the clock is ours: a hand reaches for a note, and what the galaxy is told is compared with
what the hand meant. Also the way from the camera to the hands: two at once, one seen twice, one lost for a moment, a worker that stops answering, a camera
that stays closed. The real finder is not used here. Needs Playwright; skipped otherwise.

    python3 tests/test_panels_holo.py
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

PAGE = """<!doctype html><meta charset="utf-8"><body><div id="g" style="position:absolute;left:30px;top:20px"><canvas width="1380" height="860"></canvas></div><script>
window.S = { did: [], said: [], posts: [], staged: [], sync: 0, stops: 0, workers: 0, room: 0, next: null, tick: 0 };
// ---- the galaxy: five notes on a cross and one behind another, seen through a camera that looks along z
let cam = { x: 0, y: 0, z: 500 }; const controls = { autoRotate: true, target: { x: 0, y: 0, z: 0 } };
const nodes = [[0, 0, 0], [-200, 0, 0], [200, 0, 0], [0, 120, 0], [0, -120, 0], [203, 2, -4]].map(([x, y, z], id) => ({ id, label: 'Note ' + id, dg: 2, x, y, z })); nodes.push({ id: 6, label: 'has no place yet' });
const minus = (a, b) => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z }), dot = (a, b) => a.x * b.x + a.y * b.y + a.z * b.z, cross = (a, b) => ({ x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x }), unit = (a) => { const l = Math.hypot(a.x, a.y, a.z); return { x: a.x / l, y: a.y / l, z: a.z / l }; };
const Graph = { controls: () => controls, cameraPosition(p, t) { if (!p) return { ...cam }; cam = { ...p }; controls.target = t ? { x: t.x, y: t.y, z: t.z } : { x: 0, y: 0, z: 0 }; },
  graph2ScreenCoords(x, y, z) { const f = unit(minus(controls.target, cam)), r = unit(cross(f, { x: 0, y: 1, z: 0 })), u = cross(r, f), d = minus({ x, y, z }, cam), k = 700 / dot(d, f); return { x: 690 + dot(d, r) * k, y: 430 - dot(d, u) * k }; } };
window.__os = { Graph, data: { nodes, links: [{ source: 0, target: nodes[1] }, { source: nodes[2], target: 0 }, { source: 3, target: 4 }] }, homeCam: { pos: { x: 0, y: 0, z: 500 }, tgt: { x: 0, y: 0, z: 0 } },
  onNodeClick: (n, e) => S.did.push((e?.shiftKey ? 'way to ' : 'fly to ') + n.id), lightNodes: (ids) => S.did.push('light ' + ids), clearFocus: () => S.did.push('start again'),
  showNodeCard(n) { S.did.push('card ' + n.id); document.body.append(Object.assign(document.createElement('div'), { id: 'j-nodecard' })); }, hideNodeCard() { const c = document.getElementById('j-nodecard'); if (c) { c.remove(); S.did.push('card away'); } } };
window.__jarvis = { voice: (t) => S.said.push(t) };
window.__holoStage = { active: () => S.room === 1, ingest: (pair, now, bridging) => S.staged.push([pair.map((lm) => lm && lm.sc), bridging]), sync: () => S.sync++, off() {}, note: () => 'x1' };
// ---- the camera, the finder and the clock
let now = 1000, again = null; performance.now = () => now; window.requestAnimationFrame = (f) => { again = f; return 1; };
Object.defineProperties(HTMLMediaElement.prototype, { currentTime: { get: () => ++S.tick }, readyState: { get: () => 4 }, play: { value: async () => {} }, srcObject: { get() { return this.from; }, set(v) { this.from = v; } } });
navigator.mediaDevices.getUserMedia = async (o) => { S.wish = o; if (S.slow) await new Promise((r) => { S.go = r; }); if (S.refuse) throw Object.assign(new Error('no'), { name: S.refuse }); return { getTracks: () => [{ stop: () => S.stops++ }] }; };
window.createImageBitmap = async () => ({ close() {} });
window.Worker = class { constructor() { S.workers++; } terminate() { S.ended = true; }
  postMessage(m) { if (m.type === 'init') setTimeout(() => this.onmessage({ data: S.noWorker ? { type: 'fail', error: 'no' } : { type: 'ready' } })); else if (!S.dead) this.onmessage({ data: { type: 'result', ts: m.ts, det: 9, err: '', ...S.next } }); } };
window.fetch = async (url, o) => { S.posts.push([url, JSON.parse(o.body)]); return {}; };
// ---- hands: with the tip of the stretched finger at a place on the page; a pinch or a fist moves the fingers, not the palm
window.hand = (x, y, pose = 'open', size = .09) => { const tip = __holoG.synthHand(0, 0, 'open', size)[8]; return __holoG.synthHand((.5 - x / innerWidth) / 1.45 + .5 - tip.x, (y / innerHeight - .5) / 1.45 + .5 - tip.y, pose, size); };
window.note = (id) => { const p = Graph.graph2ScreenCoords(nodes[id].x, nodes[id].y, nodes[id].z); return [p.x + 30, p.y + 20]; };
window.at = (id, pose, size) => hand(...note(id), pose, size); window.SKY = [330, 170];
window.play = (n, f) => { for (let i = 0; i < n; i++) { const p = f(i); __holoG.frame(Array.isArray(p) && p.length === 2 ? p : [p, null], now += 33); } };
window.far = () => { const t = controls.target; return Math.round(Math.hypot(cam.x - t.x, cam.y - t.y, cam.z - t.z)); }; window.view = () => [cam, controls.target].map((p) => [p.x, p.y, p.z].map(Math.round).join());
window.fresh = () => { document.getElementById('j-nodecard')?.remove(); play(1, () => null); now += 9000; cam = { x: 0, y: 0, z: 500 }; controls.target = { x: 0, y: 0, z: 0 }; Object.assign(__holoG.galaxy, { focus: null, carded: null, first: null }); S.did = []; };
window.scene = (f) => { fresh(); f(); return S.did; };
window.see = async (found, ms = 33) => { now += ms; S.next = { landmarks: found.map((h) => h.lm || h), handednesses: found.map((h) => [{ score: h.sure ?? .9 }]), worldLandmarks: found.map((h) => (h.lm || h).map((p) => ({ x: p.x * .5, y: p.y * .28, z: 0 }))) }; const f = again; again = null; f?.(); await new Promise((r) => setTimeout(r)); };
window.hear = (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); return r ? r.name : null; };
</script><script type="module" src="/v8/holo.js"></script>"""
PAGEFINDER = "export const FilesetResolver = { forVisionTasks: async () => ({}) }, HandLandmarker = { createFromOptions: async () => { if (window.S.noFinder) throw new Error('no'); window.S.onPage = true; return { detectForVideo: () => window.S.next }; } };"

with sync_playwright() as p:
    b = p.chromium.launch()
    errors = []

    def page(js="", query="", width=1440, height=900):
        pg = b.new_page(viewport={"width": width, "height": height})
        pg.on("pageerror", lambda e: errors.append(str(e)))

        def route(r):
            path = r.request.url.split("localhost", 1)[1].split("?")[0]
            if path == "/":
                return r.fulfill(content_type="text/html", body=PAGE)
            body = PAGEFINDER if path == "/vendor-holo/vision_bundle.mjs" else open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read() if path.startswith("/v8/") else None
            return r.fulfill(status=200 if body else 404, content_type="text/javascript", body=body or "")
        pg.route("**/*", route)
        pg.goto("http://localhost/" + query)
        pg.wait_for_function("window.__holoG")
        return pg, pg.evaluate("async () => { " + js + " }") if js else None

    pg, _ = page()

    def scene(js):
        return pg.evaluate("() => { const did = scene(() => { " + js + " }); return [did, view(), far()]; }")

    # ---- one hand in the galaxy
    out = scene("play(9, () => at(2)); S.ring = __holoG.galaxy.ring?.node.id; play(9, () => hand(...SKY)); S.none = __holoG.galaxy.ring;")
    check("the note under the finger has the ring, wherever the galaxy's canvas is on the page; the empty sky has none", pg.evaluate("[S.ring, S.none]") == [2, None] and not out[0], out)
    out = scene("play(6, () => at(1)); play(4, () => at(1, 'pinch')); play(3, () => at(1));")
    check("a pinch on a note flies there", out[0] == ["fly to 1"], out)
    out = scene("play(6, () => at(1)); play(1, () => at(1, 'pinch')); play(5, () => at(1));")
    check("one picture that looks like a pinch is not one", out[0] == [], out)
    out = scene("play(6, () => at(1)); play(4, () => at(1, 'pinch')); play(3, () => at(1)); play(4, () => at(1, 'pinch')); play(3, () => at(1)); play(70, () => at(1)); for (let k = 0; k < 2; k++) { play(4, () => at(1, 'pinch')); play(3, () => at(1)); }")
    check("twice opens its card, and twice more puts it away", out[0] == ["fly to 1", "card 1", "fly to 1", "card away"], out)
    out = scene("play(6, () => at(1)); for (let k = 0; k < 2; k++) { play(4, () => at(1, 'pinch')); play(3, () => at(1)); } S.did = []; play(70, () => at(3)); for (let k = 0; k < 2; k++) { play(4, () => at(3, 'pinch')); play(3, () => at(3)); }")
    check("twice on another note brings that one's card", out[0][-2:] == ["card away", "card 3"], out)
    out = scene("play(6, () => at(2)); for (let k = 0; k < 2; k++) { play(4, () => at(2, 'pinch')); play(3, () => at(2)); } S.did = []; play(70, () => at(5)); __holoG.galaxy.ring = null; play(3, () => at(5)); for (let k = 0; k < 2; k++) { play(4, () => at(5, 'pinch')); play(3, () => at(5)); }")
    check("...but not on one that lies under the same finger", out[0][-1] == "card away", out)
    out = scene("play(6, () => at(1)); for (let k = 0; k < 2; k++) { play(4, () => at(1, 'pinch')); play(3, () => at(1)); } S.did = []; play(70, () => hand(...SKY)); for (let k = 0; k < 2; k++) { play(4, () => hand(...SKY, 'pinch')); play(3, () => hand(...SKY)); }")
    check("twice in the sky puts the card away too", out[0] == ["card away"], out)
    out = scene("play(6, () => hand(...SKY)); play(3, () => hand(...SKY, 'pinch')); play(12, (i) => hand(SKY[0] + 12 * i, SKY[1], 'pinch')); play(3, () => hand(...SKY));")
    check("a pinch in the sky, moved, turns the galaxy at the same distance, and is no tap", out[0] == [] and out[1][0] != "0,0,500" and out[1][1] == "0,0,0" and out[2] == 500, out)
    out = scene("play(6, () => at(1)); const [x, y] = note(1); play(3, () => at(1, 'pinch')); play(15, (i) => hand(x + 12 * i, y, 'pinch')); play(3, () => hand(...SKY));")
    check("on a note it turns around that note", out[0] == [] and out[1][1] == "-200,0,0", out)
    out = scene("play(6, () => at(2)); play(2, () => at(2, 'fist'));")
    check("an open hand that closes to a fist pulls the note, and is not taken for a pinch", out[0] == ["fly to 2"], out)
    out = scene("play(12, () => at(0, 'point')); S.early = S.did.length; play(20, () => at(0, 'point'));")
    check("pointing for a while lights the note's family; for a moment it does nothing", pg.evaluate("S.early") == 0 and out[0] == ["light 0,1,2"], out)
    out = scene("play(6, () => at(1)); play(4, () => at(1, 'pinch')); play(3, () => at(1)); play(40, () => at(0, 'point'));")
    check("after flying to one note, pointing at another shows the way between them", out[0] == ["fly to 1", "way to 0"], out)
    out = scene("play(12, () => at(0, 'point')); play(60, () => hand(...SKY)); play(12, () => at(0, 'point'));")
    check("...and the time in between does not count as pointing", out[0] == [], out)
    out = scene("play(6, () => hand(...SKY, 'open', .07)); play(1, () => hand(...SKY, 'open', .1));")
    check("the palm pushed at the camera is a step back", out[2] == 610, out)
    out = scene("play(6, () => hand(...SKY, 'open', .07)); play(40, (i) => hand(...SKY, 'open', .07 + i * .001));")
    check("...a hand that only comes closer is not", out[2] == 500, out)
    out = scene("play(7, () => hand(...SKY, 'peace')); S.early = S.did.length; play(12, () => hand(...SKY, 'peace'));")
    check("the peace sign, held, starts again, once", pg.evaluate("S.early") == 0 and out[0] == ["start again"], out)
    out = scene("play(20, (i) => hand(700 + 10 * i, 300, 'fist'));")
    check("a fist takes everything along, the way it moves", out[0] == [] and int(out[1][1].split(",")[0]) < -30 and out[2] == 500, out)
    # ---- two
    out = scene("play(6, () => [hand(600, 400), hand(840, 400)]); play(14, (i) => [hand(600 - 14 * i, 400, 'pinch'), hand(840 + 14 * i, 400, 'pinch')]);")
    check("both hands pinch and move apart: closer, and nothing is tapped", out[0] == [] and out[2] < 480, out)
    out = scene("play(6, () => [hand(600, 400), hand(840, 400)]); play(14, (i) => [hand(600, 400 - 9 * i, 'pinch'), hand(840, 400 + 9 * i, 'pinch')]);")
    check("...round each other: the galaxy turns", out[1][0].split(",")[0] != "0" and out[1][1] == "0,0,0", out)
    out = scene("play(8, () => [hand(400, 400), hand(1000, 400)]); play(7, (i) => [hand(400 + 45 * i, 400), hand(1000 - 45 * i, 400)]);")
    check("a clap starts again", out[0] == ["start again"], out)
    out = scene("play(8, () => [hand(400, 400), hand(1000, 400)]); play(60, (i) => [hand(400 + 5 * i, 400), hand(1000 - 5 * i, 400)]);")
    check("two hands that come together slowly are no clap", out[0] == [], out)
    pg.evaluate("() => { fresh(); play(6, () => at(1)); play(3, () => at(1, 'pinch')); __holoG.paint(); __holoG.galaxy.wave({ x: 500, y: 500 }, performance.now()); __holoG.paint(); }")
    ink = pg.evaluate("[...holoCv.getContext('2d').getImageData(0, 0, holoCv.width, holoCv.height).data].filter((v, i) => i % 4 === 3 && v).length")
    check("the ring, the arrow and the waves are drawn", ink > 500, ink)
    pg.close()

    # ---- from the camera to the hands
    pg, _ = page("await __holoG.enable();")
    check("on: the camera is asked for, the button and the list show it, the galaxy stands still", pg.evaluate("[__holoG.isOn(), S.wish.audio, S.wish.video.width.ideal, holoChip.dataset.state, getComputedStyle(holoLegend).display, __os.Graph.controls().autoRotate, S.said.length]") == [True, False, 1280, "gestures", "block", False, 1])
    out = pg.evaluate("""async () => { const frames = () => __holoG.galaxy.hands.map((h) => h.frames), a = () => hand(500, 400), z = () => hand(900, 400), out = {};
        for (let i = 0; i < 6; i++) await see(i % 2 ? [a(), z()] : [z(), a()]); out.two = frames(); const first = __holoG.galaxy.hands[0].cursor.x; await see([a(), z()]); out.stay = Math.abs(__holoG.galaxy.hands[0].cursor.x - first) < 5;
        await see([a()]); await see([]); out.gap = frames(); await see([a(), z()]); out.back = frames(); for (let i = 0; i < 12; i++) await see([]); out.gone = frames();
        for (let i = 0; i < 4; i++) await see([{ lm: a(), sure: .9 }, { lm: hand(510, 404), sure: .6 }]); out.double = frames(); for (let i = 0; i < 12; i++) await see([]);
        for (let i = 0; i < 4; i++) await see([{ lm: hand(500, 400, 'open', .12), sure: .9 }, { lm: hand(1100, 300, 'open', .05), sure: .7 }]); out.face = frames(); for (let i = 0; i < 12; i++) await see([]);
        await see([{ lm: a(), sure: .3 }]); await see([a().map(() => ({ x: .5, y: .5 }))]); await see([a().map((p) => ({ x: p.x, y: NaN }))]); await see([hand(500, 400, 'open', .015)]); out.none = frames(); return out; }""")
    check("two hands keep their places, in whatever order they are found", out["two"] == [6, 6] and out["stay"], out)
    check("a hand that is lost for two pictures is still there; after a quarter of a second it is gone", out["gap"] == [9, 9] and out["back"] == [10, 10] and out["gone"] == [0, 0], out)
    check("one hand found twice is one hand; something small and doubtful beside a hand is none", out["double"].count(0) == 1 and out["face"].count(0) == 1, out)
    check("neither is a doubtful one, a heap of points, a broken one, or one at the back of the room", out["none"] == [0, 0], out)
    out = pg.evaluate("""async () => { for (let i = 0; i < 5; i++) await see([at(1, 'open')]); for (let i = 0; i < 3; i++) await see([at(1, 'pinch')]); S.did = []; S.room = 1; await see([at(1, 'pinch')]); for (let i = 0; i < 3; i++) await see([at(1)]); await see([]); const staged = S.staged;
        S.room = 0; document.body.classList.add('fable-flat'); const n = S.staged.length; for (let i = 0; i < 9; i++) await see([at(1, 'peace')]); return [staged.length, staged[0][0][0] > 0, staged.at(-1)[1], getComputedStyle(holoCv).visibility, S.did, S.staged.length - n]; }""")
    check("a build in the Workshop gets the hands, with how near they are and which are bridged; the galaxy hears nothing, nor does it behind a page", out[:2] == [5, True] and out[2] == [True, False] and out[3:] == ["hidden", [], 0], out)
    pg.evaluate("async () => { document.body.classList.remove('fable-flat'); await see([at(1)]); }"); pg.wait_for_timeout(1700)
    sent = pg.evaluate("S.posts.at(-1)")
    check("the diary has numbers, and no picture", sent and sent[0] == "/holo/diag" and sent[1]["tracker"]["cam"] == "" and sent[1]["tracker"]["worker"] is True and sent[1]["gates"]["dbl"] == 2000 and len(str(sent)) < 4000, str(sent)[:300])
    out = pg.evaluate("async () => { S.dead = true; await see([at(1)]); await see([at(1)], 3000); await new Promise((r) => setTimeout(r, 50)); for (let i = 0; i < 4; i++) await see([at(1)]); return [S.ended, S.onPage, __holoG.tracker().worker, __holoG.galaxy.hands[0].frames > 2]; }")
    check("a worker that stops answering is replaced by the page itself", out == [True, True, False, True], out)
    out = pg.evaluate("() => { __holoG.disable(); return [__holoG.isOn(), S.stops, holoPip.srcObject, holoChip.dataset.state, getComputedStyle(holoPip).display, __os.Graph.controls().autoRotate, S.said.length]; }")
    check("off: the camera is let go, everything is put away, and the galaxy turns again", out == [False, 1, None, "off", "none", True, 2], out)
    pg.close()
    said = {}
    for name in ("NotAllowedError", "NotFoundError", "NotReadableError", "Other"):
        pg, out = page(f"S.refuse = '{name}'; await __holoG.enable(); return [S.said.at(-1), __holoG.isOn(), holoChip.dataset.state, S.sync];")
        said[name] = out; pg.close()
    check("a camera that stays closed is explained in plain words, and the button is off again", all(o[1:] == [False, "off", 1] for o in said.values()) and len({o[0] for o in said.values()}) == 4, said)
    pg, out = page("S.noWorker = S.noFinder = true; await __holoG.enable(); return [S.said, __holoG.isOn(), S.wish || null];")
    check("without a finder the camera is not even asked for", len(out[0]) == 1 and "tracker" in out[0][0] and out[1:] == [False, None], out)
    pg.close()
    pg, out = page("S.slow = true; const on = __holoG.enable(); await new Promise((r) => setTimeout(r, 50)); __holoG.disable(); S.go(); await on; return [S.stops, __holoG.isOn(), holoPip.srcObject || null, holoChip.dataset.state];")
    check("switched off while the camera still opens: it is let go", out == [1, False, None, "off"], out)
    words = {q: pg.evaluate("(q) => hear(q)", q) for q in ("holo on", "Jarvis, gestures off", "turn on gesture mode", "holo", "holo away", "hands off", "hands on", "what is a hologram", "make a gesture of good will")}
    check("its words, and never the takeover's “hands off”", list(words.values()) == ["holo:on", "holo:off", "holo:on", "holo:on", "holo:off"] + [None] * 4, words)
    pg.close()
    pg, out = page("await __holoG.enable(); await see([hand(200, 300)]); const r = holoPip.getBoundingClientRect(); return [getComputedStyle(holoLegend).display, r.left >= 0 && r.right <= innerWidth, document.documentElement.scrollWidth <= innerWidth];", "", 390, 844)
    check("on a phone the list stays away and the small picture fits", out[:2] == ["none", True], out)
    pg.close()
    check("no errors on any page", not errors, errors[:5])
    b.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
