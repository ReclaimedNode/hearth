## Second brain: capture, open loops, people (ready now)
Nothing to set up. Try:
- "File this: we should stock more R760s, Mike at Acme wants four GPUs, and I owe Dana a call back."
  Ideas become notes in the galaxy (under *remembered*), promises become **open loops**, people are remembered.
- "What am I waiting on?" / "I called Dana back" (closes it) / "What's my history with Mike?" / "When did I last ask about the Dell order?"
Telegram voice notes and phone-call transcripts are filed the same way. All of it stays in Hearth's private `data/` folder.

## Personality (ready now, one setting per person)
"Set humor to 90%", "be blunter" (honesty), "put on your pirate persona" (also coach, critic), "give it to me straight"
(a few minutes of candid mode), "back to normal". Riley's settings never change yours.

## Notifications on your iPhones (Home Assistant app)
Reminders and "send that to my phone" can arrive as normal iPhone notifications through the Home Assistant app, no Telegram needed.
1. Each phone needs the Home Assistant app signed in to your Home Assistant.
2. In Home Assistant: **Developer tools → Actions**, type `notify.mobile_app` and note each phone's name.
3. `config.json` → `"home_assistant"` → add `"notify": {"Sam": "mobile_app_<your phone>", "Riley": "mobile_app_<her phone>"}`.
   (Hearth lists the names for you at `/api/notify/phones` once the Home Assistant token is in.)
4. Try: "remind me at 4:30 to call Dana", "send the shopping list to my phone", "tell Riley dinner's at 7" (asks first).
