#!/usr/bin/env python3
"""LOOKING THINGS UP WITHOUT A SEARCH SERVER (2.5.2). Standard library only. web.py is the only one that uses it.

    the weather      MET Norway's forecast for the place that is named, or for home. For everybody, also with a SearXNG: a forecast is better than the
                     first three pages about one. Free, also in a program that is given to others; their name goes with every answer (CC BY 4.0)
    a search         without a SearXNG: Firecrawl, with the household's own free key (web.firecrawl_key); a child's copy never uses it, it has no strict filter
    Wikipedia        when that is switched on (web.wikipedia), and when Firecrawl can't or may not answer

Nothing here is on by itself except the weather, and that only goes out when somebody asks for it. What goes out is the place or the question; never who asks.
A search engine's own pages are never read by a program that pretends to be a person: they forbid it.
"""
import datetime
import email.utils
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

import languard

AGENT = "HearthHub/2.5"
MET_AGENT = AGENT + " reclaimednode.com"       # their terms: which program, and where its makers can be found. Nothing about the household
WIKI = "https://en.wikipedia.org/w/api.php?"
MET = "https://api.met.no/weatherapi/locationforecast/2.0/compact?"
FIRECRAWL = "https://api.firecrawl.dev/v2/search"
EXAMPLE_HOME = "Springfield, IL"               # the template's until 2.5.2: nobody typed it
DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April May June July August September October November December".split()

_NAMED = re.compile(r"\b(?:weather|forecast|umbrella)\b", re.I)
_FELT = re.compile(r"\b(?:temperature|rain(?:ing|y)?|snow(?:ing|y)?|sunny|windy|humid(?:ity)?|storm(?:y|s)?|hot|cold|warm|freezing|degrees)\b", re.I)
_OUT = re.compile(r"\b(?:outside|outdoors|out there|today|tonight|tomorrow|this (?:morning|afternoon|evening|week|weekend)|weekend|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b", re.I)
_ASKS = re.compile(r"\?\s*$|^\W*(?:(?:hey|please|so|and|okay|ok)\W+)*(?:what|how|is|will|do|does|should|are|when|can|could|tell me|give me|show me|check|the|any|weather|forecast|look up|search|today|tomorrow)\b", re.I)
_OTHER = re.compile(r"\b(?:sales|stocks?|markets?|econom\w*|earnings|budget|revenue|cash|fever|body|oven|grill|cpu|gpu|melting|boiling|room|rooms|kitchen|basement|garage|bedroom|bathroom|office|attic|fridge|freezer|"
                    r"pool|inside|indoors|thermostat|tank|server|printer|nozzle|car|water|soup|coffee|food|dogs?|cats?|sensors?|space|mars|moon|sun(?! ?day)|"
                    r"yesterday|last (?:night|week|month|year|summer|winter)|history|historical|record|average|usually|climate|in (?:19|20)\d\d|"
                    r"who|why|causes?d?|forms?|formed|means?|works?|called|made|remind|reminder|text|email|mail|message|play|simulate|simulation|draw|film|movie|song|book|write|story|poem|"
                    r"turn|switch|set|if|app|radar|widget|station|channel)\b", re.I)
_PLACE = re.compile(r"\b(?:in|for|at|near|around)\s+(?:the\s+)?([A-Z][\w.'’-]*(?:,?\s+[A-Z][\w.'’-]*){0,4})")
_TYPED = re.compile(r"\b(?:in|for|at|near)\s+([a-z][a-z.'’-]+(?:\s+[a-z][a-z.'’-]+){0,3}?)(?=\s+(?:today|tonight|tomorrow|this|next|on|right|now|for|at|like|be|over|during|and|later|please)\b|\s*[?.!,]|\s*$)")
_WHEN = set("the a an my our me us today tonight tomorrow this next now general morning afternoon evening night noon midnight week weekend weeks days day hour hours minutes later here home town".split())
_WEEK = re.compile(r"\b(?:week(?!end)|next (?:few )?days|(?:\d+|three|four|five|six|seven)[ -]days?|coming days|extended|long[ -]range)\b", re.I)
NEWS_RE = re.compile(r"\b(?:news|headlines?|breaking|what happened (?:today|yesterday|this week))\b", re.I)

KEPT = {}                                      # url -> [good until, what it said, its Last-Modified, when it was asked]: MET asks for that
_keep = threading.Lock()
MOST = 3_000_000                               # an answer may be this large, also once it is unpacked
REST = {"until": 0, "why": "", "key": ""}      # Firecrawl said no: left alone until then


def _body(r):
    """What came back, unpacked if it was sent packed. Neither what arrives nor what is in it may be larger than MOST."""
    raw = r.read(MOST + 1)
    if str((r.headers.get("Content-Encoding") if r.headers else "") or "").strip().lower() in ("gzip", "x-gzip"):
        z = zlib.decompressobj(31)
        try:
            raw = z.decompress(raw, MOST + 1) if len(raw) <= MOST else raw
        except zlib.error as e:
            raise ValueError(f"the answer can't be unpacked ({e})") from None
        if len(raw) <= MOST and not z.eof:
            raise ValueError("the answer broke off")
    if len(raw) > MOST:
        raise ValueError("the answer is too large")
    return raw


def _get(url, seconds=12, hold=0):
    met = url.startswith(MET)
    now, head = time.time(), {"User-Agent": MET_AGENT if met else AGENT, "Accept": "application/json"}
    if met:
        head["Accept-Encoding"] = "gzip"
    with _keep:
        for k in [k for k, v in KEPT.items() if v[0] < now - 86400]:
            KEPT.pop(k)
        was = KEPT.get(url) if hold else None
    if was and was[0] > now:
        return was[1]
    if was and was[2]:
        head["If-Modified-Since"] = was[2]
    try:
        with languard.open_cloud(urllib.request.Request(url, headers=head), seconds, reason="cloud: web, looked up for an answer", follow=("met.no",) if met else ()) as r:
            d, h = json.loads(_body(r)), r.headers
    except urllib.error.HTTPError as e:
        if e.code != 304 or not was:
            raise
        d, h = was[1], e.headers
    if hold:
        good = now + hold
        try:
            good = max(good, min(now + 86400, email.utils.parsedate_to_datetime(h.get("Expires")).timestamp()))
        except (TypeError, ValueError, AttributeError):
            pass
        with _keep:
            KEPT[url] = [good, d, (h.get("Last-Modified") if h else "") or (was[2] if was else ""), now]
    return d


# ---------------------------------------------------------------- MET Norway's terms (revised Nov 5, 2026; api.met.no/doc/TermsOfService)
# A forecast is kept 30 minutes in the Nordic region and 3 hours in the rest of the world, at the least, and is never asked for again before its Expires.
# They don't say where the region ends, so it is 3 hours everywhere. What is kept outlives a restart: a hub that has just started may not ask any sooner.
MET_HOLD = 3 * 3600
MET_OLD = 12 * 3600                            # while they can't be asked, one that was read this long ago still helps. They make a new one every 6 hours
MET_REST = {429: 1800, 403: 3 * 3600}          # 429, too many requests: soon over. 403: they don't want this program, and asking again changes nothing
MET_FILE = "weather.json"                      # in the private folder: it says which places somebody asked about
PAUSE = {"until": 0, "code": 0}                # they said no: not asked again until then, for any place
_READ = {"from": None}                         # the file that was read
_one = [threading.Lock() for _ in range(16)]   # two questions about one place at the same moment: the second waits, and finds what the first got


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) < 1e12


def _met_load():
    """What was kept before a restart. A file that is missing or damaged is no reason not to answer: what can't be used is left out. (_keep is held)"""
    import tools
    path = os.path.join(tools.DATA, MET_FILE)
    if _READ["from"] == path:
        return
    _READ["from"], now = path, time.time()
    try:
        d = tools.load_json(MET_FILE, {})
        rows, no = d.get("kept") or {}, d.get("pause") or {}
        if _number(no.get("until")) and now < no["until"] <= now + 86400 and no.get("code") in MET_REST:
            PAUSE.update(until=no["until"], code=no["code"])
        rows = list(rows.items())
    except Exception:  # noqa: BLE001 - whatever is in it
        return
    for url, v in rows:
        try:
            good, said, changed, asked = v
            told("", said)                                      # can it be read out?
            if url.startswith(MET) and _number(good) and _number(asked) and isinstance(changed, str) and "\n" not in changed and now - 86400 < good <= now + 86400 and asked <= now:
                KEPT.setdefault(url, [good, said, changed, asked])
        except Exception:  # noqa: BLE001
            continue


def _met_save():
    """(_keep is held)"""
    import tools
    now = time.time()
    try:
        tools.save_json(MET_FILE, {"pause": dict(PAUSE) if PAUSE["until"] > now else {}, "kept": {k: v for k, v in KEPT.items() if k.startswith(MET) and v[0] > now - 86400}}, private=True)
    except (OSError, TypeError, ValueError):                    # a full disk: then it is asked again after a restart
        pass


def _clock(t):
    at = datetime.datetime.fromtimestamp(t)
    return f"{at:%A} at {at.hour % 12 or 12}:{at:%M} {'AM' if at.hour < 12 else 'PM'}"


def forecast(url):
    """-> (what MET Norway says, 0), or (what they said earlier, when) while they can't be asked."""
    with _keep:
        _met_load()
    with _one[hash(url) % len(_one)]:
        now = time.time()
        with _keep:
            was, code = KEPT.get(url), PAUSE["code"] if PAUSE["until"] > now else 0
        if was and was[0] > now:
            return was[1], 0
        if not code:
            try:
                d = _get(url, hold=MET_HOLD)
                with _keep:
                    _met_save()
                return d, 0
            except urllib.error.HTTPError as e:
                if e.code not in MET_REST:
                    raise
                code, more = e.code, str((e.headers.get("Retry-After") if e.headers else "") or "").strip()
                with _keep:
                    PAUSE.update(until=max(PAUSE["until"], now + max(MET_REST[code], min(86400, int(more)) if re.fullmatch(r"[0-9]{1,9}", more) else 0)), code=code)
                    _met_save()
        if was and now - was[3] < MET_OLD:
            return was[1], was[3]
        raise RuntimeError(("MET Norway has too many requests" if code == 429 else "MET Norway refused") + f" (HTTP {code}). It is asked again after {_clock(PAUSE['until'])}")


# ---------------------------------------------------------------- home
def _home_file():
    import tools
    return os.path.join(tools.DATA, "home.json")


def home(cfg):
    """Where the weather is for when nobody names a place: what this person has said, otherwise what the settings say."""
    set_ = str((cfg.get("web") or {}).get("home_location") or "").strip()
    set_ = "" if set_ == EXAMPLE_HOME else set_
    try:
        with open(_home_file(), encoding="utf-8") as f:
            d = json.load(f)
        if d.get("home") and d.get("settings", "") == set_:       # changed in the settings since then: that counts
            return str(d["home"])
    except (OSError, ValueError, AttributeError, ImportError):
        pass
    return set_


_HOME = re.compile(r"^\s*(?:please\s+)?(?:(?:remember|note|save)\s+(?:that\s+)?)?(?:(?:my|our)\s+home(?:\s?town)?\s+is\s+|home\s+is\s+|(?:i|we)\s+live\s+in\s+)(?:in\s+)?"
                   r"(?-i:(?=[A-Z]))([\w .,'’-]{3,60}?)\s*[.!]*\s*$", re.I)


_AND_MORE = re.compile(r"\s*,?\s+(?:with|since|for|now|right now|at the moment|these days|currently|because|but|where|until|while|and (?=(?:i|we|my|our|he|she|they|have|work)\b))\b.*$", re.I)


def names_home(question):
    return bool(_HOME.match(str(question or "")))


def home_said(cfg, question):
    """"Home is Kansas City, Missouri": kept for this person's weather. -> what the brain may say about it, or ""."""
    m = _HOME.match(str(question or ""))
    if not m:
        return ""
    place, now = _AND_MORE.sub("", m.group(1)).strip(" ,."), home(cfg)
    if re.search(r"\d", place):                                 # a street and a number: that goes to nobody
        return "(His home was NOT saved: the weather only needs the town and the state, not the street. Say that in one short sentence.)"
    if place == now:
        return f"(His home is saved as {place}. Say so in one short sentence.)"
    try:
        at = where_is(place)
    except Exception as e:  # noqa: BLE001 - whatever it was: nothing was saved
        return f"(His home could NOT be saved just now: the place could not be looked up, {type(e).__name__}. Say that plainly.)"
    if not at:
        return f"(No place called “{place}” was found, so his home was NOT saved. Say that plainly and ask for the town and the state.)"
    set_ = str((cfg.get("web") or {}).get("home_location") or "").strip()
    import tools
    tools.save_json("home.json", {"home": place, "settings": "" if set_ == EXAMPLE_HOME else set_}, private=True)
    return f"(Just saved by the hub: his home is {place}. The weather uses it from now on. Confirm that in one short sentence, without the date or the time.)"


# ---------------------------------------------------------------- the weather
def is_weather(question):
    """Is this a question about the weather outside, now or in the coming days? Not the kitchen's temperature, last winter, or how snow forms."""
    q = str(question or "")
    if len(q) > 200 or not _ASKS.search(q) or _OTHER.search(q):
        return False
    return bool(_NAMED.search(q) or _FELT.search(q) and (_OUT.search(q) or place_of(q)))


def place_of(question, at_home=""):
    """The place that was named, or home."""
    for m in _PLACE.finditer(question or ""):
        words = [w for w in m.group(1).split() if w.strip(",.?!") not in DAYS]
        if words:
            return " ".join(words).strip(" ,.?!")
    for m in _TYPED.finditer(question or ""):          # typed without capitals
        first = m.group(1).split()[0]
        if first not in _WHEN and first.capitalize() not in DAYS:
            return m.group(1)
    return at_home


def where_is(place):
    """-> (its name, latitude, longitude), or None. Wikipedia knows where places are."""
    d = _get(WIKI + urllib.parse.urlencode({"action": "query", "generator": "search", "gsrsearch": place, "gsrlimit": 5, "prop": "coordinates", "format": "json"}), hold=86400)
    for p in sorted(((d.get("query") or {}).get("pages") or {}).values(), key=lambda p: p.get("index", 99)):
        c = (p.get("coordinates") or [{}])[0]
        if "lat" in c and c.get("globe", "earth") == "earth":
            return p["title"], round(c["lat"], 2), round(c["lon"], 2)
    return None


def _both(c):
    return f"{round(c * 9 / 5 + 32)} °F ({round(c)} °C)"


def _sky(code):
    s = re.sub(r"_(?:day|night|polartwilight)$", "", str(code or ""))
    s = {"clearsky": "clear", "partlycloudy": "partly cloudy"}.get(s, s)
    for a, b in (("lightssnow", "light snow"), ("lightssleet", "light sleet"), ("andthunder", " and thunder"), ("showers", " showers"), ("light", "light "), ("heavy", "heavy ")):
        s = s.replace(a, b)
    return " ".join(s.split())


def wanted(question, today):
    """Which days somebody asked about -> their dates, or None for all of them. Without a word about it: today and tomorrow, because it is mostly listened to."""
    q = str(question or "").lower()
    if _WEEK.search(q):
        return None
    ahead = lambda name: today + datetime.timedelta(days=(DAYS.index(name) - today.weekday()) % 7)  # noqa: E731
    out = {ahead(n) for n in DAYS[:7] if re.search(rf"\b{n.lower()}\b", q)}
    if "weekend" in q:
        out |= {ahead("Saturday"), ahead("Sunday")}
    if "tomorrow" in q:
        out.add(today + datetime.timedelta(days=1))
    if re.search(r"\b(?:today|tonight|now|this (?:morning|afternoon|evening))\b", q):
        out.add(today)
    return out or {today, today + datetime.timedelta(days=1)}


def told(name, d, now=None, days_=None):
    """The forecast in words. Days and times by the hub's clock. days_: only these, or all that there are."""
    rows = [(datetime.datetime.fromisoformat(t["time"].replace("Z", "+00:00")).astimezone(), t["data"]) for t in d["properties"]["timeseries"]]
    now = now or datetime.datetime.now().astimezone()
    near = [r for r in rows if r[0] > now - datetime.timedelta(hours=1)] or rows
    x = near[0][1]["instant"]["details"]
    nxt = near[0][1].get("next_1_hours") or near[0][1].get("next_6_hours") or {}
    out = [f"Forecast for {name}, from MET Norway. Times and days by the hub's clock.",
           f"Now: {_both(x['air_temperature'])}, {_sky((nxt.get('summary') or {}).get('symbol_code'))}, humidity {round(x.get('relative_humidity', 0))} %, "
           f"wind {round(x.get('wind_speed', 0) * 2.237)} mph ({round(x.get('wind_speed', 0) * 3.6)} km/h)."]
    days = {}
    for at, v in near:
        days.setdefault(at.date(), []).append((at, v))
    for day, hours in list(days.items())[:8]:
        if days_ is not None and day not in days_:
            continue
        temps = [v["instant"]["details"]["air_temperature"] for _, v in hours]
        wet, upto = 0.0, None                  # the hours follow each other, then every six: nothing is counted twice
        for at, v in hours:
            if upto and at < upto:
                continue
            part, long = (v.get("next_1_hours"), 1) if "next_1_hours" in v else (v.get("next_6_hours"), 6)
            if part:
                wet += (part.get("details") or {}).get("precipitation_amount") or 0
                upto = at + datetime.timedelta(hours=long)
        noon = min(hours, key=lambda h: abs(h[0].hour - 13))[1]
        sky = _sky(((noon.get("next_6_hours") or noon.get("next_1_hours") or {}).get("summary") or {}).get("symbol_code"))
        rest = " for the rest of the day" if day == now.date() else ""
        out.append(f"{day:%A} {day.day} {day:%B}{rest}: {sky + ', ' if sky else ''}low {_both(min(temps))}, high {_both(max(temps))}, "
                   + (f"rain or melted snow {wet / 25.4:.2f} in ({wet:.1f} mm)." if wet >= 0.1 else "dry."))
    return "\n".join(out)


def weather(cfg, question):
    """-> [one page], as a search gives them. Raises RuntimeError with what is missing."""
    place = place_of(question, home(cfg))
    if not place:
        raise RuntimeError("nobody has said where home is. Say “home is” and the town and state, or name a place")
    at = where_is(place)
    if not at:
        raise RuntimeError(f"no place called “{place}” was found")
    d, since = forecast(MET + urllib.parse.urlencode({"lat": at[1], "lon": at[2]}))
    old = {"add": f"(This forecast is from {_clock(since)}: MET Norway can't be asked again at the moment.)"} if since else {}      # the hub says it: a brain may leave it out
    return [{"title": f"Weather for {at[0]} (MET Norway)", "url": f"https://www.yr.no/en/forecast/daily-table/{at[1]},{at[2]}", "snippet": "",
             "text": told(at[0], d, days_=wanted(question, datetime.date.today())), **old}]


# ---------------------------------------------------------------- a search without a search server
def key(cfg):
    k = str((cfg.get("web") or {}).get("firecrawl_key") or "").strip()
    return "" if not k or k.startswith(("PUT", "YOUR")) else k


def child(cfg):
    return str((cfg.get("owner") or {}).get("role") or "").lower() == "child"


def ready(cfg):
    """Can this look something up without a SearXNG?"""
    return bool(key(cfg)) or (cfg.get("web") or {}).get("wikipedia") is True


def firecrawl(k, query, n):
    req = urllib.request.Request(FIRECRAWL, data=json.dumps({"query": query, "limit": n}).encode(),
                                 headers={"User-Agent": AGENT, "Content-Type": "application/json", "Authorization": "Bearer " + k})
    with languard.open_cloud(req, 20, reason="cloud: web search through Firecrawl") as r:
        d = json.loads(r.read(3_000_000))
    data = d.get("data") if isinstance(d, dict) else None
    rows = [x for x in ((data or {}).get("web") or [] if isinstance(data, (dict, type(None))) else data) if isinstance(x, dict)]
    return [{"title": x.get("title") or x.get("url"), "url": x.get("url"), "snippet": " ".join(str(x.get("description") or "").split())}
            for x in rows if str(x.get("url") or "").startswith(("http://", "https://"))][:n]


_ASKING = re.compile(r"^\s*(?:please\s+)?(?:(?:who|what|when|where|which|how|why)(?:'s|\s+(?:is|are|was|were|did|does|do|has|have|much|many|old|far|tall))?|tell me about|explain)\s+(?:the\s+|a\s+|an\s+)?", re.I)


def wikipedia(query, n):
    q = _ASKING.sub("", query).strip(" ?.!") or query
    d = _get(WIKI + urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": q[:280], "srlimit": n, "format": "json"}), hold=600)
    return [{"title": x["title"] + " (Wikipedia)", "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(x["title"].replace(" ", "_")),
             "snippet": html.unescape(re.sub(r"<[^>]+>", "", x.get("snippet") or ""))} for x in (d.get("query") or {}).get("search") or []]


def search(cfg, query, n):
    k = "" if child(cfg) else key(cfg)
    if k and (k != REST["key"] or time.time() >= REST["until"]):
        try:
            found = firecrawl(k, query, n)
            REST.update(until=0, why="", key=k)
            if found:
                return found
        except urllib.error.HTTPError as e:                    # its own words are not passed on: they are written for programs
            why = "Firecrawl refused the key" if e.code in (401, 403) else "this month's searches are used up" if e.code in (402, 429) else f"Firecrawl answered HTTP {e.code}"
            REST.update(until=time.time() + (900 if e.code in (401, 402, 403, 429) else 60), why=why, key=k)
        except (OSError, ValueError, KeyError, TypeError) as e:
            REST.update(until=time.time() + 30, why=f"Firecrawl can't be reached ({type(e).__name__})", key=k)
    if NEWS_RE.search(query):
        raise RuntimeError("Wikipedia has no news" + (f", and {REST['why']}" if k and REST["why"] else "") + ". Settings, Connections, Web search says how to get a real search")
    if (cfg.get("web") or {}).get("wikipedia") is not True and not key(cfg):
        raise RuntimeError("search is not set up")
    return wikipedia(query, n)


def try_it(cfg):
    """From the settings: what was typed is tried, as far as something was typed. Raises ValueError or HTTPError."""
    said, w = [], cfg.get("web") or {}
    if key(cfg):
        firecrawl(key(cfg), "weather", 1)
        REST.update(until=0, why="", key="")
        said.append("Firecrawl accepted the key")
    if w.get("wikipedia") is True:
        if not wikipedia("Hamlet", 1):
            raise ValueError
        said.append("Wikipedia answered")
    return said
