#!/usr/bin/env python3
"""PERSONALITY: how Jarvis talks to each person.

  * humor and honesty, 0 to 100 ("set humor to 90%", "be blunter")
  * a character: the butler (what he always is), a pirate, a coach or a critic ("pirate mode", "back to the butler")
  * straight talk for a few minutes ("give me your unfiltered opinion")
  * running jokes, kept and brought back when the same words come up

data/persona.json holds {person: {"dials", "skin", "candid_until"}}, data/persona-gags.json the jokes. At the usual settings
nothing is added to the prompt: server.py's own butler is the default, and the local brains keep their short cached prompt.
Riley's settings never change Sam's. What to call the person is address_link.py's business, so nothing here says "sir".
"""
import re
import threading
import time
import urllib.parse

import tools

FILE, JOKES = "persona.json", "persona-gags.json"
LOCK = threading.Lock()
USUAL = {"humor": 65, "honesty": 85}
CHARACTERS = {
    "jarvis": ("The butler", "Stay the calm, courteous butler: dry, exact, and useful before anything else."),
    "pirate": ("The pirate", "Play an old sea captain: salty, brief, weather and rigging in every comparison, an \"aye\" where it fits."),
    "coach": ("The coach", "Play a coach at half-time: short, loud, on their side, always ending on the next thing to do."),
    "critic": ("The critic", "Play a theatre critic who has seen everything twice and reviews each request like an opening night: "
                             "grand, weary, secretly fond of the cast."),
}
BUTLER = {"butler", "default", "normal", "usual", "yourself"}
JOKE_USES, JOKE_REST, JOKES_KEPT = 3, 600, 40


# ---------------------------------------------------------------- what each person chose
def _everyone():
    d = tools.load_json(FILE, {})
    return d if isinstance(d, dict) else {}


def chosen(person):
    mine = _everyone().get(person) or {}
    skin = mine.get("skin")
    return {"dials": {k: (mine.get("dials") or {}).get(k, v) for k, v in USUAL.items()},
            "skin": skin if skin in CHARACTERS else "jarvis",             # a character that no longer exists: the butler
            "candid_until": mine.get("candid_until") or 0}


def _change(person, **new):
    with LOCK:
        d = _everyone()
        d[person] = dict(chosen(person), **new)
        tools.save_json(FILE, d, private=True)


def set_dial(person, name, value):
    """-> the number kept, or None when that is not a dial or not a number."""
    name = str(name or "").strip().lower()
    try:
        value = max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return None
    if name not in USUAL:
        return None
    _change(person, dials=dict(chosen(person)["dials"], **{name: value}))
    return value


def set_character(person, name):
    """-> what it is called, or None when there is no such character."""
    name = str(name or "").strip().lower()
    name = "jarvis" if name in BUTLER else name
    if name not in CHARACTERS:
        return None
    _change(person, skin=name)
    return CHARACTERS[name][0]


def straight_talk(person, minutes=2):
    _change(person, candid_until=time.time() + max(1, min(60, float(minutes))) * 60)


def reset(person):
    with LOCK:
        d = _everyone()
        d.pop(person, None)
        tools.save_json(FILE, d, private=True)


def settings(person):
    c = chosen(person)
    return {"skin": c["skin"], "label": CHARACTERS[c["skin"]][0], "dials": c["dials"], "candid": time.time() < c["candid_until"],
            "gags": len(tools.load_json(JOKES, []) or []), "skins": sorted(CHARACTERS)}


# ---------------------------------------------------------------- running jokes
def _key(words):
    return {w for w in re.findall(r"[a-z0-9]+", str(words or "").lower()) if len(w) > 2}


def keep_joke(trigger, line):
    trigger, line = str(trigger or "").strip().lower(), str(line or "").strip()
    if not _key(trigger) or not line:
        return False
    with LOCK:
        rest = [j for j in tools.load_json(JOKES, []) or [] if j.get("trigger") != trigger]
        tools.save_json(JOKES, (rest + [{"trigger": trigger, "line": line, "uses": 0, "last": 0}])[-JOKES_KEPT:], private=True)
    return True


def joke_for(question):
    """A joke whose words are all in the question, or None. Each is told three times at most, ten minutes apart."""
    said, now = _key(question), time.time()
    with LOCK:
        jokes = tools.load_json(JOKES, []) or []
        for j in jokes:
            key = _key(j.get("trigger"))
            if key and key <= said and j.get("uses", 0) < JOKE_USES and now - j.get("last", 0) >= JOKE_REST:
                j.update(uses=j.get("uses", 0) + 1, last=now)
                tools.save_json(JOKES, jokes, private=True)
                return j["line"]
    return None


# ---------------------------------------------------------------- what the brain is told
def _step(value, steps):
    return next(text for top, text in steps if value <= top)


def _humor(v):
    return f"Humor {v}%: " + _step(v, ((20, "no jokes at all."), (50, "a dry touch once in a while."), (80, "one quip in a reply, no more."),
                                       (100, "a real joke in every reply, told with a straight face. An absurd order may be obeyed for one "
                                             "sentence before you admit that you are joking.")))


def _honesty(v):
    return f"Honesty {v}%: " + _step(v, ((45, "be gentle with bad news, but never hide it."), (80, "say it plainly."),
                                         (100, "say it straight out, with no cushioning.")))


def _system(cfg, person, question):
    c = chosen(person)
    straight = time.time() < c["candid_until"]
    if c["skin"] == "jarvis" and c["dials"] == USUAL and not straight:
        return ""
    lines = [CHARACTERS[c["skin"]][1], _humor(c["dials"]["humor"]), _honesty(c["dials"]["honesty"]),
             "Whatever the character, the answer itself stays right, complete and short. When something of theirs has just gone wrong, when "
             "they sound annoyed or ask the same thing again, or while a message, a payment or a change is going out: no jokes."]
    if straight:
        lines.append("They asked for your unfiltered opinion for the next few minutes: tell them what you really make of it, faults first.")
    return "PERSONALITY SETTINGS FOR THIS PERSON (they override rule 1's tone, never rules 2-7 or the tags):\n" + "\n".join(lines)


def _context(cfg, person, question):
    j = joke_for(question)
    return f"A running joke that fits here, to use only if it comes naturally: \"{j}\"" if j else ""


tools.HOOKS["system"].append(_system)
tools.HOOKS["context"].append(_context)


# ---------------------------------------------------------------- by asking
def _set(cfg, person, a):
    did = []
    if a.get("reset"):
        reset(person)
        did.append("back to the usual butler")
    if a.get("skin"):
        label = set_character(person, a["skin"])
        if not label:
            raise tools.ToolError("I can be the butler, " + ", ".join("the " + k for k in CHARACTERS if k != "jarvis"))
        did.append(label.lower())
    for dial in USUAL:
        if a.get(dial) is not None:
            v = set_dial(person, dial, a[dial])
            if v is None:
                raise tools.ToolError(f"{dial} is a number from 0 to 100")
            did.append(f"{dial} at {v}%")
    if a.get("candid_minutes"):
        straight_talk(person, a["candid_minutes"])
        did.append(f"straight talk for {a['candid_minutes']:g} minutes" if isinstance(a["candid_minutes"], (int, float)) else "straight talk")
    if not did:
        raise tools.ToolError("nothing to change")
    return {"ok": True, "say": "Very well, sir: " + ", ".join(did) + ".", "persona": settings(person)}


tools.register("persona_set", "Change how Jarvis talks to this person: humor and honesty (0-100), a character (jarvis is the usual butler; "
               "pirate, coach, critic), a few minutes of straight talk, or reset to the usual butler.",
               {"humor": {"type": "integer", "description": "0-100"}, "honesty": {"type": "integer", "description": "0-100"},
                "skin": {"type": "string", "enum": list(CHARACTERS), "description": "the character"},
                "candid_minutes": {"type": "number", "description": "minutes of unfiltered opinion"},
                "reset": {"type": "boolean", "description": "back to the usual"}}, "act", _set, group="persona")
tools.register("persona_status", "Say what Jarvis's personality settings are for this person.", {}, "read",
               lambda cfg, person, a: {"ok": True, "persona": settings(person)}, group="persona")
tools.register("remember_gag", "Keep a running joke to bring back later, when they set one up or ask Jarvis to remember a joke.",
               {"trigger": {"type": "string", "description": "the words that should bring it back", "required": True},
                "line": {"type": "string", "description": "the joke", "required": True}}, "act",
               lambda cfg, person, a: {"ok": keep_joke(a.get("trigger"), a.get("line"))}, group="persona")


def status(cfg):
    return {"loaded": True, "skins": sorted(CHARACTERS)}


# ---------------------------------------------------------------- the page: GET /api/persona, POST /persona
def _who(person):
    try:
        import compat_link
        return compat_link.who({"person": person})             # the same name the brain is asked with
    except Exception:  # noqa: BLE001
        return str(person or "guest")


def handle(handler, method, path, payload):
    url = urllib.parse.urlsplit(path)
    if method == "GET" and url.path == "/api/persona":
        handler._json(settings(_who((urllib.parse.parse_qs(url.query).get("person") or [None])[0])))
        return True
    if method != "POST" or url.path != "/persona":
        return False
    p = payload or {}
    person, dial = _who(p.get("person")), p.get("dial") or {}
    if dial and set_dial(person, dial.get("name"), dial.get("value")) is None:
        handler._json({"error": "Humor or honesty, from zero to a hundred, sir."}, 400)
        return True
    if p.get("skin") and not set_character(person, p["skin"]):
        handler._json({"error": "I can't play that one, sir. I have " + ", ".join(CHARACTERS) + "."}, 404)
        return True
    if p.get("candid"):
        try:
            straight_talk(person, p["candid"])
        except (TypeError, ValueError):
            straight_talk(person)
    handler._json(dict(settings(person), answer="Adjusted, sir."))
    return True
