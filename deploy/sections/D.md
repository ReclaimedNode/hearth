## Screen takeover (any Mac or Windows PC)

"Take the wheel and fill in my name and email on this form", "show me how to turn on Night Shift".
Hearth (on the hub) looks at a computer's screen through one shared screen model and does one click or keystroke
at a time. It always asks first, stops before the last click of a purchase, payment, order, delete or send, never types passwords or
card numbers, and lets go the moment you **move the mouse**, **hold Esc for a second**, or say **stop**
(or press the red STOP button). 400 steps or 25 minutes at most (Hearth for Mac stops after 15). "Show me how" clicks nothing.

### 1. The screen model (once, on a computer that can run it)
It has to be a model that can point at things in a picture; which ones do well: [MODELS.md](MODELS.md#special-models). Any server with an OpenAI-style address will do. The example
here is UI-TARS-1.5-7B (the one Hearth asks for when `hands.model` is empty) in oMLX on a Mac:
```
pip3 install -U huggingface_hub
hf download mlx-community/UI-TARS-1.5-7B-8bit --local-dir ~/.omlx/models/UI-TARS-1.5-7B-8bit
```
Reload oMLX, check `curl -s http://127.0.0.1:8000/v1/models` lists `UI-TARS-1.5-7B-8bit`, and **pin** it in oMLX's
settings so it stays loaded. Then tell Hearth where it is, in `config.json` (the address of that computer):
`"hands": {"url": "http://192.168.1.50:8000/v1", "model": "UI-TARS-1.5-7B-8bit"}`. If the server asks for a key,
put it in `hands.api_key` (typed on the hub, never in chat). A newer, smaller choice: [MODELS.md](MODELS.md#special-models). Who may hand over a computer: `"hands": {"people": ["Sam"]}`.

### 2. Each computer Hearth may drive (once per computer)
On that computer, open Hearth → **Tools → Computers → Download Jarvis Hands** (it comes from your Hearth, not the
internet), or say "set up this computer".
- **Mac:** open the zip, **right-click "Jarvis Hands.command" → Open → Open** (only the first time: it isn't signed).
  It installs Python's mouse-and-keyboard support, sets the helper to start at login, opens System Settings: turn
  on **Python** in **Screen & System Audio Recording** and in **Accessibility**, then press a key.
- **Windows:** extract the zip, double-click **"Install Jarvis Hands.cmd"** (if Windows warns: **More info → Run
  anyway**, only the first time). It installs Python if needed (winget, just for you), sets the helper to start
  when you log in, and asks once to open port 4711 to your local network only.
- Both show a **6-digit code**. In Hearth → Tools → Computers the computer appears under *Waiting* with a code:
  if the two match, press **Pair** and say yes. (Codes that don't match mean something is in between: don't pair.)

### 3. Use it
From the computer itself: "take the wheel and …" drives that computer. From anywhere else, name it:
"take the wheel on the study PC and …". The screen must be awake and unlocked (a KVM switch switched away from a
Mac leaves it no screen: an HDMI dummy plug fixes that). Remove a computer with **Unpair** in the panel, and on the
computer with "Uninstall Jarvis Hands".

Notes: the helper only talks to your Hearth (every request is signed with a secret the pairing agreed, which never
crosses the network). Screenshots travel unencrypted on your LAN. Windows UAC prompts can't be clicked by any
program: Hearth stops and asks you there.

**Since 2.5.0**

- *A second look.* On a large screen it takes a close-up before it clicks. For that the computer needs the newest Jarvis Hands: download it again and run it once.
- *Standing orders.* "When you take over, always use Safari." They are wishes: they never loosen the rules about buying, sending, deleting and passwords.
- *Claude as the driver.* Off. To switch it on, name a Claude brain in `config.json`: `"hands": {"claude": "claude", "claude_dollars": 1.0, "claude_steps": 60}`. Then say "take over with Claude and ...". It costs money, and
  pictures of the screen go to Anthropic; the question before it begins says so each time.

## Mac control (only when Hearth itself runs on a Mac)
Volume, dark mode, brightness, Wi-Fi, Bluetooth, apps, windows, files and the clipboard (`osctl_link.py`). These need
Hearth running on that Mac (grant Terminal Screen Recording, Accessibility and Automation, and
`pip install pyobjc-framework-Quartz pyobjc-framework-Cocoa`). With Hearth on the hub they stay off; screen takeover
above covers doing things on any Mac.
