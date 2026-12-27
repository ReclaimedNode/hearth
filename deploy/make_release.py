#!/usr/bin/env python3
"""Write the release manifest for a commit (1.26.0): releases/<version>.txt, to be signed with deploy/sign-release.sh.

    python3 deploy/make_release.py [--commit SHA] [--out DIR]     default: HEAD of this clone, into releases/
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import release_check as RC  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--commit", default="HEAD")
ap.add_argument("--out", default=os.path.join(os.path.dirname(HERE), "releases"))
a = ap.parse_args()
clone = os.path.dirname(HERE)


def git(*args):
    return subprocess.run(["git", "-C", clone, *args], capture_output=True, text=True, check=True).stdout.strip()


commit = git("rev-parse", a.commit)
version = git("show", f"{commit}:VERSION")
os.makedirs(a.out, exist_ok=True)
path = os.path.join(a.out, f"{version}.txt")
with open(path, "w", encoding="utf-8") as f:
    f.write(RC.manifest_text(RC.repo_name(git), version, commit))
print(path)
