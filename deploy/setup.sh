#!/usr/bin/env bash
# Change one setting on an installed Hearth, from this folder (the git clone):
#
#   sudo ./deploy/setup.sh model [--tidy]                          point Hearth at your model server (asks, lists, tries it)
#   sudo ./deploy/setup.sh keys [--all] [--only ha,google]         type in keys and settings (hidden input)
#   sudo ./deploy/setup.sh outside [--team NAME --aud TAG | --off] the outside door (Cloudflare Access)
#   sudo ./deploy/setup.sh app [--name Friday | --off | ...]       the Hearth app: Apple push key, the assistant's name
#   sudo ./deploy/setup.sh texts --url http://192.168.1.60:4790    Hearth Texts on the Mac (iMessage)
#   sudo ./deploy/setup.sh connection [--show | --remove ID]       an app connection on your own network (God's Eye View ...)
#   sudo ./deploy/setup.sh family --show | --master NAME | --page-changes on | --add "Name:child" | --rename NAME "New"
#                                 | --role NAME adult|child | --remove NAME | --house NAME on|off | --app NAME ID on|off
#                                                                  the family (deploy/sections/FAMILY.md)
#   sudo ./deploy/setup.sh backup [--nightly on | --dir PATH | --list | --check FILE | --restore FILE]
#                                                                  the whole hub, backed up and put back (deploy/sections/BACKUP.md)
#   sudo ./deploy/setup.sh passcode                                a one-time code, to choose (or replace) the passcode of the Settings page
#        ./deploy/setup.sh outside --show                          (what is set now; same for app)
#
# Why from here and not `sudo python3 /opt/knowledge-galaxy/setup_app.py`: these change config.json (and, in a family,
# other people's and the front door's), so they run as root, and Hearth's own user can write /opt/knowledge-galaxy. A
# script run as root from that folder is a way for whatever runs as Hearth to become root. This folder is yours, so
# root runs this folder's copy of the script and only tells it where the installed config is (1.9.2).
#
#   PREFIX=/srv/hearth sudo ./deploy/setup.sh ...                  an install somewhere else
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${PREFIX:-/opt/knowledge-galaxy}"
what="${1:-}"; [ $# -gt 0 ] && shift
case "$what" in
  model|keys|outside|app|connection) script="$SRC/setup_$what.py" ;;
  texts) script="$SRC/deploy/imessage/set_texts.py"; set -- --hub "$PREFIX" "$@" ;;
  family) script="$SRC/deploy/family_setup.py"; set -- --hub "$PREFIX" "$@" ;;
  passcode)                                   # 2.1.0: runs as Jarvis's own user (the file is his), never as root in his folder
    [ -f "$PREFIX/settings_link.py" ] || { echo "no hub with a Settings page is installed in $PREFIX"; exit 1; }
    cd / && exec runuser -u "$(stat -c %U "$PREFIX/config.json")" -- env JARVIS_CONFIG="$PREFIX/config.json" PYTHONDONTWRITEBYTECODE=1 python3 "$PREFIX/settings_link.py" ;;
  backup) script="$SRC/deploy/backup.py"; set -- --hub "$PREFIX" "$@" ;;
  *) sed -n '2,17p' "$0"; exit 2 ;;
esac
if [ "$(cd "$SRC" && pwd -P)" = "$(cd "$PREFIX" 2>/dev/null && pwd -P)" ]; then
  echo "run this from the git clone, not from the installed copy in $PREFIX"; exit 1
fi
[ -f "$PREFIX/config.json" ] || { echo "no hub is installed in $PREFIX (set PREFIX=... if yours is somewhere else)"; exit 1; }
JARVIS_CONFIG="$PREFIX/config.json" PYTHONDONTWRITEBYTECODE=1 exec python3 "$script" "$@"
