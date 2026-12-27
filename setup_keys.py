#!/usr/bin/env python3
"""Type in the keys and settings Jarvis is still waiting for, on this machine, straight into config.json.

    sudo ./deploy/install.sh --keys                 (the installer runs this, then restarts Jarvis)
    sudo ./deploy/install.sh --keys-only claude     (the same, asking only for the items you name)
    sudo ./deploy/setup.sh keys [--all] [--only ha,google]

* Asks only for what is still missing (--all: also optional extras like Telegram, Retell, Claude).
* Press Enter to skip any question. Secrets are typed hidden and never printed back, logged or sent anywhere,
  except a Home Assistant token, which is tried once against your own Home Assistant so you know it works.
* config.json keeps its owner and permissions; a backup is made first (config.backup-keys-<time>.json, same permissions).
"""
import getpass
import json
import os
import stat
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import config_needs as N  # noqa: E402


def ask(prompt, secret):
    try:
        v = (getpass.getpass if secret else input)(f"    {prompt}{' (hidden)' if secret else ''}: ")
    except (EOFError, KeyboardInterrupt):
        print()
        raise SystemExit("stopped; nothing more was changed")
    return v.strip()


def ha_get(cfg, path, token):
    import languard
    url = str(N.get(cfg, "home_assistant.url") or "").rstrip("/")
    req = urllib.request.Request(url + "/api" + path, headers={"Authorization": "Bearer " + token})
    with languard.open_lan(req, 6, reason="setup_keys: check the Home Assistant token") as r:
        return json.loads(r.read() or b"null")


def ha_phones(cfg):
    out = []
    for d in ha_get(cfg, "/services", N.get(cfg, "home_assistant.token")) or []:
        if d.get("domain") == "notify":
            out += [s for s in (d.get("services") or {}) if s.startswith("mobile_app_")]
    return sorted(out)


def save(path, cfg, tag="keys"):
    """Write config.json safely (every setup script uses this): a dated backup first, the new file born private (never
    readable by others, even for a moment), then the original's mode and owner, then an atomic swap.
    This usually runs as root in a folder Jarvis's own user can write, so nothing here goes through a link: the config
    must be a real file, and the backup and the new file are made fresh (an existing name is refused, not opened)."""
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise SystemExit(f"{path} is not a plain file (a link or something else is in its place): not touched")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    backup = os.path.join(os.path.dirname(path) or ".", f"config.backup-{tag}-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.json")
    tmp = f"{path}.{os.getpid()}.tmp"

    def fresh(name, text):
        if os.path.lexists(name):
            os.unlink(name)
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fchmod(f.fileno(), st.st_mode & 0o777)
            if hasattr(os, "fchown"):
                try:
                    os.fchown(f.fileno(), st.st_uid, st.st_gid)
                except PermissionError:
                    pass

    with os.fdopen(os.open(path, os.O_RDONLY | nofollow), encoding="utf-8") as f:
        fresh(backup, f.read())
    fresh(tmp, json.dumps(cfg, indent=2))
    os.replace(tmp, path)
    return backup


def main():
    args = sys.argv[1:]
    want_all = "--all" in args
    only = set()
    if "--only" in args:
        only = set(args[args.index("--only") + 1].split(","))
    path = os.environ.get("JARVIS_CONFIG") or os.path.join(ROOT, "config.json")
    cfg = json.load(open(path, encoding="utf-8"))
    known = [it["id"] for it in N.checklist(cfg)]
    unknown = sorted(only - set(known))
    if unknown:
        print(f"--only: no item called {', '.join(unknown)}. The items are: {', '.join(known)}")
        return 2
    if not sys.stdin.isatty():
        raise SystemExit("setup_keys.py needs a terminal to type into (it never reads keys from a pipe or a file)")
    print("Jarvis keys and settings. Press Enter to skip any question; nothing is changed until the end.\n")
    changed = []
    for it in N.checklist(cfg):
        if only and it["id"] not in only:
            continue
        if it["state"] in ("ready", "n/a") or not it.get("fields"):
            continue
        if it["state"] == "off" and not want_all and not only:
            continue
        need = N.missing_fields(cfg, it)
        if not need:
            continue
        print(f"  {it['tool']}  [{it['kind']}]\n    where: {it['how']}")
        phones = []
        if it["id"] == "notify" and N.filled(N.get(cfg, "home_assistant.token")):
            try:
                phones = ha_phones(cfg)
                if phones:
                    print("    Home Assistant knows these phones (type the number, the phone's name, or the service):")
                    for n, ph in enumerate(phones, 1):
                        print(f"      {n}. {ph}")
            except Exception as e:  # noqa: BLE001
                print(f"    (could not list phones from Home Assistant: {str(e)[:100]})")
        for p, prompt, secret in need:
            if p == "database.secret_key":               # never typed: made here, never shown
                import base64
                import secrets
                N.put(cfg, p, base64.b64encode(secrets.token_bytes(32)).decode())
                changed.append(p)
                print("    ✔ made a new encryption key for the database (kept only in config.json; not shown)")
                continue
            v = ask(prompt, secret)
            if not v:
                continue
            if p == "home_assistant.token":
                try:
                    ha_get(cfg, "/", v)
                    print("    ✔ Home Assistant accepted the token")
                except Exception as e:  # noqa: BLE001
                    print(f"    ! Home Assistant did not accept it ({str(e)[:100]}); saving anyway, check it later")
            if p.startswith("home_assistant.notify."):
                v = N.phone_service(v, phones)
                if not v:
                    continue
                print(f"    ✔ saved as {v}" + ("" if not phones or v in phones else "  (Home Assistant doesn't list that one yet: check the name)"))
            N.put(cfg, p, v)
            changed.append(p)
        print()
    if not changed:
        if only:
            ready = [it["id"] for it in N.checklist(cfg) if it["id"] in only and it["state"] in ("ready", "n/a")]
            if ready:
                print(f"{', '.join(ready)}: already set. To replace a value, change it in config.json.")
        print("Nothing changed.")
        return 0
    backup = save(path, cfg)
    print(f"Saved {len(changed)} setting(s): {', '.join(changed)}")
    print(f"Backup of the previous config: {os.path.basename(backup)}")
    print("Restart Jarvis to use them: sudo systemctl restart knowledge-galaxy")
    return 0


if __name__ == "__main__":
    import name_link
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or os.path.join(ROOT, "config.json"))      # its lines use the household's name for its assistant
    sys.exit(main())
