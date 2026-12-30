// stage-host.js: the desk's side of the Workshop's sandboxed stage. Written for this project (2.0.0).
//
// The stage runs code a model wrote, so it lives in an iframe with no network and no origin of its own. This is its only
// way in or out: the host asks the server for the build's news and posts it in; the stage reports back (a part that failed,
// a picture, print files) and the host passes that to the server.
//   to the stage    {type: "fable-cmd", cmd, ...}        from the stage   {type: "fable-world", ev, ...}
//   server          GET /fable/world/<id>/poll · POST /fable/world/<id>/<what> · POST /fable/bench/<id>/feed · GET /fable/page/<id>/poll
const BUSY = new Set(["building", "editing", "looking"]);
const FAST = 200, SLOW = 700;                         // ms between polls: while something is being made, and otherwise

const sendJson = (url, body, failed) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
  .then((r) => r.json()).catch(() => failed || {});

function frameFor(job, options) {
  const page = job.kind === "page", frame = document.createElement("iframe");
  frame.setAttribute("sandbox", page ? "allow-scripts" : "allow-scripts allow-pointer-lock");
  frame.allow = "autoplay";
  frame.title = page ? "Rebuilt page" : "Workshop stage";
  frame.style.cssText = `position:absolute;inset:0;width:100%;height:100%;border:0;display:block;background:${page ? "#fff" : "#0b0d10"}`;
  if (page) { frame.src = `/fable/pv/${job.id}`; return frame; }
  const q = new URLSearchParams({ kind: job.kind, stage: job.stage || "world" });
  for (const flag of ["mute", "shot", "still"]) if (options[flag]) q.set(flag, "1");
  if (options.card) q.set("lobby", "card");
  frame.src = `/fable/w/${job.id}?${q}`;
  return frame;
}

class StageHost {
  constructor(element, job, options) {
    Object.assign(this, { id: job.id, kind: job.kind, stage: job.stage, status: "building", last: null });
    this.page = job.kind === "page";
    this.tell = options.onEvent || (() => {});
    this.position = { after: 0, sketch: 0, finished: false, turn: 1 };
    this.midway = !!options.midway;                 // opened while it is being built: what was said so far is not said again
    this.since = 0; this.lost = false;
    this.ready = false; this.closed = false; this.fresh = true; this.hurryUntil = 0; this.timer = 0;
    this.waiting = { shot: [], stl: [] };
    this.frame = frameFor(job, options);
    this.hear = (e) => { if (e.source === this.frame.contentWindow && e.data && e.data.type === "fable-world") this.report(e.data); };
    addEventListener("message", this.hear);
    element.appendChild(this.frame);
    this.poll();
  }

  // ---- in: what the server knows, handed to the stage
  async poll() {
    clearTimeout(this.timer);
    if (this.closed) return;
    const turn = (this.turn = {});                    // only the newest poll may schedule the next one
    if (this.ready) {
      const p = this.position;
      const url = this.page ? `/fable/page/${this.id}/poll?after=${p.after}&turn=${p.turn}` : `/fable/world/${this.id}/poll?after=${p.after}&sk=${p.sketch}`;
      try {
        const r = await fetch(url, { cache: "no-store" });
        if (r.status === 502) throw new Error("away");          // a family's front door answers for a hub that doesn't
        const news = await r.json();
        if (this.closed || turn !== this.turn) return;
        this.answers(true);
        if (news?.error && !news.status) { this.status = "error"; this.over = true; this.event("failed", { message: "Hearth was restarted before that was finished, sir. Ask me again, and I'll begin anew." }); return; }
        if (news) { this.last = news; this.page ? this.passPage(news) : this.passWorld(news); this.event("data", news); this.follow(news); }
      } catch (e) { this.answers(false); /* the server is restarting, or the network blinked: ask again */ }
    }
    if (this.closed || turn !== this.turn) return;
    this.timer = setTimeout(() => this.poll(), BUSY.has(this.status) || performance.now() < this.hurryUntil ? FAST : SLOW);
  }
  /** Nobody there for a while: that is said once, and so is it when somebody is there again. */
  answers(yes) {
    if (yes) { this.since = 0; if (this.lost) { this.lost = false; this.event("found"); } return; }
    this.since ||= performance.now();
    if (!this.lost && performance.now() - this.since > (window.__lostAfter || 15000)) { this.lost = true; this.event("lost"); }
  }
  passWorld(news) {
    const p = this.position;
    p.after = Math.max(p.after, ...(news.parts || []).map((part) => part.n));
    if (news.sketch_v !== undefined) p.sketch = news.sketch_v;             // a picture is sent once per version
    if (this.fresh && (news.status === "live" || this.midway)) news.replay = true;          // a saved build: nothing in its history is spoken again
    this.fresh = false;
    this.cmd("data", { d: news });
  }
  passPage(news) {
    const p = this.position;
    if (news.turn && news.turn !== p.turn) {          // the brain broke off and writes it anew: an empty page again, and from the top
      Object.assign(p, { turn: news.turn, after: 0, finished: false });
      this.ready = false; this.frame.src = `/fable/pv/${this.id}?turn=${news.turn}`;
      return undefined;
    }
    const html = news.chunk || "", done = news.status !== "building";
    if (!html && (!done || p.finished)) return undefined;
    p.after = news.len || p.after + html.length;
    p.finished = done;
    return this.cmd("chunk", { html, done });
  }
  follow({ status, message }) {
    if (!status || status === this.status) return;
    const before = this.status;
    this.status = status;
    const news = this.last;
    if (status === "live") this.event(before === "editing" ? "edited" : "built", news);
    else if (status === "error") this.event("failed", { message: message || "" });
  }

  // ---- out: what the stage reports
  async report(m) {
    if (m.ev === "log") { console.warn("[stage]", m.text); return; }
    if (m.ev === "ready") { this.ready = true; Object.assign(this.position, { after: 0, finished: false }); }
    if (m.ev === "error") { console.warn("[stage] a part failed:", m.name, m.message); if (!this.page) this.send("error", { name: m.name, message: m.message }); }
    if (m.ev === "shot") this.send(m.thumb ? "thumb" : "shot", { image: m.image }).then((r) => this.answer("shot", { image: m.image, stats: m.stats, apart: !!m.apart, ...r }));
    if (m.ev === "stl") this.send("stl", { files: m.files }).then((r) => this.answer("stl", r));
    this.event(m.ev, m);
  }
  answer(what, value) { this.waiting[what].splice(0).forEach((done) => done(value)); }
  want(what, ms, cmd, extra) {
    return new Promise((done) => {
      this.waiting[what].push(done);
      setTimeout(() => done({ ok: false, error: "timeout" }), ms);         // settling twice does nothing
      this.cmd(cmd, extra);
    });
  }
  event(name, detail) { try { this.tell(name, detail || {}); } catch (e) { console.warn("[stage-host]", e); } }
  send(what, body) { return sendJson(`/fable/world/${this.id}/${what}`, body); }
  hurry(ms) { this.hurryUntil = performance.now() + ms; }

  // ---- what fable.js, holostage.js and the pop-out window use
  cmd(cmd, extra) { const w = this.frame.contentWindow; if (w) w.postMessage({ type: "fable-cmd", cmd, ...extra }, "*"); }       // "*": the sandboxed frame has no origin to name
  async say(text) { this.hurry(60000); const r = await this.send("say", { text }); this.poll(); return r; }
  edit(text) { this.hurry(60000); return this.send("edit", { text }); }
  async feed(image, said, source) {
    this.hurry(90000); this.poll();
    const r = await sendJson(`/fable/bench/${this.id}/feed`, { image, said: said || "", source: source || "upload" }, { gone: true });
    if (!r.gone) return r;
    do await new Promise((ok) => setTimeout(ok, 900)); while (!this.closed && !this.over && (this.since || this.status === "looking"));      // the line broke, but the picture may have arrived: the news tell
    return ["building", "live"].includes(this.last?.status) ? { ok: true, kind: this.last.kind } : { error: "The bench did not answer, sir." };
  }
  quick(op, value) { this.cmd(op, { value }); return this.send("quick", { op, value }); }
  beatDone() { this.cmd("beatDone"); }
  snapshot(width) { return this.want("shot", 8000, "snapshot", { width: width || 1280 }); }
  thumb(width) { return this.want("shot", 8000, "snapshot", { width: width || 960, thumb: true }); }
  beauty(view) { return this.want("shot", 8000, "snapshot", { beauty: true, ...view }); }
  stl() { return this.want("stl", 12000, "stl"); }
  render(image, how) { return this.send("render", { image, ...how }); }
  saveRender() { return this.send("render-save"); }
  focus() { this.frame.focus(); }
  close() { this.closed = true; clearTimeout(this.timer); removeEventListener("message", this.hear); this.frame.remove(); }
}

export const mount = (element, job, options) => new StageHost(element, job, options || {});
