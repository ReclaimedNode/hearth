#!/usr/bin/env python3
"""Local voice (1.23.0): fetch Kokoro's model files, or point config.json at them. Standard library only.

    python3 deploy/fetch_kokoro.py /opt/hearth-local/kokoro                       download (SHA-256 checked)
    python3 deploy/fetch_kokoro.py --config /opt/knowledge-galaxy/config.json /opt/hearth-local
                                                                                  add profiles.local.voice
Called by deploy/install.sh --with-local-voice. Files come from the kokoro-onnx project's GitHub release.
"""
import hashlib
import json
import os
import sys
import urllib.request

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {"kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
         "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def fetch(folder, opener=urllib.request.urlopen):
    os.makedirs(folder, exist_ok=True)
    for name, want in FILES.items():
        dest = os.path.join(folder, name)
        if os.path.exists(dest) and sha256(dest) == want:
            print("kept", name)
            continue
        tmp, h = dest + ".part", hashlib.sha256()
        with opener(BASE + name, timeout=120) as r, open(tmp, "wb") as f:
            for b in iter(lambda: r.read(1 << 20), b""):
                h.update(b)
                f.write(b)
        if h.hexdigest() != want:
            os.remove(tmp)
            raise SystemExit(f"{name}: checksum does not match; not installed")
        os.replace(tmp, dest)
        os.chmod(dest, 0o644)
        print("downloaded", name)


def voice_block(local):
    return {"kind": "kokoro-local", "model_id": local + "/kokoro/kokoro-v1.0.onnx",
            "voices": local + "/kokoro/voices-v1.0.bin", "site": local + "/venv", "voice_id": "bm_george",
            "profile": "Jarvis"}


def configure(path, local):
    with open(path, encoding="utf-8") as f:
        c = json.load(f)
    prof = c.setdefault("profiles", {})
    prof.setdefault("local", {"label": "This machine"})["voice"] = voice_block(local)
    cur = (prof.get(c.get("boot_voice") or c.get("mode") or "network") or {}).get("voice") or {}
    url = str(cur.get("url") or "")
    example = "192.168.1.6:" in url or "//192.0.2." in url              # the shipped example's speech server, never set up
    if cur.get("kind") == "kokoro-local" or not url or "PUT" in url.upper() or example:
        c["boot_voice"] = "local"
        msg = "config.json: Hearth now speaks with Kokoro on this machine (profiles.local.voice, boot_voice = local)."
    else:
        msg = ("config.json: added profiles.local.voice (Kokoro on this machine). Your speech server stays the "
               "default; set boot_voice to \"local\" to switch.")
    with open(path, "w", encoding="utf-8") as f:     # in place, like the other installer steps (keeps owner and mode)
        json.dump(c, f, indent=2)
    print(msg)
    return c


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--config"] and len(a) == 3:
        configure(a[1], a[2].rstrip("/"))
    elif len(a) == 1:
        fetch(a[0])
    else:
        raise SystemExit(__doc__)
