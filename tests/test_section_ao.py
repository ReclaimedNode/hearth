#!/usr/bin/env python3
"""Self-test AO: orders to the house are answered by what happened (2.1.4). A real hub with a stand-in brain and a stand-in Home Assistant.

  * the lights went out, so the answer is never "that is beyond me", whatever stray tag the brain ends with
  * "all lights" is one order for every light, and says which are left and which are really switches
  * "tell Home Assistant to ..." is an order like any other
  * a house that is slow to answer is looked at before anybody says it did not work

    python3 tests/test_section_ao.py
"""
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-ao-")
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:700]})" if detail and not ok else ""))


for f in os.listdir(SRC):
    p = os.path.join(SRC, f)
    if f.endswith(".py") or f == "VERSION":
        shutil.copy(p, WORK)
for d in ("bays", "viewer", "workshop"):
    if os.path.isdir(os.path.join(SRC, d)):
        shutil.copytree(os.path.join(SRC, d), os.path.join(WORK, d), ignore=shutil.ignore_patterns("vendor", "*.mp4", "*.webm"))
os.makedirs(os.path.join(WORK, "notes", "people")); os.makedirs(os.path.join(WORK, "data"))
open(os.path.join(WORK, "notes", "people", "Dana.md"), "w").write("# Dana\n\nDana runs the garden centre.\n")
SCRIPT, SEEN = [], []


class Brain(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        b = json.dumps({"choices": [{"message": SCRIPT.pop(0) if SCRIPT else {"content": "Quite so, sir."}, "finish_reason": "stop"}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


def calls(name, **a):
    return {"content": None, "tool_calls": [{"id": "c1", "function": {"name": name, "arguments": json.dumps(a)}}]}


brain = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Brain)
threading.Thread(target=brain.serve_forever, daemon=True).start()
cfg = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
cfg.pop("database", None)
cfg.update(brains={"network": {"base_url": f"http://127.0.0.1:{brain.server_address[1]}/v1", "model": "m", "api_key": "k", "stream": False}}, boot_brain="network",
           profiles={"network": {"label": "n"}}, reflex={}, people=["Alex"], vision={}, network={"models_lan_only": True}, home_assistant={}, google={})
cfg["web"]["searxng_url"] = ""
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"))
os.chdir(WORK); sys.path.insert(0, WORK)
import server as S  # noqa: E402
import app_link as APP  # noqa: E402
import lists_link as L  # noqa: E402
import memory_link as M  # noqa: E402
import tools  # noqa: E402

cfg = S.load_config()
APP.STATE["cfg"] = cfg
M.STATE["cfg"] = L.STATE["cfg"] = cfg
S.rebuild_index()

HOUSE = {"light.kitchen": "on", "light.porch": "on", "light.bedroom": "off", "switch.server_plug": "on", "switch.shed_light": "on"}
DONE, DELAY = [], [0]


class Home(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, o):
        b = json.dumps(o).encode(); self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self.out([{"entity_id": k, "state": v, "attributes": {"friendly_name": k.split(".")[1].replace("_", " ").title()}} for k, v in HOUSE.items()])
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); _, _, _, dom, sv = self.path.split("/"); DONE.append((dom, sv, d["entity_id"]))
        for k in HOUSE:
            if d["entity_id"] in (k, "all") and k.startswith(dom + "."): HOUSE[k] = "on" if sv == "turn_on" else "off"
        time.sleep(DELAY[0]); self.out([])
h = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Home); threading.Thread(target=h.serve_forever, daemon=True).start()
cfg["home_assistant"] = {"url": f"http://127.0.0.1:{h.server_address[1]}", "token": "t"}


def go(q, *script):
    SCRIPT[:] = list(script); SEEN.clear(); DONE.clear()
    for k in HOUSE:
        HOUSE[k] = "on"
    return S.ask(cfg, "Alex", q)


try:
    ALL = "Please turn off all of the lights in the house."
    two = [calls("ha_control", entity="light.kitchen", action="turn_off"), calls("ha_control", entity="light.porch", action="turn_off")]
    for tag in ("[MODE: network]", "[SEARCH: lights off]", "[FOCUS: lights]"):
        r = go(ALL, *two, {"content": "The kitchen and the porch are dark, sir. " + tag})
        check("the lights went out and he says so, with a stray " + tag, r["answer"] == "The kitchen and the porch are dark, sir." and len(DONE) == 2, r["answer"])
    r = go(ALL, *two, {"content": "[MODE: network]"}, {"content": "Both are off, sir."})
    check("nothing but a stray tag: he is asked once for words", r["answer"] == "Both are off, sir.", r["answer"])
    r = go(ALL, *two, {"content": "I'm afraid I cannot do that, sir."}, {"content": "Kitchen and porch are off, sir."})
    check("a denial after nothing but successes is asked about once", r["answer"] == "Kitchen and porch are off, sir.", r["answer"])
    r = go(ALL, *two, {"content": ""}, {"content": ""}, {"content": ""})
    check("no words at all: that is done", r["answer"] == "That is done, sir.", r["answer"])
    r = go("Turn off the attic light", calls("ha_control", entity="attic light", action="turn_off"), {"content": "I cannot find an attic light, sir."})
    check("what really failed is still said", "cannot find" in r["answer"] and not DONE, r["answer"])
    r = go("Turn off the porch light", {"content": "I'm afraid that needs tools. [MODE: network]"}, {"content": "[MODE: network]"})
    check("a stray tag with nothing done is refused as before", "beyond me" in r["answer"] and not DONE, r["answer"])

    r = go(ALL, calls("ha_control", entity="all of the lights in the house", action="turn_off"), {"content": "All is dark, sir."})
    told = json.loads(SEEN[-1]["messages"][-1]["content"])
    check("all lights: one order, every light", DONE == [("light", "turn_off", "all")] and all(v == "off" for k, v in HOUSE.items() if k.startswith("light.")), DONE)
    check("... switches are left alone, and those that sound like lights are named", HOUSE["switch.server_plug"] == "on" and told.get("switches_named_like_lights_not_off") == ["Shed Light"], told)
    ev = sys.modules["ha"].every_light
    check("which words mean every light", all(map(ev, ("all lights", "all the lights", "every light", "the whole house lights", "house lights", "all lamps", "all of our lights")))
          and not any(map(ev, ("lights", "kitchen lights", "all kitchen lights", "all switches", "the light", "house", "", "all", "all lights except the porch"))))

    r = go("Tell Home assistant to turn off all lights", {"content": "I hold notes and the web only."}, calls("ha_control", entity="all lights", action="turn_off"), {"content": "Every light is off, sir."})
    check("'tell Home Assistant to ...' is an order: words alone are not enough", r["answer"] == "Every light is off, sir." and DONE == [("light", "turn_off", "all")], r["answer"])
    check("orders and what is none", all(S.COMMAND_RE.search(q) for q in ("Have Home Assistant dim the lamp", "Jarvis, please ask the house to lock the door", "could you please turn it off"))
          and not any(S.COMMAND_RE.search(q) for q in ("Tell me about Home Assistant", "Ask Dana to turn it off", "Is Home Assistant on?")))

    DELAY[0] = 11
    r = go("Turn off the kitchen light", calls("ha_control", entity="kitchen light", action="turn_off"), {"content": "The kitchen light is off, sir."})
    check("slow to answer: looked at, and it did work", r["tools"][0]["ok"] and json.loads(SEEN[-1]["messages"][-1]["content"])["entity"]["state"] == "off", r["tools"])
finally:
    shutil.rmtree(WORK, ignore_errors=True)
    print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if RESULTS and all(RESULTS) else 1)
