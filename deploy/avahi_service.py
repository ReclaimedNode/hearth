#!/usr/bin/env python3
"""The hub's announcement on the home network (1.25.0), so the Hearth apps can find it without typing an address.

    python3 deploy/avahi_service.py /opt/knowledge-galaxy/config.json [PORT] > /etc/avahi/services/hearth.service

Prints an Avahi service file for "_hearth._tcp" (Bonjour / mDNS, which stays on the local network). The TXT records
carry only what an app needs to connect: the path, the version, and the HTTPS name if there is one. Anyone on the
Wi-Fi (guests too) can see an announcement, so there are no keys, no family or people's names, nothing secret.
Standard library only.
"""
import json
import re
import sys
from xml.sax.saxutils import escape

TYPE = "_hearth._tcp"


def txt_records(cfg, version):
    srv = cfg.get("server") or {}
    out = {"path": "/", "v": version}
    pub = str(srv.get("public_name") or "").strip().lower()
    if pub and not pub.endswith(("example.com", "example.ts.net")) and re.fullmatch(r"[a-z0-9.-]{1,253}", pub):
        out["https"] = pub
    return out


def service_xml(cfg, version, port=4700):
    recs = "".join(f"    <txt-record>{escape(k)}={escape(v)}</txt-record>\n" for k, v in txt_records(cfg, version).items())
    return ("<?xml version=\"1.0\" standalone='no'?>\n"
            "<!DOCTYPE service-group SYSTEM \"avahi-service.dtd\">\n"
            "<!-- Hearth: lets the apps find this hub on the home network (deploy/avahi_service.py) -->\n"
            "<service-group>\n"
            "  <name replace-wildcards=\"yes\">Hearth on %h</name>\n"
            "  <service>\n"
            f"    <type>{TYPE}</type>\n"
            f"    <port>{int(port)}</port>\n"
            f"{recs}"
            "  </service>\n"
            "</service-group>\n")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    cfg = json.load(open(sys.argv[1], encoding="utf-8"))
    import os
    try:
        version = open(os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), "VERSION")).read().strip()
    except OSError:
        version = "unknown"
    sys.stdout.write(service_xml(cfg, version, int(sys.argv[2]) if len(sys.argv) > 2 else 4700))
