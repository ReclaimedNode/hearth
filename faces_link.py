#!/usr/bin/env python3
"""FACES: each person picks their own Jarvis, and he (or she) sounds the part. Written for this project (2.0.0).

A person's choice is {"show": "orb" | "cube" | "face", "face": one of viewer/faces/faces.json}. It is kept here per person
(data/faces.json), so it follows them to every device: the page draws it, and everything that speaks for them (the page,
the phone app, the phone line, voice notes) asks voice_for() which voice to use.

  GET  /api/face?person=   -> {"show", "face", "chosen", "voice": "man" | "woman", "faces": [...]}
  POST /api/face {show?, face?, person}

THE VOICE. A woman's face speaks with a woman's voice from the same speech server, a man's face with a man's. Kokoro's
voices say which they are in their name (bm_george: British, man; bf_emma: British, woman), so nothing has to be set up.
For another speech server, name them in config.json, in that profile's "voice" block: "woman_voice_id", "man_voice_id".
If the matching voice is not there or does not answer, the usual voice speaks: a face never makes Jarvis go silent.
Nobody's voice changes until they pick a face themselves.
"""
import json
import os
import re
import sys
import threading

import tools

ROOT = os.path.dirname(os.path.abspath(__file__))
FACES_DIR = os.path.join(ROOT, "viewer", "faces")
SHOWS = ("orb", "cube", "face")
LOCK = threading.Lock()
CTX = {"cfg": {}, "faces": None}
TWINS = {}                               # (the usual voice's id, "man" | "woman") -> its twin, or None when there is none
PAIRS = {"b": {"woman": "bf_emma", "man": "bm_george"}, "a": {"woman": "af_heart", "man": "am_michael"}}      # Kokoro
MAC = {"woman": "Samantha", "man": "Daniel"}


def faces():
    if CTX["faces"] is None:
        with open(os.path.join(FACES_DIR, "faces.json"), encoding="utf-8") as f:
            CTX["faces"] = json.load(f)
    return CTX["faces"]


def face(fid):
    return next((f for f in faces() if f["id"] == fid), None)


def _srv():
    m = sys.modules.get("__main__")
    if m is not None and hasattr(m, "VOICES"):
        return m
    import server
    return server


def whose(person=None):
    """The person asked about, or the one this Jarvis belongs to (the phone line and voice notes don't name anyone)."""
    c = CTX["cfg"] or {}
    p = person or (c.get("owner") or {}).get("name") or (c.get("telephony") or {}).get("person") or (c.get("bays") or {}).get("person") \
        or (c.get("people") or ["guest"])[0]
    return _srv().clean_person(p)


def choice(person=None):
    mine = (tools.load_json("faces.json", {}) or {}).get(whose(person)) or {}
    f = face(mine.get("face"))
    return {"show": mine.get("show") if mine.get("show") in SHOWS else "orb", "face": f["id"] if f else faces()[0]["id"],
            "chosen": bool(f), "voice": (f or faces()[0])["voice"], "set": bool(mine)}


def choose(person, show=None, fid=None):
    """Save what was given and keep the rest. -> the choice, or None when there is no such face or view."""
    if (show is not None and show not in SHOWS) or (fid is not None and not face(fid)) or (show is None and fid is None):
        return None
    with LOCK:
        everyone = tools.load_json("faces.json", {}) or {}
        mine = dict(everyone.get(whose(person)) or {})
        if show is not None:
            mine["show"] = show
        if fid is not None:
            mine["face"] = fid
        everyone[whose(person)] = mine
        os.makedirs(tools.DATA, exist_ok=True)
        tools.save_json("faces.json", everyone, private=True)
    return choice(person)


# ---------------------------------------------------------------- the orb: its look and colour, per person (data/orb.json)
ORB_LOOKS = ("network", "geodesic", "nebula")
ORB_COLORS = ("cyan", "violet", "emerald", "amber", "rose", "silver")          # or any "#rrggbb"
ORB_USUAL = {"look": "nebula", "color": "cyan"}


def orb(person=None):
    """What this person gave the orb, {} when nothing yet."""
    return (tools.load_json("orb.json", {}) or {}).get(whose(person)) or {}


def set_orb(person, look, color):
    look, color = str(look or ""), str(color or "").lower()
    if look not in ORB_LOOKS or not (color in ORB_COLORS or re.fullmatch(r"#[0-9a-f]{6}", color)):
        return None
    with LOCK:
        everyone = tools.load_json("orb.json", {}) or {}
        everyone[whose(person)] = {"look": look, "color": color}
        tools.save_json("orb.json", everyone)
    return {"look": look, "color": color}


# ---------------------------------------------------------------- the phone apps: /api/v1/look (app_link.py passes it on)
PICTURES = {"jpg": "image/jpeg", "mp4": "video/mp4"}


def app_look(person):
    """Everything the app needs to draw it: what was chosen, and what there is to choose from. The pictures are asked for
    one by one (/api/v1/look/<face>.jpg, .mp4), and where its mouth is comes with it (2.1.0), so a new face needs no new app."""
    c = choice(person)
    return {"show": c["show"], "face": c["face"], "voice": c["voice"] if c["chosen"] else None, "orb": dict(ORB_USUAL, **orb(person)),
            "faces": [{"id": f["id"], "name": f["name"], "voice": f["voice"], "picture": f"/api/v1/look/{f['id']}.jpg", "film": f"/api/v1/look/{f['id']}.mp4",
                       "mouth": f["mouth"], "eyes": f["eyes"]}               # 2.1.0: where they are, as parts of the width and height
                      for f in faces()], "shows": list(SHOWS), "orb_looks": list(ORB_LOOKS), "orb_colors": list(ORB_COLORS)}


def app_change(person, p):
    """-> the look as it is now, or None when something in it does not exist (then nothing is changed)."""
    show, fid, new = p.get("show"), p.get("face"), p.get("orb")
    if (show is not None and show not in SHOWS) or (fid is not None and not face(fid)) or (new is not None and not isinstance(new, dict)):
        return None
    if new is not None:
        now = dict(ORB_USUAL, **orb(person))
        if not set_orb(person, new.get("look", now["look"]), new.get("color", now["color"])):
            return None
    if show is not None or fid is not None:
        choose(person, show, fid)
    return app_look(person) if (show, fid, new) != (None, None, None) else None


def picture(name):
    """"glass-man.jpg" -> (bytes, type), only for a face that is on the list."""
    fid, _, kind = str(name).partition(".")
    if kind not in PICTURES or not face(fid):
        return None
    with open(os.path.join(FACES_DIR, f"{fid}.{kind}"), "rb") as f:
        return f.read(), PICTURES[kind]


# ---------------------------------------------------------------- the voice that goes with the face
def _kind_of(voice_id):
    m = re.match(r"^([a-z])([mf])_", str(voice_id or ""))
    return (m.group(1), "woman" if m.group(2) == "f" else "man") if m else (None, None)


def _twin(bay, want):
    """The same speech server with the other kind of voice; None when it is that kind already or has no such voice."""
    usual = getattr(bay, "inner", bay)                         # behind a cloned voice (voicestudio_link) sits the usual one
    key = (id(usual), want)
    with LOCK:
        if key in TWINS:
            return TWINS[key]
    spec = dict((((CTX["cfg"] or {}).get("profiles") or {}).get(getattr(usual, "name", "")) or {}).get("voice") or {})
    vid = spec.get("voice_id") or getattr(usual, "voice_id", None)
    lang, now = _kind_of(vid)
    new = spec.get(want + "_voice_id")
    if not new and now and now != want:
        new = PAIRS.get(lang, PAIRS["b"])[want]
    if not new and spec.get("kind") == "macos-say" and MAC[want] != (vid or MAC["man"]):
        new = MAC[want]
    twin = None
    if new and new != vid and spec:
        try:
            import voice
            twin = voice.VoiceBay(dict(spec, voice_id=new, profile=new), voice_root(), f"{usual.name}-{want}")
            twin.url = usual.url
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"[faces] no {want}'s voice: {str(e)[:120]}\n")
    with LOCK:
        return TWINS.setdefault(key, twin)


def voice_root():
    return getattr(_srv(), "ROOT", ROOT)


class Matched:
    """One person's voice for one request: the one that goes with the face, and the usual one if that does not answer."""

    def __init__(self, twin, usual):
        self.twin, self.usual, self.header = twin, usual, twin.header

    def speak(self, text):
        try:
            return self.twin.speak(text)
        except ValueError:                                     # nothing to say, or too much of it: the usual voice can't help either
            raise
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"[faces] {self.twin.name} did not answer, the usual voice speaks: {str(e)[:120]}\n")
            out = self.usual.speak(text)
            self.header = self.usual.header
            return out


def voice_for(bay, person=None):
    """`bay`, or the one that goes with this person's face. Never raises and never returns nothing for something."""
    try:
        c = choice(person) if bay is not None else None
        twin = _twin(bay, c["voice"]) if c and c["chosen"] else None
        return Matched(twin, bay) if twin else bay
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"[faces] {str(e)[:120]}\n")
        return bay


def _system(cfg, person, question):
    """With a woman's face and voice, the brain has to know it is speaking as a woman."""
    try:
        c = choice(person)
    except Exception:  # noqa: BLE001
        return ""
    return ("YOUR FACE AND VOICE: this person chose a woman's face and a woman's voice for you. You are still Jarvis, with the same manners and "
            "the same job, but you are \"she\", not \"he\": never call yourself a man or a gentleman.") if c["chosen"] and c["voice"] == "woman" else ""


tools.HOOKS["system"].append(_system)


# ---------------------------------------------------------------- by asking (any device), and the page's routes
def _t_face(cfg, person, a):
    want = re.sub(r"[^a-z]+", "-", str(a.get("face") or "").lower()).strip("-") or None
    show = str(a.get("show") or "").lower() or None
    c = choose(person, show or ("face" if want else None), want)
    if not c:
        raise tools.ToolError("the faces are: " + ", ".join(f["name"].lower() for f in faces()) + "; and I can show the orb, the cube or the face")
    return {"ok": True, "say": f"Done, sir: {face(c['face'])['name'].lower()}." if want else "Done, sir.", "now": c}


tools.group_words("faces", r"\b(?:your|jarvis'?s?) (?:face|look|avatar)|(?:glass|blue|circuit|terminal|green) (?:man|woman)|(?:woman|man|female|male)'?s? (?:voice|face)|be a (?:woman|man)|\borb\b|\bcube\b")
tools.register("set_face", "Change how Jarvis looks (and so sounds) for the person asking. A woman's face speaks with a woman's voice.",
               {"face": {"type": "string", "enum": [f["id"] for f in faces()], "description": "which face"},
                "show": {"type": "string", "enum": list(SHOWS), "description": "orb, cube or face, when they asked for one"}},
               "act", _t_face, group="faces", summary=lambda a: f"change my face to {a.get('face') or a.get('show')}")


def boot(cfg):
    CTX["cfg"] = cfg


def handle(handler, method, path, payload):
    import urllib.parse
    u = urllib.parse.urlsplit(path)
    if u.path != "/api/face":
        return False
    if method == "GET":
        person = (urllib.parse.parse_qs(u.query).get("person") or [""])[0]
        handler._json(dict(choice(person), faces=faces())); return True
    if method == "POST":
        p = payload or {}
        c = choose(p.get("person"), p.get("show"), p.get("face"))
        handler._json(c or {"error": "no such face, sir"}, 200 if c else 400); return True
    return False
