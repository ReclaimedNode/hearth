#!/usr/bin/env python3
"""CLOUDFLARE ACCESS: the one way a request from the internet is let in.

    phone on cellular -> Cloudflare (its own sign-in: Cloudflare Access) -> NPMPlus -> Jarvis

Jarvis is LAN-only. A request that arrives through Cloudflare is refused unless BOTH are true:
  * config names your Access application ("cloudflare_access": {"team_domain": ..., "aud": ...}), and
  * the request carries Cloudflare's signed token for that application (the Cf-Access-Jwt-Assertion header), with a
    good RS256 signature from your team's own keys, the right issuer and audience, and not expired.
Being routed through Cloudflare proves nothing (anyone can put their own Cloudflare account in front of your address);
the signed token proves the person passed YOUR sign-in. Anything unreadable, unsigned, expired or for another
application is refused, and so is every Cloudflare request when this is not configured.

Config (single mode: config.json "server"; family mode: family.json, top level):
    "cloudflare_access": {"team_domain": "yourteam.cloudflareaccess.com", "aud": "<the application's AUD tag>"}

The signing keys are fetched from https://<team_domain>/cdn-cgi/access/certs through languard.open_cloud (logged as
CLOUD), kept for an hour, and fetched again (at most once a minute) when a token names a key we don't have: Cloudflare
rotates them. Standard library only: RS256 is checked here with plain integer arithmetic.
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import re
import threading
import time
import urllib.request

import languard

TOKEN_HEADER = "Cf-Access-Jwt-Assertion"
CF_HEADERS = ("CF-Connecting-IP", "CF-Ray", "CF-IPCountry", "True-Client-IP")
# headers the front door never passes on from a client: Cloudflare's, and its own note to the person's Jarvis
STRIP_PREFIXES = ("cf-",)
STRIP_HEADERS = ("true-client-ip", "x-jarvis-access")
KEY_TTL = 3600                               # keep the team's signing keys this long
REFETCH_MIN = 60                             # an unknown key id triggers a new fetch at most this often
LEEWAY = 60                                  # seconds of clock difference allowed on exp / nbf
MAX_TOKEN = 16 * 1024
_SHA256_DIGESTINFO = bytes.fromhex("3031300d060960864801650304020105000420")
_TEAM_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}\.cloudflareaccess\.com$")
_AUD_RE = re.compile(r"^[0-9a-f]{32,128}$")
_LOCK = threading.Lock()
_KEYS = {}                                   # team -> {"t": fetched at, "keys": {kid: (n, e)}}
_COMING = {}                                 # team -> an Event while somebody is fetching: the others wait for that answer
_SEEN = {}                                   # sha256(token + team + aud) -> (exp, who): a checked token is not re-checked


def settings(block):
    """(team host, aud) from a "cloudflare_access" config block, or None when it is absent or not usable."""
    if not isinstance(block, dict):
        return None
    team = str(block.get("team_domain") or "").strip().lower()
    team = re.sub(r"^https://", "", team).rstrip("/")
    aud = str(block.get("aud") or "").strip().lower()
    if not _TEAM_RE.match(team) or not _AUD_RE.match(aud):
        return None
    return team, aud


def problems(block):
    """Plain words for preflight and the setup checklist: [] when the block is absent (off) or usable."""
    if not block:
        return []
    if not isinstance(block, dict):
        return ["cloudflare_access must be an object with team_domain and aud"]
    out = []
    team = re.sub(r"^https://", "", str(block.get("team_domain") or "").strip().lower()).rstrip("/")
    if not _TEAM_RE.match(team):
        out.append("cloudflare_access.team_domain must look like yourteam.cloudflareaccess.com")
    if not _AUD_RE.match(str(block.get("aud") or "").strip().lower()):
        out.append("cloudflare_access.aud must be the application's AUD tag (a long hex string)")
    return out


def came_through_cloudflare(headers):
    return any(headers.get(h) for h in CF_HEADERS)


# ---------------------------------------------------------------- who is asking, when something stands in between (2.1.3)
_TAILNET = ipaddress.ip_network("100.64.0.0/10")              # (Tailscale's IPv6 addresses are private ones and count as home already)


def allowed(ip, public_name=""):
    """May this address use the hub without Cloudflare Access? The home network's may. A Tailscale address may on a hub whose own name is a Tailscale
    one (NAME.TAILNET.ts.net, what the installer's Tailscale choice sets): then those are the household's own devices, signed in to its own tailnet.
    Anywhere else the same numbers can be a phone company's customers, so there they stay outside."""
    if languard.client_allowed(ip):
        return True
    try:
        return str(public_name or "").strip().lower().rstrip(".").endswith(".ts.net") and ipaddress.ip_address(ip) in _TAILNET
    except ValueError:
        return False


def on_this_machine(peer):
    try:
        return ipaddress.ip_address(peer).is_loopback
    except ValueError:
        return False


def may_vouch(peer, proxies):
    """May this machine say who is asking? A configured web proxy may, and so may one that runs on the hub itself (2.1.3: its own Cloudflare tunnel or
    `tailscale serve`; before, a family's front door took everybody they passed on for somebody at home)."""
    return peer in set(proxies or []) or on_this_machine(peer)


UNKNOWN_PROXY = "it came through Cloudflare by way of {peer}, which is not set as your web proxy (server.trusted_proxies)"


_FOR = re.compile(r'(?:^|;)\s*for\s*=\s*("[^"]*"|[^;,\s]*)', re.I)
_SIGNS = ("Forwarded", "Via", "X-Forwarded-Host", "X-Forwarded-Server", "X-Forwarded-Proto")      # a proxy wrote these, whether or not it says for whom


def _forwarded_for(headers):
    """The visitor in the standard "Forwarded" header (RFC 7239), which some proxies write in place of X-Forwarded-For: the last entry's for=,
    without quotes, brackets and port. "" when the header is not there or names nobody."""
    lines = headers.get_all("Forwarded") if hasattr(headers, "get_all") else [headers.get("Forwarded")]
    last = ",".join(str(x) for x in lines or [] if x).split(",")[-1]
    m = _FOR.search(last)
    if not m:
        return ""
    who = m.group(1).strip().strip('"').strip()
    if who.startswith("["):
        return who[1:].split("]")[0]
    return who.rsplit(":", 1)[0] if who.count(":") == 1 else who


def passed_on(headers):
    """The visitor's address as whatever passed the request on wrote it: X-Real-IP, the last one in X-Forwarded-For (the ones before it are whatever
    the visitor claimed), and the last one in Forwarded (audit 2)."""
    out = [str(headers.get("X-Real-IP") or "").strip()]
    if hasattr(headers, "get_all"):
        out.append(",".join(headers.get_all("X-Forwarded-For") or []).split(",")[-1].strip())
    else:
        out.append(str(headers.get("X-Forwarded-For") or "").split(",")[-1].strip())
    out.append(_forwarded_for(headers))
    return [x for x in out if x]


NOT_SAID = "unknown"                               # no address: nobody at home, so the door stays shut


def real_ip(peer, headers, proxies=(), public_name=""):
    """The address to judge a request by (one that did not come through Cloudflare).

    * from a configured proxy, or from this very machine (tailscale serve, cloudflared or a web proxy running on the hub): the visitor it names;
    * from any other machine: that machine. What it says about somebody else is not believed, with one exception: when it names somebody from
      OUTSIDE. Nobody claims that to get in; it is a web proxy that nobody told the hub about.
    * two headers that disagree: the outsider counts. A proxy may set only one of them and hand on the other as the visitor sent it.
    * passed on by a proxy that may vouch, which does not say for whom (audit 2: only "Via", or "Forwarded" without for=): nobody known, so not
      somebody at home. Before, such a request counted as the proxy's own machine, and through a proxy on the hub that is everybody."""
    named = passed_on(headers)
    outsider = next((x for x in named if not allowed(x, public_name)), None)
    if outsider:
        return outsider
    if may_vouch(peer, proxies):
        return named[0] if named else NOT_SAID if any(headers.get(h) for h in _SIGNS) else peer
    return peer


def visitor_ip(headers):
    """The visitor's address as Cloudflare reports it, or None if it isn't an address."""
    raw = str(headers.get("CF-Connecting-IP") or "").strip()
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        return None


def passes_on(header_name):
    """False for a request header the front door must not pass to a person's Jarvis."""
    h = header_name.lower()
    return not (h.startswith(STRIP_PREFIXES) or h in STRIP_HEADERS)


def _b64(part):
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _fetch_keys(team):
    req = urllib.request.Request(f"https://{team}/cdn-cgi/access/certs", headers={"Accept": "application/json"})
    with languard.open_cloud(req, 10, "cloud: cloudflare access signing keys") as r:
        data = json.loads(r.read(256 * 1024))
    keys = {}
    for k in data.get("keys") or []:
        if k.get("kty") == "RSA" and k.get("kid") and k.get("n") and k.get("e"):
            keys[str(k["kid"])] = (int.from_bytes(_b64(k["n"]), "big"), int.from_bytes(_b64(k["e"]), "big"))
    return keys


def _key(team, kid):
    now = time.time()
    with _LOCK:
        have = _KEYS.get(team)
        if have and kid in have["keys"] and now - have["t"] < KEY_TTL:
            return have["keys"][kid]
        coming = _COMING.get(team)
        if not coming:
            if have and now - have["t"] < REFETCH_MIN:      # asked a moment ago: a made-up key id can't make us hammer Cloudflare
                return have["keys"].get(kid)
            _KEYS[team] = {"t": now, "keys": dict(have["keys"]) if have else {}}   # claim this fetch
            _COMING[team] = threading.Event()
    if coming:                                              # an app that opens asks several things at once: they were refused as strangers after a restart
        coming.wait(12)
        with _LOCK:
            return _KEYS[team]["keys"].get(kid)
    keys = None
    try:
        keys = _fetch_keys(team)
    except Exception as e:  # noqa: BLE001 - no keys means no entry, never a crash
        print(f"[access] could not fetch the signing keys of {team}: {e.__class__.__name__}: {e}", flush=True)
    finally:
        with _LOCK:
            if keys is not None:
                _KEYS[team] = {"t": now, "keys": keys}
            _COMING.pop(team).set()
    with _LOCK:
        return _KEYS[team]["keys"].get(kid)


def _rsa_sha256_ok(n, e, signed, sig):
    """RSASSA-PKCS1-v1_5 with SHA-256: rebuild the padded digest and compare all of it."""
    k = (n.bit_length() + 7) // 8
    if n.bit_length() < 2048 or e < 3 or e % 2 == 0 or len(sig) != k:
        return False
    s = int.from_bytes(sig, "big")
    if s >= n:
        return False
    got = pow(s, e, n).to_bytes(k, "big")
    tail = _SHA256_DIGESTINFO + hashlib.sha256(signed).digest()
    want = b"\x00\x01" + b"\xff" * (k - 3 - len(tail)) + b"\x00" + tail
    return hmac.compare_digest(got, want)


def verify(token, block, now=None):
    """(who, None) for a token Cloudflare Access signed for this application; (None, why) for anything else.
    who is the signed-in email (or a service token's name)."""
    cfg = settings(block)
    if not cfg:
        return None, "Cloudflare Access is not set up in this Jarvis's config"
    team, aud = cfg
    token = str(token or "").strip()
    if not token or len(token) > MAX_TOKEN:
        return None, "no Cloudflare Access token on the request"
    now = time.time() if now is None else now
    memo = hashlib.sha256(f"{team}\n{aud}\n{token}".encode()).hexdigest()
    with _LOCK:
        seen = _SEEN.get(memo)
        if seen and seen[0] > now:
            return seen[1], None
    try:
        h64, p64, s64 = token.split(".")
        head, claims, sig = json.loads(_b64(h64)), json.loads(_b64(p64)), _b64(s64)
        if not isinstance(head, dict) or not isinstance(claims, dict):
            raise ValueError("not objects")
    except (ValueError, TypeError):
        return None, "the Cloudflare Access token is not readable"
    if head.get("alg") != "RS256" or not head.get("kid"):
        return None, "the Cloudflare Access token is not RS256-signed"
    key = _key(team, str(head["kid"]))
    if not key:
        return None, "the Cloudflare Access token is signed with a key this team does not publish"
    if not _rsa_sha256_ok(key[0], key[1], f"{h64}.{p64}".encode(), sig):
        return None, "the Cloudflare Access token's signature is wrong"
    if claims.get("iss") != f"https://{team}":
        return None, "the Cloudflare Access token is from another team"
    auds = claims.get("aud")
    auds = auds if isinstance(auds, list) else [auds]
    if aud not in [str(a).lower() for a in auds if a]:
        return None, "the Cloudflare Access token is for another application"
    try:
        exp = float(claims.get("exp"))
        nbf = float(claims.get("nbf") if claims.get("nbf") is not None else claims.get("iat") or 0)
    except (TypeError, ValueError):
        return None, "the Cloudflare Access token has no expiry"
    if exp + LEEWAY < now:
        return None, "the Cloudflare Access sign-in has expired"
    if nbf - LEEWAY > now:
        return None, "the Cloudflare Access token is not valid yet"
    who = str(claims.get("email") or claims.get("common_name") or claims.get("sub") or "access")[:200]
    who = re.sub(r"[^\x21-\x7e]", "", who) or "access"          # it travels in a header: printable ASCII only
    with _LOCK:
        for k in [k for k, v in _SEEN.items() if v[0] <= now]:
            del _SEEN[k]
        if len(_SEEN) < 5000:
            _SEEN[memo] = (exp, who)
    return who, None


def check(headers, block):
    """For a request that came through Cloudflare: (who, None) if it carries a good token, else (None, why)."""
    if not settings(block):
        return None, "arrived through Cloudflare: Jarvis is LAN-only (set cloudflare_access to allow your own sign-in)"
    who, why = verify(headers.get(TOKEN_HEADER), block)
    if not who:
        return None, "arrived through Cloudflare without your sign-in: " + why
    return who, None
