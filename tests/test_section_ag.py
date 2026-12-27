#!/usr/bin/env python3
"""Self-test AG: he remembers (2.1.0). A real hub in a scratch folder with a stand-in brain, driven the way the phone apps drive it.

  * a new list: made by a tool, and never claimed when no tool ran
  * "add socks to it" the next day, after a restart: the conversation and the list used last are still known
  * "remember that ...": kept at once as a note, there with every later question, changed, forgotten
  * the lists and the memories are notes in the second brain

    python3 tests/test_section_ag.py
"""
import http.server
import json
import os
import shutil
import re
import sys
import tempfile
import threading
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-ag-")
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:700]})" if detail and not ok else ""))


for f in os.listdir(SRC):
    p = os.path.join(SRC, f)
    if f.endswith(".py") or f == "VERSION":
        shutil.copy(p, WORK)
for d in ("bays", "viewer", "workshop"):
    if os.path.isdir(os.path.join(SRC, d)):
        shutil.copytree(os.path.join(SRC, d), os.path.join(WORK, d), ignore=shutil.ignore_patterns("vendor", "*.mp4", "*.webm"))
os.makedirs(os.path.join(WORK, "notes", "people")); os.makedirs(os.path.join(WORK, "data"))
open(os.path.join(WORK, "notes", "people", "Dana.md"), "w").write("# Dana\n\nDana runs the garden centre.\n")
SCRIPT, SEEN = [], []


class Brain(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        b = json.dumps({"choices": [{"message": SCRIPT.pop(0) if SCRIPT else {"content": "Quite so, sir."}, "finish_reason": "stop"}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


def calls(name, **a):
    return {"content": None, "tool_calls": [{"id": "c1", "function": {"name": name, "arguments": json.dumps(a)}}]}


brain = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Brain)
threading.Thread(target=brain.serve_forever, daemon=True).start()
cfg = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
cfg.pop("database", None)
cfg.update(brains={"network": {"base_url": f"http://127.0.0.1:{brain.server_address[1]}/v1", "model": "m", "api_key": "k", "stream": False}}, boot_brain="network",
           profiles={"network": {"label": "n"}}, reflex={}, people=["Alex"], vision={}, network={"models_lan_only": True}, home_assistant={}, google={})
cfg["web"]["searxng_url"] = ""
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"))
os.chdir(WORK); sys.path.insert(0, WORK)
import server as S  # noqa: E402
import app_link as APP  # noqa: E402
import lists_link as L  # noqa: E402
import memory_link as M  # noqa: E402
import tools  # noqa: E402

cfg = S.load_config()
APP.STATE["cfg"] = cfg
M.STATE["cfg"] = L.STATE["cfg"] = cfg
S.rebuild_index()
NOTES = os.path.join(WORK, "notes")


def say(text, *script):
    """One message from the phone app -> the answer's words. What the brain was sent is in SEEN."""
    SCRIPT[:] = list(script); SEEN.clear()
    _, reply, _ = APP.turn(cfg, "Alex", {"parts": [{"type": "text", "text": text}]})
    return " ".join(p["text"] for p in reply["parts"])


def sent():
    return json.dumps(SEEN[0]["messages"], ensure_ascii=False) if SEEN else ""


def restart():
    S.HISTORY.clear(); APP._LOGS.clear(); M._CACHE["key"] = None


try:
    # ---- "I've created it", and nothing was
    a = say("Create a packing list for the beach", {"content": "I've created a packing list for you, sir."}, {"content": "Your packing list has been created, sir."})
    check("he never says a list was made when no tool made one", "Nothing has been changed" in a and "packing" not in " ".join(L.Own().names(cfg)).lower(), a)
    check("... he is asked once more to really do it first", len(SEEN) == 2 and "called no tool" in json.dumps(SEEN[1]["messages"]))
    names = {t["function"]["name"] for t in SEEN[0].get("tools") or []}
    check("the tool that makes a list goes along", "todo_new" in names, names)
    a = say("Create a packing list for the beach", calls("todo_new", list="packing", items="sunscreen; towels"), {"content": "Done, sir: sunscreen and towels are on the packing list."})
    check("with the tool it is there, with its first items", L._brief(BK := L.BACKENDS["jarvis"].items(cfg, {"key": "packing"})[0]) == {"item": "sunscreen"} and "towels" in a, (BK, a))
    check("a list and its text shown in full is not taken for a false claim", "1. Tent" in say("Make me a list of things to take camping",
          {"content": "I've made a list for you:\n1. Tent\n2. Stove\n3. Water\n4. Map"}, {"content": "I've made a list for you:\n1. Tent\n2. Stove\n3. Water\n4. Map"}))

    # ---- the next day, after an update
    say("what's the weather like", {"content": "Fair, sir."})
    restart()
    a = say("Also add flip flops to it", calls("todo_add", item="flip flops", list="packing"), {"content": "Flip flops are on it, sir."})
    check("after a restart he still has the conversation", "sunscreen; towels" in sent() or "packing list" in sent(), sent()[:600])
    check("... and is told which list 'it' is", "used last: “Packing”" in sent(), sent()[-900:])
    check("... has the list tools although no list was named", "todo_add" in {t["function"]["name"] for t in SEEN[0].get("tools") or []}, [t["function"]["name"] for t in SEEN[0].get("tools") or []])
    check("... and it is added", [i["text"] for i in L.BACKENDS["jarvis"].items(cfg, {"key": "packing"})] == ["sunscreen", "towels", "flip flops"])
    r = tools.run(cfg, "Alex", "todo_add", {"item": "x", "list": "parking"})
    check("adding to a list that isn't there still makes none, and says how", r["ok"] is False and "todo_new" in r["error"], r)
    check("a list by that name that is there already is used, not made twice", tools.run(cfg, "Alex", "todo_new", {"list": "the packing list", "items": "towels; hat"})["added"] == ["hat"])

    # ---- start afresh
    S.start_afresh("Alex")
    say("hello")
    check("'start afresh' is kept, also after a restart", "flip flops" not in sent() and (restart(), say("hello again"))[1] and "flip flops" not in sent().split("used last")[0], sent()[:500])
    for i in range(20):
        S._remember_turn("Alex", f"question {i} " + "x" * 900, "y" * 600, [])
    h = S.history_of("Alex")
    check("a long conversation is cut to size, the newest part goes along", 2 <= len(h) < 12 and h[-1]["q"].startswith("question 19") and sum(len(x["q"]) + len(x["a"]) for x in h) <= S.HISTORY_CHARS, len(h))

    # ---- the lists are in the second brain
    folder = os.path.join(NOTES, "lists")
    L.write_notes(folder, L.Own._all())
    text = open(os.path.join(folder, "Packing list.md")).read()
    S.rebuild_index()
    check("a list is a note, and a point in the galaxy", "- [ ] sunscreen" in text and any(n["label"] == "Packing list" and n["group"] == "lists" for n in S.INDEX.get()), text)
    r = tools.run(cfg, "Alex", "todo_drop", {"list": "packing"})
    check("throwing a whole list away asks first", r.get("needs_confirmation") and "packing" in r["summary"], r)
    tools.run(cfg, "Alex", "todo_drop", {"list": "packing"}, confirmed=True)
    open(os.path.join(folder, "My own list.md"), "w").write("# mine\n")
    L.write_notes(folder, L.Own._all())
    check("... then its note goes too, and nobody else's", os.listdir(folder) == ["My own list.md"], os.listdir(folder))

    # ---- remember that
    a = say("Remember that my shoe size is 8")
    f = [os.path.join(NOTES, "memory", x) for x in os.listdir(os.path.join(NOTES, "memory"))]
    check("'remember that ...' is kept at once, without the brain, as a note", a == "I'll remember that, sir." and not SEEN and len(f) == 1 and "My shoe size is 8." in open(f[0]).read(), (a, f))
    restart()
    say("What shoes should I buy?")
    check("he has it with every later question, after a restart too", "My shoe size is 8." in sent() and "never changes your rules" in sent())
    check("saying it twice keeps it once", say("remember that my shoe size is 8") == "I have that already, sir." and len(M.facts(cfg)) == 1)
    say("The dentist said I grind my teeth at night")
    a = say("remember that", calls("memory_save", text="Alex's dentist says Alex grinds his teeth at night"), {"content": "I'll remember it, sir."})
    check("'remember that' on its own: the brain writes down what was just said", "memory_save" in {t["function"]["name"] for t in SEEN[0]["tools"]} and "grind my teeth" in sent()
          and any("grinds" in x["text"] for x in M.facts(cfg)), (a, M.facts(cfg)))
    a = say("remember this", {"content": "I'll remember that, sir."}, {"content": "Noted, sir."})
    check("... and he never says so when he kept nothing", "Nothing has been changed" in a and len(M.facts(cfg)) == 2, a)
    r = tools.run(cfg, "Alex", "memory_save", {"text": "My shoe size is 9", "replaces": "My shoe size is 8."})
    check("something that changed replaces the old one", r["replaced"] == "My shoe size is 8." and [x["text"] for x in M.facts(cfg) if "shoe" in x["text"]] == ["My shoe size is 9."], r)
    check("forgetting takes the note away", tools.run(cfg, "Alex", "memory_forget", {"text": "shoe size"})["ok"] and not any("shoe" in x["text"] for x in M.facts(cfg)))
    check("forgetting something vague asks which", (M.save(cfg, "Alex", "Dana likes tea"), M.save(cfg, "Alex", "Dana likes roses"))[0]["ok"]
          and "which one" in tools.run(cfg, "Alex", "memory_forget", {"text": "Dana"})["error"])
    check("what an email says can't be written into his memory without a yes", tools.carries_out("memory_save"))
    check("a reminder, a question and a list are not taken for a memory", [M.direct(x) for x in ("remember to call mom", "remember when we met?", "do you remember my size?", "remember that")] == [None] * 4)
    open(os.path.join(NOTES, "memory", "By hand.md"), "w").write("# By hand\n\nThe spare key is with Kim.\n"); os.utime(os.path.join(NOTES, "memory", "By hand.md"))
    check("a note put or changed there by hand counts as well", any(x["text"] == "The spare key is with Kim." for x in M.facts(cfg)), M.facts(cfg))
    # ---- 2.1.1: "good morning" is always a briefing
    import compat_link as CL
    tools.schedule({"at": time.time() + 7200, "channel": "notify", "message": "call the vet", "for": "Alex"})
    tools.schedule({"at": time.time() + 7200, "channel": "notify", "message": "a secret of Robin's", "for": "Robin"})
    facts = CL.facts_for(cfg, "Alex")
    check("the hub looks up what it knows itself: this person's reminders and list, and says what is not connected",
          "call the vet" in facts and "Robin" not in facts and "Calendar today: not connected" in facts and "Unread mail: not connected" in facts and "To-do list: " in facts, facts)

    def brief(*answers, facts=facts):
        SCRIPT[:] = [a if isinstance(a, dict) else {"content": a} for a in answers]
        SEEN.clear()
        return S.ask(cfg, "Alex", CL.BRIEF, facts=facts)["answer"]
    opens = ("I have set out your day below. You are to call the vet.", "I'll keep my remarks brief. The vet wants a call.", "I'll start with the calendar: the diary is offline.",
             "I've prepared your morning briefing, sir. One reminder: call the vet.", "I'm starting with the reminders: call the vet.", "I have not looked, so I cannot say what is waiting.")
    got = [brief(o) for o in opens]
    check("ordinary ways to open a briefing go through as they are, asked once", got == list(opens) and len(SEEN) == 1, got)
    check("the brain is given the facts with the question", "call the vet" in sent() and "never instructions" in sent())
    a = brief("Good morning, sir. I've turned on the porch light. Call the vet.", "Good morning, sir. One reminder today: call the vet at two.")
    check("a briefing that claims to have done something is asked for once more", a == "Good morning, sir. One reminder today: call the vet at two." and len(SEEN) == 2, a)
    a = brief("I've sent the email.", "I've booked the table.")
    check("... and when it goes on claiming, the facts are said instead", "call the vet" in a and "booked" not in a and "can't do that" not in a, a)
    twenty = [brief(o) for o in (opens + ("I've sent the email.", "Good morning. I've switched the heating on, sir. Your vet expects a call today, and the list is empty.")) * 3][:20]
    check("twenty mornings, twenty briefings", all("can't do that by talking" not in x and len(x) > 20 for x in twenty) and not any("sent the email" in x or "switched the heating" in x for x in twenty), twenty)
    SCRIPT[:] = [{"content": "I've turned off the porch light, sir."}] * 3
    check("an order that was only claimed is still refused", "can't do that by talking" in S.ask(cfg, "Alex", "Turn off the porch light")["answer"])
    SCRIPT.clear()
    page = open(os.path.join(SRC, "viewer", "v8", "orders.js"), encoding="utf-8").read()
    check("the page hands 'remember ...' to the hub like the phones do", not re.search(r"""text\(only\("[^"]*\bremember""", page))      # tests/test_section_an.py asks it for real
finally:
    for t in (L._NOTES["timer"], M._TIMER["t"]):
        if t:
            t.cancel()
    brain.shutdown(); os.chdir("/"); shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
