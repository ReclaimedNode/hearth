#!/usr/bin/env python3
"""Section BL: servers and Hearth for Mac are one program (2.6.0), and a server has nothing of the app in it. What deploy/mac-only.txt names isn't left in an installed copy; without those files
the hub starts and works; the app's addresses don't answer there; its two settings can't move a server's folders or open its door. And the self-test that used to write into the hub's own
data folder (AJ) leaves settings, notes and data as they were.

    python3 tests/test_section_bl.py
"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "deploy"))
sys.dont_write_bytecode = True
WORK = tempfile.mkdtemp(prefix="jarvis-bl-")
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("HEARTH_", "KG_", "JARVIS_"))}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
results = []


def check(what, yes, more=""):
    results.append(bool(yes))
    print(("PASS " if yes else "FAIL ") + what + ("" if yes else f"  {str(more)[:900]}"), flush=True)


def read(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


mac = [x for x in read("deploy", "mac-only.txt").splitlines() if x and not x.startswith("#")]
here = [f for f in mac if f != "tests/test_section_bl.py" and  os.path.exists(os.path.join(ROOT, f))]
checkout = os.path.exists(os.path.join(ROOT, "deploy", "mac-only.txt")) and len(here) == len(mac) - 1      # the repository, or what was unpacked from it
check("the list names program files only, inside the folder", len(mac) > 5 and all(re.fullmatch(r"(?:tests/)?[a-z_]+\.py", f) for f in mac), mac)
check("all of them are here (the repository) or none of the app's (an installed hub)", checkout or not here, here)
used = read("server.py")
check("the server names the app's parts in one place, and only for the app", re.search(r"if hub_home\.IN_APP:[^\n]*\n[^\n]*\"app_health\", \"app_web\", \"app_mac\", \"app_engine\"", used) and used.count('"app_mac"') == 1)
others = [f for f in sorted(os.listdir(ROOT)) if f.endswith(".py") and f not in mac and re.search(r"^\s*(?:import|from) (?:app_engine|app_health|app_mac|app_web|standalone)\b", read(f), re.M)]
check("nothing that a server has needs one of them", not others, others)

# ---------------------------------------------------------------- they are taken out, for the hub and for each person
import family_setup  # noqa: E402
old = os.path.join(WORK, "old")
os.makedirs(os.path.join(old, "tests"))
os.makedirs(os.path.join(old, "data"))
new = os.path.join(WORK, "new")
os.makedirs(os.path.join(new, "deploy"))
for f in ("retired.txt", "mac-only.txt"):
    shutil.copy(os.path.join(ROOT, "deploy", f), os.path.join(new, "deploy"))


def fill():
    for f in mac + ["hub_home.py", "data/keep.json", "tests/test_section_a.py"]:
        open(os.path.join(old, f), "w").write("x")


def left():
    return sorted(os.path.relpath(os.path.join(d, f), old) for d, _, fs in os.walk(old) for f in fs if not d.endswith("deploy"))


keep = ["data/keep.json", "hub_home.py", "tests/test_section_a.py"]
fill()
p = subprocess.run([sys.executable, "-I", "-c", family_setup._PLACE, new, old], capture_output=True, text=True)
check("a person's copy loses them, and nothing else", left() == keep, (left(), p.stderr))
fill()
inst = read("deploy", "install.sh")
loop = inst[inst.index("while read -r mac; do"):]
loop = loop[:loop.index('mac-only.txt"') + len('mac-only.txt"')]
p = subprocess.run(["bash", "-c", f"set -euo pipefail; SRC='{ROOT}'; PREFIX='{old}'\n{loop}"], capture_output=True, text=True)
check("the hub's own folder too", p.returncode == 0 and left() == keep, (left(), p.stderr))

# ---------------------------------------------------------------- where things are
say = "import hub_home as h; print(h.HOME == h.CODE, h.IN_APP)"
for what, extra in {"on a server everything is in the hub's own folder": {}, "HEARTH_HOME alone moves nothing": {"HEARTH_HOME": os.path.join(WORK, "elsewhere")}}.items():
    p = subprocess.run([sys.executable, "-c", say], cwd=ROOT, capture_output=True, text=True, env=dict(ENV, **extra))
    check(what, p.stdout.strip() == "True False", p.stdout + p.stderr)

# ---------------------------------------------------------------- a hub without those files
hub = os.path.join(WORK, "hub")
os.makedirs(hub)
for f in os.listdir(ROOT):                       # the program only: an installed folder is also the hub user's home, with whatever other programs keep there
    if (f.endswith(".py") or f in ("README.md", "VERSION", "CHANGELOG.md")) and f not in mac:
        shutil.copy(os.path.join(ROOT, f), hub)
for d in ("agent", "deploy", "tests", "viewer", "workshop"):
    shutil.copytree(os.path.join(ROOT, d), os.path.join(hub, d), ignore=shutil.ignore_patterns("__pycache__", "vendor", "graph-data.js", *[os.path.basename(f) for f in mac]))
os.makedirs(os.path.join(hub, "notes"))
os.makedirs(os.path.join(hub, "data"))
open(os.path.join(hub, "notes", "Lamp.md"), "w").write("# Lamp\n\nThe blue one.\n")
cfg = json.loads(read("deploy", "config.hub.json"))
cfg.pop("database", None)
json.dump(cfg, open(os.path.join(hub, "config.json"), "w"))
open(os.path.join(hub, "data", "jarvis-episodes.jsonl"), "w").write('{"ts": 1, "kind": "chat", "text": "what was really done"}\n')


def picture():
    out = {}
    for top in ("config.json", "notes", "data"):
        p = os.path.join(hub, top)
        for f in [p] if os.path.isfile(p) else [os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs]:
            out[os.path.relpath(f, hub)] = hashlib.sha256(open(f, "rb").read()).hexdigest()
    return out


before = picture()
p = subprocess.run([sys.executable, "-B", os.path.join("tests", "test_section_aj.py")], cwd=hub, capture_output=True, text=True, env=dict(ENV, TMPDIR=WORK), timeout=120)
after = picture()
check("the film maker's self-test passes and leaves settings, notes and data as they were", p.returncode == 0 and before == after, sorted(set(before.items()) ^ set(after.items()))[:6] or p.stdout[-400:])


def get(port, path, body=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"} if body is not None else {})
    try:
        with OPENER.open(r, timeout=20) as a:
            return a.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


def run_hub(ask, **extra):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    log = open(os.path.join(WORK, "hub.txt"), "w+")
    p = subprocess.Popen([sys.executable, "-B", "server.py"], cwd=hub, stdout=log, stderr=subprocess.STDOUT, env=dict(ENV, KG_HOST="127.0.0.1", KG_PORT=str(port), PYTHONUNBUFFERED="1", **extra))
    try:
        end = time.time() + 60
        while time.time() < end and p.poll() is None and not get(port, "/"):
            time.sleep(0.2)
        return ask(port)
    finally:
        p.kill()
        p.wait()
        log.seek(0)
        run_hub.said = log.read()


subprocess.run([sys.executable, "-B", "build.py"], cwd=hub, env=ENV, capture_output=True)
APP = [("/app/engine", None), ("/app/engine", {"do": "stop"}), ("/app/work", {}), ("/app/parts", {})]
got = run_hub(lambda port: [get(port, "/"), get(port, "/api/v1/hello"), get(port, "/graph-data.js")] + [get(port, *a) for a in APP])
check("without them the hub starts and answers, and the app's addresses don't exist", got == [200, 200, 200, 404, 404, 404, 404], (got, run_hub.said[-600:]))
check("nothing is missing for it", "Traceback" not in run_hub.said and "not loaded" not in run_hub.said, run_hub.said[-900:])
got = run_hub(lambda port: [get(port, "/"), get(port, "/api/v1/hello"), get(port, "/settings")] + [get(port, *a) for a in APP], HEARTH_IN_APP="1")
check("a server that is told by mistake it were the app lets nobody in", got == [403] * 7, (got, run_hub.said[-600:]))
shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
