# Hearth's own phone line (Asterisk)

Replaces Retell. Asterisk 22 (Ubuntu 26.04 `universe`) runs on the hub VM next to Hearth. Hearth drives every call
through ARI (`phone_link.py`), with your own ears (Parakeet), voice (Kokoro) and brain on the LAN. The SIP carrier
only carries the phone call.

| File | Becomes | What it does |
|---|---|---|
| `http.conf` | /etc/asterisk/http.conf | ARI web server on **127.0.0.1:8088 only** |
| `ari.conf.template` | ari.conf | ARI user `jarvis`, random password (also written to config.json) |
| `pjsip.conf.template` | pjsip.conf | UDP 5060 transport, NAT settings (local net; public IP only if you set one) |
| `pjsip_wizard.conf.template` | pjsip_wizard.conf | the carrier trunk `trunk` (registration + auth) |
| `extensions.conf` | extensions.conf | inbound calls -> `Stasis(jarvis,in,<caller>)`; nothing else can dial out |
| `public_ip.py` | (systemd timer) | keeps the public address current on a home line (STUN to the carrier) |
| `rtp.conf` | rtp.conf | call audio on UDP 10000-10100 |
| `install-asterisk.sh` | | `apt install asterisk`, fills the templates from config.json, restarts Asterisk and Hearth |

The installer keeps Ubuntu's original configuration once, in `/etc/asterisk.ubuntu-original`.
Useful checks: `sudo asterisk -rx "pjsip show registrations"`, `sudo asterisk -rx "ari show apps"`,
`curl -s http://127.0.0.1:4700/api/phone`.
