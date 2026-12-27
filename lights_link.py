#!/usr/bin/env python3
"""ROOM LIGHTS: lamps that glow while Jarvis talks, and turn warm and low in focus mode (2.0.0).

Any light in Home Assistant will do; nothing glows until somebody asks: "glow the office lamp when you talk", "stop glowing the
lights". A lamp with colour takes the colour that person gave the orb; one that only dims gets a little brighter; one that only
switches is refused, because it would click on and off all evening.

Every lamp goes back to exactly what it was. What it was is written to data/room-lights.json before anything is touched, so a
restart in the middle of a sentence cannot leave the room lit up, and a lamp somebody switches off meanwhile stays off.

    {"lights": ["light.office"], "before": {"light.office": {...}}}

POST /room_lights {"event": "speak_start" | "speak_end"}  the page, when the voice starts and stops
"""
import sys
import threading
import time

import ha
import tools

FILE = "room-lights.json"
STATE = {"cfg": None, "talking": 0.0, "focus": False, "shown": None, "worker": None}
LOCK, WAKE = threading.Lock(), threading.Event()
LINGER = 1.5                        # between two sentences the lamps stay as they are
LONGEST = 180                       # a page that closed while he was talking never says he stopped
ORB = {"cyan": "#3fe0ff", "violet": "#c39bff", "emerald": "#4ff0b0", "amber": "#ffc04d", "rose": "#ff8fb4", "silver": "#e6eef5"}      # viewer/v8/orb.js
COLOUR = {"hs", "xy", "rgb", "rgbw", "rgbww"}
KEPT = {"color_temp": "color_temp_kelvin", "hs": "hs_color", "xy": "xy_color", "rgb": "rgb_color", "rgbw": "rgbw_color", "rgbww": "rgbww_color"}


def _file():
    d = tools.load_json(FILE, {})
    return d if isinstance(d, dict) else {}


def lamps():
    return [x for x in _file().get("lights") or [] if str(x).startswith("light.")]


def _modes(state):
    return set((state.get("attributes") or {}).get("supported_color_modes") or [])


def _orb_colour(person=None):
    everyone = tools.load_json("orb.json", {}) or {}
    c = str((everyone.get(person) or next(iter(everyone.values()), None) or {}).get("color") or "cyan")
    c = c if len(c) == 7 and c.startswith("#") else ORB.get(c, ORB["cyan"])
    return [int(c[i:i + 2], 16) for i in (1, 3, 5)]


# ---------------------------------------------------------------- one lamp
def _set(cfg, lamp, on=True, **data):
    try:
        ha._api(cfg, "POST", f"/services/light/turn_{'on' if on else 'off'}", dict(data, entity_id=lamp), timeout=5)
    except tools.ToolError as e:
        sys.stderr.write(f"[lights] {lamp}: {str(e)[:120]}\n")


def _was(state):
    """Enough to put a lamp back."""
    a = state.get("attributes") or {}
    if state.get("state") != "on":
        return {"on": False}
    kept = {"on": True}
    if a.get("brightness") is not None:
        kept["brightness"] = a["brightness"]
    key = KEPT.get(a.get("color_mode"))
    if key and a.get(key) is not None:
        kept[key] = a[key]
    return kept


def _put_back(cfg, before):
    now = {s["entity_id"]: s.get("state") for s in ha.states(cfg, fresh=True)}
    for lamp, was in before.items():
        if now.get(lamp) != "on":                            # switched off by somebody in the meantime, or out of reach
            continue
        data = {k: v for k, v in was.items() if k != "on"}
        _set(cfg, lamp, was["on"], transition=0.6, **data)


def _show(cfg, look):
    for s in ha.states(cfg, fresh=True):
        lamp, modes = s["entity_id"], _modes(s)
        was = (_file().get("before") or {}).get(lamp)
        if was is None:
            continue
        level = was.get("brightness") or 0
        if look == "focus":
            data = {"brightness": 70}
            if "color_temp" in modes:
                data["color_temp_kelvin"] = 2400
            elif modes & COLOUR:
                data["rgb_color"] = [255, 160, 80]
        else:
            data = {"brightness": min(255, max(90, level + 50))}
            if modes & COLOUR:
                data["rgb_color"] = _orb_colour(STATE.get("person"))
        _set(cfg, lamp, transition=0.3 if look == "talk" else 1, **data)


# ---------------------------------------------------------------- one worker, so nothing overtakes anything
def _wanted(now=None):
    now = now or time.time()
    if STATE["talking"] > now:
        return "talk"
    return "focus" if STATE["focus"] else None


def _turn(cfg):
    """Bring the lamps to what is wanted now. The only place that touches them."""
    want = _wanted()
    if want == STATE["shown"]:
        return
    d = _file()
    if want and not d.get("before"):
        mine = set(lamps())
        before = {s["entity_id"]: _was(s) for s in ha.states(cfg, fresh=True)
                  if s["entity_id"] in mine and s.get("state") in ("on", "off") and _modes(s) - {"onoff"}}
        if not before:
            STATE["shown"] = want
            return
        tools.save_json(FILE, dict(d, before=before), private=True)
    if want:
        _show(cfg, want)
    elif d.get("before"):
        _put_back(cfg, d["before"])
        d = _file()
        d.pop("before", None)
        tools.save_json(FILE, d, private=True)
    STATE["shown"] = want


def _work():
    while True:
        left = STATE["talking"] - time.time()
        WAKE.wait(left + 0.05 if left > 0 else 30 if _wanted() != STATE["shown"] else 3600)     # 30: Home Assistant was away, try again
        WAKE.clear()
        cfg = STATE["cfg"]
        try:
            if cfg and ha.ready(cfg):
                _turn(cfg)
        except Exception as e:  # noqa: BLE001 - lamps are never a reason for anything else to stop
            sys.stderr.write(f"[lights] {str(e)[:160]}\n")


def _nudge():
    with LOCK:
        if STATE["worker"] is None:
            STATE["worker"] = threading.Thread(target=_work, daemon=True, name="room-lights")
            STATE["worker"].start()
    WAKE.set()


def talking(on, person=None):
    if not lamps():
        return
    STATE["person"] = person or STATE.get("person")
    STATE["talking"] = time.time() + (LONGEST if on else LINGER)
    _nudge()


def focus(on):
    STATE["focus"] = bool(on)
    if lamps():
        _nudge()


# ---------------------------------------------------------------- by asking
def _choose(cfg, person, a):
    if a.get("off"):
        STATE.update(talking=0.0, focus=False)
        try:
            if _file().get("before"):
                _put_back(cfg, _file()["before"])
        finally:
            tools.save_json(FILE, {}, private=True)
        STATE["shown"] = None
        return {"ok": True, "say": "Very well, sir. The lights are left alone."}
    picked, names = [], []
    for name in str(a.get("lights") or "").replace(" and ", ",").split(","):
        if not name.strip():
            continue
        s, _ = ha.resolve(cfg, name.strip(), domain="light")
        if not _modes(s) - {"onoff"}:
            raise tools.ToolError(f"{ha._name(s)} can only be switched on and off, so it can't glow")
        picked.append(s["entity_id"])
        names.append(ha._name(s))
    if not picked:
        raise tools.ToolError("which light?")
    tools.save_json(FILE, dict(_file(), lights=picked), private=True)
    return {"ok": True, "lights": names, "say": f"{' and '.join(names)} will glow while I talk, sir."}


tools.register("glow_lights", "Choose which Home Assistant lights glow while Jarvis talks (and go warm and low in focus mode), or stop it. For "
               "\"glow the office lamp when you talk\", \"stop glowing the lights\". Not for switching lights on or off.",
               {"lights": {"type": "string", "description": "the lights by name, with commas between them"},
                "off": {"type": "boolean", "description": "true: no lights glow any more"}}, "act", _choose, ha.ready, "home")


def boot(cfg):
    STATE["cfg"] = cfg
    if _file().get("before"):                                # stopped in the middle of a sentence: put the room back
        STATE["shown"] = "talk"
        _nudge()


def status(cfg):
    return {"loaded": True, "lights": len(lamps())}


def handle(handler, method, path, payload):
    if method != "POST" or path.split("?")[0] != "/room_lights":
        return False
    p = payload or {}
    if p.get("event") in ("speak_start", "speak_end"):
        talking(p["event"] == "speak_start", p.get("person"))
    handler._json({"ok": True})
    return True
