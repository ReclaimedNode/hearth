#!/usr/bin/env python3
"""The Camera: "Jarvis, show me a cinematic black hole", or "make it cinematic" while a simulation runs. Written for this project (2.5.0).

The brain writes the shot, a picture program makes one still, and a video program lets exactly that still move. The film is kept on a shelf and is never made twice.

  film_makers.py      how InvokeAI, ComfyUI and the like are spoken to; they are entered in Settings, Connections ("film" in config.json). None there: no Camera, and such sentences are left alone
  viewer/v8/film.js   the card, the player and what one can say         data/film/<id>.json, .jpg (the still), .mp4         (never served as files)

Both programs are the household's own and are asked only on the home network. They may be busy with somebody else's work: Hearth joins their queue, never empties it,
and never switches what a machine is doing. Everything about being kept, found and talked to is lab_link.Sim; the brain and the switch for children are the Workshop's.
"""
import json
import os
import random
import re
import sys
import threading
import time

import film_makers as makers
import lab_link
import stage_shelf
import tools
import video_link
import workshop_link

CTX = {"cfg": None}
LEVELS = {                                             # steps of the still, seconds, steps of the film
    "quick": {"still": 20, "seconds": 5, "steps": 4},
    "normal": {"still": 35, "seconds": 10, "steps": 4},
    "best": {"still": 35, "seconds": 10, "steps": 20}}
WIDE, LONG = 1344, 768
ONE_AT_A_TIME = threading.Lock()
BODY_LIMITS = {"/film/": 200_000}
SHOT = """You are the director of photography for a household assistant. Somebody names a subject, and you write one cinematic shot of it: a still picture, and how exactly that picture then moves for ten seconds.
Your whole answer is made of these lines and nothing else. Each is ONE line, in this order.
#title Two to four words
#say One short sentence the assistant speaks when the film begins. Under 20 words, plain spoken English.
#still 90 to 150 words, one frame: what is seen, from where, how large it is in the frame, the light and the matter it is made of.
#motion 40 to 80 words, one unbroken take: one slow movement of the camera (a push in, a drift or an orbit) and the subject's own natural movement. Nothing new appears, nothing is cut.
HOW IT LOOKS. Photographed on large-format film, photorealistic, one dominant light, one family of colours with true black, an enormous sense of scale, the subject made of fine real matter with countless small details. It is
physically honest: what is known about it is shown as it is. The still ends with: No text, no watermark, no people's faces, not an illustration.
If it is about a real, named person, a brand, a film character, or anything violent, sexual or cruel, or if there is nothing one could see, answer with one line only:  #no and in the same line, in a few words, why.
"""


def settings(cfg=None):
    f = (cfg or CTX["cfg"] or {}).get("film")
    return f if isinstance(f, dict) else {}


def maker(which):
    m = settings().get(which)
    return m if isinstance(m, dict) and str(m.get("url") or "").startswith(("http://", "https://")) else {}


def problem():
    if not maker("picture") or not maker("video"):
        return "The Camera isn't connected yet, sir. It needs a program for pictures and one for video: Settings, Connections."
    return lab_link.stage_brain.usual()[2]


# ================================================================ a film
class Film(lab_link.Sim):
    """status: writing (the shot) · still · filming · live · error · pass. code is the shot in words, so the shelf of the Lab can keep it."""
    OPEN, SEG, ONE, VERB, TOO_MANY, ENDINGS = {}, "film", "film", "Film", "Two films are on their way already, sir. One moment.", ("json", "jpg", "mp4")
    JOB = ""
    KEPT = ("id", "title", "q", "say", "code", "still", "motion", "tall", "level", "seed", "brain_label", "created", "secs")

    def __init__(self, **saved):
        self.still, self.motion, self.tall, self.level, self.seed, self.queued, self.step_at, self.about = "", "", False, "normal", random.randrange(1, 2**31), False, time.time(), None
        super().__init__(**saved)

    @staticmethod
    def place():
        return os.path.join(tools.DATA, "film")

    @staticmethod
    def problem():
        return problem()

    def how(self):
        own = settings().get(self.level)
        return {**LEVELS.get(self.level, LEVELS["normal"]), **(own if isinstance(own, dict) else {})}

    def minutes(self):
        """About how long one of this quality takes here: what the settings say, else as long as the last one took on these machines, else None: nobody knows yet."""
        own = self.how().get("minutes")
        if own:
            return own
        for d in lab_link.shelf(Film):
            try:
                with open(os.path.join(self.place(), d["id"] + ".json"), encoding="utf-8") as f:
                    was = json.load(f)
                if was.get("level") == self.level and was.get("secs"):
                    return max(1, round(was["secs"] / 60))
            except (OSError, ValueError, TypeError):
                continue
        return None

    def size(self):
        return (LONG, WIDE) if self.tall else (WIDE, LONG)

    def news(self):
        return {"id": self.id, "status": self.status, "title": self.title, "say": self.say, "message": self.message, "brain_label": self.brain_label, "queued": self.queued, "tall": self.tall, "level": self.level,
                "still": os.path.isfile(self.file("jpg")), "secs": round(time.time() - self.step_at) if self.status in ("writing", "still", "filming") else self.secs, "minutes": self.about, "v": 1}

    def now(self, status):
        self.status, self.step_at, self.queued = status, time.time(), False

    def write(self):
        self.now("writing")
        r = self.ask(SHOT, f"The shot: {self.q}")
        got = lab_link.read(self.text, True)
        line = lambda what: lab_link.tidy((re.search(rf"^#{what}[ \t]*:?[ \t]*(.+)$", self.text, re.M | re.I) or [0, ""])[1], 1600)      # noqa: E731
        self.still, self.motion = line("still"), line("motion")
        if self.stop:
            return self.failed("Stopped, sir.")
        if r.get("error"):
            return self.failed(f"That didn't work, sir: {r['error']}")
        if got["no"]:
            return self.failed("I'd rather not film that one, sir." + (f" {line('no')}" if line("no") else ""))
        if len(self.still) < 60 or len(self.motion) < 20:
            return self.failed("I couldn't think of a shot for that, sir. Other words may help.")
        self.title, self.say, self.code = got["title"] or lab_link.tidy(self.q, 40), got["say"] or "Here is the film, sir.", f"{self.still}\n{self.motion}"
        self.queued = ONE_AT_A_TIME.locked()
        began = self.created
        with ONE_AT_A_TIME:
            try:
                if self.stop:
                    raise makers.Trouble("Stopped, sir.")
                self.now("still")
                picture = makers.make("picture", self, maker("picture"))
                os.makedirs(self.place(), exist_ok=True)
                self.put("jpg", picture)
                self.now("filming")
                film = makers.make("video", self, maker("video"), picture)
                if film[4:8] != b"ftyp":
                    raise makers.Trouble("What came back is no film, sir.")
                self.put("mp4", film)
            except makers.Trouble as e:
                self.clean()
                return self.failed(str(e))
            except Exception:
                self.clean()
                raise
        self.secs = round(time.time() - began)
        self.save()
        self.status = "live"
        return None

    def run(self, work):
        def go():
            try:
                work()
            except Exception as e:  # noqa: BLE001 - it says so on the card
                sys.stderr.write(f"[film] {self.id}: {e.__class__.__name__}: {e}\n")
                self.failed(f"Something went wrong there, sir ({e.__class__.__name__}).")
        threading.Thread(target=go, daemon=True, name="film").start()

    def put(self, ending, data):
        with open(self.file(ending) + ".tmp", "wb") as f:
            f.write(data)
        os.replace(self.file(ending) + ".tmp", self.file(ending))

    def clean(self):
        for ending in ("jpg", "mp4"):
            try:
                os.remove(self.file(ending))
            except FileNotFoundError:
                pass


def begin(q, person=None, engine=None, level="normal", tall=False):
    s, err = lab_link.start(q, person=person, engine=engine, of=Film, level=level if level in LEVELS else "normal", tall=bool(tall))
    if s:
        s.about = s.minutes()
    return s, err


# ================================================================ the tool
def _t_film(cfg, person, a):
    s, err = begin(a.get("subject"), person=person, level=str(a.get("quality") or "normal"), tall=bool(a.get("vertical")))
    if err:
        raise tools.ToolError(err)
    return {"ok": True, "say": "I'm on it, sir. " + (f"It takes about {n} minutes." if (n := s.about) else "It takes several minutes; how many depends on your machine."), "film": s.id, "link": "/film-open.html?id=" + s.id, "link_label": "Show the film"}


tools.register("cinematic_shot", "Film one short, silent, photorealistic shot of a subject in nature, space or technology with the household's own picture and video programs: 'a cinematic black hole', 'a film of a storm "
               "over the ocean'. Takes several minutes. NOT for ads, narrated or edited videos (the Studio), animations that explain something, or simulations.",
               {"subject": {"type": "string", "description": "what to film, in sir's words", "required": True}, "vertical": {"type": "boolean", "description": "upright, for a phone"},
                "quality": {"type": "string", "description": "quick, normal or best"}}, "act", _t_film, group="workshop", available=lambda cfg: ready(cfg), summary=lambda a: f"film: {a.get('subject')}")
tools.group_words("workshop", r"cinematic\w*|film(?:ed|ing)?")


# ================================================================ module contract + routes
def ready(cfg=None):
    if cfg is not None and CTX["cfg"] is None:
        CTX["cfg"] = cfg
    return problem() is None


def boot(cfg):
    CTX["cfg"] = cfg
    lab_link.CTX["cfg"] = lab_link.CTX["cfg"] or cfg
    if settings(cfg):
        os.makedirs(Film.place(), exist_ok=True)
    print("  camera: " + ("ready" if ready(cfg) else "not connected"), flush=True)


def status(cfg):
    return {"ready": ready(cfg), "saved": len(lab_link.shelf(Film))}


def handle(handler, method, raw_path, payload):
    seg = [x for x in raw_path.split("?")[0].split("/") if x]
    if method == "GET" and seg[:2] == ["film", "play"] and len(seg) == 3:
        s = lab_link.find(seg[2], Film)
        if s and os.path.isfile(s.file("mp4")):
            video_link._send_media(handler, s.file("mp4"), "video/mp4", download=stage_shelf.spoken_name(s.title, "film") + ".mp4" if "dl=1" in raw_path.split("?")[-1].split("&") else None)
        else:
            handler._json({"error": "I can't find that film, sir."}, 404)
        return True
    if method == "POST" and seg == ["film", "new"]:
        p = dict(payload or {})
        off = tools.switched_off(CTX["cfg"] or {}, "workshop", what=lab_link.tidy(p.get("q"), 100))
        s, err = (None, off) if off else begin(p.get("q"), person=workshop_link._person(p), engine="local" if p.get("engine") == "local" else None, level=p.get("level"), tall=p.get("tall"))
        handler._json({"error": err} if err else s.news())
        return True
    if method == "POST" and len(seg) == 4 and seg[:2] == ["film", "film"] and seg[3] not in ("stop", "delete"):
        return False                                   # one can't talk to a film
    return lab_link.handle(handler, method, raw_path, payload, "film", Film)
