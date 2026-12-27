#!/usr/bin/env python3
"""Keep Asterisk's public address current on a home line whose IP changes (DHCP from the ISP).

Asterisk must tell the carrier where to send call audio (the c= line in SDP). Inside the house that address is the
router's public IP, which the ISP can change at any time. This asks the carrier's own STUN server what our public
address is (one tiny UDP packet to stun.telnyx.com; nothing else leaves the house), and when it changed it rewrites
the two external_* lines in /etc/asterisk/pjsip.conf and restarts Asterisk, but only while no call is up.

  sudo python3 public_ip.py            check once, fix if needed (the systemd timer runs this every 5 minutes)
  sudo python3 public_ip.py --print    just print what STUN says
Config: config.json telephony.asterisk.carrier.external_ip = "auto" (default) or a fixed IP / name (then this does
nothing), and optional carrier.stun = "stun.telnyx.com:3478".
"""
import fcntl, json, os, re, secrets, socket, struct, subprocess, sys, time

CFG = os.environ.get("JARVIS_CONFIG", "/opt/knowledge-galaxy/config.json")
PJSIP = "/etc/asterisk/pjsip.conf"
MARK_A, MARK_B = "; >>> public address (managed by public_ip.py)", "; <<< public address"


def stun(server="stun.telnyx.com:3478", timeout=3.0):
    host, _, port = server.rpartition(":") if ":" in server else (server, "", "3478")
    txid = secrets.token_bytes(12)
    req = struct.pack(">HHI", 0x0001, 0, 0x2112A442) + txid
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(req, (host, int(port or 3478)))
        data, _ = s.recvfrom(2048)
    finally:
        s.close()
    if len(data) < 20 or data[8:20] != txid:
        raise ValueError("bad STUN reply")
    i, end = 20, 20 + struct.unpack(">H", data[2:4])[0]
    found = None
    while i + 4 <= min(end, len(data)):
        t, n = struct.unpack(">HH", data[i:i + 4])
        v = data[i + 4:i + 4 + n]
        if t == 0x0020 and len(v) >= 8 and v[1] == 1:          # XOR-MAPPED-ADDRESS, IPv4
            ip = struct.unpack(">I", v[4:8])[0] ^ 0x2112A442
            return socket.inet_ntoa(struct.pack(">I", ip))
        if t == 0x0001 and len(v) >= 8 and v[1] == 1:          # MAPPED-ADDRESS (old servers)
            found = socket.inet_ntoa(v[4:8])
        i += 4 + n + (-n % 4)
    if found:
        return found
    raise ValueError("no address in STUN reply")


def carrier():
    try:
        return ((json.load(open(CFG)).get("telephony") or {}).get("asterisk") or {}).get("carrier") or {}
    except (OSError, ValueError):
        return {}


def wanted_mode(car):
    v = str(car.get("external_ip") or "auto").strip()
    return "auto" if v.lower() in ("", "auto", "dynamic") or v.startswith("PUT-") or v.startswith("your") else v


def lines_for(ip):
    return f"{MARK_A}\nexternal_media_address = {ip}\nexternal_signaling_address = {ip}\n{MARK_B}"


def current_ip(text):
    m = re.search(r"^external_media_address\s*=\s*(\S+)", text, re.M)
    return m.group(1) if m else ""


def set_ip(text, ip):
    block = lines_for(ip)
    if MARK_A in text:
        return re.sub(re.escape(MARK_A) + r".*?" + re.escape(MARK_B), block, text, flags=re.S)
    text = re.sub(r"^external_(media|signaling)_address\s*=.*\n?", "", text, flags=re.M)
    return re.sub(r"(^local_net\s*=.*$)", r"\1\n" + block, text, count=1, flags=re.M)


def calls_up():
    try:
        out = subprocess.run(["asterisk", "-rx", "core show channels count"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"(\d+)\s+active call", out)
        return int(m.group(1)) if m else 0
    except Exception:  # noqa: BLE001
        return 0


def main():
    lock = open("/run/hearth-public-ip.lock", "w")           # the installer and the timer can start together
    fcntl.flock(lock, fcntl.LOCK_EX)
    car = carrier()
    mode = wanted_mode(car)
    if "--print" in sys.argv:
        print(stun(car.get("stun") or "stun.telnyx.com:3478"))
        return 0
    if mode != "auto":
        return 0                                   # a fixed address the user set: the installer already wrote it
    try:
        ip = stun(car.get("stun") or "stun.telnyx.com:3478")
    except Exception as e:  # noqa: BLE001
        print(f"public_ip: STUN failed ({e}); keeping the current address")
        return 0
    try:
        text = open(PJSIP).read()
    except OSError:
        return 0
    if current_ip(text) == ip:
        return 0
    for _ in range(12):                            # never cut a live call: wait up to an hour for the line to be free
        if not calls_up():
            break
        time.sleep(300)
    else:
        print("public_ip: still on a call; the next run will try again")
        return 0
    try:
        text = open(PJSIP).read()                  # fresh: it may have changed while we waited
    except OSError:
        return 0
    tmp = f"{PJSIP}.{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        f.write(set_ip(text, ip))
    st = os.stat(PJSIP)
    os.chmod(tmp, st.st_mode & 0o777)
    os.chown(tmp, st.st_uid, st.st_gid)
    os.replace(tmp, PJSIP)
    print(f"public_ip: public address is now {ip} (was {current_ip(text) or 'unset'}); restarting Asterisk")
    subprocess.run(["systemctl", "restart", "asterisk"], timeout=60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
