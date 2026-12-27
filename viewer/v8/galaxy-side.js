// Around the galaxy: the panel on the left (the note being looked at, the largest ones, how it is drawn), the filter and the buttons at the top, and the card that
// a right click opens. Written for this project. galaxy.js draws the galaxy and hands over what is needed here. Text of a note is only ever set as text.

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...inside) => { const { data, style, ...rest } = props, e = Object.assign(document.createElement(tag), rest); Object.assign(e.dataset, data); Object.assign(e.style, style); e.append(...inside.filter((x) => x != null)); return e; };
/** For the one place where the 3D library wants HTML (the little label at the pointer). */
export const plain = (text) => el("i", { textContent: String(text ?? "") }).innerHTML;
const EMPTY = "Click a star: only that note and the ones tied to it stay lit, and it can be read here. With shift, a second click shows the way from one to the other.";
const SHORT = 170, SHOWN = 14, LARGEST = 8;
const kept = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* a private window */ } } };

export function sidePanel(g) {
  const { look, data, near, kindOf } = g;
  const dot = (colour) => el("span", { className: "dot", style: { background: colour } });
  const row = (n) => el("div", { className: "nrow", data: { i: n.id }, onclick: () => g.focus(n) }, dot(kindOf(n.g).c), el("span", { className: "lbl", textContent: n.label }), el("span", { className: "deg", textContent: n.dg }));
  const largestFirst = (notes) => notes.sort((a, b) => b.dg - a.dg);

  // ---- the note being looked at
  function text(note) {
    if (!note) return [];
    const long = note.length > SHORT, short = long ? note.slice(0, SHORT).trimEnd() + "…" : note, box = el("div", { className: "prev", id: "prevTxt", textContent: short });
    const more = long && el("div", { className: "prevMore", textContent: "Read all of it ▾", onclick() {
      const open = box.textContent !== note;
      box.textContent = open ? note : short; this.textContent = open ? "Less ▴" : "Read all of it ▾";
    } });
    return more ? [box, more] : [box];
  }
  const steps = () => el("div", { className: "depth" }, el("b", { textContent: "Depth" }), ...[1, 2, 3].map((n) => el("button", { type: "button", textContent: n, className: look.steps === n ? "on" : "", data: { d: n }, onclick: () => { look.steps = n; g.light(); } })));
  function inspect() {
    const head = (colour, title) => el("div", { className: "head" }, dot(colour), title), box = $("insp"), n = look.note;
    if (look.way) return box.replaceChildren(head(look.theme.lit, `Path · ${look.way.length - 1} hops`), ...look.way.map((id) => row(data.nodes[id])));
    if (!n) return box.replaceChildren(el("div", { className: "placeholder", textContent: EMPTY }));
    const beside = largestFirst([...near[n.id]].map((id) => data.nodes[id]));
    box.replaceChildren(head(look.byHeat ? n.heat : kindOf(n.g).c, n.label), el("div", { className: "meta", textContent: `${kindOf(n.g).name} · ${beside.length} connections${look.alone ? " · 🎯 isolated" : ""}` }), ...text(n.p), steps(),
      ...beside.slice(0, SHOWN).map(row), ...(beside.length > SHOWN ? [el("div", { className: "meta", textContent: `+ ${beside.length - SHOWN} more` })] : []));
  }

  // ---- a line of news at the top
  const toast = $("toast");
  let gone = 0;
  const tell = (what) => { toast.textContent = what; toast.style.display = "block"; clearTimeout(gone); gone = setTimeout(() => { toast.style.display = "none"; }, 2600); };

  // ---- the search
  const search = $("search");
  const forget = () => { search.value = look.word = ""; g.repaint(); };
  search.addEventListener("input", () => {
    look.word = search.value.trim().toLowerCase();
    if (look.word && (look.note || look.way)) g.clear(); else g.repaint();
  });
  search.addEventListener("keydown", (e) => {
    e.stopPropagation();                                  // the letters are for this box, not for the keys below
    if (e.key === "Escape") { forget(); search.blur(); }
    if (e.key !== "Enter" || !look.word) return;
    const found = g.find(look.word);
    if (!found.length) return tell("No match");
    tell(`${found.length} match${found.length === 1 ? "" : "es"} — focusing “${found[0].label}”`);
    forget(); g.focus(found[0]);
  });

  // ---- the filter: one row for each kind of note
  for (const kind of Object.keys(g.kinds)) {
    const count = data.nodes.filter((n) => n.g === kind).length;
    if (count) $("legend").append(el("div", { className: "row", onclick() { const hide = !look.off.has(kind); look.off[hide ? "add" : "delete"](kind); this.classList.toggle("off", hide); g.repaint(); } },
      dot(kindOf(kind).c), kindOf(kind).name, el("span", { className: "n", textContent: count })));
  }

  // ---- how it is drawn
  for (const [id, does] of Object.entries({ dLabels: (on) => { look.names = on; g.repaint(); }, dFlow: (on) => { look.flow = on; g.repaint(); }, dRot: g.turn, dStars: g.stars.show })) $(id).addEventListener("change", (e) => does(e.target.checked));
  for (const [id, does] of Object.entries({ fRepel: g.forces.push, fDist: g.forces.reach })) $(id).addEventListener("input", (e) => { does(+e.target.value); g.forces.again(); });
  const level = $("dStarLvl"), last = parseFloat(kept.get("kg.starLevel"));
  level.value = last >= .4 && last <= 2 ? last : 1.2;
  g.stars.bright(+level.value);
  level.addEventListener("input", () => { g.stars.bright(+level.value); kept.set("kg.starLevel", level.value); });
  const pick = (buttons, chosen) => buttons.forEach((b) => b.classList.toggle("on", b === chosen));
  const swatches = Object.entries(g.THEMES).map(([title, theme]) => el("div", { title, className: "sw" + (theme === look.theme ? " on" : ""), style: { background: `linear-gradient(135deg, ${theme.sky} 50%, ${theme.lit} 50%)` }, onclick() { g.dress(theme); pick(swatches, this); } }));
  $("themes").append(...swatches);
  const modes = [$("modeType"), $("modeHeat")];
  modes.forEach((b, i) => b.addEventListener("click", () => { look.byHeat = !!i; pick(modes, b); g.repaint(); }));

  // ---- the buttons at the top, and the keys
  const isolate = () => (look.set ? g.alone() : tell("Click a node first, then isolate"));
  $("fit").addEventListener("click", g.fit);
  $("iso").addEventListener("click", isolate);
  $("snap").addEventListener("click", () => el("a", { download: "galaxy.png", href: g.picture() }).click());
  $("collapse").addEventListener("click", () => document.body.classList.toggle("collapsed"));
  addEventListener("keydown", (e) => {
    if (/^(INPUT|TEXTAREA)$/.test(e.target.tagName)) return;
    if (e.key.toLowerCase() === "i" && !e.ctrlKey && !e.metaKey && look.note) isolate();
    if (e.key === "Escape") { forget(); g.clear(); }
  });

  // ---- whose galaxy it is
  const brand = g.brand || { name: "JARVIS", logo: true };
  document.title = `${brand.name} — 3D Brain`;
  $("brandName").textContent = brand.name;
  if (!brand.logo) document.querySelector("#side .brandrow img").style.display = "none";
  $("counts").textContent = `${data.nodes.length} notes · ${data.links.length} connections`;
  $("hubs").append(...largestFirst([...data.nodes]).slice(0, LARGEST).map(row));
  inspect();
  return { inspect };
}

/** The card beside the pointer: what a note is about, without flying there. The hands open it too (galaxyhands.js looks for its id). */
export function noteCard(kindOf) {
  let card = null;
  const hide = () => { card?.remove(); card = null; };
  function show(n, at) {
    hide();
    const kind = kindOf(n.g), note = (n.p || "").trim(), x = at?.clientX ?? innerWidth / 2, y = at?.clientY ?? innerHeight / 2;
    card = el("div", { id: "j-nodecard", style: { left: `${Math.min(x + 14, innerWidth - 350)}px`, top: `${Math.min(y - 10, innerHeight - 280)}px` } },
      el("header", {}, el("span", { className: "dot", style: { background: kind.c, boxShadow: `0 0 8px ${kind.c}` } }), el("b", { textContent: n.label }), el("button", { type: "button", id: "j-nodecard-x", ariaLabel: "Close", textContent: "✕", onclick: hide })),
      el("small", { textContent: `${kind.name} · ${n.dg} connection${n.dg === 1 ? "" : "s"}` }),
      el("p", note ? { textContent: note.length > 600 ? note.slice(0, 600) + "…" : note } : { className: "none", textContent: "No note text on this one." }));
    document.body.append(card);
  }
  return { show, hide };
}
