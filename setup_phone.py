#!/usr/bin/env python3
"""The hosted phone line (Retell): makes the three agents that Jarvis calls with, and writes their ids into config.json. Written for this project.

    python3 setup_phone.py          make what isn't there yet          python3 setup_phone.py --dry    only say what would be done

Needs "telephony": {"api_key"} in config.json, from retellai.com. "voice_id" there chooses the voice. An agent that Retell still knows is kept, so this can be run
again. booking and inquiry get their words from call_scripts.py, with blanks; general gets a new script before every call (retell_line.py).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)
import call_host  # noqa: E402
import call_scripts  # noqa: E402
import retell_line  # noqa: E402

CONFIG = os.environ.get("JARVIS_CONFIG") or os.path.join(HERE, "config.json")
KINDS = ("booking", "inquiry", "general")
UNTIL_THE_FIRST_CALL = "You are Jarvis, an AI assistant who makes phone calls. Every call has its own script, which replaces this text. If you read this, something went wrong: say sorry for the trouble and hang up."
USUAL_VOICE = "11labs-Anthony"


def read():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        sys.exit("There is no config.json here. Install first, then put your Retell key into it and run this again.")
    except ValueError as e:
        sys.exit(f"config.json can't be read ({e}). Put that right and run this again.")


def make(kind, script, voice):
    """-> the new agent's id"""
    brain, err = retell_line.api("create-retell-llm", {"general_prompt": script, "begin_message": "", "model": "gpt-4.1", "general_tools": [retell_line.HANG_UP, retell_line.PRESS]})       # begin_message "": he waits for their hello
    if not err:
        agent, err = retell_line.api("create-agent", {"agent_name": f"Jarvis - {kind.capitalize()}", "voice_id": voice, "response_engine": {"type": "retell-llm", "llm_id": brain.get("llm_id")},
                                                      "enable_backchannel": True, "interruption_sensitivity": .9})
    if err or not agent.get("agent_id"):
        sys.exit(f"The {kind} agent couldn't be made: {err or 'Retell gave it no id'}")
    return agent["agent_id"]


def main(only_say=False):
    cfg = read()
    tel = cfg.setdefault("telephony", {})
    key = str(tel.get("api_key") or "").strip()
    if not key or key.startswith("PUT-"):
        sys.exit("Your Retell key is missing: put it into config.json, telephony.api_key, and run this again.")
    call_host.HOST["cfg"] = cfg
    scripts, voice, agents = {**call_scripts.templates(call_host.who()), "general": UNTIL_THE_FIRST_CALL}, str(tel.get("voice_id") or "").strip() or USUAL_VOICE, dict(tel.get("agents") or {})
    for kind in KINDS:
        known = str(agents.get(kind) or "")
        if known and not known.startswith("PUT-"):
            _, err = retell_line.api(f"get-agent/{known}")
            if not err:
                print(f"  {kind}: there already, kept")
                continue
            if "404" not in err and "422" not in err:                   # Retell can't be reached: that is no reason to make a second one
                sys.exit(f"  {kind}: Retell can't say whether it is still there ({err}). Nothing was changed.")
        if only_say:
            print(f"  {kind}: would be made, with the voice {voice}")
            continue
        agents[kind] = make(kind, scripts[kind], voice)
        print(f"  {kind}: made ({agents[kind]})")
    if only_say:
        return print("Nothing was changed.")
    tel.update(agents=agents, agent_id=agents["general"])
    import setup_keys
    setup_keys.save(CONFIG, cfg, "phone")                               # a backup first, and the file keeps its rights
    print("Done. Now put your Retell number (telephony.from) and your own cell (telephony.callback) into config.json, restart, and say “call me”.")


if __name__ == "__main__":
    import name_link
    name_link.terminal(CONFIG)      # its lines use the household's name for its assistant
    main("--dry" in sys.argv)
