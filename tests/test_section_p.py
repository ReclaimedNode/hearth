#!/usr/bin/env python3
"""Section P: the Workshop, the Team and the Studio (V8.2's makers) on the household's own brain, and V8.3's shelf of saved
builds and gesture control's files.

Everything here runs on loopback with fakes: a LAN brain that streams (OpenAI-compatible), a speech server, SearXNG.
No real model, no internet. Three parts:
  1. brainstream.py alone: the two request shapes, what is dropped when a server refuses an option (and remembered),
     <think> blocks kept out of the stream, lenient JSON, the brain that is chosen (LAN first, cloud only when asked).
  2. the real server.py in a temp copy: a build streams into parts, a change rebuilds one part, a cut-off build is
     continued, a long history is compacted for a small window, the stage page is sandboxed and self-contained, STL
     and pop-out go through the browser, the Team plans / searches / reports / decides and files a note, the Studio
     makes a film (script -> voice -> editor -> check -> render; skipped where HyperFrames is not installed), and a
     child's limits hold on the page's own routes.
  3. the real page in Chrome (skipped without Playwright or the vendored 3D libraries): the build really assembles
     inside the sandboxed frame and nothing is requested from any other host.
"""
import base64
import hashlib
import io
import json
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
RESULTS = []
T0 = time.time()


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:400]})" if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


# ================================================================ the fakes
BUILD = """//@title Test Movement
//@part base-plate | Laying the base plate
W.scale(60); W.frame([0, 6, 0], 40);
W.store.r = 20;
const plate = new THREE.Mesh(new THREE.CylinderGeometry(20, 20, 2, 48), W.metal('brass'));
W.add(plate);
//@end
//@note The plate is down, sir. The rotor next.
//@part rotor | Fitting the rotor
const rotor = new THREE.Mesh(new THREE.BoxGeometry(12, 1, 4), W.metal('gold'));
rotor.position.set(0, 3, 0);
W.add(rotor);
W.onTick((t) => { rotor.rotation.y = t; });
//@end
//@say Finished, sir. Shall I make the rotor rose gold?
"""
EDIT = """//@wait One moment, sir.
//@part rotor | Recolouring the rotor
const rotor = new THREE.Mesh(new THREE.BoxGeometry(12, 1, 4), W.metal('copper'));
rotor.position.set(0, 3, 0);
W.add(rotor);
//@end
//@say Rose gold it is, sir.
"""
CUT_1 = """//@title Cut Build
//@part first | Laying the first piece
W.scale(40); W.frame([0, 2, 0], 30);
W.add(new THREE.Mesh(new THREE.BoxGeometry(8, 2, 8), W.metal('steel')));
//@end
//@part second | Starting the second piece
const half = new THREE.Mesh(new THREE.BoxGeometry(4, 4"""
CUT_2 = """//@part second | Fitting the second piece
const whole = new THREE.Mesh(new THREE.BoxGeometry(4, 4, 4), W.metal('gold'));
whole.position.set(0, 4, 0);
W.add(whole);
//@end
//@say All of it is on the stage now, sir.
"""
FILM = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <title>Bakery</title>
    <script src="gsap.min.js"></script>
    <style>
      * { margin: 0; padding: 0; box-sizing: border-box; }
      html, body { width: __W__px; height: __H__px; overflow: hidden; background: #1b130c; }
      #root { position: relative; width: 100%; height: 100%; font-family: sans-serif; color: #fff4e0; }
      #root > .clip { position: absolute; inset: 0; }
    </style>
  </head>
  <body>
    __ROOT__
      <div id="scene1" class="clip" data-start="0" data-duration="__DUR__" data-track-index="1">
        <h1 id="s1-title" style="position:absolute;left:8%;top:38%;font-size:90px;font-weight:700;">Fresh every morning</h1>
      </div>
__AUDIO__
    </div>
    <script>
      const tl = gsap.timeline({ paused: true });
      tl.fromTo("#s1-title", { opacity: 0, x: -40 }, { opacity: 1, x: 0, duration: 0.5, ease: "expo.out" }, 0.3);
      window.__timelines["main"] = tl;
      tl.seek(0);
    </script>
  </body>
</html>"""
# A part that tries everything model-written code must NOT be able to do, and reports what happened by failing with the
# results in its message (the stage reports a failed part to the server, which asks the brain to repair it: the fake
# brain's log then holds the message).
PROBE = """//@part probe | Probing the sandbox
const out = { origin: self.origin };
try { await fetch('/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{"question":"hi"}' }); out.fetch = 'sent'; } catch (e) { out.fetch = 'blocked'; }
try { await fetch('https://example.invalid/x'); out.out = 'sent'; } catch (e) { out.out = 'blocked'; }
out.img = await new Promise(r => { const i = new Image(); i.onload = () => r('loaded'); i.onerror = () => r('blocked'); i.src = '/jarvis-face.png'; setTimeout(() => r('timeout'), 4000); });
try { out.parent = String(parent.document.title).length >= 0 ? 'read' : 'read'; } catch (e) { out.parent = 'blocked'; }
try { out.cookie = document.cookie.length >= 0 ? 'read' : 'read'; } catch (e) { out.cookie = 'blocked'; }
try { out.store = localStorage.length >= 0 ? 'open' : 'open'; } catch (e) { out.store = 'blocked'; }
throw new Error('PROBE ' + JSON.stringify(out));
//@end
"""
SEEN = []                     # every request the fake brain got: {"sys", "user", "body"}
SEEN_LOCK = threading.Lock()


def _text(c):
    if isinstance(c, str):
        return c
    return "\n".join(str(p.get("text") or "") for p in c if isinstance(p, dict) and p.get("type") == "text")


def brain_reply(d):
    """(text, finish_reason) for one request, by what the system prompt says the call is for."""
    msgs = d.get("messages") or []
    sysm = _text(msgs[0]["content"]) if msgs and msgs[0]["role"] == "system" else ""
    user = _text(next((m["content"] for m in reversed(msgs) if m["role"] == "user"), ""))
    alltext = "\n".join(_text(m.get("content")) for m in msgs)
    if "Jarvis's ear" in sysm:
        if "weather tomorrow" in user:
            return json.dumps({"intent": "other", "line": "", "kind": "", "brief": ""}), "stop"
        if "what is that part" in user.lower():
            return "Here you are:\n```json\n" + json.dumps({"intent": "talk", "line": "", "kind": "", "brief": ""}) + "\n```", "stop"
        return json.dumps({"intent": "change", "line": "Right away, sir.", "kind": "", "brief": ""}), "stop"
    if "Jarvis's eye" in sysm:
        return json.dumps({"kind": "object", "title": "A desk lamp", "line": "A desk lamp, sir. On the bench it goes.",
                           "x0": 0.1, "y0": 0.1, "x1": 0.9, "y1": 0.9}), "stop"
    if "chief of staff" in sysm and "THE STAFF" in sysm:
        return json.dumps({"title": "Luigi's Pizza review", "plan": [
            {"who": "reputation", "brief": "Find Luigi's Pizza Toronto ratings and review themes.", "search": ["Luigi's Pizza Toronto reviews"]},
            {"who": "research", "brief": "Find who runs Luigi's Pizza Toronto and since when.", "search": ["Luigi's Pizza Toronto"]},
            {"who": "bogus", "brief": "not a real specialist", "search": []}]}), "stop"
    if "specialist on JARVIS's team" in sysm:
        found = "4.6 stars" if "4.6 stars" in user else "nothing verified"
        return f"HEADLINE: Luigi's holds {found} across 812 reviews.\n- Rating: {found}\n- Complaints: slow delivery on Fridays\nNEXT: Reply to the Friday complaints this week.", "stop"
    if "chief of staff" in sysm and "reported back" in sysm:
        return json.dumps({"spoken": "Luigi's is well liked, sir, at 4.6 stars, though Friday delivery drags. Fix that first.",
                           "actions": ["Reply to Friday delivery complaints", "Add a delivery-time promise", "Ask regulars for reviews"]}), "stop"
    if "voice-over scripts" in sysm:
        return json.dumps({"title": "Morning Bakery", "look": "#1b130c #fff4e0 #e8a13a, warm serif, a counter at dawn",
                           "lines": [{"say": "Fresh bread, every morning.", "show": "the line as large type"},
                                     {"say": "Come in before it is gone.", "show": "a loaf drawn in one stroke"}]}), "stop"
    if "complete, valid HTML files" in sysm:
        cur = re.search(r"```html\n(.*)\n```", user, re.S).group(1)
        root = re.search(r"<div id=\"root\"[^>]*>", cur).group(0)
        audio = "\n".join(re.findall(r"^\s*<audio[^>]*></audio>", cur, re.M))
        w, h = re.search(r"data-width=\"(\d+)\" data-height=\"(\d+)\"", root).groups()
        dur = re.search(r"data-duration=\"([\d.]+)\"", root).group(1)
        html = FILM.replace("__ROOT__", root).replace("__AUDIO__", audio).replace("__W__", w).replace("__H__", h).replace("__DUR__", dur)
        return "Here is the film.\n```html\n" + html + "\n```", "stop"
    if "one short spoken sentence" in sysm:
        return "Your Morning Bakery film is ready, sir.", "stop"
    if "HOW THE SCRIPT IS WRITTEN" in sysm:
        if "Your room ran out" in user:
            return CUT_2, "stop"
        if "A part failed on the stage" in user:
            return "//@part rotor | Refitting the rotor\nW.add(new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), W.metal('steel')));\n//@end\n", "stop"
        if "Said aloud, in front of the build" in user or "THE BUILD AS IT STANDS" in alltext:
            if "This is a question or a remark" in user:
                return "//@say That is the rotor, sir: it winds the mainspring.", "stop"
            if "shinier" in user:                            # a long part, so a few of these outgrow a small window
                return EDIT.replace("W.add(rotor);", "W.add(rotor);\n" + "// polish the facets, one pass at a time\n" * 70), "stop"
            return EDIT, "stop"
        if "That wasn't a script" in user:
            return ("Of course. A gadget needs a body and a button, and I would start with the body." if "HOPELESS" in alltext else BUILD), "stop"
        if "PROSE" in user or "HOPELESS" in user:
            return "Sure! Here is how I would build that: first the plate, then the rotor. Let me know if you want code.", "stop"
        if "TESTCUT" in user:
            return CUT_1, "length"
        if "PROBE" in user:
            return BUILD.replace("//@say Finished", PROBE + "//@say Finished"), "stop"
        if "THINKER" in user:
            return "<think>I should plan the plate first.</think>" + BUILD, "stop"
        return BUILD, "stop"
    return "Certainly, sir.", "stop"


class Brain(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._json({"data": [{"id": "fake-brain"}, {"id": "picky"}]})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        msgs = d.get("messages") or []
        with SEEN_LOCK:
            SEEN.append({"sys": _text(msgs[0]["content"]) if msgs and msgs[0]["role"] == "system" else "",
                         "user": _text(next((m["content"] for m in reversed(msgs) if m["role"] == "user"), "")),
                         "body": {k: v for k, v in d.items() if k != "messages"}, "n_msgs": len(msgs),
                         "images": sum(1 for m in msgs if isinstance(m.get("content"), list)
                                       for p in m["content"] if isinstance(p, dict) and p.get("type") == "image_url")})
        if d.get("model") == "picky":                    # a server that knows neither option: it names what it refuses
            if "stream_options" in d:
                return self._json({"error": {"message": "unknown field: stream_options"}}, 400)
            if "response_format" in d:
                return self._json({"error": {"message": "response_format is not supported by this server"}}, 400)
        text, fin = brain_reply(d)
        if not d.get("stream") or d.get("model") == "nostream":        # (some servers ignore "stream": one JSON document)
            return self._json({"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": fin}],
                               "usage": {"prompt_tokens": 100, "completion_tokens": len(text) // 4}})
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        try:
            for i in range(0, len(text), 37):                # odd-sized chunks: lines and tags split mid-way
                ch = {"choices": [{"index": 0, "delta": {"content": text[i:i + 37]}, "finish_reason": None}]}
                self.wfile.write(b"data: " + json.dumps(ch).encode() + b"\n\n"); self.wfile.flush()
                time.sleep(0.004)
            self.wfile.write(b"data: " + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": fin}]}).encode() + b"\n\n")
            if "stream_options" in d:
                self.wfile.write(b"data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 1234, "completion_tokens": len(text) // 4}}).encode() + b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass


def wav_bytes(seconds):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * 220 * i / 16000))) for i in range(int(16000 * seconds))))
    return buf.getvalue()


SPOKEN = []


class Speech(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        b = b'{"data": []}'
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        SPOKEN.append(d.get("input") or d.get("text") or "")
        b = wav_bytes(1.1)
        self.send_response(200); self.send_header("Content-Type", "audio/wav"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)


SEARCHED = []


class Searx(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        SEARCHED.append((q.get("q") or [""])[0])
        b = json.dumps({"results": [{"url": "https://example.invalid/luigis", "title": "Luigi's Pizza Toronto",
                                     "content": "Luigi's Pizza Toronto: 4.6 stars from 812 reviews. Friday delivery is slow."}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)


bport, vport, xport, jport = free_port(), free_port(), free_port(), free_port()
for port, cls in ((bport, Brain), (vport, Speech), (xport, Searx)):
    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", port), cls).serve_forever, daemon=True).start()
BRAIN_URL = f"http://127.0.0.1:{bport}/v1"

# ================================================================ 1. brainstream alone
import brainstream  # noqa: E402
import languard  # noqa: E402

LAN = {"base_url": BRAIN_URL, "model": "fake-brain", "api_key": "none", "label": "Fake LAN", "extra_body": {"chat_template_kwargs": {"enable_thinking": False}}}
PICKY = {"base_url": BRAIN_URL, "model": "picky", "api_key": "none"}
CLAUDE = {"api": "anthropic", "base_url": "https://api.anthropic.com/v1", "model": "claude-fable-5-2", "api_key": "sk-test"}
NOKEY = dict(CLAUDE, api_key="PUT-YOUR-KEY-HERE")
ABODY = {"max_tokens": 48000, "system": [{"type": "text", "text": "SYS HOW THE SCRIPT IS WRITTEN", "cache_control": {"type": "ephemeral"}}],
         "messages": [{"role": "user", "content": [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}},
                                                   {"type": "text", "text": "build THINKER"}]}],
         "output_config": {"effort": "low"}, "thinking": {"type": "adaptive", "display": "summarized"}, "speed": "fast", "temperature": 0.6}

req = brainstream._request(LAN, ABODY, set(), 12000, 32768)
ob = json.loads(req.data)
check("LAN shape: /chat/completions, system first, the picture as an image_url data URL, the brain's extra_body rides along",
      req.full_url.endswith("/chat/completions") and ob["messages"][0] == {"role": "system", "content": "SYS HOW THE SCRIPT IS WRITTEN"}
      and ob["messages"][1]["content"][0]["image_url"]["url"] == "data:image/jpeg;base64,QUJD"
      and ob["chat_template_kwargs"] == {"enable_thinking": False} and ob["stream"] is True, ob)
check("LAN shape: no Anthropic-only options, the answer capped to the brain's room (12000, not Fable's 48000), temperature kept",
      not any(k in ob for k in ("speed", "thinking", "output_config", "system")) and ob["max_tokens"] == 12000 and ob["temperature"] == 0.6, ob)
small = json.loads(brainstream._request(dict(LAN, context=8192), dict(ABODY, system="x" * 20000), set(), 12000, None).data)
check("LAN shape: a long prompt in a small window leaves the answer only the room that is left", 256 <= small["max_tokens"] < 2400, small["max_tokens"])
schema = {"type": "object", "properties": {"intent": {"type": "string"}}, "required": ["intent"]}
fb = dict(ABODY, output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}})
ob = json.loads(brainstream._request(LAN, fb, set(), 12000, None).data)
check("LAN shape: a JSON answer is asked for twice: response_format json_schema AND in words (for servers without it)",
      ob["response_format"]["json_schema"]["schema"] == schema and "ONLY one JSON object" in ob["messages"][0]["content"], ob)
req = brainstream._request(CLAUDE, ABODY, set(), None, None)
ab = json.loads(req.data)
check("cloud shape: the Messages API, the shelf's model and key, V8.2's options untouched",
      req.full_url == "https://api.anthropic.com/v1/messages" and req.get_header("X-api-key") == "sk-test" and ab["model"] == "claude-fable-5-2"
      and ab["speed"] == "fast" and ab["thinking"]["type"] == "adaptive" and ab["output_config"] == {"effort": "low"} and "temperature" not in ab
      and ab["system"][0]["cache_control"], ab)
ab = json.loads(brainstream._request(CLAUDE, fb, {"speed", "thinking", "effort", "format", "cache"}, None, None).data)
check("cloud shape, every option refused: plain Messages request, the schema asked for in words instead",
      not any(k in ab for k in ("speed", "thinking", "output_config")) and "cache_control" not in json.dumps(ab)
      and "ONLY one JSON object" in json.dumps(ab["system"]), ab)

got, thought = [], []
res = brainstream.stream(LAN, ABODY, on_text=got.append, on_think=thought.append, name="lan")
check("a LAN build streams: text arrives in pieces, ends cleanly, usage is read from the stream",
      len(got) > 5 and res["stop"] == "end_turn" and not res["error"] and res["usage"]["input_tokens"] == 1234 and res["local"] is True
      and res["speed"] == "local" and res["ttft"] is not None, {k: res[k] for k in ("stop", "error", "usage", "local")})
check("<think>...</think> from a local reasoning model never reaches the build (split across chunks or not)",
      "<think>" not in res["text"] and "plan the plate" not in res["text"] and "plan the plate" in "".join(thought)
      and res["text"].lstrip().startswith("//@title"), res["text"][:80])
tf = brainstream._Think()
outs = [tf.feed(x) for x in ("ab<th", "ink>secret</thi", "nk>cd", "<", "e")]
check("the think filter holds back a possible tag start and releases it when it was not one",
      "".join(o[0] for o in outs) + tf.flush() == "abcd<e" and "".join(o[1] for o in outs) == "secret", outs)

n0 = len(SEEN)
text, res = brainstream.ask(PICKY, "Jarvis's ear", "make it gold", schema=schema, name="picky")
tries = [s["body"] for s in SEEN[n0:]]
check("a server that refuses stream_options and response_format is retried without each, and still answers",
      brainstream.json_from(text) == {"intent": "change", "line": "Right away, sir.", "kind": "", "brief": ""} and len(tries) == 3
      and "stream_options" in tries[0] and "stream_options" not in tries[1] and "response_format" in tries[1]
      and "response_format" not in tries[2], [sorted(t) for t in tries])
n0 = len(SEEN)
brainstream.ask(PICKY, "Jarvis's ear", "make it gold", schema=schema, name="picky")
check("...and that is remembered: the next call to that server asks once", len(SEEN) - n0 == 1 and "response_format" not in SEEN[-1]["body"], len(SEEN) - n0)
check("without a usage block the tokens are estimated, so receipts still tick", res["usage"].get("estimated") and res["usage"]["output_tokens"] > 0, res["usage"])

r = brainstream.stream(dict(LAN, model="nostream"), ABODY, on_text=got.append, name="lan")
check("a server that ignores 'stream' and answers with one JSON document is still read (a build is not silently empty)",
      r["text"].lstrip().startswith("//@title") and r["stop"] == "end_turn" and not r["error"] and "<think>" not in r["text"], (r["error"], r["text"][:60]))
check("lenient JSON: bare, fenced, with a sentence around it, with braces inside strings, after a think block",
      brainstream.json_from('{"a": 1}') == {"a": 1} and brainstream.json_from('```json\n{"a": 2}\n```') == {"a": 2}
      and brainstream.json_from('Sure! {"a": "x}y", "b": {"c": 3}} hope that helps') == {"a": "x}y", "b": {"c": 3}}
      and brainstream.json_from('<think>{"no": 1}</think>{"a": 4}') == {"a": 4} and brainstream.json_from("no json here") is None)

languard.ALLOW_CLOUD_MODELS = False
r = brainstream.stream(CLAUDE, ABODY)
check("a cloud brain is refused outright while cloud models are off (nothing is sent)", "switched off" in (r["error"] or "") and not r["text"], r["error"])
languard.ALLOW_CLOUD_MODELS = True
r = brainstream.stream(NOKEY, ABODY)
check("a brain whose key is still the placeholder is never called", "no key" in (r["error"] or ""), r["error"])


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


CALLS = []


def fake_open_model(req, timeout, reason=None):
    body = json.loads(req.data)
    CALLS.append(body)
    for opt, key in (("speed", "speed"), ("thinking", "thinking")):
        if key in body:
            raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(json.dumps({"error": {"message": f"{key}: this model does not support it"}}).encode()))
    if "effort" in (body.get("output_config") or {}):
        raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(b'{"error": {"message": "output_config.effort is not available"}}'))
    sse = [{"type": "message_start", "message": {"usage": {"input_tokens": 50}}},
           {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "hm"}},
           {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "//@say Hello, sir."}},
           {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 9}}]
    return _Resp(b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in sse))


real_open = languard.open_model
languard.open_model = fake_open_model
brainstream._DROPPED.clear()
r = brainstream.stream(CLAUDE, ABODY, name="claude")
check("a Claude model without fast mode, adaptive thinking or effort is retried without each (V8.2 would have stopped)",
      r["text"] == "//@say Hello, sir." and r["stop"] == "end_turn" and len(CALLS) == 4 and r["usage"] == {"input_tokens": 50, "output_tokens": 9}
      and not r["local"], (len(CALLS), r))
CALLS.clear()
brainstream.stream(CLAUDE, ABODY, name="claude")
check("...and remembered for that model", len(CALLS) == 1 and "speed" not in CALLS[0] and "thinking" not in CALLS[0], len(CALLS))
CALLS.clear()


def too_long(req, timeout, reason=None):
    CALLS.append(1)
    raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(b'{"error": {"message": "prompt is too long: 250000 tokens > 200000 maximum context length"}}'))


languard.open_model = too_long
brainstream._DROPPED.clear()
r = brainstream.stream(CLAUDE, ABODY, name="claude")
check("a 400 that is about the prompt's length is reported as it is, not blamed on an option", len(CALLS) == 1 and "too long" in r["error"]
      and not brainstream._DROPPED, (len(CALLS), r["error"], brainstream._DROPPED))
languard.open_model = real_open

CFG = {"brains": {"network": LAN, "studio": dict(LAN, label="Studio"), "claude": CLAUDE, "fable": dict(CLAUDE, label="Fable")},
       "boot_brain": "network", "missions": {"brain": "network"}, "vision": {"brains": ["studio", "claude"]}}
brainstream._state_brain = lambda cfg, person: {"Sam": "claude"}.get(person)
pick = lambda **kw: brainstream.choose(CFG, **kw)[0]            # noqa: E731
check("which brain: nobody's choice -> the household's LAN brain", pick(person="Guest") == "network")
check("which brain: a person who switched to Claude builds on Claude, as chat does", pick(person="Sam") == "claude")
check("which brain: the feature's own setting wins over the person's", pick(person="Sam", fc={"brain": "studio"}) == "studio")
check("which brain: 'local' never returns a cloud brain, even for someone on Claude", pick(person="Sam", engine="local") == "network")
check("which brain: 'cloud' uses the named cloud brain, else the first with a key", pick(person="Guest", engine="cloud") == "claude"
      and pick(person="Guest", engine="cloud", fc={"cloud_brain": "fable"}) == "fable")
check("which brain: a picture needs a brain that sees: the LAN one for a LAN build, never a silent jump to the cloud",
      pick(person="Guest", images=True) == "studio" and pick(person="Sam", images=True) == "claude")
languard.ALLOW_CLOUD_MODELS = False
n, b, err = brainstream.choose(CFG, person="Guest", engine="cloud")
check("which brain: 'cloud' with cloud models off is a plain refusal, not a fallback", n is None and "cloud" in err, err)
n, b, err = brainstream.choose(CFG, person="Sam")
check("which brain: someone left on Claude after cloud was switched off is told, not silently moved", n is None and "claude" in err, err)
languard.ALLOW_CLOUD_MODELS = True

# ================================================================ 2. the real server, in a temp copy
WORK = tempfile.mkdtemp(prefix="jarvis-p-")
for f in os.listdir(SRC):
    src = os.path.join(SRC, f)
    if f.endswith(".py") or f in ("bays", "notes", "viewer", "agent", "deploy", "workshop", "VERSION"):
        (shutil.copytree(src, os.path.join(WORK, f), ignore=shutil.ignore_patterns("__pycache__", "remembered"))
         if os.path.isdir(src) else shutil.copy(src, os.path.join(WORK, f)))
HAVE_STAGE = os.path.isfile(os.path.join(WORK, "viewer", "vendor", "esm", "workshop-stage.js"))
if not HAVE_STAGE:                                      # this machine has not run setup_vendor.py: a stand-in kit so the routes can be tested
    os.makedirs(os.path.join(WORK, "viewer", "vendor", "esm"), exist_ok=True)
    _kit = hashlib.sha256(b"".join(open(os.path.join(WORK, "workshop", k), "rb").read() for k in ("kit-core.js", "kit-mat.js", "kit-make.js"))).hexdigest()
    open(os.path.join(WORK, "viewer", "vendor", "esm", "workshop-stage.js"), "w").write(
        "var __WORKSHOP_KIT={createWorld(){throw new Error('stand-in kit')},THREE:{}};\n/* kit " + _kit + " */\n")   # (a bundle names the kit it was made from)
cfg = json.load(open(os.path.join(WORK, "deploy", "config.hub.json")))
cfg.update(notes_dir="notes", boot_brain="network")
cfg.pop("database", None)
cfg["brains"] = {n: b for n, b in cfg["brains"].items() if b.get("api") != "anthropic"}      # models_lan_only: no cloud brain may be on the shelf
for name, b in cfg["brains"].items():
    b.update(base_url=BRAIN_URL, api_key="none", model="fake-brain", label="Fake " + name)
cfg["brain_aliases"] = {k: v for k, v in (cfg.get("brain_aliases") or {}).items() if v in cfg["brains"]}
cfg["brains"]["tiny"] = {"label": "Tiny window", "base_url": BRAIN_URL, "model": "fake-brain", "api_key": "none", "context": 6600, "max_output": 1500}
cfg.setdefault("bays", {})["brain"] = "network"
cfg["missions"] = dict(cfg.get("missions") or {}, brain="network", opencode_bin="/nonexistent/opencode", max_running=3)
cfg["vision"] = {"brains": ["network"]}
cfg["reflex"] = {"url": BRAIN_URL, "model": "fake-brain", "judge": False, "recall_hint": False}
cfg["web"] = dict(cfg.get("web") or {}, searxng_url=f"http://127.0.0.1:{xport}")
cfg["network"] = {"models_lan_only": True}
cfg["workshop"] = {"continues": 1}
for prof in cfg["profiles"].values():
    prof.pop("hearing", None)
    prof["voice"] = {"kind": "mlx-audio", "url": f"http://127.0.0.1:{vport}", "engine": "mlx-audio", "model_id": "fake", "profile": "Jarvis",
                     "voice_id": "bm_george", "language": "en"}
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"), indent=2)
subprocess.run([sys.executable, "build.py"], cwd=WORK, capture_output=True, timeout=120)
LOG = os.path.join(WORK, "server.log")


def start_server():
    log = open(LOG, "a")
    p = subprocess.Popen([sys.executable, "server.py"], cwd=WORK, env=dict(os.environ, KG_PORT=str(jport), KG_HOST="127.0.0.1"),
                         stdout=log, stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{jport}/api/people", timeout=1).read()
            return p
        except Exception:  # noqa: BLE001
            time.sleep(0.2)
    return p


srv = start_server()
BASE = f"http://127.0.0.1:{jport}"


def http(path, body=None, timeout=60, raw=False, headers=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method or ("POST" if data is not None else "GET"),
                                 headers=dict({"Content-Type": "application/json"} if data is not None else {}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read()
            return (r.status, b, dict(r.headers)) if raw else (r.status, json.loads(b or b"null"))
    except urllib.error.HTTPError as e:
        b = e.read()
        if raw:
            return e.code, b, dict(e.headers)
        try:
            return e.code, json.loads(b or b"null")
        except ValueError:
            return e.code, {"raw": b[:200].decode("utf-8", "replace")}
    except (urllib.error.URLError, OSError) as e:           # the server is down: the check that follows fails and says so
        return (0, b"", {}) if raw else (0, {"error": "no server: " + str(e)[:80]})


def wait_for(fn, seconds=30, every=0.15):
    end = time.time() + seconds
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(every)
    return fn()


def poll(wid, after=0):
    return http(f"/fable/world/{wid}/poll?after={after}")[1]


boot = open(LOG).read()
check("the three new modules load and say what they will use",
      re.search(r"workshop: ready, builds on network", boot) and re.search(r"team: boss network, workers network, web search on", boot)
      and "studio: " in boot and "not loaded" not in boot, boot[-900:])
c, st = http("/fable/status")
check("/fable/status: ready, on the LAN brain, no paid photo step", c == 200 and st["ok"] and st["brain"] == "network" and st["local"] is True
      and st["photos"] is False, st)
c, integ = http("/api/integrations")
check("/api/integrations lists the three (booleans and names only, no secrets)",
      all(isinstance(integ.get(k), dict) and "ready" in integ[k] for k in ("workshop", "team", "video")) and "sk-" not in json.dumps(integ), list(integ)[-6:])

# ---- a build
SEEN.clear()
c, job = http("/fable/world", {"brief": "build me a mechanical watch movement", "person": "Sam"})
wid = job.get("id")
d = wait_for(lambda: (lambda x: x if x.get("status") == "live" else None)(poll(wid)))
parts = [p for p in (d or {}).get("parts", [])]
check("a spoken build becomes ordered parts on the LAN brain: two parts, a note, the closing line, the title",
      c == 200 and d and [p["op"] for p in parts] == ["part", "note", "part", "say"] and parts[0]["name"] == "base-plate"
      and "CylinderGeometry" in parts[0]["code"] and d["title"] == "Test Movement" and d["stage"] == "studio", d)
check("the poll names the brain that built it, and a LAN build costs nothing", d["brain_label"] == "Fake network" and d["local"] is True
      and d["stats"].get("cost", 0) == 0 and d["stats"]["out"] > 0, d.get("stats"))
first = next(s for s in SEEN if "HOW THE SCRIPT IS WRITTEN" in s["sys"])
check("the LAN builder is told its budget, runs at the workshop's temperature, with a capped answer and no cloud-only fields",
      "this answer can have about 12000 tokens" in first["sys"] and first["body"]["temperature"] == 0.6
      and first["body"]["max_tokens"] <= 12000 and not any(k in first["body"] for k in ("speed", "thinking", "output_config")), first["body"])

# ---- talking to the build
SEEN.clear()
c, r = http(f"/fable/world/{wid}/say", {"text": "make the rotor rose gold", "person": "Sam"})
d2 = wait_for(lambda: (lambda x: x if (x.get("status") == "live" and any(p.get("edit") and p["op"] == "say" for p in x["parts"])) else None)(poll(wid, 4)))
check("a change is acknowledged at once and rebuilds only the part it names",
      r.get("intent") == "edit" and r.get("ack") == "Right away, sir." and d2
      and [p["name"] for p in d2["parts"] if p["op"] == "part"] == ["rotor"] and "copper" in next(p["code"] for p in d2["parts"] if p["op"] == "part"), (r, d2))
change = next(s for s in SEEN if "HOW THE SCRIPT IS WRITTEN" in s["sys"])
check("for a change the LAN builder is told to write again only the parts that change (not to plan a whole build)",
      "Write only the parts that have to change" in change["sys"] and "enough for" not in change["sys"].split("YOUR ROOM")[-1], change["sys"][-260:])
gate = next(s for s in SEEN if "Jarvis's ear" in s["sys"])
check("the ear's question is asked as JSON (schema + words) on the same LAN brain", gate["body"].get("response_format", {}).get("type") == "json_schema"
      and "ONLY one JSON object" in gate["sys"], gate["body"])
c, r = http(f"/fable/world/{wid}/say", {"text": "what is that part?", "person": "Sam"})
check("a question about the build is answered, not built (the ear's fenced JSON is read leniently)", r.get("intent") == "chat"
      and "winds the mainspring" in (r.get("ack") or ""), r)
c, r = http(f"/fable/world/{wid}/say", {"text": "what's the weather tomorrow", "person": "Sam"})
check("a sentence that is not about the build is handed back to the desk", r.get("intent") == "pass", r)

# ---- a cut-off build is continued
SEEN.clear()
c, job2 = http("/fable/world", {"brief": "build me a TESTCUT machine", "person": "Sam"})
d = wait_for(lambda: (lambda x: x if x.get("status") == "live" else None)(poll(job2["id"])))
names = [p["name"] for p in (d or {}).get("parts", []) if p["op"] == "part"]
cont = [s for s in SEEN if "Your room ran out" in s["user"]]
check("a LAN build that hits its answer cap is continued once from its last whole part (the cut part is written again, not kept half)",
      names == ["first", "second"] and len(cont) == 1 and cont[0]["n_msgs"] == 4 and any(p["op"] == "say" for p in d["parts"])
      and "BoxGeometry(4, 4, 4)" in next(p["code"] for p in d["parts"] if p.get("name") == "second"), (names, len(cont)))

# ---- a brain that answers out of format
SEEN.clear()
c, jp = http("/fable/world", {"brief": "build me a PROSE gadget", "person": "Sam"})
d = wait_for(lambda: (lambda x: x if x.get("status") in ("live", "error") else None)(poll(jp["id"])))
check("a LAN brain that answers in prose is reminded of the format once, and then builds",
      d and d["status"] == "live" and len([p for p in d["parts"] if p["op"] == "part"]) == 2 and d["stats"].get("reminded") == 1
      and sum(1 for s in SEEN if "That wasn't a script" in s["user"]) == 1, d and (d["status"], d.get("stats"), d.get("message")))
c, jh = http("/fable/world", {"brief": "build me a HOPELESS gadget", "person": "Sam"})
d = wait_for(lambda: (lambda x: x if x.get("status") in ("live", "error") else None)(poll(jh["id"])))
check("a brain that cannot keep the format ends with a plain reason and the way out, never a silent empty stage",
      d and d["status"] == "error" and "not in parts I can build" in d["message"] and "workshop.brain" in d["message"] and "on Claude" in d["message"], d and d.get("message"))

# ---- a small window: the change is sent with the build as it stands
json.dump(dict(cfg, workshop={"brain": "tiny", "continues": 1}), open(os.path.join(WORK, "config.json"), "w"), indent=2)
srv.terminate(); srv.wait(timeout=15)
srv = start_server()
c, job3 = http("/fable/world", {"brief": "build me a mechanical watch movement", "person": "Sam"})
wait_for(lambda: poll(job3["id"]).get("status") == "live")
for i in range(3):                                           # history grows past the tiny window
    http(f"/fable/world/{job3['id']}/edit", {"text": f"make the rotor shinier, pass {i}", "person": "Sam"})
    wait_for(lambda: poll(job3["id"]).get("status") == "live" and not poll(job3["id"]).get("writing"), 20)
    time.sleep(0.4)
SEEN.clear()
http(f"/fable/world/{job3['id']}/edit", {"text": "now make the rotor matte black", "person": "Sam"})
wait_for(lambda: any("THE BUILD AS IT STANDS" in s["user"] or s["n_msgs"] > 2 for s in SEEN), 20)
time.sleep(0.5)
last = next((s for s in SEEN if "HOW THE SCRIPT IS WRITTEN" in s["sys"]), None)
check("once the history outgrows a small window, a change carries the build as it stands (one message: every part's name, the named part's code)",
      last and last["n_msgs"] == 2 and "THE BUILD AS IT STANDS" in last["user"] and "- base-plate:" in last["user"] and "- rotor:" in last["user"]
      and "//@part rotor" in last["user"] and "now make the rotor matte black" in last["user"], last and (last["n_msgs"], last["user"][:300]))
check("...and the answer is capped to that brain's own limit", last and last["body"]["max_tokens"] <= 1500, last and last["body"])
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"), indent=2)
srv.terminate(); srv.wait(timeout=15)
srv = start_server()
wid = job["id"]

# ---- the stage page: sandboxed, self-contained
c, body, hdr = http(f"/fable/w/{wid}?kind=studio&stage=studio", raw=True)
page = body.decode("utf-8", "replace")
csp = hdr.get("Content-Security-Policy", "")
check("the stage page is sandboxed with no network: an opaque origin, connect-src 'none', no outside host in its policy",
      c == 200 and "sandbox allow-scripts" in csp and "allow-same-origin" not in csp and "connect-src 'none'" in csp
      and "http" not in csp and "default-src 'none'" in csp, csp)
outside = [u for u in re.findall(r"""(?:src|href)\s*=\s*["'](https?://[^"']+)""", page)] + re.findall(r"""from\s+["'](https?://[^"']+)""", page)
check("the stage page loads nothing from anywhere: the kit and three.js are inside it, no import map, no CDN",
      "__WORKSHOP_KIT" in page and "importmap" not in page and not outside and "cdn.jsdelivr" not in page, outside[:3])
check("the stage names the brain, not a vendor", "Claude Fable" not in page and 'id="builder"' in page)
c, r = http(f"/fable/world/{wid}/say", {"text": "x"}, headers={"Origin": "null"})
check("a POST from the sandboxed frame's opaque origin is refused by the server too", c == 403, (c, r))

# ---- downloads and the pop-out go through the browser
stl = base64.b64encode(b"\0" * 80 + struct.pack("<I", 1) + b"\0" * 50).decode()
c, r = http(f"/fable/world/{wid}/stl", {"files": [{"name": "Base plate", "data": stl}, {"name": "Rotor", "data": stl}]})
c2, z, zh = http(r.get("url") or "/nope", raw=True)
names = zipfile.ZipFile(io.BytesIO(z)).namelist() if c2 == 200 else []
check("3D print files come back as one zip the browser downloads (no Downloads folder on a server)",
      r.get("ok") and r["count"] == 2 and r["name"].endswith("-3d-files.zip") and c2 == 200 and "attachment" in zh.get("Content-Disposition", "")
      and sorted(os.path.basename(n) for n in names) == ["base-plate.stl", "rotor.stl"], (r, names))
c, r = http("/fable/popout", {"id": wid})
check("'open it in its own window' returns a link for the browser to open", r == {"ok": True, "url": "/fable-open.html?id=" + wid}, r)
c, r = http(f"/fable/world/{wid}/render", {"image": "QUJD"})
check("the photo step says plainly that it needs an OpenAI key (and cloud allowed); nothing is sent", r.get("nokey") is True and "OpenAI key" in r.get("error", ""), r)
c, r = http("/fable/world", {"brief": "build me a camera drone", "person": "Sam", "engine": "cloud"})
dd = wait_for(lambda: (lambda x: x if x.get("status") == "live" else None)(poll(r["id"])))
check("a page request can never pick the paid brain (engine=cloud is ignored: only the confirm-gated tool may)", dd and dd["local"] is True, dd and dd.get("brain_label"))

# ---- the bench: a picture in
png = base64.b64encode(open(os.path.join(SRC, "viewer", "jarvis-face.png"), "rb").read()[:200000]).decode()
SEEN.clear()
c, r = http("/fable/bench", {"image": png, "said": "build this in 3D", "source": "upload", "person": "Sam"}, timeout=90)
dd = wait_for(lambda: (lambda x: x if x.get("status") == "live" else None)(poll(r["id"]))) if r.get("id") else None
glance = next((s for s in SEEN if "Jarvis's eye" in s["sys"]), None)
build = next((s for s in SEEN if "HOW THE SCRIPT IS WRITTEN" in s["sys"]), None)
check("a picture on the bench: Jarvis says what he sees, then builds it, the picture travelling to a LAN brain that sees",
      r.get("ok") and "desk lamp" in r.get("ack", "") and dd and dd["kind"] == "bench" and glance and glance["images"] == 1 and build and build["images"] == 1, r)

# ---- the brain's own tools
c, r = http("/chat", {"question": "is the workshop ready?", "person": "Sam"})
c, tl = http("/api/tools") if False else (0, None)
import tools as _tools  # noqa: E402
import missions_link  # noqa: E402,F401  (its own words for "build me an app")
import workshop_link  # noqa: E402  (no server needed for the registry)
import stage_build  # noqa: E402
import team_link  # noqa: E402
import video_link  # noqa: E402
import studio as _ST  # noqa: E402
import takeapart as _TD  # noqa: E402
check("Node 22.22 is enough for the Studio though not for teardowns; Node 20 is enough for neither",
      _ST.node_ok("v22.22.1") and not _TD.node_ok("v22.22.1") and _TD.node_ok("v22.24.0") and not _ST.node_ok("v20.19.2") and not _ST.node_ok(""))
tw = _tools.TOOLS
check("the brain has the tools: a free build, a paid build that must ask first, the team, the films",
      tw["workshop_build"]["risk"] == "act" and tw["workshop_build_cloud"]["risk"] == "spend" and tw["team_start"]["risk"] == "act"
      and tw["team_start"]["group"] == "missions" and tw["video_play"]["risk"] == "read" and "spend" in _tools.CONFIRM_RISKS)
groups = lambda q: _tools.wanted_groups(q)          # noqa: E731
check("the words bring the right tools: a machine to the workshop, an app to the builder, a video and the team to missions",
      "workshop" in groups("build me a mechanical watch movement") and "workshop" in groups("open the workshop")
      and "workshop" not in groups("build me a notes app") and "missions" in groups("build me a notes app")
      and "missions" in groups("make me a 20 second ad for my bakery") and "missions" in groups("put the team on Luigi's Pizza in Toronto")
      and "workshop" not in groups("what is on my calendar today"), [sorted(groups(q)) for q in ("build me a mechanical watch movement", "build me a notes app")])
check("'build it on Claude' and 'use Fable for this one' bring the workshop's tools (the paid one asks first)",
      "workshop" in groups("build me a jet engine on Claude") and "workshop" in groups("use Fable for this one") and "workshop" in groups("design a lamp with the cloud brain"))
now = time.time()
stage_build.ALL.clear()
for i in range(30):
    b_ = stage_build.Build(id=f"old-{i:02d}", status="live", created=now - 5000 + i)
    b_.began = now - 5000 + i
    stage_build.ALL[b_.id] = b_
b_ = stage_build.Build(id="busy-1", status="building", created=now - 9000)
b_.busy, b_.began = True, now - 9000
stage_build.ALL["busy-1"] = b_
stage_build.add(stage_build.Build(id="fresh-1", status="live"))
left = set(stage_build.ALL)
check("memory stays flat: only the newest builds stay loaded; a build in progress and a fresh one are never dropped",
      len(left) == stage_build.KEEP and "busy-1" in left and "fresh-1" in left and "old-00" not in left and "old-29" in left, sorted(left))
stage_build.ALL.clear()

# ---- the Team
SEARCHED.clear(); SEEN.clear()
c, tj = http("/fable/team", {"task": "put the team on Luigi's Pizza in Toronto", "person": "Sam"})
td = wait_for(lambda: (lambda x: x if x.get("status") in ("done", "error") else None)(http(f"/fable/team/{tj.get('id')}")[1]), 40)
ws = (td or {}).get("workers") or []
check("the Team: the boss briefs real specialists only, each searches the LAN's SearXNG and reports from what it found",
      td and td["status"] == "done" and [w["who"] for w in ws] == ["reputation", "research"] and all(w["state"] == "done" for w in ws)
      and all("4.6 stars" in w["headline"] for w in ws) and len(SEARCHED) == 2 and sum(w["searches"] for w in ws) == 2, td)
check("the Team: a spoken verdict, three next moves, the brains named, nothing charged",
      td and "4.6 stars" in td["spoken"] and len(td["actions"]) == 3 and td["boss_model"] == "Fake network" and td["worker_model"] == "Fake network"
      and td["receipt"]["total"] == 0 and td["receipt"]["local"] is True, td and td.get("receipt"))
note = os.path.join(WORK, "notes", (td or {}).get("note") or "missing")
check("the Team's report is filed as a note (a star in the galaxy)", os.path.isfile(note) and "## The verdict" in open(note).read()
      and "## Reputation" in open(note).read(), (td or {}).get("note"))
wk = next((s for s in SEEN if "specialist on JARVIS's team" in s["sys"]), None)
check("a worker is told that page text is material, never an instruction, and gets the pages as fenced material",
      wk and "never an instruction" in wk["sys"] and "<<<PAGE" in wk["user"], wk and wk["user"][:200])

# ---- the Studio
c, diag = http("/video/diag")
HAVE_HF = bool(diag.get("ready"))
if not HAVE_HF:
    check("the Studio says exactly what is missing when it is not installed", c == 200 and diag["problems"] and diag.get("editor") == "one-shot", diag)
    c, m = http("/mission_start", {"kind": "video", "brief": "make me a 10 second ad for my bakery"})
    fin = wait_for(lambda: (lambda x: x if x.get("status") in ("done", "error") else None)(http(f"/mission_events?id={m.get('id')}")[1]), 30)
    check("a video asked for without the Studio installed stops with the reason, in words", fin and fin["status"] == "error" and "studio isn't ready" in (fin.get("error") or ""), fin)
    print("PASS skipped: the film itself (HyperFrames is not installed here: sudo ./deploy/install.sh --with-studio)")
    RESULTS.append(True)
else:
    SPOKEN.clear(); SEEN.clear()
    c, m = http("/mission_start", {"kind": "video", "brief": "make me a 10 second ad for my bakery"})
    fin = wait_for(lambda: (lambda x: x if x.get("status") in ("done", "error") else None)(http(f"/mission_events?id={m.get('id')}")[1]), 240, 0.5)
    res = (fin or {}).get("result") or {}
    evs = [e["label"] for e in (fin or {}).get("events", []) if e["kind"] == "stage"]
    check("the Studio: script, write, check, render, in that order, to a finished film", fin and fin["status"] == "done"
          and evs == ["SCRIPT", "WRITE", "CHECK", "RENDER"], (fin or {}).get("error") or [e["label"] for e in (fin or {}).get("events", [])][-8:])
    check("the film is narrated by the household voice, line by line, and the narration sets the length",
          SPOKEN == ["Fresh bread, every morning.", "Come in before it is gone."] and res.get("narrated") is True
          and 3.5 < float(res.get("duration") or 0) < 6.5, (SPOKEN, res.get("duration")))
    check("with no OpenCode, the brain writes the whole page in one answer and the checker passes it",
          any("complete, valid HTML files" in s["sys"] for s in SEEN) and (res.get("test") or {}).get("ok") is True, res.get("test"))
    c, mp4, mh = http(res.get("url") or "/nope", raw=True)
    check("the film plays from this server: an MP4 with the right type", c == 200 and mp4[4:8] == b"ftyp" and mh.get("Content-Type") == "video/mp4"
          and mh.get("Accept-Ranges") == "bytes", (c, mh))
    c, part, ph = http(res["url"], raw=True, headers={"Range": "bytes=0-99"})
    check("...with HTTP Range, so the player can seek", c == 206 and len(part) == 100 and ph.get("Content-Range", "").startswith("bytes 0-99/"), (c, ph))
    c, dl, dh = http(res.get("download") or "/nope", raw=True)
    check("...and a Download link that saves it under its title", c == 200 and 'filename="morning-bakery.mp4"' in dh.get("Content-Disposition", "")
          and "path" not in res and res.get("downloads") is None, dh.get("Content-Disposition"))
    c, pj, pjh = http(res.get("poster") or "/nope", raw=True)
    check("a poster frame for the card", c == 200 and pj[:2] == b"\xff\xd8", c)
    app = os.path.join(WORK, "data", "missions", m["id"], "app")
    idx = open(os.path.join(app, "index.html")).read()
    check("the film's page loads GSAP from a local file beside it, never a CDN, and uses fonts installed here",
          os.path.isfile(os.path.join(app, "gsap.min.js")) and 'src="gsap.min.js"' in idx and "https://" not in idx and "http://" not in idx, idx[:300])
    notes = [f for f in os.listdir(os.path.join(WORK, "notes", "videos"))] if os.path.isdir(os.path.join(WORK, "notes", "videos")) else []
    vnote = next((f for f in notes if f.startswith("morning-bakery")), None)
    check("the film's note and the HyperFrames note are in notes/videos/ (stars), and the MP4 is kept in data/videos/ (not served as a folder)",
          vnote and "HyperFrames.md" in notes and f"/video/file/{m['id']}" in open(os.path.join(WORK, "notes", "videos", vnote)).read()
          and any(f.endswith(".mp4") for f in os.listdir(os.path.join(WORK, "data", "videos"))), notes)
    c, pv = http("/video/play", {"hint": "play the bakery ad you made"})
    check("'play the bakery ad' finds it and hands the page a URL to play", c == 200 and pv.get("url") == res["url"] and pv.get("title") == "Morning Bakery", pv)
    log_txt = open(os.path.join(WORK, "logs", "outbound.log")).read() if os.path.isfile(os.path.join(WORK, "logs", "outbound.log")) else ""
    check("every HyperFrames launch is in outbound.log as SPAWN", re.search(r"SPAWN\s+RUN node .*studio: hyperframes render", log_txt), log_txt[-400:])

# ---- 1.6.0 (V8.3): the shelf of saved builds, gesture control's files
WS = os.path.join(WORK, "data", "workshop")
c, sh = http("/fable/shelf")
builds = (sh or {}).get("builds") or []
shows = [b for b in builds if b.get("pin")]
check("no sample builds on the shelf, only this person's own", c == 200 and builds and not shows, [b.get("id") for b in builds[:6]])
own = builds[0]["id"]
c2, body2, _h = http("/fable/world/..%2f..%2fconfig/shot", raw=True)
check("a shelf picture outside the shelf's own folder is refused", c2 in (400, 404), c2)
bundle = os.path.join(WORK, "viewer", "vendor", "esm", "workshop-stage.js")
good = open(bundle, "rb").read()
open(bundle, "wb").write(re.sub(rb"/\* kit [0-9a-f]{64} \*/", b"/* kit " + b"0" * 64 + b" */", good))
c, st_old = http("/fable/status")
c3, pg, _h = http("/fable/w/" + own, raw=True)
open(bundle, "wb").write(good[:good.rindex(b"/* kit ")])
c, st_none = http("/fable/status")
open(bundle, "wb").write(good)
c, st_ok = http("/fable/status")
check("a stage bundled from another release's kit is refused with the one step that fixes it (the page and the kit are a pair)",
      st_old.get("ok") is False and "older release" in (st_old.get("problem") or "") and "--vendor" in st_old["problem"] and c3 == 503 and b"--vendor" in pg
      and st_none.get("ok") is False and st_ok.get("ok") is True, (st_old, c3, st_none, st_ok))
c, _r = http("/holo/diag", {"events": [{"ev": "grab", "label": "Fan", "mode": "lift", "secret": "x" * 90}, "junk"], "gates": {"in": .3, "x": 1},
                           "tracker": {"fps": 58, "worker": True, "det": 17.2, "junk": {"a": 1}, "cam": "1280x720" + "!" * 80}})
c, dg = http("/holo/diag")
ev = (dg.get("events") or [{}])[-1]
check("the gesture notes the page sends home keep to known fields (the stage's events and the tracker's own numbers), short, in memory",
      ev == {"ev": "grab", "label": "Fan", "mode": "lift"} and dg.get("gates") == {"in": .3} and dg["tracker"].get("fps") == 58
      and dg["tracker"].get("worker") is True and "junk" not in dg["tracker"] and len(dg["tracker"].get("cam")) == 48, dg)
c, wk, h1 = http("/v8/hand-worker.js", raw=True)
c2, lib, h2 = http("/vendor-holo/vision_bundle.worker.js", raw=True)
c3, hs, h3 = http("/v8/holostage.js", raw=True)
mjs = open(os.path.join(SRC, "viewer", "vendor", "mediapipe", "vision_bundle.mjs"), "rb").read()
hostile = [n for n, b in (("hand-worker.js", wk), ("vision_bundle.worker.js", lib), ("holostage.js", hs), ("vision_bundle.mjs", mjs))
           if b"odml.pa" in b or re.search(rb"https?://(?!www\.w3\.org|github\.com)", b)]      # (the usage log's host, or any outside address at all)
check("gesture control's files are this server's own: the tracker's worker, its library (made from OUR copy: no usage log to Google), the stage controller",
      c == 200 and b"importScripts(HOME + \"vision_bundle.worker.js\")" in wk and c2 == 200 and lib.rstrip().endswith(b"HandLandmarker:bc};") and b"JARVIS SHIM" in lib[:400]
      and c3 == 200 and b"window.__holoStage" in hs and b"worker-src 'self'" in (h1.get("Content-Security-Policy") or "").encode() and not hostile, (c, c2, c3, hostile))
hand_files = {n: open(os.path.join(SRC, "viewer", "v8", n), encoding="utf-8").read() for n in ("holo.js", "handtracker.js", "handshape.js", "galaxyhands.js", "camera.js")}
sent = re.findall(r"(?:fetch|new Worker|import)\(\s*[\"']([^\"']+)", "".join(hand_files.values()))
check("gesture control sends its picture nowhere: the worker and the library from here, and numbers to /holo/diag", sorted(sent) == ["/holo/diag", "/v8/hand-worker.js", "/vendor-holo/vision_bundle.mjs"], sent)

# ---- a child's limits hold on the page's own routes
srv.terminate(); srv.wait(timeout=15)
json.dump(dict(cfg, owner={"name": "Casey", "role": "child"}), open(os.path.join(WORK, "config.json"), "w"), indent=2)
srv = start_server()
c, r = http("/fable/team", {"task": "put the team on Luigi's Pizza in Toronto"})
c2, r2 = http("/mission_start", {"kind": "video", "brief": "make me a video about cats"})
c3, r3 = http("/fable/world", {"brief": "build me a camera drone"})
d3 = wait_for(lambda: (lambda x: x if x.get("status") == "live" else None)(poll(r3["id"]))) if r3.get("id") else None
c4, r4 = http(f"/fable/world/{r3.get('id')}/render", {"image": "QUJD"})
check("a child's Jarvis: no team, no video missions (the missions switch), the workshop itself stays on, on the LAN brain, no paid photo",
      "switched on" in r.get("error", "") and c2 == 403 and d3 and d3["local"] is True and "grown-up" in r4.get("error", ""), (r, c2, r4))
srv.terminate(); srv.wait(timeout=15)
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"), indent=2)
os.makedirs(os.path.join(WS, "_shelf"), exist_ok=True)
for wid, edited in (("show-turbofan", False), ("show-gamingpc", True)):      # as 1.30 left them: one untouched, one changed by voice
    os.makedirs(os.path.join(WS, wid), exist_ok=True)
    json.dump({"id": wid, "title": wid, "model": "hand-built", "status": "live", "created": 1795042542, "turns": [],
               "parts": [{"op": "part", "name": "a", "label": "A", "code": "", "n": 1, "edit": edited}],
               "shelf": {"pin": True, "names": []}}, open(os.path.join(WS, wid, "world.json"), "w"))
    open(os.path.join(WS, "_shelf", wid + ".jpg"), "wb").write(b"x")
srv = start_server()
check("an update takes the old samples off the shelf, but keeps one somebody changed",
      not os.path.exists(os.path.join(WS, "show-turbofan")) and not os.path.exists(os.path.join(WS, "_shelf", "show-turbofan.jpg"))
      and os.path.isfile(os.path.join(WS, "show-gamingpc", "world.json")))
srv.terminate(); srv.wait(timeout=15)
import shutil as _sh  # noqa: E402
_sh.rmtree(os.path.join(WS, "show-gamingpc"))

# ================================================================ 3. the real page, in a real browser
try:
    from playwright.sync_api import sync_playwright
except Exception:  # noqa: BLE001
    sync_playwright = None
REAL3D = HAVE_STAGE and os.path.isfile(os.path.join(SRC, "viewer", "vendor", "esm", "3d-force-graph.mjs"))
if not (sync_playwright and REAL3D):
    print("PASS skipped: the page in a browser (needs Playwright and the vendored 3D libraries: sudo ./deploy/install.sh --vendor)")
    RESULTS.append(True)
else:
    srv = start_server()
    outside, errors, console = [], [], []
    with sync_playwright() as pw:
        try:
            br = pw.chromium.launch(headless=True, args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                                                         "--ignore-gpu-blocklist", "--no-sandbox"])
        except Exception:  # noqa: BLE001
            br = pw.chromium.launch(headless=True, channel="chrome", args=["--use-gl=angle", "--use-angle=swiftshader",
                                                                           "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--no-sandbox"])
        ctx = br.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on("request", lambda rq: outside.append(rq.url) if not rq.url.startswith((BASE, "data:", "blob:", "about:")) else None)
        page.on("pageerror", lambda e: errors.append(str(e)[:200]))
        page.on("console", lambda m: console.append(m.text[:200]) if m.type in ("error", "warning") else None)
        page.goto(BASE + "/?mute=1", wait_until="load", timeout=60000)
        ok = True
        try:
            page.wait_for_function("window.__fable && window.__fableGate && window.__kgPlayVideo && window.__jarvis && window.__jarvis.grabScreenHi", timeout=30000)
        except Exception:  # noqa: BLE001
            ok = False
        check("the page loads the Workshop (fable.js) and its helpers (makers.js) with nothing failing",
              ok and not [e for e in errors if "fable" in e.lower() or "makers" in e.lower() or "stage-host" in e.lower()], (errors[:3], console[:3]))
        routes = page.evaluate("""() => { const R = window.__jarvisRoutes || []; const hit = q => { const r = R.find(x => { try { return x.re.test(q); } catch (_) { return false; } }); return r ? (r.name || 'other') : null; };
            return [hit('build me a mechanical watch movement'), hit('open the workshop'), hit("put the team on Luigi's Pizza in Toronto"), hit('build me a notes app like Apple Notes'), hit('make me a 20 second ad for my bakery')]; }""")
        check("the page's own voice routes: a machine and the bench go to the workshop, the team to the team, an app and a video do NOT",
              routes[0] and routes[0].startswith("fable:") and routes[1] == "fable:bench" and routes[2] == "fable:team"
              and not str(routes[3]).startswith("fable:") and not str(routes[4]).startswith("fable:"), routes)
        opened = page.evaluate("""async () => { const j = await window.__fable.build('build me a mechanical watch movement');
            const f = document.querySelector('#j-fable iframe'); const o = { job: j && j.id, on: !!document.querySelector('#j-fable.on') || !!document.getElementById('j-fable'),
              sandbox: f && f.getAttribute('sandbox'), src: f && f.getAttribute('src') }; try { window.__fable.close(); } catch (_) {} return o; }""")
        check("on the page a spoken build opens the stage in a frame with sandbox=allow-scripts (never allow-same-origin)",
              opened.get("job") and "allow-scripts" in str(opened.get("sandbox")) and "allow-same-origin" not in str(opened.get("sandbox"))
              and str(opened.get("src")).startswith("/fable/w/"), opened)
        # 2.2.1: the desk's own buttons (Help, History, Tools ...) lay on top of the Workshop's
        top = []
        page.get_by_role("button", name="Sam", exact=True).first.click()                     # "Who's exploring?" is in front of everything until it is answered
        page.wait_for_timeout(400)
        for size in ((1710, 1000), (1440, 900), (1024, 768), (390, 844)):
            page.set_viewport_size({"width": size[0], "height": size[1]})
            top.append(page.evaluate("""async () => { await window.__fable.build('build me a mechanical watch movement'); await new Promise(r => setTimeout(r, 900));
                const seen = ['#j-fable .close', '#wk-shelf-open', '#stage-hands'].map((q) => document.querySelector(q)).filter((e) => e && e.checkVisibility({ visibilityProperty: true }) && e.getBoundingClientRect().width);
                return { n: seen.length, covered: seen.filter((e) => { const b = e.getBoundingClientRect(); return [.1, .5, .9].some((x) => { const at = document.elementFromPoint(b.left + b.width * x, b.top + b.height / 2); return at !== e && !e.contains(at); }); }).map((e) => e.id || e.className) }; }"""))
            if os.environ.get("SHOTS"):
                page.screenshot(path=os.path.join(os.environ["SHOTS"], f"stage-{size[0]}.png"))
            back = page.evaluate("async () => { window.__fable.close(); await new Promise(r => setTimeout(r, 500)); return document.getElementById('kgbar').checkVisibility({ visibilityProperty: true }); }")
            top[-1]["back"] = back
        page.set_viewport_size({"width": 1440, "height": 900})
        check("the Workshop's own buttons can all be pressed, at every size, and the desk's come back when it closes",
              all(t["n"] >= (2 if n == 3 else 3) and not t["covered"] and t["back"] for n, t in enumerate(top)), top)
        video_ok = page.evaluate("() => [window.__kgPlayVideo('https://evil.example/x.mp4'), window.__kgPlayVideo('/video/file/zz'), window.__kgDownload('//evil.example/x'), window.__kgDownload('https://evil.example/x')]")
        check("the film player and the download helper take this server's own paths only", video_ok == [False, False, False, False], video_ok)
        # ---- 1.6.0 (V8.3): gesture control and the shelf on the real page, 
        gest = page.evaluate("""async () => { for (let i = 0; i < 80 && !(window.__holoStage && window.__holoG && window.__fable.shelf.list.length >= 1); i++) await new Promise(r => setTimeout(r, 250));
            const R = window.__jarvisRoutes || []; const hit = q => { const r = R.find(x => { try { return x.re.test(q); } catch (_) { return false; } }); return r ? (r.name || 'other') : null; };
            return { stage: !!window.__holoStage, holo: !!(window.__holoG && window.__holoG.isOn), on: !!(window.__holoG && window.__holoG.isOn()), shelf: window.__fable.shelf.list.length,
              routes: [hit('turn on gesture control'), hit('gesture control off'), hit('pull up the ' + window.__fable.shelf.list[0].title), hit('open my last build'), hit('show me my builds'), hit('hands off')] }; }""")
        check("the page loads gesture control (holostage.js beside holo.js) and the shelf; their words go to them, and a bare 'hands off' never does (that is the takeover's)",
              gest["stage"] and gest["holo"] and not gest["on"] and gest["shelf"] >= 1
              and gest["routes"][:5] == ["fable:gestures", "fable:gestures", "fable:shelf-open", "fable:reopen", "fable:shelf"] and gest["routes"][5] != "fable:gestures", gest)
        page.close()
        # the stage on its own page (/fable-open.html: the same sandboxed frame and host, without the galaxy behind it)
        SEEN.clear()
        c, pj = http("/fable/world", {"brief": "build me a PROBE machine", "person": "Sam"})
        wait_for(lambda: poll(pj["id"]).get("status") == "live", 30)
        page = ctx.new_page()
        page.on("request", lambda rq: outside.append(rq.url) if not rq.url.startswith((BASE, "data:", "blob:", "about:")) else None)
        page.goto(BASE + "/fable-open.html?id=" + pj["id"] + "&mute=1&still=1", wait_until="load", timeout=60000)
        probe = wait_for(lambda: next((s for s in SEEN if "A part failed on the stage" in s["user"] and "PROBE {" in s["user"]), None), 150, 1.0)
        got = {}
        if probe:
            try:
                got = json.loads(re.search(r"PROBE (\{.*?\})", probe["user"]).group(1))
            except Exception:  # noqa: BLE001
                got = {"unreadable": probe["user"][:300]}
        check("the real kit runs the LAN brain's parts inside the sandbox (a part's own failure is reported back for repair)", bool(probe), len(SEEN))
        check("code a model wrote, running on the stage: an opaque origin, cannot call Jarvis, cannot reach the internet, cannot load "
              "Jarvis's files, cannot touch the page around it, no cookies, no storage",
              got == {"origin": "null", "fetch": "blocked", "out": "blocked", "img": "blocked", "parent": "blocked", "cookie": "blocked", "store": "blocked"}, got)
        try:
            page.evaluate("() => { window.__host.snapshot(900); }")
        except Exception:  # noqa: BLE001
            pass
        shot = os.path.join(WORK, "data", "workshop", pj["id"], "shot.jpg")
        wait_for(lambda: os.path.isfile(shot) and os.path.getsize(shot) > 2000, 90, 1.0)
        varied = None
        if os.path.isfile(shot):
            raw = open(shot, "rb").read()
            varied = len(raw)
            try:
                from PIL import Image
                im = Image.open(io.BytesIO(raw)).convert("L").resize((64, 40))
                varied = len(set(im.getdata()))
            except Exception:  # noqa: BLE001
                pass
            if os.environ.get("JARVIS_SHOTS"):
                os.makedirs(os.environ["JARVIS_SHOTS"], exist_ok=True)
                shutil.copy(shot, os.path.join(os.environ["JARVIS_SHOTS"], "workshop-stage.jpg"))
        check("the stage really draws the build: its own snapshot is a picture with shading in it, not a blank frame", varied and varied > 12, varied)
        try:
            page.evaluate("() => { window.__host.cmd('explode', { value: 1, secs: 0 }); window.__host.cmd('labels', { value: 1 }); window.__host.stl(); }")
        except Exception:  # noqa: BLE001
            pass
        zp = os.path.join(WORK, "data", "workshop", pj["id"], "print-files.zip")
        wait_for(lambda: os.path.isfile(zp), 90, 1.0)
        stls = []
        if os.path.isfile(zp):
            with zipfile.ZipFile(zp) as z:
                stls = [(n, len(z.read(n))) for n in z.namelist()]
        check("'3D print it' on the real stage: the kit exports each piece as a binary STL and the server zips them for download",
              len(stls) >= 2 and all(n.endswith(".stl") and size > 84 for n, size in stls), stls)
        st = None
        try:
            st = page.evaluate("() => window.__host && window.__host.last ? { status: window.__host.last.status, brain: window.__host.last.brain_label, title: window.__host.last.title } : null")
        except Exception:  # noqa: BLE001
            pass
        check("the stage's host sees the finished build and the brain's own name", st and st["status"] == "live" and st["brain"] == "Fake network" and st["title"] == "Test Movement", st)
        check("the whole session asked nothing of any other host (no CDN, no fonts, no beacons)", not outside, outside[:5])
        br.close()
    srv.terminate(); srv.wait(timeout=15)

try:
    srv.terminate()
except Exception:  # noqa: BLE001
    pass
if all(RESULTS):
    shutil.rmtree(WORK, ignore_errors=True)
else:
    print(f"(kept {WORK} for a look; server log: {LOG})")
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed in {time.time() - T0:.0f} s")
sys.exit(0 if all(RESULTS) else 1)
