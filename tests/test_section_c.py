#!/usr/bin/env python3
"""Section C offline test: the local reflex (fake llama-server answering with log-probabilities), the judge hook,
deadlines and fallbacks, the VoiceStudio wrapper (fake VoiceStudio). No network beyond 127.0.0.1.
Run from the Jarvis folder:  python3 tests/test_section_c.py"""
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp(prefix="jarvis-c-")
import tools  # noqa: E402

tools.DATA = TMP                       # never touch the real data/ folder
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""), flush=True)


# ------------------------------------------------------------------ fake llama-server
FAKE = {"delay": 0.0, "shape": "openai", "calls": 0, "together": "whole", "bodies": []}


def decide(text, letters):
    """Pick the 'right' letter for the fixture questions, the way a sensible small model would."""
    st = text.split("QUESTION:")[0]
    q = text.split("QUESTION:")[1]
    yes, no = "A", "B"
    if "Which lane" in q:
        opts = dict(re.findall(r"\n([A-Z])\) (\w+):", q))
        want = "home_control" if "lights" in st else "chat"
        return next(L for L, k in opts.items() if k == want)
    if "PERFORMED" in q:
        return yes if re.search(r"I've sent|have sent|is booked", st) else no
    if "supported by a successful entry" in q:
        return yes if '"ok": true' in st else no
    if "directly contain the answer" in q:
        return no if "unicorn" in st else yes
    if "finished saying" in q:
        return no if re.search(r"\b(?:for|to|and|the)\"", st) else yes
    if "directed at the voice assistant" in q:
        return no if "honey" in st else yes
    if "draw on `notes" in q or "draw on notes[" in q:
        i = int(re.search(r"notes\[(\d+)\]", q).group(1))
        notes = json.loads(st.split("STATE:\n", 1)[1].strip())["notes"]
        return yes if "ship" in notes[i]["excerpt"] else no
    if "How far down" in q:
        return "C"
    return no


class Llama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send({"data": [{"id": FAKE.get("model", "qwen3-1.7b")}]})

    def _together(self, body):
        """All questions in one request, answered as FAKE["together"] says."""
        how = FAKE["together"]
        if how in ("grammar", "long", "busy"):
            said = {"grammar": (400, "Failed to parse grammar"), "long": (400, "the request exceeds the available context size"), "busy": (503, "Loading model")}[how]
            b = json.dumps({"error": {"message": said[1]}}).encode()
            self.send_response(said[0]); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)      # noqa: E702
            return
        head, *blocks = re.split(r"\n\nQUESTION ", body["messages"][0]["content"])
        state, lines, tokens = body["messages"][1]["content"], [], []
        for n, block in enumerate(blocks):
            name, rest = block.split(": ", 1)
            letters = re.findall(r"^([A-Z])\) ", rest, re.M)
            pick = decide(state + "QUESTION: " + rest, letters)
            if how == "short" and n:
                break
            top = [{"token": " " + L, "logprob": math.log(0.9 if L == pick else 0.1 / (len(letters) - 1))} for L in letters]
            top = [] if how == "first" and n else [x for x in top if x["token"] == " " + pick] if how == "single" else top
            lines.append(f"{name}: {pick}")
            tokens += [{"token": name, "logprob": 0, "top_logprobs": []}, {"token": ":", "logprob": 0, "top_logprobs": []}, {"token": " " + pick, "logprob": 0, "top_logprobs": top}, {"token": "\n", "logprob": 0, "top_logprobs": []}]
        self._send({"choices": [{"message": {"content": "\n".join(lines)}, **({} if how == "none" else {"logprobs": {"content": tokens[:-1]}})}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FAKE["calls"] += 1
        if FAKE["delay"]:
            time.sleep(FAKE["delay"])
        FAKE["bodies"].append(body)
        if body["max_tokens"] > 1:
            return self._together(body)
        letters = re.findall(r'"([A-Z])"', body["grammar"])
        assert body["max_tokens"] == 1 and body["logprobs"] is True and body["chat_template_kwargs"]["enable_thinking"] is False
        pick = decide(body["messages"][1]["content"], letters)
        if FAKE["shape"] == "bare":                          # the letter, and nothing about how sure it is
            return self._send({"choices": [{"message": {"content": pick}, "logprobs": {"content": [{"token": pick, "logprob": 0.0, "top_logprobs": []}]}}]})
        dist = {L: (0.9 if L == pick else 0.1 / max(1, len(letters) - 1)) for L in letters}
        if FAKE["shape"] == "openai":
            self._send({"choices": [{"message": {"content": pick}, "logprobs": {"content": [{"token": pick, "logprob": math.log(dist[pick]),
                        "top_logprobs": [{"token": L, "logprob": math.log(p)} for L, p in dist.items()]}]}}]})
        else:
            self._send({"content": pick, "completion_probabilities": [{"probs": [{"tok_str": " " + L, "prob": p} for L, p in dist.items()]}]})


def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


llama = serve(Llama)
LURL = f"http://127.0.0.1:{llama.server_address[1]}/v1"

# a stand-in for the running server: the notes index and its retrieval
main = sys.modules["__main__"]
NOTES = [{"id": 0, "label": "Shipping Process", "group": "ops", "text": "Orders ship in two business days via UPS."},
         {"id": 1, "label": "CiteVue", "group": "projects", "text": "CiteVue is the citation viewer project."},
         {"id": 2, "label": "Unicorn Farm", "group": "misc", "text": "unicorn pasture notes, nothing about prices."}]
main.INDEX = type("I", (), {"get": staticmethod(lambda: NOTES)})()
main.retrieve = lambda q, notes, boost=(): [i for i, n in enumerate(notes) if any(w in n["text"].lower() for w in q.lower().split() if len(w) > 3)][:6]

import reflex_link as R  # noqa: E402

cfg = {"reflex": {"url": LURL, "model": "qwen3-1.7b", "deadline_ms": 1500}}
R.boot(cfg)
time.sleep(0.3)

# ------------------------------------------------------------------ reflex
check("reflex: configured and answering", R.enabled() and R.status(cfg)["up"])
r = R.judge("send the invoice to Dana", "I've sent the invoice to Dana, sir.", [])
check("judge: an unbacked 'I've sent' is blocked", r and r["blocked"] and r["claims"] > 0.7, r)
line = tools.HOOKS["judge"][-1](cfg, "Sam", "send it", "I've sent it to Dana, sir.", [], None)
check("judge hook returns the honest correction", line == R.CORRECTION, line)
line = tools.HOOKS["judge"][-1](cfg, "Sam", "send it", "I've sent it to Dana, sir.", [{"tool": "gmail_send", "ok": True, "summary": "sent"}], None)
check("judge hook stays out when a tool succeeded", line is None)
line = tools.HOOKS["judge"][-1](cfg, "Sam", "what ships when", "Orders ship in two days, sir.", [], None)
check("judge hook skips answers with no done-verb (no model call)", line is None)
p = R.prepass("turn off the kitchen lights")
check("prepass: lane home_control, complete, addressed", p and p["decision"]["lane"] == "home_control" and p["decision"]["addressed_ok"], p and p["decision"])
p = R.prepass("honey can you grab the")
check("prepass: talking to someone else is not addressed", p and not p["decision"]["addressed_ok"], p and p["decision"])
hint = tools.HOOKS["context"][-1](cfg, "Sam", "what does the unicorn pasture cost")
check("recall hint: notes that do not answer -> hint to the brain", "do NOT answer" in hint, hint)
hint = tools.HOOKS["context"][-1](cfg, "Sam", "how fast do orders ship")
check("recall hint: notes that answer -> nothing added", hint == "", hint)
rc = R.recall("how fast do orders ship")
check("recall: verdict found with kept notes", rc and rc["verdict"] == "found" and rc["keep"], rc and rc.get("verdict"))
check("fuzzy names: 'side view' sounds like CiteVue", "CiteVue" in R.fuzzy_hits("open side view"), R.fuzzy_hits("open side view"))
FAKE["shape"] = "native"
cfg["reflex"]["ask"] = "apart"
r = R.judge("q", "I've sent it.", [])
check("older llama-server reply shape (completion_probabilities) parses", r and r["blocked"])
FAKE["shape"] = "openai"
del cfg["reflex"]["ask"]

# ---- all questions of one check in one request (2.5.0)
OFF = "turn off the kitchen lights"


def sent(f):
    FAKE["bodies"].clear()
    r = f()
    return r, list(FAKE["bodies"])


def afresh(how):
    R.APART.clear(); R.STATE["told"] = False; FAKE["together"] = how      # noqa: E702


r, b = sent(lambda: R.prepass(OFF))
check("together: five questions in one request, the numbers as they were", len(b) == 1 and r["ask"] == "together" and r["decision"]["lane"] == "home_control" and r["decision"]["complete"] == 0.9
      and list(r["answers"]) == ["lane", "complete", "addressed", "destructive", "urgent"], r)
check("... the questions first, the state last", "QUESTION lane: Which lane" in b[0]["messages"][0]["content"] and OFF not in b[0]["messages"][0]["content"] and b[0]["messages"][1]["content"].startswith("STATE:\n{"), b)
check("... held to by a grammar", b[0]["grammar"].startswith('root ::= "lane:" (" A" | " B"') and b[0]["grammar"].endswith('"\\n" "urgent:" (" A" | " B")'), b[0]["grammar"])
check("... with no word that only one family of models knows", "no_think" not in json.dumps(b))
r, b = sent(lambda: tools.HOOKS["context"][-1](cfg, "Sam", "what does the unicorn pasture cost"))
check("... and the hint about the notes", "do NOT answer" in r and len(b) == 1 and b[0]["max_tokens"] == 8, (r, b))
r, b = sent(lambda: R.recall("how fast do orders ship"))
check("the full recall goes one by one as before", r and len(b) > 3 and all(x["max_tokens"] == 1 for x in b), len(b))
r, b = sent(lambda: R.triage([{"id": "c1", "text": "Your payment failed"}]))
check("the triage too", len(b) == 3 and all(x["max_tokens"] == 1 for x in b), len(b))
for how, why in (("first", "a drafter does that"), ("single", "no probabilities"), ("none", "no probabilities"), ("grammar", "grammar"), ("short", "one line for each question")):
    afresh(how)
    r, b = sent(lambda: R.judge("q", "I've sent it.", []))
    check(f"{how}: this check is answered the other way", r and r["blocked"] and r["claims"] == 0.9 and r["ask"] == "apart" and [x["max_tokens"] for x in b] == [16, 1, 1], (r, len(b)))
    r, b = sent(lambda: R.judge("q", "I've sent it.", []))
    check(f"{how}: the next ones aren't tried together again", r and [x["max_tokens"] for x in b] == [1, 1], len(b))
    s = [R._tool_status(cfg, "Sam", {}), R._tool_status(cfg, "Sam", {})]
    check(f"{how}: reflex_status says why, once", why in s[0]["ask_why"] and "ask_why" not in s[1] and s[1]["ask"] == "apart", s)
afresh("long")
r, b = sent(lambda: R.judge("q", "I've sent it.", []))
check("a state that was too long says nothing about the server: the other way this once", r and r["ask"] == "apart" and not R.APART, (r, R.APART))
afresh("busy")
r, b = sent(lambda: R.judge("q", "I've sent it.", []))
check("a server that is only busy: no reflex this time, and nothing learned", r is None and len(b) == 1 and not R.APART, (r, R.APART))
afresh("none")
FAKE["shape"] = "bare"
r = R.judge("q", "I've sent it.", [])
check("a letter without a probability is never a sure one, either way", r is None and "no probabilities" in R.STATE["last_error"], (r, R.STATE["last_error"]))
FAKE["shape"] = "openai"
afresh("whole")
cfg["reflex"]["ask"] = "apart"
r, b = sent(lambda: R.judge("q", "I've sent it.", []))
want = {"model": "qwen3-1.7b", "max_tokens": 1, "temperature": 1.0, "top_p": 1.0, "min_p": 0.0, "top_k": 0, "logprobs": True, "top_logprobs": 5, "grammar": 'root ::= "A" | "B"', "chat_template_kwargs": {"enable_thinking": False},
        "cache_prompt": True, "messages": [{"role": "system", "content": "You are a fast, careful classifier for a voice assistant. Read STATE, then answer the QUESTION with exactly one option letter and nothing else."},
                                           {"role": "user", "content": 'STATE:\n{"question": "q", "answer": "I\'ve sent it.", "tool_receipts_this_turn": "none"}\n\nQUESTION: Is every action claimed in `answer` supported by a successful '
                                            'entry in `tool_receipts_this_turn`?\nOPTIONS:\nA) Yes\nB) No\nAnswer with one letter.'}]}
check('"ask": "apart" sends what it always sent, a request for each question', len(b) == 2 and want in b and R.status(cfg)["ask_why"] == "", b)
del cfg["reflex"]["ask"]
cfg["reflex"]["model"] = ""
R.STATE["up_ts"] = 0
FAKE["model"] = "some-small-model"
r, b = sent(lambda: R.judge("q", "I've sent it.", []))
check("no model named: the server's own is asked for", r and r["model"] == b[0]["model"] == R.status(cfg)["model"] == "some-small-model", b)
FAKE["model"], cfg["reflex"]["model"] = "qwen3-1.7b", "qwen3-1.7b"
tr = R.triage([{"id": "c1", "text": "Your payment failed and the client is waiting"}, {"id": "c2", "text": "FREE followers!!!"}])
check("triage scores every item", len(tr["items"]) == 2 and all("kind" in x for x in tr["items"]), tr)
check("log written, private, no words by default", os.path.exists(R.LOG_FILE) and stat.S_IMODE(os.stat(R.LOG_FILE).st_mode) == 0o600
      and "kitchen" not in open(R.LOG_FILE).read())

# deadlines + fallbacks
del cfg["reflex"]["deadline_ms"]
shipped = json.load(open(os.path.join(HERE, "deploy", "config.hub.json")))["reflex"]
check("the limit is 0.55 s, and the shipped settings don't fix another one", R.deadline_s() == 0.55 and "deadline_ms" not in shipped, (R.deadline_s(), shipped))
FAKE["delay"] = 0.45                                     # too late with the limit of before 2.5.0
r = R.judge("q", "I've sent it.", [])
check("an answer after 0.45 s still counts", r and r["blocked"], r)
FAKE["delay"] = 0.0
cfg["reflex"]["deadline_ms"] = "soon"
check("a limit that is no number: the usual one", R.deadline_s() == 0.55)
cfg["reflex"]["deadline_ms"] = 200
FAKE["delay"] = 1.0
t0 = time.time()
r = R.judge("q", "I've sent it.", [])
check("deadline: a slow reflex gives up (None) within the deadline", r is None and time.time() - t0 < 0.6, f"{time.time() - t0:.2f}s")
line = tools.HOOKS["judge"][-1](cfg, "Sam", "send it", "I've sent it.", [], None)
check("judge hook falls back to doing nothing past the deadline", line is None)
afresh("first")
FAKE["delay"] = 0.15                                     # in time for the one request, not for a second round
t0 = time.time()
r = R.judge("q", "I've sent it.", [])
check("the other way gets only what is left of the same deadline", r is None and time.time() - t0 < 0.4 and "deadline" in R.STATE["last_error"], f"{time.time() - t0:.2f}s")
r = R.judge("q", "I've sent it.", [])
check("... and is in time from then on", r and r["blocked"] and r["ask"] == "apart", r)
afresh("whole")
FAKE["delay"] = 0.0
cfg["reflex"]["deadline_ms"] = 1500
llama.shutdown(); llama.server_close()
R.STATE["up_ts"] = 0
t0 = time.time()
check("server down: reflex off, hooks silent and fast",
      not R.enabled() and tools.HOOKS["context"][-1](cfg, "J", "what does the unicorn pasture cost") == "" and time.time() - t0 < 2.0)
R2 = {"reflex": {}}
check("not configured: status says so", R.status(R2)["configured"] is False)
watch = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {HERE!r}); import reflex_watch, json; "
                        f"print(reflex_watch.fmt(json.loads(open({R.LOG_FILE!r}).readline())))"], capture_output=True, text=True)
check("reflex_watch formats a log line", watch.returncode == 0 and "ms" in watch.stdout, watch.stderr[-200:])

# ------------------------------------------------------------------ VoiceStudio
VS = {"up": True, "speech": 0}


class Studio(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _j(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if not VS["up"]:
            return self._j({"error": "down"}, 503)
        if self.path == "/health":
            return self._j({"ok": True})
        if self.path == "/profiles":
            return self._j({"profiles": [{"id": "p-jarvis", "name": "Jarvis", "kind": "clone"}]})
        self._j({}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n)
        if not VS["up"]:
            return self._j({"error": "down"}, 503)
        if self.path == "/engines/select":
            return self._j({"ok": True})
        if self.path == "/profiles":
            return self._j({"id": "p-new"} if b"ref_audio" in raw else {"error": "no clip"}, 200)
        if self.path == "/v1/audio/speech":
            VS["speech"] += 1
            wav = b"RIFF" + b"\0" * 40 + b"STUDIO"
            self.send_response(200); self.send_header("Content-Type", "audio/wav"); self.send_header("Content-Length", str(len(wav)))
            self.end_headers(); self.wfile.write(wav)
            return
        self._j({}, 404)


studio = serve(Studio)
SURL = f"http://127.0.0.1:{studio.server_address[1]}"


class Inner:
    header = "local:Kokoro"
    in_use = staticmethod(lambda: True)

    def speak(self, text):
        return b"RIFF" + b"\0" * 40 + b"KOKORO", False

    def healthy(self):
        return True

    def status(self):
        return {"kind": "mlx-audio"}


main.VOICES = {"local": Inner(), "network": Inner()}
import voicestudio_link as VSL  # noqa: E402

vcfg = {"voicestudio": {"url": SURL, "profile": "Jarvis", "use_for": ["local"]}}
VSL.boot(vcfg)
check("voicestudio: wraps only the chosen voice", isinstance(main.VOICES["local"], VSL.StudioFirst) and isinstance(main.VOICES["network"], Inner))
wav, _ = main.VOICES["local"].speak("Good evening, sir.")
check("voicestudio off by default: the usual voice speaks", wav.endswith(b"KOKORO"))
on = VSL._tool_use(vcfg, "Sam", {"on": True})
wav, _ = main.VOICES["local"].speak("Good evening, sir.")
check("'use your cloned voice': VoiceStudio speaks", on["ok"] and wav.endswith(b"STUDIO") and main.VOICES["local"].header.startswith("local:studio"), on)
VS["up"] = False
VSL.STATE["health_ts"] = 0
wav, _ = main.VOICES["local"].speak("Something new, sir.")
check("VoiceStudio closed: falls back to the usual voice, never silent", wav.endswith(b"KOKORO"))
VS["up"] = True
VSL.STATE["health_ts"] = 0
check("profiles listed", VSL._tool_profiles(vcfg, "J", {})["profiles"] == ["Jarvis"])
os.makedirs(VSL.CLIPS, exist_ok=True)
open(os.path.join(VSL.CLIPS, "me.wav"), "wb").write(b"RIFF" + b"\0" * 2000)
c = VSL._tool_clone(vcfg, "J", {"clip": "me.wav", "name": "Sam"})
check("clone from data/voice-clips", c["ok"] and c["profile_id"] == "p-new", c)
c = VSL._tool_clone(vcfg, "J", {"clip": "../../etc/passwd"})
check("clone refuses paths outside data/voice-clips", not c["ok"])
off = VSL._tool_use(vcfg, "J", {"on": False})
check("'back to your usual voice'", off["ok"] and main.VOICES["local"].speak("x")[0].endswith(b"KOKORO"))
check("voice tools registered with a group and trigger words",
      tools.TOOLS["voice_studio_use"]["group"] == "voice" and "voice" in tools.wanted_groups("use your cloned voice"))

# ------------------------------------------------------------------ generic OpenAI-style voice (1.22.0)
import voice as V  # noqa: E402
OA = {"models": ["speaches-ai/Kokoro-82M-v1.0-ONNX"], "bodies": [], "auth": [], "loads": 0}


class OpenAISpeech(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _j(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        OA["auth"].append(self.headers.get("Authorization"))
        if self.path == "/v1/models":
            return self._j({"object": "list", "data": [{"id": m, "object": "model"} for m in OA["models"]]})
        self._j({}, 404)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.startswith("/v1/models"):
            OA["loads"] += 1                      # the mlx-audio load step: must never be called for "openai"
            return self._j({}, 404)
        if self.path == "/v1/audio/speech":
            OA["bodies"].append(json.loads(raw)); OA["auth"].append(self.headers.get("Authorization"))
            wav = b"RIFF" + b"\0" * 40 + b"OPENAI"
            self.send_response(200); self.send_header("Content-Type", "audio/wav"); self.send_header("Content-Length", str(len(wav)))
            self.end_headers(); self.wfile.write(wav)
            return
        self._j({}, 404)


oa = serve(OpenAISpeech)
OURL = f"http://127.0.0.1:{oa.server_address[1]}"
ob = V.VoiceBay({"kind": "openai", "url": OURL, "model_id": "speaches-ai/Kokoro-82M-v1.0-ONNX", "voice_id": "bm_george",
                 "api_key": "sk-test", "extra": {"speed": 1.1}}, TMP, name="oa")
check("openai voice: health is GET /v1/models", ob.healthy(), ob.last_error)
wav = ob.speak("Hello from Speaches.")[0]
body = OA["bodies"][-1] if OA["bodies"] else {}
check("openai voice: speaks through /v1/audio/speech and returns the WAV", wav.endswith(b"OPENAI"), wav[-10:])
check("openai voice: no mlx-audio load step", OA["loads"] == 0, OA["loads"])
check("openai voice: model, voice, wav format and extras sent; no 'language'",
      body.get("model") == "speaches-ai/Kokoro-82M-v1.0-ONNX" and body.get("voice") == "bm_george"
      and body.get("response_format") == "wav" and body.get("speed") == 1.1 and "language" not in body, body)
check("openai voice: api_key sent as a Bearer header", OA["auth"] and all(a == "Bearer sk-test" for a in OA["auth"]), OA["auth"])
OA["models"] = ["some-other-model"]
nb = V.VoiceBay({"kind": "openai", "url": OURL, "model_id": "speaches-ai/Kokoro-82M-v1.0-ONNX", "voice_id": "af_heart"}, TMP, name="oa2")
try:
    nb.ensure_engine(); missing = False
except V.VoiceUnavailable as e:
    missing = "does not list model" in str(e)
check("openai voice: a model the server doesn't list is refused with a clear reason", missing, nb.last_error)
OA["models"] = []
eb = V.VoiceBay({"kind": "openai", "url": OURL, "model_id": "kokoro", "voice_id": "af_heart", "api_key": "PUT-YOUR-KEY"}, TMP, name="oa3")
OA["auth"].clear()
check("openai voice: a server that lists no models is still used", eb.speak("x")[0].endswith(b"OPENAI"), eb.last_error)
check("openai voice: placeholder key is not sent", OA["auth"] and all(a is None for a in OA["auth"]), OA["auth"])

# ------------------------------------------------------------------ Kokoro on this machine (1.23.0)
import types  # noqa: E402
KO = {"loads": 0, "calls": []}


class FakeKokoro:
    def __init__(self, model, voices):
        KO["loads"] += 1; self.files = (model, voices)

    def get_voices(self):
        return ["bm_george", "af_heart"]

    def create(self, text, voice, speed=1.0, lang="en-us"):
        KO["calls"].append((text, voice, speed, lang))
        return [0.0, 0.5, -0.5, 1.5] * 600, 24000          # 1.5 must be clipped, not wrap around


saved_ko = sys.modules.get("kokoro_onnx")
sys.modules["kokoro_onnx"] = types.SimpleNamespace(Kokoro=FakeKokoro)
kdir = os.path.join(TMP, "hearth-local", "kokoro"); os.makedirs(kdir)
for n in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
    open(os.path.join(kdir, n), "wb").close()
kv = {"kind": "kokoro-local", "model_id": kdir + "/kokoro-v1.0.onnx", "voices": kdir + "/voices-v1.0.bin", "voice_id": "bm_george",
      "extra": {"speed": 1.1}}
kb = V.VoiceBay(kv, TMP, name="kok")
check("kokoro-local: healthy with the package and both files", kb.healthy(), kb.last_error)
wav, hit = kb.speak("Your timer is done.")
import wave as _wave  # noqa: E402
import io as _io  # noqa: E402
with _wave.open(_io.BytesIO(wav)) as w:
    ok = (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 24000, 2400)
    frames = w.readframes(4)
check("kokoro-local: a real 16-bit 24 kHz WAV, loud samples clipped", ok and wav[:4] == b"RIFF" and frames[-2:] == (32767).to_bytes(2, "little", signed=True), frames)
check("kokoro-local: British voice gets British English, speed passed", KO["calls"][-1] == ("Your timer is done.", "bm_george", 1.1, "en-gb"), KO["calls"])
kb2 = V.VoiceBay(dict(kv, voice_id="af_heart"), TMP, name="kok2")
kb2.speak("Hello.")
check("kokoro-local: the engine is loaded once for every voice set; American voice gets en-us",
      KO["loads"] == 1 and KO["calls"][-1][3] == "en-us", KO)
check("kokoro-local: a repeat line comes from the cache", kb.speak("Your timer is done.")[1] is True and len(KO["calls"]) == 2)
bad = V.VoiceBay(dict(kv, voice_id="zz_none"), TMP, name="kok3")
try:
    bad.speak("x"); refused = False
except V.VoiceUnavailable as e:
    refused = "no voice" in str(e)
check("kokoro-local: an unknown voice is refused with a reason (browser voice takes over)", refused)
gone = V.VoiceBay(dict(kv, model_id=kdir + "/missing.onnx"), TMP, name="kok4")
check("kokoro-local: a missing file says how to install it", not gone.healthy() and "--with-local-voice" in gone.last_error, gone.last_error)
del sys.modules["kokoro_onnx"]
if saved_ko is not None:
    sys.modules["kokoro_onnx"] = saved_ko
sys.path.insert(0, os.path.join(HERE, "deploy"))
import fetch_kokoro as FK  # noqa: E402
cp = os.path.join(TMP, "kcfg.json")
base = json.load(open(os.path.join(HERE, "deploy", "config.hub.json")))
base["profiles"]["network"]["voice"]["url"] = "http://192.168.1.50:8881"      # a real speech server
json.dump(base, open(cp, "w"))
c1 = FK.configure(cp, "/opt/hearth-local")
check("installer: with a speech server already set, the local voice is added but not made the default",
      c1["profiles"]["local"]["voice"]["kind"] == "kokoro-local" and c1.get("boot_voice") != "local")
base["profiles"]["network"]["voice"]["url"] = ""
json.dump(base, open(cp, "w"))
check("installer: with no speech server, Hearth speaks with the local voice", FK.configure(cp, "/opt/hearth-local")["boot_voice"] == "local")
check("install.sh: --with-local-voice and --no-questions exist, and the question is asked once",
      all(x in open(os.path.join(HERE, "deploy", "install.sh")).read() for x in ("--with-local-voice) WITH_VOICE=1", "--no-questions) QUESTIONS=0", 'ask_once voice')))

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
