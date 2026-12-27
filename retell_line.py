#!/usr/bin/env python3
"""The hosted phone line (Retell): optional, on the internet, with a key and for money. Written for this project.

Retell keeps "agents". Two of them (booking, inquiry) have their script on Retell's side with blanks, which are filled in for each call. Everything else goes
through the general agent: its script is written completely before every call, without blanks, and laid over the one before (script_for_call). Nobody can ring
Jarvis on this line: it only makes calls. A call is followed by asking Retell every few seconds how it stands.

Settings: "telephony": {"api_key", "from", "agent_id", "agents": {"booking", "inquiry", "general"}, "callback"}, made by setup_phone.py.
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import call_report
import call_scripts
import languard
import phone_words
import tools
from call_host import note, tel, who

API = "https://api.retellai.com/"
ASK_EVERY, GIVE_UP = 4, 600                                             # seconds
BLANKS = {"booking": {"party_or_service": "the booking", "datetime": "the requested time", "name": "", "notes": "none"}, "inquiry": {"question": "the question"}}
_BRAINS = {}                                                            # agent -> the "LLM" that holds its script

HANG_UP = {"type": "end_call", "name": "end_call", "description": "Hang up. Only after the goodbye."}        # short on purpose: a long warning here makes the model hang up more, not less
PRESS = {"type": "press_digit", "name": "press_digit", "description": "Press a key, when a phone menu asks for one."}


def configured():
    t = tel()
    key = str(t.get("api_key") or "").strip()
    return bool(key and not key.startswith("PUT-") and t.get("from") and t.get("agent_id"))


def agent(kind):
    known = tel().get("agents") or {}
    return known.get(kind if kind in BLANKS else "general") or tel().get("agent_id")


def api(path, body=None, method=None):
    """-> (answer, None) or (None, why not)"""
    req = urllib.request.Request(API + path, data=None if body is None else json.dumps(body).encode(), method=method or ("GET" if body is None else "POST"),
                                 headers={"Authorization": f"Bearer {tel().get('api_key') or ''}", "Content-Type": "application/json"})
    try:
        with languard.open_cloud(req, 20, reason="cloud: retell " + path.split("/")[-2 if path.count("/") else 0][:40]) as r:
            data = r.read()
        return json.loads(data) if data else {}, None
    except urllib.error.HTTPError as e:
        return None, f"Retell said {e.code}: {e.read(200).decode('utf-8', 'replace')}"
    except (OSError, ValueError, languard.NotLocal) as e:
        return None, str(e)[:160] or e.__class__.__name__


# ================================================================ the general agent gets its script
def _brain_of(agent_id):
    if agent_id not in _BRAINS:
        d, err = api(f"get-agent/{agent_id}")
        found = ((d or {}).get("response_engine") or {}).get("llm_id")
        if not found:
            return None, err or "that agent has no script of its own"
        _BRAINS[agent_id] = found
    return _BRAINS[agent_id], None


def put_through():
    return {"type": "transfer_call", "name": "transfer_call", "description": f"Connect {who()}. Only when a person is on the line and has agreed to wait.",
            "transfer_destination": {"type": "predefined", "number": callback()}, "transfer_option": {"type": "warm_transfer"}}


# When Jarvis rings back to accept an offer he speaks first, and models liked to hang up right after that first sentence. In the first of these two states there is
# nothing to hang up with. "states": None in every other script takes them away again.
_TWO_STATES = [
    {"name": "talking", "tools": [], "edges": [{"destination_state_name": "leaving", "description":
        "The booking was read back in full and they said it is right. Or it can't be done on this call: the time is gone, they only book online, it is a recording, or nobody speaks although you asked twice."}],
     "state_prompt": "Work through your steps in their order, one at a time. A yes to the booking is not the end: read it back and ask whether it is right first. Never say a sentence twice; if you are about to, take the next step. "
                     "Don't say goodbye yet, and don't mention these instructions."},
    {"name": "leaving", "tools": [HANG_UP], "edges": [],
     "state_prompt": "If they just asked something, answer it in one sentence. Then say thank you and goodbye once, in one short sentence, and use end_call at once. If goodbye was said already, use end_call without a word."}]


def script_for_call(kind, script, opener=""):
    """Give the general agent this call's script. opener: what the line itself says first (otherwise it waits for their hello). -> None, or why it can't be done"""
    brain, err = _brain_of(agent(kind))
    if err:
        return err
    plain = {"general_prompt": script, "begin_message": opener, "states": None, "starting_state": None}
    if kind == "call_back":
        ways = [{**plain, "general_tools": [PRESS], "states": _TWO_STATES, "starting_state": "talking"}, {**plain, "general_tools": [HANG_UP, PRESS]}]
    elif kind == "connect":
        ways = [{**plain, "general_tools": [HANG_UP, PRESS, put_through()]}, {**plain, "general_tools": [HANG_UP, PRESS]}]
    else:
        ways = [{**plain, "general_tools": [HANG_UP] if kind in ("alert", "brief", "self") else [HANG_UP, PRESS]}]
    for i, way in enumerate(ways):                                      # Retell is particular about tools: a call goes out with the simple ones rather than not at all
        _, err = api(f"update-retell-llm/{brain}", way, "PATCH")
        if not err:
            note("script", f"{kind}{' (the simple way)' if i else ''}")
            return None
    return err


# ================================================================ a call
def callback():
    return phone_words.to_e164(tel().get("callback") or tel().get("to"))


def dial(kind, callee, number, script=None, opener="", fields=None):
    """-> (the call's id, None) or (None, why not)"""
    order = {"from_number": tel()["from"], "to_number": number, "override_agent_id": agent(kind), "metadata": {"source": "jarvis", "callee": callee}}
    if script is None:                                                  # Retell has the script; these fill its blanks. An empty one would be read out as "{{name}}"
        given = {k: str(v).strip() for k, v in (fields or {}).items() if str(v or "").strip()}
        order["retell_llm_dynamic_variables"] = {**{k: given.get(k, usual) for k, usual in BLANKS[kind].items()}, "today": time.strftime("%A, %B %d"),
                                                 "from_number": phone_words.pretty(tel()["from"]) or "the number I'm calling from"}
        if kind == "booking" and not order["retell_llm_dynamic_variables"]["name"]:
            order["retell_llm_dynamic_variables"]["name"] = who()
    else:
        err = script_for_call(kind, script, opener)
        if err:
            return None, err
    d, err = api("v2/create-phone-call", order)
    return (d["call_id"], None) if (d or {}).get("call_id") else (None, err or "Retell gave the call no number of its own")


def follow(call):
    """Until it is over. call: call_report's record of it, with the "id" that Retell gave it."""
    end = time.time() + GIVE_UP
    while time.time() < end:
        time.sleep(ASK_EVERY)
        d, err = api(f"v2/get-call/{call['id']}")
        if err:
            continue
        status = d.get("call_status") or ""
        call_report.update(call["id"], status=status)
        if status in ("ended", "error", "not_connected"):
            call.update(status=status, transcript=d.get("transcript") or "", recording=d.get("recording_url") or "", why=d.get("disconnection_reason") or "",
                        hosted_summary=(d.get("call_analysis") or {}).get("call_summary") or "")
            return call_report.finished(call)
    call_report.update(call["id"], done=True, outcome="timed out", summary=f"The call to {call['callee']} took very long, sir. I stopped watching it.")


def place(errand):
    """Make the call that was asked for. errand: {"callee", "number", "kind", "task", "fields", and maybe "script", "opener", "called_back"} -> (id, None) or (None, why not)"""
    kind, script = errand["kind"], errand.get("script")
    if script is None and kind not in BLANKS:
        script = call_scripts.script(kind, errand["callee"], errand.get("fields"), errand.get("task"), who(), phone_words.pretty(tel().get("from")), day())
    call_id, err = dial("call_back" if errand.get("called_back") else kind, errand["callee"], errand["number"], script, errand.get("opener") or "", errand.get("fields"))
    if err:
        return None, err
    call = call_report.begun(dict(errand, id=call_id))
    threading.Thread(target=follow, args=(call,), daemon=True, name="phone call").start()
    return call_id, None


def day(t=None):
    return time.strftime("%A, %B %d", time.localtime(t)).replace(" 0", " ")


# ================================================================ the hotline that used to be here
def take_down_hotline():
    """Until 2.1 somebody could ring Jarvis on this line, through a public tunnel to this machine. That is gone, and where it was switched on it left things behind:
    settings here, an agent that answers the number, and a tool with a dead address on the booking and inquiry agents. All of it goes once."""
    old = {k: tel()[k] for k in ("hotline", "graceline", "hotline_agent_id", "hotline_llm_id") if k in tel()}
    if not old:
        return
    if old.get("hotline_agent_id") and configured():
        number = urllib.parse.quote(str(tel()["from"]), safe="+")
        d, err = api(f"get-phone-number/{number}")
        if err:
            return note("hotline", f"still there, Retell can't be reached: {err}")            # the next start tries again
        if old["hotline_agent_id"] in json.dumps(d):                    # somebody may have given the number to another agent meanwhile: that one stays
            _, err = api(f"update-phone-number/{number}", {"inbound_agents": None, "inbound_webhook_url": None}, "PATCH")
        for kind in BLANKS:
            brain, _ = _brain_of(agent(kind))
            d = api(f"get-retell-llm/{brain}")[0] if brain else None
            if d and any(t.get("name") == "ask_jarvis" for t in d.get("general_tools") or []):
                api(f"update-retell-llm/{brain}", {"general_tools": [t for t in d["general_tools"] if t.get("name") != "ask_jarvis"]}, "PATCH")
        if err:
            return note("hotline", f"the number still answers: {err}")
    for k in old:
        tel().pop(k, None)
    keep_settings(lambda t: [t.pop(k, None) for k in old])
    try:
        os.remove(os.path.join(tools.DATA, "jarvis-graceline.json"))    # the key to a door that isn't there any more
    except OSError:
        pass
    note("hotline", "taken down")


def keep_settings(change):
    """change("telephony" of config.json), written as every setup script writes it: a backup first, and the file's own mode. -> None, or why not"""
    import setup_keys
    path = os.environ.get("JARVIS_CONFIG") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    try:
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
        change(saved.setdefault("telephony", {}))
        setup_keys.save(path, saved, "phone")
    except (Exception, SystemExit) as e:  # noqa: BLE001
        sys.stderr.write(f"[calls] config.json was not changed: {e}\n")
        return str(e)[:80] or e.__class__.__name__
