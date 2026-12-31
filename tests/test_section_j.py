#!/usr/bin/env python3
"""Section J: no hidden connections (the 2026-10-30 network audit, kept as a test). Offline; runs from a COPY.

  1. STATIC: every place the code can open a connection or start a program is counted per file and kind, and the
     counts are pinned below. A NEW call site (or a new kind in a file) fails with file:line, so nobody adds a
     connection without it being looked at and approved here (and in deploy/NETWORK-AUDIT.md). Plus: no raw urlopen
     outside languard.py, no telemetry / phone-home hosts in the code, the page loads nothing from outside, the vendored
     libraries match their pinned hashes, the CSPs allow only this server, every Chrome launch carries the quiet flags.
  2. UNIT: the programs Jarvis starts (OpenCode, npx/uvx MCP servers, Chrome for teardowns and PDFs) get the switches
     that stop their own update checks, telemetry, package fetches and proxies. A socket
     recorder runs the whole time: nothing may be attempted outside this machine.
  3. DYNAMIC: a full server copy (deploy/config.hub.json, LAN addresses pointed at a dead local port) and the page in
     headless Chromium with every panel and sense opened, plus a built app that tries CDNs, Google Fonts and a
     hotlinked image: no request may reach the network for any host but this server. Skipped (not failed) without
     Python Playwright.

    python3 tests/test_section_j.py
"""
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:600]})" if detail and not ok else ""))


# ---------------------------------------------------------------- the recorder: nothing in this process leaves the machine
ATTEMPTS = []
_real_connect, _real_gai = socket.socket.connect, socket.getaddrinfo


def _loop(h):
    try:
        return ipaddress.ip_address(str(h)).is_loopback
    except ValueError:
        return str(h) in ("localhost",)


def _connect(sock, addr):
    if isinstance(addr, tuple) and sock.family in (socket.AF_INET, socket.AF_INET6) and not _loop(addr[0]):
        ATTEMPTS.append(f"connect {addr[0]}:{addr[1]}")
        raise OSError("test_section_j: blocked " + str(addr[0]))
    return _real_connect(sock, addr)


def _gai(host, *a, **k):
    h = host.decode() if isinstance(host, bytes) else host
    if h is not None and not _loop(h):
        ATTEMPTS.append(f"dns {h}")
        raise socket.gaierror("test_section_j: no lookups of " + str(h))
    return _real_gai(host, *a, **k)


socket.socket.connect, socket.getaddrinfo = _connect, _gai

# ================================================================ 1. STATIC
KINDS = {
    "urlopen": r"\burlopen\(",
    "opener": r"\bbuild_opener\(|\.open\(\s*(?:req|r|urllib)",
    "http.client": r"\bhttp\.client\b|HTTPS?Connection\(",
    "socket": r"socket\.create_connection\(|socket\.socket\(|\.connect(?:_ex)?\(\(",
    "dns": r"\bgetaddrinfo\(|\bgethostbyname(?:_ex)?\(",
    "spawn": r"subprocess\.(?:Popen|run|call|check_call|check_output)\(|\bos\.(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*)\(",
    "browser": r"\bwebbrowser\.",
    "tls": r"\bssl\.(?:wrap_socket|create_default_context|SSLContext)\(",
    "other-net": r"\b(?:smtplib|ftplib|telnetlib|imaplib|poplib|xmlrpc\.client|asyncio\.open_connection|requests\.(?:get|post|Session)|httpx\.|aiohttp)\b",
    "download": r"\b(?:curl|wget)\s+-|apt-get install|npm install|pip install|winget install|brew install|Invoke-WebRequest|"
                r"snapshot_download|hf download|xcode-select --install",
}
# The approved inventory (deploy/NETWORK-AUDIT.md explains every one). Raise a number only after reviewing the new site.
APPROVED = {
    "agent/jarvis_hands_agent.py": {"opener": 2, "dns": 1, "spawn": 14, "socket": 2},      # its Jarvis on the LAN only
    "apns.py": {"spawn": 1},                                        # curl --http2 to Apple's push service (1.4.0): only with app.apns set, checked + logged CLOUD and SPAWN
    "backup_db.py": {"spawn": 1},                                   # pg_dump to the LAN database
    "bay_adapter.py": {"spawn": 2},                                 # ffmpeg, local files only
    "cleanchrome.py": {"spawn": 2},                                  # a clean Chrome for a teardown or a test (logged SPAWN); ps, to see whether a leftover one is ours
    "takeapart.py": {"spawn": 1},                                    # REA (node, asked, logged SPAWN)
    "site_names.py": {"spawn": 1},                                   # macOS only, asked: the address of the tab in front (osascript)
    "ws_client.py": {"socket": 1},                                   # Asterisk on the LAN and our own Chrome on 127.0.0.1 (LAN check before connect, logged)
    "studio.py": {"spawn": 2},                                       # the Studio (1.1.0): HyperFrames (node, logged SPAWN), ffmpeg and ffprobe (local files only)
    "programs.py": {"spawn": 1},                                     # node --version
    "computers_link.py": {"download": 3},                           # the hands-agent installers sir runs (printed)
    "config_needs.py": {"download": 2},                             # setup hints (text)
    "deploy/install.sh": {"download": 21},                          # install time, every step printed (+ Node for --vendor; curl to 127.0.0.1; --with-studio: apt ffmpeg, node, fonts; 1.23.0: pip kokoro-onnx for --with-local-voice, apt acl and postgresql for the family's database; 1.25.0: apt avahi-daemon so the apps find the hub; 1.27.0: apt poppler-utils for PDFs; 2.0.5: apt python3 and curl on a bare machine, ufw for --firewall)
    "deploy/setup_extras.py": {"spawn": 2},
    "deploy/release_check.py": {"spawn": 2},                        # 1.26.0: ssh-keygen -Y verify (no network), and git in the clone for its command line
    "deploy/make_release.py": {"spawn": 1},                         # 1.26.0: git in this clone (writes a manifest; no network)                         # 1.23.0, install time only, every command printed first: apt/docker (SearXNG), tailscale, cloudflared
    "deploy/family_setup.py": {"spawn": 3},                         # install time: useradd, systemctl, chown, build.py; the sign-in accounts as the front door's own user (1.10.0); a public demo is emptied as its own user (2.4.0) (no network)
    "deploy/family_change.py": {"spawn": 1},                        # root's helper for the Settings page (1.10.0), only when a master asks: the clone's family_setup.py with fixed options (no network)
    "deploy/self_update.py": {"spawn": 2, "http.client": 3},        # root's updater (1.7.0), only when a grown-up's Jarvis asks: git as the clone's owner (fetch from GitHub), the clone's install.sh; "is Jarvis back?" on loopback only
    "deploy/setup_update.py": {"spawn": 3},                         # install time: systemctl (the path unit), git config --get (no network)
    "webguard.py": {},
    # frontdoor.py 17 -> 19 (2.6): two lines that catch HTTPException, no new connection
    "frontdoor.py": {"http.client": 19},                             # the family sign-in: to each person's Jarvis on 127.0.0.1 only
    "deploy/phone/install-asterisk.sh": {"download": 1, "spawn": 1},  # install time (apt); runs make_prompts.py
    "deploy/phone/make_prompts.py": {"http.client": 3},             # this machine only: the first person's /tts
    "deploy/imessage/install-mac.sh": {"download": 3},             # python check text, "brew install python" hint, curl to its own helper on 127.0.0.1
    "deploy/imessage/jarvis_texts.py": {"spawn": 2},               # osascript -> Messages (words as an argument); open imessage:<who> (mark read)               # osascript -> Messages (the words as an argument)
    "deploy/imessage/set_texts.py": {"http.client": 3, "spawn": 1},  # the family Mac's helper (home network only); systemctl restart
    "deploy/phone/public_ip.py": {"socket": 1, "spawn": 2},         # one STUN packet to the carrier; asterisk -rx / restart
    "deploy/backup.py": {"spawn": 4},                               # 1.27.0, root, only when asked or nightly: tar/cat/python3 as each folder's own user, systemctl, the clone's family_setup.py (no network)
    "docs_text.py": {"spawn": 1},                                   # 1.27.0: pdftotext on a file sent from the app (standard input to output, limits set, no network)
    "drill.py": {"spawn": 1, "download": 1},                        # sir's drill: quiet headless Chrome
    "hands_link.py": {"spawn": 4},                                  # macOS screencapture / sips / open / overlay
    "languard.py": {"dns": 5, "opener": 7, "urlopen": 2, "http.client": 8, "socket": 3, "tls": 1},   # THE guard (+ door_relay: to this copy on 127.0.0.1; 2.0.3: WebGate listens on loopback for the teardown's browser)
    # 1.30.0: +1 opener and its tls context: open_lan(own_certificate=True), for a LAN machine that signs its own https
    # certificate (a UniFi console). The LAN check runs first, as for every open_lan; self-test AC checks both.
    "name_link.py": {"opener": 1},                                  # 2.1.2: the installer only, this machine's own sign-in page on 127.0.0.1
    "mcp_link.py": {"dns": 1, "spawn": 1},                          # stdio MCP servers sir connected (offline runners)
    "missions_link.py": {"download": 2, "spawn": 2},                # git init + the OpenCode worker (LAN brain only)
    "osctl_link.py": {"spawn": 1, "download": 2},                   # macOS controls sir asks for
    "pgwire.py": {"dns": 1, "socket": 1, "tls": 1},                 # the LAN database (LAN check before connect)
    "phone_link.py": {"spawn": 1, "socket": 1},                     # ffmpeg (local files) + Asterisk ARI on the LAN
    "preflight.py": {"http.client": 6, "spawn": 3, "dns": 1, "socket": 1},   # sir's preflight (+ family checks on 127.0.0.1; own LAN address)
    "standby.py": {"http.client": 2},                               # only the names of its errors: a server that hung up (2.5.0)
    "server.py": {"spawn": 1},                                      # build.py
    "standalone.py": {"socket": 1, "spawn": 1},                                 # Hearth for Mac only: is this port of 127.0.0.1 free (nothing is sent); cp, before an update
    # Hearth for Mac only: the engine inside the app, at 127.0.0.1 and nowhere else (every http.client line; five of the eight only name its errors). The programs are the
    # engine, the one that ends it when the hub is gone, and tmutil, so that Time Machine leaves the models out. Models are fetched through languard.open_cloud.
    "app_engine.py": {"http.client": 8, "socket": 1, "spawn": 3},
    "setup_sculta.py": {"spawn": 1},   # 2.5.0, install time and only with --with-sculta: one pinned package from the npm registry, sha512-checked; node makes a test box
    "setup_rea.py": {"download": 4, "spawn": 1},                    # install time: npm rea-agents (pinned, printed)
    "setup_voice.py": {"spawn": 2, "download": 1},                  # install time: VoiceStudio's installer (printed)
    "setup_video.py": {"spawn": 1, "download": 4},                  # install time: npm hyperframes + gsap (pinned, printed, no install scripts); 2.0.5: how to install Node, as text
    "video_link.py": {"spawn": 1},                                  # fc-list: the fonts installed on this machine (a local read)
    "start-galaxy.command": {"download": 8},                        # curl to 127.0.0.1 only
    "test-fallback.command": {"download": 1},                       # curl to 127.0.0.1 only
    "transfer_link.py": {"dns": 1, "socket": 2, "download": 2, "spawn": 4},   # the move-to-my-machine installers (LAN)
    "setup_vendor.py": {"spawn": 2, "download": 3},                 # install time: npm view/pack/install of the pinned 3D libraries (sha512-checked); 2.0.3: an empty script, to see whether /tmp may run programs
    "voice.py": {"spawn": 2},                                       # macOS say
}
SKIP_DIRS = {"__pycache__", "tests", "viewer", "notes", "data", "logs", ".venv", "voice-cache", ".git", ".cache", "node_modules"}


# Files older versions had. An update does not delete them and nothing loads them, so finding one on a server is not a new call site.
LEFT_OVER = {"bays/deals.py": {"spawn": 1}, "deploy/port_v82_workshop.py": {"spawn": 10, "download": 2, "opener": 1}, "v8bays/focus.py": {"spawn": 3}}


def scan():
    found, where = {}, {}
    for dp, dirs, files in os.walk(SRC):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if not f.endswith((".py", ".sh", ".command", ".ps1")):
                continue
            rel = os.path.relpath(os.path.join(dp, f), SRC).replace(os.sep, "/")
            for i, line in enumerate(open(os.path.join(dp, f), encoding="utf-8", errors="replace"), 1):
                code = line if f.endswith((".sh", ".command", ".ps1")) else re.sub(r"(^|\s)#(?![!'\"]).*$", "", line)
                for k, rx in KINDS.items():
                    n = len(re.findall(rx, code))
                    if n:
                        found.setdefault(rel, {}).setdefault(k, 0)
                        found[rel][k] += n
                        where.setdefault((rel, k), []).append(f"{rel}:{i}: {line.strip()[:110]}")
    return found, where


found, where = scan()
new = []
for rel, kinds in sorted(found.items()):
    for k, n in kinds.items():
        if n > {**LEFT_OVER, **APPROVED}.get(rel, {}).get(k, 0):
            new.append(f"{rel} {k}: {n} (approved {APPROVED.get(rel, {}).get(k, 0)}) -> " + " | ".join(where[(rel, k)][-3:]))
check("no NEW network call site or program launch anywhere in the code (inventory pinned)", not new, "\n      " + "\n      ".join(new))
old = sorted(f for f in LEFT_OVER if f in found)
if old:
    print("NOTE left over from an older version, safe to delete: " + ", ".join(old))
gone = [f"{rel} {k}" for rel, kinds in APPROVED.items() for k, n in kinds.items() if found.get(rel, {}).get(k, 0) < n]
if gone:
    print("NOTE fewer call sites than pinned (fine; lower APPROVED to match): " + ", ".join(gone))
raw = [w for (rel, k), ws in where.items() if k == "urlopen" and rel != "languard.py" for w in ws]
check("no raw urlopen() outside languard.py (every request is checked and logged)", not raw, raw)

PHONE_HOME = re.compile(r"(?:google-analytics|googletagmanager|doubleclick|sentry\.io|ingest\.sentry|segment\.(?:io|com)|"
                        r"mixpanel|amplitude\.com|posthog|hotjar|newrelic|datadoghq|bugsnag|(?<!sc)rollbar|app-measurement|"
                        r"firebaselogging|play\.google\.com/log|discovery\.meethue|ipify|ifconfig\.me|icanhazip|ipinfo\.io|"
                        r"checkip\.|api\.ip\.sb|whatismyip|8\.8\.8\.8|1\.1\.1\.1|9\.9\.9\.9|208\.67\.222)", re.I)
# the one place allowed to NAME these hosts: missions_link.TRACKERS, the blocklist that refuses built apps carrying them
_ml = open(os.path.join(SRC, "missions_link.py"), encoding="utf-8").read().splitlines()
_t0 = next(i for i, ln in enumerate(_ml, 1) if ln.startswith("TRACKERS = re.compile("))
_t1 = next(i for i, ln in enumerate(_ml, 1) if i >= _t0 and ln.rstrip().endswith("re.I)"))
BLOCKLIST_LINES = {("missions_link.py", i) for i in range(_t0, _t1 + 1)}
hits = []
for dp, dirs, files in os.walk(SRC):
    dirs[:] = [d for d in dirs if d not in SKIP_DIRS - {"viewer"} and d != "vendor"]
    for f in files:
        if f.endswith((".py", ".js", ".html", ".css", ".sh", ".command", ".ps1", ".json", ".mjs")):
            p = os.path.join(dp, f)
            for i, line in enumerate(open(p, encoding="utf-8", errors="replace"), 1):
                if PHONE_HOME.search(line) and (os.path.relpath(p, SRC), i) not in BLOCKLIST_LINES and not p.endswith("test_section_k.py"):
                    hits.append(f"{os.path.relpath(p, SRC)}:{i}: {line.strip()[:100]}")
check("no telemetry, analytics, crash-report, IP-lookup or cloud-discovery hosts in the code or the page", not hits, hits)

# ---- the page (viewer/): only this server
LOAD = re.compile(r"""(?:src|href)\s*=\s*["'`](?:https?:)?//|fetch\(\s*["'`](?:https?:)?//|import\s*\(?\s*["'`](?:https?:)?//|"""
                  r"""from\s+["'`](?:https?:)?//|url\(\s*["']?(?:https?:)?//|@import\s+["']?(?:https?:)?//|"""
                  r"""new\s+(?:WebSocket|EventSource|Worker|SharedWorker)\(\s*["'`](?:wss?|https?)?:?//|sendBeacon\(|"""
                  r"""RTCPeerConnection|importScripts\(\s*["'`](?:https?:)?//|\.src\s*=\s*["'`](?:https?:)?//""", re.I)
vbad = []
for dp, dirs, files in os.walk(os.path.join(SRC, "viewer")):
    if "vendor" in os.path.relpath(dp, os.path.join(SRC, "viewer")).split(os.sep):
        continue
    for f in files:
        if f.endswith((".html", ".js", ".css", ".mjs", ".json")) and f != "graph-data.js":
            txt = open(os.path.join(dp, f), encoding="utf-8", errors="replace").read()
            vbad += [f"viewer/{f}: {m.group(0)[:60]}" for m in LOAD.finditer(txt)]
check("the page's own files load nothing from another host (no CDN, fonts, beacons, sockets, WebRTC)", not vbad, vbad)
vers = open(os.path.join(SRC, "viewer", "vendor", "VERSIONS.txt"), encoding="utf-8").read()
vfiles, vmis, vdata = [], [], []
for dp, _, files in os.walk(os.path.join(SRC, "viewer", "vendor")):
    for f in files:
        if f == "VERSIONS.txt":
            continue
        rel = os.path.relpath(os.path.join(dp, f), os.path.join(SRC, "viewer", "vendor")).replace(os.sep, "/")
        h = hashlib.sha256(open(os.path.join(dp, f), "rb").read()).hexdigest()
        vfiles.append(rel)
        if f.endswith(".json"):            # data, not code (such as a point cloud); may hold no address
            vdata.append(rel)
            if re.search(rb"https?:|//", open(os.path.join(dp, f), "rb").read()):
                vmis.append(f"{rel} contains an address")
        elif h not in vers:
            vmis.append(f"{rel} {h[:12]}")
check(f"every vendored library ({len(vfiles) - len(vdata)}) matches its pinned sha256 in vendor/VERSIONS.txt; vendored data "
      f"({', '.join(vdata)}) holds no address", vfiles and not vmis, vmis)
vb = open(os.path.join(SRC, "viewer", "vendor", "mediapipe", "vision_bundle.mjs"), encoding="utf-8", errors="replace").read()
check("MediaPipe's usage logging is a no-op (JARVIS SHIM)", "JARVIS SHIM" in vb[:400] and '(()=>{})({url:"about:blank"' in vb)
vw = open(os.path.join(SRC, "viewer", "vendor", "mediapipe", "vision_bundle.worker.js"), encoding="utf-8", errors="replace").read()
check("...and in the copy the hand tracker's worker loads (1.6.0: made from that file, not V8.3's own copy, which still logged)",
      "JARVIS SHIM" in vw[:400] and '(()=>{})({url:"about:blank"' in vw and "odml.pa" not in vw and vw[vw.index("var t="):vw.rindex("self.MPVision=")] == vb[vb.index("var t="):vb.rindex("export{")])

sys.path.insert(0, SRC)
WORK = tempfile.mkdtemp(prefix="jarvis-j-")
for f in os.listdir(SRC):
    p = os.path.join(SRC, f)
    if f.endswith((".py", ".json", ".md")) or f in ("bays", "notes", "viewer", "agent", "deploy"):
        if f in ("config.json",):
            continue
        if os.path.isdir(p):
            shutil.copytree(p, os.path.join(WORK, f), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy(p, os.path.join(WORK, f))
sys.path.remove(SRC)
sys.path.insert(0, WORK)
os.chdir(WORK)
for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ[k] = "http://proxy.outside.example:3128"           # a proxy in the environment must never be used
import languard  # noqa: E402
import tools  # noqa: E402
tools.DATA = os.path.join(WORK, "data")
os.makedirs(tools.DATA, exist_ok=True)

import server  # noqa: E402

check("the page's CSP allows only this server", "http" not in server.CSP and "connect-src 'self'" in server.CSP
      and "default-src 'self'" in server.CSP, server.CSP)
import missions_link  # noqa: E402
check("built apps (/mission_app) get a CSP with no outside host unless missions.allow_cdn is on",
      "http" not in missions_link.APP_CSP_LOCAL and "connect-src 'self'" in missions_link.APP_CSP_LOCAL
      and not missions_link.allow_cdn({}), missions_link.APP_CSP_LOCAL)
check("built apps are always sandboxed (no allow-same-origin), outside access or not: they can't read Jarvis's data",
      all("sandbox " in c and "allow-same-origin" not in c for c in (missions_link.APP_CSP_LOCAL, missions_link.APP_CSP_CDN)))
check("built apps carrying analytics / tracking hosts are recognised (and refused when outside access is on)",
      bool(missions_link.TRACKERS.search("https://www.googletagmanager.com/gtag/js")) and not missions_link.TRACKERS.search("https://cdn.jsdelivr.net/npm/three"))
check("the Builder is told: no external requests (CDNs only when sir sets missions.allow_cdn)",
      "{libraries}" in missions_link.BUILD_PROMPT and "No external requests" in missions_link.LIBS_LOCAL
      and "No CDNs" in missions_link.BUILDAPP_PROMPT and "no CDNs" in missions_link.ONESHOT_PROMPT)

chrome_files = [rel for rel in found if rel.endswith(".py") and re.search(r"--headless|--print-to-pdf", open(os.path.join(SRC, rel), encoding="utf-8").read())]
quiet_missing = [rel for rel in chrome_files if "QUIET_CHROME_FLAGS" not in open(os.path.join(SRC, rel), encoding="utf-8").read()]
check(f"every Chrome launch ({', '.join(chrome_files)}) carries languard.QUIET_CHROME_FLAGS", chrome_files and not quiet_missing, quiet_missing)
for flag in ("--disable-background-networking", "--disable-component-update", "--disable-sync", "--metrics-recording-only",
             "--disable-domain-reliability", "--disable-breakpad", "--no-pings", "--disable-client-side-phishing-detection"):
    if flag not in languard.QUIET_CHROME_FLAGS:
        check(f"QUIET_CHROME_FLAGS has {flag}", False)
check("QUIET_CHROME_FLAGS has the background-service switches", all(f in languard.QUIET_CHROME_FLAGS for f in (
    "--disable-background-networking", "--disable-component-update", "--disable-sync", "--metrics-recording-only",
    "--disable-domain-reliability", "--disable-breakpad", "--no-pings")))
hear_src = open(os.path.join(SRC, "hear.py"), encoding="utf-8").read()
check("hear.py FORCES HF_HUB_OFFLINE=1 (no model downloads at runtime, whatever the environment says)",
      'os.environ["HF_HUB_OFFLINE"] = "1"' in hear_src and "setdefault(\"HF_HUB_OFFLINE\"" not in hear_src)
spawners = {"cleanchrome.py": "child_env(", "takeapart.py": "child_env(", "site_names.py": "child_env(", "missions_link.py": "child_env(",
            "mcp_link.py": "child_env(", "studio.py": "child_env(", "video_link.py": "child_env("}
miss = [f for f, w in spawners.items() if w not in open(os.path.join(SRC, f), encoding="utf-8").read()]
check("programs that may go online start with languard.child_env() (no proxy variables, quiet switches)", not miss, miss)
nospawn = [f for f in ("cleanchrome.py", "takeapart.py", "missions_link.py", "mcp_link.py", "studio.py")
           if "note_spawn(" not in open(os.path.join(SRC, f), encoding="utf-8").read()]
check("every launch of a networked program is written to outbound.log as SPAWN", not nospawn, nospawn)
ff = [f"{f}:{i}" for f in ("bay_adapter.py", "phone_link.py", "studio.py") for i, l in enumerate(open(os.path.join(SRC, f), encoding="utf-8"), 1)
      if re.search(r"\[(?:ff|fp|ffmpeg\(\)|ffprobe\(\)), ", l) and "-protocol_whitelist" not in l]
check("ffmpeg only ever opens local files (-protocol_whitelist file)", not ff, ff)

# ================================================================ 2. UNIT: the switches really reach the programs
env = languard.child_env({"X": "1"})
check("child_env drops every proxy variable and sets the quiet switches",
      not any(k in env for k in languard.PROXY_VARS) and env.get("DO_NOT_TRACK") == "1" and env.get("HF_HUB_OFFLINE") == "1"
      and env.get("npm_config_update_notifier") == "false" and env.get("X") == "1")

BIN = os.path.join(WORK, "fakebin")
os.makedirs(BIN)
DUMP = os.path.join(WORK, "dump")
os.makedirs(DUMP)


def fake(name, body=""):
    p = os.path.join(BIN, name)
    with open(p, "w") as f:
        f.write(f"#!{sys.executable}\nimport json, os, sys\n"
                f"json.dump({{'env': dict(os.environ), 'argv': sys.argv, 'cwd': os.getcwd()}}, open({os.path.join(DUMP, name + '.json')!r}, 'w'))\n"
                + body)
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    return p


# OpenCode: the worker's environment and its opencode.json
oc = fake("opencode", "print('STAGE: LAUNCH'); print('done')\n")
cfg = json.load(open(os.path.join(WORK, "deploy", "config.hub.json")))
cfg.setdefault("missions", {})["opencode_bin"] = oc
missions_link.CTX["cfg"] = cfg
wd = os.path.join(WORK, "data", "missions", "jtest")
out, err = missions_link.run_worker("jtest", "BUILDER", "build a thing", wd, 30, hands=True)
d = json.load(open(os.path.join(DUMP, "opencode.json")))
e = d["env"]
check("OpenCode worker: update check, models.dev fetch, LSP downloads and default plugins switched off",
      all(e.get(k) == "1" for k in ("OPENCODE_DISABLE_AUTOUPDATE", "OPENCODE_DISABLE_MODELS_FETCH", "OPENCODE_DISABLE_LSP_DOWNLOAD",
                                     "OPENCODE_DISABLE_DEFAULT_PLUGINS")), {k: v for k, v in e.items() if k.startswith("OPENCODE")})
check("OpenCode worker: told to work in its own folder, wherever Hearth itself was started (2.4.7)", e.get("PWD") == wd, (e.get("PWD"), wd))
check("OpenCode worker: no proxy variables, and runtime npm/bun package fetches go to a dead local port",
      not any(k in e for k in languard.PROXY_VARS) and e.get("npm_config_registry", "").startswith("http://127.0.0.1:9")
      and e.get("BUN_CONFIG_REGISTRY", "").startswith("http://127.0.0.1:9") and "OPENCODE_ENABLE_EXA" not in e)
conf = json.load(open(os.path.join(wd, "opencode.json")))
check("OpenCode config: only the household brain (enabled_providers, small_model), no share, no autoupdate, no web tools",
      conf.get("enabled_providers") == ["jarvis"] and conf.get("small_model", "").startswith("jarvis/")
      and conf.get("share") == "disabled" and conf.get("autoupdate") is False and conf.get("plugin") == []
      and conf["permission"].get("webfetch") == "deny" and conf["permission"].get("websearch") == "deny"
      and conf["permission"].get("bash") == "deny", conf)
log_txt = open(languard.OUTBOUND_LOG, encoding="utf-8").read() if os.path.exists(languard.OUTBOUND_LOG) else ""
check("the OpenCode launch is in outbound.log as SPAWN", re.search(r"SPAWN\s+RUN opencode .*mission jtest", log_txt), log_txt[-300:])

# MCP stdio servers through a package runner: offline, except the one start right after a confirmed install
import mcp_link  # noqa: E402
fake("npx", "sys.exit(0)\n")
os.environ["PATH"] = BIN + os.pathsep + os.environ.get("PATH", "")
mcp_link.CTX["cfg"] = cfg
s = mcp_link.StdioSession({"id": "t1", "name": "T1", "command": ["npx", "-y", "@example/server"]}, cfg)
s.start(); s.proc.wait(10)
e1 = json.load(open(os.path.join(DUMP, "npx.json")))["env"]
s = mcp_link.StdioSession({"id": "t2", "name": "T2", "command": ["npx", "-y", "@example/server"], "fetch_once": True}, cfg)
s.start(); s.proc.wait(10)
e2 = json.load(open(os.path.join(DUMP, "npx.json")))["env"]
check("an npx/uvx MCP server runs offline from its cache (npm_config_offline, UV_OFFLINE), no proxy variables",
      e1.get("npm_config_offline") == "true" and e1.get("UV_OFFLINE") == "1" and not any(k in e1 for k in languard.PROXY_VARS), e1)
check("...except the first start after sir confirmed its install (that one download is logged)",
      "npm_config_offline" not in e2 and "registry / PyPI" in open(languard.OUTBOUND_LOG, encoding="utf-8").read())
check("a confirmed registry install marks the package for exactly one download (fetch_once)",
      "fetch_once" in open(os.path.join(SRC, "mcp_link.py"), encoding="utf-8").read())

# Chrome for teardowns and smoke tests: the quiet flags and a clean environment
import cleanchrome  # noqa: E402
seen = {}


class FakeProc:
    pid = 2 ** 22 + 1                                             # nobody's

    def poll(self):
        return 0

    def wait(self, timeout=None):
        return 0


def fake_popen(args, **kw):
    seen["args"], seen["env"] = list(args), kw.get("env")
    return FakeProc()


REAL_POPEN = subprocess.Popen       # cleanchrome.subprocess IS subprocess: put both back after
subprocess.Popen = fake_popen
try:
    with cleanchrome.Chrome("/usr/bin/chromium-fake", os.path.join(WORK, "prof"), "self-test J"):
        pass
except cleanchrome.Gone:
    pass
finally:
    subprocess.Popen = REAL_POPEN
check("teardown Chrome: every quiet flag, its own profile, loopback-only debug port, nothing at home, no proxy variables",
      all(f in seen["args"] for f in languard.QUIET_CHROME_FLAGS) and any(a.startswith("--user-data-dir=") for a in seen["args"])
      and "--remote-debugging-address=127.0.0.1" in seen["args"] and any("MAP 192.168.*" in a for a in seen["args"]) and seen["env"] is not None
      and not any(k in seen["env"] for k in languard.PROXY_VARS), seen.get("args"))
check("...and its profile is gone afterwards, also when it did not start", os.listdir(os.path.join(WORK, "prof", "profiles")) == [])
# languard itself: no proxies, cloud only https, redirects refused unless listed
check("languard's openers carry no proxy handler from the environment", all(
    not any(isinstance(h, urllib.request.ProxyHandler) and h.proxies for h in op.handlers)
    for op in (languard._OPENER, languard._WEB_OPENER, languard._CLOUD_FOLLOW_OPENER, languard._SELF_OPENER)))
try:
    languard.open_cloud(urllib.request.Request("http://api.example.com/x"), 2, "cloud: test")
    ok = False
except languard.NotLocal:
    ok = True
check("open_cloud refuses plain http", ok)
check("nothing in this process tried to reach outside this machine (unit part)", not ATTEMPTS, ATTEMPTS)

# ================================================================ 3. DYNAMIC: the real page in a headless browser
try:
    from playwright.sync_api import sync_playwright
except Exception:  # noqa: BLE001
    sync_playwright = None
if sync_playwright is None:
    print("NOTE dynamic page check not run: Python Playwright is not installed here (pip install playwright; playwright install chromium)")
else:
    socket.socket.connect, socket.getaddrinfo = _real_connect, _real_gai
    for k in languard.PROXY_VARS:
        os.environ.pop(k, None)
    hub = json.load(open(os.path.join(WORK, "deploy", "config.hub.json")))
    txt = json.dumps(hub)
    txt = re.sub(r"https?://(?!127\.0\.0\.1[:/\"])[A-Za-z0-9.\-]+(?::\d+)?", "http://127.0.0.1:9", txt)   # hermetic: no real server is contacted
    hub = json.loads(txt)
    hub["notes_dir"] = "notes"
    hub.pop("database", None)
    hub.setdefault("hands", {})["url"] = "http://127.0.0.1:9/v1"     # the GUI model's built-in LAN default
    hub.setdefault("missions", {}).pop("allow_cdn", None)
    json.dump(hub, open(os.path.join(WORK, "config.json"), "w"), indent=2)
    mid = "a1b2c3d4e5"
    app = os.path.join(WORK, "data", "missions", mid, "app")
    os.makedirs(app, exist_ok=True)
    open(os.path.join(app, "index.html"), "w").write(
        "<!doctype html><title>t</title><link rel=stylesheet href='https://fonts.googleapis.com/css2?family=Inter'>"
        "<script src='https://cdn.jsdelivr.net/npm/three@0.165.0/build/three.min.js'></script>"
        "<script src='https://unpkg.com/gsap@3.12.5/dist/gsap.min.js'></script><img src='https://example.com/x.png'>"
        "<script>fetch('https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js').catch(()=>{})</script><p>app</p>")
    if os.path.exists(languard.OUTBOUND_LOG):
        os.remove(languard.OUTBOUND_LOG)
    subprocess.run([sys.executable, "build.py"], cwd=WORK, capture_output=True, timeout=180)
    s0 = socket.socket(); s0.bind(("127.0.0.1", 0)); port = s0.getsockname()[1]; s0.close()
    senv = {k: v for k, v in os.environ.items() if k not in languard.PROXY_VARS}
    senv.update(KG_PORT=str(port), KG_HOST="127.0.0.1")
    slog = open(os.path.join(WORK, "server.log"), "w")
    srv = subprocess.Popen([sys.executable, "server.py"], cwd=WORK, env=senv, stdout=slog, stderr=subprocess.STDOUT)
    BASE = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            languard._SELF_OPENER.open(BASE + "/", timeout=1)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    leaks, reqs, opened, perr = [], [], [], []
    try:
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            ctx = br.new_context(viewport={"width": 1280, "height": 860})
            ctx.add_init_script("try { localStorage.setItem('kg.person', 'Sam'); } catch (e) {}")

            def route(r):
                u = r.request.url
                if (urllib.request.urlparse(u).hostname or "") in ("127.0.0.1", "localhost"):
                    return r.continue_()
                leaks.append(u)                  # it got past the CSP and would have gone onto the network
                return r.abort()
            ctx.route("**/*", route)
            # V8.1's page (the main page now): our Tools panel, the dock, the person, the organs
            v8 = ctx.new_page()
            v8.on("request", lambda r: reqs.append(r.url))
            v8.on("pageerror", lambda e: perr.append("v8: " + str(e)[:160]) if "Failed to resolve module" not in str(e) and "three" not in str(e) else None)
            v8.goto(BASE + "/?mute=1", wait_until="load")
            v8.wait_for_selector(".pchip", timeout=20000)
            time.sleep(1.5)
            v8opened = []
            for sel in [".pchip", "#j-bell", "#j-live", "#j-mute", "#j-mute", "#whoChip"]:
                try:
                    v8.keyboard.press("Escape")
                    v8.locator(sel).first.click(timeout=5000)
                    time.sleep(1.2)
                    v8opened.append(sel)
                except Exception as ex:  # noqa: BLE001
                    perr.append(f"v8 {sel}: {str(ex)[:100]}")
            for label in ("#eyesChip", "#holoChip", "#focusChip", "#watchChip"):
                if v8.locator(label).count():
                    try:
                        v8.keyboard.press("Escape")
                        v8.locator(label).click(timeout=5000); time.sleep(1.2); v8opened.append(label)
                    except Exception as ex:  # noqa: BLE001
                        perr.append(f"v8 {label}: {str(ex)[:100]}")
            v8.close()
            opened.append(f"V8.1 page: {len(v8opened)}")
            for path in (f"/mission_app/{mid}/index.html", "/oauth/mcp?error=denied", "/nope"):
                p2 = ctx.new_page()
                p2.on("request", lambda r: reqs.append(r.url))
                try:
                    p2.goto(BASE + path, wait_until="load", timeout=15000)
                    time.sleep(1.5)
                except Exception as ex:  # noqa: BLE001
                    perr.append(f"{path}: {str(ex)[:100]}")
                p2.close()
            br.close()
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa: BLE001
            srv.kill()
    check(f"the page opened with every panel and sense ({len(opened)}: {', '.join(opened)})", len(v8opened) >= 9 and not [e for e in perr if e.startswith("v8 ")], perr)
    check(f"no request from the page, its panels, a built app or the server's own pages reached any host but this "
          f"server ({len(reqs)} requests)", not leaks and reqs, leaks)
    tried = sorted({u for u in reqs if (urllib.request.urlparse(u).hostname or "") not in ("127.0.0.1", "localhost")
                    and not u.startswith(("data:", "blob:", "about:"))})
    check("the built app's CDN, Google Fonts and hotlinked-image attempts were all stopped by its CSP",
          {"cdn.jsdelivr.net", "unpkg.com", "fonts.googleapis.com", "example.com"} <= {urllib.request.urlparse(u).hostname for u in tried}
          and not leaks, tried)
    ol = open(languard.OUTBOUND_LOG, encoding="utf-8").read().splitlines() if os.path.exists(languard.OUTBOUND_LOG) else []
    odd = [ln for ln in ol if re.search(r"\s(CLOUD|WEB)\s", ln) or (" SENT " in ln and not re.search(r" (127\.0\.0\.1|localhost):", ln))]
    check(f"the server copy's outbound.log ({len(ol)} lines) has no CLOUD or WEB traffic and nothing beyond this machine",
          not odd, odd[:5])

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed   (work copy: {WORK})")
sys.exit(0 if all(RESULTS) else 1)
