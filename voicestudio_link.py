#!/usr/bin/env python3
"""VOICESTUDIO: Jarvis in a CLONED (or designed) voice, made and spoken on sir's own Mac. Optional.

VoiceStudio (github.com/debpalash/VoiceStudio) is an open-source voice studio that runs on Apple Silicon (port 3900):
it clones a voice from a 5-20 s clip or designs one from a description, and speaks through an OpenAI-style
/v1/audio/speech. No key, nothing leaves the machine. V8.1 used it with ElevenLabs as the fallback; here the fallback
is the voice Jarvis already has (Kokoro on another computer, or this Mac), so a closed VoiceStudio can never silence him.

How it plugs in (no change to voice.py): at boot this module wraps the existing voice of the profile(s) named in
"use_for" with a StudioFirst voice: VoiceStudio when it is chosen and answering, the usual voice otherwise.
"use your cloned voice" / "back to your usual voice" switch it at runtime (tools voice_studio_use).

config.json -> "voicestudio": {"url": "http://127.0.0.1:3900", "profile": "Jarvis", "engine": "mlx-audio",
    "model_id": "mlx-community/csm-1b-8bit", "use_for": ["local"], "default_on": false, "language": "en"}
Make the voice with:  python3 setup_voice.py --clip clip.wav   (or --design "British, male, calm butler")
Clone only a voice you have the right to use.
"""
import io
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

import hub_home
import languard
import tools

DEFAULT_URL = "http://127.0.0.1:3900"
ENGINES = {"mlx-audio": "mlx-community/csm-1b-8bit", "voxcpm2": "openbmb/VoxCPM2"}   # both Apache-2.0 weights; OmniVoice is non-commercial
CLIPS = os.path.join(tools.DATA, "voice-clips")        # the only place a clone may be made from
MAX_CLIP = 10 * 1024 * 1024
CTX = {"cfg": {}, "wrapped": {}}
STATE = {"on": None, "last_error": "", "health": None, "health_ts": 0.0}
LOCK = threading.Lock()


def vcfg(cfg=None):
    return (cfg or CTX["cfg"] or {}).get("voicestudio") or {}


def configured(cfg=None):
    return bool(vcfg(cfg).get("url") or vcfg(cfg).get("profile"))


def url():
    return str(vcfg().get("url") or DEFAULT_URL).rstrip("/")


def engine():
    e = str(vcfg().get("engine") or "mlx-audio")
    return e if e in ENGINES else "mlx-audio"


def model_id():
    return str(vcfg().get("model_id") or ENGINES[engine()])


# ---------------------------------------------------------------------------------------------- HTTP (LAN only)
def _req(path, data=None, headers=None, timeout=10, method=None):
    req = urllib.request.Request(url() + path, data=data, headers=headers or {}, method=method)
    with languard.open_lan(req, timeout, reason=f"voicestudio: {path.split('?')[0]}") as r:
        return r.status, r.headers.get("Content-Type", ""), r.read()


def _get_json(path, timeout=4):
    try:
        _, _, body = _req(path, timeout=timeout)
        return json.loads(body.decode() or "{}"), None
    except urllib.error.HTTPError as e:
        return None, f"{path} {e.code}"
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:160]


def _post_json(path, obj, timeout=60):
    try:
        st, ct, body = _req(path, json.dumps(obj).encode(), {"Content-Type": "application/json"}, timeout)
        return body, ct, None
    except urllib.error.HTTPError as e:
        return b"", "", f"{path} {e.code}: {e.read().decode(errors='ignore')[:160]}"
    except Exception as e:  # noqa: BLE001
        return b"", "", str(e)[:160]


def _multipart(fields, files):
    b = "----jarvis" + uuid.uuid4().hex
    out = io.BytesIO()
    for k, v in fields.items():
        out.write(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    for k, (fn, data, mime) in files.items():
        out.write(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fn}\"\r\nContent-Type: {mime}\r\n\r\n".encode())
        out.write(data)
        out.write(b"\r\n")
    out.write(f"--{b}--\r\n".encode())
    return out.getvalue(), f"multipart/form-data; boundary={b}"


def alive(max_age=5.0):
    now = time.time()
    if now - STATE["health_ts"] < max_age:
        return STATE["health"] is not None
    h, err = _get_json("/health", timeout=1.5)
    STATE["health"], STATE["health_ts"] = (h if isinstance(h, dict) else None), now
    if err:
        STATE["last_error"] = err
    return STATE["health"] is not None


def profiles():
    d, err = _get_json("/profiles", timeout=6)
    if err or d is None:
        return [], err or "no reply"
    items = d.get("profiles", d.get("data", d)) if isinstance(d, dict) else d
    return [{"id": p.get("id") or p.get("profile_id"), "name": p.get("name", ""), "kind": p.get("kind", "")}
            for p in items or [] if isinstance(p, dict)], None


def select_engine():
    _, _, err = _post_json("/engines/select", {"family": "tts", "backend_id": engine(), "model_id": model_id()}, timeout=60)
    if err:
        STATE["last_error"] = err
    return not err


def clone(name, wav_bytes, filename="clip.wav", ref_text="", language="en"):
    """A clip (WAV/MP3, 5-20 s of one clean speaker) -> (profile_id, err)."""
    if not wav_bytes or len(wav_bytes) > MAX_CLIP:
        return None, "send a clip of 10 MB or less"
    mime = "audio/wav" if wav_bytes[:4] == b"RIFF" else "audio/mpeg"
    body, ct = _multipart({"name": name, "kind": "clone", "language": language, "ref_text": ref_text or ""},
                          {"ref_audio": (os.path.basename(filename), wav_bytes, mime)})
    try:
        _, _, raw = _req("/profiles", body, {"Content-Type": ct}, timeout=300)
        d = json.loads(raw.decode() or "{}")
        pid = d.get("id") or d.get("profile_id") or (d.get("profile") or {}).get("id")
        return (pid, None) if pid else (None, f"no id in reply: {raw[:160]!r}")
    except urllib.error.HTTPError as e:
        return None, f"/profiles {e.code}: {e.read().decode(errors='ignore')[:200]}"
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:200]


def speak(text, profile_id=None, timeout=90):
    """text -> (wav_bytes, err). The saved profile, or voice DESIGN (description + seed) when there is none."""
    v = vcfg()
    req = {"model": model_id(), "input": text, "response_format": "wav", "speed": float(v.get("speed") or 1.0),
           "language": v.get("language", "en")}
    if profile_id:
        req["voice"] = profile_id
    elif v.get("description"):
        req.update({"voice": "design", "description": v["description"], "seed": int(v.get("seed", 7))})
    else:
        return None, "no VoiceStudio profile or design configured"
    body, ct, err = _post_json("/v1/audio/speech", req, timeout=timeout)
    if err:
        return None, err
    if body[:4] != b"RIFF":
        return None, f"VoiceStudio sent {ct or 'non-WAV'} instead of audio/wav"
    return body, None


# ---------------------------------------------------------------------------------------------- the voice wrapper
def active():
    if STATE["on"] is None:
        st = tools.load_json("voicestudio.json", {})
        STATE["on"] = bool(st.get("on", vcfg().get("default_on", False)))
    return STATE["on"]


class StudioFirst:
    """Looks like a voice.VoiceBay to server.py. VoiceStudio when switched on and answering; the usual voice otherwise."""

    def __init__(self, inner, mode):
        self.inner, self.mode = inner, mode
        self.studio = None
        try:
            import voice
            spec = {"kind": "voicestudio", "url": url(), "engine": engine(), "model_id": model_id(),
                    "profile": vcfg().get("profile", "Jarvis"), "language": vcfg().get("language", "en")}
            self.studio = voice.VoiceBay(spec, hub_home.HOME, f"studio-{mode}")      # its own cache: voice-cache/studio-<mode>/
            self.studio.in_use = lambda: bool(active())
            self.studio.start()
        except Exception as e:  # noqa: BLE001
            STATE["last_error"] = f"wrapper: {e}"
        self.in_use = getattr(inner, "in_use", lambda: True)

    def _studio_ok(self):
        return active() and alive() and (bool(self.studio) or bool(vcfg().get("description")))

    @property
    def header(self):
        return ("local:studio-" + str(vcfg().get("profile", "Jarvis"))) if self._studio_ok() else self.inner.header

    def speak(self, text):
        if self._studio_ok():
            try:
                if vcfg().get("description") and not vcfg().get("profile"):          # a designed voice: no profile to look up
                    wav, err = speak(" ".join(str(text or "").split()))
                    if wav:
                        return wav, False
                    raise RuntimeError(err)
                return self.studio.speak(text)
            except ValueError:
                raise
            except Exception as e:  # noqa: BLE001 - VoiceUnavailable and friends: the usual voice takes over
                STATE["last_error"] = f"speak: {str(e)[:140]}"
        return self.inner.speak(text)

    def healthy(self):
        return (self._studio_ok() and self.studio.healthy()) or self.inner.healthy()

    def status(self):
        s = dict(self.inner.status()) if hasattr(self.inner, "status") else {}
        s["studio"] = {"on": active(), "answering": alive(), "profile": vcfg().get("profile"), "engine": engine()}
        return s

    def __getattr__(self, k):                     # anything else (stats, last_error...) comes from the usual voice
        return getattr(self.inner, k)


def srv():
    m = sys.modules.get("__main__")
    if m is not None and hasattr(m, "VOICES"):
        return m
    import server
    return server


def wrap_voices(cfg):
    if not configured(cfg):
        return []
    s = srv()
    use = vcfg(cfg).get("use_for") or ["local"]
    use = [use] if isinstance(use, str) else list(use)
    done = []
    for mode, bay in list(s.VOICES.items()):
        if (mode in use or "all" in use) and not isinstance(bay, StudioFirst):
            s.VOICES[mode] = CTX["wrapped"][mode] = StudioFirst(bay, mode)
            done.append(mode)
    return done


# ---------------------------------------------------------------------------------------------- tools + routes
def _set_on(on):
    with LOCK:
        STATE["on"] = bool(on)
        tools.save_json("voicestudio.json", {"on": STATE["on"]})


def _tool_use(cfg, person, a):
    on = bool(a.get("on", True))
    if on and not CTX["wrapped"]:
        return {"ok": False, "error": "VoiceStudio is not set up for this Jarvis (config.json 'voicestudio', then restart)"}
    if on and not alive(0):
        return {"ok": False, "error": f"VoiceStudio is not answering at {url()}; open the VoiceStudio app on the Mac"}
    _set_on(on)
    return {"ok": True, "say": "My cloned voice, sir." if on else "Back to my usual voice, sir."}


def _tool_profiles(cfg, person, a):
    ps, err = profiles()
    return {"ok": not err, "profiles": [p["name"] for p in ps], "current": vcfg().get("profile"), "error": err}


def _safe_clip(name):
    p = os.path.realpath(os.path.join(CLIPS, str(name or "")))
    return p if p.startswith(os.path.realpath(CLIPS) + os.sep) and os.path.isfile(p) else None


def _tool_clone(cfg, person, a):
    p = _safe_clip(a.get("clip"))
    if not p:
        have = sorted(os.listdir(CLIPS)) if os.path.isdir(CLIPS) else []
        return {"ok": False, "error": f"put the clip in data/voice-clips/ first (there now: {', '.join(have) or 'nothing'})"}
    with open(p, "rb") as f:
        pid, err = clone(str(a.get("name") or "Jarvis")[:40], f.read(), os.path.basename(p), str(a.get("transcript") or ""))
    return {"ok": bool(pid), "profile_id": pid, "error": err,
            "say": f"The voice “{a.get('name') or 'Jarvis'}” is made, sir. Set it as voicestudio.profile to use it." if pid else None}


tools.group_words("voice", r"voice|clone|cloned|sound like|accent|voicestudio|voice studio")
tools.register("voice_studio_use", "Switch Jarvis to his cloned VoiceStudio voice (on=true) or back to the usual voice (on=false).",
               {"on": {"type": "boolean", "description": "true = cloned voice, false = usual voice", "required": True}},
               "act", _tool_use, available=lambda cfg: configured(cfg), group="voice")
tools.register("voice_studio_profiles", "List the voices saved in VoiceStudio on the Mac.", {}, "read", _tool_profiles,
               available=lambda cfg: configured(cfg), group="voice")
tools.register("voice_studio_clone", "Make a new cloned voice in VoiceStudio from a clip sir saved in data/voice-clips/ "
               "(5-20 s, one clean speaker he has the right to use).",
               {"clip": {"type": "string", "description": "file name in data/voice-clips/", "required": True},
                "name": {"type": "string", "description": "what to call the voice"},
                "transcript": {"type": "string", "description": "the words spoken in the clip, if known"}},
               "act", _tool_clone, available=lambda cfg: configured(cfg), group="voice")


def boot(cfg):
    CTX["cfg"] = cfg
    if configured(cfg):
        os.makedirs(CLIPS, exist_ok=True)
        modes = wrap_voices(cfg)
        print(f"  voicestudio: {url()} for {', '.join(modes) or 'no voice'} ({'on' if active() else 'off until asked'})", flush=True)


def status(cfg=None):
    if not configured(cfg):
        return {"configured": False}
    return {"configured": True, "on": active(), "answering": alive(), "for": sorted(CTX["wrapped"]), "engine": engine(),
            "profile": vcfg(cfg).get("profile"), "last_error": STATE["last_error"][:160]}
