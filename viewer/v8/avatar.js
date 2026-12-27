// What stands in the place of the orb: the orb itself (orb.js), a cube of glass with a face on every side, or just the face. Written for this project.
//
// The face is a short film that this person picked (faces.js). It is painted onto a canvas picture by picture, and while Jarvis speaks the mouth is painted open as far as the
// voice is loud. three.js puts that canvas onto flat panels: four around a slowly turning cube, or one that looks at you.
//
//   avatar.choose("orb" | "cube" | "portrait")   somebody asked for it: kept in this browser, and for this person on every device (faces.js)
//   avatar.takeSeat(), leaveSeat()               while the camera is open you are looked at by a face; afterwards everything is as it was
//   avatar.allow(false)                          "hide your face": only ever the orb
//   avatar.smile()                               a moment of light

const CHOICE = "jarvis-avatar", ALLOWED = "jarvis-face";                                  // in localStorage
const stored = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
const store = (key, value) => { try { localStorage.setItem(key, value); } catch { /* a private window */ } };
const speak = (line) => { try { window.__jarvis?.voice?.(line); } catch { /* busy */ } };
const known = (mode) => ({ cube: "cube", face: "cube", portrait: "portrait" })[mode] || "orb";      // "face" was the cube once, and may still be stored
const el = (tag, props, ...inside) => { const e = Object.assign(document.createElement(tag), props); e.append(...inside); return e; };

/* ---------------------------------------------------------------- the picture of the face */
/** Opens the mouth of the face in the film: the lower lip and chin come down, the upper lip lifts a little, and it is dark between them.
 *  Drawn from the film itself, so it is the same face; the edges fade out so that no seam shows. open: 0 (shut) to 1. */
let lipA = null, lipB = null;
function mouthOpen(cx, src, bw, bh, mouth, open){
  if (!lipA){ lipA = document.createElement('canvas'); lipB = document.createElement('canvas'); }
  const mx = mouth.x * bw, my = mouth.y * bh, half = mouth.rx * bw * 1.05;          // half the width of the mouth
  const drop = open * bh * mouth.ry * .62, lift = drop * .22;
  const W = Math.ceil(half * 3.4), up = Math.ceil(bh * .035), down = Math.ceil(bh * .15), H = up + down, x0 = Math.round(mx - W / 2), y0 = Math.round(my - up);
  for (const c of [lipA, lipB]) if (c.width !== W || c.height !== H){ c.width = W; c.height = H; }
  const a = lipA.getContext('2d'), b = lipB.getContext('2d');
  a.globalCompositeOperation = 'source-over'; a.clearRect(0, 0, W, H);
  // how far each column opens: most in the middle, nothing at the corners
  const step = 1;                                                                    // one column at a time: wider steps showed as teeth on the bright faces
  for (let x = 0; x < W; x += step){
    const u = Math.abs((x + step / 2 - W / 2) / half), o = u >= 1 ? 0 : Math.pow(1 - u * u, .8), jaw = Math.max(0, 1 - Math.pow(Math.abs((x - W / 2) / (W / 2)), 2.2));
    const d = drop * Math.max(o, 0), l = lift * o, chin = drop * .55 * jaw * (o > 0 ? 1 : .6);
    // above the line between the lips: lifted, fading to nothing at the top
    a.drawImage(src, x0 + x, y0, step, up, x, 0, step, up - l);
    // below it: down by d at the lip, by less and less towards the chin
    const lip = Math.round(down * .42);
    a.drawImage(src, x0 + x, my, step, lip, x, up + d, step, lip - d + Math.max(chin, d * .5));
    const at = up + lip + Math.max(chin, d * .5);
    a.drawImage(src, x0 + x, my + lip, step, down - lip, x, at, step, H - at);
    if (d + l > .5){                                                                 // inside the mouth
      const g = a.createLinearGradient(0, up - l, 0, up + d);
      g.addColorStop(0, 'rgba(4,3,14,.88)'); g.addColorStop(.7, 'rgba(8,5,24,.8)'); g.addColorStop(1, 'rgba(20,12,44,.6)');
      a.fillStyle = g; a.fillRect(x, up - l, step, d + l);
    }
  }
  // fade the patch into the film
  b.globalCompositeOperation = 'source-over'; b.clearRect(0, 0, W, H); b.drawImage(lipA, 0, 0);
  b.globalCompositeOperation = 'destination-in';
  let g = b.createLinearGradient(0, 0, W, 0); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(.16, '#000'); g.addColorStop(.84, '#000'); g.addColorStop(1, 'rgba(0,0,0,0)');
  b.fillStyle = g; b.fillRect(0, 0, W, H);
  g = b.createLinearGradient(0, 0, 0, H); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(.1, '#000'); g.addColorStop(.72, '#000'); g.addColorStop(1, 'rgba(0,0,0,0)');
  b.fillStyle = g; b.fillRect(0, 0, W, H);
  cx.drawImage(lipB, x0, y0);
}

/** The film with a mouth that speaks, on one canvas. */
class Portrait {
  constructor(media) {
    const { video, still } = media;
    this.canvas = el("canvas", { width: video?.videoWidth || still?.width || 540, height: video?.videoHeight || still?.height || 720 });
    this.loud = 0;
    this.use(media);
  }
  /** Another face. The canvas keeps its size: the graphics chip has set the room for it aside. */
  use({ video, still, anchors }) { this.video?.pause(); Object.assign(this, { video, still, mouth: anchors.mouth }); }
  roll(on) { if (on) this.video?.play().catch(() => {}); else this.video?.pause(); }
  /** ms: the time, voice: how loud it is, 0 to 1. -> whether there was anything to paint */
  paint(ms, voice) {
    const { canvas: { width: w, height: h }, video, mouth } = this, picture = video?.readyState >= 2 ? video : this.still, g = this.canvas.getContext("2d");
    this.loud += (Math.min(1, voice * 1.6) - this.loud) * 0.35;       // a mouth is slower than a sound wave
    if (!picture) return false;
    if (video?.paused) this.roll(true);                               // the browser stops films in a tab nobody sees
    g.drawImage(picture, 0, 0, w, h);
    if (this.loud < 0.03) return true;
    const open = this.loud * (0.75 + 0.25 * Math.sin(ms / 24)), reach = mouth.rx * w * 1.4;          // about six syllables a second
    mouthOpen(g, this.canvas, w, h, mouth, Math.min(1, Math.max(0, open - 0.06) * 1.25));
    const light = g.createRadialGradient(mouth.x * w, mouth.y * h, 0, mouth.x * w, mouth.y * h, reach);
    light.addColorStop(0, `rgba(120, 200, 255, ${0.14 * open})`); light.addColorStop(1, "rgba(120, 200, 255, 0)");
    g.save(); g.globalCompositeOperation = "lighter"; g.fillStyle = light; g.fillRect(mouth.x * w - reach, mouth.y * h - reach, 2 * reach, 2 * reach); g.restore();
    return true;
  }
}

/* ---------------------------------------------------------------- the cube, and the single panel */
const SIDE = 3.1, TURN = 46000;                       // the cube's edge; ms for one turn
class Figure {
  static async make() {
    const [three, media] = await Promise.all([import("three"), window.__faces.media()]);
    return new Figure(three, new Portrait(media));
  }
  constructor(T, portrait) {
    this.portrait = portrait;
    this.texture = Object.assign(new T.CanvasTexture(portrait.canvas), { colorSpace: T.SRGBColorSpace, generateMipmaps: false, minFilter: T.LinearFilter });
    const light = { transparent: true, depthWrite: false, blending: T.AdditiveBlending };             // everything here is light: it adds up, and nothing hides anything
    const tall = SIDE * 0.97, wide = tall * portrait.canvas.width / portrait.canvas.height;
    this.panels = [0, 1, 2, 3].map((n) => {
      const panel = new T.Mesh(new T.PlaneGeometry(wide, tall), new T.MeshBasicMaterial({ ...light, map: this.texture, side: T.DoubleSide }));
      panel.rotation.y = n * Math.PI / 2;
      panel.position.setFromSphericalCoords(SIDE / 2, Math.PI / 2, panel.rotation.y);
      return panel;
    });
    this.glass = new T.LineSegments(new T.EdgesGeometry(new T.BoxGeometry(SIDE, SIDE, SIDE)), new T.LineBasicMaterial({ ...light, color: 0x9cc6da, opacity: 0.3 }));
    const specks = Float32Array.from({ length: 3 * 900 }, () => (Math.random() - 0.5) * SIDE);
    this.specks = new T.Points(new T.BufferGeometry().setAttribute("position", new T.BufferAttribute(specks, 3)), new T.PointsMaterial({ ...light, color: 0x5fa8d8, opacity: 0.35, size: 0.018 }));
    this.body = new T.Group().add(...this.panels, this.glass, this.specks);
    this.scene = new T.Scene().add(this.body);
    this.camera = new T.PerspectiveCamera(42, 1, 0.1, 50); this.camera.position.set(0, 0.12, 5.3);
    this.renderer = new T.WebGLRenderer({ alpha: true, antialias: true });
    this.renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1)); this.renderer.setSize(204, 204, false);
    this.renderer.domElement.style.cssText = "position: absolute; inset: 0; width: 100%; height: 100%";
    this.turned = 0; this.smiled = -Infinity; this.next = 0;
  }
  start(seat) {
    seat.append(this.renderer.domElement); this.portrait.roll(true);
    if (!this.next) this.next = requestAnimationFrame((ms) => this.frame(ms));
  }
  stop() { cancelAnimationFrame(this.next); this.next = 0; this.portrait.roll(false); this.renderer.domElement.remove(); }
  frame(ms) {
    this.next = requestAnimationFrame((t) => this.frame(t));
    const { body, camera, portrait } = this, single = this.single, passed = Math.min(50, ms - (this.before ?? ms));
    this.before = ms;
    if (portrait.paint(ms, Math.min(1, Math.max(0, window.__voiceLevel || 0)))) this.texture.needsUpdate = true;
    if (!single) this.turned += passed / TURN * 2 * Math.PI * (1 + 0.35 * portrait.loud);
    // nobody holds perfectly still. Two slow waves that never quite meet again look like somebody standing there
    const sway = 0.03 * Math.sin(ms / 2900) + 0.02 * Math.sin(ms / 1700), nod = 0.012 * Math.sin(ms / 2300);
    body.rotation.set(nod, single ? sway * 0.4 : this.turned + sway, 0);
    camera.position.z += ((single ? 4.15 : 5.3) - camera.position.z) * 0.08;
    this.glass.visible = this.specks.visible = !single;
    const since = (ms - this.smiled) / 1400, glow = since < 1 ? 1 + 0.15 * Math.sin(Math.PI * Math.max(0, since)) : 1;
    this.panels.forEach((panel, n) => {
      const facing = Math.cos(body.rotation.y + panel.rotation.y), seen = facing > 0 ? facing : -0.35 * facing;     // the far side shines through a little
      panel.material.opacity = Math.min(1, glow * (single ? Number(n === 0) : 0.05 + 0.95 * seen ** 1.5));
    });
    this.renderer.render(this.scene, camera);
  }
}

/* ---------------------------------------------------------------- which of them is there */
const NAMES = { orb: "ORB", cube: "CUBE", portrait: "FACE" }, LINES = { orb: "The orb again, sir.", cube: "A cube, sir.", portrait: "Face to face, sir." };
const can3D = () => { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); };

const style = el("style", { textContent: `
#jarvisAvatar { position: fixed; z-index: 54; right: 34px; top: calc(46% - 44px); width: 204px; height: 204px; transform: translateY(-50%); display: none; pointer-events: none; }
body.jface #jarvisAvatar { display: block; }
body.jface #j-orb { display: none !important; }
#avatarPick { position: fixed; z-index: 60; right: 34px; top: calc(46% + 118px); width: 204px; display: flex; justify-content: center; gap: 6px; }
#avatarPick [data-m] { padding: 4px 9px; border: 1px solid #40e0ff38; border-radius: 8px; background: #081014b8; color: #7d9dab; font: 600 10px ui-monospace, Menlo, monospace; letter-spacing: .1em; cursor: pointer; }
#avatarPick [data-m][aria-pressed=true] { border-color: #40e0ffcc; color: #40e0ff; }
#avatarPick [data-m]:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }` });
document.head.append(style);

let figure = null, making = null;                     // the 3D figure, made when it is first needed
const make = () => (making ||= Figure.make().then((f) => (figure = f)).catch((e) => { making = null; throw e; }));

export const avatar = {
  seat: el("div", { id: "jarvisAvatar" }),
  picker: el("div", { id: "avatarPick" }, ...Object.entries(NAMES).map(([mode, name]) => { const b = el("button", { type: "button", textContent: name, onclick: () => avatar.choose(mode) }); b.dataset.m = mode; return b; })),
  chosen: known(stored(CHOICE)),                      // what this person wants to see
  visiting: false,                                    // the face is there because the camera is open
  allowed: stored(ALLOWED) !== "0",
  get mode() { return !this.allowed ? "orb" : this.visiting ? "portrait" : this.chosen; },

  /** Show what there is to be shown. -> true, or what went wrong */
  async show() {
    const { mode } = this;
    this.picker.querySelectorAll("[data-m]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.m === mode)));
    document.body.classList.toggle("jface", mode !== "orb");
    if (mode === "orb") { figure?.stop(); return true; }
    try {
      const f = await make();
      f.single = this.mode === "portrait";
      if (this.mode === "orb") f.stop(); else f.start(this.seat);       // it may have been changed back while the figure was being made
      return true;
    } catch (e) {
      console.warn("[avatar] no 3D figure here", e);
      this.chosen = "orb"; this.visiting = false; store(CHOICE, "orb");  // or it would fail again, aloud, on every page load
      this.show();
      return "My face wouldn't form here, sir. I'll stay an orb.";
    }
  },
  async choose(mode, quietly) {
    const wanted = known(mode);
    let wrong = "";
    if (wanted !== "orb" && !can3D()) wrong = "I can't show that here, sir: 3D graphics are switched off in this browser. I'll stay an orb.";
    this.chosen = wrong ? "orb" : wanted; this.visiting = false;
    if (!wrong && wanted !== "orb") this.permit(true);
    store(CHOICE, this.chosen);
    const shown = await this.show();                  // it only says "a cube, sir" once there is one
    wrong ||= shown === true ? "" : shown;
    if (quietly) return;
    if (wrong) { speak(wrong); return; }
    window.__faces?.shown(wanted === "portrait" ? "face" : wanted);
    if (this.chosen === wanted) speak(LINES[wanted]);
  },
  permit(yes) { this.allowed = yes; store(ALLOWED, yes ? "1" : "0"); },
  /** "Show your face" and "hide your face". */
  allow(yes) {
    this.permit(yes);
    this.show();
    speak(!yes ? "As you wish, sir. You'll only see the orb." : this.mode === "orb" ? "You'll see it when my eyes are open, sir." : "Here I am, sir.");
  },
  takeSeat() { if (this.allowed && this.mode !== "portrait" && can3D()) { this.visiting = true; this.show(); } },
  leaveSeat() { if (this.visiting) { this.visiting = false; this.show(); } },
  smile() { if (figure) figure.smiled = performance.now(); },
};

avatar.show();                                        // what this browser showed last, at once
window.__faces?.ready.then(({ show }) => {            // then what this person chose, wherever that was
  const wanted = known(show === "face" ? "portrait" : show);
  if (show && wanted !== avatar.chosen) avatar.choose(wanted, true);
});
if (window.__faces) window.__faces.onpick = async () => {                  // another face was picked: it takes over, and somebody who sees the orb sees the face now
  if (avatar.chosen === "orb") { await avatar.choose("portrait", true); if (avatar.chosen !== "orb") window.__faces.shown("face"); }
  if (!figure) return;
  figure.portrait.use(await window.__faces.media());
  figure.portrait.roll(!!figure.next);
};
