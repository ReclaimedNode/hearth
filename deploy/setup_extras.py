#!/usr/bin/env python3
"""Optional pieces the installer can set up on this machine (1.23.0), so a household needs fewer separate projects.

    sudo python3 deploy/setup_extras.py search                 SearXNG in Docker on 127.0.0.1:8888, web.searxng_url set
    sudo python3 deploy/setup_extras.py reach tailscale        HTTPS + away from home through Tailscale (no ports opened)
    sudo python3 deploy/setup_extras.py reach cloudflare       HTTPS + away from home through a Cloudflare Tunnel (your domain)
    ... --config /opt/knowledge-galaxy/config.json             (default) the Jarvis to change
    ... --dry-run                                              print the commands, change nothing

Called by deploy/install.sh (--with-search, --reach tailscale|cloudflare, or yes to its questions). Every download is
from the project's own package repository (Docker's image registry, Tailscale's and Cloudflare's apt repositories) and
is printed first. Secrets (the Cloudflare tunnel token) are typed hidden and go straight into a root-only file.
Standard library only.
"""
import argparse
import getpass
import json
import os
import re
import secrets
import shutil
import subprocess
import sys

LOCAL = "/opt/hearth-local"
SEARX_DIR = LOCAL + "/searxng"
SEARX_PORT = 8888
SEARX_IMAGE = "docker.io/searxng/searxng:latest"
CF_TOKEN = "/etc/cloudflared/hearth.env"           # TUNNEL_TOKEN=..., root only; systemd reads it, cloudflared never logs it
CF_UNIT = "/etc/systemd/system/hearth-tunnel.service"
HUB_PORT = 4700
DRY = False


def say(msg):
    print(f"\033[1m== {msg}\033[0m", flush=True)


def run(cmd, check=True, **kw):
    print("   $ " + " ".join(cmd), flush=True)
    if DRY:
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return subprocess.run(cmd, check=check, **kw)


def write(path, text, mode=0o644):
    print(f"   write {path}", flush=True)
    if DRY:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(path + ".tmp", mode)
    os.replace(path + ".tmp", path)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, cfg):
    if DRY:
        print(f"   (dry run) {path} not changed", flush=True)
        return
    with open(path, "w", encoding="utf-8") as f:       # in place: keeps owner and mode, like the installer's other steps
        json.dump(cfg, f, indent=2)


def distro():
    info = {}
    try:
        for line in open("/etc/os-release"):
            k, _, v = line.strip().partition("=")
            info[k] = v.strip('"')
    except OSError:
        pass
    return info.get("ID", "debian"), info.get("VERSION_CODENAME", "")


# ---------------------------------------------------------------- web search
def searx_settings(secret):
    """use_default_settings keeps SearXNG's own list of engines; Hearth needs the JSON format, and no rate limiter
    (it is the only client, on 127.0.0.1)."""
    return ("use_default_settings: true\n"
            "general:\n  instance_name: \"Hearth search\"\n"
            "server:\n"
            f"  secret_key: \"{secret}\"\n"
            "  limiter: false\n  image_proxy: false\n  public_instance: false\n"
            "search:\n  safe_search: 1\n  formats:\n    - html\n    - json\n")


def set_search(cfg, url):
    cfg.setdefault("web", {})["searxng_url"] = url
    cfg["web"]["enabled"] = True
    return cfg


def search(config):
    say("Web search: SearXNG in Docker on this machine (127.0.0.1 only)")
    if not shutil.which("docker"):
        run(["apt-get", "install", "-y", "docker.io"])
        run(["systemctl", "enable", "--now", "docker"], check=False)
    path = os.path.join(SEARX_DIR, "settings.yml")
    if not os.path.exists(path):
        write(path, searx_settings(secrets.token_hex(32)), 0o644)
    run(["chown", "-R", "977:977", SEARX_DIR])          # the image runs as its own searxng user (uid 977)
    run(["docker", "rm", "-f", "hearth-searxng"], check=False, capture_output=True)
    run(["docker", "run", "-d", "--name", "hearth-searxng", "--restart", "unless-stopped",
         "-p", f"127.0.0.1:{SEARX_PORT}:8080", "-v", f"{SEARX_DIR}:/etc/searxng", SEARX_IMAGE])
    url = f"http://127.0.0.1:{SEARX_PORT}"
    save(config, set_search(load(config), url))
    print(f"   config.json: web.searxng_url = {url}")


# ---------------------------------------------------------------- HTTPS and away from home
def set_reach(cfg, name):
    """The name people use, and 127.0.0.1 as the proxy in front (tailscale serve / cloudflared run on this machine)."""
    srv = cfg.setdefault("server", {})
    srv["public_name"] = name
    proxies = [p for p in (srv.get("trusted_proxies") or []) if p]
    if "127.0.0.1" not in proxies:
        proxies.append("127.0.0.1")
    srv["trusted_proxies"] = proxies
    return cfg


NAME_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def tailscale(config):
    say("Tailscale: HTTPS and away from home, nothing opened on your router")
    if not shutil.which("tailscale"):
        dist, code = distro()
        base = f"https://pkgs.tailscale.com/stable/{dist}/{code}"
        run(["curl", "-fsSL", "-o", "/usr/share/keyrings/tailscale-archive-keyring.gpg", base + ".noarmor.gpg"])
        run(["curl", "-fsSL", "-o", "/etc/apt/sources.list.d/tailscale.list", base + ".tailscale-keyring.list"])
        run(["apt-get", "update", "-q"])
        run(["apt-get", "install", "-y", "tailscale"])
    print("   Sign this machine in to your tailnet: open the link Tailscale prints (once).")
    run(["tailscale", "up"])
    run(["tailscale", "serve", "--bg", f"http://127.0.0.1:{HUB_PORT}"])
    name = "hearth.example.ts.net"
    if not DRY:
        st = json.loads(subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, check=True).stdout)
        name = str((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
    if not NAME_RE.match(name):
        raise SystemExit(f"Tailscale gave no usable name ({name!r}); turn on MagicDNS and HTTPS in the Tailscale admin page")
    save(config, set_reach(load(config), name))
    print(f"   Hearth is at https://{name}/ on every device signed in to your tailnet (phones: the Tailscale app).")
    print("   If the page says HTTPS is off: Tailscale admin -> DNS -> enable MagicDNS and HTTPS Certificates.")


CF_UNIT_TEXT = """[Unit]
Description=Hearth: Cloudflare Tunnel (away from home)
After=network-online.target
Wants=network-online.target

[Service]
EnvironmentFile={token}
ExecStart=/usr/bin/cloudflared tunnel --no-autoupdate run
Restart=always
RestartSec=5
DynamicUser=yes

[Install]
WantedBy=multi-user.target
"""


def cloudflare(config, name=None, token=None):
    say("Cloudflare Tunnel: HTTPS and away from home with your own domain, nothing opened on your router")
    if not shutil.which("cloudflared"):
        run(["curl", "-fsSL", "-o", "/usr/share/keyrings/cloudflare-main.gpg", "https://pkg.cloudflare.com/cloudflare-main.gpg"])
        write("/etc/apt/sources.list.d/cloudflared.list",
              "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main\n")
        run(["apt-get", "update", "-q"])
        run(["apt-get", "install", "-y", "cloudflared"])
    print("   In Cloudflare: Zero Trust -> Networks -> Tunnels -> Create a tunnel (Cloudflared). Give it a public hostname")
    print(f"   such as hearth.yourdomain.com with the service http://localhost:{HUB_PORT}, and copy the tunnel's token.")
    name = (name or input("   The public hostname you gave it: ")).strip().lower()
    if not NAME_RE.match(name):
        raise SystemExit(f"{name!r} is not a host name")
    token = token if token is not None else getpass.getpass("   The tunnel token (hidden; Enter to skip): ").strip()
    if token:
        if not re.fullmatch(r"[A-Za-z0-9_=+/.-]{40,4096}", token):
            raise SystemExit("that doesn't look like a tunnel token (it is one long line of letters and digits)")
        os.makedirs(os.path.dirname(CF_TOKEN), exist_ok=True)
        write(CF_TOKEN, "TUNNEL_TOKEN=" + token + "\n", 0o600)
        write(CF_UNIT, CF_UNIT_TEXT.format(token=CF_TOKEN), 0o644)
        run(["systemctl", "daemon-reload"])
        run(["systemctl", "enable", "--now", "hearth-tunnel"])
    else:
        print(f"   No token: run this again when you have it. ({CF_TOKEN} will hold it, root only.)")
    save(config, set_reach(load(config), name))
    print(f"   config.json: server.public_name = {name}")
    print("   IMPORTANT: put Cloudflare Access in front of it so only your family gets in:")
    print("   sudo ./deploy/install.sh --outside   (deploy/sections/OUTSIDE.md)")


def main(argv=None):
    global DRY
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("search", "reach"))
    ap.add_argument("how", nargs="?", choices=("tailscale", "cloudflare"))
    ap.add_argument("--config", default="/opt/knowledge-galaxy/config.json")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    DRY = a.dry_run
    if os.geteuid() != 0 and not DRY:
        raise SystemExit("run as root (sudo)")
    if a.what == "search":
        search(a.config)
    elif a.how == "tailscale":
        tailscale(a.config)
    elif a.how == "cloudflare":
        cloudflare(a.config)
    else:
        raise SystemExit("reach: tailscale or cloudflare")
    return 0


if __name__ == "__main__":
    sys.exit(main())
