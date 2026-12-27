#!/usr/bin/env python3
"""Notifications to the Android app through Google's Firebase Cloud Messaging (HTTP v1). Standard library only.

Off until config.json has "app" -> "fcm": {"project_id": "...", "service_account": {...}} (or "service_account_file"),
put there by  sudo python3 setup_app.py --fcm-file <the service account .json from the Firebase console>.

How a notification goes out:
  * a short-lived Google access token is fetched with the service account: a JWT signed RS256 (signed here, below,
    with Python's own integers: no third-party library) is exchanged at oauth2.googleapis.com and kept ~50 minutes;
  * one POST per phone to fcm.googleapis.com/v1/projects/<project>/messages:send.
Both are outside calls: they go through languard.open_cloud and are logged as CLOUD. Sent to Google: the notification's
words, the message id it belongs to, and that phone's registration token. The service account key stays on the hub.
"""
import base64
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import languard

TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://fcm.googleapis.com/v1/projects/{project}/messages:send"
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
TOKEN_TTL = 50 * 60                              # Google's tokens last an hour; fetch a new one before that
CHANNEL = "hearth"                               # the Android app's notification channel
GONE = {"UNREGISTERED", "SENDER_ID_MISMATCH"}    # Google's codes that mean: forget this phone
_PROJECT_RE = re.compile(r"^[a-z][a-z0-9-]{4,61}[a-z0-9]$")
DEVICE_RE = re.compile(r"^[A-Za-z0-9_:\-]{100,400}$")
_LOCK = threading.Lock()
_TOKENS = {}                                     # (key fingerprint, client email) -> (made at, access token)


# ---------------------------------------------------------------------------------------------- RS256, by hand
def _der(data, pos=0):
    """-> (tag, value bytes, next position) for one DER item."""
    tag = data[pos]
    n = data[pos + 1]
    pos += 2
    if n & 0x80:
        k = n & 0x7F
        n = int.from_bytes(data[pos:pos + k], "big")
        pos += k
    return tag, data[pos:pos + n], pos + n


def _seq(data):
    out, pos = [], 0
    while pos < len(data):
        tag, val, pos = _der(data, pos)
        out.append((tag, val))
    return out


def rsa_key(pem):
    """(n, e, d) from a PEM RSA private key: PKCS#8 ("BEGIN PRIVATE KEY", what Google hands out) or PKCS#1."""
    text = str(pem or "")
    m = re.search(r"-----BEGIN (RSA )?PRIVATE KEY-----(.+?)-----END (RSA )?PRIVATE KEY-----", text, re.S)
    if not m:
        raise ValueError("the service account's private_key is not a PEM private key")
    raw = base64.b64decode(re.sub(r"\s+", "", m.group(2)))
    try:
        tag, body, _ = _der(raw)
        items = _seq(body)
        if not m.group(1):                                   # PKCS#8: version, algorithm, OCTET STRING(PKCS#1)
            if items[1][0] != 0x30 or b"\x2a\x86\x48\x86\xf7\x0d\x01\x01\x01" not in items[1][1]:
                raise ValueError("the service account's key is not an RSA key")
            tag, body, _ = _der(items[2][1])
            items = _seq(body)
        n, e, d = (int.from_bytes(items[i][1], "big") for i in (1, 2, 3))
    except (IndexError, TypeError) as ex:
        raise ValueError("the service account's private_key could not be read") from ex
    if n.bit_length() < 2048:
        raise ValueError("the service account's key is shorter than 2048 bits")
    return n, e, d


_SHA256_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def sign_rs256(key, message):
    """RSASSA-PKCS1-v1_5 with SHA-256 (RFC 8017 8.2.1): deterministic, so it matches openssl byte for byte."""
    n, _e, d = key
    k = (n.bit_length() + 7) // 8
    t = _SHA256_INFO + hashlib.sha256(message).digest()
    em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return pow(int.from_bytes(em, "big"), d, n).to_bytes(k, "big")


def verify_rs256(key, message, sig):
    n, e, _d = key
    k = (n.bit_length() + 7) // 8
    t = _SHA256_INFO + hashlib.sha256(message).digest()
    em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return pow(int.from_bytes(sig, "big"), e, n).to_bytes(k, "big") == em


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def assertion(sa, now=None):
    """The signed JWT Google exchanges for an access token."""
    now = int(time.time() if now is None else now)
    head = {"alg": "RS256", "typ": "JWT"}
    if sa.get("private_key_id"):
        head["kid"] = sa["private_key_id"]
    claims = {"iss": sa["client_email"], "scope": SCOPE, "aud": TOKEN_URL,
              "iat": now, "exp": now + 3600}
    signing = _b64(json.dumps(head, separators=(",", ":")).encode()) + "." + _b64(json.dumps(claims, separators=(",", ":")).encode())
    return signing + "." + _b64(sign_rs256(rsa_key(sa["private_key"]), signing.encode()))


# ---------------------------------------------------------------------------------------------- settings
def _account(b):
    sa = b.get("service_account")
    if not sa and str(b.get("service_account_file") or "").strip() and "PUT-" not in str(b.get("service_account_file")):
        with open(os.path.expanduser(str(b["service_account_file"]).strip()), encoding="utf-8") as f:
            sa = json.load(f)
    if isinstance(sa, str):
        sa = json.loads(sa)
    return sa if isinstance(sa, dict) else None


def settings(cfg):
    """{"project_id", "account"} when "app" -> "fcm" is filled and readable, else None."""
    b = ((cfg or {}).get("app") or {}).get("fcm") or {}
    if not b:
        return None
    try:
        sa = _account(b)
    except (OSError, ValueError):
        return None
    if not sa or "BEGIN" not in str(sa.get("private_key") or "") or "@" not in str(sa.get("client_email") or ""):
        return None
    project = str(b.get("project_id") or sa.get("project_id") or "").strip()
    if not _PROJECT_RE.match(project):
        return None
    return {"project_id": project, "account": sa}


def problems(cfg):
    """Plain words for preflight and the setup checklist: [] when the block is absent (off) or usable."""
    b = ((cfg or {}).get("app") or {}).get("fcm")
    if not b or all("PUT-" in str(v) or not v for v in b.values()):
        return []
    out = []
    try:
        sa = _account(b)
    except OSError as e:
        return [f"app.fcm.service_account_file can't be read ({e.__class__.__name__}): {b.get('service_account_file')}"]
    except ValueError:
        return ["app.fcm.service_account is not valid JSON: run  sudo python3 setup_app.py --fcm-file <the .json>"]
    if not sa:
        return ["app.fcm has no service account: run  sudo python3 setup_app.py --fcm-file <the .json from Firebase>"]
    if sa.get("type") not in (None, "service_account"):
        out.append("app.fcm.service_account must be a service account key (\"type\": \"service_account\")")
    if "@" not in str(sa.get("client_email") or ""):
        out.append("app.fcm.service_account has no client_email")
    try:
        rsa_key(sa.get("private_key"))
    except ValueError as e:
        out.append(str(e))
    if not _PROJECT_RE.match(str(b.get("project_id") or sa.get("project_id") or "").strip()):
        out.append("app.fcm.project_id must be the Firebase project's ID (like hearth-12345)")
    return out


# ---------------------------------------------------------------------------------------------- sending
def _post(url, headers, body, reason):
    """-> (status, text). The self-test puts a stand-in in TRANSPORT."""
    req = urllib.request.Request(url, data=body.encode("utf-8"), headers=headers, method="POST")
    try:
        with languard.open_cloud(req, 15, reason=reason) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


TRANSPORT = _post


def forget_tokens():
    with _LOCK:
        _TOKENS.clear()


def _access(s, now=None):
    now = time.time() if now is None else now
    sa = s["account"]
    k = (hashlib.sha256(str(sa.get("private_key")).encode()).hexdigest(), sa.get("client_email"))
    with _LOCK:
        have = _TOKENS.get(k)
        if have and now - have[0] < TOKEN_TTL:
            return have[1]
    body = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                   "assertion": assertion(sa, now)})
    status, text = TRANSPORT(TOKEN_URL, {"content-type": "application/x-www-form-urlencoded"},
                             body, "cloud: google sign-in for notifications")
    try:
        tok = (json.loads(text or "{}") or {}).get("access_token")
    except ValueError:
        tok = None
    if status != 200 or not tok:
        raise RuntimeError(f"Google refused the service account (HTTP {status})")
    with _LOCK:
        _TOKENS.clear()
        _TOKENS[k] = (now, tok)
    return tok


def _code(text):
    """Google's error code: details[].errorCode (UNREGISTERED...), else error.status (INVALID_ARGUMENT...)."""
    try:
        err = (json.loads(text or "{}") or {}).get("error") or {}
    except ValueError:
        return "", ""
    for d in err.get("details") or []:
        if isinstance(d, dict) and d.get("errorCode"):
            return d["errorCode"], str(err.get("message") or "")
    return str(err.get("status") or ""), str(err.get("message") or "")


def send(cfg, device, alert, data=None, category=None, thread=None, badge=None, collapse=None, silent=False):
    """One notification to one registered Android phone ({"token"}). Same answer as apns.send:
    {"ok": True} | {"ok": False, "gone": bool, "reason": ..., "status": ...}. Never raises."""
    s = settings(cfg)
    if not s:
        return {"ok": False, "gone": False, "reason": "Android notifications are not set up (app.fcm in config.json)", "status": 0}
    token = str(device.get("token") or "")
    if not DEVICE_RE.match(token):
        return {"ok": False, "gone": True, "reason": "not a registration token", "status": 0}
    flat = {k: (v if isinstance(v, str) else json.dumps(v, separators=(",", ":"), ensure_ascii=False))
            for k, v in (data or {}).items()}                           # FCM data values are strings
    if category:
        flat["category"] = str(category)[:64]
    msg = {"token": token, "data": flat, "android": {"priority": "high"}}
    if not silent:
        alert = alert if isinstance(alert, dict) else {"body": str(alert)}
        title, text = str(alert.get("title") or "")[:120], str(alert.get("body") or "")
        note = {"channel_id": CHANNEL}
        if collapse or thread:
            note["tag"] = str(collapse or thread)[:64]
        msg["notification"] = {"title": title, "body": text}
        msg["android"]["notification"] = note
        while len(json.dumps(msg, ensure_ascii=False).encode("utf-8")) > 4000 and len(text) > 20:
            text = text[: int(len(text) * 0.8)].rstrip() + "…"            # Google's limit is 4 KB: shorten the words
            msg["notification"]["body"] = text
    if collapse:
        msg["android"]["collapse_key"] = str(collapse)[:64]
    body = json.dumps({"message": msg}, separators=(",", ":"), ensure_ascii=False)
    if len(body.encode("utf-8")) > 4096:
        return {"ok": False, "gone": False, "reason": "the notification is too long for Google (4 KB)", "status": 0}
    url = SEND_URL.format(project=s["project_id"])
    for attempt in (0, 1):
        try:
            headers = {"authorization": "Bearer " + _access(s), "content-type": "application/json; charset=utf-8"}
            status, text = TRANSPORT(url, headers, body, "cloud: google push (android)")
        except (OSError, ValueError, RuntimeError, languard.NotLocal) as e:
            return {"ok": False, "gone": False, "reason": str(e)[:200], "status": 0}
        if status == 200:
            return {"ok": True}
        code, why = _code(text)
        if status == 401 and attempt == 0:
            forget_tokens()                                      # the access token expired early: fetch one, once
            continue
        gone = status == 404 or code in GONE or (code == "INVALID_ARGUMENT" and "registration token" in why.lower())
        return {"ok": False, "gone": gone, "reason": code or f"Google answered {status}", "status": status}
    return {"ok": False, "gone": False, "reason": "Google refused the access token", "status": 401}
