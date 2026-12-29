#!/usr/bin/env python3
"""Section L: the V8.1 install guide, phrase by phrase, on the hub.

Every example sentence the guide gives sir is said to server.ask with a fake brain that answers the way a good brain would
(it calls the tool that fits, when that tool is offered), or, where the guide's words only need to bring the right tools
along, checked against the tool groups. Fakes: the brain (an OpenAI-compatible server on loopback), the phone line
(call_me records instead of ringing), the missions runner and the teardown engine. Nothing leaves this machine.

    python3 tests/test_section_l.py      (copies Jarvis to a temporary folder first: it writes config and data)
"""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-l-")
for f in os.listdir(SRC):
    src = os.path.join(SRC, f)
    if f.endswith(".py") or f in ("bays", "notes", "viewer", "agent", "deploy"):
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(WORK, f), ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "vendor", "remembered"))
        else:
            shutil.copy(src, os.path.join(WORK, f))
os.makedirs(os.path.join(WORK, "viewer", "vendor"), exist_ok=True)
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:300]})" if detail and not ok else ""))


# ---------------------------------------------------------------- the fake brain
# What a good brain does with each of the guide's sentences: (tool, arguments). Only called when the tool is offered.
# brains that TALK instead of acting (they copy "done [tool]" replies from the history): the server must ask again
LAZY = {"Switch to Spanish, please.": ("set_language", {"language": "Spanish"})}
NEVER = {"Turn off the moon."}           # answers "done" in words every time: must be caught, never shown as done
PLAN = {
    "what brain are you on?": ("brain_status", {}),
    "switch to gemma 4": ("switch_brain", {"brain": "gemma 4"}),
    "back to your usual brain": ("switch_brain", {"brain": "your usual brain"}),
    "switch to your local brain": ("switch_brain", {"brain": "your local brain"}),
    "try on fable": ("switch_brain", {"brain": "fable"}),
    "back to default": ("switch_brain", {"brain": "default"}),
    "Put my name in. I'm Sam.": ("set_names", {"your_name": "Sam"}),
    "switch to Spanish": ("set_language", {"language": "Spanish"}),
    "parle-moi en français": ("set_language", {"language": "français"}),
    "back to English": ("set_language", {"language": "English"}),
    "Send me a reminder text at 9 tomorrow": ("remind_me", {"when": "9 tomorrow", "channel": "text", "message": "your reminder"}),
    "Give me a reminder call at 4:30 to call Dana": ("remind_me", {"when": "4:30", "channel": "call", "message": "call Dana"}),
    "Only ring me if something urgent comes up": ("urgent_line", {"on": True}),
    "Stop calling me": ("urgent_line", {"on": False}),
    "Call me when it's done": ("call_when_done", {}),
    "Call me with the briefing every morning at 8": ("briefing_calls", {"at": "8"}),
    "Stop the briefing calls": ("briefing_calls", {"off": True}),
    "build me a notes app like Apple Notes": ("mission_start", {"kind": "build", "brief": "a notes app like Apple Notes"}),
    "whip up a landing page for my bakery": ("mission_start", {"kind": "build", "brief": "a landing page for my bakery"}),
    "I need a habit tracker": ("mission_start", {"kind": "build", "brief": "a habit tracker"}),
    "make me a pomodoro timer": ("mission_start", {"kind": "buildapp", "brief": "a pomodoro timer"}),
    "put together a kanban board": ("mission_start", {"kind": "build", "brief": "a kanban board"}),
    "design me a portfolio site": ("mission_start", {"kind": "build", "brief": "a portfolio site"}),
    "build my own version of that": ("mission_start", {"kind": "build", "brief": "my own version of that", "from_teardown": True}),
    "open the notes app you built": ("open_build", {"which": "notes app"}),
    "open the last build": ("open_build", {"which": "last"}),
    "open the app you built": ("open_build", {}),
    "reverse engineer igloo dot inc": ("teardown_site", {"site": "igloo dot inc", "question": "reverse engineer igloo dot inc"}),
}
SEEN = {"systems": [], "offered": {}}


class Brain(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send({"data": [{"id": m} for m in ("dsv41-flash", "gemma4-12b", "qwen3.8-27b", "claude-fable-5-2", "studio-model")]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        msgs = body.get("messages") or []
        sys_txt = " ".join(str(m.get("content") or "") for m in msgs if m.get("role") == "system")
        last = msgs[-1] if msgs else {}
        offered = [t["function"]["name"] for t in body.get("tools") or []]
        msg = {"role": "assistant", "content": "At your service, sir."}
        if last.get("role") == "tool":
            r = json.loads(last.get("content") or "{}")
            msg["content"] = r.get("say") or ("Waiting for your yes, sir: " + r["summary"] if r.get("needs_confirmation") else
                                             "I'm afraid not, sir: " + str(r.get("error")))
        else:
            q = (re.search(r"Sir says: (.*)$", str(last.get("content") or ""), re.S) or [None, ""])[1].strip()
            if str(last.get("content") or "").startswith("You answered in words"):
                first = next((re.search(r"Sir says: (.*)$", str(m.get("content") or ""), re.S) for m in msgs
                              if m.get("role") == "user" and "Sir says:" in str(m.get("content") or "")), None)
                fq = first[1].strip() if first else ""
                SEEN.setdefault("nudged", []).append(fq)
                if fq in LAZY and LAZY[fq][0] in offered:
                    msg = {"role": "assistant", "content": None, "tool_calls": [
                        {"id": "c2", "type": "function", "function": {"name": LAZY[fq][0], "arguments": json.dumps(LAZY[fq][1])}}]}
                else:
                    msg["content"] = "Off it goes, sir [tool]."
                q = ""
            elif q in LAZY or q in NEVER:
                msg["content"] = "Consider it done, sir. Off it goes [tool]."
                q = ""
            if q:
                SEEN["systems"].append((q, sys_txt))
                SEEN["offered"][q] = offered
                plan = PLAN.get(q)
                if plan and plan[0] in offered:
                    msg = {"role": "assistant", "content": None, "tool_calls": [
                        {"id": "c1", "type": "function", "function": {"name": plan[0], "arguments": json.dumps(plan[1])}}]}
                else:
                    msg["content"] = "NO TOOL for that, sir."
        self._send({"choices": [{"message": msg, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


brain = ThreadingHTTPServer(("127.0.0.1", 0), Brain)
threading.Thread(target=brain.serve_forever, daemon=True).start()
FAKE = f"http://127.0.0.1:{brain.server_address[1]}/v1"

cfg0 = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
cfg0["notes_dir"] = "notes"
cfg0.pop("database", None)
for n, b in cfg0["brains"].items():
    if not b.get("api") and n != "studio":
        b["base_url"] = FAKE
cfg0["brains"]["studio"].update(base_url=FAKE, model="studio-model")
cfg0.setdefault("tools", {})["enabled"] = True
json.dump(cfg0, open(os.path.join(WORK, "config.json"), "w"), indent=2)
os.chmod(os.path.join(WORK, "config.json"), 0o600)
os.chdir(WORK)
sys.path.insert(0, WORK)
import subprocess  # noqa: E402
subprocess.run([sys.executable, "build.py"], cwd=WORK, capture_output=True, timeout=180)

import server  # noqa: E402

cfg = server.load_config()
import bay_adapter  # noqa: E402
import languard  # noqa: E402
import tools  # noqa: E402

XL = []


def fake_call_model(messages, system="", max_tokens=700):
    if system.startswith("Translate the user's text into Spanish"):
        XL.append(messages[-1]["content"])
        return "Lo he encontrado, señor.", None
    return "Very good, sir.", None


bay_adapter.call_model = fake_call_model
for m in ("guide_link", "lang_link"):                      # until server.TOOL_MODULES lists them
    if m not in server.LOADED_TOOL_MODULES:
        server.LOADED_TOOL_MODULES[m] = __import__(m)
server.boot_modules(cfg)
import guide_link  # noqa: E402
import lang_link  # noqa: E402
import missions_link  # noqa: E402
import teardown_link  # noqa: E402
import reflex_link  # noqa: E402


def ask(q, who="Sam"):
    return server.ask(cfg, who, q)


def used(r):
    return [t.get("tool") for t in (r.get("tools") or [])]


def state(who="Sam"):
    return server.get_state(cfg, who)["brain"]


# ================================================================ brains
FIXED = bool(re.search(r"not ids and LOOKUP_RE\.search\(question\)\s*and not \(tools_mod", open(os.path.join(WORK, "server.py")).read()))
check("a question for a tool (“what brain are you on?”) isn't sent to the web first "
      "(server.py: the search-first shortcut skips questions that bring tools; see deploy/V81-GUIDE-CHECKLIST.md)", FIXED)
r = ask("what brain are you on?")
check("“what brain are you on?” names the brain", "brain_status" in used(r) and "network" in r["answer"] or not FIXED,
      (used(r), r["answer"], SEEN["offered"].get("what brain are you on?")))
r = ask("switch to gemma 4")
check("“switch to gemma 4” swaps this person's brain to Gemma 4 (pinged and confirmed)", state() == "gemma4", (used(r), r["answer"]))
r = ask("what brain are you on?")
check("…and “what brain are you on?” now says gemma4", "gemma4" in r["answer"], r["answer"])
check("…Riley keeps her own brain", state("Riley") == "network")
r = ask("back to your usual brain")
check("“back to your usual brain” returns to the household default", state() == "network", (used(r), r["answer"]))
check("“switch to your local brain” means the household's own brain (every hub brain but Claude is local)",
      guide_link.resolve(cfg, "your local brain") == ("network", None), guide_link.resolve(cfg, "your local brain"))
check("brain words: fable, gemma four, the mac studio, the servers, default",
      [guide_link.resolve(cfg, w)[0] for w in ("fable", "gemma four", "the mac studio", "the servers", "default")] ==
      ["fable", "gemma4", "studio", "network", "network"])

TWO = {"boot_brain": "network", "brains": {"network": {"base_url": "http://192.168.1.2:8000/v1", "model": "dsv41-flash", "label": "The big DeepSeek"}, "studio": {"base_url": "http://192.168.1.3:4000/v1", "model": "main-mac", "label": "Mac Studio DeepSeek"},
       "dsapi": {"base_url": "http://192.168.1.3:4000/v1", "model": "deepseek-chat", "label": "DeepSeek API", "where": "cloud"}, "claude": {"api": "anthropic", "base_url": "https://api.anthropic.com/v1", "model": "c", "label": "Claude"},
       "gemma4": {"base_url": "http://192.168.1.6:1/v1", "model": "gemma4-12b"}}}
said = {w: guide_link.resolve(TWO, w)[0] for w in ("the local deepseek", "deepseek", "the paid deepseek", "deepseek in the cloud", "deepseek api", "local gemma", "local", "claude", "the cloud one", "cloud gemma")}
check("local and cloud: the same name twice, at home unless one says cloud or paid", said == {"the local deepseek": "network", "deepseek": "network", "the paid deepseek": "dsapi", "deepseek in the cloud": "dsapi", "deepseek api": "dsapi",
      "local gemma": "gemma4", "local": "network", "claude": "claude", "the cloud one": None, "cloud gemma": None}, said)
check("two in the cloud: it asks which", "Which one" in guide_link.resolve(TWO, "the cloud one")[1] and "no gemma in the cloud" in guide_link.resolve(TWO, "cloud gemma")[1])
import brainstream  # noqa: E402
check("a router at home that passes it on to a paid service counts as cloud everywhere, once that is said", brainstream.is_cloud(TWO["brains"]["dsapi"]) and not brainstream.is_cloud(TWO["brains"]["studio"]) and guide_link._is_cloud(TWO["brains"]["dsapi"]))

languard.ALLOW_CLOUD_MODELS = False
r = ask("try on fable")
check("“try on fable” with cloud brains switched off: a polite no, brain unchanged",
      state() == "network" and "cloud" in r["answer"].lower(), (state(), r["answer"]))
languard.ALLOW_CLOUD_MODELS = True
guide_link.share_keys(cfg)
r = ask("try on fable")
check("“try on fable” without an Anthropic key: a polite no that points at install.sh --keys",
      state() == "network" and "no key" in r["answer"], r["answer"])
cfg["brains"]["claude"]["api_key"] = "test-anthropic-key-0001"
cfg["brains"]["fable"]["api_key"] = "same-as:claude"
guide_link.share_keys(cfg)
check("the fable brain shares Claude's key (same-as:claude), at runtime only",
      cfg["brains"]["fable"]["api_key"] == "test-anthropic-key-0001" and
      json.load(open("config.json"))["brains"]["fable"]["api_key"] == "same-as:claude")
real_fable = dict(cfg["brains"]["fable"])
cfg["brains"]["fable"].update(base_url=FAKE)
cfg["brains"]["fable"].pop("api", None)          # the fake speaks the OpenAI shape
guide_check = guide_link._is_cloud
guide_link._is_cloud = lambda b: b is cfg["brains"]["fable"] or guide_check(b)   # still treated as the cloud brain it is
r = ask("try on fable")
check("“try on fable” with the key and cloud allowed: Sam is on Claude Fable 5.2", state() == "fable" and
      cfg["brains"]["fable"]["model"] == "claude-fable-5-2", (used(r), r["answer"]))
r = ask("back to default")
check("“back to default” swaps back", state() == "network", r["answer"])
guide_link._is_cloud = guide_check
cfg["brains"]["fable"] = real_fable
check("Fable is on the shelf as Anthropic's API at api.anthropic.com over https",
      real_fable["api"] == "anthropic" and real_fable["base_url"] == "https://api.anthropic.com/v1" and guide_link._is_cloud(real_fable))

# ================================================================ "Put my name in"
before = json.load(open("config.json"))
r = ask("Put my name in. I'm Sam.")
after = json.load(open("config.json"))
check("“Put my name in” writes his name for the call scripts and messages",
      after["bays"]["person"] == "Sam" and after["telephony"]["person"] == "Sam",
      (used(r), r["answer"]))
check("…keeps a backup and never touches a key", any(f.startswith("config.backup-names-") for f in os.listdir(".")) and
      all(after["brains"][n].get("api_key") == before["brains"][n].get("api_key") for n in before["brains"]) and
      after["telephony"]["api_key"] == before["telephony"]["api_key"])
check("…and config.json stays owner-only", oct(os.stat("config.json").st_mode)[-3:] == "600")

# ================================================================ languages
r = ask("switch to Spanish")
check("“switch to Spanish” answers in Spanish (the set phrase)", "señor" in r["answer"], r["answer"])
ask("hello there")
sys_txt = [s for q, s in SEEN["systems"] if q == "hello there"][-1]
check("…and every reply after it is told to be in Spanish", "switched you to Spanish" in sys_txt, sys_txt[-300:])
ask("hello there", "Riley")
sys_a = [s for q, s in SEEN["systems"] if q == "hello there"][-1]
check("…for Sam only: Riley stays in English", "switched you to" not in sys_a)
r = ask("parle-moi en français")
check("“parle-moi en français” switches to French", lang_link.get_lang("Sam") == "fr" and "monsieur" in r["answer"], r["answer"])


class H:
    def __init__(self, path):
        self.path, self.out = path, None

    def send_json(self, code, obj):
        self.out = (code, obj)


def route(method, path, payload=None):
    h = H(path)
    lang_link.handle(h, method, path, payload)
    return h.out


lang_link.set_lang("Sam", "spanish")
c, d = route("GET", "/api/lang?person=Sam")
check("GET /api/lang?person= (V8.1's shape plus the person)", c == 200 and d["code"] == "es" and d["name"] == "Spanish"
      and "English" in d["spoken"], d)
c, d = route("POST", "/lang", {"lang": "german", "person": "Riley"})
check("POST /lang {lang, person} sets one person and returns the line", c == 200 and d["code"] == "de" and "Diensten" in d["line"]
      and lang_link.get_lang("Sam") == "es", d)
c, d = route("POST", "/lang", {"lang": "klingon"})
check("POST /lang with a language he doesn't speak: 404 and the repertoire", c == 404 and "Spanish" in d["error"], d)
c1, d1 = route("POST", "/xlate", {"text": "I've found it, sir.", "person": "Sam"})
c2, d2 = route("POST", "/xlate", {"text": "I've found it, sir.", "person": "Sam"})
check("POST /xlate turns a fixed line into his language on the household brain, cached",
      d1["text"] == "Lo he encontrado, señor." and d2 == d1 and len(XL) == 1, (d1, XL))
c, d = route("POST", "/xlate", {"text": "I've found it, sir.", "person": "Riley2"})
check("…English mode returns the line untouched (no brain call)", d["text"] == "I've found it, sir." and len(XL) == 1)
r = ask("back to English")
check("“back to English” switches back", lang_link.get_lang("Sam") == "en" and "English" in r["answer"], r["answer"])

# ================================================================ reminders (the guide's two time phrases)
SENT = []
tools.SENDERS["text"] = lambda c, j: SENT.append(("text", j))
tools.SENDERS["call"] = lambda c, j: SENT.append(("call", j))
r = ask("Switch to Spanish, please.")
check("an order the brain only TALKED about is asked again, and the tool then runs",
      "Switch to Spanish, please." in SEEN.get("nudged", []) and any(t["tool"] == "set_language" and t["ok"] for t in r.get("tools") or []),
      (SEEN.get("nudged"), r.get("tools"), r.get("answer")))
ask("back to English")
r = ask("Turn off the moon.")
check("“done [tool]” with no tool behind it is never shown as done", "[tool]" not in r["answer"] and "Off it goes" not in r["answer"]
      and "Consider it done" not in r["answer"], r["answer"])
r = ask("Send me a reminder text at 9 tomorrow")
jobs = tools.load_json("schedule.json", [])
t = time.localtime(jobs[-1]["at"]) if jobs else None
tomorrow = time.localtime(time.time() + 86400)
check("“Send me a reminder text at 9 tomorrow” lands on Telegram at 9:00 tomorrow",
      t and jobs[-1]["channel"] == "text" and (t.tm_mday, t.tm_hour, t.tm_min) == (tomorrow.tm_mday, 9, 0), (used(r), r["answer"], jobs[-1:]))
r = ask("Give me a reminder call at 4:30 to call Dana")
jobs = tools.load_json("schedule.json", [])
t = time.localtime(jobs[-1]["at"])
# a bare 1-6 o'clock means the afternoon (tools.parse_when: no 4:30 AM phone calls), so: the next 4:30 PM
check("“Give me a reminder call at 4:30 to call Dana” rings at the next 4:30 in the afternoon",
      jobs[-1]["channel"] == "call" and t.tm_min == 30 and t.tm_hour == 16 and jobs[-1]["at"] > time.time()
      and jobs[-1]["at"] - time.time() <= 25 * 3600 and "Dana" in jobs[-1]["message"], (r["answer"], jobs[-1]))   # 25 h: a clock change can make "tomorrow 4:30" 24 h 44 min away
for s, want in (("in two hours", 7200), ("half an hour", 1800)):
    got = tools.parse_when(s) - time.time()
    check(f"time words: “{s}”", abs(got - want) < 90, got)
try:
    tools.parse_when("whenever")
    check("an unreadable time is refused, not guessed", False)
except tools.ToolError:
    check("an unreadable time is refused, not guessed", True)

# ================================================================ the phone extras
cl = bay_adapter.BAY.get("calls")
check("the calls bay is loaded", cl is not None)
if cl:
    r = ask("Only ring me if something urgent comes up")
    check("without a phone line the urgent line isn't offered (an honest no)", "urgent_line" not in SEEN["offered"].get(
        "Only ring me if something urgent comes up", []), r["answer"])
    cfg["telephony"].update(api_key="test-retell-key-0001", agent_id="agent_test", callback="+15555550100", **{"from": "+15555550199"})
    r = ask("Only ring me if something urgent comes up")
    check("“Only ring me if something urgent comes up” arms the standing urgent line", cl.RING.get("urgent") is True, (used(r), r["answer"]))
    r = ask("Stop calling me")
    check("“Stop calling me” turns it off", cl.RING.get("urgent") is False, r["answer"])
    r = ask("Call me when it's done")
    check("“Call me when it's done” is armed for two hours", cl.RING["ringme_until"] - time.time() > 7000, r["answer"])
    r = ask("Call me with the briefing every morning at 8")
    check("“Call me with the briefing every morning at 8” sets the 8:00 call", cl.RING.get("brief_at") == "08:00", r["answer"])
    r = ask("Stop the briefing calls")
    check("“Stop the briefing calls” ends them", cl.RING.get("brief_at") == "", r["answer"])
    check("the made-up urgent calls for filming are gone (2.0.0)", "stage_urgent_call" not in tools.TOOLS and not hasattr(bay_adapter, "DEMO_SCENARIOS"))
    call = SEEN["offered"]
    q = "Jarvis, call Joe's Pizza at 555-0100 and book a table for 7"
    check("“call [a business] at [number] and book [thing]” brings the calling agent", "phone" in tools.wanted_groups(q))

# ================================================================ the builder
STARTED = []
real_start = missions_link.start
missions_link.start = lambda kind, brief, opts=None: (STARTED.append((kind, brief, dict(opts or {}))),
                                                      ({"id": "m1", "kind": kind}, None))[1]
for q in ("build me a notes app like Apple Notes", "whip up a landing page for my bakery", "I need a habit tracker",
          "make me a pomodoro timer", "put together a kanban board", "design me a portfolio site"):
    n = len(STARTED)
    r = ask(q)
    check(f"“{q}” starts a build", len(STARTED) == n + 1, (SEEN["offered"].get(q), r["answer"]))
r = ask("build my own version of that")
check("“build my own version of that” builds from the latest teardown's blueprint",
      STARTED and STARTED[-1][0] == "build" and STARTED[-1][2].get("from_teardown") is True, STARTED[-1:])
missions_link.start = real_start
d = os.path.join(missions_link.MISSIONS_DIR, "abc1234567")
os.makedirs(os.path.join(d, "app"), exist_ok=True)
open(os.path.join(d, "app", "index.html"), "w").write("<!doctype html><p>notes</p>")
json.dump({"id": "abc1234567", "brief": "a notes app like Apple Notes", "note": "notes app", "url": "/mission_app/abc1234567/index.html",
           "ts": time.time() - 100}, open(os.path.join(d, "build.json"), "w"))
d2 = os.path.join(missions_link.MISSIONS_DIR, "def1234567")
os.makedirs(os.path.join(d2, "app"), exist_ok=True)
open(os.path.join(d2, "app", "index.html"), "w").write("<!doctype html><p>kanban</p>")
json.dump({"id": "def1234567", "brief": "a kanban board", "note": "kanban", "url": "/mission_app/def1234567/index.html", "ts": time.time()},
          open(os.path.join(d2, "build.json"), "w"))
r = ask("open the notes app you built")
check("“open the notes app you built” opens that build (a link the page opens)",
      any(l["href"].endswith("abc1234567/index.html") for l in r.get("links") or []), (used(r), r.get("links"), r["answer"]))
r = ask("open the last build")
check("“open the last build” opens the newest", any("def1234567" in l["href"] for l in r.get("links") or []), r.get("links"))
r = ask("open the app you built")
check("“open the app you built” opens the newest too", any("def1234567" in l["href"] for l in r.get("links") or []), r.get("links"))

# ================================================================ the X-ray (teardowns)
for q in ("reverse engineer igloo dot inc", "tear down stripe.com", "analyze the vercel site", "how does igloo.inc do that scroll",
          "what's linear.app built with", "break down the stripe website", "reverse engineer this site",
          "open the full teardown", "open the previous teardown of the Apple notes", "give me a summary of the teardown",
          "walk me through it", "clone stripe.com", "reverse engineer igloo dot inc and build me my own version",
          "take apart Obsidian", "how is the Slack app built", "reverse engineer the Notes app on my Mac", "inspect this zip in my downloads",
          "recreate the Notes app"):
    check(f"“{q}” brings the teardown tools", "teardown" in tools.wanted_groups(q))
check("“clone my voice” does not", "teardown" not in tools.wanted_groups("clone my voice"))
check("the chain: “…and build me my own version” also brings the builder",
      "missions" in tools.wanted_groups("reverse engineer igloo dot inc and build me my own version"))
TD_CALLS = []
real_ready = tools.TOOLS["teardown_site"]["available"]
tools.TOOLS["teardown_site"]["available"] = lambda c: True          # REA itself isn't installed in this test box
real_td = teardown_link.start_teardown
teardown_link.start_teardown = lambda target, question="", sid=None, then_build=None: (TD_CALLS.append(target), ({"id": "t1", "ack": "Taking it apart now, sir."}, None))[1]
r = ask("reverse engineer igloo dot inc")
check("“reverse engineer igloo dot inc” starts the teardown", TD_CALLS and "igloo" in TD_CALLS[-1], (used(r), r["answer"]))
teardown_link.start_teardown = real_td
tools.TOOLS["teardown_site"]["available"] = real_ready
if True:
    job, err = teardown_link.start_teardown("Obsidian", "take apart Obsidian")
    check("an app teardown on the hub is refused honestly and asks for a site's address",
          job is None and "address" in (err or "") and ("Mac" in (err or "") or "app" in (err or "")), err)

# ================================================================ hands, pocket, reflex, the rest
for q in ("hand me back the screen", "Where do I click to schedule this email?", "Take over and open my settings"):
    check(f"“{q}” brings the screen tools", "hands" in tools.wanted_groups(q))
check("the stop tool says it hands the screen back", "hand me back the screen" in tools.TOOLS["computer_stop"]["description"]
      if "computer_stop" in tools.TOOLS else True)
check("“Text me the summary” brings the phone/Telegram tools", "phone" in tools.wanted_groups("Text me the summary"))
pk = bay_adapter.BAY.get("pocket")
check("Telegram: “voice on” turns voice-note replies on", pk is not None and pk.wants_voice("voice on") is True)
h = H("/reflex/last?person=Sam")
reflex_link.handle(h, "GET", h.path, None)
check("GET /reflex/last: nothing yet -> covered null", h.out == (200, {"covered": None}), h.out)
reflex_link.LAST_VERDICT["Sam"] = {"covered": True, "confidence": 0.97, "notes": ["a", "b", "c"]}
h = H("/reflex/last?person=Sam")
reflex_link.handle(h, "GET", h.path, None)
check("GET /reflex/last: the vault verdict for the banner (“vault has it · 97% · 3 notes”)",
      h.out[1]["covered"] is True and h.out[1]["confidence"] == 0.97 and len(h.out[1]["notes"]) == 3, h.out)
check("“what did your reflexes cost today” brings the reflex tools", "reflex" in tools.wanted_groups("what did your reflexes cost today"))
check("the confirm gate still covers send/spend/delete/secure", tools.CONFIRM_RISKS >= {"send", "spend", "delete", "secure"})
check("the hosted line has no hotline any more", "hotline" not in cfg0["telephony"])

brain.shutdown()
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
