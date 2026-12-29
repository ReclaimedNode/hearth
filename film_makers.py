#!/usr/bin/env python3
"""The programs that make pictures and films for the Camera (film_link.py), and how each of them is spoken to. Written for this project (2.5.0).

An entry in the settings is an address and, if one likes, the kind of program and a model:

  "film": {"picture": {"url": "http://image.home:9090", "kind": "auto", "model": "", "api_key": ""}, "video": {"url": "http://video.home:8188", "kind": "auto", "model": ""}}

  kind      pictures                                                              films from a picture
  invoke    InvokeAI 7: FLUX.2 Klein and Qwen Image (Diffusers format), SDXL      -
  comfyui   any checkpoint, or a recipe                                           MiniMax-H3, or a recipe
  openai    POST /v1/images/generations (LocalAI, LiteLLM, sd-server ...)         -
  auto      it is asked what it is

A recipe makes ComfyUI do anything else: "recipe" is a workflow as ComfyUI's "Export (API)" writes it, as an object or as the path of a file, with these words where the values belong:
{prompt} {image} {width} {height} {steps} {seconds} {frames} {seed} {name} {model}. A value that is only such a word becomes a number where it is one.

Everything stays on the home network (languard.open_lan). Standard library only: hub_settings.py uses this too, to try what was typed.
"""
import base64
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import languard

PAUSE = 2.0
KINDS = {"auto": "Find out by itself", "invoke": "InvokeAI", "comfyui": "ComfyUI", "openai": "OpenAI style (/v1/images)"}
KNOWN = {}                                             # address -> what it turned out to be
SIGN_IN = "asks for a sign-in first. Give the address of the machine itself, or a name that has no sign-in in front of it"


class Trouble(Exception):
    """Something the user should hear as it is."""


def short(text, most=160):
    return re.sub(r"\s+", " ", str(text or "")).strip()[:most]


def call(m, path, body=None, method=None, wait=30, raw=False, kind="application/json"):
    data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
    head = {"Content-Type": kind} if data is not None else {}
    if m.get("api_key"):
        head["Authorization"] = "Bearer " + str(m["api_key"])
    req = urllib.request.Request(str(m["url"]).rstrip("/") + path, data=data, method=method or ("POST" if data is not None else "GET"), headers=head)
    with languard.open_lan(req, wait, reason="the Camera") as r:
        got = r.read(600 * 1024 * 1024)
    return got if raw else json.loads(got or b"{}")


def reach(m, name, path, *a, **k):
    """call(), with a sentence for the case that it doesn't work."""
    try:
        return call(m, path, *a, **k)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308, 401, 403):
            raise Trouble(f"{name} {SIGN_IN}, sir.") from None
        raise Trouble(f"{name} didn't take that job, sir ({e.code}: {short(e.read(400).decode('utf-8', 'replace'))}).") from None
    except languard.NotLocal as e:
        raise Trouble(f"{name} {SIGN_IN}, sir." if "redirect" in str(e).lower() else f"{name} has to be on the home network, sir.") from None
    except (OSError, ValueError):
        raise Trouble(f"{name} doesn't answer, sir. Its machine may be off or busy with something else.") from None


def what_is(m, name="The program"):
    """-> "invoke", "comfyui" or "openai\""""
    kind = str(m.get("kind") or "auto").lower()
    if kind in KINDS and kind != "auto":
        return kind
    if m["url"] in KNOWN:
        return KNOWN[m["url"]]
    signs, there, door = (("/system_stats", "comfyui", lambda d: "system" in d and "devices" in d), ("/api/v1/app/version", "invoke", lambda d: "version" in d), ("/v1/models", "openai", lambda d: isinstance(d.get("data"), list))), False, False
    for path, what, fits in signs:
        try:
            d = call(openai(m) if what == "openai" else m, path, wait=8)
            there = True
            if isinstance(d, dict) and fits(d):
                KNOWN[m["url"]] = what
                return what
        except urllib.error.HTTPError as e:
            there, door = True, door or e.code in (301, 302, 303, 307, 308, 401, 403)
        except ValueError:                             # an answer, but no JSON: somebody's web page
            there = True
        except languard.NotLocal as e:
            if "redirect" not in str(e).lower():
                raise Trouble(f"{name} has to be on the home network, sir.") from None
            there = door = True                        # sent somewhere else: that is a sign-in
        except OSError:
            break
    if door:
        raise Trouble(f"{name} {SIGN_IN}, sir.")
    raise Trouble(f"I don't know what kind of program is at that address, sir. {name} can be InvokeAI, ComfyUI or one that speaks like OpenAI." if there else f"{name} doesn't answer, sir. Its machine may be off or busy with something else.")


def openai(m):
    return {**m, "url": re.sub(r"/v1$", "", str(m["url"]).rstrip("/"))}


# ================================================================ InvokeAI
FLUX2 = ({"m": {"type": "flux2_klein_model_loader", "max_seq_len": 512}, "t": {"type": "flux2_klein_text_encoder"}, "c": {"type": "collect"}, "d": {"type": "flux2_denoise", "guidance": 4.5, "cfg_scale": 1, "scheduler": "euler"}, "v": {"type": "flux2_vae_decode"}},
         "m.transformer d.transformer, m.vae d.vae, m.vae v.vae, m.qwen3_encoder t.qwen3_encoder, m.max_seq_len t.max_seq_len, t.conditioning c.item, c.collection d.positive_text_conditioning, d.latents v.latents")
QWEN = ({"m": {"type": "qwen_image_model_loader"}, "t": {"type": "qwen_image_text_encoder"}, "n": {"type": "qwen_image_text_encoder", "prompt": "blurry, text, watermark, illustration, cartoon"}, "d": {"type": "qwen_image_denoise", "cfg_scale": 4},
         "v": {"type": "qwen_image_l2i"}},
        "m.transformer d.transformer, m.vae v.vae, m.qwen_vl_encoder t.qwen_vl_encoder, m.qwen_vl_encoder n.qwen_vl_encoder, t.conditioning d.positive_conditioning, n.conditioning d.negative_conditioning, d.latents v.latents")
SDXL = ({"m": {"type": "sdxl_model_loader"}, "t": {"type": "sdxl_compel_prompt"}, "n": {"type": "sdxl_compel_prompt", "prompt": "blurry, text, watermark, illustration, cartoon"}, "x": {"type": "noise", "use_cpu": True},
         "d": {"type": "denoise_latents", "cfg_scale": 6, "scheduler": "dpmpp_2m_k"}, "v": {"type": "l2i"}},
        "m.unet d.unet, m.clip t.clip, m.clip2 t.clip2, m.clip n.clip, m.clip2 n.clip2, m.vae v.vae, t.conditioning d.positive_conditioning, n.conditioning d.negative_conditioning, x.noise d.noise, d.latents v.latents")
PLANS = {"flux2": FLUX2, "qwen-image": QWEN, "sdxl": SDXL}


def invoke_models(m, name):
    all_ = [x for x in reach(m, name, "/api/v2/models/").get("models") or [] if x.get("type") == "main"]
    fits = [x for x in all_ if x.get("base") in PLANS and (x["base"] == "sdxl" or x.get("format") == "diffusers") and "edit" not in str(x.get("name")).lower()]
    return sorted(fits, key=lambda x: list(PLANS).index(x["base"]))


def choose(names, wanted, name):
    """The one that is meant: its exact name, or the only one that has these letters in it; without a wish the first."""
    if not names:
        raise Trouble(f"{name} has no model that I can use, sir.")
    if not wanted:
        return names[0]
    hit = [n for n in names if n == wanted] or [n for n in names if wanted.lower() in n.lower()]
    if not hit:
        raise Trouble(f"{name} has no model called {short(wanted, 60)}, sir. There are: {', '.join(names[:8])}.")
    return hit[0]


def invoke_still(film, m, name):
    models = {x["name"]: x for x in invoke_models(m, name)}
    model = models[choose(list(models), m.get("model"), name)]
    (w, h), (plan, wires) = film.size(), PLANS[model["base"]]
    nodes = {k: {"id": k, "is_intermediate": k != "v", **v} for k, v in plan.items()}
    nodes["m"]["model"] = {k: model[k] for k in ("key", "hash", "name", "base", "type")}
    nodes["t"]["prompt"] = film.still
    if model["base"] == "sdxl":
        nodes["x"].update(seed=film.seed, width=w, height=h)
        nodes["d"].update(steps=film.how()["still"])
        for k in ("t", "n"):
            nodes[k].update(original_width=w, original_height=h, target_width=w, target_height=h)
    else:
        nodes["d"].update({"width": w, "height": h, "seed": film.seed, "num_steps" if model["base"] == "flux2" else "steps": film.how()["still"]})
    ends = lambda x: dict(zip(("node_id", "field"), x.split(".")))                # noqa: E731
    edges = [{"source": ends(a), "destination": ends(b)} for a, b in (x.split() for x in wires.split(", "))]
    r = reach(m, name, "/api/v1/queue/default/enqueue_batch", {"prepend": False, "batch": {"origin": "hearth", "runs": 1, "graph": {"id": "hearth", "nodes": nodes, "edges": edges}}})
    item = (r.get("item_ids") or [None])[0]
    if item is None:
        raise Trouble(f"{name} didn't take that job, sir.")
    end = time.time() + 1800
    while time.time() < end:
        if film.stop:
            reach(m, name, f"/api/v1/queue/default/i/{item}/cancel", b"", method="PUT")
            raise Trouble("Stopped, sir.")
        d = reach(m, name, f"/api/v1/queue/default/i/{item}")
        film.queued = d.get("status") == "pending"
        if d.get("status") == "completed":
            got = next((x["image"]["image_name"] for x in ((d.get("session") or {}).get("results") or {}).values() if isinstance(x.get("image"), dict)), "")
            if re.fullmatch(r"[\w.-]+", got):
                return reach(m, name, f"/api/v1/images/i/{got}/full", raw=True)
            break
        if d.get("status") in ("failed", "canceled"):
            raise Trouble(f"The picture didn't come off, sir: {short(d.get('error_message') or d.get('status'))}")
        time.sleep(PAUSE)
    raise Trouble(f"{name} never finished that picture, sir.")


# ================================================================ ComfyUI
node = lambda kind, **i: {"class_type": kind, "inputs": i}                        # noqa: E731


def choices(m, name, kind, field):
    """What can be chosen in a field of one of ComfyUI's boxes: the files of a model, for example."""
    d = (reach(m, name, "/object_info/" + kind).get(kind) or {}).get("input") or {}
    x = (d.get("required") or {}).get(field) or (d.get("optional") or {}).get(field) or [[]]
    return x[0] if isinstance(x[0], list) else (x[1].get("options") or [] if len(x) > 1 and isinstance(x[1], dict) else [])


def frames(seconds):
    return 17 * round((seconds * 24 - 5) / 17) + 5     # MiniMax-H3 counts in steps of 17, at 24 a second


def h3_files(m, name):
    """The files of MiniMax-H3 as they are called there. turbo may be missing: then it takes more steps."""
    own = m.get("files") if isinstance(m.get("files"), dict) else {}
    nets = [x for x in choices(m, name, "UNETLoader", "unet_name") if "h3" in x.lower() and "fl2v" in x.lower()]
    find = lambda kind, field, *has: next((x for x in choices(m, name, kind, field) if all(h in x.lower() for h in has)), "")      # noqa: E731
    f = {"model": choose(nets, m.get("model"), name), "text": find("CLIPLoader", "clip_name", "h3"), "vae": find("VAELoader", "vae_name", "h3", "video"), "turbo": find("LoraLoaderModelOnly", "lora_name", "h3", "fl2v", "turbo")}
    f.update({k: v for k, v in own.items() if v})
    if not f["text"] or not f["vae"]:
        raise Trouble(f"{name} has MiniMax-H3, but not its text encoder or its video VAE, sir.")
    return f


def h3_plan(film, m, name, picture):
    f, (w, h), how = h3_files(m, name), film.size(), film.how()
    plan = {"net": node("UNETLoader", unet_name=f["model"], weight_dtype="default"), "clip": node("CLIPLoader", clip_name=f["text"], type="minimax", device="cpu"), "vae": node("VAELoader", vae_name=f["vae"]),
            "img": node("LoadImage", image=picture), "fit": node("ImageScale", image=["img", 0], upscale_method="lanczos", width=w, height=h, crop="center"),
            "go": node("MiniMaxH3ImageToVideo", clip=["clip", 0], vae=["vae", 0], prompt=film.motion, width=w, height=h, length=frames(how["seconds"]), first_frame=["fit", 0]),
            "guide": node("BasicGuider", model=["turbo", 0] if f["turbo"] else ["net", 0], conditioning=["go", 0]), "way": node("KSamplerSelect", sampler_name="res_multistep"),
            "steps": node("BasicScheduler", model=["net", 0], scheduler="simple", steps=how["steps"] if f["turbo"] else max(20, how["steps"]), denoise=1), "noise": node("RandomNoise", noise_seed=film.seed),
            "run": node("SamplerCustomAdvanced", noise=["noise", 0], guider=["guide", 0], sampler=["way", 0], sigmas=["steps", 0], latent_image=["go", 1]),
            "pics": node("VAEDecode", samples=["run", 0], vae=["vae", 0]), "film": node("CreateVideo", images=["pics", 0], fps=24, bit_depth=8),
            "save": node("SaveVideo", video=["film", 0], filename_prefix=f"hearth/{film.id}", format="auto", codec="auto")}
    if f["turbo"]:
        plan["turbo"] = node("LoraLoaderModelOnly", model=["net", 0], lora_name=f["turbo"], strength_model=1)
    return plan


def picture_plan(film, m, name):
    """Any checkpoint, the ordinary way."""
    (w, h), model = film.size(), choose(choices(m, name, "CheckpointLoaderSimple", "ckpt_name"), m.get("model"), name)
    return {"net": node("CheckpointLoaderSimple", ckpt_name=model), "yes": node("CLIPTextEncode", clip=["net", 1], text=film.still), "no": node("CLIPTextEncode", clip=["net", 1], text="blurry, text, watermark, illustration, cartoon"),
            "size": node("EmptyLatentImage", width=w, height=h, batch_size=1),
            "run": node("KSampler", model=["net", 0], positive=["yes", 0], negative=["no", 0], latent_image=["size", 0], seed=film.seed, steps=film.how()["still"], cfg=float(m.get("cfg") or 6), sampler_name="dpmpp_2m", scheduler="karras", denoise=1),
            "pic": node("VAEDecode", samples=["run", 0], vae=["net", 2]), "save": node("SaveImage", images=["pic", 0], filename_prefix=f"hearth/{film.id}")}


def recipe(m):
    """The household's own workflow, or None."""
    r = m.get("recipe")
    if isinstance(r, str) and r.strip():
        try:
            with open(r.strip(), encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError) as e:
            raise Trouble(f"I can't read the recipe {short(r, 80)}, sir ({e.__class__.__name__}).") from None
    if not r:
        return None
    if not isinstance(r, dict) or not all(isinstance(n, dict) and n.get("class_type") for n in r.values()):
        raise Trouble("That recipe is not a workflow from ComfyUI's “Export (API)”, sir.")
    return r


def filled(plan, film, m, picture=""):
    (w, h), how = film.size(), film.how()
    v = {"prompt": film.motion if picture else film.still, "image": picture, "width": w, "height": h, "steps": how["steps"] if picture else how["still"], "seconds": how["seconds"], "frames": frames(how["seconds"]), "seed": film.seed,
         "name": f"hearth/{film.id}", "model": m.get("model") or ""}

    def put(x):
        if isinstance(x, dict):
            return {k: put(y) for k, y in x.items()}
        if isinstance(x, list):
            return [put(y) for y in x]
        if isinstance(x, str):
            whole = re.fullmatch(r"\{(\w+)\}", x)
            return v[whole[1]] if whole and whole[1] in v else re.sub(r"\{(\w+)\}", lambda k: str(v.get(k[1], k[0])), x)
        return x
    return put(plan)


def comfy_send(film, m, name, picture):
    """Puts the still there. -> what it is called there"""
    mark = "----" + uuid.uuid4().hex
    body = (f'--{mark}\r\nContent-Disposition: form-data; name="image"; filename="hearth-{film.id}.png"\r\nContent-Type: image/png\r\n\r\n').encode() + picture + (
        f'\r\n--{mark}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n--{mark}--\r\n').encode()
    up = reach(m, name, "/upload/image", body, kind="multipart/form-data; boundary=" + mark, wait=120)
    return "/".join(x for x in (up.get("subfolder"), up.get("name")) if x)


def comfy_run(film, m, name, plan, endings, thing):
    """One job, until it is done. -> the bytes of the first file with one of these endings"""
    job = reach(m, name, "/prompt", {"prompt": plan, "client_id": "hearth"}).get("prompt_id")
    if not job:
        raise Trouble(f"{name} didn't take that job, sir.")
    end, quiet = time.time() + 3 * 3600, 0
    while time.time() < end:
        if film.stop:
            reach(m, name, "/queue", {"delete": [job]}, raw=True)
            running = [x[1] for x in reach(m, name, "/queue").get("queue_running") or []]
            if job in running:                                           # only ours, never somebody else's
                reach(m, name, "/interrupt", {"prompt_id": job}, raw=True)
            raise Trouble("Stopped, sir.")
        try:
            done = call(m, f"/history/{job}").get(job)
            film.queued = not done and job in [x[1] for x in call(m, "/queue").get("queue_pending") or []]
            quiet = 0
        except (OSError, ValueError):                                    # it may be slow to answer while it works
            done, quiet = None, quiet + 1
            if quiet * PAUSE > 300:
                raise Trouble(f"{name} stopped answering in the middle of it, sir.") from None
        if done:
            for out in (done.get("outputs") or {}).values():
                for x in [*(out.get("images") or []), *(out.get("videos") or []), *(out.get("gifs") or [])]:
                    if str(x.get("filename", "")).lower().endswith(endings) and x.get("type") != "temp":
                        return reach(m, name, "/view?" + urllib.parse.urlencode({k: x.get(k) or "" for k in ("filename", "subfolder", "type")}), raw=True, wait=180)
            why = next((x[1].get("exception_message") for x in (done.get("status") or {}).get("messages") or [] if x[0] == "execution_error"), "") or "it was stopped there"
            raise Trouble(f"The {thing} didn't come off, sir: {short(why)}")
        time.sleep(PAUSE)
    raise Trouble(f"{name} never finished that {thing}, sir.")


def comfy_still(film, m, name):
    own = recipe(m)
    return comfy_run(film, m, name, filled(own, film, m) if own else picture_plan(film, m, name), (".png", ".jpg", ".jpeg"), "picture")


def comfy_film(film, m, name, picture):
    own, there = recipe(m), comfy_send(film, m, name, picture)
    return comfy_run(film, m, name, filled(own, film, m, there) if own else h3_plan(film, m, name, there), (".mp4",), "film")


# ================================================================ programs that speak like OpenAI
def openai_still(film, m, name):
    m, (w, h) = openai(m), film.size()
    names = [str(x.get("id")) for x in reach(m, name, "/v1/models").get("data") or []]
    if not m.get("model") and len(names) != 1:
        raise Trouble(f"{name} needs the name of a model in the settings, sir.")
    d = reach(m, name, "/v1/images/generations", {"model": m.get("model") or names[0], "prompt": film.still, "n": 1, "size": f"{w}x{h}", "response_format": "b64_json"}, wait=1200)
    one = (d.get("data") or [{}])[0]
    if one.get("b64_json"):
        return base64.b64decode(one["b64_json"])
    if str(one.get("url") or "").startswith(("http://", "https://")):
        return reach({"url": one["url"]}, name, "", raw=True)
    raise Trouble(f"{name} sent no picture, sir.")


# ================================================================ what the Camera and the settings use
NAMES = {"picture": "The picture program", "video": "The video program"}
MAKERS = {"picture": {"invoke": invoke_still, "comfyui": comfy_still, "openai": openai_still}, "video": {"comfyui": comfy_film}}


def make(which, film, m, *more):
    name, kind = NAMES[which], what_is(m, NAMES[which])
    if kind not in MAKERS[which]:
        raise Trouble(f"{KINDS[kind].split(' (')[0]} can't make {'films' if which == 'video' else 'pictures'} for me, sir.")
    return MAKERS[which][kind](film, m, name, *more)


def look(which, m):
    """Tries an entry without making anything. -> a sentence for the settings page"""
    name, kind = NAMES[which], what_is(m, NAMES[which])
    if kind not in MAKERS[which]:
        raise Trouble(f"that is {KINDS[kind].split(' (')[0]}, and it can't make films for the Camera. ComfyUI can")
    if kind == "invoke":
        model = choose([x["name"] for x in invoke_models(m, name)], m.get("model"), name)
    elif kind == "openai":
        names = [str(x.get("id")) for x in reach(openai(m), name, "/v1/models").get("data") or []]
        model = m.get("model") or (names[0] if len(names) == 1 else "")
        if not model or names and model not in names:
            raise Trouble(f"choose a model. There are: {', '.join(names[:12]) or 'none'}")
    else:
        own = recipe(m)
        if own:
            have = reach(m, name, "/object_info", wait=60)
            lost = sorted({n["class_type"] for n in own.values()} - set(have))
            if lost:
                raise Trouble(f"the recipe needs boxes that this ComfyUI doesn't have: {', '.join(lost[:5])}")
            model = "your own recipe"
        else:
            model = h3_files(m, name)["model"] if which == "video" else choose(choices(m, name, "CheckpointLoaderSimple", "ckpt_name"), m.get("model"), name)
    return f"{KINDS[kind].split(' (')[0]} answered. It uses {short(model, 90)}"
