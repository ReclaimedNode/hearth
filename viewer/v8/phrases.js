// The small notation in which the pages write down what can be said to them, and how a sentence is made plain before it is compared.
// Written for this project. No page, no server: words in, meaning out.
//
// A sentence is first made plain (hear): small letters, no punctuation, "3 D" as "3d", without the assistant's name and politeness
// around it. The phrases are written like this:
//
//   (a|b c)     one of these            word? (a|b)?   may be missing           word~s     "word" or "words"
//   <it>        a group with a name     {name: a|b}    remembered under a name  @          any one word        ..5   up to five words
//   /a+b/       a regular expression, for one word
//
//   const { only, within, starting } = phrases({ it: "it|this|that" });
//   const louder = only("(make|turn) <it> louder");        louder("Hey, can you turn that louder, please?") -> {}      louder("louder") -> null
//
// only("...") has to be the whole sentence, starting("...") its beginning, within("...") may stand anywhere in it. Each takes any number of
// phrases and gives a function: sentence -> what was remembered ({} when nothing had a name), or null.

const plainWord = (w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/~s$/, "s?");

/** The notation as a regular expression. Every word brings the space in front of it along, so a missing one leaves no gap. */
function translate(text, groups) {
  let at = 0;
  const choices = (end) => {
    const all = [""];
    while (at < text.length && text[at] !== end) {
      const c = text[at];
      if (c === " ") at++;
      else if (c === "|") { all.push(""); at++; } else all[all.length - 1] += optional(one(c));
    }
    at++;
    return all.join("|");
  };
  const until = (mark) => { const to = text.indexOf(mark, at), s = text.slice(at, to); at = to + 1; return s; };
  const one = (c) => {
    if (c === "(") { at++; return `(?:${choices(")")})`; }
    if (c === "{") { at++; const name = until(":"); return `(?<${name}>${choices("}")})`; }
    if (c === "<") { at++; return `(?:${translate(groups[until(">")], groups)})`; }
    if (c === "/") { at++; return ` (?:${until("/")})`; }
    if (c === "@") { at++; return " [^ ]+"; }
    const word = text.slice(at).match(/^\.\.\d+|^[^ |(){}<>?]+/)[0];
    at += word.length;
    return word.startsWith("..") ? `(?: [^ ]+){0,${word.slice(2)}}?` : ` ${plainWord(word)}`;
  };
  const optional = (part) => { if (text[at] !== "?") return part; at++; return `(?:${part})?`; };
  return choices("");
}

const matcher = (source) => {
  const re = new RegExp(source);
  return (q) => { const m = re.exec(` ${hear(q)}`); return m ? Object.fromEntries(Object.entries(m.groups || {}).map(([name, said]) => [name, said?.trim()])) : null; };
};
/** groups: { name: "phrase" }, used as <name>; a group may use others. */
export function phrases(groups = {}) {
  const any = (list) => list.map((text) => translate(text, groups)).join("|");
  return {
    only: (...list) => matcher(`^(?:${any(list)})$`),
    within: (...list) => matcher(`(?:${any(list)})(?= |$)`),
    starting: (...list) => matcher(`^(?:${any(list)})(?= |$)`),
  };
}

const POLITE = /^(?:(?:hey|ok|okay|alright|please|now|and|also|then|let's(?! (?:do|go|have|look|see|try))|so|i want you to|go ahead and|(?:can|could|would|will) you|(?:jarvis|jervis)) )+(?=[^ ])/;
const THANKS = /( not now)?(?: (?:please|now|sir|for me|thanks|thank you))*$/;          // "not now" is an answer. No look-behind: an older Safari can't read it
let lastHeard = ["", ""];                          // forty phrases look at the same sentence, one after the other
/** The sentence made plain. */
export function hear(q) {
  const raw = String(q || "");
  if (lastHeard[0] === raw) return lastHeard[1];
  let s = raw.toLowerCase().replace(/[’`]/g, "'").replace(/%/g, " percent ").replace(/[^\p{L}\p{N}' ]+/gu, " ").replace(/\s+/g, " ").trim();
  s = s.replace(/\b(?:3|three) d\b/g, "3d").replace(/\b(let|that|what)s\b/g, "$1's").replace(/\bim\b/g, "i'm");
  const bare = s.replace(POLITE, "");
  s = bare.replace(THANKS, "$1") || bare;
  lastHeard = [raw, s];
  return s;
}
/** Without the name of the assistant, wherever it stands: "No Jarvis, it's fine." */
export const nameless = (q) => String(q).replace(/[,\s]*\b(?:jarvis|jervis)\b[,:]?/gi, " ").trim();
export const words = (q) => hear(q).split(" ").filter(Boolean);

/** "Pull up the pendulum simulation": which of the saved ones is meant, the best match or null. asks: the sentence, with what was named in ( ) · named: is it about one of these at all · drop: words that say nothing ·
 *  about(s): the words it is known by · loose: "wave" also finds "waves" */
export function savedOne(saved, q, asks, { named = () => true, drop, about = (s) => s.title, loose = false }) {
  const m = asks.exec(hear(q));
  if (!m || !named(hear(q))) return null;
  const asked = m[1].split(" ").filter((w) => !drop.split(" ").includes(w));
  if (!asked.length) return /\blast\b/.test(m[1]) ? saved[0] : null;
  const score = (s) => { const has = hear(about(s)).split(" "); return asked.filter((w) => has.some((h) => h === w || loose && (h === `${w}s` || `${h}s` === w))).length / asked.length; };
  const best = [...saved].sort((a, b) => score(b) - score(a))[0];
  return best && score(best) >= .6 ? best : null;
}
