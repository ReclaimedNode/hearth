#!/usr/bin/env python3
"""Run by tests/test_section_t.py: the REAL server (in this process), a stand-in brain that picks the update tools, and
the updater's request folder and status file given on the command line. Prints one JSON line of what happened.

    python3 tests/update_e2e_helper.py SRC WORK
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC, WORK = sys.argv[1:3]
for f in os.listdir(SRC):
    src = os.path.join(SRC, f)
    if f.endswith(".py") or f in ("bays", "notes", "viewer", "agent", "deploy", "VERSION"):
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(WORK, f), dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "vendor", "remembered"))
        elif not os.path.exists(os.path.join(WORK, f)):
            shutil.copy(src, os.path.join(WORK, f))
os.makedirs(os.path.join(WORK, "viewer", "vendor"), exist_ok=True)
PLAN = {"is there an update?": "check_update", "update yourself": "self_update", "go back to the version before": "rollback_update",
        "how did the update go?": "update_report"}
OFFERED = {}


class Brain(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send({"data": [{"id": "studio-model"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        msgs = body.get("messages") or []
        last = msgs[-1] if msgs else {}
        offered = [t["function"]["name"] for t in body.get("tools") or []]
        msg = {"role": "assistant", "content": "At your service, sir."}
        if last.get("role") == "tool":
            r = json.loads(last.get("content") or "{}")
            mark = " [update report]" if "completed" in r else ""      # what a real brain did on the hub: its own mark, naming the tool
            msg["content"] = mark.join([(r.get("say") or ("Shall I, sir? " + r["summary"] if r.get("needs_confirmation") else
                              ("There is a newer one, sir: " + str(r.get("newest")) if r.get("update_available") else "I'm afraid not, sir: " + str(r.get("error"))))), ""])
        else:
            text = str(last.get("content") or "")
            q = (re.search(r"Sir says: (.*)$", text, re.S) or [None, ""])[1].strip()
            OFFERED[q] = offered
            if "the update he asked for finished" in text:
                msg["content"] = "HEARD: " + text[text.index("Tell him this first"):][:400]
            elif PLAN.get(q) in offered:
                msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": PLAN[q], "arguments": "{}"}}]}
            elif q in PLAN:
                msg["content"] = "NO TOOL for that, sir."
        self._send({"choices": [{"message": msg, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


brain = ThreadingHTTPServer(("127.0.0.1", 0), Brain)
threading.Thread(target=brain.serve_forever, daemon=True).start()
FAKE = f"http://127.0.0.1:{brain.server_address[1]}/v1"
cfg0 = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
cfg0["notes_dir"] = "notes"
cfg0.pop("database", None)
for n, b in cfg0["brains"].items():
    if not b.get("api") and n != "studio":
        b["base_url"] = FAKE
cfg0["brains"]["studio"].update(base_url=FAKE, model="studio-model")
cfg0.setdefault("tools", {})["enabled"] = True
json.dump(cfg0, open(os.path.join(WORK, "config.json"), "w"), indent=2)
os.chmod(os.path.join(WORK, "config.json"), 0o600)
os.chdir(WORK)
sys.path.insert(0, WORK)
subprocess.run([sys.executable, "build.py"], cwd=WORK, capture_output=True, timeout=180)
real_stdout, sys.stdout = sys.stdout, sys.stderr          # (the server prints as it starts; the result line goes out alone)
import server  # noqa: E402
import update_link  # noqa: E402

update_link.WAIT_CHECK, update_link.WAIT_START = 20, 10
cfg = server.load_config()
server.boot_modules(cfg)
out = {"loaded": "update_link" in server.LOADED_TOOL_MODULES, "status": update_link.status(cfg)}
used = lambda r: [t.get("tool") for t in (r.get("tools") or [])]   # noqa: E731
ver = lambda: open(os.path.join(WORK, "VERSION")).read().strip()   # noqa: E731

r = server.ask(cfg, "Sam", "is there an update?")
out["check"] = {"tools": used(r), "answer": r["answer"], "offered": sorted(set(OFFERED.get("is there an update?", [])) & {"check_update", "self_update", "rollback_update", "update_report"})}
r = server.ask(cfg, "Sam", "update yourself")
out["ask"] = {"tools": used(r), "answer": r["answer"], "action": r.get("action"), "version": ver()}
r = server.ask(cfg, "Sam", "no, hold off")
out["no"] = {"answer": r["answer"], "version": ver(), "requests": os.listdir(os.path.join(WORK, "update"))}
server.ask(cfg, "Sam", "update yourself")
r = server.ask(cfg, "Sam", "yes")
out["yes"] = {"answer": r["answer"]}
end = time.time() + 40
while time.time() < end and (update_link.STATE["watching"] or update_link.read_status().get("result") != "updated"):
    time.sleep(0.2)
out["after"] = {"version": ver(), "result": update_link.read_status().get("result")}
r = server.ask(cfg, "Sam", "good morning")
out["next"] = {"answer": r["answer"]}
r = server.ask(cfg, "Sam", "and how are you")
out["next2"] = {"answer": r["answer"]}
r = server.ask(cfg, "Sam", "how did the update go?")
out["report"] = {"tools": used(r), "answer": r["answer"], "offered": OFFERED.get("how did the update go?", []),
                 "kept": server.HISTORY["Sam"][-1]["a"]}
R = [{"tool": "update_report"}]
out["marks"] = [server.strip_tool_marks(t, rc) for t, rc in (
    ("fifty pass, nought fail, one warning [update report].", R), ("Done, sir [tool].", R), ("It is 71 [3] and [W1] says so [Update_Report]", R),
    ("All well [tool: update_report]. Next [tools]", R), ("x [update-report]", R), ("Lights off [ha control].", R), ("See [the notes] and [tooling]", []))]
sys.stdout = real_stdout
print("RESULT " + json.dumps(out), flush=True)
os._exit(0)
