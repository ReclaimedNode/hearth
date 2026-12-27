#!/usr/bin/env python3
"""An app connection on your own network (1.29.0): add an MCP server that runs at home to config.json, the safe way.

    sudo ./deploy/setup.sh connection                     asks: which one, its address, its token (hidden), then tries it
    sudo ./deploy/setup.sh connection --id gods_eye --url http://192.168.1.50:4174/mcp
                                                          no questions but the token (hidden; Enter: it has none)
    sudo ./deploy/setup.sh connection --remove gods_eye   takes it out again
    ./deploy/setup.sh connection --show                   what is set now (never the tokens)

* For a server on your home network that speaks MCP over HTTP: God's Eye View behind its forwarder, for one. Online
  apps (Notion, Linear, ...) are connected by saying "connect Notion" instead; they sign in, nothing is typed here.
* The token is asked for with hidden input and is never an argument, so it is not in your shell history or the
  process list. It goes into config.json only (mcp.servers.<id>.token).
* The server is tried before anything is saved: it must answer as an MCP server with that token. An address that is
  not on your network is refused.
* A connection Jarvis knows (gods_eye) brings its own settings along: the words that send a question to it, the few
  tools the brain is shown directly, and where its links for people point. Set any of them yourself in config.json
  and yours wins.
* config.json keeps its owner and permissions; a backup is made first (config.backup-connection-<time>.json).
* In a family this is the first person's config. Everyone else's Jarvis is made from it at the next install or
  update: grown-ups get the connection, children do not, and a master changes that per person on the Settings page
  (or: sudo ./deploy/setup.sh family --app NAME <id> on|off).
"""
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hub_names  # noqa: E402
import languard  # noqa: E402
from setup_keys import save  # noqa: E402  the one safe way to write config.json

CONFIG = os.environ.get("JARVIS_CONFIG") or os.path.join(HERE, "config.json")
ID_RE = re.compile(r"^[a-z0-9_]{1,24}$")
PROTOCOL = "2025-06-18"
# the ones Jarvis knows (mcp_link.PRESETS has what each brings along); this is only what the questions offer
KNOWN = {"gods_eye": {"name": "God's Eye View", "example": "http://192.168.1.50:4174/mcp",
                      "about": "live flights, ships, satellites, earthquakes and fires on a 3D globe (behind its token forwarder)"}}


def clean_id(typed):
    s = re.sub(r"[^a-z0-9_]+", "_", str(typed or "").strip().lower()).strip("_")[:24]
    return s if ID_RE.match(s) else None


def clean_url(typed):
    """An http(s) address on the home network, or (None, why not)."""
    u = str(typed or "").strip()
    p = urllib.parse.urlsplit(u)
    if p.scheme not in ("http", "https") or not p.hostname:
        return None, "an address starts with http:// or https://, e.g. http://192.168.1.50:4174/mcp"
    if p.username or p.password:
        return None, "leave the sign-in out of the address: the token is asked for separately"
    try:
        languard.check_url(u)
    except languard.NotLocal as e:
        return None, f"that is not on your home network ({str(e)[:120]}). Online apps are connected by saying \"connect <name>\"."
    return u, None


def try_it(url, token, timeout=10):
    """Ask the server to introduce itself, the way Jarvis will. -> (its name and how many tools, None) or (None, why not)."""
    def post(msg, sid=None):
        head = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": PROTOCOL}
        if token:
            head["Authorization"] = "Bearer " + token
        if sid:
            head["Mcp-Session-Id"] = sid
        req = urllib.request.Request(url, data=json.dumps(msg).encode(), headers=head, method="POST")
        with languard.open_lan(req, timeout, reason="setup_connection: try the app connection") as r:
            raw = r.read(2_000_000).decode("utf-8", "replace")
            ctype = (r.headers.get("Content-Type") or "").lower()
            got = r.headers.get("Mcp-Session-Id")
        if "text/event-stream" in ctype:                 # the answer is the last "data:" line that holds a result
            for line in reversed(raw.splitlines()):
                if line.startswith("data:"):
                    try:
                        d = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    if isinstance(d, dict) and ("result" in d or "error" in d):
                        return d, got
            return {}, got
        return (json.loads(raw) if raw.strip() else {}), got

    try:
        d, sid = post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "jarvis-setup", "version": "1"}}})
        info = ((d or {}).get("result") or {}).get("serverInfo")
        if not isinstance(info, dict):
            return None, "it answered, but not as an MCP server (is the address the one ending in /mcp?)"
        try:
            post({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
        except (urllib.error.URLError, ValueError, OSError):
            pass
        t, _ = post({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, sid)
        n = len(((t or {}).get("result") or {}).get("tools") or [])
        return f"{str(info.get('name') or 'server')[:40]} {str(info.get('version') or '')[:20]}".strip() + f", {n} tools", None
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return None, "it refused the token" if token else "it wants a token"
        return None, f"it answered HTTP {e.code}"
    except languard.NotLocal as e:
        return None, f"not on your home network: {str(e)[:120]}"
    except ValueError:
        return None, "it answered, but not as an MCP server (is the address the one ending in /mcp?)"
    except Exception as e:  # noqa: BLE001
        return None, "it is not answering: " + str(getattr(e, "reason", None) or e)[:140]


def apply(cfg, sid, url, token, name=None):
    """Put (or with url None, take out) mcp.servers.<sid>. True if cfg changed. What is already set there otherwise
    (words, expose, page ...) is kept."""
    servers = cfg.setdefault("mcp", {}).setdefault("servers", {})
    before = json.dumps(servers.get(sid), sort_keys=True)
    if url is None:
        servers.pop(sid, None)
    else:
        entry = dict(servers.get(sid) or {})
        entry["name"] = name or entry.get("name") or (KNOWN.get(sid) or {}).get("name") or sid
        entry["url"] = url
        if token:
            entry["token"] = token
        else:
            entry.pop("token", None)
        servers[sid] = entry
    return json.dumps(servers.get(sid), sort_keys=True) != before


def show(cfg):
    servers = ((cfg.get("mcp") or {}).get("servers") or {})
    if not servers:
        print("no app connections of your own are set")
        return
    for sid, c in servers.items():
        c = c if isinstance(c, dict) else {}
        tok = str(c.get("token") or "")
        print(f"   {sid:<14} {str(c.get('name') or sid):<20} {c.get('url') or '(no address)'}  "
              + ("token: set" if tok and not tok.upper().startswith("PUT-") else "token: none"))


def _ask(prompt, secret=False):
    try:
        return (getpass.getpass if secret else input)(f"    {prompt}{' (hidden)' if secret else ''}: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        raise SystemExit("stopped; nothing was changed")


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)

    def opt(name):
        return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else None

    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        print(f"can't read {CONFIG}: {e}")
        return 2
    if "--show" in args:
        show(cfg)
        return 0
    if "--token" in args:
        print("the token is not taken as an argument (it would stay in your shell history): it is asked for, hidden")
        return 2
    if opt("--remove"):
        sid = clean_id(opt("--remove"))
        if not sid or sid not in ((cfg.get("mcp") or {}).get("servers") or {}):
            print("there is no app connection with that name; --show lists them")
            return 2
        url = token = None
    else:
        if not sys.stdin.isatty():
            print("this asks for the token with hidden input and needs a terminal")
            return 2
        sid, url = clean_id(opt("--id")) if opt("--id") else None, opt("--url")
        if opt("--id") and not sid:
            print("--id is lower-case letters, digits and _ (up to 24), e.g. gods_eye")
            return 2
        if not sid:
            print("An app connection on your own network (an MCP server at home). Enter leaves things as they are.")
            for k, v in KNOWN.items():
                print(f"    {k}: {v['name']}, {v['about']}")
            typed = _ask("Which one (one of the names above, or a short name of your own)")
            if not typed:
                print("nothing changed")
                return 0
            sid = clean_id(typed)
            if not sid:
                print("a name is lower-case letters, digits and _ (up to 24); nothing changed")
                return 2
        if not url:
            eg = (KNOWN.get(sid) or {}).get("example") or "http://192.168.1.50:8080/mcp"
            url = _ask(f"Its address on your network, e.g. {eg}")
            if not url:
                print("nothing changed")
                return 0
        url, why = clean_url(url)
        if not url:
            print("not saved: " + why)
            return 2
        token = _ask("Its token (Enter if it has none)", secret=True)
        if re.search(r"\s", token):
            print("not saved: a token has no spaces in it (was more than the token pasted?)")
            return 2
        print("    trying it ...", flush=True)
        seen, why = try_it(url, token)
        if not seen:
            print(f"not saved: {why}")
            return 2
        print(f"    it answers: {seen}")
    if not os.access(CONFIG, os.W_OK):
        print(f"can't write {CONFIG}: run this with sudo")
        return 2
    if not apply(cfg, sid, url, token, opt("--name")):
        print("already set that way, nothing to change")
        return 0
    backup = save(CONFIG, cfg, "connection")
    print((f"removed {sid} from" if url is None else f"saved {sid} to") + f" {CONFIG} (mcp.servers); backup: {os.path.basename(backup)}")
    if cfg.get("family") or os.path.exists(os.environ.get("JARVIS_FAMILY") or hub_names.FAMILY_JSON):
        print("in a family: everyone else's Jarvis gets this at the next install or update (sudo ./deploy/install.sh): "
              "grown-ups have it, children do not, and a master changes that per person on the Settings page.")
    if "--from-installer" not in args:
        print("to take effect:  sudo systemctl restart knowledge-galaxy")
    return 0


if __name__ == "__main__":
    import name_link
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or os.path.join(HERE, "config.json"))      # its lines use the household's name for its assistant
    sys.exit(main())
