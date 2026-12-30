// What is done for each kind of order (orders.js says which kind a sentence is). Written for this project.
// Most of them are: say what is going on, ask the server, show the answer and say it.
import { $, answered, get, hide, kept, letGo, now, post, set, show, status } from "/v8/desk.js";
import { hush, meanwhile, speak } from "/v8/mouth.js";
import { shown } from "/v8/wording.js";
import { noLonger, openEar } from "/v8/ear.js";
import { audio, interrupt } from "/v8/interrupt.js";
import { picture } from "/v8/sharing.js";
import { when } from "/v8/when.js";
import { isWork } from "/v8/orders.js";
import * as cards from "/v8/cards.js";
import * as brains from "/v8/brains.js";

export const session = `s${Math.random().toString(36).slice(2)}`;         // the server remembers a conversation by this
const LONG = 240000, READABLE = 240;                                      // ms for a job with tools; letters up to which an answer is read out in full
const tell = (line) => { show(line); return speak(line); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const galaxy = () => window.__os;                                         // galaxy.js; not there without the 3D libraries

/** Ask the server and pass on what it says. kind: how to fill the time; from: ms until the first word; on: go on filling it; keep: "read it out loud" repeats it. -> the answer, or null */
async function job(path, body, { doing = "", ms = 35000, kind = "think", from = 1200, on = false, keep = false, sorry = "", then } = {}) {
  status(doing);
  const d = await meanwhile(post(path, body, ms), kind, from, { on }).finally(() => status());
  if (d.error) { show(d.error); await speak(sorry || d.error); return null; }
  if (then) return then(d);
  const line = d.answer || "Done, sir.";
  if (keep) now.answer = line;
  await tell(line);
  return d;
}

// ---------------------------------------------------------------- the galaxy
function flyTo(ids = []) {
  const notes = galaxy()?.data.nodes || [], there = ids.map((id) => notes[id]).filter(Boolean);
  if (ids.length > 6) galaxy()?.lightNodes(ids); else if (there.length) galaxy().onNodeClick(there[0]);
}
const FILLING = new Set("everything about my the all on stuff note notes node".split(" "));
/** The note whose title has most of these words in it. */
function noteFor(topic = "") {
  const words = topic.toLowerCase().split(/\s+/).filter((w) => w && !FILLING.has(w)), title = words.join(" ");
  let best = null, most = 0;
  for (const n of galaxy()?.data.nodes || []) {
    const label = String(n.label || "").toLowerCase(), points = words.filter((w) => w.length > 1 && label.includes(w)).length * 2 + (title && label === title ? 6 : 0);
    if (points > most) { best = n; most = points; }
  }
  return best;
}
/** Kept as a note on the server, and born as a star. -> its title, or null when it couldn't be written */
async function keepNote(text, beside) {
  status("● writing it down…");
  const d = await post("/remember", { text, ...(beside === undefined ? {} : { related: beside?.label || "" }) }).catch(() => ({})).finally(() => status());
  if (d.error) { await tell("I couldn't write that down, sir."); return null; }
  const title = d.label || text.split(/\s+/).slice(0, 7).join(" ");
  galaxy()?.addNote(title, text, beside?.id);
  return title;
}

// ---------------------------------------------------------------- questions
const sources = (list = []) => (list.length ? `\n\nSources: ${list.map((s) => s.title || s.url).join("  ·  ")}` : "");
/** For the brain. Everything that no other part of the page took ends here. */
async function question(q) {
  status(now.heard && now.heardIn === q ? `● ${now.heard} thinking…` : "● thinking…");          // not what was heard before, when something else took that
  now.heard = "";
  hide();
  const image = now.sharing() ? await picture() : null;                   // while the screen is shared, every question comes with it: "what do you think of this?"
  const asked = post("/chat", { question: q, session, keep: true, ...(image && { image }) }, 160000);           // keep: it goes into the history
  const d = await (isWork(q) ? meanwhile(asked, "think", 2200) : asked);
  status(d.error || "");
  if (d.error) { show(d.error); letGo(); if (now.handsFree) await speak("That didn't work, sir. The reason is on the screen."); return; }                        // the line under the orb is short, and other things may cover it
  if (d.reflex) window.__reflexResult?.(d.reflex, d.answer);
  if (d.model) brains.brainIs(d.model, d.default);
  const aloud = kept.get("kg.screenOnly") !== "1";
  now.answer = d.nodes?.length || d.sources?.length || !aloud ? d.answer + sources(d.nodes?.length ? [] : d.sources) : "";
  show(now.answer || d.answer);
  if (d.nodes?.length) {                                                  // it is in the notes: they are shown, and only read out if somebody wants to hear them
    flyTo(d.nodes);
    if (aloud) await speak("It's on the screen, sir. Say “read it out loud” if you'd rather hear it.");
    return;
  }
  if (d.sources?.length) cards.cards();
  if (aloud) await speak(d.answer);
}
const found = (d, before = "") => {
  now.answer = d.answer + sources(d.sources);
  show(now.answer);
  cards.cards();                                                          // what was found stays as a card
  return speak(before + d.answer);
};
const research = (q) => { hide(); return job("/research", { question: q, session }, { doing: "● searching the web…", ms: 150000, kind: "web", from: 900, on: true, then: (d) => found(d) }); };
/** "Research this", with the screen shared: the conversation goes on, and the findings are told in a quiet moment. */
async function researchScreen(q) {
  const image = await picture();
  if (!image) return research(q);
  await tell("I'll look into it, sir, and tell you what I find.");
  status("● searching the web…");
  post("/research", { question: q, session, image }, 150000).finally(() => status()).then(async (d) => {
    for (const until = Date.now() + 180000; (now.busy || now.speaking) && Date.now() < until;) await pause(500);
    if (d.error) await tell(d.error); else await found(d, "About what you asked me to look into, sir. ");
  }).catch(() => {});
  return undefined;
}
async function look(q) {
  if (!now.sharing()) return tell("I can't see your screen yet, sir. Press 🖥 and choose a window.");
  const image = (await picture()) || (await pause(300), await picture());
  if (!image) return tell("I only see black, sir. Is the shared window visible? Then ask me again.");
  return job("/see", { question: q, image, session }, { doing: "● looking at your screen…", ms: 90000, kind: "look", from: 900, keep: true });
}
const guide = async (q) => job("/guide", { question: q, image: (now.sharing() && await picture()) || "" }, { doing: "● looking for it…", ms: 90000, kind: "look", from: 900 });

// ---------------------------------------------------------------- jobs that end with "shall I?"
const sayYes = () => (now.handsFree && now.strict ? "Say “Jarvis, do it” or “Jarvis, cancel”." : "Say “do it” or “cancel”.");
async function chore(task) {
  return job("/agent", { task, session }, { doing: "● on it…", ms: LONG, kind: "chore", from: 250, on: true, sorry: "That didn't work, sir.", then: async (d) => {
    const short = d.answer.length <= READABLE;
    if (!d.needs_confirm || !d.pending_id) { show(d.answer); return speak(short ? d.answer : "It's done, sir. The details are on the screen."); }
    now.waiting = { kind: "chore", id: d.pending_id };
    show(`${d.answer}\n\n⏳ ${sayYes()}`);
    return speak(short ? `${d.answer} Shall I go ahead, sir?` : "It's ready, sir. Shall I go ahead?");
  } });
}
async function agree() {
  const { kind, id, task } = now.waiting;
  now.waiting = null;
  if (kind === "call") return job("/call", { task }, { doing: "● dialling…", ms: 60000, from: 3000 });
  return job("/agent_confirm", { pending_id: id }, { doing: "● doing it…", ms: LONG, from: 3000, then: (d) => { show(d.answer); return speak(d.answer.length > READABLE ? "It's done, sir." : d.answer); } });
}

// ---------------------------------------------------------------- the live conversation (📡): no name needed, until somebody ends it. It is heard and answered in this house.
let strictBefore = false;
export async function converse(on, quietly) {
  if (on === now.converse) return undefined;
  if (on && window.KG?.micOff) return tell("The microphone is off, sir. Switch it on first.");
  $("j-live").dataset.on = on ? "1" : "";
  if (on) strictBefore = now.strict;
  set({ converse: on, strict: on ? false : strictBefore });
  if (!on) {
    noLonger();
    status();
    return quietly ? undefined : tell("Then only by name again, sir.");
  }
  openEar(true);
  set({ expecting: true });
  status("● in conversation: just talk, and interrupt me if you like");
  return tell("Just talk, sir. Say “that's all” when we're done.");
}
$("j-live").addEventListener("click", () => { audio(); converse(!now.converse); });

// ---------------------------------------------------------------- one for each kind of order
const lastWords = () => shown(now.answer || answered());
const mac = (path, body, more) => job(path, body, { ms: 20000, from: 3000, ...more });
export const doings = {
  ask: (_, q) => question(q),
  goodbye: async () => { if (now.converse) await converse(false, true); noLonger(); await tell("Very well, sir. Say \"Jarvis\" when you need me."); },
  hush: () => { hush(); return tell("I'll be quiet until it's done, sir."); },
  readBack: ({ on }) => { kept.set("kg.screenOnly", on ? null : "1"); return tell(on ? "I'll say my answers out loud again, sir." : "I'll only write my answers from now on, sir. Say “read it out loud” when you want to hear one."); },
  agree,
  refuse: () => { now.waiting = null; return tell("Very well, sir."); },
  async open({ index }) {
    const at = Math.min(index, now.links.length - 1), url = now.links[at], tab = /^https?:\/\//i.test(url) && window.open(url, "_blank");
    if (tab) { tab.opener = null; return tell(now.links.length > 1 ? `Link ${at + 1}, sir.` : "Here it is, sir."); }
    show(url);
    return speak("The browser wouldn't let me open it, sir. The link is on the screen: one click will do.");
  },
  readOut() {
    const note = galaxy()?.focusNode?.p;
    return tell(!now.answer ? "There is nothing to read out yet, sir. Ask me something first." : note?.length > 40 ? note : now.answer);
  },

  aboutMe: ({ text }) => job("/remember_me", { text }, { doing: "● remembering…", from: 3000, then: () => tell("I'll remember that, sir.") }),
  async note({ text }) { const title = await keepNote(text); return title && tell(`“${title}” is among your notes, sir.`); },
  async newNote({ topic, target }) {
    const beside = target ? noteFor(target) : null, title = await keepNote(topic, beside);
    return title && tell(beside ? `“${title}” is there, sir, and tied to ${beside.label}.` : target ? `I found no note about “${target}”, sir, so “${title}” stands near the last one you looked at.` : `“${title}” is there, sir.`);
  },
  addition: ({ target, text }) => job("/edit", { target, text }, { doing: "● adding it…", from: 3000, sorry: "I couldn't add that, sir.", then: (d) => tell(d.answer || `I've added it to ${d.label}, sir.`) }),
  async task({ text }) {
    const { due, label } = when(text), d = await post("/task", { text, due: due && Math.floor(due / 1000) });
    cards.showTasks(d.tasks);
    if (!due) return tell(`It's on your list, sir: “${text}”.`);
    post("/inbox_add", { type: "notify", title: `⏰ Reminder set: ${label}`, body: text, source: "reminder" }).then((r) => cards.showCards(r.cards)).catch(() => {});
    return tell(`I'll remind you ${/^\p{Lu}/u.test(label) ? "on " : ""}${label}, sir.`);
  },
  async tasks() { const n = (await cards.tasks()).length; return tell(n ? `There ${n === 1 ? "is one thing" : `are ${n} things`} on your list, sir. It's on the right.` : "There is nothing on your list, sir."); },
  async cards() {
    const all = (await get("/api/inbox"))?.cards, open = cards.openCards(all);
    cards.showCards(all);
    now.answer = open.length ? `${open.length === 1 ? "One thing is" : `${open.length} things are`} waiting for you, sir: ${open.slice(0, 4).map((c) => c.title).join("; ")}.` : "Nothing is waiting for you, sir.";
    return tell(now.answer);
  },
  recall: (_, q) => job("/recall", { when: q }, { doing: "● looking back…", ms: 60000, kind: "fetch", from: 1100, keep: true }),

  briefings: ({ on }) => cards.briefings(on),
  briefing: () => job("/briefing", {}, { doing: "● gathering your day…", ms: LONG, kind: "fetch", from: 250, on: true, keep: true, sorry: "I can't put your briefing together just now, sir." }),
  urgent: () => job("/pulse", {}, { doing: "● looking around…", ms: LONG, kind: "look", from: 300, on: true, keep: true }),
  mail: () => job("/inbox", {}, { doing: "● reading your mail…", ms: LONG, kind: "look", from: 300, on: true, keep: true }),
  async undisturbed({ on }) { await post("/dnd", { focus: on }); return tell(on ? "I'll only interrupt you if it's urgent, sir." : "I'll tell you things as they come again, sir."); },
  strict({ on }) {
    kept.set("jarvis-strict", on ? "1" : "0");
    now.strict = strictBefore = on;
    return tell(on ? "I'll only answer when I hear my name, sir." : "After an answer you can go on without my name, sir.");
  },
  async interrupting({ on }) { await interrupt.set(on); return tell(on ? "Just talk over me, sir, and I'll stop." : "I'll finish what I'm saying, sir, unless you say “stop” or my name."); },
  async pairing() {
    const d = await get("/api/pocket");
    return tell(!d ? "I can't look that up just now, sir." : !d.configured ? "There is no Telegram bot yet, sir. Make one with BotFather, and put its token into the settings on the server under telegram."
      : d.locked ? d.locked : d.code ? `The code is ${[...d.code].join(", ")}, sir. Send it to the bot from your phone.` : `Your phone is connected, sir${d.who?.length ? `: ${d.who.join(", ")}` : ""}. Write to me from anywhere.`);
  },

  voice: ({ name }) => brains.useVoice(name), voices: brains.listVoices, engine: brains.whichEngine,
  brain: ({ name }) => brains.useBrain(name), brains: brains.listBrains,
  dial: ({ name, value }) => brains.turnDial(name, value), character: ({ name }) => brains.playAs(name),
  candid: async (_, q) => { await brains.speakFreely(); await question(q); },

  route: ({ route }, q) => route.handler(q, q.match(route.re)),
  computer: ({ spec }) => mac("/os", spec),
  tidy: ({ folder }) => mac("/organize", { dir: folder }, { doing: "● looking through it…", ms: 120000, from: 1200 }),
  screenshots: () => mac("/rename_shots", {}, { doing: "● reading your screenshots…", ms: 180000, kind: "look", from: 900 }),
  file: ({ name }) => mac("/find", { query: name, open: true }, { doing: "● searching…" }),
  type({ text }) { const words = text || lastWords(); return words ? mac("/type", { text: words }) : tell("I have nothing to type, sir."); },
  clippings: () => mac("/clip", { op: "history" }, { then: (d) => { show(d.history?.length ? d.history.map((t, i) => `${i + 1}. ${t}`).join("\n") : d.answer || ""); return speak(d.answer || ""); } }),
  clipInto: ({ how }) => mac("/clip", { op: "transform", instruction: how }, { doing: "● working on it…", ms: 60000 }),
  async copy() {
    const words = lastWords();
    if (!words) return tell("There is nothing to copy yet, sir.");
    return tell(await navigator.clipboard.writeText(words).then(() => "It's on your clipboard, sir.", () => "The browser wouldn't let me copy it, sir."));
  },
  ring: async () => { const d = await post("/overlay", { x_pct: 50, y_pct: 42, label: "JARVIS" }, 15000); return tell(d.error || d.answer || "There, sir."); },

  research: (_, q) => research(q), researchScreen: (_, q) => researchScreen(q), look: (_, q) => look(q), guide: (_, q) => guide(q), chore: (_, q) => chore(q),
  call: (_, q) => { now.waiting = { kind: "call", task: q }; return tell(`I'll make that call, sir. ${sayYes()}`); },
  goTo({ topic }) {
    const note = noteFor(topic);
    if (!note) return tell("I have no note about that, sir.");
    galaxy().onNodeClick(note);
    return tell(`Here is ${note.label}, sir.`);
  },
};
