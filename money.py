#!/usr/bin/env python3
"""WHAT PAID BRAINS COST, and the most they may cost in a month (2.5.0). Written for this project.

Every answer of a brain in the cloud is counted, roughly, by the tokens its service reports. With a limit set, a paid brain isn't asked any more once the month's money is used up, and one at home takes
over where there is one (standby.py). What was asked for already is finished, so a month can end a little over the limit. Without a limit nothing is stopped.

  in a family       a master sets it on the Settings page, for the household and for each person. Each person's copy tells the sign-in on this machine what it has spent (POST /frontdoor/money) and hears the rest
  without a family  config.json: "money": {"month": 20}, or the Settings page

Only brains are counted: not phone calls, pictures from a paid service or anything else that has a bill of its own. The service's own limit is the only one that can't be missed: set one there too.
"""
import json
import os
import re
import threading
import time
import urllib.request

import languard

# dollars for a million tokens in and out. A brain may have a "price" of its own ([in, out], or [in, out, in again], Settings, Brains, edit), and "workshop": {"prices": {"model": [in, out]}} changes or adds one.
# "In again" is what a part of the question costs that the service still had from before.
PRICES = {"claude-fable-5-2": (8, 40), "claude-opus-5-6": (4, 20), "claude-opus-5-5": (4, 20), "claude-sonnet-5-6": (2, 10), "claude-sonnet-5-5": (2, 10), "claude-haiku-5-5": (.1, .5)}
FROM_CACHE = {"claude-fable-5-2": .025, "claude-opus-5-6": .05, "claude-opus-5-5": .05, "claude-sonnet-5-6": .05, "claude-sonnet-5-5": .05}      # what a part of the question costs that was sent before
UNKNOWN = (5, 25)                                      # a paid brain whose price nobody has said: rather too much than too little
CFG = {"cfg": None}
LOCK = threading.RLock()
NOW = {"month": "", "mine": 0.0, "others": 0.0, "limit": None, "my_limit": None, "asked": 0.0, "read": False, "told": 0.0}
FRESH = 60                                             # seconds that the others' share may be old


def month(now=None):
    return time.strftime("%Y-%m", time.localtime(now))


def amount(v):
    """A limit as it was typed -> dollars, or None: no limit."""
    v = re.sub(r"[$\s]", "", str(v))
    if "," in v and "." in v:                             # the last of the two is the decimal point: 1,000.50 and 1.000,50
        v = v.replace(",", "") if v.rindex(".") > v.rindex(",") else v.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+", v):
        v = v.replace(",", "")                            # 1,000 is a thousand
    try:
        v = float(v.replace(",", "."))
    except (TypeError, ValueError):
        return None
    return round(v, 2) if 0 <= v <= 100_000 else None


def price(b, fast=False):
    """-> (in, out, share of what was sent before, is it known)"""
    model, own = str(b.get("model") or ""), ((CFG["cfg"] or {}).get("workshop") or {}).get("prices") or {}
    p = own.get(f"{model}:fast") if fast else None
    if not p:
        p = b.get("price") or own.get(model) or PRICES.get(model)
        p = p and ([2 * x for x in p] if fast else p)
    pay_in, pay_out, *again = p or UNKNOWN
    return pay_in, pay_out, again[0] / pay_in if again and pay_in else FROM_CACHE.get(model, .1), bool(p)


def said_again(b, usage, pay_in):
    """What comes off the bill because the service still had a part of the question. Services that speak like OpenAI count that part in with the rest and say how much of it there was. It only counts for less when the brain's own
    price says what it costs: a guess could let a limit come too late."""
    own = ((CFG["cfg"] or {}).get("workshop") or {}).get("prices") or {}
    p, n = b.get("price") or own.get(str(b.get("model") or "")) or (), before(usage)
    return n * max(0, pay_in - p[2] * pay_in / p[0]) if len(p) > 2 and p[0] and n else 0


def before(usage):
    """How many tokens of a question a service still had from the last time, from the ways in which they say it."""
    u, n = usage or {}, 0
    for d, k in ((u.get("prompt_tokens_details"), "cached_tokens"), (u.get("input_tokens_details"), "cached_tokens"), (u, "cached_tokens"), (u, "prompt_cache_hit_tokens")):
        if isinstance(d, dict) and isinstance(d.get(k), (int, float)) and not isinstance(d[k], bool):
            n = max(n, d[k])
    whole = next((u[k] for k in ("prompt_tokens", "input_tokens") if isinstance(u.get(k), (int, float))), 0)
    return max(0, min(n, whole))


def cost(b, usage, speed=None):
    """Dollars, roughly. Both ways in which services report it."""
    u = usage or {}
    pay_in, pay_out, again, _ = price(b, (speed or u.get("speed")) == "fast")
    n = lambda *names: next((u[k] for k in names if isinstance(u.get(k), (int, float))), 0)      # noqa: E731
    return (pay_out * n("output_tokens", "completion_tokens") + pay_in * (n("input_tokens", "prompt_tokens") + 1.25 * n("cache_creation_input_tokens") + again * n("cache_read_input_tokens")) - said_again(b, u, pay_in)) / 1e6


def counted(usage, letters, text):
    """What a service says it has counted, or a guess when it says nothing: otherwise a limit would never be reached."""
    u = usage or {}
    if any(isinstance(u.get(k), (int, float)) and u[k] > 0 for k in ("output_tokens", "completion_tokens", "input_tokens", "prompt_tokens")) or not text:
        return u
    return {"input_tokens": int(letters / 3.4), "output_tokens": int(len(text) / 3.4) + 1, "estimated": True}


# ================================================================ what has been spent
def _file():
    import tools
    return os.path.join(tools.DATA, "money.json")


def _load():
    """This copy's own share, from the disk. A new month begins at nothing."""
    with LOCK:
        if not NOW["read"]:
            NOW["read"] = True
            try:
                with open(_file(), encoding="utf-8") as f:
                    d = json.load(f)
                NOW.update(month=str(d.get("month") or ""), mine=max(0.0, float(d.get("spent") or 0)))
                if NOW["limit"] is None and NOW["my_limit"] is None:      # the last known ones count until the sign-in says what holds now
                    NOW.update({k: amount(d[k]) for k in ("limit", "my_limit") if d.get(k) is not None})
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        if NOW["month"] != month():
            NOW.update(month=month(), mine=0.0, others=0.0, asked=0.0)


def _save():
    path = _file()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"month": NOW["month"], "spent": round(NOW["mine"], 6), "limit": NOW["limit"], "my_limit": NOW["my_limit"]}, f)
        os.replace(path + ".tmp", path)
    except OSError as e:
        print(f"[money] could not be written down: {e}", flush=True)


def _family():
    return bool(((CFG["cfg"] or {}).get("server") or {}).get("door_secret"))


def sync(force=False):
    """In a family: tell the sign-in on this machine what this copy has spent this month (the whole, not the difference: told twice is not counted twice), and hear the limits and what the others spent."""
    cfg = CFG["cfg"] or {}
    _load()
    if not _family():
        NOW.update(limit=amount((cfg.get("money") or {}).get("month")), my_limit=None, others=0.0)
        return True
    with LOCK:
        if not force and time.time() - NOW["asked"] < FRESH:
            return True
        NOW["asked"] = time.time()
        body = {"month": NOW["month"], "spent": round(NOW["mine"], 6)}
    srv = cfg.get("server") or {}
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{int(srv.get('front_port') or 4700)}/frontdoor/money", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "X-Jarvis-Door": str(srv.get("door_secret") or "")})
        with languard.open_lan(req, 5, reason="money: what the household has spent on paid brains") as r:
            d = json.loads(r.read(2000) or b"{}")
        with LOCK:
            was = (NOW["limit"], NOW["my_limit"], NOW["mine"])
            NOW.update(limit=amount(d.get("limit")), my_limit=amount(d.get("my_limit")), others=max(0.0, float(d.get("others") or 0)))
            if body["month"] == NOW["month"]:             # the sign-in remembers more when this copy's own note was lost
                NOW["mine"] = max(NOW["mine"], float(d.get("mine") or 0))
            if was != (NOW["limit"], NOW["my_limit"], NOW["mine"]):
                _save()
        return True
    except Exception:  # noqa: BLE001 - the last known limits count on, and it is asked again soon
        NOW["asked"] = min(NOW["asked"], time.time() - FRESH + 5)
        return False


def add(b, usage, speed=None):
    """After an answer of a paid brain. -> what it cost"""
    c = cost(b, usage, speed)
    if c > 0 and CFG["cfg"] is not None:
        with LOCK:
            _load()
            NOW["mine"] += c
            _save()
        if _family():
            NOW["asked"] = min(NOW["asked"], time.time() - FRESH + 5)        # the others hear of it soon, not after each answer
    return c


def over():
    """"" while a paid brain may be asked, else why not, said to sir"""
    if CFG["cfg"] is None:
        return ""
    sync()
    spent = NOW["mine"] + NOW["others"]
    if NOW["my_limit"] is not None and NOW["mine"] >= NOW["my_limit"]:
        return f"Your limit for paid brains this month is used up, sir: ${NOW['my_limit']:.2f}"
    if NOW["limit"] is not None and spent >= NOW["limit"]:
        return f"This month's limit for paid brains is used up, sir: ${NOW['limit']:.2f}"
    return ""


def report():
    sync(force=True)
    return {"month": NOW["month"], "mine": round(NOW["mine"], 2), "household": round(NOW["mine"] + NOW["others"], 2), "limit": NOW["limit"], "my_limit": NOW["my_limit"]}


def boot(cfg):
    CFG["cfg"] = cfg
    NOW["read"] = False
    threading.Thread(target=sync, daemon=True, name="money").start()
