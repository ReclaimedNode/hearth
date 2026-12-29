#!/usr/bin/env python3
"""The Workshop's builds: from a sentence or a picture to a 3D model, and what is said to it afterwards. Written for this project.

A build is written by the household's brain, part by part (stage_words.py says how), and the page asks every moment for what is new (Build.news), so it grows in
front of whoever asked for it. Everything a brain is asked about one build is done one after the other by one thread: building, changing, answering, repairing.

    building -> live        editing: a change is being written        waiting, looking: an empty workbench, a picture is being looked at        error
What a model wrote never runs here, and in the browser only in the stage's frame, which can reach nothing (workshop_link.py serves it).
"""
import json
import re
import sys
import threading
import time
import uuid

import brainstream
import ready_link
import stage_brain
import stage_script
import stage_shelf as shelf
import stage_words as words

ALL, LOCK = {}, threading.RLock()                     # the builds that are in memory: id -> Build
KEEP = 12                                             # so many; older ones are read from the disk again when somebody opens them
SAVED = ("id", "kind", "stage", "brief", "title", "parts", "turns", "stats", "created", "built", "status", "sketch_label", "model", "speed", "says", "person", "engine", "brain", "brain_label", "local")
SOURCES = {"screen": "Your screen", "upload": "The picture you gave me", "camera": "What the camera saw"}
HINTS = {"world": "Drag to look around. Try “make it night”.", "studio": "Drag to turn it. Try “pull it apart”.", "space": "Drag to look around. Try “add a comet”.", "explain": "",
         "plan": "Drag to turn it. Try “pull it apart”.", "bench": "Drag to turn it. Try “pull it apart”.", "waiting": "Put a picture on the workbench, or share your screen and say “build this”."}
LATER = ("Noted, sir. As soon as this is finished.", "That comes next, sir. One thing at a time.", "I have it, sir. First let me finish this piece.")


def ready():
    """None, or why nothing can be built. (workshop_link.py knows whether the stage is there.)"""
    return stage_brain.usual()[2]


HOST = {"problem": ready, "log": lambda kind, text: None}


# ================================================================ where should it stand?
_SPACE = re.compile(r"\b(?:solar system|star system|galax(?:y|ies)|universe|cosmos|planets?|moons?|comets?|asteroids?|nebulae?|supernova|pulsar|wormholes?|black holes?|orbit\w*|rockets? launch|space(?: ?(?:station|ship|scene))?|"
                    r"mars|jupiter|saturn)\b", re.I)
_PLACES = """airport archipelago barn beach bridge cabin campsite canyon castle cave city cliff cliffs coast desert farm forest fortress garden glacier harbor harbour hill hills hillside hilltop island jungle kingdom lake landscape lighthouse
             market-place marketplace meadow monastery mountain mountains neighborhood neighbourhood oasis ocean palace park plantation pyramid pyramids reef river ruins sea shipwreck skyline skyscraper
             skyscrapers stadium street temple terrain theme-park town valley village vineyard volcano watermill waterfall windmill windmills woods world"""
_PLACE = re.compile(r"\b(?:" + "|".join(w.replace("-", " ") for w in _PLACES.split()) + r")\b", re.I)


def stage_for(brief, kind=None):
    """A place gets a sky and a horizon, space gets stars, and a thing gets the photographer's studio."""
    if kind in ("world", "studio", "space"):
        return kind
    if kind in ("plan", "bench"):
        return "studio"
    if _SPACE.search(brief):
        return "space"
    return "world" if kind != "explain" and _PLACE.search(brief) else "studio"


def tidy(text, most):
    return " ".join(str(text or "").split())[:most].strip()


# ================================================================ one build
class Build:
    def __init__(self, **saved):
        now = time.time()
        self.id, self.kind, self.stage, self.brief, self.title = time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:5], "studio", "studio", "", ""
        self.parts, self.turns, self.stats, self.says = [], [], {}, []                  # parts: everything the stage is told, numbered. turns: the conversation with the brain
        self.status, self.message, self.created, self.built, self.speed = "building", "", now, None, None
        self.person = self.engine = self.brain = self.brain_label = self.model = self.sketch_label = self.shelf = self.render = None
        self.local, self.render_n = False, 0
        self.__dict__.update({k: v for k, v in saved.items() if k in SAVED or k in ("shelf", "render", "render_n")})
        # only while it is in memory
        self.sketch, self.sketch_v, self.sees, self.began, self.old = None, 0, False, now, bool(saved.get("parts"))
        self.gone = False
        self.halfway, self.known = False, 0                              # saved in the middle of its work; how many pieces were there when it was asked for the present ones
        self.jobs, self.busy, self.stop, self.repaired, self.talk, self.put_off = [], False, False, {}, [], 0
        self.writing, self.letters, self.thinking, self.think_secs = None, 0, "", 0

    @property
    def by_hand(self):
        """Made by a person and not by a brain: no brain ever repairs it."""
        return self.model == "hand-built"

    def save(self):
        if self.gone:                                                    # thrown away while it was still being worked on
            return
        d = {k: getattr(self, k) for k in SAVED}
        d["status"] = "live" if self.status in ("building", "editing") else self.status
        if self.halfway:                                                 # what the brain has written of it so far, or it wouldn't know its own parts afterwards
            d["halfway"] = True
            d["turns"] = [*self.turns, {"role": "assistant", "content": "\n".join(map(stage_script.written, stage_script.standing(self.parts[self.known:]))) or "//@say As far as I got, sir."}]
        if self.shelf:
            d["shelf"] = self.shelf
        if (self.render or {}).get("status") == "ready":
            d["render"], d["render_n"] = {k: v for k, v in self.render.items() if k != "began"}, self.render_n
        try:
            shelf.put(self.id, "world.json", json.dumps(d).encode())
        except (OSError, ValueError) as e:
            sys.stderr.write(f"[workshop] {self.id} was not saved: {e}\n")

    def summary(self):
        return {"id": self.id, "kind": self.kind, "stage": self.stage, "title": self.title, "brief": self.brief, "status": self.status, "url": f"/fable/w/{self.id}?kind={self.kind}&stage={self.stage}"}

    # ---- what the page is told
    def push(self, piece, edit=False):
        """One more thing for the stage. The page plays them in the order of their numbers, also when the build is opened again."""
        with LOCK:
            if piece["op"] == "title":
                self.title = self.title if edit else piece["text"]
                return
            self.parts.append({**piece, "n": len(self.parts) + 1, "edit": bool(edit), "at": round(time.time() - self.began, 2)})
            if piece["op"] == "say":
                self.says.append(piece["text"])
            if piece["op"] in ("say", "ack"):
                self.remember("Jarvis", piece["text"])
        if piece["op"] in ("part", "remove") and self.busy and self.status in ("building", "editing") and self.turns and self.turns[-1]["role"] == "user":      # after a restart of the hub everything up to here is still there
            self.halfway = True
            self.save()
            self.halfway = False

    def remember(self, who, text):
        self.talk = [*self.talk, (who, text)][-12:]

    def news(self, after=0, sketch=None):
        """What the page does not have yet. after: the last number it got. sketch: which version of the picture it has."""
        at_work, stats = self.status in ("building", "editing"), dict(self.stats)
        stats["elapsed"] = round(time.time() - self.began, 1) if at_work and not self.old else self.built or 0
        stats["built"] = None if self.status == "building" else self.built
        if at_work and self.letters:                                     # the bill runs along while it writes; the true numbers come with the end of the answer
            tokens = int(self.letters / 3.6)
            stats["out"] = stats.get("out", 0) + tokens
            stats["cost"] = round(stats.get("cost", 0) + stage_brain.cost(self.model, {"output_tokens": tokens}, self.speed), 2)
        out = {"id": self.id, "status": self.status, "kind": self.kind, "stage": self.stage, "title": self.title, "parts": [p for p in self.parts if p["n"] > after], "writing": self.writing, "stats": stats,
               "hint": HINTS["waiting" if self.status == "waiting" else self.kind], "thinking": self.thinking[-700:] if at_work else "", "think_secs": self.think_secs, "message": self.message,
               "speed": self.speed or "standard", "brain_label": self.brain_label or "", "local": self.local, "sketch_v": self.sketch_v}
        if self.sketch and (str(sketch) != str(self.sketch_v) if sketch is not None else not after):      # each version of the picture travels once
            out.update(sketch=self.sketch, sketch_label=self.sketch_label or "Your sketch")
        if self.by_hand:
            out.update(showpiece=True, showpiece_label=str((self.shelf or {}).get("label") or "")[:60])
        if self.render:
            out["render"] = self.photograph()
        return out

    def photograph(self):
        """The newest photograph, and whether the model has changed since."""
        r = self.render
        return {**{k: r.get(k) for k in ("n", "status", "url", "secs", "error", "mode")}, "stale": r.get("status") == "ready" and r.get("rev") != self.changes()}

    def changes(self):
        return sum(p.get("op") in ("part", "remove") for p in self.parts)

    # ---- the conversation with the brain
    def tell(self, role, content):
        """One more turn. Two in a row from the same side become one: some brains insist on taking turns."""
        if role == "user":
            self.known = len(self.parts)
        last = self.turns[-1] if self.turns else None
        if last and last["role"] == role:
            as_list = lambda c: c if isinstance(c, list) else [{"type": "text", "text": c}]          # noqa: E731
            last["content"] = as_list(last["content"]) + as_list(content)
        else:
            self.turns.append({"role": role, "content": content})

    def bill(self, result):
        u, s = result.get("usage") or {}, self.stats
        s["in"] = s.get("in", 0) + sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        s["out"] = s.get("out", 0) + (u.get("output_tokens") or 0)
        s["cost"] = round(s.get("cost", 0) + stage_brain.cost(result.get("model") or self.model, u, result.get("speed")), 4)
        s["calls"] = s.get("calls", 0) + 1
        self.speed = result.get("speed") or self.speed

    def listen(self, messages, most, effort, edit, room, heard, turn=None):
        """One answer, taken apart while it arrives: every piece goes to the stage as soon as it is whole. heard(piece) sees it first, and may keep it back (True)."""
        reader, began = stage_script.Reader(), time.time()
        self.thinking, self.letters = "", 0

        def take(pieces):
            for piece in pieces:
                if not heard(piece):
                    self.push(piece, edit)

        def on_text(text):
            self.letters += len(text)
            take(reader.feed(text))
            self.writing = reader.writing

        def on_think(text):
            self.thinking, self.think_secs = self.thinking + text, round(time.time() - began, 1)
        result = stage_brain.ask(self, words.for_build(self.kind, self.stage), messages, most, effort, room=room, think=True, on_text=on_text, on_think=on_think, stop=lambda: self.stop, turn=turn)
        if (reader.part or reader.rest.lstrip().startswith("//@pa")) and not result.get("error") and result.get("ended") is False and not self.stop:      # it ended in the middle of a part, and nobody said that it was over
            result = {**result, "broke": True, "error": brainstream.CUT}
        take(reader.end(not result.get("error") and result.get("stop") in ("end_turn", "stop_sequence")))
        self.writing, self.letters = None, 0
        self.bill(result)
        return result

    def unbroken(self, messages, most, effort, edit, room, heard):
        """listen(), and when the line breaks: once more by the same brain, then by another one at home. The parts that are whole stay, and it goes on after them."""
        done, said = "", []

        def once(piece):
            if piece["op"] in ("title", "say", "ack", "wait", "note"):
                if said and said[0] == piece["op"]:                      # it begins anew, and this was heard already
                    spoken.append(said.pop(0))
                    return True
                spoken.append(piece["op"])
            return heard(piece)
        for turn in range(3):
            spoken = []
            more = [{"role": "assistant", "content": [{"type": "text", "text": done}]}, {"role": "user", "content": [{"type": "text", "text": words.CUT_OFF}]}] if done else []
            result = self.listen([*messages, *more], most, effort, edit, room, once, turn=turn)
            text = result.get("text") or ""
            if not result.get("broke") or turn == 2 or self.stop:
                break
            self.stats["broken"] = self.stats.get("broken", 0) + 1
            whole = stage_script.whole(text)
            done, said = f"{done}\n{whole}".strip(), [] if whole else spoken
            time.sleep(1.2)
        if result.get("error"):
            text = stage_script.whole(text)
        return {**result, "text": f"{done}\n{text}".strip()} if done or result.get("error") else result

    def write(self, messages, most, effort, edit=False, room=None, heard=lambda piece: False):
        """unbroken(), with help for a brain at home: once reminded when it talks instead of writing a script, and allowed to go on when its room ran out."""
        c, built = stage_brain.settings(), lambda: any(p["op"] == "part" for p in self.parts)

        def again(said, note):
            more = [{"role": "assistant", "content": [{"type": "text", "text": said}]}, {"role": "user", "content": [{"type": "text", "text": note}]}]
            return self.unbroken([*messages, *more], most, effort, edit, room, heard)
        result = self.unbroken(messages, most, effort, edit, room, heard)
        if not self.local:
            return result
        text = result.get("text") or ""
        if room == "build" and text.strip() and not (built() or result.get("error") or self.stop or result.get("stop") == "max_tokens"):
            self.stats["reminded"] = self.stats.get("reminded", 0) + 1
            result = again(text[:1500], words.REMIND)
            if not built() and not result.get("error"):
                return {**result, "error": "it answers, but not in parts I can build. This brain may be too small for the workshop: name a stronger one in workshop.brain, or say “build it on Claude”"}
        for _ in range(int(c.get("continues", 1))):
            done = stage_script.whole(result.get("text"))
            if result.get("stop") != "max_tokens" or self.stop or not done:                 # (not even one part fitted: asking again would end the same way)
                break
            self.stats["continued"] = self.stats.get("continued", 0) + 1
            more = again(done, words.GO_ON)
            result = {**more, "text": done + "\n" + (more.get("text") or ""), "ttft": result.get("ttft")} if not more.get("error") or (more.get("text") or "").strip() else {**result, "text": done, "stop": "end_turn"}
        if result.get("stop") == "max_tokens":
            result = {**result, "text": stage_script.whole(result["text"]) or result["text"]}                 # what is remembered are whole parts
            if not edit and not any(p["op"] == "say" for p in self.parts[-3:]):
                self.push({"op": "say", "text": "That is as much as this brain can hold, sir. Tell me what to add, and I'll carry on."})
        return result

    # ---- the work, one thing after the other
    def do(self, work, *given):
        with LOCK:
            self.jobs.append((work, given))
            if self.busy:
                return
            self.busy = True
        threading.Thread(target=self._work, daemon=True, name="workshop").start()

    def _work(self):
        while True:
            with LOCK:
                if not self.jobs:
                    self.busy = False
                    return
                work, given = self.jobs.pop(0)
            try:
                work(*given)
            except Exception as e:  # noqa: BLE001 - the next one still gets its turn
                sys.stderr.write(f"[workshop] {self.id}: {work.__name__}: {e.__class__.__name__}: {e}\n")
                self.status, self.message = ("live" if self.parts else "error"), f"Something went wrong there, sir ({e.__class__.__name__})."
            if self.parts:                                               # an empty workbench leaves nothing behind
                self.save()

    def build(self):
        content = [{"type": "text", "text": words.ASKED.format(brief=self.brief)}]
        if self.sketch:
            note = words.FROM_PICTURE[self.kind not in ("plan", "bench")].format(label=self.sketch_label or "their picture")
            content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": self.sketch}}, {"type": "text", "text": note}, *content]
        self.status = "building"
        self.tell("user", content)
        c = stage_brain.settings()
        r = self.write(stage_brain.conversation(self), int(c.get("max_tokens", 48000)), c.get("effort", "low"), room="build")
        why = f"That didn't work, sir: {r['error']}" if r.get("error") else "The brain would rather not build that, sir." if r.get("stop") == "refusal" else "Stopped, sir." if self.stop else None
        if why and not self.parts:
            self.turns.pop()
            self.status, self.message = "error", why
            return
        if why:                                                          # what is there is whole, but it isn't all of it, and that is said
            self.push({"op": "say", "text": "I didn't get to the end of it, sir: the brain broke off. What you see is as far as it got. Say “carry on” and I'll go on." if r.get("broke") else f"That is as far as it got, sir. {r.get('error') or ''}".strip()})
        self.tell("assistant", r.get("text") or "//@say Done, sir.")
        self.built = self.stats["built"] = round(time.time() - self.began, 1)
        self.stats["ttft"] = r.get("ttft")
        self.status = "live"
        what = {"explain": "an explanation", "plan": "a house from its plan", "bench": "a model from a picture"}.get(self.kind) or {"studio": "a product", "space": "a scene in space"}.get(self.stage, "a place")
        HOST["log"]("workshop", f"built {what} on {self.brain_label}: {self.title or self.brief[:60]} ({self.built} s, ${self.stats.get('cost', 0):.2f})")

    def change(self, text, ack, queued):
        """What Jarvis has already said yes to."""
        note = words.HOW["change"].format(ack="answered: “" + ack.replace("”", "'") + "”" if ack else "said that he is on it") + (" " + words.HOW["queued"] if queued else "")
        self.status, began = "editing", time.time()
        self.tell("user", f"{words.SPOKEN.format(text=text)}\n({note})")
        # he has answered already, and nothing else is asked: a second answer, or another reading of the sentence, stays off the stage
        r = self.write(stage_brain.conversation(self), 20000, stage_brain.settings().get("edit_effort", "low"), edit=True, room="change", heard=lambda p: p["op"] in ("ack", "new", "pass") or p.update(q=text))
        self.after(r, began)

    def after(self, r, began):
        if r.get("error") and (r.get("text") or "").strip():             # a piece of the change is on the stage already
            self.tell("assistant", r["text"])
            self.push({"op": "say", "text": "Only a part of that change went through, sir: the brain broke off. Tell me once more what is missing."}, True)
        elif r.get("error") or not (r.get("text") or "").strip():
            self.turns.pop()
            self.push({"op": "say", "text": f"That didn't go through, sir. {r.get('error') or ''}".strip()}, True)
        else:
            self.tell("assistant", r["text"])
        self.stats["last_edit"] = round(time.time() - began, 1)
        self.status = "live"

    def answer(self, text, reply):
        """A question or a remark. reply: {"event", "late"}, of somebody who is waiting for the answer; he takes it along if it comes in time, otherwise the stage says it."""
        began, first = time.time(), {}

        def heard(p):
            if p["op"] in ("title", "wait", "note"):
                return True
            p["q"] = text
            if first:
                return False
            first.update(p)
            if p["op"] in ("part", "remove", "ack"):                     # it was a wish after all
                self.status = "editing"
            with LOCK:
                if reply and not reply.get("late"):
                    reply["piece"] = p
                    p["told"] = True
                    reply["event"].set()
            return p["op"] in ("new", "pass") and bool(p.get("told"))
        self.tell("user", f"{words.SPOKEN.format(text=text)}\n({words.HOW['talk']})")
        r = self.write(stage_brain.conversation(self), 20000, stage_brain.settings().get("edit_effort", "low"), edit=True, room="change", heard=heard)
        if first.get("op") in ("new", "pass"):                          # not about this build: it need not remember it
            self.turns.pop()
            self.status = "live"
        elif reply and not first:
            with LOCK:
                in_time = not reply.get("late")
                if in_time:
                    reply["piece"] = {"op": "say", "text": f"I have no answer to that, sir. {r.get('error') or ''}".strip()}
            if in_time:
                self.turns.pop()
                reply["event"].set()
                return
            self.after({"error": r.get("error") or "", "text": ""}, began)
        else:
            self.after(r, began)

    def repair(self, name, message):
        old = next((p for p in reversed(self.parts) if p["op"] == "part" and p["name"] == name), None)
        if not old:
            return
        was, self.status = self.status, "editing" if self.status == "live" else self.status
        note = words.ASKED.format(brief=self.brief) + "\n\n" + words.REPAIR.format(name=name, message=message[:300], code=old["code"][:14000])
        r = self.write([{"role": "user", "content": [{"type": "text", "text": note}]}], 16000, "low", edit=bool(old.get("edit")), room="change")
        if (r.get("text") or "").strip():
            self.tell("user", words.FAILED_NOTE.format(name=name, message=message[:160]))
            self.tell("assistant", r["text"])
        self.status = was

    # ---- what the page asks for
    def heard(self, text, sure=False):
        """Somebody said something in front of the build. -> {"intent": "edit" | "chat" | "new" | "pass", "ack": what Jarvis says at once, ...}
        sure: it is a change, nobody has to think about that."""
        self.old = False
        began, at_work = time.time(), self.status == "building" or self.busy
        meant = {"intent": "change", "line": ""} if sure else self.meaning(text)
        self.remember("User", text)
        took = {"id": self.id, "secs": round(time.time() - began, 2)}
        if meant["intent"] == "other":
            return {"intent": "pass", "ack": "", **took}
        if meant["intent"] == "new":
            return {"intent": "new", "ack": "", "kind": meant.get("kind") or "", "brief": tidy(meant.get("brief") or text, 500), **took}
        if meant["intent"] == "change":
            ack = tidy(meant.get("line"), 240)
            if at_work and not ack:
                ack = LATER[self.put_off % len(LATER)]
                self.put_off += 1
            if not at_work:
                self.status = "editing"
            if ack:
                self.push({"op": "ack", "text": ack, "told": True, "q": text}, True)                    # told: the page says it now, the stage must not say it again
            self.do(self.change, text, ack, at_work)
            return {"intent": "edit", "ack": ack, "queued": at_work, **took}
        reply = None if at_work else {"event": threading.Event()}
        self.do(self.answer, text, reply)
        if reply:
            reply["event"].wait(9)
            with LOCK:
                p = reply.get("piece")
                reply["late"] = p is None
            if p:
                if p["op"] == "new":
                    return {"intent": "new", "ack": "", "kind": p["kind"], "brief": p["text"] or text, **took}
                return {"intent": {"say": "chat", "pass": "pass"}.get(p["op"], "edit"), "ack": p.get("text") or "", **took}
        return {"intent": "chat", "ack": "", "slow": True, "queued": at_work, **took}

    def meaning(self, text):
        """One quick question to the brain, without the code. When it doesn't know, it is a change: that destroys nothing."""
        steps = list(dict.fromkeys(p["label"] for p in self.parts if p["op"] == "part" and p.get("label") and not p.get("quick")))[-24:]
        what = {"explain": "an explanation in 3D", "plan": "an architect's model, made from a floor plan", "bench": "a model of what was in a picture"}.get(self.kind) or {"studio": "a product in a studio", "space": "a scene in space"}.get(self.stage, "a place in 3D")
        talk = "".join(f"\n{who}: {said[:200]}" for who, said in self.talk[-6:])
        ask = f"On the screen: {what}, \"{self.title or self.brief[:60]}\". Built so far: {'; '.join(steps)}." + (f"\nWhat was said before:{talk}" if talk else "") + f"\nNow somebody says: \"{text[:400]}\""
        d, r = stage_brain.quick(self, words.EAR, ask, words.EAR_ANSWER, 6)
        self.bill(r)
        return d if d.get("intent") in ("change", "talk", "new", "other") else {"intent": "change", "line": ""}

    def sky(self, what, value):
        """Another time of day or weather: the page has done it already, without a brain. Written down, so that it is still so tomorrow and the brain knows."""
        call = {"time": "time", "weather": "weather"}.get(what)
        if not call:
            return False
        value = tidy(value, 40)
        label = f"Turning to {value}" if what == "time" else "Clearing the sky" if value == "clear" else f"Bringing in {value}"
        part = {"op": "part", "name": f"sky-{what}", "label": label, "code": f"W.{call}({json.dumps(value)});", "narrate": "", "quick": True}
        self.push(part, True)
        self.tell("user", words.SKY_NOTE.format(name=part["name"]))
        self.tell("assistant", stage_script.written(part))
        self.save()
        return True

    def failed(self, name, message):
        """A part threw on the stage. Each gets one repair, a build four at most: a brain that can't do it won't do it the tenth time."""
        name = stage_script.plain_name(name)
        if self.by_hand:
            sys.stderr.write(f"[workshop] {self.id}: part {name} failed: {message[:200]}\n")
        with LOCK:
            if self.by_hand or not name or name in self.repaired or len(self.repaired) >= 4:
                return False
            self.repaired[name] = True
        self.do(self.repair, name, message[:400])
        return True


# ================================================================ all of them
def add(build):
    with LOCK:
        idle = sorted((b for b in ALL.values() if not b.busy and b.status not in ("building", "editing", "looking") and time.time() - b.began > 600), key=lambda b: b.created)
        for old in idle[:max(0, len(ALL) + 1 - KEEP)]:                   # memory stays small on a server that runs for months
            del ALL[old.id]
        ALL[build.id] = build
    return build


def at_work():
    """What is being built or changed just now, for a page that was loaded anew: it shows a card for each."""
    with LOCK:
        return [b for b in ALL.values() if b.status in ("building", "editing") and not b.stop and not b.gone]


def find(build_id):
    """The build with this id, from memory or from the disk, or None."""
    with LOCK:
        if build_id in ALL:
            return ALL[build_id]
    d = shelf.read(build_id)
    if not d:
        return None
    if (d.get("render") or {}).get("status") != "ready":
        d.pop("render", None)
    halfway = d.pop("halfway", False)
    build = Build(**{**d, "id": build_id})
    build.old = True
    if halfway:
        build.push({"op": "say", "text": "Hearth was restarted while I was at this, sir, so something may be missing. Say “carry on” and I'll finish it."})
        build.save()
    picture = shelf.picture(build_id, "sketch.jpg")
    if picture:
        build.sketch, build.sketch_v = shelf.b64(picture), 1
    with LOCK:
        return ALL.get(build_id) or add(build)


def _begin(build, picture=None):
    if picture:
        build.sketch, build.sketch_v = shelf.b64(picture), build.sketch_v + 1
        try:
            shelf.put(build.id, "sketch.jpg", picture)
        except OSError:                                                  # it is in memory, and that is enough for building
            pass
    build.status, build.began = "building", time.time()
    build.do(build.build)
    return build


def throw_away(build_id):
    """-> was there such a build"""
    with LOCK:
        build = ALL.pop(build_id, None)
        if build:
            build.gone = build.stop = True
        return shelf.remove(build_id) or bool(build)


def start(brief, kind=None, picture=None, label=None, person=None, engine=None):
    """-> (Build, None) or (None, why not)"""
    why, brief = HOST["problem"](), tidy(brief, 600)
    if why or not brief:
        return None, why or "Build what, sir?"
    kind = kind if kind in shelf.KINDS else None
    stage = stage_for(brief, kind)
    build = add(Build(kind=kind if kind in ("explain", "plan", "bench") else stage, stage=stage, brief=brief, person=person, engine=engine, sketch_label=label or ("Your sketch" if picture else None)))
    _begin(build, picture)
    ready_link.follow("workshop", build)
    return build, None


def workbench(person=None, engine=None):
    """An empty one, that waits for a picture."""
    why = HOST["problem"]()
    return (None, why) if why else (add(Build(kind="bench", status="waiting", person=person, engine=engine)), None)


_IN_3D = re.compile(r"\b(?:3 ?d|three ?d|model|(?:work)?bench|workshop|hologram|apart|blueprint|floor ?plan)\b", re.I)


def lay_on(build_id, picture, said="", source="upload"):
    """A picture is put on an empty workbench: what is it of, and where in it? Then the building begins."""
    with LOCK:
        build = ALL.get(build_id)
        if not build or build.status != "waiting":
            return {"error": "That workbench is in use, sir.", "busy": True}
        if not picture:
            return {"error": "There is no picture to look at, sir."}
        build.status = "looking"
    source, said = source if source in SOURCES else "upload", tidy(said, 400)
    small = shelf.smaller(picture, 1280)
    build.sketch, build.sketch_label, build.sketch_v = shelf.b64(small), SOURCES[source], build.sketch_v + 1
    seen, r = stage_brain.quick(build, words.EYE, [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": build.sketch}},
                                                  {"type": "text", "text": words.EYE_WHERE[source] + (f' They said: "{said}"' if said else "")}], words.EYE_ANSWER, 14)
    build.bill(r)
    kind = seen.get("kind") if seen.get("kind") in ("plan", "object", "scene", "page", "nothing") else "object"           # when it can't tell, it is a thing that fills the picture
    if kind == "nothing" or (kind == "page" and source == "screen" and not _IN_3D.search(said)):
        build.status, build.sketch, build.sketch_v = "waiting", None, build.sketch_v + 1
        return {"ok": False, "page": True, "id": build_id} if kind == "page" else {"ok": False, "id": build_id, "line": tidy(seen.get("line"), 240) or "I can't make that out, sir. A clearer picture would help."}
    title, line = tidy(seen.get("title"), 60), tidy(seen.get("line"), 240) or "I see it, sir. I'm building it now."
    try:
        box = [float(seen[k]) for k in ("x0", "y0", "x1", "y1")]
    except (KeyError, TypeError, ValueError):
        box = None
    piece, brief = shelf.smaller(picture, 1568, box), (said or "Build this in 3D.") + (f" (In the picture: {title}.)" if title else "")
    if kind == "scene":                                                  # a landscape doesn't belong on a workbench
        with LOCK:
            ALL.pop(build_id, None)
        other, err = start(brief, "world", piece, SOURCES[source], build.person, build.engine)
        return {"error": err} if err else {"ok": True, "reopen": True, "job": other.summary(), "id": other.id, "kind": other.kind, "ack": line, "title": title}
    build.kind, build.brief = "plan" if kind == "plan" else "bench", brief[:600]
    build.remember("Jarvis", line)
    _begin(build, piece)
    return {"ok": True, "id": build_id, "kind": build.kind, "stage": build.stage, "ack": line, "title": title}
