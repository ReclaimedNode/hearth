# Which model does which job

What each part of Hearth asks of a model, how small you can go, and which setting picks it. For the other pieces
(HTTPS, Home Assistant, a phone line ...) see [`REQUIREMENTS.md`](../REQUIREMENTS.md).

**The short version**

- **One model is enough to start.** Chat, the house, reminders, mail and lists all run on one "brain" that can call tools.
- **Choose one that also reads pictures**, and photos and the camera work too, with nothing more to run.
- **Speech is separate and small.** The installer can put it on the hub itself.
- **Two jobs need a special model:** screen takeover and reflexes. Both are optional.
- **No hardware for a model?** A cloud key can be the brain. See [Home or cloud](#home-or-cloud).

## Pick a setup

| You have | You get | Not realistic |
|---|---|---|
| A cloud key and no model hardware | Everything a brain does, paid by use | Screen takeover and reflexes: their models must run at home |
| One 12B to 30B model at home | Chat, tools, mail, translation, calls. Photos too, if it reads pictures | The Workshop, below about 27B |
| One 27B or larger model at home | The above, plus the Workshop, the Team, the Studio and missions | Large, detailed builds may still stop part-way |
| A large model, and two small ones beside it | Everything, with reflexes and screen takeover | |

Sizes are a guide, not a limit. A newer small model can beat an older large one, so try yours:
[Check that a model is good enough](#check-that-a-model-is-good-enough).

## Every feature and what it needs

"Brain" is a language model in `config.json` → `brains`, called by its name there.
Sizes marked * are our estimate. The others are what Hearth has recommended so far.

### Everyday

| Feature | The model must | Start at | Setting | Cloud can do it |
|---|---|---|---|---|
| Chat, notes, web answers | Follow instructions; 32K tokens of context | 12B to 30B | the brain each person is on; `boot_brain` at first | Yes |
| The house, timers, reminders, lists, Google, chores, media requests, connected apps | Call tools reliably | 12B to 30B | the same brain | Yes |
| Photos, the camera, the focus timer's screen check | Read images | 12B that reads pictures* | `vision.brains` | Yes |
| Translation, mail and subscription sweeps, teardown write-ups, call summaries | Keep to a format | 12B to 30B* | `bays.brain` (one setting for all of them) | Yes |

### Makers

| Feature | The model must | Start at | Setting | Cloud can do it |
|---|---|---|---|---|
| Workshop: live 3D builds | Write long, exact code in a strict format; 12,000 tokens or more in one answer | 27B | `workshop.brain` | Yes |
| Workshop: a picture on the bench | The same, and read images | 27B that reads pictures* | `workshop.vision_brain` | Yes |
| Workshop: "photograph it" | Make pictures | OpenAI's image model only | `openai.api_key` | Cloud only |
| Team: the boss | Plan, weigh reports, answer in clean JSON | 27B* | `team.boss` | Yes |
| Team: the workers | Read web pages and report; three run at once | 12B to 30B* | `team.worker` | Yes |
| Studio: videos | Write a script, then a web page as code | 27B* | `video.brain`; the page editor uses `missions.brain` | Yes, see the note |
| Missions and the Builder | Work as a coding agent: many steps, tools, files | the strongest you have* | `missions.brain` | See the note |

**Note on missions.** OpenCode does the work and is given your brain as an OpenAI-style server. We have not tested it with
a Claude brain. Without OpenCode, small single-file apps and the Studio's page are written by the brain in one answer.

### Speech

| Feature | The model must | Start at | Setting | Cloud can do it |
|---|---|---|---|---|
| Voice (Hearth speaks) | Turn text into speech | Kokoro, 82M; a CPU is enough | `profiles.<name>.voice` | No, home only |
| Ears (Hearth listens) | Turn speech into text | Whisper or Parakeet | `profiles.<name>.hearing` | No, home only |
| A cloned voice | Copy a voice from a clip | VoiceStudio, on an Apple Silicon Mac | `profiles.<name>.voice` | No, home only |

Without them, the page and the apps speak with the browser's or phone's own voice, and the apps use the phone's dictation.
Conversation mode, Telegram voice notes and your own phone line need ears; your own phone line also needs a voice.

### Special models

| Feature | The model must | Start at | Setting | Cloud can do it |
|---|---|---|---|---|
| Screen takeover | Look at a screen and say where to click | UI-TARS-1.5-7B, about 9 GB at 8-bit | `hands` | No, home only |
| Reflexes | Answer yes or no in about 0.4 seconds, and return logprobs | Qwen3-1.7B, about 4 GB in use | `reflex` | No, home only |

Screen takeover understands two ways of answering: UI-TARS (`"format": "uitars"`) and Fara-7B (`"format": "fara"`). Another
model that can use a computer won't work until Hearth learns its format, however good it is.

### No model at all

These don't ask a brain: ringing a timer or reminder once it is set, "remember that my shoe size is 8", opening a saved
build, "pull it apart", the 3D page, hand gestures and glowing lights.

## When a setting is empty

| Setting | Then Hearth uses |
|---|---|
| `workshop.brain`, `team.boss` | the brain the person is on |
| `team.worker`, `video.brain` | the household's brain at home: `missions.brain`, then `bays.brain`, then `boot_brain` |
| `missions.brain` | `bays.brain`, then `boot_brain` |
| `bays.brain` | `boot_brain` |
| `workshop.vision_brain` | a brain from `vision.brains` |
| `vision.brains` | the brain the person is on, whether or not it reads pictures |
| `reflex` | nothing: Hearth carries on without it |

## When a model is too small

| What you see | What to do |
|---|---|
| It says it will do something, and nothing happens | The model or its server doesn't handle tool calls. Turn them on in the server, or use a model made for tools |
| Answers about a photo are wrong or made up, or the server reports an error about images | Put a brain that reads pictures in `vision.brains` |
| A Workshop build stops after a part or two | Name a stronger brain in `workshop.brain`, or tell Hearth the real size (below) |
| Long talks lose the thread, or the server reports the context is full | Give the model more context on its server; 32K is the least |
| Team or Studio jobs end with nothing usable | A larger brain for that one job; the others can stay |

**Tell Hearth how big a model is.** Without this, the makers assume 32,768 tokens of context and 12,000 for one answer:

```json
"brains": {"big": {"label": "The big one", "base_url": "http://192.168.1.60:8000/v1", "model": "your-model",
                   "api_key": "none", "context": 65536, "max_output": 16000}}
```

Use the numbers your server was really started with. `max_output` matters most for the Workshop: Hearth tells the brain how many
parts fit into one answer, so a larger number gives builds with more parts, if the brain can write them.

**In a family**, set both on the Settings page instead: Brains, edit, "context size" and "longest answer". A family's brains come from
there, not from `config.json`. (Needs 2.4.7; before that a family's brains lost these two numbers.)

## Home or cloud

- A brain can be at home or in the cloud. A cloud brain needs `network.models_lan_only: false` **and** a key;
  `sudo ./deploy/install.sh --model` asks and sets both.
- Voice, ears, reflexes and screen takeover only work with servers on your own network.
- What a cloud brain is sent: the question, the notes needed to answer it, and pictures you ask it about.
- You can mix: a home brain for the family's day, and a cloud brain for one demanding job.

## Add or change a model

**Any server at home** must speak the OpenAI-style API (`/v1/models` and `/v1/chat/completions`). llama.cpp, vLLM, Ollama,
LM Studio, oMLX and LiteLLM do.

| Job | How |
|---|---|
| The brain | `sudo ./deploy/install.sh --model`: it lists the server's models and tries one before saving |
| Voice on the hub | `sudo ./deploy/install.sh --with-local-voice` |
| Ears on the hub | `sudo ./deploy/install.sh --with-local-ears` |
| Voice or ears on another machine | `REQUIREMENTS.md`, pieces [5](../REQUIREMENTS.md#5-voice-text-to-speech-optional) and [6](../REQUIREMENTS.md#6-ears-speech-to-text-optional) |
| Reflexes | the two steps below |
| Screen takeover | [`TOOLS-SETUP.md`](TOOLS-SETUP.md), "Screen takeover" |

**Reflexes.** Run a small model on llama.cpp's server, on any machine at home with about 4 GB to spare:

```
llama-server -hf Qwen/Qwen3-1.7B-GGUF:Q8_0 --alias qwen3-1.7b --host 0.0.0.0 --port 8002 --jinja -ngl 99 -np 4 -c 16384
```

Then in `config.json`, with that machine's address:

```json
"reflex": {"url": "http://192.168.1.60:8002/v1", "model": "qwen3-1.7b", "parallel": 4}
```

`parallel` is the same number as `-np`.

## Check that a model is good enough

Run the self-check after any change. It asks your real models:

```
cd /opt/knowledge-galaxy && sudo -u hearth-hub python3 preflight.py
```

- each brain: does it answer, and does its server offer that model;
- pictures: can it read the number on a test picture;
- the Workshop: it builds a small model, and says how long that took or that the brain struggles.

It does not grade missions, the Team or the Studio's writing. For those, try one small job and look at the result.
