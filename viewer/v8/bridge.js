// bridge.js: additions to the main page, in its layout.
//   * window.Jarvis: the small API our panel scripts expect (panels.js, tools-panel.js, transfer.js), backed by the page's
//     own assistant (window.__jarvis / window.__jarvisAsk / window.__os)
//   * a chip bar at the top right: the person picker, "Running on" (transfer.js), the Tools panel (setup checklist,
//     Computers, MCP apps, every tool), the microphone switch
//   * Mic off/on in the page's dock too (🎙 / 🔇, Ctrl+Shift+M, "stop listening"): off closes the microphone itself
//   * the relay / offline banner, and our voice routes ahead of the page's own (window.__kgRoute, called first by ask())
// Server text is always set as text, never as HTML. Nothing here loads anything from another host.
(function () {
  "use strict";
  const KG = window.KG || { store: { get: () => null, set: () => {} }, person: () => "", setMicOff: () => {}, onMic: () => {} };
  const V = () => window.__jarvis || {};
  const $ = (id) => document.getElementById(id);
  const css = document.createElement("style");
  css.textContent = `
  :root { --ink: #eaf0ec; --faint: #3f4d47; --glass: rgba(10,16,20,.88); --edge: rgba(52,211,153,.25); --radius: 12px; }
  .glass { background: var(--glass); border: 1px solid var(--edge); border-radius: var(--radius); backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px); color: var(--ink); }
  header#kgbar { position: fixed; top: 18px; right: 176px; z-index: 70; pointer-events: none; font: 13px -apple-system, system-ui, sans-serif; }
  header#kgbar .who { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; justify-content: flex-end; pointer-events: auto; max-width: calc(50vw - 280px); }
  .chip { border: 1px solid var(--edge); background: var(--glass); color: var(--ink); border-radius: 999px; padding: 6px 11px;
    font: 12px -apple-system, system-ui, sans-serif; cursor: pointer; backdrop-filter: blur(10px); display: inline-flex; align-items: center; gap: 4px; }
  .chip:hover { border-color: var(--accent); }
  #jpanel { z-index: 85 !important; background: rgba(10,16,20,.97); } #xfer { z-index: 88 !important; }
  .chip .dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: var(--accent); box-shadow: 0 0 8px var(--accent); }
  .chip.off { color: #fda4af; border-color: rgba(251,113,133,.5); }
  #kgToast { position: fixed; left: 50%; top: 58px; transform: translateX(-50%); z-index: 95; display: none; max-width: min(560px, calc(100vw - 32px));
    font: 12.5px -apple-system, system-ui, sans-serif; color: #f1f5f9; background: rgba(10,13,18,.92); border: 1px solid #34d399;
    border-radius: 999px; padding: 8px 16px; text-align: center; }
  #kgToast.show { display: block; }
  #kgBanner { position: fixed; left: 50%; top: 58px; transform: translateX(-50%); z-index: 92; display: none; max-width: min(620px, calc(100vw - 32px));
    padding: 10px 14px; font: 13px -apple-system, system-ui, sans-serif; border-radius: 12px; background: #10161d; border: 1px solid rgba(251,191,36,.55); color: #fde68a; }
  #kgBanner.show { display: block; }
  #whoDialog { position: fixed; inset: 0; z-index: 96; display: none; place-items: center; background: rgba(0,0,0,.55); font: 14px -apple-system, system-ui, sans-serif; }
  #whoDialog.show { display: grid; }
  #whoDialog .card { width: min(380px, calc(100vw - 32px)); padding: 22px; }
  #whoDialog h2 { margin: 0 0 4px; font-size: 18px; } #whoDialog p { margin: 0 0 14px; color: var(--dim); }
  #whoDialog .names { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
  #whoDialog form { display: flex; gap: 8px; }
  #whoDialog input { flex: 1; min-width: 0; background: rgba(255,255,255,.05); border: 1px solid var(--edge); border-radius: 10px; color: var(--ink); font: inherit; padding: 9px 12px; outline: 0; }
  #j-mute.off { background: #3a2226 !important; color: #fb7185 !important; border-color: rgba(251,113,133,.6) !important; }
  @media (max-width: 760px) {
    #jarvis .j-dock { width: 38px !important; height: 38px !important; font-size: 15px !important; }
    #jarvis > div:last-child { gap: 6px !important; }
    #j-input { padding: 10px 12px !important; font-size: 13px !important; min-width: 0; }
    header#kgbar { right: auto; left: 50%; transform: translateX(-50%); top: 14px; }
    header#kgbar .who { max-width: calc(100vw - 32px); justify-content: center; }
    header#kgbar .chip .pl { display: none; }
  }`;
  document.head.appendChild(css);

  const el = (tag, attrs, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null) continue;
      if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (k === "class") e.className = v; else if (k === "text") e.textContent = v; else e.setAttribute(k, v);
    }
    for (const c of kids.flat()) if (c != null) e.append(c.nodeType ? c : document.createTextNode(String(c)));
    return e;
  };

  // ---------------------------------------------------------------- the bar, the toast, the banner
  const bar = el("header", { id: "kgbar" }, el("div", { class: "who" }));
  const chips = bar.firstChild;
  const toastEl = el("div", { id: "kgToast", role: "status" });
  const banner = el("div", { id: "kgBanner", role: "status" });
  document.body.append(bar, toastEl, banner);
  function toast(msg) {
    toastEl.textContent = String(msg || "");
    toastEl.classList.add("show");
    clearTimeout(toast._t); toast._t = setTimeout(() => toastEl.classList.remove("show"), 3800);
  }

  // ---------------------------------------------------------------- person
  let person = KG.person();
  const whoName = el("span", { id: "whoName", text: person || "Who?" });
  const whoChip = el("button", { class: "chip", id: "whoChip", type: "button", title: "Switch person" }, el("span", { class: "dot" }), whoName);
  const whoNames = el("div", { class: "names", id: "whoNames" });
  const whoInput = el("input", { id: "whoInput", placeholder: "Or type your name", maxlength: "40" });
  const whoForm = el("form", { id: "whoForm" }, whoInput, el("button", { class: "chip", type: "submit", text: "Go" }));
  const whoDialog = el("div", { id: "whoDialog" }, el("div", { class: "card glass" }, el("h2", { text: "Who's exploring?" }),
    el("p", { text: "Each person gets their own conversation with Jarvis." }), whoNames, whoForm));
  document.body.appendChild(whoDialog);
  function setPerson(p) {
    person = String(p || "").trim().slice(0, 40) || "guest";
    KG.store.set("kg.person", person);
    whoName.textContent = person;
    whoDialog.classList.remove("show");
  }
  function openWho() {
    whoNames.textContent = "";
    fetch("/api/people").then((r) => (r.ok ? r.json() : { people: [] })).catch(() => ({ people: [] })).then((d) => {
      [...new Set([...(d.people || []), ...(person ? [person] : [])])].forEach((nm) => whoNames.appendChild(el("button", { class: "chip", type: "button", text: nm, onclick: () => setPerson(nm) })));
    });
    whoDialog.classList.add("show");
    setTimeout(() => whoInput.focus(), 50);
  }
  whoForm.addEventListener("submit", (e) => { e.preventDefault(); if (whoInput.value.trim()) setPerson(whoInput.value); });
  whoChip.addEventListener("click", openWho);
  whoDialog.addEventListener("click", (e) => { if (e.target === whoDialog && person) whoDialog.classList.remove("show"); });
  addEventListener("keydown", (e) => { if (e.key === "Escape" && person && whoDialog.classList.contains("show")) whoDialog.classList.remove("show"); });
  chips.appendChild(whoChip);
  // 2.1.0: a hub without a family has the Settings page too (in a family it is in the bar at the bottom, for the grown-ups)
  if (!window.__JARVIS_FAMILY) chips.appendChild(el("button", { class: "chip", id: "settingsChip", type: "button", title: "Settings: the assistant's name, notifications, the hub's health", "aria-label": "Settings", text: "⚙", onclick: () => { location.href = "/settings"; } }));

  // ---------------------------------------------------------------- the microphone switch
  const muteChip = el("button", { class: "chip", id: "earsMute", type: "button", title: "Microphone on/off (Ctrl+Shift+M)" });
  chips.appendChild(muteChip);
  let muteDock = null;
  const micRow = $("j-mic") && $("j-mic").parentNode;
  if (micRow) {
    muteDock = el("button", { id: "j-mute", class: "j-dock", type: "button", "data-tip": "Microphone on/off — off closes it completely",
      style: "flex-shrink:0;width:46px;height:46px;border-radius:50%;border:1px solid rgba(52,211,153,.45);background:#212b30;color:#5a6b62;font-size:17px;cursor:pointer;backdrop-filter:blur(10px);" });
    micRow.appendChild(muteDock);
  }
  function paintMute() {
    const off = !!KG.micOff;
    muteChip.replaceChildren(el("span", { text: off ? "🔇" : "🎙" }), el("span", { class: "pl", text: off ? " Mic off" : " Mic on" }));
    muteChip.classList.toggle("off", off);
    muteChip.setAttribute("aria-pressed", String(!off));
    if (muteDock) { muteDock.textContent = off ? "🔇" : "🎚"; muteDock.classList.toggle("off", off); muteDock.setAttribute("aria-pressed", String(!off)); }
  }
  const ears = { get muted() { return !!KG.micOff; }, get handsFree() { return !!(V().hearing && V().hearing()); },
    get stream() { return KG.liveMics && KG.liveMics() ? [...KG.streams][0] : null } };
  function setEarsMuted(on) {
    on = !!on;
    if (on === !!KG.micOff) return;
    if (on) {
      try { if (window.__kgStopLive) window.__kgStopLive(true); } catch (e) {}                        // Converse ends with the mic
      if (ears.handsFree && $("j-wake")) { ears._was = true; $("j-wake").click(); }                    // the page turns its ears off itself…
      else ears._was = false;
      KG.setMicOff(true);                                                                               // …and every track is stopped here
      try { V().status && V().status("Microphone off"); } catch (e) {}
      toast("Microphone off. Jarvis can't hear anything until you turn it back on.");
    } else {
      KG.setMicOff(false);
      try { V().status && V().status(""); } catch (e) {}
      toast("Microphone on.");
      if (ears._was && $("j-wake") && !ears.handsFree) $("j-wake").click();
    }
    paintMute();
  }
  muteChip.addEventListener("click", () => setEarsMuted(!KG.micOff));
  if (muteDock) muteDock.addEventListener("click", () => setEarsMuted(!KG.micOff));
  addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && (e.key === "M" || e.key === "m")) { e.preventDefault(); setEarsMuted(!KG.micOff); }
  });
  // while off, the page's ear buttons say so instead of opening anything (capture phase: before the page's own handlers)
  ["j-wake", "j-mic", "j-live"].forEach((id) => {
    const b = $(id); if (!b) return;
    b.addEventListener("click", (e) => {
      if (!KG.micOff) return;
      if (id === "j-wake" && ears.handsFree) return;            // turning hands-free OFF is always allowed
      e.stopImmediatePropagation(); e.preventDefault();
      toast("The microphone is off — press 🔇 (or Ctrl+Shift+M) to turn it back on.");
    }, true);
  });
  paintMute();

  // ---------------------------------------------------------------- window.Jarvis for our panel scripts
  const voiceRoutes = [];
  const say = async (t) => { try { if (V().say) return await V().say(String(t)); } catch (e) {} };
  window.Jarvis = {
    voiceRoutes, toast, ears, setEarsMuted,
    person: () => person || "guest",
    speak: (t) => say(t),
    show: (t) => { try { V().showLine && V().showLine(String(t)); } catch (e) {} },
    askQuestion: (q) => { if (window.__jarvisAsk) window.__jarvisAsk(String(q)); },
    setThinking: (t) => { try { V().status && V().status(t ? "● " + t : ""); } catch (e) {} },
    graph: () => (window.__os && window.__os.Graph) || null,
    focusNode: (id) => { const o = window.__os; const n = o && o.data && o.data.nodes[id]; if (n) o.onNodeClick(n); },
    clearFocus: () => { try { window.__os && window.__os.clearFocus(); } catch (e) {} },
    bump: () => {}, isSpeaking: () => !!window.__voiceLevel, voiceLevel: () => window.__voiceLevel || 0,
  };
  // our routes run before the page's (ask() calls this first); a handler returning false lets the page carry on
  window.__kgRoute = async (q) => {
    const text = String(q || "");
    for (const r of voiceRoutes) {
      let m = null;
      try { m = text.match(r.pattern); } catch (e) { m = null; }
      if (!m) continue;
      const out = await r.handler(m, text);
      if (out === false) continue;
      return Object.assign({ route: r.name }, out || { answer: "" });
    }
    return null;
  };
  voiceRoutes.push(
    { name: "ears-off", pattern: /^\s*(?:jarvis[,\s]+)?(?:stop listening|mic(?:rophone)? off|turn (?:off )?(?:the |your )?(?:mic(?:rophone)?|ears)(?: off)?|mute (?:the |your )?(?:mic(?:rophone)?|ears))\s*[.!]*$/i,
      handler: async () => { setEarsMuted(true); return { answer: "Microphone off, sir. Press the button when you need me.", endConvo: true }; } },
    { name: "who", pattern: /^\s*(?:jarvis[,\s]+)?(?:switch (?:person|user)|who am i|change (?:person|user))\s*[?.!]*$/i,
      handler: async () => { openWho(); return { answer: person ? `You're ${person}. Pick someone else if you like.` : "Who's there?" }; } },
    { name: "google-connect", pattern: /^\s*(?:jarvis[,\s]+)?(?:connect|link|set up|sign in to|log in to)\s+(?:my\s+)?(?:google|gmail)(?:\s+(?:account|line))?\b/i,
      handler: async () => {
        const s = await fetch("/api/integrations").then((r) => r.json()).catch(() => ({}));
        if (!(s.google || {}).configured) return { answer: "Google isn't set up yet, sir: the client ID and secret go in on the hub first (sudo ./deploy/install.sh --keys)." };
        const w = window.open("/oauth/google/start", "_blank");      // ("noopener" makes open() return null: we'd say "blocked")
        if (w) w.opener = null;
        return { answer: w ? "Very good, sir. Sign in with Google in the new tab and approve Jarvis." : "Your browser blocked the tab, sir: open /oauth/google/start from this server." };
      } });

  // ---------------------------------------------------------------- relay / offline banner
  let fails = 0;
  async function relay() {
    try {
      const r = await fetch("/api/relay", { cache: "no-store" }).then((x) => x.json());
      fails = 0;
      if (r && r.on) {
        banner.textContent = `Jarvis is running on ${r.holder || "another machine"}; this copy passes everything on to it.`;
        banner.classList.add("show");
      } else banner.classList.remove("show");
    } catch (e) {
      if (++fails >= 2) { banner.textContent = "Jarvis isn't answering (offline or restarting). This page reconnects on its own."; banner.classList.add("show"); }
    }
  }
  relay(); setInterval(() => { if (!document.hidden) relay(); }, 15000);

  // ---------------------------------------------------------------- who's here (first visit)
  if (person) whoName.textContent = person; else setTimeout(openWho, 400);
})();
