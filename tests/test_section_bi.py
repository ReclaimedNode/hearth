#!/usr/bin/env python3
"""Section BI: a model inside Hearth for Mac (app_engine.py): fetching it, keeping it, starting and ending the engine. The engine and Hugging Face are stood in for; the real engine was
tried by hand (llama.cpp b13810).

    python3 tests/test_section_bi.py
"""
import hashlib
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="jarvis-bi-")
HOME = os.path.join(TMP, "Hub")
os.makedirs(os.path.join(HOME, "data"))
ENGINE = os.path.join(TMP, "hearth-engine")
PIDS = os.path.join(TMP, "pids")
with open(ENGINE, "w", encoding="utf-8") as f:
    f.write(f"#!{sys.executable}\n" + '''import http.server, json, os, sys, time
a = sys.argv; val = lambda k: a[a.index(k) + 1] if k in a else ""
open(%r, "a").write(f"{os.getpid()} {val('--alias')} {'helper' if '-md' in a else ''} {'eyes' if '--mmproj' in a else ''}\\n")
if "bad-helper" in open(val("-m"), "rb").read(60).decode("latin1") and "-md" in a: sys.exit("error: the helper doesn't fit")
if "too-big" in open(val("-m"), "rb").read(60).decode("latin1"): sys.exit("ggml_metal: error: failed to allocate buffer")
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s, *x): pass
    def out(s, c, b, k="application/json"):
        s.send_response(c); s.send_header("Content-Type", k); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_GET(s): s.out(200, b"{}")
    def do_POST(s):
        d = json.loads(s.rfile.read(int(s.headers["Content-Length"])))
        if s.headers["Authorization"] != "Bearer " + os.environ["LLAMA_API_KEY"]: return s.out(401, b"{}")
        t = d["messages"][-1]["content"]
        if "slow" in str(t): time.sleep(2)
        if d.get("stream"): return s.out(200, b'data: {"choices":[{"index":0,"delta":{"content":"hi"},"finish_reason":"stop"}]}\\n\\ndata: [DONE]\\n\\n', "text/event-stream")
        s.out(200, json.dumps({"choices": [{"index": 0, "message": {"role": "assistant", "content": val("--alias") + " says ready"}, "finish_reason": "stop"}]}).encode())
http.server.ThreadingHTTPServer(("127.0.0.1", int(val("--port"))), H).serve_forever()
''' % PIDS)
os.chmod(ENGINE, 0o755)
os.environ.update(HEARTH_HOME=HOME, HEARTH_IN_APP="1", HEARTH_ENGINE=ENGINE)
import app_engine as E  # noqa: E402

results = []


def alone():
    """The hub inside the app listens at fixed ports (4728 to 4749), so the tests that start one take turns, also when many run side by side."""
    import fcntl
    f = open(os.path.join("/tmp", f"hearth-mac-tests-{os.getuid()}.lock"), "w")
    fcntl.flock(f, fcntl.LOCK_EX)
    return f


TURN = alone()


def check(what, yes, more=""):
    results.append(bool(yes))
    print(("PASS " if yes else "FAIL ") + what + ("" if yes else f"  {more}"))


def fails(fn, *a, **k):
    try:
        fn(*a, **k)
    except E.Trouble as e:
        return str(e) or "yes"
    return ""


def started():
    try:
        with open(PIDS, encoding="utf-8") as f:
            return [x.split() for x in f.read().splitlines()]
    except OSError:
        return []


def alive(pid):
    try:
        os.kill(int(pid), 0)
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            return f.read().split(")")[1].split()[0] != "Z"
    except (OSError, FileNotFoundError):
        return False


try:
    with open(os.path.join(HOME, "config.json"), "w", encoding="utf-8") as f:
        json.dump({"brains": {"network": {"base_url": "http://192.168.1.20:8000/v1", "model": "big"}}, "boot_brain": "network"}, f)
    cfg = json.load(open(os.path.join(HOME, "config.json"), encoding="utf-8"))
    check("the list: each by its exact version and maker, all with a fingerprint, small ones from both countries", len(E.LIST) == 5 and all(m["maker"] for m in E.LIST) and {m["maker"][-3:] for m in E.LIST if m["needs"] == 8} == {"USA", "ina"} and all(re.fullmatch(r"[0-9a-f]{40}", m["rev"]) and all(re.fullmatch(r"[0-9a-f]{64}", f[2]) for f in m["files"]) for m in E.LIST))
    E.memory = lambda: 16 * E.GB
    check("16 GB: the 12B is recommended and fits, the big one doesn't", E.recommended() == "gemma-4-12b" and E.fits(E.one("gemma-4-12b"))[0] and not E.fits(E.one("gemma-4-26b"))[0])
    E.memory = lambda: 8 * E.GB
    check("8 GB: the small one", E.recommended() == "qwen-3.5-4b" and E.fits(E.one("qwen-3.5-4b"))[0] and not E.fits(E.one("gemma-4-12b"))[0])
    E.memory = lambda: 64 * E.GB

    # fetching, with a line that breaks
    body = {"m.gguf": b"GGUF" + os.urandom(3_000_000), "h.gguf": b"GGUF" + os.urandom(200_000)}
    sha = {k: hashlib.sha256(v).hexdigest() for k, v in body.items()}
    seen, broken = [], [2]

    class Line(io.BytesIO):
        status = 200
        headers = {}

    def cloud(req, seconds, reason="", follow=()):
        seen.append((req.full_url, req.get_header("Range")))
        if "/api/models/" in req.full_url:
            return Line(json.dumps({"sha": "c" * 40, "siblings": [{"rfilename": "sub/My Model.Q4.gguf", "size": len(body["m.gguf"]), "lfs": {"sha256": sha["m.gguf"]}}]}).encode())
        name = "h.gguf" if req.full_url.endswith("h.gguf") else "m.gguf"
        start = int((req.get_header("Range") or "bytes=0-")[6:-1])
        whole = body[name][start:]
        if name == "m.gguf" and broken[0]:
            broken[0] -= 1
            whole = whole[:1_200_000]
        r = Line(whole)
        r.status = 206 if start else 200
        return r

    E.languard.open_cloud, E.SPARE_DISK = cloud, 0
    small = {"id": "tiny", "name": "Tiny", "shelf": "tiny", "needs": 1, "repo": "a/b", "rev": "d" * 40, "files": (("m.gguf", len(body["m.gguf"]), sha["m.gguf"], "model"), ("h.gguf", len(body["h.gguf"]), sha["h.gguf"], "helper"))}
    E.LIST = E.LIST + (small,)
    E.CFG["cfg"] = cfg

    def wait():
        for _ in range(400):
            if E.FETCH["state"] in ("", "failed"):
                return
            time.sleep(0.05)

    E.get(E.one("tiny"))
    check("only one at a time", "already" in fails(E.get, E.one("gemma-4-26b")))
    wait()
    check("a broken line goes on where it stopped", E.here(small) and [r for u, r in seen if u.endswith("m.gguf")][:3] == [None, "bytes=1200000-", "bytes=2400000-"], (seen, E.FETCH))
    check("by the exact version", seen[0][0] == "https://huggingface.co/a/b/resolve/" + "d" * 40 + "/m.gguf")
    kept = json.load(open(os.path.join(HOME, "config.json"), encoding="utf-8"))["brains"]
    check("then it stands with the other brains, and the everyday one stays", kept["tiny"]["model"] == "tiny" and kept["network"]["model"] == "big" and cfg["brains"]["tiny"] == kept["tiny"], kept)
    shutil.rmtree(os.path.join(E.MODELS, "tiny"))
    good, body["m.gguf"] = body["m.gguf"], b"X" * len(body["m.gguf"])
    E.get(E.one("tiny"))
    wait()
    check("a wrong file is thrown away", E.FETCH["state"] == "failed" and "damaged" in E.FETCH["why"] and not E.here(small) and not os.listdir(os.path.join(E.MODELS, "tiny")), E.FETCH)
    body["m.gguf"] = good
    E.SPARE_DISK = 1 << 60
    check("not without room on the disk", "free space" in fails(E.get, E.one("tiny")))
    E.SPARE_DISK = 0
    for bad in ("http://huggingface.co/a/b/blob/main/x.gguf", "https://evil.example/a/b/blob/main/x.gguf", "https://huggingface.co/a/b", "https://huggingface.co/a/b/blob/main/x.safetensors", "https://huggingface.co/a/b/blob/main/x-00001-of-00003.gguf", ""):
        check("not a link it takes: " + (bad or "nothing"), fails(E.from_link, bad))
    mine = E.from_link("https://huggingface.co/a/b/blob/main/sub/My%20Model.Q4.gguf")
    E.get(mine)
    wait()
    check("another model by its link", mine["id"] == "my-model-q4" and E.here(mine) and seen[-1][0].endswith("/resolve/" + "c" * 40 + "/sub/My%20Model.Q4.gguf"), (mine, seen[-1], E.FETCH))
    E.get(E.one("tiny"))
    wait()

    # one from this Mac
    p = os.path.join(TMP, "Own One.gguf")
    with open(p, "wb") as f:
        f.write(b"GGUF bad-helper")
    own = E.from_file(p)
    check("a file on this Mac is used where it lies", E.here(own) and E.where(own, own["files"][0]) == p and E.from_file(p)["id"] == own["id"])
    with open(os.path.join(TMP, "no.gguf"), "wb") as f:
        f.write(b"nothing")
    check("anything else is refused", fails(E.from_file, os.path.join(TMP, "no.gguf")) and fails(E.from_file, "/etc/passwd") and fails(E.from_file, os.path.join(TMP, "gone.gguf")))

    # the engine
    E.boot(cfg)
    door = "http://127.0.0.1:4728"

    def to(body_, key=None, path="/v1/chat/completions"):
        r = urllib.request.Request(door + path, None if body_ is None else json.dumps(body_).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + (key or E.key())})
        try:
            with urllib.request.urlopen(r, timeout=60) as a:
                return a.status, a.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    ask = lambda m, t="x", **k: to({"model": m, "messages": [{"role": "user", "content": t}], **k})  # noqa: E731
    check("which are there is answered without starting anything", json.loads(to(None, path="/v1/models")[1])["data"][0]["id"] == "tiny" and not started())
    check("nobody without the key", ask("tiny")[0] == 200 and to({"model": "tiny"}, key="no")[0] == 401)
    check("a question starts it, with its helper", started()[-1][1:] == ["tiny", "helper"] and "tiny says ready" in ask("tiny")[1] and len(started()) == 1, started())
    check("as a stream too", "[DONE]" in ask("tiny", stream=True)[1])
    slow = []
    t = threading.Thread(target=lambda: slow.append(ask("tiny", "slow")))
    t.start()
    time.sleep(0.5)
    first = started()[-1][0]
    other = ask(mine["id"])
    t.join()
    check("another one takes its place, after the answer that is being written", slow[0][0] == 200 and "says ready" in slow[0][1] and mine["id"] in other[1] and not alive(first) and alive(started()[-1][0]), (slow, other))
    E.RUN["last"] = 0
    E.IDLE = 0
    with E._turn:
        E._down()
    check("put away: its memory is free", not any(alive(x[0]) for x in started()))
    with open(os.path.join(E.MODELS, "tiny", "m.gguf"), "r+b") as f:
        f.write(b"GGUF bad-helper")
    n = len(started())
    check("if it doesn't start with the helper, it is used without", ask("tiny")[0] == 200 and [x[2:] for x in started()[n:]] == [["helper"], []], started()[n:])
    with open(p, "r+b") as f:
        f.write(b"GGUF too-big   ")
    r = ask(own["id"])
    check("too little memory is said in words", r[0] == 503 and "free memory" in r[1], r)
    check("one that isn't there", ask("gemma-4-26b")[0] == 503 and ask("nonsense")[0] == 503)
    cfg["brains"]["network"] = {"base_url": door + "/v1", "model": "tiny"}
    check("the one it thinks with isn't deleted", "thinks with" in fails(E.remove, E.one("tiny")))
    cfg["brains"]["network"] = {"base_url": "http://192.168.1.20:8000/v1", "model": "big"}
    E.remove(E.one("tiny"))
    E.remove(E.one(own["id"]))
    check("deleted: the file and its place with the brains; somebody's own file stays", not os.path.exists(os.path.join(E.MODELS, "tiny")) and "tiny" not in cfg["brains"] and os.path.exists(p) and fails(E.one, own["id"]))
    s = E.state()
    check("what the app is told", s["possible"] and s["address"] == door and {"id", "name", "note", "maker", "page", "gb", "needs", "fits", "here", "part", "own", "best", "daily", "running"} == set(s["models"][0]) and set(s["fetch"]) == {"id", "state", "why", "part"}, s)
    with E._turn:
        E._down()

    # the hub is gone in the hardest way
    code = f"import sys,time,os; sys.path.insert(0,{ROOT!r}); import app_engine as E; E.memory=lambda: 64*E.GB; E.CFG['cfg']={{}}; E.up({mine['id']!r}); print('up',flush=True); time.sleep(60)"
    h = subprocess.Popen([sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, text=True)
    next(x for x in h.stdout if x.startswith("up"))
    pid = started()[-1][0]
    was = alive(pid)
    h.send_signal(signal.SIGKILL)
    h.wait()
    for _ in range(60):
        if not alive(pid):
            break
        time.sleep(0.1)
    check("a hub that is killed takes the engine with it", was and not alive(pid))
    import standalone  # noqa: E402
    check("the copies before an update leave the models out", "models" not in standalone.KEPT)
    src = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read()
    check("a hub on a server doesn't load it", src.count("app_engine") == 1 and re.search(r'if hub_home\.IN_APP:[^\n]*\n[^\n]*"app_engine"', src))
finally:
    for x in started():
        if alive(x[0]):
            os.kill(int(x[0]), 9)
    shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
