#!/usr/bin/env python3
"""Switch "Jarvis, update yourself" on or off (1.7.0). Run as root FROM THE GIT CLONE, through the installer:

    sudo ./deploy/install.sh --self-update        on: Jarvis may ask for an update; root runs it (deploy/self_update.py)
    sudo ./deploy/install.sh --no-self-update     off: nothing listens any more
    sudo python3 deploy/setup_update.py --show    what is set

What "on" puts on this machine (all root-owned; nothing here is writable by Jarvis's own user):
    /etc/jarvis-update.conf                     which clone, whose it is, which Jarvis folders may ask (grown-ups only)
    /usr/local/sbin/jarvis-self-update          a copy of deploy/self_update.py (refreshed by every later install)
    /etc/systemd/system/jarvis-update.service   runs it, as root, once per request
    /etc/systemd/system/jarvis-update.path      starts the service when a request file appears
    /var/lib/jarvis-update/                     status.json (what happened; everyone may read), last.log, previous.json
and, in each grown-up's Jarvis folder, an empty update/ folder for its requests.

Needs: this folder to be a git clone with the read-only deploy key set up (deploy/INSTALL-LINUX.md, "Upgrades straight
from GitHub"), and that key to have no passphrase: nobody is there to type one.
"""
import argparse
import json
import os
import pwd
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
CLONE = os.path.dirname(HERE)
sys.path.insert(0, CLONE)
import hub_names  # noqa: E402
BASE = hub_names.BASE

SERVICE = """[Unit]
Description=Hearth: update itself when a grown-up's Jarvis asks (deploy/self_update.py)
After=network-online.target

[Service]
Type=oneshot
ExecStart={python} {script}
TimeoutStartSec=2h
Nice=5
"""

PATH_UNIT = f"""[Unit]
Description=Hearth: watch for an update request (grown-ups' Jarvis folders only)

[Path]
{{watches}}
Unit={BASE}-update.service

[Install]
WantedBy=multi-user.target
"""


def paths(root):
    j = lambda p: os.path.join(root, p.lstrip("/")) if root else p   # noqa: E731
    return {"conf": j(hub_names.UPDATE_CONF), "script": j(f"/usr/local/sbin/{BASE}-self-update"),
            "checker": j("/usr/local/sbin/hearth_release_check.py"),
            "signers": j("/etc/hearth/allowed_signers"),
            "service": j(f"/etc/systemd/system/{BASE}-update.service"), "path": j(f"/etc/systemd/system/{BASE}-update.path"),
            "state": j(hub_names.UPDATE_STATE), "record": j(hub_names.RECORD)}


def adult_homes(prefix, family_json, record=hub_names.RECORD):
    """The Jarvis folders that may ask: the hub's (single mode, or the first person's, always a grown-up) and every
    other grown-up's. A child's folder is never listed, so nothing a child's Jarvis writes is ever looked at.
    Who is a grown-up comes from ROOT'S record of the family when there is one (1.10.0), and each folder is worked out
    from the person's id (/opt/jarvis-<id>): family.json is the front door's, its own user can write it, and a folder
    named there would be watched as told. Without the record (a family set up before 1.10.0, until its next install)
    family.json is read as before."""
    homes = [prefix]
    try:
        if os.path.isfile(record) and not os.path.islink(record):
            with open(record, encoding="utf-8") as f:
                for m in (json.load(f).get("members") or [])[1:]:
                    mid = str(m.get("id") or "")
                    if str(m.get("role") or "").lower() == "adult" and mid.isascii() and mid.isalnum() and mid == mid.lower() and len(mid) <= 24:
                        homes.append(hub_names.HOME_BASE + mid)
            return list(dict.fromkeys(homes))
        with open(family_json, encoding="utf-8") as f:
            fam = json.load(f)
        for m in fam.get("members") or []:
            if str(m.get("role") or "").lower() == "adult" and m.get("home") and m["home"] not in homes:
                homes.append(m["home"])
    except (OSError, ValueError, AttributeError):
        pass
    return homes


def systemctl(a, *args):
    if a.no_systemd:
        return
    subprocess.run(["systemctl", *args], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def turn_on(a, P):
    clone = os.path.abspath(a.clone)
    if not os.path.isdir(os.path.join(clone, ".git")):
        raise SystemExit(f"{clone} is not a git clone. Self-update pulls from GitHub, so it needs one:\n"
                         "  deploy/INSTALL-LINUX.md, \"Upgrades straight from GitHub\"")
    if not os.path.isfile(os.path.join(clone, "deploy", "self_update.py")):
        raise SystemExit(f"{clone}/deploy/self_update.py is missing (is this clone on 1.7.0 or later?)")
    owner = pwd.getpwuid(os.stat(os.path.join(clone, ".git")).st_uid).pw_name
    r = subprocess.run(["git", "-C", clone, "config", "--get", "remote.origin.url"], capture_output=True, text=True)
    if not r.stdout.strip() and not a.no_systemd:
        raise SystemExit(f"{clone} has no 'origin' to pull from")
    homes = adult_homes(a.prefix, a.family_json, P["record"])
    conf = {"clone": clone, "owner": owner, "prefix": a.prefix, "state": P["state"], "watch": homes, "branch": a.branch,
            "allowed_signers": P["signers"]}                 # 1.26.2: where root's list of release keys is
    os.makedirs(P["state"], mode=0o755, exist_ok=True)
    os.chmod(P["state"], 0o755)
    for k in ("conf", "script", "service", "path"):
        os.makedirs(os.path.dirname(P[k]), exist_ok=True)
    write(P["conf"], json.dumps(conf, indent=1) + "\n", 0o644)
    with open(os.path.join(clone, "deploy", "self_update.py"), encoding="utf-8") as f:
        write(P["script"], f.read(), 0o755)                  # a new file each time: a run in progress keeps the one it started with
    rc = os.path.join(clone, "deploy", "release_check.py")
    if os.path.isfile(rc):                                   # 1.26.0: root's own copy of the signed-release check
        with open(rc, encoding="utf-8") as f:
            write(P["checker"], f.read(), 0o644)
    write(P["service"], SERVICE.format(python=shutil.which("python3") or "/usr/bin/python3", script=P["script"]), 0o644)
    watches = "\n".join(f"PathExists={h}/update/{k}" for h in homes for k in ("check", "update", "rollback"))
    write(P["path"], PATH_UNIT.format(watches=watches), 0o644)
    for h in homes:                                          # where each grown-up's Jarvis leaves its request
        d = os.path.join(h, "update")
        if os.path.islink(d):
            os.unlink(d)
        os.makedirs(d, mode=0o700, exist_ok=True)
        st = os.stat(h)
        if os.geteuid() == 0:
            os.chown(d, st.st_uid, st.st_gid, follow_symlinks=False)
        os.chmod(d, 0o700)
    status = os.path.join(P["state"], "status.json")
    if not os.path.isfile(status):
        write(status, json.dumps({"id": "0", "kind": "enabled", "result": "enabled", "at": round(time.time(), 1)}) + "\n", 0o644)
    systemctl(a, "daemon-reload")
    systemctl(a, "enable", "--now", BASE + "-update.path")
    systemctl(a, "restart", BASE + "-update.path")            # (the list of folders may have changed)
    if not a.quiet:
        print(f"Self-update is on. Clone: {clone} (pulled as {owner}). Who may ask: " + ", ".join(homes))
        print('Say "Jarvis, is there an update?" or "Jarvis, update yourself". Off again: sudo ./deploy/install.sh --no-self-update')
    return conf


def write(path, text, mode):
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def turn_off(a, P):
    systemctl(a, "disable", "--now", BASE + "-update.path")
    for k in ("path", "service", "script", "checker", "conf"):
        try:
            os.unlink(P[k])
        except OSError:
            pass
    systemctl(a, "daemon-reload")
    try:
        os.unlink(os.path.join(P["state"], "status.json"))   # Jarvis reads this to know whether anyone is listening
    except OSError:
        pass
    if not a.quiet:
        print("Self-update is off: nothing listens for a request any more. Upgrades are ./deploy/update.sh as before.")


def show(a, P):
    try:
        with open(P["conf"], encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        print("Self-update: off")
        return 1
    print(f"Self-update: on\n  clone: {c['clone']} (pulled as {c['owner']}, branch {c.get('branch', 'main')})\n  who may ask: " + ", ".join(c["watch"]))
    try:
        with open(os.path.join(P["state"], "status.json"), encoding="utf-8") as f:
            s = json.load(f)
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(s.get("at") or 0))
        print(f"  last: {s.get('kind')} -> {s.get('result') or s.get('stage')} ({when})" + (f": {s.get('error') or s.get('reason')}" if s.get("error") or s.get("reason") else ""))
    except (OSError, ValueError):
        pass
    if not a.no_systemd:
        r = subprocess.run(["systemctl", "is-active", BASE + "-update.path"], capture_output=True, text=True)
        print("  listening: " + (r.stdout.strip() or "unknown"))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Jarvis: self-update on or off")
    ap.add_argument("--on", action="store_true")
    ap.add_argument("--off", action="store_true")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--refresh", action="store_true", help="if it is on, write everything again (run by every install)")
    ap.add_argument("--clone", default=CLONE)
    ap.add_argument("--prefix", default="/opt/knowledge-galaxy")
    ap.add_argument("--family-json", default=hub_names.FAMILY_JSON)
    ap.add_argument("--branch", default="main")
    ap.add_argument("--root", default="", help="(testing) put the system files under this folder")
    ap.add_argument("--no-systemd", action="store_true", help="(testing) write the files, start nothing")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    P = paths(a.root)
    if a.show:
        return show(a, P)
    if os.geteuid() != 0 and not a.root:
        raise SystemExit("run with sudo")
    if a.off:
        turn_off(a, P)
        return 0
    if a.refresh:
        if not os.path.isfile(P["conf"]):
            return 0
        try:
            with open(P["conf"], encoding="utf-8") as f:
                a.branch = json.load(f).get("branch") or a.branch
        except (OSError, ValueError):
            pass
        if not os.path.isdir(os.path.join(os.path.abspath(a.clone), ".git")):
            print("note: self-update is on, but this install did not come from the git clone, so its files were left as they are")
            return 0
        a.quiet = True
        turn_on(a, P)
        print("Self-update: on (its files were refreshed)")
        return 0
    turn_on(a, P)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(HERE))
    import name_link
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or "/opt/knowledge-galaxy/config.json")      # its lines use the household's name
    sys.exit(main())
