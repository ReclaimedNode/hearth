#!/usr/bin/env python3
"""Section AU: the Bench (bench_link.py, bench_words.py, viewer/v8/bench.js) with a brain whose answers are written down here. Nothing is sent anywhere.
With Node.js the pulling apart and laying flat are tried; where Sculta is installed too (setup_sculta.py, or SCULTA_DIR), every example runs in the real engine; with Playwright the whole stage does.

    python3 tests/test_section_au.py
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-au-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import bench_link as bench  # noqa: E402
import bench_words as words  # noqa: E402
import lab_link as lab  # noqa: E402
import name_link  # noqa: E402
import setup_sculta  # noqa: E402
import stage_brain  # noqa: E402
import tools  # noqa: E402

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


REAL = os.environ.get("SCULTA_DIR") or setup_sculta.HOME
HERE = bool(setup_sculta.version(REAL))
if HERE:
    bench.ENGINE["dir"] = REAL
else:                                                  # the server's part can be tried without it
    bench.ENGINE["dir"] = os.path.join(WORK, "engine")
    for f in setup_sculta.NEEDED:
        os.makedirs(os.path.dirname(os.path.join(bench.ENGINE["dir"], f)), exist_ok=True)
        open(os.path.join(bench.ENGINE["dir"], f), "w").write('{"version": "9"}' if f == "package.json" else f)

EXAMPLES = {n: open(os.path.join(words.FOLDER, n + ".txt"), encoding="utf-8").read() for n in words.SHOWN}
READ = {n: lab.read(t.replace("#name", "#title", 1), True) for n, t in EXAMPLES.items()}

# ================================================================ 1. the words
check("every example is a whole answer with three to seven measures", all(r["whole"] and r["title"] and r["say"] and len(r["try"]) >= 3 and 3 <= len(bench.measures(r["code"])) <= 7 for r in READ.values()),
      {n: (r["whole"], len(r["try"]), len(bench.measures(r["code"]))) for n, r in READ.items()})
check("no file lies there that nobody uses", sorted(os.listdir(words.FOLDER)) == sorted(n + ".txt" for n in words.SHOWN))
check("the nearest example goes along", words.nearest("a hinge with a pin")[0] == "hinge" and words.nearest("a case for my raspberry pi")[0] == "case" and words.nearest("something nice")[:2] == ["box", "stand"])
check("a brain with room gets three, a small one gets one", words.new("a phone stand, a hook and a box").count("#title") == 4 and words.new("a box", False).count("#title") == 2)
BOX = READ["box"]["code"]
m = bench.measures(BOX)
check("a measure is a number with a name in a comment", [x["name"] for x in m] == ["w", "d", "h", "wall", "r", "fit"] and m[3] == {"name": "wall", "label": "Wall", "value": 2.4}, m)
code, n = bench.with_measures(BOX, {"wall": 3, "Height": 55.5, "nothing": 4, "w": 80.0, "d": True, "r": "9", "fit": 1e9})
check("other numbers go in by name or label, and only those that are numbers", n == 2 and "\nwall = 3      # Wall" in code and "\nh = 55.5 " in code and "\nw = 80 " in code and "\nr = 6 " in code and "\nfit = 0.3 " in code, code[:300])

# ================================================================ 2. the server
ANSWERS, ASKED = [], []


DEEP, GO, STEPS = [], [False], []


def brain(build, system, messages, most, effort="low", on_text=None, stop=None, deep=False, **_):
    if deep:
        while not GO[0] and not stop():
            time.sleep(.02)
        text = DEEP.pop(0) if DEEP and not stop() else "#pass"
        STEPS.append((deep, messages[0]["content"]))
        on_text(text)
        return {"text": text, "stop": "end_turn", "error": None, "usage": {}}
    ASKED.append({"system": system, "text": messages[0]["content"]})
    text = ANSWERS.pop(0) if ANSWERS else "#pass"
    for i in range(0, len(text), 97):
        on_text(text[i:i + 97])
    build.brain_label = "Test brain"
    return {"text": text, "stop": "end_turn", "error": None, "usage": {}}


tools.DATA = os.path.join(WORK, "data")
stage_brain.ask = brain
CFG = {"brains": {"x": {"base_url": "http://127.0.0.1:9/v1", "model": "m"}, "y": {"base_url": "http://127.0.0.1:8/v1", "model": "n"}}, "brain": "x"}
lab.CTX["cfg"] = stage_brain.CTX["cfg"] = CFG
stage_brain.usual = lambda cfg=None, person=None: ("x", CFG["brains"]["x"], None)
bench.boot(CFG)


class Browser:
    """A request, and what came back."""
    def __init__(self, method, path, body=None, headers=None):
        self.code, self.data, self.head, self.headers = 200, None, [], headers or {}
        self.taken = bench.handle(self, method, path, body)

    def _json(self, d, code=200):
        self.data, self.code = d, code

    def send_response(self, code):
        self.code = code

    def send_header(self, k, v):
        self.head.append((k, v))

    def end_headers(self):
        pass

    @property
    def wfile(self):
        me = self

        class W:
            @staticmethod
            def write(b):
                me.data = b
        return W


def post(path, **body):
    return Browser("POST", "/bench/" + path, body).data


def get(path):
    return Browser("GET", "/bench/" + path)


def answer(name):
    return EXAMPLES[name].replace("#name", "#title", 1)


ANSWERS.append(answer("box"))
new = post("new", q="design me a box with a lid that fits")
PART = new["id"]
check("a wish becomes a part", until(lambda: get("part/" + PART).data["status"] == "live"), get("part/" + PART).data)
d = get("part/" + PART).data
check("the page gets the script and its measures", d["code"] == BOX and d["measures"] == m and d["title"] == "Box with a Lid" and not d["look"], d)
check("the brain got the language, the rules and the nearest examples", "extrude2d" in ASKED[0]["system"] and "never share space" in ASKED[0]["system"] and "Box with a Lid" in ASKED[0]["system"] and ASKED[0]["text"].endswith("design me a box with a lid that fits"))
v = d["v"]
check("another number needs no brain", post(f"part/{PART}/set", values={"wall": 3})["ok"] and len(ASKED) == 1 and get("part/" + PART).data["measures"][3]["value"] == 3 and get("part/" + PART).data["v"] == v + 1)
check("the same number is no change", post(f"part/{PART}/set", values={"wall": 3})["ok"] is False and post(f"part/{PART}/set", values=[1])["ok"] is False and post(f"part/{PART}/set")["ok"] is False)
check("and it can be undone", post(f"part/{PART}/undo")["ok"] and get("part/" + PART).data["code"] == BOX)
ANSWERS.append("#set wall = 4; Height = 60\n#say Four millimetres and sixty high, sir.\n")
r = post(f"part/{PART}/say", text="thicker walls and higher", controls="wall = 2.4 (Wall)", numbers="body: 80 x 60 x 40 mm")
now = {x["name"]: x["value"] for x in get("part/" + PART).data["measures"]}
check("a sentence can be answered with measures", r["changed"] and r["say"].startswith("Four") and "set" not in r and now["wall"] == 4 and now["h"] == 60, (r, now))
check("the brain knew the measures and the pieces", "MEASURES NOW: wall = 2.4 (Wall)" in ASKED[-1]["text"] and "body: 80 x 60 x 40 mm" in ASKED[-1]["text"])
ANSWERS.append("#say It holds about a hundred and fifty millilitres.")
check("a question changes nothing", post(f"part/{PART}/say", text="how much fits in?") == {"changed": False, "say": "It holds about a hundred and fifty millilitres.", "v": get("part/" + PART).data["v"]})
ANSWERS.append("#code\n" + BOX.replace("80 ", "90 ", 1) + "\n#end")
check("a mistake that the engine found goes back to the brain", post(f"part/{PART}/fix", message="line 3: unknown name", line=3)["trying"] and until(lambda: get("part/" + PART).data["status"] == "live" and "w = 90" in get("part/" + PART).data["code"]))
ANSWERS.append("The lid is too wide, so I make it narrower.\n```\n" + BOX.replace("80 ", "95 ", 1) + "\n```\nThat should do.")
check("a script that comes without its heading is found", post(f"part/{PART}/fix", message="bevel(): edge selector matched 0 edges", line=2)["trying"] and until(lambda: get("part/" + PART).data["status"] == "live" and "w = 95" in get("part/" + PART).data["code"]) and get("part/" + PART).data["code"].rstrip().endswith("roughness=0.5)"))
check("and some help goes along with what the engine says", "Leave this bevel out" in ASKED[-1]["text"], ASKED[-1]["text"][:300])
ASKED.pop()
check("with what the engine said", "WHAT THE ENGINE SAYS: line 3: unknown name" in ASKED[-1]["text"] and "It happened in line 3" in ASKED[-1]["text"])
s = get("shelf").data
check("it is on the shelf", s["ready"] and [x["title"] for x in s["parts"]] == ["Box with a Lid"] and s["parts"][0]["by"] == "Test brain", s)
check("the Lab's shelf is another one", Browser("GET", "/lab/shelf").taken is False and lab.shelf() == [] and lab.find(PART) is None)
bench.Part.OPEN.clear()
check("and is still there after a start", get("part/" + PART).data["title"] == "Box with a Lid")
check("who designs is a choice of its own", post("writers", brain="y", force=True)["now"] == "y" and get("writers").data["now"] == "y" and lab.picked() == "" and post("writers", brain="")["now"] == "")
check("deleted is deleted", post(f"part/{PART}/delete")["ok"] and get("part/" + PART).code == 404 and get("shelf").data["parts"] == [])
check("other addresses are not the Bench's", get("part").taken is False and Browser("GET", "/benches/x").taken is False and get("w/" + PART).code == 404 or get("w/" + PART).taken is False)
kept = open(os.path.join(bench.ENGINE["dir"], "lib/edge.mjs"), "rb").read()
f = get("engine/edge.mjs")
tag = dict(f.head)["ETag"]
check("the engine's files are handed out as they are", f.data == kept and dict(f.head)["Content-Type"].startswith("text/javascript") and get("engine/sculta.wasm").data == open(os.path.join(bench.ENGINE["dir"], "wasm/sculta.wasm"), "rb").read() and get("engine/LICENSE").code == 200)
check("once is enough for a browser that has them", Browser("GET", "/bench/engine/edge.mjs", headers={"If-None-Match": tag}).code == 304)
check("and nothing else from that folder", all(get("engine/" + x).code == 404 for x in ("package.json", "../package.json", "lib/edge.mjs", "", "..%2fpackage.json")))
t = tools.REGISTRY["design_part"] if hasattr(tools, "REGISTRY") and "design_part" in tools.REGISTRY else None
ANSWERS.append(answer("hook"))
made = bench._t_design(CFG, None, {"what": "a hook for my coat"})
check("the brain can start one with its tool, and the link opens it", re.fullmatch(r"/bench-open\.html\?id=[a-f0-9]{12}", made["link"]) and "bench-open" in open(os.path.join(SRC, "viewer", "v8", "makers.js")).read())
until(lambda: get("part/" + made["part"]).data["status"] == "live")
# 2.5.1: a file for the printer gets an ordinary address
ANSWERS.append(answer("hook")); mine = bench._t_design(CFG, None, {"what": "another hook"})["part"]; until(lambda: get("part/" + mine).data["status"] == "live")
b64 = lambda b: base64.b64encode(b).decode()      # noqa: E731
kept = post(f"part/{mine}/file", format="3mf", data=b64(b"PK\3\4" + b"x" * 50))
f = get(f"file/{mine}.3mf")
check("a saved file has an address of its own", kept.get("url") == f"/bench/file/{mine}.3mf" and f.code == 200 and f.data[:2] == b"PK" and dict(f.head)["Content-Disposition"].startswith('attachment; filename="') and ".3mf" in dict(f.head)["Content-Disposition"]
      and dict(f.head)["X-Content-Type-Options"] == "nosniff", (kept, f.head))
bad = [("html", b"<b>"), ("3mf", b"<script>"), ("glb", b"nope"), ("json", b"{}"), ("jpg", b"\xff\xd8\xff"), ("../x", b"PK"), ("stl", b"")]
check("only what a part can be saved as is kept", all("error" in post(f"part/{mine}/file", format=k, data=b64(d)) for k, d in bad) and "error" in post(f"part/{mine}/file", format="stl", data=5))
bench.LARGEST_FILE, was = 40, bench.LARGEST_FILE
check("... and nothing huge", "error" in post(f"part/{mine}/file", format="stl", data=b64(b"y" * 41)))
bench.LARGEST_FILE = was
check("no other file of the hub can be fetched that way", all(get("file/" + x).code == 404 for x in (mine + ".json", mine + ".jpg", mine + ".stl", mine, "0" * 12 + ".3mf", "../config.json", mine + ".3mf.tmp", "../bench/" + mine + ".3mf")))
CFG["demo"] = True
check("the public demo keeps nobody's files", "error" in post(f"part/{mine}/file", format="stl", data=b64(b"solid")))
CFG.pop("demo")
post(f"part/{mine}/delete")
check("a deleted part takes its files with it", get(f"file/{mine}.3mf").code == 404 and not [x for x in os.listdir(bench.Part.place()) if x.startswith(mine)])
was, bench.ENGINE["dir"] = bench.ENGINE["dir"], os.path.join(WORK, "none")
check("without the engine it says what is missing, and the page leaves the wish to the Workshop", "--with-sculta" in post("new", q="design me a box")["error"] and get("shelf").data["ready"] is False and get("engine/edge.mjs").code == 503)
bench.ENGINE["dir"] = was

# quick first, and thinking only when it is needed
off = {"base_url": "http://127.0.0.1:9/v1", "model": "m", "extra_body": {"reasoning_effort": "none"}}
b = stage_brain.thinking(off, 25)
check("a brain can be told how hard to think, by a number", b["extra_body"] == {"chat_template_kwargs": {"reasoning_effort": 25}} and off["extra_body"] == {"reasoning_effort": "none"}, b)
KINDS = {"a server that knows reasoning_effort": (off, ["low", "high"]), "a template with a switch (Qwen, GLM, Gemma)": ({"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}}, ["low", "high"]),
         "one that counts from 1 to 100": ({**off, "making_effort": 25}, [25, 50]), "one that begins higher": ({**off, "making_effort": "medium"}, ["medium", "high"]), "one that is to think as hard as it can": ({**off, "making_effort": "max"}, ["max"]),
         "one whose owner wants no thinking": ({**off, "making_effort": "none"}, []), "0 is none too": ({**off, "making_effort": 0}, []), "one that nothing is known about: it thinks always, or never": ({}, []),
         "Claude": ({"api": "anthropic"}, ["medium", "high"]), "Claude with a number": ({"api": "anthropic", "making_effort": 25}, ["medium", "high"]), "Claude, high": ({"api": "anthropic", "making_effort": "high"}, ["high"])}
for name, (b, want) in KINDS.items():
    check(f"the ladder of {name}", stage_brain.ladder(b) == want, stage_brain.ladder(b))
CFG["brains"]["x"]["extra_body"] = {"reasoning_effort": "none"}
state = lambda i: get("part/" + i).data              # noqa: E731
wide = lambda n: answer("box").replace("80 ", f"{n} ", 1)      # noqa: E731


def begin(*quick, deep=(), go=True, q="design me a box"):
    GO[0], DEEP[:], ANSWERS[:], STEPS[:] = go, deep, quick, []
    i = post("new", q=q)["id"]
    until(lambda: state(i)["status"] in ("live", "error"))
    return i


i = begin(wide(80), "#pass")
a = state(i)
check("the quick one is there at once, and it is to be checked", a["look"] == "wanted" and a["harder"] and not a["draft"] and a["thinking"] == 0, a)
check("a brain that can't see checks it by its sizes", post(f"part/{i}/look", numbers="body: 80 x 60 x 40 mm")["looking"] and until(lambda: state(i)["look"] == "done") and "body: 80 x 60 x 40 mm" in ASKED[-1]["text"] and "#wrong" in ASKED[-1]["system"])
check("a good one is not thought about", not STEPS and state(i)["v"] == a["v"] and not post(f"part/{i}/look", numbers="x")["looking"])
i = begin(wide(80), "#wrong It has to be 100 wide, and it is 80.", wide(99), "#pass")
post(f"part/{i}/look", numbers="body: 80 x 60 x 40 mm")
until(lambda: state(i)["look"] == "wanted" and state(i)["measures"][0]["value"] == 99)
check("one that is wrong is corrected quickly first, and looked at once more", state(i)["look"] == "wanted" and state(i)["measures"][0]["value"] == 99 and "It has to be 100 wide" in ASKED[-1]["text"] and "design me a box" in ASKED[-1]["text"] and not STEPS, state(i))
post(f"part/{i}/look", numbers="body: 99 x 60 x 40 mm"); until(lambda: state(i)["look"] == "done")
check("... and when that helped, nobody thinks", not STEPS and state(i)["measures"][0]["value"] == 99 and state(i)["look"] == "done")
i = begin(wide(80), "#wrong It has to be 100 wide, and it is 80.", wide(80), deep=[wide(100)], go=False)
post(f"part/{i}/look", numbers="body: 80 x 60 x 40 mm")
until(lambda: state(i)["thinking"])
a = state(i)
GO[0] = True
until(lambda: state(i)["look"] == "done")
z = state(i)
check("when it stays wrong it is thought through, and is there meanwhile", a["draft"] and a["status"] == "live" and not a["harder"] and a["measures"][0]["value"] == 80 and z["measures"][0]["value"] == 100 and z["undo"] == 1 and not z["draft"], (a, z))
check("... on the first step, with what is wrong and the attempt", [s for s, _ in STEPS] == ["low"] and "It has to be 100 wide" in STEPS[0][1] and "w = 80" in STEPS[0][1] and "Design this: design me a box" in STEPS[0][1], STEPS)
i = begin(wide(80), "#wrong Too small.", "#pass", deep=[wide(100)], go=False)
post(f"part/{i}/look", numbers="x")
until(lambda: state(i)["thinking"])
post(f"part/{i}/set", values={"w": 70})
check("whoever goes on with the quick one keeps it, and nobody thinks on for nothing", until(lambda: state(i)["look"] == "done", 5) and state(i)["measures"][0]["value"] == 70 and not GO[0], state(i))
i = begin(wide(80), wide(81), deep=[wide(82), wide(83)])
for n in range(3):
    post(f"part/{i}/fix", message=f"mistake {n}", line=0)
    until(lambda: state(i)["status"] == "live")
check("a mistake gets a quick repair, then it climbs", [s for s, _ in STEPS] == ["low", "high"] and "mistake 1" in STEPS[0][1] and "mistake 2" in STEPS[1][1] and state(i)["measures"][0]["value"] == 83, (STEPS and [s for s, _ in STEPS], state(i)["measures"][0]))
i = begin("I can't.", deep=[answer("hook")], q="design me a hook")
check("when the quick one comes to nothing, it thinks at once", state(i)["status"] == "live" and state(i)["title"] == "Wall Hook" and len(STEPS) == 1, state(i))
i = begin("I can't.", q="design me a hook")
check("when neither comes, it says so", state(i)["status"] == "error" and "didn't manage" in state(i)["message"], state(i))
i = begin(wide(80), deep=[wide(90), wide(95)])
check("somebody can ask for it", post(f"part/{i}/look", harder=True, numbers="x")["looking"] and until(lambda: state(i)["look"] == "done") and state(i)["measures"][0]["value"] == 90 and STEPS[0][0] == "low")
check("... and ask once more, for the next step", post(f"part/{i}/look", harder=True, numbers="x")["looking"] and until(lambda: state(i)["look"] == "done") and state(i)["measures"][0]["value"] == 95 and STEPS[1][0] == "high")
ANSWERS[:] = ["#say Higher, sir.\n" + wide(96)[wide(96).index("#code"):]]
post(f"part/{i}/say", text="make it a little higher")
check("after a change it begins at the bottom again, and the change belongs to the wish", state(i)["look"] == "wanted" and bench.Part.OPEN[i].rung == 0 and "AND LATER: make it a little higher" in bench.Part.OPEN[i].wish())
CFG["workshop"] = {"think": False}
i = begin(wide(80), wide(81), wide(82))
post(f"part/{i}/fix", message="a", line=0); until(lambda: state(i)["status"] == "live"); post(f"part/{i}/fix", message="b", line=0); until(lambda: state(i)["status"] == "live")
check("a household that wants no thinking gets none", not STEPS and not state(i)["harder"] and state(i)["measures"][0]["value"] == 82 and not post(f"part/{i}/look", harder=True, numbers="x")["looking"])
CFG["workshop"] = {"think_minutes": 1}
i = begin(wide(80), deep=[wide(90)], go=False)
bench.Part.OPEN[i].QUICK = 0
was_patience, stage_brain.patience = stage_brain.patience, lambda: .2
post(f"part/{i}/fix", message="a", line=0)
check("it doesn't think for ever", until(lambda: state(i)["status"] == "live", 5) and state(i)["measures"][0]["value"] == 80 and bench.Part.OPEN[i].step() is None)
stage_brain.patience = was_patience
CFG.pop("workshop")
CFG["brains"]["x"].pop("extra_body")
for x in get("shelf").data["parts"]:
    if x["id"] != made["part"]:
        post(f"part/{x['id']}/delete")

# ================================================================ 3. where the pieces go
NODE = shutil.which("node")


def node(script, *args):
    r = subprocess.run([NODE, "--input-type=module", "-e", script, *args], capture_output=True, text=True, timeout=180, cwd="/")
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {"error": (r.stderr or r.stdout)[-900:]}


if NODE:
    fit = os.path.join(WORK, "fit.mjs")
    shutil.copy(os.path.join(SRC, "viewer", "v8", "bench-fit.js"), fit)
    r = node("""const f = await import("file://" + process.argv[1]);
const b = (name, min, max) => { const p = []; for (const x of [0, 1]) for (const y of [0, 1]) for (const z of [0, 1]) p.push(x ? max[0] : min[0], y ? max[1] : min[1], z ? max[2] : min[2]);
  return { name, min, max, pos: Float32Array.from(p), idx: Uint32Array.from([0,1,3,0,3,2, 4,6,7,4,7,5, 0,4,5,0,5,1, 2,3,7,2,7,6, 0,2,6,0,6,4, 1,5,7,1,7,3]) }; };
const box = [b("body", [-40,-30,0], [40,30,40]), b("lid", [-40,-30,34], [40,30,43])], hinge = [b("left", [-34,-30,0], [5,30,10]), b("right", [-5,-30,0], [34,30,10]), b("pin", [-3.6,-29.5,1.4], [3.6,32.4,8.6])];
const stack = [b("c", [-5,-5,20], [5,5,30]), b("a", [-10,-10,0], [10,10,10]), b("b", [-8,-8,10], [8,8,20])], rod = [b("base", [-20,-20,0], [20,20,10]), b("rod", [-2,-2,1], [2,2,40])];
console.log(JSON.stringify({ box: f.apart(box), hinge: f.apart(hinge), stack: f.apart(stack), rod: f.apart(rod), one: f.apart([box[0]]), plate: f.plate([b("tall", [0,0,0], [4,30,50]), b("small", [0,0,0], [10,10,10])]), lay: f.layDown(b("t", [0,0,0], [4,30,50])) }));""", fit)
    check("a lid rises off its box, and the box stays", r.get("box", {}).get("body") == [0, 0, 0] and r["box"]["lid"][:2] == [0, 0] and r["box"]["lid"][2] + 34 > 40, r)
    check("the second leaf goes outward, and the pin slides out along its own length on the side of its head", r["hinge"]["left"] == [0, 0, 0] and r["hinge"]["right"][0] > 9 and r["hinge"]["right"][2] == 0 and r["hinge"]["pin"][0] == 0 and r["hinge"]["pin"][1] - 29.5 > 30, r["hinge"])
    check("a stack opens step by step, from below", 0 == r["stack"]["a"][2] < r["stack"]["b"][2] < r["stack"]["c"][2] and r["stack"]["c"][2] + 20 > r["stack"]["b"][2] + 20, r["stack"])
    check("an upright rod goes up", r["rod"]["rod"][2] > 8 and r["one"] == {"body": [0, 0, 0]}, r["rod"])
    check("for the printer every piece lies on its largest flat side, and none on another", "rot(0, " in r["plate"].split("\n")[0] + r["plate"].split("\n")[1] and r["plate"].count("align_z0(0)") == 2 and r["lay"]["flat"] == 1500, (r["plate"], r["lay"]))
else:
    check("no Node.js here: where the pieces go is not tried", True)

if NODE and HERE:
    texts = os.path.join(WORK, "codes.json")
    line = 'units("mm")\ndef _peg(x, y) = cyl(3, 10, at=(x, y, 0), z0=0)\nn = 4\n' + "\n".join(f"p{i} = {x} | move({i * 60}, 0, 0)" for i, x in enumerate((
        "box(20, 20, 5, z0=0) | add([_peg(i * 6 - 9, 0) for i in range(n) if i % 2 == 0])", "cone(8, 3, 10, segs=64)", "cyl(2, 9, axis=\"y\") | cut(box(min(2, 3), max(1, 2), floor(1.5) + ceil(0.2) + round(0.6)))", "torus(10, 2)", "pipe(8, 5, 10)", "revolve([(0, 0), (10, 0), (8, 12), (0, 12)], segs=96)",
        "extrude2d(rect2d(30, 20, r=3) | cut2d(circle2d(4)), 0, 4)", 'extrude2d(slot2d(30, 10) | union2d(regpoly2d(6, 9)), -3, 3, plane="xz")', 'extrude2d(fillet2d([(0, 0, 2), (20, 0, 3), (10, 20, 4)], segs=6), 0, 5, plane="yz")',
        "loft([(0, circle2d(10, segs=32)), (10, circle2d(6, segs=32))])", 'sweep(circle2d(2), bezier([(0, 0, 0), (0, 0, 20), (20, 0, 20)], segs=24), cap="flat")', "tube([(0, 0, 0), (10, 0, 5), (20, 5, 10)], r=3)", "gear(16, m=2, h=8, bore=4)",
        "thread(8, 10, 3, 4)", 'text3d("Hi", height=10, depth=1)', "box(20, 20, 10) | bevel(sharp, 1, segs=3) | cut(cyl(2, 30), at=[(5, 5, 0), (-5, 5, 0)])", "box(20, 20, 10) | bevel(all, 2, segs=4) | intersect(sphere(11))", "box(4, 4, 10) | radial(6, r=20)",
        "box(4, 4, 10) | array(4, (8, 0, 0)) | scale(1, 1, 2) | mirror(x) | rot(0, 0, 30) | align_z0(0)", 'box(10, 10, 10) | bevel(outer_rim, 1, segs=2) | bevel(bottom_rim, 1) | mat("p", color=(0.2, 0.5, 0.7), roughness=0.5, metallic=0)')))
    grown = {f"{n}+": bench.with_measures(r["code"], {x["name"]: x["value"] * 1.25 for x in bench.measures(r["code"]) if x["name"] not in ("n", "z1", "z2", "lean", "r", "screw", "phone")})[0] for n, r in READ.items()}
    json.dump({**{n: r["code"] for n, r in READ.items()}, **grown, "language": line}, open(texts, "w"))
    r = node("""import fs from "fs"; const s = await import("file://" + process.argv[1] + "/lib/index.mjs"), f = await import("file://" + process.argv[2]), e = await s.loadSculta(), out = {};
for (const [n, code] of Object.entries(JSON.parse(fs.readFileSync(process.argv[3], "utf8")))) { const x = e.createSession(); try { const o = x.eval(code, { strict: true, unit: "mm" });
  out[n] = { parts: Object.keys(o.parts), clash: x.lint({ profile: "print" }).contacts.filter((c) => c.kind === "Intersecting").length, low: Math.min(...Object.values(o.parts).map((p) => p.bbox_min[2])) };
  if (n !== "language") { const p = Object.entries(o.parts).map(([name, i]) => { const t = x.exportIndexedTriangles({ part: name }); return { name, min: i.bbox_min, max: i.bbox_max, pos: t.positions, idx: t.indices }; });
    const y = e.createSession(), q = y.eval(code + "\\n" + f.plate(p), { strict: true, unit: "mm" }); const b = Object.values(q.parts);
    out[n].flat = b.every((k) => Math.abs(k.bbox_min[2]) < .01); out[n].free = b.every((k, i) => b.every((l, j) => i === j || [0, 1].some((a) => k.bbox_max[a] < l.bbox_min[a] - 1 || l.bbox_max[a] < k.bbox_min[a] - 1))); out[n].bytes = y.exportSceneBytes("3mf").length; y.free(); }
  } catch (err) { out[n] = { error: err.message }; } x.free(); }
console.log(JSON.stringify(out));""", REAL, fit, texts)
    bad = {n: x for n, x in r.items() if n == "error" or x.get("error") or (n != "language" and (x["clash"] or not -.01 < x["low"] < .2))}
    check("the real engine makes every example, no two pieces share space, and all stand on the table", len(r) == 2 * len(READ) + 1 and not {n: x for n, x in bad.items() if not n.endswith("+")}, bad)
    check("also when they are a quarter larger", not bad, bad)
    check("and everything that the brain is told about the language is true", len(r.get("language", {}).get("parts", [])) == 20, r.get("language"))
    check("for the printer all lie flat and apart", all(x.get("flat") and x.get("free") and x["bytes"] > 1000 for n, x in r.items() if n != "language"), {n: x for n, x in r.items() if n != "language" and not (x.get("flat") and x.get("free"))})
else:
    check("Sculta or Node.js isn't here: the examples are not run", True)

# ================================================================ 4. the stage, in a real browser with the real engine
try:
    from playwright.sync_api import sync_playwright
except Exception:  # noqa: BLE001
    sync_playwright = None
ESM = os.path.join(SRC, "viewer", "vendor", "esm")
PAGE = """<!doctype html><meta charset="utf-8">IMPORTS<body style="margin:0;background:#000"><div id="g">galaxy</div><div id="j-orb" style="position:fixed;z-index:60;left:1100px;top:10px;width:90px;height:90px"></div><script>
window.S = { said: [], asks: [], graph: [] }; window.__os = { Graph: { pauseAnimation() { S.graph.push('pause'); }, resumeAnimation() { S.graph.push('go'); } } }; window.__fable = { close() {} };
window.__jarvis = { say: async (t) => { S.said.push(t); }, status(t) { S.status = t; }, ask: (q) => S.asks.push(q) };
window.taker = (q) => { const r = (window.__jarvisRoutes || []).find((x) => x.re.test(q)); return r ? r.name : null; };
window.hearing = async (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); if (r) await r.handler(q); return r ? r.name : null; };
</script><script type="module" src="/v8/lab.js"></script><script type="module" src="/v8/bench.js"></script>"""
TAKES = ["design me a box with a lid that fits", "Jarvis, can you design me a hinge with a pin?", "make me a wall hook for my coat", "I need a case for my Raspberry Pi", "print me a phone stand", "model me a pair of gears", "build a small planter with a saucer",
         "design a bracket that holds a shelf", "make a thing 40 mm wide that I can 3D print", "create a jar with a screw cap", "design me a cable clip for five cables", "make me a 3D printable dragon"]
LEAVES = ["design me a landing page", "make me a cup of coffee", "build me a jet engine", "design me a house", "simulate a box falling", "make a note to buy a box", "print my shopping list", "make a case for raising the budget", "create a playlist", "build me a dashboard",
          "what's in the box", "design a logo for my hinge company", "make a hook for my video", "turn on the lights", "make a plan for the garden", "draft an email about the bracket"]


def route(r):
    path = r.request.url.split("hub.test", 1)[1].split("?")[0]
    if path == "/":
        page = re.search(r'<script type="importmap">.*?</script>', open(os.path.join(SRC, "viewer", "index.html"), encoding="utf-8").read(), re.S).group(0)
        return r.fulfill(content_type="text/html", body=PAGE.replace("IMPORTS", page))
    if path.startswith("/v8/"):
        return r.fulfill(content_type="text/javascript", body=name_link.page(open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read(), "Jarvis"))
    if path.startswith("/vendor/"):
        return r.fulfill(content_type="text/javascript", body=open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read())
    if path.startswith("/bench/"):
        a = Browser(r.request.method, path, json.loads(r.request.post_data or "{}") if r.request.method == "POST" else None)
        if not a.taken:
            return r.fulfill(status=404, body="")
        return r.fulfill(status=a.code, body=a.data, headers=dict(a.head)) if isinstance(a.data, bytes) else r.fulfill(status=a.code, json=a.data)
    if path == "/bench-open.html":
        return r.fulfill(content_type="text/html", body=open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read())
    if path == "/lab/shelf":
        return r.fulfill(json={"simulations": []})
    return r.fulfill(status=404, body="")


class Web(BaseHTTPRequestHandler):
    """The same for real: a browser saves a file only from a real address."""
    def log_message(self, *a):
        pass

    def do_GET(self, body=None):
        path = self.path.split("?")[0]
        if path.startswith("/bench/"):
            a = Browser(self.command, self.path, body)
            code, head, data = a.code, a.head, a.data
            if not isinstance(data, bytes):
                head, data = [("Content-Type", "application/json")], json.dumps(data).encode()
        else:
            where = os.path.join(SRC, "viewer", path[1:])
            code, head, data = (200, [("Content-Type", "text/html" if path.endswith(".html") else "text/javascript")], name_link.page(open(where, encoding="utf-8").read(), "Jarvis").encode()) if os.path.isfile(where) else (404, [], b"{}")
        self.send_response(code)
        for k, v in head:
            if k.lower() != "content-length":
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def do_POST(self):
        self.do_GET(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))


if sync_playwright and HERE and os.path.isdir(ESM):
    with sync_playwright() as p:
        exe = next((x for x in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/google-chrome-stable") if os.path.isfile(x)), None)
        flags = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
        b = p.chromium.launch(args=flags, executable_path=exe) if exe else p.chromium.launch(args=flags)
        pg = b.new_page(viewport={"width": 1280, "height": 760}, accept_downloads=True)
        wrong = []
        pg.on("pageerror", lambda e: wrong.append(str(e)[:300]))
        pg.route("**/*", route)
        pg.goto("http://hub.test/")
        pg.wait_for_function("(window.__jarvisRoutes || []).some((r) => r.name === 'bench:new') && __bench.usable", timeout=20000)
        ask = lambda q: pg.evaluate("q => taker(q)", q)      # noqa: E731
        said = lambda: pg.evaluate("S.said.splice(0)")       # noqa: E731
        hearing = lambda q: pg.evaluate("q => hearing(q)", q)      # noqa: E731
        ready = lambda v="0": pg.wait_for_function(f"__bench.current?.pieces.length > 0 && __bench.current.v > {v} && __bench.current.mode === 'live' && document.querySelector('#j-bench .work').hidden", timeout=30000)      # noqa: E731
        check("it takes what one can hold in the hand", all(ask(q) == "bench:new" for q in TAKES), [q for q in TAKES if ask(q) != "bench:new"])
        check("and leaves everything else to the others", all(ask(q) in (None, "lab:new") for q in LEAVES), [(q, ask(q)) for q in LEAVES if ask(q) not in (None, "lab:new")])
        ANSWERS[:] = [answer("box")]
        hearing("design me a box with a lid that fits"); ready()
        seen = pg.evaluate("({ title: document.querySelector('#j-bench h1').textContent, line: document.querySelector('#j-bench .caption').textContent, pieces: [...document.querySelectorAll('#j-bench .pieces button')].map((x) => x.textContent), fields: [...document.querySelectorAll('#j-bench .fields label')].map((x) => x.querySelector('span').textContent + '=' + x.querySelector('input').value), g: getComputedStyle(document.getElementById('g')).visibility, doubt: document.querySelector('#j-bench .hint').hidden })")
        check("the box stands there with its pieces, its size and its measures", seen["title"] == "Box with a Lid" and seen["line"].startswith("80 × 60 × 43 mm") and seen["pieces"] == ["body80 × 60 × 40", "lid80 × 60 × 9"] and "Wall=2.4" in seen["fields"] and seen["g"] == "hidden" and seen["doubt"], seen)
        check("and he says his line", said()[-1:] == [READ["box"]["say"]])
        pg.wait_for_timeout(500); pg.screenshot(path=os.path.join(WORK, "box.png"))
        check("pulled apart by a sentence, without a brain", hearing("pull it apart") == "bench:apart" and until(lambda: pg.evaluate("__bench.current.scene.where().lid[2]") > 15 or pg.wait_for_timeout(100)) and pg.evaluate("__bench.current.scene.where().body") == [0, 0, 0] and not ANSWERS, pg.evaluate("__bench.current.scene.where()"))
        pg.wait_for_timeout(1500); pg.screenshot(path=os.path.join(WORK, "apart.png"))
        check("and together again", hearing("put it back together") == "bench:together" and until(lambda: abs(pg.evaluate("__bench.current.scene.where().lid[2]")) < .5 or pg.wait_for_timeout(100)))
        n, v = len(ASKED), pg.evaluate("__bench.current.v")
        hearing("set the wall to 3.5"); ready(v)
        check("a measure in digits is done at once", len(ASKED) == n and pg.evaluate("__bench.current.measures[3].value") == 3.5 and pg.evaluate("document.querySelectorAll('#j-bench .fields input')[3].value") == "3.5")
        v = pg.evaluate("__bench.current.v")
        pg.evaluate("document.querySelectorAll('#j-bench .fields input')[0].focus()"); pg.keyboard.press("Control+A"); pg.keyboard.type("120"); pg.keyboard.press("Tab")
        check("so is a number in a field", until(lambda: "120 ×" in pg.inner_text("#j-bench .caption") or pg.wait_for_timeout(100)) and pg.evaluate("document.querySelector('#j-bench .caption').textContent").startswith("120 × 60"), pg.evaluate("document.querySelector('#j-bench .caption').textContent"))
        said(); pg.evaluate("document.querySelectorAll('#j-bench .fields input')[3].focus()"); pg.keyboard.press("Control+A"); pg.keyboard.type("45"); pg.keyboard.press("Tab")
        check("a size that can't be is put back, without a brain", until(lambda: any("put it back" in s for s in said()) or pg.wait_for_timeout(100)) and until(lambda: pg.evaluate("__bench.current.measures[3].value") == 3.5 or pg.wait_for_timeout(100)) and len(ASKED) == n, pg.evaluate("__bench.current.measures"))
        for f, head in (("3mf", b"PK"), ("stl", b""), ("step", b"ISO-10303"), ("glb", b"glTF")):
            with pg.expect_download() as got:
                hearing(f"save it as {f}" if f != "3mf" else "save it for printing")
            data = open(got.value.path(), "rb").read()
            check(f"saved as {f}", got.value.suggested_filename == f"Box with a Lid.{f}" and data.startswith(head) and len(data) > 5000, (got.value.suggested_filename, data[:20], len(data)))
        # 2.5.1: in a window of its own (that is what an app opens) the file has an ordinary address
        part = pg.evaluate("__bench.current.id")
        web = ThreadingHTTPServer(("127.0.0.1", 0), Web); threading.Thread(target=web.serve_forever, daemon=True).start()
        there = f"http://127.0.0.1:{web.server_port}"
        own = b.new_page(accept_downloads=True); own.goto(f"{there}/bench-open.html?id={part}")
        own.wait_for_function("window.__bench && __bench.current && __bench.current.pieces.length > 0", timeout=60000)
        with own.expect_download() as got:
            own.select_option("#j-bench nav select", "3mf")
        data = open(got.value.path(), "rb").read()
        check("in a window of its own a file is saved from an ordinary address", got.value.url == f"{there}/bench/file/{part}.3mf" and got.value.suggested_filename == "Box with a Lid.3mf" and data[:2] == b"PK" and len(data) > 5000, (got.value.url, got.value.suggested_filename))
        own.close(); web.shutdown()
        ANSWERS[:] = ["#code\n" + BOX.replace("fit = 0.3 ", "fit = -0.4 ") + "\n#end\n", "#code\n" + BOX + "\n#end\n"]
        v = pg.evaluate("__bench.current.v"); said()
        hearing("make the lid tighter"); until(lambda: not ANSWERS or pg.wait_for_timeout(100)); ready(v + 1)
        check("pieces that share space go back to the brain", "share space" in ASKED[-1]["text"] and re.search(r"body and lid share \d+(\.\d)? mm³ at x -", ASKED[-1]["text"]) and "the pieces lie at: body x -40 to 40" in ASKED[-1]["text"] and pg.evaluate("document.querySelector('#j-bench .hint').hidden") and pg.evaluate("__bench.current.code") == BOX, ASKED[-1]["text"][:300])
        ANSWERS[:] = ["#pass"]
        hearing("what's on my calendar today")
        check("what isn't about it goes back to the desk", pg.evaluate("S.asks") == ["what's on my calendar today"] and ask("simulate a pendulum") == "lab:new")
        CFG["vision"] = {"brains": ["x"]}; looks = bench.Part.may_look; bench.Part.may_look = lambda self: True
        better = answer("stand").replace("wide = 70 ", "wide = 88 ")
        ANSWERS[:] = [answer("stand"), "#say Wider now.\n" + better[better.index("#code"):]]
        hearing("design me a phone stand"); until(lambda: "88 ×" in pg.inner_text("#j-bench .caption") or "× 88" in pg.inner_text("#j-bench .caption") or pg.wait_for_timeout(100), 25)
        seen = ASKED[-1]["text"]
        check("the brain sees two pictures of its part and makes it better once", "88" in pg.inner_text("#j-bench .caption") and [c["type"] for c in seen] == ["image", "image", "text"] and "IT WAS ASKED FOR WITH: design me a phone stand" in seen[2]["text"] and not ANSWERS, pg.inner_text("#j-bench"))
        for i in (0, 1):
            open(os.path.join(WORK, f"look{i}.jpg"), "wb").write(__import__("base64").b64decode(seen[i]["source"]["data"]))
        n = len(ASKED)
        ANSWERS[:] = [answer("clip"), "#say x\n#code\n" + READ["clip"]["code"].replace("clip = ", "clip = nonsense(2) | ") + "\n#end\n"] + ["#code\nunits(\"mm\")\nclip = nonsense(3) | move(1, 1, 1)\n#end\n"] * 4
        hearing("make me a cable clip"); until(lambda: not ANSWERS or pg.wait_for_timeout(100), 25); pg.wait_for_timeout(1500)
        check("when the second one is worse, the first one stays", pg.evaluate("__bench.current.code") == READ["clip"]["code"] and pg.evaluate("__bench.current.mode") == "live", (ANSWERS, pg.evaluate("__bench.current.code")))
        ANSWERS[:] = ["#title Two\n#say Two.\n#code\nunits(\"mm\")\nthing = box(10, 10, 10, z0=0) | add(box(5, 5, 5, at=(40, 0, 3)))\n#end", "#title Two\n#code\nunits(\"mm\")\nthing = box(10, 10, 10, z0=0) | add(box(5, 5, 5, at=(7, 0, 3)))\n#end", "#pass"]
        hearing("design me a small spacer"); until(lambda: not ANSWERS or pg.wait_for_timeout(100), 25); ready()
        check("loose bits go back to the brain", any("loose bits" in str(a["text"]) and "overlaps the rest" in str(a["text"]) for a in ASKED[n:]) and "at=(7" in pg.evaluate("__bench.current.code"), pg.evaluate("__bench.current.code"))
        bench.Part.may_look = lambda self: False
        ANSWERS[:] = [answer("hinge")]
        said(); hearing("design me a hinge with a pin"); until(lambda: pg.evaluate("document.querySelector('#j-bench h1').textContent") == "Hinge with a Pin" or pg.wait_for_timeout(100)); ready()
        check("the next one takes its place", pg.evaluate("document.querySelectorAll('#j-bench').length") == 1 and len(pg.evaluate("__bench.current.pieces")) == 3)
        pg.evaluate("__bench.pull(true)"); pg.wait_for_timeout(1800); pg.screenshot(path=os.path.join(WORK, "hinge.png"))
        r = pg.evaluate("""__bench.engine({ cmd: 'make', code: 'units("mm")\\n_core = box(5, 5, 5) | mat("c", color=(1, 0, 0))\\ntray = box(20, 20, 5) | add(_core)\\n_lid = box(20, 20, 2, z0=9)\\n  | mat("lid", color=(1, 0, 0))' }).then((r) => [r.ok, r.pieces?.map((p) => p.name), r.error])""")
        check("a finished piece with a helper's name is a piece", r[0] and sorted(r[1]) == ["lid", "tray"], r)
        CFG["brains"]["x"]["extra_body"] = {"reasoning_effort": "none"}; bench.Part.may_look = looks
        thinks = "/Thinking it over/.test(document.querySelector('#j-bench').textContent)"
        broken_ = answer("clip").replace("clip = box", "clip = nonsense(1) | box")
        GO[0], DEEP[:], ANSWERS[:] = False, [answer("clip")], [broken_, broken_]
        said(); hearing("make me a cable clip"); pg.wait_for_function(thinks, timeout=12000)
        nothing = pg.evaluate("__bench.current.pieces.length")
        GO[0] = True
        until(lambda: "16 × 71" in pg.inner_text("#j-bench .caption") or pg.wait_for_timeout(100), 20)
        check("one that can't be made gets a quick repair, then it is thought through", nothing == 0 and "16 × 71" in pg.inner_text("#j-bench .caption") and READ["clip"]["say"] in said(), pg.inner_text("#j-bench"))
        GO[0], DEEP[:], ANSWERS[:] = False, [answer("hinge")], [answer("box"), "#wrong It should be a hinge.", "#pass"]
        hearing("make me a box with a lid"); pg.wait_for_function("__bench.current.pieces.length === 2 && " + thinks, timeout=12000)
        check("while it thinks, the quick one stays on the table and there is no second button", pg.evaluate("__bench.current.harder.hidden && document.querySelector('#j-bench .work').hidden"))
        GO[0] = True
        until(lambda: pg.evaluate("__bench.current.pieces.length") == 3 or pg.wait_for_timeout(100), 20)
        check("then the better one takes its place", pg.evaluate("__bench.current.pieces.length") == 3)
        pg.wait_for_function("!__bench.current.harder.hidden", timeout=9000); pg.wait_for_timeout(300)
        GO[0], DEEP[:], ANSWERS[:] = True, [answer("clip")], []
        check("it can be asked for in words", hearing("think harder") == "bench:harder" and until(lambda: "16 × 71" in pg.inner_text("#j-bench .caption") or pg.wait_for_timeout(100), 20))
        CFG["brains"]["x"].pop("extra_body")
        r = pg.evaluate("""__bench.engine({ cmd: 'make', code: 'units("mm")\\nc = cyl(9, 12, z0=0)\\n  | bevel(vertical, 2, segs=3)\\n  | bevel(top_rim, 1, segs=2) | cut(cyl(3, 20))' }).then((r) => [r.ok, r.left, r.code, r.error])""")
        check("a rounding that can't be is left out, and only that one", r[0] and r[1] == 1 and "vertical" not in r[2] and "top_rim" in r[2] and "cut(" in r[2], r)
        r = pg.evaluate("__bench.engine({ cmd: 'make', code: 'units(\"mm\")\\nx = nonsense(3)' })")
        check("a mistake names its line", not r["ok"] and "line 2" in r["error"], r)
        r = pg.evaluate("""__bench.engine({ cmd: 'make', code: 'units("mm")\\nbase = box(20, 20, 5, z0=0)\\npeg = cyl(3, 10, z0=2)\\nstand = base | add(peg)\\nring = pipe(6, 3.3, 3, z0=5.1)' }).then((r) => [r.ok, r.pieces.map((p) => p.name), r.clash, r.code])""")
        check("a shape that was only a step on the way is no piece", r[0] and r[1] == ["ring", "stand"] and not r[2] and 'del("base")' in r[3], r)
        check("Escape closes it, and the galaxy goes on", (pg.keyboard.press("Escape"), pg.wait_for_timeout(500), pg.evaluate("document.querySelectorAll('#j-bench').length === 0 && S.graph.at(-1) === 'go' && !document.body.classList.contains('lab-open')"))[2])
        pg.evaluate("__bench.open('%s')" % made["part"]); ready()
        check("one that the brain started is opened by its number", pg.evaluate("document.querySelector('#j-bench h1').textContent") == "Wall Hook")
        hearing("show me my saved parts"); pg.wait_for_selector("#wk-shelf .wk-kept")
        check("with small pictures", sum(x["shot"] for x in get("shelf").data["parts"]) >= 3, get("shelf").data)
        check("the shelf shows them and names the engine", len(pg.query_selector_all("#wk-shelf .wk-kept")) == 8 and "Sculta" in pg.inner_text("#wk-shelf .engine"), pg.inner_text("#wk-shelf"))
        check("no mistakes on the page", not wrong, wrong)
        pg.set_viewport_size({"width": 390, "height": 800}); pg.evaluate("document.querySelector('#wk-shelf').remove()"); pg.wait_for_timeout(1500); pg.screenshot(path=os.path.join(WORK, "phone.png"))
        b.close()
else:
    check("Playwright, the 3D kit or Sculta isn't here: the stage is not tried", True)

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed   (work copy: {WORK})")
sys.exit(0 if all(RESULTS) else 1)
