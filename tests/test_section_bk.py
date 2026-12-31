#!/usr/bin/env python3
"""Section BK: the code audit of 2.5.2. Requests that can't be read on a connection that stays open, what is never searched for by itself, home said in passing, a yes that couldn't be saved, a cancelled page, and a hub that is
away behind a family's front door. The internet, the brain and the database are stood in for; nothing leaves this machine.

    python3 tests/test_section_bk.py
"""
import json
import os
import socket
import sys
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-bk-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
sys.path.insert(0, SRC)
import tools  # noqa: E402

tools.DATA = os.path.join(WORK, "data")
os.makedirs(tools.DATA, exist_ok=True)
import frontdoor  # noqa: E402
import hands_link  # noqa: E402
import kid_limits  # noqa: E402
import server as S  # noqa: E402
RETRIEVE = S.retrieve                        # (stood in for further down)
import stage_brain  # noqa: E402
import stage_build  # noqa: E402
import stage_page  # noqa: E402
import stage_shelf  # noqa: E402
import web  # noqa: E402
import weblook as W  # noqa: E402
import webguard  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:700]})" if not ok else ""), flush=True)


def until(true, most=10):
    end = time.time() + most
    while time.time() < end:
        if true():
            return True
        time.sleep(.02)
    return False


# ================================================================ 1. a request inside the body of another one
cfg = json.load(open(os.path.join(SRC, "deploy", "config.hub.json"), encoding="utf-8"))
cfg["people"] = ["Sam"]
httpd = webguard.Server(("127.0.0.1", 0), S.Handler)
httpd.cfg = cfg
threading.Thread(target=httpd.serve_forever, daemon=True).start()
sys.stderr = open(os.path.join(WORK, "log"), "w")              # (one line for each request)


def line(raw):
    s = socket.create_connection(("127.0.0.1", httpd.server_port), 5)
    s.sendall(raw)
    got = b""
    try:
        while piece := s.recv(65536):
            got += piece
    except OSError:
        pass
    return got


HOST, KIND = b"Host: 127.0.0.1\r\n", b"Content-Type: application/json\r\n"
INSIDE = b"GET /api/setup HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n"
NEXT = b"GET /api/people HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
LONG = b"Content-Length: %d\r\n" % len(INSIDE)
for what, head in (("a space before the colon", b"Content-Length : %d\r\n" % len(INSIDE)), ("a line that is no header", b"nonsense\r\n" + LONG), ("another odd header in front of the length", b"X : y\r\n" + LONG),
                   ("a header folded over two lines", b"X: y\r\n Transfer-Encoding: chunked\r\n" + LONG), ("a lone carriage return", b"X: a\rContent-Length: %d\r\n" % len(INSIDE))):
    got = line(b"POST /chat HTTP/1.1\r\n" + HOST + KIND + head + b"\r\n" + INSIDE + NEXT)
    check(f"{what}: refused, and what follows is not taken for a request", got.startswith(b"HTTP/1.1 400") and got.count(b"HTTP/1.1 ") == 1 and b"checklist" not in got, got[:300])
got = line(b"GET /api/people HTTP/1.1\r\n" + HOST + b'X-Empty:\r\nCookie: a=b; c=\xc3\xa9\r\nsec-ch-ua: "C";v="1"\r\n\r\n' + NEXT)
check("ordinary headers of every kind are fine", got.count(b"HTTP/1.1 200") == 2, got[:300])
got = line(b"POST /reset HTTP/1.1\r\n" + HOST + KIND + b"Expect: 100-continue\r\nContent-Length: 2\r\n\r\n{}" + NEXT)
check("“may I send it?” before a large body gets its go-ahead, and then the answer", got.startswith(b"HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200") and b'"people"' in got, got[:300])
check("the front door settles that itself and doesn't pass it on", "expect" in frontdoor.HOP and issubclass(frontdoor.Door, webguard.Guard))

# ================================================================ 2. what is not searched for by itself
told, searched, SAYS, FOUND = [], [], ["Quite so, sir."], [[]]
S.brain_call = lambda b, messages, *a, **k: (told.append(messages[-1]["content"]) or SAYS[0], {}, "stop")
S.tools_for = lambda *a, **k: []
S.retrieve = lambda *a, **k: FOUND[0]
S.INDEX.get = lambda: [{"label": "n", "group": "g", "text": "t", "path": "a.md"}]
S.remember_that = lambda *a: None
web.search_and_read = lambda c, q, n=None, chars=None: searched.append(q) or [{"title": "T", "url": "https://t.example", "text": "x"}]
hub = {"people": ["Sam"], "owner": {"name": "Sam", "family_who": [["Riley", "she"], ["Quinn", "he"], ["Will", "he"]]}, "brains": {"network": {"base_url": "http://192.168.1.9:8000/v1", "model": "m", "label": "x"}}, "boot_brain": "network",
       "boot_voice": "", "boot_ears": "", "profiles": {}, "web": {"enabled": True, "firecrawl_key": "fc-1"}}


def goes_out(q, says="Quite so, sir.", notes=()):
    SAYS[0], FOUND[0] = says, list(notes)
    searched.clear()
    S.HISTORY.clear()
    r = S._ask(hub, "Sam", q)
    return list(searched), r["answer"]


OURS = ["Who is playing with Quinn on Saturday?", "How much does Riley's therapy cost?", "What's the latest news on Riley's surgery?", "when is quinn's birthday party", "What is my blood type?", "What’s our alarm code?",
        "Where did I park?", "When does my passport expire?", "What did Will say?", "Can you look up Quinn's appointment?", "What's on Riley's Google calendar today?"]
THEIRS = ["Who won the Super Bowl last year?", "Who will win the election?", "What is the best way to clean my oven?", "How do I get wine out of a carpet?", "How old is Quinn Hughes?", "How many books did Anne Riley write?", "Do I need a visa for Japan?"]
out = [(q, n) for q in OURS for n in ((), (0,)) if goes_out(q, notes=n)[0]]
check("about the family, or something only they can know: nothing is sent to a search engine", not out, out)
out = [q for q in OURS if goes_out(q, "The notes don't mention it.", (0,))[0]]
check("... nor when the brain says that it isn't in the notes", not out, out)
got, answer = goes_out(OURS[3], "[SEARCH: Quinn birthday party]", (0,))
check("... nor when the brain wants to, with a name in it; and it says what to say instead", not got and "search the web for it" in answer, (got, answer))
check("a brain's search without a name in it goes out", goes_out("What should I give Quinn?", "[SEARCH: presents for a chess player]", (0,))[0] == ["presents for a chess player"], searched)
check("asked for in as many words, it is searched for", goes_out("Search the web for Riley's new book")[0], searched)
out = [q for q in THEIRS if not goes_out(q)[0]]
check("questions about the world still go out, also with a name that somebody at home happens to have", not out, out)

check("a story that is to be made up, and one that isn't", all(map(S.is_made_up, ("Tell me a story about a lighthouse", "do you have a joke for me", "write a poem for my wife's birthday")))
      and not any(map(S.is_made_up, ("Do I have a story meeting today?", "Read me a story from my notes", "Tell me a true story about the moon landing"))))

# ================================================================ 3. home, said in passing
places = []
W.where_is = lambda p: places.append(p) or (p, 1, 2)
FILE = os.path.join(tools.DATA, "home.json")


def home_after(said):
    if os.path.exists(FILE):
        os.unlink(FILE)
    places.clear()
    return W.home_said(hub, said), W.home(hub)


check("only the place is kept", [home_after(s)[1] for s in ("I live in Kansas City with my wife and two kids", "We live in Kansas City, Missouri now", "Home is Kansas City, and we love it", "I live in Trinidad and Tobago")]
      == ["Kansas City", "Kansas City, Missouri", "Kansas City", "Trinidad and Tobago"], [home_after(s)[1] for s in ("Home is Kansas City, and we love it",)])
said, home = home_after("My home is Oak Street 12, Kansas City")
check("a street and a number go to nobody, and that is said", "NOT saved" in said and not home and not places, (said, places))
home_after("")
S.remember_that = lambda c, p, q: {"ok": True, "say": "I'll remember that, sir."}
S._ask(hub, "Sam", "Remember that I live in Kansas City, Missouri.")
check("“remember that I live in ...” is for the weather as well", until(lambda: W.home(hub) == "Kansas City, Missouri", 3), W.home(hub))
S.remember_that = lambda *a: None


def away(p):
    places.append(p)
    raise OSError


home_after("")
W.where_is = away
S._ask(hub, "Sam", "Home is Chicago")
time.sleep(.3)
check("a place that couldn't be looked up isn't tried again behind their back, after they were told", places == ["Chicago"] and "could NOT be saved" in told[-1], places)
for reply in ({"data": [{"url": "https://a.example", "title": None}]}, {"data": None}, ["odd"], {"data": {"web": [None, {"title": "no address"}]}}):
    W.languard.open_cloud = lambda *a, reply=reply, **k: __import__("contextlib").nullcontext(__import__("io").BytesIO(json.dumps(reply).encode()))
    try:
        got = W.firecrawl("fc-1", "x", 3)
    except Exception as e:  # noqa: BLE001
        got = repr(e)
    check(f"an answer of the search service in another shape: {json.dumps(reply)[:40]}", isinstance(got, list) and all(x["title"] and x["url"] for x in got), got)
hands_link.STATE["cfg"] = {"web": {"searxng_url": "http://192.168.1.20:8888/"}}
mine = hands_link.search_url("a b")
hands_link.STATE["cfg"] = {"web": {"searxng_url": "http://192.0.2.208:8888"}}
check("the screen takeover searches with the household's own SearXNG, where there is one", mine == "http://192.168.1.20:8888/search?q=a%20b" and "192.0.2" not in hands_link.search_url("a"), mine)

# ================================================================ 8. a story is a story: what happens in it is no claim that anything was done (2.6)
import reflex_link as RX  # noqa: E402
TALE = "The keeper climbed the stairs. He had sent the letter, booked the last boat and locked the door. \"I've turned the lamp off,\" he said, \"and it's done.\""
SAYS[:] = [TALE]
RX.CTX["cfg"] = hub
keep = RX.judge, RX.enabled, S.tools_mod.HOOKS["judge"]
RX.enabled = lambda *a, **k: True
RX.judge = lambda q, a, r=None: {"blocked": True}                          # the reflex at its most suspicious
S.tools_mod.HOOKS["judge"] = [RX._judge_hook]
S.run_with_tools = lambda cfg, person, brain, mode, messages, tl, **k: (TALE, {}, "stop", [], None)
for q in ("tell me a story about a lighthouse.", "told me a story.", "Tell me a story", "Write a poem about a letter"):
    check("a story comes as it was told: " + q, S._ask(hub, "Sam", q)["answer"] == TALE, S._ask(hub, "Sam", q)["answer"])
for q in ("Tell me a joke and turn off the lights", "Write a poem and email it to Riley", "Tell me a story, then lock the door", "Text Riley", "Did the letter go out?"):
    check("an order or a question is still guarded: " + q, S._ask(hub, "Sam", q)["answer"] != TALE)
for q in ("Tell me a joke and wake me at 7", "Can you tell me a story, and also make a note that the milk is out", "Tell me a story and let Riley know dinner is ready", "tell me a joke while you turn off the lights",
          "tell me a story. Lights off.", "did you send the letter? also tell me a joke", "tell me a joke & kill the lights", "tell me a joke and get the garage door"):
    check("... and so is an order said another way: " + q, S._ask(hub, "Sam", q)["answer"] != TALE)
for q in ("tell me a story and make it funny", "tell me a story about a cat and a dog", "tell the kids a story about a keeper who lets the light go out", "write a poem about the sea, and let it rhyme", "tell us a joke, then another one"):
    check("... but this is still only a story: " + q, S._ask(hub, "Sam", q)["answer"] == TALE)
RX.enabled = lambda *a, **k: False
check("without the reflex too", S._ask(hub, "Sam", "Tell me a story")["answer"] == TALE and S._ask(hub, "Sam", "Tell me a joke and turn off the lights")["answer"] != TALE)
for tale in (True, False):
    sent = []
    live = S.Live(lambda kind, text: sent.append(kind), tale=tale)
    for i in range(0, len(TALE), 9):
        live.feed(TALE[i:i + 9])
    live.finish()
    check(f"while it is written: {'a story stays on the screen' if tale else 'a claim is taken back'}", ("reset" in sent) is not tale and "delta" in sent, sent)
RX.judge, RX.enabled, S.tools_mod.HOOKS["judge"] = keep

check("the tab's icon is the same before and after signing in", frontdoor.ICON.strip() == open(os.path.join(SRC, "viewer", "favicon.svg"), encoding="utf-8").read().strip() and "/favicon.svg" in frontdoor.LOGIN_HTML)

# ================================================================ 9. the audit of the whole code (2.6)
import address_link  # noqa: E402
import build  # noqa: E402
import http.client as _hc  # noqa: E402
import http.server as _hs  # noqa: E402
import random  # noqa: E402
import re as _re  # noqa: E402
import speech_text  # noqa: E402
import store  # noqa: E402
import wordcut  # noqa: E402


def quick(fn, most):
    t = time.time()
    fn()
    return time.time() - t < most


digits = "3." + "14159265358979" * 400
check("5,000 digits in an answer don't hold up the hub", quick(lambda: speech_text.for_ear(digits), 1.5) and speech_text.for_ear("71°F, 1,5 km, 12.5 kWh and 7 mph") ==
      "71 degrees Fahrenheit, 1,5 kilometers, 12.5 kilowatt hours and 7 miles per hour", speech_text.for_ear("71°F, 1,5 km, 12.5 kWh and 7 mph"))
check("... nor many spaces or many ands", quick(lambda: (S.NO_SOURCE_RE.sub("", " " * 9000), S.AND_DO_RE.search("and " * 3000), S.TOOL_CITE_RE.sub("", "\n" * 9000), address_link._TAIL.sub("", " " * 9000)), 1.5))

rnd, bits = random.Random(5), ["garden", "plan", "garden plan", "café", "борщ", "борщевик", "買い物", "v2", "c++", "a.b", "...", "-", "the", " "]
same = True
for _ in range(300):
    titles = {build.norm(" ".join(rnd.choices(bits, k=rnd.randint(1, 3)))): i for i in range(rnd.randint(1, 8))}
    texts = [build.norm(rnd.choice([" ", ""]).join(rnd.choices(bits, k=rnd.randint(0, 20)))) for _ in range(8)]
    slow = [(i, j) for i, low in enumerate(texts) for t, j in titles.items() if j != i and len(t) >= 4 and _re.search(r"(?<![a-z0-9])" + _re.escape(t) + r"(?![a-z0-9])", low)]
    same = same and slow == build.mentions(titles, texts)
check("the notes that name each other are found as before ...", same)
many = {f"note {i} {w}": i for i, w in enumerate(["lamp", "boiler", "garden"] * 500)}
check("... and 1,500 of them in a moment", quick(lambda: build.mentions(many, [f"this is note {i} lamp and more words " * 5 for i in range(1500)]), 6))
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "index.json")
    build.write_whole(p, "old")
    os.chmod(p, 0o640)
    build.write_whole(p, "a", "b")
    check("the index is replaced whole, with the rights it had", open(p).read() == "ab" and os.stat(p).st_mode & 0o777 == 0o640 and os.listdir(d) == ["index.json"])

check("words of any script", wordcut.words("Garden plan's v2, snake_case") == ["garden", "plan", "s", "v2", "snake", "case"] and wordcut.words("Küche: 2 Lampen") == ["kuche", "2", "lampen"]
      and wordcut.words("買牛奶。") == ["買牛", "牛奶"] and wordcut.words("Молоко, ёлка") == ["молоко", "елка"] and wordcut.words("किताब पढ़ो")[0] == "किताब")
import collections  # noqa: E402
SHELF = [dict(id=i, label=a, text=b, title_terms=set(S.terms(a)), body=collections.Counter(S.terms(b)), title_low=a.lower()) for i, (a, b) in enumerate([
    ("Котёл", "Мастер по отоплению приходит в октябре"), ("鍋爐", "暖氣系統維修人員每年十月會來檢查"), ("Kühlschrank", "Der Filter wird im März gewechselt"), ("Garden", "Tomatoes in May")])]
for q, n in (("когда придёт мастер по отоплению?", 0), ("暖氣維修人員什麼時候來？", 1), ("wann ist der filter im kuhlschrank dran", 2), ("when do the tomatoes go in the garden", 3)):
    check("a question finds its note: " + q, RETRIEVE(q, SHELF) == [n], RETRIEVE(q, SHELF))
check("a note's name fits on a disk", len(wordcut.title("請" * 200).encode()) <= 180 and wordcut.title("Garden plan") == "Garden plan" and len((web.slug("😀" * 80) + ".md").encode()) < 250)
check("\"ok, but don't\" in another language is no yes", not S.tools_mod.is_yes("ok, но не отправляй", "text Riley") and S.tools_mod.is_yes("yes, text Riley", "text Riley") and S.tools_mod.is_yes("yes, Анна", "call Анна"))

with tempfile.TemporaryDirectory() as d:
    data, S.tools_mod.DATA = S.tools_mod.DATA, d
    got = []
    for damaged in ('{"half', "\0" * 50, "null", '"x"', "[1]"):
        with open(os.path.join(d, "x.json"), "w") as f:
            f.write(damaged)
        got.append(S.tools_mod.load_json("x.json", {}))
    S.tools_mod.DATA = data
    check("a damaged file counts as none", got == [{}] * 5, got)
was_tz = os.environ.get("TZ")
os.environ["TZ"] = "America/Chicago"
time.tzset()
at = lambda *a: time.mktime(a + (0,) * (6 - len(a)) + (0, 0, -1))  # noqa: E731
check("a daily briefing stays at 7 when the clocks change", all(S.tools_mod.same_time_again(at(2027, m, d, 7), at(2027, m, d, 7, 1)) == at(2027, m, d + 1, 7) for m, d in ((3, 13), (11, 6), (6, 1))))
check("... also after some days off, and tomorrow is tomorrow", S.tools_mod.same_time_again(at(2027, 3, 10, 7), at(2027, 3, 17, 9)) == at(2027, 3, 18, 7) and S.tools_mod._at(at(2027, 3, 13, 23, 30), 1, 9, 0) == at(2027, 3, 14, 9))
os.environ.pop("TZ") if was_tz is None else os.environ.update(TZ=was_tz)
time.tzset()

with tempfile.TemporaryDirectory() as d:
    kept = {k: store.S[k] for k in ("trees", "local", "remote", "epoch", "manifest_due", "manifest_saved", "manifest_epoch")}
    wrote, real = [], store._write_json_private
    store._write_json_private = lambda p, o: wrote.append(1)
    store.S.update(trees={"data": d}, local={}, remote={}, epoch=1, manifest_due=True, manifest_saved=0.0, manifest_epoch=None)
    for _ in range(3):
        store._save_manifest()
        store.S["manifest_saved"] = 0.0
    once = len(wrote)
    store.S["epoch"] = 2
    store._save_manifest()
    store._write_json_private = real
    store.S.update(kept)
    check("what the database last got is written down once, and again only when it changed", once == 1 and len(wrote) == 2, (once, len(wrote)))


class _Odd(webguard.Guard, _hs.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    @webguard.always_answers
    def do_GET(self):
        raise TypeError("nobody thought of this")


_srv = webguard.Server(("127.0.0.1", 0), _Odd)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
_got, _err = [], sys.stderr
sys.stderr = open(os.devnull, "w")
for path in ("/x", "/%00"):
    c = _hc.HTTPConnection("127.0.0.1", _srv.server_address[1], timeout=10)
    c.request("GET", path)
    _got.append(c.getresponse().status)
    c.close()
sys.stderr = _err
_srv.shutdown()
check("what nobody thought of gets an answer too, and so does an address with a zero in it", _got == [500, 400], _got)

# ================================================================ 4. a yes that could not be saved
Q = {"id": "quinn", "name": "Quinn", "role": "child"}
SAM = {"id": "sam", "name": "Sam", "role": "adult"}
frontdoor.tell_copy = lambda *a: heard.append(a[:2])


class Store:
    away = True

    def limits(self, m):
        return {}

    def set_limits(self, *a):
        if self.away:
            raise OSError("the database is away")


heard, st = [], Store()
frontdoor.ASKS["x"] = {"member": "quinn", "feature": kid_limits.CAN_ASK[0] if isinstance(kid_limits.CAN_ASK, (list, tuple)) else sorted(kid_limits.CAN_ASK)[0], "what": "", "t": time.time()}
first = frontdoor.answer_child({"members": [SAM, Q]}, st, SAM, "x", True)
st.away = False
check("a yes that couldn't be saved is no yes: nobody is told, and the question still stands", first[1] == 503 and not heard and len(frontdoor.asks()) == 1, (first, heard))
check("... and the next yes counts", frontdoor.answer_child({"members": [SAM, Q]}, st, SAM, "x", True) == ({"ok": True}, 200) and not frontdoor.asks())

# ================================================================ 5. a page that was cancelled
stage_build.HOST["problem"] = lambda: None
kept = []
stage_shelf.put = lambda *a: kept.append(a[1])


def slowly(build, *a, on_text=None, stop=None, **k):
    for i in range(2000):
        if stop():
            return {"text": "x", "stop": "cancelled", "error": None, "ended": False, "usage": {}}
        on_text(f"<p>row {i}</p>")
        time.sleep(.002)


stage_brain.ask = slowly
page = stage_page.PAGES[stage_page.rebuild(b"\xff\xd8", "")[0]["id"]]
until(lambda: len(page.html) > 400)
page.stop = True
check("half a page that was cancelled is not put on the shelf as a finished one", until(lambda: page.status != "building") and page.status == "error" and "Stopped" in page.message and not kept, (page.status, kept))

# ================================================================ 6. the hub is away, and a family's front door says so
VIEW = os.path.join(SRC, "viewer")
state = {"away": True, "asked": 0}


class Door(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=VIEW, **k)

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/":
            code, kind, body = 200, "text/html", b"<!doctype html><meta charset=utf-8><body><script type=module src=/v8/tray.js></script>"
        elif self.path.startswith(("/lab/", "/film/film")):
            state["asked"] += 1
            code, kind = (502, "application/json") if state["away"] else (200, "application/json")
            body = json.dumps({"error": "Sam's Jarvis isn't answering right now.", "code": "jarvis_down"} if state["away"] else {"id": "a" * 12, "status": "live", "title": "A pendulum", "say": "There."}).encode()
        else:
            return super().do_GET()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


text = {f: open(os.path.join(VIEW, f), encoding="utf-8").read() for f in ("v8/lab.js", "v8/bench.js", "v8/film.js", "v8/tray.js", "v8/stage-host.js", "film-open.html")}
check("every page that follows slow work knows that answer", all("status === 502" in t for t in text.values()), [f for f, t in text.items() if "status === 502" not in t])
try:
    from playwright.sync_api import sync_playwright
    exe = next((x for x in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/google-chrome-stable") if os.path.isfile(x)), None)
    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
except Exception as e:  # noqa: BLE001
    browser = None
    print(f"      (not tried in a browser: {e.__class__.__name__})")
if browser:
    door = ThreadingHTTPServer(("127.0.0.1", 0), Door)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    pg = browser.new_page()
    pg.goto(f"http://127.0.0.1:{door.server_port}/")
    pg.wait_for_function("window.__tray")
    pg.evaluate("window.S = []; window.__jarvis = { say: (t) => S.push(t) }; void __tray.carry({ kind: 'lab', seg: 'sim', name: 'simulation', id: 'aaaaaaaaaaaa', title: 'A pendulum', open() {} })")
    until(lambda: state["asked"] >= 2)
    check("a card waits for the hub instead of saying that the work is lost", pg.evaluate("S.length") == 0 and pg.query_selector("#j-tray .carried"), pg.evaluate("S"))
    state["away"] = False
    pg.wait_for_function("S.length")
    check("... and says that it is ready", "is ready" in pg.evaluate("S[0]"), pg.evaluate("S"))
    state.update(away=True, asked=0)
    pg.goto(f"http://127.0.0.1:{door.server_port}/film-open.html?id=aaaaaaaaaaaa")
    until(lambda: state["asked"] >= 1)
    pg.wait_for_function("document.getElementById('line').textContent.startsWith('Waiting')")
    state["away"] = False
    pg.wait_for_function("document.querySelector('video')", timeout=9000)
    check("a film's own page waits, too", pg.evaluate("document.getElementById('title').textContent") == "A pendulum")
    browser.close()
    playwright.stop()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.stdout.flush()
os._exit(0 if all(RESULTS) else 1)
