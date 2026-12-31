// layout.js: keeps the page's HUD from overlapping itself at any window size (each card was placed at a fixed spot made
// for one large Mac screen). Runs after the add-ons have built their cards and on every resize; measures, then
// places. Nothing here talks to the server.
//
//   desktop (wider than 760 px)
//     right column  the orb (or face), the state/brain pills, RING/CUBE/FACE, then EYES/WATCH/HOLO/FOCUS/REFLEX, stacked
//                   under the filter legend; the orb shrinks (down to 120 px) when the window is short
//     left of it    the inbox, then the tasks box, down to the reflex strip
//     middle        the reflex strip, above the answer bubble and the dock; the dock never runs under the column
//   narrow (760 px or less: phones, small tablets)
//     the ring small at the top right with RING/CUBE/FACE under it; the organ chips as one scrolling row above the
//     dock; the reflex strip folded to its pill; tasks and inbox behind chips; the answer full width above the dock
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const NARROW = 760, COL_R = 34, COL_W = 204, GAP = 12;
  const css = document.createElement("style");
  css.textContent = `
  #j-answer { max-height: 34vh; overflow: auto; }
  body.kg-narrow #side, body.kg-narrow #collapse, body.kg-narrow #legend, body.kg-narrow #hud, body.kg-narrow #voiceLabel,
  body.kg-narrow #j-brain { display: none !important; }
  body.kg-narrow #kgOrgans { position: fixed; left: 8px; right: 8px; z-index: 60; display: flex; gap: 6px; overflow-x: auto;
    flex-wrap: nowrap; scrollbar-width: none; padding: 2px 0; }
  body.kg-narrow #kgOrgans::-webkit-scrollbar { display: none; }
  body.kg-narrow #kgOrgans > div { position: static !important; top: auto !important; right: auto !important; width: auto !important;
    flex: 0 0 auto; padding: 7px 11px !important; gap: 8px; font-size: 10px !important; }
  #kgOrgans { display: contents; }
  body.kg-narrow #jarvis { left: 8px !important; right: 8px !important; width: auto !important; transform: none !important; bottom: 8px !important; gap: 8px !important; }
  body.kg-narrow #rx { left: 8px !important; right: 8px !important; }
  body.kg-narrow #rx .top { flex-wrap: wrap; gap: 6px; letter-spacing: .12em; }
  body.kg-narrow #rx .pill { gap: 10px; padding: 5px 10px; font-size: 11px; }
  body.kg-narrow #rx:not(.kg-open) .strip, body.kg-narrow #rx:not(.kg-open) .banner { display: none !important; }
  body.kg-narrow #j-tasks:not(.kg-open), body.kg-narrow #j-inbox:not(.kg-open) { display: none !important; }
  body.kg-narrow #j-tasks.kg-open, body.kg-narrow #j-inbox.kg-open { left: 8px !important; right: 8px !important; width: auto !important;
    top: 58px !important; bottom: auto !important; max-height: 46vh; overflow: auto; z-index: 75 !important; }
  .kg-sheet-chip { display: none; } body.kg-narrow .kg-sheet-chip.has { display: inline-flex; }
  body.kg-narrow header#kgbar .chip { flex-shrink: 0; white-space: nowrap; }
  body.kg-narrow header#kgbar .chip { padding-left: 8px; padding-right: 8px; }
  body.kg-narrow header#kgbar .who { gap: 4px; }
  body.kg-narrow header#kgbar .who { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; max-width: calc(100vw - 16px); }
  body.kg-narrow header#kgbar { left: 8px !important; right: auto !important; transform: none !important; top: 10px !important; }
  body.kg-fold #rx .strip { display: none !important; }
  body.kg-tight #rx .top { flex-wrap: wrap; gap: 6px; } body.kg-tight #rx .pill, body.kg-narrow #rx .pill { white-space: nowrap; }`;
  document.head.appendChild(css);

  const vis = (e) => { if (!e) return null; const cs = getComputedStyle(e); if (cs.display === "none" || cs.visibility === "hidden") return null;
    const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 ? r : null; };
  const px = (n) => Math.round(n) + "px";
  const put = (e, props) => { if (!e) return; for (const [k, v] of Object.entries(props))     // only real changes: no mutation loop
    if (e.style.getPropertyValue(k) !== v || e.style.getPropertyPriority(k) !== "important") e.style.setProperty(k, v, "important"); };
  const clear = (e, keys) => { if (e) keys.forEach((k) => { if (e.style.getPropertyValue(k)) e.style.removeProperty(k); }); };
  const CHIPS = ["eyesChip", "watchChip", "holoChip", "focusChip", "reflexChip"];
  let organs = null, sheet = {};

  // ---- narrow: chips for the tasks box and the inbox (the page shows them by itself when they have something)
  function sheetChip(id, icon, label) {
    const bar = document.querySelector("header#kgbar .who"); if (!bar || sheet[id]) return;
    const b = document.createElement("button");
    b.type = "button"; b.className = "chip kg-sheet-chip"; b.id = "kg-" + id + "-chip"; b.title = label;
    b.append(icon, Object.assign(document.createElement("span"), { className: "kgn" }));
    b.addEventListener("click", () => { const el = $(id); if (!el) return;
      const open = !el.classList.contains("kg-open");
      ["j-tasks", "j-inbox"].forEach((x) => $(x) && $(x).classList.remove("kg-open"));
      el.classList.toggle("kg-open", open); });
    bar.insertBefore(b, bar.firstChild); sheet[id] = b;
  }
  function sheetCounts() {
    for (const [id, b] of Object.entries(sheet)) {
      const el = $(id); const shown = el && el.style.display !== "none";
      const n = id === "j-tasks" ? (el ? el.querySelectorAll(".jt").length : 0) : (el ? el.querySelectorAll(".jc").length : 0);
      b.classList.toggle("has", !!shown && n > 0);
      b.querySelector(".kgn").textContent = n ? " " + n : "";
      if (!shown || !n) el && el.classList.remove("kg-open");
    }
  }

  function organsRow(on) {
    if (on && !organs) { organs = document.createElement("div"); organs.id = "kgOrgans"; document.body.appendChild(organs); }
    for (const id of CHIPS) {
      const c = $(id); if (!c) continue;
      if (on && c.parentNode !== organs) organs.appendChild(c);
      if (!on && organs && c.parentNode === organs) document.body.appendChild(c);
    }
  }

  // ---- the reflex strip (reflex.js asks here first)
  window.__kgPlaceRx = (root) => { place(); return true; };

  function narrow(W, H) {
    organsRow(true);
    sheetChip("j-tasks", "📋", "Tasks"); sheetChip("j-inbox", "📥", "Inbox"); sheetCounts();
    const S = 112, top = 56;
    const orb = $("j-orb"), face = $("jarvisAvatar");
    for (const o of [orb, face]) put(o, { right: "12px", top: px(top + S / 2), width: px(S), height: px(S) });
    const pick = $("avatarPick");
    put(pick, { right: "8px", top: px(top + S + 6), width: "auto" });
    const pr = vis(pick);
    put($("j-state"), { right: "12px", left: "auto", top: px((pr ? pr.bottom : top + S + 34) + 6) });
    // bottom up: the dock (+ answer), the organ row, the reflex pill
    const jv = vis($("jarvis"));
    const dockTop = jv ? jv.top : H - 64;
    if (organs) put(organs, { bottom: px(H - dockTop + 8), top: "auto" });
    const orr = vis(organs);
    const rx = $("rx");
    if (rx) { put(rx, { bottom: px(H - (orr ? orr.top : dockTop) + 8), top: "auto" }); }
  }

  let autoCollapsed = false;
  function wide(W, H) {
    organsRow(false);
    const tight = W < 1100;
    document.body.classList.toggle("kg-tight", tight);                     // a tablet: the side panel folds away (« brings it back) so the dock fits
    if (tight && !autoCollapsed && !document.body.classList.contains("collapsed")) { document.body.classList.add("collapsed"); autoCollapsed = true; }
    if (!tight && autoCollapsed) { document.body.classList.remove("collapsed"); autoCollapsed = false; }
    ["j-tasks", "j-inbox"].forEach((x) => $(x) && $(x).classList.remove("kg-open"));
    sheetCounts();
    const lg = vis($("legend")), bar = vis(document.querySelector("header#kgbar"));
    let y = Math.max(lg ? lg.bottom : 0, 0) + GAP;
    const chips = CHIPS.map($).filter((c) => c && getComputedStyle(c).display !== "none");
    const chipH = chips.length ? Math.max(30, Math.round(chips[0].getBoundingClientRect().height) || 37) : 37;
    const rhythm = chipH + 7;
    const fixed = 10 + 30 + 30 + 6 + 28 + 14 + chips.length * rhythm;
    const S = Math.max(120, Math.min(204, H - 16 - y - fixed));
    const orb = $("j-orb"), face = $("jarvisAvatar");
    for (const o of [orb, face]) put(o, { right: px(COL_R), top: px(y + S / 2), width: px(S), height: px(S) });
    y += S + 10;
    put($("j-state"), { right: px(COL_R), left: "auto", top: px(y) });        // ONLINE, then the brain under it: one column wide
    put($("j-brain"), { right: px(COL_R), left: "auto", top: px(y + 30) });
    y += 66;
    put($("avatarPick"), { right: px(COL_R), top: px(y), width: px(COL_W) });
    put($("voiceLabel"), { right: px(COL_R), top: px(y + 30), width: px(COL_W) });
    y += 28 + 14;
    const rh = Math.min(rhythm, Math.max(chipH + 2, (H - 12 - y) / Math.max(1, chips.length)));
    for (const c of chips) { put(c, { right: px(COL_R), top: px(y), width: px(COL_W) }); y += rh; }
    // the dock: centred, but never under the column (or the side panel)
    const side = vis($("side")), colLeft = W - COL_R - COL_W - GAP;
    const left = (side && !document.body.classList.contains("collapsed") ? side.right : 0) + GAP;
    const jvEl = $("jarvis");
    const room = colLeft - left;
    if (jvEl) {
      const w = Math.min(660, W * 0.92, room);
      const centred = (W - w) / 2;
      const x = (centred < left || centred + w > colLeft) ? left + (room - w) / 2 : centred;
      put(jvEl, { left: px(x), width: px(w), transform: "none" });
    }
    // inbox, then tasks, left of the column, under our chip bar, above the reflex strip
    const top0 = (bar ? bar.bottom : 50) + GAP;
    const rxr = vis($("rx") && $("rx").querySelector(".top")) ? $("rx").getBoundingClientRect() : null;
    let ty = top0;
    const limit = (rxr && rxr.height ? rxr.top : (vis(jvEl) || { top: H - 80 }).top) - GAP;
    for (const id of ["j-inbox", "j-tasks"]) {
      const el = $(id); if (!el) continue;
      put(el, { right: px(COL_R + COL_W + GAP + 4), left: "auto", top: px(ty), bottom: "auto", "max-height": px(Math.max(60, limit - ty)), overflow: "auto" });
      const r = vis(el); if (r) ty = r.bottom + 8;
    }
  }

  function place() {
    const rx = $("rx"); if (!rx) return;
    const H = innerHeight;
    const jv = vis($("jarvis")), ans = vis($("j-answer"));
    const ref = Math.min(jv ? jv.top : H - 80, ans ? ans.top : H);
    if (document.body.classList.contains("kg-narrow")) return;            // narrow() owns it
    const side = vis($("side"));
    const left = (side && !document.body.classList.contains("collapsed") ? side.right : 0) + 20;
    put(rx, { left: px(left), right: px(COL_R + COL_W + 16), bottom: px(H - ref + 14), top: "auto" });
    // no room above it for the inbox/tasks column? show the strip folded to its pill. Measured as if it were open: folding makes it shorter, and measured
    // folded it seemed to fit again, so it was opened and folded 60 times a second as long as an answer stood under it (2.6)
    const body = document.body.classList, was = body.contains("kg-fold");
    body.remove("kg-fold");
    const r = rx.getBoundingClientRect(), t = vis($("j-tasks")) || vis($("j-inbox"));
    if (was) body.add("kg-fold");
    body.toggle("kg-fold", r.top < 64 + 90 || !!(t && t.top + 60 + GAP > r.top && t.left < r.right));      // (60: the least height wide() gives that column)
  }

  function layout() {
    const W = innerWidth, H = innerHeight;
    const n = W <= NARROW;
    document.body.classList.toggle("kg-narrow", n);
    if (n) document.body.classList.remove("kg-tight");
    if (n) {
      ["avatarPick", "j-state", "j-brain", "voiceLabel", "j-tasks", "j-inbox", "jarvis"].forEach((id) => clear($(id), ["left", "width", "max-height", "overflow", "transform"]));
      CHIPS.forEach((id) => clear($(id), ["right", "top", "width"]));
      const rx = $("rx"); if (rx) { clear(rx, ["left", "right"]); }
      narrow(W, H);
    } else {
      wide(W, H); place(); wide(W, H);          // the strip's top depends on the dock; the column above it on the strip
    }
  }
  let raf = 0;
  const soon = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(layout); };
  addEventListener("resize", soon);
  new MutationObserver(soon).observe(document.body, { childList: true, subtree: false });
  const watch = () => { for (const id of ["j-answer", "j-tasks", "j-inbox", "rx"]) { const e = $(id); if (e && !e.__kgObs) { e.__kgObs = 1;
    new MutationObserver(soon).observe(e, { attributes: true, attributeFilter: ["style", "class"], childList: true, subtree: true }); } } };
  document.addEventListener("click", (e) => { const f = e.target && e.target.closest && e.target.closest("#rx-fold");
    if (f && document.body.classList.contains("kg-narrow")) { const rx = $("rx"); rx && rx.classList.toggle("kg-open"); } }, true);
  setInterval(() => { watch(); if (!document.hidden) layout(); }, 1000);
  addEventListener("load", () => { watch(); layout(); setTimeout(layout, 400); setTimeout(layout, 1500); });
})();
