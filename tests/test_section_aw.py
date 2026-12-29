#!/usr/bin/env python3
"""Section AW: the exam (exam_link.py, viewer/v8/exam.js): how good is a brain at each job. The model is played by this file, a good one and a poor one, and so is the browser. Nothing is sent anywhere.

    python3 tests/test_section_aw.py
"""
import json
import os
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-aw-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import bench_link as bench  # noqa: E402
import brainshelf  # noqa: E402
import exam_link as exam  # noqa: E402
import lab_link as lab  # noqa: E402
import languard  # noqa: E402
import tools  # noqa: E402
import workshop_link  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:900]})" if detail and not ok else ""))


SIM = "#title A Pendulum\n#say Here, sir.\n#steps A | B\n#code\n//# A\nconst a = 1;\nLAB.step((dt) => { a + dt; });\n//# B\n#end\n"
PART = "#title A Thing\n#say Here, sir.\n#code\nunits(mm)\nwide = 60 # Width\nthing = box(wide, 40, 5) | mat(color=\"red\")\n#end\n"
GOOD = {"kitchen": [("set_light", {"room": "Kitchen", "on": True, "brightness": 30})], "half past six": [("set_reminder", {"text": "feed the dog", "time": "18:30"})],
        "milk and eggs": [("add_to_list", {"item": "milk", "list": "shopping"}), ("add_to_list", {"item": "eggs", "list": "shopping"})], "France": "It is Paris.", "Sam": [("send_message", {"person": "Sam", "text": "I'll be ten minutes late."})],
        "bedroom": [("set_light", {"room": "bedroom", "on": False}), ("set_reminder", {"text": "wake the kids", "time": "7:00"})]}


class Model(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        good, last = d["model"] == "good", d["messages"][-1]["content"]
        words = last if isinstance(last, str) else json.dumps(last)
        if d.get("tools"):
            a = next(v for k, v in GOOD.items() if k in words) if good else "Certainly! I have done that for you."
            m = {"content": a} if isinstance(a, str) else {"content": None, "tool_calls": [{"id": str(i), "type": "function", "function": {"name": n, "arguments": json.dumps(x)}} for i, (n, x) in enumerate(a)]}
            data, kind = json.dumps({"choices": [{"message": m, "finish_reason": "stop"}]}).encode(), "application/json"
        else:
            system = d["messages"][0]["content"] if d["messages"][0]["role"] == "system" else ""
            if "simulation" in words[:80] or "simulations" in system[:120]:
                a = SIM if good else "I am sorry, I can only describe it."
            elif "code word" in words:
                a = "marmalade, lighthouse, accordion" if good else "marmalade"
            elif "number is on this picture" in words:
                a = "742" if good else "A cat."
            elif "tea" in words[:80]:
                a = "Tea is old. " * 60
            elif "Say yes" in words:
                a = "Yes."
            else:
                a = PART if good else "Sorry."
            rows = [{"choices": [{"delta": {"content": a[i:i + 200]}}]} for i in range(0, len(a), 200)] + [{"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 9, "completion_tokens": len(a) // 4}}]
            data, kind = ("".join(f"data: {json.dumps(r)}\n\n" for r in rows) + "data: [DONE]\n\n").encode(), "text/event-stream"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


httpd = ThreadingHTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{httpd.server_port}/v1"
tools.DATA = os.path.join(WORK, "data")
lab.problem = workshop_link.problem = lambda: None
bench.engine_here = lambda: True
CFG = {"boot_brain": "good", "brains": {"good": {"label": "The good one", "base_url": URL, "model": "good", "api_key": "none"}, "poor": {"base_url": URL, "model": "poor", "api_key": "none"},
                                        "tiny": {"base_url": URL, "model": "good", "api_key": "none", "context": 8000, "extra_body": {"x": 1}}, "cloud": {"api": "anthropic", "base_url": "https://api.anthropic.com", "model": "claude-x", "api_key": "k"}},
       "network": {"models_lan_only": False}}
lab.CTX["cfg"] = lab.stage_brain.CTX["cfg"] = CFG
languard.ALLOW_CLOUD_MODELS = True
exam.boot(CFG)


class Browser:
    def __init__(self, method, path, body=None):
        self.code, self.data = 200, None
        self.taken = exam.handle(self, method, "/exam/" + path, body)

    def _json(self, d, code=200):
        self.data, self.code = d, code


get, post = (lambda p: Browser("GET", p).data), (lambda p, **b: Browser("POST", p, b).data)
cube = lambda x, y, z, v, at=0: {"min": [at, 0, 0], "max": [at + x, y, z], "volume": v}       # noqa: E731
RIGHT = [[cube(60, 40, 5, 11700)], [cube(80, 50, 28, 30000), {"min": [0, 0, 26], "max": [80, 50, 30], "volume": 9000}], [cube(40, 30, 4, 4000), cube(40, 30, 4, 4000, 1), cube(4, 30, 4, 300)]]


def sit(answers):
    """Plays the browser until the exam is over. answers(kind, how many times so far) -> what it saw"""
    seen, count, end = set(), {"lab": 0, "bench": 0}, time.time() + 90
    while time.time() < end:
        d = get("state")
        if d["done"]:
            return d
        s = d["show"]
        if s and (s["id"], s["v"], s.get("go")) not in seen:
            seen.add((s["id"], s["v"], s.get("go")))
            n = count[s["kind"]]
            count[s["kind"]] += 1
            post("ran", id=s["id"], v=s["v"], go=s.get("go", 1), **answers(s["kind"], n))
        time.sleep(.01)
    return get("state")


check("fast, slow, too slow", [exam.speed_grade(*x) for x in ((.5, 40), (4, 9), (1, 3), (9, 50))] == ["good", "limits", "no", "no"])
exam.speed_grade = lambda first, rate: "good"          # this file is as fast as the computer that runs it
FINE = {"ok": True, "drawn": True, "moves": True, "controls": True}
# ================================================================ a good one
k = get("grades")
check("nothing is known at first, and the usual one is named", k["now"] == "good" and [b["name"] for b in k["brains"]] == ["good", "poor", "tiny", "cloud"] and not any(b["grades"] for b in k["brains"]), k)
check("one in the cloud is only checked when that is said", "costs money" in post("start", brain="cloud")["error"] and exam.NOW["exam"] is None, post("start", brain="cloud"))
check("one that isn't there", "can't check" in post("start", brain="nobody")["error"])
s = post("start", brain="good")
check("it begins, and a second one has to wait", s["brain"] == "good" and "already" in post("start", brain="poor")["error"], s)
check("an answer to nothing is not taken", post("ran", id="x" * 12, v=1, ok=True)["ok"] is False)
d = sit(lambda kind, n: FINE if kind == "lab" else {"ok": True, "pieces": RIGHT[n]})
j = d["grades"]["jobs"]
check("it says which test it is at, and nothing when it is over", d["at"] == "" and d["wanted"][0] == "speed")
check("a good model is good at everything", d["done"] and not d["error"] and {v["grade"] for v in j.values()} == {"good"} and set(j) == {"speed", "talk", "memory", "pictures", "lab", "bench"}, d)
check("all six requests, all three words, the number", (j["talk"]["did"], j["memory"]["did"], j["pictures"]["did"]) == (6, 3, 1), j)
check("the parts were measured", "60 x 40 x 5 mm with four holes: right at once" in j["bench"]["detail"], j["bench"])
check("nothing of it is on a shelf", not lab.shelf() and not lab.shelf(bench.Part) and not any(x.status == "writing" for x in lab.Sim.OPEN.values()))
check("it is known from now on, also after a restart", get("grades")["brains"][0]["grades"]["jobs"]["lab"]["grade"] == "good" and (brainshelf.GRADES.clear(), exam.boot(CFG), brainshelf.grade(CFG["brains"]["good"], "lab")["grade"])[2] == "good")
# ================================================================ a poor one
post("start", brain="poor")
d = sit(lambda kind, n: {"ok": False, "error": "no"})
j = d["grades"]["jobs"]
check("a poor model may talk quickly and is told apart", j["speed"]["grade"] == "good" and all(j[k]["grade"] == "no" for k in ("talk", "memory", "pictures", "lab", "bench")), j)
check("it says why something didn't come off", "(" in j["lab"]["detail"] and "didn't manage" in j["lab"]["detail"], j["lab"])
check("a model that never uses a tool: the server is named as a reason", "tool calls switched off" in j["talk"]["detail"], j["talk"])
sim = lab.Sim(q="x")
sim.brain, sim.status = "poor", "writing"
check("who asks it for a simulation hears that beforehand", "did badly at simulations" in sim.news()["expect"], sim.news())
sim.brain = "good"
check("and nothing with a good one", sim.news()["expect"] == "")
check("the list of brains in the Lab says it too", {w["name"]: w["grade"] for w in lab.writers()["brains"]} == {"good": "good", "poor": "no", "tiny": "", "cloud": ""}, lab.writers())
# ================================================================ in between
BAD = {"ok": False, "error": "x is not defined", "line": 2}
seen = iter([BAD, FINE, FINE, FINE])
post("start", brain="good", jobs=["lab"])
d = sit(lambda kind, n: next(seen))
check("what fails once and then runs is not held against the brain", d["grades"]["jobs"]["lab"]["did"] == 3 and "repair" not in d["grades"]["jobs"]["lab"]["detail"], d["grades"]["jobs"]["lab"])
seen = iter([*[{**FINE, "moves": False, "drawn": False}] * 2, FINE, FINE, FINE])
post("start", brain="good", jobs=["lab"])
d = sit(lambda kind, n: next(seen))
check("an empty picture is told once and may be put right, as on the desk", d["grades"]["jobs"]["lab"]["did"] == 2.8 and "after 1 repair" in d["grades"]["jobs"]["lab"]["detail"], d["grades"]["jobs"]["lab"])
seen = iter([BAD, BAD, FINE, {**FINE, "controls": False}, *[{**FINE, "moves": False, "drawn": False}] * 4])
post("start", brain="good")
d = sit(lambda kind, n: next(seen) if kind == "lab" else {"ok": True, "pieces": RIGHT[0]})
j = d["grades"]["jobs"]
check("a repair, no controls and an empty picture: not good", j["lab"]["grade"] == "no" and j["lab"]["did"] == 1.3 and "after 1 repair" in j["lab"]["detail"] and "no controls" in j["lab"]["detail"] and "nothing to be seen" in j["lab"]["detail"], j["lab"])
f = [x for x in exam.failed_lately("good") if x["job"] == "lab"]
check("a failed attempt is kept with its code, version and error, from before the repair", len(f) >= 1 and (f[-1]["version"], f[-1]["repair"], f[-1]["error"], f[-1]["line"]) == (2, 0, "x is not defined", 2) and "LAB.step" in f[-1]["code"] and "pendulum" in f[-1]["task"], f[-1:])
f = exam.failed_lately("poor")
check("so is an answer that was no simulation at all", any(x["job"] == "lab" and x["error"].startswith("error:") and "only describe it" in x["answer"] for x in f), [(x["job"], x["error"]) for x in f])
check("a part that can be made but has the wrong shape doesn't count", j["bench"]["did"] == 1 and "not what was asked for (1 piece, 60 x 40 x 5 mm, 98% of that filled; wanted: a hollow box" in j["bench"]["detail"], j["bench"])
check("and it is kept with its script", any(x["job"] == "bench" and "wanted: a hollow box" in x["error"] and "units(mm)" in x["code"] for x in exam.failed_lately("good")))
check("a plate without its holes is noticed", exam._plate([cube(60, 40, 5, 12000)]) is False and exam._plate([cube(5, 60, 40, 11749)]) is True)
check("a solid block is no box", exam._box([cube(80, 50, 30, 120000), cube(80, 50, 30, 100)]) is False)
post("start", brain="tiny")
d = sit(lambda kind, n: FINE)
j = d["grades"]["jobs"]
check("one that holds too little isn't asked for simulations", j["lab"]["grade"] == j["bench"]["grade"] == "no" and "24,000" in j["lab"]["detail"] and j["memory"]["grade"] == "limits", j)
post("start", brain="good")
end = time.time() + 20
while not get("state")["show"] and time.time() < end:
    time.sleep(.01)
post("stop")
end = time.time() + 30
while not get("state")["done"] and time.time() < end:
    time.sleep(.01)
check("it can be stopped, and half a result is not kept", get("state")["error"] == "Stopped, sir." and brainshelf.grade(CFG["brains"]["good"], "lab")["did"] == 1.3)
off = tools.switched_off
tools.switched_off = lambda *a, **k: "That is switched off for you."
check("not for a child who may not use the makers", post("start", brain="good")["error"] == "That is switched off for you.")
tools.switched_off = off
# ================================================================ whose result it is
old = dict(CFG["brains"]["good"], grades=get("grades")["brains"][0]["grades"])
new = brainshelf.clean_brain({**{k: v for k, v in old.items() if k != "grades"}, "label": "Another name"}, old)
check("another label keeps the result, another model doesn't", new["grades"] == old["grades"] and "grades" not in brainshelf.clean_brain({**new, "model": "other"}, old))
check("it goes along to each person", brainshelf.check_payload({"brains": {"good": new}, "default": "good"})[0]["good"]["grades"]["jobs"]["lab"]["did"] == 1.3)
g = brainshelf.clean_grades({**old["grades"], "jobs": {**old["grades"]["jobs"], "evil<": {"grade": "good"}, "fun": {"grade": "best"}}, "more": "x"})
check("only known words are kept", set(g) == {"at", "model", "mark", "whole", "jobs"} and "fun" not in g["jobs"] and not any(re.search("<", k) for k in g["jobs"]), g)
try:
    brainshelf.clean_grades({"mark": "x", "jobs": {}})
    bad = False
except brainshelf.ShelfError:
    bad = True
check("and nothing else is taken for one", bad)
# ================================================================ only some things
post("start", brain="good", jobs=["talk"])
d = sit(lambda kind, n: FINE)
j = d["grades"]["jobs"]
check("only what is ticked is asked, and the rest stays as it was", d["wanted"] == ["talk"] and j["lab"]["did"] == 1.3 and j["talk"]["did"] == 6 and brainshelf.grade(CFG["brains"]["good"], "lab")["did"] == 1.3, d)
check("nothing ticked: nothing to do", "Tick at least" in post("start", brain="good", jobs=[])["error"] and "Tick at least" in post("start", brain="good", jobs=["x"])["error"])
# ================================================================ who gets which job
B = CFG["brains"]
B["good"]["grades"] = {**get("grades")["brains"][0]["grades"], "at": 9e9, "jobs": {**j, "lab": {"grade": "good", "did": 3, "secs": 20}}}
check("the best one is found, and never a paid one", brainshelf.best(B, "lab") == "good" and brainshelf.best({"cloud": {**B["cloud"], "grades": {"mark": brainshelf.mark(B["cloud"]), "jobs": {"lab": {"grade": "good"}}}}, "poor": B["poor"]}, "lab") is None)
check("one that did badly isn't taken", lab.pick("poor") is False and lab.picked() == "" and "not recommended" in brainshelf.refused(B["poor"], "lab"))
check("unless one insists", lab.pick("poor", force=True) and lab.writer()[0] == "poor" and lab.pick(""))
CFG["workshop"] = {"lab_brain": "poor"}
check("config.json is not asked back", lab.writer()[0] == "poor" and lab.writer(bench.Part) == (None, None))
CFG["brain_jobs"] = {"lab": "good"}
check("the household's choice from the Settings page, and one's own before it", lab.writer()[0] == "good" and lab.pick("tiny", force=True) is False and lab.writers()["usual"] == "The good one" and lab.writers()["now"] == "")
p = brainshelf.member_payload(B, None, "adult", "good", {"lab": "poor", "fun": "good"})
check("it goes along to an adult, and a child stays on the default", p["jobs"] == {"lab": "poor"} and brainshelf.member_payload(B, None, "child", "good", {"lab": "poor"})["jobs"] == {})
import family_link  # noqa: E402
c = {"brains": {}, "boot_brain": "x", "vision": {"brains": ["good"]}}
family_link.apply_brains(c, {k: B[k] for k in ("good", "poor")}, "good", {"pictures": "poor", "lab": "good"})
seen1 = list(c["vision"]["brains"])
family_link.apply_brains(c, {k: B[k] for k in ("good", "poor")}, "good", {})
check("the brain for pictures comes first, and goes again", seen1 == ["poor", "good"] and c["vision"]["brains"] == ["good"] and c["brain_jobs"] == {}, (seen1, c["vision"]))
# ================================================================ the picture and video programs
PNG, MP4 = b"\x89PNG" + b"0" * 60, b"\0\0\0\x18ftypmp42" + b"0" * 60
MADE = []
exam.film_makers.make = lambda which, film, m, *more: MADE.append((which, film.level, film.still, more)) or (PNG if which == "picture" else MP4)
check("without the Camera they aren't on the list", all(b["name"] != "@film" for b in get("grades")["brains"]) and "can't check" in post("start", brain="@film")["error"])
CFG["film"] = {"picture": {"kind": "invoke", "url": "http://127.0.0.1:1"}, "video": {"kind": "comfyui", "url": "http://127.0.0.1:2"}}
CFG["vision"] = {"brains": ["good"]}
exam.FilmExam.looks = (lambda real: lambda self, *a: SEEN.pop(0) if SEEN else real(self, *a))(exam.FilmExam.looks)
SEEN = [3, 3]
post("start", brain="@film")
end = time.time() + 30
while time.time() < end:
    d = get("state")
    if d["done"]:
        break
    if d["show"]:
        post("ran", id=d["show"]["id"], v=1, ok=True, seconds=exam.film_link.LEVELS["quick"]["seconds"], moves=True)
    time.sleep(.01)
j = (d["grades"] or {}).get("jobs", {})
check("two pictures and a film: good", j.get("still", {}).get("grade") == j.get("film", {}).get("grade") == "good" and [x[0] for x in MADE] == ["picture", "picture", "video"] and MADE[2][1] == "quick" and MADE[2][3] == (PNG,), d)
check("they are on the list with jobs of their own, and the result is known", (lambda b: [x["id"] for x in b["jobs"]] == ["still", "film"] and b["grades"]["jobs"]["film"]["grade"] == "good")(get("grades")["brains"][-1]))
SEEN = [1, 1]
post("start", brain="@film", jobs=["still"])
while not get("state")["done"]:
    time.sleep(.01)
j = get("state")["grades"]["jobs"]
check("pictures that show something else are not good, and the film's result stays", j["still"]["grade"] == "no" and "1 of 3 things as asked" in j["still"]["detail"].lower() and j["film"]["grade"] == "good", j)


def broken(*a):
    raise exam.film_makers.Trouble("The picture program doesn't answer, sir.")


exam.film_makers.make = broken
post("start", brain="@film")
while not get("state")["done"]:
    time.sleep(.01)
j = get("state")["grades"]["jobs"]
check("a machine that is off is said to be off", "doesn't answer" in j["still"]["detail"] and j["film"]["grade"] == "no" and not exam.film_link.ONE_AT_A_TIME.locked(), j)
# ================================================================ the real page in a real browser
def in_a_browser():
    try:
        from playwright.sync_api import sync_playwright
    except Exception:  # noqa: BLE001
        return print("PASS skipped (Playwright not installed here)")
    if not os.path.isfile(workshop_link.STAGE_BUNDLE):
        return print("PASS skipped (the 3D kit is not here)")
    exe = next((e for e in (os.environ.get("CHROMIUM"), "/opt/pw-browsers/chromium", "/usr/bin/chromium") if e and os.path.isfile(e)), None)
    CFG["brains"]["good"].pop("grades", None)
    texts = []
    real = lab.stage_brain.ask

    def wrote(build, system, messages, most, *a, on_text=None, **k):
        on_text(texts[0] if len(texts) == 1 else texts.pop(0))
        return {"text": "", "stop": "end_turn", "error": None, "usage": {}}
    lab.stage_brain.ask = wrote
    sim = lambda code: f"#title T\n#say S\n#steps A\n#code\n//# A\n{code}\n#end\n"                      # noqa: E731
    THROWS, LOOPS = sim("const a = 1;\nnothingLikeThis.go(a);\nLAB.step(() => { a; });"), sim("const { scene } = LAB.scene({});\nlet n = 0;\nwhile (n < 2) { n = 0; }\nscene.add(n);")
    FINE_ = sim("const { scene } = LAB.scene({ camera: [0, 0, 6] });\nLAB.slider('s', { label: 'Speed', min: 0, max: 5, value: 2 });\nconst b = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), new THREE.MeshBasicMaterial({ color: '#ffffff' }));\nscene.add(b);\nLAB.frame((t) => { b.position.x = Math.sin(t * 2) * 2; });")
    page = """<!doctype html><meta charset="utf-8"><body style="margin:0;background:#000"><script>
window.__os = { Graph: { pauseAnimation() {}, resumeAnimation() {} } }; window.S = []; window.__jarvis = { say: async (t) => { S.push(t); }, status() {}, ask() {} };</script><script type="importmap">{"imports":{"three":"/three.js","three/addons/controls/OrbitControls.js":"/orbit.js"}}</script><script type="module" src="/v8/exam.js"></script>"""

    class Page:
        def __init__(self, r):
            self.r, self.head, self.code, self.body = r, {}, 200, b""

        def _json(self, d, code=200):
            self.r.fulfill(status=code, content_type="application/json", body=json.dumps(d))

        def send_response(self, code):
            self.code = code

        def send_header(self, k, v):
            self.head[k] = str(v)

        def end_headers(self):
            pass

        @property
        def wfile(self):
            me = self

            class W:
                @staticmethod
                def write(b):
                    me.r.fulfill(status=me.code, headers={k: v for k, v in me.head.items() if k.lower() != "content-length"}, body=b)
            return W

    def route(r):
        path = r.request.url.split("hub.test", 1)[1]
        body = json.loads(r.request.post_data or "{}") if r.request.method == "POST" else None
        if path == "/":
            return r.fulfill(content_type="text/html", body=page)
        if path in ("/three.js", "/orbit.js"):
            return r.fulfill(content_type="text/javascript", body="export const OrbitControls = class {}; export default {};")
        if path.startswith("/v8/"):
            return r.fulfill(content_type="text/javascript", body=open(os.path.join(SRC, "viewer", path.split("?")[0][1:]), encoding="utf-8").read())
        me = Page(r)
        if exam.handle(me, r.request.method, path, body) or lab.handle(me, r.request.method, path, body):
            return None
        return r.fulfill(status=404, content_type="application/json", body='{"error":"no"}')

    def one(pg, *answers, secs=100, meanwhile=None):
        texts[:] = answers
        for n in os.listdir(exam.failures()):
            os.remove(os.path.join(exam.failures(), n))
        pg.goto("http://hub.test/")
        pg.wait_for_function("window.__exam")
        pg.evaluate("__exam.open('good')")
        pg.wait_for_selector("#j-exam li input")
        pg.evaluate("[...document.querySelectorAll('#j-exam li input')].forEach((x, i) => { if (i !== 4) x.click(); })")
        pg.click("#j-exam .go")
        end = time.time() + secs
        while time.time() < end and not (exam.NOW["exam"].done and exam.NOW["exam"].began > end - secs - 30):
            if meanwhile:
                meanwhile(pg)
            pg.wait_for_timeout(100)
        return exam.NOW["exam"], list(reversed(exam.failed_lately("good")))

    exam.LAB[:] = exam.LAB[:1]
    with sync_playwright() as p:
        flags = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--site-per-process"]
        try:
            b = p.chromium.launch(args=flags, executable_path=exe) if exe else p.chromium.launch(args=flags)
        except Exception as e:  # noqa: BLE001
            return print(f"PASS skipped (no browser here: {str(e)[:60]})")
        pg = b.new_page(viewport={"width": 1000, "height": 700})
        pg.route("**/*", route)
        e, f = one(pg, THROWS, FINE_)
        check("browser: code that throws is kept with its error, line and version, then repaired", [(x["version"], x["repair"], x["line"]) for x in f] == [(2, 0, 3)] and "nothingLikeThis" in f[0]["error"] + f[0]["code"] and e.jobs["lab"]["did"] == .8, (f, e.jobs))
        e, f = one(pg, LOOPS, FINE_)
        check("browser: an endless loop is kept too", len(f) == 1 and (f[0]["version"], f[0]["repair"]) == (2, 0) and "within 20 seconds" in f[0]["error"] and "while (n < 2)" in f[0]["code"] and e.jobs["lab"]["did"] == .8, ([(x["version"], x["error"]) for x in f], e.jobs, e.error))
        pg.goto("http://hub.test/")
        pg.wait_for_function("window.__exam")
        ticks = pg.evaluate("""async () => { const { drawing } = await import('/v8/lab.js'); const d = drawing(); await new Promise((r) => setTimeout(r, 500)); const awake = d(); const t = Date.now(); while (Date.now() - t < 300); return [awake, d()]; }""")
        check("browser: a second in which nothing was drawn doesn't count against a simulation", ticks == [True, False], ticks)
        b.close()
    lab.stage_brain.ask = real
    return None


in_a_browser()
httpd.shutdown()
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
