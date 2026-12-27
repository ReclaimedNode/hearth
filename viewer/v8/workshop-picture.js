// The finished picture of a build: the live 3D model is the draft, and one clean view of it goes to the picture engine and comes back
// as a studio photograph (of a design) or as a paper miniature (of a floor plan). Written for this project.
//
//   a photograph   is taken when it is asked for, of exactly what is on the stage. After a change it is out of date, and stays so until asked again.
//   a miniature    belongs to the plan and not to the view: it is made by itself when the plan is finished, and again after every change.
// It fades in over the model it was made from. Touching the model puts it away: nobody's hands are ever covered by a picture.
//
// The server makes it (POST .../render) and says in every poll how far the newest one is: { n, status, url, error, stale }.
import { el } from "/v8/workshop-shelf.js";

const KINDS = {
  photo: { tab: "Photo", making: "Taking the photograph", settle: 1250, view: { asis: true },
    begun: ["I'll photograph it, sir. That takes about a minute.", "Into the studio with it, sir. Give me a minute."], meanwhile: ["Setting the lights, sir.", "One more exposure, sir.", "Wiping off a fingerprint, sir.", "It's developing, sir."],
    first: ["Here is the photograph, sir.", "Fresh from the studio, sir."], next: ["Photographed again, sir.", "A new one, sir."], waiting: "The photograph is done, sir. Say \"show me the photo\" when you want it.",
    here: "The photograph, sir.", already: "You're looking at the photograph, sir." },
  mini: { tab: "Miniature", making: "Making the miniature", settle: 1750, view: { az: 0, el: 58 },
    begun: ["I'll make the miniature, sir. That takes about a minute.", "Paper and glue, sir. Give me a minute."], meanwhile: ["Cutting the walls out, sir.", "The glue has to dry, sir.", "I'm putting the furniture in, sir.", "The last bits of card, sir."],
    first: ["And here is the miniature, sir.", "The miniature, sir, all paper and patience."], next: ["The miniature matches again, sir.", "I've changed the miniature too, sir."], waiting: "The miniature is done, sir. Say \"show me the miniature\" when you want it.",
    here: "The miniature, sir.", already: "You're looking at the miniature, sir." },
};
const one = (lines) => lines[Math.floor(Math.random() * lines.length)];
const later = (ms) => new Promise((ok) => setTimeout(ok, ms));

export class Picture {
  /** desk: { say(line), status(text), working(kind or null) }. stage: { kind, built, host, root, open }, fable.js's own object. */
  constructor(stage, desk) {
    this.stage = stage; this.desk = desk;
    this.made = null;                                 // the newest finished one: { url, stale }
    this.order = null;                                // the one being made: { asked, n } (n: the server's number for it)
    this.on = false; this.begun = false; this.seen = false; this.touched = false; this.noKey = false; this.loading = ""; this.timer = 0;
  }
  get kind() { return { plan: "mini", bench: "photo", studio: "photo" }[this.stage.kind] || null; }
  get words() { return KINDS[this.kind || "photo"]; }
  get possible() { return !!this.kind && this.stage.built; }
  get current() { return !!this.made && !this.made.stale && !this.order; }

  /** Somebody asked ("photograph it", "show me the miniature", "another one"). want: { see, again } from workshop-words.js. */
  ask({ see, again }) {
    if (this.current && !again) {
      if (this.on) return this.desk.say(this.words.already);
      // the one there is will do when it was only asked to be shown. A design may have been turned since, so "photograph it" is a new one
      if (see || this.kind === "mini") { this.show(true); return this.desk.say(this.words.here); }
    }
    return this.make(true);
  }

  async make(asked) {
    if (!this.possible) return;
    if (this.order) { if (asked) { this.order.asked = true; this.desk.say("I'm already on it, sir."); } return; }
    if (this.noKey) { if (asked) this.desk.say("For that I need an OpenAI key in the settings, sir."); return; }
    this.begun = true;
    this.hide();                                      // it is taken of the live model, so that has to be in front
    const order = this.order = { asked, n: null }, words = this.words;
    this.touched = false; this.draw();
    const shot = await this.stage.host.beauty(words.view);
    if (this.order !== order) return;                 // a change came in between: this view is of the old model
    const r = shot?.image ? await this.stage.host.render(shot.image, { apart: !!shot.apart }) : { error: "I couldn't get a clean view of the model, sir." };
    if (this.order !== order) return;
    if (!r || r.error) {
      this.order = null; this.noKey ||= !!r?.nokey; this.draw();
      if (order.asked) this.desk.say(r?.error || "The picture didn't work out, sir.");
      return;
    }
    order.n = r.n;
    this.desk.status(`● ${words.making.toLowerCase()}…`);
    if (order.asked) { this.desk.working("picture"); this.desk.say(one(words.begun)); }
  }

  /** What the server says about the newest picture, several times a second. */
  news(r) {
    if (!r || !this.kind) return;
    this.begun = true;
    const mine = !!this.order && r.n === this.order.n;
    if (this.order && !mine) return;                  // an older one, while a new one is being made
    if (r.status === "failed" && mine) {
      const { asked } = this.order;
      this.finish();
      if (asked) this.desk.say(r.error || "The picture didn't work out, sir.");
    }
    if (r.status !== "ready" || !r.url) return;
    if (this.made?.url === r.url) { this.made.stale ||= !!r.stale; return; }
    if (this.loading === r.url) return;
    this.loading = r.url;
    const image = new Image(), order = this.order;
    image.onload = () => {
      this.loading = "";
      if (!this.stage.open || this.order !== order) return;
      this.made = { url: r.url, stale: !!r.stale };
      this.parts.image.src = r.url;
      if (order) { this.finish(); this.reveal(order.asked); }
      this.draw();
    };
    image.onerror = () => { this.loading = ""; if (order && this.order === order) this.finish(); };
    image.src = r.url;
  }
  finish() { this.order = null; this.desk.working(null); this.desk.status(""); this.draw(); }

  async reveal(asked) {
    if (!asked && this.touched) return this.desk.say(this.words.waiting);      // busy with the model: only say that it is there
    const { made } = this, words = this.words;
    this.aim();                                       // the live camera goes to where the picture was taken, and then the one becomes the other
    await later(words.settle);
    if (!this.stage.open || this.made !== made || made.stale) return;
    const first = !this.seen;
    this.show(true, true);
    this.desk.say(one(first ? words.first : words.next));
  }

  aim() { this.stage.host.cmd("beautyView", this.words.view); }
  show(on, aimed = false) {
    if (on && !this.made) return;
    if (on) { if (!aimed) this.aim(); this.touched = false; this.seen = true; }
    this.on = on;
    this.parts.sheet.classList.toggle("on", on);
    this.draw();
  }
  hide() { if (this.on) this.show(false); }

  /** The model was touched, turned, pulled apart: the picture steps aside. */
  aside() { this.touched = true; this.hide(); }
  /** The model is being changed: a picture under way would show the old one, and so does the one there is. */
  outdated() {
    clearTimeout(this.timer);
    this.aside();
    if (this.made) this.made.stale = true;
    if (this.order) this.finish(); else this.draw();
  }
  /** The model is finished, or finished again. */
  renew(ms) {
    if (this.kind !== "mini" || this.noKey) return;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => { if (this.stage.open) this.make(false); }, ms);
  }

  async save() {
    if (!this.made) return this.desk.say("There's no picture to save yet, sir.");
    const r = await this.stage.host.saveRender();
    if (r?.ok && r.url) window.__kgDownload?.(r.url, r.name);
    return this.desk.say(r?.ok ? `Saved, sir. It is in ${r.spoken}.` : r?.error || "I couldn't save it, sir.");
  }

  // ---- on the stage
  get parts() { return this._parts ||= this.build(); }
  build() {
    const image = el("img", { alt: "" }), sheet = el("div", { id: "wk-picture" }, image), button = (text, onclick) => el("button", { type: "button", onclick }, text);
    let from = null;                                  // dragging the picture as if to turn it brings the model back under the hand
    sheet.onpointerdown = (e) => { from = e; };
    sheet.onpointerup = () => { from = null; };
    sheet.onpointermove = (e) => { if (from && Math.hypot(e.clientX - from.clientX, e.clientY - from.clientY) > 10) { from = null; this.aside(); } };
    const p = { image, sheet, model: button("3D model", () => this.aside()), picture: button("", () => (this.current ? this.show(true) : this.make(true))), keep: button("Save picture", () => this.save()), making: el("span.making", { role: "status" }) };
    p.bar = el("div", { id: "wk-picture-bar" }, p.model, p.picture, p.keep, p.making);
    this.stage.root.append(sheet, p.bar);
    return p;
  }
  draw() {
    if (!this.made && !this.order && !this._parts) return;
    const p = this.parts;
    p.bar.classList.toggle("on", !!this.kind && !!(this.made || this.order));
    p.model.classList.toggle("on", !this.on); p.picture.classList.toggle("on", this.on);
    p.picture.textContent = this.words.tab; p.picture.disabled = !this.made && !!this.order;
    p.keep.disabled = !this.made; p.making.textContent = this.order ? this.words.making : "";
  }
  close() { clearTimeout(this.timer); this.order = null; }
}

export const LOOK = `
#wk-picture { position: absolute; inset: 0; z-index: 2; overflow: hidden; background: #0b0d10; opacity: 0; pointer-events: none; transition: opacity 1.1s; }
#wk-picture.on { opacity: 1; pointer-events: auto; }
#wk-picture img { width: 100%; height: 100%; object-fit: cover; transform: scale(.965); transform-origin: 50% 55%; }
#wk-picture.on img { animation: wk-arrive 1.3s cubic-bezier(.2, .7, .2, 1) both, wk-drift 26s 1.3s ease-in-out infinite alternate; }
@keyframes wk-arrive { to { transform: scale(1.015); } }
@keyframes wk-drift { from { transform: scale(1.015); } to { transform: scale(1.085) translate(-.6%, -.8%); } }
#wk-picture-bar { position: absolute; left: 50%; top: 20px; transform: translateX(-50%); z-index: 3; display: none; align-items: center; gap: 4px; padding: 5px; border-radius: 12px; background: #12161a; box-shadow: 0 12px 34px #00000073; font-size: 14px; font-weight: 600; line-height: 1; white-space: nowrap; }
#wk-picture-bar.on { display: flex; }
#wk-picture-bar button { padding: 10px 14px; border: 0; border-radius: 8px; background: none; color: #c9cfd4; font: inherit; cursor: pointer; }
#wk-picture-bar button:hover:enabled { background: #1d2328; color: #fff; }
#wk-picture-bar button.on { background: #34d399; color: #06281c; }
#wk-picture-bar button:disabled { opacity: .45; cursor: default; }
#wk-picture-bar .making { display: flex; align-items: center; gap: 9px; padding: 0 12px 0 8px; color: #dfe3e6; font-weight: 500; }
#wk-picture-bar .making:empty { display: none; }
#wk-picture-bar .making::before { content: ""; width: 12px; height: 12px; border: 2px solid #34d399; border-right-color: transparent; border-radius: 50%; animation: wk-turn .8s linear infinite; }
@keyframes wk-turn { to { transform: rotate(1turn); } }
@media (max-width: 760px) { #wk-picture-bar { top: 70px; flex-wrap: wrap; justify-content: center; width: max-content; max-width: 290px; font-size: 13px; } #wk-picture-bar .making { padding: 6px 0 8px; } #wk-picture-bar button { padding: 9px 10px; } }
@media (prefers-reduced-motion: reduce) { #wk-picture.on img { animation: none; transform: scale(1.015); } }
`;
