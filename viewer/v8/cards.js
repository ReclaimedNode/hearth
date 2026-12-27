// The cards at the side: the page's own little list of tasks, and what came in while nobody asked (a call that is over, a reminder, something to approve). Now and then
// the server is asked whether something is new, a reminder is due, or it is time for the morning briefing. Written for this project.
// layout.js counts the .jt and .jc to know whether there is anything to show on a small screen.
import { $, el, get, now, post, show, status } from "/v8/desk.js";
import { speak } from "/v8/mouth.js";

const SHOWN = 8, SIGN = { notify: "•", ask: "?", approve: "✓" };
let done = () => {}, brief = async () => {};                              // talk.js: a job that kept the floor is over; doings.js: the briefing
export const connect = (how) => { ({ done, brief } = how); };

/** Something that needs the floor for itself: nothing else is begun until it is over, and what was asked meanwhile comes next. */
async function floor(job) {
  now.busy = true;
  try { await job(); } finally { done(); }
}

// ---------------------------------------------------------------- tasks
export function showTasks(tasks = []) {
  $("j-tasks").style.display = tasks.length ? "block" : "none";
  $("j-tasks-list").replaceChildren(...tasks.map((task, index) => el("div", { className: "jt" },
    el("button", { type: "button", className: "jt-c", title: "Done", ariaLabel: `Done: ${task.text}`, textContent: "○", onclick: () => post("/task_done", { index }).then((d) => showTasks(d.tasks)) }),
    el("span", { textContent: task.text }))));
}
export const tasks = () => post("/tasks").then((d) => { showTasks(d.tasks); return d.tasks || []; });

// ---------------------------------------------------------------- what came in
export const openCards = (cards) => (cards || []).filter((c) => !["dismissed", "done"].includes(c.status));
export function showCards(cards) {
  const open = openCards(cards), count = $("j-inbox-n");
  $("j-inbox").style.display = open.length ? "block" : "none";
  count.textContent = open.length;
  $("j-inbox-list").replaceChildren(...open.slice(0, SHOWN).map(card));
}
function card(c) {
  const away = (words) => el("button", { type: "button", className: "jc-x", textContent: words, onclick: () => post("/inbox_dismiss", { id: c.id }).then((d) => showCards(d.cards)) });
  const yes = () => el("button", { type: "button", className: "jc-do", textContent: "Do it", onclick() {
    if (now.busy) return;
    this.disabled = true;
    status("● doing it…");
    floor(async () => {
      const d = await post("/inbox_act", { id: c.id }, 240000).finally(() => status());
      showCards(d.cards);
      if (d.answer) { show(d.answer); await speak(d.answer); }
    }).catch((e) => status(`error: ${e.message}`));
  } });
  return el("div", { className: `jc${c.priority === "high" ? " jc-hi" : ""}` },
    el("b", { textContent: `${SIGN[c.type] || SIGN.notify} ${c.title}` }),
    c.body && el("p", { textContent: c.body }),
    c.type === "approve" && c.action && el("p", { className: "jc-will", textContent: `▶ this will be done: ${String(c.action).slice(0, 300)}` }),          // nobody approves what they can't see
    el("div", { className: "jc-a" }, ...(c.type === "approve" ? [yes(), away("No")] : [away("Got it")])));
}
/** Look for new ones, and read out the one that wants to be heard. */
export async function cards() {
  const d = await get("/api/inbox");
  if (!d) return;
  showCards(d.cards);
  const c = (d.cards || []).find((x) => x.speak);
  if (!c || now.busy) return;
  await floor(async () => {
    const line = [c.title, c.body].filter(Boolean).join(". ");
    show(line);
    try { await speak(line); } finally { await post("/inbox_ack", { id: c.id }).catch(() => {}); }
  });
}

// ---------------------------------------------------------------- reminders and the morning briefing
const LONGEST = 600000;                                                   // ms: that long a briefing waits for somebody who looks elsewhere (eyes.js), then it comes anyway
let since = 0, looking = false;
const bell = (on) => { $("j-bell").dataset.on = on ? "1" : ""; };
function lookingAway() {
  const eyes = window.__eyes;
  if (!eyes?.on || eyes.looking) since = 0; else since ||= Date.now();
  if (since && Date.now() - since > LONGEST) since = 0;
  return since > 0;
}
export async function whatIsDue() {
  if (looking) return;                                                    // the eyes ask too, between two rounds: a reminder comes once
  looking = true;
  try {
    const p = await get("/api/proactive");
    if (p) bell(p.enabled);
    if (p?.enabled && p.due && !now.busy && !now.waiting && !lookingAway()) await floor(async () => { await brief(); await post("/proactive_ack"); });
    const { tasks: all = [] } = await post("/tasks");
    for (const task of all.filter((t) => t.due && !t.reminded && t.due <= Date.now() / 1000)) {
      await post("/task_reminded", { ts: task.ts });
      showCards((await post("/inbox_add", { type: "ask", title: "⏰ It's time, sir", body: task.text, source: "reminder", priority: "high" })).cards);
      if (now.busy || now.speaking) continue;                             // the card is there
      const line = `A reminder, sir: ${task.text}.`;
      show(line); speak(line);
    }
  } catch { /* the server is away: next time */ } finally { looking = false; }
}
export async function briefings(on) {
  const p = await post("/proactive", { enabled: on, time: "08:00" });
  bell(p.enabled);
  const line = p.enabled ? `I'll have a briefing for you every morning at ${p.time}, sir.` : "No more morning briefings, sir.";
  show(line);
  await speak(line);
}
$("j-bell").addEventListener("click", () => { if (!now.busy) briefings(!$("j-bell").dataset.on); });

export function start() {
  tasks().catch(() => {});
  whatIsDue(); setInterval(whatIsDue, 60000);
  cards(); setInterval(cards, 30000);
}
