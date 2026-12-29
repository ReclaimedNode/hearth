#!/usr/bin/env python3
"""Section AX: thinking only when it is needed, with every kind of model server (stage_brain.py, lab_link.py, bench_link.py). The servers are played by this file, each with habits of its own:
what it calls the switch for thinking, what it refuses, what it ignores. Nothing here may depend on the name of a model.

    python3 tests/test_section_ax.py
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
WORK = tempfile.mkdtemp(prefix="jarvis-ax-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import bench_link as bench  # noqa: E402
import lab_link as lab  # noqa: E402
import languard  # noqa: E402
import stage_brain  # noqa: E402
import tools  # noqa: E402
import workshop_link  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:900]})" if detail and not ok else ""))


def until(what, secs=15):
    end = time.time() + secs
    while time.time() < end:
        if what():
            return True
        time.sleep(.02)
    return False


def part(wide):
    return f"#title A Thing\n#say Here, sir.\n#try wider\n#code\nunits(\"mm\")\nwide = {wide} # Width\nthing = box(wide, 40, 5, z0=0) | mat(\"thing\", color=(1, 0, 0))\n#end\n"


ASKED = []


def thinks(kind, d):
    """How each kind of server decides that this answer is thought about. -> True, False, or a refusal in its own words"""
    word, own = d.get("reasoning_effort"), d.get("chat_template_kwargs") or {}
    if kind == "template":                             # knows only the switch in its template, and ignores the rest
        return own.get("enable_thinking") is not False
    if kind == "ignores":                              # takes everything and does nothing with it
        return False
    if kind == "strict" and word not in (None, "none", "high"):
        return f"Input should be 'none' or 'high': {word}"
    if kind == "never" and word not in (None, "none"):
        return "Unrecognized request argument supplied: reasoning_effort"
    if kind == "claude":
        return (d.get("output_config") or {}).get("effort") in ("medium", "high")
    return isinstance(own.get("reasoning_effort"), (int, float)) or word not in (None, "none")


class Server(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, code, data, kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        d, kind = json.loads(self.rfile.read(int(self.headers["Content-Length"]))), self.path.split("/")[1]
        ASKED.append((kind, d))
        t = thinks(kind, d)
        if isinstance(t, str):
            return self.reply(400, json.dumps({"error": {"message": t}}).encode())
        whole = json.dumps(d["messages"]) + json.dumps(d.get("system") or "")
        check_ = "Your whole answer is one line, one of these two" in whole
        text = ("#wrong It is too narrow." if '"wide = 60' in whole or "wide = 60 " in whole else "#pass") if check_ else part(100 if t else 60)
        if kind == "claude":
            rows = [{"type": "message_start", "message": {"usage": {"input_tokens": 9}}}, *([{"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "Hm."}}] if t else []),
                    {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}, {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 9}}]
        else:
            rows = [*([{"choices": [{"delta": {"reasoning_content": "Hm."}}]}] if t else []), {"choices": [{"delta": {"content": text}}]}, {"choices": [{"delta": {}, "finish_reason": "stop"}]}]
        return self.reply(200, "".join(f"data: {json.dumps(r)}\n\n" for r in rows).encode() + b"data: [DONE]\n\n", "text/event-stream")


srv = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=srv.serve_forever, daemon=True).start()
at = lambda kind: f"http://127.0.0.1:{srv.server_port}/{kind}/v1"      # noqa: E731
off, switch = {"reasoning_effort": "none"}, {"chat_template_kwargs": {"enable_thinking": False}}
BRAINS = {"words": {"extra_body": off}, "strict": {"extra_body": off}, "never": {"extra_body": off}, "ignores": {"extra_body": off}, "template": {"extra_body": switch}, "numbers": {"extra_body": off, "making_effort": 25},
          "plain": {}, "always": {}, "claude": {"api": "anthropic", "api_key": "k", "where": "cloud"}}
for name, b in BRAINS.items():
    b.update(base_url=at("template" if name == "always" else name), model="m-" + name, label=name, context=64000)
CFG = {"brains": BRAINS, "boot_brain": "words", "workshop": {}}
tools.DATA = os.path.join(WORK, "data")
lab.CTX["cfg"] = stage_brain.CTX["cfg"] = CFG
bench.engine_here = lambda: True
workshop_link.problem = lambda: None
languard.ALLOW_CLOUD_MODELS = True                     # the one that plays Claude lives on this machine too


def begin(name):
    ASKED.clear()
    stage_brain.REFUSED.clear()
    s = bench.Part(q="a thing 100 wide")
    s.brain, s.brain_label, s.model, s.local, s.status = name, name, BRAINS[name]["model"], name != "claude", "writing"
    bench.Part.OPEN[s.id] = s
    s.write()
    return s


wide = lambda s: int(re.search(r"wide = (\d+)", s.code).group(1))      # noqa: E731
sent = lambda: [(d.get("reasoning_effort"), (d.get("chat_template_kwargs") or {}).get("reasoning_effort"), (d.get("chat_template_kwargs") or {}).get("enable_thinking")) for _, d in ASKED]      # noqa: E731

# ---- it is written quickly, found to be wrong, and only then thought through
for name, what in (("words", "a server that knows reasoning_effort"), ("template", "a template with a switch of its own"), ("numbers", "a template that counts from 1 to 100"), ("strict", "a server that refuses low and takes high")):
    s = begin(name)
    first = wide(s)
    s.look = "wanted"
    for _ in range(3):
        s.look_again([], bench.sizes([{"name": "thing", "min": [0, 0, 0], "max": [60, 40, 5], "volume": 12000}]))
        until(lambda: s.look != "looking")
    check(f"{what}: quick first, then thought through", s.status == "live" and first == 60 and wide(s) == 100 and s.rung == 1, (first, wide(s), sent()))
    check("... and the check got its sizes", "thing: 60 x 40 x 5 mm, 100% of that solid" in json.dumps(ASKED[1][1]["messages"]), ASKED[1][1]["messages"][-1]["content"][-300:])
s = begin("strict")
s.QUICK = 0
s.fix("it doesn't hold", 0)
until(lambda: s.status == "live")
check("the step that was refused is not tried again", sent()[-2:] == [("low", None, None), ("high", None, None)] and s.ladder() == ["high"], (sent(), s.ladder()))
s = begin("never")
s.QUICK = 0
s.fix("it doesn't hold", 0)
until(lambda: s.status == "live")
check("a server that refuses every step still gives a quick answer", s.status == "live" and wide(s) == 60 and s.ladder() == [] and not s.may_think_harder(), (sent(), s.ladder()))
s = begin("ignores")
s.QUICK = 0
s.fix("it doesn't hold", 0)
until(lambda: s.status == "live")
check("one that ignores it does no harm", s.status == "live" and s.code)

# ---- a repair that comes to nothing is not the end
s = begin("words")
v, held = s.v, stage_brain.ask
stage_brain.ask = lambda build, system, *a, **k: {"text": "Sorry.", "error": None, "stop": "end_turn", "usage": {}} if not k.get("deep") else held(build, system, *a, **k)
s.fix("it doesn't hold", 0)
until(lambda: s.status == "live")
again, code = s.v, wide(s)
s.fix("it doesn't hold", 0)
until(lambda: s.status == "live")
stage_brain.ask = held
check("a repair without any code: the page tries the same one again, and the next step takes its turn", again == v + 1 and code == 60 and wide(s) == 100 and s.rung == 1, (v, again, code, wide(s), s.rung))

# ---- a brain that can't choose
for name, what in (("plain", "never thinks"), ("always", "always thinks")):
    s = begin(name)
    n = len(ASKED)
    check(f"one that {what} is not asked to, and has no button", s.status == "live" and s.ladder() == [] and s.news()["harder"] is False and not s.harder([], "x"), s.news())
    for k in range(6):
        went = s.fix(f"mistake {k}", 0)
        until(lambda: s.status == "live")
        if not went:
            break
    check("... and gets quick repairs, a few and no more", k == s.REPAIRS and all(x == (None, None, None) for x in sent()), (k, sent()))

# ---- a paid one
s = begin("claude")
check("Claude writes with little effort first", ASKED[0][1]["output_config"]["effort"] == "low" and "thinking" not in ASKED[0][1] and wide(s) == 60, ASKED[0][1].get("output_config"))
check("a paid brain doesn't check its own work by itself", not s.may_look() and s.look != "wanted")
check("asked for, it thinks", s.harder([], "x") and until(lambda: s.look == "done") and wide(s) == 100 and ASKED[-1][1]["output_config"]["effort"] == "medium" and ASKED[-1][1].get("thinking"), (s.news(), wide(s), {k: v for k, v in ASKED[-1][1].items() if k not in ("system", "messages")}))

# ---- "check this brain" goes the same way as the desk
import exam_link as exam  # noqa: E402
exam.CTX["cfg"] = CFG
ASKED.clear()
x = exam.Exam("words", BRAINS["words"], ["bench"])
seen = []


def browser(show):
    w = int(re.search(r"wide = (\d+)", show["code"]).group(1))
    seen.append(w)
    return {"ok": True, "pieces": [{"min": [0, 0, 0], "max": [w, 40, 5], "volume": w * 200.0}]}       # an older page sends no names


x.browser = browser
r = x.make("bench", "a thing 100 wide")
check("the check lets a part be judged, corrected and thought through too", r["ok"] and r["thought"] and seen[0] == 60 and seen[-1] == 100 and "piece 1: 60 x 40 x 5 mm" in json.dumps(ASKED[1][1]["messages"]), (seen, {k: r[k] for k in ("ok", "thought", "repairs")}))
check("... and says so", exam.bench_points(r, lambda ps: True, "a thing") == (.9, "a thing: right after thinking it over"), exam.bench_points(r, lambda ps: True, "a thing"))

# ---- the settings
CFG["workshop"]["think"] = False
s = begin("words")
check("a household can switch it off", s.ladder() == [] and not s.may_look())
CFG["workshop"] = {"think_effort": "high"}
check("or begin higher", begin("words").ladder() == ["high"] and begin("numbers").ladder() == [25, 50])
for wrong in (True, "hard", -3, 200, None, [1]):
    CFG["workshop"] = {"think_effort": wrong, "think_minutes": wrong}
    if stage_brain.ladder(BRAINS["words"]) != [] or not 60 <= stage_brain.patience() <= 3600:
        check(f"nonsense in the settings does no harm: {wrong}", False, (stage_brain.ladder(BRAINS["words"]), stage_brain.patience()))
check("nonsense in the settings does no harm", True)
CFG["workshop"] = {}

# ---- no names
for f in ("stage_brain.py", "lab_link.py", "bench_link.py", "exam_link.py", "lab_words.py", "bench_words.py"):
    code = re.sub(r'""".*?"""|#[^\n]*', "", open(os.path.join(SRC, f), encoding="utf-8").read(), flags=re.S)
    code = re.sub(r"^(?:PRICES|FROM_CACHE|TOOL_TAG) = .*$", "", code, flags=re.M)
    found = re.findall(r"(?i)\b(?:deepseek|qwen|gemma|llama|mistral|dsv\d|glm|kimi|gpt-|opus|sonnet)", code)
    check(f"{f} knows no model by its name", not found, found)

srv.shutdown()
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
