#!/usr/bin/env python3
"""A PUBLIC DEMO HUB (2.4.0): one made-up person, open to the internet, for somebody who wants to try the phone app. Written for this project.

Every other hub trusts the home network and lets the rest of the world in only through Cloudflare Access. A demo has neither: it stands behind a plain web
proxy, where everybody looks alike. So with this setting (sudo ./deploy/setup.sh family --demo on, see deploy/sections/DEMO.md):

  * nobody counts as "at home". Everything needs the demo's own name in the address, https, and a visitor the proxy names (frontdoor.py)
  * only the phone app's own addresses are passed on (OPEN below): no page, no settings, no setup codes, no uploads for the Workshop
  * each visitor, and all of them together, may only ask so much (LIMITS)
  * the assistant has reminders, timers, lists and its memory, and no other tool (TOOLS): nothing that sends, spends, controls or reads the web
  * a hub that is connected to anything real does not start as a demo (problems)
  * every night it is emptied, down to the sample notes

Standard library only: the front door uses this file too.
"""
import re
import threading
import time

TOOLS = {"remind_me", "set_timer", "timers_left", "list_reminders", "cancel_reminders", "todo_show", "todo_add", "todo_done", "todo_new", "todo_drop",
         "memory_save", "memory_show", "memory_forget"}
DENY = {"deny_risks": ["send", "spend", "secure"], "deny_tools": ["switch_brain", "set_names", "reflex_toggle", "set_face"],
        "deny_groups": ["hands", "mcp", "missions", "teardown", "transfer", "voice", "web", "workshop", "home", "calls", "texts", "google", "family", "update", "brains", "faces"]}

# what a phone may ask a demo for, by method: anything else is not there
OPEN = {"GET": re.compile(r"/api/v1/(?:hello|messages|lists|timers|devices|look(?:/[\w.-]{1,80})?)"),
        "POST": re.compile(r"/api/v1/(?:messages|lists|look|timers/cancel|devices|devices/remove|speech|push/test)")}
BODY, PHOTO = 64 * 1024, 12 * 1024 * 1024
# (what, for each visitor or for all together, how many, in how many seconds)
LIMITS = (("any", "each", 300, 300), ("ask", "each", 30, 600), ("ask", "all", 600, 86400), ("speech", "each", 60, 600), ("speech", "all", 2000, 86400), ("login", "each", 20, 600))
SEEN, LOCK = {}, threading.Lock()
MOST_SEEN = 20_000                                    # visitors remembered at once: more than that and the oldest are forgotten

_NOT_REAL = ("", "none", "off")
_SECRET = re.compile(r"(?:token|key|password|passwd|secret|secret_key|client_id|pin|sid)$", re.I)
_FINE = re.compile(r"^(?:brains\.[^.]+\.api_key|server\.door_secret|app\.push_relay\..*|profiles\.[^.]+\.(?:voice|hearing)\.api_key|family\.database\..*)$")


def on(cfg):
    return (cfg or {}).get("demo") is True


def real(v):
    s = str(v if v is not None else "").strip()
    return s.lower() not in _NOT_REAL and not s.upper().startswith(("PUT-", "PUT_")) and not s.startswith("same-as:")


def problems(cfg):
    """Why this hub can't be a demo: every key or connection in it that belongs to somebody's real life. [] when there is none. A key nobody thought of here
    counts as one, by its name."""
    out = []

    def look(d, path):
        for k, v in d.items() if isinstance(d, dict) else enumerate(d) if isinstance(d, list) else ():
            p = f"{path}.{k}" if path else str(k)
            if isinstance(v, (dict, list)):
                look(v, p)
            elif _SECRET.search(str(k)) and not isinstance(v, bool) and real(v) and not _FINE.match(p):
                out.append(p)
    look(cfg, "")
    srv = cfg.get("server") or {}
    if srv.get("cloudflare_access"):
        out.append("server.cloudflare_access (a demo has no Cloudflare Access in front of it)")
    if (cfg.get("mcp") or {}).get("servers"):
        out.append("mcp.servers")
    if str((cfg.get("telephony") or {}).get("provider") or "none").lower() == "asterisk":
        out.append("telephony.provider")
    name = str(srv.get("public_name") or "")
    if not re.fullmatch(r"(?=.{4,253}$)[a-z0-9-]+(?:\.[a-z0-9-]+)+", name) or name.endswith("example.com"):
        out.append("server.public_name is missing: the address people will type, like demo.example.org")
    return out


def allowed(method, path):
    pat = OPEN.get("GET" if method == "HEAD" else method)
    return bool(pat and pat.fullmatch(path))


def room(what, who):
    """Count one, and say whether there was room for it. What was refused is not counted."""
    now = time.time()
    with LOCK:
        mine = [(k, each, most, secs) for k, each, most, secs in LIMITS if k == what]
        lists = []
        for k, each, most, secs in mine:
            key = (k, each, who if each == "each" else "")
            times = SEEN[key] = [t for t in SEEN.get(key, ()) if now - t < secs]
            if len(times) >= most:
                return False
            lists.append(times)
        for times in lists:
            times.append(now)
        if len(SEEN) > MOST_SEEN:
            for key in sorted((k for k in SEEN if k[1] == "each"), key=lambda k: SEEN[k][-1] if SEEN[k] else 0)[:MOST_SEEN // 4]:
                del SEEN[key]
        return True


# what the brain is told on top of its everyday instructions, which speak of a whole house (2.4.1: it offered visitors lights, mail and a calendar)
NOTE = ("THIS IS A PUBLIC DEMO, and this replaces what your rules and your tags say about what you can do. You are talking to a visitor who is trying the phone "
        "app, with no home behind it. Here you can do exactly this: talk and answer questions, set reminders and timers, keep a to-do and a shopping list, remember "
        "something for a while, and look things up in a few sample notes about a made-up coffee company. Asked what you can do, name only these. You have NO "
        "house, lights, locks, cameras, mail, calendar, documents, messages, calls, music or web here, and you can't switch brains or machines. Asked for one of "
        "those, say in one friendly sentence that a hub at home can do it once it is connected and that this demo has none, then offer something from the "
        "list above. Never call an empty calendar or mailbox a free day or no mail: there is none to look in. You run on a demo server with a cloud model: don't say "
        "that you live on the visitor's own machines. Everybody who tries the demo shares this conversation and it is emptied every night: say so if somebody "
        "is about to tell you something private.")

WELCOME = ("Welcome to the Hearth demo. Ask me anything, set a timer, or start a shopping list. There is no real home behind me, so I can't switch "
           "lights or send anything. Please don't tell me anything private: everybody who tries the demo shares this conversation, and it is cleared every night.")
