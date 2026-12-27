#!/usr/bin/env python3
"""The telephone: from "call Luigi's and book a table for four" to "Shall I call them?", and after the yes to the call. Written for this project.

The brain reads what is wanted and whom to ring (understand), a number is taken from the words or looked up on the web, and nothing is dialled before somebody has
said yes: prepare_task() keeps the call in PENDING, go_confirm() makes it. Which line makes it is decided once at the start: the hosted one (retell_line.py), or the
household's own (phone_link.py calls use_line()). When a call is over, call_report.py takes it from there. call_host.py lists the other files.

    POST /calls_prepare {task}  /calls_number  /calls_go {confirm_id}  /calls_cancel        GET /api/calls?id=
    POST /calls_urgent  /calls_ringme  /calls_briefcall  /calls_callme  /calls_mynumber  /calls_myinfo  /calls_recall
"""
import os
import re
import threading
import time
import types
import urllib.parse

import call_report
import call_scripts
import morning_call
import phone_words
import retell_line
import settings_link
import tools
from call_host import HOST, ask, ask_json, card, cfg, note, person, spoken, tel, tell_phone, who

LIVE, LOCK, HISTORY = call_report.LIVE, call_report.LOCK, call_report.history
PENDING, SWEEPS = {}, {}                                                # calls that wait for a yes; ring-rounds that wait for their last answer
FORGET = 900
NO_NUMBER = "I don't have your number yet, sir. Say “my number is…”, and I'll keep it."
TRY_AGAIN = "Say “do it” to try again."


# ================================================================ the line
def _retell_ready():
    return None if retell_line.configured() else "there is no phone line yet, sir: it needs a Retell key, a number and an agent under “telephony” in config.json, or a line of your own"


HOSTED = types.SimpleNamespace(name="retell", ready=_retell_ready, refuse=lambda number: None, place=retell_line.place, call=lambda call_id: None, rounds=True, calls_back=True)
LINE = [HOSTED]


def use_line(line):
    """line: name; ready() and refuse(number) -> None, or why not; place(errand) -> (id, error); call(id) -> what the page's card shows, or None;
    rounds: can it ring several places; calls_back: can it speak first and accept what was offered on the call before."""
    LINE[0] = line


def can_ring():
    return LINE[0].ready() is None and bool(callback_number())


def callback_number():
    """The cell of the person this Jarvis belongs to."""
    return retell_line.callback()


def set_callback(said):
    number = phone_words.to_e164(phone_words.with_digits(said))
    if not number:
        return None, "That didn't sound like a phone number, sir. Just the digits, please."
    err = retell_line.keep_settings(lambda t: t.update(callback=number))
    if err:
        return None, f"I couldn't keep it, sir: {err}"
    tel()["callback"] = number
    note("number", "a new number to call back")
    return number, None


def call_me(headline, details="", kind="alert"):
    """Ring the person this Jarvis belongs to -> (the call's id, None) or (None, why not)"""
    number = callback_number()
    if not number:
        return None, NO_NUMBER
    if "spend" in (tools.limits(cfg()).get("deny_risks") or []):         # audit 2: whichever way it was asked for (the page, a reminder set earlier, the briefing)
        return None, "calls aren't switched on for you"
    clean = HOST.get("speakable") or str
    headline, details = clean(headline or "a reminder"), clean(details or "")
    return LINE[0].place({"kind": kind, "callee": who(), "number": number, "task": headline, "details": details, "fields": {"details": details},
                          "script": call_scripts.alert(headline, details, who(), getattr(LINE[0], "asks_code", lambda: False)()), "opener": spoken("Good day, sir. This is Jarvis.")})


def brief_call():
    return call_me("your morning briefing", morning_call.words(), "brief")


# ================================================================ what is wanted
UNDERSTAND = """{who} wants Jarvis to make a phone call. Work out which one. Only JSON:
{{"type": "...", "callee": "who to ring, short, a name and no digits, or for example the restaurant", "number": "+1... if a number was said, in digits or in words, otherwise empty", "fields": {{...}}, "say": "one short dry line of a butler's to {who}: what you are about to do; end it with a question like Shall I call them, sir?"}}
type, and the fields it has:
  booking      a table, a visit, any time that is reserved       party_or_service, datetime, name (whose name it is under, otherwise {who}), notes (or "none")
  inquiry      one thing to find out                             question (as it will be asked)
  sweep        the same question to several places               callees (2 to 5 names, with the town if it was said), ask (the question)
  cancel       call off something that is booked                 what (with its day and the name it is under)
  reschedule   move something that is booked                     what, new_time
  chase        how far something is                              about
  connect      a person on the line for {who} to talk to         target_context (whom, and about what)
  general      anything else                                     objective (the whole errand in a sentence)
Fields are read by somebody who knows nothing about it: write "{who}", never "me" or "my". Keep days and times as they were said ("tonight at 7"). Leave out what wasn't said; invent nothing."""
KINDS = ("booking", "inquiry", "sweep", "cancel", "reschedule", "chase", "connect", "general")
_SELF = re.compile(r"\b(?:call|ring|phone|dial) (?:me|myself|my (?:cell|phone|mobile))\b|\bgive me a (?:call|ring|shout)\b", re.I)
_THEM = re.compile(r"(?:them|they|him|he|her|she|it|(?:the|that)(?: same)? (?:place|business|shop|restaurant|number))", re.I)
_BACK = re.compile(r"\b(?:call|ring|phone) (?:(?:them|him|her|it) )?back\b", re.I)


def is_self_call(task):
    return bool(_SELF.search(str(task or "")))


def guess_callee(task):
    m = re.search(r"\b(?:call(?: up)?|ring(?: up)?|phone|dial|give) (?:the )?([\w'’&.\- ]{2,40}?)(?= (?:a (?:call|ring)|and|to|at|about|for)\b|,|$)", str(task or ""), re.I)
    return m[1].strip() if m else "them"


def understand(task):
    d = ask_json(UNDERSTAND.format(who=who()), str(task), 500)
    kind, fields = d.get("type") if d.get("type") in KINDS else "general", d.get("fields") if isinstance(d.get("fields"), dict) else {}
    if not d:
        fields = {"objective": str(task)}
    return {"type": kind, "callee": str(d.get("callee") or "").strip() or guess_callee(task), "fields": fields, "say": str(d.get("say") or "").strip(), "number": phone_words.to_e164(d.get("number"))}


def look_up(callee):
    """A business's number from the web, or None."""
    if not HOST.get("search"):
        return None
    found, err = HOST["search"](f"What is the phone number of {callee}? Answer with the number only, as +1XXXXXXXXXX.")
    return None if err or not found else phone_words.find_number(found.get("answer"))


# ================================================================ "Shall I?"
def _keep(errand):
    for k in [k for k, v in list(PENDING.items()) if time.time() - v["ts"] > FORGET]:
        PENDING.pop(k, None)
    key = os.urandom(5).hex()
    PENDING[key] = dict(errand, ts=time.time())
    return key


def _question(key, errand, ask_him, **more):
    return {"confirm_id": key, "callee": errand["callee"], "kind": errand["kind"], "number": errand.get("number"), "pretty": phone_words.pretty(errand.get("number")), "ask": ask_him, **more}, 200


def _back(errand, wanted):
    """Ringing a place again shortly after it made an offer means saying yes to it: Jarvis begins with that, instead of asking for a table as if for the first time."""
    last = call_report.LAST
    fresh = last and errand["number"] == last.get("number") and time.time() - last["ts"] < 2700
    if not (LINE[0].calls_back and fresh and errand["kind"] in ("booking", "general", "chase")) or not last.get("when") or call_report.settled(last):
        return None                                                     # nothing was offered, or it is booked already: an errand like any other
    before = last.get("fields") or {}
    fields = {"party_or_service": wanted.get("party_or_service") or before.get("party_or_service") or "the booking we talked about", "name": wanted.get("name") or before.get("name") or who(),
              "datetime": str(wanted.get("datetime") or "").strip() or last.get("when") or "the time you offered"}
    day = {"ton": 0, "tod": 0, "thi": 0, "tom": 86400}.get(fields["datetime"].lower()[:3])
    script, opener = call_scripts.call_back(errand["callee"], fields["party_or_service"], fields["datetime"], "" if day is None else retell_line.day(time.time() + day), fields["name"],
                                            str(last.get("summary") or last.get("task") or "")[:300], who(), phone_words.pretty(tel().get("from")) or "this number", retell_line.day())
    return {"kind": "general", "called_back": True, "fields": fields, "script": script, "opener": opener}


def prepare_task(task, sid=None, callee=None, number_given=None):
    """What somebody wants -> (the question to put to them with its "confirm_id", 200) or ({"error"}, code). Nothing is dialled here."""
    task, line = str(task or "").strip(), LINE[0]
    if not task:
        return {"error": "Whom shall I call, sir, and what about?"}, 400
    why = tools.limited(cfg(), {"name": "phone_call", "group": "phone", "risk": "spend"})
    if why:
        return {"error": f"Phone calls: {why}."}, 403
    why = line.ready()
    if why:
        return {"error": why[:1].upper() + why[1:] + "."}, 400 if line.name == "retell" else 503
    if is_self_call(task):
        number = callback_number()
        if not number:
            return {"error": NO_NUMBER}, 400
        errand = {"kind": "self", "callee": "you", "number": number, "task": task, "fields": {}}
        return _question(_keep(errand), errand, f"Shall I ring your cell, sir? That is {phone_words.pretty(number)}.", need_number=False)
    d = understand(task)
    errand = {"kind": d["type"], "callee": str(callee or "").strip() or d["callee"], "task": task, "fields": d["fields"], "person": sid if sid in (cfg().get("people") or []) else person()}
    if errand["kind"] == "sweep":
        return _prepare_round(errand, line)
    if errand["kind"] == "connect" and not callback_number():
        return {"error": NO_NUMBER}, 400
    last = call_report.LAST
    number = phone_words.to_e164(number_given) or d["number"] or phone_words.find_number(task)          # a number he gave comes before any other
    if not number and last and time.time() - last["ts"] < 1800 and (_THEM.fullmatch(errand["callee"]) or _BACK.search(task)):
        errand["callee"], number = last["callee"], last["number"]
    errand["number"] = number = number or look_up(errand["callee"])
    if not number:
        return _question(_keep(errand), errand, f"I couldn't find a number for {errand['callee']}, sir. Which one shall I call?", need_number=True)
    why = line.refuse(number)
    if why:
        return {"error": f"I won't call {phone_words.pretty(number)}, sir: {why}."}, 400
    say = d["say"] or f"A call to {errand['callee']}, sir. Shall I?"
    again = _back(errand, d["fields"])
    if again:
        errand["callee"] = last["callee"] if _THEM.fullmatch(errand["callee"]) else errand["callee"]
        errand.update(again)
        say = f"Shall I call {errand['callee']} back and take it, sir?"
    more = getattr(line, "remark", lambda e: "")(errand)
    return _question(_keep(errand), errand, f"{say} The number is {phone_words.pretty(number)}.{more}", need_number=False)


def give_number(key, said):
    errand, number = PENDING.get(key), phone_words.to_e164(phone_words.with_digits(said))
    if not errand:
        return {"error": "There is no call waiting for a number, sir."}, 400
    why = "that isn't a number I can call" if not number else LINE[0].refuse(number)
    if why:
        return {"error": f"I'm sorry, sir: {why}."}, 400
    errand["number"] = number
    return {"number": number, "pretty": phone_words.pretty(number), "ask": f"{phone_words.pretty(number)} for {errand['callee']}, sir. Shall I call?"}, 200


def go(key):
    """After the yes -> (what to say, 200) or ({"error"}, code)"""
    errand = PENDING.pop(str(key or "").strip(), None)                  # taken out first: a second yes can't ring twice
    if not errand or time.time() - errand["ts"] > FORGET:
        return {"error": "There is nothing to call, sir."}, 400
    if errand["kind"] == "sweep":
        return _start_round(errand)
    if not errand.get("number"):
        PENDING[key] = errand
        return {"error": "I still need a number, sir."}, 400
    if errand["kind"] == "self":
        call_id, err = call_me("the call you asked for", f"You said: “{errand['task']}”.", "self")
    else:
        call_id, err = LINE[0].place({k: v for k, v in errand.items() if k != "ts"})
    if err:
        PENDING[key] = errand
        return {"error": f"The call didn't go out, sir: {err}. {TRY_AGAIN}", "retryable": True}, 502
    return {"call_id": call_id, "callee": errand["callee"], "number": errand["number"], "pretty": phone_words.pretty(errand["number"]),
            "say": "I'm ringing your cell, sir." if errand["kind"] == "self" else f"I'm calling {errand['callee']}, sir. You'll hear from me as soon as it is over."}, 200


def go_confirm(key):
    """go(), for whoever isn't the page: a tool, a decision made during the briefing -> (what to say, None) or (None, why not)"""
    d, _ = go(key)
    return (None, d["error"]) if d.get("error") else (d["say"], None)


# ================================================================ several places, one question
def _prepare_round(errand, line):
    if not line.rounds:
        return {"error": "Several places in one go I can only call when you say it in the conversation, sir, not from this card."}, 400
    names = [str(n).strip() for n in errand["fields"].get("callees") or [] if str(n).strip()][:5]
    places = [(n, look_up(n)) for n in names]
    known, unknown = [(n, x) for n, x in places if x and not line.refuse(x)], [n for n, x in places if not x]
    if len(known) < 2:
        return {"error": f"For that I need the numbers of at least two places, sir{', and found ' + ('only ' + known[0][0] if known else 'none') if names else ''}."}, 400
    errand.update(places=known, question=str(errand["fields"].get("ask") or errand["task"]).strip())
    said = f"I would call {', '.join(n for n, _ in known)} and ask each: {errand['question']}" + (f" I found no number for {', '.join(unknown)}." if unknown else "") + " Shall I, sir?"
    return _question(_keep(errand), errand, said, count=len(known))


def _start_round(errand):
    key, results = os.urandom(4).hex(), {}
    waiting, failed, begun = threading.Lock(), [], []
    round_ = SWEEPS[key] = {"question": errand["question"], "results": results, "left": len(errand["places"])}

    def over(callee, text):
        with waiting:
            results[callee] = text
            round_["left"] -= 1
            last = round_["left"] == 0
        if last:
            SWEEPS.pop(key, None)
            threading.Thread(target=_compare, args=(errand["question"], results), daemon=True, name="ring-round").start()
    for callee, number in errand["places"]:
        call_id, err = LINE[0].place({"kind": "inquiry", "callee": callee, "number": number, "task": errand["question"], "fields": {"question": errand["question"]}, "then": lambda call: over(call["callee"], f"{call['outcome']}: {call['summary']}")})
        begun.append(callee) if call_id else failed.append((callee, err))
    if not begun:
        SWEEPS.pop(key, None)
        return {"error": f"None of these calls went out, sir: {failed[0][1]}."}, 502
    for callee, err in failed:
        over(callee, f"not reached ({err})")
    return {"sweep_id": key, "count": len(begun), "say": f"I'm calling {len(begun)} of them, sir" + (f"; {', '.join(n for n, _ in failed)} couldn't be reached" if failed else "") + ". When the last one has hung up, I'll compare."}, 200


def _compare(question, results):
    rows = "\n".join(f"• {k}: {v}" for k, v in results.items())
    said = ask(f"Jarvis called several places for {who()} with the same question. Say in two short spoken sentences, a dry butler with one \"sir\", which answer is the best and why, and what speaks against it. Only from the results.",
               f"The question: {question}\n{rows}", 300)
    title, text = f"📊 {len(results)} calls: {question[:60]}", f"{said}\n\n{rows}".strip()
    told = tell_phone(f"{title}\n{text}")
    card(title, text, source="desk" if told else "calls", priority="normal" if told else "high", speak=bool(said))


# ================================================================ "Only call me if it's urgent"
class Ring(dict):
    """data/jarvis-callring.json: "urgent", "ringme_until", "last_ring", "brief_at", "last_brief"."""
    FILE = "jarvis-callring.json"

    def wake(self):
        self.update(urgent=False, ringme_until=0, last_ring=0, brief_at="", last_brief="")
        saved = tools.load_json(self.FILE, {})
        self.update({k: v for k, v in saved.items() if k in self} if isinstance(saved, dict) else {})

    def keep(self):
        try:
            tools.save_json(self.FILE, dict(self), private=True)
        except OSError as e:
            note("ring", f"not kept: {e}")


RING = Ring(urgent=False, ringme_until=0, last_ring=0, brief_at="", last_brief="")
BETWEEN, ARMED = 600, 7200                                              # seconds between two urgent calls; how long "call me when it's done" waits


def set_urgent(on):
    RING["urgent"] = bool(on)
    RING.keep()
    return "Very good, sir. If something can't wait, your phone will ring." if on else "As you wish, sir. I won't call you on my own."


def when_done():
    RING["ringme_until"] = time.time() + ARMED
    RING.keep()
    return "Very good, sir. Your phone rings when it's done."


def set_briefing(at):
    """at: a time as it was said, or "" to stop -> (what to say, None) or (None, why not)"""
    clock = phone_words.clock(at) if at else ""
    if clock is None:
        return None, "I didn't catch the time, sir. “Eight”, “half past seven” or “8:15” would do."
    RING.update(brief_at=clock, last_brief="")
    RING.keep()
    if not clock:
        return "Very good, sir. No more calls with the briefing.", None
    hour, minute = map(int, clock.split(":"))
    part = "in the morning" if hour < 12 else "in the afternoon" if hour < 18 else "in the evening"
    return f"I'll call you with the briefing every day at {hour % 12 or 12}{f':{minute:02d}' if minute else ''} {part}, sir.", None


def card_hook(news):
    """Every new card comes by here: is it one to ring him for?"""
    if str(news.get("source") or "").lower() in ("calls", "desk") or not can_ring():              # calls about calls would never end
        return
    now, title, body = time.time(), news.get("title") or "", news.get("body") or ""
    if RING["ringme_until"] > now and str(news.get("source") or "").lower() in ("missions", "fleet", "agent", "research"):
        RING["ringme_until"], title = 0, f"that job is done: {title or 'what you were waiting for'}"
    elif RING["urgent"] and news.get("priority") in ("high", "urgent") and now - RING["last_ring"] > BETWEEN:
        RING["last_ring"] = now
    else:
        return
    RING.keep()
    threading.Thread(target=call_me, args=(title or "something urgent", body), daemon=True, name="urgent call").start()


# ================================================================ the web addresses
def _spoken_history(about, days):
    rows = call_report.history(about, days, 4)
    return {"say": " ".join(f"{time.strftime('%A', time.localtime(r['ts']))}, {r['callee']}: {r['summary']}" for r in rows) or "I find no such call, sir.", "count": len(rows)}


def _to_him(handler, p, path):
    """What only concerns calls to the person themselves -> (answer, code)"""
    if path == "/calls_mynumber":
        if not settings_link.may_change(handler, cfg()):                 # a hub without a family: a guest at home could have himself called (audit 2)
            return {"error": settings_link.UNLOCK_FIRST, "locked": True}, 401
        number, err = set_callback(p.get("number"))
        return ({"error": err}, 400) if err else ({"number": number, "say": f"{phone_words.pretty(number)}, sir. I'll call you there."}, 200)
    number = callback_number()
    if path == "/calls_myinfo":
        return {"callback": number or "", "say": f"I have {phone_words.pretty(number)}, sir. Say “my number is…” if that has changed." if number else NO_NUMBER}, 200
    if path == "/calls_urgent" and not p.get("on"):
        return {"on": False, "say": set_urgent(False)}, 200
    if path == "/calls_briefcall" and p.get("off"):
        return {"say": set_briefing("")[0]}, 200
    if not number:
        return {"error": NO_NUMBER}, 400
    if path == "/calls_urgent":
        return {"on": True, "say": set_urgent(True)}, 200
    if path == "/calls_ringme":
        return {"say": when_done()}, 200
    if path == "/calls_callme":
        call_id, err = call_me(str(p.get("reason") or "you asked me to call").strip(), str(p.get("detail") or ""))
        return ({"error": f"I couldn't ring you, sir: {err}"}, 502) if err else ({"call_id": call_id, "say": "I'm ringing you, sir."}, 200)
    if p.get("now"):
        threading.Thread(target=brief_call, daemon=True, name="briefing call").start()
        return {"say": "Very good, sir. Your phone rings as soon as I have it together."}, 200
    said, err = set_briefing(str(p.get("at") or "?"))
    return ({"error": err}, 400) if err else ({"say": said}, 200)


def handle(handler, method, raw_path, payload):
    u, p = urllib.parse.urlsplit(raw_path), payload or {}
    if method == "GET" and u.path == "/api/calls":
        call_id = dict(urllib.parse.parse_qsl(u.query)).get("id")
        with LOCK:
            answer = (LINE[0].call(call_id) or dict(LIVE.get(call_id) or {"status": "unknown"})) if call_id else {"live": [dict(v, id=k) for k, v in LIVE.items() if not v.get("done")]}
        handler._json(answer)
        return True
    if method != "POST" or not u.path.startswith("/calls_"):
        return False
    if u.path == "/calls_prepare":
        answer, code = prepare_task(p.get("task"), p.get("person") or p.get("session"), p.get("callee"), p.get("number"))
    elif u.path == "/calls_number":
        answer, code = give_number(str(p.get("confirm_id") or "").strip(), p.get("number"))
    elif u.path == "/calls_go":
        answer, code = go(p.get("confirm_id"))
    elif u.path == "/calls_cancel":
        PENDING.clear()
        answer, code = {"ok": True}, 200
    elif u.path == "/calls_recall":
        answer, code = _spoken_history(p.get("q"), int(p["days"]) if str(p.get("days") or "").isdigit() else 30), 200
    elif u.path in ("/calls_mynumber", "/calls_myinfo", "/calls_urgent", "/calls_ringme", "/calls_briefcall", "/calls_callme"):
        answer, code = _to_him(handler, p, u.path)
    else:
        return False
    handler._json(answer, code)
    return True


# ================================================================ the start
def configured():
    return LINE[0].ready() is None


def init(host):
    """host: see call_host.HOST"""
    HOST.clear()
    HOST.update(host)
    RING.wake()
    call_report.wake_offer()
    threading.Thread(target=retell_line.take_down_hotline, daemon=True, name="old hotline").start()
    threading.Thread(target=morning_call.every_day, args=(RING, can_ring, brief_call), daemon=True, name="briefing calls").start()
    if retell_line.configured():
        threading.Thread(target=morning_call.before_meetings, daemon=True, name="before meetings").start()
    print(f"[calls] the hosted phone line: {'ready' if retell_line.configured() else 'not set up'}", flush=True)
