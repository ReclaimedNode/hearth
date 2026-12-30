// Talking over the assistant: a second look at the microphone, only at how loud it is, many times a second. After a fifth of a second of somebody's voice the line that is
// being said pauses; whether it was a person with something to say is decided by the words, which the recogniser brings a moment later (ear.js). Written for this project.
//
// The loudspeaker is heard by the microphone too, and echo cancelling doesn't take all of it away. So it is learned how loud the own voice comes back, compared with how
// loud the line is just then (window.__voiceLevel), and only something clearly louder counts. Measured on a Mac: the own voice comes back at .1 to .2 of its level, a
// person at the desk is at .3. Never learned beyond .18, or nobody would get through.
import { kept, now } from "/v8/desk.js";
import { hold, isHeld, release } from "/v8/mouth.js";

const VOICE_FOR = 180, AT_FIRST = 400;                                    // ms of voice before it counts; ms at the start of a line in which nothing does
const PATIENCE = 3200, LONGEST = 25000;                                   // ms: how long to wait for words, and for somebody who goes on talking
const BURST = 60, AFTER = 260, BETWEEN = 1100;                              // ms of voice that may be a short word ("stop" is hardly longer); how long after it to look; ms between two looks
const FAINT = .02, TALK = .03, NORMAL = 2.6, DEAF = 6, ECHO = { start: .06, least: .02, most: .18 };

let ctx = null;
/** The page's one audio context. Browsers only let it run after somebody has touched the page. */
export function audio() {
  try { ctx ||= new (window.AudioContext || window.webkitAudioContext)(); if (ctx.state === "suspended") ctx.resume().catch(() => {}); } catch { ctx = null; }
  return ctx;
}
for (const touch of ["pointerdown", "keydown", "touchstart"]) addEventListener(touch, audio, { once: true });

export const interrupt = {
  on: kept.get("jarvis-vad") !== "0",
  onPause: () => {}, onResume: () => {},                                  // set by ear.js
  onBurst: () => {},                                                      // too short to pause for, but it could have been "stop": ear.js has it read
  stream: null, worker: null, timer: 0,
  room: .008, demand: NORMAL,                                             // how loud the room is by itself; how many times louder a voice has to be
  echo: ECHO.start, own: 0,                                               // what comes back of the own voice; how loud that is at the moment
  burst: 0, burstAt: -1e6,
  loudFor: 0, sayingFor: 0, at: 0, pausedAt: 0, deafUntil: 0, learnUntil: 0,

  async start() {
    if (this.stream || !this.on || !navigator.mediaDevices?.getUserMedia) return;
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }).catch(() => null);
    const wanted = now.handsFree && this.on && !this.stream && audio();   // it may have been switched off, or on twice, in the meantime
    if (!stream || !wanted) { stream?.getTracks().forEach((t) => t.stop()); return; }          // without this one, "stop" and the name still work
    Object.assign(this, { stream, demand: NORMAL, at: performance.now(), loudFor: 0 });
    const meter = ctx.createAnalyser(), wave = new Uint8Array(meter.fftSize = 512);
    ctx.createMediaStreamSource(stream).connect(meter);
    const look = () => {
      if (this.stream !== stream) return;
      meter.getByteTimeDomainData(wave);
      this.hears(Math.sqrt(wave.reduce((sum, v) => sum + ((v - 128) / 128) ** 2, 0) / wave.length));
    };
    const frame = () => { if (this.stream === stream) { look(); requestAnimationFrame(frame); } };
    // Frames stop when another window covers the page, which is just what happens while a screen is shared. A worker's clock goes on.
    try {
      const url = URL.createObjectURL(new Blob(["setInterval(() => postMessage(0), 40)"], { type: "text/javascript" }));
      this.worker = new Worker(url);
      this.worker.onmessage = () => { URL.revokeObjectURL(url); if (performance.now() - this.at >= 38) look(); };
    } catch { /* then only while the page is visible */ }
    frame();
  },
  stop() {
    this.worker?.terminate();
    this.stream?.getTracks().forEach((t) => t.stop());
    this.worker = this.stream = null;
    this.falseAlarm();                                                    // a line that was paused is not left hanging
  },

  /** One look: loud is 0..1. In milliseconds, never in looks: some screens draw 200 of them a second. */
  hears(loud) {
    const t = performance.now(), ms = Math.min(100, t - this.at), saying = now.speaking && !isHeld("ear");
    this.at = t;
    this.own = Math.max((saying && window.__voiceLevel) || 0, this.own * .5 ** (ms / 200));               // it comes back a little later, and rings on
    this.sayingFor = saying ? this.sayingFor + ms : 0;
    if (t < this.learnUntil) {                                            // the greeting: this is what the own voice sounds like in this room
      if (this.own > .15) this.echo = Math.min(ECHO.most, Math.max(this.echo, loud / this.own));
      this.loudFor = this.burst = 0;
      return;
    }
    const limit = Math.max(FAINT, this.room * this.demand, 2 * this.echo * this.own);
    if (isHeld("ear") && loud > Math.max(TALK, this.room * this.demand) && t - this.pausedAt < LONGEST) this.wait();          // they are still talking
    if (loud < limit) {
      if (this.own > .15) this.echo = Math.min(ECHO.most, Math.max(ECHO.least, loud / this.own, this.echo * .5 ** (ms / 4000)));
      if (this.own < .02) this.room += (loud - this.room) * (1 - .95 ** (ms / 16));
      this.loudFor = Math.max(0, this.loudFor - 2 * ms);
      this.burst = 0;
    } else if (now.handsFree && saying && !now.talking && t > this.deafUntil && this.sayingFor > AT_FIRST) {
      this.loudFor += ms;
      this.burst += ms;
      if (this.burst >= BURST && t - this.burstAt > BETWEEN) { this.burstAt = t; setTimeout(() => { if (this.stream && now.speaking && !isHeld("ear")) this.onBurst(); }, AFTER); }
      if (this.loudFor >= VOICE_FOR) { this.loudFor = 0; this.pause(); }
    } else this.loudFor = 0;
  },
  pause() {
    if (!hold("ear")) return;
    console.debug("[vad] floor cut");
    this.pausedAt = performance.now();
    this.wait();
    this.onPause();
  },
  /** Words are on their way: a little longer. */
  wait() { clearTimeout(this.timer); this.timer = setTimeout(() => this.falseAlarm(), PATIENCE); },
  /** It was a cough or a door. The line goes on, and the next noise has to be louder. */
  falseAlarm() {
    clearTimeout(this.timer);
    if (!isHeld("ear")) return;
    this.demand = Math.min(DEAF, 1.5 * this.demand);
    this.echo = Math.min(ECHO.most, 1.5 * this.echo);
    release("ear");
    this.onResume();
  },
  /** The line that is said now is only its own, so what comes back teaches it how loud that is: echo cancelling needs a moment too, and it would interrupt itself. 0: over. */
  learn(ms) { this.learnUntil = ms ? performance.now() + ms : 0; },
  /** It was a person. */
  meant() { clearTimeout(this.timer); this.demand = NORMAL; this.deafUntil = performance.now() + 1200; },
  async set(on) { this.on = on; kept.set("jarvis-vad", on ? "1" : "0"); if (!on) this.stop(); else if (now.handsFree) await this.start(); },
};
