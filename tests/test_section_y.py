#!/usr/bin/env python3
"""Section Y: an easier first setup (1.18.0).

  * `setup_model.py` points Jarvis at a model server: it asks the server for its models, tries one question, and only
    then writes the everyday brain. A wrong address, a refused key or an address outside the home change nothing;
  * it removes the template's example brains only while they still have the template's addresses;
  * the installer and setup.sh know it (`--model`, `setup.sh model`);
  * `--firewall` finds the home network itself and no longer assumes 192.168.1.0/24;
  * the page has a "what can I say" panel.

    python3 tests/test_section_y.py
"""
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:300]})" if detail and not ok else ""))


WORK = tempfile.mkdtemp(prefix="jarvis-y-")
SEEN = []          # every chat body the pretend server was sent
STATE = {"key": "", "reject_extra": False, "models": ["alpha-12b", "beta-27b"]}


class Pretend(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _ok(self):
        if STATE["key"] and self.headers.get("Authorization") != "Bearer " + STATE["key"]:
            self._send(401, {"error": "key"})
            return False
        return True

    def do_GET(self):
        if not self._ok():
            return
        if self.path == "/v1/models":
            return self._send(200, {"object": "list", "data": [{"id": m} for m in STATE["models"]]})
        if self.path.startswith("/search?") and "format=json" in self.path:
            return self._send(200, {"query": "test", "results": [{"title": "t", "url": "http://127.0.0.1/"}]})
        self._send(404, {"error": "no"})

    def do_POST(self):
        if not self._ok():
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        SEEN.append(body)
        if self.path != "/v1/chat/completions":
            return self._send(404, {"error": "no"})
        if STATE["reject_extra"] and "reasoning_effort" in body:
            return self._send(400, {"error": "unknown field reasoning_effort"})
        self._send(200, {"choices": [{"message": {"role": "assistant", "content": "ready"}}]})


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pretend)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
TEMPLATE = os.path.join(SRC, "deploy", "config.hub.json")


def fresh(name="config.json"):
    d = tempfile.mkdtemp(prefix="cfg-", dir=WORK)
    cj = os.path.join(d, name)
    shutil.copy(TEMPLATE, cj)
    os.chmod(cj, 0o640)
    return cj


def run(cj, *args):
    p = subprocess.run([sys.executable, os.path.join(SRC, "setup_model.py"), *args], env=dict(os.environ, JARVIS_CONFIG=cj),
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    return p.returncode, p.stdout + p.stderr


def load(cj):
    return json.load(open(cj, encoding="utf-8"))


# ---------------------------------------------------------------- 1. what people type becomes an address
import setup_model as SM  # noqa: E402

want = "http://192.168.1.50:8000/v1"
typed = ["192.168.1.50:8000", "http://192.168.1.50:8000", "http://192.168.1.50:8000/", "192.168.1.50:8000/v1/",
         "http://192.168.1.50:8000/v1/models", "http://192.168.1.50:8000/v1/chat/completions", "  192.168.1.50:8000  "]
check("an address typed any of the usual ways becomes http://host:port/v1", all(SM.clean_url(t) == want for t in typed),
      [(t, SM.clean_url(t)) for t in typed if SM.clean_url(t) != want])
check("nothing typed stays nothing", SM.clean_url("") == "" and SM.clean_url("   ") == "")

# ---------------------------------------------------------------- 2. the good path
cj = fresh()
before = load(cj)
rc, out = run(cj, "--url", f"127.0.0.1:{PORT}", "--model", "beta-27b", "--yes")
now = load(cj)
net = now["brains"]["network"]
check("a server that answers is saved as the everyday brain", rc == 0 and net["base_url"] == f"http://127.0.0.1:{PORT}/v1"
      and net["model"] == "beta-27b" and net["api_key"] == "none", out)
check("it listed the server's models and tried one question first",
      "alpha-12b" in out and "beta-27b" in out and "it answered: ready" in out and SEEN and SEEN[-1]["model"] == "beta-27b", out)
check("the label names the model, not the template's machine", "beta-27b" in net["label"] and "gpu-box" not in net["label"], net["label"])
check("settings the model accepted are kept", net.get("extra_body") == before["brains"]["network"].get("extra_body"), net.get("extra_body"))
check("nothing else in the config moved", {k: v for k, v in now.items() if k != "brains"} == {k: v for k, v in before.items() if k != "brains"}
      and {k: v for k, v in now["brains"].items() if k != "network"} == {k: v for k, v in before["brains"].items() if k != "network"})
backups = [f for f in os.listdir(os.path.dirname(cj)) if f.startswith("config.backup-model-")]
check("a backup of the old config was made, and the file kept its permissions",
      len(backups) == 1 and load(os.path.join(os.path.dirname(cj), backups[0])) == before and (os.stat(cj).st_mode & 0o777) == 0o640,
      (backups, oct(os.stat(cj).st_mode & 0o777)))
check("no key is ever printed", "Bearer" not in out and "PUT-YOUR-KEY-HERE" not in out, out)

# ---------------------------------------------------------------- 3. a server that rejects the template's extra setting
STATE["reject_extra"] = True
cj = fresh()
rc, out = run(cj, "--url", f"http://127.0.0.1:{PORT}/v1", "--model", "alpha-12b", "--yes")
check("a server that refuses the extra setting is tried again without it, and saved without it",
      rc == 0 and "extra_body" not in load(cj)["brains"]["network"] and "it answered" in out, out)
STATE["reject_extra"] = False

# ---------------------------------------------------------------- 4. things that must change nothing
cj = fresh()
raw = open(cj, "rb").read()
rc, out = run(cj, "--url", "127.0.0.1:9", "--model", "x", "--yes")
check("an address where nothing answers: said plainly, nothing changed", rc != 0 and "nothing answered" in out and open(cj, "rb").read() == raw, out)
rc, out = run(cj, "--url", "https://api.example.com/v1", "--model", "x", "--yes")
check("an address outside the home is refused, with where cloud keys go instead",
      rc != 0 and "not on your home network" in out and "--cloud" in out and open(cj, "rb").read() == raw, out)
STATE["key"] = "s3cret-test-key"
rc, out = run(cj, "--url", f"127.0.0.1:{PORT}", "--model", "alpha-12b", "--yes")
check("a server that wants a key: said plainly, nothing changed", rc != 0 and "refused the key" in out and open(cj, "rb").read() == raw, out)
c = load(cj)
c["brains"]["network"]["api_key"] = "s3cret-test-key"
json.dump(c, open(cj, "w"), indent=2)
rc, out = run(cj, "--url", f"127.0.0.1:{PORT}", "--model", "alpha-12b", "--yes")
check("the key already in the config is used, kept, and not shown",
      rc == 0 and load(cj)["brains"]["network"]["api_key"] == "s3cret-test-key" and "s3cret" not in out, out)
STATE["key"] = ""
cj = fresh()
raw = open(cj, "rb").read()
p = subprocess.run([sys.executable, os.path.join(SRC, "setup_model.py")], env=dict(os.environ, JARVIS_CONFIG=cj),
                   capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
check("without a terminal and without --yes it stops instead of guessing",
      p.returncode != 0 and "needs a terminal" in p.stderr and open(cj, "rb").read() == raw, p.stderr)
link_dir = tempfile.mkdtemp(prefix="link-", dir=WORK)
real = fresh()
os.symlink(real, os.path.join(link_dir, "config.json"))
rc, out = run(os.path.join(link_dir, "config.json"), "--url", f"127.0.0.1:{PORT}", "--model", "alpha-12b", "--yes")
check("a config that is a link is not written through", rc != 0 and "not a plain file" in out and load(real) == load(TEMPLATE), out)

# ---------------------------------------------------------------- 5. the example brains
cj = fresh()
rc, out = run(cj, "--url", f"127.0.0.1:{PORT}", "--model", "alpha-12b", "--yes", "--tidy")
c = load(cj)
check("--tidy removes the template's example brains and keeps the rest",
      rc == 0 and sorted(c["brains"]) == ["claude", "fable", "network"], sorted(c["brains"]))
left = set(c["brains"])
check("no nickname or list points at a brain that is gone",
      all(v in left for v in c["brain_aliases"].values()) and all(b in left for b in c["vision"]["brains"]),
      (c["brain_aliases"], c["vision"]["brains"]))
check("the config still loads as a whole (boot brain exists)", c["boot_brain"] in left and c["mode"] == "network")
cj = fresh()
c = load(cj)
c["brains"]["studio"]["base_url"] = "http://192.168.1.77:8000/v1"       # someone made this one their own
json.dump(c, open(cj, "w"), indent=2)
rc, out = run(cj, "--url", f"127.0.0.1:{PORT}", "--model", "alpha-12b", "--yes", "--tidy")
c = load(cj)
check("an example brain that was pointed at your own machine is left alone",
      rc == 0 and "studio" in c["brains"] and "second" not in c["brains"] and c["brain_aliases"].get("mac") == "studio", sorted(c["brains"]))
cj = fresh()
rc, out = run(cj, "--url", f"127.0.0.1:{PORT}", "--model", "alpha-12b", "--yes")
check("without --tidy (and nobody to ask) the examples stay", rc == 0 and "second" in load(cj)["brains"])

# the template's other example addresses: speech and web search
cj = fresh()
rc, out = run(cj, "--url", f"127.0.0.1:{PORT}", "--model", "alpha-12b", "--yes", "--tidy")
c = load(cj)
prof = c["profiles"]["network"]
check("--tidy switches the template's speech server off (the browser's own voice is used) and keeps the rest of the block",
      prof["voice"]["url"] == "" and prof["hearing"]["url"] == "" and prof["voice"]["voice_id"] == "bm_george" and "speech: off" in out, out)
check("--tidy switches web search off rather than leave it aimed at the template's address",
      c["web"]["enabled"] is False and c["web"]["searxng_url"] == load(TEMPLATE)["web"]["searxng_url"] and "web search: off" in out, out)
cj = fresh()
c = load(cj)
c["profiles"]["network"]["voice"]["url"] = "http://192.168.1.77:8881"       # their own speech server
c["web"]["searxng_url"] = "http://192.168.1.78:8888"                        # their own SearXNG
json.dump(c, open(cj, "w"), indent=2)
rc, out = run(cj, "--url", f"127.0.0.1:{PORT}", "--model", "alpha-12b", "--yes", "--tidy")
c = load(cj)
check("a speech server and a SearXNG you set yourself are left exactly as they are",
      rc == 0 and c["profiles"]["network"]["voice"]["url"] == "http://192.168.1.77:8881" and c["profiles"]["network"]["hearing"]["url"] == ""
      and c["web"]["enabled"] is True and c["web"]["searxng_url"] == "http://192.168.1.78:8888", out)
cj = fresh()
rc, out = run(cj, "--url", f"127.0.0.1:{PORT}", "--model", "alpha-12b", "--yes")
c = load(cj)
check("without --tidy (and nobody to ask) speech and web search stay as they were",
      c["profiles"] == load(TEMPLATE)["profiles"] and c["web"] == load(TEMPLATE)["web"])
check("a SearXNG that answers in JSON is recognised", SM.search_answers(f"http://127.0.0.1:{PORT}") is True)
try:
    SM.search_answers("https://searx.example.com")
    outside_ok = True
except Exception as e:  # noqa: BLE001
    outside_ok = not isinstance(e, SM.languard.NotLocal)
check("a SearXNG address outside the home is refused", outside_ok is False)

# the drill: no speech server set is a normal home, a speech server that is set and silent is still a failure
import drill as DR  # noqa: E402

droot = tempfile.mkdtemp(prefix="drill-", dir=WORK)
real_root, DR.ROOT = DR.ROOT, droot


def speech_cfg(voice):
    json.dump({"profiles": {"network": ({"voice": voice} if voice is not None else {})}}, open(os.path.join(droot, "config.json"), "w"))
    return DR.no_speech_server("network")


check("the drill treats 'no speech server in config.json' as nothing to check",
      speech_cfg({"url": ""}) and speech_cfg({"url": "  "}) and speech_cfg({}) and speech_cfg(None))
check("a speech server that is set still has to answer", not speech_cfg({"url": "http://192.168.1.6:8881"}))
os.remove(os.path.join(droot, "config.json"))
check("a config that cannot be read is not taken as permission to skip", DR.no_speech_server("network") is False)
DR.ROOT = real_root
dsrc = open(os.path.join(SRC, "drill.py"), encoding="utf-8").read()
check("the drill skips speak-and-hear only on the browser-voice answer AND no server set",
      'if code == 503 and hv.get("x-jarvis-voice") == "browser" and no_speech_server(st.get("voice")):' in dsrc
      and dsrc.index("no_speech_server(st.get") < dsrc.index('problems.append(f"/tts gave no WAV'))

# ---------------------------------------------------------------- 6. the installer, setup.sh and the walkthrough
sh = open(os.path.join(SRC, "deploy", "install.sh"), encoding="utf-8").read()
st = open(os.path.join(SRC, "deploy", "setup.sh"), encoding="utf-8").read()
HAS_DOC = os.path.exists(os.path.join(SRC, "INSTALL.md"))          # the walkthrough is in the clone, not in an installed copy
doc = open(os.path.join(SRC, "INSTALL.md"), encoding="utf-8").read() if HAS_DOC else ""
check("the installer has --model and runs the prompt before Jarvis is restarted",
      "--model) MODEL=1 ;;" in sh and "setup_py setup_model.py" in sh and sh.index("setup_py setup_model.py") < sh.index("systemctl restart knowledge-galaxy"))
check("setup.sh knows `model` and runs this folder's copy", "model|keys|outside|app|connection) script=\"$SRC/setup_$what.py\"" in st)
p = subprocess.run(["bash", os.path.join(SRC, "deploy", "setup.sh")], capture_output=True, text=True)
check("setup.sh's help lists it", p.returncode == 2 and "setup.sh model" in p.stdout and "--house NAME on|off" in p.stdout, p.stdout)
# 2.1.0: the installer's looks
sys.path.insert(0, os.path.join(SRC, "deploy"))
import install_orb as ORB  # noqa: E402
pics = [ORB.lines(ORB.frame(t, p_, w)) for t, p_, w in ((0.0, 0.0, 0.0), (12.3, 0.4, 0.0), (99.0, 0.97, 0.0), (100.0, 1.0, 0.3), (104.0, 1.0, 4.0))]
bare = [[re.sub(r"\x1b\[[0-9;]*m", "", ln) for ln in pic] for pic in pics]
check("the installer's picture always fits its frame, and grows from next to nothing to a face with two eyes",
      all(len(pic) == ORB.H and all(len(ln) == ORB.W for ln in pic) for pic in bare)
      and sum(c != " " for ln in bare[0] for c in ln) < 80 < sum(c != " " for ln in bare[2] for c in ln)
      and sum(v == 9 for v in ORB.frame(104.0, 1.0, 4.0).values()) > 90, [sum(c != " " for ln in b for c in ln) for b in bare])
_lg = os.path.join(tempfile.mkdtemp(prefix="orb-"), "log")
open(_lg, "w").write("== old\nold line\n== new\n   \u2026 self-test 8 of 32: B (x) running\n")
check("it says the last thing the step said and knows how far the self-tests are; a missing log is no trouble",
      ORB.tail(_lg, 16) == ("self-test 8 of 32: B (x) running", 0.25) and ORB.tail(_lg + "x", 0) == ("", None))
# 2.1.1: the bar, and the colour that goes with it
_f = tempfile.mkdtemp(prefix="bar-")
_names = "ABCDEFGHIJ"
_tests = lambda upto: "".join(f"   \u2026 self-test {i + 1} of 10: {n} (x) running\n   \u2026 self-test {n} (x): ok in {40 if n == 'A' else 5}s\n" for i, n in enumerate(_names[:upto]))   # noqa: E731
_run = [("Checking Python", 4), ("Installing files into /opt/x", 1), ("Building the index", 1), ("Service user and systemd unit", 1), ("Waiting for Hearth", 2), ("Checking that everything works", 100)]
open(_f + "/log.1", "w").write("".join(f"== {n}\n{_tests(10) if n.startswith('Checking that') else ''}-- took {s}\n" for n, s in _run))
_seen, _text = [], ""
for _n, _s in _run:
    _text += f"== {_n}\n"
    for _k in range(0, _s + 1):
        open(_f + "/log", "w").write(_text + (_tests(sum(_k >= x for x in (40, 45, 50, 55, 60, 65, 70, 75, 80, 85))) if _s == 100 else ""))
        _seen.append(ORB.progress(ORB.read_log(_f + "/log"), ORB.read_log(_f + "/log.1"), _n, _k))
    _text += f"-- took {_s}\n"
_p = [x for x, _ in _seen]
check("the bar goes by time: near nothing at the start, half way at half time, nearly full at the end, and it hardly ever steps back",
      _p[0] < 0.03 and 0.35 < ORB.progress(ORB.read_log(_f + "/none"), ORB.read_log(_f + "/log.1"), "Checking that everything works", 50)[0] < 0.6
      and _p[-1] > 0.9 and max(a - b for a, b in zip(_p, _p[1:])) < 0.08 and all(0 <= x <= 1 and r > 0 for x, r in _seen), (_p[0], _p[-1], max(a - b for a, b in zip(_p, _p[1:]))))
open(_f + "/ask", "w").write("== Checking Python\n-- took 4\n== The brain\n-- asks\n-- took 900\n== Building the index\n")
check("time spent waiting for an answer does not count", ORB.progress(ORB.read_log(_f + "/ask"), ([], {}, ("", 0, 0)), "Building the index", 0)[0] < 0.05)
check("a first installation has no earlier times and still gets a sensible bar",
      0.2 < ORB.progress(([["Checking that everything works", None, False]], {n: 9 for n in ("A", "B", "AF", "C", "D")}, ("E", 10, time.time() - 9)), ([], {}, ("", 0, 0)), "Checking that everything works", 60)[0] < 0.7)
check("from red through gold to green, never past the ends", ORB.shade(0.0, 6) in (160, 196, 202, 203, 166, 167, 209) and ORB.shade(1.0, 6) in (40, 41, 46, 47, 77, 78, 83, 84)
      and all(16 <= ORB.shade(i / 50, v) <= 255 for i in range(51) for v in range(10)) and ORB.words(20) == "less than a minute left" and ORB.words(130) == "about 2 min left",
      (ORB.shade(0.0, 6), ORB.shade(1.0, 6)))
# 2.4.6: side by side the bar goes by the clock, and an earlier run one after another is no measure for it
_side = "== Checking that everything works\n   \u2026 10 self-tests, 6 at a time\n   \u2026 1/10 self-test A (x): ok in 20s\n"
open(_f + "/side", "w").write(_side)
check("self-tests side by side: the bar goes by the clock, also after an installation that ran them one after another",
      ORB.read_log(_f + "/side")[2][1] == 0 and 0.35 < ORB.progress(ORB.read_log(_f + "/side"), ([["Checking that everything works", 400, False]], {}, ("J", 10, 0)), "Checking that everything works",
                                                                    ORB.USUAL["Checking that everything works"] / 2)[0] < 0.65)
_h = tempfile.mkdtemp(prefix="crowd-")
os.mkdir(_h + "/tests")
for _k, _body in (("good", "print('PASS fine'); print('PASS too')"), ("broken", "print('PASS one'); print('FAIL no good')"), ("skips", "print('WARN skipped')"),
                  ("shy", "import os\nd = os.path.dirname(__file__) + '/seen'\nif not os.path.exists(d): open(d, 'w').close(); print('FAIL crowded')\nelse: print('PASS alone')")):
    open(f"{_h}/tests/test_section_{_k}.py", "w").write(_body + "\n")
_code = "import sys, json; sys.path.insert(0, sys.argv[1]); import preflight as P; P.ROOT = sys.argv[2]; P.check_self_tests(); print('@' + json.dumps(P.RESULTS[-1]))"


def _crowd(n):
    if os.path.exists(_h + "/tests/seen"):
        os.remove(_h + "/tests/seen")
    out = subprocess.run([sys.executable, "-c", _code, SRC, _h], capture_output=True, text=True, env=dict(os.environ, JARVIS_SELF_TESTS=str(n))).stdout
    return out, json.loads(out.rsplit("@", 1)[-1]) if "@" in out else [None, "", ""]


_o, _r = _crowd(4)
check("side by side: a self-test that fails beside others gets a second try alone; a broken one still fails, and only it is named",
      _r[0] == "fail" and "BROKEN: no good" in _r[2] and "SHY" not in _r[2] and "SHY on its own: ok" in _o and "BROKEN on its own: FAIL" in _o and "4 at a time" in _o, (_o, _r))
os.remove(_h + "/tests/test_section_broken.py")
_o, _r = _crowd(4)
check("and the result says which one passed only when alone", _r[0] == "pass" and "GOOD 2" in _r[2] and "Passed only when run alone: SHY" in _r[2], (_o, _r))
_o, _r = _crowd(1)
check("JARVIS_SELF_TESTS=1 runs them one after another, as before", _r[0] == "fail" and "SHY: crowded" in _r[2] and "self-test 1 of 3: GOOD running" in _o and "on its own" not in _o, (_o, _r))
ui = open(os.path.join(SRC, "deploy", "install_ui.sh"), encoding="utf-8").read()
_n = tempfile.mkdtemp(prefix="notes-")
open(_n + "/log", "w").write("Dec 26 07:39:36 hub python3[9]:   studio: not ready: HyperFrames isn't installed\nskipped: something you should know\n")
_p = subprocess.run(["bash", "-c", 'SECONDS=0; . "$1/deploy/install_ui.sh"; exec 3>&1 4>&2; UI_LOG="$2/log"; UI_STEP=Waiting; UI_KIND=quiet; UI_OK=ok; UI_NOTE=!; ui_end', "x", SRC, _n],
                    capture_output=True, text=True)
check("a finished step repeats what the installer itself said, never a line of the system's log", "skipped: something" in _p.stdout and "studio" not in _p.stdout, (_p.stdout, _p.stderr))
check("plain text with --plain, NO_COLOR, no terminal and for an update by voice; the log is root's alone; sign-in codes are shown, never logged",
      all(x in ui for x in ('[ "$PLAIN" = 0 ]', '[ "$UNATTENDED" = 0 ]', 'NO_COLOR', '[ -t 1 ]', "umask 077")) and "--plain) PLAIN=1" in sh
      and 'talk "Family: everyone' in sh)
p = subprocess.run(["bash", os.path.join(SRC, "deploy", "install.sh"), "--help"], capture_output=True, text=True)
check("the installer's help lists it, and still ends where it did", "--model " in p.stdout and "--no-self-update: off" in p.stdout, p.stdout[-300:])
check("the walkthrough's step 3 uses it and no longer starts with a text editor",
      not HAS_DOC or "sudo ./deploy/install.sh --model" in doc and doc.index("install.sh --model") < doc.index("By hand, if you prefer") and "sudo nano" not in doc.split("## Step 3.")[1].split("## Step 4.")[0])

# ---------------------------------------------------------------- 6b. the template's addresses belong to nobody (2.0.3)
tpl_raw = open(os.path.join(SRC, "deploy", "config.hub.json"), encoding="utf-8").read()
tpl_ = json.loads(tpl_raw)
check("no example address could be a real device in somebody's house",
      not [l for l in tpl_raw.splitlines() if "http://192.168." in l or "@192.168." in l] and "192.0.2." in tpl_raw)
sys.path.insert(0, SRC)
import languard as _lg  # noqa: E402
import preflight as _pf  # noqa: E402
import reflex_link as _rx  # noqa: E402
import setup_model as _sm  # noqa: E402
import setup_vendor as _sv  # noqa: E402

try:
    _lg.open_lan(__import__("urllib.request").request.Request("http://192.0.2.230:8000/v1/models"), 3, reason="self-test Y: an example address")
    _went = True
except _lg.NotLocal:
    _went = False
check("Jarvis refuses to contact an example address at all", not _went)
check("the self-check knows the template has no model yet, and a real one is not taken for an example",
      _pf.no_brain_yet(tpl_) and not _pf.no_brain_yet(dict(tpl_, brains={"network": {"base_url": "http://192.168.1.230:8000/v1"}})))
check("the example reflex server counts as not set up; a real one still counts",
      not _rx.configured(tpl_) and _rx.configured({"reflex": {"url": "http://192.168.1.6:8002/v1"}}))
for _name, _c in (("today's", tpl_), ("an older install's", json.loads(tpl_raw.replace("192.0.2.", "192.168.1.")))):
    _c = json.loads(json.dumps(_c))
    _sm.the_rest(_c, True, True)
    check(f"tidying clears {_name} example brains, speech, search and reflex",
          not _sm.examples_left(_c) and not _sm.speech_left(_c) and not _sm.search_left(_c) and _c["reflex"]["url"] == "", _c.get("reflex"))
_c = json.loads(tpl_raw)
_c["reflex"]["url"] = "http://192.168.1.77:8002/v1"
_sm.the_rest(_c, True, True)
check("a reflex server of your own is left alone", _c["reflex"]["url"] == "http://192.168.1.77:8002/v1")
_line = next(l for l in sh.splitlines() if 'str(b.get("base_url","")).startswith(' in l)
_starts = tuple(re_.findall(r'"(http://[^"]+)"', _line)) if (re_ := __import__("re")) else ()
check("a first install is asked where Jarvis should think: the template's own brain counts as an example",
      tpl_["brains"]["network"]["base_url"].startswith(_starts) and "http://192.168.1.230:8000/v1".startswith(_starts), _starts)
check("a folder programs can run from is recognised", _sv.can_run_in(WORK))
check("the last lines speak of nobody's own proxy or DNS program", "Technitium" not in sh and "NPMPlus proxy host" not in sh)

# 2.4.2: the installer asks about web search once
_t = {"web": {"enabled": True, "searxng_url": _sm.EXAMPLE_SEARCH[0]}, "brains": {}}
_argv, sys.argv = sys.argv, ["setup_model.py", "--search-later"]
_c = json.loads(json.dumps(_t)); _said = _sm.the_rest(_c, True, True)
check("when the installer's own question about web search is still to come, this one leaves it alone", _c == _t and not _said, (_c, _said))
sys.argv = _argv
_c = json.loads(json.dumps(_t)); _said = _sm.web_search(_c, False, True)
check("not now: web search is off, and the lines say how to add it later", _c["web"]["enabled"] is False and "--with-search" in _said[0], _said)
_ask, _ans = _sm.ask, _sm.search_answers
_sm.ask, _sm.search_answers = (lambda q, secret=False: "10.0.0.5:8888"), (lambda url: True)
_c = {"web": {"enabled": False}}; _sm.web_search(_c, True, True)
check("somebody's own SearXNG is kept once it has answered, and switched on", _c["web"] == {"enabled": True, "searxng_url": "http://10.0.0.5:8888"}, _c)
_sm.ask, _sm.search_answers = _ask, _ans
_i = open(os.path.join(SRC, "deploy", "install.sh")).read()
check("the installer's questions offer a plain 'not now', and Enter means it", "3) Not now." in _i and "[3]: " in _i and "4) Not now: only at home" in _i and "Choose 1, 2, 3 or 4 [4]: " in _i)

# ---------------------------------------------------------------- 7. the firewall finds the network
check("no network is assumed any more", "192.168.1.0/24}" not in sh and "192.168.1.206" not in sh
      and 'NPMPLUS_IP="${NPMPLUS_IP:-}"; LAN_CIDR="${LAN_CIDR:-}"' in sh)
fw = sh[sh.index('if [ "$FIREWALL" = 1 ] && command -v ufw'):sh.index('# "Jarvis, update yourself" (1.7.0)')]
check("the rules are only written after the network is known and you are inside it",
      fw.index('the firewall was NOT changed') < fw.index('ufw allow from "$LAN_CIDR" to any port 22')
      and fw.count("the firewall was NOT changed") == 2 and "would be shut out" in fw)
check("SSH from the home network is allowed before anything is switched on",
      fw.index('ufw allow from "$LAN_CIDR" to any port 22') < fw.index("ufw --force enable"))
check("a proxy address is optional", '[ -n "$NPMPLUS_IP" ] && ufw allow from "$NPMPLUS_IP"' in fw)
check("the walkthrough no longer warns that --firewall assumes a network", not HAS_DOC or "It assumes your home network" not in doc
      and "It works out your home network" in doc)

# the two small programs inside the firewall block, run for real
import re  # noqa: E402

progs = re.findall(r"\"\$PY\" -I -c '\n(.*?)\n'", fw, re.S)
finders = [l.strip() for l in fw.splitlines() if l.strip().startswith(('DEV="$(', 'ADDR="$('))]
check("the firewall block holds its two small programs and the two lines that read this machine's address",
      len(progs) == 2 and len(finders) == 2, (len(progs), finders))
if len(progs) == 2 and len(finders) == 2:
    fake = tempfile.mkdtemp(prefix="bin-", dir=WORK)

    def fake_ip(default, addr):
        """What --firewall would take as the home network on a machine whose `ip` prints these two lines."""
        with open(os.path.join(fake, "ip"), "w") as f:
            f.write(f"#!/bin/sh\ncase \"$*\" in\n  *route*) echo '{default}' ;;\n  *addr*) echo '{addr}' ;;\nesac\n")
        os.chmod(os.path.join(fake, "ip"), 0o755)
        env = dict(os.environ, PATH=fake + os.pathsep + os.environ["PATH"])
        sh_out = subprocess.run(["bash", "-c", "set -euo pipefail\n" + "\n".join(finders) + '\nprintf %s "${ADDR:-}"'],
                                capture_output=True, text=True, env=env)
        return subprocess.run([sys.executable, "-I", "-c", progs[0], sh_out.stdout], capture_output=True, text=True).stdout.strip()

    got = fake_ip("default via 192.168.50.1 dev ens18 proto dhcp src 192.168.50.20 metric 100",
                  "2: ens18    inet 192.168.50.20/24 brd 192.168.50.255 scope global dynamic ens18")
    check("a /24 home network is found from the machine's own address", got == "192.168.50.0/24", got)
    got = fake_ip("default via 10.0.0.1 dev eth0", "2: eth0    inet 10.0.4.20/22 brd 10.0.7.255 scope global eth0")
    check("other sizes of network too", got == "10.0.4.0/22", got)
    got = fake_ip("default via 8.8.8.1 dev eth0", "2: eth0    inet 8.8.8.9/24 scope global eth0")
    check("a public address is not taken for a home network", got == "", got)
    got = fake_ip("default via 10.0.0.1 dev eth0", "2: eth0    inet 10.1.2.3/8 scope global eth0")
    check("a network too wide to be a home is not guessed", got == "", got)
    got = fake_ip("", "")
    check("no default route: no guess", got == "", got)
    os.remove(os.path.join(fake, "ip"))
    with open(os.path.join(fake, "ip"), "w") as f:
        f.write("#!/bin/sh\nexit 127\n")
    os.chmod(os.path.join(fake, "ip"), 0o755)
    r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + "\n".join(finders) + '\necho "went on:${ADDR:-}"'],
                       capture_output=True, text=True, env=dict(os.environ, PATH=fake + os.pathsep + os.environ["PATH"]))
    check("a machine where `ip` fails does not stop the installer", r.stdout.strip() == "went on:", (r.stdout, r.stderr))

    def inside(net, who):
        return subprocess.run([sys.executable, "-I", "-c", progs[1], net, who], capture_output=True, text=True).stdout.strip()

    check("someone connected from inside the network may go on", inside("192.168.50.0/24", "192.168.50.50") == "yes")
    check("someone connected from outside it is stopped", inside("192.168.50.0/24", "100.64.0.7") == "no")
    check("at the machine's own keyboard (no remote address) may go on", inside("192.168.50.0/24", "") == "yes")
    check("a network that is not a network is refused", inside("x", "") == "bad" and inside("192.168.1.0/33", "") == "bad"
          and inside("192.168.1.5/24", "") == "bad")

# ---------------------------------------------------------------- 8. the help panel is on the page
for page in ("index.html",):
    html = open(os.path.join(SRC, "viewer", page), encoding="utf-8").read()
    check(f"{page} loads the help panel after the panel framework",
          "help-panel.js" in html and html.index("panels.js") < html.index("help-panel.js"))
js = open(os.path.join(SRC, "viewer", "help-panel.js"), encoding="utf-8").read()
check("the help panel registers itself and reads what this Jarvis can do", "P.register(" in js and "window.JarvisPanels" in js and "/api/setup" in js)
check("it builds the page without innerHTML from data", ".innerHTML" not in js)

srv.shutdown()
shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
