#!/usr/bin/env python3
"""Watch the reflex log while you talk to Jarvis:   python3 reflex_watch.py      (Ctrl-C to stop)
One line per reflex call: what it was for, how long it took, and the probabilities that crossed (or missed) a gate.
Reads data/reflex.jsonl (written by reflex_link.py). The words you said appear only if reflex.log_text is true."""
import json
import os
import sys
import time

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "reflex.jsonl")


def fmt(r):
    a = r.get("answers") or {}
    bits = []
    for k, v in a.items():
        if "noul" in v:
            bits.append(f"{k}={v['noul']:.2f}")
        elif "choice" in v:
            bits.append(f"{k}={v['choice']}({v.get('confidence', 0):.2f})")
        elif "score" in v:
            bits.append(f"{k}={v['score']:.1f}")
    when = time.strftime("%H:%M:%S", time.localtime(r.get("ts", 0)))
    text = f"  “{r['text'][:60]}”" if r.get("text") else ""
    return f"{when} {r.get('purpose', '?'):12} {r.get('ms', '?'):>5} ms  {' '.join(bits)[:150]}{text}"


def main():
    print(f"watching {LOG}  (Ctrl-C to stop)")
    while not os.path.exists(LOG):
        time.sleep(1)
    with open(LOG, encoding="utf-8") as f:
        if "--all" not in sys.argv:
            f.seek(0, os.SEEK_END)
        while True:
            line = f.readline()
            if not line:
                time.sleep(0.3)
                continue
            try:
                print(fmt(json.loads(line)), flush=True)
            except ValueError:
                pass


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
