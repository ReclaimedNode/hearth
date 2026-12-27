#!/usr/bin/env python3
"""Section R: the installer's small print (1.3.0).

  * preflight's EYES check accepts 742 in digits or in words (a brain that read the picture is not told it can't see);
  * `--keys-only` asks for the named items only, and says so when a name is wrong;
  * an upgrade in family mode no longer puts a placeholder phone PIN back into config.json;
  * update.sh refuses to run as root, outside a git clone, or over local changes.

    python3 tests/test_section_r.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:240]})" if detail and not ok else ""))


WORK = tempfile.mkdtemp(prefix="jarvis-r-")

# ---------------------------------------------------------------- 1. EYES: 742 in digits or words
import preflight as PF  # noqa: E402

yes = ["742", "The number is 742, sir.", "Seven hundred and forty-two, sir, in a most becoming shade of red",
       "seven hundred forty two", "7 4 2", "Seven-four-two.", "it reads 7,42... no: 742"]
no = ["", "I cannot see pictures, sir.", "seven hundred and forty-three", "724", "forty-two", "two hundred and seventy-four"]
check("742 in digits or in words counts as reading the picture", all(PF.says_742(a) for a in yes), [a for a in yes if not PF.says_742(a)])
check("anything else still doesn't", not any(PF.says_742(a) for a in no), [a for a in no if PF.says_742(a)])

# ---------------------------------------------------------------- 1b. a brain whose name the server answers to but does not list
import http.server  # noqa: E402
import threading  # noqa: E402

ASKED = []


class _Router(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send(200, {"data": [{"id": "main"}, {"id": "main-fast"}]})

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        ASKED.append((q.get("model"), q.get("max_tokens"), self.headers.get("Authorization")))
        if q.get("model") in ("main", "main-fast", "oldname"):          # "oldname": answered, never listed
            return self._send(200, {"choices": [{"message": {"role": "assistant", "content": "OK"}}]})
        self._send(400, {"error": {"message": "Invalid model name"}})


_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Router)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
_url = f"http://127.0.0.1:{_srv.server_address[1]}/v1"
PF.RESULTS.clear()
PF.check_brains({"boot_brain": "a", "brains": {
    "a": {"base_url": _url, "model": "main", "api_key": "k"},
    "b": {"base_url": _url, "model": "oldname", "api_key": "k"},
    "c": {"base_url": _url, "model": "gone", "api_key": "k"},
    "d": {"base_url": _url, "model": "oldname", "api_key": "k", "api": "anthropic"}}})
_st = {t.split("'")[1]: (st, d) for st, t, d in PF.RESULTS}
check("a listed model passes without a question being asked", _st["a"][0] == "pass" and not any(m == "main" for m, _, _ in ASKED), _st)
check("a name the server answers to but does not list passes, and says so (a router's hidden name)",
      _st["b"][0] == "pass" and "does not list" in _st["b"][1] and "main-fast" in _st["b"][1], _st)
check("that one question is tiny and carries the brain's own key", ("oldname", 4, "Bearer k") in ASKED, ASKED)
check("a name the server neither lists nor answers to is still a warning, with the fix", _st["c"][0] == "warn" and "Fix:" in _st["c"][1], _st)
check("an Anthropic-style brain is not asked this way", _st["d"][0] == "warn" and len([1 for m, _, _ in ASKED if m == "oldname"]) == 1, ASKED)
_srv.shutdown()
PF.RESULTS.clear()

# ---------------------------------------------------------------- 2. --keys-only
sh = open(os.path.join(SRC, "deploy", "install.sh"), encoding="utf-8").read()
check("the installer has --keys-only and hands the names to the key prompt",
      '--keys-only) KEYS=3; KEYS_ONLY="${2:-}"; shift ;;' in sh and '${KEYS_ONLY:+--only "$KEYS_ONLY"}' in sh)
cj = os.path.join(WORK, "config.json")
shutil.copy(os.path.join(SRC, "deploy", "config.hub.json"), cj)
env = dict(os.environ, JARVIS_CONFIG=cj)
r = subprocess.run([sys.executable, os.path.join(SRC, "setup_keys.py"), "--only", "claud"], env=env, capture_output=True, text=True,
                   stdin=subprocess.DEVNULL)
check("a misspelt item is named, with the list of real ones, and nothing is asked",
      r.returncode == 2 and "no item called claud" in r.stdout and "claude" in r.stdout and "google" in r.stdout, r.stdout + r.stderr)
r = subprocess.run([sys.executable, os.path.join(SRC, "setup_keys.py"), "--only", "claude"], env=env, capture_output=True, text=True,
                   stdin=subprocess.DEVNULL)
check("a real item without a terminal still refuses to read a key from a pipe", r.returncode != 0 and "terminal" in (r.stdout + r.stderr))
check("the config was not touched", json.load(open(cj)) == json.load(open(os.path.join(SRC, "deploy", "config.hub.json"))))

# ---------------------------------------------------------------- 3. upgrades leave the moved phone PIN alone
m = re.search(r'"\$PY" - "\$PREFIX/config\.json" "\$SRC/deploy/config\.hub\.json" "\$FAMILY_ON" <<\'EOF\'\n(.*?)\nEOF\n', sh, re.S)
check("the installer's config merge is where it was", bool(m))
merge = os.path.join(WORK, "merge.py")
open(merge, "w").write(m.group(1) if m else "")
hub = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))


def upgrade(mine, family):
    p = os.path.join(WORK, "mine.json")
    json.dump(mine, open(p, "w"))
    fam = os.path.join(WORK, "family.json")
    if family:
        open(fam, "w").write("{}")
    elif os.path.exists(fam):
        os.remove(fam)
    # (1.9.2: the installer, as root, works out whether this is a family and tells the merge, which runs as Jarvis's user)
    out = subprocess.run([sys.executable, merge, p, os.path.join(SRC, "deploy", "config.hub.json"), "1" if os.path.exists(fam) else "0"],
                         capture_output=True, text=True)
    return json.load(open(p)), out.stdout + out.stderr


mine = json.loads(json.dumps(hub))
del mine["telephony"]["pin"]                      # family setup moved it into the front door
mine["telephony"]["from"] = "+12125550100"
del mine["web"]
got, out = upgrade(mine, family=True)
check("family mode: the placeholder PIN is not put back, and the installer doesn't announce it",
      "pin" not in got["telephony"] and "telephony.pin" not in out, out)
check("family mode: a block you really lack is still added, and your own values stay", "web" in got and got["telephony"]["from"] == "+12125550100"
      and "web" in out, out)
got2, out2 = upgrade(got, family=True)
check("a second upgrade changes nothing and says nothing", got2 == got and out2.strip() == "", out2)
mine = json.loads(json.dumps(hub))
del mine["telephony"]["pin"]
got, out = upgrade(mine, family=False)
check("single mode: a missing PIN setting is still added as before", got["telephony"].get("pin") == hub["telephony"]["pin"] and "telephony.pin" in out, out)

# ---------------------------------------------------------------- 4. update.sh
up = os.path.join(SRC, "deploy", "update.sh")
text = open(up, encoding="utf-8").read()
check("update.sh is runnable and only ever fast-forwards", os.access(up, os.X_OK) and "git pull --ff-only" in text
      and 'exec sudo ./deploy/install.sh ${rest[@]+"${rest[@]}"}' in text
      and 'exec sudo ./deploy/install.sh --unattended ${rest[@]+"${rest[@]}"} </dev/null' in text and "curl" not in text and "wget" not in text)
copy = os.path.join(WORK, "release", "deploy")
os.makedirs(copy)
shutil.copy(up, os.path.join(copy, "update.sh"))
r = subprocess.run(["bash", os.path.join(copy, "update.sh")], capture_output=True, text=True)
if os.geteuid() == 0:
    check("as root it refuses (git must use your own key)", r.returncode == 1 and "without sudo" in r.stdout, r.stdout + r.stderr)
else:
    check("in a folder that came from a release file it explains and stops", r.returncode == 1 and "not a git clone" in r.stdout, r.stdout + r.stderr)
order = [text.index('"$(id -u)" = 0'), text.index("! -d .git"), text.index("git status --porcelain"), text.index("git pull --ff-only"),
         text.index("exec sudo")]
check("its checks come before the pull, and the pull before the install", order == sorted(order), order)

shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
