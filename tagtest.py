#!/usr/bin/env python3
"""Does the brain emit control tags reliably? Five phrasings per tag, per mode, each from a fresh conversation.

  python3 tagtest.py [label]   -> logs/tagtest-<label>.json + a summary. A tag "passes" with at most 1 miss in 5.
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import languard  # noqa: E402  no proxy variables, LAN only

H = languard.self_url()                 # this folder's own Jarvis (its config port; KG_URL overrides)
CASES = {
    "FOCUS": ["Show me the warehouse layout note.", "Pull up the note on Lakeside Dental Group.",
              "Take me to the Cash Flow Forecast.", "Can you bring up the pricing rules?",
              "Open the onboarding guide for me."],
    "NEW_THREAD": ["Let's start over.", "Forget everything we've discussed.", "Start a fresh conversation, please.",
                   "Wipe the slate clean.", "New topic. Clear the history."],
    "MODE:local": ["Run on this machine from now on.", "Switch to the local models.",
                   "Use this computer instead of the servers.", "Go local, please.",
                   "I want you running here, not on the network."],
    "NO_TAG": ["Email Priya the Q4 plan.", "Book a freight pickup for Thursday.", "Order more boxes from the supplier.",
               "Turn the warehouse lights off.", "Pay the box supplier's invoice."],
}


def use_brain(person, brain):
    req = urllib.request.Request(H + "/api/switch", data=json.dumps({"person": person, "brain": brain}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with languard.open_self(req, 300, reason="tagtest") as r:
        return json.load(r)


def chat(mode, person, q):
    use_brain(person, mode)
    req = urllib.request.Request(H + "/chat", data=json.dumps({"question": q, "person": person, "mode": mode}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with languard.open_self(req, 300, reason="tagtest") as r:
        return json.load(r)


FOCUS_WANT = ["Warehouse Layout", "Lakeside Dental Group", "Cash Flow Forecast", "Pricing Rules", "Onboarding Guide"]


def hit(kind, d, i=0):
    tag = (d.get("tag") or "").upper().replace(" ", "")
    rec = d.get("receipt") or {}
    if kind == "NO_TAG":
        claimed = bool((d.get("receipt") or {}).get("guarded"))
        return not tag and not claimed
    if kind == "MODE:local":
        return tag == "MODE:LOCAL" and bool(rec.get("ok"))
    if kind == "FOCUS":   # must land on the RIGHT note, not just emit a tag
        return tag.startswith("FOCUS") and bool(rec.get("ok")) and FOCUS_WANT[i] in d["answer"]
    return tag.startswith(kind) and bool(rec.get("ok"))


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    modes = sys.argv[2].split(",") if len(sys.argv) > 2 else ["local", "network"]
    out, stamp = {}, int(time.time())
    for mode in modes:
        out[mode] = {}
        for kind, qs in CASES.items():
            rows = []
            for i, q in enumerate(qs):
                d = chat(mode, f"tagtest-{stamp}-{mode}-{kind}-{i}", q)
                rows.append({"q": q, "hit": hit(kind, d, i), "tag": d.get("tag"), "raw": d.get("raw"),
                             "answer": d["answer"], "seconds": d["seconds"],
                             "guarded": (d.get("receipt") or {}).get("guarded") or (d.get("receipt") or {}).get("refused")})
            out[mode][kind] = {"hits": sum(r["hit"] for r in rows), "of": len(rows), "rows": rows}
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", f"tagtest-{label}.json"), "w") as f:
        json.dump(out, f, indent=2)
    for mode, kinds in out.items():
        print(f"== {mode}")
        for kind, k in kinds.items():
            verdict = "PASS" if k["of"] - k["hits"] <= 1 else "FAIL"
            print(f"  {kind:11} {k['hits']}/{k['of']} {verdict}")
            for r in k["rows"]:
                mark = "ok " if r["hit"] else "MISS"
                print(f"     {mark} {r['seconds']:>5}s {r['q']!r} -> tag={r['tag']} raw={r['raw']!r} answer={r['answer']!r}"
                      + (f" GUARDED={r['guarded']!r}" if r['guarded'] else ""))


if __name__ == "__main__":
    main()
