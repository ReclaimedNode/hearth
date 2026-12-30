// panels.js: the shared frame for Jarvis's panels (Tools, Missions, Calls, Teardowns).
// Each panel script registers itself:
//   JarvisPanels.register({ id, icon, label, title, words: /open (the )?tools/i,
//                           render(body, api) { ...; return cleanup },   // called each time the panel opens
//                           refresh: 5000,                                // optional: re-render while open (ms)
//                           badge: async () => "3" })                     // optional: a small count on the button
// api: { h(tag, attrs, ...children), esc(s), get(path), post(path, body), toast(msg), ask(question), close(), J }
// One panel at a time; Esc or × closes it; on a phone it fills the screen. Nothing here makes sound.
(function () {
  "use strict";
  const J = window.Jarvis; if (!J) return;
  const PANELS = {};
  let open = null, timer = 0, cleanup = null;

  const css = document.createElement("style");
  css.textContent = `
  .pchip { font-size: 12px; }
  .pchip .pb { margin-left: 6px; padding: 0 6px; border-radius: 999px; background: var(--accent); color: #0b0f1f; font-size: 11px; font-weight: 600; }
  #jpanel { position: fixed; top: 64px; right: 16px; bottom: 16px; width: min(560px, calc(100vw - 32px)); z-index: 45;
    display: none; flex-direction: column; overflow: hidden; }
  #jpanel.show { display: flex; }
  #jpanel .ph { display: flex; align-items: center; gap: 10px; padding: 14px 16px 10px; border-bottom: 1px solid var(--edge); }
  #jpanel .ph h2 { margin: 0; flex: 1; font-size: 13px; letter-spacing: .22em; text-transform: uppercase; font-weight: 600; }
  #jpanel .ph button { all: unset; cursor: pointer; color: var(--dim); font-size: 20px; line-height: 1; padding: 2px 6px; }
  #jpanel .ph button:hover { color: var(--ink); }
  #jpanel .pbody { flex: 1; overflow: auto; padding: 12px 16px 18px; }
  #jpanel .sec { margin: 14px 0 6px; color: var(--dim); font-size: 11px; letter-spacing: .18em; text-transform: uppercase; }
  #jpanel .card { border: 1px solid var(--edge); border-radius: 12px; padding: 10px 12px; margin: 8px 0; background: rgba(255,255,255,.02); }
  #jpanel .card .t { font-weight: 600; }
  #jpanel .card .s { color: var(--dim); font-size: 12px; margin-top: 2px; overflow-wrap: anywhere; }
  #jpanel .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  #jpanel .grow { flex: 1; min-width: 0; }
  #jpanel .pill { font-size: 11px; padding: 1px 8px; border-radius: 999px; border: 1px solid var(--edge); color: var(--dim); white-space: nowrap; }
  #jpanel .pill.ok { border-color: rgba(120,230,170,.55); color: #8ef0b8; }
  #jpanel .pill.warn { border-color: rgba(255,190,100,.55); color: #ffc778; }
  #jpanel .pill.off { color: var(--faint); }
  #jpanel .pill.bad { border-color: rgba(255,120,120,.55); color: #ff9a9a; }
  #jpanel button.act, #jpanel a.act { all: unset; cursor: pointer; font-size: 12px; padding: 4px 10px; border-radius: 999px;
    border: 1px solid var(--edge); color: var(--accent); white-space: nowrap; }
  #jpanel button.act:hover, #jpanel a.act:hover { border-color: var(--accent); }
  #jpanel button.act[disabled] { opacity: .45; cursor: default; }
  #jpanel input.pin { background: transparent; border: 1px solid var(--edge); border-radius: 10px; color: var(--ink); font: inherit;
    padding: 7px 10px; outline: 0; width: 100%; }
  #jpanel input.pin:focus { border-color: var(--accent); }
  #jpanel select.pin { background: #0b1220; border: 1px solid var(--edge); border-radius: 10px; color: var(--ink); font: inherit; padding: 6px 10px; outline: 0; }
  #jpanel select.pin:focus { border-color: var(--accent); }
  #jpanel code, #jpanel pre { font: 12px ui-monospace, SFMono-Regular, Menlo, monospace; color: #cfd7ff; }
  #jpanel pre { white-space: pre-wrap; overflow-wrap: anywhere; background: rgba(0,0,0,.35); border-radius: 10px; padding: 8px 10px; margin: 6px 0; max-height: 280px; overflow: auto; }
  #jpanel .empty { color: var(--dim); padding: 18px 0; text-align: center; }
  #jpanel .log div { font-size: 12px; color: var(--dim); padding: 2px 0; border-bottom: 1px dashed rgba(255,255,255,.05); }
  #jpanel .log b { color: var(--ink); font-weight: 600; }
  @media (max-width: 640px) { #jpanel { top: 8px; right: 8px; left: 8px; bottom: 8px; width: auto; } .pchip .pl { display: none; } }`;
  document.head.appendChild(css);

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else if (k === "text") el.textContent = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat()) if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(String(c)));
    return el;
  }
  const get = (p) => fetch(p, { cache: "no-store" }).then((r) => r.ok ? r.json() : r.json().catch(() => ({})).then((j) => Promise.reject(new Error(j.error || r.status))));
  const post = (p, body) => fetch(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
    .then((r) => r.json().catch(() => ({})).then((j) => r.ok ? j : Promise.reject(new Error(j.error || r.status))));
  const ask = (q) => { if (J.askQuestion) J.askQuestion(q); };

  const frame = h("div", { id: "jpanel", class: "glass", role: "dialog", "aria-modal": "false" });
  const title = h("h2");
  const body = h("div", { class: "pbody" });
  frame.append(h("div", { class: "ph" }, title, h("button", { "aria-label": "Close", onclick: () => close() }, "×")), body);
  document.body.appendChild(frame);
  const chips = document.querySelector("header .who");

  let soon = 0;                                       // the panels sign in one after the other: they are asked once, together
  function close() {
    clearInterval(timer); timer = 0;
    if (typeof cleanup === "function") try { cleanup(); } catch (e) { /* ignore */ }
    cleanup = null; open = null; clearTimeout(soon); soon = setTimeout(badges, 1000);
    frame.classList.remove("show");
    document.querySelectorAll(".pchip").forEach((c) => c.setAttribute("aria-pressed", "false"));
  }
  const api = { h, esc, get, post, toast: (m) => J.toast && J.toast(m), ask, close, J };

  async function paint(p) {
    try {
      const r = await p.render(body, api);
      if (typeof r === "function") cleanup = r;
    } catch (e) {
      body.replaceChildren(h("div", { class: "empty" }, "Couldn't load this panel: " + (e.message || e)));
    }
  }
  function show(id) {
    const p = PANELS[id]; if (!p) return;
    if (open === id) return close();
    close();
    open = id;
    title.textContent = p.title || p.label;
    body.replaceChildren(h("div", { class: "empty" }, "Loading…"));
    frame.classList.add("show");
    p.chip.setAttribute("aria-pressed", "true");
    paint(p);
    if (p.refresh) timer = setInterval(() => { if (open === id && !document.hidden) paint(p); }, p.refresh);
  }
  addEventListener("keydown", (e) => { if (e.key === "Escape" && open) close(); });

  async function badges() {
    for (const p of Object.values(PANELS)) {
      if (!p.badge) continue;
      try {
        const v = await p.badge(api);
        const b = p.chip.querySelector(".pb");
        b.textContent = v ? String(v) : ""; b.style.display = v ? "" : "none";
      } catch (e) { /* offline */ }
    }
  }
  setInterval(() => { if (!document.hidden) badges(); }, 300000);

  window.JarvisPanels = {
    register(p) {
      p.chip = h("button", { class: "chip pchip", "data-panel": p.id, type: "button", title: p.title || p.label, "aria-pressed": "false", onclick: () => show(p.id) },
        h("span", {}, p.icon || "•"), h("span", { class: "pl" }, " " + p.label), h("span", { class: "pb", style: "display:none" }));
      if (chips) chips.insertBefore(p.chip, chips.firstChild);
      PANELS[p.id] = p;
      if (p.words) J.voiceRoutes.unshift({ name: "panel-" + p.id, pattern: p.words, handler: async () => { show(p.id); return { answer: p.say || `Here are your ${p.label.toLowerCase()}, sir.` }; } });
      clearTimeout(soon); soon = setTimeout(badges, 1500);
    },
    show, close, api,
  };
})();
