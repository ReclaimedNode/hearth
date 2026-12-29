#!/usr/bin/env python3
"""Where the office, Telegram and the telephone are plugged in. Each of them asks for what it needs (a brain, the notes, a place for notifications); this file has it.

  office_link.py   Gmail, Calendar, Sheets, Docs, Drive    token from googlelink.py (our Google sign-in; still BAY["gsuite"] here)
  telegram_link.py Telegram: text Jarvis, voice notes heard by Parakeet, spoken by Kokoro (ours; still BAY["pocket"] here)
  calls_link.py    phone calls ("call Luigi's and book a table"), reminder calls, the briefing by phone (still BAY["calls"] here)

Their tools join the registry in tools.py, so every brain (LAN or Claude) can use them, and anything that sends,
spends or deletes still goes through the confirm gate there. Network calls they make are tagged in the
watcher ("cloud: google", "cloud: telegram", "cloud: retell").
"""
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback

ROOT = os.path.dirname(os.path.abspath(__file__))

import languard
import retell_line
import tools

BAY = {}                                       # name -> module (only the ones that imported)
for _n, _f in (("gsuite", "office_link"), ("pocket", "telegram_link"), ("calls", "calls_link")):
    try:
        BAY[_n] = __import__(_f)
    except Exception as _e:  # noqa: BLE001
        sys.stderr.write(f"[bays] {_f}.py not loaded ({_e})\n")

STATE = {"cfg": None, "last_seen": 0.0}
CARDS = []                                     # notifications for the page: {"id", "t", "kind", "title", "body", "priority", "source"}
CARD_LOCK = threading.Lock()


def srv():
    """The running server module (it runs as __main__; importing 'server' again would build a second copy)."""
    m = sys.modules.get("__main__")
    if m is not None and hasattr(m, "ask") and hasattr(m, "brain_call"):
        return m
    import server
    return server


def _brain(cfg):
    name = (cfg.get("bays") or {}).get("brain") or cfg.get("boot_brain")
    return name, cfg["brains"][name]


# ---------------------------------------------------------------- the callbacks the bays ask for
def call_model(messages, system="", max_tokens=700):
    cfg = STATE["cfg"]
    name, b = _brain(cfg)
    msgs = ([{"role": "system", "content": system}] if system else []) + list(messages)
    try:
        text, _, _ = srv().brain_call(b, msgs, max_tokens, reason=f"brain {name}: bay work")
        return text, None
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:200]


def retrieve(q):
    s = srv()
    notes = s.INDEX.get()
    ids = s.retrieve(str(q or ""), notes)
    hits = [{"id": i, "label": notes[i]["label"], "p": notes[i]["text"], "group": notes[i]["group"]} for i in ids]
    return hits, (1.0 if hits else 0.0)


def _telegram_on():
    return bool(BAY.get("pocket") and BAY["pocket"].configured())


def raise_card(kind, title, body="", source=None, speak=None, priority=None, **kw):
    card = {"id": f"c{int(time.time() * 1000)}{os.urandom(2).hex()}", "t": time.time(), "kind": kind, "title": str(title)[:200],
            "body": str(body)[:1200], "priority": priority or "normal", "source": source or kind, "speak": speak,
            "link": kw.get("link") if str(kw.get("link") or "").startswith("/") else None, "link_label": kw.get("link_label")}
    with CARD_LOCK:
        CARDS.append(card)
        del CARDS[:-60]
    sys.stderr.write(f"[card] {card['title']}: {card['body'][:120]}\n")
    if "calls" in BAY:
        try:
            BAY["calls"].card_hook(card)          # the urgent line rings sir for high-priority cards
        except Exception:  # noqa: BLE001
            pass
    return card


def inbox_open():
    with CARD_LOCK:
        return [c for c in CARDS if time.time() - c["t"] < 86400]


def log(kind, msg, *a):
    sys.stderr.write(f"[{kind}] {str(msg)[:200]}\n")


def web_research(q, sid=None, n=3):
    cfg = STATE["cfg"]
    pages, note = srv().web_search(cfg, q)
    if not pages:
        return None, note or "nothing found"
    s = srv()
    name, b = _brain(cfg)
    blocks = "\n\n".join(f"[W{i + 1}] {p['title']} ({p['url']})\n{p['text'][:1500]}" for i, p in enumerate(pages[:n]))
    try:
        text, _, _ = s.brain_call(b, [{"role": "system", "content": "Answer from the pages only. Be brief."},
                                      {"role": "user", "content": f"{q}\n\n<<<WEB\n{blocks}\nWEB>>>"}], 300, reason=f"brain {name}: bay web research")
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:160]
    return {"answer": text, "sources": [p["url"] for p in pages]}, None


def tool_task(prompt):
    """A bay wants a job done with tools (e.g. 'add the booking to the calendar'): run it through the normal loop."""
    cfg = STATE["cfg"]
    r = srv().ask(cfg, (cfg.get("bays") or {}).get("person") or "Jarvis", str(prompt))
    return {"answer": r.get("answer"), "tools_used": [t["tool"] for t in r.get("tools") or [] if t.get("ok")]}, None


def speakable(t):
    import speech_text
    return speech_text.for_ear(re.sub(r"\s+", " ", re.sub(r"[*_`#>]|\[W?\d+\]|https?://\S+", "", str(t or ""))).strip())


def person_for_pocket(cfg):
    return (cfg.get("telegram") or {}).get("person") or (cfg.get("people") or ["guest"])[0]


def pocket_chat(text):
    cfg = STATE["cfg"]
    try:
        r = srv().ask(cfg, person_for_pocket(cfg), text)
        return r.get("answer") or "", r.get("nodes") or [], None
    except Exception as e:  # noqa: BLE001
        return None, [], str(e)[:160]


# ---------------------------------------------------------------- Telegram voice notes on the LAN models
def _ffmpeg():
    from shutil import which
    return which("ffmpeg")


def lan_transcribe(ogg):
    """A Telegram voice note (ogg/opus) -> text, through the household's ears (Parakeet on another computer)."""
    s = srv()
    bay = s.HEARS.get("network") or next(iter(s.HEARS.values()), None)
    ff = _ffmpeg()
    if not (bay and ff and ogg):
        return None
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, "in.ogg"), os.path.join(d, "out.wav")
        open(src, "wb").write(ogg)
        subprocess.run([ff, "-y", "-loglevel", "error", "-protocol_whitelist", "file", "-i", src, "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", dst], timeout=60)
        if not os.path.exists(dst):
            return None
        try:
            return (bay.hear(open(dst, "rb").read(), "large") or {}).get("text") or None
        except Exception:  # noqa: BLE001
            return None


def lan_tts(text):
    """Jarvis's voice for Telegram voice notes: Kokoro on another computer (or the local voice) -> ogg/opus via ffmpeg."""
    s = srv()
    bay = s.VOICES.get("network") or next(iter(s.VOICES.values()), None)
    ff = _ffmpeg()
    if not (bay and ff):
        return None, None
    try:
        fl = sys.modules.get("faces_link")
        wav, _ = (fl.voice_for(bay) if fl else bay).speak(speakable(text)[:600])
    except Exception:  # noqa: BLE001
        return None, None
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, "in.wav"), os.path.join(d, "out.ogg")
        open(src, "wb").write(wav)
        subprocess.run([ff, "-y", "-loglevel", "error", "-protocol_whitelist", "file", "-i", src, "-c:a", "libopus", "-b:a", "32k", dst], timeout=60)
        return (open(dst, "rb").read(), "ogg") if os.path.exists(dst) else (None, None)


# ---------------------------------------------------------------- the bays' tools in our registry
def _register_gsuite():
    gs = BAY.get("gsuite")
    if not gs:
        return
    def settle_delete(cfg, person, a):                # the question names the event that was found, and the yes is about that one
        try:
            languard.set_reason("cloud: google gcal_delete")
            nothing = gs.settle_delete(a)
        except Exception as e:  # noqa: BLE001 - tools.run would go on and ask; without an event there is nothing to ask about
            nothing = {"error": str(e)[:200]}
        return dict(nothing, ok=False) if nothing else None
    for t in gs.TOOLS:
        name = t["name"]

        def fn(cfg, person, a, _n=name):
            languard.set_reason(f"cloud: google {_n}")
            out, err = gs.execute(_n, a)
            if err:
                return {"ok": False, "error": (out or {}).get("error") if isinstance(out, dict) else str(out)}
            return {"ok": True, "result": out}
        tools.register_raw(name, t["description"], t["input_schema"], t["risk"], fn,
                           available=lambda cfg: gs.connected(), group="google",
                           **({"summary": gs.delete_question, "before": settle_delete} if name == "gcal_delete" else {}))


def _register_pocket():
    pk = BAY.get("pocket")
    if not pk:
        return

    def text_me(cfg, person, a):
        languard.set_reason("cloud: telegram")
        ok = pk.push_text(str(a.get("text") or ""))
        return {"ok": bool(ok), "say": "Sent to your phone, sir." if ok else None, "error": None if ok else "Telegram is not paired yet: text the pocket code to your bot"}

    tools.register("text_me", "Send sir a Telegram message on his phone (a summary, a list, a link).",
                   {"text": {"type": "string", "description": "the message", "required": True}}, "act", text_me,
                   available=lambda cfg: pk.configured(), group="phone")
    if pk.configured():
        tools.SENDERS.setdefault("text", lambda cfg, job: pk.push_text("⏰ " + str(job.get("message") or "Your reminder, sir.")))


def retell_active(cfg):
    """Retell owns the phone tools unless telephony.provider says the self-hosted line (phone_link.py) does."""
    return bool("calls" in BAY and retell_line.configured() and str((cfg.get("telephony") or {}).get("provider") or "retell").lower() == "retell")


def _register_booking(cl):
    """The yes to "Shall I put it on your calendar?" (call_report.offer asks it)."""
    report = cl.call_report
    tools.register("booking_to_calendar", "Put the booking that Jarvis just made by phone on sir's calendar. Only after sir said yes to that.",
                   {"when": {"type": "string", "description": "day and time, only if sir says one that differs or was missing"}}, "act", lambda cfg, person, a: report.add_booking(a),
                   available=lambda cfg: report.offer_stands(), group="google", summary=lambda a: "put the booking on your calendar", declined=lambda a: report.drop_offer("he said no"))


    # "delete": it asks first, and a child may have it as well. What is then done keeps to that person's own limits anyway
    tools.register("orders_from_call", "Do what somebody asked for on a phone call that Jarvis made to sir, without giving the phone code.", {}, "delete",
                   lambda cfg, person, a: report.do_held(a), available=lambda cfg: report.held(),
                   summary=lambda a: "do what I was asked on the phone: " + str(report.HELD.get("wishes") or "nothing is waiting"), declined=lambda a: report.HELD.clear())


def tell_app(person, text, title, question=None, kept=None):
    """What a phone call left behind, in the apps (call_host.tell_app). The category's name is the one every version of the apps knows."""
    app = sys.modules.get("app_link")
    if app is None:
        return None
    ask = {"action": {"type": "confirm", "summary": question}, "category": "JARVIS_CONFIRM"} if question else {}
    return app.post(STATE["cfg"], person, text, title, source="call", kept=kept, **ask)[0]["id"]


def _register_calls():
    cl = BAY.get("calls")
    if not cl:
        return

    def place(cfg, person, a):
        languard.set_reason("cloud: retell call")
        task = str(a.get("task") or "")
        resp, code = cl.prepare_task(task, sid=person)
        if code != 200 or resp.get("error"):
            return {"ok": False, "error": resp.get("error") or f"could not prepare the call ({code})"}
        if resp.get("confirm_id"):
            say, err = cl.go_confirm(resp["confirm_id"])
            return {"ok": not err, "say": say, "error": err}
        return {"ok": True, "say": resp.get("ask")}

    def call_me(cfg, person, a):
        languard.set_reason("cloud: retell call")
        cid, err = cl.call_me(str(a.get("headline") or "a reminder"), str(a.get("details") or ""))
        return {"ok": bool(cid), "say": "Ringing your phone now, sir." if cid else None, "error": err}

    tools.register("phone_call", "Phone a business or person for sir through the AI calling agent (book a table, ask opening hours, "
                   "reschedule, chase). Finds the number if sir gave none. Costs call minutes, so it always asks sir first.",
                   {"task": {"type": "string", "description": "who to call and what to get done, in sir's words", "required": True}},
                   "spend", place, available=retell_active, group="phone",
                   summary=lambda a: f"phone for you: {a.get('task')}")
    tools.register("call_me", "Ring sir's own cell phone right now with a message (an alert or a reminder).",
                   {"headline": {"type": "string", "description": "what the call is about", "required": True},
                    "details": {"type": "string", "description": "what to tell him"}}, "act", call_me,
                   available=retell_active, group="phone")
    _register_ring(cl)
    _register_booking(cl)
    if retell_active(STATE["cfg"]):
        tools.SENDERS["call"] = lambda cfg, job: cl.call_me(str(job.get("message") or "your reminder"), str(job.get("details") or ""))
        tools.SENDERS["brief"] = lambda cfg, job: cl.brief_call()


# ---------------------------------------------------------------- the telephone's extras
# "call me for urgent things" / "stop calling me", "call me when it's done", "call me every morning at 8 with the briefing",
def _register_ring(cl):
    def ready(cfg):                                # a line that is set up, also while it is down for a moment: "stop calling me" has to work then too
        import phone_link
        return bool(cl.callback_number()) and (retell_active(cfg) or (phone_link.provider(cfg) == "asterisk" and phone_link.configured(cfg)))

    def need():
        if not cl.callback_number():
            raise tools.ToolError("I don't have your cell number yet: say 'my number is ...' or set telephony.callback")

    def urgent(cfg, person, a):
        on = a.get("on") is not False and str(a.get("on")).lower() not in ("false", "off", "no", "0")
        if on:
            need()
        return {"ok": True, "on": on, "say": cl.set_urgent(on)}

    def when_done(cfg, person, a):
        need()
        return {"ok": True, "say": cl.when_done()}

    def briefing(cfg, person, a):
        if a.get("off"):
            return {"ok": True, "say": cl.set_briefing("")[0]}
        need()
        if a.get("now"):
            threading.Thread(target=cl.brief_call, daemon=True, name="briefing call").start()
            return {"ok": True, "say": "Very good, sir: your phone rings as soon as I have it together."}
        said, err = cl.set_briefing(str(a.get("at") or "?"))
        if err:
            raise tools.ToolError(err)
        return {"ok": True, "at": cl.RING["brief_at"], "say": said}

    tools.register("urgent_line", "Turn on or off 'call me for urgent things': anything urgent rings sir's cell (at most once per "
                   "10 minutes). on=false for 'stop calling me'.",
                   {"on": {"type": "boolean", "description": "true to arm, false to stop", "required": True}}, "act", urgent,
                   available=ready, group="phone")
    tools.register("call_when_done", "Ring sir's cell the moment the running job (a build, a teardown, a mission) finishes "
                   "('call me when it's done'); stays armed for two hours.", {}, "act", when_done, available=ready, group="phone")
    tools.register("briefing_calls", "The morning briefing by phone: at='8' / 'seven thirty' rings him every day then; off=true stops "
                   "them; now=true rings with the briefing right now ('call me with my briefing').",
                   {"at": {"type": "string", "description": "the time as said"}, "off": {"type": "boolean"}, "now": {"type": "boolean"}},
                   "act", briefing, available=ready, group="phone")
    tools.group_words("phone", r"urgent|stop calling|when (?:it'?s|you'?re) done")


CHANNEL_WORDS = {"telegram": "text", "sms": "text", "phone": "call", "ring": "call", "notification": "notify", "push": "notify",
                 "iphone": "notify", "phone notification": "notify", "app": "notify"}
CHANNEL_NAMES = {"text": "texting (iMessage or Telegram)", "call": "the phone line", "brief": "the phone line", "notify": "phone notifications (Home Assistant app)"}


def _remind(cfg, person, a):
    ch = str(a.get("channel") or "").lower().strip()
    ch = CHANNEL_WORDS.get(ch, ch) or next((c for c in ("notify", "text", "call") if c in tools.SENDERS), "notify")
    if ch not in tools.SENDERS:
        raise tools.ToolError(f"{CHANNEL_NAMES.get(ch, ch)} is not set up yet")
    at = tools.parse_when(a.get("when"))
    job = tools.schedule({"at": at, "channel": ch, "message": str(a.get("message") or ""), "details": a.get("details"),
                          "repeat": "daily" if a.get("daily") else None, "for": person})
    when = time.strftime("%A %I:%M %p", time.localtime(at)).replace(" 0", " ")
    app, end = sys.modules.get("app_link"), ""
    way = app.reaches(cfg, person) if app is not None and ch == "notify" else "phone"
    kind = {"call": "A reminder call", "brief": "The briefing call", "notify": "A reminder on your phone" if way == "phone" else "A reminder text" if way == "text" else "A reminder"}.get(ch, "A reminder text")
    if way is None:                                        # 2.1.1: no phone and no texts: say where it will be
        end = " It will be here in our conversation."
    return {"ok": True, "say": f"{kind} at {when}{', every day' if a.get('daily') else ''}, sir.{end}", "id": job["id"]}


tools.register("remind_me", "Set a reminder for sir at a time: a notification on his iPhone (channel 'notify'), a text "
               "('text': iMessage, or Telegram), or a phone call to his cell ('call'); daily=true repeats it (the morning briefing call uses 'brief'). "
               "Leave channel empty to use the best one available.",
               {"when": {"type": "string", "description": "the time as sir said it ('9 tomorrow', '4:30', 'monday 8am', 'in 20 minutes') "
                                                   "or YYYY-MM-DDTHH:MM", "required": True},
                "message": {"type": "string", "description": "what to remind him of", "required": True},
                "channel": {"type": "string", "enum": ["notify", "text", "call", "brief"], "description": "how"},
                "details": {"type": "string", "description": "more to say on the call"}, "daily": {"type": "boolean", "description": "every day"}},
               "act", _remind, available=lambda cfg: bool(set(tools.SENDERS) & {"notify", "text", "call", "brief"}), group="phone")


def _timer(cfg, person, a):
    """'Set a timer for 10 minutes': a countdown that ends with a notification (the app, else the best channel)."""
    secs = tools.parse_duration(a.get("duration"))
    ch = next((c for c in ("notify", "text") if c in tools.SENDERS), None)
    if not ch:
        raise tools.ToolError("timers ring through phone notifications or texts, and neither is set up yet")
    label = str(a.get("label") or "").strip()[:80]
    length = tools.duration_words(secs)
    at = time.time() + secs
    msg = f"Time's up: {label} ({length})." if label else f"Your {length} timer is done."
    job = tools.schedule({"at": at, "channel": ch, "message": msg, "kind": "timer", "label": label, "for": person})
    ends = time.strftime("%I:%M %p", time.localtime(at)).lstrip("0")
    if secs < 3600 and secs % 60:
        ends = time.strftime("%I:%M:%S %p", time.localtime(at)).lstrip("0")
    what = f" for {label}" if label else ""
    return {"ok": True, "say": f"Timer set{what}: {length}, ending at {ends}, sir.", "id": job["id"], "ends": ends}


def _timers_left(cfg, person, a):
    now = time.time()
    left = [j for j in tools.load_json("schedule.json", []) if j.get("kind") == "timer" and j.get("at", 0) > now]
    return {"ok": True, "timers": [{"label": j.get("label") or "", "left": tools.duration_words(j["at"] - now),
                                    "ends": time.strftime("%I:%M:%S %p", time.localtime(j["at"])).lstrip("0")}
                                   for j in sorted(left, key=lambda j: j["at"])]}


tools.register("set_timer", "Start a countdown timer ('set a timer for 10 minutes', 'pasta timer, 12 minutes'). When it ends, "
               "sir gets a notification on his phone. For a time of day ('at 5pm') use remind_me instead.",
               {"duration": {"type": "string", "description": "how long, as sir said it ('10 minutes', '1 hour 30 minutes', "
                                                              "'90 seconds')", "required": True},
                "label": {"type": "string", "description": "what it is for, if he said ('pasta', 'laundry')"}},
               "act", _timer, available=lambda cfg: bool(set(tools.SENDERS) & {"notify", "text"}), group="phone")
tools.register("timers_left", "How long the running timers have left.", {}, "read", _timers_left,
               available=lambda cfg: bool(set(tools.SENDERS) & {"notify", "text"}), group="phone")
tools.group_words("phone", r"timers?|count ?down|how long (?:is )?left|time left")


# ---------------------------------------------------------------- boot + HTTP
def boot(cfg):
    STATE["cfg"] = cfg
    if "gsuite" in BAY:
        import googlelink
        def access_token():
            try:
                return googlelink.access(cfg) if googlelink.ready(cfg) else None
            except Exception:  # noqa: BLE001
                return None
        BAY["gsuite"].init(access_token)
        _register_gsuite()
    if "pocket" in BAY:
        def file_away(text):                                     # for the person the bot belongs to, not for a chat number
            return BAY["assist"].extract_and_file(text, "telegram", person_for_pocket(cfg)) if "assist" in BAY else ""
        BAY["pocket"].init(cfg, tools.DATA, {"chat": pocket_chat, "hear": lan_transcribe, "speak": lan_tts, "file_away": file_away,
                                             "raise_card": raise_card, "cards": inbox_open, "page_seen": lambda: STATE["last_seen"], "log": log})
        _register_pocket()
    if "calls" in BAY:
        talks = "pocket" in BAY and BAY["pocket"].configured()
        BAY["calls"].init({"cfg": cfg, "ask": call_model, "search": web_research, "tool_task": tool_task, "speakable": speakable, "notes": retrieve, "open_cards": inbox_open, "raise_card": raise_card,
                           "google": BAY.get("gsuite"), "assist": BAY.get("assist"), "log": log, "tell_phone": BAY["pocket"].push_call_report if talks else None, "tell_app": tell_app})
        _register_calls()
    tools.start_clock(cfg)
    have = [n for n, m in BAY.items() if (n != "gsuite" or m.connected()) and (not hasattr(m, "configured") or m.configured())]
    print(f"  bays: {', '.join(BAY) or 'none'} loaded; ready: {', '.join(have) or 'none'}", flush=True)


def handle(handler, method, path, payload):
    """Their routes (Telegram pairing status, calls) plus the cards feed."""
    p = path.split("?")[0]
    if p == "/api/cards" and method == "GET":
        since = 0.0
        try:
            since = float((re.search(r"since=([\d.]+)", path) or [0, 0])[1])
        except ValueError:
            pass
        STATE["last_seen"] = time.time()
        with CARD_LOCK:
            cards = [c for c in CARDS if c["t"] > since]
        return handler._json({"cards": cards, "now": time.time()}) or True
    for name in ("pocket", "calls"):
        m = BAY.get(name)
        if m and hasattr(m, "handle"):
            try:
                if m.handle(handler, method, path, payload or {}):
                    return True
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                return handler._json({"error": str(e)[:200]}, 500) or True
    return False
