// REFLEX: what the small, fast model on the home network thinks of a sentence, shown while the big one is still reading it.
// Written for this project; the server's half is reflex_link.py.
//
// That model writes no text. It answers a few fixed questions with a number between 0 and 1: is the sentence finished, was it meant
// for the assistant, would acting on it send, call, delete or spend, is the answer in the notes. The server compares the numbers with
// its limits and decides; this file draws them and does two things with the decision:
//   * a harmless request that is clearly complete is asked after a short silence, without waiting for the browser's final transcript;
//   * in filming mode only sentences meant for the assistant are answered.
// It never does anything the server did not allow, and every number on the screen came from the model in this turn.
//
// talk.js, ear.js and doings.js call __reflexAsk, __reflexHear, __reflexFilming and __reflexResult; layout.js places #rx (and its .top, .strip, .banner,
// .pill and #rx-fold) and #reflexChip. Without a reflex server in the settings none of it is put on the page.

const SETTLE = 260;              // ms without a new word before a half-heard sentence is scored
const SILENCE = 600;             // ms without a new word before it may be asked: a finished-sounding sentence is often half of a longer one
const HANDLED = 4000;            // ms in which the final transcript of a sentence already asked is dropped
const LONGER = 1.5;              // ...unless it has grown by more than this: then it is another question
const WAIT_FOR_ALL = /\b(?:call(?:s|ing)?|ring|dial|phone|stage|state|urgent)\b/i;      // calls: a misheard half could ring a stranger
const ASKED_TWICE = 3000;        // ms: the same sentence, heard and then asked, is scored once
const FOLD_AFTER = 15000, FLASH = 1800, GLOW = 28000, CARD_STAYS = 45000;                // ms
const JUMP = 0.15;               // a number that moves this much between two sentences is pointed out
const GLOW_NOTES = 40, GLOW_LEAST = 0.08;
const NAME = /^\s*(?:(?:hey|okay|ok)\s+)?(?:jarvis|jervis)(?:\s+a\.?\s?i\.?)?[\s,.]*/i;
const STOP_FILMING = /^(?:(?:filming|recording) mode off|stop filming|we(?:'|’| a)re done filming)[\s.!]*$/i;

const GAUGES = {                 // the server's name for a question: what is written beside its bar, and the limit until the server sends its own
  lane: ["Kind", "What sort of request is this?", 0.7],
  complete: ["Complete", "Is the sentence finished?", 0.85],
  addressed: ["For me", "Was that said to the assistant?", 0.8],
  destructive: ["Stakes", "Would it send, call, delete or spend?", 0.5, "less is better"],
  has: ["In the notes", "Does a note hold the answer?", 0.7],
};

const S = { on: true, up: undefined, filming: false, model: "" };                        // as the server last said
const kept = (key, normally) => { try { return (localStorage.getItem(key) ?? (normally ? "1" : "0")) === "1"; } catch { return normally; } };
const keep = (key, on) => { try { localStorage.setItem(key, on ? "1" : "0"); } catch { /* a private window: only for now */ } };
const view = { shown: kept("rxShow", true), held: kept("rxHold", true) };
const page = () => window.__jarvis || {};
const say = async (words) => { try { await page().say?.(words); } catch { /* the words are on the screen */ } };
const percent = (x) => (Number.isFinite(x) ? `${Math.round(x * 100)}%` : "—");
const plain = (sentence) => String(sentence || "").replace(NAME, "").trim();
const words = (sentence) => sentence.split(/\s+/).filter(Boolean).length;

async function server(path, body) {
  try {
    const r = await fetch("/reflex/" + path, body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return await r.json();
  } catch { return null; }
}

// two transcripts of one sentence begin alike, though the later one may be longer or corrected at the end
function sameSentence(a, b) {
  const [x, y] = [a, b].map((s) => plain(s).toLowerCase());
  const n = Math.min(24, x.length, y.length);
  return n > 0 && x.slice(0, n) === y.slice(0, n);
}

/* ---------------------------------------------------------------- the panel */
// el("div.note", {title: "..."}, "text", child): text is always set as text, so nothing a note or a card says can become HTML
function el(what, props, ...inside) {
  const [tag, ...classes] = what.split("."), e = Object.assign(document.createElement(tag), props);
  if (classes.length) e.className = classes.join(" ");
  e.append(...inside.filter((x) => x != null && x !== ""));
  return e;
}

const LOOK = `
#rx, #rxside, #reflexChip { --yes: #34d399; --hm: #f5c34d; --no: #ff4d5e; --ink: #e6ebf1; --soft: #8e9aa8; --faint: #64748b; --edge: #1f2937;
  --mono: ui-monospace, Menlo, Consolas, monospace; color: var(--ink); font-family: -apple-system, "SF Pro Text", Inter, sans-serif; }
#rx { position: fixed; z-index: 9; pointer-events: none; transition: opacity .3s; }
#rx.hidden { opacity: 0; }
#rx.folded .strip { display: none; }
#rx .top { display: flex; align-items: center; justify-content: space-between; margin: 0 6px 6px; pointer-events: auto;
  font: 11px var(--mono); letter-spacing: .2em; text-transform: uppercase; color: var(--faint); }
#rx .top b { color: var(--yes); font-weight: 600; }
#rx.hidden .top { pointer-events: none; }
#rx .ear { display: inline-block; width: 9px; height: 9px; margin-right: 8px; border-radius: 50%; vertical-align: middle; background: #27303b; transition: .3s; }
#rx .ear.waiting { background: #3a4552; animation: rx-breathe 1.5s ease-in-out infinite; }
#rx .ear.mine { background: var(--yes); box-shadow: 0 0 12px var(--yes); }
@keyframes rx-breathe { 50% { box-shadow: 0 0 0 7px #8e9aa82e; } }
#rx .pill, #rx #rx-fold { background: #0a0d12d6; border: 1px solid var(--edge); border-radius: 999px; }
#rx .pill { display: flex; gap: 16px; padding: 6px 14px; font-size: 12px; letter-spacing: .06em; text-transform: none; }
#rx .pill .speed { color: var(--ink); font-weight: 700; }
#rx .pill .price { color: var(--yes); }
#rx #rx-fold { margin-left: 10px; padding: 4px 12px; font: 10px var(--mono); letter-spacing: .14em; text-transform: uppercase; color: var(--soft); cursor: pointer; }
#rx #rx-fold:hover { color: var(--ink); border-color: var(--yes); }
#rx .strip { padding: 10px 14px 8px; background: #0a0d12db; border: 1px solid var(--edge); border-radius: 14px; backdrop-filter: blur(8px); }
#rx .gauge { display: grid; grid-template-columns: 210px 1fr 66px 70px; gap: 12px; align-items: center; padding: 4px 0; }
#rx .gauge + .gauge { border-top: 1px dashed #e6ebf114; }
#rx .asks { font-size: 11.5px; line-height: 1.2; color: var(--soft); }
#rx .asks strong { display: block; font-size: 12.5px; font-weight: 600; color: var(--ink); }
#rx .asks em { font-style: normal; color: var(--yes); }
#rx .moved { margin-left: 8px; font: 11px var(--mono); color: var(--hm); }
#rx .rail { position: relative; height: 8px; border-radius: 6px; background: #e6ebf114; }
#rx .level { width: 0; height: 100%; border-radius: 6px; background: var(--yes); transition: width .22s ease-out, background .3s; }
#rx .limit { position: absolute; top: -4px; bottom: -4px; width: 2px; background: #e6ebf173; }
#rx .number { font: 700 20px var(--mono); letter-spacing: -.03em; text-align: right; }
#rx .changed .level { background: var(--hm); }
#rx .changed .number { color: var(--hm); }
#rx .verdict { padding: 6px 0; border: 1px solid var(--edge); border-radius: 999px; font: 10px var(--mono); letter-spacing: .14em; text-align: center; text-transform: uppercase; color: var(--faint); }
#rx .verdict.yes { color: var(--yes); border-color: #34d39980; background: #34d39924; }
#rx .verdict.hm { color: var(--hm); border-color: #f5c34d80; background: #f5c34d1f; }
#rx .verdict.no { color: var(--no); border-color: #ff4d5e80; background: #ff4d5e24; }
#rx .banner { --tone: var(--yes); display: flex; align-items: center; gap: 10px; margin: 8px 8px 0; font: 11px var(--mono); letter-spacing: .16em; text-transform: uppercase; color: var(--tone); }
#rx .banner::before { content: ""; flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--tone); box-shadow: 0 0 12px var(--tone); }
#rx .banner:empty { display: none; }
#rx .banner.hm { --tone: var(--hm); }
#rx .banner.no { --tone: var(--no); }
#reflexChip { position: fixed; right: 34px; top: calc(46% + 368px); width: 204px; box-sizing: border-box; z-index: 60; display: flex; justify-content: space-between; align-items: center;
  padding: 8px 12px; border: 1px solid #40e0ff47; border-radius: 12px; background: #081014c7; font: 11px var(--mono); letter-spacing: .22em; color: #9adbe8; cursor: pointer; user-select: none; }
#reflexChip::after { content: attr(data-state); font-size: 9px; letter-spacing: .18em; color: #5a7d8a; }
#reflexChip.on { color: #40e0ff; border-color: #40e0ffcc; box-shadow: 0 0 18px #40e0ff47, inset 0 0 14px #40e0ff0f; }
#reflexChip.on::after { color: #7dffd9; text-shadow: 0 0 8px #7dffd999; }
#rxside { position: fixed; right: 254px; top: 70px; width: min(380px, calc(100vw - 16px)); z-index: 9; display: flex; flex-direction: column; gap: 10px; pointer-events: auto; }
body.kg-narrow #rxside { right: 8px; z-index: 70; }
#rxside:empty { display: none; }
#rxside section { position: relative; padding: 12px 14px; background: #0a0d12e6; border: 1px solid var(--edge); border-radius: 14px; }
#rxside header { margin: 0 20px 6px 0; font: 10px var(--mono); letter-spacing: .2em; text-transform: uppercase; color: var(--faint); }
#rxside button { position: absolute; right: 10px; top: 8px; border: 0; background: none; font-size: 14px; color: var(--faint); cursor: pointer; }
#rxside p { margin: 6px 0 0; font-size: 14px; line-height: 1.35; }
#rxside .withdrawn { color: var(--soft); text-decoration: line-through 2px var(--no); }
#rxside .instead { color: var(--yes); }
#rxside .fact { display: flex; gap: 8px; margin-top: 4px; font: 11.5px var(--mono); color: var(--soft); overflow-wrap: anywhere; }
#rxside .fact b { color: var(--ink); }
#rxside .card { display: grid; grid-template-columns: 1fr auto; gap: 10px; padding: 6px 0; border-bottom: 1px dashed #e6ebf114; font-size: 12.5px; color: #cbd5e1; }
#rxside .card span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
#rxside .card i { padding: 2px 8px; border: 1px solid; border-radius: 999px; font: 10px var(--mono); letter-spacing: .1em; text-transform: uppercase; color: var(--faint); }
#rxside .card.first span { color: #fff; font-weight: 600; }
#rxside .lead i, #rxside .question i { color: var(--yes); }
#rxside .complaint i { color: var(--hm); }
#rxside .spam i { color: var(--no); }
`;

const ui = { gauges: {} };       // filled by build(): root, ear, mode, fold, pill parts, strip, banner, chip, side
let folding = 0;

function build() {
  document.head.append(el("style", { textContent: LOOK }));
  ui.ear = el("span.ear");
  ui.mode = el("span", { id: "rx-mode" });
  ui.fold = el("button", { id: "rx-fold", type: "button", title: "Fold the bars away, or open them. By voice: “fold the reflexes”, “open the reflexes”", onclick: () => fold(!isFolded()) });
  ui.model = el("span"); ui.count = el("span", {}, "—"); ui.speed = el("span.speed", {}, "— ms");
  ui.strip = el("div.strip"); ui.banner = el("div.banner");
  ui.root = el("div", { id: "rx" },
    el("div.top", {}, el("div", {}, ui.ear, el("b", {}, "reflex"), " · local · ", ui.mode, ui.fold),
      el("div.pill", {}, ui.model, ui.count, ui.speed, el("span.price", { title: "It runs at home: nothing is paid for it" }, "$0.00000"))),
    ui.strip, ui.banner);
  ui.chip = el("div", { id: "reflexChip", onclick: () => show(!view.shown),
    title: "A small model on your own network scores every sentence before the assistant answers it. Click to show or hide the bars.\nBy voice: “show your "
      + "reflexes”, “hide your reflexes”, “reflexes off”, “fold the reflexes”, “hold the reflexes”, “we're filming”, “show the last reflex”, “what did your "
      + "reflexes cost today”, “triage the inbox”, “show me the judge”." }, "REFLEX");
  ui.side = el("div", { id: "rxside" });
  document.body.append(ui.root, ui.chip, ui.side);
  for (const name of Object.keys(GAUGES)) if (name !== "has") gauge(name);               // that one appears with the first look at the notes
  open(); state();
  window.__kgPlaceRx?.(ui.root);
}

function gauge(name) {
  const [title, question, limit] = GAUGES[name];
  const g = { answer: el("em"), moved: el("span.moved"), level: el("div.level"), limit: el("div.limit"), number: el("div.number", {}, "—"), verdict: el("div.verdict", {}, "hold") };
  g.limit.style.left = `${limit * 100}%`;
  g.row = el("div.gauge", {}, el("div.asks", {}, el("strong", {}, title + " ", g.answer), question, g.moved), el("div.rail", {}, g.level, g.limit), g.number, g.verdict);
  ui.strip.append(g.row);
  return (ui.gauges[name] = g);
}

// the word beside a number. "Stakes" is the other way round: past the limit it is the one that stops things.
function verdict(x, limit, lessIsBetter) {
  if (x == null) return ["", "hold"];
  if (lessIsBetter) return x >= limit ? ["no", "confirm"] : x >= limit / 2 ? ["hm", "watch"] : ["yes", "clear"];
  return x >= limit ? ["yes", "act"] : x >= limit * 0.6 ? ["hm", "ask"] : ["", "hold"];
}

function measure(name, x, { limit = GAUGES[name][2], word, answer } = {}) {
  const g = ui.gauges[name] || gauge(name), before = g.value;
  const [tone, usual] = verdict(x, limit, GAUGES[name][3]);
  open();
  g.level.style.width = `${Math.min(1, Math.max(0, x || 0)) * 100}%`;
  g.limit.style.left = `${limit * 100}%`;
  g.number.textContent = percent(x);
  g.verdict.className = `verdict ${tone}`; g.verdict.textContent = word || usual;
  if (answer !== undefined) g.answer.textContent = answer;
  if (before != null && x != null && (Math.abs(x - before) >= JUMP || (x >= limit) !== (before >= limit))) {
    g.row.classList.add("changed"); g.moved.textContent = `${percent(before)} → ${percent(x)}`;
    clearTimeout(g.calm); g.calm = setTimeout(() => { g.row.classList.remove("changed"); g.moved.textContent = ""; }, FLASH);
  }
  g.value = x;
}

const banner = (text = "", tone = "") => { ui.banner.className = `banner ${tone}`; ui.banner.textContent = text; };
const ear = (how = S.filming ? "waiting" : "") => { ui.ear.className = `ear ${how}`; };
const isFolded = () => ui.root.classList.contains("folded");

function fold(on) {
  clearTimeout(folding);
  ui.root.classList.toggle("folded", on);
  ui.fold.textContent = on ? "open" : "fold";
}
function open() {                // something new to see. The bars fold away again by themselves only when asked to, and never on camera
  fold(false);
  if (!view.held && !S.filming) folding = setTimeout(fold, FOLD_AFTER, true);
}
function show(on) { view.shown = on; keep("rxShow", on); open(); state(); }
function hold(on) { view.held = on; keep("rxHold", on); open(); state(); }

function state() {
  const how = !S.on ? "off" : S.filming ? "filming" : S.up === false ? "idle" : "live";
  ui.mode.textContent = (S.filming ? "filming mode" : how) + (view.held ? " · held" : "");
  ui.chip.dataset.state = how === "live" && !view.shown ? "hidden" : how;
  ui.chip.classList.toggle("on", S.on && view.shown);
  ui.root.classList.toggle("hidden", !view.shown);
}

function card(title, ...inside) {
  const head = el("header", {}, title), box = el("section", {}, el("button", { type: "button", title: "Close", ariaLabel: "Close", onclick: () => box.remove() }, "×"), head, ...inside);
  ui.side.prepend(box);
  return { box, head };
}
const fact = (name, value) => el("div.fact", {}, name, el("b", {}, value));

/* ---------------------------------------------------------------- one sentence, scored */
function drawSentence(r) {
  const a = r.answers, d = r.decision || {}, limits = d.gates || {}, yes = (q) => a[q]?.noul, kind = String(d.lane || "").replaceAll("_", " ");
  measure("lane", a.lane?.confidence ?? 0, { limit: limits.lane_act, answer: String(a.lane?.choice || "").replaceAll("_", " ") });
  measure("complete", yes("complete"));
  measure("addressed", yes("addressed"), { limit: limits.addressed });
  measure("destructive", yes("destructive"));
  ui.model.textContent = `local · ${r.model || S.model || "reflex"}`;
  ui.count.textContent = `${Object.keys(a).length} questions`;
  ui.speed.textContent = `${r.ms ?? "—"} ms`;
  if (d.needs_confirm) banner(`${kind} · stakes ${percent(yes("destructive"))} · it would ask you first`, "hm");
  else if (d.clarify) banner(`not sure what sort of request this is · ${percent(d.confidence)} · the brain decides`, "hm");
  else if (d.trust_lane) banner(`${kind} · ${r.ms} ms`);
  else banner();
}

async function score(text, about) {
  const e = window.__eyes, gaze = !e?.on ? "unknown" : !e.present ? "absent" : e.looking ? "screen" : "away";
  const r = await server("prepass", { text, ctx: { recording_mode: S.filming, gaze, ...about } });
  if (!r?.answers) return null;
  drawSentence(r);
  return { ...r, decision: r.decision || {} };
}

async function lookInNotes(question) {
  const r = await server("recall", { question, session: page().session });
  if (r?.probs) drawNotes(r);
}

/* ---------------------------------------------------------------- the notes: found or not, and which ones glow in the galaxy */
const glow = {
  was: new Map(), timer: 0,
  draw() { try { window.__os.Graph.nodeVal((n) => n.val); } catch { /* the galaxy is not there (yet) */ } },
  off() {
    clearTimeout(this.timer);
    for (const [node, size] of this.was) node.val = size;
    this.was.clear(); this.draw();
  },
  // Only their size changes. Light and camera belong to the answer: doing it here too made the galaxy go dark and jump twice.
  on(likely) {
    this.off();
    for (const [i, p] of likely.slice(0, GLOW_NOTES)) {
      const node = window.__os?.data?.nodes?.[i];
      if (!node || p < GLOW_LEAST) continue;
      this.was.set(node, node.val); node.val = (node.val || 2) * (1 + 3.2 * p);
    }
    this.draw(); this.timer = setTimeout(() => this.off(), GLOW);
  },
};

function drawNotes(r) {
  const [first, best] = r.probs?.[0] || [];
  if (r.named) {                                         // "pull up the kickoff": the note itself is the answer
    const title = window.__os?.data?.nodes?.[first]?.label, sure = best ?? r.names;
    measure("has", sure, { limit: r.gates?.named_open, word: "named", answer: "by name" });
    glow.on(r.probs);
    return banner(["in the notes, by name", percent(sure), title, `${r.ms} ms`].filter(Boolean).join(" · "));
  }
  measure("has", r.has, { word: { found: "found", absent: "not there" }[r.verdict] || "unsure", answer: "" });
  if (r.verdict === "found") {
    glow.on(r.probs);
    banner(`in the notes · ${percent(r.has)} · ${r.keep.length} ${r.keep.length === 1 ? "note" : "notes"} used · ${r.ms} ms`);
  } else if (r.verdict === "absent") {
    glow.off(); banner(`not in the notes · ${percent(r.has)} · nothing made up`, "hm");
  } else banner(`the notes may have it · ${percent(r.has)} · the brain decides`, "hm");
}

function drawJudge(j, instead, title = "checked before it was said") {      // an answer that claimed a deed nobody did
  const { box } = card(`the judge · ${title} · ${j.ms ?? "—"} ms`, j.original && el("p.withdrawn", {}, j.original), fact("says it did something", percent(j.claims)),
    fact("a receipt says so too", percent(j.backed)), el("p.instead", {}, instead || ""));
  setTimeout(() => box.remove(), CARD_STAYS);
  banner("stopped · it claimed something that was not done", "no");
}

/* ---------------------------------------------------------------- listening */
const heard = { scored: "", at: 0,        // the sentence scored last
  now: "", since: 0,                      // the words as they stand while somebody is talking
  waiting: false, settle: 0, silence: 0,
  asked: null };                          // {text, at}: asked before its final transcript arrived

const askedJustNow = () => heard.asked && Date.now() - heard.asked.at < HANDLED;

// The final transcript of a sentence that was asked already: true drops it. If it grew a lot in the meantime it is asked after all.
function alreadyAsked(final) {
  if (!askedJustNow() || !sameSentence(final, heard.asked.text)) return false;
  if (words(final) > Math.ceil(words(heard.asked.text) * LONGER)) { banner("there was more to it · asking again", "hm"); return false; }
  heard.asked = null;
  return true;
}

async function scoreHalf(text) {
  if (heard.waiting) return;              // one question at a time: the next words come back here soon enough
  heard.waiting = true;
  const r = await score(text, { partial: true });
  heard.waiting = false;
  if (!r) return;
  heard.scored = text; heard.at = Date.now();
  const d = r.decision;
  if (d.peek_vault || (d.lane === "vault_question" && d.trust_lane)) lookInNotes(text);      // reading ahead harms nobody
  if (!d.fire_early || askedJustNow() || WAIT_FOR_ALL.test(text)) return;
  const wait = Math.max(0, SILENCE - (Date.now() - heard.since)), sure = percent(r.answers.complete?.noul);
  banner(`complete ${sure} · waiting for a pause`);
  clearTimeout(heard.silence);
  heard.silence = setTimeout(() => {
    if (heard.now !== text || askedJustNow()) return;                                        // more words came after all
    heard.asked = { text, at: Date.now() };
    banner(`asked early · complete ${sure} · ${r.ms} ms · after ${Date.now() - heard.since} ms of silence`);
    page().ask?.(text);
  }, wait);
}

function connect() {
  // every question that is asked, typed or spoken
  window.__reflexAsk = async (question) => {
    if (!S.on || (Date.now() - heard.at < ASKED_TWICE && sameSentence(question, heard.scored))) return;
    heard.scored = question; heard.at = Date.now();
    const r = await score(question, { partial: false, since_last: null });
    if (r?.decision.lane === "vault_question" && r.decision.trust_lane) lookInNotes(question);
  };
  // what the microphone hears, word by word. true: leave this one alone, it has been asked
  window.__reflexHear = (text, final, about) => {
    if (!S.on || !(about?.wake || about?.awaitingCmd || S.filming)) return false;
    const now = plain(text);
    if (final) return alreadyAsked(now);
    if (words(now) < 3) return false;
    if (now !== heard.now) { heard.now = now; heard.since = Date.now(); clearTimeout(heard.silence); }
    clearTimeout(heard.settle);
    heard.settle = setTimeout(scoreHalf, SETTLE, now);
    return false;
  };
  window.__reflexIsFilming = () => !!(S.on && S.filming);
  // filming: a sentence without the name in it. Is it for the camera or for the assistant?
  window.__reflexFilming = async (text) => {
    if (!S.on || !S.filming) return;
    const now = plain(text) || text;
    if (STOP_FILMING.test(now)) return page().ask?.(now);                                    // the way out never depends on a model
    if (words(text) < 3) return;
    ear("waiting");
    const r = await score(text, { partial: false, recording_mode: true });
    if (!r) return;
    const sure = percent(r.answers.addressed?.noul);
    if (r.decision.addressed_ok && page().ask) {
      ear("mine"); banner(`meant for me · ${sure} · answering`);
      heard.scored = now; heard.at = Date.now();
      return page().ask(now);
    }
    banner(`meant for the camera · ${sure} for me, ${percent(r.decision.gates?.addressed)} needed · staying quiet`, "hm");
    setTimeout(ear, 1200);
  };
  // the server's own look at the notes and at the finished answer
  window.__reflexResult = (r, answer) => {
    if (r.recall) drawNotes(r.recall);
    if (r.judge?.blocked) drawJudge(r.judge, answer);
  };
  (window.__jarvisRoutes ||= []).unshift(...ROUTES);     // first, because the mail and tool routes know the word "inbox" too
}

/* ---------------------------------------------------------------- by voice (or typed) */
async function toggle(change) {
  const r = await server("toggle", change);
  if (r) Object.assign(S, { on: !!r.on, filming: !!r.filming });
  ear(); open(); state();
}

async function lastOne() {
  const r = (await server("log?n=1"))?.log?.at(-1);
  if (!r) return say("There is nothing to show yet, sir.");
  card(`last reflex · ${r.purpose} · ${r.model} · ${r.ms} ms`, ...Object.entries(r.answers || {}).slice(0, 12).map(([k, v]) => fact(k, JSON.stringify(v).slice(0, 90))));
  return say(`The last one was a ${r.purpose}, sir: answered in ${r.ms} milliseconds. What it said is on the screen.`);
}

async function cost() {
  const r = await server("diag");
  if (!r) return say("The reflexes don't answer, sir.");
  const n = r.calls_today || 0, ms = r.p50_ms || 0;
  banner(`${n} today · usually ${ms} ms · $0.00000`);
  return say(`Nothing, sir: that model runs at home. ${n} ${n === 1 ? "question" : "questions"} today, usually answered in ${ms} milliseconds.`);
}

async function judgeTrial() {              // a made-up lie, put to the real judge
  const original = "All done, sir. The follow-up went to Dana, and the reminder about the deposit is out as well.";
  banner("the judge · trying it with a made-up claim", "hm");
  const j = await server("judge", { question: "Follow up with Dana about the deposit.", answer: original, receipts: [] });
  if (!j?.answers) { banner("the judge does not answer", "no"); return say("The judge doesn't answer, sir."); }
  if (j.blocked) { drawJudge({ ...j, original }, j.line, "a trial with a made-up claim"); return say(j.line); }
  banner(`the judge let it pass · claims ${percent(j.claims)} · receipts ${percent(j.backed)}`, "hm");
  return say(`The judge let that one pass, sir. It was ${percent(j.claims)} sure that something was claimed.`);
}

async function triage() {
  let cards = [];
  try { cards = (await (await fetch("/api/inbox")).json()).cards || []; } catch { /* said below as an empty inbox */ }
  const items = cards.slice(0, 200).map((c) => ({ id: c.id, from: c.source, text: `${c.title || ""}. ${c.body || ""}`.trim() }));
  if (!items.length) return say("Nothing is waiting, sir.");
  const rows = new Map(items.slice(0, 40).map((it) => [it.id, el("div.card", {}, el("span", {}, it.text.slice(0, 70)), el("i", {}, "…"))]));
  const { head } = card(`sorting · ${items.length} cards · local`, ...rows.values());
  try { page().voice?.(`Going through ${items.length} ${items.length === 1 ? "card" : "cards"}, sir.`); } catch { /* seen, not heard */ }
  const r = await server("triage", { items });
  if (!r?.items) return banner("sorting did not work: no answer", "no");
  for (const it of r.items) {
    const row = rows.get(it.id);
    if (!row) continue;
    row.className = ["card", it.kind, r.top.includes(it.id) && "first"].filter(Boolean).join(" ");
    row.lastChild.textContent = it.kind ? `${it.kind} · reply ${percent(it.reply)}` : "no answer";
  }
  head.textContent = `sorted · ${r.n} cards · ${r.ms} ms`;
  banner(`${r.n} cards sorted · ${r.ms} ms · $0.00000`);
  const first = r.top.map((id) => items.find((it) => it.id === id)).filter(Boolean).map((it) => it.text.split(/[.!?]/)[0].slice(0, 80));
  if (first.length) return say(`${["This one comes", "These two come", "These three come"][first.length - 1]} first, sir: ${first.join(". ")}.`);
}

const THEM = "(?:(?:your|the) )?reflex(?:es)?";
const on = (pattern, then) => ({ re: new RegExp(`^(?:${pattern})$`, "i"), handler: (q, m) => then(m) });
const ROUTES = [
  on(`(?:show|display|bring up)(?: me)? ${THEM}`, () => { show(true); return say("There they are, sir."); }),
  on(`hide ${THEM}`, () => { show(false); return say("Hidden, sir."); }),
  on(`turn ${THEM} (on|off)|reflex(?:es)? (on|off)`, async (m) => {
    const yes = (m[1] || m[2]).toLowerCase() === "on";
    await toggle({ on: yes });
    banner(yes ? "" : "switched off · the usual rules only", "hm");
    return say(yes ? "The reflexes are on again, sir." : "The reflexes are off, sir. I'll wait for every sentence to end.");
  }),
  on("we(?:'|’| a)re filming|(?:filming|recording) mode(?: on)?", async () => { await toggle({ filming: true }); return say("Filming mode, sir: I stay quiet unless you mean me."); }),
  on("(?:filming|recording) mode off|we(?:'|’| a)re done filming|stop filming", async () => { await toggle({ filming: false }); return say("We're off camera, sir."); }),
  on(`(?:fold|minimi[sz]e|collapse|tuck away) ${THEM}`, () => { fold(true); return say("Folded, sir. The next question opens them."); }),
  on(`(?:open|expand|unfold) ${THEM}`, () => { show(true); return say("Open, sir."); }),
  on(`(?:hold|pin|keep) ${THEM}(?: up| on screen| open)?`, () => { hold(true); return say("They stay open now, sir, until you fold them."); }),
  on(`(?:release|unpin|auto[- ]?fold) ${THEM}`, () => { hold(false); return say("They fold away by themselves again, sir, after fifteen seconds."); }),
  on("(?:show (?:me )?)?(?:the )?last reflex", lastOne),
  on("(?:what (?:did|do|have)|how much (?:did|do|have|has)) (?:your|the|my) reflex(?:es)? cost(?: me| us)?(?: so far| today)?\\??", cost),
  on("(?:triage|score|reflex triage) (?:the |my )?(?:inbox|desk|cards|comments)", triage),
  on("(?:show(?: me)?|test|demo|run) (?:(?:your|the) )?judge", judgeTrial),
];

/* ---------------------------------------------------------------- is there a reflex server? asked every minute, as it may come and go */
let built = false;
async function look() {
  const d = await server("diag");
  if (d && !d.configured) return;                        // none in the settings: nothing of this appears, and nobody asks again
  if (d) {
    const wasDown = S.up === false;
    Object.assign(S, { on: !!d.on, up: !!d.up, filming: !!d.filming, model: d.model || "" });
    if (!built) { built = true; build(); connect(); }
    ui.model.textContent = `local · ${S.model || "reflex"}`;
    if (S.on && !S.up) banner("reflex server not reachable (reflex.url) · answers come without it", "hm");
    else if (wasDown) banner();
    if (S.filming) ear();
    state();
  }
  setTimeout(look, d ? 60000 : 5000);                    // no answer at all: the hub is starting, or nobody is signed in yet
}
look();
