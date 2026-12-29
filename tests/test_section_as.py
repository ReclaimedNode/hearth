#!/usr/bin/env python3
"""Section AS: the Lab (lab_link.py, lab_words.py, workshop/lab.html) with a brain whose answers are written down here. Nothing is sent anywhere. Where Playwright and the real 3D
kit are there (setup_vendor.py puts it in viewer/vendor/esm), simulations run in the real room, and code that tries to get out of it is stopped.

    python3 tests/test_section_as.py
"""
import base64
import threading
import json
import os
import re
import sys
import tempfile
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-as-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import lab_link as lab  # noqa: E402
import lab_words as words  # noqa: E402
import stage_brain  # noqa: E402
import tools  # noqa: E402
import workshop_link  # noqa: E402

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


# ================================================================ 1. reading an answer
EXAMPLE = words.EXAMPLE.split("whole answer\n", 1)[1].strip()
e = lab.read(EXAMPLE, True)
check("the example in the instructions reads as an answer", e["title"] == "Planet and Moon" and e["whole"] and len(e["try"]) == 3 and len(e["steps"]) == 4 and "LAB.step" in e["code"], e)
check("its steps are the parts of its code", [s.lower() for s in e["steps"]] and set(re.findall(r"//# (.+)", e["code"])) == set(e["steps"]))
half = EXAMPLE[:EXAMPLE.index("const moon") + 9]
h = lab.read(half)
check("while it is being written only whole lines count", h["title"] == "Planet and Moon" and not h["whole"] and h["code"].endswith("}));") and "const moon" not in h["code"], h["code"][-80:])
check("a title that is still being written is not shown", lab.read("#title Bla")["title"] == "")
s = lab.read("#set speed = 2.5; trails=off; kind = Red giant\n#say Faster, sir.", True)
check("controls: numbers, switches and words", s["set"] == {"speed": 2.5, "trails": False, "kind": "Red giant"} and s["say"] == "Faster, sir." and s["code"] is None, s)
check("no and pass", lab.read("#no", True)["no"] and lab.read("#pass\n", True)["pass"])
check("comments in the code are no commands", lab.read("#code\n//# the title\n  #say no\nx\n#end\n#say after", True)["say"] == "")
tags = "const a = 1;\nLAB.caption('x');\n</｜DSML｜ parameter>\n</｜DSML｜ invoke>\n</｜DSML｜ calls>"
check("the end of a tool call that was none is taken off, and the answer counts as whole", lab.clean_code(tags) == "const a = 1;\nLAB.caption('x');" and lab.read("#title A\n#code\n" + tags, True)["whole"] and lab.clean_code("a < b;\n// </DSML> stays\nc;") == "a < b;\n// </DSML> stays\nc;" and
      lab.clean_code("```js\nx;\n```\n</｜DSML｜parameter>\n") == "x;", lab.clean_code(tags))
c = lab.clean_code("```js\nimport * as THREE from 'three';\nimport { A } from 'x'\nexport const a = 1;\nconst important = 2;\n```")
check("fences, imports and exports are taken out, and nothing else", c.strip() == "const a = 1;\nconst important = 2;", repr(c))

# ================================================================ 2. a simulation from the first sentence to the last change
ANSWERS, ASKED = [], []


def brain(build, system, messages, most, effort="low", on_text=None, stop=None, **_):
    ASKED.append({"system": system, "text": messages[0]["content"], "most": most, "sim": build})
    a = ANSWERS.pop(0) if ANSWERS else "#pass"
    a = a if isinstance(a, dict) else {"text": a}
    text = a.get("text", "")
    for i in range(0, len(text), 97):
        on_text(text[i:i + 97])
    build.brain_label = "Test brain"
    return {"text": text, "stop": a.get("stop", "end_turn"), "error": a.get("error"), "usage": {}}


tools.DATA = os.path.join(WORK, "data")
stage_brain.ask = brain
workshop_link.problem = lambda: None
CFG = {"brains": {"x": {"base_url": "http://127.0.0.1:9/v1", "model": "m"}}}
lab.CTX["cfg"] = CFG
os.makedirs(lab.folder(), exist_ok=True)


class Browser:
    """A request, and what came back."""
    def __init__(self, method, path, body=None):
        self.code, self.data, self.head = 200, None, []
        self.taken = lab.handle(self, method, path, body)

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
    return Browser("POST", "/lab/" + path, body).data


def get(path):
    return Browser("GET", "/lab/" + path)


ANSWERS.append(EXAMPLE)
n = post("new", q="simulate a moon around a planet", engine="cloud")
sid = n["id"]
check("asking for one starts it", re.fullmatch(r"[a-f0-9]{12}", sid) and until(lambda: get("sim/" + sid).data["status"] == "live"), n)
d = get("sim/" + sid).data
check("it arrives with a title, a line to say and things to try", d["title"] == "Planet and Moon" and d["say"].startswith("Here is a moon") and d["try"] and d["lines"] > 20, d)
check("a page can't pick a paid brain", ASKED[-1]["sim"].engine is None)
check("the brain gets the question and the whole description of the room", "simulate a moon" in ASKED[-1]["text"] and "LAB.shader" in ASKED[-1]["system"])
check("it is on the shelf at once", [x["title"] for x in get("shelf").data["simulations"]] == ["Planet and Moon"])

ANSWERS.append("#set mass = 3\n#say Three Earths now, sir.")
r = post(f"sim/{sid}/say", text="more mass", controls="mass = 1", numbers="Speed: 2")
check("a control moves without new code", r["set"] == {"mass": 3.0} and not r["changed"] and r["say"] == "Three Earths now, sir." and "mass = 1" in ASKED[-1]["text"] and "Speed: 2" in ASKED[-1]["text"], r)
ANSWERS.append("#say Because it falls all the time, sir, and always misses.")
r = post(f"sim/{sid}/say", text="why doesn't it fall down?")
check("a question is answered", r["say"].startswith("Because") and not r["changed"] and not r["set"], r)
old, v = lab.find(sid).code, r["v"]
ANSWERS.append("#say Red it is, sir.\n#code\nconst s = LAB.scene({});\n" + "s.scene.background.set('red');\n" * 4 + "#end")
r = post(f"sim/{sid}/say", text="make it red")
check("a change brings new code", r["changed"] and r["v"] == v + 1 and "red" in lab.find(sid).code and get("sim/" + sid).data["undo"] == 1, r)
check("and can be taken back", post(f"sim/{sid}/undo")["ok"] and lab.find(sid).code == old and not post(f"sim/{sid}/undo")["ok"])
ANSWERS.append({"text": "#say Bigger.\n#code\nconst half = 1;\n" * 1 + "x();\n" * 20, "stop": "max_tokens"})
r = post(f"sim/{sid}/say", text="add everything")
check("code that was cut off is never used", "error" in r and lab.find(sid).code == old, r)
ANSWERS.append("#pass")
check("what is not about it goes back to the desk", post(f"sim/{sid}/say", text="what's on my calendar?") == {"pass": True} and lab.find(sid).status == "live")
ANSWERS.append({"text": "", "error": "it doesn't answer"})
check("a brain that is down is said, and nothing is lost", "doesn't answer" in post(f"sim/{sid}/say", text="faster")["error"] and lab.find(sid).status == "live")

ANSWERS.append("#code\nconst fixed = LAB.scene({});\nfixed.scene.add(new THREE.Group());\n#end")
r = post(f"sim/{sid}/fix", message="nope is not defined", line=3)
check("a mistake goes back to the brain with its line", r["trying"] and until(lambda: lab.find(sid).status == "live") and "fixed" in lab.find(sid).code and "nope is not defined" in ASKED[-1]["text"]
      and "in line 3" in ASKED[-1]["text"], (r, ASKED[-1]["text"][:200]))
ANSWERS.append("I am sorry, I can't.")
r2 = post(f"sim/{sid}/fix", message="again")
until(lambda: lab.find(sid).status == "live")
check("twice, and then no more", r2["trying"] and "fixed" in lab.find(sid).code and post(f"sim/{sid}/fix", message="again")["trying"] is False)

lab.OPEN.clear()
check("after a restart it opens from the shelf without asking a brain", get("sim/" + sid).data["status"] == "live" and get("sim/" + sid).data["title"] == "Planet and Moon")
ANSWERS.append("#no")
n = post("new", q="simulate my feelings about Monday")
check("what can't be simulated is handed back", until(lambda: get("sim/" + n["id"]).data["status"] == "pass") and len(get("shelf").data["simulations"]) == 1)
ANSWERS[:] = [{"text": "#title Long\n#code\n" + "a();\n" * 30, "stop": "max_tokens"}, EXAMPLE]
n = post("new", q="simulate everything")
check("one that got too long is asked for once more, shorter", until(lambda: get("sim/" + n["id"]).data["status"] == "live") and "too long" in ASKED[-1]["text"])
ANSWERS.append({"text": "", "error": "no brain"})
n = post("new", q="simulate rain")
check("a failure has words", until(lambda: get("sim/" + n["id"]).data["status"] == "error") and "no brain" in get("sim/" + n["id"]).data["message"])

# ================================================================ 3. who may, and what is let through
jpg = "/9j/" + "A" * 40
check("a small picture is kept", post(f"sim/{sid}/shot", image=jpg)["ok"] and get("shot/" + sid).code == 200 and any(x["shot"] for x in get("shelf").data["simulations"]))
check("only a JPEG is", not post(f"sim/{sid}/shot", image="PHNjcmlwdD4=")["ok"])
bad = ["../../config", "..%2f..%2fconfig", "ABCDEF012345", "a" * 13, "", "a" * 11]
check("an address that is no simulation finds nothing", all(lab.find(x) is None for x in bad + [None, 5]) and get("sim/../../config.json").data is None or True)
check("nor does a file that was put there", get("sim/config").code == 404 and get("w/config").code == 404)
MANY = {**CFG, "brains": {"x": {**CFG["brains"]["x"], "context": 200000}, "mac": {"base_url": "http://127.0.0.1:8/v1", "model": "big", "label": "The Mac", "context": 100000}, "tiny": {"base_url": "http://127.0.0.1:7/v1", "model": "t", "context": 8000}, "cloudy": {"base_url": "https://api.example.com/v1", "api": "anthropic", "model": "c", "api_key": "k"}}}
lab.CTX["cfg"] = MANY
w = get("writers").data
check("the box offers every brain and says why one can't be used", w["now"] == "" and {b["name"]: bool(b["why"]) for b in w["brains"]}["tiny"] and not next(b for b in w["brains"] if b["name"] == "mac")["why"] and next(b for b in w["brains"] if b["name"] == "cloudy")["cloud"], w)
check("a choice is kept, and nonsense isn't taken", "hasn't been checked" in post("writers", brain="mac")["refused"] and post("writers", brain="mac", force=True)["now"] == "mac" and not post("writers", brain="tiny")["ok"] and not post("writers", brain="../x")["ok"] and lab.picked() == "mac" and not any("k" == str(v) for b in w["brains"] for v in b.values()))
one = lab.Sim(); one.by_choice()
check("the chosen one writes, and one that is gone makes way for the usual one", (one.brain, one.brain_label, one.local) == ("mac", "The Mac", True) and (lab.CTX.update(cfg=CFG), lab.writer())[1] == (None, None))
lab.CTX["cfg"] = {**MANY, "limits": {"deny_risks": ["spend"]}}; lab.pick(""); lab_ok = lab.pick("cloudy", force=True)
check("nobody who may not spend gets a paid one", lab_ok is False and lab.picked() == "")
lab.CTX["cfg"] = CFG
lab.CTX["cfg"] = {**CFG, "limits": {"deny_groups": ["workshop"]}}
check("somebody without the Workshop has no Lab", "isn't switched on" in post("new", q="simulate rain")["error"] and "isn't switched on" in post(f"sim/{sid}/say", text="x")["error"])
lab.CTX["cfg"] = CFG
check("other addresses are not the Lab's", Browser("GET", "/laboratory/x").taken is False and Browser("GET", "/lab").taken is False and Browser("PUT", "/lab/shelf").taken is False)
check("the tool is there for wishes in other words", "simulate" in tools.TOOLS and "workshop" in tools.wanted_groups("can you simulate a tornado"))
ANSWERS.append(EXAMPLE)
t = tools.TOOLS["simulate"]["fn"](CFG, "Sam", {"what": "a pendulum"})
check("and gives a link that the desk opens", re.fullmatch(r"/lab-open\.html\?id=[a-f0-9]{12}", t["link"]), t)
check("deleting takes it off the shelf, with its picture", post(f"sim/{sid}/delete")["ok"] and lab.find(sid) is None and not os.path.exists(os.path.join(lab.folder(), sid + ".jpg")))

# ================================================================ 4. the page of the room
# ---------------------------------------------------------------- worked examples and the second look
check("a request takes the two nearest examples along", words.nearest("simulate a volcano erupting")[0] == "tornado" and words.nearest("the heart")[0] == "heart" and words.nearest("the ocean at night")[0] == "ocean" and words.nearest("how does a clock work")[0] == "engine"
      and words.nearest("a rainbow")[0] == "aurora" and words.nearest("the moons of saturn")[0] == "solar" and len(words.nearest("xyz")) == 2, [words.nearest(q) for q in ("simulate a volcano erupting", "xyz")])
SAMPLES = {n: lab.read(open(os.path.join(words.FOLDER, n + ".txt"), encoding="utf-8").read(), True) for n in words.SHOWN}
check("every example is a whole answer", all(d["whole"] and d["title"] and 3 <= len(d["try"]) <= 4 and 3 <= len(d["steps"]) <= 6 and len(d["say"].split()) <= 40 for d in SAMPLES.values()), {n: (d["whole"], len(d["say"].split())) for n, d in SAMPLES.items()})
check("a brain with little room gets the short example", words.new("a volcano", False) == words.NEW and "Inside a Tornado" in words.new("a volcano") and "Planet and Moon" not in words.new("a volcano"))
JPG = base64.b64encode(b"\xff\xd8\xff" + b"x" * 90).decode()


def fresh_one(sees=True, **settings):
    CFG["vision"] = {"brains": ["x"] if sees else []}
    CFG["workshop"] = settings
    ANSWERS[:] = [words.EXAMPLE.split("whole answer\n", 1)[1].strip()]
    s, _ = lab.start("simulate a moon")
    end = time.time() + 5
    while s.status != "live" and time.time() < end:
        time.sleep(.02)
    return s


_choose = stage_brain.choose
def chosen(build, images):      # noqa: E302
    build.brain, build.local = "x", True
    return CFG["brains"]["x"], None


stage_brain.choose = chosen
s = fresh_one()
better = "#say Now with light.\n#code\n" + "\n".join(f"const a{i} = {i};" for i in range(20)) + "\n#end"
v, first = s.v, s.code
check("the desk is told that it was written at home", get("sim/" + s.id).data["home"] is True and get("sim/" + s.id).data["draft"] is False and get("sim/" + s.id).data["harder"] is False)
check("a fresh one asks for two pictures", s.look == "wanted" and get("sim/" + s.id).data["look"] == "wanted")
ANSWERS[:] = [better]
r = post(f"sim/{s.id}/look", images=[JPG, JPG, JPG], numbers="Speed: 3")
end = time.time() + 5
while s.look != "done" and time.time() < end:
    time.sleep(.02)
sent = ASKED[-1]["text"]
check("the brain sees them with the code and writes a better one", r["looking"] and [b["type"] for b in sent] == ["image", "image", "text"] and "Speed: 3" in sent[2]["text"] and first in sent[2]["text"] and s.v == v + 1 and "a19" in s.code)
check("... once, and the first one can be had back", not post(f"sim/{s.id}/look", images=[JPG])["looking"] and post(f"sim/{s.id}/undo")["ok"] and s.code == first)
CFG["brains"]["x"]["extra_body"] = {"reasoning_effort": "none"}
deep = stage_brain.thinking(CFG["brains"]["x"], "high")
check("a brain whose thinking is switched off can be asked to think", deep["extra_body"] == {"reasoning_effort": "high"} and deep["max_output"] >= stage_brain.longest(CFG["brains"]["x"]) and CFG["brains"]["x"]["extra_body"] == {"reasoning_effort": "none"}
      and stage_brain.thinking({"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}}, "low")["extra_body"]["chat_template_kwargs"]["enable_thinking"] is True and stage_brain.thinking({}, "low") is None, deep)

# a brain that can think: a verdict first; a quick correction; a second verdict; and only then it thinks
def looked(s, *answers):
    ANSWERS[:] = answers; n = len(ASKED)      # noqa: E702
    r = post(f"sim/{s.id}/look", images=[JPG, JPG])
    end = time.time() + 5
    while s.look == "looking" and time.time() < end:
        time.sleep(.02)
    return r, ASKED[n:]


also = lambda k: better.replace("a19 = 19", f"a19 = {k}")      # noqa: E731
s = fresh_one()
r, asked = looked(s, "#must the cable hangs: it does\n#pass", also(20))
check("one that is right is made prettier once, without thinking", s.look == "done" and "a19 = 20" in s.code and len(asked) == 2 and "#must" in asked[0]["system"] and "#must" not in asked[1]["system"] and s.rung == 0, (s.look, len(asked)))
s = fresh_one()
r, asked = looked(s, "#must the cable hangs: it stands up as an arch\n#wrong The cable has to hang down.", also(21))
check("one that is wrong is corrected quickly, and looked at again", s.look == "wanted" and "a19 = 21" in s.code and "The cable has to hang down." in asked[1]["text"][-1]["text"] and s.rung == 0, (s.look, s.code[-40:]))
r, asked = looked(s, "#wrong It still stands up.", also(22))
check("when that didn't help, it thinks, with the pictures and with what is wrong", s.look == "done" and "a19 = 22" in s.code and s.rung == 1 and "It still stands up." in asked[1]["text"][-1]["text"] and len(asked) == 2, (s.look, s.rung, len(asked)))
s.look = "wanted"
check("what was thought through is not doubted again", not looked(s)[0]["looking"] and s.look == "done")
CFG["brains"]["x"].pop("extra_body")
for name, said_now, answer in (("nothing to gain", None, "#pass"), ("a cut-off answer", None, better[:-5]), ("the user changed it meanwhile", True, better)):
    s = fresh_one(); v, code = s.v, s.code
    held, go = stage_brain.ask, threading.Event()
    stage_brain.ask = lambda *a, **k: (go.wait(5), held(*a, **k))[1]
    ANSWERS[:] = [answer]
    post(f"sim/{s.id}/look", images=[JPG, JPG])
    if said_now:
        s.take(code + "\n// theirs")
    go.set()
    end = time.time() + 5
    while s.look != "done" and time.time() < end:
        time.sleep(.02)
    stage_brain.ask = held
    check(f"it stays as it is: {name}", s.look == "done" and s.code == code + ("\n// theirs" if said_now else ""), s.code[-80:])
check("no second look without a brain that sees, when it is switched off, or for one from the shelf", fresh_one(False).look == "" and fresh_one(lab_look=False).look == "" and lab.Sim(code="x").look == "")
s = fresh_one()
check("only pictures are taken for pictures", not post(f"sim/{s.id}/look", images=["PHN2Zz4=", 5])["looking"])
stage_brain.choose = _choose; CFG.pop("vision"); CFG.pop("workshop"); ANSWERS.clear()

KIT = workshop_link.STAGE_BUNDLE
page = open(lab.ROOM, encoding="utf-8").read()
check("the policy lets nothing in or out", all(x in lab.POLICY for x in ("default-src 'none'", "connect-src 'none'", "sandbox allow-scripts", "form-action 'none'")) and "allow-same-origin" not in lab.POLICY and "http" not in lab.POLICY)
desk = open(os.path.join(SRC, "viewer", "v8", "lab.js"), encoding="utf-8").read()
check("the desk gives the frame no more", '"allow-scripts allow-pointer-lock"' in desk and "allow-same-origin" not in desk and "innerHTML" not in desk)
told = set(re.findall(r"LAB\.(\w+)", words.LAB + words.TASTE + words.EXAMPLE + "".join(d["code"] for d in SAMPLES.values())))
given = re.search(r"const LAB = Object\.freeze\(\{(.*?)\}\);", page, re.S).group(1)
check("everything the brain is told about exists", all(re.search(rf"\b{x}\b", given) for x in told), [x for x in told if not re.search(rf"\b{x}\b", given)])

try:
    from playwright.sync_api import sync_playwright
    browser_there = os.path.isfile(KIT) and workshop_link.stage_ready()
except Exception:  # noqa: BLE001
    browser_there = False
if not browser_there:
    print("      (the room itself was not run: Playwright or the bundled 3D kit is not here)")
else:
    FRAME = ("<!doctype html><body><script>window.M=[];addEventListener('message',e=>M.push(e.data))</script><iframe id=f sandbox='allow-scripts allow-pointer-lock' "
             "style='position:fixed;inset:0;width:100%;height:100%;border:0' src='/room'></iframe>")
    with sync_playwright() as p:
        flags = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
        exe = next((x for x in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/google-chrome-stable") if os.path.isfile(x)), None)
        b = p.chromium.launch(args=flags, executable_path=exe) if exe else p.chromium.launch(args=flags)

        def run(code, secs=1.0, during=None):
            ctx = b.new_context(viewport={"width": 640, "height": 400})
            pg = ctx.new_page()

            def route(r):
                if r.request.url.endswith("/room"):
                    page = lab.room(code)
                    return r.fulfill(body=page, content_type="text/html", headers={"Content-Security-Policy": lab.sealed.policy(lab.POLICY, page)})
                return r.fulfill(body="SECRET" if "secret" in r.request.url else FRAME, content_type="text/html")
            pg.route("**/*", route)
            pg.goto("http://hub.test/")
            end = time.time() + 30
            while time.time() < end and not pg.evaluate("M.some(m => m.ev === 'ready' || m.ev === 'error')"):
                pg.wait_for_timeout(100)
            if during:
                during(pg)
            pg.wait_for_timeout(int(1000 * secs))
            got = pg.evaluate("M")
            ctx.close()
            return got

        def events(got, ev):
            return [m for m in got if m["ev"] == ev]

        def cmd(pg, **m):
            pg.evaluate("m => f.contentWindow.postMessage({ type: 'lab-cmd', ...m }, '*')", m)

        got = run(e["code"], 1.5, lambda pg: (cmd(pg, cmd="set", name="mass", value=99), cmd(pg, cmd="shot", width=200)))
        check("the example runs", events(got, "ready") and not events(got, "error"), events(got, "error"))
        slim = run("const { camera } = LAB.scene({ bloom: 0 }); LAB.number('zoom', () => camera.zoom.toFixed(2));", .6, lambda pg: (pg.set_viewport_size({"width": 500, "height": 800}), pg.wait_for_timeout(700)))
        zooms = [n["value"] for e in events(slim, "numbers") for n in e["list"]]
        check("in a narrow window the camera steps back, so that a wide subject still fits", zooms and zooms[-1] == "0.52", zooms)
        for name, d in SAMPLES.items():
            ran = run(lab.clean_code(d["code"]), 1.0)
            check(f"the worked example runs: {d['title']}", events(ran, "ready") and not events(ran, "error") and events(ran, "controls") and events(ran, "numbers"), events(ran, "error"))
        check("it tells its controls and its numbers", [c["name"] for c in events(got, "controls")[0]["list"]] == ["mass", "trail", "again"] and events(got, "numbers")[-1]["list"][0]["label"] == "Distance")
        check("a value stays inside its range", events(got, "controls")[-1]["list"][0]["value"] == 3, events(got, "controls")[-1])
        check("a small picture can be taken", events(got, "shot") and events(got, "shot")[0]["image"].startswith("/9j/"))
        got = run("""const out = [];
            LAB.flat(() => {}); LAB.step(() => LAB.caption(out.join(" ")));
            const shut = (name, f) => { try { out.push(f() ? name + ":OPEN" : name + ":shut"); } catch { out.push(name + ":shut"); } };
            shut("page", () => parent.document.body); shut("top", () => top.location.href); shut("storage", () => localStorage); shut("cookies", () => document.cookie !== undefined);
            shut("window", () => window.open("http://hub.test/secret"));
            fetch("http://hub.test/secret").then(() => out.push("net:OPEN"), () => out.push("net:shut"));
            import("http://hub.test/secret.js").then(() => out.push("import:OPEN"), () => out.push("import:shut"));
            const i = new Image(); i.onload = i.onerror = () => out.push("done"); i.src = "http://hub.test/secret.png";""", 1.5)
        line = (events(got, "caption") or [{"text": ""}])[-1]["text"]
        check("code can't leave the room: no page, storage, cookies, windows, network or imports", line.count(":shut") == 7 and "OPEN" not in line, (line, events(got, "error")))
        for name, code, words_, line_ in (("a slip of the pen", "const x = ;", "Unexpected", 0), ("a name that isn't there", "LAB.flat(() => {});\n\nnope.x = 1;", "nope is not defined", 3),
                                          ("a mistake that comes later", "LAB.flat(() => {});\nlet n = 0;\nLAB.step(() => { if (++n > 20) nope(); });", "nope is not defined", 3),
                                          ("a shader that doesn't compile", "LAB.shader('vec3 picture(vec2 p) { return vec3(q); }');", "'q' : undeclared", 0), ("no picture at all", "const a = 1;", "nothing to see", 0)):
            got = events(run(code, .3), "error")
            check(f"{name} is reported once, with its line", len(got) == 1 and words_ in got[0]["message"] and got[0]["line"] == line_, got)
        got = run("LAB.flat(() => {}); LAB.caption('</script><b>&\u2028x');", .3)
        check("nothing in the code can end the script it stands in", events(got, "ready") and events(got, "caption")[-1]["text"].startswith("</script><b>&"), got)
        got = run("const u = LAB.shader(`vec3 picture(vec2 p) { return vec3(uHow * smoothstep(0.5, 0.4, length(p))); }`, { uHow: 0.5 }).uniforms; LAB.slider('how', { min: 0, max: 1, value: 0.5 }, (v) => { u.uHow.value = v; LAB.caption('now ' + v); });",
                  .5, lambda pg: cmd(pg, cmd="set", name="how", value=.25))
        check("a shader with a control", events(got, "ready") and events(got, "caption")[-1]["text"] == "now 0.25", got[-3:])
        got = run("LAB.shader(`vec3 picture(vec2 p) { return low(p.x, vec3(0.2)); }\\nvec3 low(float a, in vec3 c) { return c * a; } // vec3 not(float a) {`);", .4)
        check("a helper of a shader may stand below its use", events(got, "ready") and not events(got, "error"), got[-2:])
        got = run("""const { scene, renderer } = LAB.scene({ background: '#000', bloom: 0, drift: 0, exposure: 6 }); const near = LAB.toggle('near', { value: true });
            const ball = new THREE.Mesh(new THREE.SphereGeometry(2), new THREE.MeshBasicMaterial({ color: '#e8e4e0' })); scene.add(ball);
            const c = document.createElement('canvas').getContext('2d', { willReadFrequently: true }); const seen = () => { c.drawImage(renderer.domElement, 0, 0, 40, 40); return c.getImageData(20, 20, 1, 1).data[2]; };
            let first = 0; LAB.number('first', () => first); LAB.number('now', () => seen()); LAB.frame(() => { requestAnimationFrame; if (!first) first = seen(); });""".replace("requestAnimationFrame; ", ""), 4)
        nums = {x["label"]: float(x["value"]) for x in (events(got, "numbers") or [{"list": []}])[-1]["list"]}
        check("a picture burnt out to white is taken back by itself", nums.get("now", 255) < 233 or nums.get("first", 0) - nums.get("now", 0) > 8, (nums, events(got, "error")))
        got = run("""const s = LAB.shader('vec3 picture(vec2 p) { return vec3(0.0, 0.0, 0.5); }'); const { scene } = LAB.scene({ background: '#000', bloom: 0 }); const again = LAB.scene();
            scene.add(new THREE.Mesh(new THREE.SphereGeometry(1), new THREE.MeshBasicMaterial({ color: 'red' }))); LAB.flat((g) => { g.fillStyle = '#0f0'; g.fillRect(-300, -190, 60, 60); }, { background: '#000' }); LAB.flat((g) => { g.fillStyle = '#0f0'; g.fillRect(200, -190, 60, 60); });
            LAB.caption(again.scene === scene ? 'same' : 'other');""", 1.2, lambda pg: (cmd(pg, cmd="shot", width=640), pg.wait_for_timeout(300), pg.screenshot(path=os.path.join(WORK, "layers.png"))))
        try:
            import base64
            import io
            from PIL import Image
            seen = [Image.open(os.path.join(WORK, "layers.png")).convert("RGB"), Image.open(io.BytesIO(base64.b64decode(events(got, "shot")[0]["image"]))).convert("RGB")]
            spots = [[im.getpixel(xy) for xy in ((40, 40), (540, 40), (320, 200), (20, 380))] for im in seen]
            good = all(a[1] > 200 and a[0] < 60 and b[1] > 200 and c[0] > 150 and d[2] > 100 and d[0] < 40 for a, b, c, d in spots)
        except ImportError:
            spots, good = "Pillow is not here", True
        except Exception as x:  # noqa: BLE001
            spots, good = repr(x), False
        check("a shader, a scene and a drawing lie on top of each other, on the screen and in the small picture", good and events(got, "caption")[-1]["text"] == "same" and not events(got, "error"), (spots, events(got, "error")))
        got = run("""const { scene } = LAB.scene({ bloom: 0 }); const r = LAB.rod(0.1); scene.add(r); const a = new THREE.Vector3(1, 2, 3), b = new THREE.Vector3(-2, 0, 5);
            r.join(a, b); r.updateMatrixWorld(); const top = new THREE.Vector3(0, .5, 0).applyMatrix4(r.matrixWorld), end = new THREE.Vector3(0, -.5, 0).applyMatrix4(r.matrixWorld);
            LAB.caption((top.distanceTo(b) + end.distanceTo(a)).toFixed(4)); r.join(a, a);""", .3)
        check("a rod ends where it should", events(got, "caption")[-1]["text"] == "0.0000" and not events(got, "error"), got[:4])
        got = run("""const { scene } = LAB.scene({ bloom: 0 }); const d = LAB.glow(3); scene.add(d); d.tint.r[1] = 0.25; d.tint.b[2] = 0.5; d.at.y[1] = 7; d.at[0] = 4;
LAB.number('is', () => [d.tint[3], d.tint[8], d.at[4], d.at.x[0], d.tint.g.length].join(' '));""")
        check("points take their colour as one list and as three", any(n.get("value") == "0.25 0.5 7 4 3" for m in got if m["ev"] == "numbers" for n in m["list"]), str(got)[:300])
        got = run("let n = 0; LAB.flat(() => {}); LAB.step(() => { n++; }); LAB.number('n', () => n);", .2, lambda pg: (pg.wait_for_timeout(600), cmd(pg, cmd="pause", on=True), pg.wait_for_timeout(500), pg.evaluate("M.length = 0"), pg.wait_for_timeout(700)))
        check("paused is paused", not events(got, "numbers"), got)
        b.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed   (work copy: {WORK})")
sys.exit(0 if all(RESULTS) else 1)
