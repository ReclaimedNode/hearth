// tools-panel.js: the 🔌 Tools panel (V8.1's tool directory, in the HUD style).
//   SETUP     what each tool still needs (the same checklist preflight prints), with the next step for each
//   COMPUTERS screen takeover: set up this computer (download the helper), pair waiting ones, unpair
//   APPS      MCP servers (Notion, Canva, Linear, Home Assistant...): connect, disconnect, search, install
//   LISTS     where your to-do list and your shopping list are kept: Jarvis, Home Assistant or Google Tasks (1.16.0)
//   ALL TOOLS every tool Jarvis has, by group: on or waiting, which ones ask first, and a "Try" for each
// Keys are never typed here: they go in on the hub with `sudo ./deploy/install.sh --keys`.
// Every server string is set as text (api.h), never as HTML. No outside addresses, no sound.
(function () {
  "use strict";
  const P = window.JarvisPanels; if (!P) return;

  const KIND = { "cloud key": "warn", "local key": "warn", "sign-in": "", "setting": "", "install": "" };
  const GROUPS = { lists: "Lists", home: "House", google: "Google", phone: "Phone and messages", assist: "Second brain",
    persona: "Personality", mcp: "Apps (MCP)", missions: "Missions and Builder", teardown: "Website teardowns", reflex: "Reflex",
    voice: "Voice", hands: "Screen takeover", mac: "Mac controls", core: "Reminders" };
  const EXAMPLES = {
    ha_find: "Is the garage door open?", ha_control: "Turn off the kitchen lights", ha_secure_control: "Lock the front door",
    todo_show: "What's on the shopping list?", todo_add: "Add milk to the shopping list", todo_done: "Take milk off the shopping list", lists_where: "Where are my lists kept?",
    gmail_unread: "Any unread email?", gmail_search: "Find the email from Dana about the invoice", gcal_events: "What's on my calendar tomorrow?",
    gcal_add: "Add lunch with Mike on Friday at noon", gmail_draft: "Draft a reply to Dana saying Thursday works",
    leads_find: "Find Mike Johnson in the leads sheet", leads_add: "Add Mike Johnson from Acme to the leads sheet, quoted 3,200",
    capture: "File this: ", open_loops: "What am I waiting on?", close_loop: "I called Dana back", recall: "What's my history with Mike?",
    persona_status: "What are your personality settings?", persona_set: "Set humor to 90%", list_reminders: "What reminders are waiting?",
    remind_me: "Remind me at 4:30 to call Dana", notify_phone: "Send the shopping list to my phone", notify_family: "Tell Riley dinner's at 7",
    text_me: "Text me the summary", mcp_shelf: "What tools can you use?", mcp_search: "Find me a tool for invoicing", mcp_connect: "Connect Notion",
    subscription_sweep: "Sweep my email for subscriptions", draft_cancellations: "Draft cancellations for ",
    mission_start: "Run the fleet on ", mission_status: "How are the missions going?", teardown_site: "Reverse engineer ",
    teardown_status: "How is the teardown going?", reflex_status: "How are your reflexes?", phone_call: "Call Luigi's and book a table for four at seven",
    call_me: "Call me with a reminder to ", phone_calls: "Any calls today?", computer_takeover: "Take the wheel and ", list_computers: "Which computers can you drive?",
  };
  const STATE = { results: [], searchQ: "", staged: null, note: "", comp: null, compNote: "", listNote: "" };

  const repaint = () => { P.close(); P.show("tools"); };   // re-open = re-render with fresh data (search state is kept above)
  const pill = (api, text, cls) => api.h("span", { class: "pill " + (cls || ""), text });
  const groupName = (g) => GROUPS[g] || GROUPS[String(g).split(":")[0]] || g.replace(/^mcp:/, "App: ");
  const who = () => (P.api.J.person ? P.api.J.person() : "guest");

  function putInBox(text, send) {
    const q = document.getElementById("q") || document.getElementById("j-input");
    if (send) { P.api.ask(text); P.close(); return; }
    if (q) { q.value = text; q.focus(); q.setSelectionRange(text.length, text.length); }
    P.close();
  }

  // ---------------------------------------------------------------- SETUP
  // LISTS: one chooser for the to-do list, one for the shopping list. A place that is not connected is listed with the
  // reason and cannot be picked. The same choice by voice: "keep my to-do list in Google".
  function listsSection(api, L) {
    if (!L || !L.kinds) return [];
    const out = [api.h("div", { class: "sec", text: "Lists" })];
    const note = api.h("div", { class: "s", text: STATE.listNote || "" });
    STATE.listNote = "";
    const card = api.h("div", { class: "card" });
    for (const [kind, k] of Object.entries(L.kinds)) {
      const sel = api.h("select", { class: "pin", style: "width:auto;min-width:190px", "aria-label": "Where the " + k.label + " is kept", "data-kind": kind });
      for (const p of L.places || []) {
        const o = api.h("option", { value: p.id, text: p.label + (p.ready ? "" : " (not connected)") });
        if (!p.ready && p.id !== k.where) o.disabled = true;
        if (p.id === k.where) o.selected = true;
        sel.append(o);
      }
      sel.addEventListener("change", async () => {
        try { await api.post("/api/lists", { kind, where: sel.value }); STATE.listNote = "Saved. Your " + k.label + " is kept in " + sel.options[sel.selectedIndex].text + "."; }
        catch (e) { STATE.listNote = "Not changed: " + (e.message || e); }
        repaint();
      });
      card.append(api.h("div", { class: "row", style: "margin:4px 0" },
        api.h("div", { class: "grow t", text: "Your " + k.label }), sel));
    }
    const off = (L.places || []).filter((p) => !p.ready && p.why);
    card.append(api.h("div", { class: "s", text: "Each person chooses their own. Or say: \"keep my to-do list in Google\"." }));
    for (const p of off) card.append(api.h("div", { class: "s", text: p.label + ": " + p.why + "." }));
    if (note.textContent) card.append(note);
    out.push(card);
    return out;
  }

  function setupSection(api, d) {
    const out = [];
    const order = [["missing", "To do"], ["off", "Optional, not set up"], ["ready", "Ready"]];
    const g = d.live && d.live.google || {};
    for (const [state, label] of order) {
      const items = (d.checklist || []).filter((i) => i.state === state);
      if (!items.length) continue;
      out.push(api.h("div", { class: "sec", text: `${label} (${items.length})` }));
      for (const i of items) {
        const card = api.h("div", { class: "card" },
          api.h("div", { class: "row" },
            api.h("div", { class: "t grow", text: i.tool }),
            pill(api, i.kind, state === "ready" ? "ok" : KIND[i.kind] || ""),
            pill(api, state === "missing" ? "to do" : state === "off" ? "optional" : "ready", state === "missing" ? "warn" : state === "ready" ? "ok" : "off")));
        if (state !== "ready") {
          card.append(api.h("div", { class: "s", text: i.how }));
          if ((i.kind.endsWith("key") || i.kind === "setting") && (i.missing || []).length)
            card.append(api.h("div", { class: "s", text: "Typed on the hub, never here: sudo ./deploy/install.sh --keys" }));
          if (i.id === "google_signin" && g.configured && !g.connected)
            card.append(api.h("div", { class: "row", style: "margin-top:6px" },
              api.h("a", { class: "act", href: "/oauth/google/start", target: "_blank", rel: "noopener", text: "Sign in with Google" })));
        }
        out.push(card);
      }
    }
    return out;
  }

  // ---------------------------------------------------------------- COMPUTERS (screen takeover)
  function thisOS() {
    const p = ((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || navigator.userAgent || "").toLowerCase();
    if (/iphone|ipad|android/.test((navigator.userAgent || "").toLowerCase())) return "phone";
    if (p.includes("mac")) return "mac";
    if (p.includes("win")) return "windows";
    return "other";
  }
  const FIRST_RUN = {
    mac: ["Open the downloaded zip; a “Jarvis Hands” folder appears in Downloads.",
          "Right-click “Jarvis Hands.command” → Open → Open (only the first time: it isn't signed by Apple).",
          "Follow the window: it installs the helper, opens two settings (turn on Python in Screen & System Audio Recording and in Accessibility), and shows a 6-digit code.",
          "Come back here: the computer appears under Waiting with the same code. Press Pair and say yes."],
    windows: ["Open the downloaded zip and drag the “Jarvis Hands” folder to your Desktop (Extract all).",
              "Double-click “Install Jarvis Hands.cmd”. If Windows warns: More info → Run anyway (only the first time: it isn't signed).",
              "Approve the one Windows permission prompt (it opens port 4711 to your local network only), then note the 6-digit code.",
              "Come back here: the computer appears under Waiting with the same code. Press Pair and say yes."],
  };

  async function compAct(api, row, what, confirm) {
    try {
      const r = await api.post(`/api/computers/${what}`, { id: row.id, person: who(), confirm: !!confirm });
      if (r.needs_confirmation) STATE.comp = { id: row.id, what, summary: r.summary };
      else { STATE.comp = null; STATE.compNote = r.say || (r.ok ? "Done." : r.error || "That didn't go through."); }
    } catch (e) { STATE.comp = null; STATE.compNote = "That didn't go through: " + (e.message || e); }
    repaint();
  }

  function computersSection(api, c) {
    if (!c) return [];
    const out = [api.h("div", { class: "sec", text: "Computers (screen takeover)" })];
    const m = c.model || {};
    out.push(api.h("div", { class: "card" }, api.h("div", { class: "row" },
      api.h("div", { class: "grow" }, api.h("div", { class: "t", text: "Screen model" }),
        api.h("div", { class: "s", text: `${m.name || "UI-TARS"} at ${m.url || "?"}` + (m.ok ? "" : ` (not answering: ${m.why || "unknown"})`) })),
      pill(api, m.ok ? "ready" : "not answering", m.ok ? "ok" : "warn"))));
    if (STATE.comp) {
      const s = STATE.comp, row = (c.computers || []).find((x) => x.id === s.id) || { id: s.id };
      out.push(api.h("div", { class: "card" }, api.h("div", { class: "t", text: "Before I do that, sir:" }), api.h("div", { class: "s", text: s.summary }),
        api.h("div", { class: "row", style: "margin-top:8px" },
          api.h("button", { class: "act", type: "button", text: s.what === "pair" ? "Yes, the codes match: pair it" : "Yes, unpair it", onclick: () => compAct(api, row, s.what, true) }),
          api.h("button", { class: "act", type: "button", text: "Cancel", onclick: () => { STATE.comp = null; repaint(); } }))));
    }
    const waiting = (c.computers || []).filter((x) => x.state === "waiting");
    const done = (c.computers || []).filter((x) => x.state === "paired");
    for (const x of waiting) {
      out.push(api.h("div", { class: "card" },
        api.h("div", { class: "row" }, api.h("div", { class: "t grow", text: `${x.name}` }), pill(api, x.os === "windows" ? "Windows" : "Mac", ""), pill(api, "waiting to pair", "warn")),
        api.h("div", { class: "s", text: "Pair only if this computer's screen shows the same code:" }),
        api.h("div", { style: "font:600 26px ui-monospace,Menlo,monospace;letter-spacing:.18em;margin:6px 0", text: `${String(x.code).slice(0, 3)} ${String(x.code).slice(3)}` }),
        api.h("div", { class: "row" }, api.h("button", { class: "act", type: "button", text: "Pair", onclick: () => compAct(api, x, "pair") }))));
    }
    for (const x of done) {
      out.push(api.h("div", { class: "card" }, api.h("div", { class: "row" },
        api.h("div", { class: "grow" }, api.h("div", { class: "t", text: x.name }),
          api.h("div", { class: "s", text: `${x.os === "windows" ? "Windows" : "Mac"} · ${x.ip}` + (x.screen && x.screen.length ? ` · ${x.screen[0]}×${x.screen[1]}` : "") })),
        x.you ? pill(api, "this computer", "") : null,
        pill(api, x.online ? "online" : "offline", x.online ? "ok" : "off"),
        api.h("button", { class: "act", type: "button", text: "Unpair", onclick: () => compAct(api, x, "unpair") }))));
    }
    if (!waiting.length && !done.length) out.push(api.h("div", { class: "s", text: "No computers yet. Set one up below, on the computer itself." }));
    const os = thisOS(), here = (c.computers || []).find((x) => x.you);
    const setup = api.h("details", { class: "card" }, api.h("summary", { class: "t", style: "cursor:pointer", text: here ? `This computer: ${here.name} (${here.state})` : "Set up this computer for takeover" }));
    if (os === "mac" || os === "windows") {
      setup.append(api.h("div", { class: "s", text: `Downloads a small helper from your Jarvis (nothing from the internet) for this ${os === "mac" ? "Mac" : "PC"}. It only does what Jarvis says during a takeover you approved, and lets go when you move the mouse or hold Esc.` }),
        api.h("div", { class: "row", style: "margin:8px 0" },
          api.h("a", { class: "act", href: `/agent/download?os=${os}`, download: "", text: `Download Jarvis Hands for ${os === "mac" ? "Mac" : "Windows"}` }),
          api.h("a", { class: "act", href: `/agent/uninstall?os=${os}`, download: "", text: "Uninstaller" })),
        api.h("ol", { class: "s", style: "margin:4px 0 0 18px;padding:0" }, ...FIRST_RUN[os].map((t) => api.h("li", { text: t }))));
    } else {
      setup.append(api.h("div", { class: "s", text: "Open this panel on the Mac or Windows PC you want Jarvis to drive, and download the helper there." }),
        api.h("div", { class: "row", style: "margin-top:6px" },
          api.h("a", { class: "act", href: "/agent/download?os=mac", download: "", text: "Mac helper" }),
          api.h("a", { class: "act", href: "/agent/download?os=windows", download: "", text: "Windows helper" })));
    }
    if (!here && !waiting.length && !done.length) setup.open = true;
    out.push(setup);
    return out;
  }

  // ---------------------------------------------------------------- APPS (MCP)
  async function connect(api, row, btn) {
    const w = window.open("about:blank", "_blank");          // opened inside the click, or the popup blocker eats it
    if (w) w.opener = null;                                  // the sign-in site can't steer this tab back
    btn.disabled = true;
    try {
      const r = await api.post("/api/mcp/connect", { server: row.id, person: who() });
      if (r.link && /^\/oauth\/mcp\/start\?/.test(r.link)) {
        if (w) w.location.href = r.link; else location.assign(r.link);
        api.toast(`Sign in to ${row.name} in the new tab, sir.`);
        return;
      }
      if (w) w.close();
      api.toast(r.ok ? (r.say || `${row.name} connected.`) : `${row.name}: ${r.error || "did not connect"}`);
    } catch (e) {
      if (w) w.close();
      api.toast(`${row.name}: ${e.message || e}`);
    }
    repaint();                       // repaint
  }

  async function disconnect(api, row) {
    try {
      const r = await api.post("/api/mcp/disconnect", { server: row.id, person: who() });
      api.toast(r.say || r.error || "Disconnected.");
    } catch (e) { api.toast(String(e.message || e)); }
    repaint();
  }

  async function search(api, q) {
    STATE.searchQ = q; STATE.staged = null;
    try {
      const r = await api.get("/api/mcp/search?q=" + encodeURIComponent(q));
      STATE.results = r.ok ? r.results || [] : [];
      STATE.note = r.ok ? (STATE.results.length ? "" : "Nothing found for that.") : (r.error || "The registry did not answer.");
    } catch (e) { STATE.results = []; STATE.note = String(e.message || e); }
    repaint();
  }

  async function install(api, name, confirm) {
    try {
      const r = await api.post("/api/mcp/install", { name, person: who(), confirm: !!confirm });
      if (r.needs_confirmation) { STATE.staged = { name, summary: r.summary }; }
      else { STATE.staged = null; api.toast(r.ok ? (r.say || `${name} added.`) : `${name}: ${r.error || "not installed"}`); }
    } catch (e) { STATE.staged = null; api.toast(String(e.message || e)); }
    repaint();
  }

  function appsSection(api, m) {
    const out = [api.h("div", { class: "sec", text: "Apps (MCP)" })];
    const shelf = (m && m.shelf) || [];
    if (!shelf.length) out.push(api.h("div", { class: "empty", text: "The app shelf is empty." }));
    for (const row of shelf) {
      if (row.builtin && !row.connected && !row.switched_on) {     // Jarvis talks to Home Assistant directly already
        out.push(api.h("div", { class: "card" },
          api.h("div", { class: "row" }, api.h("div", { class: "t grow", text: row.name }), pill(api, "connected (built in)", "ok")),
          api.h("div", { class: "s", text: "Jarvis already controls your house through its own Home Assistant link. Nothing to connect here." })));
        continue;
      }
      const state = row.connected ? ["connected", "ok"] : row.switched_on ? (row.signed_in === false ? ["needs sign-in", "warn"] : ["starting", "warn"]) : ["not connected", "off"];
      const btns = api.h("div", { class: "row" });
      if (row.connected || row.switched_on) btns.append(api.h("button", { class: "act", type: "button", text: "Disconnect", onclick: () => disconnect(api, row) }));
      if (!row.connected) btns.append(api.h("button", { class: "act", type: "button", text: row.signed_in === false || !row.switched_on ? "Connect" : "Retry", onclick: (e) => connect(api, row, e.currentTarget) }));
      out.push(api.h("div", { class: "card" },
        api.h("div", { class: "row" }, api.h("div", { class: "t grow", text: row.name }), pill(api, state[0], state[1]),
          row.tools ? pill(api, `${row.tools} tools`, "") : null),
        row.about ? api.h("div", { class: "s", text: row.about }) : null,
        api.h("div", { style: "margin-top:6px" }, btns)));
    }
    // registry search
    const input = api.h("input", { class: "pin", placeholder: "Find an app for… (invoicing, trello, weather)", value: STATE.searchQ, maxlength: "120" });
    input.addEventListener("keydown", (e) => { if (e.key === "Enter" && input.value.trim()) search(api, input.value.trim()); });
    out.push(api.h("div", { class: "sec", text: "Find more" }),
      api.h("div", { class: "row" }, api.h("div", { class: "grow" }, input),
        api.h("button", { class: "act", type: "button", text: "Search", onclick: () => input.value.trim() && search(api, input.value.trim()) })));
    if (STATE.note) out.push(api.h("div", { class: "s", style: "margin:6px 2px", text: STATE.note }));
    for (const r of STATE.results) {
      const card = api.h("div", { class: "card" },
        api.h("div", { class: "row" }, api.h("div", { class: "t grow", text: r.name }), pill(api, r.kind, String(r.kind).startsWith("package") ? "warn" : "")),
        r.about ? api.h("div", { class: "s", text: r.about }) : null);
      if (STATE.staged && STATE.staged.name === r.name) {
        card.append(api.h("div", { class: "s", style: "margin-top:6px", text: "Jarvis asks first: " + (STATE.staged.summary || `install ${r.name}`) + "." }),
          api.h("div", { class: "row", style: "margin-top:6px" },
            api.h("button", { class: "act", type: "button", text: "Yes, install it", onclick: () => install(api, r.name, true) }),
            api.h("button", { class: "act", type: "button", text: "Cancel", onclick: () => { STATE.staged = null; repaint(); } })));
      } else {
        card.append(api.h("div", { class: "row", style: "margin-top:6px" }, api.h("button", { class: "act", type: "button", text: "Install", onclick: () => install(api, r.name, false) })));
      }
      out.push(card);
    }
    return out;
  }

  // ---------------------------------------------------------------- ALL TOOLS
  function toolsSection(api, d) {
    const by = {};
    for (const t of d.tools || []) (by[t.group] = by[t.group] || []).push(t);
    const out = [api.h("div", { class: "sec", text: `All tools (${(d.tools || []).filter((t) => t.available).length} on of ${(d.tools || []).length})` })];
    const names = Object.keys(by).sort((a, b) => groupName(a).localeCompare(groupName(b)));
    for (const g of names) {
      const list = by[g];
      const on = list.filter((t) => t.available).length;
      const det = api.h("details", { class: "card" });
      det.append(api.h("summary", { class: "row", style: "cursor:pointer" }, api.h("span", { class: "t grow", text: groupName(g) }),
        pill(api, on ? `${on} on` : "waiting", on ? "ok" : "off"), pill(api, `${list.length}`, "")));
      for (const t of list) {
        const ex = EXAMPLES[t.name];
        const row = api.h("div", { style: "margin:8px 0 4px;padding-top:8px;border-top:1px solid var(--edge)" },
          api.h("div", { class: "row" }, api.h("code", { class: "grow", text: t.name }),
            t.asks_first ? pill(api, "asks first", "warn") : null, pill(api, t.available ? "on" : "waiting", t.available ? "ok" : "off")),
          api.h("div", { class: "s", text: t.description }));
        if (ex && t.available) {
          const read = t.risk === "read";
          row.append(api.h("div", { class: "row", style: "margin-top:4px" },
            api.h("button", { class: "act", type: "button", text: read ? `Try: “${ex}”` : `Put in the box: “${ex.trim()}…”`,
              title: read ? "Asks Jarvis now (look-ups only)" : "Puts an example in the question box; nothing runs until you send it",
              onclick: () => putInBox(ex, read && !/\s$/.test(ex)) })));
        }
        det.append(row);
      }
      out.push(det);
    }
    return out;
  }

  // "set up this computer (for takeover)" opens the panel at the Computers section
  if (P.api.J.voiceRoutes) P.api.J.voiceRoutes.unshift({ name: "computer-setup",
    pattern: /^\s*(?:jarvis[,\s]+)?(?:set up|setup|pair|add) (?:this|my) (?:computer|mac|pc|laptop)\b/i,
    handler: async () => { P.show("tools"); return { answer: "Here you are, sir: Computers, in the Tools panel. Download the helper on this computer and compare the codes." }; } });

  P.register({
    id: "tools", icon: "🔌", label: "Tools", title: "Tools",
    words: /^\s*(?:jarvis[,\s]+)?(?:open|show)\b.*\btools?\b|\bthe armou?ry\b/i,
    async render(body, api) {
      const [d, m, c, L] = await Promise.all([api.get("/api/setup"), api.get("/api/mcp").catch(() => null), api.get("/api/computers").catch(() => null),
        api.get("/api/lists").catch(() => null)]);
      const todo = (d.checklist || []).filter((i) => i.state === "missing").length;
      const head = api.h("div", { class: "row" },
        api.h("div", { class: "s grow", text: todo ? `${todo} thing${todo === 1 ? "" : "s"} to set up. Everything else below is ready or optional.` : "Nothing waiting. Optional extras are below." }),
        api.h("button", { class: "act", type: "button", text: "↻ Refresh", onclick: () => { repaint(); } }));
      const note = STATE.compNote ? api.h("div", { class: "card" }, api.h("div", { class: "s", text: STATE.compNote })) : null;
      STATE.compNote = "";
      body.replaceChildren(head, ...(note ? [note] : []), ...listsSection(api, L), ...setupSection(api, d), ...computersSection(api, c), ...appsSection(api, m), ...toolsSection(api, d));
    },
    async badge(api) {
      const d = await api.get("/api/setup");
      const n = new Set((d.checklist || []).filter((i) => i.state === "missing").map((i) => i.tool)).size;
      return n || "";
    },
  });
})();
