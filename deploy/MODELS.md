# Hearth model sheet

Every model Hearth uses, what for, and where it runs now. To connect a new or changed model, fill in the
**Connection** lines for that role and hand the sheet back. Keys are never written on this sheet. They are typed into
`config.json` on the hub with `sudo ./deploy/install.sh --keys`.

Status: **RUNNING** (connected and passing preflight) · **NEEDED** (a tool waits for it) · **OPTIONAL** (only if you
want that feature) · **NOT USED** (available, Hearth doesn't need it).

Every local model must speak the **OpenAI-compatible API** (`/v1/chat/completions`, `/v1/models`), as vLLM, llama-server,
oMLX, mlx-vlm and mlx-audio all do.

---

## Brains (thinking, tools, writing)

| Role | Used for | Model now | Where | Status |
|---|---|---|---|---|
| **Main brain** (`network`, the hub's default) | Chat, tool use, sweeps, missions, teardown write-ups, call summaries, capture | DeepSeek-V4.1-Flash (`dsv41-flash`) | gpu-box, 192.168.1.230:8000, vLLM | RUNNING |
| **Second brain** (`second`) | Switch-to brain; vision fallback | Qwen4-35B-A3B uncensored (W8A16), LiteLLM model `qwen` | GPU-BOX-2 vLLM, through LiteLLM at 192.168.1.209:4000 | RUNNING |
| **Mac Studio brain** (`studio`) | Switch-to brain from the hub | DeepSeek-V4.1-Flash, LiteLLM model `main-mac` | Mac Studio TensorFold :8001, through LiteLLM at 192.168.1.209:4000 | RUNNING |
| **Cloud brain** (`claude`) | Optional switch-to brain and vision fallback | Claude Opus 5.5 (`claude-opus-5-5`) | Anthropic (cloud) | OPTIONAL: needs an Anthropic key |

Needs from any brain: tool calls (function calling) and roughly 32K or more of context.

### The makers (1.1.0): which brain does what

| Role | Used for | Model now | Setting | Status |
|---|---|---|---|---|
| **Workshop builder** | Writes a 3D model as parts of three.js code; changes it; answers about it | the brain the person is on, else the main brain | `workshop.brain` (a shelf name pins one) | RUNNING once `install.sh --vendor` has run |
| **Workshop eyes** | A picture on the bench (a product, a sketch, a floor plan) | a brain from `vision.brains` | `workshop.vision_brain` | needs a brain that sees |
| **Workshop, paid** | "Build it on Claude" (asks first) | the `fable` brain (Claude Fable 5.2) | `workshop.cloud_brain` | OPTIONAL: an Anthropic key and cloud allowed |
| **Workshop photos** | "Photograph it", floor-plan miniatures | OpenAI's image model | `openai.api_key` | OPTIONAL, cloud |
| **Team boss / workers** | Plans, weighs and decides / researches and reports | the brain the person is on / the main brain | `team.boss`, `team.worker` | RUNNING |
| **Studio writer / editor** | The script / the film's page (through OpenCode) | the main brain / `missions.brain` | `video.brain` | RUNNING once `install.sh --with-studio` has run |

The Workshop is the demanding one: long, exact code in a strict format. A shelf entry can say how big its model is
(`"context": 65536, "max_output": 16000`); without that, 32768 and 12000 are assumed. preflight builds a small model on
the workshop's brain and reports the first-part time, the total and the parts, or says the brain struggles with it.

## Senses

| Role | Used for | Model now | Where | Status |
|---|---|---|---|---|
| **Eyes** (vision) | /see, EYES, FOCUS screen checks | the main brain (`dsv41-flash` reads images); then `second`, then `claude` | gpu-box | RUNNING |
| **Ears** (speech to text) | Hands-free, conversation mode, Telegram voice notes, the phone line | Parakeet TDT 0.6B v2 (`mlx-community/parakeet-tdt-0.6b-v2`) | OFFICE-MAC, 192.168.1.6:8881, mlx-audio | RUNNING |
| Ears, alternate | Fallback ears | Whisper large-v3-turbo (`mlx-community/whisper-large-v3-turbo`) | OFFICE-MAC :8881 | NOT USED (fails server-side there; Parakeet is used) |
| **Voice** (text to speech) | Hearth speaking: page, Telegram voice notes, phone line | Kokoro-82M (`mlx-community/Kokoro-82M-bf16`), voice `bm_george` | OFFICE-MAC :8881, mlx-audio | RUNNING |
| **Cloned voice** | Speaking in a voice cloned from a clip, or designed from words | VoiceStudio (VoxCPM2 engine) | Mac Studio only (Apple Silicon), port 3900 | OPTIONAL |

## Skills that need their own model

| Role | Used for | Recommended model | Where it could run | Status |
|---|---|---|---|---|
| **Reflex** | Catches answers that claim "done" when no tool did it; tells the brain when the notes don't cover a question; conversation mode's "was that meant for me?" | Qwen3-1.7B GGUF Q8_0 (`Qwen/Qwen3-1.7B-GGUF:Q8_0`, about 1.8 GB), served by **llama-server** (it must return logprobs) | **OFFICE-MAC** (192.168.1.6), `llama-server` on port 8002, beside the Home Assistant Gemma (8001) and the voice server (8881); about 4 GB | NEEDED |
| **Screen takeover** ("take the wheel") | Hearth drives a paired Mac or Windows PC's screen to do a task | UI-TARS-1.5-7B 8-bit MLX (`UI-TARS-1.5-7B-8bit`, about 9 GB), one model shared by every computer | Mac Studio, **oMLX** on port 8000 (beside the Qwen 27B), pinned | RUNNING once oMLX lists it (installed Oct 30 2026); each computer also needs the small Jarvis Hands helper (Tools → Computers) |

Reflex launch on OFFICE-MAC (llama.cpp is already installed there):
```
/opt/homebrew/bin/llama-server -hf Qwen/Qwen3-1.7B-GGUF:Q8_0 --alias qwen3-1.7b --host 0.0.0.0 --port 8002 --jinja -ngl 99 -np 4 -c 16384
```
`reflex.url` is `http://192.168.1.6:8002/v1`, `reflex.parallel` is 4 (one per server slot). OFFICE-MAC check
(Oct 30 2026): 36 GB, Gemma about 10 GB, room for the reflex (about 4 GB) but not also the screen-takeover model.

## Skills that reuse the models above (nothing new to run)

| Skill | Uses |
|---|---|
| Second brain (capture, open loops, people), personality | Main brain |
| Subscription sweep; Google tools | Main brain |
| Missions and the Builder (through OpenCode) | Main brain (`missions.brain`); set it to a stronger coding model here if you add one |
| Website teardowns (REA) | Main brain (write-up); REA itself is not a model |
| Own phone line (Asterisk) | Ears + voice + main brain |
| Telegram voice notes | Ears + voice |
| Web search | SearXNG (192.168.1.208:8888), not a model |

## Available on the network, not used by Hearth

| Model | Where | Note |
|---|---|---|
| Gemma 4 12B (`gemma4-12b`) | OFFICE-MAC :8001 | Home Assistant's Assist agent; Hearth doesn't use it |
| minicpm-v:8b, llama3.2:3b | TrueNAS Ollama (another app's stack) | that app's models |
| nomic-embed-text | TrueNAS Ollama | Embeddings; Hearth searches notes by keywords, so not needed |

---

## Connection (fill in for any role you add or change)

```
Role:            (e.g. Reflex)
Model name:      (exactly as /v1/models lists it, e.g. qwen3-1.7b)
Base URL:        http://<ip>:<port>/v1
Server:          vLLM / llama-server / oMLX / mlx-vlm / mlx-audio / other
Needs a key?     yes / no   (if yes: typed into config.json on the hub, never written here)
Supports:        tool calls [ ]   images [ ]   logprobs [ ]   audio in [ ]   audio out [ ]
Context length:  (tokens)
Notes:           (thinking switch, sampling, anything special)
```
