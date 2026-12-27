// takeover.js: the page side of screen takeover. "Take over and open my settings" asks first, then shows what Jarvis is
// doing on the paired computer, with a STOP button. Written for this project (2.0.0).
//
// Server: POST /hands_request {task} -> {confirm_id, task, ask} | {error}    nothing has moved yet
//         POST /hands_go {confirm_id, task} -> {started} | {error}            only after a yes
//         GET  /api/hands?since=n -> {active, events: [{kind, text}], total}  POST /hands_stop
// The server refuses a start it was not asked about, so this page always asks: there is no shortcut past the question.
// Server text is always set as text, never as HTML.
const HEARD_AT_START = "\u2063";          // mouth.js lets only lines that start with this through while Jarvis is driving
const POLL_MS = 900, LINGER_MS = 8000, LOG_LINES = 40;

const ADDRESSED = "(?:(?:hey|ok|okay|please|now|so|jarvis)[,!]?\\s+)*";
const POLITE = "(?:(?:can|could|would|will) you (?:please )?|please |i (?:want|need) you to )?";
const START = new RegExp("^\\s*" + ADDRESSED + POLITE + "(?:" + [
  "take over(?: (?:the|my) (?:screen|computer|mac|pc|mouse|wheel))?",
  "take the wheel",
  "(?:drive|control|use) (?:my|the) (?:screen|computer|mac|pc|mouse|keyboard)",
].join("|") + ")(?:\\s*[,:]?\\s*(?:and|then|to)?\\s+(.+?))?\\s*[.!?]*\\s*$", "i");
const FILL_IN = new RegExp("^\\s*" + ADDRESSED + POLITE + "(fill (?:out|in) (?:this|the|my)\\b.*?)\\s*[.!?]*\\s*$", "i");
const YES = /^\s*(?:jarvis[, ]+)?(?:(?:yes|yeah|yep|sure|ok|okay|alright|please)[,.! ]*)+(?:go ahead|do it|go for it|proceed)?\s*[.!]*\s*$|^\s*(?:go ahead|do it|go for it|proceed|you may|permission granted)\s*[.!]*\s*$/i;
const NO = /^\s*(?:jarvis[, ]+)?(?:no|nope|not (?:now|yet)|don'?t|cancel|never ?mind|stop|wait|leave it)\b.*$/i;
const STOP = /^\s*(?:(?:ok|okay|please|jarvis)[, ]+)*(?:stop|halt|cancel|let go|hands off|that'?s enough|(?:give|hand) (?:me |it )?(?:back |over )?(?:the |my )?(?:screen|computer|mouse|wheel|controls?)?(?: back)?|i'?ll take (?:it|over)(?: from here)?)\s*(?:now|please)?\s*[.!]*\s*$/i;
const HUSH = /^\s*(?:(?:ok|okay|please|jarvis)[, ]+)*(quiet|hush|silence|stop narrating|narrate|talk me through it)\s*(?:please)?\s*[.!]*\s*$/i;

/** What to do, out of the sentence: "take over and book a table" -> "book a table"; null when this is not a takeover. */
export function taskFrom(sentence) {
  const s = String(sentence || "");
  const fill = s.match(FILL_IN);
  if (fill) return fill[1].trim();
  const m = s.match(START);
  return m ? (m[1] || "").trim() : null;
}

let J = null;
const run = { asked: null, driving: false, seen: 0, timer: 0, narrate: true, speaking: null, next: "" };

// ---------------------------------------------------------------- the card
let card = null;
function build() {
  if (card) return card;
  const style = document.createElement("style");
  style.textContent = `
    #kg-takeover{position:fixed;right:26px;bottom:96px;width:min(320px,calc(100vw - 32px));z-index:88;padding:14px 16px;box-sizing:border-box;
      background:rgba(11,17,22,.95);border:1px solid rgba(244,169,58,.45);border-radius:14px;color:#e8efeb;
      font:13px/1.5 -apple-system,"Segoe UI",sans-serif;box-shadow:0 12px 36px rgba(0,0,0,.5)}
    #kg-takeover[hidden]{display:none}
    #kg-takeover header{display:flex;align-items:center;gap:8px;margin-bottom:8px;font-weight:600}
    #kg-takeover header i{width:9px;height:9px;border-radius:50%;background:#f4a93a}
    #kg-takeover.over header i{background:#34d399}
    #kg-takeover button{border:1px solid rgba(255,255,255,.22);border-radius:99px;background:none;color:inherit;padding:5px 14px;cursor:pointer;font:inherit}
    #kg-takeover .stop{margin-left:auto;border-color:#fb7185;color:#fb7185;font-weight:600}
    #kg-takeover ol{list-style:none;margin:8px 0 0;padding:0;max-height:130px;overflow-y:auto;color:#93a19a;font-size:12px}
    #kg-takeover footer{display:flex;gap:8px;margin-top:10px}`;
  document.head.appendChild(style);
  const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
  card = make("section"); card.id = "kg-takeover"; card.hidden = true; card.setAttribute("aria-label", "Screen takeover");
  const head = make("header");
  card.title_ = make("span", "", "Screen takeover");
  card.stop = make("button", "stop", "Stop"); card.stop.type = "button"; card.stop.onclick = stop;
  head.append(make("i"), card.title_, card.stop);
  card.now = make("div"); card.now.setAttribute("role", "status");
  card.log = make("ol");
  card.choice = make("footer");
  const yes = make("button", "", "Go ahead"), no = make("button", "", "Not now");
  yes.type = no.type = "button"; yes.onclick = begin; no.onclick = decline;
  card.choice.append(yes, no);
  card.append(head, card.now, card.log, card.choice);
  document.body.appendChild(card);
  return card;
}
function show(title, line, { asking = false, over = false } = {}) {
  build();
  clearTimeout(card.hideTimer);
  card.hidden = false;
  card.classList.toggle("over", over);
  card.title_.textContent = title;
  card.now.textContent = line;
  card.choice.hidden = !asking; card.choice.style.display = asking ? "" : "none";
  card.stop.style.display = run.driving ? "" : "none";
}
function hideSoon(ms) { build(); clearTimeout(card.hideTimer); card.hideTimer = setTimeout(() => { if (!run.driving && !run.asked) card.hidden = true; }, ms); }
function note(text, bad) {
  const li = document.createElement("li");
  li.textContent = text; if (bad) li.style.color = "#fb7185";
  card.log.appendChild(li);
  while (card.log.childElementCount > LOG_LINES) card.log.firstElementChild.remove();
  card.log.scrollTop = card.log.scrollHeight;
}

// ---------------------------------------------------------------- speech: one line at a time, and only the newest waits
function aloud(text) {
  if (!text) return Promise.resolve();
  run.next = text;
  run.speaking = run.speaking || (async () => {
    while (run.next) { const line = run.next; run.next = ""; try { await J.voice(HEARD_AT_START + line); } catch (e) { /* no voice: the card says it */ } }
    run.speaking = null;
  })();
  return run.speaking;
}

// ---------------------------------------------------------------- ask, start, follow, stop
async function ask(task) {
  if (run.driving) return aloud("Already at the wheel, sir.");
  if (!task) return J.say("What should I do on your screen, sir?");
  const r = await J.post("/hands_request", { task }, 15000).catch(() => null);
  if (!r || r.error) return J.say((r && r.error) || "I can't reach the controls, sir.");
  run.asked = { id: r.confirm_id, task: r.task || task };
  build(); card.log.textContent = "";
  show("May I?", r.ask, { asking: true });
  await J.say(r.ask);
}
async function decline() {
  run.asked = null;
  show("Screen takeover", "Standing down."); hideSoon(1500);
  await J.say("Very well, sir. Hands to myself.");
}
async function begin() {
  const job = run.asked; run.asked = null;
  if (!job) return;
  const r = await J.post("/hands_go", { confirm_id: job.id, task: job.task, session: J.session }, 20000).catch(() => null);
  if (!r || r.error || r.started === false) {
    const why = (r && r.error) || "I couldn't start, sir.";
    show("Screen takeover", why); hideSoon(LINGER_MS);
    return J.say(why);
  }
  Object.assign(run, { driving: true, seen: 0, narrate: true });
  window.__handsActive = true;                          // mouth.js keeps other speech quiet meanwhile
  show("Jarvis is driving", job.task);
  await aloud("Taking over the screen now, sir.");
  follow();
}
async function follow() {
  clearTimeout(run.timer);
  if (!run.driving) return;
  let d = null;
  try { const r = await fetch("/api/hands?since=" + run.seen, { cache: "no-store" }); if (r.ok) d = await r.json(); } catch (e) { /* try again below */ }
  if (d && run.driving) {
    run.seen = d.total || run.seen;
    for (const e of d.events || []) {
      if (e.kind === "done" || e.kind === "error") return end(e.text, e.kind === "error");
      card.now.textContent = e.text;
      if (e.kind === "say") { if (run.narrate) aloud(e.text); } else note(e.text);
    }
    if (!d.active) return end("");
  }
  run.timer = setTimeout(follow, POLL_MS);
}
async function end(text, failed) {
  clearTimeout(run.timer);
  run.driving = false;
  if (text) note(text, failed);
  show(failed ? "Stopped" : "Finished", text || "All done.", { over: !failed });
  if (text) { if (J.setLastNote) J.setLastNote(text); await run.speaking; if (!run.driving) window.__handsActive = false; await J.say(text); }
  if (!run.driving) window.__handsActive = false;
  hideSoon(LINGER_MS);
}
async function stop() {
  clearTimeout(run.timer);
  run.next = "";
  await J.post("/hands_stop", {}).catch(() => null);
  if (run.driving) await end("Hands off, sir.");
}

// ---------------------------------------------------------------- voice: a route only matches while it makes sense
const when = (test) => ({ test, exec: () => null, [Symbol.match]: (q) => (test(q) ? [q] : null) });
function install() {
  const routes = (window.__jarvisRoutes = window.__jarvisRoutes || []);
  routes.unshift(
    { re: when((q) => run.driving && HUSH.test(q)), handler: (q) => { run.narrate = !/quiet|hush|silence|stop/i.test(q); return aloud(run.narrate ? "Narrating, sir." : "Silently, sir."); } },
    { re: when((q) => run.driving && STOP.test(q)), handler: stop },
    { re: when((q) => !!run.asked && YES.test(q)), handler: begin },
    { re: when((q) => !!run.asked && NO.test(q)), handler: decline });
  routes.push({ re: when((q) => taskFrom(q) !== null), handler: (q) => ask(taskFrom(q)) });
}
const wait = setInterval(() => { if (window.__jarvis) { clearInterval(wait); J = window.__jarvis; install(); } }, 150);
