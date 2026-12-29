#!/usr/bin/env python3
"""Hearing bay for Jarvis: speech to text that never leaves the local network.

server.py soft-imports this module, so Jarvis boots without it (the page then reports that hearing is off).
There is NO browser speech recognition anywhere in this project: browsers send that audio to a cloud.

config.json -> profiles.<mode>.hearing:
  backend     "auto"      mlx_whisper on Apple Silicon, faster_whisper elsewhere, in THIS process
              "mlx-whisper" / "faster-whisper"   force one of those
              "openai"    an OpenAI-style /v1/audio/transcriptions server on the LAN (e.g. mlx_audio on another computer)
  model       large model, used for commands           e.g. "mlx-community/whisper-large-v3-turbo"
  wake_model  small fast model, used for the wake word e.g. "mlx-community/whisper-small-mlx"
  url         server base URL (backend "openai" only)
  language    default "en"

Both models are loaded ONCE at boot, kept in memory, and warmed with one second of silence.
In-process backends run with HF_HUB_OFFLINE=1: models must already be on disk; nothing is downloaded at runtime.
"""
import io
import json
import os
import platform
import sys
import threading
import time
import uuid
import wave

# never fetch models at runtime: forced, not defaulted, so a stray HF_HUB_OFFLINE=0 in the service's environment can't
# turn runtime downloads back on (audit 2026-10-30). Models are downloaded at install time (deploy/install.sh --with-local-ears).
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"

from languard import open_lan  # noqa: E402  required for the network backend

SAMPLE_RATE = 16000
MAX_SECONDS = 30
PROMPT = "Jarvis."                                    # biases the decoder towards spelling the name right
PROMPTS = {"wake": PROMPT, "large": PROMPT, "interrupt": "Stop. Wait."}

# Whisper's well-known hallucinations on near-silence; dropped when they are the whole transcript.
HALLUCINATIONS = {"", "you", "thank you", "thank you.", "thanks for watching", "thanks for watching!",
                  "thank you for watching", "thank you for watching.", ".", "bye", "bye.", "okay.", "so"}

FASTER_NAMES = {"mlx-community/whisper-large-v3-turbo": "large-v3-turbo", "mlx-community/whisper-small-mlx": "small",
                "mlx-community/whisper-small": "small", "mlx-community/whisper-base-mlx": "base",
                "mlx-community/whisper-tiny-mlx": "tiny"}


class HearingUnavailable(Exception):
    pass


def wav_to_float32(data):
    """WAV bytes -> (numpy float32 mono at 16 kHz, seconds). Accepts 16-bit PCM, any rate, mono or stereo."""
    import numpy as np
    with wave.open(io.BytesIO(data), "rb") as w:
        ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        if width != 2:
            raise ValueError("send 16-bit PCM WAV")
        if n > rate * MAX_SECONDS:
            raise ValueError(f"audio longer than {MAX_SECONDS} s")
        pcm = np.frombuffer(w.readframes(n), dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1)
    if rate != SAMPLE_RATE and len(pcm):
        x_old = np.linspace(0, 1, len(pcm), endpoint=False)
        x_new = np.linspace(0, 1, int(len(pcm) * SAMPLE_RATE / rate), endpoint=False)
        pcm = np.interp(x_new, x_old, pcm).astype(np.float32)
    return pcm, len(pcm) / SAMPLE_RATE


def wav_seconds(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("send 16-bit PCM WAV")
        s = w.getnframes() / float(w.getframerate())
    if s > MAX_SECONDS:
        raise ValueError(f"audio longer than {MAX_SECONDS} s")
    return s


def silence_wav(seconds=1.0):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(b"\x00\x00" * int(SAMPLE_RATE * seconds))
    return buf.getvalue()


def float32_to_wav(pcm):
    import numpy as np
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes((np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def clean(text):
    t = " ".join(str(text or "").split())
    return "" if t.lower().strip(" .!?,") in {h.strip(" .!?,") for h in HALLUCINATIONS} else t


# ---------------------------------------------------------------- in-process backends
class MlxWhisper:
    name = "mlx-whisper"

    def __init__(self, language):
        import mlx.core as mx          # noqa: F401
        import mlx_whisper             # noqa: F401
        self.language = language
        self.models = {}
        self.lock = threading.Lock()    # MLX transcribe is not re-entrant

    def load(self, repo):
        import mlx.core as mx
        from mlx_whisper import load_models
        self.models[repo] = load_models.load_model(repo, dtype=mx.float16)

    def transcribe(self, repo, pcm, prompt=PROMPT):
        import mlx_whisper
        with self.lock:
            try:   # hand our already-loaded model to mlx_whisper so it never reloads between the two models
                from mlx_whisper.transcribe import ModelHolder
                ModelHolder.model, ModelHolder.model_path = self.models[repo], repo
            except Exception:  # noqa: BLE001 - older/newer layouts just cost a reload
                pass
            out = mlx_whisper.transcribe(pcm, path_or_hf_repo=repo, language=self.language, temperature=0.0,
                                         condition_on_previous_text=False, initial_prompt=prompt,
                                         no_speech_threshold=0.6, verbose=None)
        return out.get("text", "")


class FasterWhisper:
    name = "faster-whisper"

    def __init__(self, language):
        import faster_whisper  # noqa: F401
        self.language = language
        self.models = {}
        self.lock = threading.Lock()

    def load(self, repo):
        from faster_whisper import WhisperModel
        self.models[repo] = WhisperModel(FASTER_NAMES.get(repo, repo), device="auto", compute_type="int8",
                                         local_files_only=True)

    def transcribe(self, repo, pcm, prompt=PROMPT):
        with self.lock:
            segs, _ = self.models[repo].transcribe(pcm, language=self.language, beam_size=1, temperature=0.0,
                                                   condition_on_previous_text=False, initial_prompt=prompt,
                                                   vad_filter=False)
            return " ".join(s.text for s in segs)


# ---------------------------------------------------------------- LAN server backend
class OpenAIServer:
    name = "openai"

    def __init__(self, url, language):
        self.url = url.rstrip("/")
        self.language = language

    def load(self, repo):
        pass                            # the server owns the model; warm() below loads it there

    def transcribe(self, repo, pcm=None, wav=None, prompt=PROMPT):
        import urllib.request
        wav = wav or float32_to_wav(pcm)
        boundary = "----jarvis" + uuid.uuid4().hex
        parts = []
        for k, v in (("model", repo), ("language", self.language), ("prompt", prompt)):   # mlx_audio 500s on response_format
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"speech.wav\"\r\n"
                     f"Content-Type: audio/wav\r\n\r\n".encode() + wav + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        req = urllib.request.Request(self.url + "/v1/audio/transcriptions", data=b"".join(parts), method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with open_lan(req, 60, reason=f"ears {self.url}: transcribe with {repo}") as r:
            raw = r.read().decode("utf-8", "replace")
        try:
            d = json.loads(raw)
        except ValueError:
            return raw
        if isinstance(d, dict) and d.get("error"):          # some servers report errors with HTTP 200
            e = d["error"]
            raise HearingUnavailable(f"{repo} on {self.url}: " + (e.get("message") if isinstance(e, dict) else str(e)))
        return d.get("text", "") if isinstance(d, dict) else str(d)


# ---------------------------------------------------------------- the bay
class HearingBay:
    def __init__(self, cfg, name="default"):
        h = dict(cfg or {})
        self.mode = name
        self.language = h.get("language", "en")
        self.models = {"large": h.get("model", "mlx-community/whisper-large-v3-turbo"),
                       "wake": h.get("wake_model", "mlx-community/whisper-small-mlx")}
        self.backend_name = h.get("backend", "auto")
        self.url = h.get("url", "")
        self.backend = None
        self.ready = {"large": False, "wake": False}
        self.timings = {}
        self.error = ""
        self.lock = threading.Lock()

    def _make_backend(self):
        b = self.backend_name
        if b == "openai":
            if not self.url:
                raise HearingUnavailable("backend 'openai' needs a url")
            return OpenAIServer(self.url, self.language)
        apple = sys.platform == "darwin" and platform.machine() == "arm64"
        if b in ("mlx-whisper", "auto") and (apple or b == "mlx-whisper"):
            try:
                return MlxWhisper(self.language)
            except ImportError as e:
                if b == "mlx-whisper":
                    raise HearingUnavailable(f"mlx_whisper is not installed ({e})")
        try:
            return FasterWhisper(self.language)
        except ImportError as e:
            raise HearingUnavailable(f"no speech-to-text engine installed (mlx_whisper / faster_whisper): {e}")

    def boot(self):
        """Load both models once and warm each with one second of silence. Never raises."""
        try:
            self.backend = self._make_backend()
            remote = isinstance(self.backend, OpenAIServer)
            if remote:   # stdlib only: no numpy needed to talk to a LAN server
                silence = silence_wav()
            else:
                import numpy as np
                silence = np.zeros(SAMPLE_RATE, dtype=np.float32)
            errors = []
            for role in ("wake", "large"):
                repo = self.models[role]
                try:
                    t0 = time.time()
                    self.backend.load(repo)
                    t1 = time.time()
                    if remote:
                        self.backend.transcribe(repo, wav=silence)
                    else:
                        self.backend.transcribe(repo, silence)
                    t2 = time.time()
                    self.timings[role] = {"load_s": round(t1 - t0, 2), "warm_s": round(t2 - t1, 2)}
                    self.ready[role] = True
                except Exception as e:  # noqa: BLE001 - one bad model must not take the other down
                    errors.append(f"{role}: {type(e).__name__}: {e}")
            self.error = "; ".join(errors)
        except Exception as e:  # noqa: BLE001 - report it on /api/hear instead of crashing
            self.error = f"{type(e).__name__}: {e}"
        return self

    def start(self):
        threading.Thread(target=self.boot, daemon=True).start()
        return self

    def hear(self, wav_bytes, role="large"):
        """WAV bytes -> {"text", "seconds", ...}. The transcript is returned, never logged or stored."""
        role = role if role in ("wake", "interrupt") else "large"
        model_role = "wake" if role == "wake" else "large"      # interrupts use the large model: short words need it
        prompt = PROMPTS[role]
        if self.backend is None:
            raise HearingUnavailable(self.error or "ears are still loading")
        if not self.ready[model_role] and not isinstance(self.backend, OpenAIServer):
            raise HearingUnavailable(self.error or f"{model_role} model is still loading")
        # (a LAN server that failed its warm-up is simply tried again: it may have been fixed since)
        t0 = time.time()
        if isinstance(self.backend, OpenAIServer):
            audio_s = wav_seconds(wav_bytes)
            text = self.backend.transcribe(self.models[model_role], wav=wav_bytes, prompt=prompt)
        else:
            pcm, audio_s = wav_to_float32(wav_bytes)
            t0 = time.time()
            text = self.backend.transcribe(self.models[model_role], pcm, prompt=prompt)
        self.ready[model_role] = True
        return {"text": clean(text), "seconds": round(time.time() - t0, 3), "audio_seconds": round(audio_s, 2),
                "role": role, "model": self.models[model_role], "backend": self.backend.name if self.backend else None,
                "mode": self.mode}

    def status(self):
        return {"mode": self.mode, "backend": self.backend.name if self.backend else self.backend_name,
                "models": self.models, "ready": self.ready, "timings": self.timings, "error": self.error,
                "url": self.url or None}
