// The way of a sentence, typed or heard: orders.js says what it asks for, doings.js does it, and afterwards the ear goes on listening. One at a time: what is asked in the
// meantime waits its turn. Written for this project.
//
// The other parts of the page (missions, faces, the stage ...) put { re, handler } into window.__jarvisRoutes to take a sentence themselves, and use window.__jarvis.
import { $, get, now, post, set, show, status } from "/v8/desk.js";
import { hold, isReporting, release, speak } from "/v8/mouth.js";
import { connect as connectEar, goOn, noLonger, openEar } from "/v8/ear.js";
import { givesUp, order } from "/v8/orders.js";
import { converse, doings, session } from "/v8/doings.js";
import * as cards from "/v8/cards.js";
import * as brains from "/v8/brains.js";

const QUEUE = 3;
const waiting = [];
let lists = false;                                                        // the to-do list lives in Home Assistant or Google: the brain has the tools for it
get("/api/todo").then((d) => { lists = !!d?.ready; });

const fits = (route, q) => { try { return route.re.test(q); } catch { return false; } };
const route = (q) => (window.__jarvisRoutes || []).find((r) => fits(r, q));

/** Whatever kept the floor is over. The next one, if there is one. */
function done(wait = 400) {
  set({ busy: false, thinking: false });
  const next = waiting.shift();
  if (next) setTimeout(() => ask(next), wait);
  return !!next;
}
function later(q) {
  if (isReporting() && order(q, { reporting: true }).does === "hush") return doings.hush();          // "let me know when it's done"
  if (givesUp(q)) { waiting.length = 0; return status("● nothing else is waiting now, sir; I'm finishing this one"); }          // what is being done is done to the end
  if (waiting.at(-1) === q || waiting.length >= QUEUE) return undefined;
  waiting.push(q);
  return status(`● after this one, sir (${waiting.length} waiting)`);
}
export async function ask(sentence) {
  const q = String(sentence || "").trim();
  if (!q) return;
  window.__reflexAsk?.(q);                                                // reflex.js shows what the small model makes of it
  if (now.busy) { later(q); return; }
  set({ busy: true, thinking: true });
  window.__fx?.think?.(true);
  let over = false;                                                       // the conversation is
  try {
    const ours = await window.__kgRoute?.(q);                             // bridge.js: the microphone, the person, Google
    if (ours) {
      over = !!ours.endConvo;
      if (ours.answer) { show(ours.answer); await speak(ours.answer); }
    } else {
      const what = order(q, { handsFree: now.handsFree, reporting: isReporting(), pending: !!now.waiting, links: now.links.length > 0, sharing: now.sharing(), lists }, route);
      over = what.does === "goodbye";
      await doings[what.does](what, q);
    }
  } catch (e) { status(`error: ${e.message}`); }
  window.__fx?.think?.(false);
  if (done(700)) status("● and now your next question, sir");
  if (over) noLonger(); else goOn();
}

// ---------------------------------------------------------------- for the other scripts
window.__jarvisAsk = ask;
window.__kgStopLive = (quietly) => converse(false, quietly);
window.__jarvis = {
  ask, post, session, status, showLine: show, voice: speak,
  say: (line) => { show(line); return speak(line); },
  listen: goOn,                                                           // it has asked something: in the relaxed mode the answer needs no name
  hearing: () => now.handsFree, hear: openEar,
  setLastNote: (text) => { now.answer = String(text || ""); },            // what "read it out loud" reads
  attnHold: (on) => (on ? !window.__handsActive && hold("eyes") : release("eyes")),          // eyes.js: nobody is looking
  attnLook: cards.whatIsDue,                                              // eyes.js: somebody is looking again; a briefing may have waited for that
  confirmPending: () => !!now.waiting,                                    // eyes.js: a nod is only a yes when something was asked
};

$("j-input").addEventListener("keydown", (e) => { if (e.key === "Enter") { ask(e.target.value); e.target.value = ""; } });
connectEar(ask);
cards.connect({ done: () => done(), brief: () => doings.briefing() });

// ---------------------------------------------------------------- the beginning
get("/api/brand").then((there) => {
  if (!there) { for (const id of ["jarvis", "j-tasks", "j-orb"]) $(id).style.display = "none"; return; }          // no assistant behind this page: only the notes
  $("j-orb").style.display = "block";
  set({});
  setTimeout(() => speak("Hello, sir."), 700);
  cards.start();
  brains.start();
});
