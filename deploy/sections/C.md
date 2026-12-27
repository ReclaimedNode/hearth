## Voice and reflexes (all on your own machines)

### Reflexes: a small model that keeps Hearth honest and quick
V8.1 used Jev, a paid outside service. Here a small Qwen3 model on one of your llama-servers answers yes/no
questions and Hearth reads how sure it is. It:
- stops Hearth claiming he did something no tool actually did (the **judge**),
- warns the brain when your notes don't actually answer a question (so it says so instead of stretching a note),
- tells conversation mode whether you were talking to Hearth or to someone in the room, and whether you'd finished,
- ranks waiting notifications ("which notifications need me?").
If the reflex server is off or slow (over 0.4 s), Hearth simply carries on without it.

1. On the Mac Studio (plenty of memory free): `brew install llama.cpp`, then
   ```
   llama-server -hf Qwen/Qwen3-1.7B-GGUF:Q8_0 --alias qwen3-1.7b --host 0.0.0.0 --port 8002 --jinja -np 8 -c 32768
   ```
   (Metal is used automatically.) Or on GPU-BOX-2 beside vLLM, if it leaves 4 GB of VRAM free: the same line plus
   `-ngl 99`, at http://192.168.1.204:8002/v1. Port 8001 is kept for Home Assistant's Gemma. See deploy/MODELS.md.
2. `config.json` → `"reflex": {"url": "http://192.168.1.6:8002/v1", "model": "qwen3-1.7b", "deadline_ms": 400}`.
   Optional: `"judge": false`, `"recall_hint": false`, `"log_text": true` (keeps your words in the log for tuning).
3. Restart. Ask "how are your reflexes?". Watch them live: `python3 reflex_watch.py`.

### Conversation mode (live back-and-forth voice)
Press **Converse** (or say "Hearth, let's talk"). No wake word while you're talking with him; interrupt any time
and he stops. Say "that's all" to end. It uses your existing ears (Parakeet) and voice (Kokoro).
**Headphones** make interrupting instant; on speakers he stops once your words are confirmed not to be his own echo.

### A cloned voice (VoiceStudio, Mac Studio only, optional)
1. On the Mac, in the Hearth folder: `python3 setup_voice.py --install`, open VoiceStudio once and let it install its
   local runtime (a few GB, one time).
2. Save a 5-20 s clip of one clean speaker you have the right to use, then:
   `python3 setup_voice.py --clip ~/Desktop/hearth.wav` (or `--design "British, male, calm, refined butler"`).
   This writes the `"voicestudio"` block into config.json.
3. Restart Hearth and say "use your cloned voice" / "back to your usual voice". If VoiceStudio is closed, Hearth
   uses his usual voice automatically.
For the VM hub: VoiceStudio must listen on the network on the Mac; then
`python3 setup_voice.py --url http://192.168.1.220:3900 --check` on the VM, and `"use_for": ["network"]`.
