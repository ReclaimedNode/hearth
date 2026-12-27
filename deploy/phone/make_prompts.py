#!/usr/bin/env python3
"""The family line's three spoken prompts, in Jarvis's own voice, as 8 kHz WAVs Asterisk can play.

Asks the first person's Jarvis on this machine (POST /tts, the same voice as on screen) and writes
<sounds>/jarvis-code.wav, jarvis-wrong.wav, jarvis-bye.wav. If the voice isn't answering, prints "fallback" and the
installer uses Asterisk's built-in recordings instead. Run by install-asterisk.sh as root.
    python3 make_prompts.py /opt/knowledge-galaxy/config.json /usr/share/asterisk/sounds/en
"""
import array, http.client, io, json, os, sys, wave

PROMPTS = {
    "jarvis-code": "Jarvis here. Please enter your code, then press pound.",
    "jarvis-wrong": "I'm sorry, that code didn't work. Please try again.",
    "jarvis-bye": "I'm afraid I can't let you in. Goodbye.",
}


def to_8k(wav):
    with wave.open(io.BytesIO(wav)) as w:
        ch, sw, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.readframes(w.getnframes())
    if sw != 2:
        raise ValueError("not 16-bit audio")
    a = array.array("h", frames)
    if sys.byteorder == "big":
        a.byteswap()
    if ch > 1:
        a = array.array("h", (sum(a[i:i + ch]) // ch for i in range(0, len(a), ch)))
    n = int(len(a) * 8000 / rate)
    step, last = rate / 8000, len(a) - 1
    out = array.array("h", (a[min(int(i * step), last)] for i in range(n)))
    bio = io.BytesIO()
    with wave.open(bio, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        if sys.byteorder == "big":
            out.byteswap()
        w.writeframes(out.tobytes())
    return bio.getvalue()


def main():
    cfg_path, dst = sys.argv[1], sys.argv[2]
    cfg = json.load(open(cfg_path))
    srv = cfg.get("server") or {}
    port = int(srv.get("port") or 4700)
    mode = (cfg.get("telephony") or {}).get("asterisk", {}).get("voice_profile") or "network"
    os.makedirs(dst, exist_ok=True)
    try:
        for name, text in PROMPTS.items():
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)      # this machine only
            conn.request("POST", "/tts", body=json.dumps({"text": text, "mode": mode}),
                         headers={"Content-Type": "application/json",
                                  **({"X-Jarvis-Door": srv["door_secret"]} if srv.get("door_secret") else {})})
            r = conn.getresponse()
            body = r.read()
            conn.close()
            if r.status != 200 or "wav" not in (r.getheader("Content-Type") or ""):
                raise RuntimeError("the voice isn't answering")
            data = to_8k(body)
            with open(os.path.join(dst, name + ".wav"), "wb") as f:
                f.write(data)
    except Exception as e:  # noqa: BLE001
        print(f"fallback ({str(e)[:100]})")
        return 0
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
