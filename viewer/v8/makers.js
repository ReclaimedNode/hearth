// makers.js: what the Workshop, the Team board and the Studio card need from the main page.
//   * the screen for the workshop bench ("build this in 3D" while WATCH is sharing): screenLive / grabScreen / grabScreenHi
//   * downloads through the browser (this server has no Downloads folder): window.__kgDownload(url, name)
//   * the Studio's films played in the page (this server has no desktop player): window.__kgPlayVideo(url, title, download)
//   * a build, a team job or a film that the BRAIN started with a tool (not a voice route) is opened on the page too:
//     the chat reply carries its link, and the link is opened here instead of being left as text
// Nothing here loads anything from another host. Server text is always set as text, never as HTML.
(function () {
  "use strict";
  const J = () => window.__jarvis || {};

  // ---- the shared screen (WATCH), for the bench
  const watchVideo = () => {
    try { const W = window.__eyesG && window.__eyesG.WATCH; const v = W && W.on && (W.video || W.vid || W.el);
      return v && v.videoWidth ? v : null; } catch (_) { return null; }
  };
  const grab = (maxW, q) => {
    const v = watchVideo(); if (!v) return null;
    const k = Math.min(1, (maxW || 1600) / v.videoWidth), c = document.createElement("canvas");
    c.width = Math.round(v.videoWidth * k); c.height = Math.round(v.videoHeight * k);
    c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", q || 0.85).split(",")[1];
  };
  const fill = () => {
    const j = window.__jarvis; if (!j) return false;
    if (!j.screenLive) j.screenLive = () => !!watchVideo();
    if (!j.grabScreen) j.grabScreen = async () => grab(1600, 0.85);
    if (!j.grabScreenHi) j.grabScreenHi = async () => grab(3200, 0.88);
    if (!j.working) j.working = () => {};
    return true;
  };
  if (!fill()) { const t = setInterval(() => { if (fill()) clearInterval(t); }, 200); setTimeout(() => clearInterval(t), 20000); }

  // ---- downloads
  window.__kgDownload = (url, name) => {
    if (typeof url !== "string" || url.charAt(0) !== "/" || url.charAt(1) === "/") return false;   // this server only
    const a = document.createElement("a");
    a.href = url; a.download = name || ""; a.rel = "noopener"; a.style.display = "none";
    document.body.appendChild(a); a.click(); setTimeout(() => a.remove(), 1000);
    return true;
  };

  // ---- the film player
  const css = document.createElement("style");
  css.textContent = `
  #kgFilm { position: fixed; inset: 0; z-index: 97; display: none; place-items: center; background: rgba(4,7,10,.86); }
  #kgFilm.show { display: grid; }
  #kgFilm .box { width: min(1100px, calc(100vw - 48px)); background: #10161d; border: 1px solid rgba(52,211,153,.3); border-radius: 14px;
    padding: 14px; box-shadow: 0 24px 70px rgba(0,0,0,.6); font: 14px -apple-system, system-ui, sans-serif; color: #eaf0ec; }
  #kgFilm .top { display: flex; align-items: center; gap: 10px; margin: 0 2px 10px; }
  #kgFilm .top b { flex: 1; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  #kgFilm button { font: 600 13px -apple-system, system-ui, sans-serif; border: 1px solid rgba(52,211,153,.35); background: transparent; color: #eaf0ec;
    border-radius: 9px; padding: 7px 12px; cursor: pointer; }
  #kgFilm button:hover { border-color: #34d399; }
  #kgFilm video { display: block; width: 100%; max-height: calc(100vh - 150px); border-radius: 9px; background: #000; }`;
  document.head.appendChild(css);
  let film = null;
  const closeFilm = () => { if (!film) return; const v = film.querySelector("video"); try { v.pause(); v.removeAttribute("src"); v.load(); } catch (_) {} film.classList.remove("show"); };
  window.__kgPlayVideo = (url, title, download) => {
    if (typeof url !== "string" || !/^\/video\/file\/[a-f0-9]{6,16}$/.test(url)) return false;
    if (!film) {
      film = document.createElement("div"); film.id = "kgFilm";
      const box = document.createElement("div"); box.className = "box";
      const top = document.createElement("div"); top.className = "top";
      const b = document.createElement("b"), dl = document.createElement("button"), x = document.createElement("button");
      dl.textContent = "Download"; dl.className = "dl"; x.textContent = "Close"; x.onclick = closeFilm;
      top.append(b, dl, x);
      const v = document.createElement("video"); v.controls = true; v.playsInline = true; v.preload = "auto";
      box.append(top, v); film.appendChild(box); document.body.appendChild(film);
      film.addEventListener("click", (e) => { if (e.target === film) closeFilm(); });
      addEventListener("keydown", (e) => { if (e.key === "Escape" && film.classList.contains("show")) closeFilm(); });
    }
    film.querySelector("b").textContent = title || "Video";
    const dl = film.querySelector(".dl");
    dl.style.display = download ? "" : "none";
    dl.onclick = () => window.__kgDownload(download || url + "?dl=1", "");
    const v = film.querySelector("video");
    v.src = url; film.classList.add("show");
    v.play().catch(() => {});                       // autoplay may be refused until sir clicks: the controls are there
    return true;
  };

  // ---- "build it on Claude": the paid brain is only ever reached through the server's confirm gate ("Shall I go ahead?"),
  // so this sentence must go to the desk's brain, not to the page's own workshop routes (they build on the LAN brain) and
  // not to a build that is on stage. It is registered ahead of both, once the workshop's routes exist.
  const CLOUD = /\b(?:build|make|design|model|prototype|create|render)\b[\s\S]{2,160}\b(?:on|with|using|in)\s+(?:claude|fable|the (?:cloud|paid) brain)\b|\buse\s+(?:claude|fable|the (?:cloud|paid) brain)\s+(?:for|to)\s+(?:this|it|that|the build|build|make|design)/i;
  const cloudRoute = { name: "makers:cloud-build", re: CLOUD, handler: async (q) => {
    const j = J(); let d = null;
    try { d = await j.post("/chat", { question: q }, 90000); } catch (_) { d = null; }
    const line = (d && (d.answer || d.error)) || "The desk did not answer, sir.";
    if (j.say) await j.say(line);
  } };
  const front = setInterval(() => {
    if (!window.__fable) return;
    const R = (window.__jarvisRoutes = window.__jarvisRoutes || []);
    if (!R.includes(cloudRoute)) R.unshift(cloudRoute);
    clearInterval(front);
  }, 250);
  setTimeout(() => clearInterval(front), 60000);

  // ---- what the brain started with a tool: open it here
  const openLink = async (href) => {
    let m;
    if ((m = /^\/fable-open\.html\?id=([a-z0-9-]{4,40})$/.exec(href))) {
      const d = await fetch(`/fable/world/${m[1]}/poll?after=999999`, { cache: "no-store" }).then((r) => r.json()).catch(() => null);
      if (d && !d.error && window.__fableAdopt) window.__fableAdopt({ id: d.id, kind: d.kind, stage: d.stage, title: d.title || "", brief: "", status: d.status });
    } else if ((m = /^\/lab-open\.html\?id=([a-f0-9]{12})$/.exec(href))) {
      if (window.__labAdopt) window.__labAdopt(m[1]);
    } else if ((m = /^\/bench-open\.html\?id=([a-f0-9]{12})$/.exec(href))) {
      if (window.__benchAdopt) window.__benchAdopt(m[1]);
    } else if ((m = /^\/(?:#film=|film-open\.html\?id=)([a-f0-9]{12})$/.exec(href))) {
      if (window.__film) window.__film.follow(m[1]);
    } else if ((m = /^\/#team=(t[a-z0-9-]{4,40})$/.exec(href))) {
      if (window.__fable && window.__fable.open) window.__fable.open({ id: m[1], kind: "team", task: "" });
    } else if (/^\/video\/file\/[a-f0-9]{6,16}$/.test(href)) {
      window.__kgPlayVideo(href, "", href + "?dl=1");
    }
  };
  const prev = window.fetch.bind(window);
  window.fetch = function (input, init) {
    const p = prev(input, init);
    try {
      const path = typeof input === "string" ? input.split("?")[0] : "";
      if (init && String(init.method || "").toUpperCase() === "POST" && (path === "/chat" || path === "/v8/chat")) {
        p.then((r) => r.clone().text()).then((t) => {
          let d = null;
          try { d = JSON.parse(t); } catch (_) { const last = t.trim().split("\n").pop(); try { d = (JSON.parse(last) || {}).final || null; } catch (_e) { d = null; } }
          for (const l of (d && d.links) || []) if (l && typeof l.href === "string") openLink(l.href).catch(() => {});
        }).catch(() => {});
      }
    } catch (_) { /* never in the way of the request */ }
    return p;
  };
})();
