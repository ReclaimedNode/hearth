#!/usr/bin/env python3
"""WHO IS ON THE PHONE? Written for this project.

When Jarvis rings his own person, somebody else may pick up. So an order given on such a call is only carried out when the person's phone code was keyed in, or said,
during it. Without it the order waits for a yes in the app (call_report.py). It is the code that is asked for when somebody rings Jarvis:

  in a family       each person's own six digits (the Settings page). Only the sign-in knows them, as a hash, so it is asked: POST /frontdoor/phone/check
  without a family  telephony.pin in config.json, at least four digits

Only the household's own line hears keys (phone_link.py). A code is never written down: not in a transcript, not in a log, and the brain doesn't see it.
"""
import json
import re
import secrets
import threading
import time
import urllib.request

import languard

TRIES, PAUSE = 6, 900                                 # wrong ones in a quarter of an hour, whatever the number of calls
LOCK, WRONG = threading.Lock(), []


def _pin(cfg):
    pin = str((cfg.get("telephony") or {}).get("pin") or "").strip()
    return pin if re.fullmatch(r"\d{4,12}", pin) else ""


def _door(cfg, body):
    """Ask the sign-in on this machine. -> its answer; {} when it can't be reached."""
    srv = cfg.get("server") or {}
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{int(srv.get('front_port') or 4700)}/frontdoor/phone/check", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "X-Jarvis-Door": str(srv.get("door_secret") or "")})
        with languard.open_lan(req, 10, reason="phone: is this the person's code?") as r:
            d = json.loads(r.read(2000) or b"{}")
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001 - not asked is not proved
        return {}


def digits(cfg):
    """How many digits the code of this Jarvis's person has; 0: there is none, or it can't be checked just now."""
    if (cfg.get("server") or {}).get("door_secret"):
        n = _door(cfg, {}).get("digits")
        return n if isinstance(n, int) and 4 <= n <= 12 else 0
    return len(_pin(cfg))


def hide(cfg, text):
    """Words from a call on their way to a screen: a phone code somebody said in the middle of them is not in there."""
    text = str(text or "")
    family = (cfg.get("server") or {}).get("door_secret")
    code = r"\d(?:[ .,-]?\d){5}" if family else r"[ .,-]?".join(_pin(cfg))         # a person's own is only known as a hash: any six digits that stand alone
    return re.sub(rf"(?<![\d+])(?<!\d[ .,-]){code}(?![ .,-]?\d)", "…", text) if code else text


def check(cfg, code):
    """-> "ok", "no" or "locked" """
    code = re.sub(r"\D", "", str(code or ""))[:12]
    if (cfg.get("server") or {}).get("door_secret"):
        r = _door(cfg, {"code": code}).get("result")
        return r if r in ("ok", "no", "locked") else "locked"
    pin, now = _pin(cfg), time.time()
    with LOCK:
        WRONG[:] = [t for t in WRONG if now - t < PAUSE]
        if not pin or len(WRONG) >= TRIES:
            return "locked"
        if secrets.compare_digest(code.encode(), pin.encode()):
            WRONG.clear()
            return "ok"
        WRONG.append(now)
        return "no"
