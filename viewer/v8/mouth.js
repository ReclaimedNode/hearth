// The voice. Written for this project.
//
// POST /tts gives a line as sound, in the voice this household chose; when it can't, the browser's own voice says it. A long text is said in portions, and the next one is
// made while the one before is heard, so there is no gap. Only one line is heard at a time. A line can be paused (somebody talks over it, or looks away) and goes on
// where it was; cut() ends it, and everything that was still to come.
//
// While a line is heard window.__voiceLevel (0..1) says how loud it is: the orb, the face and the ear go by it.
import { $, isForeign, letGo, now, own, set, status, translate } from "/v8/desk.js";
import { aloud, portions, shown, withoutLinks } from "/v8/wording.js";

const PORTION = 460;                                                      // letters: about half a minute. The Mac app, which speaks itself, asks for less in window.__ttsChunk: then the first sentence is heard at once
const STUCK = 6500;                                                       // ms without a sound: this portion is given up, the next one is said
const SILENT = new URLSearchParams(location.search).get("mute") === "1";  // the same rule as in guard.js
const NARRATOR = "\u2063";                                                // takeover.js puts this in front of its own lines: while it works, nothing else is said
const TOUCH_ME = "● click or press a key so I can speak, sir", TOUCHES = ["mousedown", "touchend", "keydown", "click"];

/** What was said last, for the ear: it must not take the loudspeaker for a person. ended: Infinity while it is still being said. */
export const said = { line: "", lately: "", ended: 0 };
export const onVoice = new Set();                                         // functions, called with true when a line begins and false when it is over
let line = null;                                                          // what is being said: { pause(), go(), end(), over (a promise), holds, waits }
let cuts = 0;                                                             // rises with every cut(): what was still to come sees that it is out of date

function heard(on, text = "") {
  if (on) {
    said.lately = (Date.now() - said.ended < 8000 ? `${said.lately.slice(-600)} ` : "") + text;
    said.line = text; said.ended = Infinity;
  } else { said.line = ""; said.ended = Date.now(); window.__voiceLevel = 0; }
  set({ speaking: on });
  const event = on ? "speak_start" : "speak_end";
  window.__fx?.audio?.(event);
  fetch("/room_lights", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ event }) }).catch(() => {});       // the lights of the room follow the voice
  for (const tell of onVoice) tell(on);
}

// ---------------------------------------------------------------- how loud
/** Fifty numbers a second, read from the recording itself. The sound goes straight to the loudspeaker: sent through an analyser, Safari and the Mac app lost its first syllable. */
async function loudness(blob) {
  const Offline = window.OfflineAudioContext || window.webkitOfflineAudioContext;
  if (!Offline) return null;
  const sound = await new Offline(1, 1, 22050).decodeAudioData(await blob.arrayBuffer()), wave = sound.getChannelData(0), step = Math.round(sound.sampleRate / 50);
  const steps = Float32Array.from({ length: Math.ceil(wave.length / step) }, (_, i) => {
    let sum = 0, n = 0;
    for (let at = i * step; at < Math.min(wave.length, (i + 1) * step); at += 2, n++) sum += wave[at] ** 2;          // every other one is plenty
    return Math.sqrt(sum / Math.max(1, n));
  });
  const loudest = steps.reduce((a, b) => Math.max(a, b), 0);
  return loudest > .0005 ? steps.map((v) => .85 * (v / loudest) ** .8) : steps;
}

// ---------------------------------------------------------------- two ways to say a line
/** From the server's recording. */
function recording(blob, text) {
  const url = URL.createObjectURL(blob), audio = new Audio(url), me = { text, holds: new Set(), waits: false };
  let steps = null, over, done = false;
  loudness(blob).then((s) => { steps = s; }, () => {});                   // can't be read: it is heard all the same
  me.over = new Promise((resolve) => { over = resolve; });
  me.end = () => {
    if (done) return;
    done = true;
    clearInterval(watch); forgetTouch();
    audio.pause(); URL.revokeObjectURL(url);
    over();
  };
  me.pause = () => audio.pause();
  // A page that nobody has touched yet is not allowed to make a sound. The line is kept, the page says so, and the first click or key lets it go.
  const refused = (e) => {
    if (e?.name !== "NotAllowedError" || done) return;
    if (!me.waits) { me.waits = true; heard(false); }
    status(TOUCH_ME);
    TOUCHES.forEach((t) => addEventListener(t, touched, true));
  };
  const forgetTouch = () => {
    TOUCHES.forEach((t) => removeEventListener(t, touched, true));
    if ($("j-status").textContent === own(TOUCH_ME)) status();
  };
  const touched = () => {
    forgetTouch();
    me.waits = false;
    heard(true, text);
    me.go();                                                              // some keys don't count for the browser (Escape): then it is refused once more
  };
  me.go = () => { audio.play().catch(refused); };
  audio.onended = audio.onerror = me.end;
  let at = -1, moved = Date.now();
  const watch = setInterval(() => {                                       // by the clock: a page in the background is called less often
    if (me.holds.size || me.waits || audio.currentTime !== at) { at = audio.currentTime; moved = Date.now(); } else if (Date.now() - moved > STUCK) me.end();
  }, 1000);
  const level = () => {
    if (done || line !== me) return;
    window.__voiceLevel = (!audio.paused && steps?.[Math.floor(audio.currentTime * 50)]) || 0;
    requestAnimationFrame(level);
  };
  me.begin = () => { me.go(); level(); };
  return me;
}

/** With the browser's own voice (guard.js leaves only those that work without the internet). */
function browserVoice(text) {
  const speech = window.speechSynthesis, me = { text, holds: new Set(), waits: false };
  if (!speech) return null;
  let over, done = false, beat = Date.now(), counts = false, timers = [];
  me.over = new Promise((resolve) => { over = resolve; });
  me.end = () => {
    if (done) return;
    done = true;
    timers.forEach(clearInterval);
    speech.cancel(); speech.resume();                                     // Chrome stays paused after cancel() and never says another word
    over();
  };
  me.pause = () => speech.pause();
  me.go = () => speech.resume();
  me.begin = () => {
    const words = new SpeechSynthesisUtterance(aloud(shown(text))), { voice, pitch } = pickVoice(), began = Date.now();
    if (voice) words.voice = voice;
    Object.assign(words, { rate: 1.02, pitch, onend: me.end, onerror: me.end, onboundary: () => { counts = true; beat = Date.now(); } });
    timers = [
      setInterval(() => { window.__voiceLevel = me.holds.size ? 0 : .26 + .46 * Math.abs(Math.sin((Date.now() - began) / 130)); }, 80),          // it doesn't tell how loud it is
      setInterval(() => {
        if (me.holds.size) { beat = Date.now(); return; }
        speech.pause(); speech.resume();                                  // Chrome falls silent after a quarter of a minute unless it is nudged
        if (counts ? Date.now() - beat > 20000 : Date.now() - began > Math.max(12000, 1800 + 110 * text.length)) me.end();
      }, 10000),
    ];
    speech.cancel(); speech.resume();
    speech.speak(words);
  };
  return me;
}
// The browser says only a voice's name, not whether it is a man's or a woman's: these are the usual ones on Macs, iPhones, Windows, Android and Chrome.
const MEN = /\b(?:daniel|arthur|george|oliver|ryan|thomas|jamie|malcolm|alex|aaron|fred|ralph|albert|david|mark|guy|james|gordon|lee|rishi|reed|rocko|eddy|grandpa|jorge|diego|juan|carlos|pablo|nicolas|paul|henri|claude|markus|martin|stefan|conrad|luca|cosimo|diego|xander|yuri|otoya|male)\b/i;
const WOMEN = /\b(?:kate|serena|martha|stephanie|fiona|moira|hazel|susan|sonia|libby|samantha|victoria|allison|ava|joelle|zoe|nicky|noelle|karen|catherine|tessa|veena|zira|aria|jenny|flo|sandy|shelley|grandma|m[oó]nica|paulina|marisol|helena|laura|sabina|am[eé]lie|audrey|aurelie|marie|julie|hortense|anna|petra|helena|katja|hedda|alice|federica|elsa|luciana|joana|milena|kyoko|haruka|female)\b/i;
function pickVoice() {
  const all = window.speechSynthesis.getVoices(), tongue = String(window.__jarvisLang || "").split("-")[0], woman = window.__faces?.current?.().voice === "woman";
  const fits = (v) => (woman ? WOMEN.test(v.name) && !/\bmale\b/i.test(v.name) : MEN.test(v.name) && !/female/i.test(v.name));
  for (const how of [...(tongue ? [new RegExp(`^${tongue}\\b`, "i")] : []), /en[-_]GB/i, /^en\b|^en_/i]) {
    const some = all.filter((v) => how.test(v.lang || "")), one = some.find(fits);
    if (one) return { voice: one, pitch: .95 };
    // the language counts for more than the kind of voice; British English gives way to any English with the right one
    if (some.length && tongue && how.test(tongue)) return { voice: some[0], pitch: woman ? 1.3 : .95 };
  }
  const any = all.find((v) => /en[-_]GB/i.test(v.lang || "")) || all.find((v) => /^en/i.test(v.lang || "")) || all[0];
  return { voice: any, pitch: woman ? 1.3 : .95 };                       // no name we know: at least a higher one
}

// ---------------------------------------------------------------- which voice it was: under the orb for a few seconds, when it has changed
window.__voiceNow = { eng: "", name: "" };
let telling = 0;
window.__renderVoiceLabel = () => {                                       // eyes.js, which makes the label, calls this once
  const label = $("voiceLabel"), { eng, name } = window.__voiceNow;
  if (!label) return;
  const b = document.createElement("b"), i = document.createElement("i");
  b.textContent = { local: "LOCAL VOICE", browser: "BROWSER VOICE" }[eng] || "VOICE"; i.textContent = name;
  label.replaceChildren(b, ...(name ? [i] : []));
  label.dataset.eng = eng;
};
function voiceWas(eng, name = "") {
  const before = window.__voiceNow;
  window.__voiceNow = { eng, name };
  window.__renderVoiceLabel();
  if (!before.eng || (before.eng === eng && before.name === name)) return;
  $("voiceLabel")?.classList.add("show");
  clearTimeout(telling);
  telling = setTimeout(() => $("voiceLabel")?.classList.remove("show"), 5000);
}
async function sound(text) {
  try {
    const r = await fetch("/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    if (!r.ok) { voiceWas("browser"); return null; }
    const [eng, ...name] = (r.headers.get("X-Jarvis-Voice") || "").split(":");
    if (eng) voiceWas(eng, name.join(":"));
    return await r.blob();
  } catch { return null; }
}

// ---------------------------------------------------------------- saying it
async function say(text, blob) {
  const mine = cuts;
  while (line && !line.waits) await line.over;                            // one at a time
  if (mine !== cuts) return;
  line?.end();                                                            // it was waiting for a click; this one is newer
  const me = (blob && recording(blob, text)) || browserVoice(text);
  if (!me) return;
  line = me;
  heard(true, text);
  me.begin();
  await me.over;
  if (line === me) line = null;
  if (!line && now.speaking) heard(false);
}
async function speakAll(text) {
  if (SILENT) return;
  const narrates = text.startsWith(NARRATOR);
  let words = own(narrates ? text.slice(1) : text);
  if (!narrates) {
    if (isForeign(words)) words = await translate(words);
    if (window.__handsActive) return;
  }
  const { links, text: plain } = withoutLinks(words);
  if (links.length) {
    now.links = links;
    words = `${plain} ${own(links.length > 1 ? "The links are on the screen, sir. Say “open it” for the first one, or “open link two”." : "The link is on the screen, sir. Say “open it” if you want to see it.")}`;
  }
  const parts = portions(words, window.__ttsChunk || PORTION), mine = cuts;
  let next = parts.length ? sound(parts[0]) : null;
  for (let i = 0; i < parts.length; i++) {
    const blob = await next;
    if (mine !== cuts) return;                                            // somebody talked over it
    next = i + 1 < parts.length ? sound(parts[i + 1]) : null;
    await say(parts[i], blob);
    if (mine !== cuts) return;
  }
}
/** Say it. Resolves when it has been said, or cut off; it never fails. */
export async function speak(text) {
  try { await speakAll(String(text ?? "")); } catch (e) { console.warn("voice:", e); }
  letGo();
}
/** Stop, now, with everything that was still to come. */
export function cut() { cuts++; line?.end(); if (now.speaking) heard(false); line = null; }
/** Pause for a reason ("ear": somebody is talking; "eyes": looking away). It goes on when the last reason is gone. -> whether there was anything to pause */
export function hold(why) {
  if (!line || !now.speaking || line.holds.has(why)) return false;
  if (!line.holds.size) line.pause();
  line.holds.add(why);
  return true;
}
export function release(why) {
  if (!line?.holds.delete(why)) return false;
  if (!line.holds.size) line.go();
  return true;
}
export const isHeld = (why) => !!line?.holds.has(why);

// ---------------------------------------------------------------- while something takes its time
const LINES = {
  think: ["One moment, sir.", "Let me think, sir.", "I'm on it, sir.", "Just a second, sir."],
  fetch: ["I'll get that for you, sir.", "Let me find that, sir.", "One moment, sir.", "Coming right up, sir."],
  look: ["Let me take a look, sir.", "Having a look, sir.", "One moment, sir, I'm reading it."],
  chore: ["On it, sir.", "I'll see to it, sir. It may take a moment.", "Leave it with me, sir."],
  web: ["I'll look that up, sir.", "Let me see what the web says, sir.", "Searching now, sir.", "Give me a moment to read around, sir."],
  still: ["Still working on it, sir.", "It's taking a little longer than I'd like, sir.", "Bear with me, sir.", "Not finished yet, sir, but getting there.", "I haven't forgotten you, sir.",
    "Still reading, sir.", "A little more patience, sir.", "It should not be long now, sir."],
};
let hushNow = null;                                                       // ends the reports of the job that is running
export const isReporting = () => !!hushNow;
export const hush = () => { hushNow?.(); hushNow = null; };
/** Say something if the job takes longer than ms; with on: keep saying something, five seconds after the last time.
 *  -> the job's own result, once nothing of ours is being said any more */
export async function meanwhile(job, kind, ms, { on = false } = {}) {
  let timer = 0, talk = null, over = false, i = Math.floor(LINES.still.length * Math.random());
  const stop = () => { over = true; clearTimeout(timer); };
  const next = (line, wait) => {
    timer = setTimeout(async () => {
      if (now.speaking) return on ? next(line, 1500) : undefined;         // not over another line
      talk = speak(line);
      await talk;
      if (on && !over) next(LINES.still[i++ % LINES.still.length], 5000);
    }, wait);
  };
  next(LINES[kind][Math.floor(LINES[kind].length * Math.random())], ms);
  if (on) hushNow = stop;
  try { return await job; } finally {
    stop();
    if (hushNow === stop) hushNow = null;
    await talk;
  }
}

// ---------------------------------------------------------------- ready for the first line
window.speechSynthesis?.getVoices();                                      // some browsers only start looking for them when they are asked
const warm = () => { if (window.__jarvisLang) for (const text of [...Object.values(LINES).flat(), "Very well, sir."]) translate(own(text)); };
addEventListener("jarvis-lang", warm);
setTimeout(warm, 5000);
