#!/usr/bin/env python3
"""The main page (viewer/index.html, desk.css, galaxy.js, talk.js and what belongs to them) in a real browser, with a stand-in hub, stand-in 3D libraries and a stand-in
recogniser: what is lit in the galaxy, what is asked and said, the queue, the cards, the ear, the shared screen. tests/test_panels_v81.py runs the same page on the real
server; tests/test_section_an.py asks what a sentence means. Needs Playwright; skipped otherwise.

    python3 tests/test_panels_page.py
"""
import io
import json
import math
import os
import re
import struct
import sys
import wave

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:700]})" if detail and not ok else ""))


try:
    from playwright.sync_api import sync_playwright
except Exception:  # noqa: BLE001
    print("PASS skipped (Playwright not installed here)\n\n1/1 passed")
    sys.exit(0)


def tone(seconds):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i * .2))) for i in range(int(8000 * seconds))))
    return b.getvalue()


# a few stars: 0 is tied to 1 2 3 4 5, 5 to 6, 6 to 7; 8 stands alone. One title is an attack.
TITLES = ["Coffee", "Roasting", "Filters", "Cups", "<img src=x onerror=window.owned=1>", "Garden", "Tomatoes", "Rain", "Owls"]
GRAPH = {"brand": {"name": "SMITH FAMILY", "logo": True}, "groups": {"area": {"c": "#111111", "name": "Areas", "major": True}, "idea": {"c": "#222222", "name": "Ideas", "major": False}, "none": {"c": "#333333", "name": "Empty"}},
         "nodes": [{"label": t, "g": "area" if i < 4 else "idea", "p": ("A long text. " * 30 if i == 0 else "short")} for i, t in enumerate(TITLES)],
         "links": [{"s": 0, "t": t} for t in (1, 2, 3, 4, 5)] + [{"s": 5, "t": 6}, {"s": 6, "t": 7}]}
THREE = """class V { constructor(...a) { this.args = a; } set(...a) { this.v = a; return this; } setAttribute() {} createRadialGradient() {} }
export class Group { constructor() { this.children = []; this.visible = true; } add(...x) { this.children.push(...x); } }
export class Points { constructor(g, m) { this.material = m; } } export class PointsMaterial { constructor(o) { Object.assign(this, o); } }
export { V as BufferGeometry, V as Float32BufferAttribute, V as CanvasTexture }; export class FogExp2 { constructor(c) { this.color = { v: c, set(x) { this.v = x; } }; } }"""
FORCE = """export default () => () => { const kept = {}, scene = { children: [], add(x) { this.children.push(x); } }, forces = {}, controls = { target: { x: 0, y: 0, z: 0 }, on: {}, addEventListener(n, f) { this.on[n] = f; } }; window.camera = [];
  const force = (n) => (forces[n] ||= { strength(v) { this.s = v; return this; }, distance(v) { this.d = v; return this; } });
  const own = { scene: () => scene, controls: () => controls, camera: () => ({ aspect: 1.6, fov: 50 }), renderer: () => ({ domElement: document.createElement('canvas') }), d3Force: (n, f) => (f ? (forces[n] = f, me) : force(n)), zoomToFit(ms, pad, f) { camera.push(['fit', f ? kept.graphData.nodes.filter(f).length : 'all']); return me; },
    cameraPosition(p, to) { if (!p) return { x: 0, y: 0, z: 500 }; camera.push(['to', to && to.id]); return me; }, graphData(d) { if (!d) return kept.graphData; kept.graphData = d; window.fed = (window.fed || 0) + 1; d.nodes.forEach((n, i) => { n.x ??= 40 * i - 100; n.y ??= 10 * i; n.z ??= 5; }); return me; } };
  const me = new Proxy({}, { get: (_, k) => own[k] || ((...a) => (a.length ? (kept[k] = a[0], me) : kept[k])) }); window.kept = kept; window.forces = forces; return me; };"""
SPRITE = "export default class { constructor(text) { this.text = text; this.position = {}; this.material = {}; } }"
EAR = """window.KG = { micOff: false }; window.SpeechRecognition = class { start() { if (this.on) throw new Error('on'); this.on = true; ears.add(this); setTimeout(() => this.onstart?.(), 0); } stop() { if (!this.on) return; this.on = false; ears.delete(this); setTimeout(() => this.onend?.(), 0); } };
window.ears = new Set(); window.hear = (text) => { for (const e of [...ears]) { const r = Object.assign([{ transcript: text, confidence: .9 }], { isFinal: true }); e.onresult({ results: [r], resultIndex: 0 }); if (!e.continuous) e.stop(); } return ears.size; };"""
HUB = """window.H = { posts: [], tts: [], cards: [], tasks: [], proactive: { enabled: false, time: '08:00', due: false }, answers: {}, slow: 0, ttsDown: false, lists: false };
window.wait = (ms) => new Promise((r) => setTimeout(r, ms)); window.txt = (id) => document.getElementById(id).textContent; window.idle = async () => { for (let n = 0; n < 5;) { await wait(40); n = txt('j-state-txt') === 'ONLINE' || (txt('j-state-txt') === 'LISTENING') ? n + 1 : 0; } };
window.say = async (q) => { H.posts.length = H.tts.length = 0; await __jarvisAsk(q); await wait(20); return { posts: H.posts.map((p) => p[0]), last: H.posts.at(-1)?.[1], said: H.tts.join(' '), shown: txt('j-answer') }; };
const J = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { 'Content-Type': 'application/json' } });
window.fetch = async (u, o = {}) => { u = String(u); const b = o.body ? JSON.parse(o.body) : null, p = u.split('?')[0];
  if (o.method !== 'POST') return J({ '/api/brand': { name: 'X' }, '/api/address': { word: new URLSearchParams(location.search).get('word') ?? 'sir' }, '/api/inbox': { cards: H.cards }, '/api/proactive': H.proactive, '/api/todo': { ready: H.lists }, '/api/model': { model: 'claude-fable-5-1-20260901', brain: 'a', default: true, shelf: [{ name: 'a', label: 'A' }, { name: 'b', label: 'B' }] }, '/api/persona': { skin: 'jarvis' }, '/api/voice': { name: 'V', voices: ['x'] }, '/api/pocket': { configured: true, code: '4711' } }[p] || {}, 200);
  if (p === '/tts') { H.tts.push(b.text); if (H.ttsDown) return J({}, 503); await wait(H.ttsMs || 0); return new Response(Uint8Array.from(atob(H.sound || SOUND), (c) => c.charCodeAt(0)), { headers: { 'X-Jarvis-Voice': 'local:Test', 'Content-Type': 'audio/wav' } }); }
  if (p === '/room_lights') { (H.lights ||= []).push(b.event); return J({}); }
  H.posts.push([p, b]); if (H.slow) await wait(H.slow); const a = H.answers[p]; if (a) return J(typeof a === 'function' ? a(b) : a);
  if (p === '/tasks') return J({ tasks: H.tasks }); if (p === '/task') { H.tasks.push({ text: b.text, ts: H.tasks.length + 1, due: b.due }); return J({ tasks: H.tasks }); } if (p === '/task_reminded') { H.tasks.find((t) => t.ts === b.ts).reminded = true; return J({}); }
  if (p === '/inbox_dismiss' || p === '/inbox_ack') { const c = H.cards.find((x) => x.id === b.id); if (p === '/inbox_ack') c.speak = false; else H.cards.splice(H.cards.indexOf(c), 1); return J({ cards: H.cards }); } if (p === '/inbox_add') { H.cards.push({ id: 'n' + H.cards.length, status: 'open', ...b }); return J({ cards: H.cards }); }
  if (p === '/xlate') return J({ text: '«' + b.text + '»' }); return J({ answer: 'Answer to ' + (b.question || p) + '.' }); };"""
OURS = "galaxy galaxy-side desk wording mouth interrupt ear sharing screenwatch cards brains orders phrases when doings talk".split()


def route(r):
    path = r.request.url.split("localhost", 1)[1].split("?")[0]
    js = lambda body: r.fulfill(content_type="text/javascript", body=body)  # noqa: E731
    if path == "/":
        return r.fulfill(content_type="text/html", body=open(os.path.join(SRC, "viewer", "index.html"), encoding="utf-8").read())
    if path == "/desk.css":
        return r.fulfill(content_type="text/css", body=open(os.path.join(SRC, "viewer", "desk.css"), encoding="utf-8").read())
    if path == "/v8/guard.js":
        import base64
        return js(EAR + "const SOUND = " + json.dumps(base64.b64encode(tone(.15)).decode()) + "; window.LONGER = " + json.dumps(base64.b64encode(tone(2.5)).decode()) + ";" + HUB)
    if path == "/v8/graph-data.js":
        return js("const GRAPH = " + json.dumps(GRAPH).replace("</", "<\\/") + ";")
    if path.endswith("three.module.js"):
        return js(THREE)
    if path.endswith("3d-force-graph.mjs"):
        return js(FORCE)
    if path.endswith("three-spritetext.mjs"):
        return js(SPRITE)
    if m := re.match(r"/v8/([\w-]+)\.js$", path):
        return js(open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read() if m[1] in OURS else "")
    return r.fulfill(status=200, content_type="text/javascript", body="")


with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    errors = []

    def page(query=""):
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.route("**/*", route)
        pg.goto("http://localhost/" + query)                          # localhost: the microphone and the screen need a safe address
        pg.wait_for_function("() => window.__os && window.__jarvis && document.getElementById('j-orb').style.display === 'block'")
        return pg

    def greeted(pg):
        pg.wait_for_function("() => H.tts.length")
        pg.evaluate("idle()")

    # ================================================================ the galaxy
    pg = page("?mute=1")
    g = pg.evaluate("""async () => { const o = __os, N = o.data.nodes, lit = () => o.litSet && [...o.litSet].sort((a, b) => a - b).join(), color = (i) => kept.nodeColor(N[i]), named = () => N.filter((n) => kept.nodeThreeObject(n)).map((n) => n.id).join(), out = {}, click = (s) => document.querySelector(s).click(), key = (k) => document.body.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true }));
        out.start = [txt('brandName'), document.title, txt('counts'), [...document.querySelectorAll('#legend .row')].map((r) => r.textContent).join(), [...document.querySelectorAll('#hubs .lbl')].slice(0, 2).map((e) => e.textContent).join(), named(), color(0), color(8)];
        o.onNodeClick(N[0]); out.focus = [lit(), camera.at(-1).join(), color(0), color(8) !== '#222222', document.querySelectorAll('#insp .nrow').length, txt('prevTxt').length < 200, named()];
        click('#insp .prevMore'); out.more = txt('prevTxt').length > 300; click('#insp [data-d="2"]'); out.deep = lit(); click('#insp [data-d="1"]');
        kept.onNodeClick(N[7], { shiftKey: true }); out.path = [lit(), txt('insp').startsWith('Path · 3 hops'), kept.linkColor(o.data.links[4]) === '#34d399', kept.linkColor(o.data.links[0]) !== '#34d399', kept.linkWidth(o.data.links[5]) > 0];
        kept.onNodeClick(N[8], { shiftKey: true }); out.noPath = lit();          // there is no way to that one: it is looked at instead
        kept.onBackgroundClick(); out.clear = lit() === null && !o.focusNode; click('#iso'); out.nothing = [txt('toast').length > 5, o.isolateOn];
        o.onNodeClick(N[5]); key('i'); out.alone = [o.isolateOn, N.filter((n) => kept.nodeVisibility(n)).map((n) => n.id).join(), camera.at(-1).join(), kept.linkVisibility(o.data.links[0])]; key('Escape'); out.back = !o.isolateOn && !lit();
        const s = document.getElementById('search'), type = (t) => { s.value = t; s.dispatchEvent(new Event('input')); }, enter = () => s.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
        type('RO'); out.search = [named(), color(1), color(2) !== '#111111', o.searchTerm]; enter(); out.found = [o.focusNode.id, s.value]; type('zzz'); enter(); out.none = txt('toast'); s.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); out.gone = o.searchTerm === '';
        o.clearFocus(); click('#legend .row'); out.off = N.filter((n) => kept.nodeVisibility(n)).length; click('#legend .row'); out.on = N.filter((n) => kept.nodeVisibility(n)).length;
        click('#modeHeat'); out.heat = [o.colorMode, color(0) !== color(8), /^rgb/.test(color(0))]; click('#modeType'); click('#themes .sw:nth-child(2)'); out.theme = [kept.backgroundColor, getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(), o.Graph.scene().fog.color.v];
        click('#dLabels'); out.unnamed = named(); click('#dLabels'); click('#dFlow'); out.still = kept.linkDirectionalParticles(o.data.links[0]); click('#dFlow'); click('#dRot'); out.turn = o.Graph.controls().autoRotate; click('#dStars'); out.dark = o.Graph.scene().children[0].visible;
        const push = document.getElementById('fRepel'), was = window.fed; push.value = 2; push.dispatchEvent(new Event('input')); await wait(200); out.push = [forces.charge.s, window.fed - was];
        o.showNodeCard(N[4], { clientX: 1430, clientY: 890 }); const c = document.getElementById('j-nodecard').getBoundingClientRect(); out.card = [c.right <= innerWidth && c.bottom <= innerHeight, txt('j-nodecard').includes('<img')]; key('Escape'); out.closed = !document.getElementById('j-nodecard');
        o.onNodeClick(N[4]); out.safe = !window.owned && txt('insp').includes('<img') && !document.querySelector('#insp img') && !kept.nodeLabel(N[4]).includes('<img');
        o.lightNodes([1, 2, 99]); out.some = [lit(), camera.at(-1).join()]; o.lightNodes([3]); out.one = o.focusNode.id;
        const id = o.addNote('Born', 'text', 7, 'idea'); await wait(300); out.born = [id, o.focusNode.id, lit(), Math.hypot(N[id].x - N[7].x, N[id].y - N[7].y) < 40, o.data.links.at(-1).target]; const two = o.addNote('Other', '', null, 'strange'); out.kind = [N[two].g, kept.nodeVisibility(N[two]), o.data.links.at(-1).target];
        return out; }""")
    check("the panel: whose notes, how many, the kinds that have notes, the largest first, names only under the large ones of an important kind",
          g["start"] == ["SMITH FAMILY", "SMITH FAMILY — 3D Brain", "9 notes · 7 connections", "Areas4,Ideas5", "Coffee,Garden", "0", "#111111", "#222222"], g["start"])
    check("a click lights a note and what is tied to it, flies there and shows it at the side; deeper on request; the whole text on request",
          g["focus"] == ["0,1,2,3,4,5", "to,0", "#111111", True, 5, True, "0,1,2,3,4,5"] and g["more"] and g["deep"] == "0,1,2,3,4,5,6", g)
    check("shift-click: the way from one note to another; without one, the other note; a click beside them clears", g["path"] == ["0,5,6,7", True, True, True, True] and g["noPath"] == "8" and g["clear"], g)
    check("only what is lit: by button or key, with a word when nothing is lit", g["nothing"] == [True, False] and g["alone"] == [True, "0,5,6", "fit,3", False] and g["back"], g)
    check("the search lights while typing, flies on Enter, says when there is nothing", g["search"] == ["1,4", "#111111", True, "ro"] and g["found"] == [1, ""] and g["none"] == "No match" and g["gone"], g)
    check("the filter, the two ways to colour, the themes, names, lights, turning and stars", [g["off"], g["on"]] == [5, 9] and g["heat"] == ["heat", True, True] and g["theme"] == ["#0d0d16", "#a78bfa", "#0d0d16"]
          and [g["unnamed"], g["still"], g["turn"], g["dark"]] == ["", 0, False, False], g)
    check("pushing apart makes them move again (the slider did nothing once they had come to rest)", g["push"] == [-260, 1], g["push"])
    check("a note's card stays on the screen; a title is text, nowhere HTML", g["card"] == [True, True] and g["closed"] and g["safe"], g)
    check("several notes at once, one note, and a new star beside its note, lit and looked at; one of an unknown kind is there too",
          g["some"] == ["1,2", "fit,2"] and g["one"] == 3 and g["born"] == [9, 9, "7,9", True, 7] and g["kind"] == ["note", True, 9], g)

    # ================================================================ talking
    pg = page()
    greeted(pg)
    first = pg.evaluate("() => ({ said: H.tts.slice(), lights: H.lights, brain: txt('j-brain-chip') })")
    check("the page says hello, tells the lights when it speaks and when it is quiet, and shows which brain is on", first["said"] == ["Hello, sir."] and first["lights"] == ["speak_start", "speak_end"] and first["brain"] == "◆ fable 5.1", first)
    t = pg.evaluate("""async () => { const out = {}; H.answers['/chat'] = (b) => ({ answer: 'Echo: ' + b.question, model: 'm', default: false }); out.ask = await say('when is it open?');
        H.answers['/chat'] = { answer: 'See https://a.org/x and b.com/y, or http://localhost:4719/z.', nodes: [] }; out.links = await say('tell me about that'); out.anchors = [...document.querySelectorAll('#j-answer a')].map((a) => a.href + a.rel); window.open = (u) => { out.tab = u; return {}; }; out.two = await say('open link two');
        window.open = () => null; out.blocked = await say('open it');
        H.answers['/chat'] = { answer: 'From the notes.', nodes: [6] }; out.note = await say('what about the garden'); out.star = __os.focusNode.id; out.read = await say('read it out loud'); __os.clearFocus(); 
        H.answers['/research'] = { answer: 'Found.', sources: [{ title: 'A book' }] }; out.web = await say('research owls'); H.answers['/chat'] = { error: 'no brain is up' }; out.error = await say('anything there'); out.status = txt('j-status');
        delete H.answers['/chat']; out.quiet = await say("you don't have to read it"); out.written = await say('what is new here'); out.again = await say('read it out loud'); await say('start reading answers out loud'); out.loud = await say('what is new here');
        return out; }""")
    check("a question goes to the brain, marked to be kept; the answer is shown and said", t["ask"]["posts"] == ["/chat"] and t["ask"]["last"]["keep"] is True and t["ask"]["last"]["question"] == "when is it open?" and t["ask"]["last"]["session"] and t["ask"]["said"] == t["ask"]["shown"] == "Echo: when is it open?", t["ask"])
    check("links are links on the screen (never to this machine) and not read out; “open link two” opens it, and a refused tab is said", t["anchors"] == ["https://a.org/xnoopener", "https://b.com/ynoopener"] and "a.org" not in t["links"]["said"] and "on the screen" in t["links"]["said"]
          and t["tab"] == "https://b.com/y" and "wouldn't" in t["blocked"]["said"] and "https://a.org/x" in t["blocked"]["shown"], t)
    check("an answer out of the notes: its star is looked at, and it is read out when somebody wants to hear it", t["star"] == 6 and "From the notes" not in t["note"]["said"] and t["note"]["shown"] == "From the notes." and t["read"]["said"] == "From the notes.", (t["star"], t["note"], t["read"]))
    check("the web: the sources are on the screen, the answer is said", t["web"]["said"].endswith("Found.") and "Sources: A book" in t["web"]["shown"], t["web"])
    check("a brain that is down: the reason is on the screen, not aloud", t["error"]["said"] == "" and t["error"]["shown"] == "no brain is up" and t["status"] == "no brain is up", (t["error"], t["status"]))
    check("“you don't have to read it”: answers are only written, until they are wanted aloud again", t["written"]["said"] == "" and t["written"]["shown"] and t["again"]["said"] == t["written"]["shown"] and t["loud"]["said"], t)

    q = pg.evaluate("""async () => { const out = {}; H.slow = 250; H.posts.length = 0; const run = __jarvisAsk('first one here'); await wait(30); for (const x of ['second one here', 'second one here', 'third one here', 'fourth one here', 'fifth one here']) __jarvisAsk(x); out.line = txt('j-status'); await run; await wait(300);
        for (let i = 0; i < 80 && H.posts.length < 4; i++) await wait(100); await idle(); out.order = H.posts.map((p) => p[1].question).join('|'); H.posts.length = 0; const again = __jarvisAsk('one more here'); await wait(30); __jarvisAsk('and another'); __jarvisAsk('never mind'); await again; await wait(1200); out.cleared = H.posts.map((p) => p[1].question).join('|'); H.slow = 0;
        __jarvisRoutes = [{ name: 'bad', re: { test() { throw new Error('x'); } } }, { name: 'mine', re: /^stage (\\w+)/, handler: (s, m) => { out.route = [s, m[1]]; } }]; await say('stage left'); __kgRoute = async (s) => (s === 'mic off' ? { answer: 'Off.' } : null); out.kg = await say('mic off'); return out; }""")
    check("one at a time: what is asked meanwhile waits, three at most and nothing twice", q["order"] == "first one here|second one here|third one here|fourth one here" and "3 waiting" in q["line"], q)
    check("“never mind” drops what is waiting, not what is being done", q["cleared"] == "one more here", q)
    check("the other parts of the page can take a sentence, and bridge.js before everybody", q["route"] == ["stage left", "left"] and q["kg"]["posts"] == [] and q["kg"]["said"] == "Off.", q)

    c = pg.evaluate("""async () => { const out = {}; H.answers['/agent'] = { answer: 'A draft.', needs_confirm: true, pending_id: 'p1' }; H.answers['/agent_confirm'] = { answer: 'Sent.' }; out.draft = await say('draft an email to Dana'); out.wait = __jarvis.confirmPending(); out.yes = await say('do it'); out.done = __jarvis.confirmPending();
        await say('draft an email to Dana'); out.no = await say('cancel'); out.off = __jarvis.confirmPending(); out.later = await say('do it'); out.call = await say('call the dentist'); out.dial = await say('yes');
        H.tasks.length = 0; out.task = await say('remind me to call Bob in 20 minutes'); out.box = document.getElementById('j-tasks').style.display; out.due = Math.round(H.tasks[0].due - Date.now() / 1000); return out; }""")
    check("a job that needs a yes waits for it, a no ends it, and a later “do it” is only a sentence", c["wait"] and c["yes"]["last"] == {"pending_id": "p1"} and not c["done"] and not c["off"] and c["no"]["posts"] == [] and "/agent_confirm" not in c["later"]["posts"], c)
    check("a call is only made after a yes", c["call"]["posts"] == [] and c["dial"]["posts"] == ["/call"] and c["dial"]["last"]["task"] == "call the dentist", c)
    check("a reminder with a time: on the list, with a card", c["task"]["posts"][:2] == ["/task", "/inbox_add"] and abs(c["due"] - 1200) < 5 and c["box"] == "block", c)

    k = pg.evaluate("""async () => { const out = {}, look = () => [...document.querySelectorAll('#j-inbox .jc')].map((e) => e.innerText.replace(/\\s+/g, ' ')); H.cards = [{ id: 'a', type: 'approve', title: 'Offer', action: 'send <b>it</b>', status: 'open', priority: 'high' }, { id: 'b', type: 'notify', title: 'Call over', body: 'They open at nine.', status: 'open', speak: true }, { id: 'c', title: 'old', status: 'done' }];
        H.tts.length = 0; H.posts.length = 0; H.tasks = [{ text: 'water the plants', ts: 9, due: 1 }]; await __jarvis.attnLook(); await idle(); out.due = [H.tts.join(), H.tasks[0].reminded, H.cards.length]; await __jarvis.attnLook(); out.once = H.cards.length;
        await say('what needs me'); out.cards = look(); out.count = txt('j-inbox-n'); H.answers['/inbox_act'] = (b) => { H.cards.shift(); return { answer: 'Sent it.', cards: H.cards }; }; H.tts.length = 0; document.querySelector('.jc-do').click(); await wait(100); await idle(); out.done = [H.tts.join(), look().length];
        H.tts.length = 0; H.posts.length = 0; H.answers['/briefing'] = { answer: 'Two meetings.' }; H.proactive = { enabled: true, due: true, time: '08:00' }; window.__eyes = { on: true, looking: false }; await __jarvis.attnLook(); out.away = H.posts.some((p) => p[0] === '/briefing'); __eyes.looking = true; await __jarvis.attnLook(); out.here = H.posts.map((p) => p[0]).filter((x) => /brief|ack/.test(x)).join(); H.proactive.due = false; __eyes = null; return out; }""")
    check("a reminder comes once, as a card and aloud", k["due"][0] == "A reminder, sir: water the plants." and k["due"][1] and k["due"][2] == k["once"] == 4, k)
    check("cards: open ones only, what a yes would do is written on them as text, and a yes does it", k["count"] == "3" and "this will be done: send <b>it</b>" in k["cards"][0] and k["done"][0].startswith("Sent it.") and k["done"][1] == 2, k)
    check("the morning briefing waits while nobody looks, and comes with the look", not k["away"] and k["here"] == "/briefing,/proactive_ack", k)

    # ================================================================ the voice
    v = pg.evaluate("""async () => { const out = {}; await idle(); H.tts.length = 0; H.lights = []; const long = Array.from({ length: 30 }, (_, i) => `Sentence number ${i} is here.`).join(' '); await __jarvis.voice(long); out.parts = [H.tts.length, H.tts.join(' ') === long, H.tts.every((t) => t.length <= 460)];
        H.sound = LONGER; H.tts.length = 0; let over = false; const said = __jarvis.voice(long).then(() => { over = true; }); await wait(500); out.speaking = [txt('j-state-txt'), window.__voiceLevel > 0]; out.held = __jarvis.attnHold(true); await wait(700); const lv = window.__voiceLevel; out.heldQuiet = lv === 0 && !over; __jarvis.attnHold(false); await wait(200); out.goes = window.__voiceLevel > 0;
        document.getElementById('j-mic').click(); await said; out.cut = [over, H.tts.length <= 2]; await wait(100); hear('what is this'); await wait(100); H.sound = null; await idle();
        window.__handsActive = true; H.tts.length = 0; await __jarvis.voice('not now'); await __jarvis.voice('\\u2063clicking'); out.hands = H.tts.join(); window.__handsActive = false;
        window.__jarvisLang = 'es-ES'; H.tts.length = 0; await __jarvis.say('This is a line.'); await wait(50); out.spanish = [H.tts.join(), txt('j-answer')]; H.answers['/chat'] = { answer: 'Ya está todo hecho.' }; out.native = (await say('is it done now')).said; window.__jarvisLang = '';
        H.ttsDown = true; const spoken = []; window.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; } }; const ss = { getVoices: () => [], cancel() {}, resume() {}, pause() {}, speak(u) { spoken.push(u.text); setTimeout(() => u.onend(), 30); } }; Object.defineProperty(window, 'speechSynthesis', { value: ss, configurable: true }); await __jarvis.voice('It is 71°F.'); out.browser = spoken.join(); H.ttsDown = false; return out; }""")
    check("a long text is said in portions, all of it, in order", v["parts"][0] > 1 and v["parts"][1] and v["parts"][2], v["parts"])
    m = pg.evaluate("""async () => { await idle(); const long = Array.from({ length: 12 }, (_, i) => `This is sentence number ${i}, and it goes on for a while so that two of them are too much for one piece.`).join(' '), ask = async () => { H.tts.length = 0; await __jarvis.voice(long); await idle(); return [...H.tts]; };
        const usual = await ask(); window.__ttsChunk = 110; const small = await ask(); delete window.__ttsChunk; return { usual: usual[0].length, first: small[0], n: small.length, all: small.join(' ') === long }; }""")
    check("the Mac app asks for small pieces (__ttsChunk): the first one is a single sentence, and nothing is lost", m["usual"] > 300 and m["first"].endswith("one piece.") and m["first"].count("sentence") == 1 and m["n"] == 12 and m["all"], m)
    check("while it speaks the orb says so and the level moves; looking away holds the line, looking back lets it go on", v["speaking"] == ["SPEAKING", True] and v["held"] and v["heldQuiet"] and v["goes"], v)
    check("the microphone button cuts the line, and what was still to come", v["cut"] == [True, True], v)
    check("while the hands are at work only their own lines are said", v["hands"] == "clicking", v)
    check("in another language the page's own lines are translated, the brain's are not", v["spanish"] == ["«This is a line.»", "«This is a line.»"] and v["native"] == "Ya está todo hecho.", v)
    check("without a voice on the server the browser says it, for the ear", v["browser"] == "It is 71 degrees Fahrenheit.", v)
    g = pg.evaluate("""async () => { H.ttsDown = true; const got = [], was = window.__faces, wasSS = window.speechSynthesis; window.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; } };
        const V = (name, lang) => ({ name, lang, localService: true }), mac = [V('Samantha', 'en-US'), V('Alex', 'en-US'), V('Daniel', 'en-GB'), V('Kate', 'en-GB'), V('Mónica', 'es-ES'), V('Jorge', 'es-ES')];
        const say = async (voices, voice, lang) => { let u0; Object.defineProperty(window, 'speechSynthesis', { value: { getVoices: () => voices, cancel() {}, resume() {}, pause() {}, speak(u) { u0 = u; setTimeout(() => u.onend(), 10); } }, configurable: true });
          window.__faces = { ...was, current: () => ({ voice }) }; window.__jarvisLang = lang || ''; await __jarvis.voice('Hello there.', { native: true }); await idle(); return [u0.voice && u0.voice.name, u0.pitch > 1]; };
        got.push(await say(mac, 'woman'), await say(mac, 'man'), await say(mac, null), await say(mac.filter((v) => v.name !== 'Kate'), 'woman'), await say(mac, 'woman', 'es-ES'), await say(mac, 'man', 'es-ES'),
          await say([V('Google UK English Male', 'en-GB'), V('Google UK English Female', 'en-GB')], 'woman'), await say([V('Voice 1', 'en-GB')], 'woman'), await say([V('Voice 1', 'en-GB')], 'man'));
        window.__faces = was; window.__jarvisLang = ''; H.ttsDown = false; return got; }""")
    check("the browser's own voice goes with the face too: a woman's for a woman, in the right language, and a higher one where no name is known (2.4.2)",
          g == [["Kate", False], ["Daniel", False], ["Daniel", False], ["Samantha", False], ["Mónica", False], ["Jorge", False], ["Google UK English Female", False], ["Voice 1", True], ["Voice 1", False]], g)

    # ================================================================ the ear
    pg = page()
    greeted(pg)
    e = pg.evaluate("""async () => { const out = {}, asked = () => H.posts.filter((p) => p[0] === '/chat').map((p) => p[1].question).join('|'), it = async (text) => { H.posts.length = H.tts.length = 0; hear(text); await wait(150); await idle(); return asked(); };
        document.getElementById('j-wake').click(); await wait(3200); await idle(); out.on = [__jarvis.hearing(), H.tts.at(-1), txt('j-status')]; out.nobody = await it('what a lovely morning it is'); out.first = [await it('jarvis when does it close'), await it('and on Monday then')]; await say('relaxed mode'); H.tts.length = 0; window.__jarvis.listen(); out.name = await it('Jarvis, when does it open?'); out.follow = await it('and on Sunday then'); out.now = txt('j-status');
        await say('strict mode'); out.strict = await it('is it open today'); out.strictName = await it('hey jarvis is it open today'); await say('relaxed mode'); out.goodbye = await it("that's all"); out.after = [txt('j-status'), await it('one more thing then')];
        H.tts.length = 0; hear('Jarvis'); await wait(200); await idle(); out.call = H.tts.join(); out.answer = await it('tell me about owls');
        H.answers['/chat'] = { answer: 'The kettle is on the stove and the tea is in the cupboard.' }; await say('tell me about the tea'); out.echo = await it('kettle is on the stove and the tea is in the'); delete H.answers['/chat'];
        H.sound = LONGER; const talk = __jarvis.voice('The long line about ships and harbours goes on.'); await wait(500); H.posts.length = 0; hear('the long line about ships'); await wait(60); out.own = txt('j-state-txt'); hear('what time is it'); await wait(60); out.other = [txt('j-state-txt'), asked()]; hear('stop'); await talk; out.stop = [txt('j-state-txt') !== 'SPEAKING', asked()]; H.sound = null;
        out.busy = await (async () => { H.slow = 300; H.posts.length = 0; const r = __jarvisAsk('a slow question'); await wait(50); hear('Jarvis, something else entirely'); await r; H.slow = 0; await wait(900); await idle(); return asked(); })();
        document.getElementById('j-live').click(); await wait(200); await idle(); out.live = [document.getElementById('j-live').dataset.on, await it('so what is new'), await it('and what else is there')]; await wait(50); out.end = await it("that's all"); out.liveOff = document.getElementById('j-live').dataset.on;
        window.__reflexHear = (t) => { out.reflex = t; return true; }; out.taken = await it('Jarvis, taken by the reflex'); window.__reflexHear = null; window.__reflexIsFilming = () => true; window.__reflexFilming = (t) => { out.film = t; }; await it('said to the camera'); 
        document.getElementById('j-wake').click(); await wait(80); out.off = [__jarvis.hearing(), ears.size, txt('j-status')]; H.posts.length = 0; document.getElementById('j-mic').click(); await wait(60); out.mic = [ears.size, document.getElementById('j-mic').dataset.on]; hear('a single question'); await wait(200); await idle(); out.single = [asked(), ears.size, document.getElementById('j-mic').dataset.on]; return out; }""")
    check("hands-free: a sentence without the name is nobody's, one with it is asked, and in the relaxed mode the next one needs no name", e["on"] == [True, "Listening mode activated, sir.", '● say "Jarvis…"'] and e["nobody"] == "" and e["name"] == "when does it open?" and e["follow"] == "and on Sunday then" and "listening" in e["now"], e)
    check("it starts strict: with the name only, also right after an answer (2.5.2)", e["first"] == ["when does it close", ""], e)
    check("strict: never without the name; “that's all” ends the conversation", e["strict"] == "" and e["strictName"] == "is it open today" and e["goodbye"] == "" and e["after"] == ['● say "Jarvis…"', ""], e)
    check("the name alone gets an answer, and then it listens", e["call"] == "Yes, sir?" and e["answer"] == "tell me about owls", e)
    check("it doesn't answer its own voice, just after a line or during it; “stop” stops it and asks nothing", e["echo"] == "" and e["own"] == "SPEAKING" and e["other"] == ["SPEAKING", ""] and e["stop"] == [True, ""], e)
    check("what is heard while it works is left alone", e["busy"] == "a slow question", e)
    check("a conversation without names, until “that's all”", e["live"] == ["1", "so what is new", "and what else is there"] and e["end"] == "" and e["liveOff"] == "", e)
    check("the reflex can take a sentence, and sees the ones without a name while filming", e["reflex"] == "Jarvis, taken by the reflex" and e["taken"] == "" and e["film"] == "said to the camera", e)
    check("switched off, no microphone is open; the button hears one question and closes again", e["off"] == [False, 0, ""] and e["mic"] == [1, "1"] and e["single"] == ["a single question", 0, ""], e)
    pg.evaluate("""() => { document.getElementById('j-wake').click(); for (const x of ears) { x.onerror({ error: 'not-allowed' }); } }"""); pg.wait_for_timeout(200)
    blocked = pg.evaluate("[__jarvis.hearing(), txt('j-status')]")
    pg.click("#j-status"); pg.wait_for_timeout(300); testing = pg.inner_text("#j-status")
    check("a blocked microphone: hands-free goes off, the line says why, and a click tests it", blocked[0] is False and "blocked" in blocked[1] and "testing" in testing, (blocked, testing))

    # ================================================================ the shared screen, the pills, the orb's place, the form of address
    pg = page()
    greeted(pg)
    pg.evaluate("""() => { const c = document.createElement('canvas'), g = c.getContext('2d'); c.width = 1600; c.height = 900; setInterval(() => { for (let i = 0; i < 400; i++) { g.fillStyle = `hsl(${360 * Math.random()} 80% 50%)`; g.fillRect(1600 * Math.random(), 900 * Math.random(), 60, 40); } }, 100); navigator.mediaDevices.getDisplayMedia = async () => { if (window.deny) throw new Error('no'); window.shared = c.captureStream(10); return shared; }; }""")
    s = pg.evaluate("""async () => { await idle(); const out = {}, b = document.getElementById('j-screen'); out.blind = await say("what's on my screen"); window.deny = true; b.click(); await wait(200); await idle(); out.denied = b.dataset.on; window.deny = false; b.click(); await wait(3200); await idle(); out.on = b.dataset.on;
        H.answers['/see'] = { answer: 'A table.' }; out.see = await say("what's on my screen"); out.size = out.see.last.image.length > 3000; out.ask = await say('what do you think of this'); out.with = !!out.ask.last.image; delete out.see.last; delete out.ask.last; b.click(); await wait(100); await idle(); out.off = [b.dataset.on, shared.active]; out.plain = 'image' in (await say('what do you think of this')).last;
        window.__eyesG = { WATCH: { on: true, video: Object.assign(document.createElement('video'), { muted: true, srcObject: (deny = false, await navigator.mediaDevices.getDisplayMedia()) }) } }; await __eyesG.WATCH.video.play(); await wait(200); out.watched = !!(await say('and what of this one')).last.image; return out; }""")
    check("the screen: only by the button; then a question about it, and every other one, comes with a picture; after that no more", s["blind"]["posts"] == [] and not s["denied"] and s["on"] == "1" and s["see"]["posts"] == ["/see"] and s["see"]["said"] == "A table." and s["size"] and s["with"] and s["off"] == ["", False] and not s["plain"], s)
    check("a screen that is being watched does as well", s["watched"], s)
    m = pg.evaluate("""async () => { const out = {}, chip = document.getElementById('j-brain-chip'), orb = document.getElementById('j-orb'); await idle(); H.answers['/model'] = (b) => ({ model: 'vendor/model-' + b.model, default: false, answer: 'Changed.' }); chip.click(); await wait(80); out.menu = [...document.querySelectorAll('#j-brain-menu button')].map((x) => x.textContent); document.querySelectorAll('#j-brain-menu button')[1].click(); await wait(150); await idle(); out.now = chip.textContent; out.closed = !document.getElementById('j-brain-menu'); chip.click(); await wait(60); document.body.click(); await wait(20); out.beside = !document.getElementById('j-brain-menu');
        H.answers['/persona'] = (b) => (b.skin === 'butler' ? { error: 'Not that one.' } : { skin: 'pirate', label: 'Pirate', answer: 'Arr.' }); await say('pirate mode'); out.mask = txt('j-skin-chip'); out.not = (await say('butler mode')).said;
        const at = (t, x, y) => orb.dispatchEvent(new PointerEvent(t, { clientX: x, clientY: y, pointerId: 1, bubbles: true })); window.__fx = { wake() { out.hello = true; } }; at('pointerdown', 1300, 400); at('pointerup', 1300, 400); at('pointerdown', 1300, 400); at('pointermove', 1100, 450); at('pointerup', 1100, 450); out.moved = localStorage.getItem('jarvis-orb-pos'); at('pointerdown', 1100, 400); at('pointermove', -900, 400); at('pointerup', -900, 400); out.inside = orb.getBoundingClientRect().left >= 0; orb.dispatchEvent(new MouseEvent('dblclick')); out.home = localStorage.getItem('jarvis-orb-pos'); return out; }""")
    check("the brain pill: the shelf with the one in use marked, a pick changes it, a click beside it closes it", m["menu"] == ["● A  (a)", "○ B  (b)"] and m["now"] == "◆ model b ⚡" and m["closed"] and m["beside"], m)
    check("a character is shown beside the brain; a refusal is said", m["mask"] == "🎭 Pirate" and m["not"] == "Not that one.", m)
    check("the orb: a click is a hello, it stays where it is put, never off the page, and a double click brings it home", m["hello"] and json.loads(m["moved"]) == {"x": -200, "y": 50} and m["inside"] and m["home"] is None, m)
    pg = page("?word=")
    greeted(pg)
    w = pg.evaluate("async () => ({ hello: H.tts[0], line: (await say('go to zebra')).said })")
    check("somebody without a title hears none", w["hello"] == "Hello." and "sir" not in w["line"], w)
    check("no script errors anywhere", not errors, errors[:5])
    b.close()
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
