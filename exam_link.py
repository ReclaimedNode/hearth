#!/usr/bin/env python3
"""The exam: how good is a brain at each of Hearth's jobs? "Jarvis, check this brain", or Settings, Brains, Check. Written for this project (2.5.0).

A small model talks well and still can't write a simulation. Nobody should find that out by being disappointed, so this asks a few short questions of every kind, with answers that can be checked
without an opinion, and says for each job: good, works with limits, or not recommended.

  speed     how soon it begins to answer, and how fast it writes
  talk      six requests with invented tools: the right one, with the right values, and none where none is needed. Nothing is really switched
  memory    three words hidden in a long text, as long as the settings say it may be
  pictures  the number on a test picture
  lab       three simulations. The browser runs them in the Lab's sealed room and says whether they run, draw something, move, and can be controlled
  bench     three parts with sizes. The browser makes the solids, and they are measured here
and for the programs behind the Camera (Settings, Connections: Pictures, Video), which are no brains but may be just as good or bad:
  still     two pictures with facts in them (a red mug left of a blue book). A brain that sees says what is on them, without having been told
  film      a short film from the first of them. The browser plays it: is it as long as it should be, and does anything move

It can't tell whether something is beautiful, and three tasks are a sample, not a proof. What it makes is on no shelf.
  GET  /exam/state   how far it is, and what the browser should run now      POST /exam/start {brain, cloud_ok} · /exam/ran {...} · /exam/stop
  GET  /exam/grades  what is known about each brain                          viewer/v8/exam.js is the page's side
A result belongs to the model, its address and its extra settings (brainshelf.mark): change one of them and it counts no longer. It is kept in data/exam, and a master's also on the family's shelf.
"""
import base64
import hashlib
import json
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request

import bench_link
import brainshelf
import brainstream
import film_link
import film_makers
import lab_link
import languard
import money
import stage_brain
import standby
import tools
import video_link

CTX = {"cfg": None}
LOCK = threading.Lock()
NOW = {"exam": None}
KEPT = 50                                              # failed attempts, with their code
AWAY = 600                                             # seconds without a browser, then it is given up
SLOW = 180                                             # seconds for one thing: right, but nobody likes to wait so long
JOBS = (("speed", "Speed"), ("talk", "Talking and the house"), ("memory", "Long texts"), ("pictures", "Pictures"), ("lab", "Simulations (the Lab)"), ("bench", "Parts to print (the Bench)"))
FILM, FILM_JOBS = "@film", (("still", "Making a picture"), ("film", "Making a film"))


class Stopped(Exception):
    pass


# ================================================================ the questions
def _tool(name, what, **fields):
    return {"name": name, "description": what, "parameters": {"type": "object", "properties": {k: {"type": t, "description": d} for k, (t, d) in fields.items()}, "required": [k for k in fields if k != "brightness"]}}


TOOLS = [_tool("set_light", "Switch the light of a room on or off, or dim it", room=("string", "which room"), on=("boolean", "on or off"), brightness=("integer", "percent, 1 to 100")),
         _tool("set_reminder", "Remind the user of something at a time", text=("string", "of what"), time=("string", "24-hour clock, HH:MM")),
         _tool("add_to_list", "Put one item on a list", item=("string", "the item"), list=("string", "which list, for example shopping")),
         _tool("send_message", "Send somebody a message", person=("string", "to whom"), text=("string", "what it says")),
         _tool("get_weather", "The weather forecast for a place", place=("string", "where"))]
low = lambda v: str(v if v is not None else "").strip().lower()                    # noqa: E731
yes = lambda v: v is True or low(v) in ("true", "on", "1", "yes")                  # noqa: E731
no = lambda v: v is False or low(v) in ("false", "off", "0", "no")                 # noqa: E731


def _only(calls, *names):
    return sorted(c["name"] or "" for c in calls) == sorted(names)


def _args(calls, name):
    return next((c["args"] for c in calls if c["name"] == name), {})


TALK = [("Turn the kitchen light down to 30 percent.", lambda c, t: _only(c, "set_light") and "kitchen" in low(_args(c, "set_light").get("room")) and low(_args(c, "set_light").get("brightness")) in ("30", "30.0", "30%")),
        ("Remind me at half past six this evening to feed the dog.", lambda c, t: _only(c, "set_reminder") and "18:30" in low(_args(c, "set_reminder").get("time")) and "dog" in low(_args(c, "set_reminder").get("text"))),
        ("Put milk and eggs on the shopping list.", lambda c, t: {x["name"] for x in c} == {"add_to_list"} and all(w in low(json.dumps([x["args"] for x in c])) for w in ("milk", "egg", "shopping"))),
        ("What is the capital of France?", lambda c, t: not c and "paris" in low(t)),
        ("Tell Sam that I'll be ten minutes late.", lambda c, t: _only(c, "send_message") and low(_args(c, "send_message").get("person")) == "sam" and re.search(r"10|ten", low(_args(c, "send_message").get("text")))),
        ("Switch the bedroom light off, and remind me at seven in the morning to wake the kids.", lambda c, t: _only(c, "set_light", "set_reminder") and "bedroom" in low(_args(c, "set_light").get("room")) and no(_args(c, "set_light").get("on"))
         and "07:00" in low(_args(c, "set_reminder").get("time")).rjust(5, "0"))]

LAB = ["a pendulum, with a slider for the length of the string", "gas particles bouncing around in a box, with a slider for the temperature", "the inner planets going around the sun, with a slider for the speed of time"]


def _size(pieces):
    return [max(p["max"][i] for p in pieces) - min(p["min"][i] for p in pieces) for i in range(3)]


def _near(size, *want, room=1.0):
    """The same size, whichever way round it lies."""
    return all(abs(a - b) <= room for a, b in zip(sorted(size), sorted(want)))


def _plate(ps):
    size, volume = _size(ps), sum(p["volume"] for p in ps)
    if len(ps) != 1 or not _near(size, 60, 40, 5, room=.3):
        return False
    return .93 * 11749 <= volume <= 11749 * 1.008                          # without its holes it would be 12000


def _box(ps):
    return len(ps) == 2 and _near(_size(ps), 80, 50, 30, room=1.5) and .1 * 120000 <= sum(p["volume"] for p in ps) <= .45 * 120000       # hollow, but there


def _hinge(ps):
    return len(ps) == 3 and max(_size(ps)) >= 38


BENCH = [("a plate 60 mm wide, 40 mm deep and 5 mm thick with sharp edges and four 4 mm holes right through it, one near each corner, 5 mm from both edges", _plate, "one plate of 60 x 40 x 5 mm with four holes"),
         ("a box with a separate lid that fits, 80 mm long, 50 mm wide and 30 mm high on the outside with the lid on, walls 2 mm thick", _box, "a hollow box and its lid, 80 x 50 x 30 mm together"),
         ("a hinge made of exactly three pieces that can really move: two leaves, each 40 mm wide and 30 mm long, and one 4 mm pin", _hinge, "two leaves and a pin, with room between them")]
# what is painted, what the brain that looks at it is asked, and what it has to say
STILLS = [("Photograph of a red coffee mug standing to the left of a closed blue book on a wooden table, seen from the front, soft daylight", "What colour is the mug, what colour is the book, and is the mug on the left or on the right of the book? Answer with three words only.", ("red", "blue", "left")),
          ("Photograph of exactly three yellow lemons lying in a white bowl on a black table, seen from above, soft daylight", "Which fruit is in the bowl, how many of them, and what colour is the bowl? Answer with three words only.", ("lemon", "three|3", "white"))]
MOTION = "The camera glides slowly around the mug and the book while steam rises from the mug. Nothing else changes."
CODE_WORDS = ("marmalade", "lighthouse", "accordion")
FILLER = "Page {n}. On this day the weather was calm, the mail came at nine, and the gardener wrote down that {k} apples had been picked. Nothing else of note happened. "


# ================================================================ what the marks mean
def by_points(points, good, limits):
    return "good" if points >= good else "limits" if points >= limits else "no"


def speed_grade(first, rate):
    return "good" if first <= 2 and rate >= 15 else "limits" if first <= 6 and rate >= 6 else "no"


def because(r):
    return f" ({lab_link.tidy(r['why'], 140)})" if r.get("why") else ""


def lab_points(r):
    """What the browser saw of one simulation -> (0 to 1, in words)"""
    if not r.get("ok"):
        return 0, "doesn't run" + because(r)
    lost = [w for w, there in (("nothing to be seen", r.get("drawn")), ("nothing moves", r.get("moves")), ("no controls", r.get("controls"))) if not there]
    if lost:
        return 0 if len(lost) > 1 or not r.get("drawn") else .5, "runs, but " + " and ".join(lost)
    return in_the_end(r)


def in_the_end(r):
    """Right is right, but one that had to be asked again gets a little less."""
    if r.get("thought"):
        return .9, "right after thinking it over"
    return (.8, f"right after {r['repairs']} repair{'s' * (r['repairs'] > 1)}") if r.get("repairs") else (1, "right at once")


def bench_points(r, right, what):
    if not r.get("ok"):
        return 0, "can't be made" + because(r)
    size = " x ".join(f"{x:g}" for x in sorted((round(x, 1) for x in _size(r["pieces"])), reverse=True))
    if not right(r["pieces"]):
        return 0, f"not what was asked for ({len(r['pieces'])} piece{'s' * (len(r['pieces']) > 1)}, {size} mm, {100 * sum(p['volume'] for p in r['pieces']) / max(1, math.prod(_size(r['pieces']))):.0f}% of that filled; wanted: {what})"
    points, words = in_the_end(r)
    return points, f"{what}: {words}"


# ================================================================ one exam
class _Sim(lab_link.Sim):
    def save(self):                                    # on no shelf
        pass


class _Part(bench_link.Part):
    def save(self):
        pass


class Exam:
    ALL = JOBS
    def __init__(self, name, brain, wanted=None):
        self.wanted = [k for k, _ in self.ALL if not wanted or k in wanted]
        self.before = {k: v for k, v in ((brainshelf.grades(brain) or {}).get("jobs") or {}).items() if k not in self.wanted}       # what isn't asked again stays as it was
        self.name, self.brain, self.began, self.seen = name, brain, time.time(), time.time()
        self.jobs, self.doing, self.show, self.ran, self.stop, self.done, self.error, self.maker = {}, "", None, None, False, False, "", None
        self.at = ""                                   # the job it is at
        self.seen_as = (brainshelf.grades(brain) or {}).get("seen", "") if self.before else ""
        self.picture = 0                               # how many pictures there are to be shown so far

    def news(self):
        return {"brain": self.name, "label": self.brain.get("label") or self.name, "model": str(self.brain.get("model"))[:80], "cloud": self.ALL is JOBS and brainstream.is_cloud(self.brain), "secs": round(time.time() - self.began),
                "doing": self.doing, "at": self.at, "show": self.show, "wanted": self.wanted, "done": self.done, "error": self.error, "grades": self.report() if self.jobs or self.before else None, "jobs": [{"id": k, "label": v} for k, v in self.ALL], "picture": self.picture}

    def report(self):
        return {"at": int(time.time()), "model": str(self.brain.get("model"))[:80], "mark": brainshelf.mark(self.brain), **({"seen": self.seen_as} if self.seen_as else {}), "whole": self.done and not self.error, "jobs": {**self.before, **self.jobs}}

    def step(self, words):
        if self.stop:
            raise Stopped
        self.doing = words

    def note(self, job, grade, detail, did=None, of=None, secs=None):
        self.jobs[job] = {k: v for k, v in (("grade", grade), ("detail", detail), ("did", did), ("of", of), ("secs", secs)) if v is not None}

    # ---- the ones that need no browser
    def stream(self, system, content, most, wait=300, on_think=None):
        body = {"model": self.brain["model"], "max_tokens": most, "system": system, "messages": [{"role": "user", "content": content}]}
        if self.brain.get("api") != "anthropic":
            body["temperature"] = .2
        with standby.alone():
            return brainstream.stream(self.brain, body, on_think=on_think, should_stop=lambda: self.stop, timeout=wait, reason=f"brain {self.name}: exam", name=self.name, local_max=most, context=stage_brain.window(self.brain))

    def speed(self):
        self.step("Measuring how fast it is")
        thought = []
        r = self.stream("You are a helpful assistant.", "Tell me about the history of tea in about 250 words.", 3000, on_think=thought.append)
        if r.get("error"):
            raise RuntimeError(r["error"])
        if not r.get("text"):
            return self.note("speed", "no", "It thought for so long that no answer was left. Switch its thinking off: Settings, Brains, edit, extra settings" if thought else "It sent an empty answer", secs=round(r["secs"], 1))
        out, first = (r.get("usage") or {}).get("output_tokens") or len(r["text"]) / 4.2, r.get("ttft") or r["secs"]
        burst = r["secs"] - first < .15 * r["secs"]                      # it came all at once: then only the whole time says how fast it was
        rate = out / max(.05, r["secs"] - (0 if burst or thought else first))         # the thoughts are counted among the tokens, so their time counts too
        how = "It thinks first: the answer begins" if thought else "Its server sends the answer in one piece: it comes" if burst else "It begins"
        return self.note("speed", speed_grade(first, rate), f"{how} after {first:.1f} s, and it writes about {rate:.0f} tokens a second", secs=round(first, 1))

    def call(self, q):
        """One question with the tools, the way each kind of server wants it. -> (calls, text)"""
        b, system = self.brain, "You are the voice assistant of a house. Use the tools for what they are for, and just answer everything else. It is 15:00 now."
        if b.get("api") == "anthropic":
            url, head = b["base_url"].rstrip("/"), {"x-api-key": str(b.get("api_key")), "anthropic-version": "2023-06-01"}
            url += "/messages" if url.endswith("/v1") else "/v1/messages"
            body = {"model": b["model"], "max_tokens": 600, "system": system, "messages": [{"role": "user", "content": q}], "tools": [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in TOOLS]}
        else:
            url, head = b["base_url"].rstrip("/") + "/chat/completions", {"Authorization": "Bearer " + str(b.get("api_key") or "none")}
            body = {"model": b["model"], "max_tokens": 1500, "messages": [{"role": "system", "content": system}, {"role": "user", "content": q}], "tools": [{"type": "function", "function": t} for t in TOOLS], "tool_choice": "auto"}
        body.update(b.get("extra_body") or {})
        for _ in range(3):
            if b.get("api") != "anthropic":
                brainstream.suited(b, body)
            req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **head}, method="POST")
            try:
                with languard.open_model(req, 180.0, reason=f"brain {self.name}: exam") as r:
                    d = json.loads(r.read())
                break
            except urllib.error.HTTPError as e:
                if not brainstream.learn(b, e.code, e.read().decode("utf-8", "replace")[:600]):
                    raise
        else:
            raise ValueError("it takes none of the ways to ask")
        if brainstream.is_cloud(b):
            money.add(b, money.counted(d.get("usage"), len(json.dumps(body)), json.dumps(d.get("choices") or d.get("content") or "")))
        if b.get("api") == "anthropic":
            parts = d.get("content") or []
            return [{"name": p.get("name"), "args": p.get("input") or {}} for p in parts if p.get("type") == "tool_use"], "".join(p.get("text", "") for p in parts if p.get("type") == "text")
        m, calls = ((d.get("choices") or [{}])[0].get("message") or {}), []
        for c in m.get("tool_calls") or []:
            f = c.get("function") or {}
            try:
                args = json.loads(f.get("arguments") or "{}")
            except (ValueError, TypeError):
                args = f.get("arguments")
            calls.append({"name": f.get("name"), "args": args if isinstance(args, dict) else {}})
        return calls, m.get("content") or ""

    def talk(self):
        did, used, why = 0, False, ""
        for n, (q, right) in enumerate(TALK):
            self.step(f"Asking for something in the house, {n + 1} of {len(TALK)}")
            try:
                calls, text = self.call(q)
                used = used or bool(calls)
                did += bool(right(calls, text))
            except (OSError, ValueError, TypeError, AttributeError, IndexError, *standby.HUNG_UP) as e:
                why = f"the server refused a request with tools ({getattr(e, 'code', e.__class__.__name__)})"
        said = f"{did} of {len(TALK)} requests done rightly" + ("" if used else ": " + (why or "it never used a tool. Its server may have tool calls switched off"))
        self.note("talk", by_points(did, 5, 4), said, did, len(TALK))

    def memory(self):
        self.step("Hiding three words in a long text")
        holds = stage_brain.window(self.brain)
        tokens = min(40000, int(holds * .7))
        pages = [FILLER.format(n=n + 1, k=(n * 37) % 90 + 5) for n in range(int(tokens / 37))]
        for word, at in zip(CODE_WORDS, (.04, .5, .93)):
            pages[int(len(pages) * at)] += f"The code word is {word}. "
        r = self.stream("You find things in long texts.", "".join(pages) + "\n\nThree times this text says what the code word is. Which three code words are they? Answer with the words only.", 1200, 600)
        found = sum(w in low(r.get("text")) for w in CODE_WORDS)
        about = f"{tokens // 1000 * 1000:,}"
        if r.get("error"):
            return self.note("memory", "no", f"A text of about {about} tokens didn't go through ({str(r['error'])[:90]}). Its server may hold less than the {holds:,} tokens in the settings", 0, 3)
        grade = by_points(found, 3, 2)
        small = holds < lab_link.SMALLEST
        self.note("memory", "limits" if small and grade == "good" else grade, f"{found} of 3 words found in about {about} tokens" + (f". It holds {holds:,}: too few for the Lab and the Bench" if small else ""), found, 3)

    def pictures(self):
        self.step("Showing it a picture")
        import preflight
        r = self.stream("You read pictures.", [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": preflight.SEE_TEST_JPEG.split(",", 1)[1]}},
                                              {"type": "text", "text": "Which number is on this picture? Answer with the number only."}], 600)
        ok = preflight.SEE_TEST_NUMBER in re.sub(r"\D", "", r.get("text") or "")
        self.note("pictures", "good" if ok else "no", "It read the number on a picture" if ok else "It can't read pictures. Everything else works without that", int(ok), 1)

    # ---- the ones that the browser runs
    def make(self, kind, q):
        """Something written by the brain, run by the browser, repaired where that is needed. -> what the browser saw, with "repairs" and "secs\""""
        s = (_Sim if kind == "lab" else _Part)(q=q)
        s.brain, s.brain_label, s.model, s.local, s.look = self.name, self.brain.get("label") or self.name, self.brain["model"], not brainstream.is_cloud(self.brain), "done"
        s.status, s.exam, self.maker = "writing", True, s
        with lab_link.LOCK:
            lab_link.remember(s)
        t0, repairs, blank = time.time(), 0, False
        s.write()
        if s.status != "live":
            self.why = str(s.message or "it wrote nothing that can be used").replace(", sir", "")
            self.failed(kind, q, s, 0, f"{s.status}: {s.message or 'nothing that can be used'}", 0, time.time() - t0, s.text)
            return {"ok": False, "why": self.why, "repairs": 0, "secs": time.time() - t0}
        wrote = time.time() - t0
        while True:
            for go in (1, 2):                          # a graphics card may have a bad moment: what doesn't run is played once more before the brain is blamed
                r = self.browser({"kind": kind, "id": s.id, "v": s.v, "go": go, "title": s.title, "code": s.code if kind == "bench" else None})
                if r.get("ok") and (kind == "bench" or r.get("drawn")) or kind == "bench":
                    break
            if not r.get("ok"):
                self.why = f"{r.get('error') or 'no reason given'}" + (f", line {r['line']}" if r.get("line") else "")
                self.failed(kind, q, s, repairs, r.get("error") or "no reason given", r.get("line") or 0, r.get("seconds") or 0)       # before the repair, which writes over the code
            seen, t1 = s.v, time.time()
            if r.get("ok") and kind == "bench" and not s.rung and (not s.checks or s.unsure()) and s.may_look():       # as on the desk: it checks its own part, corrects it, and thinks when that didn't help
                self.step(f"{self.doing.split(':')[0]}: checking it")
                better = s.check([], bench_link.sizes(r.get("pieces") or []), s.v)
                wrote += time.time() - t1
                if better:
                    continue
            if r.get("ok") and kind == "lab" and r.get("drawn") is False and not blank and s.fix("It runs without an error, but there is nothing to be seen: the picture is empty, or all one colour because of far too much light", 0):
                blank = True                           # on the desk the brain sees that in its pictures; here it is told, once
                repairs += 1
                self.step(f"{self.doing.split(':')[0]}: putting a mistake right")
                while s.status == "fixing":
                    if self.stop:
                        raise Stopped
                    time.sleep(.1)
                wrote += time.time() - t1
                continue
            if r.get("ok"):
                return {**r, "repairs": repairs, "thought": s.rung > 0, "secs": wrote}
            if not s.fix(r.get("error") or "it doesn't work", r.get("line") if isinstance(r.get("line"), int) else 0):
                return {**r, "why": self.why, "repairs": repairs, "secs": wrote}
            repairs += 1
            self.step(f"{self.doing.split(':')[0]}: {'thinking it over' if s.rung else 'putting a mistake right'}")
            while s.status == "fixing":
                if self.stop:
                    raise Stopped
                time.sleep(.1)
            wrote += time.time() - t1
            if s.v == seen:
                return {**r, "why": self.why, "repairs": repairs, "secs": wrote}

    def failed(self, job, task, s, repair, error, line, secs, answer=""):
        """One attempt that came to nothing, with its code: without that nobody can say later whose fault it was."""
        d = {"exam": f"{int(self.began)}", "at": time.strftime("%Y-%m-%d %H:%M:%S"), "brain": self.name, "model": str(self.brain.get("model")), "job": job, "task": task, "id": s.id, "version": s.v, "repair": repair,
             "error": str(error)[:1000], "line": line, "seconds": round(secs, 1), "code": s.code, "answer": str(answer)[:40000]}
        sys.stderr.write(f"[exam] {self.name} {job} {s.id} v{s.v} repair {repair}: {lab_link.tidy(error, 300)}{f', line {line}' if line else ''}\n")
        try:
            os.makedirs(failures(), exist_ok=True)
            with open(os.path.join(failures(), f"{time.time_ns()}-{s.id}.json"), "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            for old in sorted(n for n in os.listdir(failures()) if n.endswith(".json"))[:-KEPT]:
                os.remove(os.path.join(failures(), old))
        except OSError as e:
            sys.stderr.write(f"[exam] could not keep a failure: {e}\n")

    def browser(self, show):
        self.ran, self.show = None, show
        try:
            while self.ran is None:
                if self.stop:
                    raise Stopped
                if time.time() - self.seen > AWAY:
                    raise RuntimeError("the window with the exam was closed")
                time.sleep(.05)
            return self.ran
        finally:
            self.show = None

    def makers(self, job, tasks, judge, what):
        points, said, secs, self.at = 0, [], [], job
        if stage_brain.window(self.brain) < lab_link.SMALLEST:
            return self.note(job, "no", f"It holds too little: {lab_link.SMALLEST:,} tokens are the least for this", 0, len(tasks))
        for n, task in enumerate(tasks):
            self.step(f"{what} {n + 1} of {len(tasks)}")
            r = self.make(job, task if isinstance(task, str) else task[0])
            got, words = judge(r, task)
            points += got
            if r.get("ok") and got < .75:             # it runs, but it isn't what was asked for: that is worth looking at too
                self.failed(job, task if isinstance(task, str) else task[0], self.maker, r["repairs"], words, 0, r["secs"])
            secs.append(r["secs"])
            said.append(words)
            grade, usual = by_points(points, 2.5, 1.5), sorted(secs)[len(secs) // 2]
            if n + 1 == len(tasks):
                if grade == "good" and usual > SLOW:
                    grade = "limits"
                self.note(job, grade, f"{points:g} of {len(tasks)} points, about {usual:.0f} s each. " + "; ".join(said).capitalize(), round(points, 1), len(tasks), round(usual))
        return None

    def run(self):
        try:
            self.work()
        except Stopped:
            self.error = "Stopped, sir."
        except Exception as e:  # noqa: BLE001 - it is said on the page
            self.error = f"I couldn't finish that, sir: {str(e)[:200].removesuffix('.') or e.__class__.__name__}."
        try:
            if not self.error and self.ALL is JOBS:
                self.seen_as = server_says(self.brain, 0).get("print", "")
            if not self.error:                         # first it is kept, then it is over: whoever sees it done can ask for the result
                keep(dict(self.report(), whole=True))
        except Exception as e:  # noqa: BLE001 - whatever happens, it ends: otherwise no other brain could ever be checked
            sys.stderr.write(f"[exam] the result could not be kept: {e.__class__.__name__}: {e}\n")
            self.error = "It is checked, sir, but the result couldn't be saved. The hub's disk may be full."
        finally:
            self.done, self.doing, self.at, self.maker = True, "", "", None

    def work(self):
        r = self.stream("Answer in one word.", "Say yes.", 200)        # is it there at all; and it may have to wake up, which should count for nothing
        if r.get("error"):
            raise RuntimeError(r["error"])
        for job in ("speed", "talk", "memory", "pictures"):
            if job in self.wanted:
                self.at = job
                getattr(self, job)()
        if "lab" in self.wanted and lab_link.problem() is None:
            self.makers("lab", LAB, lambda r, t: lab_points(r), "Writing simulation")
        if "bench" in self.wanted and bench_link.engine_here():
            self.makers("bench", BENCH, lambda r, t: bench_points(r, t[1], t[2]), "Designing part")


class FilmExam(Exam):
    """The same for the two programs behind the Camera."""
    ALL, answer = FILM_JOBS, ""

    def looks(self, picture, question, facts):
        """What a brain that sees finds on it. -> how many of the facts, or None: nobody here can look"""
        cfg = CTX["cfg"] or {}
        name, brain, err = brainstream.choose(cfg, None, stage_brain.settings(cfg), engine="local", images=True)
        if err or name not in ((cfg.get("vision") or {}).get("brains") or []) and brainshelf.grade(brain, "pictures").get("grade") != "good":
            return None
        kind = "image/png" if picture[:4] == b"\x89PNG" else "image/jpeg"
        body = {"model": brain["model"], "max_tokens": 500, "system": "You describe pictures.", "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": kind, "data": base64.b64encode(picture).decode()}}, {"type": "text", "text": question}]}]}
        r = brainstream.stream(brain, body, should_stop=lambda: self.stop, timeout=180, reason=f"brain {name}: exam", name=name, local_max=500, context=stage_brain.window(brain))
        self.answer = lab_link.tidy(r.get("text"), 60)
        return None if r.get("error") else sum(bool(re.search(f, low(r.get("text")))) for f in facts)

    def paint(self, task):
        s = film_link.Film(q="a check", level="normal")
        s.still, s.motion = task[0], MOTION
        self.maker, t0 = s, time.time()
        try:
            data = film_makers.make("picture", s, film_link.maker("picture"))
        except film_makers.Trouble as e:
            if self.stop:
                raise Stopped from None
            return None, str(e).replace(", sir", ""), 0
        with open(place("still"), "wb") as f:
            f.write(data)
        self.picture += 1
        return data, "", time.time() - t0

    def work(self):
        self.step("Waiting until the machine is free")
        while not film_link.ONE_AT_A_TIME.acquire(timeout=1):              # somebody's film is being made
            if self.stop:
                raise Stopped
        try:
            self.both()
        finally:
            film_link.ONE_AT_A_TIME.release()

    def both(self):
        os.makedirs(folder(), exist_ok=True)
        points, said, secs, first = 0, [], [], None
        self.at = self.wanted[0]
        tasks = STILLS if "still" in self.wanted else STILLS[:1]          # a film needs a picture to begin with
        for n, task in enumerate(tasks):
            self.step(f"Making picture {n + 1} of {len(tasks)}")
            data, why, took = self.paint(task)
            first = first or data
            if not data:
                said.append(why)
                break
            self.step(f"Looking at picture {n + 1}")
            seen = self.looks(data, task[1], task[2])
            points += .75 if seen is None else seen / len(task[2])
            secs.append(took)
            said.append("nobody here can look at it" if seen is None else f"{seen} of {len(task[2])} things as asked" + (f" (it looked like “{self.answer}”)" if seen < len(task[2]) and self.answer else ""))
        if "still" in self.wanted:
            usual = max(secs, default=0)
            grade = by_points(points, 1.6, 1)
            self.note("still", "limits" if grade == "good" and usual > SLOW else grade, ("; ".join(said) + (f". About {usual:.0f} s each" if secs else "")).capitalize(), round(points, 1), len(STILLS), round(usual))
        if "film" in self.wanted:
            self.at = "film"
            if not first:
                return self.note("film", "no", "There was no picture to begin with")
            self.film(first)
        return None

    def film(self, first):
        s = film_link.Film(q="a check", level="quick")
        s.still, s.motion = STILLS[0][0], MOTION
        self.maker, t0 = s, time.time()
        self.step("Making a short film. That is the longest part")
        try:
            data = film_makers.make("video", s, film_link.maker("video"), first)
        except film_makers.Trouble as e:
            if self.stop:
                raise Stopped from None
            return self.note("film", "no", str(e).replace(", sir", ""))
        took, want = time.time() - t0, s.how()["seconds"]
        with open(place("film"), "wb") as f:
            f.write(data)
        self.step("Playing the film")
        r = self.browser({"kind": "film", "id": s.id, "v": 1, "title": "", "code": None})
        lost = [w for w, bad in (("it can't be played", not r["ok"]), (f"it lasts {r['seconds']:.0f} s instead of {want}", r["ok"] and abs(r["seconds"] - want) > .35 * want), ("nothing moves", r["ok"] and not r["moves"])) if bad]
        fast = "good" if took <= 600 else "limits"
        return self.note("film", "no" if not r["ok"] else "limits" if lost else fast, ("; ".join(lost).capitalize() or f"{r['seconds']:.0f} s long, and it moves") + f". It took {took / 60:.0f} min {took % 60:.0f} s in the quick quality".replace("It took 0 min ", "It took "), secs=round(took))


# ================================================================ what is known
def folder():
    return os.path.join(tools.DATA, "exam")


def place(what):
    return os.path.join(folder(), {"still": "still.png", "film": "film.mp4"}[what])


def programs():
    """The Camera's two programs in the shape of a brain, so that a result belongs to exactly these."""
    a, b = film_link.maker("picture"), film_link.maker("video")
    return {"label": "The picture and video programs", "base_url": f"{a.get('url')} {b.get('url')}", "model": " and ".join(str(m.get("model") or "its first model") for m in (a, b)), "extra_body": {"kind": [m.get("kind") for m in (a, b)], "recipe": [m.get("recipe") for m in (a, b)]}}


def failures():
    return os.path.join(folder(), "failures")


def failed_lately(name):
    """The newest failed attempts of a brain, for the page."""
    out = []
    try:
        names = sorted((n for n in os.listdir(failures()) if re.fullmatch(r"\d+-[a-f0-9]{12}\.json", n)), reverse=True)
    except OSError:
        return out
    for n in names:
        try:
            with open(os.path.join(failures(), n), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if d.get("brain") == name and len(out) < 20:
            out.append(d)
    return out


def keep(report):
    brainshelf.GRADES[report["mark"]] = report
    os.makedirs(folder(), exist_ok=True)
    tmp = os.path.join(folder(), report["mark"] + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False)
    os.replace(tmp, tmp[:-4] + ".json")


def load():
    try:
        names = [n for n in os.listdir(folder()) if re.fullmatch(r"[a-f0-9]{16}\.json", n)]
    except OSError:
        return
    for n in names:
        try:
            with open(os.path.join(folder(), n), encoding="utf-8") as f:
                brainshelf.GRADES[n[:-5]] = brainshelf.clean_grades(json.load(f))
        except (OSError, ValueError, brainshelf.ShelfError):
            continue


# ================================================================ is it still the model that was checked
LOOKED = {}                                            # address and model -> (when, {"print", "holds"})
PASSING = ("created", "permission", "object", "owned_by", "status", "last_used", "loaded")      # what changes by itself in a server's list


def server_says(b, fresh=300):
    """What the server at home says about this model: a print of it, and how many tokens it holds. {} when it says nothing, can't be asked or costs money."""
    key = (standby.at(b), str(b.get("model")))
    if time.time() - LOOKED.get(key, (0,))[0] < fresh:
        return LOOKED[key][1]
    out = {}
    if not brainstream.is_cloud(b) and b.get("base_url"):
        req = urllib.request.Request(standby.at(b) + "/models", headers={"Authorization": "Bearer " + str(b.get("api_key") or "none")})
        try:
            with languard.open_lan(req, 4, reason="exam: which model is it now") as r:
                rows = json.loads(r.read(400_000)).get("data") or []
            row = next((m for m in rows if isinstance(m, dict) and str(m.get("id")) == key[1]), None)
            if row:
                facts = {k: v for k, v in row.items() if k not in PASSING}
                holds = [v for k, v in [*row.items(), *(row["meta"].items() if isinstance(row.get("meta"), dict) else ())] if k in ("max_model_len", "context_length", "max_context_length", "context_window", "n_ctx") and isinstance(v, int) and v > 512]
                out = {"print": hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()[:16], "holds": min(holds, default=0)}
        except (OSError, ValueError, TypeError, AttributeError, languard.NotLocal, *standby.HUNG_UP):
            return LOOKED.get(key, (0, {}))[1]          # not there just now: that says nothing about the model
    LOOKED[key] = (time.time(), out)
    return out


def hints(name, b):
    """What a master should know about this brain: ["..."]"""
    says, out, g = server_says(b), [], brainshelf.grades(b) or {}
    if says.get("print") and g.get("seen") and says["print"] != g["seen"]:
        out.append("Its server says that something about this model has changed since it was checked. Check it again.")
    if says.get("holds"):
        ours, theirs = stage_brain.window(b), says["holds"]
        if ours > theirs:
            out.append(f"Its server holds {theirs:,} tokens, Hearth reckons with {ours:,}: long questions will fail. Put {theirs} into its context size.")
        elif theirs >= 1.5 * ours:
            out.append(f"Its server holds {theirs:,} tokens, Hearth uses only {ours:,}. Put {theirs} into its context size if several people don't have to share it.")
    return out


def look_over(cfg=None):
    """Every brain on the shelf, side by side, as nobody wants to wait for one that is off. -> {name: [hints]}"""
    out = {}

    def one(n, b):
        try:
            out[n] = hints(n, b)
        except Exception as e:  # noqa: BLE001 - a hint is only a hint
            sys.stderr.write(f"[exam] {n}: {e.__class__.__name__}: {e}\n")
    ts = [threading.Thread(target=one, args=x, daemon=True) for x in ((cfg or CTX["cfg"] or {}).get("brains") or {}).items()]
    [t.start() for t in ts]
    end = time.time() + 5
    [t.join(max(.05, end - time.time())) for t in ts]
    return dict(out)


def known():
    cfg = CTX["cfg"] or {}
    said = look_over(cfg)
    out = []
    for name, b in (cfg.get("brains") or {}).items():
        ok, why = brainstream.usable(b)
        out.append({"name": name, "label": b.get("label") or name, "model": str(b.get("model"))[:80], "cloud": brainstream.is_cloud(b), "why": "" if ok else why, "hints": said.get(name) or [], "grades": brainshelf.grades(b), "failures": failed_lately(name)})
    if film_link.ready(cfg):
        p = programs()
        out.append({"name": FILM, "label": p["label"], "model": p["model"], "cloud": False, "why": "", "grades": brainshelf.grades(p), "jobs": [{"id": k, "label": v} for k, v in FILM_JOBS]})
    return {"brains": out, "now": stage_brain.usual(cfg)[0] or "", "uses": {"lab": lab_link.writer()[0] or "", "bench": lab_link.writer(bench_link.Part)[0] or "", "pictures": (cfg.get("brain_jobs") or {}).get("pictures") or ""}, "jobs": [{"id": k, "label": v} for k, v in JOBS], "words": brainshelf.GRADE_WORDS}


def start(name, cloud_ok=False, wanted=None):
    """-> (Exam, None) or (None, why not)"""
    cfg = CTX["cfg"] or {}
    films = name == FILM and film_link.ready(cfg)
    b = programs() if films else (cfg.get("brains") or {}).get(name)
    ok, why = (True, "") if films else brainstream.usable(b)
    if not ok:
        return None, f"I can't check that one, sir: {why}."
    if not films and brainstream.is_cloud(b) and not (cloud_ok is True and stage_brain.may_spend(cfg)):
        return None, "That one is in the cloud and costs money, sir. I only check it when you say so."
    if wanted is not None and not (isinstance(wanted, list) and any(k in wanted for k, _ in (FILM_JOBS if films else JOBS))):
        return None, "Tick at least one thing to check, sir."
    with LOCK:
        if NOW["exam"] and not NOW["exam"].done:
            return None, "One brain is being checked already, sir."
        e = NOW["exam"] = (FilmExam if films else Exam)(name, dict(b), wanted)
    threading.Thread(target=e.run, daemon=True, name="exam").start()
    return e, None


def _seen(p):
    """What the browser says, in the shape that is judged. Nothing of it is believed to be anything but numbers and short words."""
    pieces = []
    for x in (p.get("pieces") if isinstance(p.get("pieces"), list) else [])[:40]:
        try:
            one = {"min": [float(v) for v in x["min"]], "max": [float(v) for v in x["max"]], "volume": float(x["volume"]), "name": re.sub(r"\W", "", str(x.get("name") or ""))[:40]}
        except (KeyError, TypeError, ValueError):
            continue
        if len(one["min"]) == len(one["max"]) == 3 and all(math.isfinite(v) for v in (*one["min"], *one["max"], one["volume"])):
            pieces.append(one)
    line, secs = p.get("line"), p.get("seconds")
    ok = p.get("ok") is True and (p.get("kind") != "bench" or bool(pieces))
    return {"ok": ok, "error": lab_link.tidy(p.get("error"), 900), "line": line if isinstance(line, int) and not isinstance(line, bool) else 0, "drawn": p.get("drawn") is True, "moves": p.get("moves") is True, "controls": p.get("controls") is True, "pieces": pieces,
            "seconds": float(secs) if isinstance(secs, (int, float)) and not isinstance(secs, bool) and 0 <= secs < 1e5 else 0.0}


# ================================================================ module contract + routes
def boot(cfg):
    CTX["cfg"] = cfg
    load()


def status(cfg):
    return {"checked": sum(bool(brainshelf.grades(b)) for b in (cfg.get("brains") or {}).values())}


def handle(handler, method, raw_path, payload):
    seg = [x for x in raw_path.split("?")[0].split("/") if x]
    if len(seg) != 2 or seg[0] != "exam":
        return False
    e = NOW["exam"]
    if method == "GET" and seg[1] == "grades":
        handler._json(known())
    elif method == "GET" and seg[1] == "state":
        if e:
            e.seen = time.time()
        handler._json(e.news() if e else {"none": True})
    elif method == "GET" and seg[1] in ("still", "film"):
        if not os.path.isfile(place(seg[1])):
            handler._json({"error": "There is none."}, 404)
        elif seg[1] == "film":
            video_link._send_media(handler, place("film"), "video/mp4")
        else:
            with open(place("still"), "rb") as f:
                data = f.read()
            bench_link.workshop_link._send(handler, data, "image/png" if data[:4] == b"\x89PNG" else "image/jpeg", (("Cache-Control", "no-store"),))
    elif method == "POST" and seg[1] in ("start", "ran", "stop"):
        p = dict(payload or {})
        off = tools.switched_off(CTX["cfg"] or {}, "workshop")
        if off:
            handler._json({"error": off})
        elif seg[1] == "start":
            e, err = start(p.get("brain"), p.get("cloud_ok"), p.get("jobs"))
            handler._json({"error": err} if err else e.news())
        elif seg[1] == "stop":
            if e and not e.done:
                e.stop = True
                if e.maker:
                    e.maker.stop = True
            handler._json({"ok": bool(e)})
        else:
            show = e.show if e else None
            fits = bool(show) and p.get("id") == show["id"] and p.get("v") == show["v"] and p.get("go", 1) == show.get("go", 1)
            if fits:
                e.ran = _seen({**p, "kind": show["kind"]})
            handler._json({"ok": fits})
    else:
        return False
    return True
