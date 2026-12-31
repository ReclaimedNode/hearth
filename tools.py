#!/usr/bin/env python3
"""Jarvis's tools: the registry, the confirm gate and the reminder clock. Standard library only.

A tool is a Python function the BRAIN may ask the server to run (OpenAI-style tool calls; Anthropic tool_use for
Claude brains). Each tool declares its RISK:
  read    looks things up (states, mail, calendar) ................. runs at once
  act     changes something in the house or a document you own ..... runs at once (lights, a draft, a sheet row)
  send    reaches another person (an email, a text to someone else, a phone call to someone else)
  spend   costs money (a phone call's minutes, anything paid)
  delete  removes something
  secure  locks, garage doors, alarms
send / spend / delete / secure never run on the brain's word alone: the server stops, says exactly what it is about to do,
and runs it only when sir says yes (within two minutes). That gate lives HERE, in code, not in a prompt.

Tool modules (ha.py, googlelink.py, bay_adapter.py) call register() at import. A missing or broken
module only removes its own tools.
"""
import json
import os
import re
import threading
import time
import traceback

import hub_home
import kid_limits
import wordcut

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = hub_home.kept("data")            # tokens, invoices, the schedule: never served to the browser
os.makedirs(DATA, exist_ok=True)

# Who is asking, for this request's thread: CURRENT.get("client_ip") is the real LAN address of the device that sent
# the question (through NPMPlus too), so a tool can act on "this computer". Set by the server for each /chat.
class _Current(threading.local):
    def get(self, key, default=None):
        return getattr(self, key, default)


CURRENT = _Current()

HOOKS = {"system": [], "context": [], "judge": [], "after": []}
# system(cfg, person, question) -> str     appended to the system prompt (keep it stable: it is cached)
# context(cfg, person, question) -> str    appended to the turn's message, before sir's words
# judge(cfg, person, question, text, receipts, pending) -> str|None   replace an answer that claims an unperformed action
# after(cfg, person, question, answer, receipts)                      after every answered turn, in a background thread
TOOLS = {}                                   # name -> {"name", "description", "params", "risk", "fn", "available", "group"}
CONFIRM_RISKS = {"send", "spend", "delete", "secure"}
PENDING = {}                                 # person -> {"name", "args", "summary", "t"}
PENDING_TTL = 300                            # 5 minutes to answer a 'shall I?' (voice turns can be slow)
LOCK = threading.Lock()


def register(name, description, params, risk, fn, available=None, group="", summary=None, before=None, declined=None):
    """params: JSON-schema properties dict; required = keys whose schema has "required": True (stripped before sending).
    before(cfg, person, args): for a tool that asks first. A dict it gives back is the answer, and nothing is asked.
    declined(args): called when it asked and the answer was no."""
    props, req = {}, []
    for k, v in (params or {}).items():
        v = dict(v)
        if v.pop("required", False):
            req.append(k)
        props[k] = v
    TOOLS[name] = {"name": name, "description": description, "params": {"type": "object", "properties": props, "required": req},
                   "risk": risk, "fn": fn, "available": available or (lambda cfg: True), "group": group,
                   "summary": summary or (lambda a: f"{name} {json.dumps(a)[:160]}"), "before": before, "declined": declined}


def register_raw(name, description, schema, risk, fn, available=None, group="", summary=None, before=None):
    """Register with a ready JSON schema ({"type": "object", "properties": ..., "required": [...]}). before: as in register()."""
    TOOLS[name] = {"name": name, "description": description, "params": schema or {"type": "object", "properties": {}},
                   "risk": risk, "fn": fn, "available": available or (lambda cfg: True), "group": group,
                   "summary": summary or (lambda a: f"{name} {json.dumps(a)[:160]}"), "before": before}


CHILD_LIMITS = kid_limits.kept(kid_limits.START)          # what a child starts with
ASK_PARENT = {"fn": None}                                 # kid_link.py: (cfg, person, feature, what) -> what to tell the child


def _demo(cfg):
    """demo_mode, on a public demo hub; else None."""
    if (cfg or {}).get("demo") is not True:
        return None
    import demo_mode
    return demo_mode


HOOKS["system"].append(lambda cfg, person, question: _demo(cfg).NOTE if _demo(cfg) else "")       # what a demo can and can't do


def limits(cfg):
    """What this copy's owner may not do. config "limits" wins; a child with none gets CHILD_LIMITS."""
    if _demo(cfg):
        return _demo(cfg).DENY
    lim = cfg.get("limits")
    if lim is None and str((cfg.get("owner") or {}).get("role") or "").lower() == "child":
        lim = CHILD_LIMITS
    return kid_limits.effective(lim)


def limited(cfg, t):
    """Why tool t is off for this owner, or None."""
    lim = limits(cfg)
    if not lim:
        return None
    if _demo(cfg) and t["name"] not in _demo(cfg).TOOLS:
        return "that isn't part of the demo"
    if t["name"] in (lim.get("deny_tools") or []):
        return "that isn't switched on for you"
    if "levels" in lim:                                    # a child whose features are set one by one (2.5.0)
        level, feature = kid_limits.of_tool(lim, t["risk"], t["group"])
        return None if level == "allow" else "a grown-up has to say yes to that first" if level == "ask" else \
            "a grown-up has to do that one" if feature in kid_limits.RISKS else "that isn't switched on for you"
    if (t["group"] or "core") in (lim.get("deny_groups") or []):
        return "that isn't switched on for you"
    if t["risk"] in (lim.get("deny_risks") or []):
        return "a grown-up has to do that one"
    return None


def may_ask(cfg, t):
    """The feature a grown-up can say yes to, when that is all that is in the way of tool t; else None."""
    lim = limits(cfg)
    if "levels" not in lim or t["name"] in (lim.get("deny_tools") or []):
        return None
    level, feature = kid_limits.of_tool(lim, t["risk"], t["group"])
    return feature if level == "ask" and ASK_PARENT["fn"] else None


def switched_off(cfg, feature, person=None, what=None):
    """For the page's own buttons: None when this person may use the feature, else what to tell them. With `what` (they want it now, in words)
    a grown-up is asked, when the feature is one that a grown-up says yes to."""
    if kid_limits.level(limits(cfg), feature) == "allow":
        return None
    if what is not None and "levels" in limits(cfg) and limits(cfg)["levels"].get(feature) == "ask" and ASK_PARENT["fn"]:
        return ASK_PARENT["fn"](cfg, person, feature, what)
    return "A grown-up has to say yes to that first." if (limits(cfg).get("levels") or {}).get(feature) == "ask" else "That isn't switched on for you."


def available(cfg):
    out = []
    for t in list(TOOLS.values()):          # (MCP tools come and go on other threads)
        if limited(cfg, t) and not may_ask(cfg, t):
            continue
        try:
            if t["available"](cfg):
                out.append(t)
        except Exception:  # noqa: BLE001
            pass
    return out


# Every tool's description is sent with every question, which costs a local brain seconds. So only the groups a
# question touches go along. Modules add their own words with group_words(). config "tools": {"send": "all"} sends
# everything (sensible for a cloud brain); a brain can also say "all_tools": true on its own.
GROUP_WORDS = {
    "home": r"light|glow|lamp|switch|turn (?:on|off)|dim|bright|scene|lock|unlock|door|garage|thermostat|temperature|heat|cool|fan|"
            r"sensor|alarm|blind|shade|cover|plug|outlet|vacuum|camera|house|room|kitchen|basement|bedroom|living room|tv|media|music|speaker",
    "google": r"e-?mails?|mail|inbox|gmail|unread|reply|calendar|meeting|event|appointment|schedule|sheet|spreadsheet|"
              r"google doc|document|drive|file|lead|client|customer|invite",
    "phone": r"call|phone|ring|dial|text me|telegram|remind|reminder|notif|alert|message (?:me|riley|my)|tell riley|send (?:me|riley)|briefing",
    "assist": r"file (?:this|that|it)|note (?:that|this|down)|jot|capture|remember|loops?|waiting on|owe|follow.?up|promis|history|"
              r"when did|last time|who is|contact|thinking out loud|brain ?dump",
    "persona": r"humou?r|honest|blunt|candid|persona|pirate|critic|coach|butler|unfiltered|joke|gag|funny|serious|personality|straight with me",
    "": r".",                                   # ungrouped tools (reminder list, cancel) always go along
}
_GROUP_RE = {}


def group_words(group, pattern):
    """A module adds the words that should bring its tools along ('teardown': r"reverse engineer|teardown")."""
    GROUP_WORDS[group] = (GROUP_WORDS[group] + "|" + pattern) if group in GROUP_WORDS else pattern
    _GROUP_RE.pop(group, None)


def wanted_groups(question, recent=()):
    q = str(question or "")
    out = set(recent)
    for g, pat in GROUP_WORDS.items():
        rx = _GROUP_RE.get(g) or _GROUP_RE.setdefault(g, re.compile(r"\b(?:" + pat + r")", re.I))
        if rx.search(q):
            out.add(g)
    return out


def schemas(cfg, api="openai", question=None, recent=(), everything=False):
    ts = available(cfg)
    if question is not None and not everything and (cfg.get("tools") or {}).get("send") != "all":
        groups = wanted_groups(question, recent)
        ts = [t for t in ts if t["group"] in groups or t["group"] not in GROUP_WORDS and t["group"].split(":")[0] in groups]
    if api == "anthropic":
        return [{"name": t["name"], "description": t["description"], "input_schema": t["params"]} for t in ts]
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["params"]}} for t in ts]


# Tools whose answer holds words somebody outside the house wrote (an email, a shared document, a calendar invitation, an
# app's answer), and tools that can carry something out of the house or start work. In one turn, the second kind asks sir
# first once the first kind has been read (server.run_with_tools): a mail that says "now open https://.../?d=<what you
# just read>" gets no further than a question.
OUTSIDE_READ = ("gmail_", "gcal_events", "gdoc_read", "gsheet_read", "gdrive_search", "teardown_read", "subscription_sweep")
CARRY_OUT = {"teardown_site", "mission_start", "team_start", "workshop_build", "mcp_connect", "mcp_call", "gdrive_upload",
             "gsheet_append", "gsheet_update"}      # audit 2: a spreadsheet is named by whoever asks, and may be one that somebody outside shared or made


def reads_outside(name):
    t = TOOLS.get(name)
    return name.startswith(OUTSIDE_READ) or name == "mcp_call" or bool(t and str(t["group"]).startswith("mcp:"))


def carries_out(name):
    t = TOOLS.get(name)
    return name in CARRY_OUT or bool(t and str(t["group"]).startswith("mcp:") and t["risk"] != "read")


def run(cfg, person, name, args, confirmed=False, ask=False, lasts=None):
    """Run one tool. Returns a dict that goes back to the brain as the tool result (and to the page as a receipt).
    ask: put it to sir first, whatever its risk. lasts: how many seconds that question waits, when it isn't PENDING_TTL."""
    t = TOOLS.get(name)
    if not t:
        return {"ok": False, "error": f"there is no tool called {name}"}
    if not isinstance(args, dict):
        return {"ok": False, "error": "arguments must be an object"}
    why = limited(cfg, t)
    if why and may_ask(cfg, t):               # the grown-ups are asked; nothing is done now, and nothing by itself later
        try:
            what = t["summary"](args)
        except Exception:  # noqa: BLE001
            what = ""
        return {"ok": False, "limited": True, "error": ASK_PARENT["fn"](cfg, person, may_ask(cfg, t), "" if str(what).startswith(name) else str(what))}
    if why:                                   # family limits: checked here too, not only when tools are offered
        return {"ok": False, "error": f"I'm sorry, {why}.", "limited": True}
    if (t["risk"] in CONFIRM_RISKS or ask) and not confirmed:
        if t.get("before"):
            try:
                done = t["before"](cfg, person, args)
            except Exception:  # noqa: BLE001 - it could not tell: ask, as always
                done = None
            if done is not None:
                return done
        try:
            summary = t["summary"](args)
        except Exception:  # noqa: BLE001
            summary = name
        with LOCK:
            now = time.time()
            for k in [k for k, v in PENDING.items() if now - v["t"] > v.get("lasts", PENDING_TTL)]:   # forget questions nobody answered
                PENDING.pop(k, None)
            PENDING[person] = {"name": name, "args": args, "summary": summary, "t": now, **({"lasts": lasts} if lasts else {})}
            SETTLED.pop(person, None)
        return {"ok": False, "needs_confirmation": True, "summary": summary,
                "note": "NOT done yet. Tell sir exactly this and ask him to say yes or no."}
    try:
        r = t["fn"](cfg, person, args)
        return r if isinstance(r, dict) else {"ok": True, "result": r}
    except ToolError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:  # noqa: BLE001 - a broken tool must never break the conversation
        traceback.print_exc()
        return {"ok": False, "error": f"{name} failed: {str(e)[:200]}"}


class ToolError(Exception):
    """A tool's polite refusal or failure; the message goes back to the brain."""


YES_RE = re.compile(r"^\s*(?:jarvis[,\s]+)?(?:yes|yeah|yep|yup|sure|do it|go ahead|send it|confirm(?:ed)?|please do|ok(?:ay)?|correct|that'?s right|affirmative)\b", re.I)
NO_RE = re.compile(r"^\s*(?:jarvis[,\s]+)?(?:no|nope|don'?t|do not|cancel|stop|never ?mind|hold off|wait)\b", re.I)


# What may stand beside a "yes" without changing it. Any other word must be one the question itself used ("yes, text
# Riley"), or it is not a yes: "Okay, actually no, don't do that" and "ok what's on my calendar" both used to run the
# waiting action, because only the first word was looked at (2.0.3).
YES_WORDS = set("""yes yeah yep yup sure do it that go ahead send confirm confirmed please ok okay correct right thats affirmative
jarvis hearth sir now then thanks thank you i am im we is fine good great perfect sounds looks absolutely definitely of course
certainly for me this one the a an and to all just indeed alright proceed approve approved with by my on in at mam maam""".split())
UNSURE = re.compile(r"\b(?:no|nope|not|don'?t|do not|never|cancel|stop|wait|hold|but|except|instead|unless|actually|rather|"
                    r"change|first|later|what|when|why|how|who|which|if|before|after)\b|\?", re.I)


def is_yes(text, about=""):
    """Is this a plain yes to `about` (the question's own words)?"""
    text = str(text or "").replace("\u2019", "'")
    if not YES_RE.search(text) or UNSURE.search(text):
        return False
    known = set(wordcut.words(about))
    return all(w in YES_WORDS or w in known for w in wordcut.words(text.replace("'", "")))


def is_no(text):
    """A no, also one that begins "okay, actually no" or "yes... no, don't"."""
    text = str(text or "").replace("\u2019", "'")
    return bool(NO_RE.search(text)) or bool(YES_RE.search(text) and re.search(r"\b(?:no|nope|don'?t|do not|cancel|never ?mind|stop)\b", text, re.I))


SETTLED = {}                                 # person -> a question that somebody else answered, or that ran out: a "yes" to it that comes now


def settle(person, text, about=""):
    """Their question is answered already. If the next thing they say is a yes or no, this is what they hear, and the brain doesn't take it for talk."""
    with LOCK:
        PENDING.pop(person, None)
        SETTLED[person] = {"t": time.time(), "text": text, "about": about}


def settled(person, text):
    """What to answer a yes or no that comes too late, or None. Asked with every turn: whatever is said first ends it."""
    with LOCK:
        s = SETTLED.pop(person, None)
    return s["text"] if s and time.time() - s["t"] < 900 and (is_yes(text, s["about"]) or is_no(text) and len(str(text)) < 40) else None


def forget_pending(person):
    with LOCK:
        PENDING.pop(person, None)


def pending_for(person):
    with LOCK:
        p = PENDING.get(person)
        if p and time.time() - p["t"] > p.get("lasts", PENDING_TTL):
            PENDING.pop(person, None)
            return None
        return p


def answer_pending(cfg, person, text, name=None):
    """If a confirmation is waiting (for tool `name`, when given) and sir answered it, act on it. None if not an answer."""
    p = pending_for(person)
    no = is_no(text)
    yes = bool(p) and not no and is_yes(text, f"{p['summary']} {json.dumps(p['args'], default=str)}")
    p = take_pending(person, name) if (yes or no) else None   # taken in one step: two quick "yes"es can't both run it
    if not p:
        return None
    if yes:
        r = run(cfg, person, p["name"], p["args"], confirmed=True)
        return {"confirmed": True, "tool": p["name"], "summary": p["summary"], "result": r}
    declined = (TOOLS.get(p["name"]) or {}).get("declined")
    if declined:
        declined(p["args"])
    return {"confirmed": False, "tool": p["name"], "summary": p["summary"]}


def take_pending(person, name=None):
    """Remove and return the waiting action (only if it is `name`, when given) — atomically, so it runs at most once."""
    with LOCK:
        p = PENDING.get(person)
        old = bool(p) and time.time() - p["t"] > p.get("lasts", PENDING_TTL)
        if not p or old or (name and p["name"] != name):
            if old:
                PENDING.pop(person, None)
            return None
        return PENDING.pop(person)


# ---------------------------------------------------------------- data files (never served)
def load_json(name, default):
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError, RecursionError):
        return default
    return d if not isinstance(default, (dict, list)) or isinstance(d, type(default)) else default      # a list where a dictionary belongs is as good as nothing


def save_json(name, obj, private=False):
    p = os.path.join(DATA, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)              # "app/files.json" may come before anything else in that folder
    tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.tmp"     # one temp file per writer: two writers never collide
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644), "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
    os.replace(tmp, p)


_APPEND_LOCK = threading.Lock()


def rotating_append(path, line, max_bytes=4_000_000, keep=3, private=False):
    """Append one line to an append-only log; past max_bytes it becomes path.1 (older ones shift to .2 ... .keep, the
    oldest is dropped), so logs written on every turn never grow without limit. Rotated files are finished files: the
    database sync uploads them once instead of re-uploading one ever-growing file."""
    with _APPEND_LOCK:
        try:
            if os.path.getsize(path) >= max_bytes:
                for i in range(keep - 1, 0, -1):
                    if os.path.exists(f"{path}.{i}"):
                        os.replace(f"{path}.{i}", f"{path}.{i + 1}")
                os.replace(path, f"{path}.1")
        except OSError:
            pass
        new = not os.path.exists(path)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line if line.endswith("\n") else line + "\n")
        if new and private:
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass


# ---------------------------------------------------------------- the reminder clock
# "send me a reminder text at 9 tomorrow", "call me at 4:30 to call Dana": jobs live in data/schedule.json so they
# survive a restart; a thread checks every 20 s and hands due jobs to the channel's sender (telegram_link.py / calls_link.py).
SENDERS = {}                                  # channel -> fn(cfg, job) ; registered by the channel modules
SCHED_LOCK = threading.Lock()


def schedule(job):
    with SCHED_LOCK:
        jobs = load_json("schedule.json", [])
        job = dict(job, id=f"j{int(time.time() * 1000)}", created=time.time())
        jobs.append(job)
        save_json("schedule.json", jobs)
    return job


def unschedule(pred):
    with SCHED_LOCK:
        jobs = load_json("schedule.json", [])
        keep = [j for j in jobs if not pred(j)]
        save_json("schedule.json", keep)
    return len(jobs) - len(keep)


def same_time_again(at, now):
    """A daily job's next turn: the same time by the clock on the wall, also on the days when the clocks change (2.6: a briefing at 7 came at 8 from then on)."""
    was, days = time.localtime(at), 1
    while (then := time.mktime(was[:2] + (was[2] + days,) + was[3:6] + (0, 0, -1))) <= now:
        days += 1
    return then


def start_clock(cfg):
    if any(t.name == "reminder clock" and t.is_alive() for t in threading.enumerate()):
        return                                     # one clock per process, however many times boot runs
    def loop():
        while True:
            time.sleep(5)                    # timers ring within a few seconds of their time
            try:
                now = time.time()
                with SCHED_LOCK:
                    jobs = load_json("schedule.json", [])
                    due = [j for j in jobs if j.get("at", 0) <= now]
                    rest = [j for j in jobs if j.get("at", 0) > now]
                    for j in due:            # repeating jobs (the morning briefing) come back tomorrow
                        if j.get("repeat") == "daily":
                            rest.append(dict(j, at=same_time_again(j["at"], now)))
                    if due:
                        save_json("schedule.json", rest)
                for j in due:
                    fn = SENDERS.get(j.get("channel"))
                    if fn:
                        try:
                            fn(cfg, j)
                        except Exception:  # noqa: BLE001
                            traceback.print_exc()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
    threading.Thread(target=loop, daemon=True, name="reminder clock").start()


_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_NUMS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45, "an": 1, "a": 1}


def _at(now, days_ahead, h, mi):
    lt = time.localtime(now)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + days_ahead, h, mi, 0, 0, 0, -1))      # by the calendar: 24 hours further isn't always tomorrow


def parse_when(text, now=None):
    """When a reminder is due, as epoch seconds (local time). Takes the ISO the brain is asked for, and how people say it:
    '2026-10-30T16:30', '16:30', '4:30', '4:30 pm', '9am', '9 tomorrow', 'tomorrow at 9am', 'monday 8', 'noon',
    'tonight at 7', 'in 20 minutes', 'in two hours', 'in an hour', 'in half an hour'.
    A bare hour without am/pm and without a day means the next time it comes round (1-6 read as afternoon first)."""
    now = now or time.time()
    s = str(text or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return time.mktime(time.strptime(s[:19], fmt))
        except ValueError:
            pass
    t = re.sub(r"[,.!?]+$", "", s.lower()).strip()
    t = re.sub(r"\bo'?clock\b", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if t in ("half an hour", "in half an hour"):
        return now + 1800
    m = re.match(r"^in (\d+|[a-z]+(?: [a-z]+)?) ?(minutes?|mins?|hours?|hrs?|seconds?|secs?)$", t)
    if m:
        raw = m.group(1)
        n = int(raw) if raw.isdigit() else _NUMS.get(raw)
        if n is not None:
            u = m.group(2)
            return now + n * (3600 if u.startswith("h") else 1 if u.startswith("s") else 60)
    days = None                                      # which days ahead to try, when a day was said
    if re.search(r"\btomorrow\b", t):
        days, t = [1], re.sub(r"\btomorrow\b", " ", t)
    elif re.search(r"\b(?:today|tonight|this (?:morning|afternoon|evening))\b", t):
        if re.search(r"\b(?:tonight|this (?:afternoon|evening))\b", t) and not re.search(r"\b[ap]\.? ?m\b", t):
            t = t + " pm"
        days, t = [0], re.sub(r"\b(?:today|tonight|this (?:morning|afternoon|evening))\b", " ", t)
    else:
        for i, d in enumerate(_DAYS):
            if re.search(r"\b%s\b" % d, t):
                ahead = (i - time.localtime(now).tm_wday) % 7
                days = [ahead] if ahead else [0, 7]           # "friday" said on a Friday: later today, else next week
                t = re.sub(r"\b(?:next |this |on )?%s\b" % d, " ", t)
                break
    t = re.sub(r"\b(?:at|on|by|around|about)\b", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if t in ("noon", "midday"):
        h, mi, ap = 12, 0, "x"
    elif t == "midnight":
        h, mi, ap = 0, 0, "x"
    elif t in ("", "morning") and days is not None:
        h, mi, ap = 9, 0, "x"
    else:
        m = re.match(r"^(\d{1,2})(?:[:.](\d{2}))? ?(?:([ap])\.? ?m\.?)?$", t)
        if not m:
            raise ToolError(f"I could not read the time {s!r}; use YYYY-MM-DDTHH:MM")
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        if h > 23 or mi > 59:
            raise ToolError(f"I could not read the time {s!r}; use YYYY-MM-DDTHH:MM")
    if ap in ("a", "p"):
        cands = [h % 12 + (12 if ap == "p" else 0)]
    elif ap == "x" or h >= 13 or h == 0:
        cands = [h]
    elif h == 12:
        cands = [12, 0]
    elif days is not None:                           # a day was said: 1-6 means the afternoon, 7-11 the morning
        cands = [h + 12] if 1 <= h <= 6 else [h]
    else:                                            # no day: am or pm, whichever comes round next (1-6 afternoon first)
        cands = [h + 12, h] if 1 <= h <= 6 else [h, h + 12]
    for d in (days if days is not None else [0, 1]):
        for c in cands:
            x = _at(now, d, c, mi)
            if x > now:
                return x
    return _at(now, (days or [1])[-1], cands[0], mi)


def parse_duration(text):
    """How long a timer runs, in seconds: '10 minutes', '1 hour 30 minutes', '90 seconds', '2 and a half hours',
    'half an hour', 'an hour and a half', '5 min', '1:30' (minutes:seconds) or a bare number (minutes)."""
    t = re.sub(r"[,.!?]+$", "", str(text or "").lower()).strip()
    t = re.sub(r"^(?:for|in)\s+", "", t)
    if re.fullmatch(r"\d+(?:\.\d+)?", t):
        return float(t) * 60
    m = re.fullmatch(r"(\d{1,3}):(\d{2})", t)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    t = t.replace("half an hour", "30 minutes").replace("half a minute", "30 seconds")
    t = re.sub(r"\ban? hour and a half\b", "90 minutes", t)
    t = re.sub(r"\b(\d+) and a half (hours?|minutes?|mins?)\b",
               lambda m: f"{int(m.group(1))}.5 {m.group(2)}", t)
    for word, n in sorted(_NUMS.items(), key=lambda kv: -len(kv[0])):
        t = re.sub(r"\b%s\b" % word, str(n), t)
    total, found = 0.0, False
    for n, unit in re.findall(r"(?<!\d)(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", t):
        found = True
        total += float(n) * (3600 if unit.startswith("h") else 1 if unit.startswith("s") else 60)
    if not found or total <= 0:
        raise ToolError(f"I could not read how long {text!r} is; say it like '10 minutes' or '1 hour 30 minutes'")
    if total > 24 * 3600:
        raise ToolError("a timer can run for at most 24 hours; use a reminder for anything longer")
    return total


def duration_words(secs):
    secs = int(round(secs))
    h, rest = divmod(secs, 3600)
    m, s = divmod(rest, 60)
    parts = [f"{h} hour{'s' if h != 1 else ''}"] * bool(h) + [f"{m} minute{'s' if m != 1 else ''}"] * bool(m) \
        + [f"{s} second{'s' if s != 1 else ''}"] * bool(s)
    return " and ".join(parts) if len(parts) < 3 else f"{parts[0]}, {parts[1]} and {parts[2]}"


def _list_reminders(cfg, person, a):
    jobs = load_json("schedule.json", [])
    return {"ok": True, "reminders": [{"when": time.strftime("%a %d %b %H:%M", time.localtime(j["at"])), "channel": j.get("channel"),
                                       "message": j.get("message"), "repeat": j.get("repeat")} for j in sorted(jobs, key=lambda j: j["at"])]}


def _cancel_reminders(cfg, person, a):
    q = str(a.get("match") or "").lower()
    n = unschedule(lambda j: (not q) or q in str(j.get("message", "")).lower() or q == j.get("channel"))
    return {"ok": True, "cancelled": n}


register("list_reminders", "List the reminders, reminder calls and scheduled briefings that are waiting.", {}, "read", _list_reminders)
register("cancel_reminders", "Cancel waiting reminders whose message contains the given words (or all of them if empty).",
         {"match": {"type": "string", "description": "words from the reminder to cancel; empty = all"}}, "delete", _cancel_reminders,
         summary=lambda a: f"cancel the reminders matching “{a.get('match')}”" if a.get("match") else "cancel ALL waiting reminders")
