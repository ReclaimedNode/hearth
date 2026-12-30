// Eyes: with your permission the camera is opened and Jarvis knows whether you are there and looking. Written for this project.
//
// What comes of it: a hello when you sit down, a sentence that waits while you look away, a yes by nodding and a no by shaking your head, a dry remark about
// your back, your phone or your eyelids, and an answer when you hold something up and ask about it.
//
// The camera opens when somebody asks for it (the Eyes button, "eyes on", "look at me") and never because of a link. A model in this page (MediaPipe,
// from this server) turns each picture into a few numbers, and the picture is gone. One single picture goes to the household's brain (POST /see) when
// you ask what it sees. What others may know is window.__eyes = { on, present, looking, pitch }.
//
//   avatar.js        the orb, the cube and the face in its place       screenwatch.js   the same kind of attention for a shared screen
import { nameless, phrases } from "/v8/phrases.js";
import { avatar } from "/v8/avatar.js";
import { closeCamera, openCamera, whyNot } from "/v8/camera.js";
import { jpeg, screen } from "/v8/screenwatch.js";

const muted = new URLSearchParams(location.search).has("mute");
const desk = () => window.__jarvis, clock = () => performance.now();
const speak = (line) => { try { desk()?.voice?.(line); } catch { /* the voice is busy with something else */ } };

/** Has something been true for so long without a break? */
class Lasting {
  constructor(ms) { this.ms = ms; this.since = null; }
  is(true_, now) { this.since = true_ ? this.since ?? now : null; return this.since !== null && now - this.since > this.ms; }
  reset() { this.since = null; }
}

/* ---------------------------------------------------------------- from a picture to a few numbers */
const FOREHEAD = 10, CHIN = 152;                      // points of MediaPipe's face
const DEGREES = 180 / Math.PI;
/** yaw: the head turned to a side, pitch: up (+) or down (-), in degrees. blink, frown, smile: 0 to 1. height: of the face, as a part of the picture. null: nobody there. */
export function read(result) {
  const points = result?.faceLandmarks?.[0];
  if (!points) return null;
  const m = result.facialTransformationMatrixes?.[0]?.data || [], shape = {};
  for (const { categoryName, score } of result.faceBlendshapes?.[0]?.categories || []) shape[categoryName] = score;
  const both = (name) => ((shape[`${name}Left`] || 0) + (shape[`${name}Right`] || 0)) / 2;
  return {
    yaw: m.length > 10 ? Math.atan2(-m[8], m[10]) * DEGREES : 0, pitch: m.length > 10 ? Math.asin(Math.min(1, Math.max(-1, m[9]))) * DEGREES : 0,
    blink: both("eyeBlink"), frown: both("browDown"), smile: both("mouthSmile"), height: Math.abs((points[CHIN]?.y || 0) - (points[FOREHEAD]?.y || 0)),
  };
}
const looksHere = ({ yaw, pitch }) => Math.abs(yaw) < 22 && pitch > -28 && pitch < 18;
// away for certain, which is much further than "not here": a camera that stands beside the screen must not silence anybody
const looksAway = ({ yaw, pitch }) => Math.abs(yaw) > 38 || pitch < -38 || pitch > 30;

/* ---------------------------------------------------------------- remarks */
const REMARKS = {
  back: ["You're sinking into the screen, sir. The chair has a back as well.", "Your nose will reach the page before you do, sir. Sit up a little."],
  tired: ["Your eyes have been closed more than open, sir. A short walk would do more than another coffee.", "You're nodding off, sir. The work will still be here after a nap, I'm afraid."],
  phone: ["The phone again, sir. It must be a very good story.", "I'm over here, sir, a little above the phone."],
  frown: ["That wasn't it, I take it, sir. Shall I try again?", "I know that look, sir. Tell me what's missing and I'll have another go."],
};
const EACH = 30000;                                   // ms between two remarks of the same kind
const PEACE = 180000;                                 // ms without any after "I need a minute"
const remarks = {
  last: {}, turn: 0, quietUntil: 0,
  make(kind, now) {
    if (now < this.quietUntil || now - (this.last[kind] ?? -Infinity) < EACH) return false;
    this.last[kind] = now;
    speak(REMARKS[kind][this.turn++ % REMARKS[kind].length]);
    return true;
  },
};
const hello = (hour) => (hour < 12 ? "Good morning, sir." : hour < 18 ? "Good afternoon, sir." : "Good evening, sir.");

/* ---------------------------------------------------------------- nodding and shaking the head */
const HEAD = { window: 1400, rest: 2600, tremble: 0.8, nod: 7, shake: 9, clear: 1.6 };       // ms, ms, then degrees; clear: so much more in one direction than in the other
export class Head {
  constructor() { this.track = []; this.restUntil = -Infinity; }
  forget() { this.track = []; }
  /** -> "nod", "shake" or null: there and back again within a moment, clearly in one direction. */
  see({ yaw, pitch }, now) {
    this.track.push({ yaw, pitch, now });
    this.track = this.track.filter((p) => now - p.now <= HEAD.window);
    if (now < this.restUntil || this.track.length < 6) return null;
    const up = this.swing("pitch"), side = this.swing("yaw");
    const found = up.turns > 1 && up.size >= HEAD.nod && up.size > side.size * HEAD.clear ? "nod" : side.turns > 1 && side.size >= HEAD.shake && side.size > up.size * HEAD.clear ? "shake" : null;
    if (found) { this.restUntil = now + HEAD.rest; this.forget(); }
    return found;
  }
  swing(axis) {
    const at = this.track.map((p) => p[axis]), ways = at.slice(1).map((v, i) => v - at[i]).filter((d) => Math.abs(d) >= HEAD.tremble).map(Math.sign);
    return { size: Math.max(...at) - Math.min(...at), turns: ways.filter((w, i) => i && w !== ways[i - 1]).length };
  }
}
/** Is something waiting for a yes? The desk knows about its own questions; for the others, see whether one of the sentences on the page would take a yes just now. */
let asked = { at: -Infinity, waits: false };
function somethingWaits(now) {
  if (now - asked.at < 250) return asked.waits;       // the camera asks thirty times a second
  const takes = (route) => { try { return route.name !== "focus:task" && !!route.re.test("yes, do it"); } catch { return false; } };     // (that one takes any sentence at all)
  asked = { at: now, waits: !!desk()?.confirmPending?.() || (window.__jarvisRoutes || []).some(takes) };
  return asked.waits;
}

/* ---------------------------------------------------------------- what follows from the numbers */
const LONG_GONE = 300000;                             // ms: somebody who comes back after this is greeted
const ANSWER_FRESH = 45000;                           // ms an answer on the screen can be what is frowned or smiled at
export class Watcher {
  constructor() {
    this.head = new Head();
    this.phone = new Lasting(700); this.back = new Lasting(700); this.frown = new Lasting(2600); this.smile = new Lasting(1400); this.away = new Lasting(900);
    this.lids = [];                                   // the last minute: [time, were the eyes shut]
    this.upright = null; this.learned = 0;            // how high the face stands when somebody sits up, and from how many pictures that is known
    this.face = null; this.lastSeen = -Infinity; this.greet = true; this.smiledAt = 0;
    this.rest();
  }
  /** The camera is off: let go of everything. */
  rest() { this.release(); this.face = null; this.met = false; this.looking = false; this.waited = false; this.pinged = -Infinity; this.head.forget(); this.away.reset(); }
  get present() { return !!this.face; }

  see(face, now) {
    if (face && now - this.lastSeen > LONG_GONE) this.greet = true;
    if (face) this.lastSeen = now;
    this.face = face;
    this.looking = !!face && looksHere(face);
    this.attention(now);
    if (!face) return;
    if (this.greet && this.looking) { this.greet = false; avatar.smile(); speak(hello(new Date().getHours())); }
    this.manners(face, now);
    this.answerByHead(face, now);
    this.reaction(face, now);
  }

  /** The sentence being spoken waits for somebody who has turned away, a minute at the most. */
  attention(now) {
    if (this.looking) this.met = true;                // before the first look nothing is held back: perhaps the camera just stands crooked
    const gone = this.met && !!this.face && !window.__handsActive && looksAway(this.face);      // an empty chair is no reason to stop, and driving the computer has a voice of its own
    if (this.away.is(gone, now) && !this.holding && !this.waited) { this.holding = true; this.heldAt = now; desk()?.attnHold?.(true); }
    if (!gone) this.waited = false;
    if (this.holding && now - this.heldAt > 60000) { this.waited = true; this.release(); }
    if (this.holding && !gone) this.release();
    if (this.looking && now - this.pinged > 30000) { this.pinged = now; desk()?.attnLook?.(); }                // a briefing may have been waiting for this look
  }
  release() { if (this.holding) { this.holding = false; desk()?.attnHold?.(false); } }

  manners({ blink, pitch, height }, now) {
    this.lids = [...this.lids.filter(([t]) => now - t < 60000), [now, blink > 0.55]];
    if (this.lids.length > 40 && this.lids.filter(([, shut]) => shut).length > 0.28 * this.lids.length) remarks.make("tired", now);
    // sitting up is learned while somebody looks here, quickly at first and slowly later, and never from a face that has come closer: that is what it is there to notice
    if (this.looking && blink < 0.4 && (this.upright === null || height < this.upright * 1.15)) {
      this.upright = this.upright === null ? height : this.upright + (height - this.upright) * (this.learned < 200 ? 0.02 : 0.002);
      this.learned++;
    }
    if (this.back.is(this.learned > 100 && height > this.upright * 1.32, now)) remarks.make("back", now);
    if (this.phone.is(pitch < -35, now)) remarks.make("phone", now);
  }

  answerByHead(face, now) {
    const waits = somethingWaits(now);
    if (!waits || !this.waiting) this.head.forget();  // a movement from before the question is no answer to it
    this.waiting = waits;
    const answer = waits && this.head.see(face, now);
    if (!answer) return;
    desk()?.status?.(answer === "nod" ? "● you nodded: yes" : "● you shook your head: no");
    (window.__jarvisAsk || desk()?.ask)?.(answer === "nod" ? "yes, do it" : "no, cancel");
  }

  reaction({ frown, smile, blink }, now) {
    const shown = window.__jarvisShownAt || 0, age = Date.now() - shown, fresh = !!shown && age < ANSWER_FRESH;
    if (this.frown.is(fresh && frown > 0.55 && blink < 0.5, now) && remarks.make("frown", now)) this.frown.reset();         // squinting into the sun pulls the brows down too
    if (this.smile.is(fresh && smile > 0.55 && age > 1200 && shown !== this.smiledAt, now)) {
      this.smiledAt = shown;                          // once for each answer
      avatar.smile();
      fetch("/episode", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: "eyes", text: "They smiled at the answer on the screen." }) }).catch(() => {});
    }
  }
}
const watcher = new Watcher();

/* ---------------------------------------------------------------- the camera */
const camera = {
  on: false, opening: null, turn: 0,                  // turn: closing it while it is still opening makes the opening one give up
  video: Object.assign(document.createElement("video"), { muted: true, playsInline: true }), stream: null, model: null,

  open(quietly) { return this.on ? Promise.resolve(true) : (this.opening ||= this.start(quietly).finally(() => { this.opening = null; })); },
  async start(quietly) {
    const turn = ++this.turn, gaveUp = () => turn !== this.turn;
    draw("…");
    try {
      this.model ||= await loadModel();
      if (!gaveUp()) this.stream = await openCamera({ width: { ideal: 960 }, height: { ideal: 540 } });
      if (!gaveUp()) { this.video.srcObject = this.stream; await this.video.play(); }
      if (gaveUp()) { this.letGo(); draw("off"); return false; }
    } catch (e) {
      this.letGo(); draw("off");
      if (gaveUp()) return false;
      console.warn("[eyes] the camera stays closed", e);
      speak(whyNot(e));
      desk()?.showLine?.(`The camera could not be opened: ${e?.name || "unknown"}. ${e?.message || ""}`);
      return false;
    }
    this.on = window.__eyesHot = true;                // __eyesHot: while somebody is looked at, nobody has to say the name first, in the relaxed mode (ear.js)
    draw("watching", true);
    avatar.takeSeat();
    const ear = openEar();
    desk()?.listen?.();
    if (!quietly) speak(`I can see you now, sir.${ear}`);
    this.look();
    return true;
  },
  close(quietly) {
    this.turn++;
    if (!this.on) return;
    this.on = window.__eyesHot = false;
    this.letGo();
    watcher.rest(); publish();
    avatar.leaveSeat();
    draw("off");
    if (!quietly) speak("My eyes are closed, sir.");
  },
  letGo() { closeCamera(this.stream); this.stream = null; this.video.srcObject = null; },

  look() {
    if (!this.on) return;
    requestAnimationFrame(() => this.look());
    const { video, model } = this;
    if (video.readyState < 2 || video.currentTime === this.seen) return;               // no new picture yet
    this.seen = video.currentTime;
    const now = clock();
    try { watcher.see(read(model.detectForVideo(video, now)), now); } catch (e) { if (!this.complained) { this.complained = true; console.warn("[eyes] a picture was lost", e); } }
    publish();
  },
  picture() { return this.on ? jpeg(this.video, 1024, 0.72) : null; },
};
function publish() { window.__eyes = { on: camera.on, present: watcher.present, looking: watcher.looking, pitch: Math.round((watcher.face?.pitch || 0) * 10) / 10 }; }

async function loadModel() {
  const { FaceLandmarker, FilesetResolver } = await import("/vendor-holo/vision_bundle.mjs"), files = await FilesetResolver.forVisionTasks("/vendor-holo/wasm");
  const make = (delegate) => FaceLandmarker.createFromOptions(files, { baseOptions: { delegate, modelAssetPath: "/vendor-holo/face_landmarker.task" }, numFaces: 1, runningMode: "VIDEO", outputFaceBlendshapes: true, outputFacialTransformationMatrixes: true });
  return make("GPU").catch(() => make("CPU"));
}
/** Being looked at without being heard is odd, so the microphone comes on too. Never from a muted page. -> what to add about it */
export function openEar() {
  const d = desk();
  if (!d?.hearing || d.hearing()) return "";
  if (!muted) d.hear?.(true);
  return d.hearing() ? " And I'm listening." : " I can't hear you, though: tap the ear for that.";
}
addEventListener("pagehide", () => { camera.letGo(); screen.letGo(); });              // a camera that stays taken can't be opened by the next page

/* ---------------------------------------------------------------- "what do you think of this?" */
const ROLE = "You are Jarvis, answering the person you work for. One to three sentences: what you really see, to the point, with a dry sense of humour. ";
async function seeAndAnswer(q) {
  const onScreen = !camera.on && screen.on;           // with only the screen shared, "this" is on the screen, and no camera is opened for it
  if (!onScreen && !camera.on) {
    if (!(await camera.open())) return;
    await new Promise((ok) => setTimeout(ok, 900));   // the first pictures of a camera are dark
  }
  const image = onScreen ? screen.picture() : camera.picture();
  if (!image) { speak("I couldn't see that well enough, sir."); return; }
  speak("Let me see, sir.");
  const about = onScreen ? "The picture is their screen, which they share with you." : "The picture is from their camera: they sit in front of you, and may be holding something up.";
  const r = await ask(image, `${ROLE}${about} What they said: ${q}`);
  if (r) desk()?.say?.(r.answer || r.text || r.error || "I looked, sir, and have nothing to say about it."); else speak("I couldn't get an answer about that, sir.");
}
export const ask = (image, question) => fetch("/see", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ image, question }) }).then((r) => r.json()).catch(() => null);

/* ---------------------------------------------------------------- the button and the sentences */
const style = document.createElement("style");
style.textContent = `
#eyesChip { position: fixed; z-index: 60; right: 34px; top: calc(46% + 236px); box-sizing: border-box; width: 204px; display: flex; justify-content: space-between; align-items: center; padding: 9px 14px; border: 1px solid #40e0ff47; border-radius: 12px;
  background: #081014c7; backdrop-filter: blur(8px); color: #9adbe8; font: 11px ui-monospace, Menlo, monospace; letter-spacing: .14em; cursor: pointer; user-select: none; transition: color .25s, border-color .25s; }
#eyesChip::after { content: attr(data-state); color: #5a7d8a; letter-spacing: .1em; }
#eyesChip.on { border-color: #40e0ffcc; color: #40e0ff; } #eyesChip.on::after { color: #7dffd9; }
#voiceLabel { position: fixed; z-index: 60; right: 34px; top: calc(46% + 150px); width: 204px; color: #7fa596; font: 11px/1.4 ui-monospace, Menlo, monospace; text-align: center; opacity: 0; pointer-events: none; transition: opacity .6s; }
#voiceLabel.show { opacity: 1; } #voiceLabel b { color: #40e0ff; } #voiceLabel i { display: block; font-style: normal; }
`;
const chip = Object.assign(document.createElement("div"), { id: "eyesChip", textContent: "EYES", title: "Let Jarvis see you. The camera's picture stays in this page.",
  onclick: () => (camera.on || camera.opening ? camera.close() : camera.open()) });
function draw(state, on = false) { chip.dataset.state = state; chip.classList.toggle("on", on); }
draw("off"); publish();
document.head.append(style); document.body.append(chip, avatar.seat, avatar.picker, Object.assign(document.createElement("div"), { id: "voiceLabel" }));       // mouth.js writes into the last one when the voice changes
window.__renderVoiceLabel?.();

const { only, starting, within } = phrases({ see: "notice|see|tell", wear: "beard|dress|face|glasses|hair|haircut|hat|jacket|look|outfit|shirt|shoes|suit|tie" });
const OPEN = only("eyes (on|open)"), CLOSE = only("eyes (close|closed|off)"), LOOK = starting("look at me");
const MINUTE = only("(no|ok|okay)? i need to (check|do|finish|handle) (something|this) (important|real quick)?", "(no|ok|okay)? this is important", "(no|ok|okay)? i need a (minute|moment|second)", "(no|ok|okay)? give me a (minute|moment|sec|second)",
  "(no|ok|okay)? (i'm|i am) doing something important", "(no|ok|okay)? it's important", "(no|ok|okay)? its important");
const ABOUT_ME = within("what do you (make|think) (about|of)", "do you like (it|my|that|the|this|what)", "how (do i|does (it|that|this)) look", "do you <see> (anything|if|it|me|my|that|the|this|what)", "(are|can) you (looking at|seeing|watching) me",
  "what (am i|do i have|is in my hand) (holding|in my hand|wearing)?", "(what's|what is) (in my hand|on my (desk|face|head|shirt))");
// with the camera closed it takes a clearer hint: "what do you think of the budget?" is no reason to open it
const SHOWING = starting("what do you (make|think) (about|of) (it|that|this|my <wear>)", "how (do i|does this) look", "rate (this|my <wear>)");
// "can you ..." has been taken off as politeness by then. "Tell me the time" is not about anything there is to see
const CAN_YOU = starting("(notice|see) (anything|it|me|my <wear>|that|this)", "<see> (how|if|that|what) (i|i'm|my)", "<see> (what's|what is) in my hand");
const SCREEN = within("screen~s"), NOT_SCREEN = (means) => (q) => means(q) && !SCREEN(q);

const ROUTES = [
  ["minute", (q) => camera.on && MINUTE(q), () => { remarks.quietUntil = clock() + PEACE; speak("Of course, sir. Not a word from me for a while."); }],
  ["open", OPEN, () => camera.open()], ["close", CLOSE, () => camera.close()],
  ["look", LOOK, (q) => seeAndAnswer(q)],
  ["about", (q) => camera.on && NOT_SCREEN((s) => ABOUT_ME(s) || CAN_YOU(s))(q), (q) => seeAndAnswer(q)],
  ["showing", NOT_SCREEN(SHOWING), (q) => seeAndAnswer(q)],
  ["screen-on", only("watch my screen", "keep an eye on my screen", "screen watch on"), () => screen.open()], ["screen-off", only("stop watching (my screen)?", "screen watch off"), () => screen.close()],
  ["face-show", only("show me? your face", "face on"), () => avatar.allow(true)], ["face-hide", only("hide your face", "face off"), () => avatar.allow(false)],
  ["cube", only("use (the|your) (block|cube)", "spinning face"), () => avatar.choose("cube")], ["face", only("use (the|your) (face|flat face|picture|portrait)", "just your face"), () => avatar.choose("portrait")],
  ["orb", only("(bring back|use) the (orb|ring)", "orb instead"), () => avatar.choose("orb")],
];
(window.__jarvisRoutes ||= []).push(...ROUTES.map(([name, means, act]) => {
  const test = (q) => !!means(nameless(q));
  return { name: `eyes:${name}`, re: { test, exec: () => null, [Symbol.match]: (q) => (test(q) ? [q] : null) }, handler: async (q) => act(nameless(q)) };
}));
screen.attach({ speak, ear: openEar, ask, chairEmpty: () => camera.on && !watcher.present, say: (line) => desk()?.say?.(line), listen: () => desk()?.listen?.() });

// for fable.js, focus.js, makers.js, sharing.js and the tests
window.__eyesG = { enable: (quietly) => camera.open(quietly), disable: (quietly) => camera.close(quietly), grabFrame: async () => camera.picture(), WATCH: screen, watcher, avatar };
