#!/usr/bin/env python3
"""Section Z offline test (1.23.0): the family's data in SQLite files on this machine, no Postgres.

famdb's translation of the family code's PostgreSQL, the front door's tables split between door.db and shared.db,
a family that ran on accounts.json carried over, and (as root, with setfacl) the real file rights: the front door
alone opens door.db, adults read and write shared.db, children only read it, anyone else opens neither.
Run from the Jarvis folder:  python3 tests/test_section_z.py   (the rights part needs root; it is skipped otherwise)"""
import json
import os
import pwd
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "deploy"))
TMP = tempfile.mkdtemp(prefix="jarvis-z-")
os.chmod(TMP, 0o755)
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""), flush=True)


import famdb  # noqa: E402
import family_link  # noqa: E402
import frontdoor  # noqa: E402

# ---------------------------------------------------------------- translation
check("$1 placeholders, now(), extract(epoch ...), timestamptz and 'default now()' are translated",
      famdb.translate("select extract(epoch from last_seen) from t where a = $1 and b = $12") ==
      "select epoch(last_seen) from t where a = ?1 and b = ?12"
      and "strftime" in famdb.translate("created timestamptz not null default now()")
      and "timestamptz" not in famdb.translate("x timestamptz"))
check("a PostgreSQL block still goes to pgwire; SQLite needs no password",
      famdb.configured({"url": "sqlite:///x/shared.db"}) and not famdb.configured({"url": "postgresql://a@b/c"})
      and famdb.configured({"url": "postgresql://a@b/c", "password": "p"}) and not famdb.configured({}))
check("sqlite URLs: sqlite:// + an absolute path (extra slashes fine)",
      famdb.sqlite_path("sqlite:///var/lib/x.db") == "/var/lib/x.db" == famdb.sqlite_path("sqlite:////var/lib/x.db"))

# ---------------------------------------------------------------- the front door on SQLite
P = {"door_dir": os.path.join(TMP, "f", "door"), "shared_dir": os.path.join(TMP, "f", "shared")}
P["door"], P["shared"] = os.path.join(P["door_dir"], "door.db"), os.path.join(P["shared_dir"], "shared.db")
os.makedirs(P["door_dir"]); os.makedirs(P["shared_dir"])
sh = famdb.connect({"url": "sqlite://" + P["shared"]})
sh.run(family_link.SCHEMA)
for q in frontdoor.Store.SCHEMA:
    if famdb.create_target(q) in famdb.SHARED_TABLES:
        sh.run(q)
sh.close()
cfgdir = os.path.join(TMP, "door"); os.makedirs(cfgdir)
old = {"accounts": {"sam": {"pw_hash": "H1", "setup_hash": None}, "casey": {"pw_hash": None, "setup_hash": "C1"}},
       "sessions": {"t" * 64: {"member": "sam", "view_as": None, "created": 1, "last_seen": 1, "ip": "x", "agent": "y", "revoked": False}},
       "limits": {"casey": {"web": True}}, "address": {"sam": "maam"},
       "phone": {"sam": {"code_hash": "P1", "phones": ["+15550100"], "any_phone": False, "must_change": True}},
       "phone_public": {"sam": "+15550100"}}
json.dump(old, open(os.path.join(cfgdir, "accounts.json"), "w"))
door_db = {"url": "sqlite://" + P["door"], "attach": P["shared"]}
st = frontdoor.Store({"database": door_db, "members": []}, os.path.join(cfgdir, "family.json"))
names = lambda f: {r[0] for r in sqlite3.connect(f).execute("select name from sqlite_master where type = 'table'")}  # noqa: E731
check("door.db holds only the front door's tables; shared.db only what everyone's Jarvis may read",
      names(P["door"]) == set(famdb.DOOR_TABLES) and names(P["shared"]) == set(famdb.SHARED_TABLES) | {"family_notes"},
      (names(P["door"]), names(P["shared"])))
check("a family that ran on accounts.json is carried over once (sign-ins, limits, address, phone), the file kept as .moved",
      st.account("sam").get("pw_hash") == "H1" and st.account("casey").get("setup_hash") == "C1"
      and st.limits("casey") == {"web": True} and st.address("sam") == "maam"
      and st.phone("sam").get("must_change") is True and st.phone("sam").get("phones") == ["+15550100"]
      and not os.path.exists(os.path.join(cfgdir, "accounts.json")) and os.path.exists(os.path.join(cfgdir, "accounts.json.moved")))
tok = st.new_session("sam", "10.0.0.5", "test")
s = st.session(tok)
check("sign-in sessions work (made, found, last_seen read back as a time)", s and s["member"] == "sam")
st.set_setup_code("sam", "NEW", "test")
check("a reset signs the person out everywhere", st.session(tok) is None and st.account("sam").get("setup_hash") == "NEW")
st.set_password("sam", "H2", "sam")
check("a password replaces the setup code", st.account("sam") == {"pw_hash": "H2", "setup_hash": None})
st2 = frontdoor.Store({"database": door_db, "members": []}, os.path.join(cfgdir, "family.json"))
check("starting again keeps everything and imports nothing twice", st2.account("sam")["pw_hash"] == "H2")

# ---------------------------------------------------------------- everyone's own Jarvis on SQLite
grown = {"owner": {"id": "sam", "name": "Sam", "role": "adult"}, "family": {"can_write": True, "database": {"url": "sqlite://" + P["shared"]}}}
child = {"owner": {"id": "casey", "name": "Casey", "role": "child"},
         "family": {"can_write": False, "database": {"url": "sqlite://" + P["shared"], "readonly": True}}}
check("family notes: configured for both, writable only for the grown-up",
      family_link.configured(grown) and family_link.configured(child) and family_link.can_write(grown) and not family_link.can_write(child))
c = famdb.connect(grown["family"]["database"])
c.run("insert into family_notes (path, body, updated_at, updated_by, deleted) values ($1, $2, now(), $3, false) "
      "on conflict (path) do update set body = excluded.body", ["wifi.md", "On the fridge", "sam"])
c.close()
check("a grown-up's family note is listed for the child", [n["title"] for n in family_link.list_notes(child)] == ["wifi"])
import address_link  # noqa: E402
check("address: the family's choice is read from SQLite", address_link._family_ready(grown))
import texts_link  # noqa: E402
check("texts: family phones come from SQLite", texts_link.family_phones(grown) == {"sam": "+15550100"})

# ---------------------------------------------------------------- the real file rights (root, setfacl)
import family_setup as FS  # noqa: E402
check("the member and front-door blocks",
      FS.sqlite_blocks(FS.sqlite_paths("/b"), "adult") == ({"url": "sqlite:///b/shared/shared.db"},
                                                            {"url": "sqlite:///b/door/door.db", "attach": "/b/shared/shared.db"})
      and FS.sqlite_blocks(FS.sqlite_paths("/b"), "child")[0].get("readonly") is True)
if os.geteuid() == 0 and shutil.which("setfacl") and shutil.which("useradd"):
    users = {"door": "zt-door", "adult": "zt-adult", "child": "zt-child", "other": "zt-other"}
    for u in users.values():
        subprocess.run(["useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", u], capture_output=True)
    base = os.path.join(TMP, "hf")
    paths = FS.sqlite_paths(base)
    wanted = [{"user": users["adult"], "role": "adult"}, {"user": users["child"], "role": "child"}]
    FS.sqlite_setup(wanted, users["door"], paths)

    def as_user(user, url, sql, readonly=False, attach=None):
        code = ("import sys, json; sys.path.insert(0, sys.argv[1]); import famdb\n"
                "db = json.loads(sys.argv[2])\n"
                "try:\n c = famdb.connect(db); r = c.query(sys.argv[3]); print('ok', len(r))\n"
                "except Exception as e:\n print('no', type(e).__name__, str(e)[:80])\n")
        db = {"url": url, **({"readonly": True} if readonly else {}), **({"attach": attach} if attach else {})}
        u = pwd.getpwnam(user)
        r = subprocess.run([sys.executable, "-I", "-c", code, HERE, json.dumps(db), sql], capture_output=True, text=True,
                           user=u.pw_uid, group=u.pw_gid, extra_groups=[], cwd="/")
        return (r.stdout or r.stderr).strip()
    S, D = "sqlite://" + paths["shared"], "sqlite://" + paths["door"]
    w = "insert into family_notes (path, body, updated_by) values ('n.md', 'x', 'z') on conflict (path) do update set body = 'y'"
    check("an adult's Jarvis reads and writes shared.db", as_user(users["adult"], S, w).startswith("ok")
          and as_user(users["adult"], S, "select path from family_notes") == "ok 1")
    check("a child's Jarvis reads shared.db", as_user(users["child"], S, "select path from family_notes", readonly=True) == "ok 1")
    check("a child's Jarvis cannot write shared.db, even without asking for read-only",
          as_user(users["child"], S, w).startswith("no"), as_user(users["child"], S, w))
    check("no Jarvis can open door.db (the sign-in accounts)",
          as_user(users["adult"], D, "select * from family_accounts").startswith("no")
          and as_user(users["child"], D, "select * from family_accounts", readonly=True).startswith("no"))
    check("someone outside the family opens neither file",
          as_user(users["other"], S, "select * from family_notes", readonly=True).startswith("no"))
    check("the front door reads both, through door.db",
          as_user(users["door"], D, "select count(*) from family_notes", attach=paths["shared"]) == "ok 1")
    FS.sqlite_setup([wanted[0]], users["door"], paths)                    # the child is removed from the family
    check("a person removed from the family loses access on the next setup run",
          as_user(users["child"], S, "select path from family_notes", readonly=True).startswith("no")
          and as_user(users["adult"], S, "select path from family_notes") == "ok 1")
    for u in users.values():
        subprocess.run(["userdel", u], capture_output=True)
else:
    print("SKIP the real file rights: needs root and setfacl (acl package)", flush=True)

# ---------------------------------------------------------------- web search and a way in (deploy/setup_extras.py)
import setup_extras as X  # noqa: E402
c = X.set_reach({"server": {"trusted_proxies": ["192.168.1.6"]}}, "hearth.tail1234.ts.net")
check("a way in: the name is set and 127.0.0.1 (tailscale serve / cloudflared here) becomes a trusted proxy, once",
      c["server"]["public_name"] == "hearth.tail1234.ts.net" and X.set_reach(c, "hearth.tail1234.ts.net")["server"]["trusted_proxies"] == ["192.168.1.6", "127.0.0.1"])
yml = X.searx_settings("k" * 64)
check("search: SearXNG answers JSON, no rate limiter, its own secret", "- json" in yml and "limiter: false" in yml and "k" * 64 in yml)
check("search: only this machine can reach it", X.set_search({}, "http://127.0.0.1:8888")["web"]["searxng_url"] == "http://127.0.0.1:8888"
      and "f\"127.0.0.1:{SEARX_PORT}:8080\"" in open(os.path.join(HERE, "deploy", "setup_extras.py")).read())
check("host names are checked before they go into config.json",
      X.NAME_RE.match("hearth.example.com") and not X.NAME_RE.match("bad name") and not X.NAME_RE.match("x;rm -rf"))
cp2 = os.path.join(TMP, "x.json")
json.dump({"server": {}}, open(cp2, "w"))
X.DRY = True
import io as _io  # noqa: E402
import contextlib  # noqa: E402
out = _io.StringIO()
with contextlib.redirect_stdout(out):
    X.cloudflare(cp2, name="hearth.example.org", token="")
X.DRY = False
check("a dry run changes nothing and prints every command first", json.load(open(cp2)) == {"server": {}} and "$ apt-get install -y cloudflared" in out.getvalue())
check("the tunnel token is kept as TUNNEL_TOKEN in a root-only file systemd reads, never on a command line",
      "EnvironmentFile=" in X.CF_UNIT_TEXT and "--token" not in X.CF_UNIT_TEXT)
ins = open(os.path.join(HERE, "deploy", "install.sh")).read()
check("install.sh: --with-search, --reach, --family-db, and each question asked once",
      all(x in ins for x in ("--with-search) WITH_SEARCH=1", "--reach) REACH=", "--family-db) FAMILY_DB=", "can_ask familydb", "can_ask reach", "can_ask search")))

# ---------------------------------------------------------------- a cloud brain with an API key (1.24.0, setup_model.py)
import setup_model as SM  # noqa: E402
CALLS = []


def fake_cloud(url, key, api, body=None, timeout=60):
    CALLS.append((url, key, api, body))
    if key != "sk-good":
        import urllib.error
        raise urllib.error.HTTPError(url, 401, "no", {}, None)
    if url.endswith("/models"):
        return {"data": [{"id": "claude-sonnet-5-5"}, {"id": "claude-haiku-5-5"}]} if api == "anthropic" else \
            {"data": [{"id": f"vendor/model-{i}"} for i in range(60)] + [{"id": "meta/llama-4-maverick"}]}
    if url.endswith("/messages"):
        return {"content": [{"type": "text", "text": "ready"}]}
    return {"choices": [{"message": {"content": "ready"}}]}


SM.cloud_call = fake_cloud
answers = []
SM.ask = lambda prompt, secret=False: answers.pop(0) if answers else ""
cfgp = os.path.join(TMP, "brain.json")
base = json.load(open(os.path.join(HERE, "deploy", "config.hub.json")))
base["network"]["models_lan_only"] = True
json.dump(base, open(cfgp, "w"))
answers[:] = ["sk-bad"]
with contextlib.redirect_stdout(_io.StringIO()) as o:
    rc = SM.main_cloud(json.load(open(cfgp)), cfgp, "anthropic", "", quiet=False)
check("cloud brain: a key the service refuses changes nothing", rc == 1 and json.load(open(cfgp)) == base and "refused the key" in o.getvalue())
answers[:] = ["sk-good", "2"]
with contextlib.redirect_stdout(_io.StringIO()) as o:
    rc = SM.main_cloud(json.load(open(cfgp)), cfgp, "anthropic", "", quiet=True)
answers.clear()
c = json.load(open(cfgp))
answers[:] = ["sk-good", "2", "", "", ""]
with contextlib.redirect_stdout(_io.StringIO()) as o:
    rc = SM.main_cloud(json.load(open(cfgp)), cfgp, "anthropic", "", quiet=False)
c = json.load(open(cfgp))
b = c["brains"]["network"]
check("cloud brain (Anthropic): listed models, picked by number, tried, saved with its request shape",
      rc == 0 and b["model"] == "claude-haiku-5-5" and b["api"] == "anthropic" and b["base_url"] == "https://api.anthropic.com/v1"
      and CALLS[-1][0].endswith("/messages"), (rc, b, o.getvalue()[-300:]))
check("cloud brain: model calls to the cloud switched on, and the key is never printed",
      c["network"]["models_lan_only"] is False and "sk-good" not in o.getvalue())
json.dump(base, open(cfgp, "w"))
answers[:] = ["sk-good", "llama", "", "", ""]
with contextlib.redirect_stdout(_io.StringIO()) as o:
    rc = SM.main_cloud(json.load(open(cfgp)), cfgp, "openrouter", "", quiet=False)
b = json.load(open(cfgp))["brains"]["network"]
check("cloud brain (OpenRouter): a long list is narrowed by typing part of a name; OpenAI-style request",
      rc == 0 and b["model"] == "meta/llama-4-maverick" and "api" not in b and CALLS[-1][0].endswith("/chat/completions"), b)
try:
    SM.main_cloud({}, cfgp, "http://192.168.1.50:8000/v1", "", quiet=True)
    plain = False
except SystemExit as e:
    plain = "https" in str(e)
check("cloud brain: a typed address must be https", plain)
ins = open(os.path.join(HERE, "deploy", "install.sh")).read()
check("install.sh: a fresh install asks once where the brain is (the template's example brain)", "can_ask brain" in ins)

# ---------------------------------------------------------------- the apps find the hub (1.25.0, deploy/avahi_service.py)
import avahi_service as AV  # noqa: E402
import xml.dom.minidom  # noqa: E402
secretive = {"server": {"public_name": "hearth.smith-home.net", "door_secret": "S3CRET", "trusted_proxies": ["10.0.0.2"]},
             "family": {"name": "Smith", "database": {"url": "sqlite:///x", "password": "pw"}},
             "brains": {"network": {"api_key": "sk-live-123"}}, "owner": {"name": "Sam"}}
xmls = AV.service_xml(secretive, "1.25.0", 4700)
doc = xml.dom.minidom.parseString(xmls.split("\n", 1)[1].split("\n", 1)[1])     # past the xml and DOCTYPE lines
recs = [n.firstChild.data for n in doc.getElementsByTagName("txt-record")]
check("the announcement is _hearth._tcp on the hub's port, with the HTTPS name when there is one",
      "<type>_hearth._tcp</type>" in xmls and "<port>4700</port>" in xmls and "https=hearth.smith-home.net" in recs and "v=1.25.0" in recs, recs)
check("nothing secret or personal is announced to the Wi-Fi (no keys, family or people's names)",
      not any(x in xmls for x in ("S3CRET", "sk-live", "Smith", "Sam", "pw", "10.0.0.2")), xmls)
check("an example public name is not announced", "https=" not in AV.service_xml({"server": {"public_name": "jarvis.example.com"}}, "1", 4700))
ins = open(os.path.join(HERE, "deploy", "install.sh")).read()
check("install.sh: one question for speaking and listening; --no-discovery removes the announcement",
      "Speaking and listening on this machine?" in ins and "NEED_EARS=1" in ins and "--no-discovery) DISCOVERY=0" in ins
      and "rm -f /etc/avahi/services/hearth.service" in ins)

# ---------------------------------------------------------------- signed releases (1.26.0, deploy/release_check.py)
import release_check as RC  # noqa: E402
if shutil.which("ssh-keygen") and shutil.which("git"):
    W = os.path.join(TMP, "rel")
    os.makedirs(W)

    def sh(*cmd, cwd=None, inp=None):
        r = subprocess.run(list(cmd), cwd=cwd, capture_output=True, text=True, input=inp,
                           env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@x", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@x"))
        if r.returncode:
            raise RuntimeError(f"{cmd}: {r.stderr}")
        return r.stdout.strip()
    for k in ("release", "forger"):                                      # the real release key, and someone else's
        sh("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", k, "-f", os.path.join(W, k))
    signers = os.path.join(W, "allowed_signers")
    open(signers, "w").write("hearth-release namespaces=\"hearth-release\" " + " ".join(open(os.path.join(W, "release.pub")).read().split()[:2]) + "\n")
    origin = os.path.join(W, "hearth.git")
    sh("git", "init", "-q", "--bare", "-b", "main", origin)
    author = os.path.join(W, "author")
    sh("git", "clone", "-q", origin, author)

    def commit(version, extra=None):
        open(os.path.join(author, "VERSION"), "w").write(version + "\n")
        for name, text in (extra or {}).items():
            os.makedirs(os.path.dirname(os.path.join(author, name)), exist_ok=True)
            open(os.path.join(author, name), "w").write(text)
        sh("git", "add", "-A", cwd=author)
        sh("git", "commit", "-q", "-m", version, cwd=author)
        return sh("git", "rev-parse", "HEAD", cwd=author)

    def release(version, sha, key="release", repo="hearth"):
        m = os.path.join(author, "releases", f"{version}.txt")
        os.makedirs(os.path.dirname(m), exist_ok=True)
        open(m, "w").write(RC.manifest_text(repo, version, sha))
        sh("ssh-keygen", "-q", "-Y", "sign", "-f", os.path.join(W, key), "-n", "hearth-release", m)
    c100 = commit("1.0.0")
    sh("git", "push", "-q", "origin", "main", cwd=author)
    hub = os.path.join(W, "hub")
    sh("git", "clone", "-q", origin, hub)

    def hubgit(*args):
        return sh("git", "-C", hub, *args)
    sh("git", "fetch", "-q", cwd=hub)
    try:
        RC.newest_signed(hubgit, "main", signers); none = False
    except RC.NoRelease as e:
        none = "no signed releases" in str(e)
    check("signed releases: a repository with none gives no update, and says so", none)
    c110 = commit("1.1.0")
    release("1.1.0", c110)
    commit("1.1.0", {"x.txt": "the manifest and signature commit"})
    c120 = commit("1.2.0")                                               # pushed, never signed
    sh("git", "push", "-q", "origin", "main", cwd=author)
    sh("git", "fetch", "-q", cwd=hub)
    got = RC.newest_signed(hubgit, "main", signers)
    check("the newest SIGNED release is chosen, not the newer unsigned commit on main", got == (c110, "1.1.0"), got)
    release("1.2.0", c120, key="forger")
    sh("git", "add", "-A", cwd=author); sh("git", "commit", "-q", "-m", "forged", cwd=author); sh("git", "push", "-q", "origin", "main", cwd=author)
    sh("git", "fetch", "-q", cwd=hub)
    check("a release signed with any other key is refused (someone with only GitHub access)",
          RC.newest_signed(hubgit, "main", signers) == (c110, "1.1.0"))
    os.remove(os.path.join(author, "releases", "1.2.0.txt.sig"))
    release("1.2.0", c120, repo="other-repo")
    sh("git", "add", "-A", cwd=author); sh("git", "commit", "-q", "-m", "wrong repo", cwd=author); sh("git", "push", "-q", "origin", "main", cwd=author)
    sh("git", "fetch", "-q", cwd=hub)
    check("a genuine signature for ANOTHER repository's release is refused here", RC.newest_signed(hubgit, "main", signers)[1] == "1.1.0")
    os.remove(os.path.join(author, "releases", "1.2.0.txt")); os.remove(os.path.join(author, "releases", "1.2.0.txt.sig"))
    release("1.2.0", c110)                                               # right key, but the commit says 1.1.0
    sh("git", "add", "-A", cwd=author); sh("git", "commit", "-q", "-m", "mislabelled", cwd=author); sh("git", "push", "-q", "origin", "main", cwd=author)
    sh("git", "fetch", "-q", cwd=hub)
    check("a signed manifest whose commit is a different version is refused", RC.newest_signed(hubgit, "main", signers)[1] == "1.1.0")
    os.remove(os.path.join(author, "releases", "1.2.0.txt")); os.remove(os.path.join(author, "releases", "1.2.0.txt.sig"))
    release("1.2.0", c120)
    sh("git", "add", "-A", cwd=author); sh("git", "commit", "-q", "-m", "signed 1.2.0", cwd=author); sh("git", "push", "-q", "origin", "main", cwd=author)
    sh("git", "fetch", "-q", cwd=hub)
    check("once 1.2.0 is properly signed, it is the target", RC.newest_signed(hubgit, "main", signers) == (c120, "1.2.0"))
    open(os.path.join(author, "releases", "1.2.0.txt"), "a").write("commit " + c100 + "\n")
    sh("git", "add", "-A", cwd=author); sh("git", "commit", "-q", "-m", "tampered", cwd=author); sh("git", "push", "-q", "origin", "main", cwd=author)
    sh("git", "fetch", "-q", cwd=hub)
    check("a manifest changed after signing is refused (falls back to the last good release)",
          RC.newest_signed(hubgit, "main", signers) == (c110, "1.1.0"))
    # the real updater, with signed updates on
    import types  # noqa: E402,F811
    import importlib.util  # noqa: E402
    spec = importlib.util.spec_from_file_location("su_signed", os.path.join(HERE, "deploy", "self_update.py"))
    SU = importlib.util.module_from_spec(spec); spec.loader.exec_module(SU)
    RC.SIGNERS = signers
    sys.modules["hearth_release_check"] = RC
    prefix = os.path.join(W, "prefix"); os.makedirs(prefix); open(os.path.join(prefix, "VERSION"), "w").write("1.0.0\n")
    up = SU.Updater({"clone": hub, "owner": pwd.getpwuid(os.getuid()).pw_name, "prefix": prefix, "state": W, "watch": [], "branch": "main",
                     "allowed_signers": signers})
    info = up.look()
    check("the updater offers the signed 1.1.0 and targets its exact commit, not main's head",
          info["available"] and info["newest"] == "1.1.0" and info["target"] == c110 and not info["blocked"]
          and info["signed"] == {"commit": c110, "version": "1.1.0"}, {k: info[k] for k in ("newest", "target", "blocked")})
    check("a clone whose only extra commits are signature files counts as ON the release",
          RC.only_releases_since(hubgit, c110, "origin/main") is False
          and RC.only_releases_since(lambda *a: sh("git", "-C", author, *a), sh("git", "rev-parse", "HEAD~1", cwd=author), "HEAD") is True)
    up.git("merge", "--ff-only", "--quiet", info["target"])
    check("the clone moves to the signed commit and stops there", sh("git", "rev-parse", "HEAD", cwd=hub) == c110
          and open(os.path.join(hub, "VERSION")).read().strip() == "1.1.0")
    up.c["allowed_signers"] = os.path.join(W, "nobody")                  # signed updates off: the old behaviour
    info2 = up.look()
    check("with signed updates off, the branch is followed as before", info2["target"] == "origin/main" and info2["signed"] is None, info2["target"])
    open(up.c["allowed_signers"], "w").write("hearth-release namespaces=\"hearth-release\" " + " ".join(open(os.path.join(W, "forger.pub")).read().split()[:2]) + "\n")
    info3 = up.look()
    check("trusting a different key: nothing valid, the update is blocked with the reason",
          info3["blocked"] and "signed release" in info3["blocked"] and not info3["behind"], info3["blocked"])
    del sys.modules["hearth_release_check"]
    upd = open(os.path.join(HERE, "deploy", "update.sh")).read()
    check("update.sh follows signed releases when /etc/hearth/allowed_signers exists, and never moves a clone back",
          "/etc/hearth/allowed_signers" in upd and "merge-base --is-ancestor HEAD" in upd and "--ff-only" in upd)
else:
    print("SKIP signed releases: needs ssh-keygen and git", flush=True)

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
