#!/usr/bin/env python3
"""THE HUB'S SETTINGS, as the Settings page shows and saves them (2.1.0). Standard library only.

One list for both kinds of hub: which settings there are, what is filled in, a real try of what was typed, and the one way it gets into
config.json (setup_keys.save: a dated backup first, then an atomic swap).

  * a hub without a family: settings_link.py calls this inside the running hub, behind the settings passcode;
  * a family: a master asks on the Settings page, and root's helper runs this file (family_change.py -> family_setup.py --setting), with what
    was typed on standard input, never on a command line:

        JARVIS_CONFIG=/opt/knowledge-galaxy/config.json python3 hub_settings.py --apply   < {"item", "values", "anyway", "clear", "people"}

What the page can never do here: read a key back (view() says only that one is set), name a place in config.json itself (it names an item and
a field from the list below), or have a stored key sent to a new address (change the address and the key has to be typed again).
"""
import base64
import copy
import ipaddress
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import languard  # noqa: E402

LONGEST = 2000
MOST = 6000                                   # bytes of one request, all fields together
TEMPLATE = ("//192.0.2.", "192.0.2.", "PUT-", "PUT_", "YOUR-KEY", "example.com")


class No(Exception):
    """What was typed can't be used; the message is shown to the person."""


def F(key, path, label, hint="", secret=False, kind="text", optional=False, options=()):
    return {"options": options, "key": key, "path": path, "label": label, "hint": hint, "secret": secret, "kind": kind, "optional": optional}


def _where(cfg, path, default=None):
    for p in path:
        if not isinstance(cfg, dict) or p not in cfg:
            return default
        cfg = cfg[p]
    return cfg


def _put(cfg, path, v):
    for p in path[:-1]:
        nxt = cfg.get(p)
        if not isinstance(nxt, dict):
            nxt = cfg[p] = {}
        cfg = nxt
    cfg[path[-1]] = v


def real(v):
    """Something a person set: not empty, and not the template's example."""
    return v not in (None, "", [], {}, "Springfield, IL") and not any(t in str(v) for t in TEMPLATE)


# ---------------------------------------------------------------------------------------------- trying what was typed
def _why(e, what):
    if isinstance(e, No):
        return str(e)
    if isinstance(e, languard.NotLocal):
        return f"{what} has to be on your home network ({str(e)[:120]})"
    if isinstance(e, urllib.error.HTTPError):
        return f"{what} refused the key" if e.code in (401, 403) else f"{what} answered HTTP {e.code}: check the address and the port"
    if isinstance(e, ValueError):
        return f"something answers at that address, but it is not {what}"
    why = str(getattr(e, "reason", None) or e)
    if "CERTIFICATE_VERIFY_FAILED" in why:
        return f"{what} has its own https certificate" + (": tick the box for that" if what == "UniFi" else ", which can't be checked. Use its http address")
    return f"{what} is not answering ({why[:120]})"


def _get(url, headers, body=None, own=False, timeout=12):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers=dict({"Accept": "application/json", "Content-Type": "application/json"}, **headers))
    with languard.open_lan(req, timeout, reason="settings: try what was typed", own_certificate=own) as r:
        return json.loads(r.read(3_000_000) or b"null")


def _cloud(url, headers=None):
    with languard.open_cloud(urllib.request.Request(url, headers=dict({"Accept": "application/json"}, **(headers or {}))), 20,
                             reason="cloud: settings, try what was typed") as r:
        return json.loads(r.read(3_000_000) or b"null")


def try_ha(c):
    h = c.get("home_assistant") or {}
    d = _get(h["url"].rstrip("/") + "/api/", {"Authorization": "Bearer " + h["token"]})
    if not isinstance(d, dict) or "message" not in d:
        raise ValueError
    return "Home Assistant accepted the token"


def try_search(c):
    import weblook
    w, said = c.get("web") or {}, []
    if real(w.get("searxng_url")):
        try:
            d = _get(w["searxng_url"].rstrip("/") + "/search?q=test&format=json", {})
        except Exception as e:  # noqa: BLE001 - said with its own name
            raise No(_why(e, "SearXNG")) from None
        if not isinstance((d or {}).get("results"), list):
            raise No("something answers at that address, but it is not SearXNG")
        said.append("SearXNG answered a search")
    try:
        said += weblook.try_it(c)
    except urllib.error.HTTPError as e:
        raise No("Firecrawl refused the key" if e.code in (401, 403) else f"it answered HTTP {e.code}") from None
    home = str(w.get("home_location") or "").strip()
    if home == weblook.EXAMPLE_HOME and not said:
        raise No("“Springfield, IL” is the example of older versions, so it doesn't count. If you do live there, write “Springfield, Illinois”")
    if home and home != weblook.EXAMPLE_HOME:
        at = weblook.where_is(home)
        if not at:
            raise No(f"no place called “{home}” was found")
        said.append(f"home is {at[0]}")
    if not said:
        raise No("fill in one of them")
    return "; ".join(said)


def _searches(cfg):
    import weblook
    w = cfg.get("web") or {}
    return real(w.get("searxng_url")) or weblook.ready(cfg)


def try_seerr(c):
    d = _get(c["seerr"]["url"].rstrip("/") + "/api/v1/auth/me", {"X-Api-Key": c["seerr"]["api_key"]})
    if not isinstance(d, dict) or "id" not in d:
        raise ValueError
    return "Seerr accepted the key"


def try_zabbix(c):
    z = c["network_review"]["zabbix"]
    d = _get(z["url"].rstrip("/") + "/api_jsonrpc.php", {"Authorization": "Bearer " + z["token"], "Content-Type": "application/json-rpc"},
             {"jsonrpc": "2.0", "id": 1, "method": "trigger.get", "params": {"output": ["triggerid"], "limit": 1}})
    if not isinstance(d, dict) or not ("result" in d or "error" in d):
        raise ValueError
    if "result" not in d:
        e = d["error"] if isinstance(d["error"], dict) else {}
        raise No("Zabbix refused: " + str(e.get("data") or e.get("message") or "no reason given")[:150])
    return "Zabbix accepted the token"


def try_unifi(c):
    u = c["network_review"]["unifi"]
    d = _get(u["url"].rstrip("/") + "/proxy/network/integration/v1/sites?limit=5", {"X-API-KEY": u["api_key"]}, own=bool(u.get("own_certificate")))
    if not isinstance((d or {}).get("data"), list) or not d["data"]:
        raise ValueError
    return "UniFi accepted the key"


def try_graylog(c):
    g = c["network_review"]["graylog"]
    d = _get(g["url"].rstrip("/") + "/api/system", {"Authorization": "Basic " + base64.b64encode((g["token"] + ":token").encode()).decode(), "X-Requested-By": "hearth"})
    if not isinstance(d, dict) or "version" not in d:
        raise ValueError
    return "Graylog accepted the token"


def try_gpuwatch(c):
    g = c["gpuwatch"]
    if not isinstance(_get(g["url"].rstrip("/") + "/api/summary", {"Authorization": "Bearer " + g["token"]}), (dict, list)):
        raise ValueError
    return "gpuwatch accepted the token"


def try_telegram(c):
    t = c["telegram"]["bot_token"]
    if not re.fullmatch(r"\d{5,20}:[A-Za-z0-9_-]{20,80}", t):
        raise No("that is not a bot token: it looks like 123456789:AbC...")
    d = _cloud(f"https://api.telegram.org/bot{t}/getMe")
    return f"Telegram knows it: @{str(((d or {}).get('result') or {}).get('username') or '?')[:60]}"


def _try_maker(which):
    def go(c):
        import film_makers
        try:
            return film_makers.look(which, c["film"][which])
        except film_makers.Trouble as e:
            raise No(str(e).replace(", sir", "")) from None
    return go


def try_openai(c):
    _cloud("https://api.openai.com/v1/models", {"Authorization": "Bearer " + c["openai"]["api_key"]})
    return "OpenAI accepted the key"


def try_google(c):
    g = c["google"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,120}\.apps\.googleusercontent\.com", g["client_id"]):
        raise No("that is not a client ID: it ends in .apps.googleusercontent.com")
    return 'saved. Each person now says "connect my Google account"'


def try_outside(c):
    a = c["server"]["cloudflare_access"]
    d = _cloud(f"https://{a['team_domain']}/cdn-cgi/access/certs")
    if not (d or {}).get("keys"):
        raise No("Cloudflare does not know that team name")
    return "Cloudflare knows the team"


# ---------------------------------------------------------------------------------------------- the list
def _makers(*kinds):
    import film_makers
    return tuple((k, film_makers.KINDS[k]) for k in kinds)


def ITEMS(people=(), single=False):
    nr = lambda n, k: ("network_review", n, k)      # noqa: E731
    out = [
        {"id": "ha", "group": "The house", "label": "Home Assistant", "does": "lights, locks, sensors, scenes", "test": try_ha, "names": "Home Assistant",
         "how": "In Home Assistant: your profile, Security, Long-lived access tokens, Create token.",
         "fields": [F("url", ("home_assistant", "url"), "Address", "http://192.168.1.20:8123", kind="lan"), F("token", ("home_assistant", "token"), "Token", secret=True)]},
        {"id": "seerr", "group": "The house", "label": "Seerr", "does": 'film and series requests: "add the new season of ..."', "test": try_seerr, "names": "Seerr",
         "how": "In Seerr: Settings, General, API Key.",
         "fields": [F("url", ("seerr", "url"), "Address", "http://192.168.1.20:5055", kind="lan"), F("key", ("seerr", "api_key"), "API key", secret=True)]},
        {"id": "search", "group": "The web", "label": "Web search", "does": "answers from the internet, and the weather at home", "test": try_search, "names": "The web search",
         "how": "One of the three is enough. The most private is a SearXNG of your own (at the server: sudo ./deploy/install.sh --with-search; it needs json under search.formats in its settings.yml). "
                "Without a server: a free Firecrawl key, for adults only (their terms, and it has no strict filter: children get Wikipedia). What is searched for then goes to Firecrawl. The weather needs none of them.",
         "steps": ["For Firecrawl: open the link below and make a free account, or sign in.", "On their API Keys page, copy the key. It starts with fc-.", "Paste it into the key box here, then Try and save. It is tried with one search."],
         "link": ["Open firecrawl.dev for a free key", "https://www.firecrawl.dev/app/api-keys"], "is_set": _searches,
         "fields": [F("home", ("web", "home_location"), "Home, for the weather", "Springfield, Illinois", optional=True),
                    F("key", ("web", "firecrawl_key"), "Firecrawl key", "fc-...", secret=True, optional=True),        # before the address: a new address of the SearXNG has nothing to do with it
                    F("url", ("web", "searxng_url"), "Address of your own SearXNG", "http://192.168.1.20:8888", kind="lan", optional=True),
                    F("wiki", ("web", "wikipedia"), "Without either: look things up in Wikipedia (no news, no prices)", kind="tick", optional=True)], "switch": ("web", "enabled")},
        {"id": "google", "group": "The web", "label": "Google", "does": "Gmail, Calendar, Drive, Docs, Sheets", "test": try_google, "names": "Google",
         "how": "console.cloud.google.com: APIs & Services, Credentials, OAuth client ID (Web). Step by step in deploy/TOOLS-SETUP.md.",
         "fields": [F("client_id", ("google", "client_id"), "Client ID", "....apps.googleusercontent.com"), F("client_secret", ("google", "client_secret"), "Client secret", secret=True)]},
        {"id": "leads", "group": "The web", "label": "Leads sheet", "does": "the Google Sheet that new leads are written to", "test": None, "names": "Google Sheets",
         "how": "A sheet with Date, Name, Company, Email, Phone, Status, Value and Notes in its first row.",
         "fields": [F("link", ("google", "leads_sheet"), "Link", "https://docs.google.com/spreadsheets/...", kind="sheet")]},
        {"id": "telegram", "group": "Messages", "label": "Telegram", "does": "text the assistant from anywhere", "test": try_telegram, "names": "Telegram",
         "how": 'In Telegram, message @BotFather, /newbot. Then say "pocket code" here and text it to the bot.',
         "fields": [F("token", ("telegram", "bot_token"), "Bot token", secret=True)]},
        {"id": "photos", "group": "Making", "label": "Workshop photos", "does": "studio photos of what the Workshop built (OpenAI, a few cents each)", "test": try_openai, "names": "OpenAI",
         "how": "platform.openai.com, API keys. Pictures are made in the cloud, so this also allows cloud models.",
         "fields": [F("key", ("openai", "api_key"), "API key", secret=True)], "cloud": True},
        {"id": "image", "group": "Making", "label": "Pictures", "does": "the still that a film begins with (the Camera)", "test": _try_maker("picture"), "names": "The picture program",
         "how": "InvokeAI, ComfyUI, or a program that speaks like OpenAI. The address of the machine itself, or a name without a sign-in in front of it. Without a model it takes the first that fits.",
         "fields": [F("url", ("film", "picture", "url"), "Address", "http://192.168.1.50:9090", kind="lan"), F("kind", ("film", "picture", "kind"), "Kind of program", kind="choice", optional=True, options=_makers("auto", "invoke", "comfyui", "openai")),
                    F("model", ("film", "picture", "model"), "Model", "as it is called there; empty: the first that fits", optional=True), F("key", ("film", "picture", "api_key"), "API key, if it wants one", secret=True, optional=True)]},
        {"id": "video", "group": "Making", "label": "Video", "does": 'short films from a still: "show me a cinematic volcano" (the Camera)', "test": _try_maker("video"), "names": "The video program",
         "how": "ComfyUI with MiniMax-H3 (image to video), or with a recipe of your own: deploy/sections/MAKERS.md, The Camera. The address of the machine itself, or a name without a sign-in in front of it.",
         "fields": [F("url", ("film", "video", "url"), "Address", "http://192.168.1.50:8188", kind="lan"), F("kind", ("film", "video", "kind"), "Kind of program", kind="choice", optional=True, options=_makers("auto", "comfyui")),
                    F("model", ("film", "video", "model"), "Model", "as it is called there; empty: the first that fits", optional=True), F("recipe", ("film", "video", "recipe"), "Recipe of your own", "/path/on/the/hub/workflow.json; empty: MiniMax-H3", optional=True)]},
        {"id": "zabbix", "group": "Your network", "label": "Zabbix", "does": 'open problems, for "review the network"', "test": try_zabbix, "names": "Zabbix",
         "how": "A user with read permission only, then Users, API tokens, Create API token.",
         "fields": [F("url", nr("zabbix", "url"), "Address", "http://192.168.1.30", kind="lan"), F("token", nr("zabbix", "token"), "API token", secret=True)]},
        {"id": "unifi", "group": "Your network", "label": "UniFi", "does": "devices that are offline or waiting for an update", "test": try_unifi, "names": "UniFi",
         "how": "Signed in as a view-only admin: Settings, Control Plane, Integrations, Create API Key.",
         "fields": [F("url", nr("unifi", "url"), "Address of the console", "https://192.168.1.1", kind="lan"), F("key", nr("unifi", "api_key"), "API key", secret=True),
                    F("own", nr("unifi", "own_certificate"), "It has its own https certificate (most consoles do)", kind="tick", optional=True)]},
        {"id": "graylog", "group": "Your network", "label": "Graylog", "does": "error lines in your logs", "test": try_graylog, "names": "Graylog",
         "how": "A user with the Reader role, then System, Users, that user, Edit tokens.",
         "fields": [F("url", nr("graylog", "url"), "Address", "http://192.168.1.31:9000", kind="lan"), F("token", nr("graylog", "token"), "API token", secret=True)]},
        {"id": "gpuwatch", "group": "Your network", "label": "gpuwatch", "does": '"which brains are up", with load and memory', "test": try_gpuwatch, "names": "gpuwatch",
         "how": "gpuwatch's API token (the one its Homepage widget uses).",
         "fields": [F("url", ("gpuwatch", "url"), "Address", "http://192.168.1.40:9180", kind="lan"), F("token", ("gpuwatch", "token"), "Read token", secret=True)]},
        {"id": "outside", "group": "Away from home", "label": "Use it away from home", "does": "through Cloudflare Access: people sign in there first", "test": try_outside, "names": "Cloudflare",
         "how": "Both are in the Cloudflare dashboard; deploy/sections/OUTSIDE.md goes through it.",
         "fields": [F("team", ("server", "cloudflare_access", "team_domain"), "Team name", "yourteam", kind="team"),
                    F("aud", ("server", "cloudflare_access", "aud"), "The application's AUD tag", "a long row of 0-9 and a-f", kind="aud"),
                    F("name", ("server", "public_name"), "The name people type", "hearth.yourdomain.com", kind="host")]
                   + ([F("proxy", ("server", "trusted_proxies"), "Your web proxy's address", "192.168.1.5, or 127.0.0.1 for one on this machine", kind="proxy", optional=True)] if single else [])},
    ]
    if people:                                        # reminders through Home Assistant's own app, one phone each
        out.insert(1, {"id": "notify", "group": "The house", "label": "Phones, through Home Assistant", "does": "reminders on phones that have the Home Assistant app", "test": None,
                       "names": "Home Assistant", "how": "Only without the Hearth app. The phone's name as the Home Assistant app shows it, for example Sam's iPhone.", "any": True,
                       "fields": [F("p%d" % i, ("home_assistant", "notify", n), n + "'s phone", "Sam's iPhone", kind="phone", optional=True) for i, n in enumerate(people)]})
    return out


def item(iid, people=(), single=False):
    return next((i for i in ITEMS(people, single) if i["id"] == iid), None)


def is_set(cfg, it):
    if it.get("switch") and _where(cfg, it["switch"]) is False:
        return False
    if it.get("is_set"):
        return bool(it["is_set"](cfg))
    must = [f for f in it["fields"] if not f["optional"]]
    vals = [real(_where(cfg, f["path"])) for f in (must or it["fields"])]
    return any(vals) if it.get("any") else all(vals)


def view(cfg, people=(), single=False):
    """For the page. A key is only ever "set" or not; everything else is shown as it is."""
    out = []
    for it in ITEMS(people, single):
        fs = []
        for f in it["fields"]:
            v = _where(cfg, f["path"])
            row = {"key": f["key"], "label": f["label"], "hint": f["hint"], "secret": f["secret"], "kind": f["kind"] if f["kind"] in ("tick", "choice") else "text"}
            if f["options"]:
                row["options"] = [list(o) for o in f["options"]]
            if f["secret"]:
                row["set"] = real(v)
            elif f["kind"] == "proxy":
                row["value"] = ", ".join(str(x) for x in v if real(x)) if isinstance(v, list) else ""
            else:
                row["value"] = bool(v) if f["kind"] == "tick" else "" if isinstance(v, dict) else str(v) if real(v) else ""
            fs.append(row)
        out.append({"id": it["id"], "group": it["group"], "label": it["label"], "does": it["does"], "how": it["how"], "on": is_set(cfg, it),
                    "tries": bool(it["test"]), "fields": fs, "steps": it.get("steps") or [], "link": it.get("link")})
    return out


# ---------------------------------------------------------------------------------------------- what may be typed
def _clean(f, v):
    if f["kind"] == "tick":
        return v is True
    s = str(v if v is not None else "").strip()
    if f["kind"] == "proxy":
        try:
            got = [str(ipaddress.ip_address(x)) for x in re.split(r"[\s,]+", s) if x]
        except ValueError:
            raise No(f"{f['label']}: an address looks like 192.168.1.5") from None
        return got
    if len(s) > LONGEST or re.search(r"[\x00-\x1f\x7f]", s):
        raise No(f"{f['label']}: that is not one line of text")
    if not s:
        return ""
    k = f["kind"]
    if k == "choice" and s not in [o[0] for o in f["options"]]:
        raise No(f"{f['label']}: choose one of the list")
    if k == "lan":
        u = urllib.parse.urlsplit(s if "://" in s else "http://" + s)
        try:
            ok = u.scheme in ("http", "https") and u.hostname and not u.username and not u.query and not u.fragment and (u.port or 1)
        except ValueError:
            ok = False
        if not ok or re.search(r"\s", s):
            raise No(f"{f['label']}: an address looks like {f['hint']}")
        return f"{u.scheme}://{u.netloc}{u.path.rstrip('/')}"
    if k == "sheet" and not re.match(r"https://docs\.google\.com/spreadsheets/\S+$", s):
        raise No("the link of a Google Sheet starts with https://docs.google.com/spreadsheets/")
    if k in ("team", "aud"):
        import setup_outside
        got = (setup_outside.team_domain if k == "team" else setup_outside.aud_tag)(s)
        if not got:
            raise No("the team name is one word, as in yourteam.cloudflareaccess.com" if k == "team" else "the AUD tag is a long row of 0-9 and a-f")
        return got
    if k == "host":
        h = re.sub(r"^https?://", "", s.lower()).split("/")[0]
        if not re.fullmatch(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", h):
            raise No(f"{f['label']}: a name looks like {f['hint']}")
        return h
    if k == "phone":
        import config_needs
        return config_needs.phone_service(s)
    if f["secret"] and re.search(r"\s", s):
        raise No(f"{f['label']}: there is a space in it, so it was probably not copied whole")
    return s


def change(cfg, iid, values, clear=False, people=(), single=False):
    """What was typed, put into a copy of the config. -> (the new config, the item). Raises No."""
    it = item(iid, people, single)
    if not it:
        raise No("there is no such setting")
    values = values if isinstance(values, dict) else {}
    if set(values) - {f["key"] for f in it["fields"]}:
        raise No("there is no such setting")
    new = copy.deepcopy(cfg)
    if clear:
        if iid == "outside":
            (new.get("server") or {}).pop("cloudflare_access", None)
        else:
            for f in it["fields"]:
                if _where(new, f["path"]) is not None:
                    _put(new, f["path"], False if f["kind"] == "tick" else "")
        if it.get("switch"):
            _put(new, it["switch"], False)
        return new, it
    # "it has its own certificate" also changes whom the hub believes to be that address: then the stored key is not sent along either (audit 2)
    moved = any(f["path"][-1] == "own_certificate" and _clean(f, values.get(f["key"])) and not _where(cfg, f["path"]) for f in it["fields"])
    for f in it["fields"]:
        old = _where(cfg, f["path"])
        v = _clean(f, values.get(f["key"]))
        if f["secret"] and not v:
            if not real(old):
                if f["optional"]:
                    continue
                raise No(f"{f['label']} is missing")
            if moved:
                raise No("the address or the certificate box is new, so the key has to be typed again")
            continue
        if v == "" and isinstance(old, dict):          # written into the file by hand: an empty box leaves it alone
            continue
        if v == "" and not f["optional"]:
            raise No(f"{f['label']} is missing")
        if f["kind"] == "lan" and v != old:
            moved = True
        _put(new, f["path"], v)
    if it.get("switch"):
        _put(new, it["switch"], True)
    if it.get("cloud"):
        _put(new, ("network", "models_lan_only"), False)
    return new, it


def apply(path, iid, values, anyway=False, clear=False, people=(), single=False):
    """-> (done, what to say, did the file change). Nothing is saved until it was tried and worked, or `anyway`."""
    from setup_keys import save
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
        new, it = change(cfg, iid, values, clear, people, single)
    except No as e:
        return False, str(e), False
    said = "removed" if clear else "saved"
    if it["test"] and not clear:
        try:
            said = it["test"](new)
        except Exception as e:  # noqa: BLE001  (every failure becomes one plain line)
            if not anyway:
                return False, _why(e, it["names"]), False
            said = "saved, although it did not work just now: " + _why(e, it["names"])
    if new == cfg:
        return True, said, False
    save(path, new, "page")
    return True, said, True


# ---------------------------------------------------------------------------------------------- the everyday brain (a hub without a family)
def _brain_place(cfg, where, url, key):
    """-> (address, key, cloud api or None, shown as)"""
    import setup_model as M
    key = str(key or "").strip()
    if re.search(r"\s", key) or len(key) > LONGEST:
        raise No("the key was probably not copied whole")
    if where in M.CLOUDS:
        shown, url, api, _ = M.CLOUDS[where]
    elif where == "home":
        url, api, shown = M.clean_url(str(url or "")[:300]), None, ""
        if not url:
            raise No("type the address of your model server, like 192.168.1.50:8000")
    elif where == "cloud":
        url, api = str(url or "").strip().rstrip("/")[:300], "openai"
        url = url if not url or "://" in url else "https://" + url
        if not url.startswith("https://"):
            raise No("a cloud service's address starts with https://")
        url, shown = url if "/v1" in url else url + "/v1", url.split("/")[2]
    else:
        raise No("choose where it should think")
    now = (cfg.get("brains") or {}).get(M.EVERYDAY) or {}
    if not key and now.get("base_url") == url:
        key = str(now.get("api_key") or "")
    if api and (not key or key in M.NOT_A_KEY):
        raise No("this service needs an API key")
    return url, key or "none", api, shown


def brain_models(cfg, where, url="", key=""):
    """-> the names of the models there. Raises No."""
    import setup_model as M
    url, key, api, _ = _brain_place(cfg, where, url, key)
    try:
        return (M.cloud_models(url, key, api) if api else M.models_at(url, key))[:2000]
    except Exception as e:  # noqa: BLE001
        raise No(M.cloud_why(e) if api else M.why(e, url)) from None


def save_brain(path, where, url, key, model, anyway=False):
    """The same as `setup.sh model`: one short question first, then saved. -> (done, what to say)"""
    import setup_model as M
    from setup_keys import save
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
        url, key, api, shown = _brain_place(cfg, where, url, key)
        model = str(model or "").strip()
        if not model or len(model) > 200 or re.search(r"[\x00-\x1f]", model):
            raise No("choose a model")
    except No as e:
        return False, str(e)
    old = dict((cfg.get("brains") or {}).get(M.EVERYDAY) or {})
    extra = {}
    if api:
        ok, line = M.cloud_try(url, key, api, model)
        brain = {"label": f"{model} ({shown.split(' (')[0]})", "base_url": url, "model": model, "api_key": key, "timeout": 120}
        if api == "anthropic":
            brain["api"] = "anthropic"
    else:
        ok, extra, line = M.try_it(url, key, model, old.get("extra_body") or {})
        brain = dict(old, label=f"{model} ({url.split('://', 1)[1].split('/', 1)[0]})", base_url=url, model=model, api_key=key)
        brain.pop("api", None)
        brain.pop("extra_body", None)
        if extra:
            brain["extra_body"] = extra
    if not ok and not anyway:
        return False, line
    cfg.setdefault("brains", {})[M.EVERYDAY] = brain
    if api:
        cfg.setdefault("network", {})["models_lan_only"] = False
    M.the_rest(cfg, True, True)                       # the template's example machines, which were never anyone's
    save(path, cfg, "page")
    return True, f"{line} ({model})" if ok else f"saved, although it did not answer just now: {line}"


def main():
    if sys.argv[1:] != ["--apply"]:
        print(__doc__.strip().splitlines()[0])
        return 2
    raw = sys.stdin.read(MOST + 1)
    d = json.loads(raw) if len(raw) <= MOST else {}
    people = [str(p)[:24] for p in d.get("people") or []][:12]
    ok, words, changed = apply(os.environ["JARVIS_CONFIG"], str(d.get("item") or ""), d.get("values"), d.get("anyway") is True, d.get("clear") is True, people)
    print(words)
    return (3 if changed else 0) if ok else 1          # 3: a new setting for everyone's Jarvis (the same as setup_app.py --relay-key)


if __name__ == "__main__":
    sys.exit(main())
