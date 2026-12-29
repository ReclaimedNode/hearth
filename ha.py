#!/usr/bin/env python3
"""Home Assistant tools: find, read and control anything in the house. Standard library only.

config.json:
  "home_assistant": {"url": "http://192.168.1.30:8123", "token": "PUT-YOUR-HA-TOKEN-HERE"}
The token is a Long-Lived Access Token: HA -> your profile (bottom left) -> Security -> Long-lived access tokens ->
Create token. Paste it into config.json yourself; it never goes to the browser.

Locks, garage doors and other covers, and alarm panels always ask sir first (the "secure" risk in tools.py).

To-do lists (1.16.0): Home Assistant's todo.* lists (the Shopping List, a To-do list, anything an integration brings
in) are one of the places a person's lists can live; the tools are in lists_link.py (todo_show, todo_add, todo_done),
which calls todo_lists / todo_resolve / todo_items here. Which list a bare "my to-do list" means in Home Assistant:
"home_assistant": {"todo_default": "To-do"} if set, else the only list, else the one list named like a to-do list.
HA is on the LAN, so every call goes through the LAN guard.
"""
import json
import re
import time
import urllib.error
import urllib.request

import languard
import tools

PLACEHOLDER = "PUT-YOUR-HA-TOKEN-HERE"
SECURE_DOMAINS = {"lock", "cover", "alarm_control_panel", "garage_door"}
tools.CONFIRM_RISKS.add("secure")
_CACHE = {"t": 0, "states": []}


def _cfg(cfg):
    h = cfg.get("home_assistant") or {}
    return (h.get("url") or "").rstrip("/"), str(h.get("token") or "")


class Slow(tools.ToolError):
    """No answer in time. An order may still have been carried out: look before saying that it was not."""


def ready(cfg):
    url, tok = _cfg(cfg)
    return bool(url and tok and tok != PLACEHOLDER)


def _api(cfg, method, path, body=None, timeout=10):
    url, tok = _cfg(cfg)
    req = urllib.request.Request(url + "/api" + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        with languard.open_lan(req, timeout, reason=f"home assistant: {method} {path.split('?')[0]}") as r:
            raw = r.read()
            return json.loads(raw or b"null")
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise tools.ToolError("Home Assistant refused the token (401): check home_assistant.token in config.json")
        raise tools.ToolError(f"Home Assistant said HTTP {e.code}: {e.read()[:200].decode('utf-8', 'replace')}")
    except languard.NotLocal as e:
        raise tools.ToolError(f"Home Assistant must be on the LAN: {e}")
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError):
            raise Slow("Home Assistant took too long to answer") from None
        raise tools.ToolError(f"cannot reach Home Assistant at {url}: {e.reason}")
    except TimeoutError:                                  # it heard the order; many lamps at once can take a while (2.1.4)
        raise Slow("Home Assistant took too long to answer") from None


def states(cfg, fresh=False):
    if fresh or time.time() - _CACHE["t"] > 10:
        _CACHE["states"] = _api(cfg, "GET", "/states") or []
        _CACHE["t"] = time.time()
    return _CACHE["states"]


_PLURAL = {"lights": "light", "lamps": "lamp", "fans": "fan", "switches": "switch", "plugs": "plug", "speakers": "speaker"}
# things that can be read but never switched: a "turn on" must never land on these
READ_ONLY = {"sensor", "binary_sensor", "assist_satellite", "device_tracker", "event", "update", "person", "zone", "sun",
             "weather", "calendar", "image", "camera", "conversation", "stt", "tts", "wake_word", "todo", "notify", "tag"}


def _words(s):
    return [_PLURAL.get(w, w) for w in re.findall(r"[a-z0-9]+", str(s).lower()) if w not in ("the", "a", "an", "my", "in", "of", "please")]


def _name(s):
    return (s.get("attributes") or {}).get("friendly_name") or s["entity_id"]


# words that say what KIND of thing is wanted, not its name: "entryway lights" names the entryway, and asks for a light
KIND = {"light": "light", "lamp": "light", "bulb": "light", "switch": "switch", "plug": "switch", "lock": "lock"}


def _joined(seq):
    """Two or three neighbouring words run together: ["entry", "way"] -> {"entryway": (0, 1)}."""
    out = {}
    for n in (2, 3):
        for i in range(len(seq) - n + 1):
            out.setdefault("".join(seq[i:i + n]), tuple(range(i, i + n)))
    return out


def _hits(qw, seqs, dom):
    """Which query words this entity answers. A word counts when it is in the entity's name or id, when it is a kind
    word for the entity's own domain ("lights" for a light.*), or when it only differs by a space: "entryway" finds
    "Entry Way" and "entry way" finds "Entryway"."""
    nw = {w for seq in seqs for w in seq}
    got = {i for i, w in enumerate(qw) if w in nw or KIND.get(w) == dom}
    for seq in seqs:
        got |= {i for i, w in enumerate(qw) if w in _joined(seq)}
    for word, idx in _joined(qw).items():
        if word in nw:
            got |= set(idx)
    return got


def find(cfg, query, domain=None, limit=15, controllable=False):
    q = str(query or "").strip().lower()
    qw = list(dict.fromkeys(_words(q)))
    named = [i for i, w in enumerate(qw) if w not in KIND]       # the words that name the thing or the room
    out = []
    for s in states(cfg):
        eid = s["entity_id"]; dom = eid.split(".", 1)[0]
        if domain and dom != domain:
            continue
        if controllable and dom in READ_ONLY:
            continue
        if q == eid:
            return [s]
        name = _name(s).lower()
        if not qw:
            score = 1
        else:
            got = _hits(qw, [_words(name), _words(eid.split(".", 1)[1])], dom)
            # "entryway lights" must never land on "Bedroom Light" because both say "light": when the query names
            # something, at least one of those naming words has to be found (2026-11-19, sir's entry way)
            if named and not got & set(named):
                continue
            score = len(got) / len(qw) + (0.6 if q in name else 0)
            # "kitchen lights" should prefer light.* entities
            if ("light" in q or "lights" in q) and dom == "light":
                score += 0.4
            if ("lock" in q) and dom == "lock":
                score += 0.4
            if ("garage" in q or "door" in q) and dom == "cover":
                score += 0.3
            if controllable and dom in ("light", "switch", "fan", "media_player", "climate", "cover", "lock", "vacuum", "humidifier"):
                score += 0.2       # the device itself beats a button or helper that happens to share its name
        if score >= 0.5:
            out.append((score, s))
    out.sort(key=lambda x: (-x[0], x[1]["entity_id"]))
    return [s for _, s in out[:limit]]


def brief(s):
    a = s.get("attributes") or {}
    d = {"entity_id": s["entity_id"], "name": _name(s), "state": s.get("state")}
    for k in ("brightness", "current_temperature", "temperature", "unit_of_measurement", "current_position", "media_title", "volume_level", "battery_level", "hvac_action"):
        if k in a and a[k] is not None:           # an "off" light reports brightness: null
            d[k] = a[k] if k != "brightness" or not isinstance(a[k], (int, float)) else round(a[k] / 2.55)
    return d


def resolve(cfg, entity, domain=None):
    m = find(cfg, entity, domain=domain, limit=5, controllable=True)
    if not m:
        raise tools.ToolError(f"I can find nothing in Home Assistant called “{entity}”")
    return m[0], m[1:4]


ACTIONS = {
    "turn_on": "turn_on", "on": "turn_on", "turn_off": "turn_off", "off": "turn_off", "toggle": "toggle",
    "open": "open_cover", "close": "close_cover", "stop": "stop_cover", "lock": "lock", "unlock": "unlock",
    "play": "media_play", "pause": "media_pause", "next": "media_next_track", "previous": "media_previous_track",
    "press": "press", "arm_home": "alarm_arm_home", "arm_away": "alarm_arm_away", "disarm": "alarm_disarm",
}


def _service_for(dom, action):
    act = ACTIONS.get(str(action).lower().replace(" ", "_"), str(action))
    if dom in ("scene", "script") and act in ("turn_on", "toggle"):
        return dom, "turn_on"
    if dom == "button":
        return "button", "press"
    if dom == "cover" and act in ("turn_on", "turn_off"):
        return "cover", "open_cover" if act == "turn_on" else "close_cover"
    return dom, act


# "all of the lights", "every lamp in the house": nothing but the kind of thing and words for everything (2.1.4)
EVERY = {"all", "every", "everything", "each", "whole", "entire", "house", "home", "our", "inside", "and", "everywhere"}


def every_light(entity):
    w = _words(entity)
    return bool({"all", "every", "each", "whole", "entire", "everywhere", "everything"} & set(w) or sorted(w) in (["house", "light"], ["house", "lamp"])) and \
        any(KIND.get(x) == "light" for x in w) and all(x in EVERY or KIND.get(x) == "light" for x in w)


def all_lights(cfg, a, service):
    """One order for every light.* at once, instead of one after the other."""
    data = {"entity_id": "all"}
    if service == "turn_on":
        if a.get("brightness_pct") is not None:
            data["brightness_pct"] = max(0, min(100, int(a["brightness_pct"])))
        if a.get("color"):
            data["color_name"] = str(a["color"]).lower()
    slow = False
    try:
        _api(cfg, "POST", f"/services/light/{service}", data, timeout=30)
    except Slow:
        slow = True
    want, seen = "on" if service == "turn_on" else "off", []
    for _ in range(4):
        time.sleep(0.6)
        seen = [s for s in states(cfg, fresh=True) if s["entity_id"].startswith("light.") and s.get("state") in ("on", "off")]
        if all(s["state"] == want for s in seen):
            break
    left = [_name(s) for s in seen if s["state"] != want]
    out = {"ok": True, "did": f"light.{service}", "entity": f"all {len(seen)} lights", f"now_{want}": len(seen) - len(left)}
    if left:
        out[f"not_{want}_yet"] = left[:12]
    if slow:
        out["note"] = "Home Assistant was slow to answer; the states above were read afterwards"
    # lamps on a plug or a wall switch are "switch" to Home Assistant, and "all lights" leaves switches alone
    others = [_name(s) for s in _CACHE["states"] if s["entity_id"].startswith("switch.") and s.get("state") in ("on", "off") and s["state"] != want
              and any(KIND.get(w) == "light" for w in _words(_name(s)))]
    if others:
        out[f"switches_named_like_lights_not_{want}"] = others[:12]
    return out


def control(cfg, person, a, secure_ok=False):
    act = ACTIONS.get(str(a.get("action") or "").lower().replace(" ", "_"))
    if act in ("turn_on", "turn_off") and every_light(a.get("entity")):
        return all_lights(cfg, a, act)
    s, others = resolve(cfg, a.get("entity"))
    eid = s["entity_id"]; dom = eid.split(".", 1)[0]
    if dom in SECURE_DOMAINS and not secure_ok:
        raise tools.ToolError(f"{_name(s)} is a {dom}: use ha_secure_control for locks, garage doors, covers and alarms")
    domain, service = _service_for(dom, a.get("action") or "toggle")
    data = {"entity_id": eid}
    if a.get("brightness_pct") is not None and dom == "light":
        data["brightness_pct"] = max(0, min(100, int(a["brightness_pct"]))); service = "turn_on"
    if a.get("color") and dom == "light":
        data["color_name"] = str(a["color"]).lower(); service = "turn_on"
    if a.get("temperature") is not None and dom == "climate":
        domain, service = "climate", "set_temperature"; data["temperature"] = float(a["temperature"])
    if a.get("volume_pct") is not None and dom == "media_player":
        domain, service = "media_player", "volume_set"; data["volume_level"] = max(0, min(100, int(a["volume_pct"]))) / 100
    if a.get("position") is not None and dom == "cover":
        domain, service = "cover", "set_cover_position"; data["position"] = max(0, min(100, int(a["position"])))
    slow = None
    try:
        _api(cfg, "POST", f"/services/{domain}/{service}", data)
    except Slow:
        slow = "Home Assistant was slow to answer; the state above was read afterwards"
    time.sleep(0.6)
    after = next((x for x in states(cfg, fresh=True) if x["entity_id"] == eid), s)
    return {"ok": True, "did": f"{domain}.{service}", "entity": brief(after),
            "also_matched": [_name(o) for o in others] or None, **({"note": slow} if slow else {})}


register = tools.register
register("ha_find", "Find devices, rooms and sensors in Home Assistant by name (lights, switches, thermostats, locks, "
         "sensors, media players, scenes). Use it to answer 'is the garage open', 'what's the temperature in the basement'.",
         {"query": {"type": "string", "description": "words to look for, e.g. 'kitchen lights', 'basement temperature', 'garage'", "required": True},
          "domain": {"type": "string", "description": "optional HA domain: light, switch, sensor, binary_sensor, climate, lock, cover, media_player, scene, script"}},
         "read", lambda cfg, p, a: {"ok": True, "matches": [brief(s) for s in find(cfg, a.get("query"), a.get("domain"))]}, ready, "home")
register("ha_control", "Turn on/off/toggle lights, switches, fans and media; set light brightness or colour, thermostat temperature, "
         "speaker volume; run a scene or script; press a button. NOT for locks, garage doors, covers or alarms.",
         {"entity": {"type": "string", "description": "the device by name or entity_id, e.g. 'kitchen lights'; 'all lights' for every light in the house, in one call", "required": True},
          "action": {"type": "string", "description": "turn_on, turn_off, toggle, play, pause, next, press", "required": True},
          "brightness_pct": {"type": "integer", "description": "lights: 0-100"}, "color": {"type": "string", "description": "lights: a colour name"},
          "temperature": {"type": "number", "description": "climate: the target temperature"}, "volume_pct": {"type": "integer", "description": "media: 0-100"}},
         "act", lambda cfg, p, a: control(cfg, p, a), ready, "home")
register("ha_secure_control", "Locks, garage doors and other covers, and alarm panels: lock/unlock, open/close, arm/disarm. "
         "Always asks sir to confirm first.",
         {"entity": {"type": "string", "description": "the lock, door, cover or alarm by name", "required": True},
          "action": {"type": "string", "description": "lock, unlock, open, close, stop, arm_home, arm_away, disarm", "required": True},
          "position": {"type": "integer", "description": "covers: 0-100"}},
         "secure", lambda cfg, p, a: control(cfg, p, a, secure_ok=True), ready, "home",
         summary=lambda a: f"{a.get('action')} the {a.get('entity')}")


# ---------------------------------------------------------------------------------------------- to-do lists (1.16.0)
_GENERIC = re.compile(r"\b(?:to[- ]?dos?|tasks?)\b", re.I)


def todo_lists(cfg):
    return sorted((s for s in states(cfg) if s["entity_id"].startswith("todo.")), key=lambda s: _name(s).lower())


def _list_words(s):
    return [w for w in _words(s) if w not in ("list", "lists", "our", "family", "household")]


def todo_resolve(cfg, name=None):
    """The list sir means. Named: the best match by name. Not named: the configured default, the only list, or the one
    list that is called a to-do list. Otherwise he is asked which, with the names."""
    lists = todo_lists(cfg)
    if not lists:
        raise tools.ToolError("Home Assistant has no to-do lists yet (Settings, Devices & services, add 'Local to-do' or the Shopping List)")
    names = ", ".join(_name(s) for s in lists)
    want = str(name or "").strip()
    generic = not want or not _list_words(_GENERIC.sub(" ", want))       # "", "my to-do list", "tasks"
    if generic:
        dflt = str((cfg.get("home_assistant") or {}).get("todo_default") or "").strip().lower()
        if dflt:
            for s in lists:
                if dflt in (s["entity_id"], _name(s).lower()):
                    return s
        if len(lists) == 1:
            return lists[0]
        like = [s for s in lists if _GENERIC.search(_name(s)) or _GENERIC.search(s["entity_id"].split(".", 1)[1].replace("_", " "))]
        if len(like) == 1:
            return like[0]
        raise tools.ToolError(f"which list? Home Assistant has: {names}")
    for s in lists:
        if want.lower() in (s["entity_id"], _name(s).lower()):
            return s
    qw = set(_list_words(want))
    scored = []
    for s in lists:
        nw = set(_list_words(_name(s))) | set(_list_words(s["entity_id"].split(".", 1)[1]))
        hit = len(qw & nw) + sum(1 for w in qw - nw if any(w in n or n in w for n in nw if len(n) > 3 and len(w) > 3)) * 0.5
        if hit:
            scored.append((hit / max(1, len(qw)), s))
    scored.sort(key=lambda x: -x[0])
    if scored and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][1]
    raise tools.ToolError(f"I can find no list called “{want}”. Home Assistant has: {names}")


def todo_items(cfg, eid, status="needs_action"):
    r = _api(cfg, "POST", "/services/todo/get_items?return_response", {"entity_id": eid, "status": [status]})
    box = ((r or {}).get("service_response") or {}).get(eid) or {}
    return [i for i in box.get("items") or [] if isinstance(i, dict) and i.get("summary")]


def _context(cfg, person, question):
    """1.16.0: when this Jarvis has NO way into Home Assistant, the house tools are not offered and the brain used to be
    told nothing, so it guessed ("your list is empty", "done"). For a question that touches the house it now gets one
    note saying so, and what to tell the person. Nothing is added when Home Assistant is connected, or for any other
    question, so the usual prompt is unchanged."""
    if "home" not in tools.wanted_groups(question):
        return ""
    owner = cfg.get("owner") or {}
    name = str(owner.get("name") or person or "this person")
    needs = "If, and only if, this request needs the house (lights, switches, scenes, sensors, locks, doors, the thermostat)"
    never = "Do not guess what is in the house, do not offer to do it another way, and never say it was done."
    if not ready(cfg):
        if cfg.get("family") and not owner.get("first"):
            return (f"HOUSE: Home Assistant is not switched on for {name}'s Jarvis. {needs}, say in one sentence that Home "
                    f"Assistant isn't switched on for {name}'s Jarvis yet, and that a master of the family can switch it on "
                    f"on the Settings page (Home Assistant: switch on). {never}")
        return (f"HOUSE: Home Assistant is not connected to this Jarvis. {needs}, say in one sentence that Home Assistant "
                f"isn't connected yet, and that the Tools panel shows how to set it up. {never}")
    t = tools.TOOLS.get("ha_find")
    if t and tools.limited(cfg, t):
        return (f"HOUSE: the house controls are not switched on for {name}. {needs}, say in one sentence that a grown-up "
                f"can allow \"Lights and switches in the house\" for {name} on the Settings page. {never}")
    return ""


tools.HOOKS["context"].append(_context)
