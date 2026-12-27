#!/usr/bin/env python3
"""Section W: answers shown while they are written (1.13.0), for the Jarvis app.

Only PLAIN CONVERSATION is shown early. The real server runs here twice against a stand-in brain that sends its
answer as events (once in the OpenAI shape, once in Anthropic's, the second for someone addressed as ma'am), and the
app's event stream is read as the app reads it. Checked:
  * a plain answer arrives as several `delta` events, a sentence at a time, and they add up to the answer;
  * an order ("turn off...") is never asked for as a stream at all;
  * a brain that reaches for a tool shows nothing early; one that says a few words first and THEN reaches for a
    tool has those words taken back (`reset`), and the answer arrives whole;
  * an action tag, a claim of something done with no tool behind it, and hidden reasoning (<think>) are never shown;
  * each sentence leaves in the person's own form of address;
  * a brain's server that will not stream is asked the ordinary way and remembered; a request that is not the app's
    event stream never asks the brain to stream;
  * `app.live: false` switches all of it off.

    python3 tests/test_section_w.py
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []
WORK = tempfile.mkdtemp(prefix="jarvis-w-")


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:500]})" if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


# ================================================================ the stand-in brain
PLAIN = "A heat pump moves heat rather than making it, sir. In winter it takes warmth from the air outside. " \
        "In summer it runs the other way and carries heat out of the house. That is why it uses so little power."
SEEN = []                                  # every request the brain got: {"path", "stream", "q", "tools", "round2"}
SEEN_LOCK = threading.Lock()


def script(q, round2):
    """What the brain says to this question: (text, tool call or None)."""
    if round2:
        return "You have no reminders waiting, sir.", None
    if "heat pump" in q:
        return PLAIN, None
    if "kitchen" in q and "think" in q:
        return "I have turned off the kitchen lights for you, sir. They are dark now.", None
    if "reminders" in q and "preamble" in q:
        return "Let me look at that for you, sir. One moment while I check the list. ", "list_reminders"
    if "reminders" in q:
        return "", "list_reminders"
    if "which brain" in q:
        return "[MODE: local]", None
    if "meaning of life" in q:
        return "<think>the secret plan is to say forty-two</think>The answer is forty-two, sir. It always was.", None
    return "Consider it done, sir.", None


def pieces(text, n=9):
    return [text[i:i + n] for i in range(0, len(text), n)]


class Brain(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _events(self, blocks):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        for b in blocks:
            self.wfile.write(b.encode())
            self.wfile.flush()
            time.sleep(0.012)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        anthropic = self.path.endswith("/messages")
        msgs = body.get("messages") or []
        users = [m for m in msgs if m.get("role") == "user" and isinstance(m.get("content"), str)]
        q = (users[-1]["content"] if users else "").split("Sir says:")[-1].strip().lower()
        round2 = any(m.get("role") == "tool" or (isinstance(m.get("content"), list) and m["content"] and
                                                 m["content"][0].get("type") == "tool_result") for m in msgs)
        stream = bool(body.get("stream"))
        with SEEN_LOCK:
            SEEN.append({"path": self.path, "stream": stream, "q": q, "tools": bool(body.get("tools")), "round2": round2,
                         "usage_option": "stream_options" in body})
        if self.path.startswith("/old/") and stream:
            return self._json(400, {"error": {"message": "this server does not support stream"}})
        if self.path.startswith("/fussy/") and "stream_options" in body:
            return self._json(400, {"error": {"message": "unknown field stream_options"}})
        text, tool = script(q, round2)
        if anthropic:
            if not stream:
                content = ([{"type": "text", "text": text}] if text else []) + \
                          ([{"type": "tool_use", "id": "tu_1", "name": tool, "input": {}}] if tool else [])
                return self._json(200, {"content": content, "stop_reason": "tool_use" if tool else "end_turn", "usage": {"output_tokens": 5}})
            ev = [f'event: message_start\ndata: {json.dumps({"type": "message_start", "message": {"usage": {"input_tokens": 9}}})}\n\n']
            i = 0
            if text:
                ev.append(f'event: content_block_start\ndata: {json.dumps({"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})}\n\n')
                ev += [f'event: content_block_delta\ndata: {json.dumps({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": p}})}\n\n'
                       for p in pieces(text)]
                i = 1
            if tool:
                ev.append(f'event: content_block_start\ndata: {json.dumps({"type": "content_block_start", "index": i, "content_block": {"type": "tool_use", "id": "tu_1", "name": tool, "input": {}}})}\n\n')
                ev.append(f'event: content_block_delta\ndata: {json.dumps({"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": "{}"}})}\n\n')
            ev.append(f'event: message_delta\ndata: {json.dumps({"type": "message_delta", "delta": {"stop_reason": "tool_use" if tool else "end_turn"}, "usage": {"output_tokens": 7}})}\n\n')
            ev.append('event: message_stop\ndata: {"type": "message_stop"}\n\n')
            return self._events(ev)
        if not stream:
            msg = {"role": "assistant", "content": text or None}
            if tool:
                msg["tool_calls"] = [{"id": "call_1", "type": "function", "function": {"name": tool, "arguments": "{}"}}]
            return self._json(200, {"choices": [{"message": msg, "finish_reason": "tool_calls" if tool else "stop"}], "usage": {"total_tokens": 5}})
        ev = [f'data: {json.dumps({"choices": [{"delta": {"role": "assistant", "content": ""}}]})}\n\n']
        ev += [f'data: {json.dumps({"choices": [{"delta": {"content": p}}]})}\n\n' for p in pieces(text)]
        if tool:
            ev.append(f'data: {json.dumps({"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": {"name": tool, "arguments": ""}}]}}]})}\n\n')
            ev.append(f'data: {json.dumps({"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{}"}}]}}]})}\n\n')
        ev.append(f'data: {json.dumps({"choices": [{"delta": {}, "finish_reason": "tool_calls" if tool else "stop"}]})}\n\n')
        ev.append(f'data: {json.dumps({"choices": [], "usage": {"total_tokens": 42}})}\n\n')
        ev.append("data: [DONE]\n\n")
        return self._events(ev)


BP = free_port()
brain_srv = ThreadingHTTPServer(("127.0.0.1", BP), Brain)
threading.Thread(target=brain_srv.serve_forever, daemon=True).start()


# ================================================================ the real server
def start(name, boot, edit=None):
    """A copy of this release with its brains pointed at the stand-in. -> (process, base address)"""
    live = os.path.join(WORK, name)
    os.makedirs(live)
    for f in os.listdir(SRC):
        p = os.path.join(SRC, f)
        if f.endswith(".py") or f in ("bays", "notes", "viewer", "agent", "VERSION"):
            (shutil.copytree(p, os.path.join(live, f), ignore=shutil.ignore_patterns("__pycache__", "remembered"))
             if os.path.isdir(p) else shutil.copy(p, os.path.join(live, f)))
    cfg = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
    cfg["notes_dir"] = "notes"
    cfg.pop("database", None)
    cfg.setdefault("web", {})["enabled"] = False
    for k, b in cfg["brains"].items():
        b["api_key"] = "test-key"
        b["base_url"] = f"http://127.0.0.1:{BP}/v1"
    cfg["brains"]["studio"]["base_url"] = f"http://127.0.0.1:{BP}/old/v1"
    cfg["brains"]["second"]["base_url"] = f"http://127.0.0.1:{BP}/fussy/v1"
    cfg["boot_brain"] = boot
    if edit:
        edit(cfg)
    json.dump(cfg, open(os.path.join(live, "config.json"), "w"))
    subprocess.run([sys.executable, "build.py"], cwd=live, capture_output=True, timeout=120)
    port = free_port()
    log = open(os.path.join(WORK, name + ".log"), "w")
    proc = subprocess.Popen([sys.executable, "server.py"], cwd=live, env=dict(os.environ, KG_PORT=str(port), KG_HOST="127.0.0.1"),
                            stdout=log, stderr=log)
    base = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            urllib.request.urlopen(base + "/api/relay", timeout=1)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    return proc, base


N = [0]


def say(base, person, text, events=True):
    """One message through the app's API. -> (events [(name, data)], the brain's requests for it)"""
    N[0] += 1
    with SEEN_LOCK:
        before = len(SEEN)
    rq = urllib.request.Request(base + "/api/v1/messages", method="POST",
                                data=json.dumps({"person": person, "client_id": f"c-w-{N[0]:04d}", "text": text}).encode(),
                                headers=dict({"Content-Type": "application/json"}, **({"Accept": "text/event-stream"} if events else {})))
    try:
        with urllib.request.urlopen(rq, timeout=120) as r:
            raw = r.read().decode()
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
    with SEEN_LOCK:
        seen = SEEN[before:]
    if not events:
        return json.loads(raw), seen
    out = []
    for blk in raw.strip().split("\n\n"):
        lines = blk.split("\n")
        if lines and lines[0].startswith("event: ") and len(lines) > 1 and lines[1].startswith("data: "):
            out.append((lines[0][7:], json.loads(lines[1][6:])))
    return out, seen


def deltas(evs):
    return [d.get("text", "") for n, d in evs if n == "delta"]


def final(evs):
    d = next((d for n, d in evs if n == "done"), {})
    return "".join(p.get("text", "") for p in ((d.get("reply") or {}).get("parts") or []) if p.get("type") == "text")


def shown(evs):
    """What is on the app's screen just before `done`: deltas added up, cleared by a reset."""
    s = ""
    for n, d in evs:
        if n == "delta":
            s += d.get("text", "")
        elif n == "reset":
            s = ""
    return s


procs = []
try:
    p1, B1 = start("openai", "network")
    procs.append(p1)
    hello = json.loads(urllib.request.urlopen(B1 + "/api/v1/hello?person=Sam", timeout=10).read())
    check("hello says answers arrive as they are written", hello["features"].get("live") is True, hello.get("features"))

    evs, seen = say(B1, "Sam", "tell me how a heat pump works")
    ds = deltas(evs)
    check("plain conversation: the brain is asked to stream, and the answer arrives as several pieces before done",
          seen and seen[0]["stream"] and len(ds) >= 3 and [n for n, _ in evs][0] == "ack" and [n for n, _ in evs][-1] == "done", (ds, seen))
    check("... a sentence at a time, adding up to the answer", "".join(ds).strip() == final(evs) == PLAIN and
          all(d.rstrip().endswith((".", "!", "?")) for d in ds), ds)
    check("... with nothing taken back", not any(n == "reset" for n, _ in evs))

    evs, seen = say(B1, "Sam", "turn off the kitchen lights")
    check("an order is never asked for as a stream: its answer arrives whole, after the checks",
          seen and not any(s["stream"] for s in seen) and len(deltas(evs)) == 1 and deltas(evs)[0] == final(evs), (deltas(evs), seen))

    evs, seen = say(B1, "Sam", "what do you think of the kitchen")
    check("a claim of something done with no tool behind it is never shown; the answer says nothing was changed",
          not any("turned off" in d for d in deltas(evs)) and "Nothing has been changed" in final(evs) and shown(evs) == final(evs), (deltas(evs), final(evs)))

    evs, seen = say(B1, "Sam", "what are my reminders")
    check("a brain that reaches for a tool shows nothing early: one piece, the whole answer, after the tool ran",
          len(seen) == 2 and seen[1]["round2"] and deltas(evs) == [final(evs)] and final(evs).startswith("You have no reminders"), (deltas(evs), seen))
    check("... and once a tool has run, the brain is not asked to stream again in that turn", seen[0]["stream"] and not seen[1]["stream"], seen)

    evs, seen = say(B1, "Sam", "what are my reminders, with a preamble")
    names = [n for n, _ in evs]
    check("a few words and THEN a tool: the words are taken back (reset) and the answer arrives whole",
          "reset" in names and any("Let me look" in d for d in deltas(evs)) and names.index("reset") > names.index("delta") and
          shown(evs) == final(evs) and "Let me look" not in final(evs), (names, deltas(evs)))

    evs, seen = say(B1, "Sam", "which brain are you")
    check("an action tag is never shown", not any("[" in d for d in deltas(evs)[:-1]) and "[MODE" not in final(evs) and shown(evs) == final(evs),
          (deltas(evs), final(evs)))

    evs, seen = say(B1, "Sam", "what is the meaning of life")
    check("hidden reasoning (<think>) is never shown", not any("secret" in d or "think" in d for d in deltas(evs)) and
          "".join(deltas(evs)).strip() == final(evs) == "The answer is forty-two, sir. It always was.", (deltas(evs), final(evs)))

    got, seen = say(B1, "Sam", "tell me again how a heat pump works", events=False)
    check("a request that is not the app's event stream never asks the brain to stream",
          seen and not any(s["stream"] for s in seen) and got["reply"]["parts"][0]["text"] == PLAIN, seen)

    # ---- a server that will not stream, and one that will not take the usage option
    p2, B2 = start("old", "studio")
    procs.append(p2)
    evs, seen = say(B2, "Sam", "tell me how a heat pump works")
    check("a brain's server that refuses to stream is asked again the ordinary way: the answer still arrives",
          [s["stream"] for s in seen] == [True, False] and final(evs) == PLAIN and deltas(evs) == [PLAIN], (seen, deltas(evs)))
    evs, seen = say(B2, "Sam", "and tell me once more how a heat pump works")
    check("... and it is remembered: not asked to stream the next time", [s["stream"] for s in seen] == [False], seen)
    p3, B3 = start("fussy", "second")
    procs.append(p3)
    evs, seen = say(B3, "Sam", "tell me how a heat pump works")
    check("a server that refuses only the usage option streams without it",
          [(s["stream"], s["usage_option"]) for s in seen] == [(True, True), (True, False)] and len(deltas(evs)) >= 3 and final(evs) == PLAIN, seen)

    # ---- Anthropic's shape, for someone addressed as ma'am
    def riley(cfg):
        cfg["owner"] = {"id": "riley", "name": "Riley", "role": "adult", "address": "maam"}
        cfg["people"] = ["Riley"]
    p4, B4 = start("anthropic", "claude", riley)
    procs.append(p4)
    evs, seen = say(B4, "Riley", "tell me how a heat pump works")
    ds = deltas(evs)
    check("Anthropic's event shape: the same, several pieces adding up to the answer",
          seen and seen[0]["path"].endswith("/messages") and seen[0]["stream"] and len(ds) >= 3 and "".join(ds).strip() == final(evs), (ds, seen))
    check("each sentence leaves in the person's own form of address (ma'am, never sir)",
          "ma'am" in ds[0] and not any("sir" in d.lower() for d in ds) and final(evs) == PLAIN.replace("sir", "ma'am"), ds)
    evs, seen = say(B4, "Riley", "what are my reminders, with a preamble")
    names = [n for n, _ in evs]
    check("Anthropic's shape: words and then a tool are taken back, the tool runs, the answer arrives whole",
          "reset" in names and len(seen) == 2 and shown(evs) == final(evs) and final(evs).startswith("You have no reminders"), (names, seen))

    # ---- switched off
    def off(cfg):
        cfg.setdefault("app", {})["live"] = False
    p5, B5 = start("off", "network", off)
    procs.append(p5)
    hello = json.loads(urllib.request.urlopen(B5 + "/api/v1/hello?person=Sam", timeout=10).read())
    evs, seen = say(B5, "Sam", "tell me how a heat pump works")
    check('"app": {"live": false}: answers arrive whole, as before 1.13.0', hello["features"].get("live") is False and
          not any(s["stream"] for s in seen) and deltas(evs) == [PLAIN], (hello.get("features"), seen))
finally:
    for p in procs:
        p.terminate()
    for p in procs:
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    brain_srv.shutdown()

if not all(RESULTS):
    for name in ("openai", "old", "fussy", "anthropic", "off"):
        lp = os.path.join(WORK, name + ".log")
        if os.path.exists(lp):
            tail = open(lp).read()[-1500:]
            if "Traceback" in tail:
                print(f"---- {name}.log\n{tail}")
shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
