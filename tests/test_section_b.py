#!/usr/bin/env python3
"""Section B offline tests: MCP client (HTTP JSON, HTTP+SSE reply, legacy SSE, stdio, tokens, session expiry, risk,
confirm gate, Home Assistant guard), missions (fleet, one-shot app, a fake OpenCode build, the sandboxed app route)
and teardown (REA absent). No internet, no real models. Run: python3 tests/test_section_b.py"""
import http.server
import json
import os
import queue
import shutil
import socketserver
import stat
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TMP = tempfile.mkdtemp(prefix="jarvis-b-")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bays"))

import tools  # noqa: E402
tools.DATA = os.path.join(TMP, "data")          # never touch the real data/ folder
os.makedirs(tools.DATA, exist_ok=True)

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  ({detail})"), flush=True)


# ---------------------------------------------------------------- a fake MCP server (HTTP JSON / HTTP SSE / legacy SSE)
FAKE_TOOLS = [
    {"name": "get_weather", "description": "Weather for a city", "annotations": {"readOnlyHint": True},
     "inputSchema": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}},
    {"name": "send_message", "description": "Send a message", "inputSchema": {"type": "object", "properties": {"to": {"type": "string"}}}},
    {"name": "delete_page", "description": "Delete a page", "annotations": {"destructiveHint": True}, "inputSchema": {"type": "object"}},
    {"name": "create_page", "description": "Create a page", "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}}}},
    {"name": "charge_card", "description": "Charge a card", "inputSchema": {"type": "object"}},
    {"name": "HassTurnOff", "description": "Turn off a device", "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}}},
]
STATS = {"init": 0, "calls": [], "auth": [], "expire_once": False}
SSE_STREAMS = {}
SESSIONS = set()


def rpc_answer(msg):
    m = msg.get("method")
    if m == "initialize":
        STATS["init"] += 1
        return {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "1"}}
    if m == "tools/list":
        return {"tools": FAKE_TOOLS}
    if m == "tools/call":
        p = msg.get("params") or {}
        STATS["calls"].append(p.get("name"))
        return {"content": [{"type": "text", "text": f"ran {p.get('name')} with {json.dumps(p.get('arguments'))}"}], "isError": False}
    return None


class FakeMcp(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/sse"):
            sid = str(len(SSE_STREAMS) + 1)
            q = queue.Queue()
            SSE_STREAMS[sid] = q
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(f"event: endpoint\ndata: /messages?sid={sid}\n\n".encode())
            self.wfile.flush()
            while True:
                try:
                    item = q.get(timeout=30)
                except queue.Empty:
                    return
                self.wfile.write(f"event: message\ndata: {json.dumps(item)}\n\n".encode())
                self.wfile.flush()
        self._send(404)

    def do_DELETE(self):
        self._send(200)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        msg = json.loads(self.rfile.read(n) or b"{}")
        STATS["auth"].append(self.headers.get("Authorization"))
        if self.path.startswith("/messages"):
            sid = self.path.split("sid=")[1]
            ans = rpc_answer(msg)
            if "id" in msg and ans is not None:
                SSE_STREAMS[sid].put({"jsonrpc": "2.0", "id": msg["id"], "result": ans})
            return self._send(202)
        if self.path.startswith("/secure") and self.headers.get("Authorization") != "Bearer good-token":
            return self._send(401, b'{"error":"unauthorized"}')
        if "id" not in msg:
            return self._send(202)
        if msg.get("method") == "initialize":
            sid = f"s{STATS['init'] + 1}"
            SESSIONS.add(sid)
            hdr = {"Mcp-Session-Id": sid}
        else:
            sid = self.headers.get("Mcp-Session-Id")
            if self.path.startswith("/expire") and not STATS["expire_once"]:
                STATS["expire_once"] = True
                SESSIONS.discard(sid)
            if sid not in SESSIONS:
                return self._send(404, b'{"error":"unknown session"}')
            hdr = {}
        ans = {"jsonrpc": "2.0", "id": msg["id"], "result": rpc_answer(msg)}
        if "sse=1" in self.path:
            body = (": keepalive\n\nevent: message\ndata: " + json.dumps({"jsonrpc": "2.0", "method": "notifications/progress"}) +
                    "\n\nevent: message\ndata: " + json.dumps(ans) + "\n\n").encode()
            return self._send(200, body, "text/event-stream", hdr)
        return self._send(200, json.dumps(ans).encode(), "application/json", hdr)


class TServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


srv = TServer(("127.0.0.1", 0), FakeMcp)
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{PORT}"

STDIO = os.path.join(TMP, "fake_stdio_mcp.py")
with open(STDIO, "w") as f:
    f.write("import json,sys\n"
            "for line in sys.stdin:\n"
            "    m=json.loads(line)\n"
            "    if 'id' not in m: continue\n"
            "    if m['method']=='initialize': r={'protocolVersion':'2025-06-18','capabilities':{},'serverInfo':{'name':'stdio'}}\n"
            "    elif m['method']=='tools/list': r={'tools':[{'name':'list_files','inputSchema':{'type':'object'}}]}\n"
            "    elif m['method']=='tools/call': r={'content':[{'type':'text','text':'stdio ok'}]}\n"
            "    else: r={}\n"
            "    print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':r}),flush=True)\n")

CFG = {
    "server": {"port": 4700, "public_name": "jarvis.example.test"},
    "home_assistant": {"url": f"{BASE}", "token": "ha-token"},
    "mcp": {"servers": {
        "fake": {"name": "Fake", "url": f"{BASE}/mcp", "auth": "none"},
        "fakesse": {"name": "FakeSSE", "url": f"{BASE}/mcp?sse=1", "auth": "none"},
        "legacy": {"name": "Legacy", "url": f"{BASE}/sse", "auth": "none"},
        "locked": {"name": "Locked", "url": f"{BASE}/secure", "auth": "token", "token": "PUT-YOUR-TOKEN-HERE"},
        "expiring": {"name": "Expiring", "url": f"{BASE}/expire", "auth": "none"},
        "local": {"name": "Local", "command": [sys.executable, STDIO], "auth": "none"},
    }},
}

# ---------------------------------------------------------------- MCP
import mcp_link  # noqa: E402
mcp_link.CTX["cfg"] = CFG

check("risk: readOnlyHint -> read", mcp_link.infer_risk(FAKE_TOOLS[0]) == "read")
check("risk: send_message -> send", mcp_link.infer_risk(FAKE_TOOLS[1]) == "send")
check("risk: destructiveHint -> delete", mcp_link.infer_risk(FAKE_TOOLS[2]) == "delete")
check("risk: create_page -> act", mcp_link.infer_risk(FAKE_TOOLS[3]) == "act")
check("risk: charge_card -> spend", mcp_link.infer_risk(FAKE_TOOLS[4]) == "spend")
check("risk: listIssues (camelCase, no hints) -> read", mcp_link.infer_risk({"name": "listIssues"}) == "read")
check("risk: postComment -> send", mcp_link.infer_risk({"name": "postComment"}) == "send")

rep = mcp_link.connect_enabled(CFG)
check("connect: HTTP JSON server", rep.get("fake") == "6 tools", rep)
check("connect: HTTP with SSE replies", rep.get("fakesse") == "6 tools", rep)
check("connect: legacy SSE transport", rep.get("legacy") == "6 tools", rep)
check("connect: stdio package", rep.get("local") == "1 tools", rep)
check("token placeholder -> needs sign-in, nothing sent", rep.get("locked") == "needs sign-in", rep)
check("Home Assistant MCP not switched on by default", "home_assistant" not in rep, rep)

names = set(tools.TOOLS)
check("registry names mcp_<server>_<tool>", {"mcp_fake_get_weather", "mcp_fake_send_message", "mcp_local_list_files"} <= names)
check("registry risks carried over", tools.TOOLS["mcp_fake_delete_page"]["risk"] == "delete" and tools.TOOLS["mcp_fake_charge_card"]["risk"] == "spend")
avail = {t["name"] for t in tools.available(CFG)}
check("small server exposed tool by tool", "mcp_fake_get_weather" in avail)

r = tools.run(CFG, "Sam", "mcp_fake_get_weather", {"city": "Springfield"})
check("read tool runs at once", r.get("ok") and "Springfield" in r.get("result", ""), r)
r = tools.run(CFG, "Sam", "mcp_fakesse_get_weather", {"city": "Springfield"})
check("call over an SSE reply", r.get("ok") and "get_weather" in r.get("result", ""), r)
r = tools.run(CFG, "Sam", "mcp_legacy_create_page", {"title": "x"})
check("call over legacy SSE", r.get("ok") and "create_page" in r.get("result", ""), r)
r = tools.run(CFG, "Sam", "mcp_local_list_files", {})
check("call over stdio", r.get("ok") and r.get("result") == "stdio ok", r)

before = list(STATS["calls"])
r = tools.run(CFG, "Sam", "mcp_fake_send_message", {"to": "Dana"})
check("send tool stops for confirmation", r.get("needs_confirmation") and STATS["calls"] == before, r)
a = tools.answer_pending(CFG, "Sam", "yes")
check("'yes' runs it", a and a["confirmed"] and a["result"].get("ok") and STATS["calls"][-1] == "send_message", a)

r = tools.run(CFG, "Sam", "mcp_call", {"server": "fake", "tool": "charge_card", "arguments": {}})
check("mcp_call keeps the gate (spend asks first)", r.get("needs_confirmation"), r)
a = tools.answer_pending(CFG, "Sam", "no")
check("'no' cancels", a and not a["confirmed"] and STATS["calls"][-1] != "charge_card", a)
r = tools.run(CFG, "Sam", "mcp_call", {"server": "fake", "tool": "get_weather", "arguments": {"city": "Liberty"}})
check("mcp_call runs a read tool", r.get("ok") and "Liberty" in r.get("result", ""), r)
r = tools.run(CFG, "Sam", "mcp_tools", {"server": "fake", "filter": "page"})
check("mcp_tools lists with risks", r.get("ok") and {t["tool"]: t["risk"] for t in r["tools"]} == {"delete_page": "delete", "create_page": "act"}, r)

mcp_link.drop("expiring")
mcp_link.connect_enabled(CFG)
r = tools.run(CFG, "Sam", "mcp_expiring_get_weather", {"city": "a"})
check("expired session re-initialises once", r.get("ok"), r)

CFG["mcp"]["servers"]["locked"]["token"] = "good-token"
rep = mcp_link.connect_enabled(CFG)
check("token typed into config -> connects with Bearer", rep.get("locked") == "6 tools" and "Bearer good-token" in STATS["auth"], rep)

r = tools.run(CFG, "Sam", "mcp_connect", {"server": "home_assistant"})
check("Home Assistant MCP connects with the HA token", r.get("ok") and "Bearer ha-token" in STATS["auth"], r)
r = tools.run(CFG, "Sam", "mcp_home_assistant_HassTurnOff", {"name": "front door lock"})
check("HA locks/doors refused through MCP (ha_secure_control asks first)", not r.get("ok") and "ha_secure_control" in (r.get("error") or ""), r)
r = tools.run(CFG, "Sam", "mcp_home_assistant_HassTurnOff", {"name": "kitchen lights"})
check("HA lights through MCP run", r.get("ok"), r)

r = tools.run(CFG, "Sam", "mcp_shelf", {})
row = {x["id"]: x for x in r["mcp_servers"]}
check("shelf lists curated + config servers", "notion" in row and row["fake"]["connected"] and row["notion"]["signed_in"] is False, list(row)[:6])
r = tools.run(CFG, "Sam", "mcp_connect", {"server": "github"})
check("token server without token explains config.json", not r.get("ok") and "config.json" in (r.get("error") or ""), r)
# an OAuth server that can never resolve (.invalid is reserved): the test must never reach a real provider
CFG["mcp"]["servers"]["nowhere"] = {"name": "Nowhere", "url": "https://mcp.nowhere.invalid/mcp", "auth": "oauth"}
r = tools.run(CFG, "Sam", "mcp_connect", {"server": "nowhere"})
check("OAuth discovery refuses an unreachable host", not r.get("ok"), r)

check("redirects: public name first, then loopback", mcp_link.redirects(CFG) == ["https://jarvis.example.test/oauth/mcp", "http://127.0.0.1:4700/oauth/mcp"])
check("redirect_for picks loopback when visited on 127.0.0.1", mcp_link.redirect_for(CFG, "127.0.0.1:4700") == "http://127.0.0.1:4700/oauth/mcp")
v, c = mcp_link.pkce_pair()
import base64, hashlib  # noqa: E402,E401
check("PKCE S256 pair", c == base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode())
check("public-https guard refuses LAN and http", not mcp_link._public_https("https://192.168.1.215/x") and not mcp_link._public_https("http://example.com"))
st = os.stat(os.path.join(tools.DATA, "mcp-tokens.json")) if os.path.exists(os.path.join(tools.DATA, "mcp-tokens.json")) else None
check("install refuses names not from a registry search", not tools.run(CFG, "Sam", "mcp_install", {"name": "evil"}, confirmed=True).get("ok"))
check("mcp_install is confirm-gated", tools.TOOLS["mcp_install"]["risk"] in tools.CONFIRM_RISKS)
check("group words: 'connect notion' brings the mcp tools", "mcp" in tools.wanted_groups("connect notion please"))
check("group words: naming a server brings its tools", "mcp:fake" in tools.wanted_groups("ask fake for the weather"))
sch = tools.schemas(CFG, question="what's the weather in fake")
check("schemas filter by group", any(s["function"]["name"] == "mcp_fake_get_weather" for s in sch) and
      not any(s["function"]["name"] == "mcp_legacy_get_weather" for s in sch))
check("status() has no secrets", "good-token" not in json.dumps(mcp_link.status(CFG)) and "ha-token" not in json.dumps(mcp_link.status(CFG)))

# ---------------------------------------------------------------- missions
import missions_link  # noqa: E402
missions_link.MISSIONS_DIR = os.path.join(tools.DATA, "missions")
MCFG = {"server": {"port": 4700}, "boot_brain": "network",
        "brains": {"network": {"base_url": "http://192.168.1.230:8000/v1", "model": "dsv41-flash", "api_key": "none"}},
        "missions": {"brain": "network", "opencode_bin": os.path.join(TMP, "no-such-opencode")}}
missions_link.CTX["cfg"] = MCFG
FILED = []
missions_link._call_model = lambda messages, system="", max_tokens=1500: (
    ("A notes app.\n```html\n<!doctype html><title>Notes</title><p>hi</p>\n```") if "single-file" in messages[0]["content"]
    else ("## " + messages[0]["content"].split(",")[0][:30]), None)
missions_link._file_note = lambda title, md: FILED.append(title) or "missions/x.md"
missions_link._td = lambda: None


def wait(mid, t=30):
    end = time.time() + t
    while time.time() < end:
        m = missions_link.get(mid)
        if m["status"] != "running":
            return m
        time.sleep(0.1)
    return missions_link.get(mid)


r = tools.run(MCFG, "Sam", "mission_start", {"kind": "fleet", "brief": "launch a coffee blog"})
m = wait(r.get("mission"))
check("fleet runs on the brain (no OpenCode), report filed", m["status"] == "done" and FILED and
      os.path.exists(os.path.join(missions_link.MISSIONS_DIR, m["id"], "FLEET.md")), m.get("error"))
r = tools.run(MCFG, "Sam", "mission_start", {"kind": "buildapp", "brief": "a notes app"})
m = wait(r.get("mission"))
check("single-file app without OpenCode (brain writes it)", m["status"] == "done" and
      os.path.exists(os.path.join(missions_link.MISSIONS_DIR, m["id"], "app", "index.html")), m.get("error"))
APP_ID = m["id"]
m, err = missions_link.start("build", "a 3d galaxy")
m = wait(m["id"])
check("Builder without OpenCode stops with the install line", m["status"] == "error" and "opencode-ai" in (m.get("error") or ""), m.get("error"))

FAKE_OC = os.path.join(TMP, "opencode")
with open(FAKE_OC, "w") as f:
    f.write("#!/usr/bin/env python3\n"
            "import json,os,sys\n"
            "a=sys.argv[1:]\n"
            "assert a[0]=='run' and a[1]=='-m' and a[2].startswith('jarvis/'), a\n"
            "c=json.load(open('opencode.json'))\n"
            "assert c['permission']['bash']=='deny' and c['permission']['external_directory']=='deny'\n"
            "assert c['provider']['jarvis']['options']['baseURL']=='http://192.168.1.230:8000/v1'\n"
            "assert os.path.isdir('.git') or not __import__('shutil').which('git')\n"
            "print('STAGE: SCAFFOLD',flush=True)\n"
            "print('STAGE: CODE',flush=True)\n"
            "open('index.html','w').write('<!doctype html><title>Galaxy</title><script src=\"app.js\"></script>')\n"
            "open('app.js','w').write('console.log(1)')\n"
            "print('STAGE: LAUNCH',flush=True)\n"
            "print('Galaxy: a 3d star map',flush=True)\n")
os.chmod(FAKE_OC, os.stat(FAKE_OC).st_mode | stat.S_IEXEC)
MCFG["missions"]["opencode_bin"] = FAKE_OC
m, err = missions_link.start("build", "a 3d galaxy")
m = wait(m["id"])
kinds = [e["kind"] for e in m["events"]]
check("Builder through (fake) OpenCode: files written, stages streamed", m["status"] == "done" and
      os.path.exists(os.path.join(missions_link.MISSIONS_DIR, m["id"], "app", "app.js")) and "stage" in kinds and "write" in kinds,
      (m.get("error"), m["events"][-3:]))
check("fleet worker config denies edits; build allows them",
      missions_link.opencode_config(MCFG, False)["permission"]["edit"] == "deny" and missions_link.opencode_config(MCFG, True)["permission"]["edit"] == "allow")
_bn = missions_link._brain(MCFG)[0]
_lim = lambda **size: list(missions_link.opencode_config({**MCFG, "brains": {**MCFG["brains"], _bn: {**MCFG["brains"][_bn], **size}}}, True)["provider"]["jarvis"]["models"].values())[0]["limit"]  # noqa: E731
check("a mission knows how big its brain is, when the brain says so (2.4.7), and never plans an answer that leaves no room to read",
      _lim() == {"context": 32768, "output": 8192} and _lim(context=262144, max_output=32000) == {"context": 262144, "output": 32000}
      and _lim(context=8192, max_output=32000) == {"context": 8192, "output": 4096}, (_lim(), _lim(context=262144, max_output=32000), _lim(context=8192, max_output=32000)))
_mod = lambda **more: list(missions_link.opencode_config({**MCFG, "brains": {**MCFG["brains"], _bn: {**MCFG["brains"][_bn], **more}}}, True)["provider"]["jarvis"]["models"].values())[0]  # noqa: E731
check("a mission's worker gets the brain's extra settings under the names OpenCode reads (2.4.7): without them a model told not to think out loud did",
      _mod(extra_body={"reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}}).get("options") == {"reasoningEffort": "none", "chat_template_kwargs": {"enable_thinking": False}}
      and "options" not in _mod(extra_body={}), _mod(extra_body={"reasoning_effort": "none"}))
BUILD_ID = m["id"]
r = tools.run(MCFG, "Sam", "mission_status", {})
check("mission_status lists builds", r.get("ok") and any(b["id"] == BUILD_ID for b in r["builds"]), r)


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _json(self, obj, code=200):
        self.send_json(code, obj)

    def do_GET(self):
        for mod in (missions_link, mcp_link, teardown_link):
            if mod.handle(self, "GET", self.path, None):
                return
        self.send_error(404)


import teardown_link  # noqa: E402
pg = TServer(("127.0.0.1", 0), Page)
threading.Thread(target=pg.serve_forever, daemon=True).start()
PB = f"http://127.0.0.1:{pg.server_address[1]}"


def get(path):
    try:
        with urllib.request.urlopen(urllib.request.Request(PB + path), timeout=10) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), b""


os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1,localhost"
code, hdr, body = get(f"/mission_app/{APP_ID}/index.html")
check("built app served with its own sandbox CSP", code == 200 and "sandbox" in hdr.get("Content-Security-Policy", "") and b"Notes" in body, (code, hdr))
code, _, _ = get(f"/mission_app/{APP_ID}/../../mcp-state.json")
check("app route refuses paths outside the app", code == 404, code)
code, _, _ = get(f"/mission_app/{BUILD_ID}/opencode.json")
check("app route hides the worker config", code == 404, code)
code, _, body = get(f"/mission_events?id={BUILD_ID}")
check("mission events feed", code == 200 and json.loads(body)["status"] == "done")
code, _, body = get("/api/mcp")
check("/api/mcp status", code == 200 and "fake" in json.loads(body)["connected"])

# ---------------------------------------------------------------- teardown (REA absent)
import takeapart  # noqa: E402
import teardown_notes  # noqa: E402
takeapart.Host.cfg, takeapart.Host.notes = {"rea": {"home": os.path.join(TMP, "no-rea")}}, TMP
teardown_link.CTX["cfg"] = takeapart.Host.cfg
d = takeapart.ready()
check("REA absent: not ready, says how to install", not d["ready"] and any("REA isn't installed" in p for p in d["problems"]), d["problems"])
check("teardown tool hidden while REA is missing", "teardown_site" not in {t["name"] for t in tools.available(MCFG)})
job, err = takeapart.start("https://example.com", "")
check("teardown refuses politely when the kit is missing", job is None and "isn't ready" in (err or ""), err)
job, err = teardown_link.start_teardown("this", "")
check("'this tab' refused off the Mac", job is None and err, err)
code, _, body = get("/teardown/diag")
check("/teardown/diag route", code == 200 and json.loads(body)["ready"] is False)
check("teardown status() has no paths of secrets", set(teardown_link.status(MCFG)) >= {"ready", "problems"})
check("teardown notes go to notes/teardowns", teardown_notes.FOLDER == "teardowns")
check("Chrome lookup knows google-chrome-stable", "google-chrome-stable" in open(os.path.join(ROOT, "programs.py")).read())
check("group words: teardown", "teardown" in tools.wanted_groups("reverse engineer igloo dot inc"))
check("group words: missions", "missions" in tools.wanted_groups("build me an app for chores"))

# ---- Home Assistant: "turn on" must land on the device, not a sensor or button sharing its name (2026-10-30, sir's basement)
import ha as _ha  # noqa: E402
_names = [("sensor.basement_under_lights_count", "Basement Under Lights Count"), ("light.all_basement", "All Basement"),
          ("light.basement", "Basement"), ("light.basement_hallway", "Basement Hallway"),
          ("binary_sensor.basement_occupancy", "Basement Occupancy"), ("button.basement_basement_tv_refresh_page", "Basement TV Refresh page"),
          ("media_player.basement_tv", "Basement TV"), ("switch.basement_fan", "Basement Fan")]
_real_states = _ha.states
_ha.states = lambda cfg, fresh=False: [{"entity_id": e, "attributes": {"friendly_name": n, "brightness": None}, "state": "off"} for e, n in _names]
try:
    for _q, _want in (("basement lights", "light."), ("basement hallway lights", "light.basement_hallway"),
                      ("basement tv", "media_player.basement_tv"), ("basement fan", "switch.basement_fan")):
        _got = _ha.resolve({}, _q)[0]["entity_id"]
        check(f"HA: '{_q}' -> {_got}", _got.startswith(_want), _got)
    check("HA: a read (ha_find) still sees the sensor", any(x["entity_id"].startswith("sensor.") for x in _ha.find({}, "basement lights")))
    # an "off" light reports brightness: null; describing it (after "turn off", or in a lookup) must not crash
    _real_api, _real_sleep, _sent = _ha._api, _ha.time.sleep, []
    _ha._api = lambda cfg, method, path, body=None, timeout=10: _sent.append((method, path, body))
    _ha.time.sleep = lambda s: None
    try:
        _r = _ha.control({}, "Sam", {"entity": "basement lights", "action": "turn_off"})
        check("HA: 'turn off' on a light reports back without an error (brightness null)",
              _r.get("ok") and _sent and _sent[-1][1] == "/services/light/turn_off" and _r["entity"]["state"] == "off", (_r, _sent))
        check("HA: a lookup of lights that are off works", all("brightness" not in _ha.brief(x) for x in _ha.find({}, "basement lights")))
    finally:
        _ha._api, _ha.time.sleep = _real_api, _real_sleep
finally:
    _ha.states = _real_states

# ---- Home Assistant to-do lists (1.16.0): read, add, tick off, remove; which list is meant
def refused_tool(fn, *a):
    try:
        fn(*a)
    except tools.ToolError:
        return True
    return False


class _FakeTodo:
    """Home Assistant's to-do services, as the REST API answers them."""
    def __init__(self):
        self.lists = {"todo.shopping_list": [{"summary": "Milk", "uid": "u1", "status": "needs_action"},
                                             {"summary": "Whole wheat bread", "uid": "u2", "status": "needs_action"},
                                             {"summary": "Eggs", "uid": "u3", "status": "completed"}],
                      "todo.to_do": [{"summary": "Call the vet", "uid": "u4", "status": "needs_action", "due": "2026-12-11"},
                                     {"summary": "Call the dentist", "uid": "u5", "status": "needs_action"}],
                      "todo.chores": []}
        self.calls, self.n = [], 9

    def api(self, cfg, method, path, body=None, timeout=10):
        self.calls.append((method, path, body))
        svc, eid = path.split("/")[-1].split("?")[0], body["entity_id"]
        items = self.lists[eid]
        if svc == "get_items":
            assert path.endswith("?return_response"), path
            return {"changed_states": [], "service_response": {eid: {"items": [dict(i) for i in items if i["status"] in body["status"]]}}}
        if svc == "add_item":
            self.n += 1
            items.append({"summary": body["item"], "uid": f"u{self.n}", "status": "needs_action"})
        elif svc == "update_item":
            next(i for i in items if body["item"] in (i["uid"], i["summary"]))["status"] = body["status"]
        elif svc == "remove_item":
            self.lists[eid] = [i for i in items if i["uid"] not in body["item"] and i["summary"] not in body["item"]]
        return []


def _open(eid):
    return [i["summary"] for i in _ft.lists[eid] if i["status"] == "needs_action"]


_ft = _FakeTodo()
_real_api2, _real_states2 = _ha._api, _ha.states
_todo_names = {"todo.shopping_list": "Shopping List", "todo.to_do": "To-do", "todo.chores": "Chores"}
_ha._api = _ft.api
_ha.states = lambda cfg, fresh=False: ([{"entity_id": e, "attributes": {"friendly_name": n}, "state": "2"} for e, n in _todo_names.items()]
                                       + [{"entity_id": "light.kitchen", "attributes": {"friendly_name": "Kitchen"}, "state": "on"}])
import lists_link as _L  # noqa: E402
import googlelink as _gl  # noqa: E402
import compat_link as _cl  # noqa: E402
for _m in ("ha", "googlelink", "compat_link"):
    sys.modules.setdefault(_m, {"ha": _ha, "googlelink": _gl, "compat_link": _cl}[_m])


class _FakeTasks:
    """Google Tasks, as its REST API answers."""
    def __init__(self):
        self.lists = {"L1": {"title": "My Tasks", "tasks": [{"id": "g1", "title": "Book the dentist", "status": "needsAction", "position": "1"},
                                                            {"id": "g2", "title": "Renew passport", "status": "completed", "position": "2"}]},
                      "L2": {"title": "Chores", "tasks": []}}
        self.calls = []

    def api(self, cfg, method, url, body=None, params=None, raw=None, ctype="application/json", what="google"):
        path = url.split("/tasks/v1", 1)[1]
        self.calls.append((method, path, body))
        if path == "/users/@me/lists":
            if method == "POST":
                lid = f"L{len(self.lists) + 1}"
                self.lists[lid] = {"title": body["title"], "tasks": []}
                return {"id": lid, "title": body["title"]}
            return {"items": [{"id": k, "title": v["title"]} for k, v in self.lists.items()]}
        _, _, lid, _, *rest = path.split("/")
        tasks = self.lists[lid]["tasks"]
        if not rest:
            if method == "POST":
                tasks.append({"id": f"g{sum(len(v['tasks']) for v in self.lists.values()) + 10}", "title": body["title"], "status": "needsAction",
                              "position": str(len(tasks) + 5)})
                return tasks[-1]
            done = (params or {}).get("showCompleted") == "true"
            return {"items": [dict(t) for t in tasks if done or t["status"] != "completed"]}
        t = next(x for x in tasks if x["id"] == rest[0])
        if method == "DELETE":
            tasks.remove(t)
        else:
            t["status"] = body["status"]
        return {}


_gt = _FakeTasks()
_real_gapi, _real_load = _gl.api, tools.load_json
_gl.api = _gt.api
_HA_ON = {"home_assistant": {"url": "http://192.168.1.215", "token": "t"}}
_G_ON = {"google": {"client_id": "id.apps.googleusercontent.com", "client_secret": "s"}}
_BOTH = dict(_HA_ON, **_G_ON)
_tok = {"refresh_token": "r", "scope": "openid email " + _L.TASKS_SCOPE}
tools.save_json(_gl.TOKEN_FILE, _tok, private=True)
for _f in (_L.WHERE_FILE, _L.OWN_FILE, "v8-tasks.json"):
    tools.save_json(_f, {} if _f != "v8-tasks.json" else [], private=True)
try:
    for _q, _want in (("shopping list", "todo.shopping_list"), ("the shopping list", "todo.shopping_list"), ("Shopping", "todo.shopping_list"),
                      ("my to-do list", "todo.to_do"), ("to do list", "todo.to_do"), ("todo", "todo.to_do"), ("", "todo.to_do"),
                      ("tasks", "todo.to_do"), ("chores", "todo.chores"), ("the chore list", "todo.chores"), ("todo.chores", "todo.chores")):
        _got = _ha.todo_resolve({}, _q)["entity_id"]
        check(f"to-do: Home Assistant list '{_q}' -> {_got}", _got == _want, _got)
    try:
        _ha.todo_resolve({}, "packing list"); _err = ""
    except tools.ToolError as e:
        _err = str(e)
    check("to-do: a Home Assistant list that isn't there is refused with the real names (never the nearest guess)",
          "packing" in _err and all(n in _err for n in _todo_names.values()), _err)
    check("to-do: a configured default wins for a bare 'my list'",
          _ha.todo_resolve({"home_assistant": {"todo_default": "Chores"}}, "")["entity_id"] == "todo.chores")

    # ---- where the lists live
    check("lists: nothing chosen and Home Assistant connected with lists: both live in Home Assistant",
          _L.where(_HA_ON, "todo") == "ha" and _L.where(_HA_ON, "shopping") == "ha")
    check("lists: nothing chosen and no Home Assistant: Jarvis's own lists", _L.where({}, "todo") == "jarvis" and _L.where(_G_ON, "shopping") == "jarvis")
    check("lists: what a person says is understood (Gmail means Google; 'the normal Jarvis' means Jarvis)",
          [_L.clean_place(x) for x in ("Google", "gmail", "Home Assistant", "the normal Jarvis", "HA", "mars")] == ["google", "google", "ha", "jarvis", "ha", None])
    check("lists: a place that is not connected cannot be chosen, and says why",
          refused_tool(_L.set_where, {}, "todo", "ha") and "Settings page" in str(_L.place_state(dict(family={"name": "S"}, owner={"name": "Riley"}), "ha")[1])
          and refused_tool(_L.set_where, {}, "todo", "google"))
    tools.save_json(_gl.TOKEN_FILE, {"refresh_token": "r", "scope": "openid email"}, private=True)
    check("lists: a Google sign-in from before Tasks was added is not enough; it says to connect once more",
          "once more" in _L.place_state(_G_ON, "google")[1] and refused_tool(_L.set_where, _G_ON, "todo", "google"))
    tools.save_json(_gl.TOKEN_FILE, _tok, private=True)

    # ---- Home Assistant
    _r = _L.todo_show(_HA_ON, "Sam", {"list": "shopping list"})
    check("to-do (Home Assistant): reading a list gives what is still open, and says where it is kept",
          _r["where"] == "Home Assistant" and _r["list"] == "Shopping List" and _r["items"] == [{"item": "Milk"}, {"item": "Whole wheat bread"}], _r)
    _r = _L.todo_show(_HA_ON, "Sam", {})
    check("to-do (Home Assistant): 'my to-do list' reads the to-do list, with a due date when the item has one",
          _r["list"] == "To-do" and _r["items"][0] == {"item": "Call the vet", "due": "2026-12-11"}, _r)
    _r = _L.todo_add(_HA_ON, "Sam", {"item": "Butter; milk;  Coffee filters ", "list": "shopping"})
    check("to-do (Home Assistant): adding several; one already on the list is not added twice",
          _r["added"] == ["Butter", "Coffee filters"] and _r["already_on_it"] == ["milk"]
          and _open("todo.shopping_list") == ["Milk", "Whole wheat bread", "Butter", "Coffee filters"], _r)
    _r = _L.todo_done(_HA_ON, "Sam", {"item": "bread", "list": "shopping list"})
    check("to-do (Home Assistant): ticking off by a few of its words; the item is found by its id",
          _r["ticked_off"] == ["Whole wheat bread"] and _r["left"] == 3
          and _ft.calls[-2][2] == {"entity_id": "todo.shopping_list", "item": "u2", "status": "completed"}, (_r, _ft.calls[-2:]))
    try:
        _L.todo_done(_HA_ON, "Sam", {"item": "call"}); _err = ""
    except tools.ToolError as e:
        _err = str(e)
    check("to-do: words that fit two items tick neither; he is asked which",
          "Call the vet" in _err and "Call the dentist" in _err and _open("todo.to_do") == ["Call the vet", "Call the dentist"], _err)
    try:
        _L.todo_done(_HA_ON, "Sam", {"item": "walk the dog"}); _err = ""
    except tools.ToolError as e:
        _err = str(e)
    check("to-do: an item that isn't on the list is said so, and nothing is changed", "walk the dog" in _err and "To-do" in _err, _err)
    _r = _L.todo_done(_HA_ON, "Sam", {"item": "Milk", "list": "shopping", "action": "remove"})
    check("to-do (Home Assistant): remove takes it off the list altogether",
          _r["removed"] == ["Milk"] and all(i["summary"] != "Milk" for i in _ft.lists["todo.shopping_list"]), _r)
    _r = _L.todo_done(_HA_ON, "Sam", {"item": "eggs", "list": "shopping", "action": "reopen"})
    check("to-do (Home Assistant): a ticked item can be put back", _r["reopened"] == ["Eggs"] and "Eggs" in _open("todo.shopping_list"), _r)

    # ---- the to-do list in Google, the shopping list still in Home Assistant
    _r = _L.lists_where(_BOTH, "Sam", {"list": "to-do", "where": "gmail"})
    check("lists: 'keep my to-do list in Gmail' sets the to-do list to Google Tasks and leaves the shopping list where it was",
          _r["set"] == {"to-do list": "Google Tasks"} and _L.where(_BOTH, "todo") == "google" and _L.where(_BOTH, "shopping") == "ha", _r)
    _r = _L.todo_show(_BOTH, "Sam", {})
    check("to-do (Google): the first Google list is the to-do list; what is ticked is not read out",
          _r["where"] == "Google Tasks" and _r["list"] == "My Tasks" and _r["items"] == [{"item": "Book the dentist"}], _r)
    _r = _L.todo_add(_BOTH, "Sam", {"item": "Renew the tags"})
    check("to-do (Google): 'add a task' goes to Google Tasks", _r["added"] == ["Renew the tags"] and _gt.lists["L1"]["tasks"][-1]["title"] == "Renew the tags", _r)
    _r = _L.todo_done(_BOTH, "Sam", {"item": "dentist"})
    check("to-do (Google): ticking off", _r["ticked_off"] == ["Book the dentist"] and _gt.lists["L1"]["tasks"][0]["status"] == "completed"
          and _gt.calls[-2][:2] == ("PATCH", "/lists/L1/tasks/g1"), (_r, _gt.calls[-2:]))
    _r = _L.todo_done(_BOTH, "Sam", {"item": "passport", "action": "reopen"})
    check("to-do (Google): putting a ticked item back", _r["reopened"] == ["Renew passport"] and _gt.lists["L1"]["tasks"][1]["status"] == "needsAction", _r)
    _r = _L.todo_done(_BOTH, "Sam", {"item": "renew the tags", "action": "remove"})
    check("to-do (Google): remove", _r["removed"] == ["Renew the tags"] and all(t["title"] != "Renew the tags" for t in _gt.lists["L1"]["tasks"]), _r)
    _r = _L.todo_add(_BOTH, "Sam", {"item": "Tortillas", "list": "shopping list"})
    check("lists: with the to-do list in Google, the shopping list is still Home Assistant's",
          _r["where"] == "Home Assistant" and "Tortillas" in _open("todo.shopping_list"), _r)
    _r = _L.todo_add(_BOTH, "Sam", {"item": "Vacuum the stairs", "list": "chores"})
    check("lists: a list with its own name is looked for where the to-do list lives first (Chores in Google)",
          _r["where"] == "Google Tasks" and _r["list"] == "Chores" and _gt.lists["L2"]["tasks"][-1]["title"] == "Vacuum the stairs", _r)
    del _gt.lists["L2"]
    _r = _L.todo_add(_BOTH, "Sam", {"item": "Take out the bins", "list": "the chore list"})
    check("... and then in the other connected places (Chores only in Home Assistant)",
          _r["where"] == "Home Assistant" and _r["list"] == "Chores" and _open("todo.chores") == ["Take out the bins"], _r)
    _n = len(_gt.lists)
    check("lists: a named list that is nowhere is never made by adding to it (a misheard name starts no list)",
          refused_tool(_L.todo_add, _BOTH, "Sam", {"item": "socks", "list": "packing list"}) and len(_gt.lists) == _n
          and "packing" not in _real_load(_L.OWN_FILE, {}))
    _L.set_where(_BOTH, "shopping", "google")
    _r = _L.todo_show(_BOTH, "Sam", {"list": "shopping"})
    check("shopping (Google): no shopping list in Google Tasks yet is said so, with the lists it has (reading makes nothing)",
          False, _r) if _r else None
except tools.ToolError as _e:
    check("shopping (Google): no shopping list in Google Tasks yet is said so, with the lists it has (reading makes nothing)",
          "shopping" in str(_e).lower() and "My Tasks" in str(_e) and len(_gt.lists) == _n, str(_e))
try:
    _r = _L.todo_add(_BOTH, "Sam", {"item": "Limes", "list": "shopping list"})
    check("shopping (Google): the first thing added makes a 'Shopping' list in Google Tasks",
          _r["where"] == "Google Tasks" and _r["list"] == "Shopping" and any(v["title"] == "Shopping" and v["tasks"][0]["title"] == "Limes" for v in _gt.lists.values()), _r)

    # ---- Jarvis's own lists
    _r = _L.lists_where(_BOTH, "Sam", {"where": "the normal Jarvis"})
    check("lists: 'keep my lists in Jarvis' with no list named sets both", _r["set"] == {"to-do list": "Jarvis", "shopping list": "Jarvis"}
          and _L.where(_BOTH, "todo") == _L.where(_BOTH, "shopping") == "jarvis", _r)
    _r = _L.todo_add(_BOTH, "Sam", {"item": "Call Dana back"})
    check("to-do (Jarvis): it is the list the page has always shown on the right",
          _r["where"] == "Jarvis" and [t["text"] for t in _cl.tasks_open()] == ["Call Dana back"], (_r, _cl.tasks_open()))
    _r = _L.todo_done(_BOTH, "Sam", {"item": "dana"})
    check("to-do (Jarvis): ticking it off takes it off the page's list too", _r["ticked_off"] == ["Call Dana back"] and _cl.tasks_open() == [], _r)
    _r = _L.todo_add(_BOTH, "Sam", {"item": "Oat milk; Bananas", "list": "grocery list"})
    _s = _L.todo_show(_BOTH, "Sam", {"list": "shopping"})
    check("shopping (Jarvis): Jarvis keeps a shopping list of his own ('grocery list' is the shopping list)",
          _r["where"] == "Jarvis" and _r["list"] == "Shopping" and _s["items"] == [{"item": "Oat milk"}, {"item": "Bananas"}], (_r, _s))
    _r = _L.todo_done(_BOTH, "Sam", {"item": "bananas", "list": "shopping", "action": "remove"})
    check("shopping (Jarvis): remove", _r["removed"] == ["Bananas"] and _r["left"] == 1, _r)
    _r = _L.lists_where(_BOTH, "Sam", {})
    check("lists: 'where are my lists kept?' says where, and where they could be",
          _r["now"] == {"to-do list": "Jarvis", "shopping list": "Jarvis"} and _r["can_use"] == ["Jarvis", "Home Assistant", "Google Tasks"], _r)
    _L.set_where(_BOTH, "todo", "ha")
    try:
        _L.todo_show(_G_ON, "Riley", {}); _err = ""
    except tools.ToolError as e:
        _err = str(e)
    check("lists: a chosen place that is no longer connected says so and how to change it; it is never quietly swapped for another",
          "set to Home Assistant" in _err and "keep my to-do list in Jarvis" in _err, _err)
    _names3 = {t["name"]: t for t in tools.TOOLS.values() if t["group"] == "lists"}
    check("lists: six tools in their own group; reading is a read, the rest are plain actions (no 'shall I?'), except throwing a list away",
          set(_names3) == {"todo_show", "todo_add", "todo_done", "lists_where", "todo_new", "todo_drop"} and _names3["todo_drop"]["risk"] == "delete" and _names3["todo_show"]["risk"] == "read"
          and all(_names3[n]["risk"] == "act" for n in ("todo_add", "todo_done", "lists_where", "todo_new")))
    for _q in ("what's on my to do list", "add milk to the shopping list", "what do we need from the store", "mark call the vet done on my tasks",
               "what chores are left", "keep my to-do list in Google"):
        check(f"lists: '{_q}' brings the list tools along", "lists" in tools.wanted_groups(_q), _q)
    check("lists: a child keeps the list tools with the house switched off (their own lists need no house)",
          tools.limited({"limits": {"deny_groups": ["home"]}}, tools.TOOLS["todo_add"]) is None
          and not _L.place_state(dict(_HA_ON, limits={"deny_groups": ["home"]}), "ha")[0])
    check("lists: the page is told whether the to-do list lives outside its own small list",
          _L.status(_BOTH)["kinds"]["todo"] == {"label": "to-do list", "where": "ha", "chosen": "ha"}
          and [p["ready"] for p in _L.status({})["places"]] == [True, False, False])
    check("to-do: a light is never taken for a list", all(s["entity_id"].startswith("todo.") for s in _ha.todo_lists({})))
    # no way into Home Assistant: the brain is told so (it used to be told nothing, and guessed)
    _off = {"home_assistant": {"url": "http://192.168.1.215", "token": ""}}
    _fam = {"family": {"name": "Smith"}, "owner": {"id": "riley", "name": "Riley", "role": "adult"}}
    _n = _ha._context(dict(_off, **_fam), "Riley", "turn off the kitchen lights")
    check("no Home Assistant, in a family: the brain is told it isn't switched on for this person, who can switch it on, and not to guess",
          "not switched on for Riley's Jarvis" in _n and "Settings page" in _n and "master" in _n and "never say it was done" in _n, _n)
    _n = _ha._context(dict(_off, family={"name": "Smith"}, owner={"id": "sam", "name": "Sam", "role": "adult", "first": True}), "Sam", "turn on the kitchen lights")
    check("no Home Assistant, the first person (or no family): it isn't connected; the Tools panel says how",
          "not connected to this Jarvis" in _n and "Tools panel" in _n and "Settings page" not in _n
          and "not connected to this Jarvis" in _ha._context(_off, "guest", "is the garage door open"), _n)
    _n = _ha._context(dict(_HA_ON, limits={"deny_groups": ["home"]}, owner={"id": "casey", "name": "Casey", "role": "child"}), "Casey", "turn on my lamp")
    check("a child with the house switched off: a grown-up can allow it on the Settings page", "Lights and switches in the house" in _n and "Casey" in _n, _n)
    check("Home Assistant connected: nothing is added to the prompt", _ha._context(dict(_HA_ON, **_fam), "Riley", "turn off the kitchen lights") == "")
    check("a to-do question is not a house question: the list tools answer it, wherever the list lives",
          _ha._context(dict(_off, **_fam), "Riley", "what's on my to do list") == "")
    check("a question that has nothing to do with the house: nothing is added, connected or not",
          _ha._context(dict(_off, **_fam), "Riley", "what is the capital of France?") == "" and _ha._context(_off, "guest", "good morning") == "")
    check("the note rides the context hooks (after the cached prompt, with the question)", _ha._context in tools.HOOKS["context"])
finally:
    _ha._api, _ha.states, _gl.api = _real_api2, _real_states2, _real_gapi
    for _f in (_gl.TOKEN_FILE, _L.WHERE_FILE, _L.OWN_FILE):
        try:
            os.unlink(os.path.join(tools.DATA, _f))
        except OSError:
            pass

# ---- Home Assistant: "entryway lights" turned off the bedroom light, the only light with "light" in its name (2026-11-19)
_house = [("light.bedroom_light", "Bedroom Light"), ("light.entry_way", "Entry Way"), ("light.entry_way_1", "Entry Way 1"),
          ("light.entry_way_2", "Entry Way 2"), ("light.kitchen_table", "Kitchen Table"), ("light.table_1", "Table 1"),
          ("light.basement", "Basement"), ("light.all_basement", "All Basement"), ("light.frontporch", "Frontporch")]
_ha.states = lambda cfg, fresh=False: [{"entity_id": e, "attributes": {"friendly_name": n}, "state": "on"} for e, n in _house]
try:
    for _q, _want in (("entryway lights", "light.entry_way"), ("entry way lights", "light.entry_way"), ("the entryway", "light.entry_way"),
                      ("Entryway light", "light.entry_way"), ("kitchen table lights", "light.kitchen_table"),
                      ("bedroom light", "light.bedroom_light"), ("bedroom lights", "light.bedroom_light"),
                      ("front porch lights", "light.frontporch"), ("basement lights", "light.all_basement")):
        _got = _ha.resolve({}, _q)[0]["entity_id"]
        check(f"HA: '{_q}' -> {_got}", _got == _want, _got)
    check("HA: 'entryway lights' does not offer the bedroom light at all",
          "light.bedroom_light" not in [x["entity_id"] for x in _ha.find({}, "entryway lights")])
    try:
        _ha.resolve({}, "sunroom lights"); _miss = False
    except tools.ToolError:
        _miss = True
    check("HA: lights in a room the house does not have are refused, not guessed", _miss)
finally:
    _ha.states = _real_states

# ---- speech: units and citation marks are said, not spelled (2026-10-30: "71°F" was read as "71 F", "mph" as letters)
import speech_text as _st  # noqa: E402
_w = _st.for_ear("a high of 71°F and a low of 59°F [W1]. Rain is a 55% chance, about 0.08 in expected, on a SE wind of 7 mph [W1].")
check("speech: °F, %, in, mph, SE and [W1] are spoken in words",
      "71 degrees Fahrenheit" in _w and "55 percent" in _w and "0.08 inches expected" in _w and "southeast wind" in _w
      and "7 miles per hour" in _w and "[W" not in _w, _w)
check("speech: the word 'in' is left alone ('We met in 2024 in Ohio.')", _st.for_ear("We met in 2024 in Ohio.") == "We met in 2024 in Ohio.")
check("speech: Celsius and bare degrees", _st.for_ear("22°C, then 16°") == "22 degrees Celsius, then 16 degrees", _st.for_ear("22°C, then 16°"))
import web as _web  # noqa: E402
_e = _web.Extract(); _e.feed("<title>Weather Tomorrow for Springfield, IL | AccuWeather</title><svg><title>Chevron right</title></svg><p>x</p>"); _e.close()
check("web: an SVG icon's <title> never joins the page title", _e.result()[0] == "Weather Tomorrow for Springfield, IL | AccuWeather", _e.result()[0])
check("web: source titles lose icon-label junk", _web.tidy_title("Weather Tomorrow | AccuWeatherChevron rightChevron down") == "Weather Tomorrow | AccuWeather")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(RESULTS)} passed, {len(RESULTS) - sum(RESULTS)} failed")
sys.exit(0 if all(RESULTS) else 1)
