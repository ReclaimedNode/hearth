#!/usr/bin/env python3
"""ASK A GROWN-UP. Written for this project (2.5.0).

A feature can be set to "ask a grown-up" for a child (kid_limits.py, the Settings page). When the child then wants it:

    the child's copy      POST /frontdoor/service/ask {feature, what}      to the sign-in on this machine, with its own secret
    the sign-in           tells every grown-up's copy (POST /kid_ask), which asks them: Yes and No in the apps, or a word to their own assistant
    a grown-up's copy     POST /frontdoor/service/answer {id, yes}         the first answer counts
    the sign-in           writes the yes with the time it runs out into the child's limits, and tells the child's copy (POST /kid_answer)

The child's copy can only ask: its database login reads, and its secret is not a grown-up's. A yes does nothing by itself; the child says it again.
The sign-in keeps the three /kid_ addresses to itself: no browser reaches them.
"""
import json
import re
import threading
import time
import urllib.error
import urllib.request

import kid_limits
import languard
import tools

CTX = {"cfg": None}
LOCK, WAITING = threading.Lock(), {}                                    # a grown-up's copy: id -> {"child", "feature", "what", "t", "mid": the message that asks}
OVER = {}                                                               # the same once somebody answered: id -> {"child", "mid", "text"}, the newest 50
LASTS = 900                                                             # a question nobody answered is forgotten after a quarter of an hour


def _owner(cfg):
    return (cfg or {}).get("owner") or {}


def is_child(cfg):
    return str(_owner(cfg).get("role") or "").lower() == "child"


def in_family(cfg):
    return bool(((cfg or {}).get("server") or {}).get("door_secret"))


def plain(text, most=120):
    """A child's words on their way to a grown-up's screen: one short line, no addresses."""
    text = re.sub(r"(?:https?://|www\.)\S+", "a web page", str(text or ""))
    return " ".join(re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u2028-\u202f\u2066-\u2069<>\"“”]+", " ", text).split())[:most].strip()


def door(cfg, what, body):
    srv = cfg.get("server") or {}
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{int(srv.get('front_port') or 4700)}/frontdoor/service/{what}", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "X-Jarvis-Door": str(srv.get("door_secret") or "")})
        with languard.open_lan(req, 10, reason="family: ask a grown-up") as r:
            d = json.loads(r.read(4000) or b"{}")
        return d if isinstance(d, dict) else {}
    except urllib.error.HTTPError as e:                                 # it says why, and who was quicker
        try:
            d = json.loads(e.read(4000))
            return {k: v for k, v in d.items() if k != "ok"} if isinstance(d, dict) else {}
        except ValueError:
            return {}
    except Exception:  # noqa: BLE001
        return {}


# ---------------------------------------------------------------- the child's side
def ask(cfg, person, feature, what):
    if not in_family(cfg):
        return "A grown-up has to say yes to that first."
    d = door(cfg, "ask", {"feature": feature, "what": plain(what)})
    names = " or ".join(plain(n, 24) for n in d.get("asked") or [])
    if d.get("ok") and names:
        return f"That needs a grown-up's yes. I've asked {names}, and I'll tell you when there is an answer. Then say it again."
    if d.get("waiting"):
        return "I've already asked a grown-up about that. I'll tell you when there is an answer."
    return d.get("error") if isinstance(d.get("error"), str) else "A grown-up has to say yes to that first, and I can't reach one just now. Ask them yourself."


tools.ASK_PARENT["fn"] = ask


def answered(cfg, d):
    """The sign-in says there is an answer. What holds is read from the database, never from this message."""
    import family_link
    feature = d.get("feature") if d.get("feature") in kid_limits.CAN_ASK else None
    if not feature:
        return
    try:
        family_link._pull_limits(cfg)
    except Exception:  # noqa: BLE001 - the next pull is at most a minute away
        pass
    on, who, label = kid_limits.level(tools.limits(cfg), feature) == "allow", plain(d.get("by"), 24) or "A grown-up", kid_limits.LABEL[feature]
    say(cfg, f"{who} said yes: {label}, for {length(kid_limits.minutes(feature))}. Say it again and I'll do it." if on else f"{who} said no this time: {label}.", "Your question")


def length(m):
    return "an hour" if m == 60 else f"{m} minutes"


def say(cfg, text, title, action=None, category=None, kept=None, notify=True):
    try:
        import app_link
        app_link.post(cfg, _owner(cfg).get("name"), text, title, source="family", action=action, category=category, kept=kept, notify=notify)
    except Exception as e:  # noqa: BLE001 - no apps here: the Settings page has the question too
        print(f"[family] could not tell {_owner(cfg).get('name')}: {type(e).__name__}", flush=True)


# ---------------------------------------------------------------- a grown-up's side
def waiting():
    now = time.time()
    with LOCK:
        for k in [k for k, v in WAITING.items() if now - v["t"] > LASTS]:
            WAITING.pop(k)
        return sorted(({"id": k, **v} for k, v in WAITING.items()), key=lambda v: -v["t"])


def asked(cfg, d):
    """A child wants something: put it to this grown-up."""
    feature, child, me = d.get("feature"), plain(d.get("child"), 24), _owner(cfg).get("name")
    if feature not in kid_limits.CAN_ASK or not child or not re.fullmatch(r"[0-9a-f]{16}", str(d.get("id") or "")):
        return
    q = {"child": child, "feature": feature, "what": plain(d.get("what")), "t": time.time()}
    with LOCK:
        WAITING[d["id"]] = q
    words = f"{child} asks for this: {kid_limits.LABEL[feature]}" + (f" (“{q['what']}”)" if q["what"] else "") + f". A yes holds for {length(kid_limits.minutes(feature))}."
    free = not tools.pending_for(me)                                    # another question is waiting for its yes: this one must not take it
    if free:
        tools.run(cfg, me, "child_answer", {"id": d["id"], "allow": True}, ask=True, lasts=LASTS)
    say(cfg, words + (" Is that all right?" if free else f" Say “let {child}” or “not now, {child}”, or answer on the Settings page."), child,
        {"type": "confirm", "summary": f"{child}: {kid_limits.LABEL[feature]}", "until": round(q["t"] + LASTS)} if free else None, "JARVIS_CONFIRM" if free else None,
        kept=lambda mid: q.update(mid=mid))


def over(key, q, by, yes):
    """That question has its answer. -> the sentence about it"""
    text = f"{by} already said {'yes' if yes else 'no'} to {q['child']}." if by else f"{q['child']}'s question has been answered already."
    with LOCK:
        WAITING.pop(key, None)
        OVER[key] = {"child": q["child"], "mid": q.get("mid"), "text": text}
        for old in list(OVER)[:-50]:
            OVER.pop(old)
    return text


def gone(cfg, d):
    """Somebody else answered, or this grown-up did on the Settings page."""
    me, key = _owner(cfg).get("name"), str(d.get("id"))
    with LOCK:
        q = WAITING.get(key)
    if not q:
        return
    by = plain(d.get("by"), 24)
    text, p = over(key, q, "You" if by and by == me else by, d.get("yes") is True), tools.pending_for(me)
    if p and p["name"] == "child_answer" and p["args"].get("id") == key:
        tools.settle(me, text, f"{q['child']} {kid_limits.LABEL[q['feature']]}")
    if by and by != me:
        say(cfg, text, q["child"], notify=False)                        # in the conversation, under the question; no phone rings for it


def tapped(cfg, person, mid, text):
    """Yes or no on the question in message mid, from an app. It counts as long as the child waits, whatever was said since. -> what to answer; None: not such a question"""
    with LOCK:
        key = next((k for k, v in WAITING.items() if v.get("mid") == mid), None)
        q, done = WAITING.get(key), next((v["text"] for v in OVER.values() if v.get("mid") == mid), None)
    if done:
        return done
    if not q:
        return "That question has run out, so nothing has been done. If it still matters, it can be asked again."
    yes = tools.is_yes(text, f"{q['child']} {kid_limits.LABEL[q['feature']]}")
    if not yes and not tools.is_no(text):
        return None
    p = tools.pending_for(person)
    if p and p["name"] == "child_answer" and p["args"].get("id") == key:
        tools.forget_pending(person)
    if time.time() - q["t"] > LASTS:
        with LOCK:
            WAITING.pop(key, None)
        return f"That question has run out, so nothing has been done. {q['child']} can ask again."
    try:
        return _answer(cfg, person, {"id": key, "allow": yes})["say"]
    except tools.ToolError as e:
        return str(e)[:1].upper() + str(e)[1:]


def _answer(cfg, person, a):
    rows, want = waiting(), str(a.get("child") or "").strip().lower()
    q = next((r for r in rows if r["id"] == a.get("id")), None) if a.get("id") else next((r for r in rows if not want or r["child"].lower() == want), None)
    if not q:
        raise tools.ToolError("nobody is waiting for an answer")
    yes = a.get("allow") is True
    d = door(cfg, "answer", {"id": q["id"], "yes": yes})
    if d.get("ok") or isinstance(d.get("by"), str):
        text = over(q["id"], q, "You" if d.get("ok") else plain(d["by"], 24), yes if d.get("ok") else d.get("yes") is True)
        if not d.get("ok"):
            raise tools.ToolError(text)
    if not d.get("ok"):
        raise tools.ToolError(d.get("error") if isinstance(d.get("error"), str) else "the sign-in didn't take the answer; the Settings page has it too")
    return {"ok": True, "say": f"{q['child']} may, for {length(kid_limits.minutes(q['feature']))}." if yes else f"I've told {q['child']} not this time."}


def _no(a):
    """A grown-up said no to the question on their screen: to that one, not to a newer one."""
    def go():
        _answer(CTX["cfg"] or {}, None, {"id": a.get("id") or "", "child": a.get("child"), "allow": False})
    threading.Thread(target=lambda: _quietly(go), daemon=True, name="family no").start()


def _quietly(fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        print(f"[family] {type(e).__name__}: {str(e)[:120]}", flush=True)


def _summary(a):
    q = next((r for r in waiting() if r["id"] == a.get("id")), None) or next(iter(waiting()), None)
    return f"let {q['child']} have this: {kid_limits.LABEL[q['feature']]}" if q else "answer a child's question"


tools.group_words("family", r"let (?:him|her|them|\w+)\b|not now|may (?:use|have)|said yes|allow")
tools.register("child_answer", "Answer a child who asked a grown-up for a feature (the Lab, messages, a mission ...). Only when sir says yes or no to such a question.",
               {"child": {"type": "string", "description": "the child's name"}, "allow": {"type": "boolean", "description": "true: yes, false: no", "required": True},
                "id": {"type": "string", "description": "leave out"}},
               "act", _answer, available=lambda cfg: in_family(cfg) and not is_child(cfg) and bool(waiting()), group="family", summary=_summary, declined=_no)


def handle(handler, method, path, payload):
    path = path.split("?")[0]
    if method != "POST" or path not in ("/kid_ask", "/kid_done", "/kid_answer"):
        return False
    cfg, d = CTX["cfg"] or {}, payload if isinstance(payload, dict) else {}
    fn = answered if path == "/kid_answer" else asked if path == "/kid_ask" else gone
    if not in_family(cfg) or is_child(cfg) != (fn is answered):
        handler._json({"error": "no"}, 403)
        return True
    threading.Thread(target=lambda: _quietly(lambda: fn(cfg, d)), daemon=True, name="family").start()
    handler._json({"ok": True})
    return True


def boot(cfg):
    CTX["cfg"] = cfg
