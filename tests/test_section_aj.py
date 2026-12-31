#!/usr/bin/env python3
"""Section AJ: the Studio's film maker (studio.py, programs.py, the Studio's half in video_link.py) without a brain, a voice or HyperFrames: a small
Python script stands in for HyperFrames, so every step, every mistake and Cancel can be played through anywhere. A real film with the real programs is
made in Section P (where they are installed).

    python3 tests/test_section_aj.py
"""
import glob
import json
import os
import re
import shutil
import sys
import tempfile
import time
import types

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
WORK = tempfile.mkdtemp(prefix="jarvis-aj-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
import programs  # noqa: E402
import studio as S  # noqa: E402
import video_link as V  # noqa: E402
V.tools.DATA = os.environ["JARVIS_DATA"]      # never the hub's own: this test writes an activity log and films (until 2.6.0 it did so in the real folder)

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:500]})" if detail and not ok else ""))


def order(text, **video):
    S.Host.cfg = {"video": video}
    o = S.read_order(text)
    return o.sort, o.shape, o.seconds, o.spoken, o.source, o.about


# ---------------------------------------------------------------- the sentence
SENTENCES = {
    "make me a 20 second ad for my bakery": ("ad", "wide", 20, True, "order", ""),
    "turn my note on the garden plan into a vertical video": ("explainer", "tall", 30, True, "note", "the garden plan"),
    "make a video about my notes on composting with your voice": ("explainer", "wide", 30, True, "note", "composting"),
    "turn the teardown of example.com into a 30 second short": ("explainer", "tall", 30, True, "teardown", "example.com"),
    "make a video of what we built this week": ("explainer", "wide", 30, True, "week", ""),
    "half a minute reel for the launch, no voice": ("ad", "tall", 30, False, "order", ""),
    "a 5s logo sting": ("intro", "wide", 5, True, "order", ""), "make an intro for my channel": ("intro", "wide", 10, True, "order", ""),
    "make a 2 minute film about rome": ("clip", "wide", 90, True, "order", ""), "square clip, forty-five seconds": ("clip", "square", 45, True, "order", ""),
}
wrong = {q: got for q, want in SENTENCES.items() if (got := order(q)) != want}
check("one sentence says how long, which shape, spoken or silent, and told from what", not wrong, wrong)
check("how far back: today, yesterday, the past days, this month", [S.read_order(f"a video of {x}").days for x in ("today", "yesterday", "the past 12 days", "this month", "this week")] == [1, 2, 12, 30, 7])
check("the household can say always or never spoken", order("an ad, no voice", narrate="always")[3] and not order("an ad", narrate="never")[3])
S.Host.cfg = {}

# ---------------------------------------------------------------- the script
asked = []


def brain(answer):
    def ask(system, user, most):
        asked.append((system, user))
        return answer, None
    S.Host.ask = staticmethod(ask)


tall = S.read_order("a 20 second reel for my bakery")
brain('Sure!\n{"title": "Morning <Bakery>", "look": "#111 #222 #333", "lines": [{"say": "Fresh  bread.\\n", "show": "a loaf"}, "Come early.", {"say": ""}, 7]}\nThere you go.')
script = S.write_script(tall, "the material")
check("the script is read out of whatever the brain writes around it, and cleaned", script == {"title": "Morning Bakery", "look": "#111 #222 #333", "lines": [
    {"say": "Fresh bread.", "show": "a loaf"}, {"say": "Come early.", "show": ""}, {"say": "7", "show": ""}]}, script)
check("the brain hears the material, how many lines and words, and that a phone is held upright", "the material" in asked[0][1] and "exactly 4 lines" in asked[0][1] and "upright" in asked[0][1] and "invent" not in asked[0][1])
S.write_script(S.read_order("a video of what we built this week"), "- a shed")
check("only a look back at the week is told by the butler himself", "butler" in asked[1][0] and "butler" not in asked[0][0])
for bad in ("I'm sorry, no.", '{"lines": []}', '{"lines": "none"}', "[1, 2]", "{broken", None):
    brain(bad)
    if S.write_script(tall)["lines"] != [{"say": tall.text, "show": "the sentence, set large"}]:
        check(f"without a script there is still a film: {bad!r}", False, S.write_script(tall))
        break
else:
    check("without a usable script the sentence itself is the film", S.write_script(tall)["title"] == "Bakery", S.write_script(tall)["title"])

# ---------------------------------------------------------------- the page and the editor's orders
S.Host.fonts = staticmethod(lambda: ["Open Sans", "Inter"])
spoken = [{"file": "assets/voice-01.wav", "start": .6, "dur": 2.0, "end": 2.6, "say": "Fresh bread.", "show": "a loaf"}, {"file": "assets/voice-02.wav", "start": 3.05, "dur": 1.5, "end": 4.55, "say": "Come early.", "show": ""}]
folder = os.path.join(WORK, "page")
S.prepare_page(folder, "Bread & <b>Butter</b>", 1080, 1920, 30, 5.95, spoken, "assets/music.wav")
page = open(os.path.join(folder, "index.html"), encoding="utf-8").read()
check("the page has the film's size, length and sound, and nothing from the network", 'data-duration="5.95" data-width="1080" data-height="1920" data-fps="30"' in page and page.count("<audio ") == 3
      and 'src="assets/voice-02.wav" data-start="3.05" data-duration="1.50"' in page and "http" not in page and "@" not in page, page)
check("a title is text on it", "<b>" not in page and "Bread &amp; &lt;b&gt;Butter&lt;/b&gt;" in page)
orders = S.editors_orders(tall, script, spoken, 5.95, 30)
check("the editor hears each line with its time, the fonts that exist, and the rules for a phone", '1. 0.60 to 2.60 s: "Fresh bread."  Seen: a loaf' in orders and "Open Sans, Inter" in orders and "170" in orders and not re.search("@[A-Z]+@", orders), orders[:600])
silent = S.editors_orders(S.read_order("an ad, no voice"), script, [], 20, 30)
check("...and for a silent film, when each line is read", "Nobody speaks" in silent and '1. 0.4 to' in silent and "170" not in silent)

# ---------------------------------------------------------------- a stand-in for HyperFrames, and whole films
STANDIN = os.path.join(WORK, "hyperframes.py")
open(STANDIN, "w").write("""import json, os, sys
plan = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "plan.json")))
if sys.argv[1] == "check":
    left = plan["mistakes"].pop(0) if plan["mistakes"] else []
    json.dump(plan, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "plan.json"), "w"))
    if left == "nothing": sys.exit("it broke")
    print("noise before"); print(json.dumps({"lint": {"findings": [{"severity": "error", "code": c, "message": "wrong", "selector": "#a", "fix": "do it right"} for c in left] + [{"severity": "warning"}]}}))
elif plan["render"]:
    print("[INFO] a note of its own"); sys.exit("the encoder said no")
else:
    open(sys.argv[sys.argv.index("-o") + 1], "wb").write(b"film" * 999)
""")


def plan(mistakes=(), render=False):
    json.dump({"mistakes": list(mistakes), "render": render}, open(os.path.join(WORK, "plan.json"), "w"))


S.node, S.hyperframes_js, S.env = lambda: sys.executable, lambda: STANDIN, lambda: dict(os.environ)
S.diag = lambda: {"ready": True, "problems": []}
S.measure = lambda path: {"duration": 2.0, "width": 1080, "height": 1920} if path.endswith("wav") or path.endswith("mp4") else {}
S.poster = lambda film, picture, at: bool(open(picture, "wb").write(b"jpg"))
S.make_music = lambda seconds, path: False
S.Host.notes, S.Host.missions = os.path.join(WORK, "notes"), os.path.join(WORK, "missions")
S.Host.voice_name = staticmethod(lambda: "Test voice")
os.makedirs(S.Host.notes)


class Hub:
    """The hub's index, made up: what the Studio asks it for is not replaced, so a helper that is missing shows here (2.2.0: no film could be kept)."""
    built = 0
    stars = [{"id": 4, "path": "me.md", "label": "Jarvis", "group": "concept"}, {"id": 5, "path": "garden.md", "label": "The garden plan", "group": "note"}]
    INDEX = types.SimpleNamespace(get=lambda: Hub.stars)
    retrieve = staticmethod(lambda words, notes: [1, 0])

    @staticmethod
    def rebuild_index():
        Hub.built += 1
        have = {n["path"] for n in Hub.stars}
        for f in sorted(glob.glob(os.path.join(S.Host.notes, "videos", "*.md"))):
            rel = os.path.relpath(f, S.Host.notes)
            if rel not in have:
                Hub.stars.append({"id": len(Hub.stars) + 4, "path": rel, "label": open(f).readline()[2:].strip(), "group": "note"})


V._srv = lambda: Hub
COUNT = [0]


def film(sentence, edit=None, **more):
    """Play one film through. -> the board: what it said, how it ended."""
    COUNT[0] += 1
    mid, b = f"abc{COUNT[0]:03d}", types.SimpleNamespace(said=[], end=None, edits=[])
    mission = {"brief": sentence, "status": "running"}

    def edit_(m, text, where, seconds, hook, fix):
        b.edits.append((text, fix))
        hook("write", "index.html")
        hook("write", "index.html")
        return edit(mission, where) if edit else ("done", None)

    def finish(m, card, words):
        b.end, b.words = card, words
    os.makedirs(os.path.join(S.Host.missions, mid))
    S.Film(mid, types.SimpleNamespace(get=lambda m: mission, mdir=lambda m: os.path.join(S.Host.missions, m), emit=lambda m, who, kind, text: b.said.append((who, kind, text)),
                                      fail=lambda m, why: setattr(b, "end", why), finish=finish, edit=edit_, keep=V.keep, announce=lambda prompt, otherwise: otherwise)).make()
    b.stages = [t for _w, k, t in b.said if k == "stage"]
    return b


brain('{"title": "Morning Bakery", "look": "warm", "lines": [{"say": "Fresh bread.", "show": "a loaf"}, {"say": "Come early.", "show": "a door"}]}')
S.Host.speak = staticmethod(lambda text: (b"RIFF", None, "audio/wav"))
plan()
b = film("a 10 second reel for my bakery")
check("a film: script, write, check, render, once each and in this order", b.stages == ["SCRIPT", "WRITE", "CHECK", "RENDER"], b.said)
check("the voice sets the length, whatever was asked for", 'data-duration="6.45"' in open(os.path.join(S.Host.missions, "abc001", "app", "index.html")).read() and b.end["narrated"] and b.end["voice"] == "Test voice", b.said)
note = open(os.path.join(S.Host.notes, b.end["rel"]), encoding="utf-8").read()
check("it is kept with a note that says how it came about", os.path.isfile(b.end["path"]) and "1. Fresh bread." in note and "Asked: a 10 second reel for my bakery" in note and "/video/file/abc001" in note, note)
check("the film's note is a star at once: the page is told its number", b.end["idx"] == next(n["id"] for n in Hub.stars if n["path"] == b.end["rel"]) and b.end["concept"]["idx"]
      == next(n["id"] for n in Hub.stars if n["path"] == V.ABOUT_NOTE) and Hub.built == 2, (b.end.get("idx"), Hub.stars, Hub.built))
check("the first film brings the note all of them hang on, and hangs that on the assistant's own star", b.end["concept"]["anchor_idx"] == 4 and os.path.isfile(os.path.join(S.Host.notes, "videos", "HyperFrames.md")))
two = film("a 10 second reel for my bakery")
check("a second film of the same name on the same day does not take the place of the first", two.end["path"] != b.end["path"] and two.end["rel"] != b.end["rel"] and os.path.isfile(b.end["path"]))
check("what the page is told is what earlier versions told it", set(b.end) == {"id", "brief", "title", "note", "url", "poster", "duration", "width", "height", "path", "downloads", "rel", "ts", "ok", "narrated", "voice", "summary",
                                                                              "label", "concept", "idx", "anchor_idx", "test"}, sorted(b.end))

plan([["overlap", "overlap", "late"], ["late"]])
b = film("a reel for my bakery")
check("mistakes go back to the editor once, each of them named once; what is left does not stop the film", [f for _t, f in b.edits] == [False, True] and b.edits[1][0].count("overlap") == 1 and "Try: do it right" in b.edits[1][0]
      and b.end["test"] == {"ok": False, "errors": ["late: wrong (#a) Try: do it right"], "warnings": 1, "fixed": 1} and b.stages.count("WRITE") == 1, (b.end, b.said))
plan(["nothing"])
b = film("a reel for my bakery")
check("a checker that breaks is not the editor's fault", len(b.edits) == 1 and "gave no answer: it broke" in b.end["test"]["errors"][0], b.end)
plan(render=True)
check("when the render fails, the last real word of the renderer is the reason", film("a reel").end == "the render failed, sir: the encoder said no")
plan()
S.Host.speak = staticmethod(lambda text: (b"RIFF", None, "audio/wav") if "Fresh" in text else (None, "it is asleep", ""))
b = film("a 10 second reel for my bakery")
check("a voice that breaks off makes a silent film of the length that was asked for, and says so", b.end["narrated"] is False and any("silent" in t for _w, k, t in b.said if k == "error")
      and "<audio" not in open(os.path.join(S.Host.missions, b.end["id"], "app", "index.html")).read() and "Nobody speaks" in b.edits[0][0], b.said)


def cancel(mission, where):
    mission["status"] = "cancelled"
    return None, None


b = film("a silent reel", cancel)
check("Cancel ends it where it is, without a word", b.end is None and b.stages == ["SCRIPT", "WRITE"], (b.end, b.stages))
b = film("a silent reel", lambda m, where: (os.remove(os.path.join(where, "index.html")), (None, "it lost the page"))[1])
check("an editor that leaves nothing behind is a failure with its reason", b.end == "it lost the page", b.end)
b = film("a video of what we built this week, no voice")
check("with nothing to tell it says so and uses the sentence", any("no log of these days" in t for _w, k, t in b.said if k == "error") and b.end["title"] == "Morning Bakery", b.said)

# ---------------------------------------------------------------- finding a film again
json.dump({"title": "Garden Tour", "brief": "the tulips", "path": __file__, "ts": 5}, open(os.path.join(S.Host.missions, "abc001", "video.json"), "w"))
json.dump({"title": "Gone", "path": WORK + "/nowhere.mp4", "ts": 9e9}, open(os.path.join(S.Host.missions, "abc002", "video.json"), "w"))
open(os.path.join(S.Host.missions, "abc003", "video.json"), "w").write("{half")
newest = max(S.films(), key=lambda c: c["ts"])
check("a film is found by a word of its title or its order, otherwise it is the newest; one whose file is gone is not offered", S.pick("play the garden film you made")["title"] == "Garden Tour" and S.pick("the tulips")["id"] == "abc001"
      and S.pick("play the video")["ts"] == newest["ts"] and S.pick(mid="abc002") is None and S.pick(mid="abc001")["title"] == "Garden Tour" and "Gone" not in [c["title"] for c in S.films()])

# ---------------------------------------------------------------- what it can be told from
open(os.path.join(WORK, "secret.md"), "w").write("not a note")
open(os.path.join(S.Host.notes, "plan.md"), "w").write("Tulips first. " * 2000)
open(os.path.join(S.Host.notes, "garden.md"), "w").write("Beans by the fence.")
told, left = [V._material(S.read_order(t)) for t in ("turn my note on the garden plan into a vertical video", "make a video about my notes on composting with your voice")], Hub.stars
check("a film from a note is told from that note; with none of that name, from the one that fits best", told == [("Beans by the fence.", "The garden plan")] * 2, told)
Hub.stars = None
check("a film is finished even when the index can't be read", V._corpus() == [] and V._new_star("x.md") is None and V._retrieve("x", 3) == [])
Hub.stars = left
check("only notes can be read, and not more of them than a brain can take", len(V._read_note("plan.md")) == S.MATERIAL and V._read_note("../secret.md") == "" and V._read_note("plan.txt") == "" and V._read_note("") == "")
os.makedirs(V.tools.DATA, exist_ok=True)
now = time.time()
with open(os.path.join(V.tools.DATA, "jarvis-episodes.jsonl"), "w") as f:
    for ts, kind, text in ((now - 9 * 86400, "chat", "too old"), (now - 99, "chat", "built the shed"), (now - 98, "call", "a private call"), (now - 97, "chat", "preflight probe"), (now - 96, "note", "")):
        f.write(json.dumps({"ts": ts, "kind": kind, "text": text}) + "\n")
    f.write("half a li")
log = V._log(7)
check("the week's log: these days only, without calls and self-tests", log.count("\n") == 0 and log.endswith("chat: built the shed"), log)

# ---------------------------------------------------------------- the programs
exe = os.path.join(WORK, "bin", "ffprobe")
os.makedirs(os.path.dirname(exe))
open(exe, "w").write("#!/bin/sh\n")
check("a program is looked for where the settings say first", programs.find("ffprobe", exe) == exe and programs.find("no-such-program") is None and programs.find("sibling", beside=exe) is None)
check("versions are compared as numbers", programs.at_least("v22.4.0", 22) and not programs.at_least("v9.9", 22) and programs.at_least("v22.24.0", 22, 23) and not programs.at_least("v22.4.0", 22, 23) and not programs.at_least("", 1))
check("a program that is not there has no version", programs.node_version(os.path.join(WORK, "none")) == "" and programs.node_version(None) == "")

shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
