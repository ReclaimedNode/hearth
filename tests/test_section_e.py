#!/usr/bin/env python3
"""Section E, offline: phone_link.py against a fake Asterisk (ARI REST + the events WebSocket + RTP media),
fake ears / voice / brain, and the real V8.1 calls bay for the scripts. Prints PASS/FAIL lines; exit 1 on any FAIL.

  python3 tests/test_section_e.py
"""
import base64
import hashlib
import io
import json
import math
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import types
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import languard  # noqa: E402
import tools  # noqa: E402

TMP = tempfile.mkdtemp(prefix="jarvis-e-")
tools.DATA = TMP
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""), flush=True)


def wait(pred, timeout=15.0):
    t = time.time() + timeout
    while time.time() < t:
        if pred():
            return True
        time.sleep(0.05)
    return False


# ---------------------------------------------------------------- fake Asterisk
PASSWORD = "test-ari-pass"
ARI = {"requests": [], "ws": [], "media": {}, "channels": {}, "bridges": 0}
ALOCK = threading.Lock()


def ws_send(obj):
    data = json.dumps(obj).encode()
    for conn in list(ARI["ws"]):
        n = len(data)
        head = bytes([0x81]) + (bytes([n]) if n < 126 else (bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n)))
        try:
            conn.sendall(head + data)
        except OSError:
            pass


def ws_send_fragmented_with_ping(obj):
    data = json.dumps(obj).encode()
    a, b = data[:10], data[10:]
    for conn in list(ARI["ws"]):
        conn.sendall(bytes([0x01, len(a)]) + a)                         # text, not final
        conn.sendall(bytes([0x89, 4]) + b"ping")                         # a ping in between
        conn.sendall(bytes([0x80, 126]) + struct.pack(">H", len(b)) + b)  # continuation, final


def _ulaw_dec(u):
    # independent G.711 mu-law decoder (ITU reference), so the test doesn't just trust phone_link's tables
    u = ~u & 0xFF
    s = (((u & 0x0F) << 3) + 0x84) << ((u >> 4) & 7)
    return 0x84 - s if u & 0x80 else s - 0x84


def _ulaw_enc(s):
    sign = 0x80 if s < 0 else 0
    s = min(abs(s), 32635) + 0x84
    exp = 7
    while exp > 0 and not (s & (0x4000 >> (7 - exp))):
        exp -= 1
    return ~(sign | (exp << 4) | ((s >> (exp + 3)) & 0x0F)) & 0xFF


class FakeMedia:
    """Plays the far end of a call the way Asterisk 22's externalMedia does: mu-law RTP (payload 0, 8 kHz, 160-byte
    frames) to Jarvis, and records what Jarvis sends back. Like real Asterisk it DROPS any dynamic payload type."""

    def __init__(self, target, steps):
        self.target, self.steps = target, list(steps)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.05)
        self.addr = self.sock.getsockname()
        self.got, self.last_rx, self.first_samples, self.pts, self.dropped = 0, 0.0, [], set(), 0
        self.seq, self.listened = 0, 0
        self.done = False
        threading.Thread(target=self._rx, daemon=True).start()
        threading.Thread(target=self._run, daemon=True).start()

    def _rx(self):
        while not self.done:
            try:
                pkt, _ = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            pt = pkt[1] & 0x7F
            self.pts.add(pt)
            if pt > 34:                       # Asterisk: unknown dynamic payload on UnicastRTP -> silently dropped
                self.dropped += 1
                continue
            self.got += 1
            self.last_rx = time.time()
            if len(self.first_samples) < 5 and len(pkt) >= 12 + 160:
                self.first_samples.append(_ulaw_dec(pkt[12 + 20]))

    def frame(self, amp, i):
        s = [int(amp * math.sin(2 * math.pi * 300 * (i * 160 + k) / 8000)) for k in range(160)]
        hdr = struct.pack(">BBHII", 0x80, 0, self.seq & 0xFFFF, (self.seq * 160) & 0xFFFFFFFF, 1234)
        self.seq += 1
        return hdr + bytes(_ulaw_enc(x) for x in s)

    def speak(self):
        for i in range(30):
            self.sock.sendto(self.frame(7000, i), self.target)
            time.sleep(0.004)
        for i in range(50):
            self.sock.sendto(self.frame(0, i), self.target)
            time.sleep(0.004)

    def wait_jarvis(self):
        """Until Jarvis has said something this caller has not listened to yet, and is quiet again. What he said while the caller was
        still getting ready counts (2.4.6: it didn't, and the caller sat there until Jarvis asked whether anybody was there)."""
        wait(lambda: self.got > self.listened, 20)
        wait(lambda: time.time() - self.last_rx > 0.4, 20)
        self.listened = self.got

    def _run(self):
        time.sleep(0.3)
        for st in self.steps:
            if self.done:
                return
            if st == "speak":
                self.speak()
            elif st == "wait_jarvis":
                self.wait_jarvis()
            elif isinstance(st, tuple) and st[0] == "dtmf":
                for d in st[1]:
                    ws_send({"type": "ChannelDtmfReceived", "digit": d, "channel": {"id": st[2]}})
                    time.sleep(0.05)


class FakeARI(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _auth_ok(self):
        want = "Basic " + base64.b64encode(f"jarvis:{PASSWORD}".encode()).decode()
        return self.headers.get("Authorization") == want

    def _reply(self, code, obj=None):
        body = json.dumps(obj).encode() if obj is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p, _, q = self.path.partition("?")
        qs = dict(x.split("=", 1) for x in q.split("&") if "=" in x)
        if p == "/ari/events":
            if not self._auth_ok():
                return self._reply(401, {"message": "Authentication required"})
            key = self.headers["Sec-WebSocket-Key"]
            acc = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            self.wfile.write(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n".encode())
            self.wfile.flush()
            conn = self.connection
            ARI["ws"].append(conn)
            try:
                while True:
                    d = conn.recv(4096)
                    if not d:
                        break
                    ARI["requests"].append(("WSIN", d[:1].hex(), ""))
            except OSError:
                pass
            ARI["ws"].remove(conn)
            self.close_connection = True
            return
        if not self._auth_ok():
            return self._reply(401, {"message": "Authentication required"})
        ARI["requests"].append(("GET", p, q))
        if p == "/ari/recordings/stored":
            return self._reply(200, [{"name": n, "format": "wav"} for n in ARI.setdefault("recs", {})])
        if p.startswith("/ari/recordings/stored/") and p.endswith("/file"):
            name = p.split("/")[4]
            if name in ARI.setdefault("recs", {}):
                body = ARI["recs"][name]
                self.send_response(200); self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
                return
            return self._reply(404, {"message": "no such recording"})
        if p.endswith("/variable"):
            cid = p.split("/")[3]
            m = ARI["media"].get(cid)
            v = qs.get("variable")
            val = (m.addr[0] if v == "UNICASTRTP_LOCAL_ADDRESS" else str(m.addr[1])) if m else ""
            return self._reply(200, {"value": val})
        return self._reply(404, {"message": "nope"})

    def do_DELETE(self):
        p, _, q = self.path.partition("?")
        ARI["requests"].append(("DELETE", p, q))
        if p.startswith("/ari/recordings/stored/"):
            ARI.setdefault("recs", {}).pop(p.split("/")[4], None)
        if p.startswith("/ari/channels/"):
            cid = p.split("/")[3]
            if cid in ARI["media"]:
                ARI["media"][cid].done = True
            elif cid in ARI["channels"] or cid.startswith("in-"):          # Asterisk says so when a call that came in is over, too
                def gone():
                    time.sleep(0.05)
                    ws_send({"type": "StasisEnd", "channel": {"id": cid}})
                    ws_send({"type": "ChannelDestroyed", "cause": 16, "cause_txt": "Normal Clearing", "channel": {"id": cid}})
                threading.Thread(target=gone, daemon=True).start()
        return self._reply(204)

    def do_POST(self):
        p, _, q = self.path.partition("?")
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        if not self._auth_ok():
            return self._reply(401, {"message": "Authentication required"})
        qs = {k: v for k, v in (x.split("=", 1) for x in q.split("&") if "=" in x)}
        import urllib.parse as up
        qs = {k: up.unquote_plus(v) for k, v in qs.items()}
        ARI["requests"].append(("POST", p, json.dumps(qs)))
        if p == "/ari/channels/externalMedia":
            host, port = qs["external_host"].rsplit(":", 1)
            owner = qs["channelId"][:-1]
            steps = ARI["scenario"].get(owner) or ARI["scenario"].get("*") or []
            m = FakeMedia((host, int(port)), steps)
            ARI["media"][qs["channelId"]] = m
            ARI["last_media"] = m
            return self._reply(200, {"id": qs["channelId"]})
        if p == "/ari/channels":
            cid = qs["channelId"]
            ARI["channels"][cid] = qs

            def answer():
                time.sleep(0.15)
                if qs["endpoint"].endswith("+12125552222@trunk"):
                    ws_send({"type": "ChannelDestroyed", "cause": 19, "cause_txt": "No Answer", "channel": {"id": cid}})
                else:
                    ws_send_fragmented_with_ping({"type": "StasisStart", "args": qs["appArgs"].split(","), "channel": {"id": cid, "state": "Up"}})
            threading.Thread(target=answer, daemon=True).start()
            return self._reply(200, {"id": cid})
        if p.startswith("/ari/bridges/") and p.endswith("/record"):
            ARI.setdefault("recs", {})[qs["name"]] = b"RIFF\x24\x00\x00\x00WAVEfake"
            return self._reply(201, {"name": qs["name"], "state": "recording"})
        if p == "/ari/bridges":
            ARI["bridges"] += 1
            return self._reply(200, {"id": f"b{ARI['bridges']}"})
        return self._reply(204)


ari_srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeARI)
ari_srv.daemon_threads = True
threading.Thread(target=ari_srv.serve_forever, daemon=True).start()
ARI_URL = f"http://127.0.0.1:{ari_srv.server_address[1]}"
ARI["scenario"] = {}

# ---------------------------------------------------------------- fake ears / voice / brain / host
HEARD = []
CARDS = []
ASKED = []


class FakeHear:
    def hear(self, wav, role="large"):
        with wave.open(io.BytesIO(wav)) as w:
            assert w.getframerate() == 16000 and w.getsampwidth() == 2 and w.getnchannels() == 1
        return {"text": HEARD.pop(0) if HEARD else ""}


SAID = []


class FakeVoice:
    def speak(self, text):
        SAID.append(text)
        bio = io.BytesIO()
        with wave.open(bio, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
            w.writeframes(struct.pack("<h", 1000) * 7200)               # 0.3 s of a constant 1000
        return bio.getvalue(), False


BRAIN_TURNS = []


def call_model(messages, system="", max_tokens=700):
    if "wants Jarvis to make a phone call" in system:
        return json.dumps({"type": "booking", "callee": "Luigi's", "fields": {"party_or_service": "a table for four",
                           "datetime": "tonight at seven", "name": "Sam", "notes": "none"}, "say": "Shall I ring them, sir?"}), None
    if "have just made a phone call" in system:
        return "Booked: a table for four at seven tonight under Sam, sir.\nOUTCOME: booked", None
    BRAIN_TURNS.append({"system": system, "messages": messages})
    return (BRAIN_SCRIPT.pop(0) if BRAIN_SCRIPT else "Goodbye. [END]"), None


BRAIN_SCRIPT = []
srv = types.SimpleNamespace(HEARS={"network": FakeHear()}, VOICES={"network": FakeVoice()},
                            ask=lambda cfg, person, q: (ASKED.append((person, q)) or {"answer": "You have a dentist at three, sir."}))

import tools as _t  # noqa: E402
_t.DATA = TMP
import call_host  # noqa: E402
import call_report  # noqa: E402
import calls_link as calls  # noqa: E402
call_host.HOST.update({"cfg": None, "ask": call_model, "log": lambda *a: None, "raise_card": lambda kind, title, body="", **kw: CARDS.append((title, body)), "speakable": lambda t: " ".join(str(t).replace("*", "").split())})
bay = types.ModuleType("bay_adapter")
bay.BAY = {"calls": calls}
bay.srv = lambda: srv
bay.call_model = call_model
bay.speakable = lambda t: " ".join(str(t).replace("*", "").split())
bay.raise_card = lambda kind, title, body="", **kw: CARDS.append((title, body))
sys.modules["bay_adapter"] = bay

import phone_link  # noqa: E402

phone_link.LOG = os.path.join(TMP, "phone-calls.jsonl")
CFG = {"telephony": {"provider": "asterisk", "callback": "+12125557777", "pin": "4321", "person": "Sam",
                     "asterisk": {"ari_url": ARI_URL, "ari_user": "jarvis", "ari_password": PASSWORD, "caller_id": "+12125550100",
                                  "media_ports": [41000, 41050], "inbound": False}}}
call_host.HOST["cfg"] = CFG

# ---------------------------------------------------------------- 1. units
check("dial guard: ordinary US number allowed", phone_link.dial_ok("+12125551234", CFG) is None)
check("dial guard: 911 refused", phone_link.dial_ok("+1911", CFG) is not None)
check("dial guard: 900 premium refused", phone_link.dial_ok("+19005551234", CFG) is not None)
check("dial guard: international off by default", phone_link.dial_ok("+442071234567", CFG) is not None)
check("number format e164", phone_link.dial_string("+12125551234", CFG) == "PJSIP/+12125551234@trunk")
c11 = json.loads(json.dumps(CFG)); c11["telephony"]["asterisk"]["number_format"] = "11digit"
check("number format 11digit (VoIP.ms style)", phone_link.dial_string("+12125551234", c11) == "PJSIP/12125551234@trunk")
pcm = phone_link.to_slin16(FakeVoice().speak("x")[0])
check("voice resampled 24 kHz -> 16 kHz", len(pcm) == 4800 * 2, f"{len(pcm)} bytes")
check("booking script filled in", "a table for four" in phone_link.script_for("booking", "Luigi's",
      {"party_or_service": "a table for four", "datetime": "tonight at seven"}, "x", CFG)[0]
      and "{{" not in phone_link.script_for("booking", "Luigi's", {}, "x", CFG)[0])
import re  # noqa: E402
import call_scripts  # noqa: E402
_f = {"party_or_service": "a table for four", "datetime": "Friday at 7", "question": "when do you close", "what": "the visit on Friday",
      "new_time": "Monday", "about": "the repair", "target_context": "a bill", "objective": "ask about parking"}
_cfg = json.loads(json.dumps(CFG)); _cfg["telephony"]["person"] = "Riley"
_all = {k: phone_link.script_for(k, "Luigi's", _f, "x", _cfg)[0] for k in call_scripts.KINDS}
_all["alert"] = call_scripts.alert("the garage is open", "Open since nine.", "Riley")
check("every call script names the person it is for, never 'Sam' or 'he'",
      all("Riley" in t and not re.search(r"\b(?:Sam|he|him|his)\b", t) for t in _all.values()))
check("no blanks left in any call script", not [k for k, t in _all.items() if "{" in t])
check("every call says it is an AI, and never deals in cards or bank details",
      all("AI assistant" in t for t in _all.values()) and all("Never give or take card numbers" in t for k, t in _all.items() if k != "alert"))
_long = [ln for k, t in _all.items() for q in re.findall(r'Ask: "([^"]+)"', t) for ln in [q] if len(q.split()) > 16]
check("the questions are short", not _long, str(_long[:3]))
_s, _o = call_scripts.call_back("Luigi's", "a table for four", "Friday at 8", "", "Sam", "They had 8.", "Sam", "(212) 555-0100", "Monday")
check("ringing back: what and when are in the opener", "a table for four" in _o and "Friday at 8" in _o and "{" not in _s, _o)
try:
    bad = dict(CFG["telephony"]["asterisk"], ari_url="http://8.8.8.8:8088")
    phone_link.STATE["cfg"] = {"telephony": {"provider": "asterisk", "asterisk": bad}}
    phone_link.ari("GET", "/asterisk/info", timeout=2)
    check("ARI outside the LAN refused", False, "request was sent")
except languard.NotLocal:
    check("ARI outside the LAN refused", True)
except Exception as e:  # noqa: BLE001
    check("ARI outside the LAN refused", False, repr(e))

# a wrong password: the event stream reports it and never connects
phone_link.STATE["cfg"] = {"telephony": {"provider": "asterisk", "asterisk": dict(CFG["telephony"]["asterisk"], ari_password="wrong")}}
try:
    ws = phone_link.WebSocket(ARI_URL.replace("http", "ws") + "/ari/events?app=jarvis", {"Authorization": phone_link._auth()})
    ws.connect()
    check("wrong ARI password is refused", False)
except ConnectionError as e:
    check("wrong ARI password is refused", "401" in str(e), str(e))

# ---------------------------------------------------------------- 2. boot, connect, the confirm gate
phone_link.boot(CFG)
check("event stream connects to Asterisk", wait(lambda: phone_link.STATE["connected"], 5), phone_link.STATE["error"])
check("phone tools registered", all(n in tools.TOOLS for n in ("phone_call", "call_me", "phone_calls", "hang_up")))
check("phone_call is confirm-gated (spend)", tools.TOOLS["phone_call"]["risk"] == "spend")
check("reminder/briefing calls use this line", "call" in tools.SENDERS and "brief" in tools.SENDERS)
check("status shows ready", phone_link.status(CFG)["ready"] is True)

r = tools.run(CFG, "Sam", "phone_call", {"task": "call Luigi's at 212-555-1234 and book a table for four at seven"})
check("phone_call stops for sir's yes", r.get("needs_confirmation") and not any(x[1] == "/ari/channels" for x in ARI["requests"]))

# ---------------------------------------------------------------- 3. an outbound booking call end to end
ARI["scenario"]["*"] = ["speak", "wait_jarvis", "speak", "wait_jarvis"]
HEARD[:] = ["Luigi's, how can I help?", "Yes, seven works for four. Under what name?"]
BRAIN_SCRIPT[:] = ["Hi, this is Jarvis, Sam's assistant. I'd like a table for four tonight at seven.",
                   "Under Sam. Thank you, we'll see you at seven. [END]"]
ans = tools.answer_pending(CFG, "Sam", "yes")
res = (ans or {}).get("result") or {}
check("after yes, the call is placed", res.get("ok"), json.dumps(res)[:200])
orig = [json.loads(x[2]) for x in ARI["requests"] if x[0] == "POST" and x[1] == "/ari/channels"]
check("dials the trunk with caller ID", orig and orig[-1]["endpoint"] == "PJSIP/+12125551234@trunk" and orig[-1]["callerId"] == "+12125550100",
      json.dumps(orig[-1:]))
check("call and external media share a mixing bridge",
      wait(lambda: sum(1 for x in ARI["requests"] if x[1].endswith("/addChannel")) >= 2, 5))
em = [json.loads(x[2]) for x in ARI["requests"] if x[1] == "/ari/channels/externalMedia"]
check("external media is mu-law RTP to a local port (a static payload Asterisk accepts back)",
      em and em[-1]["format"] == "ulaw" and em[-1]["external_host"].startswith("127.0.0.1:41"), json.dumps(em[-1:]))
check("Jarvis heard, thought, and hung up after [END]", wait(lambda: any(x[0] == "DELETE" and x[1] == "/ari/channels/" + orig[-1]["channelId"] for x in ARI["requests"]), 25))
m = ARI.get("last_media")
check("Jarvis spoke on the line (RTP back to Asterisk)", m and m.got > 20, f"{m.got if m else 0} packets")
check("outgoing audio is mu-law payload 0, nothing Asterisk would drop", m and m.pts == {0} and not m.dropped,
      f"payload types {sorted(m.pts) if m else None}, dropped {m.dropped if m else None}")
check("outgoing audio decodes to what Jarvis said", m and m.first_samples and all(abs(s - 1000) <= 40 for s in m.first_samples),
      str(m.first_samples if m else None))
check("the booking script reached the brain", BRAIN_TURNS and "a table for four" in BRAIN_TURNS[0]["system"] and "[END]" in BRAIN_TURNS[0]["system"])
check("what the restaurant said reached the brain", any("seven works" in json.dumps(t["messages"]) for t in BRAIN_TURNS))
check("report card raised", wait(lambda: any("Luigi" in t and "booked" in t for t, _ in CARDS), 10), str(CARDS))
check("the page's card can show it", wait(lambda: any("Luigi" in json.dumps(v) for v in calls.LIVE.values()), 5))
check("a transcript was kept for the follow-ups", any("Agent:" in v.get("transcript", "") and "User:" in v.get("transcript", "") for v in calls.LIVE.values()))

# ---------------------------------------------------------------- 4. nobody answers
CARDS.clear()
call, err = phone_link.place("inquiry", "The Bakery", "+12125552222", "ask the hours", fields={"question": "what time do you close?"})
check("no-answer call is placed", call is not None, err)
check("no answer is reported plainly", wait(lambda: any("didn't pick up" in b for _, b in CARDS), 8), str(CARDS))

# ---------------------------------------------------------------- 5. call_me with an opener (Jarvis speaks first)
CARDS.clear()
ARI["scenario"]["*"] = ["wait_jarvis", "speak", "wait_jarvis"]
HEARD[:] = ["Thanks Jarvis, that's all."]
BRAIN_SCRIPT[:] = ["Very good, sir. Goodbye. [END]"]
cid, err = calls.call_me("a reminder", "Call Dana about the Mac Studio quote.")
check("call_me rings sir's cell", cid and any(json.loads(x[2]).get("endpoint") == "PJSIP/+12125557777@trunk"
                                                for x in ARI["requests"] if x[1] == "/ari/channels"), err)
check("Jarvis spoke first (media address from Asterisk's channel variables)",
      wait(lambda: any(x[1].endswith("/variable") for x in ARI["requests"]), 8))
check("alert call ends and reports", wait(lambda: any("Sam" in t for t, _ in CARDS), 20), str(CARDS))

# ---------------------------------------------------------------- 5b. 2.2.1: his phone code on a call that Jarvis made
import call_report, phone_code  # noqa: E402,E401
REPORTS, real_finished = [], call_report.finished
call_report.finished = lambda rec, known=None: (REPORTS.append(dict(rec)), real_finished(rec, known))[1]
for name, steps, heard, trusted in (("keyed in", ["wait_jarvis", ("dtmf", "4321", "?"), "wait_jarvis", "speak", "wait_jarvis"], ["That's all."], True),
                                    ("said aloud", ["wait_jarvis", "speak", "wait_jarvis", "speak", "wait_jarvis"], ["My code is four three two one.", "That's all."], True),
                                    ("a wrong one", ["wait_jarvis", ("dtmf", "9999", "?"), "wait_jarvis", "speak", "wait_jarvis"], ["That's all."], False)):
    REPORTS.clear(); BRAIN_TURNS.clear(); phone_code.WRONG.clear()
    ARI["scenario"]["*"], HEARD[:], BRAIN_SCRIPT[:] = steps, list(heard), ["Very good, sir. Goodbye. [END]"]
    cid, err = calls.call_me("a reminder", "The garage is open.")
    for i, st in enumerate(steps):                       # the keys are pressed on that call's own channel
        if isinstance(st, tuple):
            steps[i] = (st[0], st[1], phone_link.CALLS[cid].channel)
    wait(lambda: REPORTS, 40)
    whole = json.dumps([REPORTS, BRAIN_TURNS], ensure_ascii=False)
    check(f"the phone code on a call to him, {name}: {'known' if trusted else 'not known'}", REPORTS and REPORTS[0]["trusted"] is trusted, (err, REPORTS))
    check("... and the code itself is nowhere in what is kept or what the brain sees", REPORTS and not any(x in whole for x in ("4321", "9999", "four three")), whole[:600])
call_report.finished = real_finished
own = phone_link.Call("alert", "you", "+12125557777", "x")
own.code_len = 6
check("only a code counts as one", [own._code_in(t) for t in ("Five eight two, nine one three.", "It's 582913", "At seven thirty.", "Call 212 555 1234", "the pin is 5 8 2 9")] == ["582913", "582913", None, None, "5829"],
      [own._code_in(t) for t in ("Five eight two, nine one three.", "It's 582913", "At seven thirty.", "Call 212 555 1234", "the pin is 5 8 2 9")])
phone_code.WRONG.clear()
tries = [phone_code.check(CFG, "0000") for _ in range(phone_code.TRIES)]
check("six wrong ones and it is shut for a while, for the right one too", tries == ["no"] * 6 and phone_code.check(CFG, "4321") == "locked", tries)
phone_code.WRONG.clear()
check("no PIN, or the template's words: there is no code to ask for", [phone_code.digits({"telephony": {"pin": p}}) for p in ("", "PUT-A-4-DIGIT-PIN", "123", 4321)] == [0, 0, 0, 4]
      and phone_code.check({"telephony": {"pin": ""}}, "") == "locked")

# ---------------------------------------------------------------- 6. inbound: off by default, then sir + PIN
before = len(ARI["requests"])
ws_send({"type": "StasisStart", "args": ["in", "+12125557777"], "channel": {"id": "in-1"}})
check("inbound is off: hung up", wait(lambda: any(x[0] == "DELETE" and x[1] == "/ari/channels/in-1" for x in ARI["requests"][before:]), 5))
CFG["telephony"]["asterisk"]["inbound"] = True
before = len(ARI["requests"])
ws_send({"type": "StasisStart", "args": ["in", "+12125559999"], "channel": {"id": "in-2"}})
check("inbound from a stranger: hung up", wait(lambda: any(x[0] == "DELETE" and x[1] == "/ari/channels/in-2" for x in ARI["requests"][before:]), 5))
ARI["scenario"]["*"] = ["wait_jarvis", ("dtmf", "4321", "in-3"), "wait_jarvis", "speak", "wait_jarvis", "speak", "wait_jarvis"]
HEARD[:] = ["What's on my calendar today?", "Thanks Jarvis, bye."]
ASKED.clear()
ws_send({"type": "StasisStart", "args": ["in", "+12125557777"], "channel": {"id": "in-3"}})
check("sir's cell is answered", wait(lambda: any(x[1] == "/ari/channels/in-3/answer" for x in ARI["requests"]), 5))
check("after the PIN, his question goes to the full Jarvis", wait(lambda: ASKED and ASKED[0] == ("Sam", "What's on my calendar today?"), 25), str(ASKED))
check("goodbye hangs up", wait(lambda: any(x[0] == "DELETE" and x[1] == "/ari/channels/in-3" for x in ARI["requests"]), 20))

ARI["scenario"]["*"] = ["wait_jarvis", ("dtmf", "1111", "in-4"), "wait_jarvis", ("dtmf", "2222", "in-4"), "wait_jarvis",
                        ("dtmf", "3333", "in-4"), "wait_jarvis"]
ASKED.clear()
ws_send({"type": "StasisStart", "args": ["in", "+12125557777"], "channel": {"id": "in-4"}})
check("three wrong PINs: hung up", wait(lambda: any(x[0] == "DELETE" and x[1] == "/ari/channels/in-4" for x in ARI["requests"]), 30))
check("wrong PIN never reaches Jarvis", not ASKED)

# ---------------------------------------------------------------- 6b. the family line: code checked before the call arrives
CFG["telephony"]["asterisk"]["family_routed"] = True
CFG["telephony"]["address"] = "Riley"
CFG["telephony"]["person"] = "Riley"
before = len(ARI["requests"])
ws_send({"type": "StasisStart", "args": ["in", "+12125550001"], "channel": {"id": "in-5"}})
check("family line: a call that skipped the code check is hung up",
      wait(lambda: any(x[0] == "DELETE" and x[1] == "/ari/channels/in-5" for x in ARI["requests"][before:]), 5))
ARI["scenario"]["*"] = ["wait_jarvis", "speak", "wait_jarvis", "speak", "wait_jarvis"]
HEARD[:] = ["Is soccer practice tonight?", "Thanks Jarvis, bye."]
ASKED.clear()
SAID_BEFORE = len(SAID)
ws_send({"type": "StasisStart", "args": ["in", "+12125550001", "verified"], "channel": {"id": "in-6"}})
check("family line: a verified call is answered without asking for a PIN, from any of the person's phones",
      wait(lambda: ASKED and ASKED[0] == ("Riley", "Is soccer practice tonight?"), 25), str(ASKED))
check("family line: Jarvis greets the person by name and never asks for a PIN",
      any("Riley" in s for s in SAID[SAID_BEFORE:]) and not any("PIN" in s for s in SAID[SAID_BEFORE:]), str(SAID[SAID_BEFORE:])[:200])
CFG["telephony"]["asterisk"]["family_routed"] = False
CFG["telephony"].pop("address", None)
CFG["telephony"]["person"] = "Sam"

# ---------------------------------------------------------------- 6c. the V8.1 call card and the chat's [CALL:] tag use this line
class H:
    def __init__(self):
        self.out, self.code = None, 200

    def _json(self, o, c=200):
        self.out, self.code = o, c


h = H()
calls.handle(h, "POST", "/calls_prepare", {"task": "call them at 212-555-2102 and tell her it'll be 65 and dry tomorrow"})
check("the call card's prepare works on this line (no 'add your Retell key')", h.code == 200 and h.out.get("confirm_id")
      and h.out.get("number") == "+12125552102" and "Retell" not in json.dumps(h.out), h.out)
before = len(ARI["requests"])
ARI["scenario"]["*"] = ["wait_jarvis"]
h2 = H()
calls.handle(h2, "POST", "/calls_go", {"confirm_id": h.out["confirm_id"]})
check("saying yes dials through Asterisk", h2.code == 200 and h2.out.get("call_id") and
      any(x[0] == "POST" and x[1] == "/ari/channels" and "+12125552102" in x[2] for x in ARI["requests"][before:]), (h2.code, h2.out))
h3 = H()
calls.handle(h3, "GET", "/api/calls?id=" + str(h2.out.get("call_id")), {})
check("the card can follow the call's status", h3.out and h3.out.get("status") in ("registered", "ongoing", "ended", "not_connected"), h3.out)
say, err = calls.go_confirm(calls.prepare_task("call them at 212-555-2101 and say hello")[0]["confirm_id"])
check("a confirm armed from chat ([CALL:] tag / Telegram) dials here too", say and not err, (say, err))
CFG["limits"] = {"deny_risks": ["spend"]}
d, code = calls.prepare_task("call them at 212-555-2102 and say hello")
check("a child's Jarvis can't place calls from the card when a parent hasn't allowed it", code == 403, (code, d))
CFG.pop("limits", None)
for _c in list(phone_link.CALLS.values()):     # end the test calls now instead of waiting out their timers
    if not _c.done:
        _c.hangup()
wait(lambda: not any(not c.done for c in phone_link.CALLS.values()), 8)

h4 = H()
calls.handle(h4, "POST", "/calls_prepare", {"task": "call me"})
check("'call me' on the card asks first and shows my cell", h4.code == 200 and h4.out.get("confirm_id") and
      h4.out.get("number") == "+12125557777", (h4.code, h4.out))
for _c in list(phone_link.CALLS.values()):
    if not _c.done:
        _c.hangup()
        _c.ended("test over", 16, answered=_c.answered)
before = len(ARI["requests"])
ARI["scenario"]["*"] = ["wait_jarvis"]
h5 = H()
calls.handle(h5, "POST", "/calls_go", {"confirm_id": h4.out.get("confirm_id")})
check("saying 'do it' rings my cell (not 'nothing to dial')", h5.code == 200 and h5.out.get("call_id") and
      any(x[0] == "POST" and x[1] == "/ari/channels" and "+12125557777" in x[2] for x in ARI["requests"][before:]), (h5.code, h5.out))
for _c in list(phone_link.CALLS.values()):
    if not _c.done:
        _c.hangup()
import re
wiz = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "deploy", "phone", "pjsip_wizard.conf.template")).read()
check("calls go out with the family number as caller ID, never the SIP username (carriers reject that)",
      "from_user" not in re.sub(r"(?m)^;.*$", "", wiz) and "endpoint/contact_user = @SIP_USERNAME@" in wiz)

# the call card's "recording" link: only a real http(s) recording, never the page itself (calls here aren't recorded)
import shutil as _sh, subprocess as _sp
_js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "viewer", "v8", "calls.js")).read()
_fn = _js[_js.index("function safeHttpUrl"):_js.index("\n}\n", _js.index("function safeHttpUrl")) + 2]
if _sh.which("node"):
    _out = _sp.run(["node", "-e", "const location = {href: 'https://jarvis.example/'};\n" + _fn +
                    "\nconsole.log(JSON.stringify([safeHttpUrl(undefined), safeHttpUrl(''), safeHttpUrl('javascript:alert(1)'),"
                    " safeHttpUrl('https://jarvis.example/'), safeHttpUrl('https://rec.example/a.wav')]));"],
                   capture_output=True, text=True, timeout=20).stdout.strip()
    check("the call card shows no recording link when there is no recording (it used to link to the page itself)",
          _out == '[null,null,null,null,"https://rec.example/a.wav"]', _out)

# what on the page counts as an order to ring somebody (2.0.0)
_W = _js[_js.index("const LEAD ="):_js.index("function noted(q)")]
_ORDERS = ["call Luigi's and book a table for four", "Jarvis, can you ring the dentist?", "give Dana a call", "cancel my dentist appointment", "book me a table at Joe's"]
_NOT = ["remind me to call Dana", "cancel my timer", "move my meeting to 3", "the phone is dead", "I'm on a call", "what was the call about", "only call me if it's urgent", "don't call Bob"]
if _sh.which("node"):
    _out = _sp.run(["node", "-e", _W + f"\nconst is = (q) => isOrder(plain(q));\nconsole.log(JSON.stringify([{json.dumps(_ORDERS)}.map(is), {json.dumps(_NOT)}.map(is), T.numberIs.test('my phone is ringing'), T.numberIs.test('my number is 816 555 1234')]));"],
                   capture_output=True, text=True, timeout=20)
    check("the page takes only an order to ring somebody for a phone call, not \"remind me to call Dana\"",
          _out.stdout.strip() == json.dumps([[True] * len(_ORDERS), [False] * len(_NOT), False, True], separators=(",", ":")), _out.stdout + _out.stderr[-300:])

# the call card can be moved, and can never be left outside the window
_cp = _js[_js.index("function clampPos"):_js.index("\n}\n", _js.index("function clampPos")) + 2]
check("the call card can be dragged by its top row, and remembers where it was left",
      "makeMovable(el, el.firstElementChild)" in _js and "pointerdown" in _js and "jarvis-call-card-pos" in _js
      and "restoreCard(el)" in _js)
if _sh.which("node"):
    _out = _sp.run(["node", "-e", _cp + "\nconsole.log(JSON.stringify([clampPos(100, 200, 322, 140, 1700, 2000),"
                    " clampPos(-500, -500, 322, 140, 1700, 2000), clampPos(9999, 9999, 322, 140, 1700, 2000),"
                    " clampPos(50, 50, 322, 140, 200, 100)]));"],
                   capture_output=True, text=True, timeout=20).stdout.strip()
    check("a moved call card is kept wholly inside the window, a window smaller than the card included",
          _out == "[[100,200],[8,8],[1370,1852],[8,8]]", _out)

# ---------------------------------------------------------------- 6d. recording, only when asked, with the disclosure first
check("recording only when asked", phone_link.wants_recording("call Luigi's at 212-555-1234 and record the call") and
      phone_link.wants_recording("ring the plumber and record it") and not phone_link.wants_recording("call Luigi's and book a table")
      and not phone_link.wants_recording("what's on the record player"))
for _c in list(phone_link.CALLS.values()):
    if not _c.done:
        _c.hangup(); _c.ended("test over", 16, answered=_c.answered)
SAID_B = len(SAID)
before = len(ARI["requests"])
ARI["scenario"]["*"] = ["wait_jarvis", "speak", "wait_jarvis"]
BRAIN_SCRIPT[:] = ["Thank you, goodbye. [END]"]
HEARD[:] = ["Hi, Bob's Plumbing."]
rc, rerr = phone_link.place("general", "Bob's Plumbing", "+12125551234", "ask if they can come Monday and record the call")
check("a recorded call starts a recording of the whole call on Asterisk",
      rc and wait(lambda: any(x[0] == "POST" and x[1].endswith("/record") and "jarvis-" in x[2] for x in ARI["requests"][before:]), 10), rerr)
check("the first thing said on a recorded call is \u201cthis call may be recorded\u201d",
      wait(lambda: len(SAID) > SAID_B, 10) and "may be recorded" in SAID[SAID_B], SAID[SAID_B:SAID_B + 2])
wait(lambda: rc.done, 25)
for _c in list(phone_link.CALLS.values()):
    if not _c.done:
        _c.hangup(); _c.ended("test over", 16, answered=_c.answered)
wait(lambda: rc.done, 5)


class HB(H):
    def send_response(self, c): self.code = c
    def send_header(self, k, v): pass
    def end_headers(self): pass

    def __init__(self):
        super().__init__()
        import io as _io
        self.wfile = _io.BytesIO()


hb = HB()
phone_link.handle(hb, "GET", "/phone/recording?id=" + str(rc.recording), {})
check("the recording plays from Jarvis (this machine only)", rc.recording and hb.code == 200 and hb.wfile.getvalue().startswith(b"RIFF"),
      (rc.recording, hb.code))
hb2 = HB()
phone_link.handle(hb2, "GET", "/phone/recording?id=../../etc/passwd", {})
check("only Jarvis's own recordings can be fetched", hb2.code == 404)
d = phone_link.tools.load_json("phone-recordings.json", {})
d[rc.recording] = time.time() - 31 * 86400
phone_link.tools.save_json("phone-recordings.json", d)
check("recordings are deleted after 30 days", phone_link.prune_recordings() >= 1 and rc.recording not in ARI.get("recs", {}))
before = len(ARI["requests"])
c2, _ = phone_link.place("general", "Luigi's", "+12125551299", "ask their hours")
wait(lambda: c2 and any(x[1] == "/ari/channels" for x in ARI["requests"][before:]), 5)
time.sleep(1.5)
check("calls not asked to be recorded are never recorded", not any(x[1].endswith("/record") for x in ARI["requests"][before:]))
for _c in list(phone_link.CALLS.values()):
    if not _c.done:
        _c.hangup(); _c.ended("test over", 16, answered=_c.answered)

# ---------------------------------------------------------------- 7. retell provider leaves the line alone
before = dict(tools.SENDERS)
phone_link.STATE["cfg"] = None
r2 = phone_link.provider({"telephony": {"provider": "retell"}}) == "retell" and not phone_link.configured({"telephony": {}})
check("provider retell (default): phone_link stays out", r2)

phone_link.STATE["stop"] = True
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed", flush=True)
sys.exit(0 if all(RESULTS) else 1)
