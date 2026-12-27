#!/usr/bin/env python3
"""Notifications through a Hearth push relay (1.21.0), for a hub that doesn't hold the app publisher's keys.

    hub --(relay token, the phone's push token, message id and kind; NO words)--> relay --> Apple / Google --> phone
    phone --(fetches the words)--> this hub

Off until config.json has "app" -> "push_relay": {"url": "https://push.reclaimednode.com", "token": "hrl_..."},
put there by  sudo ./deploy/setup.sh app --relay <url> <token>,  or by a key (2.1.0):  setup.sh app --relay-key
HEARTH-XXXXX-XXXXX-XXXXX-XXXXX, also on the Settings page. With a key this hub makes its own token, and the relay switches it on for
as long as the key is good for. A platform whose own keys are set here (app.apns,
app.fcm) still goes direct; the relay is used for the rest.

What leaves the house, and only then: to the relay's address, this hub's relay token, the phone's push token, the
platform, the id and number of the conversation message waiting here, and its kind (message, reminder, timer,
question). With a key: the key, once. Asked now and then: until when the relay is on. Never the title or the words: the phone fetches those from this hub. Through languard.open_cloud,
logged as CLOUD. Standard library only.
"""
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

import languard

_TOKEN_RE = re.compile(r"^hrl_[A-Za-z0-9_-]{20,80}$")
APP = "hearth"
DEFAULT_URL = "https://push.reclaimednode.com"
_KEY_RE = re.compile(r"^HEARTH[0-9A-Z]{20}$")
SOON = 14 * 86400                          # a key's end is mentioned this long before
_STANDING = {"token": None, "at": 0.0, "is": None}


def _clean_url(u):
    u = str(u or "").strip().rstrip("/")
    p = urllib.parse.urlsplit(u)
    if p.scheme != "https" or not p.hostname or p.query or p.fragment or (p.path not in ("", "/")):
        return None
    return f"https://{p.netloc}"


def settings(cfg):
    """{"url", "token"} when "app" -> "push_relay" is filled and well-formed, else None."""
    b = ((cfg or {}).get("app") or {}).get("push_relay") or {}
    url, token = _clean_url(b.get("url")), str(b.get("token") or "").strip()
    if not url or not _TOKEN_RE.match(token):
        return None
    return {"url": url, "token": token}


def problems(cfg):
    b = ((cfg or {}).get("app") or {}).get("push_relay")
    if not b or all("PUT-" in str(v) or not v for v in b.values()):
        return []
    out = []
    if not _clean_url(b.get("url")):
        out.append("app.push_relay.url must be the relay's https address, like https://push.reclaimednode.com")
    if not _TOKEN_RE.match(str(b.get("token") or "").strip()):
        out.append("app.push_relay.token must be the token the relay gave this hub (it starts hrl_)")
    return out


def kind_of(title, category):
    if category == "JARVIS_CONFIRM":
        return "question"
    t = str(title or "").lower()
    if t == "timer":
        return "timer"
    if t == "reminder":
        return "reminder"
    return "message"


def user_agent():
    """Cloudflare (in front of push.reclaimednode.com) refuses Python's default "Python-urllib" agent with a 403."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION")) as f:
            v = f.read().strip()
    except OSError:
        v = "unknown"
    return f"Hearth-hub/{v} (+https://github.com/ReclaimedNode/hearth)"


def tidy_key(typed):
    """A key as typed, in one form (small letters, spaces and missing dashes are fine), or None. The relay checks the rest."""
    t = re.sub(r"[\s-]", "", str(typed or "")[:80]).upper()
    return "HEARTH-" + "-".join(t[i:i + 5] for i in range(6, 26, 5)) if _KEY_RE.match(t) else None


def new_token():
    return "hrl_" + secrets.token_urlsafe(32)


def _ask(url, token, path, obj=None):
    """-> (status, answer), (0, {"reason"}) when the relay can't be reached."""
    try:
        status, text = TRANSPORT(url + path, {"authorization": "Bearer " + token, "content-type": "application/json"},
                                 None if obj is None else json.dumps(obj, separators=(",", ":")))
    except (OSError, ValueError, languard.NotLocal) as e:
        return 0, {"reason": f"the relay can't be reached ({str(e)[:120]})"}
    try:
        ans = json.loads(text or "{}")
    except ValueError:
        ans = {}
    return status, ans if isinstance(ans, dict) else {}


def redeem(url, token, key):
    """Hand a key to the relay for this hub's token. -> (what the relay says of this hub, None) or (None, why not)."""
    k = tidy_key(key)
    if not k:
        return None, "that is not a key: it looks like HEARTH-XXXXX-XXXXX-XXXXX-XXXXX"
    status, ans = _ask(url, token, "/v1/redeem", {"key": k})
    if status == 200 and ans.get("ok"):
        _STANDING.update(token=token, at=time.time(), **{"is": ans})
        return ans, None
    if status == 404 and ans.get("reason") in (None, "not here"):
        return None, "this relay doesn't take keys"
    return None, re.sub(r"[^\x20-\x7e]", "", str(ans.get("reason") or f"the relay answered {status}"))[:200]


def standing(cfg):
    """{"active", "plan", "until"} from the relay, asked at most every six hours. None: no relay, or it didn't say."""
    s = settings(cfg)
    if not s:
        return None
    if _STANDING["token"] != s["token"] or time.time() - _STANDING["at"] > (6 * 3600 if _STANDING["is"] else 900):
        status, ans = _ask(s["url"], s["token"], "/v1/status")
        _STANDING.update(token=s["token"], at=time.time(), **{"is": ans if status == 200 and ans.get("ok") else None})
    a = _STANDING["is"]
    u = a.get("until") if a else None
    if a and isinstance(u, (int, float)) and u <= time.time():       # it ended since we asked
        a = dict(a, active=False)
    return a


def day(t):
    d = time.localtime(t)
    return time.strftime("%B ", d) + f"{d.tm_mday}, {d.tm_year}"


def words(a, now=None):
    """The relay's answer in words. -> (ok | warn, text)."""
    u, now = a.get("until"), now or time.time()
    if not isinstance(u, (int, float)):
        return ("ok", "the relay is on, with no end date") if a.get("active") else ("warn", "the relay is off for this hub")
    if not a.get("active") or u <= now:
        return "warn", f"the relay's time ended on {day(u)}: notifications no longer go out. A new key turns them on again"
    if u - now < SOON and str(a.get("plan") or "").startswith("key"):
        return "warn", f"the relay is on until {day(u)}; after that notifications stop. A new key adds its days"
    return "ok", f"the relay is on until {day(u)}"


def _post(url, headers, body):
    headers = dict(headers)
    headers.setdefault("user-agent", user_agent())
    req = urllib.request.Request(url, data=None if body is None else body.encode("utf-8"), headers=headers,
                                 method="GET" if body is None else "POST")
    try:
        with languard.open_cloud(req, 15, reason="cloud: hearth push relay") as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


TRANSPORT = _post                          # the self-test puts a stand-in here


def send(cfg, device, alert, data=None, category=None, thread=None, badge=None, collapse=None, silent=False):
    """Same answer as apns.send / fcm.send. The alert's words are NOT sent: only which message, and its kind."""
    s = settings(cfg)
    if not s:
        return {"ok": False, "gone": False, "reason": "the push relay is not set up (app.push_relay in config.json)", "status": 0}
    hint = (data or {}).get("jarvis") or {}
    title = alert.get("title") if isinstance(alert, dict) else None
    body = {"app": APP, "platform": device.get("platform") or "ios", "token": device.get("token") or "",
            "environment": device.get("environment") or "production", "kind": kind_of(title, category)}
    if hint.get("message"):
        body["message"] = hint["message"]
    if isinstance(hint.get("seq"), int):
        body["seq"] = hint["seq"]
    if category:
        body["category"] = str(category)[:64]
    if collapse:
        body["collapse"] = str(collapse)[:64]
    try:
        status, text = TRANSPORT(s["url"] + "/v1/push",
                                 {"authorization": "Bearer " + s["token"], "content-type": "application/json"},
                                 json.dumps(body, separators=(",", ":")))
    except (OSError, ValueError, languard.NotLocal) as e:
        return {"ok": False, "gone": False, "reason": f"the relay can't be reached ({str(e)[:120]})", "status": 0}
    try:
        ans = json.loads(text or "{}") or {}
    except ValueError:
        ans = {}
    if status == 200 and ans.get("ok"):
        return {"ok": True}
    if status == 403 and not ans:
        return {"ok": False, "gone": False, "status": 403,
                "reason": "something in front of the relay (a firewall or Cloudflare) refused the request, not the relay itself"}
    if status == 401:
        return {"ok": False, "gone": False, "reason": "the relay doesn't know this hub's token (revoked or mistyped)", "status": 401}
    if status == 402:
        _STANDING["at"] = 0.0                  # so the hub's health asks again and says since when
        return {"ok": False, "gone": False, "reason": "this household's time on the relay is over; a new key turns it on again", "status": 402}
    if status == 429:
        return {"ok": False, "gone": False, "reason": "the relay's limit for this hub is reached for now", "status": 429}
    return {"ok": False, "gone": bool(ans.get("gone")), "reason": str(ans.get("reason") or f"the relay answered {status}")[:200],
            "status": status}
