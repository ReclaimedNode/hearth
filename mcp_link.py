#!/usr/bin/env python3
"""MCP tools for every brain: a standard-library MCP client, so the LAN brains (and Claude) can use MCP servers
through Jarvis's own tool registry and confirm gate. Ported from V8.1's tool armory (tools.py), which only worked
inside Anthropic's cloud MCP connector; here Jarvis itself is the MCP client.

  Transports   Streamable HTTP (JSON or SSE replies, Mcp-Session-Id), the older HTTP+SSE transport (URLs ending
               /sse), and local stdio packages (npx / uvx) for servers installed on this machine.
  Servers      the curated shelf of official remote servers (Notion, Canva, Linear, GitHub, ...), LAN servers by
               URL (Home Assistant's own MCP server at <home_assistant.url>/api/mcp), anything found in the
               official MCP registry (installs are confirm-gated), and config.json "mcp": {"servers": {...}}.
  Sign-in      OAuth 2.1 (discovery, dynamic client registration, PKCE, refresh) with the redirect
               https://<server.public_name>/oauth/mcp or http://127.0.0.1:<port>/oauth/mcp; or a token sir types
               into config.json himself (mcp.servers.<id>.token). Tokens Jarvis receives live in
               data/mcp-tokens.json (chmod 600), never in the page.
  Risk         every MCP tool joins the registry as mcp_<server>_<tool> with a risk read from its annotations and
               its name: read-only -> read; destructive -> delete; sends or posts -> send; pays -> spend; else act.
               send / spend / delete always ask sir first (tools.py). Home Assistant locks, doors, garage, alarms
               stay behind ha_secure_control.
  Size         a server with more than mcp.per_server tools (default 12) is not shown to the brain tool by tool;
               the brain reaches those through mcp_tools + mcp_call, which still goes through the same gate.

Network: LAN servers through languard.open_lan, internet servers through languard.open_cloud (logged CLOUD with
the reason "cloud: mcp <server>"). Python 3 standard library only.
"""
import base64
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

import languard
import tools

PROTOCOL = "2025-06-18"
REGISTRY_API = "https://registry.modelcontextprotocol.io/v0/servers"
TOKENS_FILE = "mcp-tokens.json"            # in tools.DATA, chmod 600
STATE_FILE = "mcp-state.json"              # installed servers + which ones sir switched on
PER_SERVER_DEFAULT = 12
MAX_EXPOSED_DEFAULT = 40
RESULT_CHARS = 6000

# The curated shelf: official remote MCP servers, hosted by the vendor (V8.1's list, Google tiles left out: Google
# is native in googlelink.py and office_link.py). auth: oauth | token (sir types it into config.json) | url | none.
CURATED = [
    {"id": "notion", "name": "Notion", "url": "https://mcp.notion.com/mcp", "auth": "oauth", "blurb": "search, read and create pages and databases"},
    {"id": "canva", "name": "Canva", "url": "https://mcp.canva.com/mcp", "auth": "oauth", "blurb": "designs, templates, export PDF/PNG"},
    {"id": "linear", "name": "Linear", "url": "https://mcp.linear.app/mcp", "auth": "oauth", "blurb": "issues, projects, cycles"},
    {"id": "figma", "name": "Figma", "url": "https://mcp.figma.com/mcp", "auth": "oauth", "blurb": "read designs, components, styles"},
    {"id": "airtable", "name": "Airtable", "url": "https://mcp.airtable.com/mcp", "auth": "oauth", "blurb": "bases, tables, records"},
    {"id": "clickup", "name": "ClickUp", "url": "https://mcp.clickup.com/mcp", "auth": "oauth", "blurb": "tasks, docs, goals"},
    {"id": "dropbox", "name": "Dropbox", "url": "https://mcp.dropbox.com/mcp", "auth": "oauth", "blurb": "files, folders, sharing"},
    {"id": "monday", "name": "monday.com", "url": "https://mcp.monday.com/sse", "auth": "oauth", "blurb": "boards, items, workflows"},
    {"id": "webflow", "name": "Webflow", "url": "https://mcp.webflow.com/sse", "auth": "oauth", "blurb": "sites, CMS items, publishing"},
    {"id": "wix", "name": "Wix", "url": "https://mcp.wix.com/sse", "auth": "oauth", "blurb": "site content, bookings, store"},
    {"id": "vercel", "name": "Vercel", "url": "https://mcp.vercel.com/", "auth": "oauth", "blurb": "deployments, projects, logs"},
    {"id": "netlify", "name": "Netlify", "url": "https://netlify-mcp.netlify.app/mcp", "auth": "oauth", "blurb": "deploys, sites, forms"},
    {"id": "cloudinary", "name": "Cloudinary", "url": "https://asset-management.mcp.cloudinary.com/sse", "auth": "oauth", "blurb": "media assets"},
    {"id": "paypal", "name": "PayPal", "url": "https://mcp.paypal.com/mcp", "auth": "oauth", "blurb": "invoices, orders, payouts"},
    {"id": "square", "name": "Square", "url": "https://mcp.squareup.com/sse", "auth": "oauth", "blurb": "payments, customers, catalog"},
    {"id": "github", "name": "GitHub", "url": "https://api.githubcopilot.com/mcp/", "auth": "token", "blurb": "repos, issues, PRs (a personal access token)"},
    {"id": "stripe", "name": "Stripe", "url": "https://mcp.stripe.com", "auth": "token", "blurb": "customers, payments (a restricted key)"},
    {"id": "huggingface", "name": "Hugging Face", "url": "https://huggingface.co/mcp", "auth": "token", "blurb": "models, datasets, spaces"},
    {"id": "zapier", "name": "Zapier", "url": "", "auth": "url", "blurb": "your personal MCP URL from mcp.zapier.com"},
    {"id": "cfdocs", "name": "Cloudflare docs", "url": "https://docs.mcp.cloudflare.com/sse", "auth": "none", "blurb": "search Cloudflare documentation"},
]

# 1.29.0: app connections of your own that Jarvis knows something about. A config entry whose id (or "preset") is one
# of these gets what is not set there: a name, the words that bring its tools to the brain, the few tools the brain is
# shown directly (the rest stay reachable through mcp_tools + mcp_call), a note for the brain, and where its links for
# people should point. Everything here can be set in config.json, mcp.servers.<id>, which wins.
#   words       a regex: a question with one of these brings this server's tools along (group "mcp:<id>")
#   expose      the tools shown one by one, when the server has more than mcp.per_server
#   note        told to the brain when the question touches this server
#   page        the address people open (a tool's own links are rewritten to it)
#   links_from  what the server calls itself in its links (it only knows its own loopback address)
PRESETS = {
    "gods_eye": {
        "name": "God's Eye View",
        "blurb": "live flights, ships, satellites, earthquakes, fires and weather on a 3D globe",
        "words": (r"god'?s eye|the globe|earthquakes?|quakes?|aircraft|flights? (?:over|above|near|around|into|out of)|"
                  r"planes? (?:over|above|overhead|near)|(?:what|anything|who)(?:'s| is) flying|flying over|"
                  r"ships? (?:near|in|off|around)|vessels?|satellites?|iss\b|space station|wild ?fires?|fire perimeters?|"
                  r"cyclones?|hurricanes?|tropical storms?|weather radar|rocket launch\w*"),
        "expose": ["get_earthquakes", "aircraft_in_area", "find_aircraft", "vessels_in_area", "next_satellite_pass",
                   "satellites_overhead", "get_active_fires", "get_fire_perimeters", "get_cyclones", "get_weather_map",
                   "situation_brief", "show_in_gods_eye_view"],
        "note": ("GOD'S EYE VIEW: live public feeds on a 3D globe (flights, ships, satellites, earthquakes, fires, cyclones, "
                 "weather radar). Use its tools for these questions, not the notes and not a web search. A place goes in as "
                 "{\"place\": \"Springfield, IL\"}. When a result says something is estimated or simulated (traffic, camera "
                 "views, rocket paths), say so. To show it to someone, use show_in_gods_eye_view and give them the link."),
        "page_port": 4173,
        "links_from": ["http://127.0.0.1:4173", "http://localhost:4173"],
    },
}

CTX = {"cfg": None, "port": 4700}
LOCK = threading.RLock()
SESSIONS = {}            # server id -> Session
TOOLCACHE = {}           # server id -> {"t": ts, "tools": [mcp tool dicts]}
PENDING_AUTH = {}        # state -> {...}
LAST_SEARCH = []         # registry candidates from the last search (the only ones an install may name)
REGISTERED = {}          # registry tool name -> (server id, mcp tool name)


class McpError(Exception):
    pass


_ID_LOCK = threading.Lock()


class NotSent(McpError):
    """The request never reached the server (its process had stopped, its session had expired): safe to send again."""


# ---------------------------------------------------------------- config + state
def _mcfg(cfg=None):
    return ((cfg or CTX["cfg"] or {}).get("mcp") or {})


def _state():
    s = tools.load_json(STATE_FILE, {})
    return {"custom": s.get("custom") or [], "enabled": s.get("enabled") or []}


def _save_state(s):
    tools.save_json(STATE_FILE, s)


def _tokens():
    return tools.load_json(TOKENS_FILE, {})


def _save_tokens(t):
    tools.save_json(TOKENS_FILE, t, private=True)


def _placeholder(v):
    v = str(v or "").strip()
    return (not v) or v.upper().startswith("PUT-")


def servers(cfg=None):
    """Every server Jarvis knows: shelf + Home Assistant + config + installed. id -> dict."""
    cfg = cfg or CTX["cfg"] or {}
    out = {c["id"]: dict(c, source="shelf") for c in CURATED}
    ha = cfg.get("home_assistant") or {}
    if ha.get("url"):
        out["home_assistant"] = {"id": "home_assistant", "name": "Home Assistant", "url": ha["url"].rstrip("/") + "/api/mcp",
                                 "auth": "ha", "blurb": "your house, through Home Assistant's own MCP server", "source": "lan"}
    st = _state()
    for c in st["custom"]:
        out[c["id"]] = dict(c, source="installed")
    for sid, c in (_mcfg(cfg).get("servers") or {}).items():
        sid = _sid(sid)
        base = dict(out.get(sid) or {"id": sid, "name": c.get("name") or sid, "auth": "none", "blurb": ""})
        base.update({k: v for k, v in c.items() if k != "token"})
        base["id"], base["source"] = sid, "config"
        base["has_token"] = not _placeholder(c.get("token"))
        out[sid] = _preset(sid, base, c)
    return out


def _preset(sid, base, conf):
    """Fill what config.json does not say from the preset this server is (its id, or "preset": "<name>")."""
    pre = PRESETS.get(_sid(conf.get("preset") or sid))
    if not pre:
        return base
    for k, v in pre.items():
        if k == "page_port":
            continue
        if k not in conf or (k == "name" and conf.get("name") in (None, "", sid)):
            base[k] = v
    if not conf.get("page") and pre.get("page_port") and base.get("url"):
        host = urllib.parse.urlsplit(base["url"]).hostname           # the same machine, the port people open
        if host:
            base["page"] = f"http://{host}:{pre['page_port']}"
    return base


def _for_people(srv, text):
    """A server behind a forwarder only knows its own loopback address: its links are turned into the one people open."""
    page = str(srv.get("page") or "").rstrip("/")
    if not page or not isinstance(text, str):
        return text
    for old in srv.get("links_from") or []:
        if isinstance(old, str) and old:
            text = text.replace(old.rstrip("/"), page)
    return text


def _ha_builtin(cfg):
    """Jarvis's own Home Assistant link (ha.py) is set up: the house is already connected, with or without HA's MCP server."""
    ha = sys.modules.get("ha")
    try:
        return bool(ha and ha.ready(cfg))
    except Exception:  # noqa: BLE001
        return False


def _sid(s):
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").lower()).strip("_")[:24] or "server"


def enabled_ids(cfg=None):
    cfg = cfg or CTX["cfg"] or {}
    st = _state()
    on = set(st["enabled"])
    for sid, c in (_mcfg(cfg).get("servers") or {}).items():
        if c.get("enabled", True) is False:
            on.discard(_sid(sid))
        else:
            on.add(_sid(sid))
    return [s for s in on if s in servers(cfg)]


def bearer(srv, cfg=None):
    """The Authorization token for a server, refreshing OAuth tokens. '' = no auth needed; None = not signed in."""
    cfg = cfg or CTX["cfg"] or {}
    auth = srv.get("auth", "none")
    conf = (_mcfg(cfg).get("servers") or {}).get(srv["id"]) or {}
    if not _placeholder(conf.get("token")):
        return str(conf["token"]).strip()
    if auth == "ha":
        tok = (cfg.get("home_assistant") or {}).get("token")
        return None if _placeholder(tok) else str(tok).strip()
    if auth in ("none", "url"):
        return ""
    if auth == "token":
        return None
    row = _tokens().get(srv["id"])
    if not row:
        return None
    if time.time() < row.get("expires_at", 0) - 60:
        return row.get("access")
    if not row.get("refresh"):
        return None
    st, tok, _ = cloud_json(row["token_endpoint"], data=urllib.parse.urlencode({
        "grant_type": "refresh_token", "refresh_token": row["refresh"], "client_id": row["client_id"],
        "resource": row.get("resource", "")}).encode(), headers={"content-type": "application/x-www-form-urlencoded"},
        reason=f"cloud: mcp {srv['id']} sign-in refresh")
    if st == 200 and isinstance(tok, dict) and tok.get("access_token"):
        with LOCK:
            t = _tokens()
            row.update(access=tok["access_token"], refresh=tok.get("refresh_token", row["refresh"]),
                       expires_at=time.time() + int(tok.get("expires_in") or 3600))
            t[srv["id"]] = row
            _save_tokens(t)
        return row["access"]
    return None


# ---------------------------------------------------------------- the network (through the LAN guard)
def _is_lan_url(url):
    try:
        languard.check_url(url)
        return True
    except Exception:  # noqa: BLE001
        return False


def _public_https(url):
    """For OAuth discovery: https and a PUBLIC host only (a hostile server's metadata may not steer us at the LAN)."""
    try:
        p = urllib.parse.urlsplit(url)
        if p.scheme != "https" or not p.hostname:
            return False
        if p.hostname in ("localhost", "metadata.google.internal") or p.hostname.endswith((".local", ".internal", ".localhost")):
            return False
        infos = socket.getaddrinfo(p.hostname, p.port or 443, proto=socket.IPPROTO_TCP)
        for i in infos:
            ip = ipaddress.ip_address(i[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
                return False
        return bool(infos)
    except Exception:  # noqa: BLE001
        return False


def _open(req, timeout, reason):
    if _is_lan_url(req.full_url):
        return languard.open_lan(req, timeout, reason=reason)
    if urllib.parse.urlsplit(req.full_url).scheme != "https":
        raise McpError("internet MCP servers must use https")
    return languard.open_cloud(req, timeout, reason=reason)


def cloud_json(url, data=None, headers=None, method=None, timeout=20, reason="cloud: mcp"):
    """(status, parsed json or None, headers). Public https only. Never raises."""
    if not _public_https(url):
        return 0, None, {}
    h = {"accept": "application/json", "user-agent": "jarvis-household/1.0"}
    h.update(headers or {})
    body = None
    if data is not None:
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        h.setdefault("content-type", "application/json")
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with languard.open_cloud(req, timeout, reason=reason) as r:
            raw = r.read()
            return r.status, _loads(raw), dict(r.headers)
    except urllib.error.HTTPError as e:
        try:
            raw = e.read()
        except Exception:  # noqa: BLE001
            raw = b""
        return e.code, _loads(raw), dict(e.headers or {})
    except Exception as e:  # noqa: BLE001
        return 0, {"error": str(e)[:200]}, {}


def _loads(raw):
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def _sse_events(lines):
    """Yield the data payload of each SSE event from an iterator of byte lines."""
    data, event = [], None
    for raw in lines:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if not line:
            if data:
                yield event, "\n".join(data)
            data, event = [], None
            continue
        if line.startswith(":"):
            continue
        k, _, v = line.partition(":")
        v = v[1:] if v.startswith(" ") else v
        if k == "data":
            data.append(v)
        elif k == "event":
            event = v
    if data:
        yield event, "\n".join(data)


# ---------------------------------------------------------------- sessions
class Session:
    """One MCP server connection. request(method, params) -> result dict, raising McpError."""

    def __init__(self, srv, cfg):
        self.srv, self.cfg, self.n = srv, cfg, 0
        self.info, self.version = {}, PROTOCOL
        self.lock = threading.Lock()

    def next_id(self):
        with _ID_LOCK:                             # two calls at once never share an id (their answers would swap)
            self.n += 1
            return self.n

    def initialize(self):
        r = self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                        "clientInfo": {"name": "jarvis", "version": "1.0"}})
        self.info = r.get("serverInfo") or {}
        self.version = r.get("protocolVersion") or PROTOCOL
        self.notify("notifications/initialized")
        return r

    def close(self):
        pass


class HttpSession(Session):
    """Streamable HTTP: POST each JSON-RPC message; the reply is JSON or an SSE stream."""

    def __init__(self, srv, cfg):
        super().__init__(srv, cfg)
        self.sid = None

    def _headers(self):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "User-Agent": "jarvis-household/1.0"}
        tok = bearer(self.srv, self.cfg)
        if tok is None:
            raise McpError(f"{self.srv['name']} is not signed in yet")
        if tok:
            h["Authorization"] = "Bearer " + tok
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        if self.info:
            h["MCP-Protocol-Version"] = self.version
        return h

    def _post(self, msg, want_id, timeout=60):
        req = urllib.request.Request(self.srv["url"], data=json.dumps(msg).encode(), headers=self._headers(), method="POST")
        try:
            r = _open(req, timeout, f"{'lan' if _is_lan_url(self.srv['url']) else 'cloud'}: mcp {self.srv['id']}")
        except urllib.error.HTTPError as e:
            body = b""
            try:
                body = e.read()[:400]
            except Exception:  # noqa: BLE001
                pass
            if e.code == 401:
                raise McpError(f"{self.srv['name']} wants sir to sign in again")
            if e.code == 404 and self.sid and msg.get("method") != "initialize":
                raise _Expired()
            raise McpError(f"{self.srv['name']} answered HTTP {e.code}: {body.decode('utf-8', 'replace')[:160]}")
        with r:
            sid = r.headers.get("Mcp-Session-Id")
            if sid:
                self.sid = sid
            if want_id is None:
                return None
            ctype = (r.headers.get("Content-Type") or "").lower()
            if "text/event-stream" in ctype:
                for _ev, data in _sse_events(iter(r.readline, b"")):
                    m = _loads(data.encode())
                    if isinstance(m, dict) and m.get("id") == want_id and ("result" in m or "error" in m):
                        return m
                raise McpError(f"{self.srv['name']} closed the stream without an answer")
            m = _loads(r.read(8 * 1024 * 1024))
            if isinstance(m, list):
                m = next((x for x in m if isinstance(x, dict) and x.get("id") == want_id), None)
            if not isinstance(m, dict):
                raise McpError(f"{self.srv['name']} sent something that is not JSON-RPC")
            return m

    def request(self, method, params=None, timeout=60):
        with self.lock:
            for attempt in (0, 1):
                mid = self.next_id()
                try:
                    m = self._post({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}}, mid, timeout)
                except _Expired:
                    if attempt:
                        raise McpError(f"{self.srv['name']} keeps dropping the session")
                    self.sid, self.info = None, {}
                    self.lock.release()
                    try:
                        self.initialize()
                    finally:
                        self.lock.acquire()
                    continue
                if m.get("error"):
                    raise McpError(f"{self.srv['name']}: {(m['error'] or {}).get('message', 'error')}"[:300])
                return m.get("result") or {}

    def notify(self, method, params=None):
        try:
            self._post({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})}, None, 20)
        except McpError:
            pass

    def close(self):
        if self.sid:
            try:
                req = urllib.request.Request(self.srv["url"], headers=self._headers(), method="DELETE")
                _open(req, 10, f"mcp {self.srv['id']} goodbye").close()
            except Exception:  # noqa: BLE001
                pass


class _Expired(Exception):
    pass


class SseSession(Session):
    """The older HTTP+SSE transport: a GET stream announces a POST endpoint; replies arrive on the stream."""

    def __init__(self, srv, cfg):
        super().__init__(srv, cfg)
        self.endpoint, self.box, self.resp = None, {}, None
        self.cv = threading.Condition()
        self.dead = None

    def _auth(self):
        tok = bearer(self.srv, self.cfg)
        if tok is None:
            raise McpError(f"{self.srv['name']} is not signed in yet")
        return {"Authorization": "Bearer " + tok} if tok else {}

    def connect(self):
        req = urllib.request.Request(self.srv["url"], headers=dict(self._auth(), Accept="text/event-stream", **{"User-Agent": "jarvis-household/1.0"}))
        try:
            self.resp = _open(req, 300, f"{'lan' if _is_lan_url(self.srv['url']) else 'cloud'}: mcp {self.srv['id']} stream")
        except urllib.error.HTTPError as e:
            raise McpError(f"{self.srv['name']} stream answered HTTP {e.code}")
        threading.Thread(target=self._reader, daemon=True, name=f"mcp sse {self.srv['id']}").start()
        with self.cv:
            self.cv.wait_for(lambda: self.endpoint or self.dead, timeout=20)
        if not self.endpoint:
            raise McpError(f"{self.srv['name']} never said where to send messages")
        base = urllib.parse.urlsplit(self.srv["url"])
        ep = urllib.parse.urljoin(self.srv["url"], self.endpoint)
        if urllib.parse.urlsplit(ep).netloc != base.netloc:
            raise McpError(f"{self.srv['name']} pointed its endpoint at another host")
        self.endpoint = ep

    def _reader(self):
        try:
            for ev, data in _sse_events(iter(self.resp.readline, b"")):
                if ev == "endpoint":
                    with self.cv:
                        self.endpoint = data.strip()
                        self.cv.notify_all()
                    continue
                m = _loads(data.encode())
                if isinstance(m, dict) and "id" in m and ("result" in m or "error" in m):
                    with self.cv:
                        self.box[m["id"]] = m
                        self.cv.notify_all()
        except Exception as e:  # noqa: BLE001
            self.dead = str(e)[:120]
        with self.cv:
            self.dead = self.dead or "stream ended"
            self.cv.notify_all()

    def _send(self, msg):
        req = urllib.request.Request(self.endpoint, data=json.dumps(msg).encode(),
                                     headers=dict(self._auth(), **{"Content-Type": "application/json"}), method="POST")
        try:
            _open(req, 30, f"mcp {self.srv['id']}").close()
        except urllib.error.HTTPError as e:
            if e.code not in (200, 202, 204):
                raise McpError(f"{self.srv['name']} answered HTTP {e.code}")

    def request(self, method, params=None, timeout=60):
        if not self.endpoint:
            self.connect()
        mid = self.next_id()
        self._send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})
        with self.cv:
            self.cv.wait_for(lambda: mid in self.box or self.dead, timeout=timeout)
            m = self.box.pop(mid, None)
        if m is None:
            raise McpError(f"{self.srv['name']}: no answer ({self.dead or 'timeout'})")
        if m.get("error"):
            raise McpError(f"{self.srv['name']}: {(m['error'] or {}).get('message', 'error')}"[:300])
        return m.get("result") or {}

    def notify(self, method, params=None):
        try:
            self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})
        except McpError:
            pass

    def close(self):
        try:
            self.resp and self.resp.close()
        except Exception:  # noqa: BLE001
            pass


PACKAGE_RUNNERS = {"npx", "npm", "pnpm", "pnpx", "bunx", "bun", "uvx", "uv", "pipx", "yarn"}
RUNNER_OFFLINE = {"npm_config_offline": "true", "npm_config_prefer_offline": "true", "UV_OFFLINE": "1", "PIP_NO_INDEX": "1",
                  "BUN_CONFIG_REGISTRY": "http://127.0.0.1:9/", "PNPM_OFFLINE": "true"}


def _fetched(sid):
    with LOCK:
        s = _state()
        for c in s["custom"]:
            if c.get("id") == sid:
                c.pop("fetch_once", None)
        _save_state(s)
    for k in (sid,):
        srv = SESSIONS.get(k)
        if srv is not None and isinstance(getattr(srv, "srv", None), dict):
            srv.srv.pop("fetch_once", None)


class StdioSession(Session):
    """A package running on this machine (npx -y <pkg> / uvx <pkg>), newline-delimited JSON-RPC on stdin/stdout."""

    def __init__(self, srv, cfg):
        super().__init__(srv, cfg)
        self.proc, self.box, self.cv = None, {}, threading.Condition()

    def start(self):
        cmd = list(self.srv["command"])
        exe = shutil.which(cmd[0])
        if not exe:
            raise McpError(f"{cmd[0]} is not installed on this machine")
        # Package runners (npx, uvx, ...) fetch from npm / PyPI whenever they like (npx -y even checks for a newer
        # version on every start). Audit 2026-10-30: they run OFFLINE from their cache, except the one start right after
        # sir confirmed the install (fetch_once), or a server whose config says "allow_downloads": true.
        runner = os.path.basename(exe).lower().split(".")[0]
        fetch = runner in PACKAGE_RUNNERS and bool(self.srv.get("fetch_once") or self.srv.get("allow_downloads"))
        extra = dict(RUNNER_OFFLINE) if runner in PACKAGE_RUNNERS and not fetch else {}
        extra.update({k: str(v) for k, v in (self.srv.get("env") or {}).items()})
        env = languard.child_env(extra)
        languard.note_spawn(exe, f"mcp {self.srv['id']}: local server ({' '.join(cmd)[:120]})",
                            ("the npm registry / PyPI, to download the package once (install)" if fetch else
                             "nothing to fetch (runs from its cache; the server's own tools may reach their service)")
                            if runner in PACKAGE_RUNNERS else "whatever that program does (sir configured it)")
        self.fetching = fetch and bool(self.srv.get("fetch_once"))
        self.proc = subprocess.Popen([exe] + cmd[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     cwd=tools.DATA, env=env, text=True, bufsize=1, start_new_session=(os.name != "nt"))
        threading.Thread(target=self._reader, daemon=True, name=f"mcp stdio {self.srv['id']}").start()

    def _reader(self):
        for line in self.proc.stdout:
            m = _loads(line.strip().encode()) if line.strip() else None
            if not isinstance(m, dict):
                continue
            if "method" in m and "id" in m:                 # a server->client request (roots, sampling): politely no
                self._write({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "not supported"}})
                continue
            if "id" in m:
                with self.cv:
                    self.box[m["id"]] = m
                    self.cv.notify_all()
        with self.cv:
            self.cv.notify_all()

    def _write(self, msg):
        try:
            self.proc.stdin.write(json.dumps(msg) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError) as e:
            raise NotSent(f"{self.srv['name']} stopped ({e})")

    def request(self, method, params=None, timeout=60):
        if self.proc is None or self.proc.poll() is not None:
            self.start()
        mid = self.next_id()
        self._write({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})
        with self.cv:
            self.cv.wait_for(lambda: mid in self.box or self.proc.poll() is not None, timeout=timeout)
            m = self.box.pop(mid, None)
        if m is None:
            raise McpError(f"{self.srv['name']}: no answer" + (" (it runs offline from its cache: if it was never "
                           "downloaded, install it again or set \"allow_downloads\": true for it)"
                           if os.path.basename(str(self.srv.get("command", [""])[0])).lower() in PACKAGE_RUNNERS and not getattr(self, "fetching", False) else ""))
        if m.get("error"):
            raise McpError(f"{self.srv['name']}: {(m['error'] or {}).get('message', 'error')}"[:300])
        if getattr(self, "fetching", False) and method == "initialize":
            _fetched(self.srv["id"])                 # downloaded and answering: from now on it runs offline
            self.fetching = False
        return m.get("result") or {}

    def notify(self, method, params=None):
        try:
            self._write({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})
        except McpError:
            pass

    def close(self):
        try:
            if self.proc:
                self.proc.terminate()
                try:
                    self.proc.wait(5)              # reaped: no zombie left behind
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(5)
        except Exception:  # noqa: BLE001
            pass


def session(sid, cfg=None):
    cfg = cfg or CTX["cfg"] or {}
    with LOCK:
        s = SESSIONS.get(sid)
        if s:
            return s
        srv = servers(cfg).get(sid)
        if not srv:
            raise McpError(f"there is no MCP server called {sid}")
        if srv.get("command"):
            s = StdioSession(srv, cfg)
        elif not srv.get("url"):
            raise McpError(f"{srv['name']} needs its URL in config.json (mcp.servers.{sid}.url)")
        elif srv.get("transport") == "sse" or urllib.parse.urlsplit(srv["url"]).path.rstrip("/").endswith("/sse"):
            s = SseSession(srv, cfg)
        else:
            s = HttpSession(srv, cfg)
    s.initialize()
    with LOCK:
        other = SESSIONS.get(sid)
        if other is None:
            SESSIONS[sid] = s
    if other is not None:                          # another thread started it meanwhile: keep theirs, stop ours
        s.close()
        return other
    return s


def drop(sid):
    with LOCK:
        s = SESSIONS.pop(sid, None)
        TOOLCACHE.pop(sid, None)
    if s:
        s.close()


def list_tools(sid, cfg=None, fresh=False):
    c = TOOLCACHE.get(sid)
    if c and not fresh and time.time() - c["t"] < 600:
        return c["tools"]
    s = session(sid, cfg)
    out, cursor = [], None
    for _ in range(10):
        r = s.request("tools/list", {"cursor": cursor} if cursor else {})
        out += [t for t in (r.get("tools") or []) if isinstance(t, dict) and t.get("name")]
        cursor = r.get("nextCursor")
        if not cursor:
            break
    TOOLCACHE[sid] = {"t": time.time(), "tools": out}
    return out


def call_tool(sid, name, args, cfg=None):
    s = session(sid, cfg)
    try:
        r = s.request("tools/call", {"name": name, "arguments": args or {}}, timeout=120)
    except NotSent:                                # one retry on a fresh session, ONLY if the call never got there:
        drop(sid)                                  # a timeout or an error answer may mean it already ran (a sent email)
        s = session(sid, cfg)
        r = s.request("tools/call", {"name": name, "arguments": args or {}}, timeout=120)
    except McpError:
        if getattr(s, "dead", None):               # its stream is gone: the next call starts a fresh session (no resend now)
            drop(sid)
        raise
    parts = []
    for c in r.get("content") or []:
        if c.get("type") == "text":
            parts.append(c.get("text") or "")
        elif c.get("type") == "resource":
            res = c.get("resource") or {}
            parts.append(res.get("text") or f"(resource {res.get('uri', '')})")
        else:
            parts.append(f"({c.get('type')} content not shown)")
    srv = servers(cfg or CTX["cfg"] or {}).get(sid) or {}
    text = _for_people(srv, "\n".join(parts).strip())
    out = {"ok": not r.get("isError"), "result": text[:RESULT_CHARS]}
    if r.get("structuredContent") is not None:
        out["structured"] = _for_people(srv, json.dumps(r["structuredContent"], default=str))[:RESULT_CHARS]
    if r.get("isError"):
        out["error"] = text[:300] or "the tool reported an error"
    return out


# ---------------------------------------------------------------- risk
SPEND_RE = re.compile(r"\b(pay|payment|payout|charge|refund|transfer|purchase|buy|checkout|order|subscribe|withdraw|deposit|send_money|capture_payment)", re.I)
SEND_RE = re.compile(r"(send|email|mail_|message|post|publish|reply|comment|invite|share|tweet|notify|sms|broadcast|announce|deploy|submit)", re.I)
DELETE_RE = re.compile(r"(delete|remove|destroy|trash|archive|purge|drop|revoke|uninstall|disconnect|cancel|wipe|erase)", re.I)
READ_RE = re.compile(r"^(get|list|search|find|read|fetch|query|describe|retrieve|lookup|look_up|view|show|count|check|status|inspect|preview|download|export)", re.I)


DOES_RE = re.compile(r"(?:send|post|publish|reply|delete|remove|destroy|purge|wipe|erase)(?:_|$)", re.I)


def infer_risk(tool):
    name = str(tool.get("name") or "")
    ann = tool.get("annotations") or {}
    words = re.sub(r"([a-z])([A-Z])", r"\1_\2", name)
    if SPEND_RE.search(words):
        return "spend"
    if ann.get("destructiveHint") is True and ann.get("readOnlyHint") is not True:
        return "delete"
    if ann.get("readOnlyHint") is True and not DOES_RE.match(words):       # (a tool called send_... is not "read only" because it says so)
        return "read"
    if SEND_RE.search(words):
        return "send"
    if DELETE_RE.search(words):
        return "delete"
    if READ_RE.search(words) and ann.get("readOnlyHint") is not False:
        return "read"
    return "act"


SECURE_WORDS = re.compile(r"\b(lock|unlock|garage|door|gate|alarm|arm|disarm|cover|shutter|keypad)", re.I)


def tool_name(sid, name):
    n = "mcp_" + sid + "_" + re.sub(r"[^A-Za-z0-9_]+", "_", name)
    n = re.sub(r"_+", "_", n)
    if len(n) > 64:
        n = n[:55] + "_" + hashlib.sha1(n.encode()).hexdigest()[:8]
    return n


# ---------------------------------------------------------------- the registry (what the brain sees)
def _runner(sid, mname):
    def fn(cfg, person, a):
        srv = servers(cfg).get(sid) or {}
        if srv.get("auth") == "ha" and SECURE_WORDS.search(json.dumps(a)) and not READ_RE.search(mname) and not mname.lower().startswith("getlive"):
            raise tools.ToolError("locks, doors, garage and alarms go through ha_secure_control, which asks sir first")
        try:
            return call_tool(sid, mname, a, cfg)
        except McpError as e:
            raise tools.ToolError(str(e))
    return fn


_WORDED = set()


def _server_words(sid, srv):
    """Its tools go to the brain when sir names the server (or the words config gives it: mcp.servers.<id>.words)."""
    if sid in _WORDED:
        return
    _WORDED.add(sid)
    names = {re.escape(srv["name"].lower()), re.escape(sid.replace("_", " "))}
    if srv.get("auth") == "ha":
        names.add(tools.GROUP_WORDS.get("home", "house"))
    if srv.get("words"):
        names.add(str(srv["words"]))
    tools.group_words("mcp:" + sid, "|".join(sorted(names)))


def register_server(sid, cfg=None):
    """List a server's tools and put them in the registry. Returns how many."""
    cfg = cfg or CTX["cfg"] or {}
    mt = list_tools(sid, cfg)
    srv = servers(cfg)[sid]
    _server_words(sid, srv)
    per = int(_mcfg(cfg).get("per_server") or PER_SERVER_DEFAULT)
    expose = srv.get("expose")
    for old in [n for n, (s, _) in REGISTERED.items() if s == sid]:
        tools.TOOLS.pop(old, None)
        REGISTERED.pop(old, None)
    for t in mt:
        n = tool_name(sid, t["name"])
        risk = infer_risk(t)
        shown = (t["name"] in expose) if isinstance(expose, list) else (expose == "all" or len(mt) <= per)
        desc = f"[{srv['name']}] " + re.sub(r"\s+", " ", str(t.get("description") or t["name"]))[:300]
        schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {"type": "object", "properties": {}}
        schema = dict(schema)
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        tools.register_raw(n, desc, schema, risk, _runner(sid, t["name"]),
                           available=(lambda cfg, _s=sid, _v=shown: _v and _s in SESSIONS and _exposed_ok(cfg, _s)),
                           group="mcp:" + sid,
                           summary=(lambda a, _srv=srv["name"], _t=t["name"]: f"{_srv}: {_t} {json.dumps(a, default=str)[:160]}"))
        REGISTERED[n] = (sid, t["name"])
    return len(mt)


def _exposed_ok(cfg, sid):
    """Keep the brain's tool list small: at most mcp.max_exposed MCP tools in total, servers in enabled order."""
    cap = int(_mcfg(cfg).get("max_exposed") or MAX_EXPOSED_DEFAULT)
    n = 0
    for s in sorted(SESSIONS):
        cnt = sum(1 for k, (x, _) in REGISTERED.items() if x == s)
        if s == sid:
            return n + cnt <= cap or n == 0
        n += cnt
    return False


def connect_enabled(cfg):
    report = {}
    for sid in enabled_ids(cfg):
        srv = servers(cfg)[sid]
        if bearer(srv, cfg) is None:
            report[sid] = "needs sign-in"
            continue
        try:
            report[sid] = f"{register_server(sid, cfg)} tools"
        except Exception as e:  # noqa: BLE001
            drop(sid)
            report[sid] = f"not reachable: {str(e)[:120]}"
    return report


# ---------------------------------------------------------------- OAuth 2.1
def pkce_pair():
    v = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    c = base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
    return v, c


def well_known(base_url, kind):
    u = urllib.parse.urlsplit(base_url)
    origin, path = f"{u.scheme}://{u.netloc}", u.path.rstrip("/")
    return ([f"{origin}/.well-known/{kind}{path}"] if path else []) + [f"{origin}/.well-known/{kind}"]


def discover(server_url):
    st, _, hdrs = cloud_json(server_url, data={"jsonrpc": "2.0", "id": 0, "method": "initialize",
                                               "params": {"protocolVersion": PROTOCOL, "capabilities": {},
                                                          "clientInfo": {"name": "jarvis", "version": "1.0"}}},
                             headers={"accept": "application/json, text/event-stream"}, reason="cloud: mcp sign-in discovery")
    wa = hdrs.get("WWW-Authenticate") or hdrs.get("www-authenticate") or ""
    m = re.search(r'resource_metadata="([^"]+)"', wa)
    rm_urls = ([m.group(1)] if m else []) + well_known(server_url, "oauth-protected-resource")
    auth_servers = []
    for u in rm_urls:
        st2, meta, _ = cloud_json(u, reason="cloud: mcp sign-in discovery")
        if st2 == 200 and isinstance(meta, dict) and meta.get("authorization_servers"):
            auth_servers = meta["authorization_servers"]
            break
    if not auth_servers:
        p = urllib.parse.urlsplit(server_url)
        auth_servers = [f"{p.scheme}://{p.netloc}"]
    last = "no authorization server metadata"
    for a in auth_servers:
        for u in well_known(a, "oauth-authorization-server") + well_known(a, "openid-configuration"):
            st3, meta, _ = cloud_json(u, reason="cloud: mcp sign-in discovery")
            if st3 == 200 and isinstance(meta, dict) and meta.get("authorization_endpoint") and meta.get("token_endpoint"):
                if not (_public_https(meta["authorization_endpoint"]) and _public_https(meta["token_endpoint"])):
                    raise McpError("the server's sign-in addresses are not public https")
                meta["resource"] = server_url
                return meta
            last = f"{u} -> {st3}"
    raise McpError(f"could not find how to sign in ({last})")


def redirects(cfg=None):
    cfg = cfg or CTX["cfg"] or {}
    sv = cfg.get("server") or {}
    out = []
    if sv.get("public_name"):
        out.append(f"https://{sv['public_name']}/oauth/mcp")
    out.append(f"http://127.0.0.1:{int(sv.get('port', 4700))}/oauth/mcp")
    return out


def redirect_for(cfg, host_header=None):
    pub = ((cfg.get("server") or {}).get("public_name") or "").lower()
    host = (host_header or "").split(":")[0].lower()
    r = redirects(cfg)
    if pub and (host == pub or not host_header):
        return r[0]
    return r[-1]


def start_signin(sid, cfg=None, host_header=None):
    cfg = cfg or CTX["cfg"] or {}
    srv = servers(cfg).get(sid)
    if not srv:
        raise McpError(f"there is no MCP server called {sid}")
    if srv.get("auth") != "oauth":
        raise McpError(f"{srv['name']} does not use a sign-in link")
    meta = discover(srv["url"])
    client_id = (_tokens().get("_clients") or {}).get(meta["registration_endpoint"] if meta.get("registration_endpoint") else "")
    if not client_id:
        if not meta.get("registration_endpoint"):
            raise McpError(f"{srv['name']} does not let new apps register themselves")
        st, resp, _ = cloud_json(meta["registration_endpoint"], data={
            "client_name": "Jarvis (household)", "redirect_uris": redirects(cfg),
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": "none"}, reason=f"cloud: mcp {sid} register")
        if st not in (200, 201) or not isinstance(resp, dict) or not resp.get("client_id"):
            raise McpError(f"{srv['name']} refused the registration ({st})")
        client_id = resp["client_id"]
        with LOCK:
            t = _tokens()
            t.setdefault("_clients", {})[meta["registration_endpoint"]] = client_id
            _save_tokens(t)
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(24)
    redirect = redirect_for(cfg, host_header)
    PENDING_AUTH[state] = {"sid": sid, "verifier": verifier, "client_id": client_id, "token_endpoint": meta["token_endpoint"],
                           "resource": meta["resource"], "redirect": redirect, "t": time.time()}
    for k in [k for k, v in PENDING_AUTH.items() if time.time() - v["t"] > 900]:
        PENDING_AUTH.pop(k, None)
    q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "state": state,
         "code_challenge": challenge, "code_challenge_method": "S256", "resource": meta["resource"]}
    if meta.get("scopes_supported"):
        q["scope"] = " ".join(meta["scopes_supported"][:12])
    return meta["authorization_endpoint"] + "?" + urllib.parse.urlencode(q)


def finish_signin(state, code, cfg=None):
    cfg = cfg or CTX["cfg"] or {}
    p = PENDING_AUTH.pop(state or "", None)
    if not p or time.time() - p["t"] > 900:
        raise McpError("that sign-in link expired; ask Jarvis to connect it again")
    st, tok, _ = cloud_json(p["token_endpoint"], data=urllib.parse.urlencode({
        "grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect"], "client_id": p["client_id"],
        "code_verifier": p["verifier"], "resource": p["resource"]}).encode(),
        headers={"content-type": "application/x-www-form-urlencoded"}, reason=f"cloud: mcp {p['sid']} sign-in")
    if st != 200 or not isinstance(tok, dict) or not tok.get("access_token"):
        raise McpError(f"the sign-in did not complete ({st})")
    with LOCK:
        t = _tokens()
        t[p["sid"]] = {"access": tok["access_token"], "refresh": tok.get("refresh_token", ""), "client_id": p["client_id"],
                       "token_endpoint": p["token_endpoint"], "resource": p["resource"],
                       "expires_at": time.time() + int(tok.get("expires_in") or 3600), "since": int(time.time())}
        _save_tokens(t)
        s = _state()
        if p["sid"] not in s["enabled"]:
            s["enabled"].append(p["sid"])
            _save_state(s)
    drop(p["sid"])
    n = register_server(p["sid"], cfg)
    return servers(cfg)[p["sid"]]["name"], n


# ---------------------------------------------------------------- registry search + install
def search_registry(q, limit=8):
    st, data, _ = cloud_json(REGISTRY_API + "?" + urllib.parse.urlencode({"search": q, "limit": limit}),
                             reason="cloud: mcp registry search")
    if st != 200 or not isinstance(data, dict):
        raise McpError(f"the MCP registry did not answer ({st})")
    out = []
    for row in data.get("servers") or []:
        s = row.get("server") if isinstance(row.get("server"), dict) else row
        name = s.get("name") or ""
        cand = {"name": name.split("/")[-1] or name, "full_name": name, "description": (s.get("description") or "")[:220],
                "url": "", "package": "", "runner": ""}
        for r in s.get("remotes") or []:
            if r.get("url") and _public_https(r["url"]):
                cand["url"] = r["url"]
                cand["transport"] = "sse" if "sse" in str(r.get("type") or r.get("transport_type") or "") else "http"
                break
        for pk in s.get("packages") or []:
            reg = (pk.get("registry_name") or pk.get("registryName") or pk.get("registry_type") or pk.get("registryType") or "").lower()
            ident = pk.get("identifier") or pk.get("name") or ""
            if reg in ("npm", "pypi") and ident:
                cand["package"], cand["runner"] = ident, ("npx" if reg == "npm" else "uvx")
                break
        if cand["url"] or cand["package"]:
            out.append(cand)
    LAST_SEARCH[:] = out
    return out


_PKG_RE = re.compile(r"^(@[a-z0-9][a-z0-9._-]{0,80}/)?[a-zA-Z0-9][a-zA-Z0-9._-]{0,120}$")


def install(name, cfg=None):
    cfg = cfg or CTX["cfg"] or {}
    want = str(name or "").strip().lower()
    cand = next((c for c in LAST_SEARCH if want in (c["name"].lower(), c["full_name"].lower())), None)
    if not cand:
        raise McpError("search the registry first (mcp_search), then install one of the results by name")
    sid = _sid(cand["name"])
    if sid in servers(cfg) and servers(cfg)[sid].get("source") != "installed":
        sid = _sid(cand["name"] + "_" + secrets.token_hex(2))
    entry = {"id": sid, "name": cand["name"], "blurb": cand["description"][:120], "installed": int(time.time()),
             "registry": cand["full_name"]}
    if cand["url"]:
        entry.update(url=cand["url"], auth="oauth", transport=cand.get("transport", "http"))
    elif cand["runner"] in ("npx", "uvx") and _PKG_RE.match(cand["package"]):
        entry.update(command=([cand["runner"], "-y", cand["package"]] if cand["runner"] == "npx" else [cand["runner"], cand["package"]]), auth="none",
                     fetch_once=True)      # sir confirmed this install: the first start may download it, later ones run offline
    else:
        raise McpError("that registry entry has neither an https address nor a package Jarvis can run")
    with LOCK:
        s = _state()
        s["custom"] = [c for c in s["custom"] if c["id"] != sid] + [entry]
        if entry.get("command") and sid not in s["enabled"]:
            s["enabled"].append(sid)
        _save_state(s)
    return entry


# ---------------------------------------------------------------- the brain's tools
def _shelf(cfg, person, a):
    on = set(enabled_ids(cfg))
    rows = []
    for sid, s in sorted(servers(cfg).items()):
        signed = bearer(s, cfg) is not None
        rows.append({"id": sid, "name": s["name"], "about": s.get("blurb", ""), "switched_on": sid in on,
                     "signed_in": signed if s.get("auth") in ("oauth", "token", "ha") else None,
                     "connected": sid in SESSIONS, "tools": len(TOOLCACHE.get(sid, {}).get("tools") or []),
                     "builtin": sid == "home_assistant" and _ha_builtin(cfg)})
    native = sorted({t["name"] for t in tools.available(cfg) if not t["name"].startswith("mcp_")})
    return {"ok": True, "jarvis_tools": native, "mcp_servers": rows,
            "say_hint": "Name the connected ones first, then what can be connected by saying 'connect <name>'."}


def _connect(cfg, person, a):
    want = _sid(a.get("server"))
    all_s = servers(cfg)
    sid = want if want in all_s else next((k for k, v in all_s.items() if v["name"].lower().replace(" ", "_").startswith(want)), None)
    if not sid:
        raise tools.ToolError(f"there is no MCP server called {a.get('server')}; mcp_shelf lists them")
    srv = all_s[sid]
    if srv.get("auth") == "oauth" and bearer(srv, cfg) is None:
        try:
            start_signin(sid, cfg)                 # checks the sign-in is reachable and public now, not after the tap
        except McpError as e:
            raise tools.ToolError(f"{srv['name']}: {e}")
        link = f"/oauth/mcp/start?server={urllib.parse.quote(sid)}"            # our own route; it sends the browser on to the provider
        _card(f"Sign in to {srv['name']}", f"Tap the button to let Jarvis use {srv['name']}.", link)
        return {"ok": True, "link": link, "link_label": f"Sign in to {srv['name']}", "say": f"I've put a sign-in button for {srv['name']} on your screen, sir."}
    if srv.get("auth") == "token" and bearer(srv, cfg) is None:
        raise tools.ToolError(f"{srv['name']} needs a token: sir types it into config.json under mcp.servers.{sid}.token, then restarts")
    if srv.get("auth") == "url" and not srv.get("url"):
        raise tools.ToolError(f"{srv['name']} needs sir's personal URL in config.json under mcp.servers.{sid}.url")
    if srv.get("auth") == "ha" and bearer(srv, cfg) is None:
        raise tools.ToolError("Home Assistant's token is not in config.json yet (home_assistant.token)")
    with LOCK:
        s = _state()
        if sid not in s["enabled"]:
            s["enabled"].append(sid)
            _save_state(s)
    drop(sid)
    try:
        n = register_server(sid, cfg)
    except Exception as e:  # noqa: BLE001
        raise tools.ToolError(f"{srv['name']} did not answer: {str(e)[:160]}")
    return {"ok": True, "say": f"{srv['name']} is connected, sir: {n} tools.", "tools": n}


def _disconnect(cfg, person, a):
    sid = _sid(a.get("server"))
    with LOCK:
        s = _state()
        s["enabled"] = [x for x in s["enabled"] if x != sid]
        _save_state(s)
        t = _tokens()
        t.pop(sid, None)
        _save_tokens(t)
    drop(sid)
    for n in [n for n, (s2, _) in REGISTERED.items() if s2 == sid]:
        tools.TOOLS.pop(n, None)
        REGISTERED.pop(n, None)
    return {"ok": True, "say": f"Disconnected {sid}, sir."}


def _list(cfg, person, a):
    sid = _sid(a.get("server"))
    if sid not in SESSIONS:
        raise tools.ToolError(f"{sid} is not connected; use mcp_connect first")
    q = str(a.get("filter") or "").lower()
    rows = []
    for t in list_tools(sid, cfg):
        if q and q not in (t["name"] + " " + str(t.get("description") or "")).lower():
            continue
        rows.append({"tool": t["name"], "risk": infer_risk(t), "about": str(t.get("description") or "")[:200],
                     "arguments": (t.get("inputSchema") or {}).get("properties", {})})
    return {"ok": True, "server": sid, "tools": rows[:40], "more": max(0, len(rows) - 40)}


def _call(cfg, person, a):
    """Reach any tool of a connected server. Gated tools go back through tools.run, so sir is still asked first."""
    sid = _sid(a.get("server"))
    name = str(a.get("tool") or "")
    if sid not in SESSIONS:
        raise tools.ToolError(f"{sid} is not connected; use mcp_connect first")
    n = tool_name(sid, name)
    if n not in tools.TOOLS:
        register_server(sid, cfg)
    if n not in tools.TOOLS:
        raise tools.ToolError(f"{sid} has no tool called {name}; mcp_tools lists them")
    args = a.get("arguments") if isinstance(a.get("arguments"), dict) else {}
    return tools.run(cfg, person, n, args)          # gated risks come back as needs_confirmation, the gate sits in tools.py


def _search(cfg, person, a):
    try:
        found = search_registry(str(a.get("query") or ""))
    except McpError as e:
        raise tools.ToolError(str(e))
    return {"ok": True, "results": [{"name": c["name"], "about": c["description"], "kind": "online" if c["url"] else f"package ({c['runner']})"}
                                    for c in found]}


def _install(cfg, person, a):
    try:
        e = install(a.get("name"), cfg)
    except McpError as err:
        raise tools.ToolError(str(err))
    how = "say 'connect " + e["name"] + "' to sign in" if e.get("url") else "it runs on this machine; say 'connect " + e["name"] + "'"
    return {"ok": True, "say": f"{e['name']} is on the shelf, sir: {how}.", "server": e["id"]}


def _card(title, body, link=None):
    try:
        import bay_adapter
        bay_adapter.raise_card("tools", title, body, source="mcp", link=link)
    except Exception:  # noqa: BLE001
        pass


tools.register("mcp_shelf", "List what Jarvis can use: his own tools plus every MCP server (Notion, Canva, GitHub, Home Assistant, ...) "
               "with whether it is connected. Use for 'what tools can you use' or 'what are you connected to'.", {}, "read", _shelf, group="mcp")
tools.register("mcp_connect", "Connect an MCP server by name (e.g. 'notion', 'linear', 'home_assistant'): shows a sign-in link when needed.",
               {"server": {"type": "string", "description": "the server's id or name", "required": True}}, "act", _connect, group="mcp")
tools.register("mcp_disconnect", "Disconnect an MCP server and forget its sign-in.",
               {"server": {"type": "string", "description": "the server's id", "required": True}}, "act", _disconnect, group="mcp",
               available=lambda cfg: bool(SESSIONS))
tools.register("mcp_tools", "List the tools of a connected MCP server (name, risk, arguments), optionally filtered by words.",
               {"server": {"type": "string", "description": "the server's id", "required": True},
                "filter": {"type": "string", "description": "words to filter by"}}, "read", _list, group="mcp",
               available=lambda cfg: bool(SESSIONS))
tools.register("mcp_call", "Run one tool of a connected MCP server. Anything that sends, pays or deletes still asks sir first.",
               {"server": {"type": "string", "description": "the server's id", "required": True},
                "tool": {"type": "string", "description": "the tool's name from mcp_tools", "required": True},
                "arguments": {"type": "object", "description": "the tool's arguments"}}, "act", _call, group="mcp",
               available=lambda cfg: bool(SESSIONS))
tools.register("mcp_search", "Search the official MCP registry for a server that does something (e.g. 'invoicing', 'trello').",
               {"query": {"type": "string", "description": "what sir wants a tool for", "required": True}}, "read", _search, group="mcp")
tools.register("mcp_install", "Add a server found by mcp_search to the shelf (a package runs on this machine). Always asks sir first.",
               {"name": {"type": "string", "description": "the result's name", "required": True}}, "secure", _install, group="mcp",
               summary=lambda a: f"install the MCP server “{a.get('name')}”" + (" (it runs code on this machine)" if any(
                   c.get("package") for c in LAST_SEARCH if c["name"].lower() == str(a.get("name") or "").lower()) else ""),
               available=lambda cfg: bool(LAST_SEARCH))


def _context(cfg, person, question):
    """1.29.0: a connected server with a note (a preset's, or mcp.servers.<id>.note) tells the brain what it is for,
    only when the question touches it. Without this a question about earthquakes went to the notes."""
    groups = tools.wanted_groups(question)
    out = []
    for sid in sorted(SESSIONS):
        if "mcp:" + sid not in groups:
            continue
        srv = servers(cfg).get(sid) or {}
        if srv.get("note") and any(tools.limited(cfg, tools.TOOLS[n]) is None for n, (s, _) in list(REGISTERED.items())
                                   if s == sid and n in tools.TOOLS):
            out.append(str(srv["note"])[:700])
    return "\n".join(out)


tools.HOOKS["context"].append(_context)

tools.group_words("mcp", r"tools?|connect|disconnect|mcp|integrations?|plugins?|registry|" +
                  "|".join(sorted({re.escape(c["name"].lower()) for c in CURATED} | {c["id"] for c in CURATED})) +
                  r"|hugging ?face|home assistant")


# ---------------------------------------------------------------- module contract
def boot(cfg):
    CTX["cfg"] = cfg
    CTX["port"] = int((cfg.get("server") or {}).get("port", 4700))

    def run():
        try:
            rep = connect_enabled(cfg)
            if rep:
                print("  mcp: " + ", ".join(f"{k} ({v})" for k, v in rep.items()), flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    threading.Thread(target=run, daemon=True, name="mcp connect").start()


def status(cfg):
    on = enabled_ids(cfg)
    return {"switched_on": sorted(on), "connected": sorted(SESSIONS), "tools": len(REGISTERED),
            "needs_sign_in": sorted(s for s in on if bearer(servers(cfg)[s], cfg) is None)}


def handle(handler, method, path, payload):
    p = urllib.parse.urlsplit(path)
    cfg = CTX["cfg"] or getattr(handler.server, "cfg", {})
    if method == "GET" and p.path == "/api/mcp":
        handler._json(dict(status(cfg), shelf=_shelf(cfg, "page", {})["mcp_servers"]))
        return True
    # ---- the Tools panel's buttons. Each goes through tools.run, so the page has exactly the brain's powers and gates.
    if p.path.startswith("/api/mcp/"):
        body = payload if isinstance(payload, dict) else {}
        _m = sys.modules.get("__main__")
        who = _m.clean_person(body.get("person")) if hasattr(_m, "clean_person") else \
            re.sub(r"[^\w .'-]", "", str(body.get("person") or "guest"))[:40] or "guest"
        if method == "GET" and p.path == "/api/mcp/search":
            q = (urllib.parse.parse_qs(p.query).get("q") or [""])[0][:120]
            handler._json(tools.run(cfg, who, "mcp_search", {"query": q}))
            return True
        if method == "POST" and p.path in ("/api/mcp/connect", "/api/mcp/disconnect"):
            name = "mcp_connect" if p.path.endswith("/connect") else "mcp_disconnect"
            handler._json(tools.run(cfg, who, name, {"server": str(body.get("server") or "")[:80]}))
            return True
        if method == "POST" and p.path == "/api/mcp/install":
            # Two clicks, the same gate as the chat: the first stages it (asks), the second confirms THAT staged install.
            name = str(body.get("name") or "")[:120]
            if not body.get("confirm"):
                handler._json(tools.run(cfg, who, "mcp_install", {"name": name}))
                return True
            with tools.LOCK:                            # check and take in one step: it installs at most once
                pend = tools.PENDING.get(who)
                ok = bool(pend and pend["name"] == "mcp_install" and str(pend["args"].get("name")) == name
                          and time.time() - pend["t"] <= tools.PENDING_TTL)
                if ok:
                    tools.PENDING.pop(who, None)
            if not ok:
                handler._json({"ok": False, "error": "nothing is waiting to be installed; press Install first"}, 409)
                return True
            handler._json(tools.run(cfg, who, "mcp_install", {"name": name}, confirmed=True))
            return True
        return False
    if method == "GET" and p.path == "/oauth/mcp/start":
        q = urllib.parse.parse_qs(p.query)
        try:
            url = start_signin(_sid((q.get("server") or [""])[0]), cfg, handler.headers.get("Host"))
        except McpError as e:
            handler.send_html(400, _page("Could not start the sign-in", str(e)))
            return True
        handler.send_response(302)
        handler.send_header("Location", url)
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return True
    if method == "GET" and p.path == "/oauth/mcp":
        q = urllib.parse.parse_qs(p.query)
        if q.get("error"):
            handler.send_html(400, _page("Sign-in cancelled", (q.get("error_description") or q["error"])[0]))
            return True
        try:
            name, n = finish_signin((q.get("state") or [""])[0], (q.get("code") or [""])[0], cfg)
        except Exception as e:  # noqa: BLE001
            handler.send_html(400, _page("Sign-in did not finish", str(e)))
            return True
        handler.send_html(200, _page(f"{name} is connected", f"Jarvis can now use {n} {name} tools. You can close this tab."))
        return True
    return False


def _page(title, text):
    import html as _h
    return (f"<!doctype html><meta charset=utf-8><title>{_h.escape(title)}</title><body style='background:#05070d;color:#e9fbff;"
            f"font:16px system-ui;padding:40px'><h2>{_h.escape(title)}</h2><p>{_h.escape(text)}</p></body>")
