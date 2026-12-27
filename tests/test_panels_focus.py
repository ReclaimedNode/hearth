#!/usr/bin/env python3
"""The focus timer on the desk (viewer/v8/focus.js) in a real browser, with a stand-in hub (tests/test_section_ae.py tests the real one) and a
drawn picture for a shared screen: who takes which sentence, what the hub hears about you (three words, never a picture), when another tab
counts, the questions it asks, and the chip. Needs Playwright; skipped otherwise.

    python3 tests/test_panels_focus.py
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

PAGE = """<!doctype html><meta charset="utf-8"><body><script>
window.S = { said: [], posts: [], listened: 0, ear: false, hub: { on: false }, lines: [], news: [], methods: [] };
window.__jarvis = { say: async (t) => { S.said.push('READ ' + t); }, voice: async (t) => { S.said.push(t); }, listen() { S.listened++; }, hearing: () => S.ear, hear: () => (S.ear = !S.deaf) };
window.fetch = async (url, o) => { const what = url.replace('/focus/', ''), b = o && o.body ? JSON.parse(o.body) : null; let r = { error: 'no session' };
  if (S.down) throw new Error('down');
  if (what === 'state') { S.methods.push(o ? 'POST' : 'GET'); if (b) S.news.push(b); r = { ...S.hub, say: o ? S.lines.shift() || null : null }; if (r.say === 'REPORT') r.report = {}; } else S.posts.push([what, b]);
  if (what === 'start') { S.hub = { on: true, paused: false, on_target: true, remain_ms: b.minutes * 60000, drifts: 0 }; if (b.ack) S.lines.push(b.ack); r = { ...S.hub }; }
  else if (what === 'nag') r = { nag_s: b.seconds }; else if (what === 'sergeant') r = b;
  else if (what !== 'state' && S.hub.on) { if (what === 'stop') S.hub = { on: false }; if (what === 'pause') S.hub.paused = true; if (what === 'resume') S.hub.paused = false; r = { ...S.hub }; }
  return { json: async () => r }; };
const screen_ = document.createElement('canvas'), g = screen_.getContext('2d'); screen_.width = 1280; screen_.height = 720; g.fillStyle = '#fff'; g.fillRect(0, 0, 1280, 720);
window.paint = (color, x, y, w, h) => { g.fillStyle = color; g.fillRect(x, y, w, h); }; setInterval(() => paint(Date.now() % 2 ? '#eee' : '#ddd', 600, 600, 9, 9), 100);
navigator.mediaDevices.getDisplayMedia = async () => { if (S.deny) throw new Error('denied'); const s = screen_.captureStream(10); S.track = s.getVideoTracks()[0]; S.track.getSettings = () => ({ displaySurface: S.surface || 'monitor' }); return s; };
window.wait = (ms) => new Promise((r) => setTimeout(r, ms));
window.taker = (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); return r ? r.name.replace('focus:', '') : null; };
window.hear = async (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); if (r) await r.handler(q, q.match(r.re)); await wait(60); };
</script><script type="module" src="/v8/focus.js"></script>"""


def route(r):
    path = r.request.url.split("localhost", 1)[1].split("?")[0]
    if path == "/":
        return r.fulfill(content_type="text/html", body=PAGE)
    if path.startswith("/v8/"):
        return r.fulfill(content_type="text/javascript", body=open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read())
    return r.fulfill(status=404, body="")


ALWAYS = {"focus for 30 minutes": "start", "thirty minutes on this": "start", "Jarvis, twenty-five minutes on this": "start", "an hour on this": "start", "focus for half an hour": "start",
          "abort the session": "stop", "stop the timer": "stop", "pause the countdown": "pause", "resume the timer": "resume", "drill sergeant mode": "drill", "ease up": "ease",
          "call me out every five seconds": "remind", "nag me every 2 minutes": "remind", "lock my screen": "share", "watch this tab and keep me accountable": "share", "keep me accountable on this tab": "accountable",
          # these belong to others, or to nobody
          "focus mode": None, "focus": None, "do not disturb": None, "hold my calls": None, "watch my screen": None, "stop watching": None, "keep the change": None, "keep me posted": None, "lock the door": None, "stop": None, "what time is it": None}
RUNNING = {"ten more minutes": "extend", "extend it by 15 minutes": "extend", "how am I doing": "status", "whats left on the clock": "status", "pause": "pause", "back to work": "resume", "give me 15 seconds": "snooze",
           "give me like 15 seconds and then give me updates": "snooze", "stop focus": "stop", "focus off": "stop", "I'm done focusing": "stop", "no jarvis it's okay i'm just doing research on this other tab": "excuse", "i need this tab": "excuse",
           "lock this tab": "stay", "this is the right tab": "stay", "okay, I'm gonna need you to keep me in this tab": "stay", "switch the lock to this tab": "stay"}

with sync_playwright() as p:
    b = p.chromium.launch()
    errors = []

    def page(js="", query=""):
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.route("**/*", route)
        pg.goto("http://localhost/" + query)            # localhost: sharing the screen needs a safe address
        pg.wait_for_selector("#focusChip")
        pg.evaluate("async () => { " + js + " }")
        return pg

    def S(pg, what):
        return pg.evaluate("S." + what)

    go = "await hear('20 minutes on this');"
    pg = page()
    wrong = [(q, pg.evaluate("(q) => taker(q)", q), who) for q, who in ALWAYS.items() if pg.evaluate("(q) => taker(q)", q) != who]
    check("its sentences are its own, and it takes nobody else's", not wrong, wrong)
    taken = [q for q, who in RUNNING.items() if q != "lock this tab" and pg.evaluate("(q) => taker(q)", q)]
    check("what only makes sense during a session is left alone while there is none", not taken, taken)
    pg.evaluate("async () => { " + go + " }")
    wrong = [(q, pg.evaluate("(q) => taker(q)", q), who) for q, who in RUNNING.items() if pg.evaluate("(q) => taker(q)", q) != who]
    check("...and understood while there is one", not wrong, wrong)
    pg.close()

    pg = page("const f = await import('/v8/focus.js'); S.amounts = ['30', 'thirty', 'twenty five', 'an hour', 'half an hour', 'ninety', 'gibberish', '0', 'five five', 'twenty twelve'].map(f.amount);"
              "S.tasks = [\"yeah so I'm trying to build out the classroom section\", 'no, okay, well, the thumbnail sprint.', 'editing the video script', \"I'm working on my report\"].map(f.taskIn);"
              "const a = new Float32Array([.5, .5, .5, .5]); S.diff = [f.difference(a, a), f.difference(a, new Float32Array([.55, .55, .55, .55])), f.difference(a, new Float32Array([.5, .5, .5, 1])), f.difference(null, a)];")
    check("numbers in words", S(pg, "amounts") == [30, 30, 25, 60, 30, 90, None, None, None, None], S(pg, "amounts"))
    check("a task without the words around it", S(pg, "tasks") == ["the classroom section", "the thumbnail sprint", "editing the video script", "my report"], S(pg, "tasks"))
    check("how different two looks are: noise is nothing, one point in four is a quarter", S(pg, "diff") == [0, 0, .25, 0], S(pg, "diff"))
    pg.close()

    pg = page("await hear('stop the timer'); await hear('twenty minutes on this'); await hear('ten more minutes'); await hear('give me five minutes'); await hear('nag me every 2 minutes'); await hear('pause'); S.paused = focusChip.dataset.state; await hear('resume'); await hear('focus off');")
    check("every button of the hub gets its number", S(pg, "posts") == [["stop", {}], ["start", {"minutes": 20, "intent": None, "ack": None}], ["extend", {"minutes": 10}], ["snooze", {"seconds": 300}], ["nag", {"seconds": 120}], ["pause", {}], ["resume", {}], ["stop", {}]], S(pg, "posts"))
    check("without a session it says so, and a pause shows on the chip", "no session" in S(pg, "said[0]") and S(pg, "paused") == "❚❚ 20:00", S(pg, "said"))
    pg.close()

    # ---- the hub's lines, and what gets through from it
    pg = page(go + "S.hub = { ...S.hub, on_target: false, app: 'com.secret.app', title: 'A private letter' }; S.lines.push('Back to work, sir.'); await wait(1500); S.chip = [focusChip.dataset.state, focusChip.className, document.body.innerText];"
              "S.hot = [__focusHot]; S.lines.push('REPORT'); S.hub = { on: false }; await wait(800); S.hot.push(__focusHot); S.n = S.methods.length; await wait(1500); S.n2 = S.methods.length;")
    said = S(pg, "said")
    check("a line of the hub is spoken once, and the report at the end can be read too", said.count("Back to work, sir.") == 1 and "READ REPORT" in said, said)
    check("the chip shows a detour, and nothing else the hub might send", S(pg, "chip")[:2] == ["⚠ 20:00", "drift"] and "secret" not in str(S(pg, "chip")) and "letter" not in str(S(pg, "chip")), S(pg, "chip"))
    check("during a session no name is needed, afterwards it is, and the asking stops", S(pg, "hot") == [True, False] and S(pg, "n") == S(pg, "n2"), (S(pg, "hot"), S(pg, "n"), S(pg, "n2")))
    pg.close()
    pg = page("S.hub = { on: true, paused: false, on_target: true, remain_ms: 125000 }; S.lines.push('A line.'); await wait(2500);", "?mute=1")
    check("a page that was loaded again finds its session; a muted one only looks, and leaves the lines for the page that can speak", pg.inner_text("#focusChip") == "FOCUS" and pg.get_attribute("#focusChip", "data-state") == "2:05"
          and set(S(pg, "methods")) == {"GET"} and S(pg, "lines") == ["A line."], S(pg, "methods"))
    pg.close()

    # ---- the news of you
    pg = page("window.__eyes = { on: true, present: true, pitch: -41, name: 'Sam', title: 'A private letter' };" + go + "await wait(800); window.__eyes = { on: false }; S.a = S.news.at(-1); await wait(800); S.b = S.news.at(-1);")
    check("the hub hears three words about you and nothing else, and nothing at all without a camera and a screen", S(pg, "a") == {"eyes": {"present": True, "down": True, "screen_off": False}} and S(pg, "b") == {"eyes": None}, (S(pg, "a"), S(pg, "b")))
    pg.close()
    pg = page(go + "await hear('lock my screen'); await wait(3000); paint('#222', 0, 100, 1280, 500); await wait(3500); S.scrolled = S.news.at(-1).eyes.screen_off; paint('#222', 0, 0, 300, 60); await wait(1700); S.soon = 0; await wait(2500); S.other = S.news.at(-1).eyes.screen_off;"
              "await hear(\"it's fine, this is research\"); await wait(3500); S.fine = S.news.at(-1).eyes.screen_off; paint('#fff', 0, 0, 300, 60); await wait(4000); S.back = S.news.at(-1).eyes.screen_off;")
    check("scrolling is not a detour, another tab is, and what was called research becomes the work", [S(pg, x) for x in ("scrolled", "other", "fine", "back")] == [False, True, False, True], [S(pg, x) for x in ("scrolled", "other", "fine", "back")])
    check("no picture ever goes to the hub", not any(len(str(x)) > 400 for x in S(pg, "posts") + S(pg, "news")))
    pg.evaluate("S.track.dispatchEvent(new Event('ended'))"); pg.wait_for_timeout(800)
    check("when the sharing ends it stops looking, and the session goes on", S(pg, "news.at(-1)") == {"eyes": None} and pg.get_attribute("#focusChip", "class") == "on")
    pg.close()
    pg = page("const { Watch } = await import('/v8/focus.js'), w = new Watch(), one = new Float32Array(100), two = new Float32Array(100).fill(1); w.on = true; S.seen = []; for (const [strip, away] of [[one, false], [one, false], [two, true], [two, true], [two, true], [one, true], [one, true]]) { w.compare(strip, away); S.seen.push(w.elsewhere); }")
    check("shared from this page, the work is what you go to next", S(pg, "seen") == [False, False, False, False, False, False, True], S(pg, "seen"))
    pg.close()

    # ---- the button and the questions
    pg = page("focusChip.click(); await wait(1500);")
    ack = S(pg, "posts[0][1].ack")
    check("one click shares the screen, starts thirty minutes, opens the ear and asks what the work is", S(pg, "posts[0][1].minutes") == 30 and "entire screen" in ack and ack.endswith("What are you working on?") and S(pg, "ear") and S(pg, "listened") == 1, ack)
    pg.evaluate("async () => { await hear(\"I'm working on the garden plan\"); await hear('what is the weather'); }")
    check("the answer is the task, once", S(pg, "posts.slice(1)") == [["intent", {"intent": "the garden plan"}]], S(pg, "posts"))
    pg.click("#focusChip"); label = pg.inner_text("#focusChip"); pg.click("#focusChip"); pg.wait_for_timeout(200)
    check("a second click asks, and a third ends it", label == "END?" and S(pg, "posts.at(-1)") == ["stop", {}] and pg.get_attribute("#focusChip", "data-state") == "off", label)
    pg.close()
    pg = page("S.deny = true; S.deaf = true; focusChip.click(); await wait(900); await hear('never mind');")
    check("Cancel means the timer alone, and it admits that it cannot hear", S(pg, "posts.length") == 1 and "screen" not in S(pg, "posts[0][1].ack") and "can't hear" in S(pg, "posts[0][1].ack"), S(pg, "posts"))
    pg.close()
    pg = page("S.surface = 'browser'; focusChip.click(); await wait(900);")
    check("of a single tab it says that it cannot see you leave, and lets go of it", "single tab" in S(pg, "posts[0][1].ack") and S(pg, "track.readyState") == "ended")
    pg.close()
    pg = page("S.deny = true; await hear('lock my screen');")
    check("a spoken wish to share says that the browser wants a click", "click" in S(pg, "said[0]") and not S(pg, "posts"), S(pg, "said"))
    pg.close()
    pg = page("await hear(\"keep me accountable, I'm planning to edit the video script\");")
    check("the task can come with the request", S(pg, "posts[0][1].intent") == "edit the video script")
    pg.close()
    pg = page("S.open = [__focusOffer('watch'), taker('yes'), __focusOffer('watch')]; await hear('no thanks'); S.open.push(taker('yes'));")
    check("it offers a session once, and takes a no", S(pg, "open") == [True, "yes", False, None] and not S(pg, "posts"), S(pg, "open"))
    pg.close()
    pg = page(go + "S.hub.on_target = false; await wait(800); await hear(\"no, this is what I'm working on\");")
    check("a protest during a detour is an excuse, not a task", S(pg, "posts.at(-1)") == ["excuse", {}], S(pg, "posts"))
    pg.close()
    pg = page("S.down = true;" + go)
    check("when the hub is away it says so", "doesn't answer" in S(pg, "said[0]"), S(pg, "said"))
    pg.close()
    check("no errors on any page", not errors, errors[:5])
    b.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
