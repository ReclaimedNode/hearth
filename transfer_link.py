#!/usr/bin/env python3
"""TRANSFER: move the one active Jarvis to the computer sir is sitting at, and back again.

Built on the shared database (store.py, see deploy/DATABASE-DESIGN.md): exactly one Jarvis holds the lease and runs the
background jobs; the others are relays. A transfer is a lease handoff plus a one-time, secured hand-over of settings.

  on the computer that should run Jarvis, in the Jarvis page:  "transfer to my machine"   (asks first; allowed people only)
      -> a download for this computer:  GET /jarvis/download?os=auto&ticket=<id>
         (the Jarvis code + "Jarvis.command" on a Mac, "Install Jarvis.cmd" + "Jarvis.ps1" on Windows; NO keys inside)
  the installer installs Jarvis in ~/Jarvis (Mac) or %LOCALAPPDATA%\\Jarvis (Windows), then:
      POST /api/transfer/hello  {ticket, commit, name, os, ip}     (only from the computer that asked)
      POST /api/transfer/reveal {ticket, pub, nonce}               -> both sides now show the same 6-digit code
      the page on that computer shows the code; sir presses "Yes, the codes match"   POST /api/transfer/confirm
      GET  /api/transfer/check?ticket=  -> the settings, sealed with the Diffie-Hellman key (once; then the ticket is spent)
  then "python3 transfer_link.py start": asks the active Jarvis to hand over (store.request_handoff), waits for the lease,
  and starts Jarvis here (server.py pulls the newest data and notes from the database and takes over).
  the page on that computer switches itself to http://127.0.0.1:4700; other devices keep using the hub's address.

  "transfer back to the server" (on the copy): flush, release the lease, exit; the hub's relay takes it back.
  GET /api/transfer/status: where Jarvis runs, this tab's transfer in progress, and whether this tab should switch.

The secret settings (database password, secret_key, keys) are never in a download or a URL. They travel once, encrypted
with a key both sides derived by Diffie-Hellman, after a 6-digit code computed from that exchange matched on both
screens (a machine in the middle cannot make the codes match), and only to the computer that asked.
"""
import base64
import hashlib
import hmac
import importlib.util
import io as _io
import json
import os
import re
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import hub_home  # noqa: E402
import languard  # noqa: E402  the copy's requests to the hub: LAN only, proxy variables ignored (audit 2026-10-30)
CONFIG = hub_home.kept("config.json")
AGENT_PATH = os.path.join(ROOT, "agent", "jarvis_hands_agent.py")
_spec = importlib.util.spec_from_file_location("jarvis_hands_agent_crypto", AGENT_PATH)
A = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(A)                       # the same DH group, commit, transcript and code as screen takeover

TICKET_TTL = 15 * 60
ATTEMPTS = 5
LIMIT = {}                                        # ip -> [times]
TICKETS = {}                                      # id -> ticket (memory only: a transfer is minutes long)
LOCK = threading.Lock()
STATE = {"cfg": {}, "leaving": False}
ID_RE = re.compile(r"^(?:[a-z0-9]{1,24}-)?[0-9a-f]{20}$")      # family mode: "<member id>-<hex>", so the front door knows whose
NAME_RE = re.compile(r"[^A-Za-z0-9 ._'-]")

try:
    import tools
except ImportError:                               # the installer's "receive" runs before Jarvis is set up
    tools = None


def _store():
    try:
        import store
        return store
    except Exception:  # noqa: BLE001
        return None


def db_on():
    S = _store()
    try:
        return bool(S and S.enabled())
    except Exception:  # noqa: BLE001
        return False


def people(cfg):
    tr = cfg.get("transfer") or {}
    if "people" in tr:                       # an explicit list, even empty (a child's Jarvis: nobody may move it)
        return [str(x) for x in tr.get("people") or []]
    t = (cfg.get("hands") or {}).get("people") or cfg.get("people") or []
    return [str(x) for x in t]


def allowed(cfg, person):
    return str(person or "").lower() in [p.lower() for p in people(cfg)]


def _client_ip():
    cur = getattr(tools, "CURRENT", None) if tools else None
    return getattr(cur, "client_ip", None) if cur is not None else None


def _limited(ip, n=6):
    now = time.time()
    with LOCK:
        for k in [k for k, v in LIMIT.items() if not v or now - v[-1] > 60]:
            LIMIT.pop(k, None)                    # (no address's history lives forever)
        hist = [t for t in LIMIT.get(ip, []) if now - t < 60] + [now]
        LIMIT[ip] = hist
    return len(hist) > n


def live(h):
    """Is this lease holder live? store.holder() says so itself ("live"); a bare expiry time is the fallback."""
    if not h or not h.get("instance"):
        return False
    if "live" in h:
        return bool(h["live"])
    try:
        return float(h.get("expires") or 0) > time.time()
    except (TypeError, ValueError):
        return False


def _expired(t):
    return time.time() - t["created"] > TICKET_TTL or t["state"] in ("delivered", "refused", "burned")


def my_ips():
    out = {"127.0.0.1", "::1", "localhost"}
    try:
        out.update(i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None))
    except OSError:
        pass
    return out


def lan_ip(toward="192.168.1.1"):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((toward, 9))                    # no packet is sent: this only picks the interface that would be used
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# ---------------------------------------------------------------- the sealed settings (encrypt-then-MAC, stdlib only)
def _keys(K, tr):
    return (hmac.new(K, b"jarvis-transfer enc|" + tr, hashlib.sha256).digest(),
            hmac.new(K, b"jarvis-transfer mac|" + tr, hashlib.sha256).digest())


def _stream(key, nonce, n):
    out, i = bytearray(), 0
    while len(out) < n:
        out += hmac.new(key, nonce + i.to_bytes(8, "big"), hashlib.sha256).digest()
        i += 1
    return bytes(out[:n])


def seal(K, tr, data):
    ek, mk = _keys(K, tr)
    nonce = secrets.token_bytes(16)
    ct = bytes(a ^ b for a, b in zip(data, _stream(ek, nonce, len(data))))
    tag = hmac.new(mk, nonce + ct, hashlib.sha256).digest()
    return base64.b64encode(nonce + tag + ct).decode()


def unseal(K, tr, box):
    raw = base64.b64decode(box)
    nonce, tag, ct = raw[:16], raw[16:48], raw[48:]
    ek, mk = _keys(K, tr)
    if not hmac.compare_digest(tag, hmac.new(mk, nonce + ct, hashlib.sha256).digest()):
        raise ValueError("the settings did not arrive intact")
    return bytes(a ^ b for a, b in zip(ct, _stream(ek, nonce, len(ct))))


# ---------------------------------------------------------------- what the new copy's config.json looks like
def copy_config(raw, name, ip, hub_url, hub_lan, hub_instance):
    """The hub's config, made right for a temporary copy on sir's computer."""
    c = json.loads(json.dumps(raw))
    db = c.setdefault("database", {})
    if name in (db.get("instance"), hub_instance):       # 2.0.5: two machines with the same host name are still two machines
        name += "-2"
    db["instance"] = name
    db["public_url"] = f"http://{ip}:4700"
    srv = c.setdefault("server", {})
    srv.update({"host": "0.0.0.0", "port": 4700, "trusted_proxies": []})      # the hub's relay forwards to it over the LAN
    if c.get("owner"):
        # family mode: the family sign-in stays on the hub. This copy answers only the hub's relay and this computer
        # itself, so nobody on the LAN can reach it directly and skip the sign-in.
        hub_host = urllib.parse.urlsplit(hub_lan or "").hostname
        srv["allow_clients"] = [h for h in (hub_host, "127.0.0.1", "::1") if h]
    c["transfer"] = dict(c.get("transfer") or {}, hub_url=hub_url, hub_lan_url=hub_lan, hub_instance=hub_instance)
    profiles = c.get("profiles") or {}
    for k in ("boot_voice", "boot_ears", "boot_brain"):
        v = c.get(k)
        if v == "local" and "network" in (profiles if k != "boot_brain" else (c.get("brains") or {})):
            c[k] = "network"                      # "local" on the hub means the hub's own CPU, not this computer
    c.pop("notes_dir", None)                      # notes come from the database into this copy's own notes/ folder
    tel = c.get("telephony")
    if isinstance(tel, dict) and str(tel.get("provider") or "").lower() == "asterisk":
        # The phone line lives on the hub (Asterisk runs there and registers with the carrier). The copy never gets
        # the carrier password or the ARI password; calls keep working through the hub while sir is on his computer.
        c["telephony"] = {"provider": "hub", "note": "the phone line stays on the hub (Asterisk runs there)"}
    if c.get("texts"):
        c["texts"] = {"note": "texting stays on the hub (the Mac answers only the hub)"}   # no token on the copy
    return c


# ---------------------------------------------------------------- tickets
def new_ticket(cfg, person, ip, os_hint=""):
    tid = secrets.token_hex(10)
    mid = str((cfg.get("owner") or {}).get("id") or "").lower()
    if re.fullmatch(r"[a-z0-9]{1,24}", mid):
        tid = f"{mid}-{tid}"                      # the family front door routes the new computer's calls by this prefix
    with LOCK:
        for k in [k for k, t in TICKETS.items() if _expired(t) or t["ip"] == ip]:
            TICKETS.pop(k, None)                  # one transfer per computer at a time
        TICKETS[tid] = {"id": tid, "ip": ip, "person": person, "created": time.time(), "state": "created", "os": os_hint,
                        "tries": 0}
    return TICKETS[tid]


def ticket_for(ip):
    with LOCK:
        live = [t for t in list(TICKETS.values()) if t["ip"] == ip and not _expired(t)]
    return sorted(live, key=lambda t: t["created"])[-1] if live else None


def public(t):
    if not t:
        return None
    out = {"id": t["id"], "state": t["state"], "name": t.get("name"), "os": t.get("os"),
           "expires_in": max(0, int(TICKET_TTL - (time.time() - t["created"]))),
           "download": f"/jarvis/download?os={t.get('os') or 'auto'}&ticket={t['id']}"}
    if t["state"] == "revealed":
        out["code"] = t["sas"]                    # shown on the page of the computer that asked, to compare with the installer
    return out


# ---------------------------------------------------------------- tools
def _need_db():
    if not db_on():
        raise tools.ToolError("the shared database isn't set up yet, sir; a transfer needs it (see deploy/sections/I.md)")


def _transfer_here(cfg, person, a):
    _need_db()
    if not allowed(cfg, person):
        raise tools.ToolError(f"only {', '.join(people(cfg))} may move me to another computer")
    S = _store()
    if not S.is_active():
        raise tools.ToolError("I'm only a relay here; ask the Jarvis that is running")
    ip = str(_client_ip() or "")                      # set by the server for this request; never taken from the arguments
    if not ip:
        raise tools.ToolError("ask from the Jarvis page on the computer you want me on")
    if ip in my_ips():
        raise tools.ToolError("I'm already running on this machine, sir")
    t = new_ticket(cfg, person, ip, str(a.get("os") or ""))
    return {"ok": True, "ticket": t["id"], "link": public(t)["download"], "link_label": "Download Jarvis for this computer",
            "say": "Very good, sir. Download Jarvis for this computer and open it; the page will show you a code to compare."}


def _transfer_back(cfg, person, a):
    _need_db()
    if not allowed(cfg, person):
        raise tools.ToolError(f"only {', '.join(people(cfg))} may move me")
    hub = (cfg.get("transfer") or {}).get("hub_url")
    if not hub:
        raise tools.ToolError("I'm already on the server, sir")
    S = _store()
    STATE["leaving"] = True
    S.flush()
    S.release()
    threading.Timer(2.0, lambda: os._exit(0)).start()   # after the answer has gone out; the hub's relay takes the lease back
    return {"ok": True, "hub_url": hub, "say": "Handing back to the server, sir. I'll be there in a moment."}


def _where(cfg, person, a):
    if not db_on():
        return {"ok": True, "say": "I run on this machine only; the shared database isn't set up.", "database": False}
    S = _store()
    h = S.holder() or {}
    me = S.instance()
    where = h.get("instance") or "nowhere yet"
    return {"ok": True, "running_on": where, "this_copy": me, "active_here": bool(S.is_active()),
            "say": f"I'm running on {where}, sir" + ("." if where == me else f"; this is {me}, passing your words along.")}


def register_tools():
    if tools is None:
        return
    tools.group_words("transfer", r"transfer|move (?:jarvis|yourself|you) |run (?:on|from) (?:my|this) (?:machine|computer|pc|mac)|"
                      r"where (?:are you|is jarvis) running|back to the (?:server|hub|vm)|hand (?:back|over)")
    tools.register("transfer_here", "Move the running Jarvis to the computer sir is asking from (while the server is updated, "
                   "or to work there). Gives a download for that computer; nothing moves until sir has run it and the codes match.",
                   {"os": {"type": "string", "enum": ["mac", "windows"], "description": "that computer's system, if known"}},
                   "secure", _transfer_here, available=lambda cfg: db_on(), group="transfer",
                   summary=lambda a: "move Jarvis to the computer you're asking from (the server steps aside until you send me back)")
    tools.register("transfer_back", "Move Jarvis from this computer back to the server.", {}, "secure", _transfer_back,
                   available=lambda cfg: db_on() and bool((cfg.get("transfer") or {}).get("hub_url")), group="transfer",
                   summary=lambda a: "move Jarvis back to the server (this computer's copy stops)")
    tools.register("where_is_jarvis", "Say which computer Jarvis is running on right now.", {}, "read", _where, group="transfer")


register_tools()


# ---------------------------------------------------------------- the download (served from the active Jarvis, LAN only)
SKIP_DIRS = {"__pycache__", "data", "logs", "notes", "voice-cache", ".venv", ".cache", "tests", ".git", "node_modules"}
SKIP_FILES = {"config.json", "brain-index.json", "graph-data.js"}


def app_files():
    """The Jarvis code, exactly what the server itself runs: no settings, no data, no notes."""
    out = []
    for top in sorted(os.listdir(ROOT)):
        p = os.path.join(ROOT, top)
        if os.path.isfile(p) and (top.endswith(".py") or top == "README.md") and top not in SKIP_FILES:
            out.append(top)
        elif os.path.isdir(p) and top in ("agent", "deploy", "viewer", "workshop"):
            for d, dirs, files in os.walk(p):
                dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
                for f in files:
                    if f in SKIP_FILES or f.endswith((".pyc", ".tmp")) or f.startswith("config.backup"):
                        continue
                    out.append(os.path.relpath(os.path.join(d, f), ROOT))
    return out


MAC_COMMAND = r'''#!/bin/bash
# Jarvis for this Mac: installs into ~/Jarvis, collects its settings from the hub (after the codes match), and starts.
# Nothing here contains a key. Re-running it later just updates the code and starts Jarvis again.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/Jarvis"
HUB="__HUB__"; LAN="__LAN__"; TICKET="__TICKET__"
echo; echo "== Jarvis for this Mac"
PY="$(command -v python3 || true)"
if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
  echo "Python 3 is needed. macOS will offer to install the Command Line Tools now; when that finishes, open this file again."
  xcode-select --install 2>/dev/null || true
  read -r -p "Press Return to close." _; exit 1
fi
echo "python: $("$PY" --version)"
mkdir -p "$DEST"
rsync -a --exclude config.json --exclude data --exclude notes "$HERE/app/" "$DEST/"
mkdir -p "$DEST/notes" "$DEST/data" "$DEST/logs"; chmod 700 "$DEST/data"
cd "$DEST"
if [ ! -f config.json ]; then
  "$PY" transfer_link.py receive --hub "$HUB" --lan "$LAN" --ticket "$TICKET" || { read -r -p "Press Return to close." _; exit 1; }
fi
SC="$HOME/Desktop/Jarvis (this computer).command"
if [ ! -f "$SC" ]; then
  read -r -p "Put a 'Jarvis (this computer)' shortcut on the Desktop? [Y/n] " a
  if [ "${a:-y}" != "n" ] && [ "${a:-y}" != "N" ]; then
    printf '#!/bin/bash\ncd "$HOME/Jarvis" && exec "%s" transfer_link.py start\n' "$PY" > "$SC"; chmod +x "$SC"
  fi
fi
PL="$HOME/Library/LaunchAgents/com.jarvis.thiscomputer.plist"
if [ ! -f "$PL" ]; then
  read -r -p "Start Jarvis on this Mac every time you log in? (a transfer is usually temporary) [y/N] " a
  if [ "$a" = "y" ] || [ "$a" = "Y" ]; then
    cat > "$PL" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>Label</key><string>com.jarvis.thiscomputer</string>
<key>ProgramArguments</key><array><string>$PY</string><string>$DEST/transfer_link.py</string><string>start</string></array>
<key>WorkingDirectory</key><string>$DEST</string><key>RunAtLoad</key><true/>
<key>StandardOutPath</key><string>$DEST/logs/server.log</string><key>StandardErrorPath</key><string>$DEST/logs/server.log</string>
</dict></plist>
EOF
  fi
fi
echo; echo "Starting Jarvis here. Keep this window open; close it (or say 'transfer back to the server') to hand back."
exec "$PY" transfer_link.py start
'''

WIN_CMD = r'''@echo off
rem Jarvis for this PC: runs Jarvis.ps1 once with this one run allowed past PowerShell's script rule.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Jarvis.ps1"
pause
'''

WIN_PS1 = r'''# Jarvis for this PC: installs into %LOCALAPPDATA%\Jarvis, collects its settings from the hub (after the codes match),
# and starts. Nothing here contains a key. Re-running it later just updates the code and starts Jarvis again.
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Dest = Join-Path $env:LOCALAPPDATA "Jarvis"
$Hub = "__HUB__"; $Lan = "__LAN__"; $Ticket = "__TICKET__"
Write-Host ""; Write-Host "== Jarvis for this PC"
function Find-Python {
  foreach ($c in @("py -3", "python")) {
    try {
      $parts = $c.Split(" "); $exe = $parts[0]; $rest = @($parts | Select-Object -Skip 1)
      $out = & $exe @rest -c "import sys; print(sys.executable) if sys.version_info >= (3, 9) else None" 2>$null
      if ($LASTEXITCODE -eq 0 -and $out -and ($out -notmatch "WindowsApps")) { return $out.Trim() }
    } catch {}
  }
  return $null
}
$Py = Find-Python
if (-not $Py) {
  Write-Host "Installing Python 3.12 for this user (winget)..."
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements | Out-Host
  $cand = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
  if (Test-Path $cand) { $Py = $cand } else { $Py = Find-Python }
}
if (-not $Py) { Write-Host "Python could not be installed. Install Python 3.12 from python.org, then run this again."; exit 1 }
Write-Host "python: $Py"
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
robocopy (Join-Path $Here "app") $Dest /E /XF config.json /XD data notes /NFL /NDL /NJH /NJS /NP | Out-Null
foreach ($d in @("notes", "data", "logs")) { New-Item -ItemType Directory -Force -Path (Join-Path $Dest $d) | Out-Null }
Set-Location $Dest
if (-not (Test-Path (Join-Path $Dest "config.json"))) {
  & $Py transfer_link.py receive --hub $Hub --lan $Lan --ticket $Ticket
  if ($LASTEXITCODE -ne 0) { exit 1 }
}
$Lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Jarvis (this computer).lnk"
if (-not (Test-Path $Lnk)) {
  $a = Read-Host "Put a 'Jarvis (this computer)' shortcut on the Desktop? [Y/n]"
  if ($a -ne "n" -and $a -ne "N") {
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($Lnk)
    $s.TargetPath = $Py; $s.Arguments = "transfer_link.py start"; $s.WorkingDirectory = $Dest; $s.Save()
  }
}
$a = Read-Host "Let the household reach Jarvis on this PC while it runs here (Windows Firewall rule, LAN only; asks once)? [Y/n]"
if ($a -ne "n" -and $a -ne "N") {
  try {
    Start-Process powershell -Verb RunAs -Wait -ArgumentList "-NoProfile -Command `"New-NetFirewallRule -DisplayName 'Jarvis (this computer)' -Direction Inbound -Protocol TCP -LocalPort 4700 -RemoteAddress LocalSubnet -Action Allow -Profile Private,Domain | Out-Null`""
  } catch { Write-Host "Skipped the firewall rule: other devices will reach Jarvis only while it is back on the server." }
}
$a = Read-Host "Start Jarvis on this PC every time you log in? (a transfer is usually temporary) [y/N]"
if ($a -eq "y" -or $a -eq "Y") {
  schtasks /Create /F /SC ONLOGON /RL LIMITED /TN "Jarvis (this computer)" /TR "`"$Py`" `"$Dest\transfer_link.py`" start" | Out-Null
}
Write-Host ""; Write-Host "Starting Jarvis here. Keep this window open; close it (or say 'transfer back to the server') to hand back."
& $Py transfer_link.py start
'''


def installer_zip(kind, hub, lan, ticket):
    buf = _io.BytesIO()
    folder = "Jarvis"

    def add(z, name, data, exe=False):
        zi = zipfile.ZipInfo(f"{folder}/{name}", date_time=time.localtime()[:6])
        zi.create_system = 3                                       # unix, so the mode bits are honoured on the Mac
        zi.external_attr = ((0o100755 if exe else 0o100644) << 16)
        zi.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(zi, data)

    fill = lambda s: s.replace("__HUB__", hub).replace("__LAN__", lan).replace("__TICKET__", ticket)  # noqa: E731
    crlf = lambda s: s.replace("\r\n", "\n").replace("\n", "\r\n").encode()                           # noqa: E731
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if kind == "mac":
            add(z, "Jarvis.command", fill(MAC_COMMAND).encode(), True)
        else:
            add(z, "Install Jarvis.cmd", crlf(WIN_CMD))
            add(z, "Jarvis.ps1", crlf(fill(WIN_PS1)))
        for rel in app_files():
            with open(os.path.join(ROOT, rel), "rb") as f:
                data = f.read()
            add(z, "app/" + rel.replace(os.sep, "/"), data, rel.endswith((".command", ".sh")))
    return buf.getvalue()


def hub_urls(handler, cfg, toward=None):
    """How the new copy reaches this Jarvis: the address the page used, plus the plain LAN address as a fallback."""
    host = str(handler.headers.get("Host") or "")
    if not re.match(r"^[A-Za-z0-9.\-]+(?::\d{1,5})?$", host):
        host = str((cfg.get("server") or {}).get("public_name") or "127.0.0.1:4700")
    proto = "https" if str(handler.headers.get("X-Forwarded-Proto") or "").lower() == "https" else "http"
    srv = cfg.get("server") or {}
    port = int(srv.get("front_port") or srv.get("port") or 4700)    # family mode: the front door's port, not this copy's
    return f"{proto}://{host}", f"http://{lan_ip(toward or '192.168.1.1')}:{port}"


# ---------------------------------------------------------------- boot, status, HTTP
def boot(cfg):
    STATE["cfg"] = cfg


def status(cfg):
    if not db_on():
        return {"database": False}
    S = _store()
    h = S.holder() or {}
    return {"database": True, "this": S.instance(), "running_on": h.get("instance"), "active_here": bool(S.is_active()),
            "copy": bool((cfg.get("transfer") or {}).get("hub_url")),
            "transfers": sum(1 for t in list(TICKETS.values()) if not _expired(t))}


def _ip(handler):
    try:
        return handler.real_client()[0]
    except Exception:  # noqa: BLE001
        return handler.client_address[0]


def _send_zip(handler, name, data):
    handler.send_response(200)
    handler.send_header("Content-Type", "application/zip")
    handler.send_header("Content-Disposition", f'attachment; filename="{name}"')
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(data)


def _status_json(cfg, ip, host_header):
    out = {"database": db_on(), "ticket": public(ticket_for(ip)), "switch_to": None}
    if not out["database"]:
        return out
    S = _store()
    h = S.holder() or {}
    me = S.instance()
    tcfg = cfg.get("transfer") or {}
    out.update(this=me, running_on=h.get("instance"), active_here=bool(S.is_active()), copy=bool(tcfg.get("hub_url")),
               hub_url=tcfg.get("hub_url"), leaving=STATE["leaving"])
    # a tab on the computer Jarvis just moved to (and only that one) goes to the copy on its own machine
    holder_host = urllib.parse.urlsplit(str(h.get("url") or "")).hostname
    if h.get("instance") and h.get("instance") != me and holder_host and holder_host == ip and live(h):
        out["switch_to"] = "http://127.0.0.1:4700/"
    return out


def handle(handler, method, raw_path, payload):
    path = raw_path.split("?")[0]
    if not (path.startswith("/api/transfer/") or path == "/jarvis/download"):
        return False
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(raw_path).query)
    cfg = STATE["cfg"] or getattr(handler.server, "cfg", {}) or {}
    p = payload or {}
    ip = _ip(handler)
    who = str(p.get("person") or "")[:40]
    _main = sys.modules.get("__main__")
    if hasattr(_main, "clean_person"):            # the chat's name for this person (family mode: the copy's owner)
        who = _main.clean_person(who)

    if method == "GET" and path == "/api/transfer/status":
        handler._json(_status_json(cfg, ip, handler.headers.get("Host")))
        return True

    if method == "POST" and path in ("/api/transfer/start", "/api/transfer/back") and not db_on():
        handler._json({"error": "the shared database isn't set up yet, so Jarvis can't move (see deploy/sections/I.md)"}, 400)
        return True

    if method == "POST" and path == "/api/transfer/start":     # the page's dialog: the same gate as saying it in chat
        if tools is None:
            handler._json({"error": "tools unavailable"}, 500)
            return True
        if p.get("confirm") is not None:
            pend = tools.pending_for(who)
            if not pend or pend.get("name") != "transfer_here":
                handler._json({"error": "no transfer is waiting for your go-ahead"}, 400)
                return True
            tools.CURRENT.client_ip = ip
            ans = tools.answer_pending(cfg, who, "yes" if p.get("confirm") is True else "no", "transfer_here")
            r = (ans or {}).get("result") or {}
            t = TICKETS.get(r.get("ticket") or "")
            handler._json({"confirmed": bool(ans and ans.get("confirmed")), "ok": r.get("ok"), "error": r.get("error"),
                           "say": r.get("say"), "ticket": public(t)})
            return True
        tools.CURRENT.client_ip = ip
        r = tools.run(cfg, who, "transfer_here", {"os": str(p.get("os") or "")[:8]}) \
            if "transfer_here" in tools.TOOLS else {"ok": False, "error": "transfer is unavailable"}
        handler._json({"needs_confirmation": bool(r.get("needs_confirmation")), "summary": r.get("summary"),
                       "ok": r.get("ok"), "error": r.get("error")}, 200 if (r.get("ok") or r.get("needs_confirmation")) else 400)
        return True

    if method == "POST" and path == "/api/transfer/back":
        if tools is None or "transfer_back" not in tools.TOOLS:
            handler._json({"error": "transfer is unavailable"}, 400)
            return True
        if p.get("confirm") is not None:
            pend = tools.pending_for(who)
            if not pend or pend.get("name") != "transfer_back":
                handler._json({"error": "nothing is waiting for your go-ahead"}, 400)
                return True
            ans = tools.answer_pending(cfg, who, "yes" if p.get("confirm") is True else "no", "transfer_back")
            r = (ans or {}).get("result") or {}
            handler._json({"confirmed": bool(ans and ans.get("confirmed")), "ok": r.get("ok"), "error": r.get("error"),
                           "say": r.get("say"), "hub_url": r.get("hub_url")})
            return True
        r = tools.run(cfg, who, "transfer_back", {})
        handler._json({"needs_confirmation": bool(r.get("needs_confirmation")), "summary": r.get("summary"),
                       "ok": r.get("ok"), "error": r.get("error"), "hub_url": r.get("hub_url")})
        return True

    if method == "GET" and path == "/jarvis/download":
        tid = (q.get("ticket") or [""])[0]
        t = TICKETS.get(tid) if ID_RE.match(tid or "") else None
        if not t or _expired(t) or t["ip"] != ip:
            handler._json({"error": "this download belongs to a transfer started on that computer: say \"transfer to my machine\" there"}, 403)
            return True
        kind = (q.get("os") or ["auto"])[0]
        if kind not in ("mac", "windows"):
            kind = "windows" if "windows" in str(handler.headers.get("User-Agent") or "").lower() else "mac"
        t["os"] = kind
        hub, lan = hub_urls(handler, cfg, ip)
        _send_zip(handler, f"Jarvis ({'Mac' if kind == 'mac' else 'Windows'}).zip", installer_zip(kind, hub, lan, tid))
        return True

    if method == "POST" and path in ("/api/transfer/hello", "/api/transfer/reveal"):
        if _limited(ip):
            handler._json({"error": "slow down"}, 429)
            return True
        tid = str(p.get("ticket") or "")
        t = TICKETS.get(tid) if ID_RE.match(tid) else None
        if not t or _expired(t):
            handler._json({"error": "unknown or expired transfer: start again from the Jarvis page"}, 404)
            return True
        if t["ip"] != ip:
            handler._json({"error": "a transfer may only be collected by the computer that asked for it"}, 403)
            return True
        t["tries"] += 1
        if t["tries"] > ATTEMPTS * 2:
            t["state"] = "burned"
            handler._json({"error": "too many attempts: start again from the Jarvis page"}, 403)
            return True
        if path.endswith("/hello"):
            if not re.match(r"^[0-9a-f]{64}$", str(p.get("commit") or "")):
                handler._json({"error": "bad hello"}, 400)
                return True
            b, B = A.dh_keypair()
            nb = secrets.token_hex(16)
            t.update(state="hello", commit=p["commit"], b=b, B=B, nb=nb, os=str(p.get("os") or t.get("os") or "")[:10],
                     name=NAME_RE.sub("", str(p.get("name") or "this computer"))[:40] or "this computer",
                     peer_ip=str(p.get("ip") or ip)[:45])
            t.pop("sas", None)
            handler._json({"vm_pub": format(B, "x"), "nonce": nb})
            return True
        if t["state"] != "hello":
            handler._json({"error": "say hello first"}, 409)
            return True
        try:
            Apub, na = int(str(p.get("pub")), 16), str(p.get("nonce") or "")
            if A.commit(Apub, na) != t["commit"]:
                raise ValueError("the key does not match its commitment")
            K = A.dh_secret(t["b"], Apub)
        except (ValueError, TypeError) as e:
            t["state"] = "refused"
            handler._json({"error": f"refused: {e}"}, 403)
            return True
        tr = A.transcript(Apub, t["B"], na, t["nb"], tid)
        t.update(state="revealed", K=K, tr=tr, sas=A.sas(K, tr))
        handler._json({"ok": True})
        return True

    if method == "POST" and path == "/api/transfer/confirm":   # on the page of the computer that asked, codes compared
        tid = str(p.get("ticket") or "")
        t = TICKETS.get(tid) if ID_RE.match(tid) else None
        if not t or _expired(t) or t["state"] != "revealed":
            handler._json({"error": "no transfer is waiting for a code check"}, 409)
            return True
        if t["ip"] != ip:
            handler._json({"error": "compare the codes on the computer you're moving me to"}, 403)
            return True
        if not allowed(cfg, who):
            handler._json({"error": f"only {', '.join(people(cfg))} may move Jarvis"}, 403)
            return True
        if p.get("match") is not True:
            t["state"] = "refused"
            handler._json({"ok": True, "say": "Cancelled, sir: nothing was handed over."})
            return True
        try:
            with open(CONFIG, encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError) as e:
            handler._json({"error": f"could not read my settings: {e}"}, 500)
            return True
        S = _store()
        hub, lan = hub_urls(handler, cfg, ip)
        newcfg = copy_config(raw, t["name"], t.get("peer_ip") or ip, (cfg.get("transfer") or {}).get("hub_url") or hub,
                             (cfg.get("transfer") or {}).get("hub_lan_url") or lan, S.instance() if S else "hub")
        t["box"] = seal(t["K"], t["tr"], json.dumps(newcfg).encode())
        t["state"] = "approved"
        t["approved_by"] = who
        try:
            import bay_adapter
            bay_adapter.raise_card("transfer", f"Jarvis is moving to {t['name']}", f"approved by {who} from {ip}", source="transfer")
        except Exception:  # noqa: BLE001
            pass
        handler._json({"ok": True, "say": f"Codes match. {t['name']} is collecting its settings, sir."})
        return True

    if method == "GET" and path == "/api/transfer/check":
        tid = (q.get("ticket") or [""])[0]
        t = TICKETS.get(tid) if ID_RE.match(tid or "") else None
        if not t or t["ip"] != ip:
            handler._json({"state": "unknown"}, 404)
            return True
        if t["state"] == "approved" and t.get("box"):
            box = t.pop("box")
            t["state"] = "delivered"                              # spent: the settings travel once
            for k in ("b", "K"):
                t.pop(k, None)
            handler._json({"state": "approved", "box": box})
            return True
        final = t["state"] if t["state"] in ("delivered", "refused", "burned") else ("expired" if _expired(t) else t["state"])
        handler._json({"state": final})
        return True

    handler._json({"error": "not found"}, 404)
    return True


# ================================================================ the copy's side (run by the installer)
def _http(base, path, body=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    try:
        with languard.open_self(req, timeout, reason="transfer: this computer asks the hub") as r:   # LAN only, no proxy
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e).get("error")
        except Exception:  # noqa: BLE001
            msg = None
        raise RuntimeError(msg or f"HTTP {e.code}") from None


def _pick_hub(hub, lan):
    for base in [x for x in (hub, lan) if x]:
        try:
            _http(base, "/api/transfer/status", timeout=6)
            return base
        except Exception as e:  # noqa: BLE001
            print(f"   (could not reach {base}: {str(e)[:80]})", flush=True)
    raise SystemExit("Could not reach Jarvis on the server. Check this computer is on the home network, then run the installer again.")


def protect(path):
    if os.name == "nt":
        import subprocess
        user = os.environ.get("USERNAME") or ""
        subprocess.run(["icacls", path, "/inheritance:r", "/grant:r", f"{user}:(F)"], capture_output=True)
    else:
        os.chmod(path, 0o600)


def cli_receive(hub, lan, ticket, poll=2.0, wait=TICKET_TTL, out_path=None, quiet=False):
    base = _pick_hub(hub, lan)
    host = urllib.parse.urlsplit(base).hostname or "192.168.1.1"
    name = NAME_RE.sub("", socket.gethostname().split(".")[0])[:40] or "this computer"
    ip = lan_ip(host if re.match(r"^\d+\.\d+\.\d+\.\d+$", host) else "192.168.1.1")
    a, Apub = A.dh_keypair()
    na = secrets.token_hex(16)
    osname = "windows" if os.name == "nt" else ("mac" if sys.platform == "darwin" else "linux")
    r = _http(base, "/api/transfer/hello", {"ticket": ticket, "commit": A.commit(Apub, na), "name": name, "os": osname, "ip": ip})
    B, nb = int(r["vm_pub"], 16), str(r["nonce"])
    K = A.dh_secret(a, B)
    tr = A.transcript(Apub, B, na, nb, ticket)
    code = A.sas(K, tr)
    _http(base, "/api/transfer/reveal", {"ticket": ticket, "pub": format(Apub, "x"), "nonce": na})
    print(f"\n   Transfer code for {name}:   {code[:3]} {code[3:]}\n\n"
          f"   The Jarvis page on this computer now shows a code too. If they match, press\n"
          f"   \"Yes, the codes match\" there. (If they don't, press No: nothing will be handed over.)\n", flush=True)
    t0 = time.time()
    while time.time() - t0 < wait:
        st = _http(base, f"/api/transfer/check?ticket={ticket}")
        if st.get("state") == "approved" and st.get("box"):
            cfg = json.loads(unseal(K, tr, st["box"]))
            path = out_path or CONFIG
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2)
            protect(tmp)
            os.replace(tmp, path)
            protect(path)
            print("   Settings received and stored for this user only.", flush=True)
            return cfg
        if st.get("state") in ("refused", "burned", "expired", "unknown"):
            raise SystemExit(f"The transfer was {st.get('state')}. Nothing was handed over; start again from the Jarvis page.")
        time.sleep(poll)
    raise SystemExit("Timed out waiting for the code check. Start again from the Jarvis page.")


def wait_for_lease(S, me, timeout=120, poll=2.0, say=print):
    """Ask the running Jarvis to step aside, then wait until the lease is free (or ours)."""
    h = S.holder() or {}
    if h.get("instance") and h.get("instance") != me and live(h):
        say(f"   Asking {h.get('instance')} to hand over...")
        S.request_handoff(me)
    t0 = time.time()
    while time.time() - t0 < timeout:
        h = S.holder() or {}
        if not h.get("instance") or h.get("instance") == me or not live(h):
            say("   The lease is free: starting Jarvis here.")
            return True
        say(f"   waiting for {h.get('instance')} to save and step aside ({int(time.time() - t0)} s)...")
        time.sleep(poll)
    say("   It hasn't stepped aside yet; starting anyway (this copy waits as a relay until the lease frees).")
    return False


def cli_start():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        raise SystemExit("No settings yet: run the installer from the Jarvis page first.")
    S = _store()
    if S is None:
        raise SystemExit("store.py is missing from this copy: download Jarvis again from the Jarvis page.")
    S.init(cfg)
    if not S.enabled():
        raise SystemExit("This copy has no database connection in its settings.")
    wait_for_lease(S, S.instance())
    os.makedirs(hub_home.kept("notes"), exist_ok=True)
    if not os.path.exists(hub_home.kept("brain-index.json")):
        import subprocess
        subprocess.run([sys.executable, os.path.join(ROOT, "build.py")], cwd=ROOT)
    print("\n   Jarvis on this computer: http://127.0.0.1:4700  (the page you had open switches here by itself)\n", flush=True)
    args = [sys.executable, os.path.join(ROOT, "server.py")]
    if os.name == "nt":
        import subprocess
        sys.exit(subprocess.call(args, cwd=ROOT))
    os.chdir(ROOT)
    os.execv(sys.executable, args)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Jarvis transfer: receive settings from the hub, or start this copy.")
    sub = ap.add_subparsers(dest="cmd")
    rc = sub.add_parser("receive")
    rc.add_argument("--hub", required=True)
    rc.add_argument("--lan", default="")
    rc.add_argument("--ticket", required=True)
    sub.add_parser("start")
    args = ap.parse_args()
    if args.cmd == "receive":
        cli_receive(args.hub, args.lan, args.ticket)
    elif args.cmd == "start":
        cli_start()
    else:
        ap.print_help()
