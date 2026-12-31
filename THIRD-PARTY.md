# Third-party software bundled with Hearth

Served from `viewer/vendor/` on your own server; the page never downloads them from the internet. Exact files and
sha256 checksums are pinned in `viewer/vendor/VERSIONS.txt` (self-test J checks them).

| Component | Version | License | Used for |
|---|---|---|---|
| [three.js](https://github.com/mrdoob/three.js), [3d-force-graph](https://github.com/vasturiano/3d-force-graph), [three-spritetext](https://github.com/vasturiano/three-spritetext) | 0.186.0, 1.80.0, 1.10.0 | MIT | the 3D galaxy; built locally by `setup_vendor.py`, not stored in the repo |
| [MediaPipe Tasks Vision](https://github.com/google-ai-edge/mediapipe) (hand and face landmarkers, WASM) | the `@mediapipe/tasks-vision` release in V8.1 | Apache-2.0 | HOLO gestures and EYES, run entirely in the browser. **Modified:** Google's usage-logging call is disabled (see `viewer/vendor/VERSIONS.txt`) |

| three.js and its add-ons, inside `viewer/vendor/esm/workshop-stage.js` | 0.186.0 | MIT | the Workshop's 3D stage; bundled locally by `setup_vendor.py` with the stage kit, not stored in the repo |

The Workshop, its page and its engines follow the design of the brain-jarvis V8.2 and V8.3 packages by Zubair Trabzada; the code
was written again for this project. The stage kit (`workshop/kit-core.js`, `kit-mat.js`, `kit-make.js`), the call card and the team
board (`viewer/v8/calls.js`, `team.js`) do what the V8.2 originals were designed to do, and keep the same names for a build to use.
The package's two sample builds were removed in 2.0.0.

Some of the server's files began as his too: the control of a computer, app connections, the voice setup and the languages (`osctl_link.py`, `hands_link.py`,
`mcp_link.py`, `setup_voice.py`, `lang_link.py`) were ported from V8.1 and V8.2 and changed since; missions, reflexes, the team and the sweep
(`missions_link.py`, `reflex_link.py`, `team_link.py`, `sweep_link.py`) were built again after his.

`viewer/vendor/mediapipe/vision_bundle.worker.js` is MediaPipe Tasks Vision again (Apache-2.0), as a plain script for the
hand tracker's worker. **Modified:** it is made from the modified `vision_bundle.mjs` above (logging disabled), with the
module's export list replaced by `self.MPVision = { FilesetResolver, HandLandmarker }`.

The weather is looked up at [MET Norway](https://api.met.no) when somebody asks for it: their data, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), put into words and
other units by the hub. Where a place is comes from Wikipedia. Neither is part of this repository.

**Hearth for Mac** runs this hub inside the app, and can run a model there too. The engine for it, [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT), comes with the app, not with this
repository. The models `app_engine.py` offers are fetched from [Hugging Face](https://huggingface.co) when somebody asks for one, and keep their own licenses: Gemma 4 (Google) and Qwen 3.5 (the Qwen team), both
prepared by Unsloth, and Muse Glimmer 1.5 (Meta) are under Apache-2.0; Nemotron 3 Nano is licensed by NVIDIA Corporation under the
[NVIDIA Nemotron Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-nemotron-open-model-license/).

Optional tools the installer can fetch on request (Asterisk, Chromium, faster-whisper, Node packages for missions and
teardowns; for the Studio: [HyperFrames](https://github.com/heygen-com/hyperframes) 0.9.107, Apache-2.0, and
[GSAP](https://gsap.com) 3.15.0, under GSAP's own standard license) keep their own licenses and are not part of this
repository.
