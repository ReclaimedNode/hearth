#!/usr/bin/env python3
"""Put Sculta on this machine: the open source modelling engine for parts one can print. Written for this project (2.5.0).

  sudo python3 setup_sculta.py            download the pinned version, check it, unpack it, let it make a small box as a test
  python3 setup_sculta.py --check         install nothing, only say how things are

"sudo ./deploy/install.sh --with-sculta" does this. Doing it twice does no harm.

Sculta (https://github.com/wrong-nebula/sculta) is licensed GPL-3.0-or-later and is somebody else's work. It is not part of Hearth and not in its releases: this script
fetches the published package from the npm registry into a folder of its own, /opt/hearth-sculta, unchanged, with its license beside it. Nothing in the package is
run while it is installed. It needs no network afterwards and no graphics card.
"""
import base64
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import languard  # noqa: E402
import name_link  # noqa: E402

PIN = "0.5.1"
SHA512 = "ud03eDaYiVI3yuR0RHlCXDKaMzAHvAyg0gmbmPpnw/Nio4KRyXskFm5zpueK8ox/IC/yoA7J4IGtn43dh/p5Kw=="       # what the registry says about 0.5.1
URL = f"https://registry.npmjs.org/sculta-3d/-/sculta-3d-{PIN}.tgz"
HOME = "/opt/hearth-sculta"
NEEDED = ("LICENSE", "package.json", "lib/edge.mjs", "wasm/sculta.wasm", "skills/sculta/SKILL.md")
MOST = 40 * 1024 * 1024
TRY = """const s = await import("file://" + process.argv[1] + "/lib/index.mjs");
const b = await s.exportMesh('units("mm")\\nbase = box(20, 20, 10)', "stl");
console.log(JSON.stringify({ ok: b.length > 600 }));"""


def version(folder=HOME):
    """The version that is here and whole, else ""."""
    import json
    try:
        with open(os.path.join(folder, "package.json"), encoding="utf-8") as f:
            v = str(json.load(f).get("version") or "")
    except (OSError, ValueError):
        return ""
    return v if all(os.path.isfile(os.path.join(folder, n)) for n in NEEDED) else ""


def fetch():
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        languard.OUTBOUND_LOG = "/var/log/hearth-setup.log"               # the hub's own log belongs to the hub's user, not to root
    return languard.open_web(URL, timeout=120, reason="install: Sculta", max_bytes=MOST, accept="*/*")[2]


def right(data):
    return base64.b64encode(hashlib.sha512(data).digest()).decode() == SHA512


def unpack(data, folder):
    """Plain files under package/ only, readable by everybody, into a fresh folder that then takes the old one's place."""
    os.makedirs(os.path.dirname(folder), exist_ok=True)
    new = tempfile.mkdtemp(prefix=".sculta-", dir=os.path.dirname(folder))
    try:
        size = 0
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
            for m in t:
                parts = m.name.split("/")
                if m.isdir():
                    continue
                size += m.size
                if not m.isfile() or parts[0] != "package" or len(parts) < 2 or any(p in ("", ".", "..") for p in parts) or size > MOST:
                    raise ValueError(f"unexpected entry in the package: {m.name[:80]}")
                to = os.path.join(new, *parts[1:])
                os.makedirs(os.path.dirname(to), exist_ok=True)
                with open(to, "wb") as f:
                    shutil.copyfileobj(t.extractfile(m), f)
        for dp, _, fs in os.walk(new):
            os.chmod(dp, 0o755)
            for f in fs:
                os.chmod(os.path.join(dp, f), 0o644)
        if version(new) != PIN:
            raise ValueError("the package isn't whole")
        old = folder + ".old"
        shutil.rmtree(old, ignore_errors=True)
        if os.path.exists(folder):
            os.rename(folder, old)
        os.rename(new, folder)
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(new, ignore_errors=True)


def main():
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"))
    here = version()
    if here == PIN:
        print(f"  ✓ Sculta {PIN} is in {HOME}")
    elif "--check" in sys.argv:
        print(f"  ✗ Sculta {PIN} is needed; here: {here or 'none'}")
        return 2
    else:
        print(f"  … downloading Sculta {PIN} from the npm registry (about 1 MB)")
        try:
            data = fetch()
            if not right(data):
                print("  ✗ what came is not the package that was checked: nothing was installed")
                return 1
            unpack(data, HOME)
        except (OSError, ValueError, tarfile.TarError) as e:
            print(f"  ✗ Sculta could not be installed: {str(e)[:200]}")
            return 1
        print(f"  ✓ Sculta {PIN} installed in {HOME} (GPL-3.0-or-later, its license is beside it)")
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--input-type=module", "-e", TRY, HOME], capture_output=True, text=True, timeout=60, cwd="/")
        ok = r.returncode == 0 and '"ok":true' in r.stdout
        print("  ✓ it made a test box" if ok else f"  ✗ it could not make a test box: {(r.stderr or r.stdout).strip()[-300:]}")
        return 0 if ok else 1
    print("  - not tried: there is no Node.js here (the page runs it by itself)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
