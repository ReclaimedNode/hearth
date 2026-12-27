#!/usr/bin/env python3
"""Jarvis's own phone line: Asterisk on the hub + the household's ears, voice and brain. No Retell, no per-minute AI.

  "call Luigi's and book a table for four at seven" -> the number is found on the web, sir says yes, Jarvis dials
  through Asterisk, LISTENS with Parakeet, THINKS with the household brain, SPEAKS with Kokoro, hangs up, and reports
  back (a card on the screen, a Telegram message, the call log). Reminder calls and the morning briefing ring sir's
  cell the same way. Calling in (sir only, from his own cell, with his PIN) is OFF unless telephony.asterisk.inbound.

How the audio flows (Asterisk 22, ARI):
  Jarvis --REST--> POST /channels (dial PJSIP/<number>@trunk, app "jarvis")
  Asterisk --WebSocket events--> Jarvis (StasisStart = answered, DTMF, hang-up)
  Jarvis puts the call and an externalMedia channel in one mixing bridge. Asterisk then streams the caller's audio as
  RTP to a UDP port here, and plays whatever RTP Jarvis sends back. On the wire that is G.711 mu-law (payload 0, the
  phone line's own codec): Asterisk's externalMedia channel only accepts the static payload numbers back (0-34), so a
  dynamic one such as slin16's 118 is dropped without a word. Inside Jarvis the audio stays 16 kHz 16-bit PCM.
  Turn-taking is an energy voice detector: the caller stops for 0.7 s -> the utterance goes to the ears.

What he says on a call: call_scripts.py. calls_link.py reads the request and finds the number; call_report.py takes over when a call has ended.

Safety: ARI is a LAN address (languard refuses anything else) with its own password; outbound dialing only through the
phone_call tool, whose "spend" risk means sir must say yes first; US numbers only by default, never 911/900/976;
one call to the same number at a time; every call has a hard length limit; inbound needs the allowlist AND the PIN.
Standard library only.
"""
import array
import base64
import io
import json
import os
import queue
import random
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import types
import urllib.parse
import urllib.request
import wave

import call_report
import call_scripts
import calls_link
import languard
import phone_code
import phone_words
import tools
from phone_words import pretty, to_e164
from ws_client import WebSocket

ROOT = os.path.dirname(os.path.abspath(__file__))
STATE = {"cfg": None, "connected": False, "error": "", "booted": False, "ws_thread": None, "stop": False}
CALLS = {}                    # call id -> Call
CHANNELS = {}                 # asterisk channel id -> call id (main legs, media legs, sir's connect leg)
LOCK = threading.Lock()
LOG = os.path.join(tools.DATA, "phone-calls.jsonl")

RATE = 16000                  # Jarvis's own audio: 16 kHz signed 16-bit (ears and voice)
FRAME = 320                   # samples per 20 ms at RATE
DEFAULTS = {
    "ari_url": "http://127.0.0.1:8088",
    "ari_user": "jarvis",
    "ari_password": "PUT-THE-ARI-PASSWORD-HERE",
    "app": "jarvis",
    "trunk": "trunk",                     # the pjsip endpoint name of the carrier in pjsip.conf
    "dial": "PJSIP/{number}@{trunk}",
    "number_format": "e164",              # how the carrier wants numbers: e164 (+12125551234), 11digit (12125551234), 10digit
    "caller_id": "",                      # your DID, +1XXXXXXXXXX (blank = the carrier's default)
    "media_host": "127.0.0.1",            # where Asterisk sends call audio: this machine's address as Asterisk sees it
    "media_bind": "127.0.0.1",
    "media_ports": [40000, 40099],
    "media_format": "ulaw",               # call audio to/from Asterisk: "ulaw" (works), "slin16" (only if Asterisk maps PT 118)
    "byteswap": True,                     # slin16 only: Asterisk's slin over RTP is big-endian
    "inbound": False,                     # calls INTO Jarvis (sir's cell + PIN only)
    "inbound_allow": [],                  # extra +1 numbers allowed to call in (sir's callback number always is)
    "allow_international": False,
    "max_minutes": 10,
    "ring_seconds": 40,
    "voice_profile": "network",           # whose voice/ears: a profile name from config.json "profiles"
    "vad_threshold": 450,                 # RMS floor for speech (16-bit); raised automatically on noisy lines
    "end_silence_ms": 700,
}
OWN_CALLS = ("alert", "brief", "self")                # to his own person; everything else is an errand
BLOCKED_RE = re.compile(r"^\+1(?:911|900|976|[2-9]\d\d555(?:01\d\d))|^\+?(?:911|112|999)$")


# ---------------------------------------------------------------- config
def _tel(cfg=None):
    return (cfg or STATE["cfg"] or {}).get("telephony") or {}


def _fit(text):
    """A line for this Jarvis's own person, in their form of address: sir, ma'am, their name, no title (1.11.0)."""
    try:
        import address_link
        return address_link.fit(text, cfg=STATE["cfg"])
    except Exception:  # noqa: BLE001
        return text


def _ast(cfg=None):
    a = dict(DEFAULTS)
    a.update(_tel(cfg).get("asterisk") or {})
    return a


def provider(cfg=None):
    return str(_tel(cfg).get("provider") or "retell").strip().lower()


def _secret(v):
    v = str(v or "").strip()
    return v if v and not v.startswith("PUT-") else ""


def configured(cfg=None):
    a = _ast(cfg)
    return provider(cfg) == "asterisk" and bool(a.get("ari_url") and a.get("ari_user") and _secret(a.get("ari_password")))


def ready(cfg=None):
    return configured(cfg) and STATE["connected"]


def status(cfg):
    a = _ast(cfg)
    with LOCK:
        live = [{"callee": c.callee, "kind": c.kind, "status": c.status} for c in CALLS.values() if not c.done]
    return {"provider": provider(cfg), "configured": configured(cfg), "ready": ready(cfg), "asterisk_connected": STATE["connected"],
            "inbound": bool(a.get("inbound")), "live_calls": live, "error": STATE["error"][:160] or None}


# ---------------------------------------------------------------- the rest of the hub
def _bay():
    return sys.modules.get("bay_adapter")


def _srv():
    b = _bay()
    if b:
        return b.srv()
    m = sys.modules.get("__main__")
    return m


def callback_number(cfg=None):
    t = _tel(cfg)
    return to_e164((t.get("callback") or t.get("to") or "").strip())


def dial_ok(number, cfg=None):
    """Only real, ordinary numbers: US/Canada by default; never emergency or premium lines."""
    if not number or not re.fullmatch(r"\+\d{8,15}", number):
        return "that is not a number I can dial"
    if BLOCKED_RE.search(number):
        return "I never dial emergency or premium-rate numbers; please ring that one yourself"
    if not number.startswith("+1") and not _ast(cfg).get("allow_international"):
        return "international numbers are switched off (telephony.asterisk.allow_international)"
    return None


def dial_string(number, cfg=None):
    a = _ast(cfg)
    d = re.sub(r"\D", "", number or "")
    fmt = str(a.get("number_format") or "e164").lower()
    if fmt.startswith("11"):
        n = d
    elif fmt.startswith("10") and len(d) == 11 and d.startswith("1"):
        n = d[1:]
    else:
        n = "+" + d
    return a["dial"].format(number=n, trunk=a["trunk"])


def model(messages, system, max_tokens=220):
    b = _bay()
    if not b:
        return None, "no brain adapter"
    return b.call_model(messages, system=system, max_tokens=max_tokens)


# ---------------------------------------------------------------- scripts
CONTROLS = """

## Phone controls on this line
You are speaking on a live phone call; every word you write is spoken aloud. Write ONLY the words to say, short.
Instead of tools, use these tags at the END of a reply (they are never spoken):
- end_call: finish your goodbye with [END]
- press_digit: [DTMF:1] (any keypad digits) when an automated menu asks you to press a number
- transfer_call: [CONNECT] once a live person has agreed to stay on the line
- If the line is silent or you hear nothing useful, reply with [WAIT]
If you are asked something you don't know, say you will ask and call back."""


def who_for(cfg=None):
    """The name to say on a call: this Jarvis's own person."""
    import address_link
    return str(_tel(cfg).get("person") or address_link.person_words(cfg or STATE["cfg"] or {})["name"]).strip()


def script_for(kind, callee, fields, task, cfg=None):
    """(script, begin message or None): call_scripts.py's words, with the details of this call written in."""
    number = pretty(to_e164(_ast(cfg).get("caller_id") or "") or "") or ""
    return call_scripts.script(kind, callee, fields, task, who_for(cfg), number, time.strftime("%A, %B %d").replace(" 0", " ")), None


# ---------------------------------------------------------------- audio helpers
def pcm_rms(pcm):
    a = array.array("h", pcm)
    if not a:
        return 0
    return int((sum(x * x for x in a) / len(a)) ** 0.5)


def swap16(b):
    a = array.array("h", b)
    a.byteswap()
    return a.tobytes()


# G.711 mu-law (the phone line's codec). Pure Python: audioop is gone from Python 3.13+.
_ULAW_DEC = []
for _u in range(256):
    _v = ~_u & 0xFF
    _s = (((_v & 0x0F) << 3) + 0x84) << ((_v >> 4) & 7)
    _ULAW_DEC.append(0x84 - _s if _v & 0x80 else _s - 0x84)


def _ulaw_enc_one(s):
    sign = 0x80 if s < 0 else 0
    s = min(-s if sign else s, 32635) + 0x84
    exp = max(0, (s >> 7).bit_length() - 1)
    return ~(sign | (exp << 4) | ((s >> (exp + 3)) & 0x0F)) & 0xFF


_ULAW_ENC = bytes(_ulaw_enc_one(x - 65536 if x > 32767 else x) for x in range(65536))


def ulaw_encode(pcm):
    """16-bit native PCM -> mu-law bytes (same rate)."""
    return bytes(_ULAW_ENC[x & 0xFFFF] for x in array.array("h", pcm))


def ulaw_decode(data):
    """mu-law bytes -> 16-bit native PCM (same rate)."""
    return array.array("h", [_ULAW_DEC[b] for b in data]).tobytes()


def down2(pcm):
    """16 kHz -> 8 kHz: average each pair (a gentle low-pass, plenty for a phone line)."""
    a = array.array("h", pcm)
    return array.array("h", [(a[i] + a[i + 1]) >> 1 for i in range(0, len(a) - 1, 2)]).tobytes()


def up2(pcm):
    """8 kHz -> 16 kHz: linear interpolation."""
    a = array.array("h", pcm)
    out = array.array("h")
    for i, x in enumerate(a):
        nx = a[i + 1] if i + 1 < len(a) else x
        out.append(x)
        out.append((x + nx) >> 1)
    return out.tobytes()


def wire_format():
    f = str(_ast().get("media_format") or "ulaw").lower()
    return "slin16" if f in ("slin16", "slin") else "ulaw"


def to_wire(frame16, fmt, swap=True):
    """One 20 ms frame of Jarvis's 16 kHz PCM -> RTP payload."""
    if fmt == "ulaw":
        return ulaw_encode(down2(frame16))
    return swap16(frame16) if swap else frame16


def from_wire(payload, fmt, swap=True):
    """RTP payload -> 16 kHz PCM for the ears."""
    if fmt == "ulaw":
        return up2(ulaw_decode(payload))
    if len(payload) % 2:
        payload = payload[:-1]
    return swap16(payload) if swap else payload


def wav_bytes(pcm, rate=RATE):
    bio = io.BytesIO()
    with wave.open(bio, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
    return bio.getvalue()


def resample(pcm, src, dst):
    if src == dst or not pcm:
        return pcm
    a = array.array("h", pcm)
    n = int(len(a) * dst / src)
    out = array.array("h", bytes(2 * n))
    step = src / dst
    last = len(a) - 1
    for i in range(n):
        x = i * step
        j = int(x)
        f = x - j
        s0 = a[j]
        s1 = a[j + 1] if j < last else s0
        out[i] = int(s0 + (s1 - s0) * f)
    return out.tobytes()


def to_slin16(audio):
    """Any WAV (or, with ffmpeg, any audio) -> 16 kHz mono signed 16-bit little-endian PCM."""
    if audio[:4] == b"RIFF":
        try:
            with wave.open(io.BytesIO(audio)) as w:
                ch, sw, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.readframes(w.getnframes())
            if sw == 2:
                if ch > 1:
                    a = array.array("h", frames)
                    frames = array.array("h", (sum(a[i:i + ch]) // ch for i in range(0, len(a), ch))).tobytes()
                return resample(frames, rate, RATE)
        except (wave.Error, EOFError):
            pass
    ff = shutil.which("ffmpeg")
    if not ff:
        raise RuntimeError("the voice returned audio I can't convert without ffmpeg")
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, "in"), os.path.join(d, "out.raw")
        open(src, "wb").write(audio)
        subprocess.run([ff, "-y", "-loglevel", "error", "-protocol_whitelist", "file", "-i", src, "-ac", "1", "-ar", str(RATE), "-f", "s16le", dst], timeout=60)
        return open(dst, "rb").read()


def _profile_bay(kind, cfg=None):
    s = _srv()
    bays = getattr(s, "HEARS" if kind == "hear" else "VOICES", {}) or {}
    want = _ast(cfg).get("voice_profile") or "network"
    return bays.get(want) or next(iter(bays.values()), None)


def hear(pcm):
    bay = _profile_bay("hear")
    if not bay:
        return ""
    try:
        return ((bay.hear(wav_bytes(pcm), "large") or {}).get("text") or "").strip()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return ""


def speak_pcm(text):
    bay = _profile_bay("voice")
    if not bay:
        raise RuntimeError("no voice is configured")
    fl = sys.modules.get("faces_link")
    audio, _ = (fl.voice_for(bay) if fl else bay).speak(text)
    return to_slin16(audio)


def speakable(t):
    b = _bay()
    if b:
        return b.speakable(t)
    import speech_text
    return speech_text.for_ear(re.sub(r"\s+", " ", re.sub(r"[*_`#>]|https?://\S+", "", str(t or ""))).strip())


# ---------------------------------------------------------------- ARI (REST; its events come through ws_client.py)
def _auth(cfg=None):
    a = _ast(cfg)
    return "Basic " + base64.b64encode(f"{a['ari_user']}:{_secret(a['ari_password'])}".encode()).decode()


def ari(method, path, params=None, body=None, timeout=10):
    a = _ast()
    url = a["ari_url"].rstrip("/") + "/ari" + path + (("?" + urllib.parse.urlencode(params)) if params else "")
    data = json.dumps(body).encode() if body is not None else (b"" if method in ("POST", "PUT") else None)
    req = urllib.request.Request(url, data=data, method=method, headers={"Authorization": _auth(), "Content-Type": "application/json"})
    with languard.open_lan(req, timeout, reason="phone: asterisk ARI") as r:
        raw = r.read()
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}


def ari_quiet(method, path, params=None):
    try:
        return ari(method, path, params)
    except Exception:  # noqa: BLE001 - hanging up something already gone is fine
        return None


def _event_loop():
    delay = 2
    while not STATE["stop"]:
        a = _ast()
        url = a["ari_url"].rstrip("/").replace("http", "ws", 1) + "/ari/events?" + urllib.parse.urlencode({"app": a["app"], "subscribeAll": "false"})
        ws = None
        try:
            ws = WebSocket(url, {"Authorization": _auth()}, who="Asterisk", reason="phone: asterisk ARI events", hint="check ari_user / ari_password")
            ws.connect()
            STATE.update(connected=True, error="", ws=ws)
            delay = 2
            print(f"[phone] Asterisk connected ({a['ari_url']}, app {a['app']})", flush=True)
            while not STATE["stop"]:
                try:
                    ev = json.loads(ws.recv())
                except ValueError:
                    continue
                try:
                    dispatch(ev)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
        except Exception as e:  # noqa: BLE001
            if STATE["connected"] or STATE["error"] != str(e):
                print(f"[phone] Asterisk event stream: {str(e)[:160]} (retrying)", flush=True)
            STATE.update(connected=False, error=str(e)[:300])
        finally:
            if ws:
                ws.close()
        time.sleep(delay)
        delay = min(delay * 2, 60)


def dispatch(ev):
    t = ev.get("type")
    ch = ev.get("channel") or {}
    cid = ch.get("id")
    with LOCK:
        call = CALLS.get(CHANNELS.get(cid)) if cid else None
    if t == "StasisStart":
        args = ev.get("args") or []
        if call:
            if cid == call.channel:
                threading.Thread(target=call.on_answer, daemon=True, name=f"call {call.id}").start()
            elif cid == call.sir_channel:
                threading.Thread(target=call.on_sir_answer, daemon=True).start()
            return
        if args[:1] == ["in"]:
            threading.Thread(target=inbound, args=(ch, args), daemon=True, name="inbound call").start()
        return
    if not call:
        return
    if t == "ChannelDtmfReceived" and cid == call.channel:
        call.on_dtmf(ev.get("digit") or "")
    elif t in ("StasisEnd", "ChannelDestroyed", "ChannelHangupRequest"):
        if cid == call.channel:
            call.ended(ev.get("cause_txt") or ch.get("state") or "", int(ev.get("cause") or 0), answered=call.answered)
        elif cid == call.sir_channel and t != "ChannelHangupRequest":
            call.hangup()
    elif t == "ChannelStateChange" and cid == call.channel and ch.get("state") == "Ringing":
        call.status = "ringing"


# ---------------------------------------------------------------- one call
class Call:
    def __init__(self, kind, callee, number, script, begin=None, task="", fields=None, person=None, inbound=False,
                 on_done=None, opener=None):
        self.id = secrets.token_hex(5)
        self.record, self.recording = False, None
        self.kind, self.callee, self.number, self.script, self.begin = kind, callee, number, script, begin
        self.task, self.fields, self.person, self.inbound, self.on_done = task, fields or {}, person, inbound, on_done
        self.opener = opener            # spoken by Jarvis first (alerts); business calls wait for "hello"
        self.channel = f"jv{self.id}"
        self.media_channel = f"jv{self.id}m"
        self.sir_channel = None
        self.bridge = None
        self.status, self.answered, self.done = "dialing", False, False
        self.started, self.answered_at = time.time(), None
        self.transcript = []            # [(who, text)]
        self.utterances = queue.Queue()
        self.dtmf = []
        self.sock, self.peer = None, None
        self.fmt = wire_format()
        self.pt = 0 if self.fmt == "ulaw" else int(_ast().get("payload_type") or 118)
        self.seq, self.ts, self.ssrc = random.randint(0, 65535), random.randint(0, 2 ** 31), random.randint(0, 2 ** 31)
        self.playing = threading.Event()
        self.stop_play = threading.Event()
        self.hangup_after_play = False
        self.verified = not inbound
        self.trusted, self.code_len, self.keyed, self.wrong = False, 0, "", 0         # calls to his own person: was the phone code given? (phone_code.py)
        self.outcome = None
        self.summary = ""

    # ---- dialing
    def dial(self):
        a = _ast()
        params = {"endpoint": dial_string(self.number), "app": a["app"], "appArgs": f"out,{self.id}", "channelId": self.channel,
                  "timeout": int(a.get("ring_seconds") or 40)}
        cid = to_e164(a.get("caller_id") or "")
        if cid:
            params["callerId"] = cid
        with LOCK:
            CALLS[self.id] = self
            CHANNELS[self.channel] = self.id
        try:
            ari("POST", "/channels", params)
        except Exception as e:  # noqa: BLE001
            self.ended(f"could not dial: {str(e)[:160]}", 0, answered=False)
            raise
        _log("dial", self.callee, self.number, self.kind)
        threading.Thread(target=self._watchdog, daemon=True).start()

    def _watchdog(self):
        limit = 60 * float(_ast().get("max_minutes") or 10) + float(_ast().get("ring_seconds") or 40) + 10
        while not self.done and time.time() - self.started < limit:
            time.sleep(1)
        if not self.done:
            self.say_and_hang("I'm afraid I have to go now. Goodbye.") if self.answered else self.hangup()
            time.sleep(15)                     # the hangup event normally ends it; if Asterisk's events are down, end it here
            self.ended("time limit", 0, self.answered)

    # ---- media
    def _open_media(self):
        a = _ast()
        lo, hi = (a.get("media_ports") or [40000, 40099])[:2]
        last = None
        for port in random.sample(range(int(lo), int(hi) + 1), min(50, int(hi) - int(lo) + 1)):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.bind((a.get("media_bind") or "127.0.0.1", port))
                s.settimeout(0.5)
                self.sock, self.port = s, port
                return
            except OSError as e:
                last = e
                s.close()
        raise RuntimeError(f"no free media port in {lo}-{hi}: {last}")

    def on_answer(self):
        if self.done:
            return
        self.answered, self.answered_at, self.status = True, time.time(), "talking"
        a = _ast()
        try:
            if self.inbound:
                ari("POST", f"/channels/{self.channel}/answer")
            self.bridge = ari("POST", "/bridges", {"type": "mixing", "name": f"jarvis-{self.id}"}).get("id")
            ari("POST", f"/bridges/{self.bridge}/addChannel", {"channel": self.channel})
            self._open_media()
            with LOCK:
                CHANNELS[self.media_channel] = self.id
            ari("POST", "/channels/externalMedia", {"app": a["app"], "channelId": self.media_channel,
                                                    "external_host": f"{a.get('media_host') or '127.0.0.1'}:{self.port}",
                                                    "format": self.fmt, "encapsulation": "rtp", "transport": "udp",
                                                    "direction": "both", "data": f"media,{self.id}"})
            ari("POST", f"/bridges/{self.bridge}/addChannel", {"channel": self.media_channel})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.outcome = "error"
            self.summary = f"The line came up but I couldn't attach my ears to it ({str(e)[:100]})."
            self.hangup()
            return
        threading.Thread(target=self._rtp_in, daemon=True, name=f"rtp {self.id}").start()
        self._converse()

    def _media_peer(self):
        if self.peer:
            return self.peer
        for _ in range(20):                         # Asterisk tells us where it listens
            try:
                h = ari("GET", f"/channels/{self.media_channel}/variable", {"variable": "UNICASTRTP_LOCAL_ADDRESS"}).get("value")
                p = ari("GET", f"/channels/{self.media_channel}/variable", {"variable": "UNICASTRTP_LOCAL_PORT"}).get("value")
                if h and p:
                    self.peer = (h, int(p))
                    return self.peer
            except Exception:  # noqa: BLE001
                pass
            if self.peer:
                return self.peer
            time.sleep(0.1)
        return self.peer

    def _rtp_in(self):
        a = _ast()
        swap = bool(a.get("byteswap", True))
        floor = int(a.get("vad_threshold") or 450)
        end_frames = max(10, int(a.get("end_silence_ms") or 700) // 20)
        noise, voiced, quiet, speech, barge = float(floor) / 3, 0, 0, [], 0
        pre = []                                    # 200 ms kept from before speech starts
        while not self.done:
            try:
                pkt, addr = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(pkt) < 12 or pkt[0] >> 6 != 2:
                continue
            if not self.peer:
                self.peer = addr                    # symmetric RTP: answer where it comes from
            pt = pkt[1] & 0x7F
            if pt in (13, 19) or pt >= 96 and self.fmt == "ulaw":
                continue                            # comfort noise / events: not audio
            self.pt = pt
            off = 12 + 4 * (pkt[0] & 0x0F)
            if pkt[0] & 0x10 and len(pkt) >= off + 4:
                off += 4 + 4 * struct.unpack(">H", pkt[off + 2:off + 4])[0]
            pcm = from_wire(pkt[off:], self.fmt, swap)
            e = pcm_rms(pcm)
            thr = max(floor, noise * 3)
            if not speech:
                if e < thr:
                    noise = 0.95 * noise + 0.05 * e
                pre = (pre + [pcm])[-10:]
            loud = e >= thr
            if self.playing.is_set():               # sir/the callee talking over Jarvis: stop talking
                barge = barge + 1 if e >= thr * 1.6 else 0
                if barge >= 12:
                    self.stop_play.set()
                    barge = 0
                continue
            if loud:
                voiced += 1
                quiet = 0
                if not speech and voiced >= 3:
                    speech = list(pre)
                if speech:
                    speech.append(pcm)
            else:
                voiced = 0
                if speech:
                    speech.append(pcm)
                    quiet += 1
                    if quiet >= end_frames:
                        if len(speech) - quiet >= 12:   # at least ~0.25 s of real speech
                            self.utterances.put(b"".join(speech))
                        speech, quiet = [], 0
            if speech and len(speech) > 1500:           # 30 s monologue: hand it over anyway
                self.utterances.put(b"".join(speech))
                speech = []

    def play(self, pcm):
        """Send 16 kHz PCM to the caller in real time (20 ms RTP frames). Stops if they talk over it."""
        peer = self._media_peer()
        if not peer or not pcm:
            return False
        swap = bool(_ast().get("byteswap", True))
        self.stop_play.clear()
        self.playing.set()
        try:
            t0 = time.time()
            n = 0
            for i in range(0, len(pcm), FRAME * 2):
                if self.stop_play.is_set() or self.done:
                    return False
                chunk = pcm[i:i + FRAME * 2]
                if len(chunk) < FRAME * 2:
                    chunk += b"\x00" * (FRAME * 2 - len(chunk))
                payload = to_wire(chunk, self.fmt, swap)
                hdr = struct.pack(">BBHII", 0x80, self.pt & 0x7F, self.seq & 0xFFFF, self.ts & 0xFFFFFFFF, self.ssrc)
                self.seq += 1
                self.ts += FRAME // 2 if self.fmt == "ulaw" else FRAME   # RTP clock: 8 kHz for mu-law
                try:
                    self.sock.sendto(hdr + payload, peer)
                except OSError:
                    return False
                n += 1
                wait = t0 + n * 0.02 - time.time()
                if wait > 0:
                    time.sleep(wait)
            return True
        finally:
            self.playing.clear()

    def say(self, text):
        if self.inbound:                # Jarvis speaking to its own person (never to someone it rang for them)
            text = _fit(text)
        text = speakable(text)
        if not text:
            return True
        self.transcript.append(("Agent", text))
        try:
            pcm = speak_pcm(text)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.summary = self.summary or f"My voice failed during the call ({str(e)[:80]})."
            return False
        return self.play(pcm)

    def say_and_hang(self, text):
        self.say(text)
        time.sleep(0.3)
        self.hangup()

    def press(self, digits):
        try:
            ari("POST", f"/channels/{self.channel}/dtmf", {"dtmf": digits, "between": 120})
            self.transcript.append(("Agent", f"(pressed {digits})"))
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def on_dtmf(self, d):
        self.dtmf.append(d)
        self.utterances.put(("dtmf", d))

    # ---- the conversation
    def _code_in(self, heard):
        """Is that a code, said aloud? -> its digits, or None. It goes neither to the brain nor into the transcript."""
        if not self.code_len or self.trusted:
            return None
        said = phone_words.with_digits(heard, 3)
        found = re.sub(r"\D", "", said)
        named = re.search(r"\b(?:code|pin)\b", said, re.I)
        bare = not set(re.findall(r"[a-z]+", said.lower())) - {"it", "s", "is", "the", "my", "sure", "yes", "okay", "ok"}
        return found if len(found) >= 3 and named or len(found) == self.code_len and bare else None

    def _code_given(self, code):
        result = "locked" if self.wrong >= 3 else phone_code.check(STATE["cfg"] or {}, code)
        self.trusted = result == "ok"
        self.wrong += result != "ok"
        _log("code", self.number, result)
        self.say("Thank you, sir. I'll see to it." if self.trusted else "That didn't match. Once more, please." if result == "no" and self.wrong < 3
                 else "That doesn't match, I'm afraid. It waits for your yes in the app.")

    def _brain_turn(self, nudge=None):
        msgs = []
        for who, text in self.transcript[-30:]:
            msgs.append({"role": "assistant" if who == "Agent" else "user", "content": text})
        if nudge:
            msgs.append({"role": "user", "content": nudge})
        if not msgs or msgs[0]["role"] != "user":
            msgs.insert(0, {"role": "user", "content": "(the call has connected)"})
        merged = []                                  # strict user/assistant alternation for every brain
        for m in msgs:
            if merged and merged[-1]["role"] == m["role"]:
                merged[-1]["content"] += "\n" + m["content"]
            else:
                merged.append(dict(m))
        text, err = model(merged, self.script + CONTROLS, 220)
        if err or not text:
            return "Sorry, could you say that once more?", []
        tags = re.findall(r"\[(END|WAIT|CONNECT|DTMF:\s*[\d*#]+)\]", text, re.I)
        words = re.sub(r"\[[^\]]{0,40}\]", "", text).strip()
        return words, [t.upper().replace(" ", "") for t in tags]

    def _next(self, timeout):
        try:
            item = self.utterances.get(timeout=timeout)
        except queue.Empty:
            return None
        if isinstance(item, tuple):
            return item
        return ("speech", item)

    def _converse(self):
        if self.inbound:
            return self._inbound_converse()
        if getattr(self, "record", False) and self.bridge:
            try:                                    # the whole call, both sides, as a WAV on this machine
                ari("POST", f"/bridges/{self.bridge}/record", {"name": rec_name(self.id), "format": "wav",
                                                               "ifExists": "overwrite", "beep": "false"})
                self.recording = rec_name(self.id)
                _rec_note(self.recording)
                self.say(DISCLOSURE)                # said first, before anything else, on every recorded call
            except Exception as e:  # noqa: BLE001
                self.recording = None
                _log("record_failed", self.callee, str(e)[:120])
        if self.kind in OWN_CALLS:
            self.code_len = phone_code.digits(STATE["cfg"] or {})
        if self.opener:
            self.say(self.opener)
        silences = 0
        first = True
        while not self.done:
            item = self._next(5.0 if first else 9.0)
            if self.done:
                break
            if item is None:
                silences += 1
                if first and not self.opener:
                    words, tags = self._brain_turn("(the line is open but nobody has spoken; greet them and begin)")
                elif silences >= 3:
                    return self.say_and_hang("I'll try again later. Goodbye.")
                else:
                    words, tags = "Hello, are you there?", []
                first = False
            else:
                first, silences = False, 0
                if item[0] == "dtmf":
                    if self.code_len and not self.trusted:
                        self.keyed += item[1] if item[1].isdigit() else ""
                        if len(self.keyed) >= self.code_len or item[1] == "#" and self.keyed:
                            code, self.keyed = self.keyed, ""
                            self._code_given(code)
                    continue
                heard = hear(item[1])
                if not heard:
                    continue
                code = self._code_in(heard)
                if code:
                    self._code_given(code)
                    continue
                self.transcript.append(("User", heard))
                words, tags = self._brain_turn()
            if "WAIT" in tags and not words:
                continue
            for t in tags:
                if t.startswith("DTMF:"):
                    self.press(t[5:])
            if words:
                self.say(words)
            if "CONNECT" in tags:
                return self.connect_sir()
            if "END" in tags:
                time.sleep(0.3)
                return self.hangup()

    # ---- inbound: sir rings his own Jarvis
    def _inbound_converse(self):
        sir = "sir"                     # say() puts this person's own form of address in its place (address_link)
        if getattr(self, "prechecked", False):
            self.verified = True
            pin = ""
        else:
            pin = re.sub(r"\D", "", str(_tel().get("pin") or ""))
            if len(pin) < 4:
                return self.say_and_hang("This line isn't set up yet. Goodbye.")
            self.say("Jarvis here. Your PIN, please.")
        fails, digits = 0, ""
        while not self.done and not self.verified:
            item = self._next(12.0)
            attempt = None
            if item is None:
                fails += 1
            elif item[0] == "dtmf":
                if item[1] == "#":
                    attempt, digits = digits, ""
                else:
                    digits += item[1]
                    if len(digits) >= len(pin):
                        attempt, digits = digits, ""
            else:
                heard = hear(item[1])
                attempt = re.sub(r"\D", "", phone_words.with_digits(heard)) or None
            if attempt is not None:
                if secrets.compare_digest(attempt.encode(), pin.encode()):
                    self.verified = True
                    break
                fails += 1
            elif item is not None:
                continue
            if fails >= 3:
                _log("inbound_refused", self.number, "no correct PIN after 3 tries")
                return self.say_and_hang("Sorry. Goodbye.")
            self.say("That didn't match. Once more, please." if attempt is not None else "Your PIN, please.")
        if self.done:
            return
        self.say(f"Good to hear you, {sir}. What can I do?")
        person = _tel().get("person") or self.person or who_for()
        quiet = 0
        while not self.done:
            item = self._next(20.0)
            if item is None:
                quiet += 1
                if quiet >= 2:
                    return self.say_and_hang(f"I'll let you go, {sir}. Goodbye.")
                self.say(f"Still there, {sir}?")
                continue
            if item[0] == "dtmf":
                continue
            quiet = 0
            heard = hear(item[1])
            if not heard:
                continue
            self.transcript.append(("User", heard))
            if re.search(r"\b(bye|goodbye|that'?s all|that is all|hang up|thanks,? jarvis)\b", heard, re.I):
                return self.say_and_hang(f"Very good, {sir}. Goodbye.")
            try:
                r = _srv().ask(STATE["cfg"], person, heard)       # the full Jarvis: notes, web, tools, the confirm gate
                answer = r.get("answer") or f"I didn't get an answer, {sir}."
            except Exception as e:  # noqa: BLE001
                answer = f"Something went wrong, {sir}: {str(e)[:80]}."
            self.say(answer)

    # ---- hold-for-me: put sir on the line
    def connect_sir(self):
        cb = callback_number()
        if not cb or not self.bridge:
            self.say("I'm afraid I can't reach him right now. He'll call you back. Goodbye.")
            return self.hangup()
        a = _ast()
        self.sir_channel = f"jv{self.id}s"
        with LOCK:
            CHANNELS[self.sir_channel] = self.id
        params = {"endpoint": dial_string(cb), "app": a["app"], "appArgs": f"sir,{self.id}",
                  "channelId": self.sir_channel, "timeout": 30}
        if to_e164(a.get("caller_id") or ""):
            params["callerId"] = to_e164(a["caller_id"])
        try:
            ari("POST", "/channels", params)
            self.status = "connecting sir"
        except Exception:  # noqa: BLE001
            self.say("I couldn't reach him, I'm sorry. He'll call you back. Goodbye.")
            self.hangup()

    def on_sir_answer(self):
        try:
            ari("POST", f"/bridges/{self.bridge}/addChannel", {"channel": self.sir_channel})
            ari_quiet("DELETE", f"/channels/{self.media_channel}")    # Jarvis steps out; sir and the callee talk
            self.status, self.outcome = "connected to sir", "connected"
            self.transcript.append(("Agent", "(connected sir to the call)"))
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    # ---- the end
    def hangup(self):
        ari_quiet("DELETE", f"/channels/{self.channel}")
        if self.sir_channel and self.outcome != "connected":
            ari_quiet("DELETE", f"/channels/{self.sir_channel}")

    def ended(self, cause_txt="", cause=0, answered=False):
        with LOCK:
            if self.done:
                return
            self.done = True
        self.status = "ended"
        ari_quiet("DELETE", f"/channels/{self.media_channel}")
        if self.bridge:
            ari_quiet("DELETE", f"/bridges/{self.bridge}")
        try:
            if self.sock:
                self.sock.close()
        except OSError:
            pass
        if not answered and not self.outcome:
            self.outcome = {17: "busy", 18: "no answer", 19: "no answer", 21: "declined", 1: "not a working number",
                            28: "not a working number", 34: "line busy (network)"}.get(cause, "no answer")
        with LOCK:
            for k in [k for k, v in CHANNELS.items() if v == self.id]:
                CHANNELS.pop(k, None)
        threading.Thread(target=self._report, daemon=True, name=f"report {self.id}").start()

    def text(self):
        return "\n".join(f"{w}: {t}" for w, t in self.transcript)

    def _report(self):
        try:
            report(self)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        finally:
            if self.on_done:
                try:
                    self.on_done(self)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
            with LOCK:
                CALLS.pop(self.id, None)
                RECENT.append({"callee": self.callee, "number": self.number, "kind": self.kind, "outcome": self.outcome,
                               "summary": self.summary, "ended": time.time(), "recording": getattr(self, "recording", None),
                               "seconds": int(time.time() - (self.answered_at or self.started)) if self.answered_at else 0,
                               "transcript": self.text()[:6000]})
                del RECENT[:-20]


RECENT = []
RECORD_RE = re.compile(r"\b(?:and |then )?record(?:ing)? (?:it|the call|this call|that call|the conversation)\b|\b(?:recorded|record) call\b|"
                       r"\bwhile (?:you'?re |you are )?recording\b|\bkeep a recording\b", re.I)
RECORD_DAYS = 30
DISCLOSURE = "Hello, this is Jarvis, an assistant. This call may be recorded."


def wants_recording(task):
    """Only when sir asks for it in the request ("call Luigi's and record it"). Never for calls to family."""
    return bool(RECORD_RE.search(str(task or "")))


def rec_name(call_id):
    return f"jarvis-{re.sub(r'[^a-f0-9]', '', str(call_id))[:16]}"


def _log(kind, *bits):
    try:
        os.makedirs(tools.DATA, exist_ok=True)
        new = not os.path.exists(LOG)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": int(time.time()), "kind": kind, "bits": [str(b)[:300] for b in bits]}) + "\n")
        if new:
            os.chmod(LOG, 0o600)
    except OSError:
        pass


def report(call):
    """Over: in a sentence, for the card, the history and everything else that call_report.py does with it."""
    transcript = call.text()
    answered = call.answered and any(w == "User" for w, _ in call.transcript)
    known = None
    if call.outcome in ("connected",):
        known = f"I reached a person at {call.callee} and put you through, sir.", "connected"
    elif not call.answered:
        known = f"{call.callee} didn't pick up, sir ({call.outcome}).", call.outcome or "no answer"
    elif call.kind in (*OWN_CALLS, "incoming"):
        # a call to the person themselves: no business outcome, price or contact to report — just what happened
        secs = int(time.time() - (call.answered_at or call.started))
        said = [x for w, x in call.transcript if w == "User" and x.strip()]
        what = (call.task or "your call").strip().rstrip(".")
        known = (f"I rang you about {what}; you said: \u201c{said[-1][:160]}\u201d" if said else
                 f"I rang you about {what}. You picked up and the call ended after {secs} seconds."), "done"
    if call.summary and not answered:
        known = call.summary, known[1] if known else "done"
    rec = {"id": call.id, "callee": call.callee, "number": call.number, "kind": call.kind, "task": call.task, "fields": dict(call.fields), "details": call.fields.get("details", ""),
           "transcript": transcript if answered else "", "status": "ended", "person": call.person, "trusted": call.trusted,
           "recording": f"/phone/recording?id={call.recording}" if getattr(call, "recording", None) else ""}
    if call.kind == "sweep-leg":                     # the ring-round puts the answers together itself
        call.summary, call.outcome = known or call_report.read(rec)[:2]
    else:
        call_report.finished(rec, known)
        call.summary, call.outcome = rec["summary"], rec["outcome"]
    _log("ended", call.callee, call.number, call.kind, call.outcome, call.summary)


# ---------------------------------------------------------------- this line, for calls_link.py
def _card(call_id):
    """What the page's call card shows of a call on this line."""
    with LOCK:
        call = CALLS.get(call_id)
    if not call:
        return None
    said = (call_report.LIVE.get(call_id) or {}).get("summary") if call.done else ""            # with the question about the calendar, if there is one
    return {"status": ("ended" if call.answered else "not_connected") if call.done else ("ongoing" if call.answered else "registered"),
            "done": call.done, "callee": call.callee, "summary": said or call.summary or "", "outcome": call.outcome or "",
            **({"recording": f"/phone/recording?id={call.recording}"} if getattr(call, "recording", None) and call.done else {})}


def _place(errand):
    languard.set_reason("phone: asterisk call")
    call, err = place(errand["kind"], errand["callee"], errand["number"], errand.get("task") or "", fields=errand.get("fields"),
                      opener=errand.get("opener"), script=errand.get("script"))
    return (call.id if call else None), err


OWN = types.SimpleNamespace(
    name="asterisk", place=_place, call=_card, refuse=lambda number: dial_ok(number), rounds=False, asks_code=lambda: phone_code.digits(STATE["cfg"] or {}) > 0, calls_back=False,
    ready=lambda: None if ready() else "the phone line isn't connected right now, sir" + (f" ({STATE['error'][:80]})" if STATE["error"] else ""),
    remark=lambda errand: " I'll record it and tell them so at the start." if wants_recording(errand["task"]) else "")


# ---------------------------------------------------------------- inbound
def inbound(ch, args):
    a = _ast()
    frm = to_e164(args[1] if len(args) > 1 else (ch.get("caller") or {}).get("number") or "") or ""
    if a.get("family_routed") and args[2:3] == ["verified"]:
        # the family line: Asterisk already took this person's code and the front door checked it (code + their phone)
        call = Call("incoming", "sir", frm, "", inbound=True, person=_tel().get("person"))
        call.prechecked = True
        call.channel = ch.get("id")
        with LOCK:
            CALLS[call.id] = call
            CHANNELS[call.channel] = call.id
        _log("inbound", frm, "family code")
        call.on_answer()
        return
    if a.get("family_routed"):
        _log("inbound_refused", frm or "unknown", "family line: calls come only through the code check")
        ari_quiet("DELETE", f"/channels/{ch.get('id')}")
        return
    allow = {callback_number()} | {to_e164(x) for x in (a.get("inbound_allow") or [])}
    allow.discard(None)
    if not a.get("inbound") or frm not in allow:
        _log("inbound_refused", frm or "unknown", "inbound off" if not a.get("inbound") else "not on the allowlist")
        ari_quiet("DELETE", f"/channels/{ch.get('id')}")
        return
    call = Call("incoming", "sir", frm, "", inbound=True, person=_tel().get("person"))
    call.channel = ch.get("id")
    with LOCK:
        CALLS[call.id] = call
        CHANNELS[call.channel] = call.id
    _log("inbound", frm)
    call.on_answer()


# ---------------------------------------------------------------- what the tools call
def busy_with(number):
    with LOCK:
        return any(c.number == number and not c.done for c in CALLS.values())


def place(kind, callee, number, task, fields=None, opener=None, script=None, on_done=None, record=None):
    err = dial_ok(number)
    if err:
        return None, err
    if busy_with(number):
        return None, f"I'm already on a call with {pretty(number)}"
    if not ready():
        return None, "the phone line isn't connected to Asterisk right now" + (f" ({STATE['error'][:100]})" if STATE["error"] else "")
    if script is None:
        script, _ = script_for(kind, callee, fields, task)
    call = Call(kind, callee, number, script, task=task, fields=fields, opener=opener, on_done=on_done)
    call.record = bool(wants_recording(task) if record is None else record) and kind not in ("alert", "brief", "self", "incoming")
    try:
        call.dial()
    except Exception as e:  # noqa: BLE001
        return None, f"Asterisk wouldn't place the call ({str(e)[:120]})"
    return call, None


def phone_task(cfg, person, a):
    """The phone_call tool (sir has already said yes: it is a 'spend' tool)."""
    languard.set_reason("phone: asterisk call")
    task = str(a.get("task") or "").strip()
    if not task:
        raise tools.ToolError("who should I call, and what for?")
    if calls_link.is_self_call(task):
        cid, err = calls_link.call_me("the call you asked for", task)
        return {"ok": bool(cid), "say": "Ringing your cell now, sir." if cid else None, "error": err}
    c = calls_link.understand(task)
    callee, kind = c.get("callee") or "them", c.get("type") or "general"
    if kind == "sweep":
        return sweep(c, task, person)
    number = to_e164(str(a.get("number") or "")) or c.get("number") or phone_words.find_number(task) or calls_link.look_up(callee)
    if not number:
        return {"ok": False, "error": f"I couldn't find a number for {callee}; tell me the number and I'll ring them."}
    call, err = place(kind, callee, number, task, fields=c.get("fields"))
    if err:
        return {"ok": False, "error": err}
    return {"ok": True, "say": f"Ringing {callee} at {pretty(number)} now, sir. I'll report back when it's done.",
            "call": call.id, "number": number, "callee": callee}


def sweep(c, task, person):
    ask = (c.get("fields") or {}).get("ask") or task
    names = [str(n).strip() for n in ((c.get("fields") or {}).get("callees") or []) if str(n).strip()][:5]
    entries = []
    for n in names:
        num = calls_link.look_up(n)
        if num and not dial_ok(num):
            entries.append((n, num))
    if len(entries) < 2:
        return {"ok": False, "error": "a sweep needs numbers for at least two places; name them or give me their numbers"}
    results, left = {}, {"n": len(entries)}
    lk = threading.Lock()

    def done(call):
        with lk:
            results[call.callee] = f"{call.outcome}: {call.summary}"
            left["n"] -= 1
            last = left["n"] == 0
        if last:
            body = "\n".join(f"• {k} — {v}" for k, v in results.items())
            b = _bay()
            if b:
                b.raise_card("notify", f"📞 Sweep: {ask[:80]}", body, source="calls", speak=False)
    placed = []
    for n, num in entries:
        call, err = place("sweep-leg", n, num, ask, fields={"question": ask}, on_done=done,
                          script=script_for("inquiry", n, {"question": ask}, ask)[0])
        if call:
            placed.append(n)
        else:
            done(type("X", (), {"callee": n, "outcome": "not placed", "summary": err})())
    return {"ok": bool(placed), "say": f"Ringing {', '.join(placed)} now, sir. I'll compare the answers when they're in."}


def phone_calls(cfg, person, a):
    with LOCK:
        live = [{"callee": c.callee, "status": c.status, "seconds": int(time.time() - c.started)} for c in CALLS.values() if not c.done]
        recent = list(RECENT[-8:])
    return {"ok": True, "live": live, "recent": [{"callee": r["callee"], "outcome": r["outcome"], "summary": r["summary"],
                                                   "when": time.strftime("%a %H:%M", time.localtime(r["ended"]))} for r in recent]}


def hang_up(cfg, person, a):
    q = str(a.get("callee") or "").lower()
    n = 0
    with LOCK:
        targets = [c for c in CALLS.values() if not c.done and (not q or q in c.callee.lower())]
    for c in targets:
        c.hangup()
        n += 1
    return {"ok": True, "say": f"Hung up {n} call{'s' if n != 1 else ''}, sir." if n else "There's no call on the line, sir."}


# ---------------------------------------------------------------- boot + routes
def _register():
    tools.register("phone_call", "Phone a business or person for sir on the house phone line (book a table, ask opening hours, "
                   "cancel or reschedule, chase an order, get a person on the line and connect sir, or ring several places "
                   "with the same question). Finds the number if sir gave none. Always asks sir first.",
                   {"task": {"type": "string", "description": "who to call and what to get done, in sir's words", "required": True},
                    "number": {"type": "string", "description": "the number, if sir said one"}},
                   "spend", phone_task, available=lambda cfg: configured(cfg), group="phone",
                   summary=lambda a: f"phone for you: {a.get('task')}")
    tools.register("call_me", "Ring sir's own cell phone right now with a message (an alert or a reminder).",
                   {"headline": {"type": "string", "description": "what the call is about", "required": True},
                    "details": {"type": "string", "description": "what to tell him"}}, "act",
                   lambda cfg, p, a: (lambda r: {"ok": bool(r[0]), "say": "Ringing your phone now, sir." if r[0] else None, "error": r[1]})(
                       calls_link.call_me(str(a.get("headline") or "a reminder"), str(a.get("details") or ""))),
                   available=lambda cfg: configured(cfg), group="phone")
    tools.register("phone_calls", "What calls are on the line right now and how the last ones went.", {}, "read", phone_calls,
                   available=lambda cfg: configured(cfg), group="phone")
    tools.register("hang_up", "Hang up a call Jarvis is on (all of them if no name is given).",
                   {"callee": {"type": "string", "description": "who the call is with"}}, "act", hang_up,
                   available=lambda cfg: configured(cfg), group="phone")
    if hasattr(tools, "group_words"):
        tools.group_words("phone", r"hang ?up|book|reserv|appointment|table for|sweep|on the line|put me through|connect me")
    tools.SENDERS["call"] = lambda cfg, job: calls_link.call_me(str(job.get("message") or "your reminder"), str(job.get("details") or ""))
    tools.SENDERS["brief"] = lambda cfg, job: calls_link.brief_call()


def boot(cfg):
    STATE["cfg"] = cfg
    if provider(cfg) != "asterisk":
        return
    _register()
    calls_link.use_line(OWN)                    # from here on every call goes out on this line
    if not configured(cfg):
        print("[phone] telephony.provider is asterisk, but the ARI password is still a placeholder: see deploy/sections/E.md", flush=True)
        return
    if not STATE["booted"]:
        STATE["booted"] = True
        STATE["ws_thread"] = threading.Thread(target=_event_loop, daemon=True, name="asterisk events")
        STATE["ws_thread"].start()
        threading.Thread(target=_prune_loop, daemon=True, name="call recordings: 30-day cleanup").start()
    if _tel(cfg).get("brief_daily_at") and not any(j.get("channel") == "brief" for j in tools.load_json("schedule.json", [])):
        try:
            tools.schedule({"at": tools.parse_when(_tel(cfg)["brief_daily_at"]), "channel": "brief", "message": "morning briefing",
                            "repeat": "daily", "for": who_for(cfg)})
        except Exception:  # noqa: BLE001
            traceback.print_exc()


def panel_state(cfg):
    """The Calls panel: which line is active, what it still needs, live calls and recent calls (with transcripts)."""
    try:
        import bay_adapter
        retell = bool(bay_adapter.retell_active(cfg))
    except Exception:  # noqa: BLE001
        retell = False
    prov = provider(cfg)
    active = "asterisk" if prov == "asterisk" else ("retell" if retell else None)
    missing = []
    try:
        import config_needs as N
        ids = ("asterisk", "asterisk_install") if prov == "asterisk" else ("retell",)
        for it in N.checklist(cfg, {"phone_link": {"ready": ready(cfg)}}):
            if it["id"] in ids and it["state"] != "ready":
                missing.append({"what": it["tool"], "kind": it["kind"], "how": it["how"],
                                "fields": [f for f, _, _ in N.missing_fields(cfg, it)]})
    except Exception:  # noqa: BLE001
        pass
    live, recent = [], []
    with LOCK:
        for c in CALLS.values():
            if not c.done:
                live.append({"line": "asterisk", "callee": c.callee, "kind": c.kind, "status": c.status,
                             "seconds": int(time.time() - c.started), "can_hang_up": True})
        for r in RECENT[-12:]:
            recent.append({"line": "asterisk", "callee": r["callee"], "kind": r.get("kind"), "outcome": r.get("outcome"),
                           "summary": r.get("summary"), "ended": r.get("ended"), "seconds": r.get("seconds", 0),
                           "transcript": r.get("transcript", "")})
    if active == "retell":
        try:
            with call_report.LOCK:
                for v in call_report.LIVE.values():
                    row = {"line": "retell", "callee": v.get("callee"), "kind": v.get("kind"), "status": v.get("status"),
                           "outcome": v.get("outcome"), "summary": v.get("summary"), "transcript": str(v.get("transcript") or "")[:6000],
                           "seconds": int(time.time() - v["started"]) if v.get("started") else 0, "ended": v.get("ended_at")}
                    if v.get("done"):
                        recent.append(row)
                    else:
                        live.append(dict(row, can_hang_up=False))
            for r in call_report.history(most=12):
                recent.append({"line": "retell", "callee": r.get("callee"), "kind": r.get("kind"), "outcome": r.get("outcome"),
                                   "summary": r.get("summary"), "ended": r.get("ts"), "seconds": 0, "transcript": ""})
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    seen, uniq = set(), []
    for r in sorted(recent, key=lambda r: -(r.get("ended") or 0)):
        k = (r.get("callee"), r.get("summary"))
        if k in seen:
            continue
        seen.add(k); uniq.append(r)
    return {"active": active, "provider": prov, "ready": (ready(cfg) if prov == "asterisk" else retell),
            "asterisk": status(cfg) if prov == "asterisk" else None, "missing": missing, "live": live, "recent": uniq[:12],
            "callback": pretty(callback_number(cfg)) if callback_number(cfg) else None,
            "can_call": "phone_call" in {t["name"] for t in tools.available(cfg)},
            "can_call_me": "call_me" in {t["name"] for t in tools.available(cfg)}}


def _person(payload):
    """The same name the chat uses (in family mode: this copy's owner), so the call card finds the chat's waiting yes."""
    s = _srv()
    if hasattr(s, "clean_person"):
        return s.clean_person((payload or {}).get("person"))
    return re.sub(r"[^\w .'-]", "", str((payload or {}).get("person") or "guest"))[:40] or "guest"


def recording_file(name):
    """The WAV Asterisk stored for a call (via ARI, this machine only), or None."""
    if not re.fullmatch(r"jarvis-[a-f0-9]{1,16}", str(name or "")):
        return None
    a = _ast()
    req = urllib.request.Request(a["ari_url"].rstrip("/") + f"/ari/recordings/stored/{name}/file",
                                 headers={"Authorization": _auth()})
    try:
        with languard.open_lan(req, 30, reason="phone: a call recording") as r:
            return r.read()
    except Exception:  # noqa: BLE001
        return None


def prune_recordings(days=RECORD_DAYS):
    """Delete Jarvis's call recordings older than `days` (Asterisk keeps them in its spool on this machine)."""
    try:
        stored = ari("GET", "/recordings/stored") or []
    except Exception:  # noqa: BLE001
        return 0
    gone = 0
    for rec in stored if isinstance(stored, list) else []:
        name = str(rec.get("name") or "")
        if not name.startswith("jarvis-"):
            continue
        made = _rec_time(name)
        if made and time.time() - made > days * 86400:
            if ari_quiet("DELETE", f"/recordings/stored/{name}") is not None:
                gone += 1
    return gone




def _rec_time(name):
    return (tools.load_json("phone-recordings.json", {}) or {}).get(name)


def _rec_note(name):
    d = tools.load_json("phone-recordings.json", {}) or {}
    d[name] = time.time()
    d = {k: v for k, v in d.items() if time.time() - v < (RECORD_DAYS + 2) * 86400}
    tools.save_json("phone-recordings.json", d, private=True)


def _prune_loop():
    while not STATE["stop"]:
        try:
            prune_recordings()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        for _ in range(3600):
            if STATE["stop"]:
                return
            time.sleep(6)


def handle(handler, method, path, payload):
    p = path.split("?")[0]
    cfg = STATE["cfg"] or getattr(getattr(handler, "server", None), "cfg", None) or {}
    if p == "/phone/recording" and method == "GET":
        name = (urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get("id") or [""])[0]
        data = recording_file(name)
        if not data:
            handler._json({"error": "that recording isn't here (they're kept 30 days)"}, 404)
            return True
        handler.send_response(200)
        handler.send_header("Content-Type", "audio/wav")
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Content-Disposition", f'inline; filename="{name}.wav"')
        handler.end_headers()
        handler.wfile.write(data)
        return True
    if p == "/api/phone" and method == "GET":
        handler._json(status(cfg))
        return True
    if p == "/phone/panel" and method == "GET":
        handler._json(panel_state(cfg))
        return True
    if method != "POST" or not p.startswith("/phone/"):
        return False
    who = _person(payload)
    avail = {t["name"] for t in tools.available(cfg)}
    if p == "/phone/prepare":                      # the same gate as chat: nothing dials until sir confirms
        if "phone_call" not in avail:
            handler._json({"error": "the phone line isn't set up yet"}, 400)
            return True
        task = str((payload or {}).get("task") or "").strip()[:400]
        if not task:
            handler._json({"error": "say who to call and what for"}, 400)
            return True
        r = tools.run(cfg, who, "phone_call", {"task": task})
        handler._json({"needs_confirmation": bool(r.get("needs_confirmation")), "summary": r.get("summary"),
                       "ok": r.get("ok"), "error": r.get("error")})
        return True
    if p == "/phone/confirm":
        pend = tools.pending_for(who)
        if not pend or pend.get("name") != "phone_call":
            handler._json({"error": "no call is waiting for your go-ahead"}, 400)
            return True
        ans = tools.answer_pending(cfg, who, "yes" if (payload or {}).get("yes") is True else "no", "phone_call")
        r = (ans or {}).get("result") or {}
        handler._json({"confirmed": bool(ans and ans.get("confirmed")), "ok": r.get("ok"), "say": r.get("say"), "error": r.get("error")})
        return True
    if p == "/phone/callme":
        if "call_me" not in avail:
            handler._json({"error": "the phone line isn't set up yet"}, 400)
            return True
        r = tools.run(cfg, who, "call_me", {"headline": str((payload or {}).get("headline") or "a call from Jarvis")[:120],
                                             "details": str((payload or {}).get("details") or "")[:400]})
        handler._json({"ok": r.get("ok"), "say": r.get("say"), "error": r.get("error")})
        return True
    if p == "/phone/hangup":
        if "hang_up" not in avail:
            handler._json({"error": "hanging up from here works on your own line only"}, 400)
            return True
        r = tools.run(cfg, who, "hang_up", {"callee": str((payload or {}).get("callee") or "")})
        handler._json({"ok": r.get("ok"), "say": r.get("say")})
        return True
    return False
