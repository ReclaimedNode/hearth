#!/usr/bin/env python3
"""Section A, offline: assist (capture, loops, people, activity log), persona (per person), notify (Home Assistant app),
and V8.1 calls.py's former Claude Haiku jobs on the household brain. Fakes: the brain and Home Assistant.

    python3 tests/test_section_a.py      (run from a COPY of the Jarvis folder: it writes notes and data)
"""
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-a-")
# copy only what Jarvis needs to run: the code, the bays, the notes, the viewer (no model caches, data, logs or venvs)
for f in os.listdir(SRC):
    src = os.path.join(SRC, f)
    if f.endswith((".py", ".json")) or f in ("bays", "notes", "viewer", "agent"):
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(WORK, f), ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "vendor"))
        else:
            shutil.copy(src, os.path.join(WORK, f))
os.makedirs(os.path.join(WORK, "viewer", "vendor"), exist_ok=True)
os.chdir(WORK)
sys.path.insert(0, WORK)
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail and not ok else ""))


# ---- fake Home Assistant
POSTS = []


class HA(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = json.dumps([{"domain": "notify", "services": {"mobile_app_sams_iphone": {}, "mobile_app_rileys_iphone": {}, "persistent": {}}}]).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        POSTS.append((self.path, json.loads(self.rfile.read(n) or b"{}")))
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b"[]")


ha_srv = ThreadingHTTPServer(("127.0.0.1", 0), HA)
threading.Thread(target=ha_srv.serve_forever, daemon=True).start()

import server  # noqa: E402

cfg = server.load_config()
cfg["home_assistant"] = {"url": f"http://127.0.0.1:{ha_srv.server_address[1]}", "token": "test-token",
                         "notify": {"Sam": "mobile_app_sams_iphone", "Riley": "notify.mobile_app_rileys_iphone"}}
cfg.setdefault("bays", {})["person"] = "Sam"
cfg["owner"], cfg["people"] = {**(cfg.get("owner") or {}), "name": "Sam"}, ["Sam", "Riley"]      # on a family's hub the config names a real owner; these checks are about Sam
import bay_adapter  # noqa: E402
import tools  # noqa: E402

EXTRACT = {"notes": [{"text": "Use the Guatemala lot for the cafe quote", "about": "Maple Corner Cafe"}],
           "to_do": [{"text": "call Dana about the invoice", "when": ""}],
           "open": ["waiting on Mike Johnson to confirm the grinder order"],
           "people": [{"name": "Mike Johnson", "note": "buyer at Acme, ordering 4 GPUs"}, {"name": "Sam", "note": "that is the owner"}]}
ASKED = []


def fake_call_model(messages, system="", max_tokens=700):
    ASKED.append(system)
    if "gave Sam the morning briefing" in system:
        return 'Here: {"callbacks": [{"callee": "Luigi", "about": "the table"}, {"about": "nobody"}], "close_loops": ["the grinder"], "new_tasks": "oops"}', None
    if "worth keeping" in system:
        return json.dumps(EXTRACT), None
    return "Good morning, sir. Two meetings and one urgent email from Dana.", None


bay_adapter.call_model = fake_call_model
for m in ("assist_link", "persona_link", "notify_link"):
    server.LOADED_TOOL_MODULES[m] = __import__(m)
bay_adapter.STATE["cfg"] = cfg
for m in ("bay_adapter", "assist_link", "notify_link"):
    server.LOADED_TOOL_MODULES[m].boot(cfg) if m == "notify_link" else None
bay_adapter.STATE["cfg"] = cfg
server.LOADED_TOOL_MODULES["notify_link"].boot(cfg)

# ---- persona: per person, silent at defaults (lang_link adds its own standing language line to every prompt: not persona)
persona_sys = lambda who, q: server.LOADED_TOOL_MODULES["persona_link"]._system(cfg, who, q) or ""  # noqa: E731
check("persona: default adds nothing to the prompt", persona_sys("Sam", "hello") == "")
r = tools.run(cfg, "Sam", "persona_set", {"humor": 95, "skin": "pirate"})
check("persona: Sam sets humor 95 + pirate", r.get("ok"), r)
sj = server.hook_text("system", cfg, "Sam", "hello")
check("persona: Sam's prompt carries the pirate + humor", "sea captain" in sj and "Humor 95%" in sj, sj[:120])
check("persona: a character that no longer exists is the butler again, dials kept",
      (tools.save_json("persona.json", {"Kim": {"skin": "glados", "dials": {"humor": 10}}, **tools.load_json("persona.json", {})}),
       "butler" in persona_sys("Kim", "hi") and "Humor 10%" in persona_sys("Kim", "hi"))[1], persona_sys("Kim", "hi"))
check("persona: nothing in it calls the person sir (address_link decides that)", "sir" not in persona_sys("Sam", "hello").lower())
check("persona: Riley is untouched", persona_sys("Riley", "hello") == "")
r = tools.run(cfg, "Sam", "persona_set", {"reset": True})
check("persona: reset back to the butler", r.get("ok") and persona_sys("Sam", "hi") == "")
tools.run(cfg, "Sam", "remember_gag", {"trigger": "toaster firmware", "line": "the toaster that demanded a firmware update"})
check("persona: running gag comes back when it fits", "toaster" in server.hook_text("context", cfg, "Sam", "any news on the toaster firmware?"))

# ---- assist: capture -> note + loop + person
r = tools.run(cfg, "Sam", "capture", {"text": "Thinking out loud: we should use the Guatemala lot for the cafe quote, "
                                                 "still waiting on Mike Johnson to confirm the grinder order, and I need to call Dana about the invoice."})
check("assist: capture files things", r.get("ok") and "note" in (r.get("filed") or ""), r)
notes_dir = os.path.join(WORK, "notes", "remembered")
made = [f for f in os.listdir(notes_dir)] if os.path.isdir(notes_dir) else []
check("assist: the note is a real file in the galaxy", any("Guatemala" in f or "Guatemala" in open(os.path.join(notes_dir, f)).read() for f in made), made)
loops = tools.run(cfg, "Sam", "open_loops", {})["open_loops"]
check("assist: open loops tracked (promise + undated reminder)", len(loops) >= 2, loops)
check("assist: people remembered -> context hook", "Mike Johnson" in server.hook_text("context", cfg, "Sam", "what's my history with Mike Johnson?"))
A = server.LOADED_TOOL_MODULES["assist_link"]
check("assist: the owner's own name is asked for, and is not filed as somebody he knows", A._owner() + " said or dictated" in ASKED[0] and A._owner() not in [r["name"] for r in A._lines(A.PEOPLE)], ASKED[0][:80])
check("assist: a first name is enough, a word that only looks like one is not",
      "buyer at Acme" in A.person_block("what's my history with Mike?") and not A.person_block("what does the mike cost") and "buyer" in tools.run(cfg, "Sam", "recall", {"query": "mike"})["people"])
check("assist: a call to Luigi's does not tick off the call to Dana (it used to)", A.auto_close_for_callee("Luigi's Pizza") is None and len(A.open_loops()) == len(loops))
check("assist: a call to Dana does", "Dana" in (A.auto_close_for_callee("Dana Smith") or "") and len(A.open_loops()) == len(loops) - 1)
check("assist: words that fit nothing close nothing", not tools.run(cfg, "Sam", "close_loop", {"match": "I called the bank back"}).get("ok"))
check("assist: the same item twice is one item", A.add_loop("Send the invoice to Bob") == A.add_loop("send the invoice to bob"))
check("assist: the briefing says what is open and what was captured", "Still open: waiting on Mike" in A.loop_digest(0) and "1 note (Maple Corner Cafe)" in A.digest_recent(), (A.loop_digest(0), A.digest_recent()))
check("assist: nothing is as old as four hours yet", A.loop_digest() == "")
d = A.parse_decisions("transcript")
check("assist: decisions from the briefing call, whatever shape the brain gives them", d == {"callbacks": [{"callee": "Luigi", "about": "the table"}], "close_loops": ["the grinder"], "tasks_done": [], "new_tasks": []}, d)
_l = [{"id": str(i), "ts": 1, "text": f"item {i}", "status": "closed" if i % 2 else "open"} for i in range(260)]
_was = tools.load_json(A.LOOPS, []); A._keep(_l)
check("assist: a long list drops finished items, never an open one", len(A._loops()) == 200 and len(A.open_loops()) == 130, len(A._loops())); A._keep(_was)
r = tools.run(cfg, "Sam", "close_loop", {"match": "Mike Johnson grinder order"})
check("assist: close a loop", r.get("ok"), r)
check("assist: a dated thing becomes a reminder, an unclear time an open item", A._remind("ring Bob", "tomorrow at 9am", "Sam") == "reminder" and A._remind("ring Bob", "when the moon is full", "Sam") == "open item")
server.hook_after(cfg, "Sam", "how fast do orders ship?", "Same day, sir.", [])
import time; time.sleep(0.5)
ep = os.path.join(tools.DATA, "jarvis-episodes.jsonl")
check("assist: activity log written (private)", os.path.exists(ep) and oct(os.stat(ep).st_mode)[-3:] == "600")
check("assist: activity search", any("ship" in e for e in tools.run(cfg, "Sam", "recall", {"query": "when did I first ask how fast orders ship"})["activity"]))

# ---- notify via Home Assistant
r = tools.run(cfg, "Sam", "notify_phone", {"message": "The Dell order shipped."})
check("notify: own phone, no confirmation needed", r.get("ok") and POSTS and POSTS[-1][0] == "/api/services/notify/mobile_app_sams_iphone", (r, POSTS[-1:]))
r = tools.run(cfg, "Sam", "notify_family", {"to": "Riley", "message": "Dinner at 7"})
check("notify: someone else's phone asks first", r.get("needs_confirmation"), r)
ans = tools.answer_pending(cfg, "Sam", "yes")
check("notify: yes sends it to Riley", ans and ans["result"].get("ok") and POSTS[-1][0].endswith("mobile_app_rileys_iphone"), ans)
r = tools.run(cfg, "Sam", "remind_me", {"when": "in 20 minutes", "message": "call Dana"})
check("remind_me: defaults to the phone notification", r.get("ok") and "on your phone" in r.get("say", ""), r)
tools.SENDERS["notify"](cfg, {"for": "Sam", "message": "call Dana"})
check("reminder clock: notify sender delivers", "call Dana" in POSTS[-1][1].get("message", ""))
# ---- 1.19.0: timers and the clock
for said, secs in (("10 minutes", 600), ("1 hour 30 minutes", 5400), ("90 seconds", 90), ("half an hour", 1800),
                   ("an hour and a half", 5400), ("twenty minutes", 1200), ("1:30", 90), ("12", 720)):
    check(f"timer: '{said}' reads as {secs} s", tools.parse_duration(said) == secs, tools.parse_duration(said))
try:
    tools.parse_duration("whenever"); check("timer: nonsense is refused", False)
except tools.ToolError:
    check("timer: nonsense is refused", True)
check("timer: the word 'timer' brings the phone tools along", "phone" in tools.wanted_groups("set a timer for 10 minutes"))
r = tools.run(cfg, "Sam", "set_timer", {"duration": "12 minutes", "label": "pasta"})
check("set_timer: runs with no confirmation and says when it ends", r.get("ok") and "12 minutes" in r.get("say", "")
      and "ending at" in r.get("say", ""), r)
jobs = [j for j in tools.load_json("schedule.json", []) if j.get("kind") == "timer"]
check("set_timer: one timer job on the notify channel, about 12 minutes out",
      len(jobs) == 1 and jobs[0]["channel"] == "notify" and 700 < jobs[0]["at"] - __import__("time").time() <= 720, jobs)
r = tools.run(cfg, "Sam", "timers_left", {})
check("timers_left: lists the pasta timer", r.get("ok") and r["timers"] and r["timers"][0]["label"] == "pasta", r)
tools.SENDERS["notify"](cfg, jobs[0])
check("timer: the notify sender delivers 'Time's up: pasta'", "Time's up: pasta" in POSTS[-1][1].get("message", ""))
import server as _server
_nt = _server.now_text()
check("clock: the brain is told the time of day, not just the date", bool(__import__("re").search(r"\d{1,2}:\d{2} [AP]M", _nt)), _nt)

check("notify: phones listed from Home Assistant", __import__("notify_link").phones(cfg) == ["mobile_app_rileys_iphone", "mobile_app_sams_iphone"])

# ---- the telephone asks the household brain
cl = bay_adapter.BAY.get("calls")
if cl:
    import call_host
    call_host.HOST["ask"] = fake_call_model
    check("calls: small jobs go to the household brain", "Good morning" in call_host.ask("brief", "the briefing", 100))
check("bays: assist loaded", "assist" in bay_adapter.BAY, list(bay_adapter.BAY))

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed   (work copy: {WORK})")
sys.exit(0 if all(RESULTS) else 1)
