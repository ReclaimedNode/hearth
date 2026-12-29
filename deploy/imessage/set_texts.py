#!/usr/bin/env python3
"""Connect the family's Jarvis to Jarvis Texts on the Mac (run on the hub VM, as root):
    sudo ./deploy/setup.sh texts --url http://192.168.1.60:4790
Asks for the token install-mac.sh printed (typed or pasted, not shown), checks the Mac answers, and writes
"texts": {"imessage": {"url", "token"}} into every family member's config (the hub's and /opt/jarvis-*), then
restarts them. The token never leaves this machine except to the Mac itself.
"""
import argparse
import getpass
import glob
import http.client
import json
import os
import subprocess
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import hub_names  # noqa: E402


def check(url, token):
    u = urllib.parse.urlsplit(url)
    c = http.client.HTTPConnection(u.hostname, u.port or 4790, timeout=30)       # the Mac on the home network only
    c.request("GET", "/health", headers={"Authorization": f"Bearer {token}"})
    r = c.getresponse()
    body = r.read()
    c.close()
    try:
        return r.status, json.loads(body or b"{}")
    except ValueError:
        return r.status, {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True, help="http://<the Mac's address>:4790")
    ap.add_argument("--hub", default="/opt/knowledge-galaxy")
    a = ap.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("run with sudo")
    u = urllib.parse.urlsplit(a.url)
    if u.scheme != "http" or not u.hostname:
        raise SystemExit("--url looks like http://192.168.1.60:4790")
    token = getpass.getpass("Hearth Texts token (from the Mac, not shown): ").strip()
    if len(token) < 24:
        raise SystemExit("that token is too short: copy the whole line after 'token:' on the Mac")
    try:
        st, h = check(a.url, token)
    except OSError as e:
        raise SystemExit(f"the Mac didn't answer at {a.url} ({e}). Is Hearth Texts running there, and is this VM's "
                         "address the one install-mac.sh was given with --hub?")
    if st == 403:
        raise SystemExit(f"the Mac refused: {h.get('error') or 'wrong token or this VM is not on its allow list'}")
    print(f"   the Mac answers: {h.get('account') or '?'} ({'iMessage ready' if h.get('ok') else h.get('error') or 'not ready'})")
    homes = [a.hub] + sorted(p for p in glob.glob(hub_names.HOME_BASE + "*") if p != hub_names.FAMILY_DIR)
    services = []
    for home in homes:
        p = os.path.join(home, "config.json")
        if not os.path.exists(p):
            continue
        c = json.load(open(p))
        c["texts"] = {"imessage": {"url": a.url.rstrip("/"), "token": token}}
        st = os.stat(p)
        tmp = p + ".tmp"
        with open(tmp, "w") as f:
            json.dump(c, f, indent=2)
        os.chmod(tmp, st.st_mode & 0o777)
        os.chown(tmp, st.st_uid, st.st_gid)
        os.replace(tmp, p)
        name = (c.get("owner") or {}).get("name") or os.path.basename(home)
        print(f"   {name}: connected")
        services.append("knowledge-galaxy" if home == a.hub else os.path.basename(home))
    for s in services:
        subprocess.run(["systemctl", "restart", s], check=False)
    print("Done. Try: \"Jarvis, text me 'hello'\" (it asks before sending).")


if __name__ == "__main__":
    sys.exit(main())
