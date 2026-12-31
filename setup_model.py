#!/usr/bin/env python3
"""Point Jarvis at its everyday brain, without editing config.json by hand: a model server in your home, or (1.24.0)
a cloud service with an API key (Anthropic, OpenAI, OpenRouter, or any OpenAI-style https service).

    sudo ./deploy/install.sh --model            (the installer runs this, then restarts Jarvis)
    sudo ./deploy/setup.sh model [--tidy]

* Asks for the address of a model server on your home network: anything that speaks the OpenAI "/v1" language
  (llama.cpp's llama-server, Ollama, vLLM, LM Studio, LiteLLM, oMLX, ...).
* Asks that server which models it has, lets you pick one, and tries one short question so you know it answers.
* Writes it as Jarvis's everyday brain ("network"). Nothing is changed until that test question has been answered,
  or you say to save it anyway.
* Then it clears away the template's example addresses, which were never yours (it asks; --tidy says yes to all):
  the example brains are removed, speech is switched off until you have a speech server (the page then talks with
  the browser's own voice), and web search is pointed at your SearXNG or switched off.
  Each one only while it still has the template's address: anything you have set yourself is never touched.
* For scripts and tests: --url ADDRESS --model NAME --yes (no questions; a key, if any, is still typed, never passed).
* A cloud brain: --cloud anthropic|openai|openrouter (or --cloud https://ADDRESS/v1). The key is always typed, hidden;
  it is tried with one short question before anything is saved, and only the brain goes to the cloud (voice, hearing,
  search and everything else stay in your home: network.models_lan_only only opens model calls).
* config.json keeps its owner and permissions; a backup is made first (config.backup-model-<time>.json).
"""
import getpass
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import hub_home  # noqa: E402
import languard  # noqa: E402
from setup_keys import save  # noqa: E402

EVERYDAY = "network"
NOT_A_KEY = ("", "none", "PUT-YOUR-KEY-HERE")
# The example brains in the template (deploy/config.hub.json): "id": the address it ships with. A brain is only
# offered for removal while it still has that address, so one you have pointed at your own machine is never touched.
# 2.0.3: the template's addresses are 192.0.2.x, which belong to nobody. Up to 2.0.2 they were 192.168.1.x, so an install made
# before that still counts as "the template's" by its exact old address.
# "170hx" is what the second example was called up to 2.2.0.
def _both(tail):
    return ("http://192.0.2." + tail, "http://192.168.1." + tail)


EXAMPLES = {"second": _both("209:4000/v1"), "170hx": _both("209:4000/v1"), "studio": _both("209:4000/v1"), "gemma4": _both("6:8001/v1")}
EXAMPLE_SPEECH = _both("6:8881")                    # profiles.<name>.voice.url and .hearing.url in the template
EXAMPLE_SEARCH = _both("208:8888")                  # web.searxng_url in the template
EXAMPLE_REFLEX = _both("6:8002/v1")                 # reflex.url in the template


def clean_url(text):
    """What people type ('192.168.1.50:8000', 'http://box:11434/', '.../v1/models') -> 'http://host:port/v1'."""
    u = (text or "").strip().rstrip("/")
    if not u:
        return ""
    if "://" not in u:
        u = "http://" + u
    for tail in ("/chat/completions", "/models"):
        if u.endswith(tail):
            u = u[:-len(tail)]
    if not u.rstrip("/").endswith("/v1"):
        u = u.rstrip("/") + "/v1"
    return u


def call(url, key, body=None, timeout=20):
    headers = {"Content-Type": "application/json"}
    if key not in NOT_A_KEY:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with languard.open_lan(req, timeout, reason="setup_model: try the model server you typed") as r:
        return json.loads(r.read() or b"null")


def why(e, url=""):
    """One plain line for whatever went wrong."""
    if isinstance(e, languard.NotLocal):
        return ("that address is not on your home network. For a cloud service with an API key, run this again "
                "and choose it (or: --cloud anthropic|openai|openrouter|https://...)")
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return f"the server refused the key (HTTP {e.code})"
        if e.code == 404:
            return "something answers there, but not as a model server (HTTP 404): check the port"
        return f"the server answered HTTP {e.code}"
    if isinstance(e, (urllib.error.URLError, OSError)):
        walled = hub_home.walled_off(e, url)
        if walled:
            return walled
        return f"nothing answered there ({getattr(e, 'reason', e)}): check the address, the port, and that the server is running"
    return f"the answer could not be read ({type(e).__name__})"


def models_at(url, key):
    data = call(url + "/models", key, timeout=8)
    rows = data.get("data") if isinstance(data, dict) else data
    return [str(m.get("id")) for m in (rows or []) if isinstance(m, dict) and m.get("id")]


def try_it(url, key, model, extra):
    """One short question. Returns (answered, extra_body to keep, a line to print)."""
    body = {"model": model, "messages": [{"role": "user", "content": "Reply with the single word: ready"}], "max_tokens": 64}
    tries = [extra, {}] if extra else [{}]
    last = ""
    for ex in tries:
        try:
            out = call(url + "/chat/completions", key, dict(body, **ex), timeout=120)
            msg = ((out.get("choices") or [{}])[0].get("message") or {})
            said = (msg.get("content") or msg.get("reasoning_content") or "").strip()
            return True, ex, f"it answered: {said[:60] or '(an empty answer)'}"
        except Exception as e:  # noqa: BLE001  (every failure becomes one plain line)
            last = why(e, url)
    return False, extra, last


# ---------------------------------------------------------------- a cloud brain with an API key (1.24.0)
CLOUDS = {   # name: (shown as, base url, request shape, where the key comes from)
    "anthropic": ("Anthropic (Claude)", "https://api.anthropic.com/v1", "anthropic", "console.anthropic.com -> API keys"),
    "openai": ("OpenAI", "https://api.openai.com/v1", "openai", "platform.openai.com -> API keys"),
    "openrouter": ("OpenRouter (many companies' models, one key)", "https://openrouter.ai/api/v1", "openai",
                   "openrouter.ai -> Keys"),
}


def cloud_call(url, key, api, body=None, timeout=60):
    headers = {"Content-Type": "application/json"}
    if api == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    else:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with languard.open_cloud(req, timeout, reason="cloud: setup_model tries the brain you chose") as r:
        return json.loads(r.read() or b"null")


def cloud_why(e):
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return f"the service refused the key (HTTP {e.code}): check it was copied whole"
        if e.code == 402:
            return "the account has no credit yet (HTTP 402): add some on the service's billing page"
        if e.code == 404:
            return "the service doesn't know that model (HTTP 404)"
        if e.code == 429:
            return "the service says too many requests or no credit (HTTP 429)"
        return f"the service answered HTTP {e.code}"
    if isinstance(e, languard.NotLocal):
        return f"that address can't be used: {e}"
    if isinstance(e, (urllib.error.URLError, OSError)):
        return f"the service could not be reached ({getattr(e, 'reason', e)})"
    return f"the answer could not be read ({type(e).__name__})"


def cloud_models(url, key, api):
    data = cloud_call(url + "/models", key, api, timeout=20)
    rows = data.get("data") if isinstance(data, dict) else data
    return [str(m.get("id")) for m in (rows or []) if isinstance(m, dict) and m.get("id")]


def cloud_try(url, key, api, model):
    q = [{"role": "user", "content": "Reply with the single word: ready"}]
    try:
        if api == "anthropic":
            out = cloud_call(url + "/messages", key, api, {"model": model, "max_tokens": 64, "messages": q}, timeout=90)
            said = "".join(b.get("text", "") for b in (out.get("content") or []) if isinstance(b, dict))
        else:
            try:
                out = cloud_call(url + "/chat/completions", key, api, {"model": model, "max_tokens": 64, "messages": q}, timeout=90)
            except urllib.error.HTTPError as e:                # some newer models want the same limit under another name (brainstream.learn)
                if e.code not in (400, 422) or b"max_completion_tokens" not in e.read():
                    raise
                out = cloud_call(url + "/chat/completions", key, api, {"model": model, "max_completion_tokens": 400, "messages": q}, timeout=90)
            said = (((out.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
        return True, f"it answered: {said.strip()[:60] or '(an empty answer)'}"
    except Exception as e:  # noqa: BLE001
        return False, cloud_why(e)


def pick_model(names, wanted=""):
    """A number, a name, or (for a long list like OpenRouter's) part of a name to narrow it."""
    shown = names
    while True:
        if wanted:
            got, wanted = wanted, ""
        else:
            for i, n in enumerate(shown[:40], 1):
                print(f"      {i:2}. {n}")
            if len(shown) > 40:
                print(f"      ... and {len(shown) - 40} more: type part of a name to narrow the list")
            got = ask("Which one? A number, the model's name, or part of it" if shown else "The model's name")
        if not got:
            return ""
        if got.isdigit() and 1 <= int(got) <= min(len(shown), 40):
            return shown[int(got) - 1]
        if got in names or not names:
            return got
        narrowed = [n for n in names if got.lower() in n.lower()]
        if len(narrowed) == 1:
            return narrowed[0]
        if not narrowed:
            print(f"    nothing matches {got!r}")
            continue
        shown = narrowed


def main_cloud(cfg, path, which, wanted_model, quiet):
    if which in CLOUDS:
        shown, url, api, where = CLOUDS[which]
    else:
        url = which.strip().rstrip("/")
        if not url.startswith("https://"):
            raise SystemExit("a cloud service's address must start with https://")
        shown, api, where = url.split("/")[2], "openai", "the service's own page"
        if not url.endswith("/v1") and "/v1" not in url:
            url += "/v1"
    print(f"Jarvis's everyday brain: {shown}, with your API key ({where}).")
    print("    Only the brain is in the cloud: what you ask and the notes it needs to answer go there. Voice, hearing,")
    print("    search, your notes and everything else stay in your home.")
    key = ask("The API key (hidden)", secret=True)
    if not key:
        print("Nothing changed.")
        return 0
    try:
        names = cloud_models(url, key, api)
    except Exception as e:  # noqa: BLE001
        print(f"    {cloud_why(e)}")
        if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403):
            print("Nothing changed.")
            return 1
        names = []
    if names:
        print(f"    The key works. {len(names)} model(s) to choose from:")
    model = wanted_model if (quiet or wanted_model in names) else pick_model(names, wanted_model)
    if not model:
        print("Nothing changed.")
        return 0
    print(f"    Asking {model} one short question...")
    ok, line = cloud_try(url, key, api, model)
    print(f"    {line}")
    if not ok and (quiet or ask("It did not answer. Save it anyway? [y/N]").lower() not in ("y", "yes")):
        print("Nothing changed.")
        return 1
    brain = {"label": f"{model} ({shown.split(' (')[0]})", "base_url": url, "model": model, "api_key": key, "timeout": 120}
    if api == "anthropic":
        brain["api"] = "anthropic"
    cfg.setdefault("brains", {})[EVERYDAY] = brain
    net = cfg.setdefault("network", {})
    if net.get("models_lan_only", True) is not False:
        net["models_lan_only"] = False
        print("    Cloud brains are now allowed (network.models_lan_only: false). Speech and search stay at home.")
    for line in the_rest(cfg, quiet, quiet):
        print(f"    {line}")
    backup = save(path, cfg, tag="model")
    print(f"Saved: Jarvis's everyday brain is {model} at {shown.split(' (')[0]}")
    print(f"Backup of the previous config: {os.path.basename(backup)}")
    print("Restart Jarvis to use it: sudo systemctl restart knowledge-galaxy")
    return 0


def ask(prompt, secret=False):
    try:
        return (getpass.getpass if secret else input)(f"    {prompt}: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        raise SystemExit("stopped; nothing was changed")


def examples_left(cfg):
    brains = cfg.get("brains") or {}
    return [b for b, url in EXAMPLES.items() if (brains.get(b) or {}).get("base_url") in url]


def tidy(cfg, names):
    """Take the named example brains out, and every nickname or list that points at them."""
    for b in names:
        cfg["brains"].pop(b, None)
    al = cfg.get("brain_aliases")
    if isinstance(al, dict):
        for k in [k for k, v in al.items() if v in names]:
            al.pop(k)
    vis = (cfg.get("vision") or {}).get("brains")
    if isinstance(vis, list):
        cfg["vision"]["brains"] = [b for b in vis if b not in names]


def speech_left(cfg):
    """(profile, 'voice' or 'hearing') for every speech address that is still the template's."""
    out = []
    for name, prof in (cfg.get("profiles") or {}).items():
        for part in ("voice", "hearing"):
            if isinstance(prof, dict) and isinstance(prof.get(part), dict) and prof[part].get("url") in EXAMPLE_SPEECH:
                out.append((name, part))
    return out


def search_left(cfg):
    w = cfg.get("web") or {}
    return w.get("enabled") is not False and w.get("searxng_url") in EXAMPLE_SEARCH


def search_answers(url):
    """True when a SearXNG at this address answers a search in JSON."""
    req = urllib.request.Request(url.rstrip("/") + "/search?q=test&format=json")
    with languard.open_lan(req, 10, reason="setup_model: try the SearXNG you typed") as r:
        return isinstance(json.loads(r.read() or b"null").get("results"), list)


def the_rest(cfg, yes_to_all, quiet):
    """The template's other example addresses: brains, speech, web search. Returns the lines to print."""
    said = []

    def yes(question):
        return yes_to_all or (not quiet and ask(question + " [Y/n]").lower() in ("", "y", "yes"))

    gone = examples_left(cfg)
    if gone and yes(f"The template's example brains ({', '.join(gone)}) point at machines that are not yours. Remove them?"):
        tidy(cfg, gone)
        said.append(f"removed the example brains: {', '.join(gone)}")
    speech = speech_left(cfg)
    if speech and yes("The template's speech server is not yours either. Switch speech off for now? "
                      "(The page then talks with the browser's own voice; deploy/MODELS.md has how to add your own.)"):
        for name, part in speech:
            cfg["profiles"][name][part]["url"] = ""
        said.append("speech: off until you set a speech server (the browser's own voice is used)")
    reflex = cfg.get("reflex") or {}
    if reflex.get("url") in EXAMPLE_REFLEX and yes("The template's reflex server (a small fast helper model, optional) is not "
                                                   "yours either. Switch it off for now?"):
        cfg["reflex"]["url"] = ""
        said.append("reflex: off until you set a small model for it (deploy/MODELS.md); nothing else needs it")
    if search_left(cfg) and "--search-later" not in sys.argv:
        said += web_search(cfg, not yes_to_all and not quiet, yes_to_all or not quiet)
    return said


def web_search(cfg, asking, off):
    """The address of somebody's own SearXNG, tried before it is kept. None given (off): the example address is taken out, so nothing goes there."""
    said = []
    url = ""
    while asking:
        url = ask("Web search: the address of your SearXNG, e.g. 192.168.1.50:8888 (Enter: none)")
        if not url:
            break
        url = (url if "://" in url else "http://" + url).rstrip("/")
        try:
            if search_answers(url):
                break
            print("    it answered, but not with search results")
        except Exception as e:  # noqa: BLE001
            print(f"    {url}: {why(e)}" + ("" if not isinstance(e, urllib.error.HTTPError) or e.code != 403 else
                                          " (SearXNG needs `json` under search.formats in its settings.yml)"))
        url = ""
    if url:
        cfg.setdefault("web", {}).update(enabled=True, searxng_url=url)
        said.append(f"web search: your SearXNG at {url}")
    elif off:
        cfg.setdefault("web", {})["searxng_url"] = ""             # 2.5.2: only the search is off; the forecast and a page somebody names need none
        said.append("web search: off for now; the weather works without it (later: sudo ./deploy/install.sh --with-search, or Settings, Connections, Web search)")
    return said


def now_at(brain):
    url = str(brain.get("base_url") or "")
    if not url or "//192.0.2." in url:                 # the template's example, which was never a brain
        return "none yet"
    return f"{brain.get('model') or '(no model)'} at {url}"


def main():
    args = sys.argv[1:]

    def opt(name):
        return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else ""

    quiet = "--yes" in args
    path = os.environ.get("JARVIS_CONFIG") or hub_home.kept("config.json")
    cfg = json.load(open(path, encoding="utf-8"))
    brain = dict((cfg.get("brains") or {}).get(EVERYDAY) or {})
    if not quiet and not sys.stdin.isatty():
        raise SystemExit("setup_model.py needs a terminal to type into (or: --url ADDRESS --model NAME --yes)")

    if opt("--search"):                                # 2.4.2: only web search, from the installer's own question: ask, or off
        for line in web_search(cfg, opt("--search") == "ask", True):
            print(f"    {line}")
        save(path, cfg, tag="model")
        return 0
    if opt("--cloud"):
        return main_cloud(cfg, path, opt("--cloud"), opt("--model"), quiet)
    if not quiet and not opt("--url"):
        print(f"Jarvis's everyday brain now: {now_at(brain)}\n")
        print("    Where should it think?")
        print("      1) A model server in your home (llama.cpp, Ollama, vLLM, LM Studio, oMLX, LiteLLM, ...)")
        for i, (name, (shown, _u, _a, where)) in enumerate(CLOUDS.items(), 2):
            print(f"      {i}) {shown}: an API key from {where.split(' ->')[0]}")
        print(f"      {len(CLOUDS) + 2}) Another OpenAI-style cloud service (its https address and a key)")
        got = ask("Choose a number [1]") or "1"
        names_ = list(CLOUDS)
        if got.isdigit() and 2 <= int(got) <= len(CLOUDS) + 1:
            return main_cloud(cfg, path, names_[int(got) - 2], "", quiet)
        if got == str(len(CLOUDS) + 2):
            return main_cloud(cfg, path, ask("Its address, e.g. https://api.example.com/v1"), "", quiet)
    print("Jarvis's everyday brain: a model server on your home network.")
    print(f"Now: {now_at(brain)}\n")
    key = brain.get("api_key") or "none"
    url, names = clean_url(opt("--url")), []
    while True:
        if not url:
            url = clean_url(ask("Address of your model server, e.g. 192.168.1.50:8000 or 192.168.1.50:11434 for Ollama (Enter to stop)"))
            if not url:
                print("Nothing changed.")
                return 0
        try:
            names = models_at(url, key)
            break
        except Exception as e:  # noqa: BLE001
            print(f"    {url}: {why(e)}")
            if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403) and not quiet:
                key = ask("The server's key (hidden; Enter if it has none)", secret=True) or "none"
                continue
            if quiet:
                return 1
            url = ""
    print(f"    {url} answers." + (f" It has {len(names)} model(s):" if names else " It did not list its models."))
    for i, n in enumerate(names[:40], 1):
        print(f"      {i:2}. {n}")

    model = opt("--model")
    while not model:
        if len(names) == 1:
            model = names[0]
            print(f"    Using the only one: {model}")
            break
        got = ask("Which one? A number, or the model's name" if names else "The model's name, as the server knows it")
        if not got:
            print("Nothing changed.")
            return 0
        model = names[int(got) - 1] if got.isdigit() and 1 <= int(got) <= len(names) else ("" if got.isdigit() else got)
    if names and model not in names:
        print(f"    note: the server did not list a model called {model}")

    print("    Asking it one short question (a model that is not loaded yet can take a minute)...")
    ok, extra, line = try_it(url, key, model, brain.get("extra_body") or {})
    print(f"    {line}")
    if not ok:
        if quiet or ask("It did not answer. Save it anyway? [y/N]").lower() not in ("y", "yes"):
            print("Nothing changed.")
            return 1

    host = url.split("://", 1)[1].split("/", 1)[0]
    brain.update({"label": f"{model} ({host})", "base_url": url, "model": model, "api_key": key})
    if extra:
        brain["extra_body"] = extra
    else:
        brain.pop("extra_body", None)
    cfg.setdefault("brains", {})[EVERYDAY] = brain

    for line in the_rest(cfg, "--tidy" in args, quiet):
        print(f"    {line}")
    backup = save(path, cfg, tag="model")
    print(f"Saved: Jarvis's everyday brain is {model} at {url}")
    print(f"Backup of the previous config: {os.path.basename(backup)}")
    print("Restart Jarvis to use it: sudo systemctl restart knowledge-galaxy")
    return 0


if __name__ == "__main__":
    import name_link
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or hub_home.kept("config.json"))      # its lines use the household's name for its assistant
    sys.exit(main())
