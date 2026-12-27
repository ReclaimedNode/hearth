#!/usr/bin/env python3
"""Section AE: the lights that glow while Jarvis talks (lights_link.py) and the page's personality route (persona_link.py),
and the focus timer (focus_link.py) on a pretend clock.
A pretend Home Assistant with five lamps; no network. Run it from the repo root."""
import json
import os
import shutil
import sys
import tempfile
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
WORK = tempfile.mkdtemp(prefix="jarvis-ae-")
import tools  # noqa: E402
tools.DATA = WORK
import ha  # noqa: E402
import lights_link as L  # noqa: E402
import persona_link as P  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  ({str(detail)[:400]})"))


def lamp(name, state, modes, **a):
    return {"state": state, "attributes": dict(a, friendly_name=name, supported_color_modes=modes)}


HOUSE = {"light.office_lamp": lamp("Office Lamp", "on", ["color_temp", "hs"], color_mode="color_temp", color_temp_kelvin=3000, brightness=120, hs_color=[28, 60]),
         "light.shelf": lamp("Shelf", "off", ["brightness"]),
         "light.closet": lamp("Closet", "on", ["onoff"], color_mode="onoff"),
         "light.kitchen": lamp("Kitchen", "on", ["hs"], color_mode="hs", hs_color=[10, 20], brightness=200),
         "light.gone": lamp("Gone", "unavailable", ["hs"])}
START = json.loads(json.dumps(HOUSE))
SENT = []


def api(cfg, method, path, body=None, timeout=10):
    if path == "/states":
        return [dict(json.loads(json.dumps(v)), entity_id=k) for k, v in HOUSE.items()]
    SENT.append((path, body))
    s = HOUSE[body["entity_id"]]
    if path.endswith("turn_off"):
        s["state"] = "off"
        return []
    s["state"] = "on"
    for k, v in body.items():
        if k not in ("entity_id", "transition"):
            s["attributes"][k] = v
            mode = {"color_temp_kelvin": "color_temp", "hs_color": "hs", "rgb_color": "hs"}.get(k)
            if mode:
                s["attributes"]["color_mode"] = mode
    return []


ha._api = api
cfg = {"home_assistant": {"url": "http://192.168.1.9:8123", "token": "t"}}
L.LINGER = 0.2


def wait(fn, t=4):
    end = time.time() + t
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


def office():
    a = HOUSE["light.office_lamp"]
    return a["state"], a["attributes"]["color_mode"], a["attributes"].get("color_temp_kelvin"), a["attributes"]["brightness"]


try:
    L.boot(cfg)
    L.talking(True, "Sam"); time.sleep(0.1)
    check("nothing glows until somebody chose a light", not SENT and L.STATE["worker"] is None)
    try:
        tools.run  # the tool goes through the same door as every other
        r = tools.TOOLS["glow_lights"]["fn"](cfg, "Sam", {"lights": "closet"}); ok = False
    except tools.ToolError as e:
        ok, r = "can't glow" in str(e), str(e)
    check("a lamp that only switches is refused, with the reason", ok, r)
    r = tools.TOOLS["glow_lights"]["fn"](cfg, "Sam", {"lights": "office lamp and the shelf"})
    check("two lights by name", r["ok"] and L.lamps() == ["light.office_lamp", "light.shelf"], r)
    L.STATE["talking"] = 0

    tools.save_json("orb.json", {"Sam": {"look": "nebula", "color": "violet"}})
    was = office()
    L.talking(True, "Sam")
    check("he talks: the coloured lamp takes the colour of that person's orb, and is a little brighter",
          wait(lambda: HOUSE["light.office_lamp"]["attributes"].get("rgb_color") == [195, 155, 255]) and office()[3] == 170, HOUSE["light.office_lamp"])
    check("...a lamp that was off comes on softly", wait(lambda: HOUSE["light.shelf"]["state"] == "on") and HOUSE["light.shelf"]["attributes"]["brightness"] == 90)
    check("...no other light in the house is touched", all(b["entity_id"] in L.lamps() for _, b in SENT), SENT)
    check("what they were is on disk before he is done", set(tools.load_json(L.FILE, {}).get("before") or {}) == set(L.lamps()))
    n = len(SENT)
    L.talking(False, "Sam"); L.talking(True, "Sam"); time.sleep(0.4)
    check("the gap between two sentences does not make them flicker", len(SENT) == n, SENT[n:])
    L.talking(False, "Sam")
    check("he stops: each goes back to exactly what it was", wait(lambda: office() == was and HOUSE["light.shelf"]["state"] == "off"), (office(), was))
    check("...and nothing is left on disk", wait(lambda: "before" not in tools.load_json(L.FILE, {"before": 1})))

    L.focus(True)
    check("focus mode: warm and low", wait(lambda: office() == ("on", "color_temp", 2400, 70)), office())
    L.talking(True, "Sam"); wait(lambda: office()[1] == "hs"); L.talking(False, "Sam")
    check("talking during focus mode comes back to warm and low", wait(lambda: office() == ("on", "color_temp", 2400, 70)), office())
    L.focus(False)
    check("focus off: back to what it was before focus", wait(lambda: office() == was), (office(), was))

    L.talking(True, "Sam"); wait(lambda: office()[1] == "hs")
    HOUSE["light.office_lamp"]["state"] = "off"
    L.talking(False, "Sam"); wait(lambda: L.STATE["shown"] is None)
    check("a lamp somebody switches off while he talks stays off", HOUSE["light.office_lamp"]["state"] == "off")
    HOUSE.update(json.loads(json.dumps(START)))

    tools.save_json(L.FILE, {"lights": ["light.office_lamp"], "before": {"light.office_lamp": {"on": True, "brightness": 40, "color_temp_kelvin": 2700}}})
    L.STATE.update(talking=0, focus=False, shown=None)
    L.boot(cfg)
    check("a restart in the middle of a sentence puts the room back", wait(lambda: office()[2:] == (2700, 40) and "before" not in tools.load_json(L.FILE, {})), office())

    real = ha._api
    ha._api = lambda *a, **k: (_ for _ in ()).throw(tools.ToolError("cannot reach Home Assistant"))
    ha._CACHE["t"] = 0
    L.talking(True, "Sam"); time.sleep(0.2); L.talking(False, "Sam"); time.sleep(0.4)
    ha._api = real
    L.talking(True, "Sam")
    check("Home Assistant away for a moment: the next sentence works again", wait(lambda: office()[1] == "hs"), office())
    r = tools.TOOLS["glow_lights"]["fn"](cfg, "Sam", {"off": True})
    check("stop glowing: put back at once, and nothing chosen any more", r["ok"] and not L.lamps() and office()[3] == 40, (r, office()))

    # ---- the page's own route for the personality
    class H:
        def _json(self, obj, code=200):
            self.got = (code, obj)
    P._who = lambda p: str(p or "guest")

    def ask(method, path, body=None):
        h = H()
        return h.got if P.handle(h, method, path, body) else None
    check("the page reads and changes it, per person",
          ask("POST", "/persona", {"person": "Sam", "skin": "critic"})[1]["label"] == "The critic" and ask("GET", "/api/persona?person=Sam")[1]["skin"] == "critic"
          and ask("GET", "/api/persona?person=Riley")[1]["skin"] == "jarvis")
    check("nonsense is refused in words", ask("POST", "/persona", {"skin": "glados"})[0] == 404 and ask("POST", "/persona", {"dial": {"name": "humor", "value": "lots"}})[0] == 400
          and ask("POST", "/persona", {"dial": {"name": "volume", "value": 3}})[0] == 400)
    check("straight talk ends by itself", ask("POST", "/persona", {"person": "Kim", "candid": 2})[1]["candid"] and "unfiltered" in P._system(cfg, "Kim", "")
          and (P._change("Kim", candid_until=time.time() - 1), P._system(cfg, "Kim", ""))[1] == "")
    P.keep_joke("the moon", "the cheese")
    check("a joke is told once and then rests", P.joke_for("look at the moon") == "the cheese" and P.joke_for("look at the moon") is None and P.joke_for("look up") is None)
    check("other modules' routes are left alone", ask("POST", "/persona2", {}) is None and L.handle(H(), "GET", "/room_lights", None) is False)
    # ---- the focus timer: a pretend clock, no waiting
    import focus_link as F
    now, said = [1000.0], []
    HERE, OFF, GONE, PHONE = ({"present": pr, "down": dn, "screen_off": so} for pr, dn, so in ((1, 0, 0), (1, 0, 1), (0, 0, 0), (1, 1, 1)))

    def session(*a, **kw):
        s = F.Session(said.append, lambda: now[0])
        s.start(*a, **kw)
        said.clear()
        return s

    def beats(s, n, news, each=1.0):
        for _ in range(n):
            now[0] += each
            s.tick(news)
    s = session(30)
    beats(s, 1, OFF, .5); beats(s, 1, HERE); beats(s, 10, GONE); beats(s, 1, HERE)
    check("focus: a half-second flick and ten seconds away are forgiven", s.drifts == 0 and s.lost == 0 and not said)
    beats(s, 3, OFF)
    check("focus: leaving the page is a drift, spoken once", s.drifts == 1 and s.lost == 2 and len(said) == 1 and said[0] in F.REMARKS["screen"][0], (s.drifts, s.lost, said))
    beats(s, 5, HERE); beats(s, 3, OFF); beats(s, 5, HERE); beats(s, 3, OFF)
    check("focus: the second and third are sharper", said[1] in F.REMARKS["screen"][1] and said[2] in F.REMARKS["screen"][2], said)
    s = session(30); beats(s, 14, GONE); a1 = list(said); s = session(30); beats(s, 14, PHONE)
    check("focus: an empty chair and a phone have their own remarks", a1[0] in F.REMARKS["away"][0] and said[0] in F.REMARKS["phone"][0], (a1, said))
    s = session(30); beats(s, 600, None)
    check("focus: with nothing to see it is a plain timer", s.drifts == 0 and not said and round(s.left()) == 1200)
    s = session(30); beats(s, 2, OFF); beats(s, 1, HERE, .4); beats(s, 3, OFF, .5); early = len(said); beats(s, 12, OFF)
    check("focus: two drifts in a row are not talked over, and the second is still said", s.drifts == 2 and early == 1 and len(said) == 2, (s.drifts, early, said))
    s = session(30); s.set_remind(1, quietly=True); beats(s, 2, OFF); t = [now[0]]
    for _ in range(30):
        n = len(said); beats(s, 1, OFF); t += [now[0]] * (len(said) - n)
    check("focus: reminders come as often as asked, never over each other", s.remind == 2 and s.drifts == 1 and len(said) > 5 and set(said[1:]) == set(F.REMINDERS)
          and all(b - a >= .25 + .06 * len(x) for a, b, x in zip(t, t[1:], said)), (len(said), s.remind))
    s = session(30); beats(s, 300, OFF)
    check("focus: usually every five minutes", len(said) == 1 and (beats(s, 10, OFF), len(said))[1] == 2, said)
    s = session(30); beats(s, 5, OFF); s.excuse(); fresh = (s.drifts, s.lost); beats(s, 60, OFF); quiet = len(said) == 2 and s.drifts == 0; beats(s, 1, HERE); beats(s, 3, OFF)
    check("focus: an excuse forgives this drift and not the next", fresh == (0, 0) and quiet and s.drifts == 1 and len(said) == 3, said)
    s = session(30); beats(s, 5, OFF); s.lock_here(); beats(s, 3, HERE); beats(s, 3, OFF)
    check("focus: after \u201clock on this tab\u201d he forgives, and still watches the screen", s.drifts == 1 and said[1].startswith("Locked on") and len(said) == 3, said)
    s = session(30); beats(s, 3, OFF); s.snooze(20); beats(s, 19, OFF); hush = len(said); beats(s, 2, OFF)
    check("focus: a snooze is kept, then he speaks up", hush == 2 and len(said) == 3 and said[2] in F.REMINDERS, said)
    s = session(30, "the garden plan"); beats(s, 2, OFF); s2 = session(30); s2.sergeant = True; first = None
    beats(s2, 2, OFF)
    check("focus: the sergeant shouts", said[0] in F.ORDERS["screen"], said)
    s = F.Session(said.append, lambda: now[0]); said.clear(); s.start(30, "the garden plan"); s.set_task("x" * 90); s.set_task("the garden plan"); beats(s, 2, OFF)
    check("focus: the first remark names the work; a long one is not read back", '"the garden plan"' in said[0] and said[1] == "Noted, sir." and '"the garden plan"' in said[-1], said)
    s = session(30); beats(s, 1, HERE); s.pause(); beats(s, 60, OFF); kept = s.left(); s.resume(); beats(s, 1, HERE); s.extend(10)
    check("focus: a pause stops the clock and the watching", s.drifts == 0 and kept == 1799 and s.left() == 1798 + 600, (kept, s.left()))
    s = session(30); s.pause(); n = len(said); beats(s, 1, None, 4000)
    check("focus: a forgotten pause ends without a word", not s.on and len(said) == n)
    s = session(30); beats(s, 1, HERE, 500)
    check("focus: a server that slept did not work", s.done == F.SLEEP_GAP)
    s = session(30); beats(s, 90, OFF); beats(s, 1710, HERE)
    r = s.report
    check("focus: the report adds up", r and r["completed"] and (r["planned_min"], r["on_target_min"], r["drifts"], r["drift_sec"], r["pct"]) == (30, 28, 1, 89, .951) and "28 of 30 minutes" in said[-1], (r, said[-1:]))
    s = session("junk"); beats(s, 100, HERE); s.stop()
    check("focus: stopping early says so, and a strange length means thirty minutes", not s.report["completed"] and s.report["planned_min"] == 30 and "1 of 30" in said[-1], said)
    old = {"nag_s": 60, "sessions": [{"ts": "2026-12-20T09:00:00", "pct": .9, "completed": True}, {"ts": "2026-12-21T09:00:00", "pct": .88, "completed": True}]}
    streak, line = F.add_to_book(old, r)
    check("focus: compared with last time, clean sessions counted, settings kept", streak == 3 and "88 percent" in line and "3 clean sessions" in line and old["nag_s"] == 60 and len(old["sessions"]) == 3, (streak, line))
    # ---- the same through the addresses the page uses
    log = []
    F.boot(os.path.join(WORK, "v8-focus.json"), lambda *a: log.append(a))
    post = lambda what, **p: F.handle("POST", "/focus/" + what, p)
    check("focus: no timer, nothing to pause", post("pause")[1] == {"error": "no session"} and post("nag", seconds=90) == (200, {"nag_s": 90}) and post("state", eyes=None)[1]["say"] is None)
    st, d = post("start", minutes=5, intent="tests")
    check("focus: started, once", st == 200 and d["on"] and d["remain_ms"] == 300000 and post("start")[0] == 409 and post("state")[1]["say"].startswith('"tests"') and post("state")[1]["say"] is None)
    post("state", eyes={"present": True, "down": False, "screen_off": True, "title": "secret"})
    check("focus: the timer runs by itself and sees the drift", wait(lambda: F.handle("GET", "/focus/state", {})[1]["on_target"] is False, 5) and "title" not in F.NEWS["eyes"])
    post("stop"); d = post("state")[1]; book = json.load(open(os.path.join(WORK, "v8-focus.json")))
    check("focus: stopped, reported, written down", not d["on"] and d["say"].startswith("Stopped") and d["report"]["completed"] is False and book["nag_s"] == 90 and len(book["sessions"]) == 1 and log and "tests" in log[0][1], (d, book, log))
    check("focus: addresses that are not its own", F.handle("GET", "/focus/diag", {}) is None and post("probe") is None)
finally:
    shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
