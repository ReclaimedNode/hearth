// help-panel.js: the ❓ Help panel (1.18.0). "What can I say?" Things to ask, by subject, in plain words.
//   Only subjects this Jarvis can actually do are listed first (it reads the same list as the Tools panel, /api/setup);
//   the ones still waiting for a key or a connection are named at the bottom, with where to set them up.
//   Tapping an example that only looks something up asks it straight away. Anything that changes something is put in
//   the question box instead, and nothing happens until you send it.
// Every string is set as text (api.h), never as HTML. No outside addresses, no sound.
(function () {
  "use strict";
  const P = window.JarvisPanels; if (!P) return;

  // subject, the tools that make it work (any one being on is enough; none = always there), examples.
  // An example is [words, true] when it only looks something up (asked at once), or [words] when it is put in the box.
  const SUBJECTS = [
    { t: "Just ask", s: "Anything in your notes, or anything at all.", needs: [],
      ex: [["What do my notes say about the garden?", true], ["Give me a recipe for banana bread", true], ["Summarize this for me: "]] },
    { t: "Lists", s: "A to-do list and a shopping list. They can live in Jarvis, Home Assistant or Google Tasks.", needs: ["todo_show"],
      ex: [["What's on my to-do list?", true], ["What's on the shopping list?", true], ["Add milk to the shopping list"], ["Add call the dentist to my to-do list"],
        ["Take milk off the shopping list"], ["Where are my lists kept?", true]] },
    { t: "Reminders", s: "Jarvis tells you at the time, here and on your phone.", needs: ["remind_me"],
      ex: [["Remind me at 4:30 to call Dana"], ["Remind me tomorrow morning to take the bins out"], ["What reminders are waiting?", true]] },
    { t: "The house", s: "Lights, locks, doors and anything else in Home Assistant.", needs: ["ha_find", "ha_control"],
      ex: [["Is the garage door open?", true], ["Which lights are on?", true], ["Turn off the kitchen lights"], ["Lock the front door"]] },
    { t: "Email and calendar", s: "Your own Google account.", needs: ["gmail_unread", "gcal_events"],
      ex: [["Any unread email?", true], ["What's on my calendar tomorrow?", true], ["Add lunch with Mike on Friday at noon"],
        ["Draft a reply to Dana saying Thursday works"]] },
    { t: "Messages to people", s: "A note to someone's phone, or to yourself.", needs: ["notify_family", "notify_phone", "text_me"],
      ex: [["Tell Riley dinner's at 7"], ["Send the shopping list to my phone"], ["Text me the summary"]] },
    { t: "Things to remember", s: "File a thought, keep track of what you are waiting on.", needs: ["capture", "open_loops"],
      ex: [["File this: "], ["What am I waiting on?", true], ["I called Dana back"], ["What's my history with Mike?", true]] },
    { t: "Phone calls", s: "Jarvis makes the call and tells you how it went.", needs: ["phone_call"],
      ex: [["Call Luigi's and book a table for four at seven"], ["Any calls today?", true]] },
    { t: "Which model is thinking", s: "Switch between the models you have.", needs: ["switch_brain"],
      ex: [["Which brain are you using?", true], ["Switch to "], ["Back to your usual brain"]] },
    { t: "How Jarvis talks", s: "Humour, formality and what he calls you.", needs: ["persona_status"],
      ex: [["What are your personality settings?", true], ["Set humor to 90%"], ["Call me "]] },
    { t: "Looking after Jarvis", s: "Updates, from a grown-up's Jarvis.", needs: ["check_update"],
      ex: [["Is there an update?", true], ["Update yourself"]] },
  ];
  const PANELS = [["Open history", "what you asked and what he said"], ["Open tools", "what is connected, and what is waiting"]];

  function put(text, send) {
    if (send) { P.api.ask(text); P.close(); return; }
    const q = document.getElementById("q") || document.getElementById("j-input");
    if (q) { q.value = text; q.focus(); q.setSelectionRange(text.length, text.length); }
    P.close();
  }
  function subject(api, s) {
    const card = api.h("div", { class: "card" }, api.h("div", { class: "t", text: s.t }), api.h("div", { class: "s", text: s.s }));
    const row = api.h("div", { class: "hl-ex" });
    for (const [words, look] of s.ex) {
      const open = /\s$/.test(words);                       // ends in a space: you finish the sentence
      row.append(api.h("button", { class: "act", type: "button", text: "“" + words.trim() + (open ? "…" : "") + "”",
        title: look ? "Asks Jarvis now" : "Puts this in the question box; nothing happens until you send it",
        onclick: () => put(words, !!look && !open) }));
    }
    card.append(row);
    return card;
  }

  const css = document.createElement("style");
  css.textContent = `
  #jpanel .hl-ex { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  #jpanel .hl-ex .act { text-align: left; white-space: normal; }`;
  document.head.appendChild(css);

  P.register({
    id: "help", icon: "❓", label: "Help", title: "What can I say?", say: "Here is what you can ask, sir.",
    words: /^\s*(?:jarvis[,\s]+)?(?:help|help me|what can i (?:say|ask)(?: you)?|what can you do(?: for me)?|what do you do|(?:open|show)\s+(?:me\s+)?(?:the\s+)?(?:help|examples)(?:\s+panel)?)\s*[.!?]*$/i,
    async render(body, api) {
      const d = await api.get("/api/setup").catch(() => ({}));
      const known = Array.isArray(d.tools);
      const on = new Set((d.tools || []).filter((t) => t.available).map((t) => t.name));
      const ready = (s) => !s.needs.length || !known || s.needs.some((n) => on.has(n));
      const out = [api.h("div", { class: "s", text: "Say it or type it, in your own words. These are only examples. Tap one to try it: " +
        "a question is asked straight away, anything that changes something waits in the box until you send it." })];
      if (window.__tour) out.push(api.h("div", { class: "card" }, api.h("div", { class: "row" },
        api.h("button", { class: "act", type: "button", text: "Show me around", onclick: () => { P.close(); window.__tour.start(); } }),
        api.h("span", { class: "s grow", text: "What the main buttons do, one after another" }))));
      for (const s of SUBJECTS.filter(ready)) out.push(subject(api, s));
      const waiting = SUBJECTS.filter((s) => !ready(s));
      if (waiting.length) {
        out.push(api.h("div", { class: "sec", text: "Not set up yet" }));
        out.push(api.h("div", { class: "card" },
          api.h("div", { class: "s", text: waiting.map((s) => s.t).join(" · ") }),
          api.h("div", { class: "row", style: "margin-top:6px" },
            api.h("button", { class: "act", type: "button", text: "See what each one needs", onclick: () => { P.close(); P.show("tools"); } }))));
      }
      out.push(api.h("div", { class: "sec", text: "Panels" }));
      out.push(api.h("div", { class: "card" }, ...PANELS.map(([words, what]) => api.h("div", { class: "row" },
        api.h("button", { class: "act", type: "button", text: "“" + words + "”", onclick: () => put(words, true) }),
        api.h("span", { class: "s grow", text: what })))));
      body.replaceChildren(...out);
    },
  });
})();
