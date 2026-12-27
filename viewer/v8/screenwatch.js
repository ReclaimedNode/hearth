// Watching the shared screen: "Watch my screen." When nothing has moved on it for a minute, somebody may be stuck, and Jarvis asks whether he can help. Written for this project.
//
// A tiny copy of the screen (64 by 36 points) is compared with the one before, here in the page, every five seconds. Only when it has stood still does one readable picture
// go to the household's brain (POST /see), and then not again for three minutes. The same shared picture serves the Workshop, the focus timer and questions about the screen.

/** One picture out of a <video>, not wider than `most`, as the text of a JPEG; null when it shows nothing yet. */
export function jpeg(video, most, quality) {
  const { videoWidth: w, videoHeight: h, readyState } = video || {};
  if (!w || readyState < 2) return null;
  const scale = Math.min(1, most / w), canvas = Object.assign(document.createElement("canvas"), { width: Math.round(w * scale), height: Math.round(h * scale) });
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
  const [, data] = canvas.toDataURL("image/jpeg", quality).split(",");
  return data.length > 3000 ? data : null;            // all black is far smaller
}

const EVERY = 5000, STILL = 60000, REST = 180000;     // ms: between two looks, until it counts as stuck, until it may be said again
const SMALL = { width: 64, height: 36 };
const DIFFERENT = 34, MOVED = 0.02;                   // a point has changed when red, green and blue together moved by more; the screen has when more than this part of its points did

export function moved(before, after) {
  if (!before) return 1;
  let n = 0;
  for (let i = 0; i < after.length; i += 4) n += Math.abs(after[i] - before[i]) + Math.abs(after[i + 1] - before[i + 1]) + Math.abs(after[i + 2] - before[i + 2]) > DIFFERENT;
  return n / (after.length / 4);
}
/** How long has the screen stood still? -> true when it is time to say something. */
export class Patience {
  constructor() { this.since = null; this.said = -Infinity; }
  next(part, now) {
    if (part > MOVED || this.since === null) { this.since = now; return false; }
    if (now - this.since < STILL || now - this.said < REST) return false;
    this.since = this.said = now;
    return true;
  }
}

const STUCK = "You are Jarvis. The picture is the screen of the person you work for, and nothing on it has moved for a minute: they may be stuck, or far away in their thoughts. In one or two short sentences, "
  + "say what is in front of them and offer something that really helps with it: a hand, the next step, or a reason to go on. Dry humour is welcome, reproach is not.";

export const screen = {
  on: false, stream: null, video: null, opening: null, desk: null,
  /** desk: what eyes.js lends: speak, say, listen, ear, ask, chairEmpty. */
  attach(desk) { this.desk = desk; },

  open() { return this.on ? Promise.resolve(true) : (this.opening ||= this.start().finally(() => { this.opening = null; })); },
  async start() {
    try {
      this.stream = await navigator.mediaDevices.getDisplayMedia({ audio: false, video: { frameRate: 2 } });
      this.video = Object.assign(document.createElement("video"), { muted: true, playsInline: true, srcObject: this.stream });
      await this.video.play();
    } catch {
      this.letGo();
      this.desk.speak("I wasn't given a screen to watch, sir.");
      return false;
    }
    this.on = true;
    this.before = null; this.patience = new Patience();
    this.timer = setInterval(() => this.look(), EVERY);
    this.stream.getVideoTracks()[0]?.addEventListener("ended", () => this.close(true));
    const ear = this.desk.ear();
    this.desk.listen();
    this.desk.speak(`I'm watching your screen, sir, and I'll say something when you seem stuck.${ear}`);
    setTimeout(() => { if (this.on) window.__focusOffer?.(); }, 3500);                 // whoever shares a screen may be about to work: focus.js offers its timer
    return true;
  },
  /** ended: the sharing was stopped in the browser. */
  close(ended) {
    if (!this.on) return;
    this.on = false;
    clearInterval(this.timer);
    const lock = window.__focusG?.LOCK;
    if (lock?.on && !lock.own) window.__focusG.lockOff();               // the focus timer looked at this same picture
    this.letGo();
    this.desk.speak(ended ? "The screen isn't shared any more, sir, so I've stopped watching." : "I've stopped watching your screen, sir.");
  },
  letGo() { this.stream?.getTracks().forEach((track) => track.stop()); this.stream = null; if (this.video) this.video.srcObject = null; this.video = null; },

  picture() { return this.on ? jpeg(this.video, 1280, 0.68) : null; },
  look() {
    if (!this.video?.videoWidth || this.video.readyState < 2) return;
    this.small ||= Object.assign(document.createElement("canvas"), SMALL).getContext("2d", { willReadFrequently: true });
    this.small.drawImage(this.video, 0, 0, SMALL.width, SMALL.height);
    const now = this.small.getImageData(0, 0, SMALL.width, SMALL.height).data, part = moved(this.before, now);
    this.before = now;
    if (!this.desk.chairEmpty() && this.patience.next(part, performance.now())) this.help();
  },
  async help() {
    const image = this.picture(), r = image && await this.desk.ask(image, STUCK), line = r && (r.answer || r.text);
    if (line && this.on) this.desk.say(line);
  },
};
