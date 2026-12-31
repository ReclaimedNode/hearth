#!/usr/bin/env bash
# Hearth / Knowledge Galaxy: install or upgrade on a Linux VM (Debian 12/13, Ubuntu 22.04+).
#
#   sudo ./deploy/install.sh                       core install (Python standard library only)
#   sudo ./deploy/install.sh --with-chromium       + Chromium, so preflight can run its live browser checks
#   sudo ./deploy/install.sh --with-local-ears     + faster-whisper on this VM's CPU (otherwise a speech server hears)
#   sudo ./deploy/install.sh --with-local-voice    + Kokoro speaking on this VM's CPU (/opt/hearth-local; no speech server)
#                                                  (an interactive install asks once, with listening; --no-questions never asks)
#   sudo ./deploy/install.sh --unattended          never waits for the keyboard: asks nothing, and anything that would still
#                                                  read a key gets an empty answer (Enter) at once (1.30.2)
#   sudo ./deploy/install.sh --signed-updates      updates only to releases signed with the release key (deploy/release_check.py)
#   sudo ./deploy/install.sh --no-discovery        don't announce the hub on the home network (the apps find it by Bonjour)
#   sudo ./deploy/install.sh --with-search         + SearXNG web search in Docker here, 127.0.0.1 only (asked once if not given)
#   sudo ./deploy/install.sh --reach tailscale     + HTTPS and away from home: Tailscale, or --reach cloudflare (a Cloudflare
#                                                  Tunnel to your own domain); asked once if not given (deploy/setup_extras.py)
#   sudo ./deploy/install.sh --firewall            + ufw: port 4700 and SSH only from your home network (found by itself)
#   sudo ./deploy/install.sh --with-builders       + git, Node/npm and OpenCode (missions + the Builder), REA (website teardowns)
#   sudo ./deploy/install.sh --vendor              + the 3D libraries for the main page and the Workshop's stage (npm, exact versions, verified; setup_vendor.py)
#   sudo ./deploy/install.sh --with-studio         + the Studio: videos from one sentence (ffmpeg, a few fonts; npm: hyperframes + gsap, pinned; setup_video.py)
#   sudo ./deploy/install.sh --with-sculta         + Sculta, a modelling engine for parts to print (npm: sculta-3d, pinned, sha512; GPL-3.0-or-later, in its own folder; setup_sculta.py)
#   sudo ./deploy/install.sh --family "Sam:adult,Riley:adult,Casey:child"   one sign-in, a private Hearth each
#                                                  --family-db sqlite|here|existing: where the family's data lives when
#                                                  config.json has no Postgres (asked once if not given; sqlite = files here,
#                                                  here = install PostgreSQL on this machine, existing = your own Postgres)
#                                                  (deploy/sections/FAMILY.md; later upgrades keep the whole family)
#   sudo ./deploy/setup.sh family --master Sam --page-changes on            afterwards: masters, and adding, renaming and
#                                                  removing people (on the Settings page, or --add / --rename / --remove here)
#   sudo ./deploy/install.sh --model               + Hearth's brain: your model server (asks its address, lists its models, tries
#                                                  one), or a cloud service with an API key (Anthropic, OpenAI, OpenRouter, ...);
#                                                  a fresh install asks this once by itself
#   sudo ./deploy/install.sh --keys                + type in the keys and settings still missing (hidden input, Enter skips)
#   sudo ./deploy/install.sh --keys-all            + the same, including optional extras (Telegram, Retell, Claude, Hue)
#   sudo ./deploy/install.sh --keys-only claude    + ask only for the items you name (comma-separated; the names are the ids
#                                                  in config_needs.py: claude, google, telegram, hue, ha, notify, database, ...)
#   ./deploy/update.sh [the same options]          upgrade a git clone of this repo: git pull, then this installer
#   sudo ./deploy/install.sh --outside             + use Hearth from outside the house through Cloudflare Access: asks for your
#                                                  team name and the application's AUD tag (deploy/sections/OUTSIDE.md)
#   sudo ./deploy/install.sh --app                 + notifications for the Hearth app: asks for your Apple push key (.p8), its
#                                                  Key ID, your Team ID and the app's bundle identifier (deploy/sections/APP.md)
#   sudo ./deploy/install.sh --outside-token       + the away-from-home key for the Hearth app: asks once for the Cloudflare
#                                                  Access service token; each signed-in phone then collects it at home
#   sudo ./deploy/install.sh --self-update         + "Jarvis, update yourself": a grown-up's Hearth may ask, and root pulls this git
#                                                  clone and runs this installer (deploy/sections/UPDATE.md). --no-self-update: off
#   sudo deploy/phone/install-asterisk.sh          the self-hosted phone line (separately; see deploy/sections/E.md)
#   sudo ./deploy/install.sh --plain               every line as text, no moving parts (also: NO_COLOR=1, or no terminal)
#   PREFIX=/srv/hearth sudo ./deploy/install.sh    install somewhere other than /opt/knowledge-galaxy
#   ./deploy/install.sh --no-systemd --prefix DIR  (testing) copy + build + start in the foreground-less way, no root
#
# Upgrades keep config.json, notes/, voice-cache/ and logs/. What this script downloads (each step prints a "==" line
# first): ffmpeg from your apt mirror when it is missing (core install, systemd only; skip with --no-ffmpeg), and only
# when you ask: --with-local-ears (PyPI + Hugging Face), --with-chromium (apt, or Google's .deb on Ubuntu),
# --with-builders (apt, npm: opencode-ai, rea-agents, and the page's 3D libraries), --vendor (npm: three.js, 3d-force-graph,
# three-spritetext, esbuild; each tarball checked against the registry's sha512), --with-studio (apt: ffmpeg, fonts-inter,
# fonts-liberation2; npm: hyperframes and gsap, exact versions, no install scripts). 1.23.0, each only when asked or given:
# --with-local-voice (PyPI kokoro-onnx; the model from kokoro-onnx's GitHub release, SHA-256 pinned), the family's database
# "here" (apt postgresql), --with-search (apt docker.io; the searxng/searxng image), --reach tailscale (Tailscale's apt
# repository) or cloudflare (Cloudflare's apt repository). Hearth itself never downloads anything at runtime.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${PREFIX:-/opt/knowledge-galaxy}"
WITH_CHROMIUM=0; WITH_EARS=0; WITH_VOICE=0; QUESTIONS=1; DISCOVERY=1; SIGNED=0; REPLACE_SIGNERS=0; WITH_SEARCH=0; REACH=""; FIREWALL=0; MODEL=0; SYSTEMD=1; WITH_BUILDERS=0; KEYS=0; KEYS_ONLY=""; OUTSIDE=0; APP=0; OUTSIDE_TOKEN=0; WITH_FFMPEG=1; WITH_VENDOR=0; WITH_STUDIO=0; WITH_SCULTA=0
SELF_UPDATE=""; UNATTENDED=0; PLAIN=0; UI=0
FAMILY=""; FAMILY_NAME=""; FAMILY_CODES=""; FAMILY_DB=""
NPMPLUS_IP="${NPMPLUS_IP:-}"; LAN_CIDR="${LAN_CIDR:-}"      # --firewall: found from this machine's own address when not given
while [ $# -gt 0 ]; do
  case "$1" in
    --with-chromium) WITH_CHROMIUM=1 ;;
    --with-local-ears) WITH_EARS=1 ;;
    --with-local-voice) WITH_VOICE=1 ;;
    --no-questions) QUESTIONS=0 ;;
    --unattended) QUESTIONS=0; UNATTENDED=1 ;;
    --no-discovery) DISCOVERY=0 ;;
    --signed-updates) SIGNED=1 ;;
    --replace-signers) REPLACE_SIGNERS=1 ;;
    --with-search) WITH_SEARCH=1 ;;
    --reach) REACH="$2"; shift
      case "$REACH" in tailscale|cloudflare) ;; *) echo "--reach: tailscale or cloudflare"; exit 2 ;; esac ;;
    --with-builders) WITH_BUILDERS=1; WITH_VENDOR=1 ;;
    --vendor) WITH_VENDOR=1 ;;
    --with-studio) WITH_STUDIO=1 ;;
    --with-sculta) WITH_SCULTA=1 ;;
    --model) MODEL=1 ;;
    --keys) KEYS=1 ;;
    --keys-all) KEYS=2 ;;
    --keys-only) KEYS=3; KEYS_ONLY="${2:-}"; shift ;;
    --outside) OUTSIDE=1 ;;
    --app) APP=1 ;;
    --outside-token) OUTSIDE_TOKEN=1 ;;
    --self-update) SELF_UPDATE=on ;;
    --no-self-update) SELF_UPDATE=off ;;
    --firewall) FIREWALL=1 ;;
    --no-ffmpeg) WITH_FFMPEG=0 ;;
    --no-systemd) SYSTEMD=0 ;;
    --prefix) PREFIX="$2"; shift ;;
    --family) FAMILY="$2"; shift ;;               # "Sam:adult,Riley:adult,Casey:child": one sign-in, a Jarvis each
    --family-name) FAMILY_NAME="$2"; shift ;;
    --family-codes) FAMILY_CODES=1 ;;
    --plain) PLAIN=1 ;;
    --family-db) FAMILY_DB="$2"; shift
      case "$FAMILY_DB" in sqlite|here|existing|files) ;; *) echo "--family-db: sqlite, here, existing or files"; exit 2 ;; esac ;;              # fresh setup codes for anyone without a passphrase yet
    -h|--help) awk 'NR>1 && /^#/ {print; next} NR>1 {exit}' "$0"; exit 0 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac; shift
done
if [ "$UNATTENDED" = 1 ]; then       # 1.30.2: nothing below may wait for a key: no keyboard at all, so every question
  exec </dev/null                    # is skipped ([ -t 0 ] is false) and a stray read gets an empty answer, like Enter
  export DEBIAN_FRONTEND=noninteractive
fi

# 2.0.5: this script stops at the first step that fails; it says so, instead of just ending
stopped() { [ "$UI" = 0 ] || ui_failed; echo; echo "The installer STOPPED here (deploy/install.sh, line $1): the step above failed, and what comes after it was not done."; echo "Fix that and run the same command again; it is safe to repeat."; }
trap 'stopped $LINENO' ERR
# 2.1.0: in a terminal the steps are drawn by deploy/install_ui.sh. say: a step that only works. talk: one that asks, or shows something to keep.
say() { if [ "$UI" = 1 ]; then ui_step quiet "$1"; else printf '\n\033[1m== %s\033[0m\n' "$1"; fi; }
talk() { if [ "$UI" = 1 ]; then ui_step open "$1"; else say "$1"; fi; }
ui_plain_heads() { if [ "$UI" = 1 ]; then sed -u -E 's/^(\x1b\[1m)?== (.*)/   \1\2/'; else cat; fi; }
STAGE=""
tidy() { [ "$UI" = 0 ] || { ui_still; ui_screen; }; [ -z "$STAGE" ] || rm -rf "$STAGE"; [ -z "${UI_GROWN:-}" ] || rm -f "$UI_GROWN"; }
trap tidy EXIT
need_root() { if [ "$(id -u)" != 0 ]; then echo "run with sudo (or use --no-systemd --prefix DIR for a test install)"; exit 1; fi; }
[ "$SYSTEMD" = 1 ] && need_root

# 2.3.0: what the hub's Linux users, folders and services are called on this machine (hub_names.py). A new hub: hearth. One that is already here keeps its
# old names (jarvis) for good; only a machine where no hub was ever installed gets the file that says otherwise.
NAMES=/etc/hearth/names; B=jarvis
if [ "$(cat "$NAMES" 2>/dev/null)" = hearth ]; then B=hearth
elif [ "$SYSTEMD" = 1 ] && [ ! -e "$NAMES" ] && [ ! -e "$PREFIX/config.json" ] && [ ! -e /etc/systemd/system/knowledge-galaxy.service ] \
  && [ -z "$(ls -d /opt/jarvis-family /etc/jarvis-family.json /etc/jarvis-update.conf /etc/systemd/system/jarvis-*.service 2>/dev/null || true)" ]; then
  mkdir -p /etc/hearth && chmod 755 /etc/hearth && echo hearth > "$NAMES" && chmod 644 "$NAMES" && B=hearth
fi
if [ "$B" = hearth ]; then SVC_USER="${SVC_USER:-hearth-hub}"; else SVC_USER="${SVC_USER:-jarvis}"; fi
FAMILY_JSON="/opt/$B-family/family.json"

if [ -f "$SRC/deploy/install_ui.sh" ]; then . "$SRC/deploy/install_ui.sh"; ui_can && ui_start || true; fi
[ "$UI" = 1 ] || echo "Hearth: Home's Ever-Attentive Resident Tech Helper. A private assistant for your household."
say "Checking Python"
PY="$(command -v python3 || true)"
if [ "$SYSTEMD" = 1 ] && command -v apt-get >/dev/null && { [ -z "$PY" ] || ! command -v curl >/dev/null; }; then
  echo "python3 or curl is not on this machine yet: installing them from your apt mirror"      # 2.0.5: a bare Debian has neither
  apt-get update -qq || true
  apt-get install -y python3 curl ca-certificates >/dev/null 2>&1 || true
  PY="$(command -v python3 || true)"
fi
[ -n "$PY" ] || { echo "python3 is missing: sudo apt install -y python3"; exit 1; }
"$PY" - <<'EOF' || { echo "Python 3.9 or newer is required"; exit 1; }
import sys; v = sys.version_info; print(f"python {v.major}.{v.minor}.{v.micro}"); sys.exit(0 if v >= (3, 9) else 1)
EOF

# What this household calls its assistant, for the lines below: an installed config.json says it, a new install starts with
# the template's name. In a family the name chosen on the Settings page counts first (2.1.2). Asked of the clone's own code; "Jarvis" when there is no answer.
WHO="$("$PY" -I - "$SRC" "$PREFIX/config.json" "$SRC/deploy/config.hub.json" "$FAMILY_JSON" 2>/dev/null <<'EOF' || true
import json, os, sys
sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
import name_link
print(name_link.from_door(sys.argv[4]) or name_link.name(json.load(open(sys.argv[2] if os.path.isfile(sys.argv[2]) else sys.argv[3]))))
EOF
)"; WHO="${WHO:-Jarvis}"

# apt packages for the options below: only what is missing. NodeSource's nodejs brings its own npm and refuses Debian's.
need_node() {
  command -v apt-get >/dev/null || return 0
  command -v git >/dev/null || apt-get install -y git >/dev/null 2>&1 || echo "could not install git"
  command -v node >/dev/null || apt-get install -y nodejs >/dev/null 2>&1 || echo "could not install nodejs"
  command -v npm >/dev/null || apt-get install -y npm >/dev/null 2>&1 || echo "could not install npm"
}

NEW_HUB=1; [ ! -f "$PREFIX/config.json" ] || NEW_HUB=0
mkdir -p "$PREFIX"
SAME=0; [ "$(cd "$SRC" && pwd -P)" = "$(cd "$PREFIX" && pwd -P)" ] && SAME=1
FAMILY_ON=0; [ -f "$FAMILY_JSON" ] && FAMILY_ON=1

# Root never runs code from $PREFIX and never writes files into it (1.9.2). Hearth's own user can write that folder, so a
# script, a Python module or a link planted there would otherwise be run, or followed, as root on the next install. Root
# runs only what is in this folder (the git clone); everything that happens inside $PREFIX happens as the service user.
as_svc() { if [ "$SYSTEMD" = 1 ]; then sudo -u "$SVC_USER" env HOME="$PREFIX" "$@"; else "$@"; fi; }

place_files() {
if [ "$SAME" = 0 ]; then   # (run from the installed copy, e.g. just --keys: nothing to copy)
# code and viewer are replaced; your data is kept
for f in "$SRC"/*.py "$SRC"/README.md "$SRC"/VERSION "$SRC"/CHANGELOG.md; do                         # every module that ships (a missing one only loses its tools)
  [ -f "$f" ] && install -m 0644 "$f" "$PREFIX/$(basename "$f")"
done
mkdir -p "$PREFIX/tests"; [ -d "$SRC/tests" ] && cp -a "$SRC/tests/." "$PREFIX/tests/"
[ -d "$SRC/agent" ] && { mkdir -p "$PREFIX/agent"; cp -a "$SRC/agent/." "$PREFIX/agent/"; }   # the hands agent Jarvis hands out to computers
rm -rf "$PREFIX/viewer.new"; cp -a "$SRC/viewer" "$PREFIX/viewer.new"
rm -f "$PREFIX/viewer.new/graph-data.js"
[ -f "$PREFIX/viewer/graph-data.js" ] && cp "$PREFIX/viewer/graph-data.js" "$PREFIX/viewer.new/"
if [ -d "$PREFIX/viewer/vendor/esm" ] && [ ! -d "$SRC/viewer/vendor/esm" ]; then   # keep the 3D libraries setup_vendor.py made
  cp -a "$PREFIX/viewer/vendor/esm" "$PREFIX/viewer.new/vendor/esm"
  "$PY" - "$PREFIX/viewer/vendor/VERSIONS.txt" "$PREFIX/viewer.new/vendor/VERSIONS.txt" <<'PYEOF'
import sys
b, e = "# ---- ESM (setup_vendor.py) BEGIN ----", "# ---- ESM (setup_vendor.py) END ----"
old = open(sys.argv[1], encoding="utf-8").read()
if b in old and e in old:
    new = open(sys.argv[2], encoding="utf-8").read()
    open(sys.argv[2], "w", encoding="utf-8").write(new.rstrip("\n") + "\n\n" + old[old.index(b):old.index(e) + len(e)] + "\n")
PYEOF
fi
rm -rf "$PREFIX/viewer.old"; [ -d "$PREFIX/viewer" ] && mv "$PREFIX/viewer" "$PREFIX/viewer.old"
mv "$PREFIX/viewer.new" "$PREFIX/viewer"; rm -rf "$PREFIX/viewer.old"
mkdir -p "$PREFIX/deploy"; cp -a "$SRC/deploy/." "$PREFIX/deploy/"
[ -d "$SRC/workshop" ] && { rm -rf "$PREFIX/workshop"; mkdir -p "$PREFIX/workshop"; cp -a "$SRC/workshop/." "$PREFIX/workshop/"; }   # the Workshop's sandboxed stage page and its kit (never served as files)
while read -r old; do                                                  # what earlier versions had and this one does not
  case "$old" in ""|\#*|/*|*..*) ;; *) rm -f -- "$PREFIX/$old" ;; esac
done < "$SRC/deploy/retired.txt"
while read -r mac; do                                                  # what only the hub inside Hearth for Mac uses (2.6.0)
  case "$mac" in ""|\#*|/*|*..*) ;; *) rm -f -- "$PREFIX/$mac" ;; esac
done < "$SRC/deploy/mac-only.txt"
rm -rf "$PREFIX/bays/__pycache__"; rmdir "$PREFIX/bays" 2>/dev/null || true         # nothing of ours lives there any more; a file of yours keeps it
fi
mkdir -p "$PREFIX/data"; chmod 700 "$PREFIX/data"                     # tokens, documents, the schedule: never served
if [ ! -f "$PREFIX/config.json" ]; then
  install -m 0640 "$SRC/deploy/config.hub.json" "$PREFIX/config.json"
  echo "config.json: new, from deploy/config.hub.json (brain/voice/ears on your LAN servers)"
else
  echo "config.json: kept (yours). The shipped hub config is in deploy/config.hub.json for comparison."
  # upgrades: add any top-level block yours doesn't have yet (e.g. "web"), never touching what is there
  "$PY" - "$PREFIX/config.json" "$SRC/deploy/config.hub.json" "$FAMILY_ON" <<'EOF'
import json, os, sys
mine, hub = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
# family mode: the phone PIN lives in the front door (as a hash), so config.json has none on purpose
moved = {("telephony", "pin")} if sys.argv[3] == "1" else set()
# a server that never chose a name for its assistant keeps the one it has always had; "Hearth" is for new installs only (2.0.4)
moved.add(("app", "name"))
added = [k for k in hub if k not in mine]
if "app" in added:
    hub["app"].pop("name", None)
for k in added:
    mine[k] = hub[k]
for k, v in hub.items():                       # new settings inside a block you already have (e.g. web.home_location)
    if isinstance(v, dict) and isinstance(mine.get(k), dict) and k != "profiles":     # new brains join the shelf; yours are never changed
        for sub in v:
            # 2.0.5: the template's example brains (192.0.2.x) and their nicknames never come back once they were cleared away
            if k == "brains" and "//192.0.2." in str((v[sub] or {}).get("base_url")) or k == "brain_aliases" and v[sub] not in (mine.get("brains") or {}):
                continue
            if sub not in mine[k] and (k, sub) not in moved:
                mine[k][sub] = v[sub]; added.append(f"{k}.{sub}")
tel = mine.get("telephony") if isinstance(mine.get("telephony"), dict) else {}
gone = [] if tel.get("hotline_agent_id") else [k for k in ("hotline", "graceline") if k in tel]     # Retell's hotline is gone; where it was on, retell_line.py takes it down first
for k in gone:
    tel.pop(k)
if added or gone:
    json.dump(mine, open(sys.argv[1], "w"), indent=2)
if gone:
    print("config.json: taken out " + ", ".join(f"telephony.{k}" for k in gone) + " (the hosted line only makes calls now)")
if added:
    print("config.json: added " + ", ".join(added) + " from the shipped hub config")
EOF
fi
if [ ! -d "$PREFIX/notes" ]; then cp -a "$SRC/notes" "$PREFIX/notes"; echo "notes/: sample notes installed (replace with yours)"; else echo "notes/: kept"; fi
mkdir -p "$PREFIX/logs" "$PREFIX/voice-cache"
}

if [ "$SAME" = 1 ]; then say "Files already in $PREFIX (run from the installed copy): not copying"; else say "Installing files into $PREFIX"; fi
if [ "$SYSTEMD" = 1 ]; then
  id "$SVC_USER" >/dev/null 2>&1 || useradd --system --home-dir "$PREFIX" --shell /usr/sbin/nologin "$SVC_USER"
  chown -hR "$SVC_USER:$SVC_USER" "$PREFIX"            # (-h: a link in there is re-owned itself, never what it points at)
  FROM="$SRC"
  if [ "$SAME" = 0 ]; then
    # the clone is usually in someone's home, which the service user cannot read: root makes a plain copy it can
    STAGE="$(mktemp -d)"
    tar -C "$SRC" --exclude=./.git --exclude=node_modules --exclude=__pycache__ -cf - . | tar -C "$STAGE" --no-same-owner -xf -
    chmod -R a+rX,go-w "$STAGE"; FROM="$STAGE"
  fi
  sudo -u "$SVC_USER" env HOME="$PREFIX" SRC="$FROM" PREFIX="$PREFIX" PY="$PY" SAME="$SAME" FAMILY_ON="$FAMILY_ON" \
    bash -c "set -euo pipefail; cd /; $(declare -f place_files); place_files"
else
  place_files
fi

# ---- optional pieces on this machine (1.23.0): asked once on an interactive install, never on a scripted one
LOCAL=/opt/hearth-local
can_ask() { [ "$QUESTIONS" = 1 ] && [ "$SYSTEMD" = 1 ] && [ -t 0 ] && ! grep -qx "$1" "$LOCAL/asked" 2>/dev/null; }
ask_once() {   # ask_once KEY "question" -> 0 for yes. Remembered in /opt/hearth-local/asked so upgrades don't ask again.
  can_ask "$1" || return 1
  install -d -m 0755 "$LOCAL"; echo "$1" >> "$LOCAL/asked"
  local a=""; read -r -p "$2 [y/N] " a || a=""
  case "$a" in [Yy]*) return 0 ;; *) return 1 ;; esac
}
has_voice_server() {   # the voice Hearth boots with already has a server address (not the shipped placeholder)
  "$PY" -I -c 'import json,sys; c=json.load(open(sys.argv[1])); p=c.get("profiles") or {}
v=(p.get(c.get("boot_voice") or c.get("mode") or "network") or {}).get("voice") or {}
u=str(v.get("url") or ""); sys.exit(0 if v.get("kind") in ("macos-say", "kokoro-local") or (u and "PUT" not in u.upper() and "192.168.1.6:" not in u and "//192.0.2." not in u) else 1)' "$PREFIX/config.json" 2>/dev/null
}
has_hearing_server() {   # the ears Hearth boots with already work: a real server address, or Whisper on this machine
  "$PY" -I -c 'import json,sys; c=json.load(open(sys.argv[1])); p=c.get("profiles") or {}
h=(p.get(c.get("boot_ears") or c.get("mode") or "network") or {}).get("hearing") or {}
u=str(h.get("url") or ""); b=str(h.get("backend") or "")
sys.exit(0 if b in ("faster-whisper", "mlx-whisper", "auto") or (u and "PUT" not in u.upper() and "192.168.1.6:" not in u and "//192.0.2." not in u) else 1)' "$PREFIX/config.json" 2>/dev/null
}
NEED_VOICE=0; NEED_EARS=0      # 1.25.0: one question for speaking and listening
[ "$WITH_VOICE" = 0 ] && [ ! -f "$LOCAL/kokoro/kokoro-v1.0.onnx" ] && ! has_voice_server && NEED_VOICE=1
[ "$WITH_EARS" = 0 ] && [ ! -d "$PREFIX/.venv" ] && ! has_hearing_server && NEED_EARS=1
if { [ "$NEED_VOICE" = 1 ] || [ "$NEED_EARS" = 1 ]; } && can_ask voice; then
  talk "Speaking and listening on this machine?"
  [ "$NEED_VOICE" = 1 ] && echo "  Speaking: Kokoro, $WHO's own voice (about 350 MB)."
  [ "$NEED_EARS" = 1 ] && echo "  Listening: Whisper, for the page's microphone, voice notes and calls (about 2 GB; the phone apps use"
  [ "$NEED_EARS" = 1 ] && echo "  the phone's own dictation either way)."
  echo "Both run on this machine's CPU, downloaded once, with nothing else to set up. Skip this if you already run a"
  echo "speech server (Speaches, Kokoro-FastAPI, mlx-audio). Later: --with-local-voice / --with-local-ears."
  if ask_once voice "Set them up on this machine?"; then
    [ "$NEED_VOICE" = 1 ] && WITH_VOICE=1
    [ "$NEED_EARS" = 1 ] && WITH_EARS=1
  fi
fi
if [ "$WITH_VOICE" = 1 ]; then
  say "Local voice: Kokoro on this machine's CPU (one-time downloads: PyPI, and the model files from GitHub, SHA-256 checked)"
  apt-get install -y python3-venv >/dev/null 2>&1 || true
  SYSPY=/usr/bin/python3; [ -x "$SYSPY" ] || SYSPY="$PY"      # the python every family member's Jarvis runs
  install -d -m 0755 "$LOCAL" "$LOCAL/kokoro"
  [ -x "$LOCAL/venv/bin/python" ] || "$SYSPY" -m venv "$LOCAL/venv"
  "$LOCAL/venv/bin/pip" install --quiet --upgrade pip kokoro-onnx==0.6.1
  "$SYSPY" "$SRC/deploy/fetch_kokoro.py" "$LOCAL/kokoro"
  chmod -R a+rX,go-w "$LOCAL"
  as_svc "$PY" "$SRC/deploy/fetch_kokoro.py" --config "$PREFIX/config.json" "$LOCAL"
fi

if [ "$WITH_EARS" = 1 ]; then
  say "Local ears: faster-whisper on this VM's CPU (one-time downloads from PyPI and Hugging Face)"
  apt-get install -y python3-venv >/dev/null 2>&1 || true
  [ -x "$PREFIX/.venv/bin/python" ] || as_svc "$PY" -m venv "$PREFIX/.venv"
  as_svc "$PREFIX/.venv/bin/pip" install --quiet --upgrade pip faster-whisper==1.2.1
  as_svc env HF_HOME="$PREFIX/.cache/huggingface" HF_HUB_OFFLINE=0 "$PREFIX/.venv/bin/python" - <<'EOF'
from faster_whisper import WhisperModel
for name in ("small", "large-v3-turbo"):
    WhisperModel(name, device="cpu", compute_type="int8"); print("downloaded", name)
EOF
  as_svc "$PREFIX/.venv/bin/python" - "$PREFIX/config.json" <<'EOF'
import json, sys
p = sys.argv[1]; c = json.load(open(p))
c.setdefault("profiles", {}).setdefault("local", {"label": "This VM"})["hearing"] = {
    "backend": "faster-whisper", "model": "mlx-community/whisper-large-v3-turbo",
    "wake_model": "mlx-community/whisper-small-mlx", "language": "en"}
h = ((c["profiles"].get(c.get("boot_ears") or c.get("mode") or "network") or {}).get("hearing") or {})
u = str(h.get("url") or "")
if c.get("boot_ears") != "local" and (not u or "PUT" in u.upper() or "192.168.1.6:" in u or "//192.0.2." in u):
    c["boot_ears"] = "local"            # 1.25.0: no ears server set, so these become Hearth's ears
    print("config.json: the assistant now listens with Whisper on this machine (profiles.local.hearing, boot_ears = local).")
else:
    print("config.json: added profiles.local.hearing (faster-whisper). Your ears server stays the default; set boot_ears to 'local' to switch.")
json.dump(c, open(p, "w"), indent=2)
EOF
  PY_RUN="$PREFIX/.venv/bin/python"
else
  PY_RUN="$PY"
  [ -x "$PREFIX/.venv/bin/python" ] && PY_RUN="$PREFIX/.venv/bin/python"
fi

if [ "$WITH_CHROMIUM" = 1 ]; then
  say "Chromium for preflight's live browser checks"
  if command -v apt-get >/dev/null; then
    apt-get update -qq
    if [ -r /etc/os-release ] && . /etc/os-release && [ "${ID:-}" = ubuntu ]; then
      # Ubuntu's chromium is a snap, and snaps refuse to run for a service user whose home is outside /home
      # (jarvis lives in $PREFIX), so both live-browser checks would fail. Use Google Chrome's plain .deb.
      if ! command -v google-chrome-stable >/dev/null; then
        tmpd="$(mktemp -d)"
        curl -fsSL -o "$tmpd/chrome.deb" https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb \
          && apt-get install -y "$tmpd/chrome.deb" >/dev/null 2>&1 \
          && echo "google-chrome-stable installed (Ubuntu: avoids the chromium snap)" \
          || echo "could not install Google Chrome; preflight will WARN on the two live browser checks"
        rm -rf "$tmpd"
      fi
      snap list chromium >/dev/null 2>&1 && snap remove chromium >/dev/null 2>&1 && echo "removed the chromium snap"
    else
      (apt-get install -y chromium >/dev/null 2>&1 || apt-get install -y chromium-browser >/dev/null 2>&1) \
        && echo "chromium installed" || echo "could not install chromium; preflight will WARN on the two live browser checks"
    fi
  fi
fi

if [ "$SYSTEMD" = 1 ] && [ "$WITH_FFMPEG" = 1 ] && command -v apt-get >/dev/null && ! command -v ffmpeg >/dev/null; then
  say "ffmpeg (Telegram voice notes): downloading from your apt mirror (skip with --no-ffmpeg)"
  apt-get install -y ffmpeg >/dev/null 2>&1 && echo "ffmpeg installed" || echo "could not install ffmpeg; Telegram voice notes fall back to text"
fi

if [ "$SYSTEMD" = 1 ] && command -v apt-get >/dev/null && ! command -v pdftotext >/dev/null; then
  say "pdftotext (reading PDFs sent from the app): downloading poppler-utils from your apt mirror"
  apt-get install -y poppler-utils >/dev/null 2>&1 && echo "pdftotext installed" || echo "could not install poppler-utils; the app's PDFs can't be read until it is there"
fi

# Website teardowns and the Studio run on exactly the versions this release was tested with. When a release moves to newer ones
# (2.0.3 did: the old ones had published security holes), the copies already here are brought along; nothing new is switched on.
if [ "$SYSTEMD" = 1 ] && command -v npm >/dev/null; then
  for t in "rea rea-agents REA_PIN takeapart.py setup_rea.py" "hyperframes hyperframes HF_PIN studio.py setup_video.py"; do
    read -r home pkg pin src setup <<<"$t"
    have="$(sed -n 's/^ *"version": *"\([^"]*\)".*/\1/p' "$PREFIX/.jarvis-tools/$home/node_modules/$pkg/package.json" 2>/dev/null | head -1 || true)"      # not installed: nothing to bring along
    want="$(sed -n "s/^$pin = \"\([^\"]*\)\".*/\1/p" "$PREFIX/$src")"
    [ -n "$have" ] && [ "$have" != "$want" ] || continue
    say "$pkg: $have is here, this release needs $want: updating it from the npm registry (no install scripts)"
    as_svc "$PY" "$PREFIX/$setup" || echo "$pkg was not updated (that feature stays off until it is: sudo ./deploy/install.sh --with-builders --with-studio)"
  done
fi

if [ "$WITH_SCULTA" = 1 ] || { [ -d /opt/hearth-sculta ] && ! JARVIS_CONFIG="$PREFIX/config.json" "$PY" -B "$SRC/setup_sculta.py" --check >/dev/null 2>&1; }; then
  say "Sculta: the modelling engine"
  JARVIS_CONFIG="$PREFIX/config.json" "$PY" -B "$SRC/setup_sculta.py" || echo "Sculta is not installed"
fi

if [ "$WITH_BUILDERS" = 1 ] && command -v apt-get >/dev/null; then
  say "Builders: git, Node, OpenCode, REA"
  need_node
  NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)"
  [ "$NODE_MAJOR" -ge 22 ] 2>/dev/null || echo "Node $NODE_MAJOR is older than 22: REA needs 22.23+ (NodeSource 22.x: see deploy/sections/B.md)"
  command -v opencode >/dev/null || { echo "downloading opencode-ai 1.19.6 from the npm registry"; npm install -g --no-audit --no-fund --no-update-notifier opencode-ai@1.19.6 >/dev/null 2>&1; }
  echo "opencode: $(opencode --version 2>/dev/null || echo missing)"
  if [ "$SYSTEMD" = 1 ]; then
    as_svc "$PY" "$PREFIX/setup_rea.py" || echo "REA not installed (website teardowns stay off)"
  fi
fi

# The Workshop's stage page and its kit are a pair, and the kit is bundled (with three.js) by setup_vendor.py. When a release
# changes the kit (1.6.0 did: gesture control), the bundle already here is from the old one, so it is made again.
if [ "$WITH_VENDOR" = 0 ] && [ -f "$PREFIX/viewer/vendor/esm/workshop-stage.js" ] && ! as_svc "$PY" "$PREFIX/setup_vendor.py" --stage-fresh; then
  echo "The Workshop's stage changed in this release: bundling it again (the same step as --vendor; it needs npm and the internet)."
  WITH_VENDOR=1
fi

if [ "$WITH_VENDOR" = 1 ]; then
  say "The 3D libraries for the main page: downloading the exact npm tarballs (verified against their sha512)"
  need_node
  as_svc "$PY" "$PREFIX/setup_vendor.py" || echo "3D libraries not installed: the page shows a banner and the assistant still answers"
fi

if [ "$WITH_STUDIO" = 1 ]; then
  say "The Studio (videos): ffmpeg and fonts from your apt mirror, HyperFrames + GSAP from the npm registry (exact versions, no install scripts)"
  if command -v apt-get >/dev/null; then
    command -v ffmpeg >/dev/null || apt-get install -y ffmpeg >/dev/null 2>&1 || echo "could not install ffmpeg"
    need_node
    apt-get install -y fontconfig fonts-inter fonts-liberation2 >/dev/null 2>&1 || echo "could not install the fonts (films will use whatever fonts are here)"
  fi
  NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)"
  [ "$NODE_MAJOR" -ge 22 ] 2>/dev/null || echo "Node $NODE_MAJOR is older than 22: HyperFrames needs 22+ (NodeSource 22.x: see deploy/sections/B.md)"
  as_svc "$PY" "$PREFIX/setup_video.py" || echo "the Studio is not ready (videos stay off; everything else works)"
fi
if [ -d "$PREFIX/viewer/vendor/esm" ] && [ ! -f "$PREFIX/viewer/vendor/esm/workshop-stage.js" ]; then
  echo "note: the Workshop's 3D stage is not bundled yet (new in 1.1.0). Run once: sudo ./deploy/install.sh --vendor"
elif [ -f "$PREFIX/viewer/vendor/esm/workshop-stage.js" ] && ! as_svc "$PY" "$PREFIX/setup_vendor.py" --stage-fresh; then
  echo "note: the Workshop's 3D stage could not be bundled again, so the Workshop is off until it is. Run: sudo ./deploy/install.sh --vendor"
fi

# The setup scripts change config.json (and, in a family, other people's and the front door's), so they run as root: the
# clone's copy of each, told where the installed config is. Run from the installed copy there is no clone, so then they
# run as the service user (enough for this Hearth's own config.json).
setup_py() {
  local script="$1"; shift
  if [ "$SAME" = 1 ]; then as_svc "$PY" "$PREFIX/$script" "$@"
  else JARVIS_CONFIG="$PREFIX/config.json" PYTHONDONTWRITEBYTECODE=1 "$PY" "$SRC/$script" "$@"; fi
}

# 1.24.0: a fresh install whose everyday brain is still the template's example asks once where Hearth should think
if [ "$MODEL" = 0 ] && [ "$SYSTEMD" = 1 ] && [ "$QUESTIONS" = 1 ] && [ -t 0 ] && \
   "$PY" -I -c 'import json,sys; b=(json.load(open(sys.argv[1])).get("brains") or {}).get("network") or {}; sys.exit(0 if str(b.get("base_url","")).startswith(("http://192.0.2.", "http://192.168.1.230:8000/", "http://192.168.1.209:", "http://192.168.1.6:")) or not b.get("base_url") else 1)' "$PREFIX/config.json" 2>/dev/null \
   && can_ask brain; then
  install -d -m 0755 "$LOCAL"; echo brain >> "$LOCAL/asked"
  MODEL=1
fi
if [ "$MODEL" = 1 ]; then
  talk "$WHO's brain: a model server in your home, or a cloud service with an API key"
  # (2.4.2: web search is asked about once, further down, when that question is still to come)
  if [ -t 0 ]; then setup_py setup_model.py $(can_ask search && echo --search-later) || true
  else echo "skipped: --model needs a terminal (run it in a terminal: sudo ./deploy/install.sh --model)"; fi
fi

if [ "$KEYS" != 0 ]; then
  talk "Keys and settings"
  if [ "$KEYS" = 3 ] && [ -z "$KEYS_ONLY" ]; then echo "skipped: --keys-only needs the items to ask for, e.g. --keys-only claude"
  elif [ -t 0 ]; then setup_py setup_keys.py $( [ "$KEYS" = 2 ] && echo --all ) ${KEYS_ONLY:+--only "$KEYS_ONLY"} || true
  else echo "skipped: --keys needs a terminal (run it in a terminal: sudo ./deploy/install.sh --keys)"; fi
fi

if [ "$OUTSIDE" = 1 ]; then
  talk "The outside door (Cloudflare Access)"
  if [ -t 0 ]; then setup_py setup_outside.py --from-installer || true
  else echo "skipped: --outside needs a terminal (run it in a terminal: sudo ./deploy/install.sh --outside)"; fi
fi

if [ "$APP" = 1 ]; then
  talk "Notifications for the $WHO app (Apple push)"
  if [ -t 0 ]; then setup_py setup_app.py --from-installer || true
  else echo "skipped: --app needs a terminal (run it in a terminal: sudo ./deploy/install.sh --app)"; fi
fi

if [ "$OUTSIDE_TOKEN" = 1 ]; then
  talk "The away-from-home key for the $WHO app (Cloudflare Access service token)"
  if [ -t 0 ]; then setup_py setup_app.py --outside-token --from-installer || true
  else echo "skipped: --outside-token needs a terminal (run it in a terminal: sudo ./deploy/install.sh --outside-token)"; fi
fi

# ---- 1.23.0: where a family's shared data lives, when config.json has no Postgres yet
has_db() { "$PY" -I -c 'import json,sys; d=json.load(open(sys.argv[1])).get("database") or {}; p=str(d.get("password") or ""); sys.exit(0 if d.get("url") and p and "PUT-" not in p else 1)' "$PREFIX/config.json" 2>/dev/null; }
if [ "$SYSTEMD" = 1 ] && { [ -n "$FAMILY" ] || [ -f "$FAMILY_JSON" ]; } && ! has_db; then
  if [ -z "$FAMILY_DB" ] && can_ask familydb; then
    talk "Where should the family's shared data live?"
    echo "  1) SQLite files on this machine (recommended): nothing more to install. Everyone's $WHO lives on this hub."
    echo "  2) PostgreSQL, installed on this machine now: also needed later for a standby copy of $WHO, or a $WHO"
    echo "     moved onto someone's own computer."
    echo "  3) A PostgreSQL you already run elsewhere (asks for its address and password)."
    install -d -m 0755 "$LOCAL"; echo familydb >> "$LOCAL/asked"
    ans=""; read -r -p "Choose 1, 2 or 3 [1]: " ans || ans=""
    case "$ans" in 2) FAMILY_DB=here ;; 3) FAMILY_DB=existing ;; *) FAMILY_DB=sqlite ;; esac
  fi
  if [ "$FAMILY_DB" = here ]; then
    say "PostgreSQL on this machine (apt; it listens on 127.0.0.1 only)"
    apt-get install -y postgresql >/dev/null
    systemctl enable --now postgresql >/dev/null 2>&1 || true
    PGPW="$("$PY" -I -c 'import secrets; print(secrets.token_urlsafe(30))')"
    # the hub's own login may make databases and logins: the family setup makes one per person (deploy/family_setup.py)
    runuser -u postgres -- psql -v ON_ERROR_STOP=1 -q -v pw="$PGPW" <<'SQL'
select format('create role hearth login createdb createrole password %L', :'pw')
  where not exists (select 1 from pg_roles where rolname = 'hearth') \gexec
select format('alter role hearth login createdb createrole password %L', :'pw') \gexec
select 'create database hearth owner hearth' where not exists (select 1 from pg_database where datname = 'hearth') \gexec
SQL
    as_svc env PGPW="$PGPW" "$PY" -I - "$PREFIX/config.json" <<'EOF'
import base64, json, os, secrets, sys
p = sys.argv[1]; c = json.load(open(p))
d = c.get("database") or {}
sk = str(d.get("secret_key") or "")
c["database"] = dict(d, url="postgresql://hearth@127.0.0.1:5432/hearth", password=os.environ["PGPW"],
                     secret_key=sk if sk and "PUT-" not in sk else base64.b64encode(secrets.token_bytes(32)).decode(),
                     instance=d.get("instance") or "hub")
json.dump(c, open(p, "w"), indent=2)
print("config.json: the database is PostgreSQL on this machine (database.url, password made here, never shown)")
EOF
    unset PGPW
  elif [ "$FAMILY_DB" = existing ]; then
    talk "Your PostgreSQL"
    if [ -t 0 ]; then setup_py setup_keys.py --only database || true
    else echo "skipped: needs a terminal (sudo ./deploy/install.sh --keys-only database)"; fi
  fi
  if has_db; then
    say "Copying this $WHO's memory into the database (once; running it again skips what is there)"
    ( cd "$PREFIX" && as_svc "$PY_RUN" migrate_db.py ) || echo "the copy did not finish: cd $PREFIX && sudo -u $SVC_USER $PY_RUN migrate_db.py"
    FAMILY_DB=""                                  # a Postgres in config.json: the family setup uses it
  fi
fi

# ---- 1.23.0: web search and a way in (HTTPS, away from home) on this machine, asked once (deploy/setup_extras.py)
cfg_says() { "$PY" -I -c "import json,sys; c=json.load(open(sys.argv[1])); print(eval(sys.argv[2], {}, {'c': c}) or '')" "$PREFIX/config.json" "$1" 2>/dev/null; }
if [ "$SYSTEMD" = 1 ] && [ "$WITH_SEARCH" = 0 ]; then
  SX="$(cfg_says "(c.get('web') or {}).get('searxng_url')")"
  case "$SX" in ""|*SEARXNG*|*searxng.example*|*PUT-*|http://192.168.1.208:8888|http://192.0.2.*)
    if can_ask search; then
      talk "Web search?"
      echo "With web search, $WHO can look things up and shows where it found them. It uses SearXNG, a free search server."
      echo "  1) Set one up here, for this machine only (it runs in Docker; about 250 MB, once)."
      echo "  2) I already run SearXNG: I'll type its address."
      echo "  3) Not now. The weather works without it. Later: sudo ./deploy/install.sh --with-search, or a free Firecrawl key in Settings, Connections"
      install -d -m 0755 "$LOCAL"; echo search >> "$LOCAL/asked"
      ans=""; read -r -p "Choose 1, 2 or 3 [3]: " ans || ans=""
      case "$ans" in 1) WITH_SEARCH=1 ;; 2) setup_py setup_model.py --search ask || true ;; *) setup_py setup_model.py --search off || true ;; esac
    fi ;;
  esac
fi
if [ "$WITH_SEARCH" = 1 ]; then
  [ "$UI" = 0 ] || say "Setting up web search (SearXNG, in Docker)"
  PYTHONDONTWRITEBYTECODE=1 "$PY" "$SRC/deploy/setup_extras.py" search --config "$PREFIX/config.json" \
    || echo "web search was not set up (see above); everything else works"
fi
if [ "$SYSTEMD" = 1 ] && [ -z "$REACH" ]; then
  PN="$(cfg_says "(c.get('server') or {}).get('public_name')")"
  case "$PN" in ""|*example.com|*example.ts.net)
    if can_ask reach; then
      talk "How will people reach $WHO?"
      echo "A browser needs HTTPS before it lets $WHO use the microphone, and away from home needs a way in."
      echo "  1) Tailscale: free for a family, a real HTTPS name, works away from home; each phone gets the Tailscale app."
      echo "  2) Cloudflare Tunnel: your own domain on Cloudflare, no app on the phones (add Cloudflare Access after)."
      echo "  3) I already have a reverse proxy (NPMplus, Nginx Proxy Manager, Caddy, Traefik) and will point it here."
      echo "  4) Not now: only at home, typing. Everything else works. Later: run the installer with --reach tailscale"
      install -d -m 0755 "$LOCAL"; echo reach >> "$LOCAL/asked"
      ans=""; read -r -p "Choose 1, 2, 3 or 4 [4]: " ans || ans=""
      case "$ans" in 1) REACH=tailscale ;; 2) REACH=cloudflare ;; esac
    fi ;;
  esac
fi
if [ -n "$REACH" ]; then
  [ "$UI" = 0 ] || talk "The way in: $REACH"
  if [ -t 0 ]; then
    PYTHONDONTWRITEBYTECODE=1 "$PY" "$SRC/deploy/setup_extras.py" reach "$REACH" --config "$PREFIX/config.json" \
      || echo "the way in was not set up (see above); $WHO still works on your home network"
  else echo "skipped: --reach needs a terminal (it signs this machine in)"; fi
fi

# ---- 1.26.0: signed updates. Root's own copy of who may sign releases; the repository's copy is read only the first time.
if [ "$SIGNED" = 1 ]; then
  say "Signed updates: only releases signed with the release key are installed from now on"
  if ! grep -qE '^hearth-release .*ssh-' "$SRC/deploy/release-signers" 2>/dev/null; then
    echo "deploy/release-signers has no key yet: nothing changed (the signer makes one with deploy/sign-release.sh --new-key)"
  elif [ -f /etc/hearth/allowed_signers ] && [ "$REPLACE_SIGNERS" = 0 ]; then
    echo "already on; this machine keeps its own list (/etc/hearth/allowed_signers). To take the repository's: --replace-signers"
  else
    install -d -m 0755 -o root -g root /etc/hearth
    grep -E '^hearth-release ' "$SRC/deploy/release-signers" > /etc/hearth/allowed_signers.new
    chown root:root /etc/hearth/allowed_signers.new; chmod 0644 /etc/hearth/allowed_signers.new
    mv /etc/hearth/allowed_signers.new /etc/hearth/allowed_signers
    echo "/etc/hearth/allowed_signers: $(wc -l < /etc/hearth/allowed_signers) key(s). Updates (by voice or ./deploy/update.sh) now need a signed release."
  fi
fi

say "Building the index"
( cd "$PREFIX" && as_svc "$PY_RUN" build.py )

if [ "$SYSTEMD" = 1 ]; then
  say "Service user and systemd unit"
  chown -hR "$SVC_USER:$SVC_USER" "$PREFIX"
  sed -e "s#/opt/knowledge-galaxy#$PREFIX#g" -e "s#^User=.*#User=$SVC_USER#" -e "s#^ExecStart=.*#ExecStart=$PY_RUN $PREFIX/server.py#" \
      -e "s#^ExecStartPre=.*#ExecStartPre=$PY_RUN $PREFIX/build.py#" "$SRC/deploy/knowledge-galaxy.service" > /etc/systemd/system/knowledge-galaxy.service
  FAMILY_MODE=0
  if [ -n "$FAMILY" ] || [ -f "$FAMILY_JSON" ]; then
    FAMILY_MODE=1                                 # family: this Jarvis is the first person's, behind the front door
    # the first person's port: from ROOT'S record of the family when there is one (1.10.0). family.json is the front
    # door's own file, and whatever it says goes into a sed command below: digits only, or the usual port.
    FREC="/etc/$B-family.json"; { [ -f "$FREC" ] && [ ! -L "$FREC" ]; } || FREC="$FAMILY_JSON"
    FPORT="$("$PY" -I -c "import json,sys; print(int(json.load(open(sys.argv[1]))['members'][0]['port']))" "$FREC" 2>/dev/null || echo 4701)"
    case "$FPORT" in ''|*[!0-9]*) FPORT=4701 ;; esac
    sed -i -e "s#^Environment=KG_HOST=.*#Environment=KG_HOST=127.0.0.1#" -e "s#^Environment=KG_PORT=.*#Environment=KG_PORT=$FPORT#" \
      /etc/systemd/system/knowledge-galaxy.service
  fi
  systemctl daemon-reload
  systemctl enable knowledge-galaxy >/dev/null 2>&1
  systemctl restart knowledge-galaxy
  if [ "$FAMILY_MODE" = 1 ]; then
    talk "Family: everyone's $WHO and the sign-in"
    command -v setfacl >/dev/null || apt-get install -y acl >/dev/null 2>&1 || true     # SQLite family files (1.23.0)
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 "$PY" "$SRC/deploy/family_setup.py" --hub "$PREFIX" --hub-python "$PY_RUN" ${FAMILY_CODES:+--new-codes} \
      ${FAMILY:+--members "$FAMILY"} ${FAMILY_NAME:+--family-name "$FAMILY_NAME"} \
      $(case "$FAMILY_DB" in sqlite|files) echo --family-db "$FAMILY_DB" ;; esac) | ui_plain_heads
  fi
  # 1.25.0: announce the hub on the home network (Bonjour/mDNS, _hearth._tcp) so the apps find it without an address
  if [ "$DISCOVERY" = 1 ]; then
    if ! command -v avahi-daemon >/dev/null; then
      say "Letting the $WHO apps find this hub on your home network (apt: avahi-daemon; --no-discovery skips it)"
      apt-get install -y avahi-daemon >/dev/null 2>&1 || echo "avahi-daemon could not be installed: the apps need the hub's address typed in"
    fi
    if [ -d /etc/avahi/services ]; then
      "$PY" -I "$SRC/deploy/avahi_service.py" "$PREFIX/config.json" 4700 > /etc/avahi/services/hearth.service.tmp \
        && mv /etc/avahi/services/hearth.service.tmp /etc/avahi/services/hearth.service && chmod 644 /etc/avahi/services/hearth.service
      systemctl enable --now avahi-daemon >/dev/null 2>&1 || true
      systemctl reload avahi-daemon >/dev/null 2>&1 || true
    fi
  else
    rm -f /etc/avahi/services/hearth.service
  fi
  # 1.10.1: a family dialplan written before this release dropped the hyphen from the app name, so every call but the
  # first person's was hung up on after a right code. Mend that one line in place (a fixed string, nothing else touched).
  ADP=/etc/asterisk/extensions.conf
  if [ -f "$ADP" ] && [ ! -L "$ADP" ] && grep -qF 'FILTER(abcdefghijklmnopqrstuvwxyz0123456789-,' "$ADP"; then
    say "Phone line: mending the family dialplan (1.10.1)"
    cp -p "$ADP" "$ADP.before-1.10.1"
    sed -i 's/FILTER(abcdefghijklmnopqrstuvwxyz0123456789-,/FILTER(a-z0-9\\-,/' "$ADP"
    if command -v asterisk >/dev/null; then asterisk -rx "dialplan reload" >/dev/null 2>&1 || echo "reload Asterisk's dialplan yourself: sudo asterisk -rx 'dialplan reload'"; fi
    echo "calls now reach everyone's own $WHO (the old file is kept as $ADP.before-1.10.1)"
  fi
  if [ "$FIREWALL" = 1 ] && ! command -v ufw >/dev/null; then          # 2.0.5: Debian has none, and --firewall did nothing there, silently
    say "Installing the firewall (ufw) from your apt mirror"
    { command -v apt-get >/dev/null && apt-get install -y ufw >/dev/null 2>&1; } || echo "the firewall was NOT changed: ufw could not be installed. Install it (apt install ufw) and run this again."
  fi
  if [ "$FIREWALL" = 1 ] && command -v ufw >/dev/null; then
    say "Firewall"
    # Which network is "home"? LAN_CIDR=... says so; otherwise it is the network of the address this machine uses to reach
    # the rest of the world (1.18.0: it used to be assumed to be 192.168.1.0/24, which on any other network shut SSH out).
    if [ -z "$LAN_CIDR" ]; then
      DEV="$(ip -o -4 route show default 2>/dev/null | sed -n 's/.* dev \([^ ]*\).*/\1/p' | head -1 || true)"
      ADDR="$(if [ -n "$DEV" ]; then ip -o -4 addr show dev "$DEV" 2>/dev/null | sed -n 's/.* inet \([^ ]*\).*/\1/p' | head -1 || true; fi)"
      LAN_CIDR="$("$PY" -I -c '
import ipaddress, sys
try:
    net = ipaddress.ip_interface(sys.argv[1]).network
    print(net if net.is_private and 16 <= net.prefixlen <= 30 else "")
except Exception:
    print("")
' "${ADDR:-}")"
    fi
    # Whoever is typing this over SSH must still be inside the allowed network afterwards.
    FROM="$(who -m 2>/dev/null | sed -n 's/.*(\([0-9.]*\)).*/\1/p' | head -1)"
    INSIDE="$("$PY" -I -c '
import ipaddress, sys
try:
    net = ipaddress.ip_network(sys.argv[1])
    print("yes" if not sys.argv[2] or ipaddress.ip_address(sys.argv[2]) in net else "no")
except Exception:
    print("bad")
' "${LAN_CIDR:-x}" "${FROM:-}")"
    if [ -z "$LAN_CIDR" ] || [ "$INSIDE" = bad ]; then
      echo "the firewall was NOT changed: I could not tell which network is your home network."
      echo "say which, for example:  sudo LAN_CIDR=192.168.1.0/24 ./deploy/install.sh --firewall"
    elif [ "$INSIDE" = no ]; then
      echo "the firewall was NOT changed: you are connected from $FROM, which is outside $LAN_CIDR, and would be shut out."
      echo "give the network you are on:  sudo LAN_CIDR=<your network> ./deploy/install.sh --firewall"
    else
      ufw allow from "$LAN_CIDR" to any port 22 proto tcp >/dev/null      # keep SSH from the LAN BEFORE turning anything on
      [ -n "$NPMPLUS_IP" ] && ufw allow from "$NPMPLUS_IP" to any port 4700 proto tcp >/dev/null
      ufw allow from "$LAN_CIDR" to any port 4700 proto tcp >/dev/null
      ufw deny 4700/tcp >/dev/null
      if ufw status | grep -q "Status: inactive"; then
        ufw default deny incoming >/dev/null; ufw default allow outgoing >/dev/null
        ufw --force enable >/dev/null && echo "firewall turned on (it was off, so the rules above did nothing until now)"
      fi
      echo "port 4700: allowed from ${NPMPLUS_IP:+$NPMPLUS_IP and }$LAN_CIDR only; SSH (22): from $LAN_CIDR only; everything else coming in: refused"
    fi
  fi
  # "Jarvis, update yourself" (1.7.0). Root's side of it lives outside Hearth's folder and is written from THIS folder (the
  # git clone), never from the installed copy, which Hearth's own user can write. Every install refreshes it when it is on.
  if [ "$SELF_UPDATE" = on ]; then
    say "Updating by voice: on"
    PYTHONDONTWRITEBYTECODE=1 "$PY" "$SRC/deploy/setup_update.py" --on --prefix "$PREFIX" --family-json "$FAMILY_JSON" || echo "self-update was NOT switched on (see above)"
  elif [ "$SELF_UPDATE" = off ]; then
    say "Updating by voice: off"
    PYTHONDONTWRITEBYTECODE=1 "$PY" "$SRC/deploy/setup_update.py" --off || true
  elif [ -f "/etc/$B-update.conf" ]; then
    PYTHONDONTWRITEBYTECODE=1 "$PY" "$SRC/deploy/setup_update.py" --refresh --prefix "$PREFIX" --family-json "$FAMILY_JSON" || true
  fi
  # nightly backups (1.27.0): root's copy of the script lives outside Hearth's folder; every install refreshes it when they are on
  PYTHONDONTWRITEBYTECODE=1 "$PY" "$SRC/deploy/backup.py" --refresh --hub "$PREFIX" || true
  # 2.1.0: the Settings page of a hub without a family may switch the nightly backup on and off (root's helper; nothing else)
  if [ "$FAMILY_MODE" != 1 ]; then
    PYTHONDONTWRITEBYTECODE=1 "$PY" "$SRC/deploy/family_setup.py" --hub "$PREFIX" --page-helper "$SVC_USER" || echo "note: the backup can't be switched from the Settings page"
  fi
  say "Waiting for $WHO"
  if [ "$FAMILY_MODE" = 1 ]; then
    for i in $(seq 1 30); do curl -fs -o /dev/null http://127.0.0.1:4700/frontdoor/health && break; sleep 1; done
  else
    for i in $(seq 1 30); do curl -fs -o /dev/null http://127.0.0.1:4700/ && break; sleep 1; done
  fi
  systemctl --no-pager --lines=8 status knowledge-galaxy | sed -n '1,12p' || true
  if [ "$UI" = 1 ]; then say "Checking that everything works"; else say "Preflight"; fi
  ( cd "$PREFIX" && sudo -u "$SVC_USER" env HF_HOME="$PREFIX/.cache/huggingface" "$PY_RUN" preflight.py ) || true
  echo
  SETCODE=""            # 2.1.0: a one-time code to choose the passcode of the Settings page; only for someone who is here to read it
  if [ "$FAMILY_MODE" != 1 ] && { [ -t 1 ] || [ "$UI" = 1 ]; }; then
    SETCODE="$(as_svc env JARVIS_CONFIG="$PREFIX/config.json" PYTHONDONTWRITEBYTECODE=1 "$PY_RUN" "$PREFIX/settings_link.py" --if-none 2>/dev/null || true)"
  fi
  # (audit 2: both files below are the service user's to write, and root prints what it finds in them: a name is a name, a count is a number)
  PUBLIC_NAME="$("$PY" -I -c "import json, re; n = str((json.load(open('$PREFIX/config.json')).get('server') or {}).get('public_name') or ''); print(n if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.:-]{0,252}', n) else '')" 2>/dev/null || true)"
  if [ "$UI" = 1 ]; then
    ui_checks
    case "$PUBLIC_NAME" in ""|*example.com) AT="http://$(hostname -I 2>/dev/null | awk '{print $1}'):4700/" ;; *) AT="https://$PUBLIC_NAME/" ;; esac
    COUNTS="$("$PY" -I -c "import json; d=json.load(open('$PREFIX/logs/preflight-last.json')); f, p, w = (int(d[k]) for k in ('fail', 'pass', 'warn')); print(f, p, 'passed,', f, 'failed,', w, 'notes')" 2>/dev/null || true)"
    [ "${COUNTS%% *}" != 0 ] || ui_wake "$([ "$NEW_HUB" = 1 ] && echo "Hello." || echo "Hello again.") I'm $WHO."
    ui_rule
    if [ "${COUNTS%% *}" = 0 ]; then printf '\n \033[32m%s\033[0m \033[1m%s is ready\033[0m  \033[2m%s\033[0m\n\n' "$UI_OK" "$WHO" "$(ui_took $((SECONDS - UI_T0)))"
    else printf '\n \033[33m%s\033[0m \033[1m%s is installed, but not every check passed (see above)\033[0m\n\n' "$UI_NOTE" "$WHO"; fi
    ui_row "Open" "$AT"; [ -z "$COUNTS" ] || ui_row "Checks" "${COUNTS#* }"
    [ -z "$SETCODE" ] || ui_row "Settings" "${AT}settings   first time code: $SETCODE"
    ui_row "Update" "./deploy/update.sh"; ui_row "Log" "$UI_LOG"; echo
  fi
  [ -z "$SETCODE" ] || [ "$UI" = 1 ] || echo "Everything else is on the Settings page (/settings). First time code, to choose its passcode: $SETCODE"
  case "$PUBLIC_NAME" in
    ""|*example.com)
      [ "$UI" = 1 ] || echo "Done installing. Open $WHO at  http://$(hostname -I 2>/dev/null | awk '{print $1}'):4700/"
      echo "The microphone and the phone apps need an https address: run the installer again and"
      echo "choose how people reach $WHO, or put your own web proxy in front (see deploy/INSTALL-LINUX.md)." ;;
    *) if getent hosts "$PUBLIC_NAME" >/dev/null 2>&1; then [ "$UI" = 1 ] || echo "Done installing. $WHO is at https://$PUBLIC_NAME/"
       else echo "Done installing. Next: make $PUBLIC_NAME lead here, in your web proxy and your DNS (see deploy/INSTALL-LINUX.md)."; fi ;;
  esac
  if "$PY" -I -c "import json,sys; d=json.load(open('$PREFIX/config.json')).get('database') or {}; sys.exit(0 if d.get('url') and '@192.0.2.' not in d['url'] and 'PUT-' in str(d.get('password','PUT-')) else 1)" 2>/dev/null; then
    echo "Shared database: type its password with  sudo ./deploy/install.sh --keys  then copy this hub's memory in with"
    echo "  cd $PREFIX && sudo -u $SVC_USER $PY_RUN migrate_db.py   and  sudo systemctl restart knowledge-galaxy   (see deploy/sections/H.md)"
  fi
else
  echo "Installed into $PREFIX (no systemd). Start with: cd $PREFIX && KG_HOST=127.0.0.1 $PY_RUN server.py"
fi
