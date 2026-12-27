// teardown.js: taking a website apart, on the main page. Written for this project (2.0.0).
//
// What it does: hears "take apart igloo dot inc", shows the work going on in a panel, and puts the finished write-up on
// screen, where Jarvis can read it out section by section.
//
//   understand(sentence)   one place that decides what was meant (or null: not ours). Pure, so it can be tested alone.
//   the panel              one view, {title, lines, done, error, result}, drawn the same for a site and for a mission.
//   the reader             the whole note. Built from page elements, never from HTML text, so a note cannot run anything.
//
// Server: POST /teardown {target, question, then_build} -> {id, ack} | {error}    POST /teardown/dispatch, for a site named in words
//         GET  /teardown/status?id=&since= -> {status, events: [{step, state, detail}], next, result, error}   POST /teardown/cancel {id}
//         GET  /teardown/note?rel=|hint= -> {rel, label, markdown, assets}         POST /teardown/summary {rel} -> {sections, closing}

// ---------------------------------------------------------------- what was meant
const LEAD = /^\s*(?:(?:hey|ok|okay|now|so|and|then|please|jarvis|can you|could you|would you|will you|i want you to|i'?d like you to|let'?s|let me|go ahead and)[,!]?\s+)+/i;
const TRAIL = /(?:[\s,]+(?:please|now|again|too|sir|jarvis|for me|real quick|quickly|out loud|aloud|to me))*[\s.!?]*$/i;
const NOTE = "tear ?-?downs?";
const WHICH = "(?:(?:the|that|this|my|our|last|latest|previous|earlier|recent|full|whole|entire|complete|website|site) )*";
const ABOUT = "(?:\\s+(?:notes?|report))?(?:\\s+(?:of|for|on|about)\\s+(.+))?$";
const say = (verbs) => new RegExp("^(?:" + verbs + ")\\s+(?:me\\s+)?" + WHICH + NOTE + ABOUT, "i");
const ON_NOTE = [
  ["stop", say("stop|cancel|abort|quit|call off")],
  ["hide", say("close|hide|dismiss|put away|get rid of")],
  ["tell", say("summari[sz]e|explain|walk me through|talk me through|take me through|read me|(?:give me |do )?(?:a |the )?(?:quick |short |brief )?(?:summary|rundown|overview|walk ?through) of")],
  ["show", say("show|open|bring up|pull up|put up|read|see")],
];
const TELL_IT = /^(?:summari[sz]e|walk me through|talk me through|explain|(?:give me )?(?:a |the )?(?:quick |short |brief )?(?:summary|rundown|overview) of) (?:it|that|this)$/i;

// A site: a typed address, a spoken one ("igloo dot inc slash about"), or the machine itself. "End of the week. Then" is not one.
const ADDRESS = /(?:https?:\/\/\S+|\blocalhost(?:(?::| colon )\d{2,5})?(?:\/\S*)?|\b[a-z0-9-]+(?:(?:\.| dot )[a-z0-9-]+)*(?:\.| dot )[a-z]{2,24}\b(?:(?:\/| slash )[\w-]+)*|\b(?:this|the current) (?:web ?site|site|web ?page|page|tab)\b)/i;
const SITE_WORD = /\b(?:web ?site|site|web ?page|home ?page|landing page|web app)\b/i;
const TAKE_APART = /\b(?:reverse[- ]?engineer(?:ing)?|tear(?:ing)? down|tear ?down(?: of)?|take apart|taking apart|pick apart|pull apart|dissect(?:ing)?|x-?ray|deconstruct(?:ing)?|decompile)\b/i;
const LOOK_INTO = /\b(?:break(?:ing)? down|analy[sz]e|inspect|investigate|study|audit|look under the hood of|look into|dig into)\b/i;
const HOW_BUILT = /^(?:tell me |find out |figure out |show me )?(?:how|what)\b.*\b(?:built|made|coded|programmed|put together|tech(?:nology)? stack|stack|framework|library|libraries|(?:do|does|did|pull|pulls|pulled) (?:that|this|it)(?: off)?|work|works|animated?)\b/i;
const OWN_ONE = /\b(?:clone|recreate|re-create|replicate|(?:make|build|create|code)(?: me)? (?:a|an|my own|an original|your own) (?:version|copy|clone|replica|take) (?:of|on))\b/i;
const THEN_BUILD = /(?:,|\band\b|\bthen\b)\s*(?:then\s+)?(?:build|make|create|code|clone|recreate|copy)\b.*$/i;
const PRONOUN = /^(?:it|this|that|them|these|those|one|everything|(?:it|this|that) (?:all|apart|down))$/i;

/** The name of the thing, out of what is left of the sentence. */
function nameOf(rest) {
  return rest.replace(THEN_BUILD, "").replace(TRAIL, "").replace(/^[\s,:]+/, "")
    .replace(/^(?:how|what|which|is|are|was|were|does|do|did|has|'s|tech(?:nology)?|stack|framework|library|libraries|the|my|our|their|that|this|a|an)\b[\s']*/i, "")
    .trim();
}
function siteNamed(rest) {
  let s = rest, was;
  do { was = s; s = nameOf(s); } while (s !== was);
  return s.replace(/\s+(?:is|was|are|were|do|does|did|get|gets|use|uses|using|run|runs|running|built|made|coded|programmed|put together|work|works|animated?)\b.*$/i, "").trim();
}

/** {do: "take", target, exact, build} | {do: "stop" | "hide" | "show" | "tell", name, full} | null. `onScreen`: a teardown is showing, so "it" means that one. */
export function understand(sentence, onScreen = false) {
  const q = String(sentence || "").replace(LEAD, "").replace(TRAIL, "").trim();
  if (!q || q.length > 300) return null;
  for (const [what, re] of ON_NOTE) {
    const m = q.match(re);
    if (!m) continue;
    if ((what === "show" || what === "tell") && m[1] && !m[1].trim()) return null;
    return { do: what === "show" && /\b(?:aloud|out loud|to me)\b/i.test(sentence) ? "tell" : what, name: (m[1] || "").trim(), full: /\b(?:full|whole|entire|complete|notes?|report)\b/i.test(q) };
  }
  if (TELL_IT.test(q)) return onScreen ? { do: "tell", name: "", full: false } : null;

  const at = q.match(ADDRESS), siteWord = SITE_WORD.test(q), own = OWN_ONE.exec(q), build = !!own || THEN_BUILD.test(q);
  const verb = TAKE_APART.exec(q) || ((at || siteWord) && LOOK_INTO.exec(q)) || null;
  if (at && ((own && at.index > own.index) || (verb && at.index > verb.index) || HOW_BUILT.test(q))) return { do: "take", target: at[0], exact: true, build };
  if (own && !siteWord) return null;                          // "make me a copy of the list" is not about a website
  const cue = own || verb;
  if (!cue && !(siteWord && HOW_BUILT.test(q))) return null;
  const target = siteNamed(cue ? q.slice(cue.index + cue[0].length) : q);
  return target && !PRONOUN.test(target) ? { do: "take", target, exact: false, build } : null;
}

// ---------------------------------------------------------------- small helpers
let J = null, OS = null;
const el = (tag, cls, ...kids) => { const n = document.createElement(tag); if (cls) n.className = cls; n.append(...kids.filter((k) => k !== null && k !== undefined && k !== "")); return n; };
const get = (url) => fetch(url).then((r) => r.json()).catch(() => null);
const post = (url, body, ms) => J.post(url, body, ms).catch(() => null);
const status = (t) => { if (J.status) J.status(t); };
const remember = (t) => { try { J.setLastNote(t); } catch { /* nothing to read back, then */ } };
const size = (n) => (n >= 1e5 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round((n || 0) / 1024)) + " KB");
const sentence = (t) => String(t || "").trim().replace(/[.\s]*$/, ".");
const MARK = { wait: "○", run: "●", ok: "✓", warn: "!", fail: "✕", skip: "–" };
const STEPS = { open: "Open the site", load: "Wait for it to load", watch: "Scroll and watch", bundle: "Read its code", shot: "Take a picture",
                assets: "List what it loads", stack: "Work out what it is built with", write: "Write it up" };

// ---------------------------------------------------------------- the panel
let panel = null, view = null, pollTimer = 0;      // view: {kind, id, title, lines: Map(key -> {text, state, detail, times}), done, error, result, since}

function draw() {
  if (!view) return;
  if (!panel) { panel = el("section"); panel.id = "td"; panel.setAttribute("aria-label", "Website teardown"); document.body.append(panel); setInterval(fit, 1000); addEventListener("resize", fit); }
  const shut = el("button", "", "Close"); shut.type = "button"; shut.onclick = close;
  const parts = [el("header", "", el("b", "", "TEARDOWN"), el("span", "name", view.title), shut)];
  const r = view.result;
  if (!r) {
    const lines = [...view.lines.values()].slice(-9);
    parts.push(el("ol", "", ...lines.map((l) => el("li", l.state, el("i", "", MARK[l.state] || "○"), el("span", "", l.text + (l.times > 1 ? " ×" + l.times : "")), l.detail && l.state !== "run" ? el("small", "", l.detail) : null))));
  }
  if (view.error) parts.push(el("p", "bad", sentence(view.error)));
  if (r) {
    parts.push(el("p", "good", "✓ Done" + (r.took_s ? " in " + Math.round(r.took_s) + " seconds" : "")));
    if (r.shot && String(r.shot).startsWith("/teardown/")) { const pic = el("img"); pic.src = r.shot; pic.alt = "How the site looks"; pic.onload = fit; parts.push(pic); }
    const stack = (r.stack || []).slice(0, 10);
    if (stack.length) parts.push(el("h4", "", "Built with"), el("p", "chips", ...stack.map((s) => { const c = el("span", "", s.name + (s.version ? " " + s.version : "")); c.title = s.how || ""; return c; })));
    const c = r.counts;
    if (c) parts.push(el("p", "", `${c.requests || 0} files, ${size(c.bytes)} · ${c.scripts || 0} scripts, ${size(c.script_bytes)}`));
    const read = el("button", "read", "Read it all"); read.type = "button"; read.onclick = () => openNote({ rel: r.rel }); parts.push(read);
  }
  panel.replaceChildren(...parts); panel.hidden = false; fit();
}
/** Keep clear of the answer and of the strip above it: whichever reaches highest is where the panel must end. */
function fit() {
  if (!panel || panel.hidden) return;
  const box = panel.getBoundingClientRect(); let end = innerHeight - 140;
  for (const id of ["jarvis", "rx"]) { const r = document.getElementById(id)?.getBoundingClientRect(); if (r && r.height && r.left < box.right) end = Math.min(end, r.top); }
  const room = Math.max(140, end - box.top - 12); panel.style.maxHeight = room + "px";
  panel.classList.remove("short"); panel.classList.toggle("short", panel.scrollHeight > room);      // tight: the picture gives way first
}
function close() { clearTimeout(pollTimer); if (panel) panel.hidden = true; closeNote(); if (view && !view.done && view.kind === "site") view.quiet = true; }

// ---------------------------------------------------------------- one website
async function take({ target, exact, build }, question) {
  const r = await post(exact ? "/teardown" : "/teardown/dispatch", { target, question, session: J.session, then_build: build }, 20000);
  if (!r) return J.say("The teardown kit didn't answer, sir.");
  if (r.mission && window.__missionAdopt) window.__missionAdopt(r.mission);
  const job = r.teardown || (r.id ? r : null);
  if (job) { watch(job); if (job.ack) await J.say(job.ack); }
  else if (!r.mission) await J.say(r.error || r.answer || "I couldn't start on that site, sir.");
  return undefined;
}
function watch(job) {
  if (!job || !job.id) return;
  clearTimeout(pollTimer);
  view = { kind: "site", id: job.id, title: job.host || job.target || "the site", since: 0, lines: new Map(Object.entries(STEPS).map(([k, text]) => [k, { text, state: "wait" }])) };
  draw(); status("● taking " + view.title + " apart…"); pollTimer = setTimeout(poll, 500, view);
}
function takeIn(v, d) {
  if (d.host) v.title = d.host;
  for (const e of d.events || []) { const l = v.lines.get(e.step); if (l) Object.assign(l, { state: e.state, detail: e.detail || "" }); }
  if (Number.isFinite(d.next)) v.since = d.next;
  if (d.status === "done" && d.result) { v.done = true; v.result = d.result; }
  if (d.status === "error") { v.done = true; v.error = d.error || "something went wrong"; }
}
async function poll(v) {
  const d = await get(`/teardown/status?id=${encodeURIComponent(v.id)}&since=${v.since}`);
  if (v !== view) return;                                     // another one was started, or a past one opened, while we waited
  if (d && !d.error || d && d.status) takeIn(v, d);
  if (!v.quiet || v.done) draw();
  if (!v.done) { pollTimer = setTimeout(poll, !d ? 2500 : document.hidden ? 2500 : 700, v); return; }
  status("");
  if (v.error) await J.say("The teardown stopped, sir: " + sentence(v.error));
  else await finished(v.result, v.title);
}
async function finished(r, title) {
  await addStar(r); remember(r.summary || r.spoken || "");
  await J.say(r.spoken || `I've taken ${title} apart, sir. It's all on screen.`);
  if (r.next_mission) await buildNext(r.next_mission);
}
async function buildNext(mission) {
  if (!window.__missionAdopt) return;
  window.__missionAdopt(mission); await J.say("Now I'm building your own version, sir. I'll test it before I open it.");
}
/** The write-up becomes a star, tied to the one called REA (made first if this is the first teardown). The server has saved both already. */
async function addStar(r) {
  try {
    const all = OS.data.nodes, named = (label) => all.findIndex((n) => String(n.label || "") === label);
    if (!r.label || all.some((n) => (r.rel && n.id === r.rel) || n.label === r.label)) return;
    let hub = named("REA");
    if (hub < 0 && r.concept) {
      const near = r.concept.anchor_label ? named(r.concept.anchor_label) : -1;
      OS.addNote(r.concept.label, r.concept.text, near < 0 ? null : near, r.concept.group || "concept");
      hub = OS.data.nodes.length - 1; await new Promise((ok) => setTimeout(ok, 1800));      // one arrival at a time
    }
    OS.addNote(r.label, r.summary || r.label, hub < 0 ? null : hub, "note");
  } catch (e) { console.warn("[teardown] star", e); }
}

// ---------------------------------------------------------------- the same panel for a mission (missions.js tells us how it goes)
const mission = {
  start(st) {
    clearTimeout(pollTimer);
    const what = String(st.brief || st.title || "").split("|")[0].replace(/^\s*reverse engineer\s*[:—–-]?\s*/i, "").trim();
    view = { kind: "mission", id: st.id, title: what.replace(/\/+$/, "").split("/").pop() || "the site", began: Date.now(), lines: new Map() };
    draw(); status("● taking " + view.title + " apart…");
  },
  event(st, e) {
    if (!view || view.id !== st.id || !e.label || e.kind === "read" && !/\S/.test(e.label)) return;
    const text = String(e.label).replace(/…$/, ""), last = [...view.lines.values()].pop();
    if (last && last.text === text) last.times = (last.times || 1) + 1;
    else { if (last && last.state === "run") last.state = "ok"; view.lines.set(view.lines.size, { text, state: e.kind === "error" ? "fail" : "run" }); }
    draw();
  },
  async done(st) {
    if (!view || view.id !== st.id) return;
    view.done = true; status("");
    if (st.status === "error" || !st.result) view.error = [...view.lines.values()].filter((l) => l.state === "fail").map((l) => l.text).pop() || "it didn't work";
    else view.result = { took_s: (Date.now() - view.began) / 1000, ...st.result };
    draw();
    if (view.result && st.result.next_mission && !st.chained) { st.chained = true; await buildNext(st.result.next_mission); }
  },
};

// ---------------------------------------------------------------- the reader
let sheet = null, noteRel = "", reading = 0;       // reading: a number that changes to stop a read-out
const noteOpen = () => !!sheet && !sheet.hidden;

/** One line of a note's text as page elements: `code`, **bold**, *slanted*, [[a note]], [words](address). */
function inline(text) {
  const out = []; let at = 0;
  for (const m of text.matchAll(/`([^`]+)`|\*\*([^*]+)\*\*|\*([^*\s][^*]*)\*|\[\[(?:[^\]|]+\|)?([^\]]+)\]\]|\[([^\]]+)\]\([^)]*\)/g)) {
    out.push(text.slice(at, m.index)); at = m.index + m[0].length;
    if (m[1]) out.push(el("code", "", m[1])); else if (m[2]) out.push(el("strong", "", m[2])); else if (m[3]) out.push(el("em", "", m[3])); else if (m[4]) out.push(el("mark", "", m[4])); else out.push(m[5]);
  }
  out.push(text.slice(at)); return out;
}
function page(markdown, assets) {
  const top = document.createDocumentFragment(); let list = null;
  for (const line of String(markdown || "").split("\n")) {
    const item = line.match(/^\s*(?:([-*])|\d+[.)])\s+(.+)$/);
    if (item) {
      const tag = item[1] ? "UL" : "OL";
      if (!list || list.tagName !== tag) top.append(list = el(tag));
      list.append(el("li", "", ...inline(item[2]))); continue;
    }
    list = null;
    const head = line.match(/^(#{1,3})\s+(.+)$/), pic = line.match(/^!\[\[([^\]]+)\]\]\s*$/), quote = line.match(/^>\s?(.*)$/);
    if (head) top.append(el("h" + head[1].length, "", ...inline(head[2])));
    else if (pic) { const i = el("img"); i.alt = ""; i.src = "/teardown/asset?rel=" + encodeURIComponent(assets + pic[1]); top.append(i); }
    else if (quote) top.append(el("blockquote", "", ...inline(quote[1])));
    else if (line.trim()) top.append(el("p", "", ...inline(line)));
  }
  return top;
}
async function openNote({ rel, name }) {
  const d = await get("/teardown/note" + (rel ? "?rel=" + encodeURIComponent(rel) : name ? "?hint=" + encodeURIComponent(name) : ""));
  if (!d || d.error || !d.markdown) return null;
  if (!sheet) {
    const shut = el("button", "", "Close"); shut.type = "button"; shut.onclick = closeNote;
    sheet = el("div", "", el("article", "", el("header", "", el("b", "", "TEARDOWN"), el("span", "name"), shut), el("div", "text"))); sheet.id = "td-note";
    sheet.addEventListener("click", (e) => { if (e.target === sheet) closeNote(); });
    addEventListener("keydown", (e) => { if (e.key === "Escape" && noteOpen()) closeNote(); });
    document.body.append(sheet);
  }
  noteRel = d.rel || ""; reading++;
  sheet.querySelector(".name").textContent = String(d.label || "").replace(/^teardown\W+/i, "");
  const text = sheet.querySelector(".text"); text.replaceChildren(page(d.markdown.replace(/^#\s.*\n/, ""), d.assets || "")); sheet.hidden = false; text.scrollTop = 0;
  // "read that out loud" gets the answer, not the whole note
  const answer = [...text.querySelectorAll("h2")].find((h) => /^the answer/i.test(h.textContent)), said = [];
  for (let n = answer ? answer.nextElementSibling : text.firstElementChild; n && n.tagName !== "H2" && said.join(" ").length < 900; n = n.nextElementSibling) said.push(n.textContent);
  if (said.length) remember(said.join(" ").trim());
  return d;
}
function closeNote() { reading++; if (sheet) sheet.hidden = true; }

/** Read the note out, a line or two per section, with the page following along. */
async function readOut(which) {
  if (!await openNote(which)) return J.say("I can't find that teardown, sir.");
  const mine = ++reading, text = sheet.querySelector(".text"), heads = [...text.querySelectorAll("h2")], plain = (t) => String(t || "").trim().toLowerCase(), all = [];
  const light = (h) => heads.forEach((x) => x.classList.toggle("now", x === h));
  status("● reading the teardown…");
  const d = await post("/teardown/summary", { rel: noteRel }, 60000); status("");
  if (mine !== reading) return undefined;
  if (!d || d.error || !(d.sections || []).length) return J.say("I couldn't sum it up, sir" + (d && d.error ? ": " + sentence(d.error) : "."));
  for (const s of d.sections) {
    const h = heads.find((x) => plain(x.textContent) === plain(s.title)); light(h);
    if (h) text.scrollTo({ top: h.offsetTop - 16, behavior: "smooth" });
    all.push(s.say); await J.say(s.say);
    if (mine !== reading) { light(null); return undefined; }
  }
  light(null);
  if (d.closing) { all.push(d.closing); await J.say(d.closing); }
  remember(all.join(" ")); return undefined;
}

// ---------------------------------------------------------------- by voice
const showing = () => noteOpen() || (!!view && !!panel && !panel.hidden);
const current = () => (noteOpen() ? noteRel : view && view.result && view.result.rel) || "";
async function act(q) {
  const w = understand(q, showing());
  if (!w) return undefined;
  if (w.do === "take") return take(w, q);
  if (w.do === "hide") { close(); return J.say("Put away, sir."); }
  if (w.do === "stop") {
    reading++;
    if (!view || view.done || view.kind !== "site") return J.say("Nothing is being taken apart right now, sir.");
    await post("/teardown/cancel", { id: view.id }, 8000); return J.say("Stopping it, sir.");
  }
  const which = w.name ? { name: w.name } : { rel: current() };
  if (w.do === "tell") return readOut(which);
  if (!w.name && !w.full) {                                   // "show me the teardown": the last one's panel, if this server still has it
    const d = await get("/teardown/status");
    if (d && d.result) {
      clearTimeout(pollTimer); view = { kind: "site", id: d.id, title: d.host || "", since: 0, lines: new Map() }; takeIn(view, d); draw();
      return J.say(`The last one, sir: ${view.title}.`);
    }
    if (d && d.status === "running") { if (view && view.id === d.id) { view.quiet = false; draw(); } else watch(d); return J.say("Still working on it, sir."); }
  }
  return J.say(await openNote(which) ? "Here it is, sir." : w.name ? "I can't find that teardown, sir." : "There's no teardown yet, sir. Name a website and I'll take it apart.");
}

const CSS = `
#td{position:fixed;left:286px;top:84px;width:380px;z-index:57;box-sizing:border-box;overflow:hidden auto;padding:14px 16px;border-radius:14px;color:#dbe7ee;
  background:rgba(9,13,20,.92);border:1px solid rgba(120,170,210,.28);box-shadow:0 12px 40px rgba(0,0,0,.5);font:13px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
#td[hidden],#td-note[hidden]{display:none}
#td header,#td-note header{display:flex;align-items:center;gap:10px}
#td header b,#td-note header b,#td h4{font-size:10.5px;letter-spacing:.14em;color:#7fd4ff}
#td .name,#td-note .name{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#fff}
#td button,#td-note button{font:inherit;font-size:12px;color:inherit;background:rgba(255,255,255,.07);border:0;border-radius:8px;padding:4px 11px;cursor:pointer}
#td button:hover,#td-note button:hover{background:rgba(127,212,255,.24)}
#td ol{list-style:none;margin:10px 0 0;padding:0}
#td li{display:flex;gap:9px;padding:2px 0;color:#7e909d} #td li i{width:14px;text-align:center;font-style:normal}
#td li small{margin-left:auto;max-width:130px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#td li.ok i,#td .good{color:#58dca4} #td li.run{color:#fff} #td li.run i{color:#7fd4ff;animation:td-beat 1.2s infinite} #td li.warn i{color:#ffc861} #td li.fail,#td .bad{color:#ff9384}
#td p{margin:10px 0 0} #td h4{margin:12px 0 0} #td img{display:block;width:100%;height:120px;object-fit:cover;object-position:top;border-radius:9px;margin-top:10px} #td.short img{display:none}
#td .chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px} #td .chips span{background:rgba(127,212,255,.13);border-radius:7px;padding:1px 8px;font-size:12px}
#td .read{width:100%;margin-top:12px;padding:8px;color:#06131c;background:#7fd4ff;font-weight:600} #td .read:hover{background:#a9e2ff}
#td-note{position:fixed;inset:0;z-index:90;display:grid;place-items:center;background:rgba(3,6,10,.6)}
#td-note article{display:flex;flex-direction:column;width:min(760px,93vw);max-height:86vh;border-radius:16px;overflow:hidden;color:#d5e0e7;background:#0c121b;border:1px solid rgba(120,170,210,.3);font:15px/1.65 system-ui,-apple-system,"Segoe UI",sans-serif}
#td-note header{padding:13px 18px;border-bottom:1px solid rgba(120,170,210,.18)}
#td-note .text{position:relative;overflow-y:auto;padding:4px 28px 28px}
#td-note h1,#td-note h2,#td-note h3,#td-note strong{color:#fff} #td-note h2{font-size:18px;margin:26px 0 4px;transition:color .3s} #td-note h3{font-size:15px;margin:18px 0 2px} #td-note h2.now{color:#7fd4ff}
#td-note p{margin:8px 0} #td-note code{font:13px ui-monospace,Menlo,monospace;background:rgba(255,255,255,.08);border-radius:5px;padding:1px 5px} #td-note mark{background:none;color:#7fd4ff}
#td-note blockquote{margin:14px 0;padding:10px 16px;border-radius:10px;background:rgba(127,212,255,.09)} #td-note img{max-width:100%;border-radius:10px;margin:12px 0}
@keyframes td-beat{50%{opacity:.3}}
@media (max-width:760px){#td{left:12px;right:12px;width:auto}}
@media (prefers-reduced-motion:reduce){#td li.run i{animation:none}}`;

function start() {
  const css = el("style"); css.textContent = CSS; document.head.append(css);
  const mine = { test: (q) => !!understand(q, showing()), [Symbol.match]: (q) => [q] };      // the page asks test(q), then q.match(this)
  (window.__jarvisRoutes = window.__jarvisRoutes || []).push({ name: "teardown", re: mine, handler: (q) => act(q) });
  window.__teardownAdopt = watch;                             // the brain started one while answering: it has spoken already
  window.__teardownReader = (rel) => openNote({ rel });       // "Read it all" on a mission's card
  window.__teardownBirth = addStar;
  window.__teardownMission = mission;
}
if (typeof window !== "undefined") {
  let tries = 0;
  const wait = setInterval(() => {
    J = window.__jarvis; OS = window.__os;
    if (J && OS && OS.Graph) { clearInterval(wait); start(); } else if (++tries > 600) clearInterval(wait);
  }, 100);
}
