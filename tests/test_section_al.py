#!/usr/bin/env python3
"""Section AL: the Workshop's builds (stage_words.py, stage_script.py, stage_build.py, stage_brain.py, stage_shelf.py, stage_photo.py, stage_page.py) with a
brain and a picture service whose answers are written down here. Nothing is sent anywhere. Where Playwright and the real 3D kit are there (setup_vendor.py puts it
in viewer/vendor/esm; STAGE_BUNDLE=<file> names another one), every tool the builder is told about is used on the real stage as it is told to use it.

    python3 tests/test_section_al.py
"""
import base64
import io
import json
import os
import random
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.error

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-al-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import languard  # noqa: E402
import stage_brain  # noqa: E402
import stage_build  # noqa: E402
import stage_page  # noqa: E402
import stage_photo  # noqa: E402
import stage_script  # noqa: E402
import stage_shelf  # noqa: E402
import stage_words as words  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:700]})" if detail and not ok else ""))


def until(what, secs=8):
    end = time.time() + secs
    while time.time() < end:
        if what():
            return True
        time.sleep(.01)
    return False


# ================================================================ 1. the script
def part(name, label="Doing it", code="W.add(new THREE.Object3D()); // long enough", narrate=""):
    return f"//@part {name} | {label}{' || ' + narrate if narrate else ''}\n{code}\n//@end\n"


def read(text, finished=True, cut=None):
    reader, out, i = stage_script.Reader(), [], 0
    while i < len(text):
        step = cut() if cut else len(text)
        out += reader.feed(text[i:i + step])
        i += step
    return out + reader.end(finished)


TEXT = ("```js\n//@title \"Red Boat\"\nHere is the hull:\n" + part("Hull One", "Laying the hull", "const a = 1;\n// a comment\nW.add(a);") + "//@note Tar, sir.\n" + part("sail", "Hoisting", narrate="It catches the wind.")
        + "//@remove hull-one\n//@new world: a desert\n//@new\n//@pass\n//@wait hm\n//@ack Yes\n//@say Done, sir.\n```\n")
whole = read(TEXT)
check("a script is read piece by piece", [p["op"] for p in whole] == ["title", "part", "note", "part", "remove", "new", "new", "pass", "wait", "ack", "say"] and whole[0]["text"] == "Red Boat" and whole[4]["name"] == "hull-one"
      and whole[1] == {"op": "part", "name": "hull-one", "label": "Laying the hull", "narrate": "", "code": "const a = 1;\n// a comment\nW.add(a);"} and whole[3]["narrate"] == "It catches the wind." and whole[5]["kind"] == "world", whole)
RND = random.Random(4)
check("... the same wherever the answer is cut on its way", all(read(TEXT, cut=lambda: RND.randint(1, 30)) == whole for _ in range(300)))
check("a forgotten //@end is forgiven, when the next piece begins and at the end", [p["name"] for p in read("//@part a | A\nW.add('something');\n//@part b | B\nW.add('something that is long enough to be all of it');") if p["op"] == "part"] == ["a", "b"])
check("half a part is thrown away when the answer was cut off", [p["name"] for p in read(part("a") + "//@part b | B\nconst half", finished=False)] == ["a"])
done = [dict(p, n=i) for i, p in enumerate(read(part("a", code="W.add('the first of them');") + part("b") + part("a", code="W.add('another one now');") + "//@remove b\n" + part("c")))]
check("what stands: the newest of each name, without what was removed", [(p["name"], p["code"][:14]) for p in stage_script.standing(done)] == [("a", "W.add('another"), ("c", "W.add(new THRE")], stage_script.standing(done))
check("a part written down can be read again", read(stage_script.written(whole[1])) == [whole[1]])
check("whole parts of an answer that broke off", stage_script.whole(part("a") + "//@part b | B\nconst half").strip().endswith("//@end") and "half" not in stage_script.whole(part("a") + "//@part b | B\nconst half"))
for brief, kind, stage in (("a mechanical watch movement", None, "studio"), ("an island with a lighthouse", None, "world"), ("a 3d scene of a windmill on a hill", None, "world"), ("a teapot", None, "studio"), ("the solar system", None, "space"), ("a wireless speaker", "world", "world"), ("how a black hole works", "explain", "space"),
                           ("how a bridge carries weight", "explain", "studio"), ("a castle", "plan", "studio"), ("a comet", "bench", "studio")):
    if stage_build.stage_for(brief, kind) != stage:
        check(f"“{brief}” stands in the {stage}", False, stage_build.stage_for(brief, kind))
check("places, things and space get their own stage", True)
check("the studio is told as the place where a thing stands, not as the thing", "are not the subject" in stage_build.words.for_build("studio", "studio"))

# ================================================================ 2. builds, with a brain that answers from a list
stage_shelf.FOLDER[0] = os.path.join(WORK, "data", "workshop")
os.makedirs(stage_shelf.FOLDER[0], exist_ok=True)
CFG = {"brains": {"home": {"label": "Home", "base_url": "http://127.0.0.1:9/v1", "model": "home-1"}, "cloud": {"label": "Cloud", "api": "anthropic", "model": "claude-opus-5-5", "api_key": "x"}}, "workshop": {}, "openai": {"api_key": "sk-test"}}
for m in (stage_brain, stage_photo):
    m.CTX["cfg"] = CFG
ANSWERS, ASKED, GATE = [], [], threading.Event()
GATE.set()
WHO = {"name": "home"}


def choose(build, images):
    build.brain, build.local, build.sees, build.brain_label = WHO["name"], WHO["name"] == "home", True, WHO["name"].title()
    build.model = build.model if build.by_hand else CFG["brains"][WHO["name"]]["model"]
    return CFG["brains"][WHO["name"]], None


def stream(brain, body, on_text=None, on_think=None, should_stop=None, **how):
    ASKED.append({"system": body["system"], "messages": json.loads(json.dumps(body["messages"])), "body": body, **how})
    text, stop, error = (ANSWERS.pop(0) + (None,))[:3] if ANSWERS and isinstance(ANSWERS[0], tuple) else ((ANSWERS.pop(0) if ANSWERS else "//@say Nothing left."), "end_turn", None)
    said = ""
    for i in range(0, len(text), 23):
        if not GATE.is_set() and "format" not in body["output_config"]:          # the gate holds the builder up, not the ear
            GATE.wait(5)
        if should_stop and should_stop():
            stop = "stopped"
            break
        said += text[i:i + 23]
        if on_text:
            on_text(text[i:i + 23])
    return {"text": said, "stop": stop, "error": error, "usage": {"input_tokens": 1000, "output_tokens": 100}, "model": brain["model"], "ttft": .1}


stage_brain.choose, stage_brain.brainstream.stream = choose, stream


def begin(brief="a red boat", *answers, **how):
    ANSWERS[:] = answers
    ASKED.clear()
    build, err = stage_build.start(brief, **how)
    assert build, err
    until(lambda: not build.busy)
    return build


def say(build, text, *answers, **how):
    ANSWERS[:] = answers
    ASKED.clear()
    r = build.heard(text, **how)
    until(lambda: not build.busy)
    return r


ops = lambda b: [p["op"] + (":" + p["name"] if "name" in p else "") for p in b.parts]          # noqa: E731
meant = lambda intent, line="", **x: json.dumps({"intent": intent, "line": line, **x})           # noqa: E731
b = begin("  a   red boat ", TEXT.split("//@remove")[0] + "//@say Done, sir.")
check("a build: its title, its parts in order, and it is on the shelf", b.status == "live" and b.title == "Red Boat" and ops(b) == ["part:hull-one", "note", "part:sail", "say"] and [p["n"] for p in b.parts] == [1, 2, 3, 4]
      and b.brief == "a red boat" and [c["title"] for c in stage_shelf.everything()] == ["Red Boat"], (b.status, ops(b)))
check("... the page gets only what it does not have yet", [p["n"] for p in b.news(2)["parts"]] == [3, 4] and b.news(4)["parts"] == [] and b.news()["status"] == "live")
r = say(b, "make it green", meant("change", "Green, sir."), "//@ack Again\n//@wait Mixing the paint.\n" + part("Hull One", "Painting", "W.add('all green this time');") + "//@say Painted.")
check("a change: answered at once, and only what changes is written", r["intent"] == "edit" and r["ack"] == "Green, sir." and ops(b)[4:] == ["ack", "wait", "part:hull-one", "say"] and b.parts[4]["told"] and all(p["edit"] and p["q"] == "make it green" for p in b.parts[4:]), (r, b.parts[4:]))
check("... the brain knows that he has answered", "Green, sir." in json.dumps(ASKED[1]["messages"][-1]) and "no //@ack" in json.dumps(ASKED[1]["messages"][-1]))
n = len(b.parts)
r = say(b, "how long is it", meant("talk"), "//@say Six metres, sir.")
check("a question is answered, and nothing is built", (r["intent"], r["ack"]) == ("chat", "Six metres, sir.") and ops(b)[n:] == ["say"] and b.parts[-1]["told"], r)
turns = len(b.turns)
r = say(b, "call my sister", meant("other"))
check("what isn't meant for it is passed on and forgotten", r["intent"] == "pass" and len(b.turns) == turns and len(ASKED) == 1)
r = say(b, "build me a castle", meant("new", kind="world", brief="a castle"))
check("something new is handed back to the page", (r["intent"], r["kind"], r["brief"]) == ("new", "world", "a castle") and len(b.turns) == turns)
r = say(b, "a taller mast", "I would say it is a change", part("mast") + "//@say Up.")
check("when the ear doesn't know, it is a change", r["intent"] == "edit" and "part:mast" in ops(b))
r = say(b, "is there room for a flag", meant("talk"), part("flag") + "//@say There is now.")
check("a question that was a wish after all still becomes one", r["intent"] == "edit" and ops(b)[-2:] == ["part:flag", "say"], r)
turns = len(b.turns)
r = say(b, "hm", meant("talk"), "Well.")
check("no usable answer: he says so, and it is forgotten", r["intent"] == "chat" and "no answer" in r["ack"] and len(b.turns) == turns, r)
r = say(b, "add an anchor", part("anchor") + "//@say Done.", sure=True)
check("a sure change needs no ear", len(ASKED) == 1 and r["intent"] == "edit" and "part:anchor" in ops(b))
n, turns = len(b.parts), len(b.turns)
r = say(b, "and a net", ("", "error", "no line"), sure=True)
check("a change that fails: he says so, and the build stays", b.status == "live" and b.parts[-1]["op"] == "say" and "no line" in b.parts[-1]["text"] and len(b.turns) == turns, b.parts[n:])
check("another sky needs no brain, but the brain is told", b.sky("time", "night") and b.sky("weather", "clear") and not b.sky("gravity", "off") and [p["code"] for p in b.parts[-2:]] == ['W.time("night");', 'W.weather("clear");'] and b.parts[-1]["quick"]
      and "sky-weather" in json.dumps(b.turns[-2:]))
check("... and what somebody says there is text, never code", b.sky("time", 'x"); alert(1); ("') and json.loads(b.parts[-1]["code"][7:-2]) == 'x"); alert(1); ("')

# talking while it is being built
GATE.clear()
ANSWERS[:] = [part("one") + part("two") + "//@say End.", meant("change", ""), meant("talk"), part("late") + "//@say Late.", "//@say Two, sir."]
b, _ = stage_build.start("a slow boat")
until(lambda: ASKED)
answers = {said: b.heard(said) for said in ("make it red", "how many masts")}
GATE.set()
until(lambda: not b.busy)
check("what is said meanwhile is kept for later, one after the other", answers["make it red"]["intent"] == "edit" and answers["make it red"]["ack"] in stage_build.LATER and ops(b).index("part:late") > ops(b).index("part:two") and b.status == "live", (answers, ops(b)))
GATE.clear()
ANSWERS[:] = [part("one") + part("two") + part("three") + "//@say End."]
ASKED.clear()
b, _ = stage_build.start("a slow boat")
until(lambda: ASKED)
b.stop = True
GATE.set()
until(lambda: not b.busy)
check("stopping it stops it", b.status == "error" and b.message == "Stopped, sir.", (b.status, b.message))

# help for a brain at home
b = begin("a boat", "I would begin with the hull.", part("hull") + "//@say Done.")
check("a brain that talks instead of building is reminded once", b.status == "live" and "part:hull" in ops(b) and b.stats["reminded"] == 1 and words.REMIND in json.dumps(ASKED[1]["messages"][-1], ensure_ascii=False))
b = begin("a boat", "I would begin with the hull.", "And then the sail.")
check("... and then he says that it is too small", b.status == "error" and "not in parts I can build" in b.message and not stage_shelf.has(b.id), b.message)
b = begin("a boat", (part("a") + "//@part b | B\nconst half", "max_tokens"), part("b") + "//@say All.")
check("an answer that broke off goes on after its last whole part", ops(b) == ["part:a", "part:b", "say"] and "half" not in json.dumps(b.turns) and b.stats["continued"] == 1, ops(b))
b = begin("a boat", (part("a") + "//@part b | B\nconst half", "max_tokens"), (part("b") + "//@part c | C\nx", "max_tokens"))
check("... once; then it says how to go on", ops(b) == ["part:a", "part:b", "say"] and "Tell me what to add" in b.parts[-1]["text"], ops(b))
check("it is told how much room it has", "YOUR ROOM" in ASKED[0]["system"] and ASKED[0]["system"].startswith(words.PRODUCT[:200]))
b = begin("a boat", ("", "refusal"))
check("a refusal is said as one", b.status == "error" and "would rather not" in b.message)
b = begin("a boat", ("", None, "the line is dead"))
check("a brain that can't be reached is said to be", b.status == "error" and "the line is dead" in b.message)
WHO["name"] = "cloud"
b = begin("a boat", part("a") + "//@say Done.")
check("a cloud brain: its instructions and the last message are marked to be remembered, and it costs something", isinstance(ASKED[0]["system"], list) and ASKED[0]["system"][0]["cache_control"] and "YOUR ROOM" not in ASKED[0]["system"][0]["text"]
      and ASKED[0]["messages"][-1]["content"][-1]["cache_control"] and b.stats["cost"] == round((1000 * 4 + 100 * 20) / 1e6, 4), b.stats)
b = begin("a boat", "Only words.")
check("... it is not reminded", len(ASKED) == 1 and b.status in ("live", "error"))
WHO["name"] = "home"
check("the receipt knows Opus 5.6", stage_brain.cost("claude-opus-5-6", {"input_tokens": 1e6, "output_tokens": 1e6}) == 24)
check("the receipt", stage_brain.cost("claude-opus-5-5", {"input_tokens": 1e6, "output_tokens": 1e6}) == 24 and stage_brain.cost("claude-opus-5-5", {"input_tokens": 1e6, "output_tokens": 1e6}, "fast") == 48 and stage_brain.cost("home-1", {"output_tokens": 1e6}) == 0)

# repairs
b = begin("a boat", "".join(part(f"p{i}") for i in range(6)) + "//@say Done.")
ANSWERS[:] = [part("p0", "Again", "W.add('a simpler one, sir');")]
ASKED.clear()
ok = b.failed("p0", "x is not defined")
until(lambda: not b.busy)
check("a part that fails is written once more", ok and ops(b)[-1] == "part:p0" and b.status == "live" and "x is not defined" in json.dumps(ASKED[0]["messages"]) and len(ASKED[0]["messages"]) == 1 and not b.failed("p0", "again"))
again = []
for i in range(1, 6):
    ANSWERS[:] = [part(f"p{i}")]
    again.append(b.failed(f"p{i}", "boom"))
    until(lambda: not b.busy)
check("... four in a build, no more", again == [True, True, True, False, False], again)
b.model = "hand-built"
b.repaired.clear()
check("... and never one that a person built", not b.failed("p1", "boom"))

# ================================================================ 3. the shelf
b = begin("a kept boat", "//@title Kept Boat\n" + part("a") + "//@say Done.")
stage_build.ALL.clear()
c = stage_build.find(b.id)
check("a build is opened again from the disk", c is not b and ops(c) == ops(b) and c.title == "Kept Boat" and c.news()["status"] == "live" and stage_build.find(b.id) is c)
r = say(c, "add a sail", part("sail") + "//@say Up.", sure=True)
check("... and can be talked to, with all that was said", "part:sail" in ops(c) and "a kept boat" in json.dumps(ASKED[0]["messages"]))
OLD = {"id": "1101-101010-abcde", "kind": "studio", "stage": "studio", "brief": "an old lamp", "title": "Old Lamp", "parts": [{"op": "part", "n": 1, "name": "foot", "label": "Foot", "code": "W.add('x')", "narrate": "", "edit": False, "at": 1.2}, {"op": "say", "n": 2, "text": "Done.", "edit": False, "at": 2}],
       "turns": [{"role": "user", "content": [{"type": "text", "text": "an old lamp"}]}, {"role": "assistant", "content": "//@say Done."}], "stats": {"built": 12, "out": 9}, "created": 1, "built": 12, "status": "live", "model": "x", "brain": "gone", "local": True, "something": "else",
       "shelf": {"pin": True, "names": ["Lamp "], "label": "By hand"}}
stage_shelf.put(OLD["id"], "world.json", json.dumps(OLD).encode())
o = stage_build.find(OLD["id"])
check("builds from before this release open", ops(o) == ["part:foot", "say"] and o.news()["stats"]["elapsed"] == 12 and stage_shelf.everything()[0]["title"] == "Old Lamp" and stage_shelf.everything()[0]["names"] == ["lamp"])
o.save()
check("... and keep what is only on the disk", stage_shelf.read(OLD["id"])["shelf"]["pin"] is True)
bad = ["../x", "..", "a/b", "abc", "UPPER", "a" * 41, "", None, 7, "abcd\n", "_shelf", ".hidden"]
check("an id that isn't one never becomes a path", not [i for i in bad if stage_shelf.path(i) or stage_shelf.has(i) or stage_shelf.picture(i, "x") or stage_build.find(i)])
check("the small picture: only for a build that is there, and not a huge one", stage_shelf.keep_small_picture(b.id, b"jpg") and stage_shelf.small_picture(b.id) == b"jpg" and not stage_shelf.keep_small_picture("nope-1234", b"jpg") and not stage_shelf.keep_small_picture(b.id, b"x" * 3_000_001))
stage_shelf.put("1101-000000-broke", "world.json", b"{not json")
check("a broken file doesn't hide the others", {"Old Lamp", "Kept Boat"} <= {x["title"] for x in stage_shelf.everything()} and stage_build.find("1101-000000-broke") is None)
for i in range(stage_build.KEEP + 4):
    x = stage_build.add(stage_build.Build(brief="x", status="live"))
    x.began -= 1000 - i
check("memory stays small", len(stage_build.ALL) == stage_build.KEEP, len(stage_build.ALL))


# ================================================================ 4. a picture on the workbench
def picture(w=1600, h=900):
    try:
        from PIL import Image
        out = io.BytesIO()
        Image.new("RGB", (w, h), (90, 140, 200)).save(out, "JPEG")
        return out.getvalue()
    except ImportError:
        return b"\xff\xd8 not really a picture"


def seen(kind, **x):
    return json.dumps({"kind": kind, "title": "A lamp", "line": "A lamp, sir.", "x0": .1, "y0": .1, "x1": .6, "y1": .9, **x})


def lay(said, source, *answers):
    bench, _ = stage_build.workbench()
    ANSWERS[:] = answers
    ASKED.clear()
    r = stage_build.lay_on(bench.id, picture(), said, source)
    x = stage_build.ALL.get(r.get("id")) or bench
    until(lambda: not x.busy)
    return r, x


r, x = lay("", "upload", seen("object"), part("foot") + "//@say Done.")
check("a thing in a picture becomes a build", r["ok"] and r["ack"] == "A lamp, sir." and x.status == "live" and x.kind == "bench" and "A lamp" in x.brief and ASKED[1]["messages"][0]["content"][0]["type"] == "image" and stage_shelf.has(x.id, "sketch.jpg"), r)
check("... the page sees the picture, each version once", x.news(0)["sketch"] and "sketch" not in x.news(1) and "sketch" not in x.news(0, x.sketch_v))
r, x = lay("build this", "screen", seen("plan"), part("house") + "//@say Done.")
check("a floor plan becomes a house", x.kind == "plan" and words.PLAN[:300] in ASKED[1]["system"])
r, x = lay("", "camera", seen("nothing", line=""))
check("nothing to be seen: the workbench waits for another one", r["ok"] is False and r["line"] and x.status == "waiting" and x.sketch is None and x.news()["hint"] == stage_build.HINTS["waiting"])
r, x = lay("rebuild this", "screen", seen("page"))
check("a web page on the screen is not a model", r.get("page") and x.status == "waiting")
r, x = lay("as a 3D model", "screen", seen("page"), part("a") + "//@say Done.")
check("... unless that was asked for", r["ok"] and x.status == "live")
r, x = lay("", "upload", seen("scene"), part("a") + "//@say Done.")
check("a landscape leaves the workbench", r["reopen"] and x.kind == "world" and x.id == r["id"])
check("one picture at a time", stage_build.lay_on(x.id, picture())["busy"] and stage_build.lay_on("nope-1234", picture())["busy"])

# ================================================================ 5. the photograph, with a service that isn't there
NET, SENT, NAP = [], [], []


class Net(io.BytesIO):
    pass


def open_cloud(req, wait, reason=""):
    SENT.append((req, reason))
    a = NET.pop(0)
    if isinstance(a, tuple):
        raise urllib.error.HTTPError(req.full_url, a[0], "no", {}, io.BytesIO(json.dumps({"error": {"message": a[1]}}).encode()))
    if isinstance(a, Exception):
        raise a
    return Net(a if isinstance(a, bytes) else json.dumps(a).encode())


real_open, languard.open_cloud, real_sleep = languard.open_cloud, open_cloud, time.sleep
languard.ALLOW_CLOUD_MODELS = True


class Clock:
    time, sleep = staticmethod(time.time), staticmethod(NAP.append)


stage_photo.time = Clock
FINE = {"data": [{"b64_json": base64.b64encode(picture(300, 200)).decode()}], "usage": {"output_tokens": 1000, "input_tokens_details": {"text_tokens": 100, "image_tokens": 200}}}


def photo(build, *net, apart=False):
    NET[:], SENT[:], NAP[:] = net, [], []
    r = stage_photo.start(build, picture(), apart)
    until(lambda: (build.render or {}).get("status") != "rendering")
    return r


b = begin("a mug", "//@title Blue Mug\n" + part("mug", code="W.add(W.text('BEST DAD', {size: 2})); W.add(W.text(`${1}`)); W.add(W.text('it\\'s'));") + "//@say Done.")
r = photo(b, FINE)
body = SENT[0][0].data
check("a photograph: ordered from the model, kept, and counted", r["ok"] and b.render["status"] == "ready" and stage_shelf.has(b.id, "render-1.png") and stage_shelf.has(b.id, "render-1.jpg") and b.news()["render"]["url"].endswith("/render/1")
      and b.render["usd"] == round((1000 * 30 + 100 * 5 + 200 * 8) / 1e6, 4) and SENT[0][1].startswith("cloud:"), b.render)
check("... it is told which words stand on the thing", b'"BEST DAD"; "it\'s"' in body and b"${1}" not in body and stage_photo.MODELS[0].encode() in body and body.count(b'name="image[]"') == 1)
say(b, "another handle", part("handle") + "//@say Done.", sure=True)
check("... and is out of date when the model changes", b.news()["render"]["stale"] is True)
photo(b, (429, "busy"), FINE)
check("a busy service is asked again", b.render["status"] == "ready" and NAP == [4] and len(SENT) == 2)
photo(b, (404, "The model does not exist"), FINE)
check("a model this key may not use gives way to the next", b.render["status"] == "ready" and stage_photo.MODELS[1].encode() in SENT[1][0].data)
said = {}
for name, net in {"key": [(401, "bad key")], "refused": [(400, "rejected by our safety system")], "gone": [OSError("x"), OSError("x")], "blocked": [languard.NotLocal("no")], "nothing": [{"data": [{}]}], "broken": [b"<html>", b"<html>"], "other": [(400, "bad size")]}.items():
    photo(b, *net)
    said[name] = (b.render["status"], b.render["error"], len(SENT))
check("every way it can fail is said in words", all(s == "failed" and e.endswith(".") for s, e, _ in said.values()) and "key" in said["key"][1] and "won't" in said["refused"][1] and "reach" in said["blocked"][1] and said["blocked"][2] == 1 and "sk-test" not in str(said), said)
photo(b, {"data": [{"url": "https://files.example/x.png"}]}, picture(300, 200))
check("a picture that comes as an address is fetched through the same gate, without the key", b.render["status"] == "ready" and SENT[1][0].full_url == "https://files.example/x.png" and not SENT[1][0].has_header("Authorization"))
CFG["openai"]["api_key"] = ""
check("no key, no photograph; and only of what stands on the workbench", stage_photo.start(b, picture()).get("nokey") and "Only things" in stage_photo.start(stage_build.Build(kind="world", status="live"), picture())["error"])
CFG["openai"]["api_key"] = "sk-test"
languard.ALLOW_CLOUD_MODELS = False
check("... nor when cloud models are switched off", stage_photo.key() is None)
languard.open_cloud = real_open

# ================================================================ 6. rebuild a page, look at a picture
HTML = "<!doctype html><html><head><title> My Page </title></head><body>" + "<p>words</p>" * 40 + "</body></html>"
ANSWERS[:] = ["```html\n" + HTML + "\n```"]
page, err = stage_page.rebuild(picture(), "darker")
until(lambda: stage_page.PAGES[page["id"]].status != "building")
d = stage_page.news(page["id"])
check("a page is written, without its fences, and kept", d["status"] == "live" and d["chunk"] == HTML and d["title"] == "My Page" and stage_page.finished(page["id"]) == HTML and stage_page.news(page["id"], 100)["chunk"] == HTML[100:], d)
stage_page.PAGES.clear()
check("... also after a restart", stage_page.news(page["id"])["chunk"] == HTML and "error" in stage_page.news("p../../x"))
check("the page's frame may reach nothing", all(x in stage_page.SHELL_POLICY for x in ("default-src 'none'", "connect-src 'none'", "form-action 'none'", "sandbox allow-scripts")) and "allow-same-origin" not in stage_page.SHELL_POLICY)
ANSWERS[:] = ["Too short."]
page, _ = stage_page.rebuild(picture())
until(lambda: stage_page.PAGES[page["id"]].status != "building")
check("no page came: he says so", stage_page.news(page["id"])["status"] == "error" and stage_page.finished(page["id"]) is None)
ANSWERS[:], ASKED[:] = ["A mug, sir."], []
a, err = stage_page.look(picture(), "what is this", "camera", "You are a butler.")
check("a question about a picture", a["answer"] == "A mug, sir." and ASKED[0]["system"].startswith("You are a butler.") and "camera" in ASKED[0]["system"])
ANSWERS[:] = [("", "refusal")]
check("... and nothing to look at", stage_page.look(picture(), "", "screen", "")[0] is None and stage_page.look(b"", "", "screen", "")[1])

# ================================================================ 7. what the builder is told, and the real stage
TOLD = "\n".join(words.ALL.values())
kit = "".join(open(os.path.join(SRC, "workshop", f), encoding="utf-8").read() for f in ("kit-core.js", "kit-mat.js", "kit-make.js", "world.html"))
tools_named = sorted(set(re.findall(r"\bW\.([A-Za-z]\w*)", TOLD)) | set(re.findall(r"\bb\.([a-z]\w*)\(", TOLD)))
check("every tool the builder is told about has its name in the kit", not [t for t in tools_named if not re.search(rf"\b{t}\b", kit)], [t for t in tools_named if not re.search(rf"\b{t}\b", kit)])
lists = re.findall(r"textures: ([a-z ]+);", TOLD)[0].split() + re.findall(r"for products also ([a-z ]+)", TOLD)[0].split() + re.findall(r"W\.metal\(kind, \{finish\}\)   ([a-z ]+);", TOLD)[0].split() + re.findall(r"kinds of tree: ([a-z ]+)\.", TOLD)[0].split()
check("... and every texture, metal and tree", len(lists) > 40 and not [t for t in lists if not re.search(rf"\b{t}\b", kit)], [t for t in lists if not re.search(rf"\b{t}\b", kit)])
check("nothing in the instructions is left unfilled", not re.findall(r"\{(?:role|what|brief|text|tokens)\}", TOLD) and all(words.for_build(k, s) for k in stage_shelf.KINDS for s in ("world", "studio", "space")))
example = {n: re.search(rf"  const {n} = .*?W\.add\({n}\);", words.SHAPES, re.S).group(0) for n in ("kiosk", "fox")}
metals, textures, trees = lists[lists.index("aluminium"):lists.index("titanium") + 1], lists[:lists.index("aluminium")], lists[lists.index("titanium") + 1:]
EACH = {
    "studio": [("shapes", example["kiosk"] + "W.scale(14);W.frame([0, 5, 0], 14);"),
               ("creature", example["fox"] + "fox.position.set(4, 0, 0);"),
               ("materials", f"""const textures = {json.dumps(textures)}, metals = {json.dumps(metals)};
                 textures.forEach((texture, i) => W.add('t' + i, new THREE.Mesh(new THREE.SphereGeometry(.5, 24, 16), W.mat('#8a7a60', {{texture, scale: 1, bump: .02, rough: .6, metal: 0, clearcoat: .2}})).translateX(i - 13)));
                 metals.forEach((m, i) => ['brushed', 'polished', 'mirror', 'bead', 'anodised'].forEach((finish, j) => W.add(`m${{i}}-${{j}}`, new THREE.Mesh(new THREE.SphereGeometry(.4, 16, 12), W.metal(m, {{finish}})).translateX(i - 6).translateY(1 + j))));
                 ['gloss', 'satin', 'matte', 'soft'].forEach((finish, i) => W.add('p' + i, new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), W.plastic('#141518', {{finish}})).translateZ(i + 2)));
                 [W.fabric('#2a2d33'), W.rubber('#111'), W.pcb(), W.glass('#fff', .3), W.glass('#fff', {{frosted: true}}), W.windowGlass(), W.glow('#7fd4ff', 2), W.nightGlow('#ffd890', 2), W.metal('steel', {{texture: 'knurl'}}), W.plastic('#222', {{texture: 'dots'}})]
                   .forEach((m, i) => {{ if (!m.isMaterial) throw new Error('no material ' + i); W.add('o' + i, new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), m).translateZ(-i - 2)); }});"""),
               ("every-shape", """const it = W.prop((b) => { for (const m of ['plain', 'brick', 'metal:steel', 'glass', 'window', 'glow', 'night', 'plastic', 'rubber']) { b.mat(m); b.box(1, 1, 1, '#887766').rot(0, 1, 0).scale(1, 2, 1).at(0, 1, 0); }
                 b.mat('plain'); b.rbox(1, 1, 1, .1, '#fff'); b.cyl(1, 1.2, 2, '#fff', 24); b.cone(1, 2, '#fff', 24); b.sphere(1, '#fff'); b.dome(1, '#fff'); b.capsule(.4, 2, '#fff'); b.torus(1, .1, '#fff'); b.ring(1, .5, .2, '#fff');
                 b.lathe([[0, 0], [1, .2], [.8, 1], [0, 1.2]], '#fff'); b.extrude([[0, 0], [2, 0], [1, 2]], 1, '#fff', .05); b.tube([[0, 0, 0], [1, 1, 0], [2, 0, 1]], .1, '#fff'); b.roof(3, 2, 1, '#a65b3c', .3); b.geo(new THREE.IcosahedronGeometry(1), '#fff'); });
                 it.position.x = 6; W.add('all', it, {explode: [0, 3, 0], label: 'Everything', about: 'It shows every shape.', spawn: 'pop'});
                 W.add('many', W.instances(it, [{p: [9, 0, 0], r: 1, s: .3, c: '#ff0000'}, {p: [9, 2, 0], r: [0, 1, 0], s: [.2, .3, .2]}]));
                 W.add('one', new THREE.Mesh(W.merge([new THREE.BoxGeometry(1, 1, 1), new THREE.BoxGeometry(1, 2, 1)]), W.mat('#fff')));
                 W.add('word', W.text('HELLO', {size: 1, color: '#fff', glow: 1, wrap: 3})); W.add(W.particles({count: 50, center: [0, 1, 0], area: [2, 2, 2], color: '#fff', size: .1, speed: [0, .1, 0], wobble: .1, nightOnly: true})); W.add(W.label('Here', [0, 3, 0], {size: .4, color: '#fff'}));"""),
               ("sums", """const r = W.rng(5), s = W.rng(5); if (r() !== s()) throw new Error('rng'); const n = [W.noise.n2(1.3, 2.2), W.noise.n3(1.3, 2.1, 3.7), W.noise.fbm(1.2, 2.1, 4), W.noise.ridge(1.2, 2.4, 4)];
                 if (!n.every((x) => x >= -1.01 && x <= 1.01)) throw new Error('noise ' + n); if (W.clamp(5, 0, 1) !== 1 || W.lerp(0, 10, .5) !== 5 || Math.abs(W.smooth(.5) - .5) > 1e-6) throw new Error('sums');
                 for (const k of ['hour', 'night', 'wind', 'rain', 'snow', 'flash', 'sunDir', 'voice']) if (!(k in W.env)) throw new Error('env ' + k); W.store.kept = 7;"""),
               ("alive", "if (W.store.kept !== 7) throw new Error('store'); W.onTick((t, dt, env) => { W.store.ticks = [t, dt, env.voice]; }); W.add('gone', new THREE.Object3D()); W.remove('gone');"),
               ("beside", "if (!W.store.ticks) await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))); W.frame([0, 4, 0], 12, {azimuth: 30, elevation: 40});")],
    "world": [("land", """W.scale(60); W.time('golden hour', 0); W.add('land', W.terrain({size: 400, res: 160, height: (x, z) => { const r = Math.hypot(x, z); return r < 30 ? 5 + W.noise.fbm(x * .05, z * .05, 3) : 5 - (r - 30) * .35; }, palette: [[0, '#cbb98c'], [4, '#5d7a3c'], [9, '#7a756b']], texture: 'grass'}));
                 W.water({level: 0, color: '#2f6f86', deep: '#0b2a3a'}); W.frame([0, 8, 0], 24); W.store.keep = [[0, 0, 7]];"""),
              ("green", f"""const where = (o) => W.scatter({{within: 26, inner: 6, minH: 1, maxH: 20, maxSlope: .7, spacing: 2, avoid: W.store.keep, scale: [.8, 1.2], seed: 3, ...o}});
                 const spots = where({{count: 14}}); if (!spots.length) throw new Error('no spots'); W.add('grass', W.grass({{count: 8000, within: [0, 0, 28], avoid: W.store.keep, height: .4, color: '#6b8f45'}}));
                 W.add('wood', W.forest({json.dumps(trees[:3])}, spots, {{height: 7, autumn: .3}})); W.add('stones', W.rocks(where({{count: 9, seed: 8}}), {{size: 1, moss: .4}}));
                 {json.dumps(trees)}.forEach((k, i) => {{ const t = W.tree(k, {{height: 6, seed: i}}); t.position.set(i * 2 - 10, W.heightAt(i * 2 - 10, 20), 20); W.add('tree-' + k, t); }}); W.add('rock', W.rock({{size: 1, seed: 2, moss: .5}}));"""),
              ("life", """if (!(W.heightAt(0, 0) > 3) || !(W.slopeAt(0, 0) >= 0)) throw new Error('ground'); W.add('road', W.path([[0, 8], [4, 16], [2, 26]], {width: 2, color: '#8a7a60', texture: 'gravel'})); W.add('fire', W.fire([3, W.heightAt(3, 3), 3], 1));
                 W.lamp([0, 9, 0], {color: '#ffd890', intensity: 20, distance: 20}); W.ambience('ocean'); W.weather('fog'); W.fog('#c9c4b8', .004); W.time(22.5, 1);""")],
    "space": [("star", "W.scale(40);W.frame([0, 0, 0], 32);W.add('star', new THREE.Mesh(new THREE.SphereGeometry(4, 64, 48), W.glow('#ffcf80', 2)));W.add('light', new THREE.PointLight('#fff', 3, 0, 0));"),
              ("planet", """const m = new THREE.Mesh(new THREE.SphereGeometry(2, 64, 48), W.mat('#6f8fb0', {texture: 'rock', scale: 2.4, bump: .06})); m.position.set(14, 0, 4); W.add('planet', m); W.add(W.label('Planet', [14, 4, 4]));
                 W.add('belt', W.rocks(Array.from({length: 40}, (_, i) => ({p: [Math.cos(i) * 25, 0, Math.sin(i) * 25], s: .3 + i / 80})), {size: 1}));""")],
    "explain": [("one", "W.stage('studio');W.scale(10);W.frame([0, 5, 0], 8);W.add('c', new THREE.Mesh(new THREE.CylinderGeometry(3, 3, 8, 48), W.glass('#dff0ff', .3)));"),
                ("two", "W.remove('one');W.stage('space');W.add('s', new THREE.Mesh(new THREE.SphereGeometry(3), W.glow('#fff', 1.5)));"), ("three", "W.stage('world');W.add('b', new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), W.mat('#fff')));")],
    "plan": [("house", """W.units('m');W.scale(9);W.frame([0, 1.2, 0], 6.4, {elevation: 40});
                W.store.plan = {rooms: [{name: 'Living room', x0: -5, z0: -3, x1: 0, z1: 3, floor: 'planks'}, {name: 'Kitchen', x0: 0, z0: -3, x1: 5, z1: 0, floor: 'tiles'}, {name: 'Bath', x0: 0, z0: 0, x1: 2.5, z1: 3, floor: 'marble'}, {name: 'Study', x0: 2.5, z0: 0, x1: 5, z1: 3, floor: 'carpet'}],
                  open: [['Kitchen', 'Living room']], doors: [{x: 0, z: 1, width: .9}, {x: -3, z: 3, width: .9, front: true}], windows: [{x: 3, z: -3, width: 1.2, sill: .9}, {x: -5, z: 0, width: 2, sill: 0}]};
                const fp = W.store.fp = W.floorplan(W.store.plan);
                if (fp.rooms.length !== 4 || Math.abs(fp.room('Kitchen').cx - 2.5) > .01 || Math.abs(fp.room('Kitchen').w - 5) > .01 || !(fp.top > 2.5) || !fp.inside(1, 1, .3) || fp.inside(20, 1, .3)) throw new Error('plan ' + JSON.stringify(fp));
                for (const k of ['x0', 'z0', 'x1', 'z1']) if (typeof fp.bounds[k] !== 'number' || typeof fp.lot[k] !== 'number') throw new Error('bounds');"""),
             ("furniture", """const g = new THREE.Group(); ['armchair', 'basin', 'bath', 'bed', 'bookshelf', 'car', 'chair', 'coffee table', 'desk', 'dining table', 'fridge', 'island', 'kitchen', 'lamp', 'nightstand', 'plant', 'rug', 'shower', 'single bed', 'sofa', 'toilet', 'tv', 'wardrobe', 'washer'].forEach((k, i) => {
                 const o = W.furniture(k, {seats: 6}); const size = new THREE.Box3().setFromObject(o).getSize(new THREE.Vector3()); if (!(size.x > .1 && size.y > .005 && size.x < 6)) throw new Error(k + ' ' + size.toArray()); o.position.set((i % 6) * 1.6 - 4, 0, Math.floor(i / 6) * 1.4 - 2); g.add(o); }); W.add('furniture-all', g);"""),
             ("plot", """const {inside, lot} = W.store.fp; W.add('lawn', W.grass({count: 2000, height: .1, mask: (x, z) => !inside(x, z, .3) && Math.min(x - lot.x0, lot.x1 - x, z - lot.z0, lot.z1 - z) > .2})); W.add('drive', W.path([[-3, 3], [-3, 6]], {width: 1.2, texture: 'cobble'})); W.lamp([0, 2.3, 0]);"""),
             ("upstairs", "W.store.up = W.floorplan({rooms: [{name: 'Bedroom', x0: -5, z0: -3, x1: 5, z1: 3, floor: 'planks'}], open: [], doors: [], windows: [{x: 0, z: 3, width: 1.4, sill: .9}], height: 2.7, level: 1, explode: [0, 7.5, 0]}); if (!(W.store.up.top > W.store.fp.top)) throw new Error('level');"),
             ("roof", "for (const kind of ['flat', 'gable', 'hip']) W.add('roof-' + kind, W.roof(W.store.up.bounds, {kind, y: W.store.up.top, texture: 'slate', color: '#59606a', pitch: 30, overhang: .4}), {explode: [0, 14.5, 0], label: 'Roof'});"),
             ("again", "const p = W.store.plan; p.open.push(['Study', 'Kitchen']); W.store.fp = W.floorplan(p); W.frame([2.5, 1.2, -1.5], 3.2, {elevation: 35});")]}

BUNDLE = os.environ.get("STAGE_BUNDLE") or os.path.join(SRC, "viewer", "vendor", "esm", "workshop-stage.js")
try:
    from playwright.sync_api import sync_playwright
except Exception:  # noqa: BLE001
    sync_playwright = None
if sync_playwright and os.path.isfile(BUNDLE):
    import sealed
    from workshop_link import STAGE_POLICY
    code = open(BUNDLE, encoding="utf-8").read().replace("</script", "<\\/script").replace("<!--", "<\\!--")
    world = open(os.path.join(SRC, "workshop", "world.html"), encoding="utf-8").read().replace("<!--STAGE-KIT-->", "<script>" + code + "\nwindow.__WORKSHOP_KIT=__WORKSHOP_KIT;</script>", 1)
    desk = """<!doctype html><body style="margin:0"><script>window.GOT = []; const f = document.createElement('iframe'); f.setAttribute('sandbox', 'allow-scripts allow-pointer-lock'); f.src = '/w' + location.search;
      f.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;border:0'; document.body.append(f); addEventListener('message', (e) => { if (e.source === f.contentWindow) { GOT.push(e.data); if (e.data.ev === 'beat') f.contentWindow.postMessage({type: 'fable-cmd', cmd: 'beatDone'}, '*'); } });
      window.cmd = (cmd, x) => f.contentWindow.postMessage({type: 'fable-cmd', cmd, ...x}, '*');</script>"""

    def serve(r):
        path = r.request.url.split("hub.test", 1)[1]
        r.fulfill(content_type="text/html", headers={"Content-Security-Policy": sealed.policy(STAGE_POLICY, world)}, body=world) if path.startswith("/w") else r.fulfill(content_type="text/html", body=desk) if path.startswith("/?") else r.fulfill(status=404, body="")
    with sync_playwright() as p:
        how = {"args": ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]}
        browser = p.chromium.launch(**how)
        for kind, parts in EACH.items():
            pg = browser.new_page(viewport={"width": 900, "height": 600})
            pg.route("**/*", serve)
            stage = kind if kind in ("world", "space") else "studio"
            pg.goto(f"http://hub.test/?kind={'world' if kind == 'space' else kind}&stage={stage}&mute=1&still=1")
            pg.wait_for_function("GOT.some((m) => m.ev === 'ready' || m.ev === 'failed')", timeout=60000)
            told = [{"op": "part", "n": i, "name": n, "label": n, "code": c, "narrate": "", "edit": n == "again"} for i, (n, c) in enumerate(parts, 1)]
            pg.evaluate("(d) => cmd('data', {d})", {"status": "live", "kind": kind, "stage": stage, "title": kind, "stats": {"built": 1}, "parts": told})
            try:
                pg.wait_for_function(f"GOT.filter((m) => m.ev === 'part' || m.ev === 'error').length >= {len(told)}", timeout=180000)
            except Exception as e:  # noqa: BLE001
                print("  slow:", str(e)[:100])
            got = pg.evaluate("GOT.filter((m) => m.ev === 'part' || m.ev === 'error')")
            fail = [m for m in got if m["ev"] == "error" or m.get("ok") is False]
            check(f"what the builder of “{kind}” is told works on the real stage", len(got) == len(told) and not fail, [(m.get("name"), m.get("message")) for m in fail] or got)
            if os.environ.get("SHOTS"):
                pg.wait_for_timeout(2500)
                pg.screenshot(path=os.path.join(os.environ["SHOTS"], f"al-{kind}.png"))
            pg.close()
        browser.close()
else:
    print("PASS skipped: the real stage (needs Playwright and the bundled kit)")
    RESULTS.append(True)

shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
