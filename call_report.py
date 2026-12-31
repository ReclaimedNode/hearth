#!/usr/bin/env python3
"""What happens when a phone call is over. Written for this project.

Whichever line made it (retell_line.py, phone_link.py), a finished call comes here once: the brain reads what was said and puts it in a sentence or two, that goes
on a card and to Telegram, into the history and to the open items, a booking may go on the calendar, and what the household's own person asked for during a call is done.

A call is a dict: "id", "callee", "number", "kind", "task", "fields", "transcript", "status", "recording", and for its end "summary", "outcome".
"""
import json
import os
import re
import threading
import time

import phone_code
import phone_words
import tools
import wordcut
from call_host import HOST, ask, ask_json, card, cfg, google, note, person, spoken, tell_app, tell_phone, tel, who

LIVE, LOCK = {}, threading.RLock()                                      # id -> what the page's call card shows, also for a while after the call
LAST = {}                                                               # the last call to somebody outside: "call them back"
ERRANDS = ("booking", "inquiry", "general", "connect", "cancel", "reschedule", "chase")          # to somebody outside; "alert", "brief" and "self" ring the person themselves
HISTORY = "jarvis-calllog.jsonl"
NOBODY = ("no answer", "voicemail", "error")                            # outcomes of a call on which nobody was spoken to


def begun(call):
    with LOCK:
        for old in sorted((k for k, v in LIVE.items() if v.get("done")), key=lambda k: LIVE[k].get("started", 0))[:-30]:
            del LIVE[old]
        LIVE[call["id"]] = {**{k: call.get(k) or "" for k in ("callee", "number", "kind", "task")}, "status": "registered", "started": time.time(), "summary": "", "outcome": "", "done": False}
    note("call", f"{call['callee']} at {call['number']}: {call.get('task') or call['kind']}")
    return call


def update(call_id, **what):
    with LOCK:
        if call_id in LIVE:
            LIVE[call_id].update(what)


# ================================================================ in a sentence or two
READ = """You are Jarvis, a butler with a dry wit, and you have just made a phone call for {who}. Below is what was said on it. Write:
first one or two short sentences for {who}, to be spoken: did it work out, and what matters about it (the time that was booked, the price, the confirmation number, or why not). "sir" once. If they gave an address, a number or an e-mail, or want something sent or done, say it exactly and say what {who} has to decide.
then a line  OUTCOME: two or three words. Say "booked" if a table, a visit or any other time is now reserved; otherwise for example answered, cancelled, rescheduled, declined, voicemail left, no answer, call back needed.
then a line  WHEN: the day and time that was booked, or if nothing was booked the one they offered instead. Leave this line out if there is none."""


def read(call):
    """-> (summary, outcome, the time it is about or None)"""
    callee, status, usual = call["callee"], call.get("status"), str(call.get("hosted_summary") or "").strip()
    if status == "not_connected":
        return f"{callee} didn't pick up, sir.", "no answer", None
    if status == "error":
        return f"The call to {callee} failed, sir ({call.get('why') or 'I don' + chr(39) + 't know why'}).", "error", None
    if not call.get("transcript"):
        return usual or f"{callee} answered, sir, but I have no record of what was said.", "done (unread)", None
    said, facts = [], {}
    for line in ask(READ.format(who=who()), f"The call was to {callee}: {call.get('task') or call.get('kind')}\n\n{call['transcript'][:6000]}").splitlines():
        key, colon, value = line.strip().strip("*").partition(":")
        if colon and key.strip(" *").upper() in ("OUTCOME", "WHEN"):
            facts[key.strip(" *").upper()] = value.strip(" *.")
        elif line.strip() and not facts:
            said.append(line.strip())
    if not said:
        return usual or f"The call to {callee} is over, sir.", "done (unread)", None
    words = " ".join(said)
    return words, (facts.get("OUTCOME") or "done")[:24], phone_words.when(facts.get("WHEN")) or facts.get("WHEN") or phone_words.when(words)


def finished(call, known=None):
    """known: (summary, outcome), when the line knows them already. -> what is said about it"""
    summary, outcome, when = (*known, phone_words.when(known[0])) if known else read(call)
    call.update(summary=summary, outcome=outcome, when=when)
    kind, callee = call["kind"], call["callee"]
    said = f"{summary} {offer(call)}".strip() if fit_for_calendar(call) else summary
    with LOCK:
        LIVE[call["id"]] = {**LIVE.get(call["id"], {"started": time.time()}), **{k: call.get(k) or "" for k in ("callee", "number", "kind", "task", "transcript", "recording")},
                            "status": call.get("status") or "ended", "summary": said, "outcome": outcome, "done": True, "ended_at": time.time()}
    keep(call)
    open_items(call)
    if call.get("then"):                                                # one of several calls: whoever started them puts the answers together
        call["then"](call)
        return said
    if kind in ERRANDS:
        LAST.clear()
        LAST.update({k: call.get(k) for k in ("callee", "number", "kind", "task", "summary", "outcome", "when")}, fields=dict(call.get("fields") or {}), ts=time.time())
    own = kind in ("alert", "brief", "self")
    told = not own and tell_phone(f"📞 {callee}: {outcome}\n{said}")
    if OFFER.get("asked") and OFFER.get("call") == call["id"]:           # the question about the calendar, with its two buttons
        began = OFFER["ts"]
        threading.Thread(target=tell_app, args=(f"{callee}: {said}", "Your call", OFFER["person"], "put it on your calendar", lambda mid: _keep_message(mid, began)), daemon=True, name="call: app").start()
    card(f"📞 Call to {callee}: {outcome}", said, source="desk" if own or told else "calls", speak=False)          # "desk": not sent to the phone as well
    note("ended", f"{callee}: {outcome}. {summary}")
    threading.Thread(target=afterwards, args=(call,), daemon=True, name="after the call").start()
    return said


def open_items(call):
    memory, outcome = HOST.get("assist"), call["outcome"].lower()
    try:
        if memory and "call back" in outcome:
            memory.add_loop(f"call {call['callee']} back: {(call.get('task') or '')[:60]}", "call")
        elif memory and outcome in ("booked", "confirmed", "answered", "done", "done (unread)", "cancelled", "rescheduled"):
            memory.auto_close_for_callee(call["callee"])
    except Exception as e:  # noqa: BLE001
        note("open items", f"{e.__class__.__name__}: {e}")


# ================================================================ the history: "what did the plumber say?"
def keep(call):
    row = {"ts": int(time.time()), **{k: str(call.get(k) or "") for k in ("callee", "number", "kind", "task", "outcome", "summary")}}
    try:
        tools.rotating_append(os.path.join(tools.DATA, HISTORY), json.dumps(row), max_bytes=2_000_000, keep=2, private=True)
    except OSError as e:
        note("history", f"not written: {e}")


def history(about="", days=30, most=8):
    """The newest first; about: any of these words is in it."""
    words = {w for w in wordcut.words(about, fold=False) if wordcut.long_enough(w)} - set("the and you did say said call called what when who how that with about him her they".split())
    found = []
    try:
        with open(os.path.join(tools.DATA, HISTORY), encoding="utf-8") as f:
            rows = f.readlines()
    except OSError:
        rows = []
    for line in reversed(rows):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("ts", 0) < time.time() - days * 86400:
            break
        text = " ".join(str(row.get(k) or "") for k in ("callee", "task", "summary", "kind")).lower()
        if not words or any(w in text for w in words):
            found.append(row)
            if len(found) == most:
                break
    return found


# ================================================================ "Shall I put it on your calendar?"
OFFER, OFFER_FILE = {}, "jarvis-caloffer.json"                          # one at a time: the booking that isn't on the calendar yet. Kept on the disk, for a restart in between
ANSWER_BY, STANDS = 600, 86400                                          # when he is reminded, and how long a late yes still finds it
_GOOD, _BAD = (re.compile(p, re.I) for p in (r"\b(?:book|confirm|reserv|schedul)|\ball set\b|\blocked in\b", r"\b(?:not|nobody|voicemail|unable|fail\w*|declin\w*|cancel\w*|error|refus\w*|timed out|no (?:answer|longer|luck))\b|n['’]t\b"))
ASK = "Shall I put it on your calendar?"


def fit_for_calendar(call):
    """A booking that worked out, or may have ("done"): the summary could not be read. In that case the question says so."""
    outcome = call["outcome"].lower()
    return bool((call["kind"] == "booking" or call.get("called_back")) and tel().get("calendar_followup") is not False and google() and not _BAD.search(outcome) and (_GOOD.search(outcome) or outcome.startswith("done")))


def settled(call):
    """Was it booked on that call, or was nobody spoken to? Then there is no offer to accept."""
    outcome = str(call.get("outcome")).lower()
    return any(x in outcome for x in NOBODY) or bool(_GOOD.search(outcome) and not _BAD.search(outcome))


def offer(call):
    """The question. A plain yes, on the page or by Telegram, puts it on the calendar: it waits like every other question of Jarvis's (tools.PENDING)."""
    f = call.get("fields") or {}
    OFFER.clear()
    OFFER.update(ts=time.time(), callee=call["callee"], what=str(f.get("party_or_service") or "").strip(), when=call.get("when") or str(f.get("datetime") or "").strip(), name=str(f.get("name") or ""),
                 sure=bool(_GOOD.search(call["outcome"])), person=call.get("person") or person(), reminded=False, call=call["id"], asked=False)
    _keep_offer()
    _wait(ANSWER_BY)
    if not tools.pending_for(OFFER["person"]):                          # another question is waiting for its yes: this one must not take it
        tools.run(cfg(), OFFER["person"], "booking_to_calendar", {}, ask=True)
        OFFER["asked"] = True
        _keep_offer()
    return ASK if OFFER["sure"] else "If it is booked: s" + ASK[1:]


def _keep_offer():
    try:
        tools.save_json(OFFER_FILE, {"pending": dict(OFFER) if OFFER else None}, private=True)
    except OSError as e:
        note("calendar", f"the offer was not kept: {e}")


def _keep_message(mid, began):
    if OFFER.get("ts") == began:
        OFFER["message"] = mid
        _keep_offer()


def waits(mid):
    """Which tool a yes to message `mid` in the apps is for, or None when that question is over."""
    if held() and HELD.get("message") == mid:
        return "orders_from_call"
    return "booking_to_calendar" if offer_stands() and OFFER.get("message") == mid else None


def offer_stands():
    return bool(OFFER) and time.time() - OFFER["ts"] < STANDS


def _booking():
    o = OFFER
    return " ".join(x for x in ((o["what"] or "Booking") + f" at {o['callee']},", o["when"]) if x).rstrip(",")


def add_booking(a):
    """The tool behind the yes. a: {"when"}, if somebody named the time now. One at a time: a second yes finds it done."""
    with ADDING:
        return _add_booking(a)


def _add_booking(a):
    if not offer_stands():
        raise tools.ToolError("there is no booking that waits for the calendar")
    OFFER["when"] = str(a.get("when") or "").strip() or OFFER["when"]
    if not OFFER["when"]:
        raise tools.ToolError(f"I don't know for when it was booked at {OFFER['callee']}: ask for the day and time, and call this again with it")
    if not google():
        raise tools.ToolError("the calendar isn't connected")
    text = _booking()
    out, wrong = HOST["google"].execute("gcal_add", {"text": text})
    if wrong:
        raise tools.ToolError(f"the calendar didn't take it: {out.get('error') if isinstance(out, dict) else out}")
    drop_offer("added")
    return {"ok": True, "say": f"It's on your calendar, sir: {text}.", "event": out}


def drop_offer(why):
    if OFFER:
        note("calendar", f"{OFFER['callee']}: {why}")
        OFFER.clear()
        _keep_offer()


def _wait(secs):
    began = OFFER["ts"]
    t = threading.Timer(max(1, secs), lambda: remind(began))
    t.daemon = True
    t.start()


def remind(began=None):
    """No answer came. Nothing is ever written into a calendar without a yes; he is told once that it isn't there."""
    if not OFFER or OFFER["reminded"] or (began and OFFER["ts"] != began):
        return
    OFFER["reminded"] = True
    _keep_offer()
    text = f"{_booking()} is not on your calendar yet, sir. Say “add the booking to my calendar” and it will be." if OFFER["sure"] else \
        f"I couldn't tell how the call to {OFFER['callee']} ended, sir, so I left your calendar alone. If it is booked, say “add the booking to my calendar”."
    told = tell_phone("📅 " + text)
    card("📅 Not on the calendar", spoken(text), source="desk" if told else "calls", speak=False)


def wake_offer():
    """After a restart: what was asked shortly before it is still open."""
    old = (tools.load_json(OFFER_FILE, {}) or {}).get("pending")
    if not isinstance(old, dict) or not old.get("callee") or time.time() - float(old.get("ts") or 0) > STANDS:
        return
    v = old.pop("variables", None) or {}                                # as it was written until 2.1
    OFFER.update({"what": str(v.get("party_or_service") or ""), "when": str(v.get("datetime") or ""), "name": str(v.get("name") or ""), "sure": old.get("verified", True), "person": person(), "reminded": False}, **old)
    if not OFFER["reminded"]:
        _wait(ANSWER_BY - (time.time() - OFFER["ts"]))


# ================================================================ what was asked for during a call
WISHES = """Below is a phone call between Jarvis (Agent) and {who} (User), whom he works for. Which orders did the USER give him on it? Something to check and what depends on it are ONE order ("see whether Monday is free, and if so book the kickoff"). Write each so that it can be understood alone: who, what, which day and time, taken from the call and from what it was about.
Thanks, remarks and questions are no orders. What Jarvis offered counts only if the user said yes to it.
Only JSON: {{"orders": ["..."]}}, empty if there were none."""
DONE = """Jarvis has just done what {who} asked for on the phone. Tell {who} in one or two short spoken sentences, dry and warm, with "sir". If all went well, begin with "Done, sir." Then only what the results below say: what was checked, what was done. If something was in the way or failed, say that plainly, and that it was not done. No list, no year."""


def afterwards(call):
    """The slow part: filing, and orders that were given on the call."""
    memory, heard = HOST.get("assist"), call.get("transcript") or ""
    try:
        if heard and call["kind"] in ERRANDS and memory:
            memory.extract_and_file(f"Jarvis's phone call to {call['callee']}. What did the other side say that has to be kept, sent or done?\n{heard[-3000:]}", f"call-{call['kind']}")
        elif heard and call["kind"] in ("alert", "self"):
            orders(call, heard)
        elif heard and call["kind"] == "brief" and memory:
            decisions(call, memory, heard)
    except Exception as e:  # noqa: BLE001
        note("after the call", f"{e.__class__.__name__}: {e}")


ADDING = threading.Lock()
HELD, HELD_FOR = {}, 86400                                              # orders from a call on which nobody proved who he is: they wait for a yes


def hold(call, wishes, do):
    """wishes: what was asked for, in words. do(): does it."""
    began, to, wish = time.time(), call.get("person") or person(), phone_code.hide(cfg(), "; ".join(wishes))[:400]
    with LOCK:
        HELD.clear()
        HELD.update(ts=began, wishes=wish, do=do, person=to)
    now = tools.pending_for(to)
    if now and now["name"] == "orders_from_call":                       # an earlier call's order, which this one replaces: a yes to that question must not do this
        tools.forget_pending(to)
        now = None
    asked = not now                                                     # another question is waiting for its yes: this one must not take it
    if asked:
        tools.run(cfg(), to, "orders_from_call", {}, ask=True)
    text = (f"On the phone just now I was asked for this, sir: {wish}. Without your phone code I haven't done it. "
            + ("Shall I?" if asked else "Say “do what I asked on the phone” when you want it done."))
    told = tell_phone("📞 " + text)
    card("📞 Waiting for your yes", spoken(text), source="desk" if told else "calls", speak=True)
    note("orders", "held: " + wish)

    def kept(mid):
        with LOCK:
            if HELD.get("ts") == began:
                HELD["message"] = mid
    tell_app(text, "From your call", to, wish if asked else None, kept if asked else None)


def held():
    return bool(HELD) and time.time() - HELD["ts"] < HELD_FOR


def do_held(a=None):
    """The tool behind that yes."""
    with LOCK:                                                          # taken in one step: two quick yeses can't both run it
        if not held():
            raise tools.ToolError("nothing from a phone call is waiting")
        do = HELD["do"]
        HELD.clear()
    threading.Thread(target=do, daemon=True, name="orders from a call").start()
    return {"ok": True, "say": "Very good, sir. I'm on it."}


def orders(call, heard):
    """What was asked for on a call to his own person. With the phone code that is the yes; without it somebody else may have been holding the phone."""
    if not HOST.get("tool_task"):
        return
    about, today = f"{call.get('task') or ''}. {call.get('details') or ''}".strip(". "), time.strftime("%A, %B %d %Y")
    wanted = [str(x).strip() for x in ask_json(WISHES.format(who=who()), f"The call was about: {about}\nToday is {today}.\n\n{heard[:6000]}", 500).get("orders") or [] if str(x).strip()][:3]
    if wanted and not call.get("trusted"):
        return hold(call, wanted, lambda: carry_out(wanted, about, today, call.get("person")))
    carry_out(wanted, about, today, call.get("person"))


def carry_out(wanted, about, today, to=None):
    results = []
    for order in wanted:
        answer, err = HOST["tool_task"](f"{order}\n(Said on a phone call just now, about: {about}. Today is {today}. It is approved. If there is a condition in it, check that first with your tools: "
                                        "if it holds, do it at once without asking; if not, do nothing. Answer in one short sentence: what you found and what you did.)")
        results.append(str((answer or {}).get("answer") or err or "no result").strip()[:300])
    if not results:
        return
    text = ask(DONE.format(who=who()), "Results:\n" + "\n".join("- " + r for r in results), 220).strip('"') or " ".join(results)[:400]
    told = tell_phone("✅ " + text)
    tell_app(text, "From your call", to)
    card("📞 Done, from your call", text, source="desk" if told else "calls", speak=True)
    note("orders", text)


def decisions(call, memory, heard):
    """What was decided while the briefing was read. The same rule as for orders."""
    d = memory.parse_decisions(heard)
    wishes = [f"call {c['callee']}" for c in d.get("callbacks") or [] if c.get("callee")] + [f"tick off “{x[:40]}”" for x in [*(d.get("close_loops") or []), *(d.get("tasks_done") or [])]] \
        + [f"note “{x[:40]}”" for x in (d.get("new_tasks") or [])[:3]]
    if wishes and not call.get("trusted"):
        return hold(call, wishes, lambda: act_on(memory, d, call.get("person")))
    act_on(memory, d, call.get("person"))


def act_on(memory, d, to=None):
    import calls_link
    done = []
    for c in d.get("callbacks") or []:
        if not c.get("callee"):
            continue
        plan, code = calls_link.prepare_task(f"call {c['callee']} and {c.get('about') or 'go on with what was discussed'}")
        if code == 200 and plan.get("confirm_id") and not plan.get("need_number"):
            _, err = calls_link.go_confirm(plan["confirm_id"])
            done += [] if err else [f"I'm ringing {c['callee']}"]
        elif code == 200:
            memory.add_loop(f"call {c['callee']} back: I found no number", "brief")
    done += [f"“{x[:40]}” is done" for x in [*(d.get("close_loops") or []), *(d.get("tasks_done") or [])] if memory.close_loop(x)]
    for x in (d.get("new_tasks") or [])[:3]:
        memory.extract_and_file("task: " + x, "brief-call")
        done.append(f"“{x[:40]}” is noted")
    if done:
        text = "From the briefing, sir: " + "; ".join(done) + "."
        tell_phone("✅ " + text)
        tell_app(text, "From your call", to)
        note("briefing", "; ".join(done))
