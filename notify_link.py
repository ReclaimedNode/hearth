#!/usr/bin/env python3
"""NOTIFY: push a message to a person's iPhone through the Home Assistant companion app.

No Telegram bot, no extra account: Home Assistant already knows each phone (notify.mobile_app_<phone>). Apple's
push service carries the last hop, as for every iPhone notification.

config.json -> "home_assistant": {..., "notify": {"Sam": "mobile_app_sams_iphone", "Riley": "mobile_app_rileys_iphone"}}
(the names are under Developer tools -> Actions in Home Assistant, search "notify.mobile_app"). With no mapping,
Jarvis lists the phones Home Assistant has so sir can pick.

Gives the reminder clock a "notify" channel, and a notify_phone tool (to sir's own phone, or to another person
in the household).
"""
import time

import ha
import tools
import name_link


_KNOWN = set()      # notify services Home Assistant has listed (looked up once, only if a phone name needs matching)


def targets(cfg):
    t = (cfg.get("home_assistant") or {}).get("notify") or {}
    return {k: v for k, v in t.items() if v and "PUT-" not in str(v)}       # placeholders don't count


def ready(cfg):
    return ha.ready(cfg) and bool(targets(cfg))


def phones(cfg):
    """The mobile_app notify services Home Assistant knows about."""
    out = []
    for d in ha._api(cfg, "GET", "/services") or []:
        if d.get("domain") == "notify":
            out += [s for s in (d.get("services") or {}) if s.startswith("mobile_app_")]
    return sorted(out)


def push(cfg, person, message, title="Jarvis"):
    title = name_link.say(title, cfg=cfg)
    t = targets(cfg)
    svc = t.get(person) or next((v for k, v in t.items() if k.lower() == str(person).lower()), None)
    if not svc:
        raise tools.ToolError(f"no phone is set for {person}: add home_assistant.notify.{person} in config.json"
                              + (f" (Home Assistant has: {', '.join(phones(cfg))})" if ha.ready(cfg) else ""))
    import config_needs
    svc = config_needs.phone_service(svc)
    if svc not in _KNOWN:
        try:
            known = phones(cfg)
            _KNOWN.update(known)
            svc = config_needs.phone_service(t.get(person) or svc, known)
        except Exception:  # noqa: BLE001
            pass
    try:                                              # this person's form of address (address_link, 1.11.0)
        import address_link
        mine = str((cfg.get("owner") or {}).get("name") or person).lower() == str(person).lower()
        if mine:                                      # a note to someone else keeps the words it was given
            message = address_link.fit(str(message), cfg=cfg)
    except Exception:  # noqa: BLE001
        pass
    ha._api(cfg, "POST", f"/services/notify/{svc}", {"title": title, "message": str(message)[:1000]})
    return svc


def _notify(cfg, person, a):
    who = str(a.get("to") or person)
    push(cfg, who, a.get("message") or "", a.get("title") or "Jarvis")
    return {"ok": True, "say": f"Sent to {'your' if who == person else who + chr(39) + 's'} phone, sir."}


def _summary(a):
    return f"send a phone notification to {a.get('to')}: “{str(a.get('message'))[:120]}”"


# to your own phone: act; to someone else in the household: send (asks first)
tools.register("notify_phone", "Send a notification to sir's own iPhone (a summary, a list, a reminder) through the Home Assistant app.",
               {"message": {"type": "string", "required": True}, "title": {"type": "string"}}, "act",
               lambda cfg, p, a: _notify(cfg, p, dict(a, to=p)), available=ready, group="phone")
tools.register("notify_family", "Send a notification to someone else in the household's iPhone (e.g. Riley).",
               {"to": {"type": "string", "description": "the person's name as in config", "required": True},
                "message": {"type": "string", "required": True}, "title": {"type": "string"}}, "send", _notify,
               available=ready, group="phone", summary=_summary)


def _sender(cfg, job):
    timer = job.get("kind") == "timer"
    push(cfg, job.get("for") or next(iter(targets(cfg)), ""), ("⏲ " if timer else "⏰ ") + str(job.get("message") or "Your reminder, sir."),
         "Timer" if timer else "Reminder")


def boot(cfg):
    if ready(cfg):
        tools.SENDERS["notify"] = _sender


def status(cfg):
    return {"ready": ready(cfg), "people": sorted(targets(cfg))}


def handle(handler, method, path, payload):
    if path.split("?")[0] != "/api/notify/phones" or method != "GET":
        return False
    try:
        handler._json({"phones": phones(handler.server.cfg) if ha.ready(handler.server.cfg) else [], "t": time.time()})
    except tools.ToolError as e:
        handler._json({"error": str(e)}, 502)
    return True
