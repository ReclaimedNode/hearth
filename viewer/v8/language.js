// language.js: which language Jarvis answers in, on this page. Written for this project (2.0.0).
//   "speak Spanish" · "answer me in French" · "back to English" · "what languages do you speak?"
//   "listen in Spanish": the microphone follows too (normally you speak English and he answers in the other language)
//
// The server decides (lang_link.py: GET /api/lang, POST /lang) and each person has their own. This page only shows it and
// tells the voice code: window.__jarvisLang (the voice), window.__jarvisEar (the microphone), and a "jarvis-lang" event.
const LANGUAGES = {      // code: [locale for the browser, its own name, the other words people say for it]
  en: ["en-US", "English"], es: ["es-ES", "Español", "Spanish"], fr: ["fr-FR", "Français", "French"], de: ["de-DE", "Deutsch", "German"],
  it: ["it-IT", "Italiano", "Italian"], pt: ["pt-BR", "Português", "Portuguese"], nl: ["nl-NL", "Nederlands", "Dutch"],
  hi: ["hi-IN", "हिन्दी", "Hindi"], ur: ["ur-PK", "اردو", "Urdu"], ar: ["ar-SA", "العربية", "Arabic"], ja: ["ja-JP", "日本語", "Japanese"],
  ko: ["ko-KR", "한국어", "Korean"], zh: ["zh-CN", "中文", "Chinese", "Mandarin"], ru: ["ru-RU", "Русский", "Russian"],
  tr: ["tr-TR", "Türkçe", "Turkish"], pl: ["pl-PL", "Polski", "Polish"],
};
const WORDS = Object.values(LANGUAGES).flatMap(([, ...names]) => names).map((n) => n.toLowerCase());
const NAME = "(" + WORDS.concat("espanol", "francais", "portugues").join("|") + ")";
const HEY = "^\\s*(?:(?:hey |ok(?:ay)? )?jarvis[,!]?\\s+)?";
const END = "(?:\\s+(?:please|from now on))?\\s*[.!?]*\\s*$";
const said = (body) => new RegExp(HEY + body + END, "i");
const PHRASES = [
  [said("(?:listen (?:to me )?in|i(?:'ll| will|'m going to) (?:be )?speak(?:ing)?(?: to you)? in) " + NAME), (w) => listenIn(w)],
  [said("(?:please )?(?:speak|talk|answer|reply|respond)(?: to me)?(?: only)?(?: in)? " + NAME), (w) => change(w)],
  [said("(?:switch|change)(?: the language)? to " + NAME), (w) => change(w)],
  [said("switch the language to (\\w+)"), (w) => change(w)],                 // a language he doesn't have: the server says which he does
  [said("(?:go )?back to (?:normal |plain )?(english)"), (w) => change(w)],
  [new RegExp("\\byou (?:only |should |can |will )?(?:speak|talk|answer|reply|respond)(?: back)?(?: to me)?(?: only)? in " + NAME + "\\b", "i"), (w) => change(w)],
  [said("(?:what|which) languages (?:do|can) you speak"), () => list()],
];
const EAR = "kg.earFollows", LAST = "jarvis-lang";       // LAST: the language used before the server has answered
const store = { get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set: (k, v) => { try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k); } catch (e) { /* private window */ } } };

let J = null, code = LANGUAGES[store.get(LAST)] ? store.get(LAST) : "en", chip = null;

function use(next, quiet) {
  if (!LANGUAGES[next]) return;
  const changed = next !== code;
  code = next;
  const foreign = code !== "en", locale = foreign ? LANGUAGES[code][0] : "";
  window.__jarvisLang = locale;
  window.__jarvisEar = store.get(EAR) ? locale : "";
  store.set(LAST, foreign ? code : "");
  if (document.body) paint();
  if (changed && !quiet) window.dispatchEvent(new CustomEvent("jarvis-lang", { detail: code }));
}
function paint() {
  if (code === "en") { if (chip) chip.remove(); chip = null; return; }
  if (!chip) {
    chip = document.createElement("div");
    chip.id = "j-lang-holder";
    chip.style.cssText = "position:fixed;right:34px;top:calc(46% + 186px);width:204px;text-align:center;z-index:60;pointer-events:none;" +
      "color:#34d399;font:600 12px/1.4 -apple-system,'Segoe UI',sans-serif";
    document.body.appendChild(chip);
  }
  chip.textContent = "🌐 " + LANGUAGES[code][1];
}
async function refresh() {
  if (document.hidden) return null;
  try { const r = await fetch("/api/lang"); const d = r.ok ? await r.json() : null; if (d && d.code) use(d.code); return d; } catch (e) { return null; }
}
async function change(word) {
  const d = await J.post("/lang", { lang: word }, 15000).catch(() => null);
  if (!d || !d.code) return J.say((d && d.error) || "I couldn't change the language, sir.");
  use(d.code);
  return J.say(d.line || "Done, sir.");
}
async function listenIn(word) {
  const english = /^english$/i.test(word);
  store.set(EAR, english ? "" : "1");
  if (!english) return change(word);
  use(code);
  return J.say("I'll listen in English, sir, and answer in the language you chose.");
}
async function list() {
  const d = await refresh(), names = (d && d.spoken) || [];
  return J.say(names.length ? `I speak ${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}, sir. Say "speak Spanish", for example.`
    : "I can't check that just now, sir.");
}

use(code, true);
const wait = setInterval(() => {
  if (!window.__jarvis) return;
  clearInterval(wait);
  J = window.__jarvis;
  const routes = (window.__jarvisRoutes = window.__jarvisRoutes || []);
  for (const [re, go] of PHRASES) routes.push({ re, handler: (q, m) => go(m && m[1]) });
  paint(); refresh();
  setInterval(refresh, 20000);                                  // the brain can change it from any wording, on any device
  document.addEventListener("visibilitychange", refresh);
  const answer = document.getElementById("j-answer");
  let soon = 0;
  if (answer) new MutationObserver(() => { clearTimeout(soon); soon = setTimeout(refresh, 2000); }).observe(answer, { childList: true, characterData: true, subtree: true });
}, 150);
