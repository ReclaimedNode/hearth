// The microphone: a button for one question, and hands-free, where the name (or an answer) is enough. Written for this project.
//
// guard.js puts this household's own recogniser in the place of the browser's: it records a sentence, sends it to POST /hear on this server and gives the finished words.
// What to do with them is decided here: is it the assistant's own voice coming back, somebody talking over it, a call by name, an answer, or nothing to do with it?
import { $, now, set, status } from "/v8/desk.js";
import { cut, isHeld, onVoice, said, speak } from "/v8/mouth.js";
import { audio, interrupt } from "/v8/interrupt.js";
import { isShort } from "/v8/orders.js";

const WAITS = 14000, CALLED = 10000;                                      // ms in which the next sentence needs no name: after an answer, after the name alone
const OPENING = 2500, SETTLED = 250;                                      // ms: the longest wait for the microphone, and a little time for the sound after it
const IDLE = "● say \"Jarvis…\"", LISTENING = "● listening, sir…", CUT_IN = "● yes, sir?";
const BLOCKED = "the microphone is blocked, sir. Click here to test it", CLICK_HERE = /microphone|silen|blocked/i;

// ---------------------------------------------------------------- the name
// Jarvis means nobody else, so it counts anywhere in a sentence. A household's own name can be an everyday word (Friday, Hope, Rose): that one only counts where somebody
// is spoken to, at the start, after a full stop or a comma, after "hey" or "thanks", and not in "Friday's" or "Friday night". name_link.py puts the name in when the page
// is served, and the words that recognisers write instead of it for heardwrong. Group 1 is what comes after the name.
const WAKE = "Jarvis" === "J" + "arvis" ? /\b(?:(?:hey|okay|ok) )?(?:jarvis|jervis|javis|jivis)(?:\s+a\.?\s?i\.?)?\b[\s,.]*(.*)$/i
  : /(?:^\W*|[.!?,]\s+|\b(?:hey|okay|ok|hi|hello|good (?:morning|afternoon|evening|night)|thanks|thank you|yes|no|please|so)[\s,]+)(?:jarvis|jervis|javis|jivis|heardwrong)(?:\s+a\.?\s?i\.?)?(?![\w'’])(?!\s+(?:nights?|mornings?|afternoons?|evenings?|is|was|the|and|or|at|to|through|until|by)\b)[\s,.]*(.*)$/i;
// Strict (that is how it starts): the name counts only where somebody is spoken to, whatever the name is: first in a sentence, with a "hey" or "please" before it, or last
// after a comma. What is only written like the name ("heart") needs a comma or an order behind it: "heart rate" is none. "I told Jarvis about it", "me and Jarvis" and "Jarvis is slow today" are talk about it, "Jarvis is it raining" and "Jarvis is the door shut?" are questions to it.
const SPOKEN_TO = /(?:\b(?:hey|okay|ok)[\s,]+(?:jarvis|jervis|javis|jivis|(?:heardwrong)(?=[,.!?]|\s*$|\s+(?:what|who|when|where|which|why|how|is|are|can|could|would|will|do|does|did|please|tell|turn|switch|set|remind|play|stop|show|open|close|start|call|send|find|look|search|give|read|make|add|put)\b))(?:\s+a\.?\s?i\.?)?(?![\w'’])|(?:^\W*|[.!?…]\s+)(?:(?:hi|hello|good (?:morning|afternoon|evening|night)|thanks|thank you|yes|no|please|so|and|now|well|oh|um|uh|right|alright)[\s,]+){0,2}(?:jarvis|jervis|javis|jivis|(?:heardwrong)(?=[,.!?]|\s*$|\s+(?:what|who|when|where|which|why|how|is|are|can|could|would|will|do|does|did|please|tell|turn|switch|set|remind|play|stop|show|open|close|start|call|send|find|look|search|give|read|make|add|put)\b))(?:\s+a\.?\s?i\.?)?(?![\w'’])(?!\s+(?:nights?|mornings?|afternoons?|evenings?|and|or|at|to|through|until|by|said|says)\b)(?!\s+(?:is|was|has|had|does|did)\b(?!.*\?|\s+(?:it|there|that|this|my|our|your|he|she|they|we|you|i|any\w*|some\w*)\b)))[\s,.]*(.*)$/i;
const AT_THE_END = /^\s*(\S.*?),\s*(?:jarvis|jervis|javis|jivis)[\s.!?]*$/i;               // "What time is it, Jarvis?"
/** Is it called? [1] is what it is asked, "" for the name alone. */
function calls(text) {
  if (!now.strict) return text.match(WAKE);
  const by = text.match(SPOKEN_TO);
  if (/[\p{L}\p{N}]/u.test(by?.[1] || "")) return by;
  if (by) by[1] = "";                                                      // "Hi, Jarvis!": a mark is no question either
  const last = text.match(AT_THE_END), before = last?.[1].replace(/[\s,.!]+$/, "");
  // "Hey, Jarvis." with a comma is the name alone: "hey" is no question, and the question comes after a breath. An "okay" may be the answer it is waiting for.
  if (last && (/^(?:hey|hi|hello)$/i.test(before) || (!now.waiting && /^(?:okay|ok)$/i.test(before)))) return Object.assign([text, ""], { index: 0 });
  return last || by;
}
const IN_FRONT = /^\s*(?:(?:hey|okay|ok) )?(?:jarvis|jervis|javis|jivis)(?:\s+a\.?\s?i\.?)?[\s,.]*/i;
const CALLS_OUT = /(?:^|\s)(?:hey )?jarvis\b|^\s*(?:stop|wait|hold on|hang on|cancel|actually|pause|one sec(?:ond)?)\b/i;
const HOLD_ON = /^\s*(?:stop|wait|hold on|hang on|cancel|actually|pause|one sec(?:ond)?)[\s,.!]*/i;
const JUST_STOP = /^(?:please )?(?:stop(?:ping| it| talking)?|wait|quiet|be quiet|enough|that'?s enough|cancel|pause|hold on|hang on|shush)(?: please| now)?[\s.,!]*$/i;
const unnamed = (text) => text.replace(IN_FRONT, "").trim();

// ---------------------------------------------------------------- the own voice, heard by the microphone
const small = (text) => text.toLowerCase().replace(/[^a-z' ]/g, " ").split(/\s+/).filter(Boolean), long = (text) => small(text).filter((w) => w.length > 2);
const share = (words, isIn) => words.filter(isIn).length / words.length;
/** While something is being said: more than half of the words are its own. */
function isEcho(text) {
  const words = long(text), line = said.line.toLowerCase();
  return !!line && (!words.length || share(words, (w) => line.includes(w)) > .5);
}
/** Just after: the recogniser is a moment behind. Without this the assistant answers itself. */
function isLateEcho(text) {
  if (now.speaking || Date.now() - said.ended > 8000) return false;
  const words = long(text), line = new Set(long(said.lately));
  return words.length > 2 && share(words, (w) => line.has(w)) > .7;
}
/** The end of its own line, caught by the microphone just before somebody spoke: "Activated, sir. Tell me a story" is only "Tell me a story". */
function withoutTail(text) {
  if (now.speaking || Date.now() - said.ended > 8000) return text;
  const words = text.trim().split(/\s+/), line = ` ${small(said.lately).join(" ")}`;
  for (let n = Math.min(8, words.length - 1); n > 1; n--) { const mine = small(words.slice(0, n).join(" ")); if (mine.length > 1 && line.endsWith(` ${mine.join(" ")}`)) return words.slice(n).join(" "); }
  return text;
}
/** Somebody talked over it: their words without its own in front. "" when there were none. */
function theirs(text) {
  const spaced = (t) => ` ${small(t).join(" ")} `, line = spaced(said.line || said.lately), called = (calls(text)?.[1] || "").trim();
  if (called && !line.includes(spaced(called))) return `Jarvis, ${called}`;                // the line itself may have the name in it
  const words = text.trim().split(/\s+/);
  let own = 0;
  for (let n = 2; n <= words.length; n++) if (line.includes(spaced(words.slice(0, n).join(" ")))) own = n;
  const rest = words.slice(own).join(" ");
  return own && words.length - own < 3 && !isShort(rest) ? "stop" : rest;                  // a scrap behind its own words is a "stop" that came out garbled
}

/** Is this a "stop", and nothing but that? Said twice, with a "please" or a "can you" around it, or with some of the assistant's own words before or after it, because the
 *  microphone heard both. paused: a voice has just made it pause, so a word that is written like "stop" is one. A "stop" that is in the line itself doesn't count. */
const STOPS = /^(?:stop(?:s|ped|ping)?|wait)$/, LIKE_STOP = /^(?:stop(?:s|ped|ping)?|wait|top|step|stock|stub|stuff|shop|sto|stup|stap)$/;
const AROUND = new Set("ok okay hey no please just now can could would you will it that talking speaking there right i said the a to and".split(" "));
function onlyStop(text, paused) {
  const words = small(text.replace(IN_FRONT, "")), line = new Set(small(said.line || said.lately));
  if (!words.length) return false;
  if (words.length < 4 && words.every((w) => STOPS.test(w))) return true;   // by itself it is somebody's: its own voice would bring the rest of the line with it
  const is = (w) => (paused ? LIKE_STOP : STOPS).test(w) && !line.has(w);
  return is(words[0]) || is(words[words.length - 1]) ? words.every((w) => is(w) || AROUND.has(w) || line.has(w))
    : words.length < 7 && words.some((w) => STOPS.test(w)) && words.every((w) => STOPS.test(w) || AROUND.has(w));
}

/** The same for one moment out of the middle of its line (interrupt.onBurst), where its own words are cut off and garbled: "stop" has to be the last thing in it, or all of it. */
function stopIn(text) {
  const words = small(text.replace(IN_FRONT, "")), line = small(said.line || said.lately);
  if (line.some((w) => STOPS.test(w))) return onlyStop(text, false);        // it says the word itself: only when nothing else was heard
  return onlyStop(text, false) || (/^(?:stop|wait)$/.test(words.at(-1)) && !/^(?:don't|not|never|to|bus|the|a)$/.test(words.at(-2) || ""));
}

// ---------------------------------------------------------------- hands-free
let ears = null, window_ = 0, ask = () => {}, quietly = false, held = false;                // ears: the recogniser. ask: talk.js
export const connect = (how) => { ask = how; };
const lamp = (button, on) => { button.dataset.on = on ? "1" : ""; };
const tongue = () => window.__jarvisEar || "en-US";
function recogniser(more) {
  const Recogniser = window.SpeechRecognition || window.webkitSpeechRecognition;
  return Recogniser ? Object.assign(new Recogniser(), { lang: tongue(), maxAlternatives: 1, ...more }) : null;
}
/** The next sentence needs no name in front of it, for ms (0: until something else is said). */
function expect(ms, words) {
  clearTimeout(window_);
  set({ expecting: true });
  status(words);
  if (ms) window_ = setTimeout(noLonger, ms);
}
export function noLonger() {
  clearTimeout(window_);
  set({ expecting: false });
  if (now.handsFree) status(IDLE);
}
/** After an answer: in strict mode it waits for its name again. Otherwise it goes on listening; in a conversation, with the screen shared or while the eyes or a focus
 *  session are on, there is no end to it. */
export function goOn() {
  if (!now.handsFree) return;
  if (now.strict) noLonger(); else expect(now.converse || now.sharing() || window.__focusHot || window.__eyesHot ? 0 : WAITS, LISTENING);
}
/** The screen is no longer shared: the open end gets its limit back. */
export const closeSoon = () => { if (now.handsFree && now.expecting) { clearTimeout(window_); window_ = setTimeout(noLonger, WAITS); } };

function listen() { if (ears && now.handsFree && !held && !now.talking) { ears.lang = tongue(); try { ears.start(); } catch { /* it is listening already */ } } }
function rest(on) { held = on; if (!on) listen(); else try { ears?.stop(); } catch { /* it wasn't */ } }
onVoice.add((speaking) => { if (!now.handsFree) rest(speaking); });        // push-to-talk: nobody has to hear it talk

// Somebody who stops to think in the middle of a sentence: "Tell me about… my note". What sounds unfinished waits for the rest, and both are taken as one.
const HALF = /(?:\.{3}|…|,|\b(?:the|an?|my|your|our|his|her|their|and|or|but|because|than|about the|of|with|from))[\s.]*$/i, THINKS = 2200;
let half = "", halfTimer = 0;
function whole(said_) {
  const text = withoutTail(said_);
  clearTimeout(halfTimer);
  if (now.speaking || isHeld("ear") || now.busy) { half = ""; return heard(text); }
  if (half && onlyStop(text, false)) { half = ""; return status(now.expecting ? LISTENING : IDLE); }
  const all = half ? `${half} ${text}` : text;
  half = "";
  if (!HALF.test(text) || !(now.expecting || calls(all)) || isLateEcho(all) || all.length > 400) return heard(all);
  half = all.replace(/[\s.,…]+$/, "");
  clearTimeout(window_);                                                  // nobody is told in the middle of a sentence that their time is up
  note(`● “${half}…” go on, sir`);
  const enough = () => { if (now.hearing) { halfTimer = setTimeout(enough, THINKS); return; } const t = half; half = ""; if (t) heard(t); };
  halfTimer = setTimeout(enough, THINKS);
  return undefined;
}
function heard(text) {
  if (Date.now() - stoppedAt < 2500 && onlyStop(text, true)) return;      // the end of the "stop" that has been done already
  const called = calls(text);
  if (isLateEcho(text)) return;
  if (isHeld("ear")) {                                                    // somebody made it pause (interrupt.js): with these words?
    const words = onlyStop(text, true) ? "stop" : theirs(text);
    if (!words) return;                                                   // only its own voice
    const known = now.strict ? words === "stop" || JUST_STOP.test(words) || !!calls(words) : isShort(words) || WAKE.test(words);
    if (!known && (now.strict || words.split(/\s+/).filter((w) => w.length > 1).length < 2)) interrupt.falseAlarm(); else takeOver(words);
    return;
  }
  if (now.speaking) {                                                     // it didn't pause (that is switched off, or it was too quiet): only the name or "stop" will do
    if (onlyStop(text, false)) { cut(); goOn(); status(CUT_IN); return; }
    if (isEcho(text) || !(now.strict ? called || JUST_STOP.test(text) : CALLS_OUT.test(text))) return;
    cut();
    status(CUT_IN);
    const order = now.strict ? called?.[1].trim() || "" : unnamed(text.replace(HOLD_ON, ""));
    if (order.length > 1) ask(order); else goOn();
    return;
  }
  if (window.__reflexHear?.(text, true, { awaitingCmd: now.expecting, strict: now.strict, wake: !!called })) return;         // the reflex has asked it already
  if (now.busy) return called || now.expecting ? note(`I heard ${quoted(text)}, but I'm still busy with the last thing. Say "stop" first`) : undefined;
  const order = now.expecting ? unnamed(text) : called?.[1].trim();
  if (now.expecting || order) {
    clearTimeout(window_);
    set({ expecting: false });
    if (order) { window.__fx?.wake?.(); now.heard = quoted(order); now.heardIn = order; note(`● ${now.heard}`); ask(order); } else status(IDLE);
  } else if (called) {                                                    // just the name
    window.__fx?.wake?.();
    expect(CALLED, "● yes? Go ahead, sir");
    speak("Yes, sir?");
  } else if (window.__reflexIsFilming?.()) window.__reflexFilming(text);         // filming: the reflex decides whether it was meant
  else note(`I heard ${quoted(text)}. If that was for me, say "Jarvis" first`, IDLE);
}
function takeOver(words) {
  interrupt.meant();
  cut();
  clearTimeout(window_);
  set({ expecting: false });
  status(CUT_IN);
  const order = now.strict ? calls(words)?.[1].trim() || "" : unnamed(words.replace(HOLD_ON, ""));
  if (order.length > 1 && !JUST_STOP.test(unnamed(words))) ask(order); else goOn();        // "stop" has been done by stopping
}
let stoppedAt = 0;
interrupt.onBurst = () => ears?.scrap?.(1500, (text) => {
  if (!now.speaking || isHeld("ear") || !stopIn(text)) return;
  stoppedAt = Date.now();
  ears?.drop?.();
  cut(); goOn(); status(CUT_IN);
});
interrupt.onPause = () => { ears?.fresh?.(450); status(CUT_IN); };        // what was recorded before that is its own voice
interrupt.onResume = () => status(now.handsFree && !now.speaking ? IDLE : "");

function open() {
  set({ handsFree: true, expecting: false, talking: false });
  lamp($("j-wake"), true);
  status(IDLE);
  held = false;
  ears = shows(recogniser({ continuous: true, interimResults: true }));
  ears.onresult = (e) => { const last = e.results[e.results.length - 1], text = (last[0].transcript || "").trim(); if (last.isFinal && text) whole(text); };
  ears.onerror = (e) => { if (refusedBy(e)) { close(); status(BLOCKED); $("j-status").style.cursor = "pointer"; } };
  ears.onend = () => { set({ hearing: false }); listen(); };
  const mine = ears, opened = Promise.all([new Promise((ok) => { mine.onaudiostart = ok; }), interrupt.start()]);
  listen();
  if (!quietly) {                                                         // the button only opens the ear: in strict mode the first sentence needs the name like any other
    if (!now.strict) expect(WAITS, LISTENING);
    greet(mine, opened);
  }
  quietly = false;
}
/** Opening a microphone with echo cancelling makes the computer set up its sound anew, and a line that is playing just then stutters. So: the microphone first, then the voice. */
async function greet(mine, opened) {
  await Promise.race([opened, new Promise((ok) => setTimeout(ok, OPENING))]);
  await new Promise((ok) => setTimeout(ok, SETTLED));
  if (ears !== mine || now.hearing || now.busy || now.speaking || half) return;       // switched off again, or somebody is talking already
  interrupt.learn(4000);
  await speak("Listening mode activated, sir.");
  interrupt.learn(0);
  if (ears === mine && now.expecting && !now.busy) goOn();
}
function close() {
  clearTimeout(halfTimer); half = "";
  clearTimeout(window_);
  const was = ears;
  ears = null;
  set({ handsFree: false, expecting: false, hearing: false });
  lamp($("j-wake"), false);
  status();
  try { was?.stop(); } catch { /* it wasn't listening */ }
  interrupt.stop();
}
/** It shows that somebody is being heard, from the first sound to the end of the sentence. Not while it is talking itself: that would be its own voice. */
function shows(mic) {
  mic.onspeechstart = () => { if (!now.speaking) set({ hearing: true }); };
  mic.onspeechend = () => set({ hearing: false });
  return mic;
}
/** What was heard, and what became of it: without this one doesn't know whether it was too quiet, misheard, or only not taken for an order. */
let noted = 0;
const quoted = (text) => `“${text.length > 60 ? `${text.slice(0, 57).trim()}…` : text.replace(/[.\s]+$/, "")}”`;
function note(words, then = "") {
  clearTimeout(noted);
  status(words);
  const shown = $("j-status").textContent;
  if (then) noted = setTimeout(() => { if (now.handsFree && $("j-status").textContent === shown) status(then); }, 6000);
}
/** Open the ear, unless it is open. quiet: whoever asks says something about it. */
export function openEar(quiet) {
  if (!now.handsFree) { quietly = !!quiet; $("j-wake").click(); }         // by its button: bridge.js stands in front of it and says no while the microphone is off
  return now.handsFree;
}

// ---------------------------------------------------------------- one question at the push of a button
function talk() {
  const mic = shows(recogniser({ interimResults: false })), over = () => { lamp($("j-mic"), false); set({ talking: false, hearing: false }); rest(false); };
  mic.onstart = () => { lamp($("j-mic"), true); status("● listening…"); };
  mic.onresult = (e) => ask(e.results[0][0].transcript);
  mic.onerror = (e) => { status(whatWentWrong(e?.error)); if (refusedBy(e)) $("j-status").style.cursor = "pointer"; };
  mic.onend = () => { if ($("j-status").textContent === "● listening…") status(); over(); };
  try { mic.start(); } catch { over(); status("the microphone is busy, tap again"); }
}
const refusedBy = (e) => { const no = e?.error === "not-allowed" || e?.error === "service-not-allowed"; blocked ||= no; return no; };
const whatWentWrong = (code) => ({ "not-allowed": BLOCKED, "service-not-allowed": BLOCKED, "no-speech": "I didn't hear anything, sir. Tap 🎙 and speak", "audio-capture": "I can't find a microphone, sir",
  network: "I couldn't write that down, sir: the server's ears aren't answering" })[code] || `microphone: ${code || "error"}`;

// ---------------------------------------------------------------- when the microphone doesn't work: a click on the line below the orb tests it and says where the trouble is
let blocked = false, testing = false;
async function loudest(ms) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true }).catch(() => null);
  if (!stream) return -1;
  const ctx = new (window.AudioContext || window.webkitAudioContext)(), meter = ctx.createAnalyser(), wave = new Uint8Array(meter.fftSize = 512);
  ctx.createMediaStreamSource(stream).connect(meter);
  let most = 0;
  for (const until = Date.now() + ms; Date.now() < until;) {
    await new Promise((r) => setTimeout(r, 50));
    meter.getByteTimeDomainData(wave);
    for (const v of wave) most = Math.max(most, Math.abs(v - 128) / 128);
  }
  stream.getTracks().forEach((t) => t.stop());
  ctx.close();
  return most;
}
async function test() {
  if (testing) return;
  testing = true;
  status("● testing the microphone. Say something, sir…");
  const level = await loudest(3500);
  testing = false;
  if (level < .02) {
    status(level < 0 ? "the browser blocks the microphone: click the sign beside the address and allow it. I'll notice"
      : "the microphone is allowed, but there is only silence. The system may be muting the browser, or another microphone is chosen: look in the system's privacy settings, and in the browser's settings for the microphone");
    $("j-status").style.cursor = "pointer";
    return;
  }
  blocked = false;
  status("● the microphone works, sir");
  if (now.handsFree) { listen(); setTimeout(() => { if (now.handsFree) status(IDLE); }, 1200); } else $("j-wake").click();
}

if (window.SpeechRecognition || window.webkitSpeechRecognition) {
  $("j-wake").addEventListener("click", () => (now.handsFree ? close() : open()));
  $("j-mic").addEventListener("click", () => {
    audio();
    cut();
    if (now.talking) return;
    if (now.busy) status("● still working; I'll take your next question after this, sir");
    const gap = ears ? 230 : 0;                                           // the other recogniser needs a moment to let go
    set({ talking: true });
    rest(true);
    setTimeout(talk, gap);
  });
  $("j-status").addEventListener("click", () => { if (CLICK_HERE.test($("j-status").textContent)) test(); });
  navigator.permissions?.query({ name: "microphone" }).then((p) => { p.onchange = () => { if (p.state === "granted" && blocked) test(); }; }).catch(() => {});
} else {
  $("j-mic").dataset.tip = "This browser can't record";
  $("j-mic").style.opacity = .4;
  $("j-wake").style.display = "none";
}
