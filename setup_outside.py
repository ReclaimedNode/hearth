#!/usr/bin/env python3
"""Open (or close) the outside door: put your Cloudflare Access application into config.json, in the right place.

    sudo ./deploy/install.sh --outside              (the installer asks, saves, then restarts Jarvis and the front door)
    sudo ./deploy/setup.sh outside                       asks two questions
    sudo ./deploy/setup.sh outside --team NAME --aud TAG no questions
    sudo ./deploy/setup.sh outside --off                 closes the door again
    ./deploy/setup.sh outside --show                     what is set now

* Two values, both from the Cloudflare dashboard (deploy/sections/OUTSIDE.md): your team name
  (Zero Trust > Settings) and the application's AUD tag (the application > Additional settings).
* Both are checked before anything is written; a value that doesn't look right is asked again, never saved.
* config.json keeps its owner and permissions; a backup is made first (config.backup-outside-<time>.json).
  In family mode the front door's family.json gets the same setting, the same way.
* Neither value is a secret: they only say which Cloudflare sign-in Jarvis trusts.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import access_link  # noqa: E402
import hub_names  # noqa: E402
from setup_keys import save  # noqa: E402  the one safe way to write config.json

CONFIG = os.environ.get("JARVIS_CONFIG") or os.path.join(HERE, "config.json")
FAMILY_JSON = os.environ.get("JARVIS_FAMILY") or hub_names.FAMILY_JSON
SUFFIX = ".cloudflareaccess.com"


def team_domain(typed):
    """'yourteam', 'yourteam.cloudflareaccess.com' or the full https address -> the host, or None."""
    t = re.sub(r"^https?://", "", str(typed or "").strip().lower()).split("/")[0]
    if t and "." not in t:
        t += SUFFIX
    return t if access_link.settings({"team_domain": t, "aud": "0" * 64}) else None


def aud_tag(typed):
    a = re.sub(r"\s+", "", str(typed or "")).lower()
    return a if access_link.settings({"team_domain": "x" + SUFFIX, "aud": a}) else None


def current(cfg):
    return access_link.settings((cfg.get("server") or {}).get("cloudflare_access"))


def apply(cfg, team, aud):
    """Set (or with team None, remove) server.cloudflare_access. True if cfg changed."""
    srv = cfg.setdefault("server", {})
    before = json.dumps(srv.get("cloudflare_access"), sort_keys=True)
    if team is None:
        srv.pop("cloudflare_access", None)
    else:
        srv["cloudflare_access"] = {"team_domain": team, "aud": aud}
    return json.dumps(srv.get("cloudflare_access"), sort_keys=True) != before


def apply_family(fam, team, aud):
    before = json.dumps(fam.get("cloudflare_access"), sort_keys=True)
    if team is None:
        fam.pop("cloudflare_access", None)
    else:
        fam["cloudflare_access"] = {"team_domain": team, "aud": aud}
    return json.dumps(fam.get("cloudflare_access"), sort_keys=True) != before


def ask(prompt, parse, keep):
    for _ in range(3):
        try:
            typed = input(f"    {prompt}{f' [Enter keeps {keep}]' if keep else ''}: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        if not typed:
            return keep
        v = parse(typed)
        if v:
            return v
        print("      that doesn't look right; try again (or press Enter to leave it)")
    return None


def notes(cfg):
    srv = cfg.get("server") or {}
    out = []
    if not srv.get("trusted_proxies") and not srv.get("door_secret"):
        out.append("server.trusted_proxies is empty: add your reverse proxy's address, or Jarvis won't see that a request came through Cloudflare")
    if not srv.get("public_name"):
        out.append("server.public_name is empty: set it to the name people type (jarvis.example.com)")
    return out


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
    now = current(cfg)
    if "--show" in args:
        print(f"outside door: {'OPEN for Cloudflare Access team ' + now[0] + ', application ' + now[1] if now else 'closed (home network only)'}")
        return 0
    if "--off" in args:
        team = aud = None
    elif opt("--team") or opt("--aud"):
        team, aud = team_domain(opt("--team")), aud_tag(opt("--aud"))
        if not team or not aud:
            print("not saved: " + ("--team must be your team name (yourteam or yourteam.cloudflareaccess.com)" if not team
                                    else "--aud must be the application's AUD tag (a long string of 0-9 and a-f)"))
            return 2
    else:
        if not sys.stdin.isatty():
            print("this asks two questions and needs a terminal (or use --team NAME --aud TAG)")
            return 2
        print("The outside door: use Jarvis from outside the house through Cloudflare Access.")
        print("Both values are in the Cloudflare dashboard (deploy/sections/OUTSIDE.md). Enter leaves things as they are.")
        team = ask("Team name (Zero Trust > Settings), e.g. yourteam", team_domain, now[0] if now else None)
        aud = ask("Application AUD tag (the application > Additional settings)", aud_tag, now[1] if now else None) if team else None
        if not team or not aud:
            print("nothing changed")
            return 0
    if not os.access(CONFIG, os.W_OK):
        print(f"can't write {CONFIG}: run this with sudo")
        return 2
    changed = apply(cfg, team, aud)
    if changed:
        print(f"saved to {CONFIG} (server.cloudflare_access); backup: {os.path.basename(save(CONFIG, cfg, 'outside'))}")
    if os.path.exists(FAMILY_JSON):                       # family mode: the front door is what checks the token
        try:
            with open(FAMILY_JSON, encoding="utf-8") as f:
                fam = json.load(f)
            if apply_family(fam, team, aud):
                save(FAMILY_JSON, fam, "outside")
                print(f"saved to {FAMILY_JSON} (the family front door)")
                changed = True
        except PermissionError:
            print(f"the front door's {FAMILY_JSON} needs sudo: run  sudo ./deploy/install.sh  to hand it the setting")
        except (OSError, ValueError) as e:
            print(f"couldn't update {FAMILY_JSON}: {e}")
    print("outside door: " + (f"OPEN for Cloudflare Access team {team}" if team else "closed (home network only)")
          + ("" if changed else " (already set, nothing to change)"))
    for n in notes(cfg) if team else []:
        print("note: " + n)
    if changed and "--from-installer" not in args:
        print("to take effect:  sudo systemctl restart knowledge-galaxy" + (" " + hub_names.FRONTDOOR if os.path.exists(FAMILY_JSON) else ""))
    return 0


if __name__ == "__main__":
    import name_link
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or os.path.join(HERE, "config.json"))      # its lines use the household's name for its assistant
    sys.exit(main())
