#!/usr/bin/env python3
"""Section AV: the Camera (film_link.py, viewer/v8/film.js) with a picture program and a video program that are played by this file. Nothing is rendered and nothing is sent anywhere.
With Playwright the card and the player are tried in a real browser.

    python3 tests/test_section_av.py
"""
import base64
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-av-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import film_link as film  # noqa: E402
import film_makers as makers  # noqa: E402
import hub_settings  # noqa: E402
import lab_link as lab  # noqa: E402
import name_link  # noqa: E402
import stage_brain  # noqa: E402
import tools  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:600]})" if detail and not ok else ""))


def until(what, secs=8):
    end = time.time() + secs
    while time.time() < end:
        if what():
            return True
        time.sleep(.01)
    return False


PNG, MP4 = b"\x89PNG\r\n\x1a\n" + b"picture" * 40, b"\0\0\0\x18ftypisom" + b"film" * 900
SEEN, STATE = [], {"still": "completed", "film": "done", "busy": [], "is": ""}
FILES = {"UNETLoader": ("unet_name", ["song.safetensors", "minimax_h3_ref2va.safetensors", "minimax_h3_fl2va_int8.safetensors"]), "CLIPLoader": ("clip_name", ["t5.safetensors", "qwen3vl_minimax_h3.safetensors"]),
         "VAELoader": ("vae_name", ["minimax_h3_audio_vae.safetensors", "minimax_h3_video_vae.safetensors"]), "LoraLoaderModelOnly": ("lora_name", ["minimax_h3_fl2v_turbo.safetensors"]), "CheckpointLoaderSimple": ("ckpt_name", ["dream.safetensors", "real.safetensors"])}


class Programs(BaseHTTPRequestHandler):
    """InvokeAI and ComfyUI in one."""
    def log_message(self, *a):
        pass

    def out(self, d, code=200):
        b = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def do_PUT(self):
        SEEN.append(("PUT", self.path, self.body()))
        STATE["still"] = "canceled"
        self.out({})

    def do_GET(self):
        p = urllib.parse.urlsplit(self.path).path
        SEEN.append(("GET", self.path, None))
        if p == "/api/v2/models/":
            return self.out({"models": [{"type": "vae", "base": "flux2", "name": "v"}, *({"type": "main", "base": b, "format": f, "name": n, "key": "k", "hash": "h"} for b, f, n in (("sdxl", "diffusers", "Jugger XL"), ("flux2", "gguf_quantized", "Klein small"), ("flux2", "diffusers", "Klein"), ("qwen-image", "diffusers", "Qwen Image")))]})
        if p == "/api/v1/app/version" and STATE["is"] == "invoke":
            return self.out({"version": "7.0.0"})
        if p == "/system_stats" and STATE["is"] == "comfyui":
            return self.out({"system": {}, "devices": []})
        if p == "/v1/models" and STATE["is"] == "openai":
            return self.out({"data": [{"id": "pics"}]})
        if STATE["is"] == "door":
            self.send_response(302)
            self.send_header("Location", "https://sign-in.home/")
            self.end_headers()
            return None
        if p.startswith("/object_info/"):
            k = p.split("/")[-1]
            field, names = FILES[k]
            return self.out({k: {"input": {"required": {field: [names]}}}})
        if p == "/object_info":
            return self.out({"KSampler": {}, "SaveVideo": {}, "LoadImage": {}})
        if p == "/api/v1/queue/default/i/7":
            return self.out({"status": STATE["still"], "error_message": "out of memory", "session": {"results": {"a": {"value": 1}, "v": {"image": {"image_name": "one.png"}}}}})
        if p == "/api/v1/images/i/one.png/full":
            return self.out(PNG)
        if p == "/history/job1":
            if STATE["film"] == "run":
                return self.out({})
            if STATE["film"] == "bad":
                return self.out({"job1": {"outputs": {}, "status": {"messages": [["execution_error", {"exception_message": "no memory left"}]]}}})
            return self.out({"job1": {"outputs": {"save": {"images": [{"filename": "a_00001_.mp4", "subfolder": "hearth", "type": "output"}]}}}})
        if p == "/queue":
            return self.out({"queue_running": [[0, x] for x in (["job1"] if STATE["film"] == "run" and not STATE["busy"] else STATE["busy"])], "queue_pending": [[1, "job1"]] if STATE["busy"] else []})
        if p == "/view":
            return self.out(MP4)
        return self.out({"error": "?"}, 404)

    def do_POST(self):
        b = self.body()
        SEEN.append(("POST", self.path, b))
        if self.path == "/api/v1/queue/default/enqueue_batch":
            return self.out({"item_ids": [7], "enqueued": 1})
        if self.path == "/v1/images/generations":
            return self.out({"data": [{"b64_json": base64.b64encode(PNG).decode()}]})
        if self.path == "/upload/image":
            return self.out({"name": "still.png", "subfolder": "", "type": "input"})
        if self.path == "/prompt":
            return self.out({"prompt_id": "job1"})
        STATE["film"] = "bad"
        return self.out(b"")


web = ThreadingHTTPServer(("127.0.0.1", 0), Programs)
threading.Thread(target=web.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{web.server_port}"
SHOTS, ASKED = [], []
SHOT = """#title Black Hole
#say Here is the edge of what light can escape, sir.
#still A black hole seen from close by, a perfectly black disc in the middle of the frame, wrapped in a thin blazing ring and a vast disc of glowing gas. No text, no watermark.
#motion The camera pushes in slowly while the glowing gas turns round the black disc, faster on the inside.
"""


def brain(build, system, messages, most, effort="low", on_text=None, stop=None, **_):
    ASKED.append((system, messages[0]["content"]))
    t = SHOTS.pop(0) if SHOTS else SHOT
    on_text(t)
    build.brain_label = "Test brain"
    return {"text": t, "stop": "end_turn", "error": None, "usage": {}}


tools.DATA = os.path.join(WORK, "data")
stage_brain.ask = brain
CFG = {"brains": {"x": {"base_url": "http://127.0.0.1:9/v1", "model": "m"}}, "brain": "x"}
stage_brain.CTX["cfg"] = lab.CTX["cfg"] = CFG
stage_brain.usual = lambda cfg=None, person=None: ("x", CFG["brains"]["x"], None)
makers.PAUSE = .03
film.boot(CFG)


class Browser:
    def __init__(self, method, path, body=None, headers=None):
        self.code, self.data, self.head, self.headers = 200, b"", [], headers or {}
        self.taken = film.handle(self, method, path, body)

    def _json(self, d, code=200):
        self.data, self.code = d, code

    def send_response(self, code):
        self.code = code

    def send_header(self, k, v):
        self.head.append((k, v))

    def end_headers(self):
        pass

    @property
    def wfile(self):
        me = self

        class W:
            @staticmethod
            def write(b):
                me.data = b
        return W


post = lambda path, **b: Browser("POST", "/film/" + path, b).data             # noqa: E731
get = lambda path, **h: Browser("GET", "/film/" + path, headers=h)            # noqa: E731
state = lambda i: get("film/" + i).data                                       # noqa: E731

check("without the two programs there is no Camera, and it says so", get("shelf").data == {"films": [], "ready": False, "doing": []} and "isn't connected" in post("new", q="a black hole")["error"])
CFG["film"] = {"picture": {"kind": "invoke", "url": URL, "model": "Klein"}, "video": {"kind": "comfyui", "url": URL + "/"}, "normal": {"minutes": 9}}
check("with them there is", get("shelf").data["ready"] and film.ready(CFG))
i = post("new", q="a black hole")["id"]
check("a film is made", until(lambda: state(i)["status"] == "live"), state(i))
d = state(i)
check("with a title, a line and the still", d["title"] == "Black Hole" and d["say"].startswith("Here is the edge") and d["still"] and get("shot/" + i).data == PNG, d)
order = [p.split("?")[0] for m, p, _ in SEEN if m == "POST" or "/full" in p or p.startswith("/view")]
check("in this order: the still, then the film from it", order == ["/api/v1/queue/default/enqueue_batch", "/api/v1/images/i/one.png/full", "/upload/image", "/prompt", "/view"], order)
g = json.loads(next(b for m, p, b in SEEN if p.endswith("enqueue_batch")))["batch"]["graph"]
check("the still is asked for in the words of the shot", g["nodes"]["t"]["prompt"].startswith("A black hole seen") and (g["nodes"]["d"]["width"], g["nodes"]["d"]["height"], g["nodes"]["d"]["num_steps"]) == (1344, 768, 35) and len(g["edges"]) == 8, g["nodes"])
up = next(b for m, p, b in SEEN if p == "/upload/image")
p = json.loads(next(b for m, q, b in SEEN if q == "/prompt"))["prompt"]
check("exactly that still is the first frame", PNG in up and p["img"]["inputs"]["image"] == "still.png" and p["go"]["inputs"]["first_frame"] == ["fit", 0])
check("ten seconds in four steps", p["go"]["inputs"]["length"] == 243 and p["steps"]["inputs"]["steps"] == 4 and p["go"]["inputs"]["prompt"].startswith("The camera pushes"), p["go"])
check("the files of the model are found by themselves", (p["net"]["inputs"]["unet_name"], p["vae"]["inputs"]["vae_name"], p["clip"]["inputs"]["clip_name"]) == ("minimax_h3_fl2va_int8.safetensors", "minimax_h3_video_vae.safetensors", "qwen3vl_minimax_h3.safetensors") and p["guide"]["inputs"]["model"] == ["turbo", 0])
check("every wire of the plan leads to something", all(v[0] in p for n in p.values() for v in n["inputs"].values() if isinstance(v, list)))
r = get("play/" + i, Range="bytes=0-9")
check("the film can be played and wound", r.code == 206 and r.data == MP4[:10] and get("play/" + i).data == MP4)
check("it is on the shelf", [(x["title"], x["shot"]) for x in get("shelf").data["films"]] == [("Black Hole", True)])
SEEN.clear()
j = post("new", q="a wave", level="best", tall=True)["id"]
until(lambda: state(j)["status"] == "live")
p = json.loads(next(b for m, q, b in SEEN if q == "/prompt"))["prompt"]
check("upright and in the best quality", (p["go"]["inputs"]["width"], p["go"]["inputs"]["height"], p["steps"]["inputs"]["steps"]) == (768, 1344, 20))
SEEN.clear()
j2 = post("new", q="a wave", level="quick")["id"]
check("how long the first one takes nobody knows yet", state(j2)["minutes"] is None, state(j2))
until(lambda: state(j2)["status"] == "live")
next_ = film.Film(q="x", level="quick"); was = film.lab_link.find(j2, film.Film); was.secs = 400; was.save()      # noqa: E702
check("the next one is said to take as long as the last one did here", next_.minutes() == 7, next_.minutes())
p = json.loads(next(b for m, q, b in SEEN if q == "/prompt"))["prompt"]
check("a quick one is five seconds", p["go"]["inputs"]["length"] == 124 and p["steps"]["inputs"]["steps"] == 4)
SEEN.clear()
SHOTS.append("#no A real person.")
k = post("new", q="the president dancing")["id"]
check("what must not be filmed costs nothing", until(lambda: state(k)["status"] == "error") and "A real person" in state(k)["message"] and not SEEN, (state(k), SEEN))
STATE["film"] = "run"
a, b = post("new", q="one")["id"], post("new", q="two")["id"]
check("one at a time", until(lambda: "filming" in (state(a)["status"], state(b)["status"])) and sorted((state(a)["status"], state(b)["status"])) == ["filming", "writing"], (state(a), state(b)))
first, second = (a, b) if state(a)["status"] == "filming" else (b, a)
check("and the second one waits", until(lambda: state(second)["queued"]))
STATE["busy"] = ["riley"]
check("somebody else's work goes first", until(lambda: state(first)["queued"]))
SEEN.clear()
post(f"film/{first}/stop")
check("stopping takes only our job out of the queue", until(lambda: state(first)["status"] == "error") and any(q == "/queue" and b"job1" in (x or b"") for m, q, x in SEEN if m == "POST") and not any(q == "/interrupt" for m, q, x in SEEN), SEEN)
check("and leaves nothing behind", not [f for f in os.listdir(film.Film.place()) if f.startswith(first)])
STATE["busy"], STATE["film"] = [], "bad"
check("when the video program can't, one hears why", until(lambda: state(second)["status"] == "error") and "no memory left" in state(second)["message"], state(second))
STATE["film"], STATE["still"] = "done", "failed"
k = post("new", q="x")["id"]
check("the same with the picture program", until(lambda: state(k)["status"] == "error") and "out of memory" in state(k)["message"], state(k))
STATE["still"] = "completed"
CFG["film"]["picture"]["url"] = "http://127.0.0.1:9"
k = post("new", q="x")["id"]
check("a program that isn't running", until(lambda: state(k)["status"] == "error") and "doesn't answer" in state(k)["message"], state(k))
CFG["film"]["picture"]["url"] = "http://8.8.8.8"
k = post("new", q="x")["id"]
check("nothing outside the house is asked", until(lambda: state(k)["status"] == "error") and "home network" in state(k)["message"], state(k))
CFG["film"]["picture"]["url"] = URL
check("one can't talk to a film, and other addresses aren't ours", Browser("POST", f"/film/film/{i}/say", {"text": "x"}).taken is False and Browser("GET", "/films/x").taken is False and get("play/../config.json").code in (200, 404) and get("play/" + "0" * 12).code == 404)
check("deleted is deleted, the film too", post(f"film/{j}/delete")["ok"] and not [f for f in os.listdir(film.Film.place()) if f.startswith(j)])
post(f"film/{j2}/delete")
made = film._t_film(CFG, None, {"subject": "a storm", "quality": "nonsense"})
check("the brain can start one", re.fullmatch(r"/film-open\.html\?id=[a-f0-9]{12}", made["link"]) and "film-open" in open(os.path.join(SRC, "viewer", "v8", "makers.js"), encoding="utf-8").read())
until(lambda: state(made["film"])["status"] == "live")
post(f"film/{made['film']}/delete")

# ================================================================ 2.5.1: "your film is ready"
f = get(f"play/{i}?dl=1")
check("a film can be saved from an ordinary address, under its name", dict(f.head).get("Content-Disposition") == 'attachment; filename="Black Hole.mp4"' and "Content-Disposition" not in dict(get(f"play/{i}").head), f.head)
import types  # noqa: E402
import ready_link  # noqa: E402
POSTS = []
sys.modules["app_link"] = types.SimpleNamespace(offer=lambda who, path, name: {"name": name, "there": os.path.isfile(path)},
    post=lambda cfg, person, text, title="", source="", links=None, downloads=None, **k: POSTS.append((person, text, links, downloads)))
ready_link.boot(CFG); ready_link.EVERY = .05


def asked_for(watch=False, stop=False, person="Sam"):
    POSTS.clear()
    s = lab.find(film._t_film(CFG, person, {"subject": "a storm"})["film"], film.Film)
    s.stop = stop
    until(lambda: (watch and state(s.id)) and False or s.status in ("live", "error"))
    until(lambda: POSTS, .6)
    return s, list(POSTS)


s, got = asked_for()
check("whoever isn't looking is told once, with the link", len(got) == 1 and got[0][0] == "Sam" and got[0][1].startswith("Your film is ready, sir: ") and got[0][2] == [{"href": "/film-open.html?id=" + s.id, "label": "Open the film"}], got)
check("... and the film itself, to save", got[0][3] == [{"name": s.title + ".mp4", "there": True}], got)
READY = s.id
s, got = asked_for(watch=True); post(f"film/{s.id}/delete")
check("whoever has the page open isn't", got == [], got)
STATE["film"] = "bad"
s, got = asked_for()
check("... and when it didn't come off, why", len(got) == 1 and "didn't come off" in got[0][1] and "no memory left" in got[0][1] and not got[0][2], got)
STATE["film"] = "done"
s, got = asked_for(stop=True)
check("what was stopped is not mentioned", got == [], got)
STATE["still"], STATE["film"] = "completed", "done"
s, got = asked_for(person=None); post(f"film/{s.id}/delete")
check("nor what nobody asked for", got == [], got)
ready_link.boot({**CFG, "demo": True})
s, got = asked_for(); post(f"film/{s.id}/delete")
check("nor anything in the public demo", got == [], got)
ready_link.boot(None)
for kind, noun in (("lab", "simulation"), ("bench", "part"), ("workshop", "build")):
    t = types.SimpleNamespace(id="x1", title="Tower", status="live")
    check(f"the link of a {noun} opens a page there is", os.path.isfile(os.path.join(SRC, "viewer", ready_link.words(kind, t)[1][0]["href"].split("?")[0][1:])) and noun in ready_link.words(kind, t)[0])

# ================================================================ whatever program it is
M = {"url": URL}


def fresh(**m):
    makers.KNOWN.clear()
    return {"url": URL, **m}


def one(which, m, *more):
    f = film.Film(q="x")
    f.still, f.motion = "A still.", "It moves."
    SEEN.clear()
    try:
        return makers.make(which, f, m, *more)
    except makers.Trouble as e:
        return str(e)


for kind in ("invoke", "comfyui", "openai"):
    STATE["is"] = kind
    check(f"an address alone is enough: {kind}", makers.what_is(fresh()) == kind and makers.what_is(fresh(kind="auto")) == kind)
STATE["is"] = "door"
try:
    said = makers.what_is(fresh())
except makers.Trouble as e:
    said = str(e)
check("a sign-in page in front of it is named", "asks for a sign-in first" in said, said)
STATE["is"] = "invoke"
for name, loader, steps in (("Jugger XL", "sdxl_model_loader", "steps"), ("qwen", "qwen_image_model_loader", "steps"), ("", "flux2_klein_model_loader", "num_steps")):
    got = one("picture", fresh(model=name))
    g = json.loads(next(b for m, p, b in SEEN if p.endswith("enqueue_batch")))["batch"]["graph"]
    check(f"InvokeAI with {name or 'no model named'}", got == PNG and g["nodes"]["m"]["type"] == loader and g["nodes"]["d"][steps] == 35 and all(e[x]["node_id"] in g["nodes"] for e in g["edges"] for x in ("source", "destination")), (got, g))
check("a model that isn't there: it says which are", "There are: Klein, Qwen Image, Jugger XL" in one("picture", fresh(model="Dreams")), one("picture", fresh(model="Dreams")))
check("InvokeAI makes no films", "can't make films" in one("video", fresh(), PNG))
STATE["is"] = "openai"
check("a program that speaks like OpenAI", one("picture", fresh(api_key="k", url=URL + "/v1")) == PNG and json.loads(SEEN[-1][2])["size"] == "1344x768", SEEN[-1:])
STATE["is"], PNG_OUT = "comfyui", {"3": {"class_type": "KSampler", "inputs": {"seed": "{seed}", "steps": "{steps}", "text": "Photo: {prompt}", "from": ["4", 0], "len": "{frames}", "img": "{image}", "odd": "{what}"}}}
got = one("video", fresh(recipe=PNG_OUT), PNG)
p = json.loads(next(b for m, q, b in SEEN if q == "/prompt"))["prompt"]["3"]["inputs"]
check("a recipe of one's own", got == MP4 and isinstance(p["seed"], int) and p["steps"] == 4 and p["text"] == "Photo: It moves." and p["from"] == ["4", 0] and p["len"] == 243 and p["img"] == "still.png" and p["odd"] == "{what}", p)
with open(os.path.join(WORK, "r.json"), "w") as f_:
    json.dump(PNG_OUT, f_)
check("also from a file", one("video", fresh(recipe=os.path.join(WORK, "r.json")), PNG) == MP4 and "can't read the recipe" in one("video", fresh(recipe="/nowhere.json"), PNG) and "not a workflow" in one("video", fresh(recipe={"nodes": []}), PNG))
one("picture", fresh(model="real"))
p = json.loads(next(b for m, q, b in SEEN if q == "/prompt"))["prompt"]
check("ComfyUI with a checkpoint for pictures", p["net"]["inputs"]["ckpt_name"] == "real.safetensors" and p["yes"]["inputs"]["text"] == "A still.")

# ================================================================ the settings
path = os.path.join(WORK, "config.json")
json.dump({"brains": {}}, open(path, "w"))
v = {i["id"]: i for i in hub_settings.view(json.load(open(path)))}
check("Connections has a place for each", not v["image"]["on"] and [f["key"] for f in v["video"]["fields"]] == ["url", "kind", "model", "recipe"] and v["image"]["fields"][1]["kind"] == "choice" and ["comfyui", "ComfyUI"] in v["image"]["fields"][1]["options"], v["image"])
makers.KNOWN.clear()
ok, said, _ = hub_settings.apply(path, "video", {"url": URL, "kind": "auto", "model": "", "recipe": ""})
check("it is tried before it is saved, and says what it found", ok and said == "ComfyUI answered. It uses minimax_h3_fl2va_int8.safetensors", said)
STATE["is"] = "invoke"
makers.KNOWN.clear()
ok, said, _ = hub_settings.apply(path, "image", {"url": URL, "kind": "auto", "model": "qwen", "key": ""})
c = json.load(open(path))["film"]
check("the same for pictures, without a key", ok and said == "InvokeAI answered. It uses Qwen Image" and c["picture"]["model"] == "qwen" and not c["picture"].get("api_key"), (said, c))
ok, said, _ = hub_settings.apply(path, "video", {"url": URL, "kind": "auto", "model": "", "recipe": ""})
check("the wrong program is refused, and what was there stays", not ok and "that is InvokeAI" in said and json.load(open(path))["film"] == c, said)
check("so is a kind that isn't in the list", hub_settings.apply(path, "video", {"url": URL, "kind": "word", "model": "", "recipe": ""})[:2] == (False, "Kind of program: choose one of the list"))
hub_settings.apply(path, "image", {}, clear=True)
CFG["film"], was = json.load(open(path))["film"], CFG["film"]
check("removed: there is no Camera", get("shelf").data["ready"] is False)
CFG["film"] = was
STATE["is"] = ""

# ================================================================ the page
try:
    from playwright.sync_api import sync_playwright
except Exception:  # noqa: BLE001
    sync_playwright = None
PAGE = """<!doctype html><meta charset="utf-8"><body><script>
window.S = { said: [], asks: [] }; window.__os = { Graph: {} }; window.__jarvisRoutes = [{ name: 'bench:new', re: /never/, handler() {} }];
window.__jarvis = { say: async (t) => { S.said.push(t); }, status() {}, ask: (q) => S.asks.push(q) };
window.taker = (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); return r ? r.name : null; };
window.hearing = async (q) => { const r = __jarvisRoutes.find((x) => x.re.test(q)); if (r) await r.handler(q); return r ? r.name : null; };
</script><script type="module" src="/v8/film.js"></script>"""
TAKES = ["show me a cinematic volcano", "Jarvis, make me a cinematic shot of a storm over the ocean", "film a wave breaking on a cliff in the best quality".replace("film a", "make a film of a"), "give me a quick cinematic aurora", "create a vertical cinematic video of a rocket launch"]
LEAVES = ["make me a cinematic website", "show me a cinematic ad for my bakery", "what films are on tonight", "play some music", "film the kids", "turn on cinematic lights", "show me my calendar", "make it cinematic"]


def route(r):
    path = r.request.url.split("hub.test", 1)[1].split("?")[0]
    if path == "/":
        return r.fulfill(content_type="text/html", body=PAGE)
    if path == "/film-open.html":
        return r.fulfill(content_type="text/html", body=open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read())
    if path.startswith("/v8/"):
        return r.fulfill(content_type="text/javascript", body=name_link.page(open(os.path.join(SRC, "viewer", path[1:]), encoding="utf-8").read(), "Jarvis"))
    if path.startswith("/film/"):
        x = Browser(r.request.method, path, json.loads(r.request.post_data or "{}") if r.request.method == "POST" else None)
        return r.fulfill(status=x.code, body=x.data, headers=dict(x.head)) if isinstance(x.data, bytes) else r.fulfill(status=x.code, json=x.data)
    return r.fulfill(status=404, body="")


if sync_playwright:
    with sync_playwright() as p:
        exe = next((x for x in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/google-chrome-stable") if os.path.isfile(x)), None)
        b = p.chromium.launch(args=["--no-sandbox"], executable_path=exe) if exe else p.chromium.launch(args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1200, "height": 720})
        wrong = []
        pg.on("pageerror", lambda e: wrong.append(str(e)[:300]))
        pg.route("**/*", route)
        small = b.new_page(viewport={"width": 390, "height": 780}); small.route("**/*", route)
        small.goto("http://hub.test/film-open.html?id=" + READY); small.wait_for_selector("video")
        box = small.evaluate("(() => { const v = document.querySelector('video').getBoundingClientRect(), l = document.getElementById('line').getBoundingClientRect(); return [v.width, v.bottom <= l.top + 1, l.bottom <= innerHeight + 1, document.getElementById('save').getAttribute('download')]; })()")
        check("a film has a light page of its own, and nothing lies over the picture", box[0] == 390 and box[1] and box[2] and box[3].endswith(".mp4"), box)
        small.goto("http://hub.test/film-open.html?id=nonsense")
        check("... that says when there is nothing", "nothing to open" in small.inner_text("#line"))
        small.close(); post(f"film/{READY}/delete")
        pg.goto("http://hub.test/")
        pg.wait_for_function("__jarvisRoutes.some((r) => r.name === 'film:new') && __film.usable && __film.saved.length === 1")
        ask = lambda q: pg.evaluate("q => taker(q)", q)                       # noqa: E731
        said = lambda: pg.evaluate("S.said.splice(0)")                        # noqa: E731
        hearing = lambda q: pg.evaluate("q => hearing(q)", q)                 # noqa: E731
        check("it takes what can be filmed", all(ask(q) == "film:new" for q in TAKES), [q for q in TAKES if ask(q) != "film:new"])
        check("and nothing else", all(ask(q) is None for q in LEAVES), [(q, ask(q)) for q in LEAVES if ask(q)])
        n = len(ASKED)
        hearing("show me a cinematic black hole"); pg.wait_for_selector("#j-cinema.on video")
        check("a film that is there is played and not made again", len(ASKED) == n and pg.inner_text("#j-cinema h1") == "Black Hole")
        said()
        check("Escape closes it", (pg.keyboard.press("Escape"), pg.wait_for_timeout(100), pg.query_selector("#j-cinema") is None)[2])
        pg.evaluate("window.__lab = { current: { running: true, head: { textContent: 'Double Pendulum' }, controls: [{ kind: 'slider', label: 'Gravity', value: 9.8, unit: 'm/s²' }] } }")
        STATE["film"] = "run"
        took = hearing("make it cinematic")
        pg.wait_for_selector("#j-film li.now:nth-child(3)"); pg.wait_for_selector("#j-film img")
        check("what stands on the stage is filmed as it is", took == "film:this" and ASKED[-1][1] == "The shot: Double Pendulum, as it is just now: Gravity 9.8 m/s²", ASKED[-1][1])
        check("the card says how far it is, and the still is there already", "of about 9 min" in pg.inner_text("#j-film") and "Black Hole" in pg.inner_text("#j-film") and "about 9" in said()[0], pg.inner_text("#j-film"))
        pg.screenshot(path=os.path.join(WORK, "card.png"))
        check("one at a time here too", hearing("show me a cinematic volcano") == "film:new" and "on its way already" in said()[-1])
        check("how long will it take", hearing("how long will it take?") == "film:how" and "more minutes" in said()[-1])
        pg.reload(); pg.wait_for_selector("#j-tray #j-film li.now:nth-child(3)")
        check("after loading the page anew the card is there again", "Black Hole" in pg.inner_text("#j-film"))
        STATE["film"] = "done"
        pg.wait_for_selector("#j-cinema.on", timeout=20000)
        check("when it is ready it begins, and the card goes", pg.query_selector("#j-film") is None and said()[-1].startswith("Here is the edge"))
        hearing("close it")
        STATE["film"] = "run"
        hearing("show me a cinematic volcano"); pg.wait_for_selector("#j-film li.now:nth-child(3)"); said()
        hearing("cancel the film"); pg.wait_for_function("!document.querySelector('#j-film')", timeout=9000)
        check("it can be cancelled", said() == ["I've stopped the film, sir."])
        STATE["film"] = "done"
        hearing("show me my films"); pg.wait_for_selector("#wk-shelf .wk-kept")
        check("the shelf", len(pg.query_selector_all("#wk-shelf .wk-kept")) == 2)
        check("no mistakes on the page", not wrong, wrong)
        b.close()
else:
    check("Playwright isn't here: the page is not tried", True)

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed   (work copy: {WORK})")
sys.exit(0 if all(RESULTS) else 1)
