#!/usr/bin/env python3
"""What a website is made of, told from the marks its parts leave behind. Written for this project. No network: text in, a list out.

A library that was squeezed into one file with everything else has lost its name, but seldom its licence comment, and there are words that only
one library uses. The first gives name and version and is as good as certain; the second gives the name.
"""
import re
import urllib.parse

# name: (a licence comment or a line with the version in it, words that give it away)
LIBRARIES = {
    "Three.js": (r"Three\.js Authors.{0,240}?[=:]\s*[\"'](\d{3})[\"']", r"THREE\.WebGLRenderer|__THREE__"),
    "Babylon.js": (None, r"BABYLON\.Engine|babylonjs"),
    "PixiJS": (r"pixi\.js - v(\d+\.\d+\.\d+)", r"PIXI\.Application"),
    "OGL": (None, r"\bogl\b.{0,30}Renderer"),
    "WebGPU": (None, r"navigator\.gpu\b|GPUBufferUsage|@vertex\s+fn"),
    "Own shaders (GLSL)": (None, r"gl_FragColor|gl_Position|#version 300 es"),
    "postprocessing (pmndrs)": (r"postprocessing v(\d+\.\d+\.\d+)", None),
    "Picture effects (EffectComposer)": (None, r"EffectComposer|RenderPass"),
    "Bloom": (None, r"UnrealBloomPass|BloomEffect|luminosityThreshold"),
    "Depth of field": (None, r"BokehPass|DepthOfFieldEffect|bokehScale|(?:near|far)CoCBuffer"),
    "FXAA": (None, r"FXAAShader|FXAA_|SUBPIXEL_QUALITY"),
    "glTF models": (None, r"GLTFLoader|KHR_materials_|KHR_draco_mesh"),
    "Draco": (None, r"DRACOLoader|draco_decoder|DracoDecoderModule"),
    "KTX2 textures": (None, r"KTX2Loader|basis_transcoder"),
    "Meshopt": (None, r"MeshoptDecoder|EXT_meshopt_compression"),
    "Spline": (None, r"@splinetool|spline\.design"),
    "Rapier": (None, r"@dimforge/rapier|rapier3d"),
    "cannon-es": (None, r"cannon-es|CANNON\.World"),
    "Matter.js": (r"matter-js (\d+\.\d+\.\d+)", r"Matter\.Engine|matter-js"),
    "GSAP": (r"\bGSAP (\d+\.\d+\.\d+)", r"_gsap\b|gsap\.registerPlugin"),
    "ScrollTrigger": (r"ScrollTrigger (\d+\.\d+\.\d+)", r"scrollTrigger|[\"']ScrollTrigger[\"']"),
    "Lenis": (r"\blenis v?(\d+\.\d+\.\d+)", r"lenis-smooth|lenis-stopped"),
    "Locomotive Scroll": (None, r"locomotive-scroll|has-scroll-smooth"),
    "Theatre.js": (None, r"@theatre/(?:core|studio)"),
    "Motion": (None, r"framer-motion|data-framer-appear-id"),
    "Barba": (None, r"@barba/core|barba\.init"),
    "Rive": (None, r"@rive-app|rive\.wasm"),
    "Lottie": (None, r"lottie-web|bodymovin"),
    "Swiper": (r"\bSwiper (\d+\.\d+\.\d+)", r"swiper-wrapper"),
    "Howler": (r"howler\.js v(\d+\.\d+\.\d+)", r"new Howl\("),
    "Tone.js": (None, r"tonejs|Tone\.Transport"),
    "D3": (r"d3js\.org(?:/d3-?\w*/?)? v(\d+\.\d+\.\d+)", None),
    "jQuery": (r"jQuery (?:JavaScript Library )?v(\d+\.\d+\.\d+)", None),
    "Alpine": (None, r"alpine:init|x-transition:enter"),
    "htmx": (None, r"htmx:beforeRequest"),
    "React": (r"@license React.{0,40}?v?(\d+\.\d+\.\d+)", r"@license React|react\.production|__reactFiber"),
    "Next.js": (None, r"__NEXT_DATA__|_next/static"),
    "Vue": (r"\bvue(?:/runtime-\w+)? v(\d+\.\d+\.\d+)", r"@vue/(?:runtime|shared)|__VUE_OPTIONS_API__|__vue_app__"),
    "Angular": (r"ng-version[\"']?[,=]\s*[\"'](\d+\.\d+\.\d+)", r"ɵɵdefineComponent"),
    "Svelte": (None, r"Function called outside component initialization|\bsvelte-[a-z0-9]{6}\b"),
    "Vite": (None, r"__vitePreload|modulepreload-polyfill"),
    "Webpack": (None, r"webpackChunk|__webpack_require__"),
}
LIBRARIES = {name: tuple(rx and re.compile(rx, re.S | (re.I if i == 0 and name in ("Lenis", "Vue") else 0)) for i, rx in enumerate(marks)) for name, marks in LIBRARIES.items()}
# what the page itself gives away while it runs (takeapart.LOOK) -> name
LIVE = {"astro": "Astro", "framer": "Framer", "gsap": "GSAP", "lenis": "Lenis", "next": "Next.js", "nuxt": "Nuxt", "react": "React", "scrolltrigger": "ScrollTrigger", "shopify": "Shopify",
        "squarespace": "Squarespace", "svelte": "SvelteKit", "tailwind": "Tailwind CSS", "three": "Three.js", "vue": "Vue", "webflow": "Webflow", "wix": "Wix", "wordpress": "WordPress"}
_COMMENT = re.compile(r"/\*[*!](?P<first>[^/]{3,120}?)\s[vV]?(?P<version>\d+(?:\.\d+){2})\b")                       # /*! Name 1.2.3 ...
_NOT_A_NAME = re.compile(r"(?:apache|copyright|mit|paths?|the|this|version)\b", re.I)


def libraries(files, live):
    """files: [(address, code)]. live: what the running page gave away, {"three": "169", "next": True, ...}
    -> ([{"name", "version", "how"}], [the same, for whatever else has a licence comment])"""
    found, others = {}, {}

    def add(name, version, how):
        if name not in found or (version and not found[name]["version"]):
            found[name] = {"name": name, "version": version, "how": how}
    for address, code in files:
        file = urllib.parse.urlsplit(address).path.rsplit("/", 1)[-1][:60] or "the page"
        for name, (comment, words) in LIBRARIES.items():
            m = comment and comment.search(code)
            if m:
                add(name, m.group(1), f"named in {file}")
            elif words and words.search(code):
                add(name, "", f"its words are in {file}")
        for m in _COMMENT.finditer(code[:4_000_000]):
            name = m["first"].replace("@license", "").strip(" *-\n\r\t")
            if 1 < len(name) < 40 and "\n" not in name and not _NOT_A_NAME.match(name):
                others.setdefault(name.lower(), {"name": name, "version": m["version"], "how": f"named in {file}"})
    for key, name in LIVE.items():
        if live.get(key):
            add(name, live[key] if isinstance(live[key], str) else "", "seen on the running page")
    if "Three.js" in found and found["Three.js"]["version"]:
        found["Three.js"]["version"] = "r" + found["Three.js"]["version"].lstrip("r")
    order = [*LIBRARIES, *sorted(set(LIVE.values()) - set(LIBRARIES))]
    have = " ".join(found).lower()
    return sorted(found.values(), key=lambda f: order.index(f["name"]))[:24], [o for key, o in others.items() if key not in have][:16]


KINDS = {"3D models": "drc fbx glb gltf obj ply splat usdz", "Textures for the graphics chip": "basis dds exr hdr ktx2", "Video": "m3u8 mov mp4 ts webm", "Sound": "aac flac m4a mp3 ogg wav",
         "Pictures": "avif gif jpeg jpg png svg webp", "Fonts": "otf ttf woff woff2", "WebAssembly": "wasm", "Shaders": "frag glsl vert wgsl", "Animations": "lottie riv", "Scripts": "js mjs", "Styles": "css"}
_KIND = {ending: kind for kind, endings in KINDS.items() for ending in endings.split()}


def bare(host):
    return str(host or "").lower().removeprefix("www.")


def files(loaded, host):
    """loaded: [[address, asked for by, bytes]] of everything the page fetched -> how many, how much, of what kind, the biggest, and from whom."""
    kinds, strangers, rows, home = {}, {}, [], bare(host)
    for address, by, size in loaded:
        u = urllib.parse.urlsplit(address)
        kind = _KIND.get(u.path.rsplit(".", 1)[-1].lower()) or ("Data" if by in ("fetch", "xmlhttprequest", "beacon") else "Other")
        n = kinds.setdefault(kind, [0, 0])
        n[0] += 1
        n[1] += size
        if u.hostname and bare(u.hostname) != home and not bare(u.hostname).endswith("." + home):
            strangers[u.hostname] = strangers.get(u.hostname, 0) + 1
        rows.append([size, kind, address])
    return {"requests": len(rows), "bytes": sum(r[0] for r in rows), "by_kind": sorted(([k, *n] for k, n in kinds.items()), key=lambda k: -k[2]),
            "largest": sorted(rows, key=lambda r: -r[0])[:12], "third_party": sorted(strangers.items(), key=lambda s: -s[1])[:12]}


def weight(n):
    return f"{n / 1048576:.1f} MB" if n >= 104858 else f"{max(1, round(n / 1024))} KB"
