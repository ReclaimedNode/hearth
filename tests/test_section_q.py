#!/usr/bin/env python3
"""Section Q: the outside door — a request from the internet gets in only with Cloudflare Access's signed token.

A throwaway RSA key stands in for the team's signing key (the real ones are fetched from Cloudflare; this test makes
no connection). Checks: the token check itself (signature, issuer, audience, expiry, algorithm, key id, config); the
real front door (refuses Cloudflare traffic without a token, with a bad one, and when not configured; lets a good one
in; tells the person's Jarvis who signed in and drops Cloudflare's headers and any forged note; the home network works
as before); and the server's own gate in single mode and behind the front door.

    python3 tests/test_section_q.py
"""
import base64
import hashlib
import http.client
import json
import os
import socket
import sys
import tempfile
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:240]})" if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


import access_link as AL  # noqa: E402
import frontdoor as FD  # noqa: E402
import webguard  # noqa: E402

# a test-only signing key (2048-bit RSA, generated for this file; it protects nothing)
N = int(
    "b8537feb59c600af04a0bc5643d3cc62e7e7371bf2d1dd69edb3d8730ec6a43958ae8af56357d5e6b5b54f02e8e4ddb62b18"
    "5f96dc6001d45df1dcfb42355a8328bee33d430da33e36ba124ff3715e1d12c3613fb6e53ec86286537bae14e28982e13660"
    "ac8641d8744eb04fb963177c4b66487b1981173a56baeae71a40e005cd1f796e6214e55312a0bcd088cbe54d3d529a54b27b"
    "1449ae42cc7e74e7800461852f2f23fa9ad19a7214463a8cbc39a935335ca6b9d61edb737d8ae435a72c932385e5c5b2018c"
    "b6ecdcd61926315b3c42f798e316b6a934da21b25aa3deb09f829642415e0dfa2c239558111a5dd5907d88ceab10527e0fa2"
    "11942cc4560d", 16)
D = int(
    "1ea0f15ea03a409ed47c090fa491ab22bc3a357415733e017e18265d681525f0c985a75d8336733ab4f2fdc0140703b8638c"
    "d74570351bd8b80b9a96bdb7b3e49b7eacafdf5682cbb1b85596a7732d1a53a5d7a108b92b278d079913b22792451b5464fe"
    "c76c3fc0c202d955460eeb3622294addf9acf3b923f44758438a882ee5a5420b82fdce7e9fb449afee31a0e7e6f19e7e3537"
    "0c2bce836ad8d87301f36ae25a8f0e73ef2f75d3e10c8a74a94520f8e9fc866455f948653b855a83a84dd55e97dc9790574d"
    "3e6f54ac141df229d04938bed5b498bad812e449a30674c7ca10cc1b9c20e59ce980b9000870096f80eb63b8a9563791812a"
    "ba8648a0b281", 16)
E_PUB = 65537
TEAM, AUD, KID = "testfamily.cloudflareaccess.com", "ab" * 32, "kid-1"
BLOCK = {"team_domain": "https://" + TEAM, "aud": AUD}
NOW = time.time()


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def sign(claims, head=None, n=N, d=D):
    head = head or {"alg": "RS256", "kid": KID, "typ": "JWT"}
    signed = f"{b64(json.dumps(head).encode())}.{b64(json.dumps(claims).encode())}"
    k = (n.bit_length() + 7) // 8
    tail = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(signed.encode()).digest()
    em = b"\x00\x01" + b"\xff" * (k - 3 - len(tail)) + b"\x00" + tail
    return signed + "." + b64(pow(int.from_bytes(em, "big"), d, n).to_bytes(k, "big"))


def claims(**over):
    c = {"iss": "https://" + TEAM, "aud": [AUD], "email": "sam@example.com", "exp": NOW + 3600, "iat": NOW - 5, "nbf": NOW - 5,
         "type": "app", "sub": "u-1"}
    c.update(over)
    return c


FETCHES = []


def fake_fetch(team):
    FETCHES.append(team)
    return {KID: (N, E_PUB)} if team == TEAM else {}


AL._fetch_keys = fake_fetch          # the team's published keys, without the network
GOOD = sign(claims())

# ---------------------------------------------------------------- 1. the token check
check("a token signed by the team for this application is accepted", AL.verify(GOOD, BLOCK) == ("sam@example.com", None), AL.verify(GOOD, BLOCK))
check("the signing keys are fetched once and kept", FETCHES == [TEAM] and AL.verify(sign(claims(sub="u-2")), BLOCK)[0] and FETCHES == [TEAM], FETCHES)
check("no token is refused", AL.verify("", BLOCK)[0] is None and AL.verify(None, BLOCK)[0] is None)
check("garbage is refused", all(AL.verify(t, BLOCK)[0] is None for t in ("x", "a.b", "a.b.c", "....", GOOD + "x" * 20000)))
h, p, s = GOOD.split(".")
flipped = f"{h}.{b64(json.dumps(claims(email='mallory@example.com')).encode())}.{s}"
check("a token whose contents were changed after signing is refused", AL.verify(flipped, BLOCK)[0] is None)
check("another application's token (wrong audience) is refused", AL.verify(sign(claims(aud=["cd" * 32])), BLOCK)[0] is None)
check("another team's token (wrong issuer) is refused", AL.verify(sign(claims(iss="https://evil.cloudflareaccess.com")), BLOCK)[0] is None)
check("an expired sign-in is refused", AL.verify(sign(claims(exp=NOW - 600)), BLOCK)[0] is None)
check("a token from the future is refused", AL.verify(sign(claims(nbf=NOW + 900, iat=NOW + 900)), BLOCK)[0] is None)
check("a token without an expiry is refused", AL.verify(sign({k: v for k, v in claims().items() if k != "exp"}), BLOCK)[0] is None)
none_tok = f"{b64(json.dumps({'alg': 'none', 'kid': KID}).encode())}.{p}."
check("an unsigned token (alg none) is refused", AL.verify(none_tok, BLOCK)[0] is None)
check("an HS256 token is refused", AL.verify(sign(claims(), head={"alg": "HS256", "kid": KID}), BLOCK)[0] is None)
before = len(FETCHES)
unknown = [AL.verify(sign(claims(sub=f"x{i}"), head={"alg": "RS256", "kid": f"made-up-{i}"}), BLOCK)[0] for i in range(5)]
check("a made-up key id is refused and cannot make Jarvis fetch keys over and over", unknown == [None] * 5 and len(FETCHES) - before <= 1,
      (unknown, len(FETCHES) - before))


def at_once(kids, fetch, forget=False):
    """Requests that arrive in the same moment, one for each key id: (who got in, how often the keys were fetched, how long it took)."""
    if forget:
        AL._KEYS.clear()                                    # as after a restart
    else:
        AL._KEYS[TEAM]["t"] -= AL.REFETCH_MIN + 1           # the last fetch was a while ago
    AL._SEEN.clear()
    AL._fetch_keys, n, got, start = fetch, len(FETCHES), [None] * len(kids), threading.Barrier(len(kids))
    toks = [sign(claims(sub=f"at-once-{i}"), head={"alg": "RS256", "kid": k}) for i, k in enumerate(kids)]

    def one(i):
        start.wait()
        got[i] = AL.verify(toks[i], BLOCK)[0]
    ts, t0 = [threading.Thread(target=one, args=(i,), daemon=True) for i in range(len(kids))], time.time()
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    AL._fetch_keys = fake_fetch
    return got, len(FETCHES) - n, time.time() - t0


def slowly(keys):
    def fetch(team):
        FETCHES.append(team)
        time.sleep(0.3)
        if keys is None:
            raise OSError("no way out")
        return keys
    return fetch


ME = "sam@example.com"
r = at_once([KID] * 5, slowly({KID: (N, E_PUB)}), forget=True)
check("after a restart, requests that arrive together all wait for the keys and get in, with one fetch", r[0] == [ME] * 5 and r[1] == 1, r)
r = at_once([KID + "-new"] * 5, slowly({KID: (N, E_PUB), KID + "-new": (N, E_PUB)}))
check("the same when Cloudflare has changed its signing key", r[0] == [ME] * 5 and r[1] == 1, r)
r = at_once([KID, "made-up"] * 3, slowly({KID: (N, E_PUB)}), forget=True)
check("somebody with a made-up key who waits along still doesn't get in", r[0] == [ME, None] * 3 and r[1] == 1, r)
r = at_once(["made-up"] * 5, slowly(None), forget=True)
check("when Cloudflare can't be reached, nobody gets in and nobody is left waiting", r[0] == [None] * 5 and r[1] == 1 and r[2] < 5 and not AL._COMING, r)
AL._KEYS.clear()

check("the signature is checked with the full padding (a short signature is refused)",
      AL.verify(f"{h}.{p}.{b64(b'\\x01' * 64)}", BLOCK)[0] is None)
check("not configured means refused, even with a perfectly good token", AL.verify(GOOD, None)[0] is None and AL.verify(GOOD, {})[0] is None)
check("a team domain that isn't Cloudflare Access is not accepted as config",
      AL.settings({"team_domain": "evil.example.com", "aud": AUD}) is None and AL.settings({"team_domain": TEAM, "aud": "short"}) is None
      and AL.settings(BLOCK) == (TEAM, AUD) and AL.problems({"team_domain": "x", "aud": "y"}) and not AL.problems(BLOCK) and not AL.problems(None))
check("the visitor's address must be an address", AL.visitor_ip({"CF-Connecting-IP": "203.0.113.9"}) == "203.0.113.9"
      and AL.visitor_ip({"CF-Connecting-IP": "203.0.113.9, 10.0.0.1"}) is None and AL.visitor_ip({}) is None)
check("a weak key is never trusted", not AL._rsa_sha256_ok(3233, 17, b"x", b"\x00\x01"))

# ---------------------------------------------------------------- 2. the real front door, with a stand-in Jarvis behind it
SEEN = []


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        SEEN.append({k.lower(): v for k, v in self.headers.items()})
        body = b"{}"
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", "2")
        self.end_headers(); self.wfile.write(body)


stub_port, door_port = free_port(), free_port()
stub = ThreadingHTTPServer(("127.0.0.1", stub_port), Stub); stub.daemon_threads = True
threading.Thread(target=stub.serve_forever, daemon=True).start()
WORK = tempfile.mkdtemp(prefix="jarvis-q-")
fj = os.path.join(WORK, "family.json")
json.dump({"family": "Testfamily", "public_name": "jarvis.test.lan", "host": "127.0.0.1", "port": door_port,
           "trusted_proxies": ["127.0.0.1"], "cloudflare_access": BLOCK,
           "members": [{"id": "sam", "name": "Sam", "role": "adult", "port": stub_port, "secret": "door-secret-1"}]}, open(fj, "w"))
cfg = FD.load_cfg(fj)
store = FD.Store(cfg, fj)
store.set_password("sam", FD.hash_secret("correct horse battery"), "test")
door = webguard.Server(("127.0.0.1", door_port), FD.Door); door.daemon_threads = True
door.cfg, door.store = cfg, store
threading.Thread(target=door.serve_forever, daemon=True).start()


def req(method, path, headers=None, body=None, port=None):
    h = {"Host": "jarvis.test.lan", "Accept": "application/json"}
    h.update(headers or {})
    c = http.client.HTTPConnection("127.0.0.1", port or door_port, timeout=20)
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
    r = c.getresponse()
    out = (r.status, dict((k.lower(), v) for k, v in r.getheaders()), r.read())
    c.close()
    return out


CF = {"CF-Connecting-IP": "203.0.113.9", "CF-Ray": "8abc-ORD", "X-Real-IP": "203.0.113.9", "X-Forwarded-Proto": "https"}
check("the home network reaches the sign-in page as before", req("GET", "/login", {"X-Real-IP": "192.168.1.50"})[0] == 200)
check("an outside address without Cloudflare is still refused", req("GET", "/login", {"X-Real-IP": "203.0.113.9"})[0] == 403)
check("through Cloudflare with no token: refused", req("GET", "/login", CF)[0] == 403)
check("through Cloudflare with a bad token: refused", req("GET", "/login", dict(CF, **{"Cf-Access-Jwt-Assertion": flipped}))[0] == 403)
check("through Cloudflare with an expired token: refused",
      req("GET", "/login", dict(CF, **{"Cf-Access-Jwt-Assertion": sign(claims(exp=NOW - 600))}))[0] == 403)
check("a forged 'already checked' note from a client opens nothing", req("GET", "/login", dict(CF, **{"X-Jarvis-Access": "sam@example.com"}))[0] == 403)
ok = req("GET", "/login", dict(CF, **{"Cf-Access-Jwt-Assertion": GOOD}))
check("through Cloudflare with the team's token: the sign-in page", ok[0] == 200, ok[0])
check("https replies tell the browser to stay on https", "max-age" in ok[1].get("strict-transport-security", ""), ok[1])
r = req("POST", "/frontdoor/api/login", dict(CF, **{"Cf-Access-Jwt-Assertion": GOOD, "Origin": "https://jarvis.test.lan",
                                                     "Content-Type": "application/json"}),
        {"name": "Sam", "password": "correct horse battery"})
cookie = (r[1].get("set-cookie") or "").split(";")[0]
check("Cloudflare's sign-in does not replace Jarvis's own: the passphrase is still asked, the cookie is Secure",
      r[0] == 200 and cookie.startswith("jv_s=") and "Secure" in r[1].get("set-cookie", ""), r[:2])
check("past Cloudflare but not signed in to Jarvis: nothing behind the door answers",
      req("GET", "/api/status", dict(CF, **{"Cf-Access-Jwt-Assertion": GOOD}))[0] == 401 and not SEEN)
r = req("GET", "/api/status", dict(CF, **{"Cf-Access-Jwt-Assertion": GOOD, "Cookie": cookie, "X-Jarvis-Access": "forged@example.com"}))
got = SEEN[-1] if SEEN else {}
check("signed in at both: the person's Jarvis answers", r[0] == 200 and len(SEEN) == 1, r[0])
check("the person's Jarvis is told who passed Cloudflare Access (the door's word, not the client's)",
      got.get("x-jarvis-access") == "sam@example.com" and got.get("x-jarvis-door") == "door-secret-1", got)
check("Cloudflare's own headers and the token stop at the door", not [k for k in got if k.startswith("cf-") or k == "true-client-ip"], sorted(got))
check("the person's Jarvis sees the visitor's real address", got.get("x-real-ip") == "203.0.113.9", got.get("x-real-ip"))
r = req("GET", "/api/status", {"X-Real-IP": "192.168.1.50", "Cookie": cookie, "X-Jarvis-Access": "forged@example.com"})
got = SEEN[-1]
check("from the home network no Access note is passed on, forged or not", r[0] == 200 and "x-jarvis-access" not in got, got)
door.cfg = dict(cfg, cloudflare_access=None)
check("with cloudflare_access not configured, a good token opens nothing (the old LAN-only rule)",
      req("GET", "/login", dict(CF, **{"Cf-Access-Jwt-Assertion": GOOD}))[0] == 403)
door.cfg = cfg

# ---------------------------------------------------------------- 3. the server's own gate
import server as SV  # noqa: E402


def gate(headers, srv, peer="192.168.1.206"):
    hd = SV.Handler.__new__(SV.Handler)
    hd.headers = http.client.HTTPMessage()
    for k, v in headers.items():
        hd.headers[k] = v
    hd.client_address = (peer, 5555)
    hd.server = types.SimpleNamespace(cfg={"server": srv, "database": {}})
    said = []
    hd.send_error = lambda code, msg=None, *a: said.append((code, msg))
    return hd.guard_client(), said, hd


SINGLE = {"trusted_proxies": ["192.168.1.206"], "public_name": "jarvis.test.lan", "cloudflare_access": BLOCK}
base = {"Host": "jarvis.test.lan"}
check("single mode: the home network through NPMPlus is let in", gate(dict(base, **{"X-Real-IP": "192.168.1.50"}), SINGLE)[0])
check("single mode: an outside address without Cloudflare is refused", not gate(dict(base, **{"X-Real-IP": "203.0.113.9"}), SINGLE)[0])
check("single mode: through Cloudflare without a token is refused", not gate(dict(base, **CF), SINGLE)[0])
g = gate(dict(base, **CF, **{"Cf-Access-Jwt-Assertion": GOOD}), SINGLE)
check("single mode: through Cloudflare with the team's token is let in, with the visitor's address",
      g[0] and g[2].real_client()[0] == "203.0.113.9" and g[2].via_access() == "sam@example.com", g[1])
check("single mode: a forged door note opens nothing", not gate(dict(base, **CF, **{"X-Jarvis-Access": "sam@example.com"}), SINGLE)[0]
      and not gate(dict(base, **{"X-Real-IP": "203.0.113.9", "X-Jarvis-Access": "sam@example.com"}), SINGLE)[0])
check("single mode: Cloudflare headers sent straight to the server (not through NPMPlus) change nothing",
      not gate(dict(base, **CF, **{"Cf-Access-Jwt-Assertion": GOOD}), SINGLE, peer="203.0.113.77")[0])
g = gate(dict(base, **CF, **{"Cf-Access-Jwt-Assertion": GOOD}), {"trusted_proxies": ["192.168.1.206"], "public_name": "jarvis.test.lan"})
check("single mode, not configured: Cloudflare traffic is refused as before", not g[0] and "LAN-only" in str(g[1]), g[1])
# 2.1.3: something in between on the hub itself (the installer's own Cloudflare tunnel and Tailscale choices), and proxies nobody mentioned
TS = {"trusted_proxies": ["127.0.0.1"], "public_name": "hearth.tail1234.ts.net"}
tb, PHONE = {"Host": "hearth.tail1234.ts.net"}, {"X-Forwarded-For": "100.101.2.3", "Tailscale-User-Login": "sam@example.com"}
check("Tailscale chosen: the household's own devices are let in, straight or through tailscale serve",
      gate(dict(tb, **PHONE), TS, peer="127.0.0.1")[0] and gate(tb, TS, peer="100.101.2.3")[0] and gate(dict(tb, **{"X-Forwarded-For": "fd7a:115c:a1e0::5"}), TS, peer="127.0.0.1")[0])
check("... everybody else is not: Funnel's visitors, also when they claim to be at home; numbers just outside Tailscale's",
      not any(gate(dict(tb, **h), TS, peer="127.0.0.1")[0] for h in ({"X-Forwarded-For": "8.8.8.8"}, {"X-Forwarded-For": "8.8.8.8", "X-Real-IP": "192.168.1.5"},
              {"X-Forwarded-For": "192.168.1.5, 8.8.8.8"}, {"X-Forwarded-For": "100.128.0.1"}, {"X-Forwarded-For": "100.63.255.255"}, {"X-Forwarded-For": "nonsense"})))
check("Tailscale not chosen: the same numbers stay outside", not gate(dict(base, **PHONE), SINGLE, peer="127.0.0.1")[0] and not gate(base, SINGLE, peer="100.101.2.3")[0]
      and not gate(dict(base, **PHONE), dict(SINGLE, public_name="evil.ts.net.example.com"), peer="127.0.0.1")[0])
LOCAL = {"public_name": "jarvis.test.lan"}
check("a tunnel on the hub itself: Cloudflare's visitors need the token there too", not gate(dict(base, **CF), LOCAL, peer="127.0.0.1")[0]
      and gate(dict(base, **CF, **{"Cf-Access-Jwt-Assertion": GOOD}), dict(LOCAL, cloudflare_access=BLOCK), peer="127.0.0.1")[0])
check("a web proxy nobody told the hub about can keep somebody out, never let somebody in", not gate(dict(base, **{"X-Forwarded-For": "203.0.113.9"}), LOCAL, peer="192.168.1.77")[0]
      and not gate(dict(base, **CF), LOCAL, peer="192.168.1.77")[0] and not gate(dict(base, **{"X-Forwarded-For": "192.168.1.5"}), LOCAL, peer="203.0.113.9")[0]
      and gate(dict(base, **{"X-Forwarded-For": "192.168.1.5"}), LOCAL, peer="192.168.1.77")[0] and gate(base, LOCAL, peer="192.168.1.77")[0] and gate(base, LOCAL, peer="127.0.0.1")[0])
saved = dict(cfg)
cfg.update(trusted_proxies=[], public_name="hearth.tail1234.ts.net")            # what family_setup.py writes when the proxy runs on the hub
ts = dict(PHONE, Host="hearth.tail1234.ts.net")
check("the same at a family's front door", req("GET", "/login", ts)[0] == 200 and req("GET", "/login", {"X-Forwarded-For": "8.8.8.8"})[0] == 403 and req("GET", "/login", dict(CF))[0] == 403
      and req("GET", "/login", {})[0] == 200 and req("GET", "/login", dict(CF, **{"Cf-Access-Jwt-Assertion": GOOD}))[0] == 200)
cfg.clear()
cfg.update(saved)
MEMBER = {"trusted_proxies": ["127.0.0.1"], "door_secret": "door-secret-1"}
m = {"X-Jarvis-Door": "door-secret-1", "X-Real-IP": "203.0.113.9"}
check("behind the front door: an outside address the door vouched for is let in",
      gate(dict(m, **{"X-Jarvis-Access": "sam@example.com"}), MEMBER, peer="127.0.0.1")[0])
check("behind the front door: an outside address with no note from the door is refused", not gate(m, MEMBER, peer="127.0.0.1")[0])
check("behind the front door: the note without the door's secret is worth nothing",
      not gate({"X-Real-IP": "203.0.113.9", "X-Jarvis-Access": "sam@example.com", "X-Jarvis-Door": "wrong"}, MEMBER, peer="127.0.0.1")[0])
check("behind the front door: a Tailscale phone is let in where Tailscale was chosen", gate({"X-Jarvis-Door": "door-secret-1", "X-Real-IP": "100.101.2.3", "X-Forwarded-For": "100.101.2.3"},
      dict(MEMBER, public_name="hearth.tail1234.ts.net"), peer="127.0.0.1")[0] and not gate({"X-Jarvis-Door": "door-secret-1", "X-Real-IP": "100.101.2.3"}, MEMBER, peer="127.0.0.1")[0])
check("behind the front door: the home network is let in as before", gate(dict(m, **{"X-Real-IP": "192.168.1.50"}), MEMBER, peer="127.0.0.1")[0])

# ---------------------------------------------------------------- 4. the setup prompt (setup_outside.py)
import subprocess  # noqa: E402
import setup_outside as SO  # noqa: E402

check("the team name is accepted short, full, or as an address",
      SO.team_domain("TestFamily") == TEAM and SO.team_domain(TEAM) == TEAM and SO.team_domain("https://" + TEAM + "/") == TEAM)
check("a team name that isn't one is refused", SO.team_domain("evil.example.com") is None and SO.team_domain("") is None
      and SO.team_domain("a b") is None)
check("the AUD tag is checked before it is saved", SO.aud_tag(" " + AUD.upper() + " ") == AUD and SO.aud_tag("not-a-tag") is None
      and SO.aud_tag("") is None)
c = {"server": {"port": 4700, "trusted_proxies": ["192.168.1.206"]}, "notes_dir": "notes"}
check("the setting lands inside \"server\" and nothing else moves",
      SO.apply(c, TEAM, AUD) and c == {"server": {"port": 4700, "trusted_proxies": ["192.168.1.206"],
                                                  "cloudflare_access": {"team_domain": TEAM, "aud": AUD}}, "notes_dir": "notes"}
      and AL.settings(c["server"]["cloudflare_access"]) == (TEAM, AUD) and not SO.apply(c, TEAM, AUD))
check("--off takes it out again", SO.apply(c, None, None) and "cloudflare_access" not in c["server"])
cj, fj2 = os.path.join(WORK, "config.json"), os.path.join(WORK, "family2.json")
json.dump({"server": {"port": 4701, "door_secret": "x", "public_name": "jarvis.test.lan"}, "people": ["Sam"]}, open(cj, "w"))
json.dump({"family": "Testfamily", "members": []}, open(fj2, "w"))
os.chmod(cj, 0o640)
env = dict(os.environ, JARVIS_CONFIG=cj, JARVIS_FAMILY=fj2)


def run(*a):
    r = subprocess.run([sys.executable, os.path.join(SRC, "setup_outside.py"), *a], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


rc, out = run("--team", "testfamily", "--aud", AUD)
saved, fam2 = json.load(open(cj)), json.load(open(fj2))
check("one command sets it in config.json and hands it to the front door",
      rc == 0 and saved["server"]["cloudflare_access"] == {"team_domain": TEAM, "aud": AUD} == fam2.get("cloudflare_access")
      and saved["people"] == ["Sam"] and saved["server"]["door_secret"] == "x", out)
check("config.json keeps its permissions and a backup is made first",
      (os.stat(cj).st_mode & 0o777) == 0o640 and any(f.startswith("config.backup-outside-") for f in os.listdir(WORK)), os.listdir(WORK))
rc, out = run("--team", "testfamily", "--aud", "oops")
check("a wrong value is refused and nothing is written", rc == 2 and json.load(open(cj)) == saved, out)
check("--show says what is set", "OPEN" in run("--show")[1] and TEAM in run("--show")[1])
check("without a terminal it asks nothing and changes nothing", run()[0] == 2 and json.load(open(cj)) == saved)
rc, out = run("--off")
check("--off closes the door in both files", rc == 0 and "cloudflare_access" not in json.load(open(cj))["server"]
      and "cloudflare_access" not in json.load(open(fj2)) and "closed" in run("--show")[1], out)

door.shutdown(); stub.shutdown()
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
