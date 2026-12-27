// transfer.js: "Running on: hub" in the header, and moving Jarvis to this computer and back.
// The server decides everything (transfer_link.py); this page only asks, shows the code to compare, and follows
// Jarvis when he moves: a tab on the computer he moved to switches to http://127.0.0.1:4700; other tabs stay put.
// Nothing here makes sound, loads anything from outside, or puts server text into HTML.
(function () {
  "use strict";
  const J = window.Jarvis; if (!J) return;
  const $ = (id) => document.getElementById(id);
  const isMac = /Mac/i.test(navigator.platform || navigator.userAgent);
  const isWin = /Win/i.test(navigator.platform || navigator.userAgent);
  const OS = isWin ? "windows" : (isMac ? "mac" : "");
  const person = () => (J.person ? J.person() : "guest");
  const store = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
                  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private window */ } } };
  let last = null, fails = 0, fast = 0, timer = 0, switching = false;

  const css = document.createElement("style");
  css.textContent = `
  #runPill { display: none; } #runPill.show { display: inline-flex; }
  #xfer { position: fixed; left: 50%; top: 84px; transform: translateX(-50%); width: min(520px, calc(100vw - 32px)); z-index: 50;
    display: none; padding: 16px 18px; } #xfer.show { display: block; }
  #xfer h3 { margin: 0 0 8px; font-size: 13px; letter-spacing: .2em; text-transform: uppercase; font-weight: 600; }
  #xfer p, #xfer li { color: var(--dim); font-size: 13px; margin: 6px 0; } #xfer ol { padding-left: 20px; margin: 6px 0; }
  #xfer .code { font: 600 30px ui-monospace, Menlo, monospace; letter-spacing: .18em; color: var(--ink); text-align: center; margin: 12px 0; }
  #xfer .row { display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; margin-top: 12px; }
  #xfer button, #xfer a.btn { all: unset; cursor: pointer; font-size: 12px; padding: 6px 12px; border-radius: 999px;
    border: 1px solid var(--edge); color: var(--accent); }
  #xfer button:hover, #xfer a.btn:hover { border-color: var(--accent); } #xfer .err { color: #ff9a9a; }
  #xferBanner { position: fixed; left: 16px; right: 16px; top: 64px; z-index: 49; display: none; padding: 10px 14px; font-size: 13px; }
  #xferBanner.show { display: block; } #xferBanner a { color: var(--accent); }`;
  document.head.appendChild(css);

  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null) continue;
      if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (k === "class") e.className = v; else e.setAttribute(k, v);
    }
    for (const c of kids.flat()) if (c != null) e.append(c.nodeType ? c : document.createTextNode(String(c)));
    return e;
  }
  const getJ = (p) => fetch(p, { cache: "no-store" }).then((r) => r.json());
  const postJ = (p, b) => fetch(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) })
    .then((r) => r.json().catch(() => ({})));

  const pill = el("button", { id: "runPill", class: "chip", type: "button", title: "Where Jarvis is running" },
    el("span", { class: "dot" }), el("span", { id: "runLabel" }, "Running on…"));
  pill.onclick = () => openMenu();
  const chips = document.querySelector("header .who");
  if (chips) chips.insertBefore(pill, chips.firstChild);
  const box = el("div", { id: "xfer", class: "glass", role: "dialog", "aria-label": "Transfer Jarvis" });
  const banner = el("div", { id: "xferBanner", class: "glass", role: "status" });
  document.body.append(box, banner);
  const close = () => { box.classList.remove("show"); box.replaceChildren(); };
  addEventListener("keydown", (e) => { if (e.key === "Escape" && box.classList.contains("show")) close(); });

  function show(title, ...kids) {
    box.replaceChildren(el("h3", {}, title), ...kids);
    box.classList.add("show");
  }
  const row = (...b) => el("div", { class: "row" }, ...b);
  const btn = (label, fn) => el("button", { type: "button", onclick: fn }, label);
  const err = (m) => el("p", { class: "err" }, m);

  function steps(os) {
    return os === "windows"
      ? el("ol", {}, el("li", {}, "Open the downloaded zip and choose Extract All."),
          el("li", {}, "Double-click “Install Jarvis.cmd”. When Windows warns, choose More info → Run anyway (first time only)."),
          el("li", {}, "It installs Python if needed, then shows a 6-digit code. Come back here to compare it."))
      : el("ol", {}, el("li", {}, "Open the downloaded zip (Finder unzips it into a “Jarvis” folder)."),
          el("li", {}, "Right-click “Jarvis.command” → Open → Open (first time only; a double-click is refused because it isn't signed)."),
          el("li", {}, "It shows a 6-digit code in its window. Come back here to compare it."));
  }

  function openMenu() {
    const s = last || {};
    if (!s.database) {
      show("Running here", el("p", {}, "Jarvis runs on this server only. Moving him needs the shared database (see deploy/sections/I.md)."), row(btn("Close", close)));
      return;
    }
    const here = location.hostname === "127.0.0.1" || location.hostname === "localhost";
    const kids = [el("p", {}, `Jarvis is running on ${s.running_on || "nowhere yet"}` + (s.this && s.this !== s.running_on ? `; this page is talking to ${s.this}.` : "."))];
    const b = [];
    if (s.copy && here) b.push(btn("Transfer back to the server", () => back()));
    else if (!here) b.push(btn("Transfer to this computer", () => start()));
    b.push(btn("Close", close));
    show("Where Jarvis runs", ...kids, row(...b));
  }

  async function start() {
    show("Move Jarvis here", el("p", {}, "Asking…"));
    const r = await postJ("/api/transfer/start", { person: person(), os: OS });
    if (r.error && !r.needs_confirmation) return show("Move Jarvis here", err(r.error), row(btn("Close", close)));
    show("Move Jarvis here",
      el("p", {}, (r.summary ? `Before I do that: ${r.summary}.` : "Move Jarvis to this computer?") +
        " The server keeps forwarding the household to it while it runs here."),
      row(btn("No", async () => { await postJ("/api/transfer/start", { person: person(), confirm: false }); close(); }),
          btn("Yes, move Jarvis here", async () => {
            const c = await postJ("/api/transfer/start", { person: person(), confirm: true });
            if (!c.ok || !c.ticket) return show("Move Jarvis here", err(c.error || "That didn't go through."), row(btn("Close", close)));
            fast = 90; poll();
            download(c.ticket);
          })));
  }

  function download(t) {
    const os = t.os && t.os !== "auto" ? t.os : (OS || "mac");
    const a = el("a", { class: "btn", href: `/jarvis/download?os=${encodeURIComponent(os)}&ticket=${encodeURIComponent(t.id)}` },
      `Download Jarvis for this ${os === "windows" ? "PC" : "Mac"}`);
    show("Move Jarvis here", el("p", {}, "Download and open it on this computer. It brings no keys; it asks for them only after the codes match."),
      steps(os), el("p", { id: "xferWait" }, "Waiting for the installer…"), row(a, btn("Cancel", close)));
  }

  function compare(t) {
    if (box.dataset.code === t.code) return;
    box.dataset.code = t.code;
    show("Compare the codes", el("p", {}, `The installer on ${t.name || "this computer"} shows a code. Does it read:`),
      el("div", { class: "code" }, `${t.code.slice(0, 3)} ${t.code.slice(3)}`),
      el("p", {}, "Press Yes only if the installer shows exactly this. If not, press No and nothing is handed over."),
      row(btn("No", async () => { await postJ("/api/transfer/confirm", { ticket: t.id, person: person(), match: false }); delete box.dataset.code; close(); }),
          btn("Yes, the codes match", async () => {
            const r = await postJ("/api/transfer/confirm", { ticket: t.id, person: person(), match: true });
            delete box.dataset.code;
            if (!r.ok) return show("Compare the codes", err(r.error || "That didn't go through."), row(btn("Close", close)));
            show("Moving Jarvis", el("p", {}, r.say || "Handing over…"), el("p", { id: "xferWait" }, "The server is saving and stepping aside…"));
            fast = 90;
          })));
  }

  async function back() {
    const r = await postJ("/api/transfer/back", { person: person() });
    if (r.error && !r.needs_confirmation) return show("Transfer back", err(r.error), row(btn("Close", close)));
    show("Transfer back", el("p", {}, r.summary ? `Before I do that: ${r.summary}.` : "Move Jarvis back to the server?"),
      row(btn("No", async () => { await postJ("/api/transfer/back", { person: person(), confirm: false }); close(); }),
          btn("Yes, back to the server", async () => {
            const c = await postJ("/api/transfer/back", { person: person(), confirm: true });
            if (!c.ok) return show("Transfer back", err(c.error || "That didn't go through."), row(btn("Close", close)));
            const hub = c.hub_url || store.get("jarvis.hub_url");
            show("Transfer back", el("p", {}, c.say || "Handing back…"), el("p", {}, "This page follows him to the server in a moment."));
            if (hub) setTimeout(() => { location.href = hub; }, 4000);
          })));
  }

  function follow(to) {
    if (switching) return;
    switching = true;
    J.toast && J.toast("Jarvis has moved to this computer: following him…");
    setTimeout(() => { location.href = to; }, 1200);
  }

  async function poll() {
    clearTimeout(timer);
    try {
      const s = await getJ("/api/transfer/status");
      fails = 0; last = s;
      banner.classList.remove("show");
      pill.classList.toggle("show", !!s.database);
      $("runLabel").textContent = s.database ? `Running on: ${s.running_on || "—"}` : "";
      if (s.hub_url) store.set("jarvis.hub_url", s.hub_url);
      const t = s.ticket;
      if (t && t.state === "revealed" && t.code) compare(t);
      else if (t && $("xferWait")) $("xferWait").textContent = { created: "Waiting for the installer…", hello: "The installer is connecting…",
        approved: "Settings on their way…", delivered: "Settings delivered. Starting Jarvis on this computer…" }[t.state] || $("xferWait").textContent;
      if (s.switch_to) follow(s.switch_to);
    } catch (e) {
      fails++;
      const hub = store.get("jarvis.hub_url");
      const here = location.hostname === "127.0.0.1" || location.hostname === "localhost";
      if (fails >= 3 && here && hub) {
        banner.replaceChildren("Jarvis on this computer has stopped. ", el("a", { href: hub }, "Open Jarvis on the server"));
        banner.classList.add("show");
      }
    }
    timer = setTimeout(poll, fast-- > 0 ? 2000 : (document.hidden ? 30000 : 10000));
  }

  J.voiceRoutes.unshift(
    { name: "transfer-here", pattern: /^\s*(?:jarvis[,\s]+)?(?:transfer|move)(?: yourself| jarvis)? (?:to|onto|over to) (?:my|this) (?:machine|computer|pc|mac|laptop)\b/i,
      handler: async () => { start(); return { answer: "" }; } },
    { name: "transfer-back", pattern: /^\s*(?:jarvis[,\s]+)?(?:transfer|move|go)(?: yourself)? back (?:to )?(?:the )?(?:server|hub|vm)\b/i,
      handler: async () => { back(); return { answer: "" }; } },
    { name: "where-running", pattern: /^\s*(?:jarvis[,\s]+)?where (?:are you|is jarvis) running\b/i,
      handler: async () => {
        const s = last || await getJ("/api/transfer/status").catch(() => ({}));
        if (!s.database) return { answer: "Right here on the server, sir; I don't move without the shared database." };
        return { answer: `I'm running on ${s.running_on || "nowhere at the moment"}, sir.` };
      } });
  window.JarvisTransfer = { poll, start, back, status: () => last };
  poll();
})();
