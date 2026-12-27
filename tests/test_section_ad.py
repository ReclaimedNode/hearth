#!/usr/bin/env python3
"""Section AD (2.0.0): each person's own face for Jarvis, and the voice that goes with it.

Offline: a real server.py on a throwaway copy, with a stand-in speech server that remembers which voice it was asked for.

    python3 tests/test_section_ad.py
"""
import http.server
import io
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
import wave

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS, ASKED, REFUSE = [], [], set()


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:400]})" if detail and not ok else ""), flush=True)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


_b = io.BytesIO()
with wave.open(_b, "wb") as _w:
    _w.setnchannels(1); _w.setsampwidth(2); _w.setframerate(24000); _w.writeframes(b"\0\0" * 2400)
WAV = _b.getvalue()


class Speech(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, raw, ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def do_GET(self):
        self._send(200, b'{"data": []}')

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if "/audio/speech" not in self.path:
            return self._send(200, b"{}")
        ASKED.append(body.get("voice"))
        if body.get("voice") in REFUSE:
            return self._send(400, b'{"error": "no such voice"}')
        self._send(200, WAV, "audio/wav")


sport, jport = free_port(), free_port()
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", sport), Speech).serve_forever, daemon=True).start()
WORK = tempfile.mkdtemp(prefix="jarvis-ad-")
for f in os.listdir(SRC):
    if not (f.endswith(".py") or f in ("bays", "notes", "viewer", "agent", "deploy", "workshop", "VERSION")):     # never a hub's own data, tools or caches
        continue
    s = os.path.join(SRC, f)
    shutil.copytree(s, os.path.join(WORK, f), ignore=shutil.ignore_patterns("__pycache__", "remembered")) if os.path.isdir(s) else shutil.copy2(s, WORK)
cfg = json.load(open(os.path.join(WORK, "deploy", "config.hub.json")))
cfg.update(notes_dir="notes", boot_brain="network")
cfg.pop("database", None)
cfg["brains"] = {n: b for n, b in cfg["brains"].items() if b.get("api") != "anthropic"}
for b in cfg["brains"].values():
    b["base_url"] = f"http://127.0.0.1:{sport}"
cfg["network"] = {"models_lan_only": True}
cfg["brain_aliases"] = {k: v for k, v in (cfg.get("brain_aliases") or {}).items() if v in cfg["brains"]}
cfg["vision"], cfg["people"] = {"brains": ["network"]}, ["Sam", "Riley"]
usual = {"kind": "openai", "url": f"http://127.0.0.1:{sport}", "model_id": "kokoro", "voice_id": "bm_george"}
for p in cfg["profiles"].values():
    p.pop("hearing", None)
    p["voice"] = dict(usual)
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"))
subprocess.run([sys.executable, "build.py"], cwd=WORK, capture_output=True, timeout=120)
PROC, BASE = None, f"http://127.0.0.1:{jport}"


def start():
    global PROC
    if PROC:
        PROC.terminate(); PROC.wait(15)
    json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"))
    PROC = subprocess.Popen([sys.executable, "server.py"], cwd=WORK, env=dict(os.environ, KG_PORT=str(jport), KG_HOST="127.0.0.1"),
                            stdout=open(os.path.join(WORK, "log.txt"), "a"), stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            urllib.request.urlopen(BASE + "/api/people", timeout=1).read(); return
        except Exception:  # noqa: BLE001
            time.sleep(.2)
    print(open(os.path.join(WORK, "log.txt")).read()[-1500:])


def http_(path, body=None):
    r = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"} if body is not None else {})
    try:
        with urllib.request.urlopen(r, timeout=30) as a:
            raw = a.read(); return a.status, (json.loads(raw) if a.headers.get("Content-Type", "").startswith("application/json") else raw), a.headers
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), e.headers


SAID = [0]


def spoken_by(person):
    """Say a new line for this person -> the voices that were asked for, in order."""
    SAID[0] += 1; ASKED.clear()
    code, wav, hdr = http_("/tts", {"text": f"Line number {SAID[0]}.", "person": person})
    return [v for v in ASKED], code, hdr.get("X-Jarvis-Voice"), isinstance(wav, bytes) and wav[:4] == b"RIFF"


try:
    start()
    c, d, _h = http_("/api/face?person=Sam")
    have = {f["id"]: f for f in d.get("faces", [])}
    check("eight faces: a man and a woman of each of glass, blue, circuit and terminal",
          sorted(have) == sorted(f"{s}-{k}" for s in ("glass", "blue", "circuit", "terminal") for k in ("man", "woman")) and all(f["voice"] == f["id"].split("-")[1] for f in have.values()), d)
    miss = [fn for f in have for fn in (f + ".jpg", f + ".mp4") if not os.path.isfile(os.path.join(SRC, "viewer", "faces", fn))]
    check("each has its picture and its film", not miss, miss)
    check("nobody has chosen: the orb, and the usual voice", d["show"] == "orb" and not d["chosen"] and spoken_by("Sam")[0] == ["bm_george"], d)
    c, d, _h = http_("/api/face", {"face": "blue-woman", "person": "Sam"})
    v = spoken_by("Sam")
    check("Sam picks a woman's face: a woman's voice, from the same speech server", c == 200 and d["voice"] == "woman" and v[0] == ["bf_emma"] and v[1] == 200 and v[2] == "local:bf_emma" and v[3], (d, v))
    check("only for Sam: Riley's Jarvis sounds as before", spoken_by("Riley")[0] == ["bm_george"])
    http_("/api/face", {"show": "cube", "person": "Sam"}); d = http_("/api/face?person=Sam")[1]
    check("the view and the face are kept apart, and both are kept", d["show"] == "cube" and d["face"] == "blue-woman", d)
    http_("/api/face", {"face": "circuit-man", "person": "Sam"})
    check("back to a man's face: the usual voice again", spoken_by("Sam")[0] == ["bm_george"])
    http_("/api/face", {"face": "glass-woman", "person": "Sam"}); REFUSE.add("bf_emma"); v = spoken_by("Sam"); REFUSE.clear()
    check("the speech server has no such voice: the usual one says the line, nobody goes silent", v[0] == ["bf_emma", "bm_george"] and v[1] == 200 and v[3], v)
    bad = [http_("/api/face", dict(b, person="Sam"))[0] for b in ({"face": "../../config"}, {"face": "none"}, {"show": "x"}, {})]
    check("anything that isn't one of the faces or views is refused", bad == [400] * 4 and http_("/api/face?person=Sam")[1]["face"] == "glass-woman", bad)
    start()
    check("the choice is still there after a restart", http_("/api/face?person=Sam")[1]["face"] == "glass-woman" and spoken_by("Sam")[0] == ["bf_emma"])
    for p in cfg["profiles"].values():
        p["voice"] = dict(usual, voice_id="our-butler", woman_voice_id="our-lady")
    start()
    check("a speech server with its own names: the voice named in config is used", spoken_by("Sam")[0] == ["our-lady"] and spoken_by("Riley")[0] == ["our-butler"])
    for p in cfg["profiles"].values():
        p["voice"] = dict(usual, voice_id="our-butler")
    start()
    check("...and with none named, the usual voice stays", spoken_by("Sam")[0] == ["our-butler"])

    # ---- the phone apps (/api/v1/look): the same choice as on the page
    st, hello, _ = http_("/api/v1/hello?person=Riley")
    st, l0, _ = http_("/api/v1/look?person=Riley")
    check("hello tells the app this Jarvis has faces", hello["features"].get("look") is True)
    check("the app gets every face, with where its mouth and eyes are, and the usual orb for someone who never chose", st == 200 and len(l0["faces"]) == 8 and all(len(f["mouth"]) == 2 and len(f["eyes"]) == 3 and all(0 < x < 1 for x in f["mouth"] + f["eyes"]) for f in l0["faces"]) and l0["orb"] == {"look": "nebula", "color": "cyan"} and l0["voice"] is None, l0)
    st, l1, _ = http_("/api/v1/look", {"person": "Riley", "show": "face", "face": "glass-woman", "orb": {"color": "#12ab34"}})
    check("a choice made in the app is the page's choice too", st == 200 and l1["voice"] == "woman" and http_("/api/face?person=Riley")[1]["face"] == "glass-woman"
          and http_("/api/orb?person=Riley")[1] == {"look": "nebula", "color": "#12ab34"}, l1)
    http_("/api/orb", {"person": "Riley", "look": "network", "color": "rose"})
    check("...and the other way round", http_("/api/v1/look?person=Riley")[1]["orb"] == {"look": "network", "color": "rose"})
    bad = [http_("/api/v1/look", dict(b, person="Riley"))[0] for b in ({"face": "me"}, {"show": "ring"}, {"orb": {"color": "red; x"}}, {"orb": "blue"}, {}, {"face": "me", "orb": {"color": "amber"}})]
    check("nonsense changes nothing", bad == [422] * 6 and http_("/api/v1/look?person=Riley")[1]["orb"]["color"] == "rose", bad)
    pic, film, no = http_("/api/v1/look/glass-woman.jpg"), http_("/api/v1/look/glass-woman.mp4"), http_("/api/v1/look/faces.json")
    up = http_("/api/v1/look/..%2f..%2fconfig.json")
    check("each face's picture and film, and no other file", pic[0] == 200 and pic[1][:2] == b"\xff\xd8" and film[0] == 200 and film[2]["Content-Type"] == "video/mp4" and no[0] == 404 and up[0] == 404, (pic[0], film[0], no[0], up[0]))

    # the phone line and the app ask the same place; nobody is named on the phone line, so it is this Jarvis's own person
    sys.path.insert(0, WORK); os.chdir(WORK)
    import faces_link as F  # noqa: E402
    import voice  # noqa: E402

    class Srv:
        VOICES, ROOT = {}, WORK
        clean_person = staticmethod(lambda p: str(p or "guest").lower())
    F._srv = lambda: Srv
    F.tools.DATA = os.path.join(WORK, "data2")
    F.boot({"owner": {"name": "Sam"}, "profiles": {"network": {"voice": usual}}})
    bay = voice.VoiceBay(usual, WORK, "network")
    F.choose("Sam", fid="blue-woman")
    check("the phone line uses the voice of the person this Jarvis belongs to", F.voice_for(bay).header == "local:bf_emma" and F.voice_for(bay, "Riley") is bay, F.voice_for(bay).header)

    class Cloned:
        inner = bay
    check("a cloned voice in front of the usual one does not hide it", F.voice_for(Cloned(), "Sam").twin.voice_id == "bf_emma")
    src = {f: open(os.path.join(SRC, f), encoding="utf-8").read() for f in ("server.py", "app_link.py", "phone_link.py", "bay_adapter.py")}
    check("the page, the app, the phone line and voice notes all ask for it", all("voice_for(bay" in t for t in src.values()))
finally:
    if PROC:
        PROC.terminate()
    os.chdir(SRC)
    if all(RESULTS):
        shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) and RESULTS else 1)
