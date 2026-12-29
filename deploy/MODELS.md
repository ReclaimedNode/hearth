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
| A cloud key and no model hardware | Everything a brain does, paid by use | Reflexes: their model must run at home. Screen takeover only with Claude, switched on by hand |
| One 12B to 30B model at home | Chat, tools, mail, translation, calls. Photos too, if it reads pictures | The Workshop, below about 27B |
| One 27B or larger model at home | The above, plus the Workshop, the Team, the Studio and missions | Large, detailed builds may still stop part-way |
| A large model, and two small ones beside it | Everything, with reflexes and screen takeover | |

Sizes are a guide, not a limit. A newer small model can beat an older large one, so try yours:
[Check that a model is good enough](#check-that-a-model-is-good-enough).

## What to expect

The model decides how good Hearth is at a job, more than anything else. Talking, the house, lists and mail work well with a small model. **Making things does not:** a simulation or a part to
print is a small program that has to be right to the last line.

| Your model | Talking and the house | Making things (Workshop, Lab, Bench) |
|---|---|---|
| 12B or smaller | Good | Expect failures. Ours wrote no working simulation, and three of five Workshop builds came out empty |
| About 27B to 70B | Good | Not measured yet. Expect simple things to work and larger ones to need another try* |
| Very large (we use DeepSeek V4.1 Flash, on hardware most homes don't have) | Good | Good: 12 of 12 simulations ran. 11 of 12 parts were right in the end, 7 of them at once |
| A large cloud model | Good | Should be good*; it costs money for each one |

The pictures and films in our videos and notes were made with the very large one. **Don't go by this table, check yours:** say "check this brain", or see
[Check that a model is good enough](#check-that-a-model-is-good-enough).

## The least a model should have

Look for these before you download one. The second column is enough for everyday use, the third for making things as well.

| | Everyday: talk, the house, mail | Makers: Workshop, Lab, missions |
|---|---|---|
| **Tool calls** | Yes, and its server must pass them on. Without them it says it does something, and nothing happens | Yes |
| **Size** | about 12B | about 27B; more is better for missions |
| **Context** | 32,768 tokens for each person who talks at the same time | 65,536 |
| **Longest answer** | 2,000 tokens | 12,000; 32,000 for large builds |
| **Speed** | about 20 tokens a second, so that speech doesn't wait* | about 40: 5,000 tokens of code then take two minutes* |
| **Reads pictures** | Only for photos and the camera | Only to build from a picture |
| **Thinking out loud** | Off, or able to be switched off: it makes every answer wait | Off, but able to be switched on: Hearth does that by itself, only when a quick answer wasn't good enough |
| **Memory, at 4 bits** | about 12 GB* | about 24 GB* |

\* Our estimate. Memory is for the model and the context in the table; more people at once need more. 8 bits need nearly twice as much.

**Going below that.** We gave a 12B model with 4,096 tokens for an answer the makers' jobs: three of five Workshop builds came out empty, and it wrote no working simulation for the Lab. A large model
(DeepSeek V4.1 Flash) wrote twelve of twelve, in 7 to 18 seconds each. The small one is fine for talking and for the house. So with a small model, leave the makers
alone or give them a brain of their own (`workshop.brain`, `missions.brain`), for example a cloud one.

**Switching the thinking off.** Put what your server understands into the brain's extra settings, for example `{"reasoning_effort": "none"}` or
`{"chat_template_kwargs": {"enable_thinking": false}}`. The installer's `--model` tries this for you. That setting also tells Hearth that this model can think: when a simulation or a part needs it, Hearth switches it on for that one answer
([how](sections/MAKERS.md#the-lab-250)).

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
| Lab: simulations | The same, but shorter: 1,500 to 3,000 tokens* of code that has to run | 27B | `workshop.brain` | Yes |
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
| Screen takeover | Look at a screen and say where to click | UI-TARS-1.5-7B, about 9 GB at 8-bit; or Holo-3.1-9B, about 8 GB at 6-bit (below) | `hands` | Claude, if you switch it on (`hands.claude`); pictures of the screen then leave the house |
| Reflexes | Answer yes or no in about half a second, hold to a grammar and return logprobs | Gemma 4 E2B QAT, a 2.6 GB file, about 4 GB in use | `reflex` | No, home only |

Screen takeover understands two ways of answering: UI-TARS (`"format": "uitars"`) and Fara-7B (`"format": "fara"`). Another
model may answer the UI-TARS way too when it is asked to; Holo-3.1 does. How it counts and what size of picture suits it, Hearth
finds out by itself the first time (a minute or two).

**Which one points better.** A drawn screen of 5120 x 2880 with 19 small things to click, both on llama.cpp on the same Mac, each with the picture size that Hearth found for it, no close-up, one run each:

| | Hits | A look | Memory in use |
|---|---|---|---|
| UI-TARS-1.5-7B, 8-bit | 14 of 19 | 4.1 s | about 12 GB |
| Holo-3.1-9B, 6-bit | 18 of 19 | 4.6 s | about 8.5 GB |

With the small picture that Hearth sent to every model before, both hit 1 to 4 of 19. Only the pointing was measured, not a whole task on a real computer. Serve Holo with its thinking off (`--reasoning-budget 0`
on llama.cpp). Its files: `mradermacher/Holo-3.1-9B-GGUF` (the model and its `mmproj`), Apache 2.0.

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

### Defaults that suit one kind of model

Hearth goes by what a model can do, not by its name. Three things still have a starting point that was made for one kind:

- **Screen takeover** asks for `UI-TARS-1.5-7B-8bit` when `hands.model` is empty, and expects answers in its way. Another model: put its name in `hands.model`. One that answers like Fara-7B: `"format": "fara"`.
  You need not set how it counts or the size of picture (`coords`, `width`): Hearth finds that out, and what you do set comes first. `hands.url` has no default: it has to be set.
- **"Check this brain" judges speed by fixed marks** (15 tokens a second is good, 6 works, with limits). They are about waiting, not about quality, and no setting changes them. A slow model that writes well can still be
  used for everything: choose it, and say "use it anyway" when Hearth asks.
- **Making things** begins at a temperature of 0.6 and with little thinking (`low`), which suits most models at home and not all. Settings, Brains, edit has both for each brain.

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
- Voice, ears and reflexes only work with servers on your own network. Screen takeover does too, unless you switch Claude on for it.
- What a cloud brain is sent: the question, the notes needed to answer it, and pictures you ask it about.
- **Local or cloud** is worked out from the address and shown beside each brain. A router at home (LiteLLM) that passes on to a paid service looks local: set it to "in the cloud" under Settings, Brains, edit.
- Say "switch to the local DeepSeek" or "the paid DeepSeek". Without either word, the one at home is meant.
- You can mix: a home brain for the family's day, and a cloud brain for one demanding job.

## When a brain is off

Another one **at home** steps in, and Hearth says so once. It has to hold the question, read pictures when there is one, and not be "not recommended" for the job. The best checked one comes first. A paid
brain never steps in by itself. Settings, Brains, edit has the choice for each brain: for those who may use it (the usual), for everyone, children too, or never. A question that a brain refuses is not
passed on: only one that can't be reached, or whose server is broken. A server that is merely slow is waited for.

With one brain there is nobody to step in. A second, small one on another machine is enough for talking and the house.

## What a paid brain may cost

Settings, Brains has a limit in dollars a month for the household and for each person, and what was spent. When it is reached, a brain at home answers, or Hearth says why not. Claude's prices are known;
for another paid brain type what it costs under "edit" (dollars for a million tokens in / out, for example `4 / 20`), or it is guessed high.
Many services charge less for the part of a question that they still had from before. If yours says how much, add it as a third number, `4 / 20 / 0.4`; without it that part counts in full, so the limit comes rather too early than too late. This is a count, not a bill: **set a limit at the paid service as well.**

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
llama-server -hf unsloth/gemma-4-E2B-it-qat-GGUF:UD-Q4_K_XL --alias reflex --host 0.0.0.0 --port 8002 --jinja -ngl 99 -np 4 -c 16384
```

Then in `config.json`, with that machine's address:

```json
"reflex": {"url": "http://192.168.1.60:8002/v1", "model": "reflex", "parallel": 4}
```

`parallel` is the same number as `-np`. Without `model`, the first one the server names is used.

**No drafter (MTP) on this server**: leave out `--spec-type` and `--model-draft`. With one, llama.cpp says how sure it is only for the first letter of an answer.

Hearth waits 0.55 seconds for an answer, then carries on without it. `"deadline_ms"` in the same block changes that. A `config.json` from before 2.5.0 may
have `"deadline_ms": 400` in it, and that line counts: take it out.

Hearth asks all questions of one check in one request. Some models do better with one request for each question: `"ask": "apart"` in the same block
(the default is `"together"`). A server that can't answer them together is asked one by one until the next start, and "how are your reflexes?" says why.

Measured on an Apple M5 Max with sentences and right answers written for this (the numbers show a tendency, no more):

| Model | Together | Apart |
|---|---|---|
| Gemma 4 E2B QAT, UD-Q4_K_XL | 65 to 66 of 66; 0.22 s for five questions | 58 of 66; 0.30 s |
| Qwen3-1.7B, Q8_0 | 44 of 66 | 46 of 66; 0.17 s |
| Qwen3.5-4B, UD-Q3_K_XL | 59 to 60 of 66 | 65 of 66; 0.54 s, too close to the limit of 0.55 s |

## Check that a model is good enough

**Say "check this brain"**, or open Settings, Brains, "check". (Needs 2.5.0.) It takes 3 to 20 minutes, and the window has to stay open, because the browser runs what the model writes.

| Job | What it has to do | Good | Works, with limits |
|---|---|---|---|
| Speed | begin to answer, and write | within 2 s, 15 tokens a second | within 6 s, 6 tokens a second |
| Talking and the house | six requests with tools: the right one, with the right values | 5 of 6 | 4 of 6 |
| Long texts | find three words in a text as long as its settings allow (40,000 tokens at most) | all three | two |
| Reading pictures | read a number | yes | |
| Simulations | three that run, draw, move and have a control. One point each, less after a repair | 2.5 of 3 | 1.5 of 3 |
| Parts to print | three whose size, number of pieces and room between them are measured | 2.5 of 3 | 1.5 of 3 |

Below that it says **not recommended**. Something that is right but takes more than three minutes counts as "with limits". Nothing is really switched and nothing is saved. The result belongs to that model with
those settings: change them, and it has to be checked again. It can't judge whether something is beautiful, and three tasks are a sample, so a second check may come out one step
better or worse. A cloud model is only checked after you have said that it may cost money.

Tick only what you want to know: the rest keeps its last result.

**When a server gets another model** under the same name, Settings and the health page say "check it again". That works with vLLM, llama.cpp and others that describe their model in `/v1/models`, not
through LiteLLM.

**The picture and video programs** are in the same list. They get two pictures with facts in them (a red mug to the left of a blue book), and a brain that sees says what it finds, without having been told
what should be there; then a short film, which the browser plays: is it long enough, does it move, how long did it take? Without a brain that sees, a picture only counts as "with limits".

**Give each job the right brain.** Settings, Brains, "Which brain does which job", or "Use it for this" beside a result.

| | |
|---|---|
| "Use the best one for each" | takes the best result among those that were checked, never a paid one |
| What it needs | "Works, with limits" or better in the check for that job. One that is not recommended, or was never checked, is refused; "Use it anyway" takes it nevertheless |
| The brain one talks to | Only a bad result is refused there, not a missing one |
| On the server | `sudo ./deploy/setup.sh family --brain-for lab=big` (`pictures`, `lab` or `bench`; `lab=` takes it back). Without a family: `"workshop": {"lab_brain": "big", "bench_brain": "big"}` in `config.json`. Nobody asks back there |
| Children | stay on their default brain |

**The self-check** looks at whether everything is connected.

Run the self-check after any change. It asks your real models:

```
cd /opt/knowledge-galaxy && sudo -u hearth-hub python3 preflight.py
```

- each brain: does it answer, and does its server offer that model;
- pictures: can it read the number on a test picture;
- the Workshop: it builds a small model, and says how long that took or that the brain struggles.

It does not grade missions, the Team or the Studio's writing. For those, try one small job and look at the result.
