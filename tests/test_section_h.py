#!/usr/bin/env python3
"""Section H: the shared database (pgwire, store sync + encryption + lease, migration, relay, handoff, takeover).

Needs a throwaway PostgreSQL. It uses $JARVIS_TEST_PG (postgresql://user:password@127.0.0.1:port/db) or the local test
server at 127.0.0.1:55432 (started by scratchpad/pgtest/start.sh when present). If none answers, every check is skipped
with a WARN line (not a failure): the hub VM has no test database, and the real one is never touched by tests.
"""
import base64
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
RESULTS = []
PG = os.environ.get("JARVIS_TEST_PG") or "postgresql://jarvis:testpass-123@127.0.0.1:55432/jarvis"
START = "/tmp/claude-0/-home-claude/4627be7d-cb47-53dc-8334-b1fc55efffa3/scratchpad/pgtest/start.sh"


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:300]})" if detail and not ok else ""), flush=True)


import pgwire  # noqa: E402

TEST_DB = "jarvis_test_h"


def admin():
    return pgwire.connect(PG, timeout=5)


try:
    a = admin()
except pgwire.Error:
    if os.path.exists(START):
        subprocess.run(["bash", START], capture_output=True, timeout=60)
    try:
        a = admin()
    except pgwire.Error as e:
        print(f"WARN skipped: no test PostgreSQL reachable at {pgwire.parse_url(PG)['host']}:{pgwire.parse_url(PG)['port']} ({e})")
        print("\n0/0 passed (skipped: no test database)")
        sys.exit(0)

P = pgwire.parse_url(PG)
a.run(f"drop database if exists {TEST_DB} with (force)")
a.run(f"create database {TEST_DB}")
a.close()
URL = f"postgresql://{P['user']}@{P['host']}:{P['port']}/{TEST_DB}"
PW = P["password"]

# ---------------------------------------------------------------- pgwire
c = pgwire.connect(URL, password=PW)
check("pgwire: SCRAM sign-in", c.server.get("server_version"))
check("pgwire: parameters, unicode, NULL, bool, numbers", c.query("select $1::text, $2::int, null, true, 2.5", ["héllo ✓ o'neil", 42]) == [("héllo ✓ o'neil", 42, None, True, 2.5)])
blob = os.urandom(1024 * 1024)
c.run("create table t (id int, b bytea)")
c.run("insert into t values ($1, $2)", [1, blob])
check("pgwire: 1 MB bytea round trip", c.one("select b from t where id = $1", [1])[0] == blob)
try:
    c.query("select * from no_such_table")
    check("pgwire: errors carry SQLSTATE", False)
except pgwire.Error as e:
    check("pgwire: errors carry SQLSTATE", e.sqlstate == "42P01", e.sqlstate)
check("pgwire: connection usable after an error", c.query("select 1") == [(1,)])
try:
    with c.transaction():
        c.run("insert into t values (2, null)")
        raise ValueError("roll back")
except ValueError:
    pass
check("pgwire: a failed transaction rolls back", c.one("select count(*) from t")[0] == 1)
try:
    pgwire.connect(URL, password="wrong-password")
    check("pgwire: wrong password refused", False)
except pgwire.Error as e:
    check("pgwire: wrong password refused", e.sqlstate == "28P01", e)
try:
    pgwire.connect("postgresql://x@8.8.8.8:5432/x", password="x", timeout=2)
    check("pgwire: a database outside the LAN is refused", False)
except pgwire.InterfaceError as e:
    check("pgwire: a database outside the LAN is refused", "not on the local network" in str(e), e)
# RFC 7677 SCRAM-SHA-256 test vector
s = pgwire._Scram("pencil")
s.nonce, s.first_bare = "rOprNGfwEbeRWgbNEkqO", "n=user,r=rOprNGfwEbeRWgbNEkqO"
fin = s.client_final(b"r=rOprNGfwEbeRWgbNEkqO%hvYDpWUa2RaTCAfuxFIlj)hNlF$k0,s=W22ZaJ0SNY7soEsUEjb6gQ==,i=4096")
check("pgwire: SCRAM matches the RFC 7677 test vector", fin.endswith(b"p=dHzbZapWIk4jUhN+Ute9ytag9zjfMHgsqmmiz7AndVQ="), fin)
c.close()

# ---------------------------------------------------------------- encryption
import store  # noqa: E402

k1 = store.derive_keys(base64.b64encode(os.urandom(32)).decode())
k2 = store.derive_keys(base64.b64encode(os.urandom(32)).decode())
msg = b'{"refresh_token": "1//super-secret"}'
ct = store.encrypt(k1, msg)
check("encryption: round trip", store.decrypt(k1, ct) == msg)
check("encryption: no plaintext in the ciphertext", b"super-secret" not in ct)
for name, bad, key in (("tampered data", ct[:30] + bytes([ct[30] ^ 1]) + ct[31:], k1), ("wrong key", ct, k2)):
    try:
        store.decrypt(key, bad)
        check(f"encryption: {name} refused", False)
    except store.StoreError:
        check(f"encryption: {name} refused (never garbage)", True)

# ---------------------------------------------------------------- the copies
W = tempfile.mkdtemp(prefix="jarvis-h-")
SECRET = base64.b64encode(os.urandom(32)).decode()


class Brain(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self._send({"data": [{"id": "fake"}]})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self._send({"choices": [{"message": {"content": "Orders ship the same day, sir."}, "finish_reason": "stop"}], "usage": {}})

    def _send(self, d):
        b = json.dumps(d).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)


brain = ThreadingHTTPServer(("127.0.0.1", 0), Brain)
threading.Thread(target=brain.serve_forever, daemon=True).start()
BURL = f"http://127.0.0.1:{brain.server_address[1]}/v1"


def free_port():
    s_ = socket.socket(); s_.bind(("127.0.0.1", 0)); p = s_.getsockname()[1]; s_.close(); return p


def make_copy(name, port, sync=1):
    d = os.path.join(W, name)
    os.makedirs(d)
    for f in os.listdir(SRC):
        src = os.path.join(SRC, f)
        if f.endswith(".py") or f in ("bays", "notes", "agent"):
            (shutil.copytree(src, os.path.join(d, f), ignore=shutil.ignore_patterns("__pycache__", "remembered")) if os.path.isdir(src) else shutil.copy(src, os.path.join(d, f)))
    shutil.copytree(os.path.join(SRC, "viewer"), os.path.join(d, "viewer"), ignore=shutil.ignore_patterns("vendor", "graph-data.js"))
    os.makedirs(os.path.join(d, "viewer", "vendor"), exist_ok=True)
    os.makedirs(os.path.join(d, "deploy"), exist_ok=True)
    cfg = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
    for b in cfg["brains"].values():
        b.update(base_url=BURL, api_key="none")
    for p_ in cfg["profiles"].values():
        p_.pop("voice", None); p_.pop("hearing", None)
    cfg.pop("reflex", None)
    cfg["notes_dir"] = "notes"
    cfg["database"] = {"url": URL, "password": PW, "secret_key": SECRET, "instance": name, "public_url": f"http://127.0.0.1:{port}",
                       "lease_seconds": 10, "sync_seconds": sync}
    json.dump(cfg, open(os.path.join(d, "config.json"), "w"), indent=2)
    subprocess.run([sys.executable, "build.py"], cwd=d, capture_output=True, timeout=120)
    return d


def start(d, port):
    env = dict(os.environ, KG_PORT=str(port), KG_HOST="127.0.0.1", PYTHONUNBUFFERED="1")
    log = open(os.path.join(d, "server.log"), "a")
    return subprocess.Popen([sys.executable, "server.py"], cwd=d, env=env, stdout=log, stderr=subprocess.STDOUT)


def get(port, path, timeout=10):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=timeout) as r:
        return json.loads(r.read())


def post(port, path, body, timeout=60):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def wait(fn, secs=30, step=0.5):
    t0 = time.time()
    while time.time() - t0 < secs:
        try:
            v = fn()
            if v:
                return v
        except Exception:  # noqa: BLE001
            pass
        time.sleep(step)
    return None


HP, CP = free_port(), free_port()
hub, pc = make_copy("hub", HP, sync=30), make_copy("pc", CP)   # the hub syncs rarely: only the flush can save the last note
os.makedirs(os.path.join(hub, "data"), exist_ok=True)
json.dump({"refresh_token": "1//hub-google-secret"}, open(os.path.join(hub, "data", "google-token.json"), "w"))
json.dump([{"at": 1, "message": "call Dana"}], open(os.path.join(hub, "data", "schedule.json"), "w"))
open(os.path.join(hub, "data", "junk.tmp"), "w").write("x")
with open(os.path.join(hub, "data", "huge.bin"), "wb") as f:
    f.truncate(26 * 1024 * 1024)
os.makedirs(os.path.join(pc, "notes", "pc-only"), exist_ok=True)
open(os.path.join(pc, "notes", "pc-only", "Sample.md"), "w").write("# stray sample note")

# ---- migration
r = subprocess.run([sys.executable, "migrate_db.py"], cwd=hub, capture_output=True, text=True, timeout=120)
check("migrate: copies and verifies", r.returncode == 0 and "Verified" in r.stdout, r.stdout + r.stderr)
db = pgwire.connect(URL, password=PW)
n_notes = sum(len(fs) for _, _, fs in os.walk(os.path.join(hub, "notes")))
check("migrate: every note is in the database", db.one("select count(*) from files where path like 'notes/%' and not deleted")[0] == n_notes)
row = db.one("select data, encrypted from files where path = 'data/google-token.json'")
check("migrate: secret file encrypted in the database", row and row[1] and b"hub-google-secret" not in row[0], row and row[1])
check("migrate: excludes *.tmp and files over 25 MB",
      not db.one("select count(*) from files where path in ('data/junk.tmp', 'data/huge.bin')")[0])
check("migrate: recorded", db.one("select value from meta where key = 'migrated_at'"))

# ---- the hub becomes active, the pc relays
hp = start(hub, HP)
check("hub: active", wait(lambda: get(HP, "/api/relay").get("active") == "hub", 40), open(os.path.join(hub, "server.log")).read()[-800:])
cp = start(pc, CP)
check("pc: relays to the hub", wait(lambda: get(CP, "/api/relay").get("relay") and get(CP, "/api/relay").get("active") == "hub", 40),
      open(os.path.join(pc, "server.log")).read()[-800:])
check("pc: did not start background jobs", "bays:" not in open(os.path.join(pc, "server.log")).read())
ans = wait(lambda: post(CP, "/chat", {"question": "How fast do orders ship?", "person": "Sam"}), 30)
check("relay: a chat on the pc is answered by the hub", ans and "same day" in (ans.get("answer") or ""), ans)
ts = wait(lambda: get(CP, "/api/transfer/status"), 10) or {}
check("relay: /api/transfer/* is answered by the relay itself (not forwarded)", ts.get("this") == "pc" and ts.get("running_on") == "hub", ts)
st = wait(lambda: get(CP, "/api/integrations"), 20) or {}
check("relay: /api/* goes to the active copy", (st.get("database") or {}).get("instance") == "hub", st.get("database"))

# ---- a write 1 s before the handoff is not lost
rem = post(HP, "/remember", {"text": "Canary Heron says the GPU order ships Friday", "title": "Canary Heron", "person": "Sam"})
check("hub: note written", rem.get("ok"), rem)
time.sleep(1.0)
db.run("update lease set handoff_to = 'pc' where name = 'active'")
hp.wait(timeout=40)
check("handoff: the hub flushes, releases and exits cleanly", hp.returncode == 0, hp.returncode)
check("handoff: the pc takes over", wait(lambda: get(CP, "/api/relay").get("active") == "pc" and not get(CP, "/api/relay").get("relay"), 40),
      open(os.path.join(pc, "server.log")).read()[-800:])
check("handoff: the note written 1 s before is on the pc", os.path.exists(os.path.join(pc, "notes", "remembered", "Canary Heron.md")))
check("handoff: the pc's stray sample note was moved aside, not pushed",
      not os.path.exists(os.path.join(pc, "notes", "pc-only", "Sample.md")) and
      not db.one("select count(*) from files where path like 'notes/pc-only/%'")[0])
check("handoff: the secret file arrived decrypted (and private)",
      json.load(open(os.path.join(pc, "data", "google-token.json"))).get("refresh_token") == "1//hub-google-secret" and
      oct(os.stat(os.path.join(pc, "data", "google-token.json")).st_mode)[-3:] == "600")
check("handoff: the pc's galaxy (rebuilt index) has the note",
      wait(lambda: "Canary Heron" in open(os.path.join(pc, "brain-index.json"), encoding="utf-8").read(), 20))

# ---- tombstones
os.remove(os.path.join(pc, "data", "schedule.json"))
check("sync: a local delete becomes a tombstone", wait(lambda: db.one("select deleted from files where path = 'data/schedule.json'")[0], 15))

# ---- crash: no release, the lease expires, the hub takes over
cp.send_signal(signal.SIGKILL)
cp.wait(timeout=10)
hp = start(hub, HP)
check("crash: the hub waits while the dead pc's lease is still live", wait(lambda: get(HP, "/api/relay").get("relay"), 20))
check("crash: the hub takes over once the lease expires", wait(lambda: get(HP, "/api/relay").get("active") == "hub", 60),
      open(os.path.join(hub, "server.log")).read()[-800:])
check("crash: the hub has the pc's delete", not os.path.exists(os.path.join(hub, "data", "schedule.json")))

# ---- SIGTERM steps down cleanly
hp.send_signal(signal.SIGTERM)
hp.wait(timeout=30)
check("stop: SIGTERM exits 0", hp.returncode == 0, hp.returncode)
check("stop: the lease is released", db.one("select expires < now() from lease where name = 'active'")[0])

# ---- OFFLINE 1: the database dies under the active hub; the hub crashes and restarts while it is still down;
#      the database comes back: the hub kept the lease, keeps its offline changes and pushes them
PGBIN = "/usr/lib/postgresql/16/bin"
try:
    PGDATA = db.one("show data_directory")[0]          # wherever the local test cluster lives
except pgwire.Error:
    PGDATA = ""
can_restart_pg = bool(PGDATA) and os.path.exists(os.path.join(PGBIN, "pg_ctl")) and os.path.exists(START) and not os.environ.get("JARVIS_TEST_PG")


def pg_ctl(*args):
    return subprocess.run(["runuser", "-u", "postgres", "--", os.path.join(PGBIN, "pg_ctl"), "-D", PGDATA, *args],
                          capture_output=True, text=True, timeout=60)


def reopen_db():
    return wait(lambda: pgwire.connect(URL, password=PW, timeout=3), 60)


def note_in_db(dbc, title):
    return dbc.one("select count(*) from files where path = $1 and not deleted", [f"notes/remembered/{title}.md"])[0] == 1


if not can_restart_pg:
    print("WARN skipped offline-at-boot scenario: this test database can't be stopped and started from here")
else:
    hp = start(hub, HP)
    check("offline: hub active before the outage", wait(lambda: get(HP, "/api/relay").get("active") == "hub"
                                                       and not get(HP, "/api/relay").get("relay"), 60),
          open(os.path.join(hub, "server.log")).read()[-800:])
    time.sleep(1.5)
    db.close()
    r = pg_ctl("-m", "fast", "stop")
    check("offline: test database stopped", r.returncode == 0, r.stderr)
    check("offline: the hub notices and keeps running from its own files",
          wait(lambda: get(HP, "/api/relay").get("offline") and get(HP, "/api/relay").get("active") == "hub", 30),
          open(os.path.join(hub, "server.log")).read()[-800:])
    ans = wait(lambda: post(HP, "/chat", {"question": "How fast do orders ship?", "person": "Sam"}), 30)
    check("offline: chats still answered", ans and "same day" in (ans.get("answer") or ""), ans)
    rem = post(HP, "/remember", {"text": "Offline Kestrel was written while the database was down", "title": "Offline Kestrel", "person": "Sam"})
    check("offline: notes still written", rem.get("ok"), rem)
    t0 = time.time()
    st = get(HP, "/api/integrations").get("database") or {}
    check("offline: status answers fast and says offline", time.time() - t0 < 3 and st.get("offline") and st.get("reachable") is False,
          (round(time.time() - t0, 2), st))
    hp.send_signal(signal.SIGKILL)                     # crash while offline
    hp.wait(timeout=10)
    hp = start(hub, HP)
    check("offline: after a crash, the last holder boots ACTIVE while the database is still down",
          wait(lambda: get(HP, "/api/relay").get("offline") and get(HP, "/api/relay").get("active") == "hub", 60),
          open(os.path.join(hub, "server.log")).read()[-1200:])
    check("offline: its offline note survived the crash", os.path.exists(os.path.join(hub, "notes", "remembered", "Offline Kestrel.md")))
    r = subprocess.run(["bash", START], capture_output=True, text=True, timeout=90)   # starts it with its own options
    db = reopen_db()
    check("offline: test database started again", db is not None, r.stderr)
    check("offline: the hub reconnects by itself and keeps the lease",
          wait(lambda: not get(HP, "/api/relay").get("offline") and get(HP, "/api/relay").get("active") == "hub", 60),
          open(os.path.join(hub, "server.log")).read()[-1200:])
    check("offline: the note made offline is pushed to the database", wait(lambda: note_in_db(db, "Offline Kestrel"), 30))
    check("offline: nothing was set aside (nobody took over)", not os.path.isdir(os.path.join(hub, "data", ".sync-conflict")))
    hp.send_signal(signal.SIGTERM)
    hp.wait(timeout=30)
    check("offline: the hub still steps down cleanly afterwards", hp.returncode == 0, hp.returncode)


# ---- OFFLINE 2: the hub loses the database (cut by a proxy), the pc takes over meanwhile; when the hub comes back it
#      keeps its offline change in .sync-conflict (nothing lost), the pc announces it, and the hub steps down
class Cutter:
    """A TCP forwarder in front of the test database that can be cut (close everything, refuse new) and restored."""
    def __init__(self, port):
        self.up, self.pairs, self.target = True, [], ("127.0.0.1", port)
        self.ls = socket.socket(); self.ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ls.bind(("127.0.0.1", 0)); self.ls.listen(32); self.port = self.ls.getsockname()[1]
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            c, _ = self.ls.accept()
            if not self.up:
                c.close(); continue
            try:
                u = socket.create_connection(self.target, timeout=5)
            except OSError:
                c.close(); continue
            self.pairs.append((c, u))
            for a_, b_ in ((c, u), (u, c)):
                threading.Thread(target=self.pipe, args=(a_, b_), daemon=True).start()

    @staticmethod
    def pipe(a_, b_):
        try:
            while True:
                d = a_.recv(65536)
                if not d:
                    break
                b_.sendall(d)
        except OSError:
            pass
        for x in (a_, b_):
            try:
                x.close()
            except OSError:
                pass

    def cut(self):
        self.up = False
        for c, u in self.pairs:
            for x in (c, u):
                try:
                    x.shutdown(socket.SHUT_RDWR); x.close()
                except OSError:
                    pass
        self.pairs = []


cutter = Cutter(P["port"])
hcfg = json.load(open(os.path.join(hub, "config.json")))
hcfg["database"]["url"] = f"postgresql://{P['user']}@127.0.0.1:{cutter.port}/{TEST_DB}"
json.dump(hcfg, open(os.path.join(hub, "config.json"), "w"), indent=2)
hp = start(hub, HP)
check("conflict: hub active (through the cuttable link)",
      wait(lambda: get(HP, "/api/relay").get("active") == "hub" and not get(HP, "/api/relay").get("relay") and not get(HP, "/api/relay").get("offline"), 60),
      open(os.path.join(hub, "server.log")).read()[-800:])
time.sleep(1.5)
epoch_before = db.one("select epoch from lease where name = 'active'")[0]
cutter.cut()
check("conflict: the hub goes offline-active", wait(lambda: get(HP, "/api/relay").get("offline"), 30),
      open(os.path.join(hub, "server.log")).read()[-800:])
rem = post(HP, "/remember", {"text": "Conflict Osprey was written on the hub while the pc had taken over", "title": "Conflict Osprey", "person": "Sam"})
check("conflict: the hub writes a note while cut off", rem.get("ok"), rem)
cp = start(pc, CP)
check("conflict: the pc takes over once the hub's lease runs out",
      wait(lambda: get(CP, "/api/relay").get("active") == "pc" and not get(CP, "/api/relay").get("relay"), 90),
      open(os.path.join(pc, "server.log")).read()[-1200:])
check("conflict: the lease epoch moved on", db.one("select epoch from lease where name = 'active'")[0] > epoch_before)
cutter.up = True
hp.wait(timeout=60)
check("conflict: the hub sees the takeover and steps down (exit 0)", hp.returncode == 0, open(os.path.join(hub, "server.log")).read()[-1200:])
cdir = os.path.join(hub, "data", ".sync-conflict")
kept = [os.path.join(r_, f) for r_, _, fs in os.walk(cdir) for f in fs if f == "Conflict Osprey.md"] if os.path.isdir(cdir) else []
check("conflict: the hub's offline note is kept in data/.sync-conflict/ (nothing lost)",
      kept and "Conflict Osprey" in open(kept[0], encoding="utf-8").read(), kept)
readme = [os.path.join(r_, "README.json") for r_, _, fs in os.walk(cdir) if "README.json" in fs] if os.path.isdir(cdir) else []
check("conflict: README.json lists it", readme and "notes/remembered/Conflict Osprey.md" in json.load(open(readme[0]))["changed"], readme)
check("conflict: the offline note did NOT overwrite the pc's database", not note_in_db(db, "Conflict Osprey"))
check("conflict: recorded in the database for the active copy",
      wait(lambda: db.one("select count(*) from meta where key like 'conflict:hub:%'")[0] >= 1, 20))
cards = wait(lambda: [c_ for c_ in get(CP, "/api/cards?since=0").get("cards", []) if "Changes kept from hub" in c_.get("title", "")], 30)
check("conflict: the active pc raises a card about it", cards, get(CP, "/api/cards?since=0"))
hp = start(hub, HP)
check("conflict: restarted, the hub relays to the pc", wait(lambda: get(HP, "/api/relay").get("relay") and get(HP, "/api/relay").get("active") == "pc", 60),
      open(os.path.join(hub, "server.log")).read()[-800:])
for proc in (hp, cp):
    proc.send_signal(signal.SIGTERM)
for proc in (hp, cp):
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()


# ---- in-process: exclusivity
cfg = {"notes_dir": os.path.join(hub, "notes"), "database": {"url": URL, "password": PW, "secret_key": SECRET, "instance": "solo-a"}}
import tools  # noqa: E402
tools.DATA = os.path.join(hub, "data")
store.init(cfg)
check("lease: one copy acquires", store.try_acquire())
store.S["instance"] = "solo-b"
check("lease: a second copy cannot while it is live", not store.try_acquire())
store.S["instance"] = "solo-a"
store.release()
db.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed   (work: {W})")
sys.exit(0 if all(RESULTS) else 1)
