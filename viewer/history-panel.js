// history-panel.js: the 🕘 History panel (1.15.0). What you asked and what Jarvis answered, newest at the bottom.
//   The answer bubble shows one answer and fades; this is where the earlier ones are.
//   It is the same conversation the Jarvis app shows (GET /api/v1/messages): what was asked on this page (marked
//   "page"), in the app ("phone"), and the reminders and notes Jarvis sent by himself.
//   Kept on the hub, per person: it is still here after a refresh, on another browser, and on the phone.
// Every server string is set as text (api.h), never as HTML. No outside addresses, no sound.
(function () {
  "use strict";
  const P = window.JarvisPanels; if (!P) return;

  const PAGE = 50;
  const FROM = { page: "page", app: "phone" };
  const S = { msgs: [], latest: 0, more: false, list: null, who: null };
  const who = () => (P.api.J.person ? P.api.J.person() : "guest");
  const url = (q) => "/api/v1/messages?" + q + "&person=" + encodeURIComponent(who());

  function textOf(m) {
    return (m.parts || []).map((p) => {
      if (p.type === "text") return p.text || "";
      if (p.type === "link") return (p.title ? p.title + " " : "") + (p.url || "");
      if (p.type === "image") return "(a photo)";
      if (p.type === "location") return "(a location" + (p.label ? ": " + p.label : "") + ")";
      return "";
    }).filter(Boolean).join("\n");
  }
  function when(t) {
    const d = new Date((t || 0) * 1000), now = new Date();
    const time = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    return d.toDateString() === now.toDateString() ? time : d.toLocaleDateString([], { month: "short", day: "numeric" }) + ", " + time;
  }
  function card(api, m) {
    const mine = m.role === "user";
    const from = FROM[m.source] || (mine ? "" : (m.title || ""));
    return api.h("div", { class: "card hp-" + (mine ? "me" : "j"), "data-seq": String(m.seq) },
      api.h("div", { class: "row" },
        api.h("div", { class: "grow t", text: mine ? "You" : "Jarvis" }),
        from ? api.h("span", { class: "pill", text: from }) : null,
        api.h("span", { class: "s", text: when(m.created) })),
      api.h("div", { class: "hp-text", text: textOf(m) || "(nothing to show)" }),
      ...(m.links || []).filter((l) => l && /^https?:\/\//i.test(l.url || "")).map((l) =>
        api.h("div", { class: "s" }, api.h("a", { class: "act", href: l.url, target: "_blank", rel: "noopener noreferrer", text: l.title || l.url }))));
  }
  const atBottom = (el) => el.scrollHeight - el.scrollTop - el.clientHeight < 60;

  function paintAll(body, api) {
    const earlier = S.more ? api.h("div", { class: "empty" },
      api.h("button", { class: "act", type: "button", text: "Show earlier", onclick: () => older(body, api) })) : null;
    S.list = api.h("div", { id: "hp-list" }, ...S.msgs.map((m) => card(api, m)));
    body.replaceChildren(...(earlier ? [earlier] : []),
      S.msgs.length ? S.list : api.h("div", { class: "empty", text: "Nothing yet. Ask Jarvis something and it will be kept here." }));
    if (!S.msgs.length) S.list = null;
  }
  async function first(body, api) {
    const d = await api.get(url("limit=" + PAGE));
    S.msgs = d.messages || []; S.latest = d.latest || 0; S.who = who();
    S.more = S.msgs.length >= PAGE;
    paintAll(body, api);
    body.scrollTop = body.scrollHeight;
  }
  async function newer(body, api) {
    const d = await api.get(url("after=" + S.latest + "&limit=200"));
    const fresh = (d.messages || []).filter((m) => m.seq > S.latest);
    if (!fresh.length) return;
    const stick = atBottom(body);
    S.msgs.push(...fresh); S.latest = fresh[fresh.length - 1].seq;
    if (!S.list) { paintAll(body, api); body.scrollTop = body.scrollHeight; return; }
    S.list.append(...fresh.map((m) => card(api, m)));
    if (stick) body.scrollTop = body.scrollHeight;
  }
  async function older(body, api) {
    if (!S.msgs.length) return;
    let d;
    try { d = await api.get(url("before=" + S.msgs[0].seq + "&limit=" + PAGE)); } catch (e) { api.toast("Couldn't load earlier ones: " + (e.message || e)); return; }
    const old = d.messages || [];
    S.more = old.length >= PAGE;
    const height = body.scrollHeight;
    S.msgs = old.concat(S.msgs);
    paintAll(body, api);
    body.scrollTop = body.scrollHeight - height;          // stay on the message that was at the top
  }

  const css = document.createElement("style");
  css.textContent = `
  #jpanel .hp-text { margin-top: 4px; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.5; font-size: 13.5px; }
  #jpanel .card.hp-me { background: rgba(52,211,153,.07); margin-left: 28px; }
  #jpanel .card.hp-j { margin-right: 28px; }`;
  document.head.appendChild(css);

  P.register({
    id: "history", icon: "🕘", label: "History", title: "History",
    words: /^\s*(?:jarvis[,\s]+)?(?:open|show|pull up)\s+(?:me\s+)?(?:the\s+|my\s+|our\s+)?(?:history|conversation|chat history|chat log)(?:\s+panel)?\s*[.!?]*$/i,
    refresh: 4000,
    // the frame shows "Loading…" each time the panel opens, so a list of ours in the body means: only fetch what is new
    render: (body, api) => (S.list && body.contains(S.list) && S.who === who()) ? newer(body, api) : first(body, api),
  });
})();
