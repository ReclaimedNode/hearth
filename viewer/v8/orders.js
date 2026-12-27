// What a sentence asks for. Written for this project. No page, no server: words in, { does, ... } out. talk.js asks here first and does what comes back (doings.js);
// a sentence that is none of these goes to the brain.
//
// The phrases are in the notation of phrases.js. The order counts: the first that fits takes the sentence. "routes" is the place in that order where the other parts of
// the page (window.__jarvisRoutes: missions, faces, the stage ...) are asked.
import { phrases, hear } from "./phrases.js";

const { only, within, starting } = phrases({
  my: "my|the", your: "your|the", it: "it|that|this", whats: "what's|what is", list: "list|to do|to dos|todo|todos|task|tasks", mail: "inbox|email|emails|e mail|e mails|mail", folder: "downloads|desktop|documents",
  notes: "(my|the|your) (brain|note|notes|graph|vault|calendar|schedule|inbox|email|emails|e mail|e mails)",
  n: "/\\d{1,3}/", web: "web|internet|online", briefing: "(morning|daily|proactive) /brief\\w*/", character: "critic|pirate|coach|butler",
  usual: "usual|normal|default|own|real|old|regular", who: "i|we", mark: "circle|ring|target|marker", engine: "brain|model|engine",
});

// ---------------------------------------------------------------- the words themselves, as they were said (hear() makes them small and drops the commas)
/** What stands after the phrase, in the speaker's own writing: "" when nothing does, null when the sentence doesn't begin with it. */
function after(q, phrase) {
  const said = q.trim();
  let end = -1, before = null, count = 0;
  for (const word of said.matchAll(/\S+/g)) {
    const to = word.index + word[0].length, plain = hear(said.slice(0, to));
    if (plain !== before && phrase(said.slice(0, to))) end = to;          // the longest that is still the phrase; a "please" at its end belongs to what follows
    before = plain;
    if (++count > 12) break;                                              // no phrase is longer than that
  }
  return end < 0 ? null : said.slice(end).replace(/^[\s:,-]+/, "").trim();
}
/** The same words, the way they stand in the sentence ("gemma 4" -> "Gemma-4"). */
function asSaid(q, plain) {
  const all = [...q.matchAll(/\S+/g)], small = (t) => t.toLowerCase().replace(/[’`]/g, "'").replace(/[^\p{L}\p{N}' ]+/gu, " ").replace(/\s+/g, " ").trim();
  for (let from = all.length - 1; from >= 0; from--) for (let to = from; to < all.length; to++) {
    const piece = q.slice(all[from].index, all[to].index + all[to][0].length);
    if (small(piece) === plain) return piece.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
  }
  return plain;
}

// ---------------------------------------------------------------- answers
export const agrees = only("do it|send it|post it|go ahead|confirm|yes|yes (do it|send it|go ahead)|do|make it so|proceed|approve|approved|go for it");
export const refuses = starting("no|nope|don't|dont|do not|cancel|stop|never mind|nevermind|stand down|forget it|leave it");
export const givesUp = only("stop|cancel (it|that)?|never mind|nevermind|forget it|stand down");
/** An answer that is complete with a single word or two. */
export const isShort = starting("stop|wait|cancel|yes|no|nope|do it|send it|go ahead|read it|thank you|thanks|that's all|never mind|nevermind|goodbye");

// ---------------------------------------------------------------- the computer: { action, value } for POST /os. Only as a plain order; "can you open the garage" is for the brain.
const PROGRAM = /chrome|safari|notes|finder|terminal|code|slack|figma|obsidian|arc|spotify|mail|messages|preview/i;
const MAC = [
  [only("(set|turn)? the? volume (to|at)? {value: <n>} percent?"), "volume"],
  [only("(turn|volume)? the? (sound|volume)? up|louder"), "volume", "up"], [only("(turn|volume)? the? (sound|volume)? down|quieter"), "volume", "down"],
  [only("mute (the (sound|audio|mac))?"), "volume", "mute"], [starting("unmute"), "volume", "unmute"],
  [only("(switch to|turn on|enable|go)? dark mode on?"), "dark", "on"], [only("(switch to|turn off|disable)? (dark mode off|light mode on?)|turn off dark mode|disable dark mode"), "dark", "off"], [only("toggle (dark|the) mode"), "dark", "toggle"],
  [only("turn (wifi|wi fi) {value: on|off}"), "wifi"], [only("turn bluetooth {value: on|off}"), "bluetooth"], [only("connect <my>? airpods"), "airpods", "connect"],
  [only("(go to)? sleep|put the (mac|computer) to sleep"), "sleep", "system"], [only("(turn off|kill) the (screen|display)|screen off"), "sleep", "display"],
  [only("(dim|darken) the screen|brightness down"), "brightness", "down"], [only("brighten (the screen|up)|brightness up"), "brightness", "up"], [starting("set? brightness to? {value: <n>}"), "brightness"],
  [only("turn? (night shift|nightshift) {value: on|off}"), "nightshift"], [only("{value: evening|cinema|focus|bright|morning} mode"), "scene"],
];
const launch = only("(open|launch|start) {value: @ ..12}"), ours = within("(pod bay|note|node|inbox|project|folder|wiki|page)");        // what was made here is for the brain
const quit = only("(quit|close) {value: @ ..12}"), notAProgram = within("everything|all|the (card|note|inbox)");
const cleanSlate = only("clean slate (except {value: @ ..12})?|(quit|close) everything (except {value2: @ ..12})?");
const beside = only("(put|move|snap)? {app: @ ..5} (on|to)? the? {side: left|right|top|bottom|center|(top|bottom) (left|right)} (half|side)?"), arrange = only("(split screen|arrange) {value: @ ..20}");
function computer(q) {
  for (const [phrase, action, value] of MAC) { const m = phrase(q); if (m) return { action, value: value ?? m.value }; }
  let m;
  if ((m = launch(q)) && !ours(m.value)) return { action: "launch", value: m.value };
  if ((m = cleanSlate(q))) return { action: "clean_slate", value: m.value || m.value2 || "" };
  if ((m = quit(q)) && !notAProgram(m.value)) return { action: "quit", value: m.value };
  if ((m = beside(q)) && PROGRAM.test(m.app)) return { action: "window", value: `${m.app} ${m.side.replace(" ", "-")}` };
  if ((m = arrange(q))) return { action: "arrange", value: m.value.replace(/ and /g, "; ").replace(/ (?:on|to) the /g, ":") };
  return null;
}

// ---------------------------------------------------------------- the other phrases with something in them
const goodbye = starting("that's all|that will be all|stop listening|go to sleep|dismiss|dismissed|stand down|we're done|i'm done|goodbye|good night");
const quiet = within("that's (ok|okay|fine)|no need (to|for) keep? /(?:updat|check)\\w*/|(don't|dont|do not) (have|need) to keep? me? (/updat\\w*/|posted|informed)",
  "stop the? (updates|updating)|no more updates|(get|come) back to me when|let me know (once|when) (it's|its|you're|youre) done|quiet until");
const myList = starting("<whats> on my <list>|my (list|task|tasks|to do|to dos|todo|todos)|what (do|should) i (do|need to do|work on)");
const COUNT = { one: 0, 1: 0, two: 1, 2: 1, three: 2, 3: 2, four: 3, 4: 3, five: 4, 5: 4 };
const link = only("yes? open (it|that|them|the link|(link|number)? {n: one|two|three|four|five|1|2|3|4|5}) (in a new tab)?");
const hubKeeps = starting("remember|don't forget|dont forget|keep in mind|from now on");                   // memory_link.py keeps these, the whole sentence, the same as from a phone
const TIED = /\s+(?:(?:and\s+)?(?:connect(?:ed|ing)?|link(?:ed|ing)?|wired?)\s+(?:(?:it|this)\s+)?to|under|next to|near)\s+(?:(?:my|the)\s+)?/i;
const aReminder = starting("remind me|(add|set|create) a? reminder"), someList = within("<list>|lists");
const provider = only("(use|switch to|go to|try|speak (in|with)) (your|the)? {name: local|studio|offline|free|cloned|cloud|online|premium|automatic|auto} voice");
const voiceName = only("(switch|change) your? voice to the? {name: @ ..5} voice?|(speak|talk) (in|with|like) (the|a)? {other: @ ..5} voice?");
const brainName = only("(try on|put on|(switch|swap|change) (your|the)? <engine> over? (to|for)) (the|your|a|an)? {name: @ ..6} <engine>? (using|use|with|via|through|over|on) (the|your)? (open router|openrouter) ..8",
  "(try on|put on|(switch|swap) (your|the)? <engine> over? (to|for)|change (your|the)? <engine> to) (the|your|a|an)? {other: @ ..6} <engine>?");
const dial = only("set? {name: humor|honesty} (setting|level|dial)? (to|at)? {value: <n>} percent?"), character = only("((switch|go|change) to?)? {name: <character>} mode|be the? {other: <character>}");
const tidy = only("(clean up?|organize|organise|tidy up?) <my>? {folder: <folder>} folder?");
const listItem = only("add a? task|add to my (list|to do|todo)|put on my list|to do|todo");          // "To-do: water the plants", but not "To do that, ..."
const intoWhat = only("(make|turn) <my>? clipboard (into|a|an)?"), goTo = only("show me?|go to|take me to|fly to|navigate to|jump to|where|where's|wheres|where is");
const myDay = starting("good morning|brief me on <my> day|my briefing|morning briefing"), briefMe = starting("brief me"), briefOn = starting("brief me on");
const aFile = only("(find|locate|pull up|open) me? (the|my|a)? {what: @ ..12 /\\w*(?:pdf|file|doc|invoice|receipt|screenshot|download|presentation|spreadsheet|image|photo|contract|report)\\w*/ ..8}");
const search = starting("(do (some|a bit of|a little))? (research|look up|google|find out|search)"), online = within("(search|look ..4 up) on? the? <web>"), ofOurs = within("<notes>");
const looksUp = within("find|dig|research|check"), onTheWeb = within("online|on the (web|internet)");

/** "Add to my roasting note: buy more filters" -> { target, text }. Spoken, there is no colon: "... to my roasting note buy more filters". */
function addition(q) {
  const rest = q.match(/^\s*(?:add|append|jot)\b.*?\bto (?:my )?(.+)$/i)?.[1].trim();
  const parts = rest && (rest.match(/^(.*?)\s*:\s*(.+)$/) || rest.match(/^(.*?)\s+-\s+(.+)$/) || rest.match(/^(.*?)\bnote\b\s+(.+)$/i));
  const target = parts?.[1].replace(/\s*\bnote\b\s*$/i, "").trim();
  return target && target.toLowerCase() !== "note" && { target, text: parts[2].trim() };
}
const aNote = only("(add|create|drop|make) (a|another|new)? new? (node|sphere|bubble|note) (about|for|called|on|that)?");
const newNote = (q) => {
  const about = after(q, aNote);
  if (!about) return null;
  const [topic, target = ""] = about.replace(/[\s.!?]+$/, "").replace(/\s+(?:for me|please)$/i, "").split(TIED);
  return { topic, target };
};

// ---------------------------------------------------------------- all of it, in order: [what it does, the test]. A test gives true, or what doings.js has to know, or nothing.
// ANY takes the sentence however it begins. PLAIN wants it without "can you ..." or "please ..." in front: with that, the brain and its tools do better.
const ANY = (test) => test, PLAIN = (test) => (q, x) => x.plain && test(q, x);
const text = (phrase) => PLAIN((q) => { const t = after(q, phrase); return t === null ? null : { text: t || q }; });
const named = (phrase) => (q) => { const m = phrase(q); return m && { name: asSaid(q, m.name || m.other) }; };
const always = (more, test) => (q, x) => (test(q, x) ? more : null), on = { on: true }, off = { on: false };
const RULES = [
  // the conversation itself, and what is waiting for a yes
  ["goodbye", (q, x) => x.handsFree && ((x.plain && goodbye(q)) || /^\s*thank(?:s| you),? jarvis\b/i.test(q))],          // "thank you" alone is an answer; with the name it is the end
  ["hush", (q, x) => x.reporting && quiet(q)],
  ["readBack", always(off, within("you? (don't|dont|do not) (have|need) to read", "no need to read", "stop reading (it|everything|/things?/|/answers?/) (back|out loud|aloud)", "/i'?ll/ read (it|that|them) myself"))],
  ["readBack", always(on, within("read (it|everything|/things?/|/answers?/) (back|out loud|aloud) (again|from now on)", "start reading (/things?/|/answers?/) (back|out loud|aloud)",
    "go back to reading things? (out loud|aloud)", "turn the? (read (back|backs)|/readbacks?/) back? on"))],
  ["agree", (q, x) => x.pending && agrees(q)],
  ["refuse", (q, x) => x.pending && refuses(q)],
  ["open", (q, x) => { const m = x.links && link(q); return m && { index: COUNT[m.n] || 0 }; }],
  ["readOut", ANY(only("(yes please?)? (read (it|that|this|them|the note|aloud|out loud)? out? loud? (to me)?|out loud)"))],
  // things to keep
  ["aboutMe", text(only("note to self|for (future|the) (reference|record)"))],
  ["newNote", ANY(newNote)],
  ["ring", PLAIN(only("(draw|put|show) (a|the)? <mark> ((on|at|in) (my|the)? (screen|display|desktop|middle|center))?"))],
  ["note", text(only("note (that|down)?|jot down|make a note that?|save that"))],
  ["recall", PLAIN(starting("remind me what <who> (did|worked on)"))],
  ["task", text(only("remind me to?|(add|set|create) a? reminder (to|that|for me to)?"))],
  ["task", (q, x) => !x.elsewhere(q) && text((s) => listItem(s) && !/^\s*to do\b/i.test(s))(q, x)],
  ["tasks", PLAIN((q, x) => !x.elsewhere(q) && myList(q))],
  // how it behaves
  ["briefings", always(off, within("(turn off|disable|stop) my? <briefing>|no more morning briefings|morning /briefings?/ off"))],
  ["briefings", always(on, within("brief me (every|each) (morning|day)|(turn on|enable|start) my? <briefing>|wake me up? (each|every) morning|morning /briefings?/ on"))],
  ["undisturbed", PLAIN(always(off, starting("focus mode? off|exit focus|you can interrupt|resume alerts|stop focus|disturb me|dnd off|come back")))],
  ["undisturbed", PLAIN(always(on, starting("focus mode|do not disturb|don't disturb me|dont disturb me|stop interrupting|quiet mode|hold my? (calls|alerts|notifications)|dnd")))],
  ["strict", PLAIN(always(off, only("strict mode? off|relaxed mode|conversational mode|(you can)? listen for (follow up|follow ups|/followups?/) again?|be less strict")))],
  ["strict", PLAIN(always(on, only("strict mode on?|require your name|only (respond|answer|listen) (to|when) (i say)? your name|(be less|stop being so?) (sensitive|jumpy|trigger happy)",
    "stop (answering|responding) (to|on) (noise|nothing|everything)|no more (follow up|follow ups|/followups?/)")))],
  ["strict", always(on, (q) => /^\s*only (?:respond|answer|listen) (?:to|when) (?:i say )?jarvis\s*[.!?]*$/i.test(q))],
  ["interrupting", PLAIN(always(off, only("(disable|turn off|stop|no more) the? (instant|voice)? /interrupt(?:ions?|ing)?/|(finish|complete) your sentences")))],
  ["interrupting", PLAIN(always(on, only("(enable|turn on|allow|arm) the? (instant|voice)? /interrupt(?:ions?|ing)?/|let me (interrupt|cut) you off?")))],
  ["pairing", PLAIN(only("(<whats> <my>?)? pocket code|(pair|connect) <my>? phone|is my phone (paired|connected)|phone status"))],
  ["cards", PLAIN(starting("what needs me|anything pending|any cards|my (queue|cards|agent inbox)|what's pending|show me? my? (queue|cards)|read me? my (queue|cards)|catch me up on my (queue|cards)"))],
  ["recall", PLAIN(starting("what (was|were) <who> (doing|working on|up to)|what did <who> (do|work on|discuss|get up to)|when did i first? (mention|say|start|talk about|work on|build)",
    "what happened (on|last|yesterday|this)|take me back to"))],
  // voice, brain, character
  ["voices", PLAIN(starting("(what|which) voices (do you have|can you (do|use|wear))|list your? voices|show me your voices"))],
  ["voice", PLAIN(always({ name: "default" }, only("(go|switch|change)? back to your <usual> voice")))],
  ["voice", named(provider)],
  ["voice", always({ name: "me" }, only("(use|switch to|(speak|talk) (in|with)|put on|try) (my|your (owner|owners|owner's)) own? (voice|clone|cloned voice)"))],
  ["engine", PLAIN(only("(use|switch to) the? (realtime|real time|gpt|openai|auto) voice? (engine|agent|mode|voice)?"))],
  ["voice", PLAIN(named(voiceName))],
  ["brains", PLAIN(starting("(what|which) (brains|models|engines) (do you have|can you (run|wear|use))|list your? (brains|models)|show me your brains"))],
  ["brain", PLAIN(always({ name: "default" }, only("(go|switch|swap|change)? back to your? <usual> (<engine>|self)?")))],
  ["brain", named(brainName)],
  ["dial", PLAIN(dial)],
  ["character", PLAIN(named(character))],
  ["candid", PLAIN(starting("(give me)? your? (unfiltered|brutally honest|no filter|candid) /(?:assessment|opinion|take|review|thoughts?)/"))],
  // the other parts of the page, then this computer
  ["route", (q, x) => { const route = x.routes(q); return route && { route }; }],
  ["computer", PLAIN((q) => { const spec = computer(q); return spec && { spec }; })],
  ["tidy", PLAIN(tidy)],
  ["screenshots", PLAIN(only("rename <my>? /screenshots?/ (by content)?"))],
  ["type", PLAIN(always({ text: "" }, only("type <it> (here|in|into (this|the) (field|box|app))?")))],
  ["type", (q) => { const m = q.match(/^\s*type[:,] (.+)$/i); return m && { text: m[1].trim() }; }],
  ["clippings", PLAIN(only("(what's|what is|what did i) (on|in)? my? (clip|clipboard|clip board) copy?|clipboard history|what did i copy (earlier|last)?"))],
  ["copy", PLAIN(only("copy (that|it|your (answer|reply))"))],
  ["clipInto", PLAIN((q) => { const how = after(q, intoWhat); return how && { how }; })],
  ["file", PLAIN((q) => { const m = aFile(q); return m && { name: asSaid(q, m.what) }; })],
  // what is going on
  ["urgent", PLAIN(starting("anything (new|important|urgent|i should know|i need to know)|any (update|updates|new|news|alert|alerts)|what's new|pulse check|catch me up"))],
  ["briefing", PLAIN((q) => myDay(q) || (briefMe(q) && !briefOn(q)))],
  ["mail", PLAIN(starting("check my? <mail>|<whats> in my <mail>|read me? my <mail>|triage my? <mail>|any important? <mail>|do i have any? important? <mail>"))],
  // the screen, the telephone, the web, the brain's tools, the galaxy
  ["researchScreen", (q, x) => x.sharing && !ofOurs(q) && (search(q) || online(q) || (looksUp(q) && onTheWeb(q)))],
  ["guide", ANY(within("show me (how|where)|where (do|should) i (click|tap|go|look)|point (at|to|it out)|guide me|walk me through|highlight (it|that|the|where)|(draw|put) a? (circle|ring) around"))],
  ["look", ANY(within("(see|look at|looking at|read|describe|check|scan|view|watch) (my|the|this|your)? /screens?/|(what|what's|what is) on (my|the|your)? /screens?/|what (do|can) you see",
    "what are you (seeing|looking at)|what /you'?re/ (seeing|looking at)|what you are seeing|what am i (looking at|seeing)|tell me what (/you'?re/|you are)? seeing"))],
  ["call", PLAIN(starting("call|phone|ring|dial|give ..8 a call|book me? a (table|reservation|appointment)|make (a|the)? phone? call"))],
  ["addition", (q, x) => !x.elsewhere(q) && addition(q)],
  ["research", (q) => (search(q) || online(q)) && !ofOurs(q)],
  ["chore", ANY(within("my (calendar|schedule)|research ..12 (on|with|in|using) (the web|google)|search the web|look ..12 up online|draft (a|an)? (email|e mail|reply|message)",
    "reply to (my|the|that|this|him|her|them)|on my (computer|mac|laptop)|open the? (app|chrome|browser|finder|safari|terminal)|fill (out|in) (the|my|this)|book ..12 online"))],
  ["goTo", PLAIN((q) => { const topic = after(q, goTo); return topic === null ? null : { topic }; })],
];
/** now: { handsFree, reporting, pending, links, sharing, lists } as it is at this moment; routes(q): whether another part of the page takes it.
 *  -> { does, ... }; does is "ask" when the sentence is for the brain. */
export function order(sentence, now = {}, routes = () => null) {
  const q = String(sentence), first = q.trim().toLowerCase().replace(/’/g, "'").match(/[\p{L}\p{N}']+/u)?.[0] || "";
  const x = { ...now, routes, plain: hear(first) === hear(q).split(" ")[0],
    elsewhere: (s) => now.lists && !!someList(s) && !aReminder(s) };          // the household keeps its lists somewhere else (Home Assistant, Google): the brain has the tools for them
  for (const [does, test] of RULES) { const m = test(q, x); if (m) return { ...(m === true ? {} : m), does }; }
  return { does: "ask" };
}

// ---------------------------------------------------------------- "one moment": only for a question that looks like work, never in reply to a joke
const work = within("(what|what's|whats) (is|are|was|were|about|happened)|what's|whats|(who's|who is|who are|who was)|when (is|was|did|does|do|will)|where (is|are|was|did|do)|why (is|was|did|does|do)",
  "how (much|many|does|did|long|old|far|big|often)|do (i|we) have|did (i|we)|tell me (about|what|how|the)|give me (the|a|an)|summarize|summarise|explain|compare|list (my|the|all)|walk me through");
const chat = within("how (are|is|was)|how's (it|that)|what do you think|your /(?:opinion|take|thoughts?)/|do you (think|like|reckon|agree)|hello|hey there|hiya|good (morning|evening|afternoon|night)",
  "thanks|thank you|joke|funny|how about you|what's up|wish me|i (think|feel|reckon)|honestly");
export const isWork = (q) => !!work(q) && !chat(q) && !/\b(?:hello|hey there|thank(?:s| you))\b/i.test(q);
