// guard.js: loaded FIRST on the main page (index.html), before any of the page's own code runs.
//   1. ?mute=1 keeps the tab silent (tests, preflight): no audio element plays out loud, the browser voice says nothing.
//   2. Browser voices: only the ones that run on this device (Chrome's "Google ..." voices send the text to Google).
//   3. Speech recognition stays on the LAN: Chrome's SpeechRecognition streams the microphone to Google's servers, so it
//      is replaced by LocalRecognition, which records here and sends the audio only to this Jarvis (/hear, the LAN ears).
//   4. The microphone switch: while Mic is off, every open microphone track is stopped (the browser's mic light goes
//      out) and no part of the page can open a new one. Remembered across reloads (kg.earsMuted).
//   5. Requests: the page's /chat goes to /v8/chat (our /chat answers in another shape),
//      and every JSON POST carries the person picked on this device (kg.person).
//   6. The 3D libraries are files on this server (vendor/esm, made by setup_vendor.py). If they are missing, a banner
//      says so; the assistant keeps working.
// Nothing here loads anything from another host.
(function () {
  "use strict";
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { if (v == null || v === "") localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* private window */ } },
  };
  const MUTED = new URLSearchParams(location.search).get("mute") === "1";
  const KG = window.KG = { MUTED, store, micOff: store.get("kg.earsMuted") === "1", streams: new Set(), listeners: [] };
  KG.person = () => store.get("kg.person") || "";
  KG.onMic = (fn) => KG.listeners.push(fn);

  // ---- 1. mute
  if (MUTED) {
    const play = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function () { try { this.muted = true; this.volume = 0; } catch (e) {} return play.apply(this, arguments); };
  }
  // ---- 2. on-device voices only (and silence under ?mute=1)
  if ("speechSynthesis" in window) {
    const ss = window.speechSynthesis;
    const gv = ss.getVoices.bind(ss);
    try { ss.getVoices = () => gv().filter((v) => v.localService); } catch (e) {}
    const sp = ss.speak.bind(ss);
    try {
      ss.speak = (u) => {
        if (MUTED) {
          setTimeout(() => { try { u.onstart && u.onstart(new Event("start")); } catch (e) {} }, 0);
          setTimeout(() => { try { u.onend && u.onend(new Event("end")); } catch (e) {} }, 30);
          return;
        }
        if (u && u.voice && !u.voice.localService) u.voice = null;
        return sp(u);
      };
    } catch (e) {}
  }

  // ---- 4. the microphone switch: track every audio stream the page opens
  const md = navigator.mediaDevices;
  if (md && md.getUserMedia) {
    const gum = md.getUserMedia.bind(md);
    md.getUserMedia = async (c) => {
      const wantsAudio = !!(c && c.audio);
      if (wantsAudio && KG.micOff) {
        if (!c.video) throw new DOMException("The microphone is switched off in Jarvis", "NotAllowedError");
        c = Object.assign({}, c, { audio: false });            // camera only (EYES, HOLO); the ears stay shut
      }
      const s = await gum(c);
      if (s.getAudioTracks().length) {
        if (KG.micOff) { s.getAudioTracks().forEach((t) => { t.stop(); s.removeTrack(t); }); return s; }
        KG.streams.add(s);
        s.getAudioTracks().forEach((t) => t.addEventListener("ended", () => { if (!s.getAudioTracks().some((x) => x.readyState === "live")) KG.streams.delete(s); }));
      }
      return s;
    };
  }
  KG.closeAllMics = () => {
    for (const s of KG.streams) { try { s.getAudioTracks().forEach((t) => t.stop()); } catch (e) {} }
    KG.streams.clear();
    for (const r of LocalRecognition.live) { try { r.abort(); } catch (e) {} }
  };
  KG.liveMics = () => [...KG.streams].reduce((n, s) => n + s.getAudioTracks().filter((t) => t.readyState === "live").length, 0);
  KG.setMicOff = (on) => {
    on = !!on;
    KG.micOff = on;
    store.set("kg.earsMuted", on ? "1" : "");
    if (on) KG.closeAllMics();
    KG.listeners.forEach((fn) => { try { fn(on); } catch (e) {} });
  };

  // ---- 3. LocalRecognition: the Web Speech API shape, heard by this Jarvis's ears on the LAN
  function encodeWav(f32) {
    const buf = new ArrayBuffer(44 + f32.length * 2), dv = new DataView(buf);
    const w = (o, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
    w(0, "RIFF"); dv.setUint32(4, 36 + f32.length * 2, true); w(8, "WAVE"); w(12, "fmt ");
    dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
    dv.setUint32(24, 16000, true); dv.setUint32(28, 32000, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true);
    w(36, "data"); dv.setUint32(40, f32.length * 2, true);
    for (let i = 0; i < f32.length; i++) { const x = Math.max(-1, Math.min(1, f32[i])); dv.setInt16(44 + i * 2, x < 0 ? x * 32768 : x * 32767, true); }
    return new Blob([buf], { type: "audio/wav" });
  }
  function down16k(f32, rate) {
    if (rate === 16000) return new Float32Array(f32);
    const ratio = rate / 16000, n = Math.floor(f32.length / ratio), out = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const a = Math.floor(i * ratio), b = Math.min(f32.length, Math.floor((i + 1) * ratio));
      let s = 0; for (let j = a; j < b; j++) s += f32[j];
      out[i] = s / Math.max(1, b - a);
    }
    return out;
  }
  class LocalRecognition {
    constructor() {
      this.lang = "en-US"; this.continuous = false; this.interimResults = false; this.maxAlternatives = 1;
      this.onstart = this.onend = this.onresult = this.onerror = this.onaudiostart = this.onspeechstart = this.onspeechend = null;
      this._on = false;
    }
    _fire(name, ev) { try { const f = this["on" + name]; if (f) f.call(this, ev || new Event(name)); } catch (e) { console.debug("[ears]", e); } }
    start() {
      if (this._on) throw new DOMException("already started", "InvalidStateError");
      this._on = true;
      this._run().catch((e) => { console.debug("[ears]", e); this._finish(); });
    }
    async _run() {
      if (KG.micOff) { this._on = false; setTimeout(() => this._fire("end"), 0); return; }   // Mic off: nothing opens
      LocalRecognition.live.add(this);
      let stream;
      try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); }
      catch (e) {
        LocalRecognition.live.delete(this); this._on = false;
        this._fire("error", Object.assign(new Event("error"), { error: KG.micOff ? "aborted" : "not-allowed" })); this._fire("end"); return;
      }
      if (!this._on) { stream.getTracks().forEach((t) => t.stop()); LocalRecognition.live.delete(this); this._fire("end"); return; }
      this._stream = stream;
      const ctx = this._ctx = new (window.AudioContext || window.webkitAudioContext)();
      const src = ctx.createMediaStreamSource(stream), proc = this._proc = ctx.createScriptProcessor(4096, 1, 1);
      const mute = ctx.createGain(); mute.gain.value = 0;
      src.connect(proc); proc.connect(mute); mute.connect(ctx.destination);   // the processor must run; nothing is heard
      const rate = ctx.sampleRate, frameMs = 4096 / rate * 1000;
      let noise = 0.006, chunks = [], inSpeech = false, hot = 0, quietMs = 0, speechMs = 0, idleMs = 0;
      // Somebody has just started talking over Jarvis: what was recorded before that is his own voice, so leave it out.
      this.fresh = (ms) => { if (!inSpeech) return; chunks = chunks.slice(-Math.ceil(ms / frameMs)); speechMs = chunks.length * frameMs; };
      // The last moment by itself, while the recording goes on: a short word over a long line would be lost in it. drop: what was recorded has been dealt with.
      this.scrap = async (ms, then) => {
        const pcm = chunks.slice(-Math.ceil(ms / frameMs)); let n = 0, o = 0; pcm.forEach((c) => (n += c.length));
        if (!n) return;
        const all = new Float32Array(n); pcm.forEach((c) => { all.set(c, o); o += c.length; });
        try { const r = await fetch("/hear?role=large", { method: "POST", headers: { "Content-Type": "audio/wav" }, body: encodeWav(down16k(all, rate)) }); if (r.ok) then(String((await r.json()).text || "").trim()); }
        catch (e) { console.debug("[ears]", e); }
      };
      this.drop = () => { chunks = []; if (inSpeech) { inSpeech = false; hot = 0; this._fire("speechend"); } };
      this._fire("start"); this._fire("audiostart");
      proc.onaudioprocess = (e) => {
        if (!this._on) return;
        const x = e.inputBuffer.getChannelData(0);
        let s = 0; for (let i = 0; i < x.length; i++) s += x[i] * x[i];
        const rms = window.__micLevel = Math.sqrt(s / x.length), gate = Math.max(0.012, noise * 3);
        if (!inSpeech) {
          if (rms > gate) { if (++hot >= 2) { inSpeech = true; speechMs = 0; quietMs = 0; this._fire("speechstart"); } chunks.push(new Float32Array(x)); }
          else { hot = 0; noise = noise * 0.95 + rms * 0.05; chunks = chunks.slice(-2).concat([new Float32Array(x)]); idleMs += frameMs;
            if (!this.continuous && idleMs > 8000) { this._fire("error", Object.assign(new Event("error"), { error: "no-speech" })); this.stop(); } }
          return;
        }
        chunks.push(new Float32Array(x)); speechMs += frameMs;
        quietMs = rms > gate * 0.7 ? 0 : quietMs + frameMs;
        if (quietMs > 750 || speechMs > 28000) {
          const pcm = chunks; chunks = []; inSpeech = false; hot = 0; idleMs = 0;
          this._fire("speechend");
          if (speechMs - quietMs < 250) return;                                  // a click, not a word
          let n = 0; pcm.forEach((c) => (n += c.length));
          const all = new Float32Array(n); let o = 0; pcm.forEach((c) => { all.set(c, o); o += c.length; });
          this._send(encodeWav(down16k(all, rate)));
          if (!this.continuous) this._stopAudio();
        }
      };
    }
    async _send(wav) {
      this._pending = (this._pending || 0) + 1;
      let text = "";
      try {
        const r = await fetch("/hear?role=large", { method: "POST", headers: { "Content-Type": "audio/wav" }, body: wav });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.error || "HTTP " + r.status);
        text = String(d.text || "").trim();
      } catch (e) {
        this._fire("error", Object.assign(new Event("error"), { error: "network", message: String(e.message || e) }));
      }
      this._pending--;
      if (text) {
        const alt = { transcript: text, confidence: 0.9 };
        const res = Object.assign([alt], { isFinal: true });
        this._fire("result", Object.assign(new Event("result"), { resultIndex: 0, results: [res] }));
      }
      if (!this.continuous || !this._on) this._finish();
    }
    _stopAudio() {
      try { if (this._proc) this._proc.onaudioprocess = null; } catch (e) {}
      try { if (this._stream) this._stream.getTracks().forEach((t) => t.stop()); } catch (e) {}
      try { if (this._ctx) this._ctx.close(); } catch (e) {}
      this._stream = this._proc = this._ctx = null;
      window.__micLevel = 0;
    }
    _finish() {
      if (this._ended) return;
      this._stopAudio(); this._on = false; this._ended = true; LocalRecognition.live.delete(this);
      this._fire("end");
      this._ended = false;
    }
    stop() { const wasOn = this._on; this._on = false; this._stopAudio(); if (!this._pending && (wasOn || LocalRecognition.live.has(this))) this._finish(); }
    abort() { this._on = false; this._pending = 0; this._finish(); }
    addEventListener(name, fn) { const prev = this["on" + name]; this["on" + name] = function (e) { if (prev) prev.call(this, e); fn.call(this, e); }; }
  }
  LocalRecognition.live = new Set();
  window.SpeechRecognition = LocalRecognition;
  window.webkitSpeechRecognition = LocalRecognition;

  // ---- 5. requests
  const RENAME = { "/chat": "/v8/chat" };
  const RENAME_GET = { "/api/voice": "/v8/api/voice" };
  const PERSON_GET = { "/api/lang": 1, "/reflex/last": 1, "/api/model": 1, "/v8/api/voice": 1, "/api/voice": 1, "/api/persona": 1, "/api/face": 1, "/api/orb": 1 };
  const ofetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    try {
      if (typeof input === "string" && input.startsWith("/")) {
        const [p, q] = input.split("?");
        const method = String((init && init.method) || "GET").toUpperCase();
        if (method === "POST" && RENAME[p]) input = RENAME[p] + (q ? "?" + q : "");
        else if (method === "GET" && RENAME_GET[p]) input = RENAME_GET[p] + (q ? "?" + q : "");
        if (method === "GET" && PERSON_GET[p] && KG.person() && !/(?:^|&)person=/.test(q || ""))
          input += (input.indexOf("?") < 0 ? "?" : "&") + "person=" + encodeURIComponent(KG.person());
        if (MUTED && method === "POST" && p === "/tts")
          return Promise.resolve(new Response(JSON.stringify({ fallback: "browser", muted: true }), { status: 503, headers: { "Content-Type": "application/json" } }));
        if (method === "POST" && init && typeof init.body === "string" && init.body.charAt(0) === "{" && KG.person()) {
          const b = JSON.parse(init.body);
          if (b && typeof b === "object" && !b.person) { b.person = KG.person(); init = Object.assign({}, init, { body: JSON.stringify(b) }); }
        }
      }
    } catch (e) { /* leave the request as it was */ }
    return ofetch(input, init);
  };

  // ---- 6. the 3D libraries
  addEventListener("DOMContentLoaded", () => {
    ofetch("/vendor/esm/three/build/three.module.js", { method: "HEAD", cache: "no-store" }).then((r) => {
      if (r.ok) return;
      const b = document.createElement("div");
      b.id = "kgVendor";
      b.style.cssText = "position:fixed;left:50%;top:72px;transform:translateX(-50%);z-index:90;width:min(520px,calc(100vw - 32px));box-sizing:border-box;" +
        "background:#10161d;border:1px solid rgba(251,191,36,.55);color:#fde68a;border-radius:12px;padding:10px 14px;font:13px -apple-system,system-ui,sans-serif;";
      b.append("The 3D brain needs its libraries on this server (they were not installed). On the hub run ");
      const c = document.createElement("code"); c.textContent = "sudo ./deploy/install.sh --vendor"; b.append(c);
      b.append(". Jarvis still answers here meanwhile. ");
      const x = document.createElement("button"); x.type = "button"; x.textContent = "×"; x.setAttribute("aria-label", "Hide");
      x.style.cssText = "all:unset;cursor:pointer;float:right;font-size:18px;line-height:1;margin-left:8px;color:#fde68a";
      x.onclick = () => b.remove(); b.prepend(x);
      KG.noVendor = true;
      try {                                    // the sidebar still tells the truth without the 3D module
        const bn = document.getElementById("brandName"), ct = document.getElementById("counts");
        if (window.GRAPH) {
          if (bn && GRAPH.brand && GRAPH.brand.name) bn.textContent = GRAPH.brand.name;
          if (ct) ct.textContent = `${(GRAPH.nodes || []).length} notes · ${(GRAPH.links || []).length} connections`;
        }
      } catch (e) {}
      document.body.appendChild(b);
    }).catch(() => {});
  });
})();
