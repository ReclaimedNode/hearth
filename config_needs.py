#!/usr/bin/env python3
"""THE SETUP CHECKLIST: every tool that needs something from sir before it works, in one place.

Used by preflight.py (the "Setup checklist" section) and setup_keys.py (the installer's key prompts), so the two can
never disagree. Each item says what kind of thing is missing:

  cloud key   a key for an outside service (it is that company's service; typed in, never sent in chat)
  local key   a key for one of your own machines
  sign-in     a one-time approval in a browser, started from Jarvis
  setting     a name, number or address (not secret)
  install     software or a model to put on one of your machines

status(item, cfg, live) -> "ready" | "missing" | "off" (optional and not chosen) | "n/a" (not for this machine)
"""
import json
import os
import re
import sys
import unicodedata

import hub_names

PLACE = ("PUT-", "PUT_", "YOUR-KEY")


def get(cfg, path, default=None):
    cur = cfg
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def put(cfg, path, value):
    cur = cfg
    parts = path.split(".")
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


def filled(v):
    return v not in (None, "", [], {}) and not any(str(v).startswith(p) or p in str(v) for p in PLACE)


def _provider(cfg):
    return str(get(cfg, "telephony.provider") or "retell").lower()


def phone_service(typed, known=()):
    """Whatever sir types for a phone -> Home Assistant's notify service name.
    Accepts a number from the listed phones, "Sam's iPhone" (the name in the app), "mobile_app_sams_iphone" or
    "notify.mobile_app_sams_iphone". Matched against the phones Home Assistant lists when it can."""
    t = str(typed or "").strip()
    if t.lower().startswith("notify."):
        t = t[len("notify."):]
    known = list(known or [])
    if t.isdigit() and 1 <= int(t) <= len(known):
        return known[int(t) - 1]
    flat = lambda x: re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower())  # noqa: E731
    for k in known:
        if flat(k) in (flat(t), flat("mobile_app_" + t)):
            return k
    if t.startswith("mobile_app_"):
        return t
    slug = re.sub(r"[^a-z0-9]+", "_", unicodedata.normalize("NFKD", t.replace("'", "").replace("\u2019", ""))
                  .encode("ascii", "ignore").decode().lower()).strip("_")
    return "mobile_app_" + slug if slug else ""


def _live(live, *path):
    cur = live or {}
    for p in path:
        cur = cur.get(p) if isinstance(cur, dict) else None
    return cur


# Each item: id, group, tool (what it switches on), kind, fields [(path, prompt, secret)], optional, applies(cfg),
# ready(cfg, live) (default: every field filled), how (one line: where to get it).
ITEMS = [
    {"id": "ha", "group": "House", "tool": "Home Assistant control (lights, locks, sensors) + HA's MCP tools", "kind": "local key",
     "fields": [("home_assistant.token", "Home Assistant long-lived token", True)],
     "how": "Home Assistant: your profile -> Security -> Long-lived access tokens -> Create token"},
    {"id": "notify", "group": "House", "tool": "iPhone notifications (reminders, 'send that to my phone')", "kind": "setting",
     "fields": [("home_assistant.notify.Sam", "Sam's phone (notify service, e.g. mobile_app_sams_iphone)", False),
                ("home_assistant.notify.Riley", "Riley's phone (notify service)", False)],
     "ready": lambda c, l: any(filled(v) for v in (get(c, "home_assistant.notify") or {}).values()),
     "how": "Home Assistant: Developer tools -> Actions, search notify.mobile_app (the key prompt lists them for you)"},

    {"id": "google", "group": "Google", "tool": "Gmail, Calendar, Sheets, Docs, Drive, the subscription sweep", "kind": "cloud key",
     "fields": [("google.client_id", "Google OAuth client ID", False), ("google.client_secret", "Google OAuth client secret", True)],
     "how": "console.cloud.google.com -> APIs & Services -> Credentials -> OAuth client ID (Web); see TOOLS-SETUP.md"},
    {"id": "google_signin", "group": "Google", "tool": "Gmail, Calendar, Sheets, Docs, Drive", "kind": "sign-in",
     "ready": lambda c, l: bool(_live(l, "google", "connected")) or os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "google-token.json")),
     "applies": lambda c: filled(get(c, "google.client_id")),
     "how": "say \"connect my Google account\" to Jarvis and approve"},
    {"id": "leads", "group": "Google", "tool": "the leads sheet", "kind": "setting", "optional": True,
     "fields": [("google.leads_sheet", "Link to the leads Google Sheet", False)],
     "how": "make a sheet with Date, Name, Company, Email, Phone, Status, Value, Notes and paste its link"},

    {"id": "telegram", "group": "Phone and messages", "tool": "Telegram: text Jarvis from anywhere, voice notes", "kind": "cloud key", "optional": True,
     "fields": [("telegram.bot_token", "Telegram bot token (from @BotFather)", True)],
     "how": "in Telegram, message @BotFather -> /newbot; then say \"pocket code\" to Jarvis and text it to the bot"},
    {"id": "app", "group": "Phone and messages", "tool": "the Jarvis app: notifications on your iPhone (Apple push)", "kind": "cloud key",
     "optional": True, "ready": lambda c, l: bool(__import__("apns").settings(c)) and not __import__("apns").problems(c),
     "how": "your Apple developer account: an APNs key (.p8); then sudo ./deploy/install.sh --app (deploy/sections/APP.md)"},
    {"id": "app-android", "group": "Phone and messages", "tool": "the Android app: notifications (Firebase Cloud Messaging)", "kind": "cloud key",
     "optional": True, "ready": lambda c, l: bool(__import__("fcm").settings(c)) and not __import__("fcm").problems(c),
     "how": "Firebase console > Project settings > Service accounts > Generate new private key; then sudo ./deploy/setup.sh app --fcm-file <the .json> (deploy/sections/APP.md)"},
    {"id": "app-relay", "group": "Phone and messages", "tool": "app notifications through the Hearth push relay (no keys of your own)", "kind": "cloud key",
     "optional": True, "ready": lambda c, l: bool(__import__("pushrelay").settings(c)),
     "how": "ask the relay's operator for this hub's token; then sudo ./deploy/setup.sh app --relay <address> <token> (deploy/sections/APP.md)"},
    {"id": "retell", "group": "Phone and messages", "tool": "phone calls through Retell (hosted)", "kind": "cloud key",
     "applies": lambda c: _provider(c) == "retell",
     "fields": [("telephony.api_key", "Retell API key", True), ("telephony.from", "Retell phone number (+1...)", False),
                ("telephony.callback", "Your cell (+1...)", False)],
     "optional": True, "how": "retellai.com: account, number, key; then python3 setup_phone.py builds the calling agents"},
    {"id": "asterisk", "group": "Phone and messages", "tool": "phone calls on your own line (Asterisk)", "kind": "cloud key",
     "applies": lambda c: _provider(c) == "asterisk",
     "fields": [("telephony.asterisk.carrier.server", "SIP carrier server", False), ("telephony.asterisk.carrier.username", "SIP username", False),
                ("telephony.asterisk.carrier.password", "SIP password", True), ("telephony.callback", "Your cell (+1...)", False),
                ("telephony.pin", "A 4-digit PIN for your line", True)],
     "how": "a SIP carrier account and number; then sudo deploy/phone/install-asterisk.sh (see deploy/sections/E.md)"},
    {"id": "asterisk_install", "group": "Phone and messages", "tool": "phone calls on your own line (Asterisk)", "kind": "install",
     "applies": lambda c: _provider(c) == "asterisk",
     "ready": lambda c, l: bool(_live(l, "phone_link", "ready")),
     "how": "sudo deploy/phone/install-asterisk.sh, no port forwarding needed (it registers out)"},

    {"id": "claude", "group": "Brains", "tool": "Claude as a brain (optional; everything works without it)", "kind": "cloud key", "optional": True,
     "fields": [("brains.claude.api_key", "Anthropic API key", True)],
     "applies": lambda c: "claude" in (c.get("brains") or {}),
     "how": "console.anthropic.com -> API keys"},
    {"id": "studio_key", "group": "Brains", "tool": "the Mac Studio brain, if you lock oMLX with a key", "kind": "local key", "optional": True,
     "fields": [("brains.studio.api_key", "Mac Studio oMLX key", True)],
     "applies": lambda c: "studio" in (c.get("brains") or {}),
     "ready": lambda c, l: str(get(c, "brains.studio.api_key") or "none") not in ("",) and "PUT-" not in str(get(c, "brains.studio.api_key") or ""),
     "how": "only if oMLX on the Mac asks for one"},
    {"id": "reflex", "group": "Brains", "tool": "the reflex (catches false 'done' claims, notes-don't-cover-it hints)", "kind": "install",
     "ready": lambda c, l: bool(_live(l, "reflex", "up")),
     "applies": lambda c: filled(get(c, "reflex.url")),
     "how": "on OFFICE-MAC: llama-server -hf Qwen/Qwen3-1.7B-GGUF:Q8_0 --alias qwen3-1.7b --host 0.0.0.0 --port 8002 --jinja -ngl 99 -np 4 -c 16384 (see deploy/MODELS.md)"},

    {"id": "database", "group": "Database", "tool": "the shared database (one memory for every copy of Jarvis; move him between machines)",
     "kind": "local key", "applies": lambda c: filled(get(c, "database.url")),
     "fields": [("database.url", "Database address (postgresql://hearth@192.168.1.206:5432/hearth)", False),
                ("database.password", "Database password (the one in the hearth-db stack's .env)", True),
                ("database.secret_key", "(made for you: encrypts sign-ins in the database)", True)],
     "how": "a PostgreSQL server in your home; sudo ./deploy/install.sh --keys (the encryption key is generated for you)"},
    {"id": "database_migrated", "group": "Database", "tool": "this copy's memory copied into the database", "kind": "install",
     "applies": lambda c: filled(get(c, "database.url")) and filled(get(c, "database.password")),
     "ready": lambda c, l: bool(_live(l, "database", "migrated_at")),
     "how": f"once, on the hub: cd /opt/knowledge-galaxy && sudo -u {hub_names.HUB_USER} python3 migrate_db.py, then sudo systemctl restart knowledge-galaxy"},
    {"id": "seerr", "group": "House", "tool": "media requests through Seerr (\"add the new season of ...\")", "kind": "local key", "optional": True,
     "fields": [("seerr.url", "Seerr's address on your network, e.g. http://192.168.1.20:5055", False), ("seerr.api_key", "Seerr API key", True)],
     "how": "Seerr: Settings -> General -> API Key. Children ask through their own Seerr user: \"seerr\": {\"users\": {\"Casey\": 7}} in config.json"},
    {"id": "zabbix", "group": "Network review", "tool": "\"review the network\": Zabbix's open problems", "kind": "local key", "optional": True,
     "fields": [("network_review.zabbix.url", "Zabbix's address, e.g. http://192.168.1.30", False), ("network_review.zabbix.token", "Zabbix API token (of a read-only user)", True)],
     "how": "Zabbix: a user with read permission only, then Users -> API tokens -> Create API token"},
    {"id": "unifi", "group": "Network review", "tool": "\"review the network\": UniFi devices offline or waiting for an update", "kind": "local key", "optional": True,
     "fields": [("network_review.unifi.url", "the UniFi console's address, e.g. https://192.168.1.1", False), ("network_review.unifi.api_key", "UniFi API key (of a view-only admin)", True)],
     "how": "UniFi Network: sign in as a view-only admin, Settings -> Control Plane -> Integrations -> Create API Key. "
            "A console with its own certificate also needs \"own_certificate\": true beside the address in config.json"},
    {"id": "graylog", "group": "Network review", "tool": "\"review the network\": error-level log lines in Graylog", "kind": "local key", "optional": True,
     "fields": [("network_review.graylog.url", "Graylog's address, e.g. http://192.168.1.31:9000", False), ("network_review.graylog.token", "Graylog API token (of a Reader)", True)],
     "how": "Graylog: a user with the Reader role, then System -> Users -> that user -> Edit tokens -> Create token"},
    {"id": "gpuwatch", "group": "Network review", "tool": "\"which brains are up\": what each model machine is doing (gpuwatch)", "kind": "local key", "optional": True,
     "fields": [("gpuwatch.url", "gpuwatch's address, e.g. http://192.168.1.40:9180", False), ("gpuwatch.token", "gpuwatch read token", True)],
     "how": "gpuwatch: its API token (the one its Homepage widget uses)"},
    {"id": "opencode", "group": "Building", "tool": "the Builder and missions' coding workers", "kind": "install", "optional": True,
     "ready": lambda c, l: bool(_live(l, "missions", "opencode")),
     "how": "sudo ./deploy/install.sh --with-builders (or: npm install -g opencode-ai)"},
    {"id": "rea", "group": "Building", "tool": "website teardowns (\"reverse engineer igloo.inc\")", "kind": "install", "optional": True,
     "ready": lambda c, l: bool(_live(l, "teardown", "ready")),
     "how": "sudo ./deploy/install.sh --with-builders (runs setup_rea.py); needs Node 22+ and Chrome"},
    {"id": "mcp", "group": "Building", "tool": "online apps over MCP (Notion, Canva, Linear, GitHub...)", "kind": "sign-in", "optional": True,
     "ready": lambda c, l: bool(_live(l, "mcp", "switched_on")),
     "how": "say \"connect Notion\" (or another app) and approve; GitHub/Stripe/Hugging Face take a token in mcp.servers.<name>.token"},

    {"id": "workshop", "group": "Making", "tool": "the Workshop: live 3D builds (\"build me a mechanical watch movement\"), on your own brain", "kind": "install",
     "optional": True, "ready": lambda c, l: bool(_live(l, "workshop", "ready")),
     "how": "sudo ./deploy/install.sh --vendor (bundles the 3D stage; no key needed)"},
    {"id": "workshop_photos", "group": "Making", "tool": "the Workshop's studio photos and floor-plan miniatures (cloud, a few cents a picture)", "kind": "cloud key",
     "optional": True, "fields": [("openai.api_key", "OpenAI API key (the image engine; the photo step only)", True)],
     "ready": lambda c, l: bool(_live(l, "workshop", "photos")),
     "how": "platform.openai.com -> API keys; also needs network.models_lan_only: false (it is a cloud model)"},
    {"id": "team", "group": "Making", "tool": "the Team's web research (\"put the team on ...\")", "kind": "setting", "optional": True,
     "ready": lambda c, l: bool(_live(l, "team", "web_search")),
     "how": "your SearXNG address in config.json web.searxng_url (without it the team reports that nothing could be verified)"},
    {"id": "studio", "group": "Making", "tool": "the Studio: videos from one sentence (\"make me a 20 second ad\")", "kind": "install", "optional": True,
     "ready": lambda c, l: bool(_live(l, "video", "ready")),
     "how": "sudo ./deploy/install.sh --with-studio (HyperFrames + GSAP, pinned; ffmpeg); needs Node 22+ and Chrome (--with-builders, --with-chromium)"},

    {"id": "hands_model", "group": "Screen takeover", "tool": "screen takeover: the UI-TARS screen model", "kind": "install", "optional": True,
     "ready": lambda c, l: bool(_live(l, "computers", "model_ok")),
     "how": "in oMLX on the Mac Studio (192.168.1.220:8000): hf download mlx-community/UI-TARS-1.5-7B-8bit --local-dir "
            "~/.omlx/models/UI-TARS-1.5-7B-8bit, then pin it in oMLX (if oMLX asks for a key: hands.api_key)"},
    {"id": "computers", "group": "Screen takeover", "tool": "screen takeover: a computer to drive (\"take the wheel\")", "kind": "sign-in",
     "optional": True, "ready": lambda c, l: bool(_live(l, "computers", "paired")),
     "how": "on the Mac or Windows PC: open Jarvis -> Tools -> Computers -> Download Jarvis Hands, run it, then Pair when the codes match"},
    {"id": "voicestudio", "group": "Mac Studio only", "tool": "cloned voice (VoiceStudio)", "kind": "install", "optional": True,
     "ready": lambda c, l: bool(_live(l, "voicestudio", "answering")),
     "applies": lambda c: sys.platform == "darwin" or filled(get(c, "voicestudio.url")),
     "how": "python3 setup_voice.py --install on the Mac (Apple Silicon only)"},
]


def status(item, cfg, live=None):
    applies = item.get("applies")
    if applies and not applies(cfg):
        return "n/a"
    ready = item.get("ready") or (lambda c, l: not missing_fields(c, item))
    try:
        ok = ready(cfg, live)
    except Exception:  # noqa: BLE001
        ok = False
    if ok:
        return "ready"
    return "off" if item.get("optional") else "missing"


def checklist(cfg, live=None):
    return [dict(it, state=status(it, cfg, live)) for it in ITEMS]


def missing_fields(cfg, item):
    out = [(p, prompt, secret) for p, prompt, secret in item.get("fields", []) if not filled(get(cfg, p))]
    if (((cfg.get("telephony") or {}).get("asterisk") or {}).get("family_routed")):
        # the family line: personal codes live in the front door (Settings page) and the line is the hub's, so neither
        # the old single PIN nor the carrier login belongs in this person's config
        others = (cfg.get("owner") or {}).get("id") not in (None, "", _first(cfg))
        out = [f for f in out if f[0] != "telephony.pin" and not (others and (f[0].startswith("telephony.asterisk.carrier.")
                                                                             or f[0] == "telephony.callback"))]
    return out


def _first(cfg):
    """The person who runs the line (the first in the family): their config holds the carrier login."""
    a = ((cfg.get("telephony") or {}).get("asterisk") or {})
    return (cfg.get("owner") or {}).get("id") if a.get("app") == "jarvis" else None


if __name__ == "__main__":                       # python3 config_needs.py   -> the checklist from config alone
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")))
    live = None
    try:                                          # ask the running Jarvis what is actually up (installs, models, pairing)
        import urllib.request
        import languard
        port = os.environ.get("KG_PORT") or str((cfg.get("server") or {}).get("port") or 4700)
        with languard.open_self(urllib.request.Request(f"http://127.0.0.1:{port}/api/integrations"), 10, "tool: setup checklist") as r:
            live = json.load(r)
    except Exception:  # noqa: BLE001
        print("(Jarvis isn't answering on this machine: installs and models below are judged from config.json alone)")
    for it in checklist(cfg, live):
        if it["state"] != "n/a":
            print(f"{it['state']:8} {it['kind']:10} {it['tool']}")
