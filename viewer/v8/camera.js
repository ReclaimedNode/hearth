// camera.js: opening the camera, for whoever needs it (eyes.js, holo.js), and saying in plain words why it stayed closed.
// Written for this project. The picture stays in this page; what is done with it is up to the file that asked.

const TAKEN = "Something else is using the camera, sir. Close that, and ask me again.", FORBIDDEN = "This page isn't allowed to use the camera, sir.";
const WHY = { NotAllowedError: FORBIDDEN, SecurityError: FORBIDDEN, NotFoundError: "I can't find a camera here, sir.", NotReadableError: TAKEN, AbortError: TAKEN };

/** Why the camera did not open, as a sentence. */
export const whyNot = (error) => WHY[error?.name] || "The camera didn't open, sir.";

/** The camera that looks at whoever sits here, with these wishes if it can grant them. */
export async function openCamera(wishes) {
  const { mediaDevices } = navigator;
  try { return await mediaDevices.getUserMedia({ audio: false, video: { facingMode: "user", ...wishes } }); } catch (e) {
    if (WHY[e?.name] === FORBIDDEN) throw e;
    return mediaDevices.getUserMedia({ audio: false, video: true });                   // some cameras take no wishes
  }
}
export const closeCamera = (stream) => stream?.getTracks().forEach((track) => track.stop());
