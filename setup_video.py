#!/usr/bin/env python3
"""Set up the Studio, which makes a film out of one sentence (studio.py). Written for this project.

  python3 setup_video.py            install what is missing, then make a test film of a second and a half
  python3 setup_video.py --check    install nothing, only say how things are

It installs two npm packages, HyperFrames and GSAP, in the versions studio.py names, into ~/.jarvis-tools/hyperframes and nowhere else; their install scripts are not run. Everything else has
to be on this machine already, and it says how to get it: Node.js 22 or newer, ffmpeg with ffprobe, and Chrome or Chromium.

On a Linux hub "sudo ./deploy/install.sh --with-studio" does all of this. By hand it is: sudo -u hearth-hub python3 setup_video.py (as the user Jarvis runs as, because it goes into that home).
Doing it twice does no harm.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import name_link  # noqa: E402
import programs  # noqa: E402
import studio  # noqa: E402

CONFIG = os.path.join(HERE, "config.json")
NODE_HELP = """     Install it and run this again:
       Debian, Ubuntu   curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt-get install -y nodejs
       macOS            brew install node@22"""


def good(text):
    print(f"  ✓ {text}")


def stop(text, more="", code=2):
    print(f"  ✗ {text}" + (f"\n{more}" if more else ""))
    sys.exit(code)


def config():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def packages(node):
    wanted = f"HyperFrames {studio.HF_PIN} and GSAP {studio.GSAP_PIN}"
    if studio.installed():
        return good(f"{wanted} are in {studio.HOME}")
    if "--check" in sys.argv:
        return stop(f"{wanted} are needed; here: {studio.installed_version('hyperframes') or 'none'} and {studio.installed_version('gsap') or 'none'}")
    npm = programs.find("npm", beside=node)
    if not npm:
        return stop("npm is missing. It is part of Node.js: install that again")
    print(f"  … downloading {wanted} from the npm registry, about a minute")
    os.makedirs(studio.HOME, exist_ok=True)
    r = subprocess.run([npm, "install", "--prefix", studio.HOME, "--ignore-scripts", "--save-exact", "--no-audit", "--no-fund", f"hyperframes@{studio.HF_PIN}", f"gsap@{studio.GSAP_PIN}"],
                       capture_output=True, text=True, timeout=900)
    if r.returncode or not studio.installed():
        return stop("npm could not install them:", (r.stderr or r.stdout)[-600:], 1)
    return good(f"{wanted} installed in {studio.HOME}")


def main():
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or CONFIG)        # from here on the lines use this household's name for its assistant
    studio.Host.cfg, studio.Host.notes = config(), HERE
    home = studio.settings().get("home")
    if home:
        studio.HOME = os.path.expanduser(str(home))
    print("Jarvis: setting up the Studio")

    node = studio.node()
    version = programs.node_version(node) if node else ""
    if not studio.node_ok(version):
        stop(f"Node.js 22 or newer is needed; here: {version or 'none'}", NODE_HELP)
    good(f"Node.js {version} ({node})")
    packages(node)
    for what, path, how in (("ffmpeg", studio.ffmpeg(), "--with-studio"), ("ffprobe", studio.ffprobe(), "--with-studio"), ("a browser", programs.chrome(studio.Host.cfg), "--with-chromium")):
        if not path:
            stop(f"{what} is missing", f"     On the hub: sudo ./deploy/install.sh {how}   and then run this again.")
        good(f"{what}: {path}")
    import video_link
    good("lettering for the films: " + (", ".join(video_link.installed_fonts()) or "only the general fonts. Better with a few installed: sudo apt-get install fonts-inter fonts-liberation2"))

    print("  … making a test film")
    film = studio.smoke()
    if not film["ok"]:
        stop("the test film went wrong: " + "; ".join(film["problems"])[:300], code=1)
    good(f"the test film is {film['duration']:.1f} s long (checked in {film['check_s']:.0f} s, rendered in {film['render_s']:.0f} s)")
    print("""
Ready. Restart Jarvis and say, for example: "Jarvis, make me a 20 second ad for my bakery", "turn my note on the garden into a reel",
"make a video of what we built this week", "play the video you made". It speaks with the household voice; add "no narration" for a silent film.""")


if __name__ == "__main__":
    main()
