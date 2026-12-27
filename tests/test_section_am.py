#!/usr/bin/env python3
"""Section AM: the telephone (phone_words.py, calls_link.py, retell_line.py, call_report.py, morning_call.py) with stand-ins for Retell, the brain, Google and
Telegram. Nobody is called and nothing is sent. The household's own line is tested in Section E.

    python3 tests/test_section_am.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-am-")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
os.environ["JARVIS_CONFIG"] = CONF = os.path.join(WORK, "config.json")
sys.path.insert(0, SRC)
import tools  # noqa: E402
tools.DATA = os.path.join(WORK, "data")
os.makedirs(tools.DATA)
import call_host  # noqa: E402
import call_report  # noqa: E402
import calls_link as C  # noqa: E402
import languard  # noqa: E402
import morning_call  # noqa: E402
import phone_words as W  # noqa: E402
import retell_line as R  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:700]})" if detail and not ok else ""))


def until(what, secs=8):
    end = time.time() + secs
    while time.time() < end:
        if what():
            return True
        time.sleep(.01)
    return False


# ================================================================ 1. numbers and times
wrong = {a: W.to_e164(a) for a, b in {"(415) 555-0134": "+14155550134", "1 415 555 0134": "+14155550134", "+44 20 7946 0958": "+442079460958", "911": None, "": None, None: None, "+1": None, "1" * 16: None}.items() if W.to_e164(a) != b}
check("phone numbers in every spelling", not wrong, wrong)
check("a dictated number, also in twos", W.find_number("ring five five five, oh one three four at once") is None and W.find_number("call four one five five five five oh one thirty four") == "+14155550134"
      and W.find_number("my number is sixty nine twenty four fifteen oh two seventy") == "+16924150270")
check("... but a table for four at seven is none", W.with_digits("a table for four at seven, two of us are nine") == "a table for four at seven, two of us are nine" and W.find_number("book for four at 7:30 on 12 May 2026") is None)
wrong = {a: W.clock(a) for a, b in {"8": "08:00", "half past seven": "07:30", "seven oh five": "07:05", "8:30 pm": "20:30", "noon": "12:00", "12 am": "00:00", "at 9 o'clock": "09:00", "8 in the evening": "20:00", "25": None, "8:75": None, "soon": None, "": None, None: None}.items() if W.clock(a) != b}
check("the time for a daily call", not wrong, wrong)
wrong = {a: W.when(a) for a, b in {"They can't do seven tonight, but offered eight.": "tonight at 8", "It is set for Monday, 3 August at one p.m.": "3 August at 1pm", "A table for four, tomorrow evening at half past seven.": "tomorrow evening at 7:30",
         "Friday at quarter to four": "Friday at 3:45", "A table for four for three hours.": None, "It costs 40 dollars, at 40 dollars a head.": None, "Seven is taken; they have 8:30.": "at 8:30", "": None, None: None}.items() if W.when(a) != b}
check("the time that counts in a report: the last one that wasn't refused, with its day", not wrong, wrong)

# ================================================================ the stand-ins
CFG = {"people": ["Riley"], "owner": {"name": "Riley", "role": "adult"},
       "telephony": {"api_key": "key-of-retell", "from": "+15555550199", "callback": "+15555550100", "agent_id": "general-1", "agents": {"booking": "booking-1", "inquiry": "inquiry-1", "general": "general-1"}}}
json.dump(CFG, open(CONF, "w"))
NET, ENDS, REFUSE, SAID, TOLD, CARDS, BRAIN, TASKS, KEPT = [], {}, [], [], [], [], {}, [], []


def open_cloud(req, wait, reason=""):
    path, body = req.full_url[len(R.API):], json.loads(req.data) if req.data else None
    NET.append((req.get_method(), path, body, reason))
    if not req.full_url.startswith(R.API) or req.get_header("Authorization") != "Bearer key-of-retell":
        raise AssertionError(req.full_url)
    if REFUSE and REFUSE[0](path, body):
        raise urllib.error.HTTPError(req.full_url, 422, "no", {}, io.BytesIO(b'{"message": "not like that"}'))
    if path.startswith("get-agent/"):
        out = {"response_engine": {"llm_id": "llm-" + path.split("/")[1]}}
    elif path == "v2/create-phone-call":
        out = {"call_id": f"call{len(ENDS)}", "call_status": "registered"}
        ENDS[out["call_id"]] = dict(NEXT)
    elif path.startswith("v2/get-call/"):
        out = ENDS[path.split("/")[-1]]
    elif path.startswith("get-phone-number/"):
        out = NUMBER
    elif path.startswith("get-retell-llm/"):
        out = {"general_tools": [{"name": "end_call"}, {"name": "ask_jarvis", "url": "https://x.trycloudflare.com/grace/t"}]}
    else:
        out = {}
    return io.BytesIO(json.dumps(out).encode())


NEXT, NUMBER = {"call_status": "ended", "transcript": "Agent: Hi\nUser: Yes, eight works."}, {}
languard.open_cloud = open_cloud
R.ASK_EVERY = .02


def brain(messages, system="", most=0):
    SAID.append((system, messages[0]["content"]))
    for key, answer in BRAIN.items():
        if key in system:
            return (answer(messages[0]["content"]) if callable(answer) else answer), None
    return None, "off"


class Google:
    on, added, wrong = True, [], False

    def connected(self):
        return self.on

    def execute(self, name, args):
        self.added.append((name, args))
        return ({"error": "no such calendar"}, True) if self.wrong else ({"title": args["text"]}, False)

    def brief_pack(self):
        return {"events": [{"title": "Dentist", "when": "3 PM", "start": ""}], "unread": [{"from": "Dana", "subject": "the oauth token"}]}

    def events(self, day, days, most):
        soon = lambda m: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + m * 60))          # noqa: E731
        return {"events": [{"title": "Kickoff", "when": "soon", "start": soon(20)}, {"title": "Later", "when": "later", "start": soon(90)}, {"title": "Birthday", "when": "all day", "start": "2026-01-01"}]}


class Memory:
    loops = []

    def add_loop(self, text, source):
        KEPT.append(("open", text))

    def auto_close_for_callee(self, callee):
        KEPT.append(("closed", callee))

    def close_loop(self, text):
        return text

    def extract_and_file(self, text, source, sid=None):
        KEPT.append((source, text))

    def digest_recent(self):
        return "Two notes since yesterday."

    def loop_digest(self):
        return ""

    def assist_material(self, q, always=True):
        return "Dana likes tulips."

    def parse_decisions(self, text):
        return {"callbacks": [{"callee": "the florist", "about": "tulips"}], "close_loops": ["the invoice"], "tasks_done": [], "new_tasks": ["water the plants"]}


G = Google()
real_thread = C.threading.Thread
HOST = {"cfg": CFG, "ask": brain, "search": lambda q: ({"answer": "It is (555) 555-0123." if "nowhere" not in q.lower() else "I found none"}, None), "raise_card": lambda kind, title, body="", **how: (CARDS.append((title, body, how)), {"id": "c1"})[1],
        "tell_phone": lambda text: TOLD.append(text), "tool_task": lambda text: (TASKS.append(text), ({"answer": "Monday was free; it is booked.", "tools_used": ["gcal_add"]}, None))[1], "notes": lambda q: ([{"label": "Kickoff", "p": "Bring the plan."}], 1),
        "google": G, "assist": Memory(), "speakable": lambda t: t.replace("*", ""), "open_cards": lambda: [{"title": "Parcel"}], "log": lambda *a: None}
C.threading.Thread = lambda *a, **k: real_thread(*a, **k) if k.get("name") not in ("briefing calls", "before meetings") else real_thread(target=lambda: None)
C.init(HOST)
C.threading.Thread = real_thread
import bay_adapter  # noqa: E402
bay_adapter.STATE["cfg"] = CFG
bay_adapter.BAY["calls"] = C
bay_adapter._register_calls()


class Page:
    def _json(self, out, code=200):
        self.out, self.code = out, code


def web(path, body=None, method="POST"):
    p = Page()
    return (p.out, p.code) if C.handle(p, method, path, body) else None


def wanted(kind, callee="Luigi's", say="A table at Luigi's. Shall I call them, sir?", number="", **fields):
    BRAIN["wants Jarvis to make a phone call"] = "Sure: " + json.dumps({"type": kind, "callee": callee, "fields": fields, "say": say, "number": number})


def report(text="Booked for eight tonight, sir.", outcome="booked", when="tonight at 8"):
    BRAIN["have just made a phone call"] = f"{text}\nOUTCOME: {outcome}" + (f"\nWHEN: {when}" if when else "")


def call(task="call Luigi's and book a table", **how):
    """The whole way: asked, yes, over."""
    NET.clear(), TOLD.clear(), CARDS.clear(), KEPT.clear(), G.added.clear()
    d, code = C.prepare_task(task, **how)
    r, code2 = C.go(d.get("confirm_id")) if code == 200 else (d, code)
    if r.get("call_id"):
        until(lambda: (C.LIVE.get(r["call_id"]) or {}).get("done") and CARDS)
        time.sleep(.05)
    return d, r


# ================================================================ 2. asking first
report()
wanted("booking", party_or_service="a table for four", datetime="tonight at 7", notes="none")
d, code = C.prepare_task("call Luigi's and book a table for four tonight at 7")
check("a call is prepared: whom, which number, and a question", code == 200 and d["number"] == "+15555550123" and d["pretty"] == "(555) 555-0123" and d["ask"].startswith("A table at Luigi's.") and "(555) 555-0123" in d["ask"] and not d["need_number"], d)
check("... and nothing went out", not NET and "Riley" in SAID[-1][0] and "never \"me\"" in SAID[-1][0])
check("a yes that comes twice calls once", C.go(d["confirm_id"])[1] == 200 and C.go(d["confirm_id"])[1] == 400)
until(lambda: CARDS)
time.sleep(.1)
d, _ = C.prepare_task("call Luigi's")
C.PENDING[d["confirm_id"]]["ts"] -= 1000
check("a question from a quarter of an hour ago is over", C.go(d["confirm_id"])[1] == 400)
wanted("inquiry", callee="Nowhere", question="when do you close")
d, code = C.prepare_task("call nowhere and ask when they close")
check("no number found: he asks for it, and does not call without", d["need_number"] and "Which one" in d["ask"] and C.go(d["confirm_id"])[1] == 400)
n, code = web("/calls_number", {"confirm_id": d["confirm_id"], "number": "five five five, five five five, oh one two four"})
check("... a dictated one is taken", code == 200 and n["number"] == "+15555550124" and C.PENDING[d["confirm_id"]]["number"] == "+15555550124", n)
check("... and what is none is not", web("/calls_number", {"confirm_id": d["confirm_id"], "number": "seven"})[1] == 400 and web("/calls_number", {"confirm_id": "x", "number": "5555550124"})[1] == 400)
wanted("inquiry", question="x", number="+15555550177")
check("a number that was said comes before any other", C.prepare_task("call Luigi's at 555 555 0188")[0]["number"] == "+15555550177" and C.prepare_task("call Luigi's", number_given="5555550111")[0]["number"] == "+15555550111")
BRAIN["wants Jarvis to make a phone call"] = "I can't tell."
d, code = C.prepare_task("ring the Corner Shop and ask about bread")
check("without the brain it is an errand in his own words", code == 200 and d["callee"].lower() == "corner shop" and d["kind"] == "general" and C.PENDING[d["confirm_id"]]["fields"]["objective"] == "ring the Corner Shop and ask about bread", d)
CFG["limits"] = {"deny_risks": ["spend"]}
check("somebody who may not make calls can't prepare one", C.prepare_task("call Luigi's")[1] == 403)
del CFG["limits"]
key, CFG["telephony"]["api_key"] = CFG["telephony"]["api_key"], "PUT-YOUR-KEY"
check("without a line he says what is missing", C.prepare_task("call Luigi's")[1] == 400 and "Retell key" in C.prepare_task("call Luigi's")[0]["error"] and not C.can_ring())
CFG["telephony"]["api_key"] = key
check("nothing to do is asked back", C.prepare_task("")[1] == 400)

# ================================================================ 3. the hosted line
wanted("booking", party_or_service="a table for four", datetime="tonight at 7")
d, r = call()
order = next(b for m, p, b, _ in NET if p == "v2/create-phone-call")
v = order["retell_llm_dynamic_variables"]
check("a booking goes to its agent, every blank filled in", order["override_agent_id"] == "booking-1" and order["to_number"] == "+15555550123" and order["from_number"] == "+15555550199" and v["party_or_service"] == "a table for four" and v["name"] == "Riley"
      and v["notes"] == "none" and v["today"] and v["from_number"] == "(555) 555-0199", order)
check("... and is logged as a call to Retell", all(x[3].startswith("cloud: retell") for x in NET))
check("the report: spoken, on one card, once on the phone, kept, and the open item closed", C.LIVE[r["call_id"]]["summary"].startswith("Booked for eight tonight, sir.") and len(CARDS) == 1 and len(TOLD) == 1 and "Luigi's: booked" in CARDS[0][0]
      and call_report.history("table")[0]["outcome"] == "booked" and ("closed", "Luigi's") in KEPT and any(k == "call-booking" for k, _ in KEPT), (CARDS, TOLD, KEPT))
check("... the card isn't sent to the phone a second time", CARDS[0][2]["source"] == "desk" and CARDS[0][2]["speak"] is False)
check("the page follows it by its number", web(f"/api/calls?id={r['call_id']}", method="GET")[0]["done"] is True and web("/api/calls?id=nope", method="GET")[0] == {"status": "unknown"} and web("/api/calls", method="GET")[0] == {"live": []})
for kind, fields in {"cancel": {"what": "Friday's visit"}, "reschedule": {"what": "Friday's visit", "new_time": "Monday at 9"}, "chase": {"about": "the repair"}, "general": {"objective": "ask about parking"}}.items():
    wanted(kind, **fields)
    call_report.LAST.clear()
    call()
    patch = next(b for m, p, b, _ in NET if m == "PATCH")
    if not ("Riley" in patch["general_prompt"] and all(x in patch["general_prompt"] for x in fields.values()) and "{" not in patch["general_prompt"] and patch["states"] is None and [t["name"] for t in patch["general_tools"]] == ["end_call", "press_digit"]
            and "retell_llm_dynamic_variables" not in next(b for m, p, b, _ in NET if p.endswith("create-phone-call"))):
        check(f"the general agent's script: {kind}", False, patch)
check("any other errand is written out for the general agent, without a blank, before he is told to call", True)
wanted("connect", target_context="the billing desk, about a bill")
call()
patch = [b for m, p, b, _ in NET if m == "PATCH"]
check("connecting: the line may put them through, to his own cell", [t["name"] for t in patch[0]["general_tools"]] == ["end_call", "press_digit", "transfer_call"] and patch[0]["general_tools"][2]["transfer_destination"]["number"] == "+15555550100")
REFUSE[:] = [lambda path, body: bool(body) and any(t["name"] == "transfer_call" for t in body.get("general_tools") or [])]
d, r = call()
check("... if Retell refuses that tool, the call goes out without it", r.get("call_id") and len([1 for m, *_ in NET if m == "PATCH"]) == 2, r)
REFUSE[:] = [lambda path, body: path == "v2/create-phone-call"]
d, r = call()
check("a call that Retell refuses can be tried again with another yes", r.get("retryable") and "422" in r["error"] and d["confirm_id"] in C.PENDING, r)
REFUSE.clear()
gone, code = C.go(d["confirm_id"])
check("... and then it goes", code == 200)
until(lambda: (C.LIVE.get(gone.get("call_id")) or {}).get("done"))                     # its report comes before the next call begins
for status, outcome in (("not_connected", "no answer"), ("error", "error")):
    NEXT["call_status"] = status
    call()
    if C.call_report.LAST["outcome"] != outcome or G.added:
        check(f"a call that ends with {status}", False, C.call_report.LAST)
check("nobody picked up, and the line broke: said without asking the brain", True)
NEXT["call_status"] = "ended"
BRAIN.pop("have just made a phone call")
NEXT["call_analysis"] = {"call_summary": "They were open."}
wanted("inquiry", question="open?")
call()
check("no brain to read it: Retell's own summary", call_report.LAST["summary"] == "They were open." and call_report.LAST["outcome"] == "done (unread)")
del NEXT["call_analysis"]

# ---- ringing back
report("They have no seven, sir, but offered eight.", "declined", "tonight at 8")
wanted("booking", party_or_service="a table for four", datetime="tonight at 7", name="Riley")
call_report.LAST.clear()
call()
wanted("booking", callee="them", say="x")
call_report.LAST.update(outcome="declined")
d, r = call("call them back and say yes")
patch = next(b for m, p, b, _ in NET if m == "PATCH")
check("ringing back accepts what they offered, and he speaks first", d["callee"] == "Luigi's" and d["number"] == "+15555550123" and "back and take it" in d["ask"] and "tonight at 8" in patch["begin_message"].lower() and "a table for four" in patch["begin_message"], (d, patch["begin_message"]))
states = {s["name"]: s for s in patch["states"]}
check("... he can only hang up once the booking is read back", patch["starting_state"] == "talking" and [t["name"] for t in patch["general_tools"]] == ["press_digit"] and not states["talking"]["tools"] and [t["name"] for t in states["leaving"]["tools"]] == ["end_call"])
REFUSE[:] = [lambda path, body: bool(body and body.get("states"))]
call_report.LAST.update(outcome="declined")
d, r = call("call them back and say yes")
check("... a line without such states gets the plain script", r.get("call_id") and [b["states"] for m, p, b, _ in NET if m == "PATCH"][-1] is None)
REFUSE.clear()
call_report.LAST.update(outcome="booked", when="tonight at 8")
wanted("general", callee="them", objective="ask about parking")
d, _ = C.prepare_task("call them back and ask about parking")
check("once it is booked, another call there is an errand like any other", C.PENDING[d["confirm_id"]]["fields"] == {"objective": "ask about parking"})
wanted("booking", callee="them", say="x")
call_report.LAST.update(outcome="voicemail left")
d, _ = C.prepare_task("call them back")
check("after a voicemail nothing was offered: a fresh call", "take it" not in d["ask"] and not C.PENDING[d["confirm_id"]].get("called_back"))
call_report.LAST.update(outcome="declined", ts=time.time() - 4000)
check("... and an hour later 'them' is nobody he knows", C.prepare_task("call them back", number_given="5555550123")[0]["callee"] == "them")

# ---- several places
report("Fifty dollars, sir.", "answered", None)
wanted("sweep", callee="", callees=["Ann's Garage", "Bob's Garage", "nowhere"], ask="what is an oil change")
BRAIN["called several places"] = "Ann's is cheaper, sir."
NET.clear(), TOLD.clear(), CARDS.clear()
d, code = C.prepare_task("call three garages")
check("a ring-round names whom he found and whom not", code == 200 and d["count"] == 2 and "Ann's Garage" in d["ask"] and "no number for nowhere" in d["ask"], d)
r, code = C.go(d["confirm_id"])
until(lambda: CARDS)
check("... and ends in one comparison", r["count"] == 2 and len(CARDS) == 1 and "Ann's is cheaper" in CARDS[0][1] and "Bob's Garage: answered" in CARDS[0][1] and len(TOLD) == 1 and not C.SWEEPS, (r, CARDS))
wanted("sweep", callees=["nowhere", "Ann's"], ask="x")
check("... it takes two", C.prepare_task("call them")[1] == 400)

# ================================================================ 4. his own phone
NEXT["transcript"] = "Agent: The kickoff.\nUser: If Monday is free, book it."
BRAIN["Which orders"] = '{"orders": ["see whether Monday at ten is free, and if so book the kickoff"]}'
BRAIN["has just done what"] = "Done, sir. Monday was free, and the kickoff is booked."
d, code = C.prepare_task("call me")
check("“call me” asks first, like every call", code == 200 and d["number"] == "+15555550100" and d["callee"] == "you" and not NET[len(NET):])
TOLD.clear(), CARDS.clear(), NET.clear(), TASKS.clear()
C.go(d["confirm_id"])
until(lambda: len(CARDS) > 1)
check("an order from a call without the phone code is not carried out: it is told, and waits for a yes", not TASKS and call_report.held() and any("Without your phone code" in t and "Monday at ten" in t for t in TOLD)
      and any(c[0] == "📞 Waiting for your yes" for c in CARDS), (TASKS, TOLD, CARDS))
TOLD[:] = [t for t in TOLD if "Without your phone code" not in t]
check("... the yes does it, once", call_report.do_held()["ok"] and not call_report.held())
until(lambda: any(c[0] == "📞 Done, from your call" for c in CARDS))
patch = next(b for m, p, b, _ in NET if m == "PATCH")
check("he greets him, and can only hang up", patch["begin_message"].startswith("Good day, sir") and [t["name"] for t in patch["general_tools"]] == ["end_call"])
check("what he orders on that call is done, and confirmed once", len(TASKS) == 1 and "Monday at ten" in TASKS[0] and "approved" in TASKS[0] and [t for t in TOLD if t.startswith("✅ Done, sir.")] and any(c[0] == "📞 Done, from your call" and c[2]["speak"] for c in CARDS), (TASKS, TOLD, CARDS))
check("... the call itself is only a quiet card", len(TOLD) == 1 and CARDS[0][2]["source"] == "desk")
BRAIN["Which orders"] = '{"orders": []}'
wanted("general", callee="the florist", objective="ask for tulips")
TOLD.clear()
C.call_me("your morning briefing", "The news.", "brief")
until(call_report.held)
check("what is decided during a briefing waits in the same way", not any("From the briefing" in t for t in TOLD) and "call the florist" in call_report.HELD["wishes"], TOLD)
call_report.do_held()
until(lambda: any("From the briefing" in t for t in TOLD))
check("what he decides during the briefing is done", any("ringing the florist" in t and "“the invoice” is done" in t and "“water the plants” is noted" in t for t in TOLD), TOLD)
TASKS.clear()
BRAIN["Which orders"] = '{"orders": ["water the garden"]}'
call_report.orders({"trusted": True, "task": "x", "person": "Riley"}, "Agent: Hello.\nUser: Water the garden.")
check("with the phone code the order is carried out at once", len(TASKS) == 1 and "water the garden" in TASKS[0].lower() and not call_report.held(), TASKS)
BRAIN["Which orders"] = '{"orders": []}'
check("“my number is …” is kept, in the settings too, and the file stays private", web("/calls_mynumber", {"number": "five five five five five five oh one oh nine"})[0]["number"] == "+15555550109" and CFG["telephony"]["callback"] == "+15555550109"
      and json.load(open(CONF))["telephony"]["callback"] == "+15555550109" and web("/calls_mynumber", {"number": "blue"})[1] == 400)
os.chmod(CONF, 0o600)
C.set_callback("5555550100")
check("... with the rights it had", os.stat(CONF).st_mode & 0o777 == 0o600)
check("“do you have my number”", "(555) 555-0100" in web("/calls_myinfo", {})[0]["say"])
check("urgent calls: on, off, and kept", web("/calls_urgent", {"on": True})[0]["on"] is True and tools.load_json("jarvis-callring.json", {})["urgent"] is True)
RANG = []
real_call_me, C.call_me = C.call_me, lambda headline, details="", kind="alert": (RANG.append((headline, kind)), ("c", None))[1]
C.card_hook({"title": "Water in the cellar", "priority": "high", "source": "house"})
C.card_hook({"title": "Fire", "priority": "high", "source": "house"})
C.card_hook({"title": "x", "priority": "high", "source": "calls"})
C.card_hook({"title": "y", "priority": "normal", "source": "house"})
until(lambda: RANG)
check("something urgent rings him, once in ten minutes, and calls never ring him about calls", [h for h, _ in RANG] == ["Water in the cellar"], RANG)
web("/calls_urgent", {"on": False})
web("/calls_ringme", {})
RANG.clear()
C.card_hook({"title": "The film is ready", "source": "missions"})
C.card_hook({"title": "Another", "source": "missions"})
until(lambda: RANG)
check("“call me when it's done” rings once", RANG == [("that job is done: The film is ready", "alert")], RANG)
CFG["telephony"]["callback"] = ""
check("without his number he says so, and stopping still works", web("/calls_urgent", {"on": True})[1] == 400 and web("/calls_ringme", {})[1] == 400 and web("/calls_callme", {})[1] == 400 and web("/calls_urgent", {"on": False})[1] == 200 and web("/calls_briefcall", {"off": True})[1] == 200)
CFG["telephony"]["callback"] = "+15555550100"

# ================================================================ 5. the calendar
NEXT["transcript"] = "Agent: Hi\nUser: Eight it is."


def book(outcome="booked", when="tonight at 8", person="Riley"):
    report("Booked for eight tonight, sir.", outcome, when)
    wanted("booking", party_or_service="a table for four", datetime="tonight at 7")
    call_report.LAST.clear()
    tools.PENDING.clear()
    return call(sid=person)


d, r = book()
check("a booking ends with a question, and nothing is written", C.LIVE[r["call_id"]]["summary"].endswith(call_report.ASK) and not G.added and tools.PENDING["Riley"]["name"] == "booking_to_calendar")
a = tools.answer_pending(CFG, "Riley", "yes please")
check("a plain yes puts it there, with the time that was booked, not the one he had asked for", a and a["result"]["ok"] and G.added == [("gcal_add", {"text": "a table for four at Luigi's, tonight at 8"})] and not call_report.OFFER, (a, G.added))
book()
a = tools.answer_pending(CFG, "Riley", "no")
check("a no is a no: nothing is written, and he isn't reminded", a["confirmed"] is False and not G.added and not call_report.OFFER)
book()
TOLD.clear()
call_report.remind()
call_report.remind()
check("no answer: he is told once that it isn't there, and nothing is written", len(TOLD) == 1 and "is not on your calendar" in TOLD[0] and not G.added, TOLD)
check("... a yes the next morning still finds it", call_report.offer_stands() and tools.run(CFG, "Riley", "booking_to_calendar", {"when": "tonight at 9"})["ok"] and G.added[-1][1]["text"].endswith("tonight at 9"))
book()
kept = dict(call_report.OFFER)
call_report.OFFER.clear()
call_report.wake_offer()
check("a restart in between forgets nothing", call_report.OFFER == kept)
tools.save_json(call_report.OFFER_FILE, {"pending": {"ts": time.time() - 50, "callee": "The Spa", "variables": {"party_or_service": "a massage", "datetime": "Friday at 3"}, "summary": "x", "verified": True}, "resolved": None})
call_report.OFFER.clear()
call_report.wake_offer()
check("... also one that was written by an older version", call_report._booking() == "a massage at The Spa, Friday at 3", call_report.OFFER)
d, r = book("done (unread)", None)
check("when he couldn't tell how it ended, the question says so", "If it is booked: shall I" in C.LIVE[r["call_id"]]["summary"])
G.wrong = True
a = tools.answer_pending(CFG, "Riley", "yes")
check("a calendar that refuses is reported, and the offer stands", a["result"]["ok"] is False and "no such calendar" in a["result"]["error"] and call_report.offer_stands(), a)
G.wrong = False
call_report.drop_offer("test")
tools.PENDING["Riley"] = {"name": "door_unlock", "args": {}, "summary": "unlock the door", "t": time.time()}
report()
call(sid="Riley")
check("a question that is already waiting keeps its yes", tools.PENDING["Riley"]["name"] == "door_unlock" and call_report.offer_stands())
tools.PENDING.clear()
for outcome in ("not booked", "no answer", "declined", "cancelled", "couldn't book"):
    d, r = book(outcome)
    if call_report.ASK in C.LIVE[r["call_id"]]["summary"]:
        check(f"“{outcome}” is no booking", False)
G.on = False
d, r = book()
check("no booking, or no calendar: no question", call_report.ASK not in C.LIVE[r["call_id"]]["summary"])
G.on = True
CFG["telephony"]["calendar_followup"] = False
d, r = book()
check("... nor when he switched that off", call_report.ASK not in C.LIVE[r["call_id"]]["summary"])
del CFG["telephony"]["calendar_followup"]

# ================================================================ 6. what they said, the briefing, before a meeting
for i in range(3):
    call_report.keep({"callee": "The Plumber", "number": "+1", "kind": "inquiry", "task": "the leak", "outcome": "answered", "summary": f"He comes on day {i}."})
rows = web("/calls_recall", {"q": "what did the plumber say"})[0]
check("“what did the plumber say” finds it, the newest first", rows["count"] == 3 and "day 2" in rows["say"].split("The Plumber")[1] and web("/calls_recall", {"q": "zeppelin"})[0]["count"] == 0, rows)
with open(os.path.join(tools.DATA, call_report.HISTORY), "a") as f:
    f.write("{broken\n")
check("... a damaged line doesn't hide the others", call_report.history("plumber"))
BRAIN["morning briefing"] = lambda text: "GOT " + text[:200]
check("the briefing: calendar and mail, as they are, then what the hub noticed", morning_call.words().startswith("GOT CALENDAR TODAY: Dentist, 3 PM\nUNREAD MAIL: Dana: the oauth token") and "Two notes since yesterday." in morning_call.words(), morning_call.words())
G.on = False
real_task = call_host.HOST["tool_task"]
call_host.HOST["tool_task"] = lambda t: ({"answer": "The calendar has the dentist at three, and there is a letter from Dana.", "tools_used": ["zap"]}, None)
check("without Google, tools of another kind may know", morning_call.words().startswith("The calendar has the dentist"))
call_host.HOST["tool_task"] = lambda t: ({"answer": "I got a 401: the token has expired, and the mail is not connected here.", "tools_used": ["zap"]}, None)
check("... an error message is never read down the phone", morning_call.words().startswith("GOT TODAY: ") and "Parcel" in morning_call.words() and "can't be reached" in SAID[-1][0], morning_call.words())
BRAIN.pop("morning briefing")
check("... and with nothing at all he still has a sentence", "didn't come together" in morning_call.words())
G.on, call_host.HOST["tool_task"] = True, real_task
said, code = web("/calls_briefcall", {"at": "half past seven"})
check("“every morning at half past seven”", code == 200 and C.RING["brief_at"] == "07:30" and "7:30 in the morning" in said["say"] and web("/calls_briefcall", {"at": "whenever"})[1] == 400 and C.RING["brief_at"] == "07:30", said)
C.RING.clear()
C.RING.wake()
check("... is still known after a restart", C.RING["brief_at"] == "07:30")
ticks, RANG[:] = [], []


class Clock:
    strftime = staticmethod(lambda f, *a: "07:30" if f == "%H:%M" else "2026-01-02")

    @staticmethod
    def sleep(s):
        ticks.append(s)
        if len(ticks) > 3:
            raise SystemExit


morning_call.time, real_time = Clock, morning_call.time
try:
    morning_call.every_day(C.RING, lambda: True, lambda: RANG.append(1))
except SystemExit:
    pass
morning_call.time = real_time
until(lambda: RANG)
check("at that time he is rung, once", RANG == [1] and C.RING["last_brief"] == "2026-01-02", RANG)
check("a meeting that begins soon: not the one after it, not a birthday", morning_call.soon() == [("Kickoff", "soon")], morning_call.soon())
BRAIN["has a meeting shortly"] = lambda text: "Bring the plan." if "Bring the plan" in text and "tulips" in text else "NOTHING"
check("... with what the notes know about it", morning_call.know_about("Kickoff") == "Bring the plan.")
BRAIN["has a meeting shortly"] = "NOTHING"
check("... or nothing, rather than something made up", morning_call.know_about("Kickoff") == "")
C.call_me = real_call_me

# ================================================================ 7. what is gone: nobody can ring Jarvis on this line
src = "".join(open(os.path.join(SRC, f), encoding="utf-8").read() for f in ("calls_link.py", "call_report.py", "call_host.py", "morning_call.py", "retell_line.py", "phone_words.py"))
check("no tunnel, no listener, no question to Retell about calls that came in", not any(x in src for x in ("cloudflared", "HTTPServer", "subprocess", "list-calls", "create-agent", "trycloudflare")))
CFG["telephony"].update(hotline=True, graceline=True, hotline_agent_id="hot-1", hotline_llm_id="llm-hot")
json.dump(CFG, open(CONF, "w"))
open(os.path.join(tools.DATA, "jarvis-graceline.json"), "w").write("{}")
NUMBER.update(inbound_agents=[{"agent_id": "hot-1"}], inbound_webhook_url="https://x.trycloudflare.com/inbound/t")
NET.clear()
REFUSE[:] = [lambda path, body: path.startswith("get-phone-number")]
R.take_down_hotline()
check("a hotline that was on: while Retell can't be reached, it is remembered", CFG["telephony"]["hotline_agent_id"] == "hot-1")
REFUSE.clear()
R.take_down_hotline()
patches = {p: b for m, p, b, _ in NET if m == "PATCH"}
check("... then the number answers nobody, and the dead tool leaves both agents", patches.get("update-phone-number/+15555550199") == {"inbound_agents": None, "inbound_webhook_url": None}
      and [patches[f"update-retell-llm/llm-{k}-1"] for k in ("booking", "inquiry")] == [{"general_tools": [{"name": "end_call"}]}] * 2, patches)
check("... and its settings and its key are gone, everything else stays", not [k for k in {**CFG["telephony"], **json.load(open(CONF))["telephony"]} if "line" in k] and json.load(open(CONF))["telephony"]["agents"] == CFG["telephony"]["agents"]
      and not os.path.exists(os.path.join(tools.DATA, "jarvis-graceline.json")))
NET.clear()
R.take_down_hotline()
check("... once", not NET)
CFG["telephony"].update(hotline_agent_id="hot-1")
json.dump(CFG, open(CONF, "w"))
NUMBER.clear(), NUMBER.update(inbound_agents=[{"agent_id": "somebody-elses"}])
R.take_down_hotline()
check("another agent that got the number since keeps it", not [1 for m, p, *_ in NET if p.startswith("update-phone")] and "hotline_agent_id" not in CFG["telephony"])

# ================================================================ 8. making the agents
import contextlib  # noqa: E402

import setup_phone  # noqa: E402
os.chdir(WORK)                                                          # setup_phone.py goes to its own folder when it is loaded


def setup(tel, dry=False):
    json.dump({"people": ["Riley"], "telephony": tel}, open(CONF, "w"))
    NET.clear()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            setup_phone.main(dry)
        except SystemExit as e:
            print("EXIT", e)
    return out.getvalue(), json.load(open(CONF))["telephony"], [p for m, p, *_ in NET]


made, real_cloud = [], languard.open_cloud


def making(req, wait, reason=""):
    path = req.full_url[len(R.API):]
    if path.startswith("create-"):
        body = json.loads(req.data)
        NET.append(("POST", path, body, reason))
        made.append((path, body))
        return io.BytesIO(json.dumps({"llm_id": f"l{len(made)}", "agent_id": f"a{len(made)}"}).encode())
    return real_cloud(req, wait, reason)


languard.open_cloud = making
out, tel, paths = setup({"api_key": "PUT-YOUR-KEY"})
check("without a key nothing is asked of Retell", "EXIT" in out and not paths, out)
out, tel, paths = setup({"api_key": "key-of-retell"}, dry=True)
check("--dry changes nothing", not paths and "agents" not in tel and out.count("would be made") == 3, out)
out, tel, paths = setup({"api_key": "key-of-retell", "agents": {"booking": "PUT-BOOKING-AGENT-ID", "inquiry": "inquiry-1"}, "voice_id": "v9"})
brains = [b for p, b in made if p == "create-retell-llm"]
check("only what is missing is made, in the chosen voice, and he waits for their hello", set(tel["agents"]) == {"booking", "inquiry", "general"} and tel["agents"]["inquiry"] == "inquiry-1" and tel["agent_id"] == tel["agents"]["general"] and len(brains) == 2
      and all(b["voice_id"] == "v9" for p, b in made if p == "create-agent") and all(b["begin_message"] == "" for b in brains) and "{{party_or_service}}" in brains[0]["general_prompt"] and "Riley" in brains[0]["general_prompt"], (out, tel))
REFUSE[:] = [lambda path, body: (_ for _ in ()).throw(OSError("no line"))]
out, tel, paths = setup({"api_key": "key-of-retell", "agents": {"booking": "b"}})
check("when Retell can't be reached, no second agent is made", "Nothing was changed" in out and tel["agents"] == {"booking": "b"}, out)
REFUSE.clear()

shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
