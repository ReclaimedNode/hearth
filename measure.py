#!/usr/bin/env python3
"""Measure the cost of the system prompt and the speed of replies, for both modes.

  python3 measure.py [label]        writes logs/measure-<label>.json and prints a summary

1. Tokens: each brain tokenises [system prompt + "Hi"] minus ["." + "Hi"], so the number is the prompt itself.
2. Seconds per reply: the same questions through the running server's /chat (brain time as the server reports it).
"""
import json
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import server  # noqa: E402

QUESTIONS = ["How fast do orders ship?", "Which customer needs an organic certificate with every delivery?",
             "What did we decide about the warehouse?"]
import languard  # noqa: E402
H = languard.self_url()                 # this folder's own Jarvis (its config port; KG_URL overrides)


def prompt_tokens(brain, system):
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": "Hi"}]
    body = {"model": brain["model"], "messages": msgs, "max_tokens": 1, "stream": False}
    body.update(brain.get("extra_body") or {})
    req = urllib.request.Request(brain["base_url"].rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + str(brain.get("api_key", ""))}, method="POST")
    with server.languard.open_lan(req, 120) as r:
        return json.load(r)["usage"]["prompt_tokens"]


def use_brain(person, brain):
    req = urllib.request.Request(H + "/api/switch", data=json.dumps({"person": person, "brain": brain}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with server.languard.open_self(req, 300, reason="measure") as r:
        return json.load(r)


def chat(mode, person, q):
    use_brain(person, mode)
    req = urllib.request.Request(H + "/chat", data=json.dumps({"question": q, "person": person, "mode": mode}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    with server.languard.open_self(req, 300, reason="measure") as r:
        d = json.load(r)
    d["wall"] = round(time.time() - t0, 2)
    return d


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    cfg = server.load_config()
    system = getattr(server, "PERSONA", None) or server.SYSTEM_PROMPT
    out = {"label": label, "system_words": len(system.split()), "modes": {}}
    for mode in ("local", "network"):
        b = cfg["brains"][mode]
        try:
            toks = prompt_tokens(b, system) - prompt_tokens(b, ".")
        except Exception as e:  # noqa: BLE001
            toks = f"error: {e}"
        runs = []
        for i, q in enumerate(QUESTIONS):
            try:
                d = chat(mode, f"measure-{label}-{mode}-{i}", q)
                runs.append({"q": q, "seconds": d["seconds"], "wall": d["wall"], "answer": d["answer"],
                             "prompt_tokens": (d.get("usage") or {}).get("prompt_tokens"),
                             "completion_tokens": (d.get("usage") or {}).get("completion_tokens")})
            except Exception as e:  # noqa: BLE001
                runs.append({"q": q, "error": str(e)})
        secs = [r["seconds"] for r in runs if "seconds" in r]
        out["modes"][mode] = {"model": b["model"], "system_tokens": toks, "runs": runs,
                              "avg_seconds": round(sum(secs) / len(secs), 2) if secs else None}
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    with open(os.path.join(ROOT, "logs", f"measure-{label}.json"), "w") as f:
        json.dump(out, f, indent=2)
    print(f"[{label}] system prompt: {out['system_words']} words")
    for mode, m in out["modes"].items():
        print(f"  {mode:8} {m['model']}: system {m['system_tokens']} tokens, avg {m['avg_seconds']} s/reply")
        for r in m["runs"]:
            print(f"     {r.get('seconds', '-')}s  {r['q']} -> {r.get('answer', r.get('error'))}")


if __name__ == "__main__":
    main()
