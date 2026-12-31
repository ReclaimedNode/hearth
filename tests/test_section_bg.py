#!/usr/bin/env python3
"""Section BG: the hub inside Hearth for Mac. What the app does itself counts as set up and what can't be done there isn't offered (app_health.py, which a hub on a server
never loads); and the words for a Mac that keeps the app away from the home network (hub_home.walled_off).

    python3 tests/test_section_bg.py
"""
import errno
import json
import os
import re
import subprocess
import sys
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import hub_home  # noqa: E402
import setup_model  # noqa: E402

results = []


def check(what, yes, more=""):
    results.append(bool(yes))
    print(("PASS " if yes else "FAIL ") + what + ("" if yes else f"  {more}"))


def read(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


far, here = "http://192.168.1.20:8000/v1", "http://127.0.0.1:8000/v1"
shut = urllib.error.URLError(OSError(errno.EHOSTUNREACH, "No route to host"))
was = hub_home.IN_APP, sys.platform
try:
    hub_home.IN_APP, sys.platform = True, "darwin"
    check("in the Mac app, no route: it names the setting and the machine", "Local Network" in hub_home.walled_off(shut, far) and "192.168.1.20" in hub_home.walled_off(shut, far))
    check("the same error without the wrapping", hub_home.walled_off(shut.reason, far))
    check("refused is something else", not hub_home.walled_off(urllib.error.URLError(ConnectionRefusedError(errno.ECONNREFUSED, "no")), far))
    check("this Mac itself is something else", not hub_home.walled_off(shut, here))
    check("the setup screen says it too", "Local Network" in setup_model.why(shut, far))
    hub_home.IN_APP = False
    check("a hub on a server never says it", not hub_home.walled_off(shut, far) and "nothing answered" in setup_model.why(shut, far))
finally:
    hub_home.IN_APP, sys.platform = was

# the hub inside Hearth for Mac: what the app does itself. In a program of its own, because it changes the health page for good
p = subprocess.run([sys.executable, "-B", "-c", r"""
import json, health_link as H, config_needs as N, frontdoor, app_health as A
class R:
    def _json(self, o, code=200): self.got = (code, o)
before = {c.__name__ for c in H.CHECKS}; whole = N.checklist({}, {}); A.boot({}); A.boot({})
rows = lambda: {r["id"]: r for r in H.run({})}
r, out = R(), {}
out["waiting"] = rows()["voice"]["state"] == "off"
A.handle(r, "POST", "/app/parts", {"voice": {"state": "ok", "detail": "by this Mac"}, "ears": {"state": "ok"}, "push": {"state": "ok"}}); x = rows()
out["said"] = r.got[0] == 200 and [x[i]["state"] for i in ("voice", "ears", "push", "database", "backup")] == ["ok"] * 5
A.handle(r, "POST", "/app/parts", {"voice": {"state": "fail", "detail": "it broke"}}); x = rows()
out["fails"] = x["voice"]["state"] == "fail" and "it broke" in x["voice"]["detail"] and x["ears"]["state"] == "ok"
A.handle(r, "POST", "/app/parts", {"voice": {"state": "great"}, "disk": {"state": "ok"}}); out["nonsense"] = r.got[0] == 400
out["not ours"] = A.handle(r, "GET", "/app/parts", {}) is False and A.handle(r, "POST", "/chat", {}) is False
less = N.checklist({}, {}); out["no root"] = 0 < len(less) < len(whole) and not any("sudo" in i["how"] and i["state"] != "ready" for i in less) and any("Telegram" in i["tool"] for i in less)
page = frontdoor.SETTINGS_HTML; out["no nightly"] = page.count("#safety{{display") == 1 and "#safety{display" in page.format(whose="x")
out["the rest"] = {"brain", "house", "search", "disk"} <= {c.__name__ for c in H.CHECKS}
print(json.dumps(out))
"""], cwd=ROOT, capture_output=True, text=True, timeout=90)
got = json.loads(p.stdout.strip().splitlines()[-1]) if p.returncode == 0 else {}
WORDS = {"waiting": "until the app has said something, its voice isn't called ready", "said": "what the app does counts as set up", "fails": "a voice that failed is shown as failed",
         "nonsense": "anything else is refused", "not ours": "other requests are left alone", "no root": "nothing that needs sudo is offered in the app", "no nightly": "nor the server's nightly backup",
         "the rest": "everything else is checked as before"}
for k, words in WORDS.items():
    check("in the Mac app: " + words, got.get(k), got or p.stderr[-600:])
said = read("server.py")
check("the brain can't be reached: both ways of asking it name the setting", said.count('raise RuntimeError(hub_home.walled_off(e, b["base_url"]) or f"cannot reach brain') == 2 and said.count("raise RuntimeError(f\"cannot reach brain at {b['base_url']}: ") == 0)
check("a hub on a server doesn't load it", re.search(r"if hub_home\.IN_APP:[^\n]*\n[^\n]*app_health", read("server.py")) and read("server.py").count("app_health") == 1)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
