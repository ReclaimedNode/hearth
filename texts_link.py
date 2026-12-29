"""TEXTS: Jarvis sends iMessages through the family's Mac (deploy/imessage: Messages signed in as Jarvis's own Apple ID).

    Jarvis (this machine) --LAN only, token--> Jarvis Texts on the Mac --> Messages --> the person's iPhone

  * send_text is a "send" tool: Jarvis always shows who and what and waits for a yes (the confirm gate), and a child's
    Jarvis can't use it unless a parent switches "Send messages" on for them on the Settings page.
  * Names resolve to the phones on the Settings page ("text Riley", "text me"); otherwise a +1 number or an Apple ID.
  * Only the Mac's address in config is ever contacted (languard.open_lan refuses anything off the home network).
  * Replies: each family member's Jarvis asks the Mac every few seconds for new texts to Jarvis from ITS OWN person's
    phone only, answers them as if typed on the page (same tools, same yes-before-acting, a child's same limits) and
    texts the answer back. Anyone else's texts are never fetched. "replies": false switches it off.
  * Reminders: "text me at 5 to ..." goes out as an iMessage to the person's own phone (the reminder clock's "text").
Config (written by deploy/imessage/set_texts.py): "texts": {"imessage": {"url": "http://192.168.1.60:4790", "token": "..."}}
"""
import json
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request

import languard
import tools

STATE = {"cfg": None, "inbox": None, "inbox_error": None, "answered": 0}
POLL = 4                                          # seconds between looks for new texts (LAN, tiny)


def _im(cfg=None):
    c = STATE["cfg"] if cfg is None else cfg
    return ((c or {}).get("texts") or {}).get("imessage") or {}


def configured(cfg=None):
    im = _im(cfg)
    return bool(im.get("url") and len(str(im.get("token") or "")) >= 24)


def to_number(s):
    d = re.sub(r"\D", "", str(s or ""))
    if len(d) == 10:
        d = "1" + d
    return "+" + d if len(d) == 11 and d.startswith("1") else None


def family_phones(cfg):
    """member id -> cell, from the Settings page (family_phone_public), for the names in 'text Riley'."""
    db = ((cfg.get("family") or {}).get("database") or {})
    import famdb
    if not famdb.configured(db):
        return {}
    try:
        c = famdb.connect(db, timeout=6, reason="texts: family phones")
        try:
            return {str(m).lower(): cb for m, cb in c.query("select member, callback from family_phone_public") if cb}
        finally:
            c.close()
    except Exception:  # noqa: BLE001 - no family database: names just won't resolve
        return {}


def resolve(cfg, person, who):
    """(address, label) for a name, 'me', a +1 number or an Apple ID email; (None, why) if unknown."""
    w = " ".join(str(who or "").split()).strip()
    if not w:
        return None, "who should I text?"
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", w):
        return w.lower(), w.lower()
    n = to_number(w)
    if n:
        return n, n
    key = re.sub(r"[^a-z0-9]", "", w.lower())
    owner = cfg.get("owner") or {}
    if key in ("me", "myself", "mycell", "myphone"):
        key = str(owner.get("id") or re.sub(r"[^a-z0-9]", "", str(person or "").lower()))
    phones = family_phones(cfg)
    if key in phones:
        return phones[key], w if w.lower() not in ("me", "myself") else "you"
    if key == str(owner.get("id") or "") and (cfg.get("telephony") or {}).get("callback"):
        return to_number(cfg["telephony"]["callback"]), "you"
    return None, f"I don't have a number for {w}. Tell me the number, or add it on the Settings page."


def _call(path, body=None, timeout=30):
    im = _im()
    req = urllib.request.Request(im["url"].rstrip("/") + path, data=json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET",
                                 headers={"Authorization": f"Bearer {im['token']}", "Content-Type": "application/json"})
    try:
        with languard.open_lan(req, timeout, reason="texts: imessage on the Mac") as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read() or b"{}")
        except ValueError:
            return {"ok": False, "error": f"the Mac said {e.code}"}


def send_text(cfg, person, a):
    to, label = resolve(cfg, person, a.get("to"))
    if not to:
        raise tools.ToolError(label)
    text = " ".join(str(a.get("text") or "").split()).strip()
    if not text:
        raise tools.ToolError("what should the text say?")
    if len(text) > 1500:
        raise tools.ToolError("that's too long for a text; shorten it or let me email it")
    try:
        r = _call("/send", {"to": to, "text": text})
    except OSError as e:
        return {"ok": False, "error": f"the Mac that sends texts isn't answering ({e.__class__.__name__}); is it on?"}
    if not r.get("ok"):
        return {"ok": False, "error": r.get("error") or "the text didn't go"}
    return {"ok": True, "say": f"Sent to {label}.", "to": to}


def texts_status(cfg, person, a):
    try:
        r = _call("/health", timeout=15)
    except OSError as e:
        return {"ok": False, "error": f"the Mac isn't answering ({e.__class__.__name__})"}
    rep = "replies are answered" if STATE["inbox"] is not None else f"replies aren't answered yet: {STATE['inbox_error'] or 'starting'}"
    return {"ok": bool(r.get("ok")), "account": r.get("account"), "error": r.get("error"), "replies": rep,
            "say": f"Texts go out from {r.get('account') or 'Jarvis'} on the Mac; {rep}." if r.get("ok") else None}


def _person(cfg):
    return (cfg.get("telephony") or {}).get("person") or (cfg.get("owner") or {}).get("name") or "Sam"


def plain(answer):
    """A page answer as a text: no source marks [0], no markdown stars/hashes, one tidy block."""
    a = re.sub(r"\s*\[W?\d+(?:\s*,\s*W?\d+)*\]", "", str(answer or ""))          # [3], [W1], [W1, W3]
    a = re.sub(r"(\*\*|__|`|^#+\s*)", "", a, flags=re.M)
    a = re.sub(r"\n{3,}", "\n\n", a).strip()
    return a[:1490] + "…" if len(a) > 1500 else a


def answer_text(cfg, me, text):
    """A text from this Jarvis's own person: answer it like the page would, and text the answer back."""
    srv = sys.modules.get("__main__")
    if not hasattr(srv, "ask"):
        import server as srv
    try:
        a = plain((srv.ask(cfg, _person(cfg), text) or {}).get("answer")) or "I didn't get an answer for that."
    except Exception:  # noqa: BLE001 - one bad question never stops the listener
        traceback.print_exc()
        a = "Sorry, something went wrong answering that. Try again in a moment."
    STATE["answered"] += 1
    return _call("/send", {"to": me, "text": a, "mark_read": _im(cfg).get("mark_read", True)})


def poll_once(cfg, me):
    """One look at the Mac for new texts from `me`; answers them. Returns how many were answered."""
    r = _call("/inbox", {"after": STATE["inbox"], "from": [me]}, timeout=15)
    if not r.get("ok"):
        STATE["inbox_error"] = r.get("error") or "the Mac's Jarvis Texts is older than this Jarvis: re-run install-mac.sh"
        return -1
    first, STATE["inbox"], STATE["inbox_error"] = STATE["inbox"] is None, r.get("next"), None
    msgs = [] if first else (r.get("messages") or [])
    for m in msgs:
        if m.get("from") == me and str(m.get("text") or "").strip():
            answer_text(cfg, me, str(m["text"])[:1500])
    return len(msgs)


def _listen(cfg):
    me, looked = None, 0
    while STATE["cfg"] is cfg:                    # a reload boots a new listener; this one ends
        try:
            if time.time() - looked > 600:        # the person's phone, from the Settings page (fresh every 10 min)
                me, looked = resolve(cfg, None, "me")[0], time.time()
                if me and list(family_phones(cfg).values()).count(me) > 1:
                    me, STATE["inbox_error"] = None, "two people share this phone on the Settings page, so neither Jarvis answers its texts"
            if not me:
                STATE["inbox_error"] = STATE["inbox_error"] or "no phone number for you on the Settings page"
            elif poll_once(cfg, me) < 0:
                time.sleep(60)                    # an old helper or no Full Disk Access: look again in a minute
        except OSError as e:
            STATE["inbox_error"] = f"the Mac isn't answering ({e.__class__.__name__})"
            time.sleep(30)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            time.sleep(30)
        time.sleep(POLL)


def text_reminder(cfg, job):
    """A reminder text to the person's own phone; if that can't go (no number, the Mac off), the sender it replaced
    (Telegram) or a card on the page carries it, so a reminder never just vanishes."""
    msg = ("⏲ " if job.get("kind") == "timer" else "⏰ ") + (str(job.get("message") or "").strip() or "Your reminder.")
    me = resolve(cfg, job.get("for"), "me")[0] or resolve(cfg, None, "me")[0]
    try:
        if me and _call("/send", {"to": me, "text": msg}).get("ok"):
            return
    except OSError:
        pass
    if STATE.get("prev_text"):
        return STATE["prev_text"](cfg, job)
    try:
        import bay_adapter
        bay_adapter.raise_card("reminder", msg, "(the text to your phone didn't go: is the Mac on?)", speak=msg)
    except Exception:  # noqa: BLE001
        traceback.print_exc()


tools.register("send_text", "Send a text (iMessage) to someone's iPhone: a family member by name (their phone from the "
               "Settings page), 'me', a +1 number, or an Apple ID email. Call it as soon as sir asks to text someone: Jarvis itself then shows him who and what and waits for his yes.",
               {"to": {"type": "string", "description": "a name ('Riley', 'me'), a phone number or an Apple ID email", "required": True},
                "text": {"type": "string", "description": "exactly what the text should say", "required": True}},
               "send", send_text, available=lambda cfg: configured(cfg), group="texts",
               summary=lambda a: f"text {a.get('to')}: “{str(a.get('text') or '')[:140]}”")
tools.register("texts_status", "Is texting (iMessage through the family Mac) working right now?", {}, "read", texts_status,
               available=lambda cfg: configured(cfg), group="texts")
if hasattr(tools, "group_words"):
    tools.group_words("texts", r"\btext(?:s|ing|ed)?\b|i ?message|\bsms\b|send (?:her|him|them|a) (?:a )?message")


def boot(cfg):
    STATE.update(cfg=cfg, inbox=None, inbox_error=None)
    if configured(cfg):
        if tools.SENDERS.get("text") is not text_reminder:
            STATE["prev_text"] = tools.SENDERS.get("text")   # (Telegram, if set up: the fallback)
        tools.SENDERS["text"] = text_reminder        # "text me a reminder at 5": iMessage beats Telegram when both exist
        if _im(cfg).get("replies", True):
            threading.Thread(target=_listen, args=(cfg,), daemon=True, name="texts: replies").start()
