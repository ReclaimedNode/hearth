#!/usr/bin/env python3
"""Section X: the family's brains, set by a master on the Settings page (1.17.0).

Checked here, with a stand-in for the family database (the SQL the front door and each Jarvis really send):
  * sealing: a person's copy opens only with their own door secret, the master's shelf only with the front door's key,
    and nothing sealed shows a key in the clear;
  * what a brain may be (an address, a model, a key that is kept when the page leaves it empty, JSON extra settings);
  * who gets what: a grown-up gets what a master ticked (and their default), a child gets their default only, someone
    nobody has chosen for yet gets the family default;
  * the front door's API: only a master (or, with no masters, the first person) may see or change the brains; the
    page never receives a key; a brain that is someone's default can't be taken off the shelf;
  * the installer's first run makes the shelf from the hub's brains ('same-as' keys filled in) and never again;
  * each person's Jarvis picks up its own row, swaps its shelf, and anyone on a brain that is gone goes back to the
    default; work that named a removed brain no longer does.

    python3 tests/test_section_x.py
"""
import json
import os
import re
import sys
import tempfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
sys.path.insert(0, os.path.join(SRC, "deploy"))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:400]})" if detail and not ok else ""))


import brainshelf as BS  # noqa: E402
import frontdoor as FD  # noqa: E402
import family_link as FL  # noqa: E402


# ================================================================ a stand-in for the family database
class FakeDB:
    """The tables the brain shelf uses, answering the exact SQL the code sends (anything else is a test failure)."""

    def __init__(self):
        self.t = {"family_brains": {}, "family_brain_access": {}, "family_member_brains": {}}
        self.unknown = []

    def close(self):
        pass

    def run(self, sql, params=None):
        p = params or []
        s = " ".join(sql.split())
        if s.startswith("create table"):
            return
        if s.startswith("insert into family_brains "):
            old = self.t["family_brains"].get(p[0])
            self.t["family_brains"][p[0]] = {"data": p[1], "position": old["position"] if old else p[2], "by": p[3]}
        elif s.startswith("delete from family_brains "):
            self.t["family_brains"].pop(p[0], None)
        elif s.startswith("insert into family_brain_access "):
            self.t["family_brain_access"][p[0]] = p[1]
        elif s.startswith("insert into family_member_brains "):
            self.t["family_member_brains"][p[0]] = p[1]
        elif s.startswith("delete from "):
            tbl = s.split()[2]
            self.t.get(tbl, {}).pop(p[0], None)
        else:
            self.unknown.append(s)

    def query(self, sql, params=None):
        s = " ".join(sql.split())
        if s.startswith("select name, data from family_brains"):
            return [(n, r["data"]) for n, r in sorted(self.t["family_brains"].items(), key=lambda x: (x[1]["position"], x[0]))]
        self.unknown.append(s)
        return []

    def one(self, sql, params=None):
        p = params or []
        s = " ".join(sql.split())
        if s.startswith("select coalesce(max(position), 0) + 1 from family_brains"):
            return (max([r["position"] for r in self.t["family_brains"].values()] or [0]) + 1,)
        if s.startswith("select access from family_brain_access"):
            v = self.t["family_brain_access"].get(p[0])
            return (v,) if v is not None else None
        if s.startswith("select data from family_member_brains"):
            v = self.t["family_member_brains"].get(p[0])
            return (v,) if v is not None else None
        self.unknown.append(s)
        return None


DB = FakeDB()
SECRETS = {"sam": "sam-door-secret-" + "a" * 20, "riley": "riley-door-secret-" + "b" * 20, "casey": "casey-door-secret-" + "c" * 20}
DOOR_KEY = "front-door-brains-key-" + "k" * 20


def door_cfg(masters=("sam",)):
    return {"family": "Test", "brains_key": DOOR_KEY, "masters": list(masters),
            "database": {"url": "postgresql://x@127.0.0.1/jarvis_family", "password": "pw"},
            "members": [{"id": "sam", "name": "Sam", "role": "adult", "port": 4701, "secret": SECRETS["sam"]},
                        {"id": "riley", "name": "Riley", "role": "adult", "port": 4702, "secret": SECRETS["riley"]},
                        {"id": "casey", "name": "Casey", "role": "child", "port": 4703, "secret": SECRETS["casey"]}]}


def store(cfg):
    st = FD.Store.__new__(FD.Store)
    st.cfg, st.pg = cfg, True
    st._db = lambda fn: fn(DB)
    return st


# ================================================================ 1. sealing
sealed = BS.seal("x" * 32, {"api_key": "sk-very-secret-123"}, "member:sam")
check("sealed data round-trips with the same secret and purpose", BS.unseal("x" * 32, sealed, "member:sam") == {"api_key": "sk-very-secret-123"})
check("nothing sealed shows the key in the clear", "sk-very-secret" not in sealed and "sk-very-secret" not in __import__("base64").b64decode(sealed).decode("latin-1"))


def opens(secret, text, purpose):
    try:
        BS.unseal(secret, text, purpose)
        return True
    except BS.ShelfError:
        return False


check("another person's secret can't open it", not opens("y" * 32, sealed, "member:sam"))
check("the same secret for another purpose can't open it (one person's row isn't another's)", not opens("x" * 32, sealed, "member:riley"))
tampered = __import__("base64").b64encode(__import__("base64").b64decode(sealed)[:-1] + b"\0").decode()
check("an altered row is refused, not half-read", not opens("x" * 32, tampered, "member:sam"))
check("a short or missing secret is refused", not opens("", sealed, "member:sam") and not opens("short", sealed, "member:sam"))

# ================================================================ 2. what a brain may be
ok = BS.clean_brain({"base_url": "http://192.168.1.209:4000/v1/", "model": "qwen", "api_key": "sk-1", "extra_body": '{"reasoning_effort": "none"}'})
check("a brain: address (no trailing /), model, key, JSON extra settings", ok == {"label": "", "base_url": "http://192.168.1.209:4000/v1",
      "model": "qwen", "api": "openai", "api_key": "sk-1", "extra_body": {"reasoning_effort": "none"}}, ok)
check("an empty key on the page keeps the key that was set", BS.clean_brain({"base_url": "http://h/v1", "model": "m", "api_key": ""}, ok)["api_key"] == "sk-1")
bad = [{"base_url": "ftp://h/v1", "model": "m"}, {"base_url": "http://u:p@h/v1", "model": "m"}, {"base_url": "http://h/v1", "model": ""},
       {"base_url": "http://h/v1", "model": "m", "extra_body": "{not json"}, {"base_url": "http://h/v1", "model": "m", "extra_body": "[1]"},
       {"base_url": "http://h/v1", "model": "m", "api_key": "two words"}]


def refused(d):
    try:
        BS.clean_brain(d)
        return False
    except BS.ShelfError:
        return True


check("a bad address, a missing model, bad JSON or a key with spaces is refused", all(refused(d) for d in bad))
sized = BS.clean_brain({"base_url": "http://h/v1", "model": "m", "context": "262,144", "max_output": 32000})
check("how big a model is stays with it (2.4.7): typed with a comma or not", (sized.get("context"), sized.get("max_output")) == (262144, 32000), sized)
check("a page that doesn't send the sizes leaves them, an empty box takes them away", BS.clean_brain({"base_url": "http://h/v1", "model": "m"}, sized).get("context") == 262144
      and not {"context", "max_output"} & set(BS.clean_brain({"base_url": "http://h/v1", "model": "m", "context": "", "max_output": ""}, sized)))
check("sizes that can't be are refused", all(refused(dict(base_url="http://h/v1", model="m", **x)) for x in (
    {"context": "big"}, {"context": 12}, {"context": -5}, {"max_output": 10 ** 9}, {"context": 32768, "max_output": 32768})))
got = BS.check_payload(BS.member_payload({"big": sized}, None, "adult", "big"))[0]["big"]
check("and they reach each person's Jarvis, from the shelf and from the hub's first list", (got.get("context"), got.get("max_output")) == (262144, 32000)
      and BS.from_config({"brains": {"big": sized}})["big"].get("max_output") == 32000, got)
check("brain names are short and plain", BS.clean_name("Qwen 4") == "qwen-4" and BS.clean_name("Claude") == "claude")
try:
    BS.clean_name("../ !! /..")
    check("a name of only punctuation is refused", False)
except BS.ShelfError:
    check("a name of only punctuation is refused", True)
check("the page's view of a brain never has the key", "api_key" not in BS.public(ok) and BS.public(ok)["has_key"] is True and
      BS.public(dict(ok, api_key="none"))["has_key"] is False)

# ================================================================ 3. who gets what
shelf = {"network": {"base_url": "http://a/v1", "model": "a"}, "qwen": {"base_url": "http://b/v1", "model": "b"},
         "gemma": {"base_url": "http://c/v1", "model": "c"}}
check("a grown-up nobody has chosen for gets the whole shelf and the family default",
      BS.for_person(shelf, None, "adult", "network") == (["network", "qwen", "gemma"], "network"))
check("a grown-up gets what a master ticked, with their default always included",
      BS.for_person(shelf, {"brains": ["qwen"], "default": "gemma"}, "adult") == (["gemma", "qwen"], "gemma"))
check("a child gets their default only, whatever is ticked",
      BS.for_person(shelf, {"brains": ["network", "qwen", "gemma"], "default": "gemma"}, "child") == (["gemma"], "gemma"))
check("a child nobody has chosen for gets the family default only", BS.for_person(shelf, None, "child", "qwen") == (["qwen"], "qwen"))
check("a default that was taken off the shelf falls back to the family default",
      BS.for_person(shelf, {"brains": ["qwen"], "default": "gone"}, "adult", "network")[1] == "network")

# ================================================================ 4. the installer's first run: the hub's brains
hub = {"boot_brain": "network", "brains": {
    "network": {"label": "gpu-box", "base_url": "http://192.168.1.230:8000/v1", "model": "dsv41-flash", "api_key": "none",
                "extra_body": {"reasoning_effort": "none"}},
    "claude": {"api": "anthropic", "base_url": "https://api.anthropic.com/v1", "model": "claude-opus-5-5", "api_key": "sk-ant-real"},
    "fable": {"api": "anthropic", "base_url": "https://api.anthropic.com/v1", "model": "claude-fable-5-2", "api_key": "same-as:claude"}}}
seed = BS.from_config(hub)
check("the hub's brains become the shelf; a 'same-as' key is filled in", seed["fable"]["api_key"] == "sk-ant-real" and
      seed["network"]["extra_body"] == {"reasoning_effort": "none"} and set(seed) == {"network", "claude", "fable"})
cfg = door_cfg()
st = store(cfg)
check("the first run seeds the shelf", st.seed_brains(seed, "network") is True and set(st.shelf()) == {"network", "claude", "fable"})
check("a second run never overwrites a shelf a master has", st.seed_brains({"other": seed["network"]}, "other") is False and "other" not in st.shelf())
check("the shelf in the database shows no key in the clear", not any("sk-ant-real" in r["data"] for r in DB.t["family_brains"].values()))
pub = st.publish_brains()
check("everyone gets their own copy, starting where they started before", pub == {"sam": "network", "riley": "network", "casey": "network"}, pub)
casey_row = BS.unseal(SECRETS["casey"], DB.t["family_member_brains"]["casey"], "member:casey")
check("the child's copy holds their default brain only (so no key to anything else)", set(casey_row["brains"]) == {"network"} and
      "sk-ant-real" not in json.dumps(casey_row), casey_row)
check("a child's Jarvis can't open a grown-up's copy", not opens(SECRETS["casey"], DB.t["family_member_brains"]["sam"], "member:sam") and
      not opens(SECRETS["casey"], DB.t["family_member_brains"]["sam"], "member:casey"))

# ================================================================ 5. the Settings page's API
class Fake:
    """Just enough of the front door's request handler to call brain_routes."""

    def __init__(self, cfg, st, method, body=None):
        self.server = type("S", (), {"cfg": cfg, "store": st})()
        self.command, self.body, self.out = method, body, None

    def read_json(self):
        return self.body

    def json_reply(self, code, d, headers=None):
        self.out = (code, d)
        return self.out


def call(who, path, body=None, cfg=None, st_=None):
    cfg = cfg or door_cfg()
    me = FD.member(cfg, who)
    f = Fake(cfg, st_ or st, "POST" if body is not None else "GET", body)
    return FD.Door.brain_routes(f, path, me)


code, d = call("sam", "/frontdoor/api/brains")
check("a master sees the shelf, and no key reaches the page", code == 200 and d["enabled"] and
      [b["name"] for b in d["brains"]] == ["network", "claude", "fable"] and "sk-ant-real" not in json.dumps(d), d)
check("the page shows who uses what", {p["id"]: (p["default"], p["role"]) for p in d["people"]} ==
      {"sam": ("network", "adult"), "riley": ("network", "adult"), "casey": ("network", "child")})
check("another grown-up can't see or change the brains", call("riley", "/frontdoor/api/brains")[0] == 403 and
      call("riley", "/frontdoor/api/brains/save", {"name": "x", "base_url": "http://h/v1", "model": "m"})[0] == 403)
check("a child can't either", call("casey", "/frontdoor/api/brains")[0] == 403)
nomaster = door_cfg(masters=())
check("in a family with no masters, the first person keeps the brains", call("sam", "/frontdoor/api/brains", cfg=nomaster)[0] == 200 and
      call("riley", "/frontdoor/api/brains", cfg=nomaster)[0] == 403)
r = call("sam", "/frontdoor/api/brains/save", {"name": "Gemma", "label": "Gemma 4 (safe)", "base_url": "http://192.168.1.6:8001/v1",
                                                "model": "gemma4-12b", "api_key": ""})
check("a master adds a brain", r[0] == 200 and "gemma" in st.shelf() and st.shelf()["gemma"]["label"] == "Gemma 4 (safe)", r)
r = call("sam", "/frontdoor/api/brains/save", {"name": "claude", "base_url": "https://api.anthropic.com/v1", "model": "claude-opus-5-5",
                                                "api": "anthropic", "api_key": ""})
check("editing a brain without typing the key keeps the key", r[0] == 200 and st.shelf()["claude"]["api_key"] == "sk-ant-real")
r = call("sam", "/frontdoor/api/brains/access", {"member": "casey", "default": "gemma", "brains": ["gemma", "network", "claude"]})
row = BS.unseal(SECRETS["casey"], DB.t["family_member_brains"]["casey"], "member:casey")
check("a master moves a child to a brain; the child's copy is that brain only", r[0] == 200 and row["default"] == "gemma" and
      list(row["brains"]) == ["gemma"], row)
r = call("sam", "/frontdoor/api/brains/access", {"member": "riley", "default": "claude", "brains": ["claude", "fable", "gemma"]})
row = BS.unseal(SECRETS["riley"], DB.t["family_member_brains"]["riley"], "member:riley")
check("a grown-up gets exactly what was ticked", r[0] == 200 and set(row["brains"]) == {"claude", "fable", "gemma"} and row["default"] == "claude")
r = call("sam", "/frontdoor/api/brains/remove", {"name": "gemma"})
check("a brain that is someone's default can't be removed", r[0] == 400 and "Casey" in r[1]["error"], r)
r = call("sam", "/frontdoor/api/brains/access", {"member": "casey", "default": "nope"})
check("a default must be on the shelf", r[0] == 400)
call("sam", "/frontdoor/api/brains/access", {"member": "riley", "default": "claude", "brains": ["claude"]})
r = call("sam", "/frontdoor/api/brains/remove", {"name": "fable"})
check("a brain nobody starts on can be removed; it leaves everyone's copy", r[0] == 200 and "fable" not in st.shelf() and
      "fable" not in BS.unseal(SECRETS["sam"], DB.t["family_member_brains"]["sam"], "member:sam")["brains"])
check("someone added later: the family default is the master's to set",
      call("sam", "/frontdoor/api/brains/access", {"member": "*", "default": "claude"})[0] == 200 and st.brain_access("*") == {"default": "claude"})
check("the front door sent only SQL the database understands", not DB.unknown, DB.unknown)
nokey = dict(door_cfg(), brains_key="")
check("without the family database's key the page says how to set it up",
      call("sam", "/frontdoor/api/brains", cfg=nokey, st_=store(nokey))[1].get("enabled") is False)

# ================================================================ 6. each person's Jarvis
FL._connect = lambda cfg: DB
FL.STATE.update(brains_hash="")
jcfg = {"owner": {"id": "casey", "role": "child"}, "server": {"door_secret": SECRETS["casey"]}, "boot_brain": "network",
        "brains": dict(seed), "missions": {"brain": "network"}, "vision": {"brains": ["network", "claude"]}}
FL._pull_brains(jcfg)
check("a child's Jarvis swaps to the brains it was given", set(jcfg["brains"]) == {"gemma"} and jcfg["boot_brain"] == "gemma", jcfg["brains"])
check("work that named a brain it no longer has stops naming it", "brain" not in jcfg["missions"] and jcfg["vision"]["brains"] == [])
before = jcfg["brains"]
FL._pull_brains(jcfg)
check("nothing changes when nothing changed", jcfg["brains"] is before)
other = {"owner": {"id": "casey"}, "server": {"door_secret": SECRETS["sam"]}, "boot_brain": "network", "brains": {"network": seed["network"]}}
FL.STATE.update(brains_hash="")
FL._pull_brains(other)
check("a Jarvis with the wrong secret keeps its own brains", set(other["brains"]) == {"network"} and FL.STATE.get("brains_error"))
none = {"owner": {"id": "nobody"}, "server": {"door_secret": "z" * 32}, "boot_brain": "network", "brains": {"network": seed["network"]}}
FL._pull_brains(none)
check("no row for this person: config.json's brains stay", set(none["brains"]) == {"network"})

src = open(os.path.join(SRC, "server.py"), encoding="utf-8").read()
check("someone on a brain that was taken away goes back to the default (server.get_state)",
      re.search(r'elif s\.get\("brain"\) not in cfg\["brains"\]:\s*#[^\n]*\n\s*s\["brain"\] = cfg\["boot_brain"\]', src) is not None)
fs = open(os.path.join(SRC, "deploy", "family_setup.py"), encoding="utf-8").read()
check("the installer: the front door gets brainshelf.py, its own key, and children's Jarvises may read their own copies",
      '"brainshelf.py"' in fs and 'fam["brains_key"]' in fs and "family_member_brains" in fs and '"seed_brains"' in fs)
check("children still can't switch brains", "switch_brain" in FD.DEFAULT_CHILD_LIMITS["deny_tools"])
js = FD.FAMILY_JS
check("the Settings page has a Brains section for the master, and never asks the server for a key",
      "/frontdoor/api/brains" in js and "brain_keeper" in js and "api_key:key.value" in js and "has_key" in js and "context:ctx.value,max_output:most.value" in js)

pf = open(os.path.join(SRC, "preflight.py"), encoding="utf-8").read()
names = sorted(os.path.basename(f)[len("test_section_"):-3].upper() for f in os.listdir(os.path.join(SRC, "tests"))
               if f.startswith("test_section_") and f.endswith(".py"))
check("preflight names every self-test section", all(re.search(r'"%s": "' % n, pf) for n in names),
      [n for n in names if not re.search(r'"%s": "' % n, pf)])

print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
