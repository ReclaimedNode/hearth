#!/usr/bin/env python3
"""The Lab: "Jarvis, simulate two black holes merging". Written for this project.

The brain writes a small simulation, and it runs on a stage over the desk with sliders, switches and live numbers. Then one can talk to it: "faster", "why does it do that?",
"add a second star", "undo that". Every one is kept on a shelf: "pull up the pendulum simulation" opens it again without asking a brain.

  lab_words.py        what the brain is told                       workshop/lab.html    the room in which the simulation runs
  viewer/v8/lab.js    the stage on the desk, and what one can say    data/lab/<id>.json   the shelf (never served as files), <id>.jpg its small picture

SAFETY: code a model wrote runs ONLY in the room: a frame with sandbox="allow-scripts", an opaque origin and connect-src 'none'. three.js is inside the page, so it loads nothing, and only the
page's own scripts may run in it (sealed.py). It
talks to the desk by postMessage alone; the desk takes its words as text and never as HTML. This server refuses POSTs from an opaque origin anyway.
It uses the Workshop's brain settings ("workshop": brain, cloud_brain, effort ...) and its 3D kit (sudo ./deploy/install.sh --vendor), and is switched off for a person together with it.
"""
import base64
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import uuid

import brainshelf
import brainstream
import lab_words as words
import ready_link
import sealed
import stage_brain
import stage_shelf
import tools
import workshop_link

ROOT = os.path.dirname(os.path.abspath(__file__))
CTX = {"cfg": None}
ROOM = os.path.join(ROOT, "workshop", "lab.html")
POLICY = "; ".join(("default-src 'none'", "script-src 'unsafe-eval'", "style-src 'unsafe-inline'", "img-src data: blob:", "connect-src 'none'", "form-action 'none'",
                    "base-uri 'none'", "frame-ancestors 'self'", "sandbox allow-scripts allow-pointer-lock"))
BODY_LIMITS = {"/lab/": 4 * 1024 * 1024}               # the small picture for the shelf
ID = re.compile(r"[a-f0-9]{12}")
LOCK = threading.RLock()
OPEN = {}                                              # id -> Sim: what was written or opened since the start
KEEP_OPEN, REPAIRS, UNDO = 40, 2, 8
LONGEST_CODE = 60_000


def folder():
    return os.path.join(tools.DATA, "lab")


def tidy(text, most):
    return re.sub(r"\s+", " ", str(text or "")).strip()[:most]


# ================================================================ what the brain writes
TOOL_TAG = r"[ \t]*</[^<>\n]*DSML[^<>\n]*>[ \t]*"        # DeepSeek sometimes ends an answer as if it had been a tool call: </｜DSML｜parameter> and so on


def clean_code(text):
    """The code as the room can run it: without a fence, without the end of a tool call, and without the import lines that some models can't help writing."""
    text = re.sub(rf"(?:\n{TOOL_TAG})+\s*$", "", str(text or ""))
    text = re.sub(r"^\s*```[\w-]*[ \t]*\n|\n[ \t]*```\s*$", "", str(text or "").strip("\n"))
    text = re.sub(r"^[ \t]*import\b[^;\n]*(?:;[ \t]*)?$", "", text, flags=re.M)
    return re.sub(r"^[ \t]*export\s+(?:default\s+)?(?=const|let|var|function|class|async)", "", text, flags=re.M).strip("\n")


def read(text, finished=False):
    """An answer, as far as it has arrived. Only whole lines count until it is finished.
    -> {"title", "say", "try", "steps", "set": {name: value}, "code" (None: there is none), "whole": was #end there, "wrong": what is wrong, "no", "pass"}"""
    out = {"title": "", "say": "", "try": [], "steps": [], "set": {}, "code": None, "whole": False, "wrong": "", "no": False, "pass": False}
    lines, code = str(text or "").split("\n"), None
    if not finished:
        lines = lines[:-1]
    for line in lines:
        s = line.strip()
        if code is not None:
            if s == "#end":
                out["whole"] = True
                break
            code.append(line)
            continue
        m = re.match(r"#(title|say|try|steps|set|code|wrong|no|pass)\b[ \t]*:?[ \t]*(.*)$", s, re.I)
        if not m:
            continue
        what, rest = m.group(1).lower(), m.group(2).strip()
        if what == "code":
            code = []
        elif what in ("no", "pass"):
            out[what] = True
        elif what == "title":
            out["title"] = tidy(rest.strip("\"'*"), 60)
        elif what == "wrong":
            out["wrong"] = tidy(f"{out['wrong']} {rest}", 500) or "it is not what was asked for"
        elif what == "say":
            out["say"] = tidy(f"{out['say']} {rest}", 600)
        elif what == "set":
            for piece in rest.split(";"):
                name, eq, value = piece.partition("=")
                if eq and name.strip():
                    out["set"][tidy(name.strip(" \"'"), 40)] = value_of(value)
        else:
            out[what] = [tidy(x.strip(" \"'."), 48) for x in rest.split("|") if x.strip()][:4 if what == "try" else 6]
    if code is not None:
        out["code"] = "\n".join(code)
        if finished and not out["whole"] and re.search(r"\n[ \t]*```\s*$", out["code"]):       # closed with a fence instead of #end
            out["whole"] = True
        if finished and not out["whole"] and re.search(rf"\n{TOOL_TAG}\s*$", out["code"]):       # or as if it had been a tool call: nothing is missing then either
            out["whole"] = True
    return out


def value_of(text):
    t = text.strip().strip("\"'")
    if t.lower() in ("true", "on", "yes"):
        return True
    if t.lower() in ("false", "off", "no"):
        return False
    try:
        return float(t)
    except ValueError:
        return tidy(t, 40)


# ================================================================ who writes them
SMALLEST = 24_000                                      # tokens a brain must be able to hold: the instructions and a whole simulation


def picked(of=None):
    """The name of the brain this person has chosen for the Lab, or "": the usual one. of: the Bench asks for its own (bench_link.Part)."""
    try:
        with open(os.path.join((of or Sim).place(), "writer.txt"), encoding="utf-8") as f:
            return f.read(60).strip()
    except OSError:
        return ""


def writer(of=None):
    """-> (name, brain) of the chosen one while it can be used, or (None, None): then it is the usual one"""
    return _ready(picked(of)) or _ready(household(of)) or (None, None)


def household(of=None):
    """The one that the household has for this job: from the Settings page, or "workshop": {"lab_brain", "bench_brain"} in config.json."""
    cfg, job = CTX["cfg"] or {}, (of or Sim).JOB
    return (cfg.get("brain_jobs") or {}).get(job) or stage_brain.settings(cfg).get(f"{job}_brain") or ""


def _ready(name):
    cfg = CTX["cfg"] or {}
    brain = (cfg.get("brains") or {}).get(name)
    if not brain or not brainstream.usable(brain)[0] or stage_brain.window(brain) < SMALLEST or brainstream.is_cloud(brain) and not stage_brain.may_spend(cfg):
        return None
    return name, brain


def writers(person=None, of=None):
    """What the box on the shelf offers."""
    cfg, out = CTX["cfg"] or {}, []
    for name, brain in (cfg.get("brains") or {}).items():
        cloud = brainstream.is_cloud(brain)
        why = "" if brainstream.usable(brain)[0] else "not ready"
        why = why or ("too small" if stage_brain.window(brain) < SMALLEST else "") or ("paid ones are off" if cloud and not stage_brain.may_spend(cfg) else "")
        out.append({"name": name, "label": tidy(brain.get("label") or name, 40), "model": tidy(brain.get("model"), 60), "cloud": cloud, "why": why, "grade": brainshelf.grade(brain, (of or Sim).JOB).get("grade", "")})
    usual = _ready(household(of)) or stage_brain.usual(cfg, person)
    return {"now": (_ready(picked(of)) or ("",))[0], "usual": tidy((usual[1] or {}).get("label") or usual[0], 40) if usual[0] else "", "brains": out}


def pick(name, of=None, force=False):
    """Only this person's own choice: everybody has a folder of their own. One that did badly at this in its check is only taken with force."""
    name = tidy(name, 60)
    if name and (name not in ((CTX["cfg"] or {}).get("brains") or {}) or next((w["why"] for w in writers()["brains"] if w["name"] == name), "")):
        return False
    if name and not force and brainshelf.refused(CTX["cfg"]["brains"][name], (of or Sim).JOB):
        return False
    where = (of or Sim).place()
    os.makedirs(where, exist_ok=True)
    with open(os.path.join(where, "writer.txt"), "w", encoding="utf-8") as f:
        f.write(name)
    return True


# ================================================================ a simulation
class Sim:
    """One simulation: what the shelf keeps (KEPT), and what is going on with it now. stage_brain.ask() takes it for a build: brain, engine, person, local ..."""
    WORDS, OPEN, SEG, ONE, VERB, TOO_MANY, ENDINGS = words, OPEN, "sim", "simulation", "Simulate", "Two are being written already, sir. One moment.", ("json", "jpg")
    JOB, exam = "lab", False                           # what it is called in exam_link.py; is it only a task of an exam
    QUICK, REPAIRS, LONGEST_ANSWER = REPAIRS, REPAIRS, 24000   # repairs without thinking, before it climbs its ladder; repairs of a brain that can't think; tokens
    KEPT = ("id", "title", "q", "say", "tries", "code", "before", "talk", "asks", "brain_label", "created", "secs", "lines")

    def __init__(self, **saved):
        self.id = uuid.uuid4().hex[:12]
        self.title = self.q = self.say = self.code = self.brain_label = self.message = self.text = ""
        self.tries, self.steps, self.before, self.talk, self.asks = [], [], [], [], []
        self.created, self.secs, self.lines = int(time.time()), 0, 0
        self.status = "live"                           # writing · fixing · changing · live · error · pass
        self.v, self.repairs, self.began, self.stop, self.moved = 1, 0, time.time(), False, 0
        self.person = self.engine = self.brain = self.model = self.sketch = None
        self.local, self.sees, self.by_hand = True, False, False
        self.look = ""                                 # "" · wanted (pictures, please) · looking · done
        self.rung, self.thought, self.other, self.draft, self.found, self.checks = 0, 0.0, None, False, "", 0      # steps of the ladder it has climbed; seconds it has thought; the answer that is being thought about; is a better one on its way; what its own check found, and how often it has looked
        self.told = None                               # the newest sentence that was said to it: {"turn", "q", "done", "answer"}
        self.alive = lambda: True                      # for an answer that somebody else waits for: does he still want it
        for k in self.KEPT:
            if k in saved:
                setattr(self, k, saved[k])

    @staticmethod
    def place():
        return folder()

    @staticmethod
    def problem():
        return problem()

    def file(self, ending="json"):
        return os.path.join(self.place(), f"{self.id}.{ending}")

    def post(self, what, p):
        """A request of its own kind, for the ones that inherit from this. -> an answer, or None"""
        return None

    def save(self):
        os.makedirs(self.place(), exist_ok=True)
        tmp = self.file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({k: getattr(self, k) for k in self.KEPT}, f, ensure_ascii=False)
        os.replace(tmp, self.file())

    def news(self):
        """What the desk shows. While it is being written: the steps, the one it is on, and the last lines."""
        d = {"id": self.id, "status": self.status, "title": self.title, "say": self.say, "try": self.tries, "message": self.message, "v": self.v, "brain_label": self.brain_label, "secs": self.secs,
             "lines": self.lines, "undo": len(self.before), "look": self.look, "home": bool(getattr(self, "local", False)),
             "draft": bool(self.draft), "thinking": max(1, round(time.time() - self.other.began)) if self.other else 0, "minutes": round(stage_brain.patience() / 60), "harder": self.may_think_harder(), "found": self.found[:200]}
        t = self.told
        if t and t["done"].is_set():
            d["told"] = {**t["answer"], "turn": t["turn"], "q": t["q"]}
        elif t:
            d.update(hearing=t["turn"], status="changing")
        if self.status == "writing":
            d["expect"] = self.expect()
        if self.status in ("writing", "fixing", "changing"):
            r = read(self.other.text if self.other else self.text)
            code = (r["code"] or "").split("\n") if r["code"] else []
            here = [m.group(1).strip().lower() for m in (re.match(r"\s*//#\s*(.+)", line) for line in code) if m]
            steps = r["steps"] or self.steps
            on = max((i for i, s in enumerate(steps) if here and s.lower() == here[-1]), default=min(len(here), len(steps)) - 1)
            d.update(title=r["title"] or self.title, steps=steps, step=on, lines=len(code), tail=[line[:140] for line in code[-12:]], secs=round(time.time() - self.began, 1))
        return d

    def writes_code(self):
        """Is the change that is being talked about already being written, or is it only a question so far?"""
        return bool((read(self.text)["code"] or "").strip())

    def expect(self):
        """An honest word beforehand, when this brain did badly at this in its check."""
        found = brainshelf.grade(((CTX["cfg"] or {}).get("brains") or {}).get(self.brain) or {}, self.JOB) if self.JOB else {}
        if found.get("grade") == "no":
            return f"This brain did badly at {self.ONE}s when it was checked. A larger one would do better."
        return f"This brain gets {self.ONE}s right only some of the time." if found.get("grade") == "limits" else ""

    # ---- asking the brain
    def by_choice(self):
        """The brain that the person has chosen for the Lab, unless this one has its writer already or has to stay at home."""
        name, brain = writer(type(self)) if not self.brain else (None, None)
        if brain and not (self.engine == "local" and brainstream.is_cloud(brain)):
            self.brain, self.brain_label, self.local, self.model = name, brain.get("label") or name, not brainstream.is_cloud(brain), brain["model"]

    def ask(self, system, message, wait=300, deep=False):
        self.text, self.began = "", time.time()
        self.by_choice()

        def heard(piece):
            self.text += piece

        def anew():
            self.text = ""
        r = stage_brain.ask(self, system, [{"role": "user", "content": message}], self.LONGEST_ANSWER, "low", wait=wait, on_text=heard, stop=lambda: self.stop or not self.alive(), deep=deep, again=anew)
        if (r.get("text") or "") and len(r["text"]) >= len(self.text):
            self.text = r["text"]
        return r

    def write(self):
        """The first time. The room says afterwards whether it runs (fix)."""
        self.by_choice()
        ask, brain = self.WORDS.ASKED.format(q=self.q), stage_brain.choose(self, False)[0]
        system = self.WORDS.new(self.q, not brain or stage_brain.window(brain) >= 48000)
        r = self.ask(system, ask)
        got = read(self.text, True)
        if r.get("stop") == "max_tokens" and not got["whole"] and not self.stop:
            r = self.ask(system, ask + self.WORDS.TOO_LONG)
            got = read(self.text, True)
        code = clean_code(got["code"])
        if self.stop:
            return self.failed("Stopped, sir.")
        if got["no"] and not code:
            self.status = "pass"
            return None
        if r.get("error"):
            return self.failed(f"That didn't work, sir: {r['error']}")
        if len(code) < 40 or len(code) > LONGEST_CODE or (r.get("stop") == "max_tokens" and not got["whole"]):
            got = self.climb("The quick attempt came to nothing: there was no complete code in it.") or got
            code = got["code"] or ""
        if self.stop:
            return self.failed("Stopped, sir.")
        if len(code) < 40 or len(code) > LONGEST_CODE or not got["whole"] and r.get("stop") == "max_tokens":
            return self.failed("The brain didn't manage to write that one, sir. A larger one may.")
        self.title, self.say, self.tries, self.steps = got["title"] or tidy(self.q, 40), got["say"] or "Here it is, sir.", got["try"], got["steps"]
        self.take(code)
        self.secs = round(time.time() - self.began, 1)
        self.save()
        self.look = self.look or ("wanted" if self.may_look() else "")
        self.status = "live"                           # last: whoever sees it live finds it on the shelf too
        return None

    # ---- thinking. A brain begins with a quick answer. It thinks only when that was wrong and quick repairs didn't help, when its own check finds something, or when somebody asks for it.
    def ladder(self):
        """The steps it can climb, from its own settings (stage_brain.ladder). "workshop": {"think": false} for none."""
        cfg = CTX["cfg"] or {}
        brain = (cfg.get("brains") or {}).get(getattr(self, "brain", None) or "")
        return stage_brain.ladder(brain) if brain and stage_brain.settings(cfg).get("think", True) is not False else []

    def step(self):
        """The next step, or None: it is at the top, or has thought for long enough."""
        steps = self.ladder()
        return steps[self.rung] if self.rung < len(steps) and self.thought < stage_brain.patience() else None

    def may_think_harder(self):
        return bool(self.status == "live" and self.look != "looking" and self.code and self.ladder())

    def fresh(self):
        """The user wants something else now: it begins at the bottom again."""
        self.repairs = self.rung = self.checks = 0
        self.thought = 0.0

    def wish(self):
        return self.q + "".join(f"\nAND LATER: {a}" for a in self.asks[-6:])

    def think(self, why, step, seen=None, images=(), numbers=""):
        """The same task once more, thought through, by an answer of its own. seen: only as long as nobody has gone on from that version. -> what came of it, or None"""
        other, began, left = type(self)(q=self.q), time.time(), stage_brain.patience() - self.thought
        self.lend(other, images)
        other.alive = lambda: not self.stop and time.time() - began < left and (seen is None or self.v == seen and self.status == "live")
        self.rung, self.other = self.rung + 1, other
        try:
            system, words_ = self.redo(why, bool(images), numbers)
            content = [*({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": i}} for i in images), {"type": "text", "text": words_}] if images else words_
            r = other.ask(system, content, deep=step)
            got = read(other.text, True)
            got["code"] = clean_code(got["code"])
            return got if not r.get("error") and other.alive() and got["whole"] and 40 <= len(got["code"]) <= LONGEST_CODE else None
        finally:
            self.other = None
            self.thought += time.time() - began

    def lend(self, other, images=()):
        """The same person and the same brain, also in whether it costs money."""
        for k in ("person", "engine", "brain", "brain_label", "model", "local", "by_hand", "exam"):
            setattr(other, k, getattr(self, k))
        other.sees = bool(images)

    def redo(self, why, images, numbers):
        """-> (instructions, question) for the thought-through one. One that can be seen running is improved, any other is written anew."""
        if images:
            return self.WORDS.LOOK, self.WORDS.LOOKED.format(q=self.wish(), title=self.title, numbers=numbers or "none", code=self.code) + (f"\n\nWHAT IS WRONG WITH IT: {why}" if why else "")
        return self._anew(why)

    def _anew(self, why):
        brain = stage_brain.choose(self, False)[0]
        return self.WORDS.new(self.q, not brain or stage_brain.window(brain) >= 48000), self.WORDS.ASKED.format(q=self.wish()) + self.WORDS.AGAIN.format(why=tidy(why, 1500) or "it could be better", code=self.code or "none")

    def climb(self, why):
        """While somebody waits. -> what came of it, or None"""
        step = self.step()
        return self.think(why, step) if step else None

    def put(self, got, seen):
        """A better one takes the place of the one that is there, unless the user has gone on with that. -> did it"""
        with LOCK:
            if not got or self.v != seen or self.status != "live" or self.stop or got["code"] == self.code:
                return False
            self.take(got["code"])
            self.title, self.say, self.tries, self.repairs = got["title"] or self.title, got["say"] or self.say, got["try"] or self.tries, 0
        self.save()
        return True

    def harder(self, images, numbers):
        """Somebody wants it thought through. What is there stays until the better one comes. -> is it being done"""
        with LOCK:
            if not self.may_think_harder():
                return False
            self.look, self.draft, self.found, self.thought, seen, steps = "looking", True, "", 0.0, self.v, self.ladder()
            step = steps[min(self.rung, len(steps) - 1)]
        pictures = images if images and self.may_look() else []

        def work():
            try:
                self.put(self.think("", step, seen, pictures, numbers), seen)
            finally:
                self.draft, self.look, self.stop = False, "done", False      # a "stop" was meant for this one, not for whatever is asked for next
        self.run(work)
        return True

    def may_look(self):
        """Will the brain look at its own picture? Only one at home that can see, because it is a second answer of the same length. "workshop": {"lab_look": false} switches it off."""
        cfg = CTX["cfg"] or {}
        if not self.local or stage_brain.settings(cfg).get("lab_look", True) is False:
            return False
        name, _, err = brainstream.choose(cfg, self.person, {**stage_brain.settings(cfg), **({"brain": self.brain} if self.brain else {})}, engine="local", images=True)
        return not err and name == self.brain and name in ((cfg.get("vision") or {}).get("brains") or [])       # said to be able to see, not only hoped to

    def look_again(self, images, numbers):
        """Two pictures of the first version arrived: the brain checks its own work once, while that goes on running. Whatever the user does meanwhile comes first. -> is it being done"""
        with LOCK:
            if self.look != "wanted" or self.status != "live" or not (images or self.BLIND):
                return False
            if self.rung:                              # it was thought through already: that is not doubted again
                self.look = "done"
                return False
            self.look, seen, once_more = "looking", self.v, False

        def work():
            nonlocal once_more
            try:
                once_more = self.check(images, numbers, seen) and self.unsure()
            finally:
                self.draft, self.look, self.stop = False, "wanted" if once_more and not self.stop else "done", False
        self.run(work)
        return True

    BLIND = False                                      # can it be checked without pictures, by its numbers
    POLISH = True                                      # is one that is right made prettier once

    def correct(self, why, images, numbers):
        """-> (instructions, question) for a quick correction"""
        text = self.WORDS.LOOKED.format(q=self.wish(), title=self.title, numbers=numbers or "none", code=self.code) + f"\n\nWHAT IS WRONG WITH IT, and has to be right now: {why}"
        return self.WORDS.LOOK, [*({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": i}} for i in images), {"type": "text", "text": text}]

    def unsure(self):
        """Is it to be looked at once more: after a quick correction, not after it was thought through."""
        return bool(self.found and self.checks < 2 and not self.rung)

    def check(self, images, numbers, seen):
        """A quick look at its own work: fine, a better version, or wrong. What is wrong is corrected quickly; when it is still wrong then, it is thought through. -> is there another version now"""
        self.checks += 1
        other = type(self)(**{k: getattr(self, k) for k in self.KEPT})                  # an answer of its own: one can talk to the simulation in the meantime
        self.lend(other, images)
        other.alive = lambda: not self.stop and self.v == seen
        step, asked = self.step(), self.WORDS.LOOKED.format(q=self.wish(), title=self.title, numbers=numbers or "none", code=self.code)
        content = [*({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": i}} for i in images), {"type": "text", "text": asked}] if images else asked
        r = other.ask(self.WORDS.CHECK if step else self.WORDS.LOOK, content)
        got = read(other.text, True)
        got["code"], self.found = clean_code(got["code"]), got["wrong"]
        if step and self.POLISH and self.checks < 2 and got["pass"] and not got["wrong"] and not r.get("error") and other.alive():
            r = other.ask(self.WORDS.LOOK, content)
            got = read(other.text, True)
            got["code"] = clean_code(got["code"])
        if r.get("error") or not other.alive() or got["pass"] and not got["code"] and not got["wrong"]:
            return False
        if got["wrong"] and step:
            if self.checks < 2:                        # a quick correction first
                other.text = ""
                r = other.ask(*self.correct(got["wrong"], images, numbers))
                better = read(other.text, True)
                better["code"] = clean_code(better["code"])
                if not r.get("error") and better["whole"] and 40 <= len(better["code"]) <= LONGEST_CODE and better["code"] != self.code:
                    return self.put(better, seen)
            self.draft = True
            return self.put(self.think(got["wrong"], step, seen, images, numbers), seen)
        return bool(got["whole"] and 40 <= len(got["code"]) <= LONGEST_CODE) and self.put(got, seen)

    def failed(self, message):
        self.status, self.message = "error", message

    def take(self, code):
        if self.code and self.code != code:
            self.before = [*self.before, self.code][-UNDO:]
        self.code, self.lines = code, code.count("\n") + 1
        self.v += 1

    def fix(self, message, line):
        """The room reported a mistake. Quick repairs come first; when they don't help, a brain that can think does. -> will it be tried"""
        with LOCK:
            step = self.step() if self.repairs >= self.QUICK else None
            if self.status != "live" or not step and self.repairs >= self.REPAIRS + self.rung:
                return False
            self.repairs += 1
            self.status = "fixing"
        rows = self.code.split("\n")
        where = f"\nIt happened in line {line}: {rows[line - 1].strip()[:200]}" if 0 < line <= len(rows) else ""

        def work():
            try:
                if step:
                    got = self.think(tidy(message, 1500) + where, step) or {"code": "", "whole": False}
                    self.title, self.say, self.tries = got.get("title") or self.title, got.get("say") or self.say, got.get("try") or self.tries
                else:
                    self.ask(self.WORDS.REPAIR, self.WORDS.BROKEN.format(message=tidy(message, 1500), where=where, code=self.code))
                    got = read(self.text, True)
                code = clean_code(got["code"])
                if len(code) >= 40 and (got["whole"] or code.count("\n") > .6 * self.lines) and not self.stop:
                    self.code, self.lines = code, code.count("\n") + 1        # the broken one is nothing to come back to
                    self.save()
            finally:
                self.stop = False
                self.v += 1                            # also when nothing usable came: then the same mistake is reported again, and the next step takes its turn
                self.status = "live"
        self.run(work)
        return True

    ANSWER_WITHIN = 20                                 # seconds that a request waits. After that the page asks how it stands, for as long as it takes, also one that was loaded anew

    def say_to(self, turn, q, controls, numbers):
        """heard(), without a request that has to stay open: a slow brain may take many minutes. turn: the page's own name for this sentence; the same one again is the same question. -> the answer, or {"working": True}"""
        with LOCK:
            t = self.told
            if not t or t["turn"] != turn:
                if self.status != "live" or t and not t["done"].is_set():
                    return {"say": "One moment, sir. I'm still working on it."}
                t = self.told = {"turn": turn, "q": q, "done": threading.Event(), "answer": {}}

                def work():
                    try:
                        t["answer"] = self.heard(q, controls, numbers)
                    except Exception as e:  # noqa: BLE001 - it says so on the stage
                        sys.stderr.write(f"[lab] {self.id}: {e.__class__.__name__}: {e}\n")
                        t["answer"] = {"error": f"Something went wrong there, sir ({e.__class__.__name__})."}
                    finally:
                        t["done"].set()
                threading.Thread(target=work, daemon=True, name="lab talk").start()
        return t["answer"] if t["done"].wait(self.ANSWER_WITHIN) else {"working": True}

    def heard(self, q, controls, numbers):
        """A sentence while it is on the stage. -> {"set", "say"} · {"say"} · {"changed"} · {"pass"} · {"error"}"""
        with LOCK:
            if self.status != "live":
                return {"say": "One moment, sir. I'm still working on it."}
            self.status, self.stop = "changing", False
        try:
            r = self.ask(self.WORDS.TALK, self.WORDS.NOW.format(title=self.title, controls=controls or "none", numbers=numbers or "none", code=self.code, before=" / ".join(self.talk[-4:]) or "nothing", q=q))
            if self.stop:
                return {"say": "Stopped, sir. It is as it was."}
            got = read(self.text, True)
            code = clean_code(got["code"]) if got["code"] is not None else ""
            if r.get("error"):
                return {"error": f"That didn't go through, sir: {r['error']}"}
            if got["pass"] and not (code or got["say"] or got["set"]):
                return {"pass": True}
            if got["code"] is not None:
                if len(code) < 40 or len(code) > LONGEST_CODE or not (got["whole"] or r.get("stop") != "max_tokens"):
                    return {"error": "I couldn't write that change, sir. It is as it was."}
                self.take(code)
                self.fresh()
                self.asks = [*self.asks, tidy(q, 160)][-12:]
            elif not (got["say"] or got["set"]):
                said = tidy(self.text, 400)                                # a small model may simply answer
                if not said or said.startswith("#"):
                    return {"error": "I didn't get that, sir. Once more, please?"}
                got["say"] = said
            self.talk = [*self.talk, tidy(q, 160)][-12:]
            self.save()
            return {"changed": bool(code), "set": got["set"], "say": got["say"], "v": self.v}
        finally:
            self.stop = False
            self.status = "live"

    def undo(self):
        with LOCK:
            if not self.before or self.status != "live":
                return False
            self.code = self.before.pop()
            self.lines = self.code.count("\n") + 1
            self.fresh()
            self.v += 1
        self.save()
        return True

    def run(self, work):
        def go():
            try:
                work()
            except Exception as e:  # noqa: BLE001 - it says so on the stage
                sys.stderr.write(f"[lab] {self.id}: {e.__class__.__name__}: {e}\n")
                self.failed(f"Something went wrong there, sir ({e.__class__.__name__}).") if not self.code else setattr(self, "status", "live")
        threading.Thread(target=go, daemon=True, name="lab").start()


# ================================================================ the shelf
def problem():
    if not os.path.isfile(ROOM):
        return "The Lab isn't on this server, sir."
    return workshop_link.problem()


def start(q, person=None, engine=None, of=None, **more):
    """-> (Sim, None) or (None, why not)"""
    of, q = of or Sim, tidy(q, 600)
    if not q:
        return None, f"{of.VERB} what, sir?"
    why = of.problem()
    if why:
        return None, why
    with LOCK:
        if sum(s.status == "writing" for s in of.OPEN.values()) >= 2:
            return None, of.TOO_MANY
        s = of(q=q, **more)
        s.person, s.engine, s.status = person, engine, "writing"
        remember(s)
    s.run(s.write)
    ready_link.follow(of.JOB or of.SEG, s)
    return s, None


def remember(s):
    s.OPEN[s.id] = s
    idle = [k for k, x in s.OPEN.items() if x.status in ("live", "error", "pass")]
    for k in idle[:max(0, len(s.OPEN) - KEEP_OPEN)]:
        if k != s.id:
            s.OPEN.pop(k)


def find(sim_id, of=None):
    of = of or Sim
    if not isinstance(sim_id, str) or not ID.fullmatch(sim_id):
        return None
    with LOCK:
        if sim_id in of.OPEN:
            return of.OPEN[sim_id]
        try:
            with open(os.path.join(of.place(), sim_id + ".json"), encoding="utf-8") as f:
                d = json.load(f)
            s = of(**d) if isinstance(d, dict) and d.get("code") and d.get("id") == sim_id else None
        except (OSError, ValueError, TypeError):
            return None
        if s:
            s.moved = 1
            remember(s)
        return s


def shelf(of=None):
    """The newest first."""
    of, out = of or Sim, []
    where = of.place()
    try:
        names = os.listdir(where)
    except OSError:
        names = []
    for name in names:
        if not re.fullmatch(r"[a-f0-9]{12}\.json", name):
            continue
        try:
            with open(os.path.join(where, name), encoding="utf-8") as f:
                d = json.load(f)
            out.append({"id": name[:-5], "title": tidy(d.get("title"), 60) or of.ONE.capitalize(), "q": tidy(d.get("q"), 160), "at": int(d.get("created") or 0), "by": tidy(d.get("brain_label"), 40),
                        "shot": os.path.isfile(os.path.join(where, name[:-5] + ".jpg"))})
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return sorted(out, key=lambda d: -d["at"])[:80]


def throw_away(sim_id, of=None):
    s = find(sim_id, of)
    if not s:
        return False
    s.stop = True
    with LOCK:
        s.OPEN.pop(sim_id, None)
    for ending in s.ENDINGS:
        try:
            os.remove(s.file(ending))
        except FileNotFoundError:
            pass
    return True


# ================================================================ the room
def room(code):
    """The page of the frame: the kit with three.js, the room, and the code as data (JSON without a "<", so nothing in it can end the script it stands in)."""
    page, kit = open(ROOM, encoding="utf-8").read(), open(workshop_link.STAGE_BUNDLE, encoding="utf-8").read()
    kit = kit.replace("</script", "<\\/script").replace("<!--", "<\\!--")
    if page.count("<!--STAGE-KIT-->") != 1 or page.count("<!--CODE-->") != 1:
        raise RuntimeError("workshop/lab.html has lost its markers")
    data = json.dumps(code).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    before, after = page.split("<!--STAGE-KIT-->")
    middle, end = after.split("<!--CODE-->")
    return f"{before}<script>{kit}\nwindow.__WORKSHOP_KIT=__WORKSHOP_KIT;</script>{middle}{data}{end}"


# ================================================================ the tool, for a wish that reaches the brain in other words
def _t_simulate(cfg, person, a):
    s, err = start(a.get("what"), person=person)
    if err:
        raise tools.ToolError(err)
    return {"ok": True, "say": "I'm writing the simulation, sir. It appears on the stage.", "simulation": s.id, "link": "/lab-open.html?id=" + s.id, "link_label": "Open the simulation in its own window"}


tools.register("simulate", "Write and run an interactive simulation in the Lab: something in nature, physics or technology that behaves by real rules and has sliders to play with ('simulate a double "
               "pendulum', 'a simulation of how tides work', 'what happens when two galaxies collide, show me'). Takes under a minute. NOT for objects to look at (workshop_build), apps (mission_start) or "
               "forecasts about sir's own life or money.",
               {"what": {"type": "string", "description": "what to simulate, in sir's words", "required": True}}, "act", _t_simulate, group="workshop", available=lambda cfg: ready(cfg),
               summary=lambda a: f"write a simulation: {a.get('what')}")
tools.group_words("workshop", r"simulat\w*|what happens (?:when|if)")


# ================================================================ module contract + routes
def ready(cfg=None):
    return os.path.isfile(ROOM) and workshop_link.ready(cfg)


def boot(cfg):
    CTX["cfg"] = cfg
    os.makedirs(folder(), exist_ok=True)
    print("  lab: " + ("ready" if ready(cfg) else "not ready: " + str(problem())), flush=True)


def status(cfg):
    return {"ready": ready(cfg), "saved": len(shelf())}


def _get(handler, seg, q, of=Sim):
    if seg == ["shelf"]:
        handler._json({f"{of.ONE}s": shelf(of), "ready": of.problem() is None,
                       "doing": [{"id": s.id, "title": s.title, "status": s.status} for s in list(of.OPEN.values()) if (s.status in ("writing", "fixing", "still", "filming") or s.status == "changing" and s.writes_code() or getattr(s, "draft", False)) and not s.stop and not s.exam]})
        return True
    if seg == ["writers"]:
        handler._json(writers(workshop_link._person({k: v[0] for k, v in q.items()}), of))
        return True
    if len(seg) != 2:
        return False
    what, s = seg[0], find(seg[1], of)
    if what not in (of.SEG, "shot") and (what != "w" or of is not Sim):
        return False
    if not s:
        handler._json({"error": f"I can't find that {of.ONE}, sir."}, 404)
    elif what == of.SEG:
        ready_link.looking(s)
        handler._json(s.news())
    elif what == "shot":
        try:
            workshop_link._send_picture(handler, open(s.file("jpg"), "rb").read())
        except OSError:
            handler._json({"error": "There is no such picture."}, 404)
    elif not workshop_link.stage_ready():
        handler._json({"error": workshop_link.problem()}, 503)
    else:
        page = room(s.code)
        workshop_link._send_page(handler, page, sealed.policy(POLICY, page))
    return True


def _post(handler, seg, p, of=Sim):
    if seg == ["new"]:
        s, err = start(p.get("q"), person=p["person"], engine="local" if p.get("engine") == "local" else None, of=of)       # a paid brain writes only for somebody who has chosen it (pick)
        handler._json({"error": err} if err else s.news())
        return True
    if seg == ["writers"]:
        ok, b = pick(p.get("brain"), of, p.get("force") is True), ((CTX["cfg"] or {}).get("brains") or {}).get(tidy(p.get("brain"), 60))
        handler._json({"ok": ok, "refused": "" if ok or not b else brainshelf.refused(b, of.JOB), **writers(p["person"], of)})
        return True
    if len(seg) != 3 or seg[0] != of.SEG:
        return False
    s, what = find(seg[1], of), seg[2]
    if not s:
        handler._json({"error": f"I can't find that {of.ONE}, sir."}, 404)
        return True
    s.person = s.person or p["person"]
    if what == "say":
        text = tidy(p.get("text"), 500)
        turn, more = tidy(p.get("turn"), 40), (text, tidy(p.get("controls"), 1500), tidy(p.get("numbers"), 600))
        answer = {"error": "Change what, sir?"} if not text else s.say_to(turn, *more) if turn else s.heard(*more)      # without a turn it is a page from before 2.5.0: that one waits
    elif what == "fix":
        line = p.get("line")
        answer = {"trying": s.fix(p.get("message"), line if isinstance(line, int) and not isinstance(line, bool) else 0)}
    elif what == "look":
        pictures = [stage_shelf.unb64(i) for i in (p.get("images") if isinstance(p.get("images"), list) else [])[:2]]
        good = [base64.b64encode(b).decode() for b in pictures if b[:3] == b"\xff\xd8\xff" and len(b) <= 1_500_000]
        answer = {"looking": (s.harder if p.get("harder") is True else s.look_again)(good, tidy(p.get("numbers"), 600))}
    elif what == "undo":
        answer = {"ok": s.undo(), "v": s.v}
    elif what == "stop":
        s.stop = s.status != "live" or s.look == "looking"      # nothing to stop: then nothing is kept from what comes later
        answer = {"ok": True}
    elif what == "delete":
        answer = {"ok": throw_away(s.id, of)}
    elif what == "shot":
        data = stage_shelf.unb64(p.get("image"))
        ok = data[:3] == b"\xff\xd8\xff" and len(data) <= 2_000_000 and os.path.isfile(s.file())
        if ok:
            with open(s.file("jpg"), "wb") as f:
                f.write(data)
        answer = {"ok": ok}
    else:
        answer = s.post(what, p)
        if answer is None:
            return False
    handler._json(answer)
    return True


def handle(handler, method, raw_path, payload, name="lab", of=Sim):
    u = urllib.parse.urlsplit(raw_path)
    seg = [x for x in u.path.split("/") if x]
    if len(seg) < 2 or seg[0] != name:
        return False
    if method == "GET":
        return _get(handler, seg[1:], urllib.parse.parse_qs(u.query), of)
    if method != "POST":
        return False
    p = dict(payload or {})
    off = tools.switched_off(CTX["cfg"] or {}, "workshop", what=tidy(p.get("q"), 100) if seg[1:] == ["new"] else None)
    if off:
        handler._json({"error": off})
        return True
    p["person"] = workshop_link._person(p)
    return _post(handler, seg[1:], p, of)
