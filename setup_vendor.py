#!/usr/bin/env python3
"""Put the 3D libraries the page needs on THIS server, once, so the page never loads them from the internet.

    python3 setup_vendor.py            download (npm), verify, bundle, write viewer/vendor/esm + VERSIONS.txt
    python3 setup_vendor.py --check    report only: are the files there and do they match VERSIONS.txt?
    sudo ./deploy/install.sh --vendor  (the installer runs this as the service user; --with-builders runs it too)

What happens, in order (install time only; Jarvis itself never fetches these):
  1. For each pinned package (PINS below) npm fetches the registry record and the exact tarball. The tarball's sha512
     is checked here against the registry's dist.integrity before anything is unpacked.
  2. A throwaway folder gets those exact versions plus their dependencies (npm install --ignore-scripts: no package
     runs code at install; npm checks every tarball's integrity itself and the lock file is kept as a record).
  3. esbuild (pinned, verified the same way) bundles 3d-force-graph and three-spritetext into single ES modules with
     three left outside, so the page has exactly one copy of three.js (the one in vendor/esm/three).
  4. three.js's module build and the two post-processing add-ons the page's effects use are copied as they are.
  5. npm's lock file (every dependency, its version and sha512) is kept as deploy/vendor-lock.json, outside the page.
  6. Every file written gets its sha256 in viewer/vendor/VERSIONS.txt (the section between the ESM markers), and the
     packages, versions and integrity strings are listed there too. tests/test_section_j.py checks those hashes.
Needs Node.js 18+ with npm (sudo ./deploy/install.sh --with-builders installs Node 22). Safe to run twice.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(HERE, "viewer", "vendor")
ESM = os.path.join(VENDOR, "esm")
VERSIONS = os.path.join(VENDOR, "VERSIONS.txt")
BEGIN, END = "# ---- ESM (setup_vendor.py) BEGIN ----", "# ---- ESM (setup_vendor.py) END ----"
# The versions the page is written against ( three@0.186.0, 3d-force-graph@1.80.0, three-spritetext@1.10.0)
PINS = {"three": "0.186.0", "3d-force-graph": "1.80.0", "three-spritetext": "1.10.0", "esbuild": "0.25.0"}
THREE_FILES = ["build/three.module.js", "build/three.core.js", "build/three.webgpu.js", "build/three.tsl.js"]
THREE_DIRS = ["examples/jsm/postprocessing", "examples/jsm/shaders",       # fx.js: UnrealBloomPass, GlitchPass (+ their shaders)
              "examples/jsm/controls",                                     # 3d-force-graph: Orbit/Trackball/Fly/Drag controls
              "examples/jsm/math"]                                         # the page's SimplexNoise (and the add-ons' maths)
KIT_FILES = ("kit-core.js", "kit-mat.js", "kit-make.js")       # the Workshop's stage kit, in this order (workshop/)
STAGE_BUNDLE = "workshop-stage.js"
NPM_FLAGS = ["--ignore-scripts", "--no-audit", "--no-fund", "--no-update-notifier", "--loglevel=error"]


def say(ok, text):
    print(("  ✓ " if ok else "  ✗ ") + text, flush=True)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def integrity_of(path):
    with open(path, "rb") as f:
        return "sha512-" + base64.b64encode(hashlib.sha512(f.read()).digest()).decode()


def npm_bin():
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("  ✗ npm not found. Install Node.js 22 (sudo ./deploy/install.sh --with-builders), then run this again.")
    return npm


def run(cmd, cwd=None, timeout=900):
    env = dict(os.environ, npm_config_update_notifier="false", npm_config_fund="false", npm_config_audit="false",
               NO_UPDATE_NOTIFIER="1")
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
    if r.returncode != 0:
        raise SystemExit(f"  ✗ {' '.join(cmd[:4])} failed:\n{(r.stderr or r.stdout)[-800:]}")
    return r.stdout


def fetch_verified(npm, name, version, dest):
    """npm pack the exact tarball; check its sha512 against the registry's dist.integrity; unpack it."""
    meta = json.loads(run([npm, "view", f"{name}@{version}", "dist", "--json"]) or "{}")
    want = meta.get("integrity") or ""
    if not want.startswith("sha512-"):
        raise SystemExit(f"  ✗ the registry gave no sha512 integrity for {name}@{version}")
    out = json.loads(run([npm, "pack", f"{name}@{version}", "--json", "--pack-destination", dest] + NPM_FLAGS, cwd=dest))
    tgz = os.path.join(dest, out[0]["filename"])
    got = integrity_of(tgz)
    if got != want:
        raise SystemExit(f"  ✗ {name}@{version}: the tarball does not match the registry's integrity\n     want {want}\n     got  {got}")
    say(True, f"{name}@{version} tarball matches dist.integrity ({want[:23]}…)")
    return {"name": name, "version": version, "integrity": want, "tarball": meta.get("tarball", "")}


IMPORT_RE = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)["']([^"']+)["']""")
MAP = {"three": "three/build/three.module.js", "three/webgpu": "three/build/three.webgpu.js", "three/tsl": "three/build/three.tsl.js",
       "3d-force-graph": "3d-force-graph.mjs", "three-spritetext": "three-spritetext.mjs"}
PREFIX = {"three/addons/": "three/examples/jsm/", "three/examples/jsm/": "three/examples/jsm/"}


def missing_imports(esm, extra=()):
    """Every module import in the vendored files (and the page scripts in `extra`) that would 404 in the browser:
    the import map in index.html sends 'three', 'three/addons/...' and 'three/examples/jsm/...' into vendor/esm."""
    def target(spec, here):
        if spec.startswith(("./", "../")):
            return os.path.normpath(os.path.join(os.path.dirname(here), spec)) if here else None
        if spec in MAP:
            return os.path.join(esm, MAP[spec])
        for k, v in PREFIX.items():
            if spec.startswith(k):
                return os.path.join(esm, v + spec[len(k):])
        return None                                    # not ours to resolve (/v8/..., absolute URLs)
    todo = [os.path.join(dp, f) for dp, _, fs in os.walk(esm) for f in fs if f.endswith((".js", ".mjs"))]
    missing = set()
    for path in list(todo) + list(extra):
        try:
            text = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        inside = os.path.abspath(path).startswith(os.path.abspath(esm))
        for spec in IMPORT_RE.findall(text):
            t = target(spec, path if inside else None)
            if t and not os.path.isfile(t):
                missing.add(spec if not inside else os.path.relpath(t, esm))
    return sorted(missing)


def write_versions(records, files):
    lines = [BEGIN,
             "# Made by setup_vendor.py from the exact npm tarballs below (each checked against the registry's dist.integrity).",
             f"# made: {time.strftime('%Y-%m-%d %H:%M')}   (re-run: python3 setup_vendor.py)"]
    for r in records:
        lines.append(f"package: {r['name']}@{r['version']}  {r['integrity']}")
    lines.append("# bundles: esm/3d-force-graph.mjs and esm/three-spritetext.mjs by esbuild "
                 f"{PINS['esbuild']} (--bundle --format=esm, three external); three.js files copied unchanged")
    lines.append(f"# esm/{STAGE_BUNDLE}: the Workshop's stage kit (workshop/kit-*.js, from V8.2) bundled with three.js and its add-ons "
                 "(--bundle --format=iife); inlined into the sandboxed stage page, which loads nothing from any host")
    for rel in sorted(files):
        lines.append(f"  {sha256(os.path.join(VENDOR, rel))}  {rel}")
    lines.append(END)
    old = open(VERSIONS, encoding="utf-8").read() if os.path.exists(VERSIONS) else ""
    if BEGIN in old and END in old:
        old = old[:old.index(BEGIN)].rstrip("\n") + "\n" + old[old.index(END) + len(END):].lstrip("\n")
    with open(VERSIONS + ".tmp", "w", encoding="utf-8") as f:
        f.write(old.rstrip("\n") + "\n\n" + "\n".join(lines) + "\n")
    os.replace(VERSIONS + ".tmp", VERSIONS)


def kit_sha():
    """The sha256 of the Workshop's kit files, in bundle order (the same sum workshop_link.kit_sha makes)."""
    h = hashlib.sha256()
    for k in KIT_FILES:
        with open(os.path.join(HERE, "workshop", k), "rb") as f:
            h.update(f.read())
    return h.hexdigest()


def stage_fresh():
    """0 when viewer/vendor/esm/workshop-stage.js was bundled from the kit files that are here now (or there is no bundle or
    no kit to compare), 1 when it is from another release's kit. The installer re-bundles on 1."""
    bundle = os.path.join(ESM, STAGE_BUNDLE)
    if not os.path.isfile(bundle) or not all(os.path.isfile(os.path.join(HERE, "workshop", k)) for k in KIT_FILES):
        return 0
    with open(bundle, "rb") as f:
        f.seek(max(0, os.path.getsize(bundle) - 200))
        m = re.search(rb"/\* kit ([0-9a-f]{64}) \*/\s*$", f.read())
    return 0 if m and m.group(1).decode() == kit_sha() else 1


def check():
    vers = open(VERSIONS, encoding="utf-8").read() if os.path.exists(VERSIONS) else ""
    if not os.path.isdir(ESM):
        say(False, "viewer/vendor/esm is missing: the 3D page shows a banner and points at the classic view")
        return 1
    bad, n = [], 0
    for dp, _, fs in os.walk(ESM):
        for f in fs:
            n += 1
            p = os.path.join(dp, f)
            if sha256(p) not in vers:
                bad.append(os.path.relpath(p, VENDOR))
    say(not bad and n > 0, f"{n} files in viewer/vendor/esm" + (f"; NOT in VERSIONS.txt: {', '.join(bad[:5])}" if bad else ", all pinned in VERSIONS.txt"))
    return 1 if bad or not n else 0


def can_run_in(folder):
    """False when the folder's disk refuses to run programs (noexec): esbuild would then end in a traceback."""
    p = os.path.join(folder, "try.sh")
    with open(p, "w") as f:
        f.write("#!/bin/sh\nexit 0\n")
    os.chmod(p, 0o700)
    try:
        return subprocess.run([p], timeout=20).returncode == 0
    except PermissionError:
        return False
    finally:
        os.unlink(p)


def main():
    if "--check" in sys.argv:
        return check()
    if "--stage-fresh" in sys.argv:
        return stage_fresh()
    print("Jarvis · the 3D libraries for the page and the Workshop's stage (local copies, verified)")
    npm = npm_bin()
    say(True, "npm " + run([npm, "--version"]).strip())
    work = tempfile.mkdtemp(prefix="jarvis-vendor-")
    if not can_run_in(work):                    # /tmp is mounted noexec on some hardened machines: work beside Jarvis instead
        shutil.rmtree(work, ignore_errors=True)
        work = tempfile.mkdtemp(prefix=".jarvis-vendor-", dir=ROOT)
        if not can_run_in(work):
            shutil.rmtree(work, ignore_errors=True)
            raise SystemExit(f"  ✗ programs may not run from {tempfile.gettempdir()} nor from {ROOT} (both are mounted noexec), and "
                             "bundling the 3D libraries needs that")
    try:
        tars = os.path.join(work, "tarballs")
        os.makedirs(tars)
        records = [fetch_verified(npm, n, v, tars) for n, v in PINS.items()]
        proj = os.path.join(work, "build")
        os.makedirs(proj)
        json.dump({"name": "jarvis-vendor", "private": True, "version": "0.0.0",
                   "dependencies": {n: v for n, v in PINS.items()}}, open(os.path.join(proj, "package.json"), "w"), indent=2)
        print("  … npm install (exact versions, no install scripts)", flush=True)
        run([npm, "install", "--save-exact"] + NPM_FLAGS, cwd=proj)
        nm = os.path.join(proj, "node_modules")
        for n, v in PINS.items():                                 # what npm unpacked is what was verified above
            got = json.load(open(os.path.join(nm, n, "package.json"))).get("version")
            if got != v:
                raise SystemExit(f"  ✗ npm installed {n}@{got}, not {v}")
        lock = json.load(open(os.path.join(proj, "package-lock.json")))
        deps = {k.replace("node_modules/", ""): d for k, d in (lock.get("packages") or {}).items() if k}
        unverified = [k for k, d in deps.items() if not str(d.get("integrity") or "").startswith("sha512-")]
        if unverified:
            raise SystemExit("  ✗ npm recorded no sha512 for: " + ", ".join(unverified[:6]))
        say(True, f"{len(deps)} packages installed, every one with a sha512 integrity in package-lock.json")
        stage = os.path.join(work, "esm")
        os.makedirs(stage)
        esbuild = os.path.join(nm, ".bin", "esbuild")
        for out, pkg in (("3d-force-graph.mjs", "3d-force-graph"), ("three-spritetext.mjs", "three-spritetext")):
            entry = os.path.join(proj, f"entry-{pkg}.mjs")
            open(entry, "w").write(f"export {{ default }} from '{pkg}';\nexport * from '{pkg}';\n")
            run([esbuild, entry, "--bundle", "--format=esm", "--minify", "--legal-comments=inline", "--platform=browser",
                 "--external:three", "--external:three/*", "--outfile=" + os.path.join(stage, out), "--log-level=error"], cwd=proj)
            say(True, f"bundled {out} ({os.path.getsize(os.path.join(stage, out)) // 1024} KB, three outside)")
        # The Workshop's stage (V8.2): its kit (workshop/kit-*.js) and three.js with the add-ons it uses, as ONE plain script.
        # The stage page is sandboxed with no network at all, so it cannot import modules: workshop_link inlines this file.
        kit = os.path.join(HERE, "workshop")
        if all(os.path.isfile(os.path.join(kit, f)) for f in KIT_FILES):
            entry = os.path.join(proj, "entry-workshop.mjs")
            with open(entry, "w", encoding="utf-8") as f:
                f.write("\n".join(open(os.path.join(kit, k), encoding="utf-8").read() for k in KIT_FILES)
                        + "\nexport { createWorld, THREE };\n")
            run([esbuild, entry, "--bundle", "--format=iife", "--global-name=__WORKSHOP_KIT", "--minify", "--legal-comments=inline",
                 "--platform=browser", "--charset=utf8", "--outfile=" + os.path.join(stage, STAGE_BUNDLE), "--log-level=error"], cwd=proj)
            with open(os.path.join(stage, STAGE_BUNDLE), "a", encoding="utf-8") as f:     # which kit this bundle was made from:
                f.write("\n/* kit " + kit_sha() + " */\n")                               # workshop_link refuses a bundle from another release's kit
            say(True, f"bundled {STAGE_BUNDLE} ({os.path.getsize(os.path.join(stage, STAGE_BUNDLE)) // 1024} KB: the Workshop's stage kit with three.js inside)")
        tsrc, tdst = os.path.join(nm, "three"), os.path.join(stage, "three")
        for rel in THREE_FILES:
            if os.path.exists(os.path.join(tsrc, rel)):
                os.makedirs(os.path.dirname(os.path.join(tdst, rel)), exist_ok=True)
                shutil.copy2(os.path.join(tsrc, rel), os.path.join(tdst, rel))
        for rel in THREE_DIRS:
            shutil.copytree(os.path.join(tsrc, rel), os.path.join(tdst, rel))
        for lic in ("LICENSE",):
            if os.path.exists(os.path.join(tsrc, lic)):
                shutil.copy2(os.path.join(tsrc, lic), os.path.join(tdst, lic))
        say(True, "three.js " + PINS["three"] + ": module build + post-processing and camera-control add-ons copied")
        page = [os.path.join(HERE, "viewer", "index.html")] + [os.path.join(HERE, "viewer", "v8", f)
                                                              for f in os.listdir(os.path.join(HERE, "viewer", "v8")) if f.endswith(".js")]
        gone = missing_imports(stage, page)
        if gone:
            raise SystemExit("  ✗ the page or the libraries import files that were not copied (the page would stop at 'loading…'):\n    "
                             + "\n    ".join(gone[:20]))
        say(True, "every import the page and the libraries make resolves to a file on this server")
        shutil.copy2(os.path.join(proj, "package-lock.json"), os.path.join(HERE, "deploy", "vendor-lock.json"))   # the record of every dependency (not served)
        if os.path.isdir(ESM):
            shutil.rmtree(ESM)
        shutil.copytree(stage, ESM)
        files = [os.path.relpath(os.path.join(dp, f), VENDOR).replace(os.sep, "/") for dp, _, fs in os.walk(ESM) for f in fs]
        write_versions(records, files)
        say(True, f"{len(files)} files in viewer/vendor/esm, their sha256 written to vendor/VERSIONS.txt")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("\nDone. Reload Jarvis's page: the 3D brain now loads from this server.")
    return 0


if __name__ == "__main__":
    import name_link
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or os.path.join(HERE, "config.json"))      # its lines use the household's name for its assistant
    sys.exit(main())
