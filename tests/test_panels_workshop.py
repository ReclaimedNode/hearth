#!/usr/bin/env python3
"""The Workshop on the desk (viewer/v8/fable.js, workshop-words.js, workshop-shelf.js, workshop-picture.js) in a real browser, with a stand-in
stage and a stand-in server: who takes which sentence and when, what is sent to the stage and to the server, the bench, the shelf, and the
finished picture. The real stage is tested in Section P. Needs Playwright; skipped otherwise.

    python3 tests/test_panels_workshop.py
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

STAGE = """window.H = { calls: [], answer: {} };
export const mount = (el, job, o) => { const h = { id: job.id, close() { H.calls.push(['close']); }, beatDone() { H.calls.push(['beatDone']); } };
  for (const n of ['cmd', 'say', 'feed', 'quick', 'thumb', 'beauty', 'stl', 'render', 'saveRender']) h[n] = (...a) => { H.calls.push([n, ...a]); return Promise.resolve(H.answer[n]); };
  H.calls.push(['open', job.id]); window.EV = (ev, d) => o.onEvent(ev, d || {}); return h; };"""
PAGE = """<!doctype html><meta charset="utf-8"><body style="margin:0"><div id="j-orb" style="position:fixed;right:34px;top:200px;width:204px;height:204px"></div><script>
window.S = { said: [], posts: [], asks: [], graph: [], post: {}, sharing: false };
window.__os = { Graph: { pauseAnimation() { S.graph.push('pause'); }, resumeAnimation() { S.graph.push('go'); } } };
window.__jarvis = { say: async (t) => { S.said.push(t); }, voice: async (t) => { S.said.push(t); }, status() {}, ask: (q) => S.asks.push(q), screenLive: () => S.sharing, grabScreen: async () => 'SCREEN', grabScreenHi: async () => 'SHARP',
  post: async (u, b) => { S.posts.push([u, b]); return S.post[u] || { error: 'nothing here, sir' }; } };
window.__holoG = { isOn: () => !!S.hands, enable() { S.hands = true; }, disable() { S.hands = false; } };
window.__holoStage = { mount() {}, unmount() {}, onStage(ev) { S.said.push('hands ' + ev); }, pointing: () => S.runs, what: async () => ({ label: 'Fan Blade | 24', about: 'It moves air.' }), powered: () => S.runs, powerLevel: () => S.level || 0,
  power: (v) => (S.level = v), powerLine: (v) => Math.round(v * 100) + ' percent', powerLabel: () => 'thrust', hasFlow: () => S.runs, flow: (v) => { S.air = v; }, hasSound: () => S.runs, sound: (v) => { S.sound = v; } };
window.wait = (ms) => new Promise((r) => setTimeout(r, ms));
window.taker = (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); return r ? r.name.replace('fable:', '') : null; };
window.voiceSays = async (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); if (r) await Promise.race([r.handler(q, q.match(r.re)), wait(3000)]); await wait(40); return r ? r.name.replace('fable:', '') : null; };
window.put = (kind, stage, status) => __fable.open({ id: 'b1', kind, stage, status: status || 'live', title: 'Thing' });
</script><script type="module" src="/v8/fable.js"></script>"""
SHELF = [{"id": "w-jet", "title": "Turbofan Jet Engine", "kind": "studio", "stage": "studio", "parts": 41, "at": 1, "shot": False, "names": ["the big one"]},
         {"id": "w-isl", "title": "<img src=x onerror=alert(1)> Island", "kind": "world", "stage": "world", "parts": 1, "at": 1, "shot": True, "names": []},
         {"id": "w-cam", "title": "Film Camera", "kind": "studio", "stage": "studio", "parts": 3, "at": 1, "shot": False, "names": []}]
PIXEL = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360606060000000050001a5f645400000000049454e44ae426082")
NAME = ["Jarvis"]


def route(r):
    path = r.request.url.split("hub.test", 1)[1].split("?")[0]
    if path == "/":
        return r.fulfill(content_type="text/html", body=PAGE)
    if path == "/v8/stage-host.js":
        return r.fulfill(content_type="text/javascript", body=STAGE)
    if path == "/v8/team.js":
        return r.fulfill(content_type="text/javascript", body="export { mount as openTeam } from '/v8/stage-host.js';")
    if path.startswith("/v8/"):
        return r.fulfill(content_type="text/javascript", body=name_link.page(open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read(), NAME[0]))
    if path.endswith("/delete") and r.request.method == "POST":
        gone = path.split("/")[3]
        ok = gone != "w-cam" and any(b["id"] == gone for b in SHELF)
        SHELF[:] = [b for b in SHELF if not ok or b["id"] != gone]
        return r.fulfill(json={"ok": ok})
    if path == "/fable/shelf":
        return r.fulfill(json={"builds": SHELF})
    if path == "/fable/latest":
        return r.fulfill(json={"id": "w-last", "kind": "world", "stage": "world", "status": "live"})
    if path == "/pic.png" or path.endswith("/shot"):
        return r.fulfill(content_type="image/png", body=PIXEL)
    return r.fulfill(status=404, body="")


# what is on the stage -> sentence -> who takes it. None: the desk goes on looking. "talk": it is about the build, and the server decides.
WHO = {
    "nothing": {
        "build me a mechanical watch movement": "thing", "make me a V8 engine": "thing", "make me a watch list": None, "build me a camera shot list": None, "build me a notes app": None,
        "design me a lamp": "design", "design a landing page": None, "build me an island with a lighthouse": "world", "make a 3d dashboard of the city": "world", "make a dashboard of the city": None,
        "animate how a lock works": "explain", "show me how a lock works in 3D": "explain", "rebuild this": "page", "make me this page": "page", "design yourself a body": "body", "open the workshop": "bench",
        "workshop": "bench", "turn this into a 3D model": "3d", "build this": "sketch", "bring my drawing to life": "sketch", "look at this": "look", "put the team on the garden plan": "team",
        "team, what should we plant?": "team", "pull up the jet engine": "shelf-open", "open the big one": "shelf-open", "open the camera": None, "open the camera build": "shelf-open", "show me my builds": "shelf",
        "reopen the last world": "reopen", "turn on gesture control": "gestures", "hands off": None, "hands on": None, "turn off the kitchen lights": None, "close it": None, "make it night": None,
        "what is the weather": None, "play some music": None, "stop": None, "full power": None, "zoom in": None},
    "studio": {
        "pull it apart": "explode", "put it back together": "assemble", "x-ray": "holo", "make it solid": "holo-off", "hide the labels": "labels", "from the top": "view", "bird's eye view": "view",
        "put a tree on the left side": "talk", "zoom in on the door": "talk", "make it sunset": "mood", "studio lighting": "mood", "3D print it": "stl", "photograph it": "mini", "make the wheels red": "talk",
        "build me a castle": "talk", "stop it": "talk", "close it": "close", "pop it out": "popout", "turn on the engine": "talk", "pull up the jet engine": "shelf-open", "show me the camera": "talk"},
    "world": {"make it night": "sky-time", "add a thunderstorm": "sky-weather", "stop the rain": "sky-weather", "give me some animals": "talk", "pull it apart": "talk"},
    "plan": {"take the roof off": "roof", "put the roof back on": "roof", "put a red roof on it": "talk", "show me the miniature": "mini"},
    "runs": {"start the engine": "power", "put it to 50% power": "power", "shut it down": "power", "turn it off": "talk", "what is this?": "what", "show me the airflow": "airflow",
             "turn off the sound for the fans": "psound", "turn off your voice": "talk", "turn off the music": "talk"},
}
OPEN = {"nothing": "", "studio": "put('studio', 'studio')", "world": "put('world', 'world')", "plan": "put('plan', 'studio')", "runs": "put('studio', 'studio'); S.runs = true"}

with sync_playwright() as p:
    b = p.chromium.launch()
    errors = []

    def fresh(js="", w=1440, h=900):
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("dialog", lambda d: (errors.append("a dialog: " + d.message), d.dismiss()))
        pg.route("**/*", route)
        pg.goto("http://hub.test/")
        pg.wait_for_function("window.__fable && __fable.shelf.list.length")
        if js:
            pg.evaluate("async () => { " + js + " }")
        return pg

    def story(js, w=1440, h=900):
        """Run it, and give back what was sent to the stage (without where the orb stands), to the server, and what was said."""
        pg = fresh(js, w, h)
        out = pg.evaluate("() => ({ stage: (window.H ? H.calls : []).filter((c) => c[1] !== 'keepout'), posts: S.posts, said: S.said, asks: S.asks, graph: S.graph, on: __fable.current && __fable.current.id, body: document.body.className })")
        return pg, out

    # ---- who takes a sentence
    for name in ("Jarvis", "Hearth"):
        NAME[0] = name
        for stage, table in WHO.items():
            pg = fresh(OPEN[stage])
            wrong = []
            for says, who in table.items():
                for form in (says, f"Hey {name}, can you {says} please" if who else says):
                    got = pg.evaluate("(q) => taker(q)", form)
                    if got != who and not (form != says and who in ("team", "bench", "talk")):      # these begin the sentence with their own word
                        wrong.append((form, got, who))
            check(f"{name}: with {stage} on the stage every sentence goes to the right place", not wrong, wrong)
            pg.close()
    NAME[0] = "Jarvis"

    # ---- the stage and the conversation
    pg, r = story("put('studio', 'studio'); for (const q of ['pull it apart', 'from the left', 'x-ray', 'make it sunset', 'hide the labels']) await voiceSays(q);")
    check("what can be done at once is done on the stage, without the server", r["stage"][1:] == [["cmd", "explode", {"value": .8}], ["cmd", "look", {"turn": -90}], ["cmd", "holo", {"value": True}],
                                                                                     ["cmd", "mood", {"value": "sunset"}], ["cmd", "labels", {"value": False}]] and not r["posts"], r["stage"])
    check("while a build is on the stage the galaxy rests, and the desk's own panels step back", r["graph"] == ["pause"] and "fable-open" in r["body"], r)
    check("the stage lies over everything", pg.evaluate("document.elementFromPoint(400, 400).closest('#j-fable') !== null"))
    pg.click("#j-fable .close"); pg.wait_for_timeout(500)
    check("Close takes it away and wakes the galaxy", pg.evaluate("[!!document.querySelector('#j-fable'), __fable.current, S.graph.at(-1), document.body.className]") == [False, None, "go", ""])
    pg.close()

    pg, r = story("put('studio', 'studio'); H.answer.say = { intent: 'edit', ack: 'Right.' }; await voiceSays('make the wheels red'); EV('edited'); H.answer.say = { intent: 'pass' }; await voiceSays('when is my next meeting');")
    check("a change is sent with the sentence as it was said, and acknowledged", r["stage"][1] == ["say", "make the wheels red"] and r["said"] == ["Right."], r)
    check("a sentence that was not about the build goes back to the desk, once, and is not caught again", r["asks"] == ["when is my next meeting"] and pg.evaluate("[__fableGate('when is my next meeting'), __fableGate('and the one after that')]") == [False, True], r)
    pg.close()
    pg, r = story("S.post['/fable/world'] = { id: 'n1', kind: 'studio', stage: 'studio', status: 'building' }; put('studio', 'studio'); H.answer.say = { intent: 'new', brief: 'a clock', kind: 'studio' }; await voiceSays('no, a clock');")
    check("a new build replaces the one on the stage", r["posts"] == [["/fable/world", {"brief": "a clock", "kind": "studio"}]] and r["on"] == "n1" and ["close"] in r["stage"], r)
    pg.close()
    pg, r = story("put('studio', 'studio'); EV('say', { text: 'old', replay: true }); EV('say', { text: 'known', told: true }); EV('say', { text: 'new' }); EV('hgrab'); await wait(50);")
    check("a saved build's history is not spoken again, nor what this page said already", [x for x in r["said"] if not x.startswith("hands")] == ["new"] and "hands hgrab" in r["said"], r["said"])
    pg.close()
    pg, r = story("put('explain', 'studio'); EV('beat', { text: 'abc' }); await wait(1300); S.early = H.calls.length; await wait(700);")
    check("a step of an explanation stays long enough to be read when there is no voice", pg.evaluate("S.early") + 1 == pg.evaluate("H.calls.length") and r["stage"][-1] == ["beatDone"], r["stage"])
    pg.close()
    pg, r = story("await voiceSays('build me an island');")
    check("when the server has no brain for it, its reason is said and nothing opens", r["said"] == ["nothing here, sir"] and r["on"] is None, r)
    pg.close()
    pg, r = story("S.post['/fable/world'] = { id: 'n1', kind: 'studio', stage: 'studio', status: 'building' }; await __fable.build('x'); EV('data', { status: 'building', stats: { built: 60, cost: 1.25, out: 2000 } }); EV('built', {}); await voiceSays('how much did that cost'); EV('data', { stats: { built: 60, cost: 0, out: 2000 } }); await voiceSays('how much did that cost');")
    check("it knows what a build cost, and that the house's own machines cost nothing", "1 dollar and 25 cents" in r["said"][1] and "cost nothing" in r["said"][2] and "2 thousand tokens" in r["said"][2], r["said"])
    pg.close()

    # ---- a build that runs
    pg, r = story(OPEN["runs"] + "; S.levels = []; for (const q of ['start the engine', 'more power', 'full power', 'put it to 50% power', 'set the throttle to eighty percent', 'idle', 'shut it down', 'shut it down']) { await voiceSays(q); S.levels.push(Math.round(S.level * 100)); }")
    check("the power goes where it was told", pg.evaluate("S.levels") == [30, 54, 100, 50, 80, 28, 0, 0], pg.evaluate("S.levels"))
    pg.evaluate("async () => { await voiceSays('turn off the fan sounds'); await voiceSays('show me the airflow'); await voiceSays('what is this'); }")
    check("its sound, its air, and the name of the piece in your hand", pg.evaluate("[S.sound, S.air, S.said.at(-1)]") == [False, True, "That is the fan blade, sir. It moves air."], pg.evaluate("S.said"))
    pg.close()

    # ---- the bench
    bench = "S.post['/fable/bench'] = { id: 'w1', kind: 'bench', stage: 'studio', status: 'waiting' }; "
    pg, r = story(bench + "S.sharing = true; H = window.H || H; H.answer.feed = { ok: false, line: 'Too dark.' }; await voiceSays('build this in 3D');")
    check("the shared screen lands on the bench, sharp, with what was said", ["feed", "SHARP", "build this in 3D", "screen"] in r["stage"], r["stage"])
    check("a picture it cannot use brings the card back for another", r["said"] == ["Too dark."] and pg.evaluate("__fable.current.lobby && !document.querySelector('#wk-bench.off')"), r)
    pg.close()
    pg, r = story(bench + "H.answer.feed = { ok: true, kind: 'plan', ack: 'A house.' }; const file = new File([await (await fetch('/pic.png')).blob()], 'a.png', { type: 'image/png' }), t = new DataTransfer(); t.items.add(file);"
                  "dispatchEvent(new DragEvent('drop', { dataTransfer: t, cancelable: true })); await wait(400);")
    fed = next((c for c in r["stage"] if c[0] == "feed"), None)
    check("a picture dropped on the desk opens the bench and is fed to it as a JPEG", fed and fed[1].startswith("/9j/") and fed[3] == "upload" and r["said"] == ["A house."], r)
    pg.close()
    pg, r = story("await voiceSays('rebuild this'); S.sharing = true; S.post['/fable/page'] = { id: 'p1', kind: 'page', status: 'building' }; await voiceSays('rebuild this');")
    check("a page is only rebuilt from a screen that is shared", r["posts"] == [["/fable/page", {"image": "SCREEN", "hint": "rebuild this"}]] and "fable-flat" in r["body"], r)
    pg.close()

    # ---- the shelf
    pg, r = story("await voiceSays('show me my builds'); await wait(300);")
    check("the shelf shows every saved build, and a title is text", pg.locator("#wk-shelf .wk-build").count() == 3 and pg.locator("#wk-shelf img").count() == 0 and "<img src=x" in pg.inner_text("#wk-shelf"), pg.inner_text("#wk-shelf"))
    pg.keyboard.press("Escape"); pg.wait_for_timeout(350)
    check("Escape closes the shelf", pg.locator("#wk-shelf").count() == 0)
    pg.evaluate("async () => { await voiceSays('pull up the turbofan'); }")
    check("a saved build comes back by a word of its name", pg.evaluate("__fable.current.id") == "w-jet")
    check("...and then its own name is about the build that is there", pg.evaluate("taker('show me the jet engine')") == "talk" and pg.evaluate("taker('pull up the jet engine')") == "talk")
    pg.close()
    pg, r = story("await voiceSays('show me my builds'); await wait(300);")
    names = lambda: pg.locator("#wk-shelf .wk-build strong").all_inner_texts()      # noqa: E731
    bins, before = pg.locator("#wk-shelf .wk-bin"), names()
    bins.nth(1).click()
    check("Delete on a saved build asks first", bins.nth(1).inner_text() == "Delete for good?" and names() == before)
    bins.nth(1).click(); pg.wait_for_timeout(300)
    check("... and a second click throws that one away, and opens nothing", names() == [before[0], before[2]] and [b["id"] for b in SHELF] == ["w-jet", "w-cam"] and pg.evaluate("__fable.shelf.list.length") == 2, names())
    bins.nth(1).click(); bins.nth(1).click(); pg.wait_for_timeout(300)
    check("... one that can't be deleted stays, and says so", len(names()) == 2 and "didn't work" in bins.nth(1).inner_text(), bins.nth(1).inner_text())
    if os.environ.get("PICTURE"):
        pg.screenshot(path=os.environ["PICTURE"])
    pg.close()

    # ---- the finished picture
    photo = "put('studio', 'studio'); H.answer.beauty = { image: 'VIEW', apart: true }; H.answer.render = { n: 1 }; await voiceSays('photograph it'); EV('data', { render: { n: 1, status: 'ready', url: '/pic.png?1' } }); await wait(1700);"
    pg, r = story(photo)
    check("a photograph is taken of what is on the stage, and shown", ["beauty", {"asis": True}] in r["stage"] and ["render", "VIEW", {"apart": True}] in r["stage"] and pg.locator("#wk-picture.on").count() == 1, r)
    pg.evaluate("async () => { __fable.handling(); }")
    check("taking hold of the model puts it away", pg.locator("#wk-picture.on").count() == 0)
    pg.evaluate("async () => { await voiceSays('show me the photo'); }")
    check("it comes back when asked", pg.locator("#wk-picture.on").count() == 1)
    n = pg.evaluate("H.calls.filter((c) => c[0] === 'beauty').length")
    pg.evaluate("async () => { EV('ack', { text: 'Changing.' }); await voiceSays('show me the photo'); }")
    check("after a change the old one is not shown any more: a new one is taken", pg.locator("#wk-picture.on").count() == 0 and pg.evaluate("H.calls.filter((c) => c[0] === 'beauty').length") == n + 1)
    pg.close()
    pg, r = story("put('plan', 'studio'); H.answer.beauty = { image: 'V' }; H.answer.render = { n: 1 }; EV('solid'); await wait(1400); EV('touch'); EV('data', { render: { n: 1, status: 'ready', url: '/pic.png?1' } }); await wait(2000);")
    check("a floor plan gets its miniature by itself, but never over the hands of someone who is busy with the model", ["beauty", {"az": 0, "el": 58}] in r["stage"] and pg.locator("#wk-picture.on").count() == 0 and "miniature is done" in r["said"][-1], r)
    pg.evaluate("async () => { EV('ack', { text: 'A' }); EV('edited'); await wait(1700); }")
    check("...and another one after every change", pg.evaluate("H.calls.filter((c) => c[0] === 'beauty').length") == 2)
    pg.close()

    # ---- on a phone
    for what, js, box in (("the bench", bench + "await __fable.openBench(); await wait(400);", "#wk-bench"), ("the shelf", "__fable.shelf.panel(true); await wait(400);", "#wk-shelf .sheet"),
                          ("the buttons of a picture in the making", "put('studio', 'studio'); H.answer.beauty = { image: 'V' }; H.answer.render = { n: 1 }; await voiceSays('photograph it'); await wait(200);", "#wk-picture-bar")):
        pg, r = story(js, 390, 844)
        at = pg.locator(box).bounding_box()
        check(f"on a phone {what} fits the screen", at and at["x"] >= 0 and at["x"] + at["width"] <= 390 and at["y"] >= 0, at)
        pg.close()
    check("no errors on any page", not errors, errors[:5])
    b.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
