#!/usr/bin/env python3
"""Google sign-in for Jarvis, plus the Google tools office_link.py does not have: SENDING mail (asks first),
calendar INVITATIONS (asks first) and the leads sheet. office_link.py (Gmail, Calendar, Sheets, Docs, Drive) runs
on the token minted here. Standard library only.

One-time setup (about ten minutes, once):
  1. console.cloud.google.com -> new project "Jarvis" -> APIs & Services -> enable: Gmail API, Google Calendar API,
     Google Sheets API, Google Docs API, Google Drive API.
  2. OAuth consent screen: External, app name Jarvis, your email; add yourself (and Riley) as test users, then
     PUBLISH the app ("In production"). Unpublished "Testing" apps lose their sign-in every 7 days.
  3. Credentials -> Create credentials -> OAuth client ID -> Web application. Authorized redirect URIs:
        https://jarvis.example.com/oauth/google
        http://127.0.0.1:4700/oauth/google
  4. Put the client ID and secret into config.json "google" yourself, restart, then say "connect my Google account"
     (or open /oauth/google/start) and approve. The token lives in data/google-token.json (never served).

Sending mail and inviting other people always ask sir first. Drafts, calendar entries without guests, sheet rows
and new documents happen at once.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from email.mime.text import MIMEText

import languard
import tools

PLACEHOLDER_ID = "PUT-YOUR-GOOGLE-OAUTH-CLIENT-ID"
SCOPES = ["https://www.googleapis.com/auth/gmail.modify", "https://www.googleapis.com/auth/calendar",
          "https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/documents",
          "https://www.googleapis.com/auth/drive.readonly", "https://www.googleapis.com/auth/drive.file",
          "https://www.googleapis.com/auth/tasks",          # 1.16.0: Google Tasks, for a to-do list kept in Google (lists_link.py)
          "openid", "email"]
TOKEN_FILE = "google-token.json"
_FLOWS = {}                                   # state -> {"verifier", "redirect", "t"}


def _g(cfg):
    return cfg.get("google") or {}


def configured(cfg):
    g = _g(cfg)
    return bool(g.get("client_id") and g.get("client_secret") and g.get("client_id") != PLACEHOLDER_ID and "PUT-YOUR" not in str(g.get("client_secret")))


def ready(cfg):
    return configured(cfg) and bool(tools.load_json(TOKEN_FILE, {}).get("refresh_token"))


# ---------------------------------------------------------------- OAuth (authorization code + PKCE)
def redirect_for(cfg, host_header):
    g = _g(cfg)
    if g.get("redirect_uri"):
        return g["redirect_uri"]
    host = (host_header or "").split(":")[0].lower()
    pub = ((cfg.get("server") or {}).get("public_name") or "").lower()
    if pub and host == pub:
        return f"https://{pub}/oauth/google"
    port = int((cfg.get("server") or {}).get("port", 4700))
    return f"http://127.0.0.1:{port}/oauth/google"


def start_url(cfg, host_header):
    if not configured(cfg):
        raise tools.ToolError("Google is not set up yet: put google.client_id and google.client_secret into config.json")
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    redirect = redirect_for(cfg, host_header)
    for k in [k for k, v in list(_FLOWS.items()) if time.time() - v["t"] > 1800]:
        _FLOWS.pop(k, None)                       # unfinished sign-ins don't pile up
    _FLOWS[state] = {"verifier": verifier, "redirect": redirect, "t": time.time()}
    q = urllib.parse.urlencode({"client_id": _g(cfg)["client_id"], "redirect_uri": redirect, "response_type": "code",
                                "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent", "state": state,
                                "code_challenge": challenge, "code_challenge_method": "S256", "include_granted_scopes": "true"})
    return "https://accounts.google.com/o/oauth2/v2/auth?" + q


def _token_post(form):
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=urllib.parse.urlencode(form).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    try:
        with languard.open_cloud(req, 20, reason="cloud: google sign-in") as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise tools.ToolError(f"Google refused the sign-in: {e.read()[:300].decode('utf-8', 'replace')}")


def finish(cfg, state, code):
    f = _FLOWS.pop(state or "", None)
    if not f or time.time() - f["t"] > 900:
        raise tools.ToolError("that sign-in link expired; start again with 'connect my Google account'")
    g = _g(cfg)
    tok = _token_post({"code": code, "client_id": g["client_id"], "client_secret": g["client_secret"], "redirect_uri": f["redirect"],
                       "grant_type": "authorization_code", "code_verifier": f["verifier"]})
    if not tok.get("refresh_token"):
        raise tools.ToolError("Google gave no refresh token; remove Jarvis at myaccount.google.com/permissions and connect again")
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    try:
        idt = tok.get("id_token", "").split(".")[1]
        tok["email"] = json.loads(base64.urlsafe_b64decode(idt + "=" * (-len(idt) % 4))).get("email")
    except Exception:  # noqa: BLE001
        pass
    tok.pop("id_token", None)
    tools.save_json(TOKEN_FILE, tok, private=True)
    return tok.get("email") or "your account"


def access(cfg):
    return _access(cfg)


def _access(cfg):
    tok = tools.load_json(TOKEN_FILE, {})
    if not tok.get("refresh_token"):
        raise tools.ToolError("Google is not connected: say 'connect my Google account'")
    if time.time() < tok.get("expires_at", 0) and tok.get("access_token"):
        return tok["access_token"]
    g = _g(cfg)
    new = _token_post({"client_id": g["client_id"], "client_secret": g["client_secret"], "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
    tok.update(access_token=new["access_token"], expires_at=time.time() + int(new.get("expires_in", 3600)) - 60)
    tools.save_json(TOKEN_FILE, tok, private=True)
    return tok["access_token"]


def api(cfg, method, url, body=None, params=None, raw=None, ctype="application/json", what="google"):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method, headers={"Authorization": "Bearer " + _access(cfg), "Content-Type": ctype})
    try:
        with languard.open_cloud(req, 30, reason=f"cloud: {what}") as r:
            b = r.read()
            return json.loads(b) if b else {}
    except urllib.error.HTTPError as e:
        msg = e.read()[:400].decode("utf-8", "replace")
        if e.code == 403 and "has not been used" in msg:
            raise tools.ToolError("that Google API is not enabled in your Google Cloud project yet (APIs & Services -> enable it)")
        raise tools.ToolError(f"Google said HTTP {e.code}: {msg[:240]}")


def _system_tz():
    """The server's own time zone by name (Linux and macOS keep /etc/localtime as a link into zoneinfo); UTC when it
    cannot be told. Used only when config.json has no google.timezone."""
    try:
        return os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1] or "UTC"
    except (IndexError, OSError):
        return "UTC"


def _tz(cfg):
    return _g(cfg).get("timezone") or _system_tz()


# ---------------------------------------------------------------- Gmail
def _hdr(m, name):
    return next((h["value"] for h in (m.get("payload") or {}).get("headers", []) if h["name"].lower() == name.lower()), "")


def _mime(cfg, a):
    m = MIMEText(str(a.get("body") or ""), "plain", "utf-8")
    m["To"] = str(a["to"]); m["Subject"] = str(a.get("subject") or "")
    thread = None
    if a.get("reply_to_id"):
        orig = api(cfg, "GET", f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{a['reply_to_id']}", params={"format": "metadata", "metadataHeaders": ["Message-ID", "Subject"]})
        mid = _hdr(orig, "Message-ID"); thread = orig.get("threadId")
        if mid:
            m["In-Reply-To"] = mid; m["References"] = mid
        if not a.get("subject"):
            s = _hdr(orig, "Subject"); m.replace_header("Subject", s if s.lower().startswith("re:") else "Re: " + s)
    if a.get("cc"):
        m["Cc"] = str(a["cc"])
    body = {"raw": base64.urlsafe_b64encode(m.as_bytes()).decode()}
    if thread:
        body["threadId"] = thread
    return body


def gmail_send(cfg, p, a):
    r = api(cfg, "POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", _mime(cfg, a), what="gmail send")
    return {"ok": True, "id": r.get("id"), "say": f"Sent to {a['to']}, sir."}


# ---------------------------------------------------------------- Calendar
def _iso(cfg, s, default=None):
    if not s:
        return default
    s = str(s)
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    t = tools.parse_when(s)
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t)) + time.strftime("%z")[:3] + ":" + time.strftime("%z")[3:]


def _event_body(cfg, a):
    start = _iso(cfg, a["start"])
    if re.match(r"^\d{4}-\d{2}-\d{2}$", start):
        b = {"start": {"date": start}, "end": {"date": a.get("end") or start}}
    else:
        end = _iso(cfg, a.get("end")) or time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(tools.parse_when(a["start"]) + 60 * int(a.get("minutes") or 60))) + time.strftime("%z")[:3] + ":" + time.strftime("%z")[3:]
        b = {"start": {"dateTime": start, "timeZone": _tz(cfg)}, "end": {"dateTime": end, "timeZone": _tz(cfg)}}
    b["summary"] = a["title"]
    if a.get("location"):
        b["location"] = a["location"]
    if a.get("description"):
        b["description"] = a["description"]
    return b


def calendar_invite(cfg, p, a):
    b = _event_body(cfg, a)
    b["attendees"] = [{"email": e.strip()} for e in re.split(r"[,;\s]+", str(a.get("attendees") or "")) if "@" in e]
    r = api(cfg, "POST", "https://www.googleapis.com/calendar/v3/calendars/primary/events", b, params={"sendUpdates": "all"}, what="calendar invite")
    return {"ok": True, "id": r.get("id"), "link": r.get("htmlLink"), "say": f"Invitations for “{a['title']}” are out, sir."}


# ---------------------------------------------------------------- Sheets, Docs, Drive
def _file_id(s):
    s = str(s or "")
    m = re.search(r"/d/([A-Za-z0-9_-]{20,})", s)
    return m.group(1) if m else s.strip()


def sheets_read(cfg, p, a):
    sid = _file_id(a["sheet"]); rng = a.get("range") or "A1:Z200"
    r = api(cfg, "GET", f"https://sheets.googleapis.com/v4/spreadsheets/{sid}/values/{urllib.parse.quote(rng)}", what="sheets read")
    return {"ok": True, "range": r.get("range"), "rows": (r.get("values") or [])[:200]}


def sheets_append(cfg, p, a):
    sid = _file_id(a["sheet"]); rng = a.get("range") or "A1"
    vals = a["values"] if isinstance(a.get("values"), list) else [str(a.get("values") or "")]
    if vals and not isinstance(vals[0], list):
        vals = [vals]
    r = api(cfg, "POST", f"https://sheets.googleapis.com/v4/spreadsheets/{sid}/values/{urllib.parse.quote(rng)}:append", {"values": vals},
            params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"}, what="sheets append")
    return {"ok": True, "updated": (r.get("updates") or {}).get("updatedRange")}


# ---------------------------------------------------------------- the leads sheet (CRM by voice)
LEAD_COLS = ["Date", "Name", "Company", "Email", "Phone", "Status", "Value", "Notes"]


def _leads(cfg):
    sid = _g(cfg).get("leads_sheet")
    if not sid or "PUT-YOUR" in str(sid):
        raise tools.ToolError("no leads sheet yet: put its link into config.json google.leads_sheet (first row: " + ", ".join(LEAD_COLS) + ")")
    return _file_id(sid)


def leads_add(cfg, p, a):
    row = [time.strftime("%Y-%m-%d")] + [str(a.get(k.lower()) or "") for k in LEAD_COLS[1:]]
    sheets_append(cfg, p, {"sheet": _leads(cfg), "range": "A1", "values": row})
    return {"ok": True, "say": f"{a.get('name')} is on the leads sheet, sir."}


def leads_find(cfg, p, a):
    rows = sheets_read(cfg, p, {"sheet": _leads(cfg), "range": "A1:H1000"})["rows"]
    head, body = (rows[0], rows[1:]) if rows else (LEAD_COLS, [])
    q = str(a.get("query") or "").lower()
    hits = [dict(zip(head, r), row=i + 2) for i, r in enumerate(body) if not q or q in " ".join(r).lower()]
    return {"ok": True, "leads": hits[-25:], "total": len(body)}


def leads_update(cfg, p, a):
    sid = _leads(cfg)
    rows = sheets_read(cfg, p, {"sheet": sid, "range": "A1:H1000"})["rows"]
    q = str(a.get("name") or "").lower()
    idx = next((i for i in range(len(rows) - 1, 0, -1) if q and q in " ".join(rows[i]).lower()), None)
    if idx is None:
        raise tools.ToolError(f"no lead matching “{a.get('name')}”")
    row = rows[idx] + [""] * (len(LEAD_COLS) - len(rows[idx]))
    for k in ("status", "value", "notes", "email", "phone"):
        if a.get(k):
            row[LEAD_COLS.index(k.capitalize())] = (row[LEAD_COLS.index("Notes")] + "; " + a[k]).strip("; ") if k == "notes" else str(a[k])
    api(cfg, "PUT", f"https://sheets.googleapis.com/v4/spreadsheets/{sid}/values/A{idx + 1}:H{idx + 1}", {"values": [row]},
        params={"valueInputOption": "USER_ENTERED"}, what="sheets update")
    return {"ok": True, "row": idx + 1, "lead": dict(zip(LEAD_COLS, row))}


# ---------------------------------------------------------------- registry
R = tools.register
S = lambda t: {"type": "string", "description": t}  # noqa: E731
Q = lambda t: {"type": "string", "description": t, "required": True}  # noqa: E731
R("gmail_send", "SEND an email from sir's Gmail now. Always asks sir first.",
  {"to": Q("recipient email(s)"), "subject": S("subject"), "body": Q("the email text"), "cc": S("cc"), "reply_to_id": S("message id to reply to")},
  "send", gmail_send, ready, "google", summary=lambda a: f"send an email to {a.get('to')} — “{a.get('subject') or '(reply)'}”: {str(a.get('body'))[:140]}")
R("calendar_invite", "Create an event AND email invitations to other people. Always asks sir first.",
  {"title": Q("what"), "start": Q("YYYY-MM-DDTHH:MM local"), "end": S("end"), "minutes": {"type": "integer", "description": "length"},
   "attendees": Q("guest emails, comma separated"), "location": S("where"), "description": S("notes")},
  "send", calendar_invite, ready, "google", summary=lambda a: f"invite {a.get('attendees')} to “{a.get('title')}” at {a.get('start')}")
R("leads_add", "Add a sales lead to the leads sheet.", {"name": Q("person"), "company": S("company"), "email": S("email"), "phone": S("phone"),
  "status": S("new / contacted / quoted / won / lost"), "value": S("deal value"), "notes": S("notes")}, "act", leads_add, ready, "google")
R("leads_find", "Look up leads on the leads sheet (all, or matching words).", {"query": S("words to match, e.g. a name or 'quoted'")}, "read", leads_find, ready, "google")
R("leads_update", "Update a lead's status, value or notes on the leads sheet.", {"name": Q("the lead's name or company"), "status": S("new status"),
  "value": S("deal value"), "notes": S("a note to add"), "email": S("email"), "phone": S("phone")}, "act", leads_update, ready, "google")

