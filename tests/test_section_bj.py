#!/usr/bin/env python3
"""Section BJ: looking things up without a search server (weblook.py): the weather from a forecast, home said aloud, a Firecrawl key, Wikipedia; and which questions go there.
The internet and the brain are stood in for; nothing leaves this machine.

    python3 tests/test_section_bj.py
"""
import datetime
import email.message
import email.utils
import gzip
import io
import json
import os
import shutil
import sys
import stat
import tempfile
import threading
import time
import types
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["TZ"] = "America/Chicago"
time.tzset()
TMP = tempfile.mkdtemp(prefix="hearth-bj-")
import tools  # noqa: E402

tools.DATA = TMP
import health_link  # noqa: E402
import hub_settings as HS  # noqa: E402
import server as S  # noqa: E402
import team_link  # noqa: E402
import web  # noqa: E402
import weblook as W  # noqa: E402

results = []


def check(what, yes, more=""):
    results.append(bool(yes))
    print(("PASS " if yes else "FAIL ") + what + ("" if yes else f"  {more}"))


def fails(kind, fn, *a):
    try:
        fn(*a)
    except kind as e:
        return str(e) or "yes"
    return ""


# ---------------------------------------------------------------- which questions are about the weather
YES = ["What's the weather?", "what's the weather like tomorrow", "Will it rain on Friday?", "Do I need an umbrella today?", "Is it cold in New York?", "how hot will it be this weekend", "weather in chicago tomorrow",
       "What's the temperature outside?", "forecast for Tuesday", "Is it going to snow tonight?", "Give me the weather for the week"]
NO = ["What's the temperature in the living room?", "Is it cold in the basement?", "sales forecast for 2027", "Who invented the weather forecast?", "How does snow form?", "Turn on the heat if it's cold outside", "Remind me to check the weather tomorrow",
      "What temperature should the oven be?", "What was the weather yesterday?", "Simulate the weather on Mars", "Write a story about a rainy day", "Is the soup hot?", "Is the weather sensor online?", "What time is it?", "Text Sam that it will rain today", "play some rain sounds tonight"]
check("asked about the weather", all(W.is_weather(q) for q in YES), [q for q in YES if not W.is_weather(q)])
check("not asked about it", not any(W.is_weather(q) for q in NO), [q for q in NO if W.is_weather(q)])
for q, want in (("What's the weather in Kansas City, Missouri tomorrow?", "Kansas City, Missouri"), ("Will it rain on Friday?", "Home"), ("weather in chicago tomorrow", "chicago"), ("is it cold in new york?", "new york"),
                ("weather for this weekend", "Home"), ("Do I need an umbrella in the morning", "Home"), ("forecast for Tuesday", "Home")):
    check("the place: " + q, W.place_of(q, "Home") == want, W.place_of(q, "Home"))
tue = datetime.date(2026, 12, 29)
D = lambda *n: {tue + datetime.timedelta(days=i) for i in n}  # noqa: E731
for q, want in (("what's the local weather?", D(0, 1)), ("weather tomorrow", D(1)), ("will it rain on Friday?", D(3)), ("weather this weekend", D(4, 5)), ("the weather this week", None), ("7 day forecast", None), ("do I need a coat tonight", D(0))):
    check("the days: " + q, W.wanted(q, tue) == want, W.wanted(q, tue))

# ---------------------------------------------------------------- the forecast, from a stand-in
asked, answers, heads, follows, slow = [], {}, {}, [], {"s": 0}


class Said(io.BytesIO):
    pass


def cloud(req, seconds, reason="", follow=()):
    asked.append(req); follows.append(tuple(follow))
    time.sleep(slow["s"])
    for k, v in answers.items():
        if k in req.full_url:
            h = email.message.Message()
            for a, b in heads.get(k, {}).items():
                h[a] = b
            if isinstance(v, int):
                raise urllib.error.HTTPError(req.full_url, v, "no", h, io.BytesIO(b'{"error":"agents: sign up at https://example.com"}'))
            r = Said(v if isinstance(v, bytes) else json.dumps(v).encode()); r.headers = h
            return r
    raise urllib.error.URLError("not in this test")


real_cloud = W.languard.open_cloud
W.languard.open_cloud = cloud
now = datetime.datetime(2026, 12, 29, 21, 0).astimezone()


def hour(h, temp, wet=None, six=None, sky="rain", at=now):
    t = (at + datetime.timedelta(hours=h)).astimezone(datetime.timezone.utc)
    d = {"instant": {"details": {"air_temperature": temp, "relative_humidity": 50, "wind_speed": 5}}}
    for k, v in (("next_1_hours", wet), ("next_6_hours", six)):
        if v is not None:
            d[k] = {"summary": {"symbol_code": sky}, "details": {"precipitation_amount": v}}
    return {"time": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "data": d}


words = W.told("Here", {"properties": {"timeseries": [hour(h, 0, wet=1.0, six=6.0) for h in range(0, 9)] + [hour(9, 10, six=4.0, sky="clearsky_day"), hour(15, 20, six=0.0, sky="clearsky_day")]}}, now)
check("now, in both units", "Now: 32 °F (0 °C), rain" in words and "wind 11 mph" in words, words)
check("rain is not counted twice", "3.0 mm" in words and "10.0 mm" in words, words)
check("lowest and highest of a day", "Wednesday 30 December: clear, low 32 °F (0 °C), high 68 °F (20 °C)" in words, words)
short = W.told("Here", {"properties": {"timeseries": [hour(h, 0, six=0.0) for h in range(0, 100, 6)]}}, now, D(0, 1))
check("only the days that were asked for, and whose forecast it is", "Tuesday" in short and "Wednesday" in short and "Thursday" not in short and "MET Norway" in short, short)

KC = {"query": {"pages": {"1": {"title": "Chiefs", "index": 1}, "2": {"title": "Kansas City", "index": 2, "coordinates": [{"lat": 39.0997, "lon": -94.5783, "globe": "earth"}]}}}}
real_now = datetime.datetime.now().astimezone()
answers.update({"wikipedia.org": KC, "met.no": {"properties": {"timeseries": [hour(0, 1, wet=0, six=0, at=real_now)]}}})
heads["met.no"] = {"Expires": "Fri, 01 Jan 2027 00:00:00 GMT", "Last-Modified": "Tue, 29 Dec 2026 20:00:00 GMT"}
cfg = {"web": {"enabled": True, "home_location": "Kansas City"}}
page = W.weather(cfg, "what's the weather?")
check("the weather at home", page[0]["title"] == "Weather for Kansas City (MET Norway)" and "lat=39.1&lon=-94.58" in asked[-1].full_url, asked[-1].full_url)
n = len(asked)
W.weather(cfg, "will it snow tomorrow?")
check("asked again, it comes from what was kept", len(asked) == n)
for v in W.KEPT.values():
    v[0] = time.time() - 1
was, answers["met.no"] = answers["met.no"], 304
again = W.weather(cfg, "what's the weather?")
check("later it only asks whether something is new", asked[-1].get_header("If-modified-since") == heads["met.no"]["Last-Modified"] and again[0]["text"].startswith("Forecast for Kansas City"), dict(asked[-1].header_items()))
answers["met.no"] = was
check("the program says which it is, and nobody's name", all(r.get_header("User-agent") == "HearthHub/2.5" + (" reclaimednode.com" if "met.no" in r.full_url else "") for r in asked))
check("without a place it says what is missing", "where home is" in fails(RuntimeError, W.weather, {}, "what's the weather?"))
check("the example of old settings files is nobody's home", W.home({"web": {"home_location": "Springfield, IL"}}) == "" and W.home(cfg) == "Kansas City")

# ---------------------------------------------------------------- MET Norway's terms: how long a forecast is kept, and what happens when they say no
FILE = os.path.join(TMP, W.MET_FILE)
T0 = float(int(time.time()))
clock = [T0]
W.time = types.SimpleNamespace(time=lambda: clock[0])          # only for weblook.py: hours pass at once
date = lambda t: email.utils.formatdate(t, usegmt=True)  # noqa: E731
fresh = answers["met.no"]
URL = W.MET + "lat=39.1&lon=-94.58"


def restart():
    """What is only in memory is gone."""
    with W._keep:
        W.KEPT.clear(); W.PAUSE.update(until=0, code=0); W._READ["from"] = None


def begin(expires, answer=fresh, **more):
    """A hub that has never asked."""
    if os.path.exists(FILE):
        os.unlink(FILE)
    restart(); clock[0] = T0
    answers["met.no"], heads["met.no"] = answer, dict({"Expires": date(T0 + expires), "Last-Modified": date(T0 - 60)}, **more)


def met():
    return [q for q in asked if "met.no" in q.full_url]


def ask(after=None, q="what's the weather?"):
    """-> how many times MET was asked for it, and what was said."""
    if after is not None:
        clock[0] = T0 + after
    was_ = len(met())
    try:
        page_ = W.weather(cfg, q)[0]; text = page_["text"] + page_.get("add", "")
    except Exception as e:  # noqa: BLE001
        text = f"{type(e).__name__}: {e}"
    return len(met()) - was_, text


begin(32 * 60)
check("the first question asks", ask(0)[0] == 1 and met()[-1].get_header("If-modified-since") is None)
check("Expires in 32 minutes: kept 3 hours all the same", ask(3600)[0] == 0 and ask(3 * 3600 - 60)[0] == 0)
answers["met.no"] = 304
got = ask(3 * 3600 + 1)
check("after 3 hours it asks whether something is new", got[0] == 1 and met()[-1].get_header("If-modified-since") == date(T0 - 60) and got[1].startswith("Forecast for Kansas City"), got)
check("and nothing new counts for 3 hours again", ask(6 * 3600 - 60)[0] == 0 and ask(6 * 3600 + 60)[0] == 1)
begin(5 * 3600); ask(0)
check("a later Expires counts", ask(5 * 3600 - 60)[0] == 0 and ask(5 * 3600 + 1)[0] == 1)
begin(90 * 3600); ask(0)
check("but no longer than a day", ask(24 * 3600 - 60)[0] == 0 and ask(24 * 3600 + 1)[0] == 1)
begin(0, **{"Expires": "soon"}); ask(0)
check("an Expires that can't be read: 3 hours", ask(3 * 3600 - 60)[0] == 0 and ask(3 * 3600 + 1)[0] == 1)

begin(32 * 60); ask(0)
check("the file is for its owner only", stat.S_IMODE(os.stat(FILE).st_mode) == 0o600, oct(os.stat(FILE).st_mode))
restart()
check("kept across a restart", ask(3600)[0] == 0 and ask(3 * 3600 - 60)[0] == 0)
restart(); answers["met.no"] = 304
got = ask(3 * 3600 + 1)
check("and what it was asked with, too", got[0] == 1 and met()[-1].get_header("If-modified-since") == date(T0 - 60) and got[1].startswith("Forecast for"), got)
good = json.load(open(FILE))
row = good["kept"][URL]
check("nothing but forecasts is in it", set(good) == {"pause", "kept"} and set(good["kept"]) == {URL})
hurt = {"no JSON": b"{\"kept\": {", "nothing": b"", "no text": b"\xff\xfe\x00", "a list": b"[]", "another kind": b'{"kept": 5, "pause": "x"}', "a deep one": b"[" * 200000,
        "a row that is too short": {URL: row[:2]}, "a forecast without hours": {URL: [row[0], {"properties": {}}, row[2], row[3]]}, "a time that is a word": {URL: ["x", *row[1:]]},
        "good for years": {URL: [T0 + 1e9, *row[1:]]}, "from the future": {URL: [*row[:3], T0 + 1e9]}, "a header with a second line": {URL: [row[0], row[1], "a\nX: b", row[3]]},
        "another address": {"https://example.com/": row}}
for what, v in hurt.items():
    begin(32 * 60)
    open(FILE, "wb").write(v if isinstance(v, bytes) else json.dumps({"kept": v}).encode())
    got = ask(0)
    check("a damaged file does no harm: " + what, got[0] == 1 and got[1].startswith("Forecast for Kansas City") and set(json.load(open(FILE))["kept"]) == {URL}, got)
begin(32 * 60); os.mkdir(FILE)
got = ask(0)
check("nor does one that can't be written", got[0] == 1 and got[1].startswith("Forecast for") and ask(60)[0] == 0, got)
os.rmdir(FILE); [os.unlink(os.path.join(TMP, f)) for f in os.listdir(TMP) if f.startswith(W.MET_FILE)]
begin(32 * 60); ask(0); restart(); clock[0] = T0 + 40 * 3600
W.weather(cfg, "what's the weather in Kansas City?"); answers["wikipedia.org"], KC2 = {"query": {"pages": {"3": {"title": "Chicago", "index": 1, "coordinates": [{"lat": 41.9, "lon": -87.6}]}}}}, answers["wikipedia.org"]
W.weather(cfg, "what's the weather in Chicago?"); two = set(json.load(open(FILE))["kept"])
clock[0] += 40 * 3600; W.weather(cfg, "what's the weather in Chicago?")
check("old ones are removed from the file", len(two) == 2 and len(json.load(open(FILE))["kept"]) == 1, two)
answers["wikipedia.org"] = KC2; W.KEPT.clear()

for code, rest in ((429, 1800), (403, 3 * 3600)):
    begin(32 * 60); ask(0)
    answers["met.no"] = code
    at = 3 * 3600 + 1
    got = ask(at)
    check(f"{code}: the kept forecast is used and says its time", got[0] == 1 and got[1].startswith("Forecast for Kansas City") and "This forecast is from " + W._clock(T0) in got[1], got)
    check(f"{code}: not asked again during the pause, for no place", ask(at + rest - 60)[0] == 0 and ask(at + 60)[0] == 0 and fails(RuntimeError, W.forecast, W.MET + "lat=1&lon=2") and len(met()) and "lat=1&" not in met()[-1].full_url)
    restart()
    check(f"{code}: nor after a restart", ask(at + 120)[0] == 0)
    answers["met.no"] = fresh
    got = ask(at + rest + 1)
    check(f"{code}: asked again after it, and all is as before", got[0] == 1 and "This forecast is from" not in got[1], got)
    begin(32 * 60, code)
    got = ask(0)
    check(f"{code} and nothing kept: said plainly", got[0] == 1 and got[1].startswith("RuntimeError: MET Norway") and str(code) in got[1] and W._clock(T0 + rest) in got[1] and len(got[1]) < 174, got)
    check(f"{code}: and the next question isn't sent", ask(60)[0] == 0)
    can, W_can = S.web_mod.can_search, S.weather_pages(cfg, "what's the weather?")
    S.web_mod.can_search = lambda c: True
    check(f"{code}: with a search, the search does it; without one, it says why", S.weather_pages(cfg, "what's the weather?") == ([], "") and "could not be read" in W_can[1] and str(code) in W_can[1], W_can)
    S.web_mod.can_search = can
begin(32 * 60); ask(0); answers["met.no"] = 429
check("a kept forecast that is too old is not used", ask(12 * 3600 + 1)[1].startswith("RuntimeError"))
begin(32 * 60, 429, **{"Retry-After": "7200"}); ask(0)
check("a longer wait that they ask for counts", ask(7200 - 60)[0] == 0 and ask(7200 + 1)[0] == 1)
begin(32 * 60, 429, **{"Retry-After": "9" * 9}); ask(0)
check("but no longer than a day", W.PAUSE["until"] == T0 + 86400)
begin(32 * 60, 500); ask(0)
check("another fault is no pause", W.PAUSE["until"] == 0 and ask(1)[0] == 1)

begin(32 * 60); W.where_is("Kansas City"); slow["s"], was_, said_ = 0.3, len(met()), []
many = [threading.Thread(target=lambda: said_.append(W.weather(cfg, "what's the weather?")[0]["text"])) for _ in range(5)]
[t.start() for t in many]; [t.join() for t in many]
check("five questions at once: one request", len(met()) - was_ == 1 and len(said_) == 5 and all(t.startswith("Forecast for") for t in said_), len(met()) - was_)
begin(32 * 60, 429); was_, no = len(met()), []
many = [threading.Thread(target=lambda: no.append(fails(RuntimeError, W.weather, cfg, "what's the weather?"))) for _ in range(5)]
[t.start() for t in many]; [t.join() for t in many]
check("five at once and a no: one request", len(met()) - was_ == 1 and len(no) == 5 and all(no), len(met()) - was_)
slow["s"] = 0

begin(32 * 60, gzip.compress(json.dumps(fresh).encode()), **{"Content-Encoding": "gzip"})
got = ask(0)
check("gzip is asked for and unpacked", got[1].startswith("Forecast for Kansas City") and met()[-1].get_header("Accept-encoding") == "gzip" and all(not q.has_header("Accept-encoding") for q in asked if "met.no" not in q.full_url), got)
for what, v, head in (("too large once it is unpacked", gzip.compress(b"[" + b" " * (W.MOST + 10) + b"]"), "gzip"), ("too large as it is", b"[" + b" " * (W.MOST + 10) + b"]", ""), ("not packed at all", b"hello", "gzip"),
                      ("broken off", gzip.compress(json.dumps(fresh).encode())[:-20], "gzip")):
    begin(32 * 60, v, **{"Content-Encoding": head})
    got = ask(0)
    check("refused: " + what, got[0] == 1 and got[1].startswith("ValueError: the answer") and not [k for k in W.KEPT if k.startswith(W.MET)], got)
check("only MET Norway's own redirects may be followed, and nobody else's", all(f == (("met.no",) if "met.no" in q.full_url else ()) for q, f in zip(asked, follows)))

# the real door (languard.open_cloud), with only the line behind it stood in for
begin(32 * 60)
G, went = W.languard, []
pinned, checked, logged = G._open_pinned, G._check_cloud, G._log
G._check_cloud = lambda url: None
G._log = lambda *a, **k: None


def line(leads):
    def open_(opener, req, timeout, rule):
        went.append(req.full_url)
        if req.full_url in leads:
            raise G._Redirect(302, leads[req.full_url])
        r = Said(json.dumps(fresh).encode()); r.headers = email.message.Message()
        return r
    return open_


W.languard.open_cloud = real_cloud
try:
    G._open_pinned = line({URL: "https://eu.api.met.no/x"})
    check("a redirect within met.no is followed", W.forecast(URL)[0] == fresh and went == [URL, "https://eu.api.met.no/x"], went)
    for bad in ("https://example.com/x", "https://met.no.example.com/x", "https://notmet.no/x"):
        restart(); os.path.exists(FILE) and os.unlink(FILE); went.clear()
        G._open_pinned = line({URL: bad})
        check("one to another host is refused: " + bad, "refused a 302" in fails(G.NotLocal, W.forecast, URL) and went == [URL], went)
finally:
    G._open_pinned, G._check_cloud, G._log = pinned, checked, logged
    W.languard.open_cloud = cloud

at = datetime.datetime(2026, 12, 30, 9, 0).astimezone()
old = {"properties": {"timeseries": [hour(h, h, wet=0, six=0, at=at) for h in range(0, 48)]}}
for h, m, want in ((3, 0, 3), (2, 59, 2), (3, 20, 3), (11, 40, 11)):
    got = W.told("Here", old, at + datetime.timedelta(hours=h, minutes=m)).split("Now: ")[1].split(" °F (")[1].split(" ")[0]
    check(f"a forecast read {h} h {m:02} min ago shows the right hour as Now", got == str(want), got)

begin(32 * 60); restart(); W.time = time
heads["met.no"] = {}
os.path.exists(FILE) and os.unlink(FILE)

# ---------------------------------------------------------------- home said aloud
for q in ("home is where the heart is", "Is my home in Kansas?", "I live in a small house", "who lives in Kansas City?", "my home is a mess"):
    check("not a place to keep: " + q, W.home_said(cfg, q) == "" and not os.path.exists(os.path.join(TMP, "home.json")))
said = W.home_said({"web": {}}, "Remember that I live in Kansas City, Missouri.")
check("home said aloud is kept, for this person, without touching the settings", "Just saved" in said and W.home({"web": {}}) == "Kansas City, Missouri", said)
check("said again, it isn't written again", "is saved as" in W.home_said({"web": {}}, "home is Kansas City, Missouri"))
check("home changed in the settings after that: the settings count", W.home({"web": {"home_location": "Chicago"}}) == "Chicago")
W.KEPT.clear(); answers["wikipedia.org"] = {"query": {}}
check("a place that isn't found is not kept, and that is said", "NOT saved" in W.home_said({"web": {}}, "home is Nowhereville") and W.home({"web": {}}) == "Kansas City, Missouri")
os.unlink(os.path.join(TMP, "home.json"))

# ---------------------------------------------------------------- a search without a search server
KEY = {"web": {"firecrawl_key": "fc-1234567890abcdef"}}
WIKI = {"web": {"wikipedia": True}}
answers.clear(); W.KEPT.clear()
answers.update({"firecrawl.dev": {"success": True, "data": {"web": [{"url": "https://a.example/x", "title": "A", "description": "one  two"}, {"url": "javascript:1", "title": "B"}]}},
                "wikipedia.org": {"query": {"search": [{"title": "Hamlet", "snippet": "<span>a &amp; b</span>"}]}}})
n = len(asked)
check("nothing is on by itself", not web.can_search({}) and not web.can_search({"web": {"enabled": True, "wikipedia": False}}) and "not set up" in fails(RuntimeError, web.search, {}, "x") and len(asked) == n)
got = web.search(KEY, "news about hamlet")
check("with a key", got == [{"title": "A", "url": "https://a.example/x", "snippet": "one two"}] and asked[-1].get_header("Authorization") == "Bearer fc-1234567890abcdef", got)
kid = {"web": KEY["web"], "owner": {"role": "child"}}
got = web.search(kid, "Who wrote Hamlet?")
check("a child's copy: Wikipedia, never the search without a strict filter", got[0]["url"] == "https://en.wikipedia.org/wiki/Hamlet" and "wikipedia" in asked[-1].full_url, got)
got = web.search(WIKI, "Who wrote Hamlet?")
check("Wikipedia alone", got[0]["snippet"] == "a & b" and "srsearch=wrote+Hamlet" in asked[-1].full_url, asked[-1].full_url)
check("news isn't looked up in an encyclopedia", "no news" in fails(RuntimeError, web.search, WIKI, "the latest news about Apple"))
answers["firecrawl.dev"] = 429
got = web.search(KEY, "Who wrote Macbeth?")
check("used up: Wikipedia", "wikipedia.org" in got[0]["url"])
n = len(asked); web.search(KEY, "Who wrote Othello?")
check("and it isn't asked again for a while", len(asked) == n + 1)
row = health_link.search(KEY)
check("Health says so, in our words", row["state"] == "warn" and "used up" in row["detail"] and "sign up" not in json.dumps(row), row)
W.REST.update(until=0, why="", key="")
check("Health: on, and off", health_link.search(WIKI)["state"] == "ok" and health_link.search({"web": {}})["state"] == "off")
check("the team can search with it", team_link.can_search(dict(KEY, x=1)) and not team_link.can_search({"web": {"enabled": False, "wikipedia": True}, "x": 1}) and not team_link.can_search({"web": {"searxng_url": "http://192.0.2.208:8888"}, "x": 1}))

# ---------------------------------------------------------------- the settings
answers["firecrawl.dev"] = {"data": {"web": []}}
answers["wikipedia.org"] = {"query": {"pages": KC["query"]["pages"], "search": [{"title": "Hamlet", "snippet": ""}]}}
conf = os.path.join(TMP, "config.json")
json.dump({"web": {"enabled": False, "searxng_url": "", "home_location": "Springfield, IL"}}, open(conf, "w"))
ok, said, _ = HS.apply(conf, "search", {"home": "Kansas City, Missouri", "key": "fc-abc", "url": "", "wiki": True})
c = json.load(open(conf))["web"]
check("tried, saved and switched on", ok and "Firecrawl accepted the key" in said and "home is Kansas City" in said and c["enabled"] and c["wikipedia"] is True and c["firecrawl_key"] == "fc-abc", (said, c))
v = next(i for i in HS.view({"web": c}) if i["id"] == "search")
check("the page never gets the key back, and has the steps and the link", v["on"] and "fc-abc" not in json.dumps(v) and len(v["steps"]) == 3 and v["link"][1].startswith("https://www.firecrawl.dev/"), v)
check("the old example isn't shown as somebody's home", next(f["value"] for f in next(i for i in HS.view({"web": {"home_location": "Springfield, IL"}}) if i["id"] == "search")["fields"] if f["key"] == "home") == "")
answers["firecrawl.dev"] = 401
ok, said, _ = HS.apply(conf, "search", {"home": "", "key": "fc-bad", "url": "", "wiki": False})
check("a refused key is not kept", not ok and "refused the key" in said and json.load(open(conf))["web"]["firecrawl_key"] == "fc-abc", said)
ok, said, _ = HS.apply(conf, "search", {}, clear=True)
check("taken out again", ok and json.load(open(conf))["web"] == {"enabled": False, "searxng_url": "", "home_location": "", "firecrawl_key": "", "wikipedia": False}, json.load(open(conf)))

# ---------------------------------------------------------------- through the hub itself, with a stand-in brain
told = []


def brain(b, messages, *a, **k):
    told.append(messages[-1]["content"])
    return "One degree, sir [W1].", {}, "stop"


S.brain_call = brain
S.tools_for = lambda *a, **k: []
S.retrieve = lambda *a, **k: []
S.INDEX.get = lambda: []
hub = {"brains": {"network": {"base_url": "http://192.168.1.9:8000/v1", "model": "m", "label": "x"}}, "boot_brain": "network", "boot_voice": "", "boot_ears": "", "profiles": {}, "web": {"enabled": True, "home_location": "Kansas City"}}
answers["met.no"] = was
W.KEPT.clear()
r = S._ask(hub, "Sam", "What's the weather tomorrow?")
check("asked for the weather without any search: the forecast goes to the brain, and its source is shown", "Forecast for Kansas City, from MET Norway" in told[-1] and r["sources"] and "yr.no" in r["sources"][0]["url"], (told[-1][-600:], r.get("sources")))
check("a forecast of its own time gets no such remark", "This forecast is from" not in r["answer"], r["answer"])
for v in [v for k, v in W.KEPT.items() if k.startswith(W.MET)]:
    v[0], v[3] = time.time() - 60, time.time() - 4 * 3600
W.PAUSE.update(until=time.time() + 900, code=429); n = len(asked)
r = S._ask(hub, "Sam", "What's the weather tomorrow?")
check("while they can't be asked, the hub itself says from when the forecast is, whatever the brain says", r["answer"].count("This forecast is from " + W._clock(time.time() - 4 * 3600)) == 1 and not [q for q in asked[n:] if "met.no" in q.full_url], r["answer"])
W.PAUSE.update(until=0, code=0)
searched = []
hub["web"]["searxng_url"] = "http://192.168.1.20:8888"
real_search, web.search_and_read = web.search_and_read, lambda cfg, q, n=None, chars=None: searched.append(q) or [{"title": "T", "url": "https://t.example", "text": "x"}]
S._ask(hub, "Sam", "What's the weather tomorrow?")
check("with a SearXNG too", "MET Norway" in told[-1] and not searched)
W.KEPT.clear(); answers["met.no"] = 503
S._ask(hub, "Sam", "What's the weather tomorrow?")
check("the forecast is down: then the search", len(searched) == 1 and "Kansas City" in searched[0], searched)
hub["web"]["searxng_url"] = ""
S._ask(hub, "Sam", "What's the weather tomorrow?")
check("neither: it is told so, and to add nothing from memory", "could not be read" in told[-1] and "add nothing from memory" in told[-1] and "Cite web facts" not in told[-1], told[-1][-400:])
n = len(asked)
S._ask(hub, "Sam", "Who wrote Hamlet?")
check("no search set up: a question goes nowhere", len(asked) == n)
S._ask(dict(hub, web={"enabled": False, "home_location": "Kansas City"}), "Sam", "What's the weather tomorrow?")
S._home_said(dict(hub, web={"enabled": False}), "Sam", "home is Chicago")
check("the web is switched off: nothing goes out", len(asked) == n)
answers["wikipedia.org"] = KC
S._ask(hub, "Sam", "Home is Kansas City, Missouri")
check("home said in a conversation: saved before the brain answers", "Just saved by the hub" in told[-1] and W.home(hub) == "Kansas City, Missouri", told[-1][-300:])

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
