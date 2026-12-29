#!/usr/bin/env python3
"""ANOTHER BRAIN STEPS IN when the one that was asked can't be reached (2.5.0). Written for this project.

Both ways to a brain (server.brain_call, brainstream.stream) go by here. When a brain's server is off, refuses the connection or says that it is broken (502, 503, 504), the same question goes to the next brain,
and for a minute everything goes there at once, without waiting for the dead one again. After that the first one is tried once more, so it is back in use by itself. Whoever is talking is told once.

WHO STEPS IN: only a brain at home, never one that costs money, and only one that this person may use. First the one named in "standby" in config.json, then by the result of the check (exam_link.py), then the one that
holds most. One that did badly at the job in its check never does; nor one that the question doesn't fit into, or that can't see when there is a picture. A child has one brain, so nobody steps in for a child,
unless a master has said on the Settings page that a brain may do it for everyone ("spare": "all"). "spare": "no": this one never steps in. "standby": false in config.json switches it all off.

A brain that is only slow is not down: what counts is that no connection comes about.
"""
import contextlib
import http.client
import socket
import threading
import time
import urllib.error
import urllib.request

import brainshelf
import languard
import money

CFG = {"cfg": None}
LOCK = threading.Lock()
PAID_LAST = {}                                         # who -> when it last didn't answer
PAID_OUT = {}                                          # who -> since when a paid one hasn't answered (it is asked all the same)
DOWN = {}                                              # an address, or one brain there (who) -> {"until", "since", "why"}
SEEN = {}                                              # address -> when a connection last came about
TOLD = {}                                              # (person, address) -> the outage that this person has heard of
REST, STALE, KNOCK = 60, 60, 3                         # seconds: how long one is left alone; how long "it was there" counts; how long a knock may take
TURN = threading.local()
NONSENSE = "its server sent something that is no answer, a web page perhaps: look at its address"


HUNG_UP = (ConnectionError, http.client.HTTPException)     # the line was there and broke, or what came is no HTTP


class NoAnswer(Exception):
    """Somebody is at that address, but it isn't a model that answers."""


class CutOff(ConnectionResetError):
    """The line ended before the answer did."""


def at(b):
    return str((b or {}).get("base_url") or "").rstrip("/")


def who(b):
    """One brain. Several can have one address: a router (LiteLLM) goes on answering while the server behind one of them is off."""
    return f"{at(b)} {(b or {}).get('model')}"


def down(b):
    """The outage that this brain is in, as long as it is left alone for it, or None"""
    return next((d for d in (DOWN.get(at(b)), DOWN.get(who(b))) if d and time.time() < d["until"]), None)


def label(b):
    return str((b or {}).get("label") or (b or {}).get("model") or "that brain").split(" (")[0]


def is_paid(b):
    import brainstream
    return brainstream.is_cloud(b)


def gone(e):
    """Does this error mean that nobody is there, rather than that the question was wrong or takes long?"""
    if isinstance(e, urllib.error.HTTPError):
        return e.code in (502, 503, 504) or e.code == 500 and any(k.lower().startswith("x-litellm") for k in (e.headers or {}))      # a router says 500 when nobody is behind it
    if isinstance(e, languard.NotLocal):
        return "cannot resolve" in str(e)
    return isinstance(e, (urllib.error.URLError, socket.gaierror, NoAnswer, *HUNG_UP))


def off():
    return (CFG["cfg"] or {}).get("standby") is False or getattr(TURN, "alone", 0) > 0


@contextlib.contextmanager
def alone():
    """Within this nobody steps in: a check of one brain must not be answered by another."""
    TURN.alone = getattr(TURN, "alone", 0) + 1
    try:
        yield
    finally:
        TURN.alone -= 1


def mark(b, why, all_of_it=True):
    """all_of_it: nobody is at the address. Otherwise somebody answers there, but not this brain."""
    now, key = time.time(), at(b) if all_of_it else who(b)
    with LOCK:
        was = DOWN.get(key)
        DOWN[key] = {"until": now + REST, "since": was["since"] if was else now, "why": str(why)[:160]}
        if all_of_it:
            SEEN.pop(at(b), None)
    if not was:
        print(f"[standby] {label(b)} is not there ({str(why)[:120]})", flush=True)


def fine(b, itself=True):
    """It answered. itself: this brain, not only its address."""
    with LOCK:
        PAID_OUT.pop(who(b), None)
        SEEN[at(b)] = time.time()
        was = DOWN.pop(at(b), None)
        was = itself and DOWN.pop(who(b), None) or was
    if was:
        print(f"[standby] {label(b)} is back", flush=True)


def knock(b):
    """Is somebody there? Only the connection counts. A machine that is switched off would otherwise be waited for as long as the longest answer. -> "" or why not"""
    if time.time() - SEEN.get(at(b), 0) < STALE:
        return ""
    req = urllib.request.Request(at(b) + "/models", headers={"Authorization": "Bearer " + str(b.get("api_key") or "none")})
    try:
        with languard.open_lan(req, KNOCK, reason="brain: is it there?") as r:
            r.read(1)
    except urllib.error.HTTPError as e:
        if gone(e):
            return f"its server answered {e.code}"
    except Exception as e:  # noqa: BLE001
        if gone(e):
            return str(getattr(e, "reason", None) or e)
    fine(b, itself=False)
    return ""


# ================================================================ who steps in
def sees(cfg, name, b):
    return name in ((cfg.get("vision") or {}).get("brains") or []) or brainshelf.grade(b, "pictures").get("grade") == "good"


def holds(b):
    import brainstream
    return int(b.get("context") or ((CFG["cfg"] or {}).get("missions") or {}).get("context") or brainstream.LOCAL_CONTEXT)


def others(b, images=False, letters=0, job=None):
    """The brains that may step in for this one, the best first: [(name, brain)]"""
    import brainstream
    cfg = CFG["cfg"] or {}
    pool = {**(cfg.get("spare_brains") or {}), **(cfg.get("brains") or {})}
    wanted, rank, out = cfg.get("standby"), {"good": 3, "limits": 2, "": 1}, []
    for name, x in pool.items():
        if who(x) == who(b) or x.get("spare") == "no" or brainstream.is_cloud(x) or not brainstream.usable(x)[0]:
            continue
        if down(x) or images and not sees(cfg, name, x) or letters / 3 + 1500 > holds(x):
            continue
        marks = [brainshelf.grade(x, j).get("grade", "") for j in {"talk", job or "talk"}]
        if "no" in marks:
            continue
        out.append((name == wanted, min(rank[m] for m in marks), holds(x), name, x))
    return [(name, x) for *_, name, x in sorted(out, key=lambda o: (not o[0], -o[1], -o[2], o[3]))]


def somebody(b):
    """Could another one step in now, as far as is known?"""
    return CFG["cfg"] is not None and not off() and bool(others(b))


def instead(b, why, **needs):
    """-> (name, brain) of the first other one that is there, or None. Whoever is talking hears of it (note)."""
    if off():
        return None
    for name, x in others(b, **needs):
        trouble = knock(x)
        if trouble:
            mark(x, trouble)
            continue
        TURN.news = {"for": label(b), "at": who(b), "by": label(x), "name": name, "why": why, "since": (down(b) or {}).get("since") or PAID_OUT.get(who(b), 0)}
        return name, x
    return None


def ready(b, **needs):
    """Before a question. -> (brain to ask, its name when it is another one, or None, why this one can't be asked, or "")"""
    if CFG["cfg"] is None or not at(b):
        return b, None, ""
    if is_paid(b):
        why = money.over()
        if not why:
            return b, None, ""
        got = instead(b, "money", **needs)
        return (got[1], got[0], "") if got else (b, None, why)
    if off():
        return b, None, ""
    if not down(b):
        trouble = knock(b)
        if not trouble:
            return b, None, ""
        mark(b, trouble)
    got = instead(b, "down", **needs)
    return (got[1], got[0], "") if got else (b, None, "")           # nobody else: then it is asked anyway, and says itself what is wrong


def failed(b, e, **needs):
    """After a question that didn't get through. -> (name, brain) of another one, or None: the error stands"""
    if CFG["cfg"] is None or not gone(e):
        return None
    if is_paid(b):
        with LOCK:
            PAID_LAST[who(b)] = time.time()
            PAID_OUT.setdefault(who(b), time.time())
    elif not off():
        mark(b, getattr(e, "reason", None) or e, not isinstance(e, (urllib.error.HTTPError, NoAnswer, CutOff)))
    return instead(b, "down", **needs)


def news():
    """The one that stepped in during this turn, once: {"for", "by", "name", "why" ...} or None"""
    n, TURN.news = getattr(TURN, "news", None), None
    return n


def note(person):
    """One sentence for this person, the first time in an outage, or "". """
    n = news()
    if not n:
        return ""
    key = (str(person or ""), n["at"])
    which = n["since"] if n["why"] == "down" else money.month()
    with LOCK:
        if TOLD.get(key) == which:
            return ""
        TOLD[key] = which
        while len(TOLD) > 200:
            TOLD.pop(next(iter(TOLD)))
    return f"The month's money for {n['for']} is used up, sir, so {n['by']} is answering." if n["why"] == "money" else f"{n['for']} isn't answering, sir, so {n['by']} is standing in."


def as_openai(tools):
    """Tools written the way Claude wants them -> the way every other server does."""
    return [t if t.get("type") == "function" else {"type": "function", "function": {"name": t["name"], "description": t.get("description", ""), "parameters": t.get("input_schema") or {"type": "object", "properties": {}}}}
            for t in tools] if tools else tools


def words_for_all(messages):
    """The same for pictures in the messages."""
    out = []
    for m in messages:
        if isinstance(m.get("content"), list) and any(isinstance(p, dict) and p.get("type") == "image" for p in m["content"]):
            m = dict(m, content=[{"type": "image_url", "image_url": {"url": f"data:{p['source']['media_type']};base64,{p['source']['data']}"}} if p.get("type") == "image" else p for p in m["content"]])
        out.append(m)
    return out


def needs(messages, system=""):
    """How long a question is, and whether a picture is in it."""
    letters, images = len(str(system or "")), False
    for m in messages or []:
        c = m.get("content")
        if isinstance(c, list):
            for p in c:
                if isinstance(p, dict) and p.get("type") in ("image", "image_url"):
                    images, letters = True, letters + 4000
                else:
                    letters += len(str((p or {}).get("text") or "")) if isinstance(p, dict) else 0
        else:
            letters += len(str(c or ""))
    return {"images": images, "letters": letters}


def pick(cfg, name):
    """For work that hands a brain's address on to another program (missions): -> (name, brain) that is there now."""
    b = (cfg.get("brains") or {}).get(name) or {}
    x, other, _ = ready(b) if b else (b, None, "")
    return (other, x) if other else (name, b)


def standing_in():
    """For the health page: the brains that are out just now, as far as was noticed: [{"for", "since", "why", "by"}]. by: who answers instead, or "" """
    cfg, now, out = CFG["cfg"] or {}, time.time(), []
    for b in (cfg.get("brains") or {}).values():
        d = DOWN.get(at(b)) or DOWN.get(who(b))
        if d and now >= d["until"] + 5 * REST:             # nobody has asked it for a while: it may be back
            d = None
        since = (d or {}).get("since") or PAID_OUT.get(who(b)) if d or now < PAID_LAST.get(who(b), 0) + 6 * REST else None
        if since:
            other = [] if off() else others(b)
            out.append({"for": label(b), "since": since, "why": (d or {}).get("why", ""), "by": label(other[0][1]) if other else ""})
    return out


def boot(cfg):
    CFG["cfg"] = cfg
    money.boot(cfg)
