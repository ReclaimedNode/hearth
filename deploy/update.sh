#!/usr/bin/env bash
# Upgrade Hearth from GitHub in one step: pull the newest code into this git clone, then run the installer.
#
#   ./deploy/update.sh                    newest main, then: sudo ./deploy/install.sh
#   ./deploy/update.sh --keys-only claude any installer option is passed along
#   ./deploy/update.sh --force            install again even when this version is already installed (a repair)
#   ./deploy/update.sh --unattended       never waits for the keyboard: the installer asks nothing, and anything that would
#                                         still read a key gets an empty answer (Enter). sudo may still ask for YOUR
#                                         password once: that is signing in, not a question this can answer for you.
#
# 1.30.2: when there is nothing newer and the installed copy is already this version, it stops there and says so.
# Before, it ran the whole installer (and its checks) again every time.
#
# Run it as yourself (not with sudo): git uses YOUR read-only deploy key; only the installer step asks for sudo.
# One-time setup of the clone and its deploy key: deploy/INSTALL-LINUX.md, "Upgrades straight from GitHub".
set -euo pipefail
cd "$(dirname "$0")/.."
if [ "$(id -u)" = 0 ]; then echo "run this as yourself, without sudo (it asks for sudo only for the install step)"; exit 1; fi
if [ ! -d .git ]; then
  echo "this folder is not a git clone (it came from a release file)."
  echo "Either install the new release file as before, or set up the clone once: deploy/INSTALL-LINUX.md"
  exit 1
fi
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "this clone has local changes; not pulling over them:"; git status --short --untracked-files=no; exit 1
fi
before="$(cat VERSION 2>/dev/null || echo '?')"
if [ -f /etc/hearth/allowed_signers ]; then
  # 1.26.0: signed updates are on: go only as far as the newest release the release key signed (deploy/release_check.py)
  echo "== Getting the newest signed release"
  branch="$(git rev-parse --abbrev-ref HEAD)"
  git fetch --quiet origin "$branch"
  checker=/usr/local/sbin/hearth_release_check.py; [ -f "$checker" ] || checker=deploy/release_check.py
  if ! found="$(python3 -I "$checker" --clone . --branch "$branch")"; then
    echo "Nothing installed: there is no valid signed release newer than this one (see the line above)."; exit 1
  fi
  commit="${found%% *}"
  if [ "$(git rev-parse HEAD)" != "$commit" ]; then
    if git merge-base --is-ancestor HEAD "$commit"; then
      git merge --ff-only --quiet "$commit"
    elif git merge-base --is-ancestor "$commit" HEAD && [ -z "$(git diff --name-only "$commit" HEAD | grep -v '^releases/')" ]; then
      :   # only the release's signature files came after it: this clone is on the signed release
    else
      echo "this clone is past the newest signed release; not moving it back"; exit 1
    fi
  fi
  echo "signed release ${found#* } ($commit), checked against /etc/hearth/allowed_signers"
else
  echo "== Getting the newest code"
  git pull --ff-only
fi
after="$(cat VERSION 2>/dev/null || echo '?')"
echo "version: $before -> $after"
force=0; unattended=0; rest=()
for a in "$@"; do
  case "$a" in --force) force=1 ;; --unattended) unattended=1 ;; *) rest+=("$a") ;; esac
done
installed="$(cat "${PREFIX:-/opt/knowledge-galaxy}/VERSION" 2>/dev/null || echo 'none')"
if [ "$force" = 0 ] && [ "${#rest[@]}" = 0 ] && [ "$after" != "?" ] && [ "$installed" = "$after" ]; then
  echo "Already on $after, the newest: nothing to install. (./deploy/update.sh --force installs it again.)"
  exit 0
fi
if [ "$unattended" = 1 ]; then
  exec sudo ./deploy/install.sh --unattended ${rest[@]+"${rest[@]}"} </dev/null
fi
exec sudo ./deploy/install.sh ${rest[@]+"${rest[@]}"}
