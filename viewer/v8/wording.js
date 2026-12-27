// Words on their way to the screen or the loudspeaker: the form of address, what a voice can read aloud, links, sentences. Written for this project.
// No page, no server: text in, text out (tests/test_section_v.py compares fit() with address_link.py, line for line).

// ---------------------------------------------------------------- the form of address
// The program's own lines say "sir". Each person has a form of their own: another word, a name, or none at all ("").
const SIR = "sir(?![\\w@/\\-]|\\.\\w)", FREE = "(^|[^\\w@/.\\-])";       // a word of its own, not part of an address or a file name. No look-behind: an older Safari can't read it
const all = (source, flags = "gi") => new RegExp(source, flags);
const WITHOUT = [
  [all(`${FREE}${SIR}'s\\b`), "$1your"],                                 // "sir's calendar"
  [all(`[ \\t]*,[ \\t]*${SIR}(?=[ \\t]*(?:[.!?:;,)"\\u201d\\u2026\\u2014\\u2013-]|$))`, "gim"), ""],         // "Done, sir."
  [all(`[ \\t]*,[ \\t]*${SIR}[ \\t]+(?=\\S)`), ", "],                    // "Well, sir it is late"
  [all(`(^|[.!?]\\s+)${SIR}[ \\t]*[,:][ \\t]*(\\S)`, "gim"), (_, before, first) => before + first.toUpperCase()],          // "Sir, the door is open"
  [all(FREE + SIR), (_, before) => (/[ \t]/.test(before) ? "" : before)],
];
export function fit(line, word) {
  const text = String(line ?? "");
  if (word === "sir" || !/sir/i.test(text)) return text;
  const knights = [];                                                     // "Sir Isaac Newton" keeps his title
  let out = text.replace(/(^|[^\w@/.\-])Sir(?=\s+[A-Z][a-z])/g, (_, before) => `${before}\u0000${knights.push("Sir") - 1}\u0000`);
  if (word) {
    const large = word[0].toUpperCase() + word.slice(1);
    out = out.replace(all(`${FREE}(${SIR})`), (_, before, said) => before + (said === "SIR" ? word.toUpperCase() : said[0] === "S" ? large : word));
  } else {
    const before = out;
    for (const [what, by] of WITHOUT) out = out.replace(what, by);
    if (!knights.length && !/\w/.test(out)) out = /\?\s*$/.test(before) ? "Yes?" : before;            // the whole line was "Sir?"
  }
  return out.replace(/\u0000\d+\u0000/g, "Sir");
}

// ---------------------------------------------------------------- links
const SITE = "[a-z0-9][\\w.-]*\\.(?:com|ai|io|net|org|dev|app|co|me|so|xyz|gg|page|site|design|link)\\/";
const REST = "[^\\s<>\"')\\]]*[^\\s<>\"')\\].,;:!?]", LINK = `https?:\\/\\/${REST}|\\b${SITE}${REST}`;            // the comma after it is the sentence's
const HERE = /^(?:localhost|127\.0\.0\.1|\[::1\]|.*\.localhost)$/;       // an answer never gets to put a link to this machine on the screen
/** The text in pieces: { text } or { text, href }. */
export function pieces(text) {
  const out = [];
  let from = 0;
  for (const m of text.matchAll(all(LINK))) {
    if (m.index > from) out.push({ text: text.slice(from, m.index) });
    out.push({ text: m[0], href: address(m[0]) });
    from = m.index + m[0].length;
  }
  if (from < text.length) out.push({ text: text.slice(from) });
  return out;
}
function address(link) {
  const href = /^https?:/i.test(link) ? link : `https://${link}`;
  try { return HERE.test(new URL(href).hostname.toLowerCase()) ? undefined : href; } catch { return undefined; }
}
/** For the voice: { text: without its links, links }. Nobody wants to hear an address read out. */
export function withoutLinks(text) {
  const links = (text.match(all(LINK)) || []).map((l) => (/^https?:/i.test(l) ? l : `https://${l}`));
  return { links, text: links.length ? text.replace(all(LINK), "").replace(/[ \t]{2,}/g, " ") : text };
}

// ---------------------------------------------------------------- what a voice can read. The voices on the server have the same rules (speech_text.py, voice.py); this is for the browser's own.
const NUMBER = "(\\d+(?:[.,]\\d+)?)", MONTH = { mo: "month", yr: "year", wk: "week", hr: "hour", min: "minute" };
const WIND = { N: "north", E: "east", S: "south", W: "west" }, wind = (points) => [...points].map((p) => WIND[p]).join("");
const spelled = (unit) => MONTH[unit.toLowerCase()] || unit.toLowerCase();
const PROGRAMMERS = [                                                     // nobody can listen to these
  /\{\s*"[^{}]*(?:\{[^{}]*\}[^{}]*)*\}/g, /\(\s*\{[^)]*\)/g, /[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/gi, /\b[0-9a-f]{12,}\b/gi,
  /\b(?:error\s*)?codes?"?\s*[:=]\s*-?\d+\b/gi, /\bjsonrpc\b[^,.;]*/gi,
];
const UNITS = [["°\\s*F\\b", "degrees Fahrenheit"], ["°\\s*C\\b", "degrees Celsius"], ["[°º](?!\\w)", "degrees"], ["F\\b(?=[\\s,.;:)]|$)", "degrees Fahrenheit"],
  ["(?:mph|MPH)\\b", "miles per hour"], ["(?:km/h|kph|kmh|KPH)\\b", "kilometers per hour"], ["ft\\b", "feet"], ["mm\\b", "millimeters"], ["km\\b", "kilometers"],
  ["in\\b(?=\\s+(?:expected|of\\s+(?:rain|snow|precipitation)|total|forecast|possible|likely)\\b|[,;)])", "inches"],
  ["lbs?\\b", "pounds"], ["GB\\b", "gigabytes"], ["TB\\b", "terabytes"]];
const ALOUD = [
  [/https?:\/\/\S+|www\.\S+/gi, ""], [all(`\\b${SITE}\\S+`), ""], [/[*_`#]+/g, ""],
  [/\s*\[(?:W?\d+(?:\s*,\s*W?\d+)*|tools?)\]/g, ""],                      // [W1] [2, 3]: where it was found, for the eye
  ...UNITS.map(([unit, words]) => [all(`${NUMBER}\\s*${unit}`, "g"), `$1 ${words}`]),          // before the slashes go: km/h
  [/\/\s*(mo|month|yr|year|wk|week|day|hr|hour|min)s?\b/gi, (_, unit) => ` a ${spelled(unit)}`],
  [/(\d)\s*\/\s*(user|seat|person|license|email|contact|subscriber)s?\b/gi, (_, n, who) => `${n} per ${who.toLowerCase()}`],
  [/\bper\s+(mo|yr|wk|hr)\b/gi, (_, unit) => `per ${spelled(unit)}`],
  [/(\w)\s*\/\s*(?=\w)/g, "$1 "],
  [/(\d)\s*%/g, "$1 percent"], [/\s*&\s*/g, " and "], [/([\dkm])\s*\+(?!\d)/gi, "$1 plus"], [/~\s*(?=[\d$€£])/g, "about "],
  [/\bvs\.?(?=\s|$)/gi, "versus"], [/\be\.g\.,?\s*/g, "for example, "], [/\bi\.e\.,?\s*/g, "that is, "],
  [/\s+(?:[–—]|--)\s+/g, ", "], [/[•▪◦]/g, ","],
  [/\b(N[EW]?|S[EW]?|E|W)\b(?=\s+(?:winds?|breeze|at)\b)/g, (points) => wind(points)],
  [/[\u{1F000}-\u{1FAFF}\u{2190}-\u{21FF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}]/gu, ""],
];
const squeeze = (text) => text.replace(/\s{2,}/g, " ").trim();
export function aloud(text) {
  let t = String(text ?? "").replace(/[‘’]/g, "'").replace(/[“”]/g, '"');
  const raw = /\{\s*"|\bjsonrpc\b/i.test(t) || PROGRAMMERS[2].test(t);
  PROGRAMMERS[2].lastIndex = 0;
  for (const what of PROGRAMMERS) t = t.replace(what, " ");
  if (raw) {
    t = squeeze(t.replace(/\s+([.,;])/g, "$1"));
    if (!/on (?:your|the) screen/i.test(t)) t = `${t.replace(/\.$/, "")}${t ? ". " : ""}The rest of it is something to read, sir: it's on the screen.`;
  }
  for (const [what, by] of ALOUD) t = t.replace(what, by);
  return squeeze(t);
}
/** A brain may write directions for a voice into its answer ("[sighs]"). They are not for the screen. */
export const shown = (text) => String(text ?? "").replace(/\[(?:sighs?|pause|flatly|dryly|whispers?|muttering|laughs?|drawn\s?out|exhales?|clears throat)\]\s*/gi, "").trim();

// ---------------------------------------------------------------- a long text in portions that end with a sentence: while one is heard, the next is made
export function portions(text, most) {
  const out = [""];
  for (const sentence of String(text).match(/[^]*?(?:[.!?…]["')\]]*\s+|$)/g).filter(Boolean)) {
    if (out.at(-1) && (out.at(-1) + sentence).length > most) out.push("");
    out[out.length - 1] += sentence;
  }
  return out.map((t) => t.trim()).filter(Boolean);
}
