#!/usr/bin/env python3
"""WHAT THIS MAC DOES (2.6.0): only for the hub inside Hearth for Mac (standalone.py). A hub on a server never loads this file.

The health page and the Tools panel were made for a server. Inside the app some of it is done by the app itself (it speaks, listens and shows the
notifications), and some can't be done at all (nobody types sudo in an app). The page would call the first "not set up" and offer the second.

    POST /app/parts {"voice": {"state", "detail"}, "ears": {...}, "push": {...}}      from the app, when something of it changes

The app says how it really is: a voice that failed is shown as failed. Nothing here is a switch that only looks good.
The other modules stay as they are: boot() puts these answers in the place of theirs. Standard library only.
"""
import re
import sys

import health_link

PARTS = {}                                    # as the app last said
STATES = ("ok", "warn", "fail", "off")
_ROOT = re.compile(r"\bsudo\b|\bapt(?:-get)?\b|install\.sh|\bnpm\b")


def _said(i, label, waiting):
    p = PARTS.get(i)
    return health_link._row(i, label, p["state"], p["detail"]) if p else health_link._row(i, label, "off", waiting)


def voice(cfg):
    return _said("voice", "Voice", "this Mac is getting it ready")


def ears(cfg):
    return _said("ears", "Listening", "this Mac is getting it ready")


def notifications(cfg):
    return _said("push", "Notifications", "this Mac shows them; it hasn't said yet whether it may")


def database(cfg):
    return health_link._row("database", "Your data", "ok", "in files on this Mac")


def backup(cfg):
    return health_link._row("backup", "Backup", "ok", "a copy is kept before every update. For a broken disk, use Time Machine or another backup of this Mac")


INSTEAD = {"voice": voice, "ears": ears, "notifications": notifications, "database": database, "backup": backup}
HIDDEN = "<style>#safety{{display:none!important}}</style>"                       # (doubled braces: the page is a format string)
WITHOUT = ("outside_key",)                    # nobody gets in from outside


def keep(item):
    """Something of the checklist that can be done here, or is done."""
    return item.get("state") == "ready" or not _ROOT.search(str(item.get("how") or ""))


def boot(cfg):
    health_link.CHECKS = tuple(INSTEAD.get(f.__name__, f) for f in health_link.CHECKS if f.__name__ not in WITHOUT)
    import frontdoor as front                 # the nightly backup is a server's: a button that could only fail
    if HIDDEN not in front.SETTINGS_HTML:
        front.SETTINGS_HTML = front.SETTINGS_HTML.replace("</head>", HIDDEN + "</head>", 1)
    try:
        import config_needs
    except ImportError:
        return
    if not getattr(config_needs, "in_the_app", False):
        config_needs.in_the_app, whole = True, config_needs.checklist
        config_needs.checklist = lambda *a, **k: [i for i in whole(*a, **k) if keep(i)]


def handle(handler, method, path, payload):
    if path.split("?")[0] != "/app/parts" or method != "POST":
        return False
    new = {}
    for i in ("voice", "ears", "push"):
        p = (payload or {}).get(i)
        if isinstance(p, dict) and p.get("state") in STATES:
            new[i] = {"state": p["state"], "detail": " ".join(str(p.get("detail") or "").split())[:200]}
    if new and new != {k: PARTS.get(k) for k in new}:
        PARTS.update(new)
        health_link.LAST["checks"] = []       # asked again the next time somebody looks
    handler._json({"ok": bool(new)}, 200 if new else 400)
    return True


def status(cfg):
    return {k: v["state"] for k, v in PARTS.items()}


if __name__ == "__main__":
    sys.exit("This is a part of Hearth for Mac.")
