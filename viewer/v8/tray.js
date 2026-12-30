// What goes on in the background: small cards in the corner, for simulations, parts and films that are still being made while one does something else. Written for this project.
//   carry({ kind, seg, id, title, name, open })    kind: the address on the server ("lab"), seg: its word for one ("sim"), name: what one calls it ("simulation"), open: shows it
import { hear, phrases } from "/v8/phrases.js";
import { el } from "/v8/workshop-shelf.js";

const later = (ms) => new Promise((ok) => setTimeout(ok, ms)), jobs = new Map(), text = (v, most) => String(v ?? "").slice(0, most);
const { only } = phrases({ it: "it|this|that" });
const say = (line) => window.__jarvis?.say(line);
/** The corner itself. The Camera puts its card here too. */
export function corner() {
  let box = document.getElementById("j-tray");
  if (!box) { box = el("div", { id: "j-tray" }); document.head.append(el("style", {}, LOOK)); document.body.append(box); }
  return box;
}
/** null: nobody answers, also when a family's front door says so for the hub behind it (502). */
const ask = (j, what, body) => fetch(`/${j.kind}/${j.seg}/${j.id}${what}`, { cache: "no-store", signal: AbortSignal.timeout(20000), ...(body && { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }) }).then((r) => { if (r.status === 502) throw new Error("away"); return r.json(); }).catch(() => null);
export async function carry(job) {
  const key = `${job.kind}/${job.id}`;
  if (jobs.has(key)) return;
  const j = { ...job, ready: false, began: performance.now(), root: el("aside.carried", { role: "status" }) };
  jobs.set(key, j); corner().append(j.root); draw(j);
  while (jobs.get(key) === j) {
    const d = await ask(j, "");
    if (jobs.get(key) !== j) return;
    if (d?.error && !d.status) { drop(j); say(`Hearth was restarted before the ${j.name} was finished, sir. Ask me again, and I'll begin anew.`); return; }
    j.lost = d ? 0 : j.lost || performance.now();
    if (!d) draw(j);
    if (d) {
      j.title = d.title || j.title;
      if (d.status === "error" || d.status === "pass") { drop(j); say(d.message || `The ${j.name} didn't come off, sir.`); return; }
      if (d.status === "live" && !d.draft) { j.ready = true; draw(j); say(`Your ${j.name} is ready, sir: ${text(j.title, 60)}. Say “open it” when you like.`); return; }
      j.secs = d.thinking || d.secs; draw(j);
    }
    await later(1500);
  }
}
const drop = (j) => { jobs.delete(`${j.kind}/${j.id}`); j.root.remove(); };
const show = (j) => { drop(j); j.open(j.id, j.title); };
/** It is on the stage again: no card for it. */
export const taken = (kind, id) => { const j = jobs.get(`${kind}/${id}`); if (j) drop(j); };
function draw(j) {
  const s = Math.floor(j.secs || 0), button = (label, act) => el("button", { type: "button", onclick: act }, label);
  j.root.classList.toggle("ready", j.ready);
  j.root.replaceChildren(el("b", {}, text(j.title, 60) || `A ${j.name}`), el("small", {}, j.ready ? "Ready" : j.lost && performance.now() - j.lost > (window.__lostAfter || 15000) ? "Waiting for Hearth…" : `In the background, ${s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`}`),
    el("div", {}, button(j.ready ? "Open" : "Look", () => show(j)), button(j.ready ? "Later" : "Cancel", () => { drop(j); if (!j.ready) ask(j, "/stop", true); })));
}
const LOOK = `
#j-tray { position: fixed; z-index: 61; right: 22px; bottom: 96px; display: flex; flex-direction: column; gap: 10px; width: 268px; pointer-events: none; font: 14px/1.45 -apple-system, "Segoe UI", sans-serif; } #j-tray > * { pointer-events: auto; }
#j-tray .carried { padding: 12px 15px; border-radius: 14px; background: #0f1215f2; color: #f3f1ea; box-shadow: 0 12px 34px #0008; } #j-tray .carried b { display: block; font-size: 15.5px; font-weight: 640; } #j-tray .carried small { color: #a9b0b6; font-size: 13px; font-variant-numeric: tabular-nums; } #j-tray .ready small { color: #7fe3bd; }
#j-tray .carried div { display: flex; gap: 7px; margin-top: 9px; } #j-tray .carried button { padding: 7px 12px; border: 0; border-radius: 7px; background: #2a323a; color: #f3f1ea; font: 600 12.5px/1 inherit; cursor: pointer; } #j-tray .carried button:hover { background: #3a454e; } #j-tray .ready button:first-child { background: #34d399; color: #06281c; } #j-tray button:focus-visible { outline: 2px solid #34d399; outline-offset: 2px; }
@media (max-width: 760px) { #j-tray { left: 12px; right: 12px; width: auto; bottom: 84px; } }
`;
/** Said while something is being made on a stage: it goes on by itself. */
export const inBackground = only("(put|move|send|do|make|finish|run) <it> (in|into|to) the background", "(go on|carry on|continue|keep working|work) (on <it>)? in the background", "in the background (please)?", "let me (do|see) something else (meanwhile)?");
const READY = only("(open|show me|show) <it>", "let me see <it>?");
const ready = () => [...jobs.values()].reverse().find((j) => j.ready), test = (q) => !!ready() && !!READY(hear(String(q)));
(window.__jarvisRoutes ||= []).unshift({ name: "tray:open", re: { test, exec: () => null, [Symbol.match]: (q) => (test(q) ? [q] : null) }, handler: async () => show(ready()) });
window.__tray = { carry, get jobs() { return [...jobs.values()]; } };
