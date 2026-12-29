#!/usr/bin/env python3
"""Section AY: another brain steps in when one can't be reached (standby.py), what paid brains may cost in a month (money.py), and whether a brain is still the model that was checked (exam_link.py).
The servers are played by this file: real ones on this machine, that are switched off, break, or are only slow.

    python3 tests/test_section_ay.py
"""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import types
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-ay-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import brainshelf  # noqa: E402
import brainstream  # noqa: E402
import exam_link as exam  # noqa: E402
import family_link  # noqa: E402
import languard  # noqa: E402
import money  # noqa: E402
import server  # noqa: E402
import standby  # noqa: E402
import tools  # noqa: E402

RESULTS = []
brainstream.time = types.SimpleNamespace(**{**vars(time), "sleep": lambda s: time.sleep(min(s, .05))})      # its pauses between tries


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:900]})" if detail and not ok else ""))


ASKED, MODELS = [], {}


class Server(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, code, d, kind="application/json"):
        data = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        if isinstance(self.server.how, dict):
            self.send_header("x-litellm-version", "1.80")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        return self.reply(200, {"data": [dict({"id": "m", "created": int(time.time() * 1000)}, **MODELS.get(self.server.name, {}))]})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ASKED.append((self.server.name, d))
        how = self.server.how
        how = how.get(d["model"], "fine") if isinstance(how, dict) else how
        if isinstance(how, int):
            return self.reply(how, {"error": {"message": "no"}})
        if how == "slow":
            time.sleep(1.2)
        said = f"{self.server.name} here."
        if self.path.endswith("/messages"):
            if d.get("stream"):
                rows = [{"type": "message_start", "message": {"usage": {"input_tokens": 1000}}}, {"type": "content_block_delta", "delta": {"type": "text_delta", "text": said}},
                        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 1000}}]
                return self.reply(200, "".join(f"data: {json.dumps(r)}\n\n" for r in rows).encode(), "text/event-stream")
            return self.reply(200, {"content": [{"type": "text", "text": said}], "usage": {"input_tokens": 1000, "output_tokens": 1000}, "stop_reason": "end_turn"})
        if d.get("stream"):
            rows = [{"choices": [{"delta": {"content": said}}]}, {"choices": [{"delta": {}, "finish_reason": "stop"}]}]
            return self.reply(200, "".join(f"data: {json.dumps(r)}\n\n" for r in rows).encode() + b"data: [DONE]\n\n", "text/event-stream")
        return self.reply(200, {"choices": [{"message": {"content": said}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 10}})


def serve(name, port=0):
    s = ThreadingHTTPServer(("127.0.0.1", port), Server)
    s.name, s.how = name, "fine"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def closed():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


big, mac, small = serve("big"), serve("mac"), serve("small")
cloud = serve("cloud")
url = lambda s: f"http://127.0.0.1:{s if isinstance(s, int) else s.server_port}/v1"      # noqa: E731
off_port = closed()
marks = lambda b, **g: {"at": 1, "mark": brainshelf.mark(b), "jobs": {k: {"grade": v} for k, v in g.items()}}      # noqa: E731
B = {"big": {"label": "The big one", "base_url": url(off_port), "model": "m", "context": 100000}, "mac": {"label": "The Mac (studio)", "base_url": url(mac), "model": "m", "context": 100000},
     "small": {"label": "Small", "base_url": url(small), "model": "m", "context": 4096}}
B["mac"]["grades"], B["small"]["grades"] = marks(B["mac"], talk="good", lab="good"), marks(B["small"], talk="good", lab="no", pictures="good")
CFG = {"brains": B, "boot_brain": "big", "vision": {"brains": ["big"]}}
tools.DATA = os.path.join(WORK, "data")
standby.boot(CFG)
exam.CTX["cfg"] = exam.stage_brain.CTX["cfg"] = CFG


def fresh():
    standby.DOWN.clear(); standby.SEEN.clear(); standby.TOLD.clear(); ASKED.clear()      # noqa: E702
    standby.news()


say = lambda text="Hello": [{"role": "system", "content": "You help."}, {"role": "user", "content": text}]      # noqa: E731
talk = lambda b, text="Hello", **k: server.brain_call(b, say(text), 100, **k)[0]      # noqa: E731
body = lambda text="Hello", **k: {"model": "m", "max_tokens": 100, "system": "You help.", "messages": [{"role": "user", "content": text}], **k}      # noqa: E731

# ================================================================ 1. somebody steps in
fresh()
t = time.time()
check("the one that is off: another one answers", talk(B["big"]) == "mac here." and [n for n, _ in ASKED] == ["mac"], ASKED)
check("... and it doesn't take long to find out", time.time() - t < 2, time.time() - t)
check("the person is told once", standby.note("Sam") == "The big one isn't answering, sir, so The Mac is standing in." and (talk(B["big"]), standby.note("Sam"))[1] == "")
talk(B["big"])
check("everyone is told once, not only the first", standby.note("Riley").startswith("The big one isn't answering"))
talk(B["big"])
server.describe, server.get_state = lambda c, s: {}, lambda c, p: {}
r = server._result(CFG, "Sam", "big", B["big"], "lan", "Four.", [], [], 1)
check("the page hears who answered, also when nothing more is said about it", r["answered_by"] == "The Mac" and r["answer"] == "Four." and "answered_by" not in server._result(CFG, "Sam", "big", B["big"], "lan", "Four.", [], [], 1), r)
r = brainstream.stream(B["big"], body())
check("the makers' way does the same", r["text"] == "mac here." and r["stood_in"] == "mac" and not r["error"] and "gone" not in r, r)
check("the model's name goes along", ASKED[-1][1]["model"] == "m")
big = serve("big", off_port)
check("for a minute nobody waits for it again", talk(B["big"]) == "mac here.")
standby.DOWN[standby.at(B["big"])]["until"] = 0
check("then it is asked again, and is back by itself", talk(B["big"]) == "big here." and not standby.DOWN)
fresh()
big.how = 503
check("one whose server says that it is broken counts as off too", talk(B["big"]) == "mac here." and brainstream.stream(B["big"], body())["text"] == "mac here.")
fresh()
big.how = 400
try:
    r = talk(B["big"])
except RuntimeError as e:
    r = str(e)
check("a question that was wrong is not passed round", "HTTP 400" in r and "mac" not in [n for n, _ in ASKED], r)
fresh()
big.how = "slow"
check("one that is only slow is waited for", talk(B["big"]) == "big here.")

# ================================================================ 2. who may
big.how = 503
fresh()
check("one that did badly at a job doesn't step in for it", [n for n, _ in standby.others(B["big"], job="lab")] == ["mac"] and [n for n, _ in standby.others(B["big"])] == ["mac", "small"])
check("nor one that the question doesn't fit into", [n for n, _ in standby.others(B["big"], letters=20000)] == ["mac"])
check("with a picture only one that sees", [n for n, _ in standby.others(B["big"], images=True)] == ["small"])
pic = [{"role": "user", "content": [{"type": "text", "text": "What is it?"}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AAAA"}}]}]
check("... and it gets the picture", server.brain_call(B["big"], pic, 50)[0] == "small here." and ASKED[-1][1]["messages"][0]["content"][1]["image_url"]["url"].endswith("AAAA"))
CFG["standby"] = "small"
fresh()
check("the household can name one", talk(B["big"]) == "small here.")
CFG["standby"] = False
fresh()
try:
    r = talk(B["big"])
except RuntimeError as e:
    r = str(e)
check("or switch it off", "HTTP 503" in r and {n for n, _ in ASKED} == {"big"}, (r, ASKED))
CFG.pop("standby")
fresh()
B["mac"]["spare"] = "no"
check("one can be kept out", talk(B["big"]) == "small here.")
B["mac"].pop("spare")
fresh()
with standby.alone():
    r = brainstream.stream(B["big"], body())
check("a check of one brain is never answered by another", r["error"] and "mac" not in [n for n, _ in ASKED], r)
mac.how = small.how = 503
fresh()
r = brainstream.stream(B["big"], body())
check("when all are off, it says so and doesn't go in circles", r["error"] and len(ASKED) <= 12, (r, len(ASKED)))
mac.how = small.how = "fine"
fresh()
check("work for another program gets the address of one that is there", standby.pick(CFG, "big")[0] in ("big", "mac"))
standby.mark(B["big"], "off")
check("... also while the first is known to be off", standby.pick(CFG, "big")[0] == "mac")
B["paid"] = {"label": "Paid", "api": "anthropic", "base_url": url(cloud), "model": "claude-opus-5-6", "api_key": "k"}
check("one that costs money never steps in", "paid" not in [n for n, _ in standby.others(B["big"])])

# a router: one address, several brains, and only the server behind one of them is off
router = serve("router")
router.how = {"one": 500}
R = {n: {"label": n.title(), "base_url": url(router), "model": n, "context": 50000} for n in ("one", "two")}
standby.CFG["cfg"] = {"brains": R, "boot_brain": "one"}
fresh()
check("behind a router one can stand in for the other", talk(R["one"]) == "router here." and [d["model"] for _, d in ASKED] == ["one", "two"], [d["model"] for _, d in ASKED])
ASKED.clear()
talk(R["one"])
check("... at once the second time, and the other one is not taken for dead", [d["model"] for _, d in ASKED] == ["two"] and standby.down(R["one"]) and not standby.down(R["two"]))
router.how = {}
standby.DOWN[standby.who(R["one"])]["until"] = 0
ASKED.clear()
talk(R["one"])
check("... and is back by itself", [d["model"] for _, d in ASKED] == ["one"] and not standby.DOWN)
router.how = {"one": 400}
check("a plain 500 of a server that is no router is its own mistake", not standby.gone(urllib.error.HTTPError("http://x", 500, "no", {}, None)))
router.shutdown()
standby.CFG["cfg"] = CFG

# children: one brain, and nobody else unless a master says so
shelf = {k: dict(v) for k, v in B.items()}
p = brainshelf.member_payload(shelf, None, "child", "big")
check("a child has one brain, and by itself none steps in", list(p["brains"]) == ["big"] and p["spare"] == {})
shelf["mac"]["spare"] = "all"
p = brainshelf.member_payload(shelf, None, "child", "big")
spare = brainshelf.check_spare(json.loads(json.dumps(p)))
kid = {"brains": {"big": B["big"]}, "boot_brain": "big", "spare_brains": spare}
standby.CFG["cfg"] = kid
fresh()
check("a master can allow one for everyone", list(p["brains"]) == ["big"] and talk(B["big"]) == "mac here.", p["spare"])
check("the child still can't switch to it", "mac" not in kid["brains"] and server.brain_alias(dict(kid, brain_aliases={}), "mac") is None)
check("an old row without that is fine", brainshelf.check_spare({"brains": {}}) == {} and brainshelf.check_spare(None) == {} and brainshelf.check_spare({"spare": ["x"]}) == {})
standby.CFG["cfg"] = CFG
b = brainshelf.clean_brain({"label": "x", "base_url": url(mac), "model": "m", "price": "4 / 20", "spare": "all"})
check("price and stepping in are kept with a brain", b["price"] == [4, 20] and b["spare"] == "all" and "spare" not in brainshelf.clean_brain({**b, "spare": "", "price": ""}) and "price" not in brainshelf.clean_brain({**b, "price": ""}))
check("they don't touch the result of its check", brainshelf.mark(b) == brainshelf.mark({k: v for k, v in b.items() if k not in ("price", "spare")}))
try:
    brainshelf.clean_brain({**b, "price": "cheap"})
    r = "taken"
except brainshelf.ShelfError as e:
    r = str(e)
check("nonsense is no price", "two numbers" in r)

# ================================================================ 3. money
languard.ALLOW_CLOUD_MODELS = True
big.how = "fine"
fresh()
money.boot(CFG)
check("without a limit nothing is stopped, and it is counted", talk(B["paid"]) == "cloud here." and abs(money.report()["mine"] - .02) < .006 and money.over() == "", money.NOW)
brainstream.stream(B["paid"], body())
check("both ways are counted", abs(money.NOW["mine"] - .048) < 1e-6, money.NOW["mine"])
check("the price: known, one's own, or guessed high", money.price({"model": "claude-opus-5-6"})[:2] == (4, 20) and money.price({"model": "x", "price": [1, 2]})[:2] == (1, 2) and money.price({"model": "x"}) == (5, 25, .1, False))
check("both ways of reporting", money.cost({"model": "x", "price": [1, 10]}, {"prompt_tokens": 1e6, "completion_tokens": 1e6}) == 11 == money.cost({"model": "x", "price": [1, 10]}, {"input_tokens": 1e6, "output_tokens": 1e6}))
money.boot(CFG); time.sleep(.1)
check("it is still known after a start", abs(money.report()["mine"] - .05) < .006, money.NOW)
CFG["money"] = {"month": .04}
fresh()
check("over the limit a brain at home answers", talk(B["paid"]) in ("big here.", "mac here.") and "cloud" not in [n for n, _ in ASKED])
check("... and says why", "The month's money for Paid is used up, sir" in standby.note("Sam"))
r = server.brain_call(B["paid"], [{"role": "user", "content": [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}}]}], 50, tools=[{"name": "light", "description": "d", "input_schema": {"type": "object", "properties": {}}}])
d = ASKED[-1][1]
check("tools and pictures are put the other way for it", d["messages"][0]["content"][0]["image_url"]["url"] == "data:image/jpeg;base64,QUJD" and d["tools"][0] == {"type": "function", "function": {"name": "light", "description": "d", "parameters": {"type": "object", "properties": {}}}}, d)
CFG["standby"] = False
r = brainstream.stream(B["paid"], body())
check("without one it says so instead of spending", "limit for paid brains is used up" in r["error"] and r["text"] == "", r)
CFG.pop("standby")
money.NOW["month"] = "2020-01"
check("a new month begins at nothing", money.over() == "" and money.NOW["mine"] == 0)
for bad in ("lots", None, -5, "", [], "1e9"):
    if money.amount(bad) is not None:
        check(f"nonsense is no limit: {bad}", False)
check("an amount as people type it", money.amount("$20") == 20 and money.amount("7,50") == 7.5 and money.amount(0) == 0)
CFG.pop("money")

# ================================================================ 4. is it still the model that was checked
exam.LOOKED.clear()
MODELS["mac"] = {"root": "/models/one", "max_model_len": 100000}
now = exam.server_says(B["mac"], 0)
check("what a server says about its model, without what changes by itself", now["holds"] == 100000 and exam.server_says(B["mac"], 0)["print"] == now["print"], now)
g = brainshelf.clean_grades({**B["mac"]["grades"], "seen": now["print"]})
B["mac"]["grades"] = g
check("as it was checked: nothing to say", g["seen"] == now["print"] and exam.hints("mac", B["mac"]) == [])
MODELS["mac"] = {"root": "/models/two", "max_model_len": 100000}
exam.LOOKED.clear()
check("another model under the same name is noticed", any("Check it again" in x for x in exam.hints("mac", B["mac"])), exam.hints("mac", B["mac"]))
MODELS["mac"] = {"root": "/models/two", "max_model_len": 8192}
exam.LOOKED.clear()
check("a server that holds less than Hearth thinks", any("8,192" in x and "will fail" in x for x in exam.hints("mac", B["mac"])))
MODELS["small"] = {"max_model_len": 65536}
exam.LOOKED.clear()
check("one that holds much more", any("uses only 4,096" in x for x in exam.hints("small", B["small"])))
import health_link  # noqa: E402
row = health_link.models(CFG)
check("the health page says what is wrong, not what could be better", row["state"] == "warn" and "The Mac" in row["detail"] and "uses only" not in row["detail"], row)
n = len(ASKED)
check("a paid one is not asked", exam.server_says(B["paid"], 0) == {} and len(ASKED) == n)
big.how = 503; big.shutdown(); big.server_close()      # noqa: E702
fresh()
row = health_link.brain(CFG)
check("the health page says who stands in", row["state"] == "fail" and "The Mac stands in" in row["detail"], row)

for s in (mac, small, cloud):
    s.shutdown()
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
os._exit(0 if all(RESULTS) else 1)
