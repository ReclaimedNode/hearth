#!/usr/bin/env python3
"""NAMES ON THIS MACHINE (2.3.0): what the hub's Linux users, folders and services are called.

A hub installed with 2.3.0 or later uses "hearth" (/opt/hearth-family, hearth-update.service, the user hearth-hub). One installed before that has everything
under "jarvis", and keeps it: nothing is ever moved or renamed. Which of the two it is stands in one small file that only root writes, made by
deploy/install.sh on a machine where no hub was installed yet. No such file: the old names.

This is not the assistant's name; that is a setting (name_link.py). Scripts that root keeps outside the hub's folder can't import this file, so
deploy/self_update.py, deploy/backup.py and deploy/family_change.py have the same few lines in them.
"""
import os

FILE = os.environ.get("HEARTH_NAMES") or "/etc/hearth/names"


def base(path=None):
    try:
        with open(path or FILE, encoding="utf-8") as f:
            return "hearth" if f.read(40).strip() == "hearth" else "jarvis"
    except (OSError, ValueError):
        return "jarvis"


BASE = base()
HUB_USER = "hearth-hub" if BASE == "hearth" else "jarvis"          # (somebody's own login may well be called hearth)
DOOR_USER = BASE + "-door"
FAMILY_DIR = f"/opt/{BASE}-family"
FAMILY_JSON = FAMILY_DIR + "/family.json"
HOME_BASE = f"/opt/{BASE}-"                                       # everyone but the first person: /opt/hearth-<id>
RECORD = f"/etc/{BASE}-family.json"
FAMILY_STATE = "/var/lib/hearth-changes" if BASE == "hearth" else "/var/lib/jarvis-family"      # (/var/lib/hearth-family holds the family's SQLite files)
UPDATE_STATE = f"/var/lib/{BASE}-update"
UPDATE_CONF = f"/etc/{BASE}-update.conf"
FRONTDOOR = BASE + "-frontdoor"
# a person with one of these as their id would share a folder, a user or a service with the hub's own
TAKEN = {"backup", "door", "family", "frontdoor", "hub", "local", "tunnel", "update"}
