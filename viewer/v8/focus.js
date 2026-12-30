// The focus timer on the desk. Written for this project. "Thirty minutes on this": the hub keeps the time and decides what to say
// (focus_link.py). This file is its eyes and its voice: the chip with the time, the sentences, and the news of whether you are at your work.
//
// The news is three words, yes or no each: somebody is there, the head is down over a phone, the shared screen shows something else. The
// camera is read by eyes.js and the screen by Watch below, both in this page, and neither picture ever leaves it. From the hub's answer only
// the time, the state and the line to say are used.
//   POST /focus/state { eyes: { present, down, screen_off } }  every 0.65 s during a session     POST /focus/start, stop, pause, resume,
//   extend, intent, excuse, retarget, snooze, nag, sergeant                                      a muted page only looks: GET /focus/state
import { nameless, phrases } from "/v8/phrases.js";

const muted = new URLSearchParams(location.search).has("mute");
const desk = () => window.__jarvis, now = () => performance.now();
const say = (text) => desk()?.voice?.(text);
const oneOf = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const post = (what, body) => fetch(`/focus/${what}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }).then((r) => r.json()).catch(() => null);

/* ---------------------------------------------------------------- is this still the page the work is on? */
// Only the top of the shared picture is compared: the menu bar and the row of tabs. Scrolling or typing does not touch it, another tab or
// another program changes it. Its right end is left out, because the clock and the notifications live there.
const PART = { width: 0.9, height: 0.09 }, SMALL = { width: 128, height: 10 };
const EVERY = 1200;                                   // ms between two looks
const MOVED = 0.12;                                   // a point has changed when its brightness (0 to 1) differs by more than this
const ANOTHER = 0.035;                                // so many of the points have to have changed. A different tab is only 5 to 15 in a hundred
const IN_A_ROW = 2;                                   // looks, before it counts: a menu that drops down is not a detour

/** How much of the strip is different: 0 the same, 1 all of it. */
export function difference(before, after) {
  if (before?.length !== after?.length || !after?.length) return 0;
  return after.reduce((n, v, i) => n + (Math.abs(v - before[i]) > MOVED), 0) / after.length;
}

export class Watch {
  constructor() { this.on = false; this.own = false; this.canvas = null; this.forget(); }
  /** What is on the screen at the next look is the work. */
  forget() { this.work = null; this.takenHere = false; this.strange = 0; }
  get elsewhere() { return this.on && this.strange >= IN_A_ROW; }

  /**
   * Share the screen, or use the picture eyes.js has already. -> { on, line }: what to say about it. No line when the browser said no: it only
   * opens its window after a click, or somebody pressed Cancel there.
   */
  async start() {
    if (this.on) return { on: true, line: "" };
    try {
      const shared = window.__eyesG?.WATCH, theirs = shared?.on && shared.stream;
      this.own = !theirs;
      this.stream = theirs || await navigator.mediaDevices.getDisplayMedia({ audio: false, video: { displaySurface: "monitor", frameRate: 2 }, preferCurrentTab: false, selfBrowserSurface: "exclude", surfaceSwitching: "exclude" });
      const [track] = this.stream.getVideoTracks(), surface = track?.getSettings?.().displaySurface || "monitor";
      if (surface === "browser") {                    // a tab goes on showing itself to us whatever you look at
        this.release();
        return { on: false, line: "With a single tab I can't see when you go somewhere else, sir. Share the entire screen for that. Until then I just keep the time." };
      }
      this.video = Object.assign(document.createElement("video"), { muted: true, playsInline: true, srcObject: this.stream });
      await this.video.play();
      track?.addEventListener("ended", () => this.stop());
      this.forget();
      this.on = true;
      this.timer = setInterval(() => this.look(), EVERY);
      return { on: true, line: surface === "window" ? "I'm watching that window, sir. With the entire screen I would notice more." : "I'm watching the entire screen, sir. If you wander off, I'll notice." };
    } catch {
      this.release();
      return { on: false, line: "" };
    }
  }
  stop() { if (!this.on) return; this.on = false; clearInterval(this.timer); this.forget(); this.release(); }
  release() {
    if (this.own) this.stream?.getTracks().forEach((track) => track.stop());      // the picture eyes.js shares is not ours to end
    this.stream = null; this.own = false;
    if (this.video) this.video.srcObject = null;
    this.video = null;
  }

  look() {
    const strip = this.strip();
    if (strip) this.compare(strip, document.hidden);
  }
  /** away: this page is not the one in front. */
  compare(strip, away) {
    if (this.work && this.takenHere && away) this.forget();           // the first look was at this very page. Now you have gone to your work: that is it
    if (!this.work) { this.work = strip; this.takenHere = !away; return; }
    this.strange = difference(this.work, strip) > ANOTHER ? this.strange + 1 : 0;
  }
  strip() {
    const { video } = this, { width, height } = SMALL;
    if (!video?.videoWidth || video.readyState < 2) return null;
    this.canvas ||= Object.assign(document.createElement("canvas"), SMALL).getContext("2d", { willReadFrequently: true });
    this.canvas.drawImage(video, 0, 0, Math.round(video.videoWidth * PART.width), Math.max(1, Math.round(video.videoHeight * PART.height)), 0, 0, width, height);
    const { data } = this.canvas.getImageData(0, 0, width, height);
    return Float32Array.from({ length: width * height }, (_, i) => (data[4 * i] + data[4 * i + 1] + data[4 * i + 2]) / 765);
  }
}
const watch = new Watch();
addEventListener("pagehide", () => watch.release());

/** What the hub hears about you: these three and nothing else. Without a camera and a screen, nothing at all. */
export function newsOfYou() {
  const eyes = window.__eyes?.on ? window.__eyes : null;
  if (!eyes && !watch.on) return null;
  return { present: eyes ? !!eyes.present : true, down: !!eyes && eyes.pitch < -35, screen_off: watch.elsewhere };        // -35 degrees: looking into one's lap
}

/* ---------------------------------------------------------------- the session */
const session = { on: false, paused: false, on_target: true, remain_ms: 0, drifts: 0 };
let polling = 0, answerAfter = false;                 // answerAfter: the line that comes next ends with a question

const clock = (ms) => { const s = Math.max(0, Math.floor((ms || 0) / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };

function take(news) {
  if (!news || typeof news !== "object") return;
  Object.assign(session, { on: !!news.on, paused: !!news.paused, on_target: news.on_target !== false, remain_ms: Number(news.remain_ms) || 0, drifts: Number(news.drifts) || 0 });
  window.__focusHot = session.on;                     // during a session nobody has to say the assistant's name first, in the relaxed mode (ear.js)
  draw();
  if (typeof news.say === "string" && news.say) {
    const spoken = news.report ? desk()?.say?.(news.say) : say(news.say);          // the report at the end is worth reading too
    if (answerAfter) { answerAfter = false; Promise.resolve(spoken).then(() => desk()?.listen?.()); }
  }
  if (session.on) polling ||= setInterval(ask, 650);
  else { clearInterval(polling); polling = 0; watch.stop(); }
}
/** A muted page must not fetch the lines to say: the hub gives each of them out once, and the page that can speak would miss it. */
async function ask() {
  take(muted ? await fetch("/focus/state").then((r) => r.json()).catch(() => null) : await post("state", { eyes: newsOfYou() }));
}
/** One of the hub's buttons. nothing: what to say when there is no session it could be meant for. */
async function press(what, body, nothing) {
  const r = await post(what, body);
  if (!r || r.error) { if (nothing) say(nothing); return false; }
  if ("on" in r) take(r);
  ask();                                              // its answer waits with the news
  return true;
}
const NONE = "No session is running, sir.";

const LEAST = 1, MOST = 240, USUAL = 30;              // minutes
const inRange = (minutes) => Math.min(MOST, Math.max(LEAST, minutes || USUAL));
/** The microphone listens during a session. -> what to add about that */
function openEar() {
  const d = desk();
  if (!d?.hearing || d.hearing()) return "";
  return !muted && d.hear?.(true) ? "I'm listening." : "I can't hear you, sir: tap the ear to answer.";
}
async function start({ minutes, task = "", ack = "" }) {
  if (session.on) return say("There is a session already, sir. End that one first.");
  openEar();
  const r = await post("start", { minutes: inRange(minutes), intent: task || null, ack: ack || null });
  if (!r || r.error) return say(r?.error === "already running" ? "There is a session already, sir." : "The timer doesn't answer, sir.");
  take(r);
  return ask();
}
/** With a task or without one: when it is not known yet, the first line asks for it, and the answer needs no name in front of it. */
function begin({ minutes, task, line }) {
  const time = `${oneOf(inRange(minutes), "minute")} on the clock`;
  if (task) return start({ minutes, task, ack: `${line} "${task}", noted. ${time}, sir.`.trim() });
  const here = watch.on && !document.hidden ? "Go to your work, and I'll take that as the page to stay on." : "";
  answerAfter = true;
  task_.ask();
  return start({ minutes, ack: [line, `${time}, sir.`, here, openEar(), "What are you working on?"].filter(Boolean).join(" ") });
}

/* ---------------------------------------------------------------- two questions, each open for a while */
class Question {
  constructor(ms) { this.ms = ms; this.until = 0; }
  ask() { this.until = now() + this.ms; }
  close() { this.until = 0; }
  get open() { return now() < this.until; }
}
const task_ = new Question(20000);                    // "What are you working on?" Any longer, and it would take ordinary sentences for the answer
const offer = new Question(45000);                    // "Shall I start a session?"
const OFFER_REST = 600000;                            // ms before it is offered again
let offered = -Infinity;
/** eyes.js has just been given the screen: is this going to be work? */
window.__focusOffer = () => {
  if (session.on || now() - offered < OFFER_REST) return false;
  offered = now(); offer.ask();
  say("Is this for work, sir? Say yes, and I'll set thirty minutes and keep an eye on it.");
  return true;
};

/** "Yeah, so I'm trying to build out the classroom section." -> "the classroom section" */
export function taskIn(sentence) {
  const lead = [/^(?:alright|no|ok|okay|right|so|uh|um|well|yeah|yep|yes)[,.]?\s+/i, /^(?:i(?:'m| am) (?:(?:going|planning|trying) to|(?:still )?working on)|i (?:will|wanna|want to)|let(?:'s| us)|we(?:'re| are) (?:going|trying) to)\s+/i, /^(?:build(?: out)?|do|focus on|work on)\s+/i];
  let task = String(sentence || "").replace(/[.!?\s]+$/, "").trim();
  for (let n = 0; n < 4; n++) task = task.replace(lead[0], "");
  return task.replace(lead[1], "").replace(lead[2], "").replace(/\s+/g, " ").slice(0, 80).trim();
}

/* ---------------------------------------------------------------- numbers in words */
const ONES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(" ");
const TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split(" ");
/** "25", "twenty five", "half an hour" (30), "an hour" (60) -> a number of minutes or seconds, or null */
export function amount(text) {
  const said = String(text || "").trim();
  if (/^\d+$/.test(said)) return Number(said) || null;
  if (said === "half an hour") return 30;
  if (/^(?:an|a|one) hour$/.test(said)) return 60;
  const [first, second, more] = said.split(" "), ten = 20 + 10 * TENS.indexOf(first), one = 1 + ONES.indexOf(second);
  if (more || !first) return null;
  if (ONES.includes(first)) return second ? null : 1 + ONES.indexOf(first);
  return ten < 20 || (second && !(one > 0 && one < 10)) ? null : ten + (second ? one : 0);
}

/* ---------------------------------------------------------------- what can be said */
const { only, starting } = phrases({
  timer: "clock|countdown|session|sprint|timer", the: "my|the|this", n: "/\\d{1,3}/|/[a-z]+/ /[a-z]+/?", minutes: "min|minute|minutes", some: "min|mins|minute~s|sec|secs|second~s",
  time: "{n: <n>} <minutes>|{hour: half an hour|an hour|one hour}", page: "app|one|page|site|tab|window", here: "that|this",
});
const LONG = [only("(begin|give me|start)? a? focus (session|sprint|timer)? (for|of)? <time> (on this)?"), only("<time> on this (app|one|task)?"), only("focus on this for <time>")];
const MORE = [only("{n: <n>} more <minutes>"), only("extend (it|the (session|timer))? by? {n: <n>} <minutes>"), only("add {n: <n>} <minutes>")];
const REMIND = only("(call me out|check in? on me|give me updates|nag me?|update me) every {n: <n>} {unit: <some>}");
const PEACE = only("(gimme|give me) like? {n: <n>} {unit: <some>} (of (peace|quiet))? and? (then (give me)? (check on me|update~s))?");
const END = only("(abort|cancel|end|finish|kill|stop) <the>? focus? <timer>");
// said without a word for the timer these are too common to take while none is running
const ENOUGH = only("(abort|cancel|end|exit|finish|kill|quit|stop) <the>? (focus|focusing) mode?", "focus (done|off|over)", "i'm done focusing", "that's enough focus");
const PAUSE = only("(hold|pause) <the>? focus? <timer>"), PAUSE_IT = only("pause (here|it)?");
const GO_ON = only("(continue|restart|resume|unpause) <the>? focus? <timer>"), GO_ON_IT = only("(back to work|resume|unpause) it?");
const HOW = only("how (am i|are we) doing", "how much (longer|time left|time's left|time is left)", "time left", "focus status", "what's left on the clock", "how (is|'s) (my|the) focus? session going?", "how's (my|the) focus? session going?");
const DRILL = only("(be a|go)? /drill ?sergeant/ mode? on?", "sergeant mode on"), NO_DRILL = only("/drill ?sergeant/ mode? off", "sergeant mode off", "ease up", "stand easy", "back to the? butler");
const YES = starting("absolutely|deep work|indeed|let's (do it|go)|start the clock|sure|we are|yeah|yep|yes"), NO = starting("later|negative|no|nope|not now");
// "No, it's fine, this is research": the page I am on is work as well
const FINE = starting("no? (it's|its) (all right|allright|alright|fine|ok|okay)", "no? i'm still? (researching|working)", "no? i'm? just? doing research", "no? this (counts as|is) (research|work)", "no? i need <here> (tab|window)", "no? (allow|excuse) <here>", "no? this is part of (it|the work)");
const WORKING = starting("i'm still? (researching|working) (at|on|with)");
const PROTEST = starting("no? this is (it|my|the|what|where)", "no? i'm (looking|trying|working)", "no? i'm on the right");
const PLEASE = "(i'm (going to|gonna) need you to|i need you to|please|so)?";
const STAY = only(`${PLEASE} lock (on|onto|on to)? <here> <page>`, `${PLEASE} lock on? here`, `${PLEASE} <here> is (the (correct|right)? (one|page|site|tab)|my (tab|work) tab?)`, `${PLEASE} focus on <here> (one|page|site|tab)`,
  `${PLEASE} (change|move|switch) the? (focus|lock|target) to? (here|this|this tab)`, `${PLEASE} keep me (in|on) <here> <page>`, `${PLEASE} keep me (here|on it)`, `${PLEASE} (stay|stick) (in|on|with) <here> (one|page|tab)`, `${PLEASE} hold me (in|on|to) <here> (one|page|tab)`);
const SHARE = only("lock (on|onto|on to)? <the> (screen|tab|window)", "watch this (screen|tab|window) and keep me (accountable|focused|honest)"), UNSHARE = only("unlock (my|the)? (screen|tab|window)", "release the (screen|tab|window)", "screen lock off", "stop the screen lock");
const ACCOUNTABLE = starting("keep me accountable"), NEVER_MIND = only("cancel|never mind|nevermind|no|nothing|skip");

// a number may be written close to its unit
const plain = (q) => nameless(q).replace(/(\d)(?=(?:min|sec))/gi, "$1 ").replace(/\bi am\b/gi, "I'm");
const firstOf = (list, q) => { for (const means of list) { const m = means(q); if (m) return m; } return null; };
const running = (means) => (q) => session.on && means(q);
const drifting = () => session.on && !session.on_target;
const seconds = ({ n, unit }) => { const count = amount(n); return count && count * (/min/.test(unit) ? 60 : 1); };

function howItGoes() {
  const time = clock(session.remain_ms);
  if (session.paused) return `It's paused, sir, with ${time} to go.`;
  return `${time} to go, sir, ${session.drifts ? `with ${oneOf(session.drifts, "detour")}` : "without a detour"}.${session.on_target ? "" : " This is one of them, by the way."}`;
}
async function excuse() { if (await press("excuse", {}, NONE)) watch.forget(); }
async function stayHere() {
  if (!watch.on) return say("I can't see your screen, sir. End this session on the Focus button, and start a new one there to share it.");
  if (await press("retarget", {}, NONE)) watch.forget();
  return undefined;
}

// name, what the sentence means just now (or nothing), what to do. The first that fits takes it; the last ones listen for an answer.
const ROUTES = [
  ["yes", (q) => offer.open && YES(q), async () => { offer.close(); const { line } = await watch.start(); return start({ minutes: USUAL, ack: line && `${line} ${USUAL} minutes on the clock.` }); }],
  ["no", (q) => offer.open && NO(q), () => { offer.close(); return say("As you like, sir. No timer."); }],
  ["start", (q) => firstOf(LONG, q), ({ n, hour }) => { const minutes = amount(hour || n); return minutes ? start({ minutes }) : say("How many minutes, sir?"); }],
  ["stop", (q) => END(q) || (session.on && ENOUGH(q)), () => press("stop", {}, "There is no session to end, sir.")],
  ["pause", (q) => PAUSE(q) || (session.on && PAUSE_IT(q)), () => press("pause", {}, "There is nothing to pause, sir.")],
  ["resume", (q) => GO_ON(q) || (session.on && GO_ON_IT(q)), () => press("resume", {}, "Nothing is paused, sir.")],
  ["status", running(HOW), () => say(howItGoes())],
  ["extend", running((q) => firstOf(MORE, q)), ({ n }) => { const minutes = amount(n); return minutes && press("extend", { minutes: inRange(minutes) }); }],
  ["remind", REMIND, async (m) => {
    const every = seconds(m);
    if (!every || !(await press("nag", { seconds: every }))) return say("How often, sir? I didn't get that.");
    return session.on || say(`Very well, sir. When you wander off, I'll say so every ${every < 60 ? oneOf(every, "second") : oneOf(Math.round(every / 60), "minute")}.`);
  }],
  ["snooze", running(PEACE), (m) => seconds(m) && press("snooze", { seconds: seconds(m) }, NONE)],
  ["excuse", (q) => session.on && FINE(q) && !(task_.open && !drifting() && WORKING(q)), excuse],      // "I'm working on the report" is an answer when it was asked for
  ["stay", running(STAY), stayHere],                  // before "share": during a session "lock this tab" is about where to stay
  ["share", SHARE, async () => {
    if (watch.on) return say("I'm watching it already, sir.");
    const { line } = await watch.start();
    if (!line) return say("The browser only lets me ask after a click, sir. Press the Focus button and choose your screen there.");
    if (session.on) return say(line);
    return start({ minutes: USUAL, ack: `${line} ${USUAL} minutes on the clock.` });
  }],
  ["unshare", (q) => watch.on && UNSHARE(q), () => { watch.stop(); return say("I've stopped watching the screen, sir."); }],
  ["accountable", ACCOUNTABLE, async (_, q) => {
    if (session.on) return say("There is a session already, sir.");
    const about = q.replace(/^.*?keep me accountable[,.:]?\s*/i, "").replace(/^(?:for|on|to)\s+/i, ""), task = /^(?:this|that)(?: (?:app|one|screen|tab|window))?[.!?]*$/i.test(about) ? "" : taskIn(about);
    const shared = window.__eyesG?.WATCH, { line } = shared?.on ? await watch.start() : { line: "" };        // only what is shared already: nothing here was clicked
    return begin({ task, line });
  }],
  ["drill", DRILL, () => drill(true)], ["ease", NO_DRILL, () => drill(false)],
  ["protest", (q) => drifting() && !task_.open && PROTEST(q), excuse],
  ["no-task", (q) => task_.open && NEVER_MIND(q), () => task_.close()],
  ["task", (q) => task_.open && q.trim().length > 2 && q.length <= 140 && {}, (_, q) => {
    task_.close();
    if (drifting() && PROTEST(q)) return excuse();
    const task = taskIn(q);
    return task && press("intent", { intent: task });
  }],
];
async function drill(on) {
  await post("sergeant", { on });
  return say(on ? "Yes, sir! From now on I shout, sir!" : "At ease, sir. I'll be polite again.");
}
(window.__jarvisRoutes ||= []).push(...ROUTES.map(([name, means, act]) => {
  const test = (q) => !!means(plain(q));
  return { name: `focus:${name}`, re: { test, exec: () => null, [Symbol.match]: (q) => (test(q) ? [q] : null) }, handler: async (q) => { const m = means(plain(q)); return m ? act(m, plain(q).trim()) : undefined; } };
}));

/* ---------------------------------------------------------------- the chip */
const style = document.createElement("style");
style.textContent = `
#focusChip { position: fixed; z-index: 60; right: 34px; top: calc(46% + 324px); box-sizing: border-box; width: 204px; display: flex; justify-content: space-between; align-items: center; padding: 9px 14px; border: 1px solid #40e0ff47; border-radius: 12px;
  background: #081014c7; backdrop-filter: blur(8px); color: #9adbe8; font: 11px ui-monospace, Menlo, monospace; letter-spacing: .14em; cursor: pointer; user-select: none; transition: color .25s, border-color .25s; }
#focusChip::after { content: attr(data-state); color: #5a7d8a; letter-spacing: .1em; font-variant-numeric: tabular-nums; }
#focusChip.on { border-color: #40e0ffcc; color: #40e0ff; } #focusChip.on::after { color: #7dffd9; }
#focusChip.drift, #focusChip.drift::after { border-color: #ffb740cc; color: #ffb740; }
`;
const chip = Object.assign(document.createElement("div"), {
  id: "focusChip", textContent: "FOCUS",
  title: "A timer that notices when you wander off. Click and share your entire screen (or press Cancel for the timer alone), then say what you are working on. You can also say “thirty minutes on this”, “keep me on this tab” or “end the session”. The picture of your screen stays in this page.",
});
const SURE = 5000;                                    // ms in which a second click ends the session
let sureUntil = 0;
chip.onclick = async () => {
  if (!session.on) { const { line } = await watch.start(); return begin({ line }); }
  if (now() < sureUntil) { sureUntil = 0; draw(); return press("stop", {}); }
  sureUntil = now() + SURE; draw(); setTimeout(draw, SURE + 50);
  return say(`${howItGoes()} Click again to end it.`);
};
function draw() {
  const { on, paused, on_target: working, remain_ms: left } = session;
  chip.textContent = on && now() < sureUntil ? "END?" : "FOCUS";
  chip.dataset.state = !on ? "off" : `${paused ? "❚❚ " : working ? "" : "⚠ "}${clock(left)}`;
  chip.classList.toggle("drift", on && !paused && !working); chip.classList.toggle("on", on && (paused || working));
}
document.head.append(style); document.body.append(chip); draw();

// eyes.js uses the same shared screen: when that ends, so does our look at it
window.__focusG = { get LOCK() { return { on: watch.on, own: watch.own }; }, lockOff: () => watch.stop(), take, session, watch };

setTimeout(ask, 1200);                                // the hub keeps the time, so a page that was loaded again finds its session running
