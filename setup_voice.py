#!/usr/bin/env python3
"""Give Jarvis a CLONED (or designed) voice with VoiceStudio, on a Mac with Apple Silicon. Free, offline, nothing leaves the LAN.
Adapted from V8.1's setup_voice.py for this Jarvis (config.json -> "voicestudio"; the usual voice stays the fallback).

Run on the Mac, in the Jarvis folder:
  python3 setup_voice.py --check                       what is installed / answering, change nothing
  python3 setup_voice.py --install                     install the VoiceStudio app (its official installer)
  python3 setup_voice.py --clip ~/Desktop/jarvis.wav   clone THIS clip (5-20 s, one clean speaker you may use)
  python3 setup_voice.py --design "British, male, calm, refined, mid-forties butler"     (no clip; slower engine)
  python3 setup_voice.py --url http://192.168.1.50:3900 ...   VoiceStudio on another machine (the VM hub uses this)
Then restart Jarvis and say "use your cloned voice" / "back to your usual voice"."""
import json
import os
import platform
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import name_link  # noqa: E402
name_link.terminal(os.environ.get("JARVIS_CONFIG") or os.path.join(HERE, "config.json"))      # its lines use the household's name for its assistant
ARGS = sys.argv[1:]
CHECK = "--check" in ARGS
ARM_MAC = sys.platform == "darwin" and platform.machine() == "arm64"


def say(ok, text):
    print(("  ✓ " if ok else "  ✗ ") + text)


def arg(flag):
    return ARGS[ARGS.index(flag) + 1] if flag in ARGS and ARGS.index(flag) + 1 < len(ARGS) else None


import voicestudio_link as V  # noqa: E402

cfgp = os.path.join(HERE, "config.json")
cfg = json.load(open(cfgp)) if os.path.exists(cfgp) else {}
vs = cfg.setdefault("voicestudio", {})
if arg("--url"):
    vs["url"] = arg("--url").rstrip("/")
vs.setdefault("url", V.DEFAULT_URL)
vs.setdefault("engine", "mlx-audio" if ARM_MAC or "127.0.0.1" not in vs["url"] else "voxcpm2")
vs.setdefault("model_id", V.ENGINES[vs["engine"]])
vs.setdefault("use_for", ["local"])
vs.setdefault("language", "en")
V.CTX["cfg"] = cfg
print("Jarvis · cloned voice setup (VoiceStudio) →", V.url())

app = next((p for p in ("/Applications/VoiceStudio.app", os.path.expanduser("~/Applications/VoiceStudio.app")) if os.path.isdir(p)), None)
local = V.url().startswith("http://127.0.0.1") or V.url().startswith("http://localhost")
if local:
    if app:
        say(True, "VoiceStudio installed at " + app)
    elif "--install" in ARGS and sys.platform == "darwin" and ARM_MAC:
        print("  … installing VoiceStudio (its official installer, ~270 MB)")
        subprocess.run("curl -fsSL https://voicestudio.sh/install | sh", shell=True)
    else:
        say(False, "VoiceStudio is not installed here. On an Apple Silicon Mac: python3 setup_voice.py --install "
                   "(or the .dmg from github.com/debpalash/VoiceStudio/releases)")
        if not CHECK:
            sys.exit(2)
    if not V.alive(0) and app and not CHECK:
        print("  … opening VoiceStudio. FIRST RUN: click 'Install local runtime' in its window and wait (a few GB, once).")
        subprocess.Popen(["open", "-g", "-j", "-a", app])
        for i in range(180):
            time.sleep(5)
            if V.alive(0):
                break
            if i % 12 == 11:
                print(f"     still waiting for the local engine ({(i + 1) * 5 // 60} min)…")
up = V.alive(0)
say(up, ("engine answering on " + V.url()) if up else "VoiceStudio is not answering on " + V.url() + (
    "" if local else " (on that Mac, VoiceStudio must listen on the network, not only 127.0.0.1)"))
if not up:
    sys.exit(2)
say(V.select_engine(), f"engine {V.engine()} / {V.model_id()}")
ps, err = V.profiles()
say(not err, "voices in the library: " + (", ".join(p["name"] for p in ps) or "none") if not err else f"profiles: {err}")

clip, design = arg("--clip"), arg("--design")
if CHECK:
    print("  config:", json.dumps({k: vs[k] for k in vs if k != "description"}))
    sys.exit(0)
if clip:
    data = open(os.path.expanduser(clip), "rb").read()
    name = arg("--name") or "Jarvis"
    pid, err = V.clone(name, data, os.path.basename(clip), language=vs["language"])
    say(bool(pid), f"cloned → voice “{name}” ({pid})" if pid else f"clone failed: {err}")
    if pid:
        vs["profile"] = name
        vs.pop("description", None)
elif design:
    vs["description"], vs["seed"] = design, int(arg("--seed") or 7)
    vs.pop("profile", None)
    if vs["engine"] != "voxcpm2":
        print("  ⚠ voice DESIGN needs the VoxCPM2 engine (set voicestudio.engine to voxcpm2); cloning is the fast path on a Mac.")
    say(True, f"designed voice set (seed {vs['seed']})")

if vs.get("profile") or vs.get("description"):
    pid = next((p["id"] for p in V.profiles()[0] if p["name"].lower() == str(vs.get("profile", "")).lower()), None)
    audio, err = V.speak("Good afternoon, sir. The cloned voice is live.", pid, timeout=240)
    out = os.path.join(HERE, "data", "voice-check.wav")
    if audio:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        open(out, "wb").write(audio)
        say(True, "test line rendered → " + out)
    else:
        say(False, f"test line failed: {err}")
import setup_keys  # noqa: E402
setup_keys.save(cfgp, cfg, "voice")                           # keeps config.json private (its mode and owner)
print('\nDone. Restart Jarvis, then say "use your cloned voice" / "back to your usual voice".')
