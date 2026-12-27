#!/usr/bin/env python3
"""APPLE PUSH: one notification to one iPhone running the Jarvis app, through Apple's push service (APNs).

    Jarvis -> api.push.apple.com (or api.sandbox.push.apple.com for a development build) -> the phone

Off until config names your own Apple developer key ("app": {"apns": {...}}, see deploy/sections/APP.md). What leaves
the house: the notification's title and words, the device's push token, and a signed provider token that proves the
request comes from your developer team. Nothing else, and only when Jarvis has something to tell that phone.

  * The provider token is a JWT signed ES256 with your .p8 key. Signing is done here with plain integer arithmetic
    (P-256, deterministic nonces as in RFC 6979), so there is no extra package; a token is reused for 40 minutes
    (Apple accepts one for up to an hour and objects to a new one more than every 20 minutes).
  * Apple's service speaks only HTTP/2, which Python's standard library does not. The request is handed to the system's
    curl. It is checked and logged like every other outside call (CLOUD in outbound.log, plus SPAWN for the launch);
    proxies are ignored, redirects are not followed, and the token travels on curl's standard input, never on its
    command line.

Standard library only.
"""
import base64
import hashlib
import hmac
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.parse

import languard

HOSTS = {"production": "api.push.apple.com", "sandbox": "api.sandbox.push.apple.com"}
TOKEN_TTL = 40 * 60
GONE = {"BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"}     # Apple's reasons that mean: forget this phone
_KEY_ID_RE = re.compile(r"^[A-Z0-9]{10}$")
_BUNDLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{2,154}$")
_DEVICE_RE = re.compile(r"^[0-9a-f]{64,200}$")
_LOCK = threading.Lock()
_TOKENS = {}                                 # (key fingerprint, key id, team id) -> (made at, token)

# ---------------------------------------------------------------------------------------------- P-256
_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_A = _P - 3
_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5


def _add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    (x1, y1), (x2, y2) = p, q
    if x1 == x2:
        if (y1 + y2) % _P == 0:
            return None
        lam = (3 * x1 * x1 + _A) * pow(2 * y1, -1, _P) % _P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, _P) % _P
    x3 = (lam * lam - x1 - x2) % _P
    return x3, (lam * (x1 - x3) - y1) % _P


def _mul(k, point=None):
    point = point or (_GX, _GY)
    out = None
    while k:
        if k & 1:
            out = _add(out, point)
        point = _add(point, point)
        k >>= 1
    return out


def _nonce(d, digest):
    """RFC 6979: the per-signature number, derived from the key and the message (never from a random source that
    could repeat, which is the one mistake that gives an ECDSA key away)."""
    x, h1 = d.to_bytes(32, "big"), (int.from_bytes(digest, "big") % _N).to_bytes(32, "big")
    v, k = b"\x01" * 32, b"\x00" * 32
    k = hmac.new(k, v + b"\x00" + x + h1, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    k = hmac.new(k, v + b"\x01" + x + h1, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac.new(k, v, hashlib.sha256).digest()
        cand = int.from_bytes(v, "big")
        if 1 <= cand < _N:
            return cand
        k = hmac.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()


def sign(d, message):
    """ECDSA P-256 / SHA-256 over message with private number d -> (r, s)."""
    digest = hashlib.sha256(message).digest()
    z = int.from_bytes(digest, "big")
    k = _nonce(d, digest)
    while True:
        r = _mul(k)[0] % _N
        s = pow(k, -1, _N) * (z + r * d) % _N
        if r and s:
            return r, s
        k = (k + 1) % _N or 1                 # (never happens for a real key; here so the loop is total)


def verify(pub, message, r, s):
    """Check a signature against a public point (used by the self-test and preflight, not for anything Apple sends)."""
    if not (1 <= r < _N and 1 <= s < _N):
        return False
    z = int.from_bytes(hashlib.sha256(message).digest(), "big")
    w = pow(s, -1, _N)
    pt = _add(_mul(z * w % _N), _mul(r * w % _N, pub))
    return pt is not None and pt[0] % _N == r


def public_point(d):
    return _mul(d)


# ---------------------------------------------------------------------------------------------- the .p8 key
def _der(data, pos=0):
    """One DER element at pos -> (tag, content, position after it)."""
    tag, n = data[pos], data[pos + 1]
    pos += 2
    if n & 0x80:
        size = n & 0x7F
        if not 1 <= size <= 3:
            raise ValueError("unreadable length")
        n = int.from_bytes(data[pos:pos + size], "big")
        pos += size
    if pos + n > len(data):
        raise ValueError("cut short")
    return tag, data[pos:pos + n], pos + n


def private_number(pem):
    """The private number from Apple's AuthKey_XXXXXXXXXX.p8 (PKCS#8, an EC key on P-256). ValueError with plain
    words for anything else."""
    m = re.search(r"-----BEGIN PRIVATE KEY-----(.+?)-----END PRIVATE KEY-----", str(pem), re.S)
    if not m:
        raise ValueError("this is not a .p8 key file (no BEGIN PRIVATE KEY block)")
    try:
        raw = base64.b64decode(re.sub(r"\s+", "", m.group(1)), validate=True)
        tag, body, _ = _der(raw)
        if tag != 0x30:
            raise ValueError("not a key")
        _, _, pos = _der(body)                               # version
        tag, alg, pos = _der(body, pos)                      # ecPublicKey + the curve
        if bytes.fromhex("2a8648ce3d0201") not in alg or bytes.fromhex("2a8648ce3d030107") not in alg:
            raise ValueError("not a P-256 key")
        tag, inner, _ = _der(body, pos)                      # OCTET STRING holding the EC private key
        tag, ec, _ = _der(inner)
        _, _, p2 = _der(ec)                                  # version 1
        tag, d, _ = _der(ec, p2)
        if tag != 0x04 or not 1 <= len(d) <= 32:
            raise ValueError("no private number")
    except (ValueError, IndexError) as e:
        raise ValueError(f"the .p8 key is not readable ({e}); download AuthKey_<id>.p8 again from Apple") from None
    n = int.from_bytes(d, "big")
    if not 1 <= n < _N:
        raise ValueError("the .p8 key is not a usable P-256 key")
    return n


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def provider_token(d, key_id, team_id, now=None):
    now = int(time.time() if now is None else now)
    head = _b64(json.dumps({"alg": "ES256", "kid": key_id}, separators=(",", ":")).encode())
    body = _b64(json.dumps({"iss": team_id, "iat": now}, separators=(",", ":")).encode())
    r, s = sign(d, f"{head}.{body}".encode())
    return f"{head}.{body}." + _b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


# ---------------------------------------------------------------------------------------------- config
def _pem(b):
    """The key itself: "key" (the .p8's text, kept in config.json, which is how setup_app.py saves it so every person's
    Jarvis in a family can read it) or "key_file" (a path on this machine). "" when neither is filled."""
    key = str(b.get("key") or "")
    if "BEGIN PRIVATE KEY" in key:
        return key
    kf = str(b.get("key_file") or "").strip()
    if not kf or "PUT-" in kf:
        return ""
    with open(kf, encoding="utf-8") as f:
        return f.read()


def settings(cfg):
    """The "app" -> "apns" block when every part is filled and well-formed, else None."""
    b = ((cfg or {}).get("app") or {}).get("apns") or {}
    key_id, team = str(b.get("key_id") or "").strip().upper(), str(b.get("team_id") or "").strip().upper()
    bundle = str(b.get("bundle_id") or "").strip()
    has_key = "BEGIN PRIVATE KEY" in str(b.get("key") or "") or (str(b.get("key_file") or "").strip() and "PUT-" not in str(b.get("key_file")))
    if not has_key or not _KEY_ID_RE.match(key_id) or not _KEY_ID_RE.match(team) or not _BUNDLE_RE.match(bundle):
        return None
    return {"key": b.get("key"), "key_file": b.get("key_file"), "key_id": key_id, "team_id": team, "bundle_id": bundle}


def problems(cfg):
    """Plain words for preflight and the setup checklist: [] when the block is absent (off) or usable."""
    b = ((cfg or {}).get("app") or {}).get("apns")
    if not b or all("PUT-" in str(v) or not v for v in b.values()):
        return []
    out = []
    if not _KEY_ID_RE.match(str(b.get("key_id") or "").strip().upper()):
        out.append("app.apns.key_id must be the 10-character Key ID of your APNs key")
    if not _KEY_ID_RE.match(str(b.get("team_id") or "").strip().upper()):
        out.append("app.apns.team_id must be your 10-character Apple developer Team ID")
    if not _BUNDLE_RE.match(str(b.get("bundle_id") or "").strip()):
        out.append("app.apns.bundle_id must be the app's bundle identifier (like com.example.jarvis)")
    try:
        pem = _pem(b)
        if not pem:
            out.append("app.apns has no key: run  sudo python3 setup_app.py  with your AuthKey_<id>.p8 (or set key_file)")
        else:
            private_number(pem)
    except OSError as e:
        out.append(f"app.apns.key_file can't be read ({e.__class__.__name__}): {b.get('key_file')}")
    except ValueError as e:
        out.append(str(e))
    if not shutil.which("curl"):
        out.append("curl is not installed (Apple's push service needs HTTP/2): add the curl package")
    return out


def _token(s, now=None):
    now = time.time() if now is None else now
    pem = _pem(s)
    k = (hashlib.sha256(pem.encode()).hexdigest(), s["key_id"], s["team_id"])
    with _LOCK:
        have = _TOKENS.get(k)
        if have and now - have[0] < TOKEN_TTL:
            return have[1]
    tok = provider_token(private_number(pem), s["key_id"], s["team_id"], now)
    with _LOCK:
        _TOKENS.clear()                       # one key in use at a time: an old key's token is not kept around
        _TOKENS[k] = (now, tok)
    return tok


def forget_tokens():
    with _LOCK:
        _TOKENS.clear()


# ---------------------------------------------------------------------------------------------- sending
def _q(v):
    """A value inside double quotes in a curl config file."""
    return str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "").replace("\t", "\\t")


def _curl(url, headers, body, timeout=15):
    """POST over HTTP/2 with the system's curl; returns (status, response text). Everything that is secret or came from a
    person goes in on standard input (curl's config format), so nothing shows in the process list."""
    exe = shutil.which("curl")
    if not exe:
        raise RuntimeError("curl is not installed (Apple's push service needs HTTP/2)")
    if any(re.search(r"[\x00-\x1f\x7f]", f"{k}{v}") for k, v in headers.items()):
        raise ValueError("a header with a line break or control character")       # it would become a header of its own
    conf = [f'url = "{_q(url)}"', 'request = "POST"'] + [f'header = "{_q(k)}: {_q(v)}"' for k, v in headers.items()]
    conf.append(f'data-binary = "{_q(body)}"')
    args = [exe, "--silent", "--show-error", "--http2", "--proto", "=https", "--noproxy", "*", "--max-redirs", "0",
            "--max-time", str(int(timeout)), "--write-out", "\n%{http_code}", "--config", "-"]
    languard.note_spawn("curl", "app: a push notification through Apple", urllib.parse.urlsplit(url).hostname or "Apple")
    r = subprocess.run(args, input="\n".join(conf) + "\n", capture_output=True, text=True, timeout=timeout + 5,
                       env=languard.child_env())
    out, _, code = (r.stdout or "").rpartition("\n")
    if r.returncode != 0 or not code.strip().isdigit():
        raise RuntimeError(f"curl could not reach Apple ({(r.stderr or '').strip()[:160] or 'exit ' + str(r.returncode)})")
    return int(code), out


TRANSPORT = _curl                            # the self-test puts a stand-in here


def send(cfg, device, alert, data=None, category=None, thread=None, badge=None, collapse=None, silent=False, mutable=False):
    """One notification to one registered device ({"token", "environment"}).
    -> {"ok": True} | {"ok": False, "gone": bool, "reason": ..., "status": ...}. gone means Apple no longer knows this
    token for this app: the caller forgets the device. Never raises for anything Apple or the network did."""
    s = settings(cfg)
    if not s:
        return {"ok": False, "gone": False, "reason": "Apple push is not set up (app.apns in config.json)", "status": 0}
    token = str(device.get("token") or "").lower()
    if not _DEVICE_RE.match(token):
        return {"ok": False, "gone": True, "reason": "not a device token", "status": 0}
    env = "sandbox" if str(device.get("environment") or "").lower() in ("sandbox", "development") else "production"
    url = f"https://{HOSTS[env]}/3/device/{token}"
    aps = {"content-available": 1} if silent else {"alert": alert, "sound": "default"}
    if category and not silent:
        aps["category"] = str(category)[:64]
    if mutable and not silent:
        aps["mutable-content"] = 1                       # the app's notification extension may replace the words
    if thread and not silent:
        aps["thread-id"] = str(thread)[:64]
    if badge is not None:
        aps["badge"] = int(badge)
    payload = dict(data or {}, aps=aps)
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    if len(body.encode("utf-8")) > 4096:                     # Apple's limit: shorten the words, keep the structure
        if isinstance(alert, dict) and alert.get("body"):
            over = len(body.encode("utf-8")) - 4096
            cut = str(alert["body"]).encode("utf-8")[:max(0, len(str(alert["body"]).encode("utf-8")) - over - 8)]
            aps["alert"] = dict(alert, body=cut.decode("utf-8", "ignore") + "…")
            body = json.dumps(dict(payload, aps=aps), separators=(",", ":"), ensure_ascii=False)
        if len(body.encode("utf-8")) > 4096:
            return {"ok": False, "gone": False, "reason": "the notification is too long for Apple (4 KB)", "status": 0}
    reason = "cloud: apple push (" + env + ")"
    for attempt in (0, 1):
        try:
            headers = {"authorization": "bearer " + _token(s), "apns-topic": s["bundle_id"],
                       "apns-push-type": "background" if silent else "alert", "apns-priority": "5" if silent else "10",
                       "content-type": "application/json"}
            if collapse:
                headers["apns-collapse-id"] = str(collapse)[:64]
            languard.note_cloud("POST", f"https://{HOSTS[env]}/3/device/{token[:8]}…", reason)
            status, text = TRANSPORT(url, headers, body)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, languard.NotLocal) as e:
            return {"ok": False, "gone": False, "reason": str(e)[:200], "status": 0}
        if status == 200:
            return {"ok": True}
        try:
            why = str((json.loads(text or "{}") or {}).get("reason") or "")
        except ValueError:
            why = ""
        if status == 403 and why in ("ExpiredProviderToken", "InvalidProviderToken") and attempt == 0:
            forget_tokens()                                  # the clock moved, or the key was replaced: sign again, once
            continue
        return {"ok": False, "gone": status == 410 or why in GONE, "reason": why or f"Apple answered {status}", "status": status}
    return {"ok": False, "gone": False, "reason": "Apple refused the provider token", "status": 403}
