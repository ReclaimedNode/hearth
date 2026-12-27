#!/usr/bin/env bash
# Hearth phone line: install Asterisk (Ubuntu 26.04 ships Asterisk 22 LTS in universe) and configure it from
# config.json -> telephony.asterisk.carrier. Run on the hub VM:
#   sudo ./deploy/phone/install-asterisk.sh                 (uses /opt/knowledge-galaxy/config.json)
#   sudo ./deploy/phone/install-asterisk.sh /path/config.json
# Safe to re-run: it rewrites only the Hearth-managed files and keeps a copy of Ubuntu's originals once.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="${1:-/opt/knowledge-galaxy/config.json}"
B=jarvis; [ "$(cat /etc/hearth/names 2>/dev/null)" != hearth ] || B=hearth      # hub_names.py: a hub installed before 2.3.0 keeps its old names
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
[ -f "$CFG" ] || { echo "no config.json at $CFG"; exit 1; }

echo "== Installing Asterisk"
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y asterisk >/dev/null
asterisk -V || true
[ -d /etc/asterisk.ubuntu-original ] || cp -a /etc/asterisk /etc/asterisk.ubuntu-original

echo "== Writing the configuration"
python3 - "$CFG" "$HERE" "$B" <<'PY'
import json, os, secrets, sys
cfg_path, here = sys.argv[1], sys.argv[2]
cfg = json.load(open(cfg_path))
tel = cfg.setdefault("telephony", {})
ast = tel.setdefault("asterisk", {})
car = ast.setdefault("carrier", {})
pw = ast.get("ari_password") or ""
if not pw or pw.startswith("PUT-"):
    pw = secrets.token_urlsafe(24)
    ast["ari_password"] = pw
ast.setdefault("ari_url", "http://127.0.0.1:8088"); ast.setdefault("ari_user", "jarvis"); ast.setdefault("app", "jarvis")
def need(k):
    v = str(car.get(k) or "")
    if not v or v.startswith("PUT-"):
        print(f"  carrier.{k} is not filled in yet: the trunk is written with a placeholder (fill it, then re-run)")
    return v or f"PUT-{k.upper()}"
def external_lines(ip):
    # "auto" (or blank) = a home line whose public IP changes: public_ip.py asks the carrier's STUN server and keeps
    # the address current (systemd timer, every 5 minutes). A fixed IP or DNS name is written here as-is.
    ip = str(ip or "").strip()
    if not ip or ip.lower() in ("auto", "none", "dynamic") or ip.startswith("PUT-") or ip.startswith("your"):
        print("  carrier.external_ip auto: the public address is looked up and kept current (public_ip.py)")
        return ""
    return f"external_media_address = {ip}\nexternal_signaling_address = {ip}"
subs = {"@ARI_PASSWORD@": pw,
        "@SIP_SERVER@": need("server"), "@SIP_USERNAME@": need("username"), "@SIP_PASSWORD@": need("password"),
        "@SIP_MATCH@": car.get("match") or car.get("server") or "PUT-CARRIER-IPS",
        "@REGISTER@": "yes" if car.get("register", True) else "no",
        "@LOCAL_NET@": car.get("local_net") or "192.168.1.0/24",
        "@EXTERNAL_LINES@": external_lines(car.get("external_ip"))}
for src, dst in (("ari.conf.template", "ari.conf"), ("pjsip.conf.template", "pjsip.conf"), ("pjsip_wizard.conf.template", "pjsip_wizard.conf")):
    t = open(os.path.join(here, src)).read()
    for k, v in subs.items():
        t = t.replace(k, str(v))
    open(os.path.join("/etc/asterisk", dst), "w").write(t)
for f in ("http.conf", "rtp.conf", "extensions.conf"):
    open(os.path.join("/etc/asterisk", f), "w").write(open(os.path.join(here, f)).read())
fam_path = os.environ.get("JARVIS_FAMILY") or f"/opt/{sys.argv[3]}-family/family.json"
try:
    fam = json.load(open(fam_path))
except (OSError, ValueError):
    fam = {}
if fam.get("phone_secret") and len(fam.get("members") or []) > 0:
    # the family line: one number, personal codes (the front door checks them), each person's own Hearth answers
    snd = "/usr/share/asterisk/sounds/en"
    import subprocess
    r = subprocess.run([sys.executable, "-I", os.path.join(here, "make_prompts.py"), cfg_path, snd],
                       capture_output=True, text=True, timeout=300)
    mine = (r.stdout or "").strip().startswith("ok")
    print("  family line: prompts in Jarvis's voice" if mine else
          f"  family line: Jarvis's voice isn't answering ({(r.stdout or r.stderr).strip()[:80]}); using Asterisk's own recordings")
    t = open(os.path.join(here, "extensions-family.conf.template")).read()
    for k, v in {"@PROMPT_CODE@": "jarvis-code" if mine else "vm-password",
                 "@PROMPT_WRONG@": "jarvis-wrong" if mine else "vm-incorrect",
                 "@PROMPT_BYE@": "jarvis-bye" if mine else "vm-goodbye",
                 "@DOOR_PORT@": str(int(fam.get("port") or 4700)),
                 "@PHONE_SECRET@": fam["phone_secret"]}.items():
        t = t.replace(k, v)
    open("/etc/asterisk/extensions.conf", "w").write(t)
    print("  family line: " + ", ".join(f"{m.get('name')} -> {m.get('ari_app')}" for m in fam["members"]))
elif os.path.exists(fam_path):
    print("  family line: not set up yet. Run sudo ./deploy/install.sh first, then this again")
tmp = cfg_path + ".tmp"
json.dump(cfg, open(tmp, "w"), indent=2)
os.chmod(tmp, os.stat(cfg_path).st_mode & 0o777)
try:
    st = os.stat(cfg_path); os.chown(tmp, st.st_uid, st.st_gid)
except OSError:
    pass
os.replace(tmp, cfg_path)
print("  config.json: telephony.asterisk.ari_password set (random, local only)")
PY
chown asterisk:asterisk /etc/asterisk/ari.conf /etc/asterisk/pjsip.conf /etc/asterisk/pjsip_wizard.conf 2>/dev/null || true
chown asterisk:asterisk /etc/asterisk/extensions.conf 2>/dev/null || true
chmod 640 /etc/asterisk/ari.conf /etc/asterisk/pjsip.conf /etc/asterisk/pjsip_wizard.conf /etc/asterisk/extensions.conf

echo "== Public address (for call audio)"
install -m 644 /dev/null /etc/systemd/system/$B-public-ip.service
cat > /etc/systemd/system/$B-public-ip.service <<UNIT
[Unit]
Description=Hearth phone line: keep Asterisk's public address current (STUN to the carrier)
After=network-online.target asterisk.service
[Service]
Type=oneshot
Environment=JARVIS_CONFIG=$CFG
ExecStart=/usr/bin/python3 -I $HERE/public_ip.py
UNIT
cat > /etc/systemd/system/$B-public-ip.timer <<UNIT
[Unit]
Description=Check the home internet address every 5 minutes for the Hearth phone line
[Timer]
OnBootSec=1min
OnUnitActiveSec=5min
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
JARVIS_CONFIG="$CFG" python3 -I "$HERE/public_ip.py" || true
systemctl enable --now $B-public-ip.timer >/dev/null 2>&1 || true
grep -E "^external_media_address" /etc/asterisk/pjsip.conf | sed 's/^/  /' || echo "  (fixed or no public address)"

echo "== Starting Asterisk"
systemctl enable asterisk >/dev/null 2>&1 || true
systemctl restart asterisk
sleep 3
asterisk -rx "module show like chan_rtp" | tail -2 || true
asterisk -rx "ari show apps" || true
asterisk -rx "pjsip show registrations" || true
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  # Replies to our own registration and audio are already let back in by ufw (established traffic), so nothing
  # is opened to the internet here. ARI (8088) stays closed to everyone but this machine.
  echo "== Firewall: nothing opened for the phone line (it calls out); ARI 8088 stays closed"
  ufw deny 8088/tcp >/dev/null
fi
if [ -f /opt/$B-family/family.json ]; then
  asterisk -rx "module show like func_curl" | grep -q func_curl || echo "  WARNING: func_curl isn't loaded: the family line can't check codes (apt install asterisk-modules)"
  for u in $(ls /etc/systemd/system/ | sed -n "s/^\($B-[a-z0-9]*\)\.service\$/\1/p" | grep -v -e "$B-update" -e "$B-backup" -e "$B-tunnel" -e "$B-frontdoor" -e $B-public-ip); do systemctl restart "$u" 2>/dev/null || true; done
fi
systemctl restart knowledge-galaxy 2>/dev/null || true
echo
echo "Done. In config.json set telephony.provider to \"asterisk\" (and restart Hearth) when the registration shows Registered."
