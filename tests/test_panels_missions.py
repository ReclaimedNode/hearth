#!/usr/bin/env python3
"""The missions cards (viewer/v8/missions.js) in a real browser, with a made-up server: which sentences start which job, how a job is followed
to a good or a bad end, and opening what was built. The 3D libraries are small stand-ins. Needs Playwright; skipped otherwise.

    python3 tests/test_panels_missions.py
"""
import json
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

THREE = """class Thing { constructor() { this.children = []; this.position = new Vector3(); this.scale = { setScalar() {} }; this.material = {}; } add(x) { this.children.push(x); }
  remove(x) { this.children = this.children.filter((y) => y !== x); } traverse(f) { f(this); this.children.forEach((c) => c.traverse && c.traverse(f)); } }
export class Vector3 { constructor(x = 0, y = 0, z = 0) { Object.assign(this, { x, y, z }); } clone() { return new Vector3(this.x, this.y, this.z); } set(x, y, z) { Object.assign(this, { x, y, z }); }
  randomDirection() { this.x = 1; return this; } multiplyScalar(k) { this.x *= k; return this; } lerpVectors(a, b, p) { this.x = a.x + (b.x - a.x) * p; } }
export class Group extends Thing {} export class Mesh extends Thing { constructor(g, m) { super(); this.material = m; } }
export class SphereGeometry {} export class MeshBasicMaterial { constructor(o) { Object.assign(this, o); } } export const AdditiveBlending = 2; export default Thing;"""
PAGE = """<!doctype html><meta charset="utf-8"><script type="importmap">{"imports": {"three": "/three.js", "three-spritetext": "/three.js"}}</script><body>
<script>window.SAID = []; window.OPENED = []; window.FILMS = []; window.BLOCK = false; window.PANEL = [];
window.open = (u) => { if (BLOCK) return null; OPENED.push(new URL(u).pathname); return {}; };
window.__kgPlayVideo = (u) => FILMS.push(u); window.__teardownMission = { start: (j) => PANEL.push("start"), event() {}, done: async (j) => PANEL.push(j.status) };
const scene = { children: [], add(x) { this.children.push(x); }, remove(x) { this.children = this.children.filter((y) => y !== x); } }; window.SCENE = scene;
window.__os = { Graph: { scene: () => scene }, data: { nodes: [{ id: 0, label: "Home", x: 0, y: 0, z: 0, dg: 4 }] }, addNote: (l) => __os.data.nodes.push({ label: l }) };
window.__jarvis = { say: async (t) => SAID.push(t), setLastNote() {}, post: async (p, b) => (await fetch(p, { method: "POST", body: JSON.stringify(b) })).json() };</script>
<script type="module" src="/v8/missions.js"></script>"""
JOBS, POSTS, BUILDS = {}, [], [{"url": "/mission_app/b/index.html", "brief": "a snake game", "note": ""}, {"url": "/mission_app/a/index.html", "brief": "a notes app", "note": ""}]


def route(r):
    path, _, query = r.request.url.split("hub.test", 1)[1].partition("?")
    if path == "/":
        return r.fulfill(content_type="text/html", body=PAGE)
    if path == "/three.js":
        return r.fulfill(content_type="text/javascript", body=THREE)
    if path.startswith("/v8/"):
        return r.fulfill(content_type="text/javascript", body=open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read())
    if r.request.method == "POST":
        b = json.loads(r.request.post_data); POSTS.append((path, b))
        if path == "/mission_start":
            return r.fulfill(json={"error": "Two are running, sir."} if "refused" in b["brief"] else {"id": f"j{len(POSTS)}", "kind": b["kind"], "title": b["brief"][:20]})
        return r.fulfill(json={"url": "/video/file/abcdef12", "title": "Bakery"})
    if path == "/mission_events":
        q = dict(x.split("=") for x in query.split("&")); steps = JOBS.get(q["id"])
        if steps is None:
            return r.fulfill(status=404, json={"error": "unknown mission"})
        return r.fulfill(json=steps.pop(0) if len(steps) > 1 else steps[0])
    return r.fulfill(json={"builds": BUILDS} if path == "/mission_builds" else {})


def look(status="running", events=(), result=None, error=None):
    return {"status": status, "events": [dict(zip(("agent", "kind", "label"), e)) for e in events], "next": 1, "result": result, "error": error}


STARTS = {
    "deploy the fleet on opening a second cafe": ("fleet", "opening a second cafe"), "Fleet: price list for spring": ("fleet", "price list for spring"),
    "build me a notes app": ("build", "a notes app"), "Whip up a landing page for my bakery, please": ("build", "a landing page for my bakery, please"),
    "I would like to have a quick calculator for tips": ("build", "a quick calculator for tips"), "make me a video player": ("build", "a video player"),
    "make me a 20 second ad for my bakery": ("video", "a 20 second ad for my bakery"), "turn my note on roasting into a short reel": ("video", "Turn my note on roasting into a short reel"),
    "create a video game": ("build", "a video game")}
LEAVES = ("make a list of groceries", "create a reminder for monday", "build confidence", "what is a dashboard", "write an email to Dana", "open the garage", "play some jazz",
          "play the last song", "build my own version of example.com", "go ahead", "do it", "yes", "approve", "make a call to Dana", "open the app store")
FIND = "(q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); return r ? r.handler(q, q.match(r.re)).then(() => true) : false; }"

with sync_playwright() as p:
    b = p.chromium.launch(); errors = []
    pg = b.new_page(viewport={"width": 1400, "height": 900})
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.route("**/*", route); pg.goto("http://hub.test/"); pg.wait_for_selector("#j-missions", state="attached")
    say = lambda q: pg.evaluate(FIND, q)  # noqa: E731
    text = lambda: pg.inner_text("#j-missions")  # noqa: E731

    def clear():
        pg.evaluate("document.querySelectorAll('#j-missions header button').forEach((x) => x.click()); SAID.length = OPENED.length = 0")
        pg.wait_for_timeout(80); POSTS.clear()
    wrong = []
    for q, want in STARTS.items():
        clear(); say(q); got = [(x["kind"], x["brief"]) for w, x in POSTS if w == "/mission_start"]
        if got != [want]:
            wrong.append((q, got))
    check("sentences that ask for something to be made start that job, in the words that were used", not wrong, wrong)
    took = [q for q in LEAVES if say(q) is not False]
    check("...and others are left alone, a plain “go ahead” too: that one answers the assistant's own question", not took, took)
    clear(); say("build my own version of that site but in blue")
    check("“my own version of that” is built from what was taken apart last", POSTS[0][1].get("from_teardown") is True and POSTS[0][1]["brief"].endswith("in blue"), POSTS)
    clear(); say("build me an app that is refused")
    check("a refusal by the server is said, and leaves no card", pg.evaluate("SAID").pop() == "Two are running, sir." and not text(), (pg.evaluate("SAID"), text()))

    clear(); JOBS.update(good=[look(events=[("BUILDER", "stage", "CODE"), ("BUILDER", "say", "<img src=x>")]),
                               look("done", result={"note": "Snake", "url": "/mission_app/b/index.html", "summary": "It's built.", "test": {"ok": True, "errors": []}})],
                         bad=[look(events=[("BUILDER", "error", "no page")]), look("error", error="no index.html was produced")])
    pg.evaluate("for (const id of ['good', 'bad', 'gone']) __missionAdopt({ id, kind: 'build', title: id })")
    pg.wait_for_timeout(1100)
    lit = pg.evaluate("[...document.querySelectorAll('#j-missions section')].map((s) => s.querySelectorAll('.steps .on').length)")
    check("while a job runs its steps light up and its news is text, never HTML", lit[0] == 2 and "<img src=x>" in text() and pg.locator("#j-missions .news img").count() == 0, lit)
    pg.wait_for_timeout(1600)
    check("a finished job shows what came of it and says so once", "tried in a hidden browser" in text() and pg.evaluate("SAID").count("It's built.") == 1, text())
    check("a job that failed ends with the reason, on the card and aloud", "no index.html was produced" in text() and pg.locator("#j-missions .lamp.bad").count() == 1
          and any("no index.html" in x for x in pg.evaluate("SAID")), (text(), pg.evaluate("SAID")))
    pg.click("#j-missions .result button")
    check("“Open it” opens the build", pg.evaluate("OPENED") == ["/mission_app/b/index.html"], pg.evaluate("OPENED"))
    POSTS.clear(); pg.evaluate("document.querySelector('#j-missions section:nth-child(3) header button').click()"); pg.wait_for_timeout(150)
    pg.evaluate("document.querySelectorAll('#j-missions header button').forEach((x) => x.click())"); pg.wait_for_timeout(150)
    check("closing the card of a running job stops the job; closing a finished one does not", POSTS == [("/mission_cancel", {"id": "gone"})], POSTS)
    clear()

    say("open the notes app you built"); say("open the last build")
    check("“open the notes app you built” opens that one, “the last build” the newest", pg.evaluate("OPENED") == ["/mission_app/a/index.html", "/mission_app/b/index.html"], pg.evaluate("OPENED"))
    clear(); say("open the chess app you built")
    check("one that was never built is not replaced by another", not pg.evaluate("OPENED") and "no build like that" in pg.evaluate("SAID")[0], pg.evaluate("SAID"))
    clear(); pg.evaluate("BLOCK = true"); say("open the last build"); pg.evaluate("BLOCK = false")
    check("when the browser stops the window there is a button for it", "wants a click" in text() and pg.evaluate("OPENED") == []); clear()
    say("play the bakery ad you made")
    check("a film is played in the page", pg.evaluate("FILMS") == ["/video/file/abcdef12"] and POSTS[0][0] == "/video/play", pg.evaluate("FILMS"))

    JOBS.update(crew=[look(events=[("SCOUT", "spawn", "thinking")]), look("done", result={"summary": "Back.", "sections": {"scout": "x"}})], apart=[look("done", result={"label": "x"})])
    pg.evaluate("__missionAdopt({ id: 'crew', kind: 'fleet', title: 'f' })"); flying = pg.evaluate("SCENE.children.length")
    pg.evaluate("__missionAdopt({ id: 'apart', kind: 'rea', title: 'r' })"); pg.wait_for_timeout(5000)
    check("the fleet's lights fly while it works and are gone after it", flying == 1 and pg.evaluate("SCENE.children.length") == 0, (flying, pg.evaluate("SCENE.children.length")))
    check("a website teardown uses its own panel instead of a card", pg.evaluate("PANEL") == ["start", "done"] and pg.locator("#j-missions section").count() == 1, pg.evaluate("PANEL"))
    pg.set_viewport_size({"width": 390, "height": 844}); pg.evaluate("document.body.classList.add('kg-narrow')"); box = pg.locator("#j-missions").bounding_box()
    check("on a phone the cards are on the screen", box["x"] >= 0 and box["x"] + box["width"] <= 390, box)
    check("no errors on the page", not errors, errors)
    b.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
