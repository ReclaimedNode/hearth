#!/usr/bin/env python3
"""Switch on notifications for the Jarvis app: put your Apple push key into config.json, in the right place.

    sudo ./deploy/install.sh --app                  (the installer asks, saves, hands it to each person's Jarvis, restarts)
    sudo ./deploy/setup.sh app                          asks four questions
    sudo ./deploy/setup.sh app --key-file ~/AuthKey_ABCDE12345.p8 --key-id ABCDE12345 \\
                                                     --team-id TEAM123456 --bundle-id com.example.jarvis
    sudo ./deploy/setup.sh app --off                    notifications off again
    ./deploy/setup.sh app --show                        what is set now (never the key itself)
    sudo ./deploy/setup.sh app --name Friday            what the app calls your assistant
    sudo ./deploy/setup.sh app --name default           back to Jarvis
    sudo ./deploy/install.sh --outside-token        the away-from-home key: asks for the Cloudflare Access service
                                                     token's Client ID and Client Secret, once, here
    sudo ./deploy/setup.sh app --outside-token          the same two questions without the rest of the installer
    sudo ./deploy/setup.sh app --outside-token-off      phones are no longer handed the key
    sudo ./deploy/setup.sh app --fcm-file ~/hearth-firebase-adminsdk.json
                                                     (1.20.0) notifications for the Android app: the service account
                                                     key from the Firebase console (Project settings > Service accounts)
    sudo ./deploy/setup.sh app --fcm-off                Android notifications off again
    sudo ./deploy/setup.sh app --relay https://push.reclaimednode.com hrl_...
                                                     (1.21.0) notifications through a Hearth push relay, for a hub
                                                     without the app publisher's keys; the token comes from the relay
    sudo ./deploy/setup.sh app --relay-key HEARTH-XXXXX-XXXXX-XXXXX-XXXXX
                                                     (2.1.0) the same with a key: 30, 60 or 90 days, a year, or without an end; a
                                                     later key adds its days. The Settings page takes it too
    sudo ./deploy/setup.sh app --relay-off              stop using the relay
                                                     (add --as-typed if Cloudflare's values ever change length)
    sudo ./deploy/setup.sh app --outside-token-expires 2027-11-23
                                                     (1.27.0) the day Cloudflare says the key runs out: the hub warns
                                                     a month before (none: forget the date)

* Four things, all from your Apple developer account (deploy/sections/APP.md): the key file Apple let you download
  once (AuthKey_<Key ID>.p8), its Key ID, your Team ID, and the app's bundle identifier.
* Everything is checked before anything is written: the file must really be a P-256 key, the IDs must look like IDs.
* The key's text is saved inside config.json (app.apns.key), which is private to Jarvis. In a family each person's
  Jarvis gets its copy of the setting from the installer, so there is no shared key file to keep readable.
  You can delete the downloaded .p8 afterwards (keep a copy somewhere safe: Apple will not show it again).
* config.json keeps its owner and permissions; a backup is made first (config.backup-app-<time>.json).
* The app's API itself (/api/v1) needs none of this: it is on as soon as 1.4.0 is installed.
* The away-from-home key (1.12.0) is the Cloudflare Access service token the phones send from outside the house
  (deploy/sections/APP.md). It is typed here once (the secret is not shown as you paste it) and kept in config.json
  (app.outside_token); every signed-in phone then collects it by itself the next time it is at home.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import apns  # noqa: E402
import fcm  # noqa: E402
import hub_home  # noqa: E402
import pushrelay  # noqa: E402
import hub_names  # noqa: E402
import name_link  # noqa: E402
from setup_keys import save  # noqa: E402  the one safe way to write config.json

CONFIG = os.environ.get("JARVIS_CONFIG") or hub_home.kept("config.json")
FAMILY_JSON = os.environ.get("JARVIS_FAMILY") or hub_names.FAMILY_JSON


def key_text(path):
    """The .p8's text if it is a usable key, else None (and why, printed)."""
    p = os.path.expanduser(str(path or "").strip().strip("'\""))
    try:
        with open(p, encoding="utf-8") as f:
            pem = f.read()
        apns.private_number(pem)
    except OSError as e:
        print(f"      can't read {p}: {e.strerror or e}")
        return None
    except (ValueError, UnicodeDecodeError) as e:
        print(f"      {e}")
        return None
    m = re.search(r"-----BEGIN PRIVATE KEY-----.+?-----END PRIVATE KEY-----", pem, re.S)
    return m.group(0) + "\n"


def ident(typed):
    t = str(typed or "").strip().upper()
    return t if apns._KEY_ID_RE.match(t) else None


def bundle(typed):
    t = str(typed or "").strip()
    return t if apns._BUNDLE_RE.match(t) and "." in t else None


def key_id_from(path):
    m = re.search(r"AuthKey_([A-Z0-9]{10})\.p8$", os.path.basename(str(path or "").strip().strip("'\"")))
    return m.group(1) if m else None


def apply(cfg, block):
    """Set (or with block None, remove) app.apns. True if cfg changed."""
    app = cfg.setdefault("app", {})
    before = json.dumps(app.get("apns"), sort_keys=True)
    if block is None:
        app.pop("apns", None)
        if not app:
            cfg.pop("app", None)
    else:
        app["apns"] = block
    return json.dumps((cfg.get("app") or {}).get("apns"), sort_keys=True) != before


def apply_outside(cfg, block):
    """Set (or with block None, remove) app.outside_token. True if cfg changed."""
    app = cfg.setdefault("app", {})
    before = json.dumps(app.get("outside_token"), sort_keys=True)
    if block is None:
        app.pop("outside_token", None)
        if not app:
            cfg.pop("app", None)
    else:
        old = app.get("outside_token") if isinstance(app.get("outside_token"), dict) else {}
        same = all(old.get(k) == block.get(k) for k in ("client_id", "client_secret"))
        app["outside_token"] = dict(block, **({"expires": old["expires"]} if same and old.get("expires") else {}))   # a new key has a new end date
    return json.dumps((cfg.get("app") or {}).get("outside_token"), sort_keys=True) != before


def describe_outside(cfg):
    import app_link
    key = app_link.outside_token(cfg)
    if not key:
        probs = app_link.outside_token_problems(cfg)
        return ("away-from-home key: not set (each phone has it typed in by hand, or works at home only)"
                + "".join("\n  problem: " + p for p in probs))
    cid = key["client_id"]
    return f"away-from-home key: SET (Client ID {cid[:6]}…{cid[-7:]}); signed-in phones collect it at home"


def outside_main(cfg, args, opt):
    """--outside-token / --outside-token-off / --token-id with --token-secret. -> exit code."""
    import app_link
    exact = "--as-typed" not in args            # a service token is 32 characters + .access and a cfast_ secret of 54 today;
                                                # --as-typed is the way through if Cloudflare ever changes that

    def cid_of(typed):
        return app_link.clean_outside_id(typed, exact)

    def secret_of(typed):
        return app_link.clean_outside_secret(typed, exact)
    if "--outside-token-off" in args:
        block = None
    elif opt("--token-id") or opt("--token-secret"):
        cid, secret = cid_of(opt("--token-id")), secret_of(opt("--token-secret"))
        if not cid or not secret:
            print("not saved: " + ("--token-id must be the whole Client ID (32 characters, then .access)" if not cid
                                    else "--token-secret must be the whole Client Secret (cfast_ and 48 more characters; an older one is 64 of 0-9 and a-f)")
                  + "; if Cloudflare's have changed shape, add --as-typed")
            return 2
        block = {"client_id": cid, "client_secret": secret}
    else:
        if not sys.stdin.isatty():
            print("this asks two questions and needs a terminal (or use --token-id ID --token-secret SECRET)")
            return 2
        import getpass
        now = app_link.outside_token(cfg)
        print("The away-from-home key: the Cloudflare Access service token your phones use outside the house.")
        print("Both values are shown once when you create the token in Cloudflare (deploy/sections/APP.md).")
        print("Paste each one; the secret is not shown as you paste. Enter leaves things as they are.")
        cid = ask("Client ID (ends in .access)", cid_of, now["client_id"] if now else None)
        secret = None
        for _ in range(3 if cid else 0):
            try:
                typed = getpass.getpass("    Client Secret" + (" [Enter keeps the saved one]" if now else "") + ": ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not typed:
                secret = now["client_secret"] if now else None
                break
            secret = secret_of(typed)
            if secret:
                break
            print(f"      that doesn't look right ({len(typed)} characters; a Client Secret is cfast_ and 48 more, 54 in all, "
                  "or an older one 64 of 0-9 and a-f): paste it again")
        if not cid or not secret:
            print("nothing changed")
            return 0
        block = {"client_id": cid, "client_secret": secret}
    if not os.access(CONFIG, os.W_OK):
        print(f"can't write {CONFIG}: run this with sudo")
        return 2
    changed = apply_outside(cfg, block)
    if changed:
        print(f"saved to {CONFIG} (app.outside_token); backup: {os.path.basename(save(CONFIG, cfg, 'app'))}")
    print(describe_outside(cfg) + ("" if changed else "  (already set, nothing to change)"))
    if block and not (cfg.get("server") or {}).get("cloudflare_access"):
        print("note: the outside door itself is closed (sudo ./deploy/install.sh --outside): the key is of no use until it is open")
    if changed and "--from-installer" not in args:
        if os.path.exists(FAMILY_JSON):
            print("to take effect for everyone:  sudo ./deploy/install.sh   (it hands the setting to each person's Jarvis and restarts them)")
        else:
            print("to take effect:  sudo systemctl restart knowledge-galaxy")
    return 0


def expires_main(cfg, typed, args):
    """1.27.0: the day Cloudflare says the service token runs out, so the hub can say so a month before."""
    import datetime
    b = (cfg.get("app") or {}).get("outside_token")
    if not isinstance(b, dict):
        print("no away-from-home key is set on this hub (sudo ./deploy/install.sh --outside-token)")
        return 2
    t = str(typed or "").strip().lower()
    if t != "none":
        try:
            day = datetime.date.fromisoformat(t)
        except ValueError:
            print("--outside-token-expires needs a date like 2027-11-23 (Cloudflare shows it beside the service token), or none")
            return 2
        if day < datetime.date.today():
            print(f"{t} has already passed: is that the right year?")
            return 2
    if not os.access(CONFIG, os.W_OK):
        print(f"can't write {CONFIG}: run this with sudo")
        return 2
    before = b.get("expires")
    if t == "none":
        b.pop("expires", None)
    else:
        b["expires"] = t
    if b.get("expires") != before:
        print(f"saved to {CONFIG} (app.outside_token.expires); backup: {os.path.basename(save(CONFIG, cfg, 'app'))}")
        print("to take effect:  sudo systemctl restart knowledge-galaxy")
    print("the away-from-home key's end date: " + (b.get("expires") or "not known") + "; the hub warns from 30 days before")
    return 0


def describe_fcm(cfg):
    f = fcm.settings(cfg)
    probs = fcm.problems(cfg)
    if not f:
        return "Android notifications: off" + "".join("\n  problem: " + p for p in probs)
    return (f"Android notifications: ON (Firebase project {f['project_id']}, {f['account'].get('client_email')})"
            + "".join("\n  problem: " + p for p in probs))


def describe_relay(cfg):
    r = pushrelay.settings(cfg)
    probs = pushrelay.problems(cfg)
    if not r:
        return "push relay: off" + "".join("\n  problem: " + p for p in probs)
    return f"push relay: ON ({r['url']}, token {r['token'][:8]}…; used for phones whose own keys aren't set here)"


def use_key(path, cfg, typed):
    """Hand a key to the relay and keep the setting in the config at `path` (`cfg` is what is in it). The hub's token is made here and saved
    BEFORE it is sent, so a lost answer can simply be asked for again. -> (it worked, until when or why not, the setting)"""
    key = pushrelay.tidy_key(typed)
    if not key:
        return False, "a key looks like HEARTH-XXXXX-XXXXX-XXXXX-XXXXX", None
    app = cfg.setdefault("app", {})
    now = pushrelay.settings(cfg)
    block = now or app.get("push_relay_waiting") or {}
    if not pushrelay.settings({"app": {"push_relay": block}}):
        block = {"url": pushrelay.DEFAULT_URL, "token": pushrelay.new_token()}
        app["push_relay_waiting"] = block
        save(path, cfg, "app")
    ans, why = pushrelay.redeem(block["url"], block["token"], key)
    if not ans:
        return False, why, None
    if not now:
        app.pop("push_relay_waiting", None)
        app["push_relay"] = block
        save(path, cfg, "app")
    return True, pushrelay.words(ans)[1], block


def relay_key_main(cfg, args):
    """--relay-key KEY (or - to read it from standard input). Prints; 3 = the token is new, so everyone's Jarvis has to be handed it."""
    if not os.access(CONFIG, os.W_OK):
        print(f"can't write {CONFIG}: run this with sudo")
        return 2
    i = args.index("--relay-key")
    typed = args[i + 1] if i + 1 < len(args) and args[i + 1][:2] != "--" else ""
    if typed == "-":
        typed = sys.stdin.readline(200)
    key = pushrelay.tidy_key(typed) or (None if typed else ask("The key (HEARTH-...)", pushrelay.tidy_key))
    if not key:
        print("not done: a key looks like HEARTH-XXXXX-XXXXX-XXXXX-XXXXX")
        return 2
    now = pushrelay.settings(cfg)
    ok, words, _ = use_key(CONFIG, cfg, key)
    if not ok:
        print("not done: " + words)
        return 2
    print("the key is good: " + words)
    if now:
        return 0
    print(f"saved to {CONFIG} (app.push_relay); a backup of the file as it was is beside it")
    if "--from-installer" not in args:
        print("to take effect" + (" for everyone:  sudo ./deploy/install.sh" if os.path.exists(FAMILY_JSON) else ":  sudo systemctl restart knowledge-galaxy"))
        return 0
    return 3


def relay_main(cfg, args):
    if not os.access(CONFIG, os.W_OK):
        print(f"can't write {CONFIG}: run this with sudo")
        return 2
    app = cfg.setdefault("app", {})
    before = json.dumps(app.get("push_relay"), sort_keys=True)
    if "--relay-off" in args:
        app.pop("push_relay", None)
    else:
        i = args.index("--relay")
        vals = [a for a in args[i + 1:i + 3] if not a.startswith("--")]
        if len(vals) != 2:
            print("usage: setup.sh app --relay <relay https address> <token from the relay>")
            return 2
        block = {"url": vals[0].strip().rstrip("/"), "token": vals[1].strip()}
        probs = pushrelay.problems({"app": {"push_relay": block}})
        if probs:
            print("not saved: " + "; ".join(probs))
            return 2
        app["push_relay"] = block
    if not app:
        cfg.pop("app", None)
    changed = json.dumps((cfg.get("app") or {}).get("push_relay"), sort_keys=True) != before
    if changed:
        print(f"saved to {CONFIG} (app.push_relay); backup: {os.path.basename(save(CONFIG, cfg, 'app'))}")
    print(describe_relay(cfg) + ("" if changed else "  (already set, nothing to change)"))
    if changed and "--from-installer" not in args:
        if os.path.exists(FAMILY_JSON):
            print("to take effect for everyone:  sudo ./deploy/install.sh   (it hands the setting to each person's Jarvis and restarts them)")
        else:
            print("to take effect:  sudo systemctl restart knowledge-galaxy")
    return 0


def describe(cfg):
    import app_link
    name = f"name shown in the app: {app_link.assistant_name(cfg)}\n" + describe_outside(cfg) + "\n"
    s = apns.settings(cfg)
    if not s:
        return (name + "iPhone notifications: off (the app still works; it just isn't told when Jarvis has something to say)\n"
                + describe_fcm(cfg) + "\n" + describe_relay(cfg))
    probs = apns.problems(cfg)
    return (name + f"iPhone notifications: ON for {s['bundle_id']} (key {s['key_id']}, team {s['team_id']})"
            + ("".join("\n  problem: " + p for p in probs) if probs else "") + "\n" + describe_fcm(cfg)
            + "\n" + describe_relay(cfg))


def fcm_block(path):
    """The service account .json as the app.fcm block, or (None, why). Checked before anything is written."""
    p = os.path.expanduser(str(path or "").strip().strip("'\""))
    try:
        with open(p, encoding="utf-8") as f:
            sa = json.load(f)
    except OSError as e:
        return None, f"can't read {p}: {e.strerror or e}"
    except ValueError:
        return None, f"{p} is not JSON: download the key again (Firebase console > Project settings > Service accounts > Generate new private key)"
    if not isinstance(sa, dict) or sa.get("type") != "service_account":
        return None, "that is not a service account key (its \"type\" must be \"service_account\")"
    block = {"project_id": str(sa.get("project_id") or ""), "service_account": sa}
    probs = fcm.problems({"app": {"fcm": block}})
    if probs:
        return None, "; ".join(probs)
    return block, None


def fcm_main(cfg, args, opt):
    if not os.access(CONFIG, os.W_OK):
        print(f"can't write {CONFIG}: run this with sudo")
        return 2
    app = cfg.setdefault("app", {})
    before = json.dumps(app.get("fcm"), sort_keys=True)
    if "--fcm-off" in args:
        app.pop("fcm", None)
    else:
        if not opt("--fcm-file"):
            print("--fcm-file needs the path of the service account .json")
            return 2
        block, why = fcm_block(opt("--fcm-file"))
        if not block:
            print("not saved: " + why)
            return 2
        app["fcm"] = block
    if not app:
        cfg.pop("app", None)
    changed = json.dumps((cfg.get("app") or {}).get("fcm"), sort_keys=True) != before
    if changed:
        print(f"saved to {CONFIG} (app.fcm); backup: {os.path.basename(save(CONFIG, cfg, 'app'))}")
        if "--fcm-file" in args:
            print("the key is now inside config.json: you can delete the downloaded .json (keep a copy somewhere safe)")
    print(describe_fcm(cfg) + ("" if changed else "  (already set, nothing to change)"))
    if changed and "--from-installer" not in args:
        if os.path.exists(FAMILY_JSON):
            print("to take effect for everyone:  sudo ./deploy/install.sh   (it hands the setting to each person's Jarvis and restarts them)")
        else:
            print("to take effect:  sudo systemctl restart knowledge-galaxy")
    return 0


def set_name(cfg, typed):
    """Set (or with "default", clear) app.name. -> (changed?, error or None)."""
    import app_link
    app = cfg.setdefault("app", {})
    before = app.get("name")
    if str(typed or "").strip().lower() in ("default", app_link.NAME_DEFAULT.lower()):
        app.pop("name", None)
    else:
        name = app_link.clean_name(typed)
        if not name:
            if not app:
                cfg.pop("app", None)
            return False, "a name is 1 to 24 letters, digits, spaces and . ' - (starting with a letter or digit)"
        app["name"] = name
    if not app:
        cfg.pop("app", None)
    return (cfg.get("app") or {}).get("name") != before, None


def ask(prompt, parse, keep=None):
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
    now = apns.settings(cfg)
    if "--show" in args:
        print(describe(cfg))
        return 0
    if "--relay-key" in args:
        return relay_key_main(cfg, args)
    if "--relay" in args or "--relay-off" in args:
        return relay_main(cfg, args)
    if "--outside-token-expires" in args:
        return expires_main(cfg, opt("--outside-token-expires"), args)
    if "--fcm-file" in args or "--fcm-off" in args:
        return fcm_main(cfg, args, opt)
    if any(a in args for a in ("--outside-token", "--outside-token-off", "--token-id", "--token-secret")):
        return outside_main(cfg, args, opt)
    if "--name" in args:
        if not opt("--name"):
            print("--name needs the name (or: --name default)")
            return 2
        if not os.access(CONFIG, os.W_OK):
            print(f"can't write {CONFIG}: run this with sudo")
            return 2
        changed, err = set_name(cfg, opt("--name"))
        if err:
            print("not saved: " + err)
            return 2
        name_link.terminal(cfg)                            # the lines below say the new name
        if changed:
            print(f"saved to {CONFIG} (app.name); backup: {os.path.basename(save(CONFIG, cfg, 'app'))}")
        print(describe(cfg) + ("" if changed else "  (already set, nothing to change)"))
        if changed and "--from-installer" not in args:
            if os.path.exists(FAMILY_JSON):
                print("to take effect for everyone:  sudo ./deploy/install.sh   (it hands the setting to each person's Jarvis and restarts them)")
                print("a name chosen on the Settings page (Assistant) counts before this one")
            else:
                print("to take effect:  sudo systemctl restart knowledge-galaxy")
        return 0
    if "--off" in args:
        block = None
    elif any(opt(n) for n in ("--key-file", "--key-id", "--team-id", "--bundle-id")):
        pem = key_text(opt("--key-file")) if opt("--key-file") else (now or {}).get("key")
        kid = ident(opt("--key-id") or key_id_from(opt("--key-file")) or (now or {}).get("key_id"))
        team = ident(opt("--team-id") or (now or {}).get("team_id"))
        bid = bundle(opt("--bundle-id") or (now or {}).get("bundle_id"))
        missing = [n for n, v in (("--key-file (the AuthKey_<id>.p8 Apple gave you)", pem), ("--key-id (10 characters)", kid),
                                  ("--team-id (10 characters)", team), ("--bundle-id (like com.example.jarvis)", bid)) if not v]
        if missing:
            print("not saved: missing or not right: " + "; ".join(missing))
            return 2
        block = {"key": pem, "key_id": kid, "team_id": team, "bundle_id": bid}
    else:
        if not sys.stdin.isatty():
            print("this asks four questions and needs a terminal (or use --key-file PATH --key-id ID --team-id ID --bundle-id NAME)")
            return 2
        print("Notifications for the Jarvis app, through Apple's push service.")
        print("All four are in your Apple developer account (deploy/sections/APP.md). Enter leaves things as they are.")
        path = {}

        def take_key(typed):
            path["p"] = typed
            return key_text(typed)
        pem = ask("Path of the key file (AuthKey_XXXXXXXXXX.p8)", take_key, "the saved key" if now and now.get("key") else None)
        if pem == "the saved key":
            pem = now["key"]
        kid = ask("Key ID (10 characters)", ident, key_id_from(path.get("p")) or (now or {}).get("key_id")) if pem else None
        team = ask("Team ID (10 characters; Membership details)", ident, (now or {}).get("team_id")) if kid else None
        bid = ask("The app's bundle identifier (like com.example.jarvis)", bundle, (now or {}).get("bundle_id")) if team else None
        if not (pem and kid and team and bid):
            print("nothing changed")
            return 0
        block = {"key": pem, "key_id": kid, "team_id": team, "bundle_id": bid}
    if not os.access(CONFIG, os.W_OK):
        print(f"can't write {CONFIG}: run this with sudo")
        return 2
    changed = apply(cfg, block)
    if changed:
        print(f"saved to {CONFIG} (app.apns); backup: {os.path.basename(save(CONFIG, cfg, 'app'))}")
    print(describe(cfg) + ("" if changed else "  (already set, nothing to change)"))
    if changed and "--from-installer" not in args:
        if os.path.exists(FAMILY_JSON):
            print("to take effect for everyone:  sudo ./deploy/install.sh   (it hands the setting to each person's Jarvis and restarts them)")
        else:
            print("to take effect:  sudo systemctl restart knowledge-galaxy")
    return 0


if __name__ == "__main__":
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or hub_home.kept("config.json"))      # its lines use the household's name for its assistant
    sys.exit(main())
