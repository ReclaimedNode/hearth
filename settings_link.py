#!/usr/bin/env python3
"""SETTINGS (2.1.0): the page at /settings on a hub without a family. Standard library only.

There is one Settings page. In a family the sign-in serves it (frontdoor.py: people, devices, children's limits, brains, and what is below, for
masters). A hub without a family has no sign-in, so this serves the same page with only what belongs to the hub itself: its health, the
assistant's name, the notifications key, where it thinks (the model server), the connections (hub_settings.py) and the nightly backup.

    GET  /settings                          the page (/family leads there too)
    GET  /frontdoor/api/family              {"single": true, ...}: what the page's script asks first
    GET  /frontdoor/api/health, /frontdoor/api/brains        to look at, for anyone at home
    POST /frontdoor/api/unlock              {"code"} once, with {"passcode"} to choose it; later {"passcode"}   -> a cookie, 30 minutes from last use
    and only with that cookie:
    GET  /frontdoor/api/setup               the connections: addresses as they are, keys only as "set"
    POST /frontdoor/api/assistant  relay-key  setting  brain-models  brain  backup  lock

THE PASSCODE. Everything on such a hub is open to whoever is on the home network (server.guard_client, guard_origin), a visitor's phone too.
Looking is fine; changing where the hub thinks, or handing it a key, is not. So every change asks for a passcode. It is chosen on the page with
a one-time code that the installer prints; lost it: sudo ./deploy/setup.sh passcode prints a new code. Kept as a scrypt hash in
data/settings-lock.json. Five wrong tries from one device: 15 minutes' pause.

In a family none of this answers, except GET /api/hub/setup, which the sign-in asks the first person's Jarvis for on a master's behalf.
"""
import hashlib
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
import urllib.parse

import brainshelf
import health_link
import hub_home
import hub_names
import hub_settings
import name_link
import pushrelay

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.environ.get("JARVIS_CONFIG") or hub_home.kept("config.json")
LOCKFILE = hub_home.kept("data", "settings-lock.json")
ASK = {"request": hub_home.kept("change", "request.json"), "status": hub_names.FAMILY_STATE + "/status.json"}      # root's helper, for the backup only
LOCK = threading.Lock()
API = "/frontdoor/api/"
COOKIE = "hearth_settings"
IDLE, TRIES, PAUSE = 1800, 5, 900
OPEN, WRONG = {}, {}                                  # SHA-256 of a cookie -> last used; device -> [when it was wrong]
OPEN_ROUTES = {"GET": ("/settings", "/family", "/frontdoor/style.css", "/frontdoor/family.js", API + "family", API + "health", API + "brains"), "POST": (API + "unlock",)}
SHUT_ROUTES = {"GET": (API + "setup", API + "change"),
               "POST": tuple(API + r for r in ("assistant", "relay-key", "setting", "brain-models", "brain", "backup", "lock"))}


def single(cfg):
    """A hub without a family: nobody's sign-in is in front of it."""
    return not cfg.get("family") and not (cfg.get("server") or {}).get("door_secret") and not (cfg.get("owner") or {}).get("name")


def _file():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------------------------- the passcode
def lock_state():
    try:
        with open(LOCKFILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(d):
    os.makedirs(os.path.dirname(LOCKFILE), exist_ok=True)
    tmp = f"{LOCKFILE}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, LOCKFILE)


def new_code():
    """A one-time code, for whoever is at the server. The passcode there is (if any) works until the code is used."""
    import frontdoor
    code = frontdoor.setup_code()
    _keep(dict(lock_state(), code=frontdoor.hash_secret(code)))
    return code


def _mark(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _device(ip):
    """One home's IPv6 addresses are one device, as at the sign-in: otherwise a single one could use up everybody's tries."""
    import frontdoor
    return frontdoor.visitor(ip) if ip else "?"


def unlock(device, d):
    """-> (cookie or None, HTTP status, what to say)"""
    import frontdoor
    now = time.time()
    with LOCK:
        for k in [k for k, v in WRONG.items() if not any(now - t < PAUSE for t in v)]:
            WRONG.pop(k)
        mine = WRONG.setdefault(device, [])
        mine[:] = [t for t in mine if now - t < PAUSE]
        if len(mine) >= TRIES or sum(len(v) for v in WRONG.values()) >= 10 * TRIES:
            return None, 429, "Too many wrong tries. Wait 15 minutes."
        mine.append(now)                              # taken back when it is right, so many at once can't slip past
    have, code, new = lock_state(), str(d.get("code") or "").strip().lower(), str(d.get("passcode") or "")
    if len(code) > 100 or len(new) > 200:
        return None, 400, "That is too long."
    if code:
        if not have.get("code") or not frontdoor.check_secret(code, have["code"]):
            return None, 403, "That is not the code. A new one, at the server: sudo ./deploy/setup.sh passcode"
        if len(new) < 6:
            with LOCK:
                WRONG.pop(device, None)
            return None, 400, "A passcode is 6 characters or more."
        _keep({"passcode": frontdoor.hash_secret(new)})
        OPEN.clear()                                  # whoever was in with the old one is out
    elif not have.get("passcode") or not frontdoor.check_secret(new, have["passcode"]):
        return None, 403, "That is not the passcode."
    with LOCK:
        WRONG.pop(device, None)
        token = secrets.token_urlsafe(32)
        OPEN[_mark(token)] = now
    return token, 200, ""


UNLOCK_FIRST = "That needs the settings passcode, sir. Open the Settings page, type it there, and then tell me again."


def may_change(handler, cfg):
    """May whoever sends this request change who reaches Jarvis from outside? In a family the sign-in has settled it. Otherwise everybody at home can open
    the page, a guest too, so it takes the passcode: for pairing a phone with Telegram and for the number that Jarvis rings (audit 2)."""
    return not single(cfg) or is_open(handler)


def is_open(handler):
    if hub_home.IN_APP:                                # only the app gets this far (server.from_the_app), and the Mac is theirs
        return True
    now = time.time()
    for k in [k for k, t in list(OPEN.items()) if now - t > IDLE]:
        OPEN.pop(k, None)
    m = re.search(r"(?:^|;\s*)" + COOKIE + r"=([A-Za-z0-9_-]{20,64})(?:;|$)", handler.headers.get("Cookie") or "")
    k = _mark(m.group(1)) if m else ""
    if k and k not in OPEN:                            # the hub started again after a change: whoever was in stays in
        was = (lock_state().get("open") or {}).get(k)
        if isinstance(was, (int, float)) and 0 <= now - was < IDLE:
            OPEN[k] = was
    if k not in OPEN:
        return False
    OPEN[k] = now
    return True


# ---------------------------------------------------------------------------------------------- changing things
def set_name(cfg, typed):
    """In config.json, and in the running hub at once. -> the name now, or None when it isn't one."""
    import setup_app
    from setup_keys import save
    if not name_link.clean(typed):
        return None
    with LOCK:
        c = _file()
        changed, err = setup_app.set_name(c, typed)
        if err:
            return None
        if changed:
            save(CONFIG, c, "app")
        new = (c.get("app") or {}).get("name")
        app = cfg.setdefault("app", {})
        if new:
            app["name"] = new
        else:
            app.pop("name", None)
    return name_link.name(cfg)


def use_key(cfg, typed):
    """-> (it worked, what to say)"""
    import setup_app
    with LOCK:
        c = _file()
        ok, words, block = setup_app.use_key(CONFIG, c, typed)
        if ok:
            cfg.setdefault("app", {})["push_relay"] = dict(block)
    return ok, words


def under_systemd():
    return bool(os.environ.get("INVOCATION_ID")) or hub_home.IN_APP                # in Hearth for Mac the app starts it again


def restart():
    """The other settings are read when the hub starts, so it starts again: it stops the way systemd stops it, and systemd brings it back.
    -> will it. Started by hand, it has to be started again by hand."""
    if not under_systemd():
        return False
    _keep(dict(lock_state(), open=dict(OPEN)))
    threading.Timer(0.8, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
    return True


def people(cfg):
    return [str(p) for p in cfg.get("people") or [] if p][:12]


def change_state():
    """The nightly backup is root's to switch: is root's helper there, is something waiting, what did it say last."""
    last = None
    try:
        with open(ASK["status"], encoding="utf-8") as f:
            d = json.load(f)
        last = {k: d.get(k) for k in ("id", "action", "result", "stage", "error", "at")} if isinstance(d, dict) else None
    except (OSError, ValueError):
        pass
    folder = os.path.dirname(ASK["request"])
    working = bool(last and last.get("stage") and not last.get("result") and time.time() - float(last.get("at") or 0) < 1800)
    return {"on": last is not None and os.path.isdir(folder) and os.access(folder, os.W_OK), "pending": os.path.lexists(ASK["request"]) or working, "last": last}


def ask_backup(state):
    if state not in ("on", "off"):
        return 400, {"error": "Choose on or off."}
    s = change_state()
    if not s["on"]:
        return 409, {"error": f"At the server: sudo ./deploy/setup.sh backup --nightly {state}"}
    if s["pending"]:
        return 409, {"error": "Another change is still being made. Try again in a minute."}
    req = {"id": secrets.token_hex(6), "action": "backup", "by": "hub", "state": state}
    tmp = ASK["request"] + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(req, f)
    os.replace(tmp, ASK["request"])
    return 202, {"ok": True, "id": req["id"]}


# ---------------------------------------------------------------------------------------------- what the page shows
def nightly():
    try:
        with open(health_link.BACKUP_STATUS, encoding="utf-8") as f:
            return bool(json.load(f).get("nightly"))
    except (OSError, ValueError, AttributeError):
        return False


def info(cfg, opened):
    a, have = pushrelay.standing(cfg), lock_state()
    return {"single": True, "members": [], "master": True, "brain_keeper": True, "changes": None, "assistant": name_link.name(cfg),
            "lock": "open" if opened else "passcode" if have.get("passcode") else "code" if have.get("code") else "none",
            "relay": {"set": bool(pushrelay.settings(cfg)), "words": pushrelay.words(a)[1] if a else ""}}


def setup(cfg, names=None):
    try:
        cfg = _file()                                 # what is saved, which is what the hub runs with from its next start
    except (OSError, ValueError):
        pass
    b = (cfg.get("brains") or {}).get("network") or {}
    return {"items": hub_settings.view(cfg, names or people(cfg), single(cfg)), "backup": {"nightly": nightly()},
            "brain": {"url": b.get("base_url") if hub_settings.real(b.get("base_url")) else "", "model": b.get("model") or "", "key": hub_settings.real(b.get("api_key")) and b.get("api_key") != "none"}}


def brains(cfg):
    shelf = cfg.get("brains") or {}
    return {"enabled": True, "look": True, "people": [], "family_default": cfg.get("boot_brain"),
            "brains": [dict(brainshelf.public(b), name=n) for n, b in shelf.items() if isinstance(b, dict)]}


def _send(handler, body, ctype, code=200, extra=()):
    raw = body.encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", ctype + "; charset=utf-8")
    handler.send_header("Content-Length", str(len(raw)))
    for k, v in extra:
        handler.send_header(k, v)
    handler.end_headers()
    handler.wfile.write(raw)


def _sentence(s):
    return s[:1].upper() + s[1:] + ("" if s[-1:] in ".!?" else ".")


def _changed(handler, ok, words):
    if not ok:
        return handler.send_json(400, {"error": _sentence(words)})
    handler.send_json(200, {"ok": True, "say": _sentence(words), "restarts": restart()})


def handle(handler, method, path, payload):
    u = urllib.parse.urlsplit(path)
    route = u.path.rstrip("/")
    cfg, d = handler.server.cfg, payload if isinstance(payload, dict) else {}
    if route == "/api/hub/setup" and method == "GET" and not single(cfg):       # a family: the sign-in asks, for a master
        if not health_link.first_copy(cfg):
            return False
        names = [n[:24] for n in urllib.parse.parse_qs(u.query).get("who", [])][:12]
        handler.send_json(200, setup(cfg, names))
        return True
    shut = route in SHUT_ROUTES.get(method, ())
    if not (shut or route in OPEN_ROUTES.get(method, ())) or not single(cfg):
        return False
    opened = is_open(handler)
    if shut and not opened:
        handler.send_json(401, {"error": "Type the settings passcode first.", "locked": True})
        return True
    import frontdoor                                  # the page and its script are the family's own (one page to look after)
    n = name_link.name(cfg)
    if route == "/family":
        _send(handler, "", "text/html", 302, [("Location", "/settings")])
    elif route == "/settings":
        _send(handler, name_link.page(frontdoor.SETTINGS_HTML.format(whose="This hub"), n), "text/html")
    elif route == "/frontdoor/style.css":
        _send(handler, frontdoor.STYLE, "text/css")
    elif route == "/frontdoor/family.js":
        _send(handler, name_link.page(frontdoor.FAMILY_JS.replace("__CHOICES__", "[]"), n), "text/javascript")
    elif route == API + "family":
        handler.send_json(200, info(cfg, opened))
    elif route == API + "brains":
        handler.send_json(200, brains(cfg))
    elif route == API + "health":
        if "fresh=1" in u.query or not health_link.LAST["checks"]:
            health_link.look(cfg)
        handler.send_json(200, {"checks": health_link.LAST["checks"], "at": health_link.LAST["at"]})
    elif route == API + "unlock":
        token, code, words = unlock(_device(handler.real_client()[0]), d)
        if token:
            _send(handler, '{"ok": true}', "application/json", 200, [("Set-Cookie", f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict")])
        else:
            handler.send_json(code, {"error": words})
    elif route == API + "lock":
        OPEN.clear()
        _keep({k: v for k, v in lock_state().items() if k != "open"})
        handler.send_json(200, {"ok": True})
    elif route == API + "setup":
        handler.send_json(200, setup(cfg))
    elif route == API + "change":
        handler.send_json(200, change_state())
    elif route == API + "assistant":
        name = set_name(cfg, d.get("name"))
        handler.send_json(200 if name else 400, {"ok": True, "name": name} if name else
                          {"error": "A name is 1 to 24 letters, digits, spaces and . ' - (starting with a letter or digit)."})
    elif route == API + "relay-key":
        ok, words = use_key(cfg, d.get("key"))
        if ok:
            health_link.LAST["checks"] = []           # so the health above it is asked again
        handler.send_json(200 if ok else 400, {"ok": True, "say": words} if ok else {"error": _sentence(words)})
    elif route == API + "backup":
        handler.send_json(*ask_backup(d.get("state")))
    elif route == API + "brain-models":
        try:
            handler.send_json(200, {"models": hub_settings.brain_models(_file(), d.get("where"), d.get("url"), d.get("key"))})
        except hub_settings.No as e:
            handler.send_json(400, {"error": _sentence(str(e))})
    elif route == API + "brain":
        with LOCK:
            ok, words = hub_settings.save_brain(CONFIG, d.get("where"), d.get("url"), d.get("key"), d.get("model"), d.get("anyway") is True)
        _changed(handler, ok, words)
    else:
        with LOCK:
            ok, words, changed = hub_settings.apply(CONFIG, str(d.get("item") or ""), d.get("values"), d.get("anyway") is True, d.get("clear") is True, people(cfg), True)
        if ok and not changed:
            handler.send_json(200, {"ok": True, "say": _sentence(words)})
        else:
            _changed(handler, ok, words)
    return True


def main():
    """sudo ./deploy/setup.sh passcode (and the installer, with --if-none), as Jarvis's own user."""
    if not single(_file()):
        print("" if "--if-none" in sys.argv else "In a family the Settings page is behind the sign-in: there is no passcode.")
        return 0
    if "--if-none" in sys.argv:
        if not lock_state().get("passcode"):
            print(new_code())
        return 0
    print(f"One-time code for the Settings page:  {new_code()}\nOpen /settings, type it, and choose a passcode there. Until then the old passcode (if there is one) still works.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
