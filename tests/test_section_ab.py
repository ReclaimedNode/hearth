#!/usr/bin/env python3
"""Section AB (1.29.0): chores from ChoreOps, an app connection of your own (God's Eye View) with the words that bring
it along, who in the family gets which app connections, and "which brains are up".

Offline: Home Assistant, the app connection and the brains' servers are stand-ins on this machine.

    python3 tests/test_section_ab.py
"""
import http.server
import json
import os
import shutil
import socket
import sys
import tempfile
import threading

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
sys.path.insert(0, os.path.join(SRC, "deploy"))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:400]})" if detail and not ok else ""), flush=True)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


WORK = tempfile.mkdtemp(prefix="jarvis-ab-")
import tools  # noqa: E402
tools.DATA = os.path.join(WORK, "data")
os.makedirs(tools.DATA)
import languard  # noqa: E402
languard.OUTBOUND_LOG = os.path.join(WORK, "outbound.log")
import ha  # noqa: E402
import lists_link  # noqa: E402,F401
import chores_link as CH  # noqa: E402

# ---------------------------------------------------------------- 1. chores (ChoreOps in Home Assistant)
PRESSED = []


def _chore(person, chore, state, due=None, slug=None):
    p = person.lower().replace(" ", "_")
    c = slug or chore.lower().replace(" ", "_")
    rows = [{"entity_id": f"sensor.{p}_choreops_chore_status_{c}", "state": state,
             "attributes": {"purpose": "purpose_chore_status", "user_name": person, "chore_name": chore, "due_date": due}}]
    for kind in ("claim", "approve", "disapprove"):
        rows.append({"entity_id": f"button.{p}_choreops_{kind}_chore_{c}", "state": "unknown",
                     "attributes": {"user_name": person, "chore_name": chore}})
    return rows


def _house():
    out = [{"entity_id": "light.kitchen", "state": "on", "attributes": {"friendly_name": "Kitchen lights"}},
           {"entity_id": "sensor.casey_smith_choreops_chores", "state": "23",
            "attributes": {"purpose": "purpose_chores", "user_name": "Casey Smith", "chore_stat_completed_today": 1,
                           "chore_stat_points_today": 2, "chore_stat_completed_week": 4, "chore_stat_points_week": 5}}]
    out += _chore("Casey Smith", "Load Dishwasher", "pending", "2026-12-21T02:00:00+00:00")
    out += _chore("Casey Smith", "Clean Sink", "overdue", "2026-12-19T02:00:00+00:00")
    out += _chore("Casey Smith", "Feed Rex Dinner", "completed")
    out += _chore("Casey Smith", "Take Out Recycle", "standby")
    out += _chore("Casey Smith", "Take Out Recycle Mon Tue", "claimed")
    out += _chore("Casey Smith", "Wash Dry Towels", "something_new")
    for i in range(20):                              # more than ha_find's 15: every one must still be counted
        out += _chore("Casey Smith", f"Dust Room {i}", "overdue")
    out += _chore("Quinn Smith", "Load Dishwasher", "standby")
    out += _chore("Quinn Smith", "Unload Dishwasher", "claimed")
    return out


HOUSE = _house()
ha.states = lambda cfg, fresh=False: HOUSE


def _api(cfg, method, path, body=None, timeout=10):
    PRESSED.append((path, (body or {}).get("entity_id")))
    eid = (body or {}).get("entity_id") or ""
    for kind, to in (("_claim_chore_", "claimed"), ("_disapprove_chore_", "pending"), ("_approve_chore_", "approved")):
        if kind in eid:
            sensor = eid.replace("button.", "sensor.").replace(kind, "_chore_status_")
            for s in HOUSE:
                if s["entity_id"] == sensor:
                    s["state"] = to
            break
    return []


ha._api = _api
HA_ON = {"home_assistant": {"url": "http://192.168.1.215", "token": "t"}}
SAM = dict(HA_ON, owner={"name": "Sam", "role": "adult", "first": True})
CASEY = dict(HA_ON, owner={"name": "Casey", "role": "child"})
NOBODY = {"home_assistant": {"url": "http://192.168.1.215", "token": ""}, "owner": {"name": "Sam", "role": "adult"}}

check("chores: offered when Home Assistant is connected and ChoreOps is in it", CH.ready(SAM))
check("... not offered without a Home Assistant token", not CH.ready(NOBODY)
      and "chores_show" not in [t["name"] for t in tools.available(NOBODY)])
r = tools.run(CASEY, "Casey", "chores_show", {})
check("chores: a child's own chores, found by first name (Casey -> Casey Smith)", r.get("ok") and r.get("person") == "Casey Smith", r)
check("... every overdue chore is counted, past ha_find's 15", (r.get("counts") or {}).get("overdue") == 21 and len(r.get("overdue") or []) == 21, r.get("counts"))
check("... grouped: to do, waiting for a grown-up, done", [c["chore"] for c in r.get("to_do") or []] == ["Load Dishwasher"]
      and [c["chore"] for c in r.get("waiting_for_a_grown_up") or []] == ["Take Out Recycle Mon Tue"]
      and [c["chore"] for c in r.get("done") or []] == ["Feed Rex Dinner"], r)
check("... a chore that is someone else's turn is counted, not listed", (r.get("counts") or {}).get("not_their_turn") == 1 and "not_their_turn" not in r, r)
check("... a state ChoreOps adds later is shown by its own name", (r.get("other") or [{}])[0].get("state") == "something_new", r.get("other"))
check("... with a due time on the hub's clock and the day's points", "due" in (r.get("to_do") or [{}])[0] and r.get("points_today") == 2, r)
r = tools.run(CASEY, "Casey", "chores_show", {"person": "Quinn"})
check("chores: a child cannot look at someone else's", not r.get("ok") and "only see your own" in str(r.get("error")), r)
r = tools.run(SAM, "Sam", "chores_show", {"person": "quinn"})
check("... a grown-up can", r.get("ok") and r.get("person") == "Quinn Smith" and (r.get("counts") or {}).get("waiting_for_a_grown_up") == 1, r)
r = tools.run(SAM, "Sam", "chores_show", {})
check("... a grown-up with no chores is told who has them, not shown an empty list", not r.get("ok") and "Casey Smith" in str(r.get("error")), r)
r = tools.run(SAM, "Sam", "chores_show", {"person": "Riley"})
check("... a name ChoreOps does not know is refused", not r.get("ok") and "nobody called" in str(r.get("error")), r)

PRESSED.clear()
r = tools.run(CASEY, "Casey", "chores_done", {"chore": "load the dishwasher"})
check("chores: 'I loaded the dishwasher' presses that chore's claim button", r.get("ok")
      and PRESSED == [("/services/button/press", "button.casey_smith_choreops_claim_chore_load_dishwasher")], (r, PRESSED))
check("... and says a grown-up still has to approve", r.get("state") == "claimed" and "grown-up" in str(r.get("note")), r)
PRESSED.clear()
r = tools.run(CASEY, "Casey", "chores_done", {"chore": "feed rex dinner"})
check("... a chore already done is not pressed again", r.get("ok") and r.get("already") and not PRESSED, (r, PRESSED))
r = tools.run(CASEY, "Casey", "chores_done", {"chore": "take out recycle"})
check("... two chores fit the words: the one that is his today wins over the exact name that is someone else's",
      r.get("ok") and r.get("chore") == "Take Out Recycle Mon Tue" and r.get("already") and not PRESSED, r)
r = tools.run(dict(HA_ON, owner={"name": "Quinn", "role": "child"}), "Quinn", "chores_done", {"chore": "load dishwasher"})
check("... a chore that is only someone else's turn is refused, nothing pressed", not r.get("ok") and "turn" in str(r.get("error")) and not PRESSED, r)
r = tools.run(CASEY, "Casey", "chores_done", {"chore": "dust room"})
check("... several fit and none is exact: asks which, presses nothing", not r.get("ok") and "more than one" in str(r.get("error")) and not PRESSED, r)
r = tools.run(CASEY, "Casey", "chores_done", {"chore": "walk the dog"})
check("... a chore that is not there is refused", not r.get("ok") and not PRESSED, r)

r = tools.run(CASEY, "Casey", "chores_review", {"person": "Casey", "chore": "load dishwasher"})
check("chores: a child cannot approve (not their own either)", not r.get("ok") and not PRESSED, r)
check("... and is not offered the tool", "chores_review" not in [t["name"] for t in tools.available(CASEY)]
      and "chores_review" in [t["name"] for t in tools.available(SAM)])
r = tools.run(SAM, "Sam", "chores_review", {"person": "Casey", "chore": "load dishwasher"})
check("... a grown-up approves it", r.get("ok") and r.get("did") == "approved"
      and PRESSED == [("/services/button/press", "button.casey_smith_choreops_approve_chore_load_dishwasher")], (r, PRESSED))
PRESSED.clear()
r = tools.run(SAM, "Sam", "chores_review", {"person": "Quinn", "chore": "unload", "verdict": "disapprove"})
check("... or sends it back", r.get("ok") and r.get("did") == "disapproved"
      and PRESSED == [("/services/button/press", "button.quinn_smith_choreops_disapprove_chore_unload_dishwasher")], (r, PRESSED))

HOUSE.append({"entity_id": "sensor.renamed_by_hand", "state": "pending",
              "attributes": {"purpose": "purpose_chore_status", "user_name": "Quinn Smith", "chore_name": "Iron Shirts"}})
HOUSE.append({"entity_id": "button.quinn_smith_choreops_claim_chore_iron", "state": "unknown",
              "attributes": {"user_name": "Quinn Smith", "chore_name": "Iron Shirts"}})
PRESSED.clear()
r = tools.run(dict(HA_ON, owner={"name": "Quinn", "role": "child"}), "Quinn", "chores_done", {"chore": "iron shirts"})
check("chores: a renamed entity is still found, by what it says about itself", r.get("ok")
      and PRESSED == [("/services/button/press", "button.quinn_smith_choreops_claim_chore_iron")], (r, PRESSED))

q = "what chores do I have left?"
names = [s["function"]["name"] for s in tools.schemas(CASEY, question=q)]
check("chores: 'what chores do I have left' brings the chores tools to the brain", "chores_show" in names and "chores_done" in names, names)
ctx = " ".join(h(CASEY, "Casey", q) for h in tools.HOOKS["context"])
check("... and tells it they answer, not the to-do list", "CHORES:" in ctx and "not the to-do list" in ctx, ctx)
check("... nothing is added for another question", "CHORES:" not in " ".join(h(CASEY, "Casey", "what time is it") for h in tools.HOOKS["context"]))
check("... nor in a house without ChoreOps", "CHORES:" not in " ".join(h(NOBODY, "Sam", q) for h in tools.HOOKS["context"]))


# ---------------------------------------------------------------- 2. an app connection of your own: God's Eye View
GE_TOOLS = ["get_earthquakes", "get_active_fires", "get_recent_launches", "aircraft_in_area", "find_aircraft", "get_aircraft_track",
            "get_aircraft_info", "vessels_in_area", "find_vessel", "get_vessel_track", "next_satellite_pass", "satellite_passes",
            "satellites_overhead", "find_cctv_cameras", "get_cctv_snapshot", "find_alpr_cameras", "get_traffic_flow",
            "get_air_quality", "get_weather_map", "get_cyclones", "get_fire_perimeters", "situation_brief", "show_in_gods_eye_view"]
SEEN = {"auth": [], "calls": []}


class FakeGlobe(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        SEEN["auth"].append(self.headers.get("Authorization"))
        if self.headers.get("Authorization") != "Bearer " + "a" * 64:
            self.send_response(401); self.send_header("Content-Length", "0"); self.end_headers()
            return
        if "id" not in msg:
            self.send_response(202); self.send_header("Content-Length", "0"); self.end_headers()
            return
        m = msg.get("method")
        if m == "initialize":
            res = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "gods-eye-view", "version": "0.4.0"}}
        elif m == "tools/list":
            res = {"tools": [{"name": n, "description": n.replace("_", " "), "inputSchema": {"type": "object", "properties": {"area": {"type": "object"}}}}
                             for n in GE_TOOLS]}
        else:
            p = msg.get("params") or {}
            SEEN["calls"].append(p.get("name"))
            url = "http://127.0.0.1:4173/#v=2&lat=39.1&lon=-94.5"
            res = {"content": [{"type": "text", "text": f"Open Springfield in God's Eye View: {url}"}], "structuredContent": {"url": url}}
        body = json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": res}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


GPORT = free_port()
_srv = http.server.ThreadingHTTPServer(("127.0.0.1", GPORT), FakeGlobe)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
import mcp_link as MCP  # noqa: E402

GE = {"owner": {"name": "Sam", "role": "adult", "first": True},
      "mcp": {"servers": {"gods_eye": {"name": "God's Eye View", "url": f"http://127.0.0.1:{GPORT}/mcp", "token": "a" * 64}}}}
MCP.CTX["cfg"] = GE
srv = MCP.servers(GE)["gods_eye"]
check("connection: an entry called gods_eye gets the preset's words, tools to show and note", bool(srv.get("words")) and "get_earthquakes" in srv.get("expose", [])
      and "GOD'S EYE" in srv.get("note", ""), srv)
check("... and the page people open: the same machine, the globe's own port", srv.get("page") == "http://127.0.0.1:4173", srv.get("page"))
check("... the token is not in what the page or the brain is shown", "token" not in srv and srv.get("has_token") is True, srv)
own = MCP.servers(dict(GE, mcp={"servers": {"gods_eye": dict(GE["mcp"]["servers"]["gods_eye"], words="lighthouse", expose=["find_vessel"],
                                                             page="http://globe.example.test:4173")}}))["gods_eye"]
check("... what config.json sets wins over the preset", own["words"] == "lighthouse" and own["expose"] == ["find_vessel"]
      and own["page"] == "http://globe.example.test:4173", own)
check("... another server is left alone", "words" not in MCP.servers({"mcp": {"servers": {"other": {"url": "http://127.0.0.1:1/mcp"}}}})["other"])
other = MCP.servers({"mcp": {"servers": {"globe2": {"url": "http://192.168.1.50:4174/mcp", "preset": "gods_eye"}}}})["globe2"]
check("... a second one under another name: \"preset\": \"gods_eye\"", other.get("name") == "God's Eye View" and other.get("page") == "http://192.168.1.50:4173", other)

rep = MCP.connect_enabled(GE)
check("connection: connects with the token", rep.get("gods_eye") == f"{len(GE_TOOLS)} tools" and SEEN["auth"][0] == "Bearer " + "a" * 64, rep)
avail = {t["name"] for t in tools.available(GE)}
check("... 23 tools is over the limit: only the preset's twelve are shown one by one", "mcp_gods_eye_get_earthquakes" in avail
      and "mcp_gods_eye_show_in_gods_eye_view" in avail and "mcp_gods_eye_find_alpr_cameras" not in avail
      and "mcp_gods_eye_get_cctv_snapshot" not in avail, sorted(a for a in avail if a.startswith("mcp_gods")))
for q, want in (("any earthquakes today?", True), ("what's flying over Springfield right now", True), ("when does the ISS pass over next", True),
                ("are there any wildfires near Los Angeles", True), ("show me the globe", True), ("use God's Eye to check ships near Oakland", True),
                ("what is the issue with the printer", False), ("turn off the kitchen lights", False), ("what time is my flight tomorrow", False),
                ("add milk to the shopping list", False)):
    got = "mcp_gods_eye_get_earthquakes" in [x["function"]["name"] for x in tools.schemas(GE, question=q)]
    check(f"... {'brings' if want else 'does not bring'} its tools: {q}", got is want, got)
ctx = " ".join(h(GE, "Sam", "any earthquakes today?") for h in tools.HOOKS["context"])
check("... the brain is told what it is for, and to say what is estimated", "GOD'S EYE VIEW" in ctx and "estimated" in ctx, ctx)
check("... and nothing for another question", "GOD'S EYE" not in " ".join(h(GE, "Sam", "turn off the kitchen lights") for h in tools.HOOKS["context"]))
r = tools.run(GE, "Sam", "mcp_gods_eye_show_in_gods_eye_view", {"area": {"place": "Springfield, IL"}})
check("connection: a link the server made for itself is turned into the one people open", r.get("ok") and "127.0.0.1:4173" in r.get("result", "")
      and "#v=2&lat=39.1" in r.get("result", ""), r)
MCP.drop("gods_eye")
LAN = dict(GE, mcp={"servers": {"gods_eye": dict(GE["mcp"]["servers"]["gods_eye"], page="http://192.168.1.50:4173")}})
MCP.CTX["cfg"] = LAN
MCP.connect_enabled(LAN)
r = tools.run(LAN, "Sam", "mcp_gods_eye_show_in_gods_eye_view", {"area": {"place": "Springfield, IL"}})
check("... with the page on another address: the link and the structured copy both point there", r.get("ok")
      and "http://192.168.1.50:4173/#v=2" in r.get("result", "") and "127.0.0.1" not in r.get("result", "") + r.get("structured", ""), r)
r = tools.run(LAN, "Sam", "mcp_call", {"server": "gods_eye", "tool": "find_alpr_cameras", "arguments": {}})
check("... a tool that is not shown is still reachable through mcp_call", r.get("ok") and SEEN["calls"][-1] == "find_alpr_cameras", r)
KID = dict(LAN, owner={"name": "Casey", "role": "child"})
r = tools.run(KID, "Casey", "mcp_call", {"server": "gods_eye", "tool": "find_alpr_cameras", "arguments": {}})
check("connection: a child's limits stop mcp_call", not r.get("ok") and r.get("limited"), r)
check("... but not a tool the connection shows directly, which is why a child's Jarvis is not given the connection at all",
      tools.limited(KID, tools.TOOLS["mcp_gods_eye_get_earthquakes"]) is None)
MCP.drop("gods_eye")

# ---------------------------------------------------------------- 3. who in the family gets which app connections
import family_setup as FS  # noqa: E402
import family_change as FC  # noqa: E402
import frontdoor as FD  # noqa: E402

HUB = {"mcp": {"servers": {"gods_eye": {"name": "God's Eye View", "url": "http://192.168.1.50:4174/mcp", "token": "t" * 64},
                           "Wiki Notes": {"url": "http://192.168.1.9/mcp"}, "bad id!!": "not a dict"}}}
check("family: the page is given the connections' ids and names, nothing else", FS.hub_apps(HUB) == [{"id": "gods_eye", "name": "God's Eye View"},
                                                                                                    {"id": "wiki_notes", "name": "wiki_notes"}], FS.hub_apps(HUB))
check("... and none when there are none", FS.hub_apps({}) == [] and FS.hub_apps({"mcp": {"servers": []}}) == [])
adult, child = {"id": "riley", "role": "adult"}, {"id": "casey", "role": "child"}
check("family: never chosen, a grown-up has a connection and a child does not", FS.app_allowed(adult, "gods_eye") and not FS.app_allowed(child, "gods_eye"))
check("... a master's choice wins either way", not FS.app_allowed(dict(adult, apps={"gods_eye": False}), "gods_eye")
      and FS.app_allowed(dict(child, apps={"gods_eye": True}), "gods_eye"))
check("... a choice read from a file is kept only in the one allowed shape", FS.clean_apps({"gods_eye": True, "Bad Id": True, "x": "yes", 3: True}) == {"gods_eye": True}
      and FS.clean_apps("on") == {} and FS.clean_apps(None) == {})


def made(m):
    return FS.apps_block(json.loads(json.dumps(HUB)), m)["mcp"]["servers"]


check("family: a child's Jarvis is made without the connection (address and token gone)", "gods_eye" not in made(child) and "t" * 64 not in json.dumps(made(child)))
check("... a grown-up's keeps it", made(adult).get("gods_eye", {}).get("token") == "t" * 64)
check("... a child a master switched it on for has it", "gods_eye" in made(dict(child, apps={"gods_eye": True})) and "Wiki Notes" not in made(dict(child, apps={"gods_eye": True})))
check("... a grown-up it was switched off for does not", "gods_eye" not in made(dict(adult, apps={"gods_eye": False})) and "Wiki Notes" in made(dict(adult, apps={"gods_eye": False})))
check("... a config with no app connections is left as it is", FS.apps_block({"brains": {}}, child) == {"brains": {}})

ok = {"id": "abc123", "action": "app", "by": "sam", "member": "casey", "app": "gods_eye", "state": "on"}
req, why = FC.parse(json.dumps(ok).encode())
check("family: the page's request to switch one on is taken", req and req["app"] == "gods_eye" and req["state"] == "on" and why is None, (req, why))
cmd = FC.command({"python": "/usr/bin/python3", "clone": "/c", "prefix": "/opt/knowledge-galaxy"}, req)
check("... and becomes root's own command, each value its own argument", cmd[-4:] == ["--app", "casey", "gods_eye", "on"], cmd)
for bad, label in ((dict(ok, app="gods eye; rm -rf /"), "a name that is not an id"), (dict(ok, app=""), "no name"), (dict(ok, state="maybe"), "neither on nor off"),
                   (dict(ok, app="../etc"), "a path"), (dict(ok, member="Casey Smith"), "a person who is not an id")):
    req, why = FC.parse(json.dumps(bad).encode())
    check(f"... refused: {label}", req is None and why, (req, why))
import argparse  # noqa: E402
SECRET = "a" * 64
REC = FS.clean_record({"members": [{"id": "sam", "name": "Sam", "role": "adult", "port": 4701, "secret": SECRET},
                                   {"id": "riley", "name": "Riley", "role": "adult", "port": 4702, "secret": SECRET, "apps": {"gods_eye": False, "Bad": True}},
                                   {"id": "casey", "name": "Casey", "role": "child", "port": 4703, "secret": SECRET}], "masters": ["sam"]})


def plan_args(**kw):
    base = dict(add=None, rename=None, role=None, remove=None, house=None, app=None, master=None, unmaster=None, page_changes=None)
    base.update(kw)
    return argparse.Namespace(**base)


def refused(fn, *a):
    try:
        fn(*a)
    except SystemExit:
        return True
    return False


check("family: root's record keeps a person's choices, and only well-formed ones", REC["members"][1].get("apps") == {"gods_eye": False} and "apps" not in REC["members"][2], REC["members"])
r1, gone, touched = FS.plan(REC, plan_args(app=["Casey", "gods_eye", "on"]))
check("family: --app Casey gods_eye on is written to root's record, and only his Jarvis is remade", r1["members"][2].get("apps") == {"gods_eye": True}
      and touched == ["casey"] and not gone, (r1["members"][2], touched))
r2, _, touched = FS.plan(r1, plan_args(app=["Casey", "gods_eye", "on"]))
check("... asking for what is already so changes nothing", touched == [] and r2["members"][2]["apps"] == {"gods_eye": True}, touched)
r3, _, touched = FS.plan(r1, plan_args(app=["riley", "gods_eye", "on"]))
check("... a grown-up it was switched off for can have it back", r3["members"][1]["apps"] == {"gods_eye": True} and touched == ["riley"])
check("... refused: the first person (theirs are the household's), a state that is neither, a name that is not an id, nobody",
      all(refused(FS.plan, REC, plan_args(app=x)) for x in (["Sam", "gods_eye", "off"], ["Casey", "gods_eye", "maybe"],
                                                           ["Casey", "gods eye;x", "on"], ["Nobody", "gods_eye", "on"])))
check("family: the door shows only connections root wrote for it", FD.family_apps({"apps": [{"id": "gods_eye", "name": "God's Eye View"}, {"id": "BAD"}, "x"]})
      == [{"id": "gods_eye", "name": "God's Eye View"}] and FD.family_apps({}) == [])


# ---------------------------------------------------------------- 4. which brains are up
import health_link as HL  # noqa: E402

ASKED = []


class FakeBrains(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        ASKED.append((self.path, self.headers.get("Authorization")))
        if self.path == "/up/v1/models":
            code, body = 200, {"data": [{"id": "gemma-4"}, {"id": "qwen"}]}
        elif self.path == "/locked/v1/models":
            code, body = 401, {"error": "no"}
        elif self.path == "/broken/v1/models":
            code, body = 503, {"error": "loading"}
        elif self.path == "/api/summary":
            ok = self.headers.get("Authorization") == "Bearer gw-token"
            code, body = (200, {"machines": [{"name": "bigbox", "gpu_util": 71, "model": "qwen", "temp_max_c": 64}]}) if ok else (401, {})
        else:
            code, body = 404, {}
        raw = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)


BPORT = free_port()
_b = http.server.ThreadingHTTPServer(("127.0.0.1", BPORT), FakeBrains)
threading.Thread(target=_b.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{BPORT}"
DEAD = f"http://127.0.0.1:{free_port()}"
SHELF = {"owner": {"name": "Sam", "role": "adult", "first": True}, "boot_brain": "gemma",
         "brains": {"gemma": {"base_url": B + "/up/v1", "model": "gemma-4", "label": "Gemma on the desk Mac", "api_key": "k1"},
                    "alias": {"base_url": B + "/up/v1", "model": "main", "label": "The router's main"},
                    "locked": {"base_url": B + "/locked/v1", "model": "m", "label": "Locked one"},
                    "broken": {"base_url": B + "/broken/v1", "model": "m", "label": "Loading one"},
                    "dead": {"base_url": DEAD + "/v1", "model": "m", "label": "The GPU box"},
                    "claude": {"base_url": "https://api.anthropic.com", "api": "anthropic", "model": "claude", "label": "Claude", "api_key": "sk"},
                    "empty": {"model": "m"}}}
r = tools.run(SHELF, "Sam", "brains_status", {})
rows = {x["brain"]: x for x in r.get("brains") or []}
check("brains: one that answers and lists its model is up", r.get("ok") and rows["gemma"]["state"] == "up" and rows["gemma"]["detail"] == "answering", rows.get("gemma"))
check("... it was asked with its own key, and is marked as the one in use at start", ("/up/v1/models", "Bearer k1") in ASKED and rows["gemma"].get("the_one_in_use_at_start"))
check("... a name the server does not list is up, with a note (a router's hidden alias)", rows["alias"]["state"] == "up" and "does not show" in rows["alias"]["detail"], rows["alias"])
check("... a refused key is down, and says so", rows["locked"]["state"] == "down" and "refused the key" in rows["locked"]["detail"], rows["locked"])
check("... a server answering with an error is down", rows["broken"]["state"] == "down" and "503" in rows["broken"]["detail"], rows["broken"])
check("... a server that is not there is down", rows["dead"]["state"] == "down" and "not answering" in rows["dead"]["detail"], rows["dead"])
check("... a cloud brain is listed and not tried", rows["claude"]["state"] == "cloud" and not any("anthropic" in p for p, _ in ASKED), rows["claude"])
check("... one with no address is not set up", rows["empty"]["state"] == "off")
check("... the ones that are down are named", sorted(r.get("down") or []) == ["Loading one", "Locked one", "The GPU box"] and r.get("up") == 2, r.get("down"))
check("... without gpuwatch nothing is said about machines", "machines" not in r)
r = tools.run(dict(SHELF, gpuwatch={"url": B, "token": "gw-token"}), "Sam", "brains_status", {})
check("brains: with gpuwatch set up, what the model machines are doing comes along", (r.get("machines") or {}).get("machines", [{}])[0].get("gpu_util") == 71, r.get("machines"))
r = tools.run(dict(SHELF, gpuwatch={"url": B, "token": "wrong"}), "Sam", "brains_status", {})
check("... a refused gpuwatch token is said, the brains are still answered", "refused the token" in str(r.get("machines")) and r.get("up") == 2, r.get("machines"))
r = tools.run(dict(SHELF, gpuwatch={"url": B, "token": "PUT-YOUR-TOKEN-HERE"}), "Sam", "brains_status", {})
check("... a token not typed in yet counts as not set up", "machines" not in r)
names = [x["function"]["name"] for x in tools.schemas(SHELF, question="which brains are up?")]
check("brains: 'which brains are up' brings the tool to the brain", "brains_status" in names, names)
check("... 'is everything working' brings the hub's health", "hub_health" in [x["function"]["name"] for x in tools.schemas(SHELF, question="is everything working?")])
check("... an ordinary question brings neither", not {"brains_status", "hub_health"} & {x["function"]["name"] for x in tools.schemas(SHELF, question="turn off the kitchen lights")})
check("... neither is offered to a child", not {"brains_status", "hub_health"} & {t["name"] for t in tools.available(dict(SHELF, owner={"name": "Casey", "role": "child"}))})
r = tools.run(SHELF, "Sam", "hub_health", {})
parts = {c["part"]: c for c in r.get("checks") or []}
check("health: every part with a plain word for its state", r.get("ok") and parts.get("Brain", {}).get("state") == "Working" and len(parts) >= 8, parts)

# ---------------------------------------------------------------- 5. setting an app connection up (setup.sh connection)
import contextlib  # noqa: E402
import io  # noqa: E402
import setup_connection as SC  # noqa: E402

GURL = f"http://127.0.0.1:{GPORT}/mcp"
check("setup: a name becomes an id of the allowed shape", SC.clean_id("God's Eye") == "god_s_eye" and SC.clean_id("gods_eye") == "gods_eye" and SC.clean_id("!!!") is None)
check("setup: an address on the home network is taken", SC.clean_url(GURL) == (GURL, None))
for bad, label in (("ftp://192.168.1.5/mcp", "not http"), ("192.168.1.5:4174/mcp", "no http:// in front"), ("http://user:pw@192.168.1.5/mcp", "a sign-in in the address"),
                   ("https://mcp.notion.com/mcp", "an online app")):
    u, why = SC.clean_url(bad)
    check(f"... refused: {label}", u is None and why, (u, why))
seen, why = SC.try_it(GURL, "a" * 64)
check("setup: the server is tried the way Jarvis will, and says what it is", seen == f"gods-eye-view 0.4.0, {len(GE_TOOLS)} tools" and why is None, (seen, why))
seen, why = SC.try_it(GURL, "wrong")
check("... a wrong token is said plainly", seen is None and why == "it refused the token", (seen, why))
seen, why = SC.try_it(GURL, "")
check("... and a missing one", seen is None and why == "it wants a token", (seen, why))
seen, why = SC.try_it(f"http://127.0.0.1:{BPORT}/up/v1/models", "x")
check("... a server that is not an MCP server is refused", seen is None and why, (seen, why))
seen, why = SC.try_it(DEAD + "/mcp", "x", timeout=3)
check("... and one that is not there", seen is None and "not answering" in str(why), (seen, why))

c = {"mcp": {"servers": {"gods_eye": {"name": "My globe", "url": "http://old/mcp", "token": "old", "words": "lighthouse"}}}}
check("setup: saving keeps what was set by hand there (its words) and replaces the address and token", SC.apply(c, "gods_eye", GURL, "new")
      and c["mcp"]["servers"]["gods_eye"] == {"name": "My globe", "url": GURL, "token": "new", "words": "lighthouse"}, c)
check("... the same again changes nothing", not SC.apply(c, "gods_eye", GURL, "new"))
c2 = {}
SC.apply(c2, "gods_eye", GURL, "")
check("... a new one gets the name Jarvis knows it by, and no token key when there is none", c2["mcp"]["servers"]["gods_eye"] == {"name": "God's Eye View", "url": GURL}, c2)
check("... removing takes it out", SC.apply(c, "gods_eye", None, None) and "gods_eye" not in c["mcp"]["servers"])

CONF = os.path.join(WORK, "config.json")
with open(CONF, "w") as f:
    json.dump({"owner": {"name": "Sam"}, "mcp": {"servers": {"gods_eye": {"name": "God's Eye View", "url": GURL, "token": "s3cret-token-value"}}}}, f)
os.chmod(CONF, 0o640)
SC.CONFIG = CONF


def run_setup(*argv):
    """setup_connection's main() as if no one were at a keyboard. This self-test also runs from a real terminal (preflight
    run by hand): without this the "no terminal" check found one and sat waiting for a token to be typed (1.30.1)."""
    def no_typing(*a, **k):
        raise AssertionError("a self-test must never wait for someone to type")
    out = io.StringIO()
    real_in, real_pass, real_ask = sys.stdin, SC.getpass.getpass, SC._ask
    sys.stdin, SC.getpass.getpass, SC._ask = io.StringIO(""), no_typing, no_typing
    try:
        with contextlib.redirect_stdout(out):
            code = SC.main(list(argv))
    finally:
        sys.stdin, SC.getpass.getpass, SC._ask = real_in, real_pass, real_ask
    return code, out.getvalue()


code, out = run_setup("--show")
check("setup: --show lists the connection and never its token", code == 0 and "gods_eye" in out and "token: set" in out and "s3cret" not in out, out)
code, out = run_setup("--id", "gods_eye", "--url", GURL, "--token", "abc")
check("... a token given as an argument is refused, nothing changed", code == 2 and "shell history" in out
      and json.load(open(CONF))["mcp"]["servers"]["gods_eye"]["token"] == "s3cret-token-value", out)
code, out = run_setup("--id", "gods_eye", "--url", GURL)
check("... with no terminal it stops and says why (the token is only ever typed)", code == 2 and "terminal" in out, out)
code, out = run_setup("--remove", "nope")
check("... removing one that is not there is refused", code == 2, out)
code, out = run_setup("--remove", "gods_eye")
after = json.load(open(CONF))
check("setup: --remove takes it out, keeps the file's rights and makes a backup first", code == 0 and "gods_eye" not in after["mcp"]["servers"]
      and oct(os.stat(CONF).st_mode & 0o777) == "0o640" and any(n.startswith("config.backup-connection-") for n in os.listdir(WORK)), (out, os.listdir(WORK)))
bk = [n for n in os.listdir(WORK) if n.startswith("config.backup-connection-")][0]
check("... the backup is as private as the config", oct(os.stat(os.path.join(WORK, bk)).st_mode & 0o777) == "0o640")

_b.shutdown()
_srv.shutdown()

shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
