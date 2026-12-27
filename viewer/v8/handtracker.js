// handtracker.js: finds hands in the camera's pictures. Written for this project.
//
// Looking at one picture takes 16 to 20 ms, which is a whole frame of the galaxy. So it is done in a worker (hand-worker.js), one picture at a time;
// while it is looking, newer pictures pass by. Where a worker can't start, or stops answering, the page does it itself, and every other picture if it has to.
//
//   const t = new HandTracker((result, takenAt) => ...);  await t.start();  t.look(video, now) on every frame;  t.stop()

const FIND = 0.6, KEEP = 0.5;                         // how sure the finder must be: finding a hand needs more than keeping it, or it lets go of a real one all the time
const START_MS = 20000, ANSWER_MS = 2500, SLOW = 15;  // ms
const dev = new URLSearchParams(location.search);     // ?holoworker=0 keeps the work on the page, ?holodelegate=cpu off the graphics chip
const CHIP = /^cpu$/i.test(dev.get("holodelegate") || "") ? "CPU" : "GPU";

class InWorker {
  constructor(tracker) { this.tracker = tracker; this.waiting = 0; }           // waiting: since when it has been looking at a picture (0: it isn't)
  start() {
    return new Promise((ok, no) => {
      if (dev.get("holoworker") === "0" || !window.Worker || !window.createImageBitmap) { no(new Error("no workers here")); return; }
      const worker = this.worker = new Worker("/v8/hand-worker.js"), late = setTimeout(() => no(new Error("it did not start in time")), START_MS);
      worker.onerror = (e) => { no(e); if (this.running) this.tracker.workerIsGone(e?.message || "an error"); };
      worker.onmessage = ({ data }) => {
        if (data.type === "ready") { clearTimeout(late); this.running = true; ok(this); }
        if (data.type === "fail") no(new Error(data.error));
        if (data.type === "result" && this.running) { this.waiting = 0; this.tracker.answer(data, data.ts, data.det, performance.now() - data.ts); }
      };
      worker.postMessage({ type: "init", find: FIND, keep: KEEP, delegate: CHIP });
    }).catch((e) => { this.end(); throw e; });
  }
  look(video, now) {
    if (this.waiting) { if (now - this.waiting > ANSWER_MS) this.tracker.workerIsGone("no answer"); return false; }
    this.waiting = now;
    createImageBitmap(video).then((bitmap) => {
      if (this.running && this.tracker.wanted) this.worker.postMessage({ type: "frame", bitmap, ts: now }, [bitmap]); else { bitmap.close(); this.waiting = 0; }
    }, () => { this.waiting = 0; });
    return true;
  }
  end() { this.running = false; this.worker?.terminate(); }
}

class OnPage {
  constructor(tracker) { this.tracker = tracker; this.restUntil = 0; }
  async start() {
    const { FilesetResolver, HandLandmarker } = await import("/vendor-holo/vision_bundle.mjs"), files = await FilesetResolver.forVisionTasks("/vendor-holo/wasm");
    const make = (delegate) => HandLandmarker.createFromOptions(files, { baseOptions: { delegate, modelAssetPath: "/vendor-holo/hand_landmarker.task" }, numHands: 2, runningMode: "VIDEO",
      minTrackingConfidence: KEEP, minHandPresenceConfidence: KEEP, minHandDetectionConfidence: FIND });
    this.finder = await make(CHIP).catch(() => make("CPU"));
    return this;
  }
  look(video, now) {
    if (now < this.restUntil) return false;
    const from = performance.now(), result = this.finder.detectForVideo(video, now), took = performance.now() - from;
    this.tracker.answer(result, now, took, took);
    this.restUntil = this.tracker.det > SLOW ? now + 26 : 0;                    // too slow for this camera: every other picture, and the page has time to draw
    return true;
  }
  end() {}
}

export class HandTracker {
  constructor(found, lost = () => {}) { Object.assign(this, { found, lost, by: null, wanted: false, det: 0, lat: 0, seen: -1 }); }
  get inWorker() { return this.by instanceof InWorker; }
  get ready() { return !!this.by; }

  start() {
    this.wanted = true; this.seen = -1;
    return this.by ? Promise.resolve() : (this.starting ||= this.begin().finally(() => { this.starting = null; }));
  }
  async begin() {
    if (!this.triedWorker) {
      this.triedWorker = true;
      try { this.by = await new InWorker(this).start(); return; } catch (e) { console.warn("[holo] the page finds the hands itself:", e?.message || e); }
    }
    await this.moveToPage();
  }
  stop() { this.wanted = false; }
  moveToPage() { return (this.moving ||= new OnPage(this).start().then((p) => { this.by = p; }).finally(() => { this.moving = null; })); }
  workerIsGone(why) {
    if (!this.inWorker) return;
    console.warn("[holo] the worker is gone, the page goes on without it:", why);
    this.by.end(); this.by = null; this.lost();
    this.moveToPage().catch((e) => console.warn("[holo] and the page can't find hands either", e));
  }

  /** The camera's newest picture, if there is one that has not been looked at. */
  look(video, now) {
    if (!this.by || video.readyState < 2 || video.currentTime === this.seen) return;
    const picture = video.currentTime;
    this.guarded(() => { if (this.by.look(video, now)) this.seen = picture; });
  }
  answer(result, takenAt, det, lat) {
    if (!this.wanted) return;
    this.det += (det - this.det) * 0.15; this.lat += (lat - this.lat) * 0.15;
    this.guarded(() => { if (result.err) throw new Error(result.err); this.found(result, takenAt); });
  }
  /** One bad picture is no reason to stop, and one line in the console is enough for all of them. */
  guarded(work) { try { work(); } catch (e) { if (!this.complained) { this.complained = true; console.warn("[holo] a picture was lost", e); } } }
}
export const SURE = { find: FIND, keep: KEEP };
