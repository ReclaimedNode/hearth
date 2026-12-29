// The shelf: every build made so far, to bring back with a click or a sentence. Written for this project.
//   GET /fable/shelf -> { builds: [{ id, title, kind, stage, parts, at, shot, names, pin }] }     the server keeps them; this only shows them
//   a "Saved builds" button on the stage, the newest four on the empty bench, and the whole shelf in a panel over everything
// shot: the build has a small picture. One without gets it the next time it stands on the stage for a while (picture()).

export function el(what, props, ...inside) {          // el("div.card", { title }, "text", child): text is only ever set as text
  const [tag, ...classes] = what.split("."), e = Object.assign(document.createElement(tag), props);
  if (classes.length) e.className = classes.join(" ");
  e.append(...inside.filter((x) => x || x === 0));
  return e;
}
const FRESH = 3000;                                   // ms the list may be used again without asking

export class Shelf {
  /** choose(build): somebody clicked one. */
  constructor(choose) { this.choose = choose; this.builds = []; this.at = -Infinity; this.panel = null; }

  async load(now = false) {
    if (!now && performance.now() - this.at < FRESH) return this.builds;
    try {
      const { builds, doing } = await (await fetch("/fable/shelf", { cache: "no-store" })).json();
      if (Array.isArray(builds)) { this.builds = builds; this.doing = doing; this.at = performance.now(); }
    } catch { /* the hub is restarting: what we know already will do */ }
    return this.builds;
  }

  /** What to call it aloud. */
  spoken(build) { return build.names?.[0] || String(build.title).toLowerCase(); }

  card(build) {
    const small = build.parts ? `${build.parts} part${build.parts === 1 ? "" : "s"}` : "", view = el("span.view");
    if (build.shot) view.style.backgroundImage = `url("/fable/world/${encodeURIComponent(build.id)}/shot?t=${Math.round(build.at || 0)}")`;
    const open = el("button.wk-build", { type: "button", title: `Say “pull up the ${this.spoken(build)}”`, onclick: () => this.choose(build) }, view, el("strong", {}, build.title), el("small", {}, small));
    const bin = el("button.wk-bin", { type: "button", title: `Delete “${build.title}”` }, "Delete");
    let sure = 0;                                       // the first click asks, the second one does it
    const ask = (on) => { clearTimeout(sure); sure = on ? setTimeout(() => ask(false), 4000) : 0; bin.textContent = on ? "Delete for good?" : "Delete"; bin.classList.toggle("sure", on); };
    bin.onclick = async () => {
      if (!sure) return ask(true);
      ask(false); bin.disabled = true;
      if (await this.remove(build)) return this.changed?.();
      bin.disabled = false; bin.textContent = "That didn't work";
    };
    const keep = el("div.wk-kept", {}, open, bin);
    return keep;
  }

  /** Throw a build away. -> did it work */
  async remove(build) {
    try {
      const r = await fetch(`/fable/world/${encodeURIComponent(build.id)}/delete`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      if (!(await r.json()).ok) return false;
    } catch { return false; }
    this.builds = this.builds.filter((b) => b.id !== build.id); this.at = -Infinity;
    return true;
  }

  show() {
    if (this.panel) return;
    const grid = el("div.builds"), close = el("button.wk-light", { type: "button", onclick: () => this.hide() }, "Close");
    const panel = this.panel = el("div", { id: "wk-shelf", role: "dialog", ariaLabel: "Saved builds" },
      el("div.sheet", {}, el("header", {}, el("h2", {}, "Saved builds"), el("p", {}, "Click one, or say “pull up the ...” with a word of its name."), close), grid));
    const fill = (builds) => grid.replaceChildren(...(builds.length ? builds.map((b) => this.card(b)) : ["Nothing here yet. Whatever I build for you is kept here."]));
    panel.onclick = (e) => { if (e.target === panel) this.hide(); };
    document.body.append(panel);
    this.changed = () => fill(this.builds);
    fill(this.builds); this.load(true).then(fill);
    requestAnimationFrame(() => panel.classList.add("on"));
    close.focus({ preventScroll: true });
  }
  hide() {
    const panel = this.panel;
    if (!panel) return false;
    this.panel = null; panel.classList.remove("on");
    setTimeout(() => panel.remove(), 240);
    return true;
  }

  button() { return el("button", { id: "wk-shelf-open", type: "button", onclick: () => this.show() }, "Saved builds"); }

  /** The newest few, for the card of the empty bench. */
  async strip(into) {
    const builds = await this.load(true);
    if (!builds.length || !into.isConnected) return;
    into.append(el("div.saved", {}, el("p.head", {}, "Saved builds", el("button.wk-link", { type: "button", onclick: () => this.show() }, `See all ${builds.length}`)),
      el("div.builds", {}, ...builds.slice(0, 4).map((b) => this.card(b)))));
  }

  /** Quietly take the small picture of the build on the stage, if it has none. */
  async picture(id, host) {
    const build = this.builds.find((b) => b.id === id);
    if (build?.shot) return;
    const r = await host.thumb(960);
    if (r?.ok === false || r?.error) return;
    if (build) build.shot = true;
    this.at = -Infinity;
  }
}

export const LOOK = `
#wk-shelf-open { position: absolute; right: 318px; top: 20px; z-index: 3; padding: 10px 14px; border: 0; border-radius: 9px; background: #1b2127; color: #f3f1ea; font-family: inherit; font-size: 13.5px; font-weight: 600; line-height: 1; cursor: pointer; box-shadow: 0 8px 24px #0006; }
#wk-shelf-open:hover { background: #262e36; }
#wk-shelf { position: fixed; inset: 0; z-index: 64; display: grid; place-items: center; background: #06080a9e; opacity: 0; pointer-events: none; transition: opacity .22s; color: #f3f1ea; font: 14px/1.4 -apple-system, "Segoe UI", sans-serif; }
#wk-shelf.on { opacity: 1; pointer-events: auto; }
#wk-shelf .sheet { box-sizing: border-box; width: min(1040px, 100vw - 32px); max-height: calc(100vh - 64px); overflow: auto; padding: 22px 24px 24px; border-radius: 18px; background: #12161a; box-shadow: 0 24px 70px #0009; scrollbar-color: #2c343b transparent; }
#wk-shelf header { display: grid; grid-template-columns: auto 1fr auto; align-items: baseline; gap: 14px; margin-bottom: 16px; }
#wk-shelf h2 { margin: 0; font-size: 21px; font-weight: 650; }
#wk-shelf header p { margin: 0; color: #a9b0b6; }
#wk-shelf .builds { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(226px, 100%), 1fr)); gap: 14px; }
.wk-light { padding: 10px 14px; border: 0; border-radius: 9px; background: #f3f1ea; color: #111418; font: 600 13.5px/1 -apple-system, "Segoe UI", sans-serif; cursor: pointer; }
.wk-light:hover { background: #fff; }
.wk-kept { position: relative; min-width: 0; display: grid; }
.wk-bin { position: absolute; right: 8px; top: 8px; padding: 6px 10px; border: 0; border-radius: 8px; background: #06080acc; color: #d5dade; font: 600 12px/1.2 -apple-system, "Segoe UI", sans-serif; cursor: pointer; }
.wk-bin:hover, .wk-bin.sure { background: #b3261e; color: #fff; }
.wk-bin:focus-visible { outline: 2px solid #34d399; outline-offset: 2px; }
.wk-build { min-width: 0; display: grid; padding: 0; border: 0; border-radius: 12px; overflow: hidden; background: #1a2026; color: inherit; font: inherit; text-align: left; cursor: pointer; transition: transform .15s, background .15s; }
.wk-build:hover { background: #222a32; transform: translateY(-2px); }
.wk-build:focus-visible, .wk-light:focus-visible { outline: 2px solid #34d399; outline-offset: 2px; }
.wk-build .view { aspect-ratio: 16 / 9; background: linear-gradient(135deg, #141a20, #0d1014) center / cover no-repeat; }
.wk-build strong, .wk-build small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wk-build strong { padding: 10px 12px 2px; font-weight: 600; }
.wk-build small { padding: 0 12px 11px; color: #98a1a8; }
@media (max-width: 760px) { #wk-shelf-open { right: 104px; } #wk-shelf .sheet { padding: 16px; } #wk-shelf header { grid-template-columns: 1fr auto; } #wk-shelf header p { grid-row: 2; grid-column: 1 / -1; } }
`;
