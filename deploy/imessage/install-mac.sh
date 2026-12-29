#!/bin/bash
# Hearth Texts on the Mac that's signed in to Messages as Hearth. Run as the logged-in user, NOT sudo:
#   bash install-mac.sh --hub 192.168.1.40              (the address of the machine Hearth runs on)
#   bash install-mac.sh --hub 192.168.1.40 --port 4790  (another port than 4790)
# Safe to re-run: keeps the token, rewrites the helper and its LaunchAgent.
set -euo pipefail
HUB=; PORT=4790
while [ $# -gt 0 ]; do case "$1" in --hub) HUB="$2"; shift ;; --port) PORT="$2"; shift ;; *) echo "unknown: $1"; exit 1 ;; esac; shift; done
[ -n "$HUB" ] || { echo "Where does Hearth run? Say its address: bash install-mac.sh --hub 192.168.1.40"; exit 1; }
[ "$(id -u)" != 0 ] || { echo "run this as yourself (the user Messages runs under), not with sudo"; exit 1; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIR="$HOME/Library/Application Support/JarvisTexts"
PLIST="$HOME/Library/LaunchAgents/com.example.jarvis-texts.plist"
# Apple's own python3 can never be given Full Disk Access (macOS: "platform binary"), which replies need: prefer
# Homebrew's or python.org's when there is one (sending works with any).
PY=""
for c in /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  [ -x "$c" ] && { PY="$c"; break; }
done
[ -n "$PY" ] || PY="$(command -v python3 || true)"
[ -n "$PY" ] && "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null || { echo "python3 (3.8+) is needed: xcode-select --install"; exit 1; }
PY="$("$PY" -c 'import sys; print(sys.executable)')"
mkdir -p "$DIR" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
chmod 700 "$DIR"
cp "$HERE/jarvis_texts.py" "$DIR/jarvis_texts.py"
"$PY" - "$DIR/config.json" "$HUB" "$PORT" <<'PY'
import json, os, secrets, sys
p, hub, port = sys.argv[1], sys.argv[2], int(sys.argv[3])
try:
    c = json.load(open(p))
except (OSError, ValueError):
    c = {}
c["token"] = c.get("token") or secrets.token_urlsafe(32)
c["allow"] = sorted({hub, "127.0.0.1"})
c["port"] = port
fd = os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(c, f, indent=1)
os.replace(p + ".tmp", p)
PY
cat > "$PLIST" <<XML
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.example.jarvis-texts</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>-I</string><string>$DIR/jarvis_texts.py</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/JarvisTexts.err.log</string>
</dict></plist>
XML
launchctl bootout "gui/$(id -u)/com.example.jarvis-texts" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
sleep 2
TOKEN="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["token"])' "$DIR/config.json")"
echo "== Checking Messages (macOS may ask to let python3 control Messages: click OK)"
for i in 1 2 3; do
  R="$(curl -s -m 30 -H "Authorization: Bearer $TOKEN" "http://127.0.0.1:$PORT/health" || true)"
  [ -n "$R" ] && break; sleep 2
done
echo "   $R"
echo
echo "== Replies (family members text Hearth back and their own Hearth answers)"
echo "   Hearth Texts needs Full Disk Access to see messages sent TO Hearth. Once, by hand:"
echo "   System Settings > Privacy & Security > Full Disk Access > + , press Cmd+Shift+G, paste this, Open, switch it on:"
APP="$("$PY" -c 'import sys,os; p=os.path.join(sys.base_prefix,"Resources","Python.app"); print(p if os.path.isdir(p) else sys.executable)')"
echo "      $APP"
echo "   and ALSO this one (macOS checks the program the helper starts from):"
echo "      $PY"
case "$APP" in /Library/Developer/*|/Applications/Xcode*|/usr/bin/*)
  echo "   !! That is Apple's own Python: macOS won't let it have Full Disk Access. For replies, run:"
  echo "      brew install python   (then re-run this installer)";;
esac
echo "   then: launchctl kickstart -k gui/$(id -u)/com.example.jarvis-texts"
echo "   Note: macOS grants this to that python3 itself, so any python3 script run by this Mac user could read"
echo "   protected files. Fine on a Mac kept just for Hearth; think twice on a personal Mac."
echo "   (Skip it and Hearth can still send texts; it just won't answer replies.)"
IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo THIS-MAC-IP)"
echo
echo "Jarvis Texts is running on http://$IP:$PORT (answers only $HUB)."
echo "On the VM, run this and paste the token below when it asks (it won't show as you paste):"
echo "   sudo ./deploy/setup.sh texts --url http://$IP:$PORT"
echo
echo "   token: $TOKEN"
