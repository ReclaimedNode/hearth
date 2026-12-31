#!/usr/bin/env python3
"""Voice bay for Knowledge Galaxy / Jarvis. Python 3 standard library only.

server.py soft-imports this module: if it is missing or broken, Jarvis still boots and the
browser falls back to its own Web Speech voice.

config.json -> "voice":
  kind        "mlx-audio"   an OpenAI-style speech server such as mlx_audio.server (Kokoro on another computer)
              "macos-say"   the speech engine built into macOS (/usr/bin/say), in this process: no server, no download
              "voicestudio" a VoiceStudio app (/health, /profiles, /engines/select)
              "kokoro-local" Kokoro in THIS process on the CPU (kokoro-onnx; `install.sh --with-local-voice`, 1.23.0): no
                            server. model_id = the .onnx file, voices = the voices .bin (relative to this folder, or
                            absolute), site = a venv holding kokoro-onnx (the installer uses /opt/hearth-local)
              "openai"      any OpenAI-style speech server (/v1/models, /v1/audio/speech returning WAV), e.g. Speaches
                            or Kokoro-FastAPI on Linux (1.22.0): nothing is loaded, the model is named on each request
  url         base URL of the speech server (a server on the LAN, not necessarily this machine)
  engine      VoiceStudio backend_id to pin (voicestudio only)
  model_id    TTS model to pin and request
  profile     display name; for voicestudio it is looked up in GET /profiles to find the id
  voice_id    voice to request (mlx-audio and openai; e.g. Kokoro "bm_george"); defaults to profile
  language    sent as "language" on every request (not for "openai")
  api_key     optional; sent as "Authorization: Bearer ..." (a Speaches server started with an API key)
  extra       optional dict merged into every speech request (e.g. {"lang_code": "b"})
"""
import hashlib
import io
import json
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request

from languard import open_lan  # required: without the LAN guard the voice bay refuses to load

MAX_CHARS = 600            # one request is capped at this many characters
HEALTH_TIMEOUT = 1.0       # GET /health must answer within one second or the browser voice takes over
WARM_IDLE_SECONDS = 600    # render "Standing by." after 10 idle minutes
WARM_LINE = "Standing by."
SPEECH_TIMEOUT = 60



def _touch(path):
    try:
        os.utime(path)                             # recently heard lines survive the cache prune
    except OSError:
        pass

KOKORO = {"key": None, "engine": None, "lock": threading.Lock()}
KOKORO_DIR = ".cache/kokoro"
KOKORO_MODEL = KOKORO_DIR + "/kokoro-v1.0.onnx"
KOKORO_VOICES = KOKORO_DIR + "/voices-v1.0.bin"


def _wav16(samples, rate):
    """float samples in -1..1 -> a 16-bit mono WAV, standard library only."""
    import wave
    try:
        import numpy                                   # comes with kokoro-onnx
        frames = (numpy.clip(numpy.asarray(samples, dtype="float32"), -1, 1) * 32767).astype("<i2").tobytes()
    except ImportError:
        import array
        pcm = array.array("h", (max(-32768, min(32767, int(x * 32767))) for x in samples))
        if sys.byteorder == "big":
            pcm.byteswap()
        frames = pcm.tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(int(rate)); w.writeframes(frames)
    return buf.getvalue()


class VoiceUnavailable(Exception):
    """The speech server cannot be used right now; the caller should use the browser voice."""


class VoiceBay:
    def __init__(self, cfg, root, name="default"):
        v = dict(cfg or {})
        self.name = name
        self.kind = v.get("kind", "voicestudio")
        self.url = os.environ.get("KG_VOICE_URL_" + name.upper(), os.environ.get("KG_VOICE_URL", v.get("url", "http://127.0.0.1:3900"))).rstrip("/")
        self.engine = v.get("engine", "")
        self.model_id = v.get("model_id", "")
        self.profile = v.get("profile", "Jarvis")
        self.voice_id = v.get("voice_id") or None
        self.language = v.get("language", "en")
        self.extra = v.get("extra") or {}
        key = str(v.get("api_key") or "").strip()
        self.api_key = "" if key.lower() in ("", "none") or key.startswith("PUT-") else key
        self.root = root
        if self.kind == "kokoro-local":
            self.model_id = self.model_id or KOKORO_MODEL
            self.voices = v.get("voices") or KOKORO_VOICES
            self.site = v.get("site") or ""          # a venv holding kokoro-onnx (the installer's /opt/hearth-local/venv)
            self.voice_id = self.voice_id or "bm_george"
            if self.language in ("", "en"):
                self.language = "en-gb" if self.voice_id[:1] == "b" else "en-us"
        self.cache_dir = os.path.join(root, "voice-cache", name)
        os.makedirs(self.cache_dir, exist_ok=True)
        self.lock = threading.Lock()
        self.engine_up = False          # True while the current engine run is known-good
        self.profile_id = self.voice_id if self.kind != "voicestudio" else None
        self.last_activity = time.time()
        self.last_error = ""
        self.stats = {"hits": 0, "misses": 0, "fallbacks": 0, "warms": 0, "selects": 0}
        self.in_use = lambda: True          # server.py replaces this with "is anyone using this voice?"

    # ---------- plumbing ----------
    def _req(self, method, path, body=None, timeout=10.0, raw=False):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data else {}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        req = urllib.request.Request(self.url + path, data=data, method=method, headers=headers)
        with open_lan(req, timeout, reason=f"voice {self.name}: {method} {path.split('?')[0]}") as r:
            payload = r.read()
            ctype = r.headers.get("Content-Type", "")
        if raw:
            return payload, ctype
        return json.loads(payload.decode("utf-8") or "null")

    @property
    def header(self):
        return "local:" + self.profile

    # ---------- health ----------
    def healthy(self):
        """True when the speech server answers its health check within HEALTH_TIMEOUT."""
        if self.kind == "macos-say":
            ok = sys.platform == "darwin" and shutil.which("say") is not None
            self.last_error = "" if ok else "macOS 'say' is not available on this machine"
            return ok
        if self.kind == "kokoro-local":
            self.last_error = self._kokoro_problem()
            return not self.last_error
        path = "/health" if self.kind == "voicestudio" else "/v1/models"
        try:
            self._req("GET", path, timeout=HEALTH_TIMEOUT, raw=True)
        except Exception as e:
            self.last_error = f"health: {e}"
            self.engine_up = False      # next healthy answer starts a new engine run
            return False
        return True

    # ---------- engine pinning (at boot and once per engine run) ----------
    def ensure_engine(self):
        """Pin the TTS engine once per engine run, then resolve the profile id."""
        with self.lock:
            if self.engine_up and self.profile_id:
                return
            try:
                if self.kind == "macos-say":
                    import subprocess
                    voices = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10).stdout
                    want = self.voice_id or "Daniel"
                    if not any(line.startswith(want + " ") for line in voices.splitlines()):
                        raise VoiceUnavailable(f"macOS voice {want!r} is not installed")
                    self.profile_id = want
                elif self.kind == "kokoro-local":
                    eng = self._kokoro()
                    if self.voice_id not in eng.get_voices():
                        raise VoiceUnavailable(f"Kokoro has no voice {self.voice_id!r} (e.g. bm_george, bf_emma, af_heart, am_adam)")
                    self.profile_id = self.voice_id
                elif self.kind == "voicestudio":
                    self._req("POST", "/engines/select",
                              {"family": "tts", "backend_id": self.engine, "model_id": self.model_id})
                    self.profile_id = self._find_profile_id()
                elif self.kind == "openai":
                    # any OpenAI-style speech server (Speaches, Kokoro-FastAPI, ...): nothing to load; the model is
                    # named on every request. Check the server answers and lists the model when it lists any.
                    data = self._req("GET", "/v1/models", timeout=10)
                    ids = [m.get("id") for m in (data or {}).get("data", []) if isinstance(m, dict)] if isinstance(data, dict) else []
                    if ids and self.model_id and self.model_id not in ids:
                        raise VoiceUnavailable(f"speech server does not list model {self.model_id!r} (it has: {', '.join(ids[:8])})")
                    self.profile_id = self.voice_id or self.profile
                else:
                    # mlx_audio.server: POST /v1/models?model_name= loads (or confirms) the model.
                    from urllib.parse import quote
                    self._req("POST", "/v1/models?model_name=" + quote(self.model_id, safe=""), raw=True, timeout=60)
                    self.profile_id = self.voice_id or self.profile
                self.stats["selects"] += 1
                self.engine_up = True
                self.last_error = ""
            except Exception as e:
                self.engine_up = False
                self.last_error = f"engine select: {e}"
                raise VoiceUnavailable(self.last_error)

    def _find_profile_id(self):
        data = self._req("GET", "/profiles")
        items = data.get("profiles", data.get("data", data)) if isinstance(data, dict) else data
        for p in items or []:
            if isinstance(p, dict) and str(p.get("name", "")).strip().lower() == self.profile.lower():
                return p.get("id") or p.get("profile_id") or p.get("name")
        raise VoiceUnavailable(f"profile {self.profile!r} not found in GET /profiles")

    # ---------- speech ----------
    def _cache_path(self, text):
        key = "\x1f".join([self.kind, self.model_id, str(self.profile_id or self.profile), self.language, text])
        return os.path.join(self.cache_dir, hashlib.sha256(key.encode("utf-8")).hexdigest() + ".wav")

    def _render_say(self, text):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory(prefix="jarvis-say-") as d:
            out = os.path.join(d, "s.wav")
            subprocess.run(["say", "-v", self.profile_id or "Daniel", "-o", out, "--file-format=WAVE",
                            "--data-format=LEI16@24000", text], check=True, timeout=SPEECH_TIMEOUT, capture_output=True)
            with open(out, "rb") as f:
                return f.read()

    def _kpath(self, p):
        return p if os.path.isabs(p) else os.path.join(self.root, p)

    def _add_site(self):
        """Let this process (the system python3, which every family member's Jarvis runs) import from the shared venv."""
        if not self.site:
            return
        import glob
        for sp in glob.glob(os.path.join(self.site, "lib", f"python{sys.version_info[0]}.{sys.version_info[1]}", "site-packages")):
            if sp not in sys.path:
                sys.path.append(sp)

    def _kokoro_problem(self):
        self._add_site()
        try:
            import kokoro_onnx  # noqa: F401
        except Exception as e:  # noqa: BLE001
            return f"Kokoro is not installed on this machine (sudo ./deploy/install.sh --with-local-voice): {e}"
        for p in (self.model_id, self.voices):
            if not os.path.isfile(self._kpath(p)):
                return f"Kokoro file missing: {self._kpath(p)} (sudo ./deploy/install.sh --with-local-voice)"
        return ""

    def _kokoro(self):
        key = (self._kpath(self.model_id), self._kpath(self.voices))
        with KOKORO["lock"]:
            if KOKORO["key"] != key:
                from kokoro_onnx import Kokoro
                KOKORO["engine"], KOKORO["key"] = Kokoro(*key), key       # loaded once, shared by every voice set
            return KOKORO["engine"]

    def _render_kokoro(self, text):
        eng = self._kokoro()
        speed = float(self.extra.get("speed", 1.0) or 1.0)
        with KOKORO["lock"]:                                              # one sentence at a time on the CPU
            samples, rate = eng.create(text, voice=self.profile_id or self.voice_id, speed=speed, lang=self.language)
        return _wav16(samples, rate)

    def _render(self, text):
        if self.kind == "macos-say":
            return self._render_say(text)
        if self.kind == "kokoro-local":
            return self._render_kokoro(text)
        body = {"model": self.model_id, "input": text, "voice": self.profile_id, "response_format": "wav"}
        if self.kind != "openai":
            body["language"] = self.language          # mlx-audio takes it; plain OpenAI-style servers may refuse it
        body.update(self.extra)
        audio, ctype = self._req("POST", "/v1/audio/speech", body, timeout=SPEECH_TIMEOUT, raw=True)
        if not audio.startswith(b"RIFF"):
            raise VoiceUnavailable(f"speech server returned {ctype or 'non-WAV'} instead of audio/wav")
        return audio

    def speak(self, text):
        """Return (wav_bytes, cache_hit). Raises ValueError for bad input, VoiceUnavailable to fall back."""
        text = " ".join(str(text or "").split())
        if len(text) > 4 * MAX_CHARS:                 # the marks and links that are dropped below never make up that much
            raise ValueError(f"text is {len(text)} characters; one request is capped at {MAX_CHARS}")
        try:
            import speech_text                     # 71°F -> "71 degrees Fahrenheit", mph -> "miles per hour", [W1] dropped
            text = speech_text.for_ear(text)
        except ImportError:
            pass
        if not text:
            raise ValueError("text is empty")
        if len(text) > MAX_CHARS:
            raise ValueError(f"text is {len(text)} characters; one request is capped at {MAX_CHARS}")
        self.last_activity = time.time()
        if self.profile_id:
            path = self._cache_path(text)
            if os.path.exists(path):
                with open(path, "rb") as f:
                    self.stats["hits"] += 1
                    _touch(path)
                    return f.read(), True
        if not self.healthy():
            self.stats["fallbacks"] += 1
            raise VoiceUnavailable(self.last_error)
        self.ensure_engine()
        path = self._cache_path(text)
        if os.path.exists(path):
            with open(path, "rb") as f:
                self.stats["hits"] += 1
                _touch(path)
                return f.read(), True
        try:
            audio = self._render(text)
        except VoiceUnavailable:
            self.engine_up = False
            self.stats["fallbacks"] += 1
            raise
        except Exception as e:
            self.engine_up = False
            self.stats["fallbacks"] += 1
            self.last_error = f"speech: {e}"
            raise VoiceUnavailable(self.last_error)
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"   # two renders of one line never share a temp file
        with open(tmp, "wb") as f:
            f.write(audio)
        os.replace(tmp, path)
        self.stats["misses"] += 1
        self.last_activity = time.time()
        if self.stats["misses"] % 200 == 1:
            self._prune_cache()
        return audio, False

    def _prune_cache(self, keep=3000):
        """Keep the newest-used `keep` lines (a hit refreshes a file's time); one-off sentences don't pile up forever."""
        try:
            files = [e for e in os.scandir(self.cache_dir) if e.name.endswith(".wav")]
            if len(files) > keep:
                for e in sorted(files, key=lambda e: e.stat().st_mtime)[:len(files) - keep]:
                    os.remove(e.path)
        except OSError:
            pass

    # ---------- keep it warm ----------
    def _warm_loop(self):
        while True:
            time.sleep(30)
            if time.time() - self.last_activity < WARM_IDLE_SECONDS:
                continue
            if not self.in_use():          # never touch a speech server nobody is using
                continue
            try:
                if self.healthy():
                    self.ensure_engine()
                    self._render(WARM_LINE)          # straight to the engine, never cached; audio thrown away
                    self.stats["warms"] += 1
            except Exception as e:
                self.last_error = f"warm: {e}"
            self.last_activity = time.time()

    def start(self):
        """Pin the engine at boot (best effort) and start the keep-warm thread. Never raises."""
        def boot():
            try:
                if self.healthy():
                    self.ensure_engine()
            except Exception as e:
                self.last_error = f"boot: {e}"
        threading.Thread(target=boot, daemon=True).start()
        threading.Thread(target=self._warm_loop, daemon=True).start()
        return self

    def status(self):
        return {"profile_set": self.name, "kind": self.kind, "url": self.url, "model_id": self.model_id, "profile": self.profile,
                "profile_id": self.profile_id, "engine_up": self.engine_up, "header": self.header,
                "last_error": self.last_error, "stats": self.stats, "max_chars": MAX_CHARS}
