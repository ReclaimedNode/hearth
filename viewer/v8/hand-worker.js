// hand-worker.js: finds hands in camera frames, away from the page's own thread so the galaxy keeps moving.
// Written for this project (2.0.0). holo.js sends:   {type:"init", find, keep, delegate}  then  {type:"frame", bitmap, ts}
// and gets back:  {type:"ready", delegate} | {type:"fail", error}  and per frame  {type:"result", ts, det, err, landmarks, worldLandmarks, handednesses}
// The library and the model come from this server (viewer/vendor/mediapipe, served at /vendor-holo/); no picture leaves the page.
const HOME = "/vendor-holo/";
let finder = null;

async function load({ find, keep, delegate }) {
  importScripts(HOME + "vision_bundle.worker.js");
  const { FilesetResolver, HandLandmarker } = self.MPVision;
  const wasm = await FilesetResolver.forVisionTasks(HOME + "wasm");
  let problem = null;
  for (const where of delegate === "CPU" ? ["CPU"] : ["GPU", "CPU"]) {
    try {
      finder = await HandLandmarker.createFromOptions(wasm, {
        baseOptions: { modelAssetPath: HOME + "hand_landmarker.task", delegate: where }, runningMode: "VIDEO", numHands: 2,
        minHandDetectionConfidence: find, minHandPresenceConfidence: keep, minTrackingConfidence: keep });
      return where;
    } catch (e) { problem = e; }
  }
  throw problem;
}
function look({ bitmap, ts }) {
  const out = { type: "result", ts, err: "", landmarks: [], worldLandmarks: [], handednesses: [] }, began = performance.now();
  try {
    const r = finder.detectForVideo(bitmap, ts);
    Object.assign(out, { landmarks: r.landmarks || [], worldLandmarks: r.worldLandmarks || [], handednesses: r.handednesses || r.handedness || [] });
  } catch (e) { out.err = String((e && e.message) || e); }
  out.det = performance.now() - began;
  bitmap.close();
  return out;
}
self.onmessage = ({ data }) => {
  if (data.type === "frame") self.postMessage(look(data));
  else if (data.type === "init") load(data).then((where) => self.postMessage({ type: "ready", delegate: where }), (e) => self.postMessage({ type: "fail", error: String((e && e.message) || e) }));
};
