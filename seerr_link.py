#!/usr/bin/env python3
"""MEDIA REQUESTS (1.30.0): ask for a movie or a show through Seerr (Overseerr / Jellyseerr), by saying so.

    "seerr": {"url": "http://192.168.1.20:5055", "api_key": "...", "users": {"Casey": 7, "Quinn": 8}}

Seerr is the household's request desk in front of Radarr and Sonarr: a request there is what starts a download, and
Seerr decides whether a request waits for approval. Jarvis only talks to Seerr, on the home network.

    media_search    look a title up: what it is, the year, and whether it is already there or already asked for
    media_request   ask for a movie, or a show (all seasons, or the ones named)
    media_requests  a grown-up: what is waiting for approval, and who asked
    media_decide    a grown-up: approve a waiting request or turn it down

Who the request is from: "users" maps a person's name to their Seerr user number, and the request is made as them, so
Seerr's own rule for that user applies (a child's user without auto-approve leaves it waiting for a grown-up). A
grown-up with no entry asks as the key's owner. A child with no entry cannot ask at all: with the owner's key the
request would be approved on the spot, which is exactly what a child's request must not be.

A request is never made on a guess: when more than one title fits, the choices are given back and nothing is asked for.
Standard library only; LAN only (languard.open_lan).
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

import languard
import tools

# Seerr's media status numbers
AVAILABLE, PARTLY, PROCESSING, PENDING = 5, 4, 3, 2
STATUS_WORD = {AVAILABLE: "already available", PARTLY: "partly available", PROCESSING: "already requested (being fetched)",
               PENDING: "already requested (waiting for approval)"}
SHOW_MAX = 6


def _cfg(cfg):
    s = cfg.get("seerr") or {}
    return str(s.get("url") or "").rstrip("/"), str(s.get("api_key") or "")


def ready(cfg):
    url, key = _cfg(cfg)
    return bool(url and key and not key.upper().startswith("PUT-"))


def _is_child(cfg):
    return str((cfg.get("owner") or {}).get("role") or "").lower() == "child"


def _api(cfg, method, path, body=None, timeout=12):
    url, key = _cfg(cfg)
    req = urllib.request.Request(url + "/api/v1" + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"X-Api-Key": key, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with languard.open_lan(req, timeout, reason=f"seerr: {method} {path.split('?')[0]}") as r:
            return json.loads(r.read(2_000_000) or b"null")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise tools.ToolError("Seerr refused the key (check seerr.api_key: Seerr > Settings > General > API Key)")
        raise tools.ToolError(f"Seerr said HTTP {e.code}: {e.read(200).decode('utf-8', 'replace')}")
    except languard.NotLocal as e:
        raise tools.ToolError(f"Seerr must be on the home network: {e}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise tools.ToolError(f"cannot reach Seerr at {url}: {str(getattr(e, 'reason', None) or e)[:120]}")


def _year(r):
    return str(r.get("releaseDate") or r.get("firstAirDate") or "")[:4]


def _row(r):
    kind = "show" if r.get("mediaType") == "tv" else "movie"
    out = {"title": str(r.get("title") or r.get("name") or "?"), "year": _year(r), "kind": kind, "id": r.get("id")}
    st = (r.get("mediaInfo") or {}).get("status")
    if st in STATUS_WORD:
        out["status"] = STATUS_WORD[st]
    return out


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def find(cfg, title, kind=None, year=None):
    """Titles Seerr knows for these words, movies and shows only, best first."""
    q = urllib.parse.quote(str(title or "").strip()[:120])
    if not q:
        raise tools.ToolError("which movie or show?")
    res = (_api(cfg, "GET", f"/search?query={q}&page=1") or {}).get("results") or []
    rows = [r for r in res if r.get("mediaType") in ("movie", "tv") and isinstance(r.get("id"), int)]
    want = {"movie": "movie", "film": "movie", "show": "tv", "series": "tv", "tv": "tv"}.get(str(kind or "").lower())
    if want:
        rows = [r for r in rows if r["mediaType"] == want]
    if year and re.fullmatch(r"\d{4}", str(year)):
        dated = [r for r in rows if _year(r) == str(year)]
        rows = dated or rows
    return rows


def media_search(cfg, person, a):
    rows = find(cfg, a.get("title"), a.get("kind"), a.get("year"))
    return {"ok": True, "found": [_row(r) for r in rows[:SHOW_MAX]], "note": "Nothing was requested. To ask for one, use media_request."}


def _seer_user(cfg, person):
    """This person's Seerr user number, or None. Names are matched without regard to case."""
    users = (cfg.get("seerr") or {}).get("users") or {}
    own = str((cfg.get("owner") or {}).get("name") or person or "").strip().lower()
    for name, uid in users.items():
        if str(name).strip().lower() == own and isinstance(uid, int) and uid > 0:
            return uid
    return None


def media_request(cfg, person, a):
    uid = _seer_user(cfg, person)
    if _is_child(cfg) and uid is None:
        raise tools.ToolError("I'm sorry, a grown-up has to set that up first (your name in seerr.users), so your requests wait for their OK")
    rows = find(cfg, a.get("title"), a.get("kind"), a.get("year"))
    if not rows:
        raise tools.ToolError(f"Seerr knows no movie or show called “{a.get('title')}”")
    exact = [r for r in rows if _norm(r.get("title") or r.get("name")) == _norm(a.get("title"))]
    pick = exact if len(exact) == 1 else (rows if len(rows) == 1 else None)
    if pick is None:
        return {"ok": False, "asked_for_nothing": True, "choices": [_row(r) for r in (exact or rows)[:SHOW_MAX]],
                "error": "more than one title fits: ask which one (the year or movie/show settles it), then call media_request again"}
    r = pick[0]
    row = _row(r)
    st = (r.get("mediaInfo") or {}).get("status")
    if st in (AVAILABLE, PROCESSING, PENDING):
        return {"ok": True, "already": True, "title": row["title"], "year": row["year"], "status": STATUS_WORD[st],
                "note": "Nothing new was requested. Say so."}
    body = {"mediaType": r["mediaType"], "mediaId": r["id"]}
    if r["mediaType"] == "tv":
        seasons = a.get("seasons")
        body["seasons"] = [int(s) for s in seasons if str(s).isdigit()] if isinstance(seasons, list) and seasons else "all"
    if uid is not None:
        body["userId"] = uid
    done = _api(cfg, "POST", "/request", body) or {}
    waiting = done.get("status") == 1                      # Seerr: 1 pending approval, 2 approved, 3 declined
    return {"ok": True, "requested": row["title"], "year": row["year"], "kind": row["kind"], "request_id": done.get("id"),
            "state": "waiting for a grown-up to approve" if waiting else "approved, it will be fetched",
            "seasons": body.get("seasons")}


def _title_of(cfg, media):
    kind = "tv" if (media or {}).get("mediaType") == "tv" else "movie"
    try:
        d = _api(cfg, "GET", f"/{kind}/{int(media.get('tmdbId'))}") or {}
        return str(d.get("title") or d.get("name") or "?"), ("show" if kind == "tv" else "movie")
    except (tools.ToolError, TypeError, ValueError):
        return "?", ("show" if kind == "tv" else "movie")


def waiting(cfg):
    res = (_api(cfg, "GET", "/request?take=20&skip=0&filter=pending&sort=added") or {}).get("results") or []
    out = []
    for r in res:
        title, kind = _title_of(cfg, r.get("media") or {})
        who = (r.get("requestedBy") or {})
        out.append({"request_id": r.get("id"), "title": title, "kind": kind,
                    "asked_by": str(who.get("displayName") or who.get("username") or who.get("email") or "?")[:40]})
    return out


def media_requests(cfg, person, a):
    if _is_child(cfg):
        raise tools.ToolError("I'm sorry, a grown-up looks at the requests")
    rows = waiting(cfg)
    return {"ok": True, "waiting": rows, "count": len(rows)}


def media_decide(cfg, person, a):
    if _is_child(cfg):
        raise tools.ToolError("I'm sorry, a grown-up has to approve requests")
    rows = waiting(cfg)
    rid, words = a.get("request_id"), _norm(a.get("title"))
    fits = [r for r in rows if (rid is not None and str(r["request_id"]) == str(rid)) or (words and words in _norm(r["title"]))]
    if len(fits) != 1:
        raise tools.ToolError(("no waiting request fits that" if not fits else "more than one waiting request fits") +
                              ": " + "; ".join(f"{r['title']} (asked by {r['asked_by']})" for r in (fits or rows)[:6]))
    verdict = "decline" if str(a.get("verdict") or "approve").lower().startswith(("dec", "den", "no", "rej", "turn")) else "approve"
    _api(cfg, "POST", f"/request/{int(fits[0]['request_id'])}/{verdict}")
    return {"ok": True, "did": "approved" if verdict == "approve" else "declined", "title": fits[0]["title"], "asked_by": fits[0]["asked_by"]}


_GROWN = lambda cfg: ready(cfg) and not _is_child(cfg)  # noqa: E731
register = tools.register
register("media_search", "Look up a movie or TV show in Seerr (the household's media request desk): the year, and whether it is already "
         "in the library or already requested. Asks for nothing.",
         {"title": {"type": "string", "description": "the title, as said", "required": True},
          "kind": {"type": "string", "description": "movie or show, when known"}, "year": {"type": "string", "description": "the year, when known"}},
         "read", media_search, ready, "media")
register("media_request", "Ask Seerr for a movie or a TV show ('add the new season of ...', 'can we get ...', 'request ...'). A show: every "
         "season unless seasons are named. If more than one title fits, it asks for nothing and returns the choices.",
         {"title": {"type": "string", "description": "the title, as said", "required": True},
          "kind": {"type": "string", "description": "movie or show, when known"}, "year": {"type": "string", "description": "the year, when known"},
          "seasons": {"type": "array", "items": {"type": "integer"}, "description": "a show: only these season numbers"}},
         "act", media_request, ready, "media", summary=lambda a: f"ask Seerr for “{a.get('title')}”")
register("media_requests", "A grown-up: the media requests waiting for approval in Seerr, and who asked.", {}, "read", media_requests, _GROWN, "media")
register("media_decide", "A grown-up approves a waiting media request or turns it down ('approve Casey's request', 'no to that movie').",
         {"title": {"type": "string", "description": "the title of the waiting request (a few words)"},
          "request_id": {"type": "integer", "description": "its number from media_requests, when known"},
          "verdict": {"type": "string", "description": "approve (default) or decline"}},
         "act", media_decide, _GROWN, "media", summary=lambda a: f"{a.get('verdict') or 'approve'} the media request “{a.get('title') or a.get('request_id')}”")
tools.group_words("media", r"seerr|overseerr|jellyseerr|requests? (?:the |a |that )?(?:movie|film|show|series|season)|(?:movie|show|media) requests?|"
                           r"add (?:the |a |that )?(?:movie|film|show|series|new season|next season|season)|can (?:we|i|you) get (?:the )?(?:movie|show|series|new season)|"
                           r"(?:waiting|pending) requests?|new season of")


def status(cfg):
    return {"ready": ready(cfg), "people": sorted(str(k) for k in ((cfg.get("seerr") or {}).get("users") or {}))}
