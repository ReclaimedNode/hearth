// Which brain answers, in whose voice, and as whom: the pills under the orb and the orders that change them. Written for this project.
import { $, el, get, post, show, status } from "/v8/desk.js";
import { meanwhile, speak } from "/v8/mouth.js";

const tell = (line) => { show(line); return speak(line); };
const chip = $("j-brain-chip");
let menu = null;

/** "vendor/claude-fable-5-1-20260901" is "fable 5.1" */
const short = (model) => String(model || "").split("/").pop().replace(/^claude-/, "").replace(/-\d{8}$/, "").replace(/(\d)-(?=\d)/g, "$1.").replace(/-/g, " ");
/** The pill beside the state. usual: it is the one the household starts with. */
export function brainIs(model, usual) {
  chip.textContent = `◆ ${short(model)}${usual ? "" : " ⚡"}`;
  chip.title = `${model} — click to choose another brain`;
  chip.classList.toggle("other", !usual);
  const beside = () => { const w = chip.getBoundingClientRect().width; if (w) $("j-state").style.right = `${Math.ceil(w) + 46}px`; };           // the state's own pill makes room for it
  beside();
  document.fonts?.ready.then(beside);                                     // on the first look the letters are still those of another font
}
function closeMenu(e) {
  if (e?.type === "keydown" && e.key !== "Escape") return;
  if (e?.type === "click" && (menu?.contains(e.target) || chip.contains(e.target))) return;
  menu?.remove();
  menu = null;
  for (const what of ["click", "keydown"]) removeEventListener(what, closeMenu, true);
}
async function openMenu() {
  if (menu) return closeMenu();
  const shelf = await get("/api/model");
  if (!shelf) return show("I can't look at the brains just now, sir.");
  const { bottom, right, width } = chip.getBoundingClientRect(), all = shelf.shelf?.length ? shelf.shelf : (shelf.brains || []).map((name) => ({ name, label: name }));
  closeMenu();
  menu = el("div", { id: "j-brain-menu", style: { top: `${Math.round(bottom + 6)}px`, right: `${Math.round(innerWidth - right)}px`, minWidth: `${Math.max(180, Math.round(width))}px` } },
    ...all.map(({ name, label, cloud }) => el("button", { type: "button", className: name === shelf.brain ? "on" : "", textContent: `${name === shelf.brain ? "●" : "○"} ${label}${label === name ? "" : `  (${name})`}${cloud === undefined ? "" : cloud ? " · cloud, paid" : " · local"}`,
      onclick: () => { closeMenu(); if (name !== shelf.brain) useBrain(name); } })));
  document.body.append(menu);
  for (const what of ["click", "keydown"]) addEventListener(what, closeMenu, true);
  return undefined;
}
chip.addEventListener("click", openMenu);

/** An order and its answer: what the server says is shown and said. */
async function change(path, body, doing, ms, more = () => {}) {
  status(doing);
  const d = await meanwhile(post(path, body, ms), "think", 1200).finally(() => status());
  if (!d.error) more(d);
  return tell(d.error || d.answer || "Done, sir.");
}
export const useBrain = (name) => change("/model", { model: name }, "● changing the brain…", 60000, (d) => brainIs(d.model, d.default));
export const useVoice = (name) => change("/voice", { voice: name }, "● changing the voice…", 30000);           // the answer is the first line in the new one
export const turnDial = (name, value) => change("/persona", { dial: { name, value } }, "", 30000);
export const playAs = (name) => change("/persona", { skin: name }, "● getting into character…", 45000, (d) => characterIs(d.label, d.skin));
export const speakFreely = () => post("/persona", { candid: 2 }, 15000).catch(() => {});

export async function listBrains() {
  const d = await get("/api/model");
  return tell(d ? `I'm thinking with ${String(d.model).replace(/^claude-/, "")}, sir. I can also use: ${(d.brains || []).join(", ")}.` : "I can't look at the brains just now, sir.");
}
export async function listVoices() {
  const d = await get("/api/voice"), all = d?.voices || [], most = 12;
  return tell(all.length ? `This is ${d.name === "default" ? "my usual voice" : d.name}, sir. I also have: ${all.slice(0, most).join(", ")}${all.length > most ? `, and ${all.length - most} more` : ""}.`
    : "I have no other voices, sir. They are set up on the server.");
}
export const whichEngine = () => tell("There is only one way to talk with me live, sir, and it stays in this house: press 📡, or say my name.");

/** The character it plays, if it isn't itself. */
export function characterIs(label, name) {
  $("j-skin-chip")?.remove();
  if (name && name !== "jarvis") $("j-brain").append(el("span", { id: "j-skin-chip", textContent: `🎭 ${label}` }));
}
export async function start() {
  const [brain, who] = await Promise.all([get("/api/model"), get("/api/persona")]);         // only a look: whatever was chosen stays chosen when the page is loaded again
  if (brain) brainIs(brain.model, brain.default);
  if (who) characterIs(who.label, who.skin);
}
