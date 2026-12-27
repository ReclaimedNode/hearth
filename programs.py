#!/usr/bin/env python3
"""PROGRAMS: where the other programs are that Jarvis starts on this machine. Written for this project.

The settings are looked at first, then the usual search path, then the places where such a program is put without being on that path.
Nothing is ever downloaded here: a program that is missing is reported by the feature that needs it.
"""
import os
import re
import shutil
import subprocess

import languard

PLACES = {                                            # beside the search path. ~ is the home of the user Jarvis runs as
    "node": ("~/.local/bin/node", "/usr/local/bin/node", "/opt/homebrew/bin/node"),
    "opencode": ("~/.opencode/bin/opencode", "/usr/local/bin/opencode", "/opt/homebrew/bin/opencode"),
    "ffmpeg": ("~/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/opt/homebrew/bin/ffmpeg"),
    "ffprobe": ("~/bin/ffprobe", "/usr/local/bin/ffprobe", "/opt/homebrew/bin/ffprobe"),
}
BROWSERS = ("google-chrome-stable", "google-chrome", "chrome", "chromium", "chromium-browser", "brave-browser")
BROWSER_MAC = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def find(name, wanted=None, beside=None):
    """wanted: a path from the settings. beside: another program it usually comes with."""
    near = [os.path.join(os.path.dirname(beside), name)] if beside else []
    for path in (wanted, shutil.which(name), *near, *PLACES.get(name, ())):
        path = path and os.path.expanduser(str(path))
        if path and os.path.isfile(path):
            return path
    return None


# (the settings of the website teardowns, "rea": {"node", "chrome"}, count for everything that needs one of the two)
def node(cfg=None):
    return find("node", ((cfg or {}).get("rea") or {}).get("node"))


def node_version(path):
    """"v22.24.0", or "" when it does not even say that."""
    try:
        return subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10, env=languard.child_env()).stdout.strip()
    except (OSError, TypeError, subprocess.SubprocessError):
        return ""


def at_least(version, *least):
    """at_least("v22.24.0", 22, 23) -> True"""
    m = re.match(r"v?(\d+(?:\.\d+)*)", version or "")
    return bool(m) and tuple(int(n) for n in m.group(1).split(".")) >= least


def chrome(cfg=None):
    wanted = ((cfg or {}).get("rea") or {}).get("chrome")
    return next((p for p in (wanted, BROWSER_MAC, *map(shutil.which, BROWSERS)) if p and os.path.isfile(p)), None)
