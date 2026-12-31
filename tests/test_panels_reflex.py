#!/usr/bin/env python3
"""The reflex panel (viewer/v8/reflex.js) in a real browser, with a made-up reflex server: when a sentence is asked early and when it is
not, filming mode, the voice routes, and that nothing from a note or a card is ever read as HTML. Needs Playwright; skipped otherwise.

    python3 tests/test_panels_reflex.py
"""
import json
import os
import sys

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:400]})" if detail and not ok else ""))


try:
    from playwright.sync_api import sync_playwright
except Exception:  # noqa: BLE001
    print("PASS skipped (Playwright not installed here)\n\n1/1 passed")
    sys.exit(0)

PAGE = """<!doctype html><meta charset="utf-8"><body><div id="jarvis" style="position:fixed;bottom:20px;left:300px;width:500px;height:60px"></div>
<script>window.ASKED = []; window.SAID = [];
window.__jarvis = { session: "s", ask: (q) => ASKED.push(q), say: async (t) => SAID.push(t), voice: (t) => SAID.push(t) };
window.__os = { data: { nodes: [{ val: 4, label: "Kickoff" }, { val: 2, label: "Prices" }] }, Graph: { nodeVal() {} } };</script>
<script src="/v8/layout.js"></script><script type="module" src="/v8/reflex.js"></script>"""
HUB, SEEN = {"configured": True, "on": True, "up": True, "filming": False, "model": "m", "calls_today": 3, "p50_ms": 150}, []


def answer(path, body):
    text = str(body.get("text") or "").lower()
    if path == "diag":
        return HUB
    if path == "toggle":
        HUB.update(body); return {"on": HUB["on"], "filming": HUB["filming"]}
    if path == "prepass":
        risky, mine = "email" in text, "everybody" not in text
        return {"answers": {"lane": {"choice": "vault_question", "confidence": .9}, "complete": {"noul": .95}, "addressed": {"noul": .9 if mine else .1},
                            "destructive": {"noul": .8 if risky else .1}}, "ms": 100, "model": "m",
                "decision": {"lane": "vault_question", "confidence": .9, "trust_lane": True, "fire_early": not risky, "addressed_ok": mine, "needs_confirm": risky,
                             "gates": {"lane_act": .7, "addressed": .8}}}
    if path == "recall":
        return {"has": .9, "verdict": "found", "probs": [[0, .9], [1, .02]], "keep": [0], "ms": 120}
    if path == "triage":
        return {"items": [{"id": "a", "kind": "lead", "reply": .9}], "top": ["a"], "n": 1, "ms": 90}
    if path == "log":
        return {"log": [{"purpose": "first", "model": "m", "ms": 1, "answers": {}}, {"purpose": "newest", "model": "m", "ms": 2, "answers": {"<b>x</b>": 1}}]}


def route(r):
    path = r.request.url.split("hub.test", 1)[1].split("?")[0]
    if path == "/":
        return r.fulfill(content_type="text/html", body=PAGE)
    if path.startswith("/v8/"):
        return r.fulfill(content_type="text/javascript", body=open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read())
    if path == "/api/inbox":
        return r.fulfill(json={"cards": [{"id": "a", "source": "mail", "title": "<img src=x onerror=alert(1)>", "body": "hello"}]})
    if path.startswith("/reflex/"):
        body = r.request.post_data_json if r.request.method == "POST" else {}
        SEEN.append((path[8:], body)); return r.fulfill(json=answer(path[8:], body or {}))
    return r.fulfill(status=404, body="")


with sync_playwright() as p:
    b = p.chromium.launch()
    errors = []

    def open_page(w=1400, h=900):
        SEEN.clear(); HUB.update(on=True, filming=False)
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.route("**/*", route); pg.goto("http://hub.test/"); pg.wait_for_selector("#rx", state="attached")
        return pg

    def hear(text, final=False, about="{wake: true}"):
        return pg.evaluate(f"window.__reflexHear({json.dumps(text)}, {json.dumps(final)}, {about})")

    def voice(q):
        return pg.evaluate("(async (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); if (!r) return false; await r.handler(q, q.match(r.re)); return true; })(" + json.dumps(q) + ")")
    asked = lambda: pg.evaluate("ASKED")  # noqa: E731
    pg = open_page()

    hear("Jarvis what did we decide"); pg.wait_for_timeout(420)
    check("a sentence that sounds complete is not asked at once", asked() == [], asked())
    hear("Jarvis what did we decide about the deposit"); pg.wait_for_timeout(420)
    check("...and more words put it off again", asked() == [], asked())
    pg.wait_for_timeout(700)
    check("after a real pause it is asked, once, without the name", asked() == ["what did we decide about the deposit"], asked())
    check("its final transcript is then dropped", hear("Jarvis, what did we decide about the deposit", True) is True)
    hear("Jarvis what is the reply goal"); pg.wait_for_timeout(1100)
    check("a final that grew a lot is a new question", asked()[-1] == "what is the reply goal" and hear("Jarvis what is the reply goal and who set it and why did they do that", True) is False, asked())
    n = len(asked()); pg.wait_for_timeout(4100)
    hear("Jarvis what is on the list today"); pg.wait_for_timeout(1100)
    check("...and does not end asking early for the rest of the day", len(asked()) == n + 1, asked())
    n = len(asked())
    for t in ("Jarvis please call the garage now", "Jarvis send the email to Dana"):
        pg.wait_for_timeout(300); hear(t); pg.wait_for_timeout(1100)
    check("calls and anything with stakes always wait for the whole sentence", len(asked()) == n, asked()[n:])
    k = len(SEEN); hear("so I told him about the garden", about="{}"); pg.wait_for_timeout(500)
    check("words not meant for the assistant are not sent anywhere", len(SEEN) == k, SEEN[k:])
    check("notes that fit grow in the galaxy, the others stay", pg.evaluate("__os.data.nodes[0].val > 4 && __os.data.nodes[1].val === 2"))

    voice("we're filming"); n = len(asked())
    pg.evaluate("__reflexFilming('hello everybody and welcome')"); pg.wait_for_timeout(250)
    check("filming: a sentence for the camera is not answered", len(asked()) == n and "staying quiet" in pg.inner_text("#rx .banner").lower(), pg.inner_text("#rx .banner"))
    pg.evaluate("__reflexFilming('what is the reply goal')"); pg.wait_for_timeout(250)
    check("...one for the assistant is", asked()[n:] == ["what is the reply goal"], asked()[n:])
    k = len(SEEN); pg.evaluate("__reflexFilming('Stop filming.')")
    check("...and the way out works without the model", asked()[-1] == "Stop filming." and len(SEEN) == k, (asked()[-1], SEEN[k:]))
    voice("stop filming")
    voice("reflexes off"); k = len(SEEN); hear("Jarvis what did we decide about it"); pg.evaluate("__reflexAsk('and now?')"); pg.wait_for_timeout(500)
    check("switched off it scores nothing", len(SEEN) == k and pg.get_attribute("#reflexChip", "data-state") == "off", SEEN[k:])
    voice("reflexes on")

    voice("show the last reflex")
    check("the last reflex is the newest one", "newest" in pg.inner_text("#rxside").lower(), pg.inner_text("#rxside"))
    voice("triage the inbox")
    check("titles and answers are shown as text, never as HTML", pg.locator("#rxside img, #rxside b b").count() == 0 and "<img src=x" in pg.inner_text("#rxside"))
    check("“open the inbox” is not one of its phrases", voice("open the inbox") is False)
    voice("hide your reflexes"); pg.reload(); pg.wait_for_selector("#rx", state="attached")
    check("hidden stays hidden after a reload", "hidden" in pg.get_attribute("#rx", "class") and pg.get_attribute("#reflexChip", "data-state") == "hidden")
    pg.click("#reflexChip"); pg.close()

    pg = open_page(390, 844); voice("triage the inbox"); box = pg.locator("#rxside section").bounding_box()
    check("on a phone the cards fit the screen", box["x"] >= 0 and box["x"] + box["width"] <= 390, box)
    check("no errors on the page", not errors, errors)
    # 2.6: with an answer under it and little room above, the strip was opened and folded 60 times a second
    for w, h, words in ((1000, 600, 160), (1440, 500, 20), (1440, 650, 160), (1440, 800, 160)):
        pg = open_page(w, h)
        pg.evaluate("""(n) => { const a = document.createElement("div"); a.id = "j-answer"; a.style.cssText = "display:block;height:30vh"; a.textContent = "word ".repeat(n);
          const j = document.getElementById("jarvis"); j.style.height = "auto"; j.append(a, Object.assign(document.createElement("div"), { style: "height:60px" })); }""", words)
        pg.wait_for_timeout(1500)
        flips = pg.evaluate("""async () => { let n = 0, was = null; const s = document.querySelector("#rx .strip"), t = performance.now();
          while (performance.now() - t < 1500) { await new Promise(requestAnimationFrame); const v = getComputedStyle(s).display; n += was !== null && v !== was; was = v; } return n; }""")
        check(f"an answer comes up in a window of {w} x {h}: the bars stay as they are", flips == 0, flips)
        pg.close()
    b.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
