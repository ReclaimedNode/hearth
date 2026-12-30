#!/usr/bin/env python3
"""Section BJ: looking things up without a search server (weblook.py): the weather from a forecast, home said aloud, a Firecrawl key, Wikipedia; and which questions go there.
The internet and the brain are stood in for; nothing leaves this machine.

    python3 tests/test_section_bj.py
"""
import datetime
import email.message
import io
import json
import os
import shutil
import sys
import tempfile
import time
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
asked, answers, heads = [], {}, {}


class Said(io.BytesIO):
    pass


def cloud(req, seconds, reason="", follow=()):
    asked.append(req)
    for k, v in answers.items():
        if k in req.full_url:
            h = email.message.Message()
            for a, b in heads.get(k, {}).items():
                h[a] = b
            if isinstance(v, int):
                raise urllib.error.HTTPError(req.full_url, v, "no", h, io.BytesIO(b'{"error":"agents: sign up at https://example.com"}'))
            r = Said(json.dumps(v).encode()); r.headers = h
            return r
    raise urllib.error.URLError("not in this test")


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
