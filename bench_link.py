#!/usr/bin/env python3
"""The Bench: "Jarvis, design me a box with a lid that fits". Written for this project (2.5.0).

The brain writes a short script, and a real solid appears on a stage over the desk: separate pieces with real room between them, that can be pulled apart, changed by
talking or by typing another number, and saved for a 3D printer.

  bench_words.py      what the brain is told                       workshop/bench-examples/   whole answers that go along as examples
  viewer/v8/bench.js  the stage on the desk, and what one can say    data/bench/<id>.json   the shelf (never served as files), <id>.jpg its small picture
  viewer/v8/bench-worker.js    makes the solids: it loads the engine, beside the page and with a time limit

THE ENGINE is Sculta (GPL-3.0-or-later), somebody else's program. It is not part of Hearth: setup_sculta.py puts the published package into /opt/hearth-sculta, and this module hands two of
its files to the browser as they are, with its license. A script is not a program: it only describes shapes, and can neither read nor send anything.
Everything about being written, repaired, talked about and kept is lab_link.Sim. The brain, the switch for children and the settings are the Workshop's.
"""
import hashlib
import os
import re
import urllib.parse

import bench_words
import lab_link
import setup_sculta
import stage_shelf
import tools
import workshop_link

ENGINE = {"dir": setup_sculta.HOME}
FILES = {"edge.mjs": ("lib/edge.mjs", "text/javascript; charset=utf-8"), "sculta.wasm": ("wasm/sculta.wasm", "application/wasm"), "LICENSE": ("LICENSE", "text/plain; charset=utf-8")}
BODY_LIMITS = {"/bench/": 40 * 1024 * 1024}            # a file to print on its way through (2.5.1); the small picture for the shelf
LARGEST_FILE = 28 * 1024 * 1024
# what a part can be saved as -> its type, how such a file begins
SAVED_AS = {"3mf": ("model/3mf", b"PK"), "stl": ("model/stl", b""), "step": ("model/step", b"ISO-10303"), "obj": ("model/obj", b""), "glb": ("model/gltf-binary", b"glTF")}
MEASURE = re.compile(r"^([a-zA-Z]\w*)([ \t]*=[ \t]*)(-?\d+(?:\.\d+)?)([ \t]*#[ \t]*([A-Z][^#\n]{0,35}?))[ \t]*$", re.M)


def engine_here():
    return bool(setup_sculta.version(ENGINE["dir"]))


def problem():
    if not engine_here():
        return "The modelling engine isn't installed yet, sir: run the installer with --with-sculta on the server once."
    return lab_link.stage_brain.usual()[2]


def measures(code):
    """The numbers at the top of a script that the user may change: [{"name", "label", "value"}]. A comment that explains something (small letter, long) makes no field."""
    return [{"name": m.group(1), "label": lab_link.tidy(m.group(5), 48), "value": float(m.group(3))} for m in MEASURE.finditer(str(code or ""))][:10]


def with_measures(code, values):
    """The script with other numbers. Names or labels, any case; what isn't a measure is left out. -> (script, how many were changed)"""
    given, done = {str(k).strip().lower(): v for k, v in (values or {}).items()}, []

    def put(m):
        v = given.get(m.group(1).lower(), given.get(m.group(5).strip().lower()))
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not abs(v) <= 5000 or v == float(m.group(3)):
            return m.group(0)
        done.append(m.group(1))
        return f"{m.group(1)}{m.group(2)}{round(v, 3):g}{m.group(4)}"
    return MEASURE.sub(put, code), len(done)


def sizes(pieces):
    """The pieces in words, as the page says them too (bench.js): how large each one is, and how much of that is solid."""
    out = []
    for n, p in enumerate(pieces, 1):
        side = [p["max"][i] - p["min"][i] for i in range(3)]
        out.append(f"{p.get('name') or 'piece ' + str(n)}: {' x '.join(f'{round(x, 1):g}' for x in side)} mm, {100 * p['volume'] / max(1e-6, side[0] * side[1] * side[2]):.0f}% of that solid")
    return "; ".join(out)


class Part(lab_link.Sim):
    """One thing on the Bench."""
    JOB = "bench"
    QUICK, REPAIRS, LONGEST_ANSWER = 1, 4, 6000                       # they are short: another try takes seconds, and one that talks on and on is ended
    WORDS, OPEN, SEG, ONE, VERB, TOO_MANY = bench_words, {}, "part", "part", "Design", "Two are being designed already, sir. One moment."
    ENDINGS = ("json", "jpg", *SAVED_AS)

    @staticmethod
    def place():
        return os.path.join(tools.DATA, "bench")

    @staticmethod
    def problem():
        return problem()

    def ask(self, system, message, **more):
        r = super().ask(system, message, **more)
        if "#code" not in self.text and re.search(r"^units\(", self.text, re.M):          # a script without its heading, after some talk
            at = self.text.rindex("\nunits(") + 1 if "\nunits(" in self.text else 0
            script = re.split(r"\n[ \t]*(?:```|#end)", self.text[at:])[0]
            self.text = f"{self.text[:at]}\n#code\n{script}\n#end\n"
        return r

    def fix(self, message, line):
        helps = [text for pattern, text in bench_words.HELPS if re.search(pattern, str(message), re.I)][:3]
        return super().fix(" ".join((lab_link.tidy(message, 900), *helps)), line)

    BLIND, POLISH = True, False                                   # its sizes say a lot: a brain that can't see checks it too, when it can think

    def may_look(self):
        return super().may_look() or bool(self.local and self.ladder() and lab_link.stage_brain.settings(lab_link.CTX["cfg"]).get("lab_look", True) is not False)

    def correct(self, why, images, numbers):
        said = f"It can be made, but it is not what was asked for ({lab_link.tidy(self.wish(), 500)}). {why}"
        return bench_words.REPAIR, bench_words.BROKEN.format(message=said, where="", code=self.code)

    def redo(self, why, images, numbers):
        return self._anew(why)                         # a part is thought out from the beginning; the quick one goes along

    def news(self):
        d = super().news()
        if self.status not in ("writing",):
            d.update(code=self.code, measures=measures(self.code))
        return d

    def measure(self, values):
        """Other numbers, no brain. -> were there any"""
        with lab_link.LOCK:
            code, n = with_measures(self.code, values)
            if n:
                self.take(code)
                self.fresh()
        if n:
            self.save()
        return n

    def heard(self, q, controls, numbers):
        r = super().heard(q, controls, numbers)
        if r.get("changed"):
            self.look = "wanted" if self.may_look() and self.ladder() else self.look       # the design itself was changed: that is checked again
        if r.get("set") and not r.get("changed"):
            r["changed"] = bool(self.measure(r["set"]))
            r["v"] = self.v
            if not r["changed"]:
                r["say"] = "It has that size already, sir."
        r.pop("set", None)
        return r

    def post(self, what, p):
        if what == "set":
            values = p.get("values")
            return {"ok": self.status == "live" and isinstance(values, dict) and bool(self.measure(values)), "v": self.v}
        if what == "file":
            return self.keep(str(p.get("format")), p.get("data"))
        return None

    def keep(self, kind, data):
        """2.5.1: the page made a file for the printer. In an app's window a page can't save what it made itself, so it comes here and gets an ordinary address. One of each kind, the newest."""
        data = stage_shelf.unb64(data) if kind in SAVED_AS and not (lab_link.CTX["cfg"] or {}).get("demo") else b""
        if not data or len(data) > LARGEST_FILE or not data.startswith(SAVED_AS[kind][1]) or not os.path.isfile(self.file()):
            return {"error": "That can't be kept as a file, sir."}
        with open(self.file(kind) + ".tmp", "wb") as f:
            f.write(data)
        os.replace(self.file(kind) + ".tmp", self.file(kind))
        return {"ok": True, "url": f"/bench/file/{self.id}.{kind}"}


# ================================================================ the tool, for a wish that reaches the brain in other words
def _t_design(cfg, person, a):
    s, err = lab_link.start(a.get("what"), person=person, of=Part)
    if err:
        raise tools.ToolError(err)
    return {"ok": True, "say": "I'm designing it, sir. It appears on the Bench.", "part": s.id, "link": "/bench-open.html?id=" + s.id, "link_label": "Open the part in its own window"}


tools.register("design_part", "Design a real, solid object to make or 3D print, with exact sizes in millimetres and pieces that fit: a box with a lid, a hinge, a bracket, a hook, a stand, gears, a case for "
               "electronics, a planter. The user can then change its measures, pull it apart and save it for the printer. NOT for scenes, buildings, vehicles or models only to look at (workshop_build).",
               {"what": {"type": "string", "description": "what to design, with every size that was said, in sir's words", "required": True}}, "act", _t_design, group="workshop",
               available=lambda cfg: ready(cfg), summary=lambda a: f"design a part: {a.get('what')}")
tools.group_words("workshop", r"3d.?print\w*|printable|bracket|hinge|enclosure|millimet(?:er|re)s?")


# ================================================================ module contract + routes
def ready(cfg=None):
    return engine_here() and lab_link.stage_brain.usual(cfg)[1] is not None


def boot(cfg):
    lab_link.CTX["cfg"] = lab_link.CTX["cfg"] or cfg
    os.makedirs(Part.place(), exist_ok=True)
    print("  bench: " + ("ready" if ready(cfg) else "not ready: " + str(problem())), flush=True)


def status(cfg):
    return {"ready": ready(cfg), "saved": len(lab_link.shelf(Part))}


def _engine(handler, name):
    """Two files of the engine and its license, byte for byte as they were published."""
    if name not in FILES or not engine_here():
        handler._json({"error": problem() if name in FILES else "There is no such file."}, 503 if name in FILES else 404)
        return
    path, kind = FILES[name]
    with open(os.path.join(ENGINE["dir"], *path.split("/")), "rb") as f:
        data = f.read()
    tag = '"' + hashlib.sha256(data).hexdigest()[:24] + '"'
    asked = getattr(handler, "headers", None)
    if asked and asked.get("If-None-Match") == tag:
        handler.send_response(304)
        handler.send_header("ETag", tag)
        handler.end_headers()
        return
    workshop_link._send(handler, data, kind, (("Cache-Control", "private, no-cache"), ("ETag", tag)))


def _file(handler, name):
    part_id, _, kind = name.partition(".")
    s = lab_link.find(part_id, Part) if kind in SAVED_AS else None
    try:
        with open(s.file(kind), "rb") as f:
            data = f.read()
    except (AttributeError, OSError):
        handler._json({"error": "There is no such file."}, 404)
        return
    called = f"{stage_shelf.spoken_name(s.title or s.q, 'part')}.{kind}"
    workshop_link._send(handler, data, SAVED_AS[kind][0], (("Cache-Control", "no-store"), ("Content-Disposition", f"attachment; filename=\"{called}\"; filename*=UTF-8''{urllib.parse.quote(called)}")))


def handle(handler, method, raw_path, payload):
    path = raw_path.split("?")[0]
    if method == "GET" and path.startswith("/bench/file/"):
        _file(handler, path[len("/bench/file/"):])
        return True
    if method == "GET" and path.startswith("/bench/engine/"):
        _engine(handler, path[len("/bench/engine/"):])
        return True
    return lab_link.handle(handler, method, raw_path, payload, "bench", Part)
