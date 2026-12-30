// The screen, shared with the assistant: the button beside the question box, and a picture of it whenever a question needs one. Written for this project.
// Only the person at the computer can start it, and the browser shows that it is on. A screen that is being watched already (screenwatch.js) will do as well.
import { $, now, show } from "/v8/desk.js";
import { speak } from "/v8/mouth.js";
import { closeSoon, goOn } from "/v8/ear.js";
import { audio } from "/v8/interrupt.js";
import { jpeg } from "/v8/screenwatch.js";

let shared = null;                                                        // the <video> with the screen in it
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const tell = (line) => { show(line); return speak(line); };
const watched = () => { const w = window.__eyesG?.WATCH; return w?.on && w.video?.videoWidth ? w.video : null; };
const source = () => (shared?.srcObject?.active ? shared : watched());
now.sharing = () => !!source();

/** A picture of the screen, or null. It may take a moment until the first one is there. */
export async function picture() {
  for (let tries = 0; tries < 15 && source(); tries++) {
    const data = jpeg(source(), 1366, .72);
    if (data) return data;
    await pause(80);
  }
  return null;
}
async function start() {
  const stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 8 }, audio: false }).catch(() => null);
  if (!stream) return tell("Then I won't look at your screen, sir.");
  shared = Object.assign(document.createElement("video"), { muted: true, playsInline: true, srcObject: stream });
  await shared.play().catch(() => {});
  stream.getVideoTracks()[0].addEventListener("ended", stop);
  $("j-screen").dataset.on = "1";
  if (!now.handsFree) return tell("I can see your screen, sir. Ask me about it whenever you like.");
  goOn();                                                                 // unless it is strict, no name is needed for as long as it is shared
  return tell(now.strict ? "I can see your screen, sir. Say \"Jarvis\" and ask me about it." : "I can see your screen, sir, and I'm listening. Just talk, and interrupt me if you like.");
}
function stop() {
  shared?.srcObject?.getTracks().forEach((t) => t.stop());
  shared = null;
  $("j-screen").dataset.on = "";
  closeSoon();
}
$("j-screen").addEventListener("click", () => {
  audio();
  if (!shared) return start();
  stop();
  return tell("I've stopped looking at your screen, sir.");
});
