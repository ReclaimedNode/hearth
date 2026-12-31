#!/usr/bin/env python3
"""Section BH: Hearth for Mac by itself (2.6.0). What is different about the web there (app_web.py), and this Mac's calendar, reminders, contacts and Apple's model, which the hub
asks the app for (app_mac.py). A hub on a server loads neither. The real standalone hub is run; the app and the model are stood in for; nothing goes to the internet.

    python3 tests/test_section_bh.py
"""
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="jarvis-bh-")
os.makedirs(os.path.join(TMP, "data"))
os.environ.update(HEARTH_HOME=TMP, HEARTH_IN_APP="1", TZ="America/Chicago")
time.tzset()
import app_mac as M  # noqa: E402
import app_web as W  # noqa: E402
import hub_settings  # noqa: E402
import tools  # noqa: E402
import web  # noqa: E402

results = []


def alone():
    """The hub inside the app listens at fixed ports (4728 to 4749), so the tests that start one take turns, also when many run side by side."""
    import fcntl
    f = open(os.path.join("/tmp", f"hearth-mac-tests-{os.getuid()}.lock"), "w")
    fcntl.flock(f, fcntl.LOCK_EX)
    return f


TURN = alone()


def check(what, yes, more=""):
    results.append(bool(yes))
    print(("PASS " if yes else "FAIL ") + what + ("" if yes else f"  {more}"))


def fails(kind, fn, *a):
    try:
        fn(*a)
    except kind as e:
        return str(e) or "yes"
    return ""


# ---------------------------------------------------------------- the web: weblook.py does it (section BJ); here is what is different in the app
import standalone as A  # noqa: E402
own_web = open(os.path.join(ROOT, "app_web.py"), encoding="utf-8").read()
check("the app's part asks the internet for nothing, and stands in for nothing in web.py", not any(x in own_web for x in ("urllib", "languard", "HOOKS", "import web", "CHECKS")))
W.boot({})
conf = os.path.join(TMP, "config.json")


def start(w):
    with open(conf, "w") as f:
        json.dump({"web": w, "people": ["Sam"]}, f)
    A.search_built_in(TMP)
    return json.load(open(conf))["web"]


w = start({"enabled": False, "searxng_url": "", "wikipedia": False})
check("a new home: the web and Wikipedia are on", w["enabled"] is True and w["wikipedia"] is True and web.can_search({"web": w}), w)
w = start({"enabled": True, "built_in": True, "home_location": "Kansas City", "wikipedia": False})
check("a home from before the switch gets Wikipedia too, and keeps its town", w["wikipedia"] is True and web.weblook.home({"web": w}) == "Kansas City", w)
check("what was switched off by hand then stays off", start({"enabled": False, "built_in": True})["enabled"] is False)
check("and also Wikipedia", start(dict(w, wikipedia=False))["wikipedia"] is False)
view = next(i for i in hub_settings.view({"web": w}) if i["id"] == "search")
check("Settings: it is on, and nothing speaks of a server's commands", view["on"] and [f["key"] for f in view["fields"]] == ["home", "key", "url", "wiki"] and "sudo" not in json.dumps(view), view)
check("Settings: how to get a key, step by step, with a link", len(view["steps"]) == 4 and "fc-" in view["steps"][1] and view["link"][1].startswith("https://www.firecrawl.dev/") and "no credit card" in view["how"], view)
check("the page shows steps and a link where there are some", "it.steps.map" in open(os.path.join(ROOT, "frontdoor.py"), encoding="utf-8").read())
new, it = hub_settings.change({"web": w}, "search", {"home": "Chicago", "key": "", "url": "", "wiki": True})
check("home can be typed alone", new["web"]["home_location"] == "Chicago" and new["web"]["enabled"] is True, new)

# ---------------------------------------------------------------- the Mac's own things
day = datetime.date(2026, 12, 29)                          # a Tuesday
check("days", [str(M.day_of(x, day)) for x in (None, "tomorrow", "Friday", "next Tuesday", "2027-01-05")] == ["2026-12-29", "2026-12-30", "2027-01-01", "2026-12-29", "2027-01-05"])
check("a day that is none", fails(M.Trouble, M.day_of, "someday"))
check("a moment", M.moment("2027-01-05 14:30") == (datetime.datetime(2027, 1, 5, 14, 30).timestamp(), False) and M.moment("2027-01-05")[1] is True)
check("moments that don't exist", all(fails(M.Trouble, M.moment, x) for x in ("tomorrow at 3", "2027-02-30", "2027-01-05 25:00", "")))
rules, talk = M.fitted([{"role": "system", "content": "R" * 9000}, {"role": "user", "content": "old " * 900}, {"role": "assistant", "content": "a"}, {"role": "user", "content": "b"},
                        {"role": "assistant", "content": "c"}, {"role": "user", "content": "START" + "n" * 9000 + "THE QUESTION"}])
check("what doesn't fit is cut, the question isn't", len(rules) + sum(len(t) for _, t in talk) <= M.ROOM and talk[-1][1].startswith("START") and talk[-1][1].endswith("THE QUESTION"), (len(rules), [len(t) for _, t in talk]))
rules, talk = M.fitted([{"role": "system", "content": "R"}, {"role": "user", "content": "x" * 9500}, {"role": "assistant", "content": "a"}, {"role": "user", "content": "b"}, {"role": "tool", "content": "t"},
                        {"role": "assistant", "content": "c"}, {"role": "user", "content": [{"type": "text", "text": "d"}]}])
check("the newest stay, and it begins with what somebody said", talk == [("user", "b"), ("assistant", "c"), ("user", "d")], talk)

# ---------------------------------------------------------------- the real hub, with a stand-in for the app
HOME, KEY = os.path.join(TMP, "Hub"), "k" * 48
env = {k: v for k, v in os.environ.items() if not k.startswith("HEARTH_")}
hub = subprocess.Popen([sys.executable, "-B", "standalone.py", "--home", HOME], cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
try:
    hub.stdin.write(json.dumps({"key": KEY, "name": "Sam"}) + "\n")
    hub.stdin.flush()
    port = next(json.loads(x[7:])["port"] for x in hub.stdout if x.startswith("HEARTH "))

    def to(path, body=None, key=KEY, base=None):
        r = urllib.request.Request((base or f"http://127.0.0.1:{port}") + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + key})
        try:
            with urllib.request.urlopen(r, timeout=60) as a:
                raw = a.read().decode()
                return a.status, json.loads(raw) if raw[:1] in "{[" else raw
        except urllib.error.HTTPError as e:
            return e.code, {"why": e.read().decode("utf-8", "replace")[:600]}

    did, may, stop = [], {"calendar": "on", "reminders": "off", "contacts": "off", "model": "on"}, []

    def app():
        while not stop:
            try:
                jobs = to("/app/work", {"may": may, "wait": 2})[1].get("jobs", [])
            except OSError:                   # it starts again, as after every new setting
                return
            for j in jobs:
                did.append(j)
                w = j["with"]
                res = {"events": lambda: [{"title": "Dentist", "start": w["from"] + 9 * 3600, "end": w["from"] + 10 * 3600, "whole": False, "place": "Main St", "calendar": "Family"}],
                       "model": lambda: {"text": "ready: " + w["talk"][-1]["text"][-5:]}}.get(j["what"])
                to("/app/work", {"may": may, "done": [dict(id=j["id"], ok=bool(res), **({"result": res()} if res else {"error": "no such thing"}))]})

    threading.Thread(target=app, daemon=True).start()
    time.sleep(1)
    check("only the app may do that", to("/app/work", {"wait": 0}, key="x" * 48)[0] == 403)
    listed = {t["name"]: t["available"] for t in to("/api/setup")[1]["tools"]}
    check("what is switched on is offered, the rest isn't", listed.get("mac_events") and listed.get("mac_event_add") and not listed.get("mac_reminders") and not listed.get("mac_contact"), {k: v for k, v in listed.items() if k.startswith("mac_")})
    path = os.path.join(HOME, "data", "apple-model-key")
    key, model = open(path, encoding="utf-8").read(), "http://127.0.0.1:4729"
    check("web search is on in a new home", json.load(open(os.path.join(HOME, "config.json")))["web"].get("enabled") is True and json.load(open(os.path.join(HOME, "config.json")))["web"].get("wikipedia") is True)
    check("the model's key can be read by this person only", os.stat(path).st_mode & 0o77 == 0)
    ask = {"model": M.NAME, "messages": [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "say hello"}]}
    check("another program on this Mac can't use the model", to("/v1/chat/completions", ask, key="no", base=model)[0] == 401 and to("/v1/models", key="no", base=model)[0] == 401)
    check("it answers like a model server", to("/v1/chat/completions", ask, key=key, base=model)[1]["choices"][0]["message"]["content"] == "ready: hello")
    said = to("/v1/chat/completions", dict(ask, stream=True), key=key, base=model)[1]
    check("also as a stream", '"ready: hello"' in said and said.rstrip().endswith("data: [DONE]"), said)
    shelf = to("/frontdoor/api/brains")[1]["brains"]
    mine = [b for b in shelf if b["name"] == "apple"]
    check("it stands with the other brains, without its key", len(mine) == 1 and mine[0]["model"] == M.NAME and key not in json.dumps(shelf), shelf)
    check("and it is written down for the next start", json.load(open(os.path.join(HOME, "config.json")))["brains"].get("apple", {}).get("spare") == "no")
    check("the page can choose it", "apple" in json.dumps(to("/api/model")[1]))
    sw = to("/model", {"model": "apple", "person": "Sam"})
    check("chosen, it is what answers", sw[0] == 200 and not sw[1].get("error") and did[-1]["what"] == "model", sw)
    a = to("/chat", {"question": "say something nice", "session": "x", "person": "Sam"})
    check("a question goes to it", a[0] == 200 and did[-1]["what"] == "model" and "say something nice" in did[-1]["with"]["talk"][-1]["text"], a)
    found = to("/frontdoor/api/brain-models", {"where": "home", "url": model, "key": key})
    check("the set-up finds it", found[1].get("models") == [M.NAME], found)
    may["model"] = "Apple Intelligence is switched off in System Settings"
    time.sleep(2.5)
    check("switched off: it says no", to("/v1/chat/completions", ask, key=key, base=model)[0] == 503)
    may["model"] = "on"
    time.sleep(2.5)
    tried = to("/frontdoor/api/brain", {"where": "home", "url": model, "key": key, "model": M.NAME, "anyway": False})
    check("and takes it (the hub then starts again by itself)", tried[1].get("ok") is True, tried)
finally:
    stop = [1]
    hub.stdin.close()
    try:
        hub.wait(12)
    except subprocess.TimeoutExpired:
        hub.kill()

# the tools themselves, in this process
seen = []


def answer(what, back, ok=True):
    def run():
        for _ in range(100):
            with M._turn:
                jobs = list(M._jobs)
                M._jobs.clear()
                for j in jobs:
                    seen.append(j)
                    M._waiting[j["id"]][:] = [True, {"ok": ok, "result": back, "error": back}]
                if jobs:
                    M._turn.notify_all()
                    return
            time.sleep(0.02)
    threading.Thread(target=run, daemon=True).start()
    return tools.TOOLS[what]["fn"]({}, "Sam", ARGS)


M.SEEN[0] = time.time()
t0 = datetime.datetime(2027, 1, 5, 9, 0).timestamp()
ARGS = {"day": "2027-01-05"}
got = answer("mac_events", [{"title": "Dentist", "start": t0, "end": t0 + 3600, "whole": False, "place": "Main St", "calendar": "Family"}, {"title": "Trip", "start": t0, "end": t0, "whole": True}])
check("what is on the calendar, in words", got["events"] == [{"title": "Dentist", "when": "Tue Jan 5, 9:00 AM", "until": "9:00 AM".replace("9", "10"), "place": "Main St", "calendar": "Family"}, {"title": "Trip", "when": "Tue Jan 5 (all day)"}], got)
check("one day is one day", seen[-1]["with"]["to"] - seen[-1]["with"]["from"] == 86400)
ARGS = {"title": "Dinner", "start": "2027-01-05 18:00"}
got = answer("mac_event_add", {"calendar": "Home"})
check("a new event", got == {"done": "on the calendar", "title": "Dinner", "when": "Tue Jan 5, 6:00 PM", "calendar": "Home"} and seen[-1]["with"]["minutes"] == 60, got)
got = answer("mac_event_add", "there is no calendar", ok=False)
check("when the Mac says no, nothing is claimed", got == {"error": "there is no calendar"}, got)
ARGS = {"text": "Renew the tags", "due": "2027-01-05"}
check("a reminder for a day", answer("mac_reminder_add", {"list": "Errands"}) == {"done": "in Apple Reminders", "text": "Renew the tags", "list": "Errands", "due": "Tue Jan 5 (all day)"})
M.SEEN[0] = 0
check("without the app it says so at once", tools.TOOLS["mac_event_add"]["fn"]({}, "Sam", {"title": "x", "start": "2027-01-05"}) == {"error": "the app isn't answering"})
check("nothing here deletes, and adding is an act", {t["risk"] for n, t in tools.TOOLS.items() if n.startswith("mac_")} == {"read", "act"})
check("what others wrote is treated so", tools.reads_outside("mac_events") and tools.reads_outside("mac_contact"))
g = lambda q: "mac" in tools.wanted_groups(q)  # noqa: E731
check("offered when it fits, not with every question", all(map(g, ("what's on my calendar", "Do I have anything on Saturday?", "remind me to call", "what's Sam's phone number"))) and not any(map(g, ("who won the game today?", "tell me a story", "how far is the moon?"))))
M.MAY.clear()
M.MAY.update(calendar="on")
_ev, M._events = M._events, lambda first, days, most=40: [{"title": "Dentist", "when": "Sat Jan 2, 9:00 AM", "until": "10:00 AM", "place": "Main St"}]
for q in ("Do I have anything on Saturday?", "What is on my calendar tomorrow?", "What does my week look like?", "Am I free on Friday?", "What's happening tomorrow?", "any appointments?"):
    check("the calendar is read before the brain answers: " + q, "Dentist: Sat Jan 2, 9:00 AM to 10:00 AM, Main St" in M.looked({}, "Sam", q))
check("and its words count as somebody else's", M.MARK in open(os.path.join(ROOT, "server.py"), encoding="utf-8").read())
check("and not for anything else", not any(M.looked({}, "Sam", q) for q in ("who wrote Hamlet?", "how far is the moon?", "add milk to the shopping list", "what time is it?")))
M._events = lambda *a: []
check("nothing on it is said as such", "nothing at all" in M.looked({}, "Sam", "my calendar?"))
def _no(*a): raise M.Trouble("the app isn't answering")
M._events = _no
check("not readable is not empty", "could not be read" in M.looked({}, "Sam", "my calendar?"))
M._events = _ev
t = M.told_first({}, "Sam", "what's on my calendar tomorrow?")
check("the brain is told to look first, about what is switched on and only when it matters", "mac_events" in t and "mac_contact" not in t and M.told_first({}, "Sam", "how far is the moon?") == "", t)
check("the calendar isn't looked up on the web", 'AT_HOME_GROUPS", set()).add("mac")' in open(os.path.join(ROOT, "app_mac.py"), encoding="utf-8").read() and "\nAT_HOME_GROUPS = {" in open(os.path.join(ROOT, "server.py"), encoding="utf-8").read())
src = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read()
check("a hub on a server loads none of this", src.count("app_web") == 1 and src.count("app_mac") == 1 and re.search(r'if hub_home\.IN_APP:[^\n]*\n[^\n]*"app_web", "app_mac"', src))
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
