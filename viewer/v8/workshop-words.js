// What people say to the Workshop, and what they mean. Written for this project. Words in, meaning out: nothing here decides whether a phrase
// makes sense just now, fable.js does. The notation of the phrases is explained in phrases.js. Lists of plain words are in alphabetical order.
import { hear, phrases, words } from "/v8/phrases.js";

const { only, within, starting } = phrases({
  it: "it|this|that",
  my: "the|my|your",
  machine: "the (build|computer|engine|fans|jet|machine|motor|pc|rig|turbine|turbofan)",
  engine: "it|her|<machine>",
  power: "power|throttle|thrust",
  number: "/\\d{1,3}/|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|a? hundred|one hundred",
  gestures: "(hand|finger)? gesture~s (control~s|mode|tracking)?|hand (control~s|tracking)|(holo|hollow) hand~s|/(?:holo|hollow)hands?/|holo|motion control~s",
  air: "airflow|air flow|heat (view|map)?|thermal~s|thermal (view|camera|map)|temperature~s|temps|cooling",
  piece: "bit|component|one|part|piece|thing",
  mini: "diorama|miniature|paper model|scale model",
  shot: "beauty shot|hero shot|photo|photograph|picture|product shot|render|rendering|studio shot",
  home: "<it>|the (apartment|design|flat|home|house|model|place|plan|product|whole thing)",
  time: "afternoon|dark|dawn|day|day time|daylight|daytime|dusk|evening|golden hour|midday|midnight|morning|night|night time|nighttime|noon|sunrise|sunset|twilight",
  crew: "(my|our|the|your) (whole|entire|full)? (crew|employees|specialists|staff|team)",
});

const any = (list, q) => list.some((f) => f(q));

/* ---------------------------------------------------------------- hands */
const handsOn = only("(activate|bring up|enable|give me|i want|i want to use|let me use|start|switch on|turn on) <my>? <gestures>", "(turn|switch) <my>? <gestures> on",
  "<my>? <gestures> (on|up)?", "(track|follow|watch) my hand~s", "(let me|i want to)? (use my hand~s|control (<it>|the (bench|build|model|workshop)) with my (hand~s|finger~s))");
const handsOff = only("(deactivate|disable|end|kill|no more|stop|switch off|turn off) <my>? <gestures>", "(turn|switch) <my>? <gestures> off", "<my>? <gestures> (off|down|away)",
  "stop (tracking|following|watching) my hand~s");
/** "on", "off" or null. Never a bare "hands off": that is said to the assistant driving the computer. */
export const gestures = (q) => (handsOff(q) ? "off" : handsOn(q) ? "on" : null);

export const askedWhat = only("(what's|what is) <it> <piece>? (called|do|doing|for|here)?", "what am i (holding|looking at|pointing at|touching)", "what does <it> <piece>? do",
  "(tell me about|explain|what do you call) <it> <piece>?");

/* ---------------------------------------------------------------- a build that runs: its power, its air, its sound */
const COUNT = { ten: 10, twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90, hundred: 100 };
const amount = (said) => { const w = said.trim(); return Math.min(100, w in COUNT ? COUNT[w] : /hundred$/.test(w) ? 100 : Number(w)) / 100; };
const SET = "go to?|give (me|it)|set it? to|(bring|crank|push|put|run|set|take) <engine> (at|back to|down to|on|to|up to)";
const IDLE = 0.28, NOTCH = 0.24;
// each: the phrase, and the level it leads to from the level it finds
const LEVERS = [
  ["start", only("(boot|crank|fire|light|power|start) <engine> up", "(start|boot|power) up? <machine>", "run <machine>", "(switch|turn) <machine> on", "(switch|turn|power) on <machine>",
    "engine (on|start)", "ignition", "start (the|your)? engine~s"), (now) => (now < 0.25 ? 0.3 : now)],
  ["more", only("(rev|spool|throttle|wind) <engine>? up", "more <power>", "(raise|increase|push up) the <power>", "<power> up"), (now) => (now < 0.25 ? IDLE : Math.min(1, now + NOTCH))],
  ["full", only(`(${SET})? (full|max|maximum|take off|takeoff) <power>`, "<power> to? (full|max|maximum)", "floor it", "punch it", "give it everything", "all the way up"), () => 1],
  ["half", only(`(${SET})? half <power>`, "<power> to? half"), () => 0.5],
  ["idle", only("(bring|drop|ease|pull|take|throttle) <engine> (back|down)? to idle", "throttle? (back|down) to idle", "idle <machine>", "ground idle", "(set it? to|go to?)? idle"), () => IDLE],
  ["exact", only("(bring|put|set|take)? (<engine>|the)? <power> (up|down|back)? to {n: <number>} percent?", "{share: <number>} percent <power>",
    "(bring|crank|push|put|run|set|take) <engine> (at|back to|down to|on|to|up to) {level: <number>} (percent <power>?|<power>)"), (now, m) => amount(m.n || m.share || m.level)],
  ["less", only("(ease|spool|throttle|wind) <engine> (down|back|off)", "(throttle|spool) (down|back)", "less <power>", "(ease off|lower|pull back|reduce) the <power>", "<power> (down|back)"),
    (now) => (now - NOTCH >= 0.2 ? now - NOTCH : now > 0.05 ? IDLE : 0)],
  // "stop it" and "turn it off" are not here: they are said to the assistant
  ["stop", only("shut <engine> (down|off)", "shut (down|off) <machine>", "power <engine> (down|off)", "(cut|kill|power down|power off|stop|switch off|turn off) <machine>",
    "(switch|turn) <machine> off", "(kill|cut) the (power|fuel|throttle)", "engine (cut off|cutoff|off|shut down|shutdown|stop)", "<power> to? (zero|off)", "zero <power>"), () => 0],
];
/** -> { what, level(now) } or null */
export function lever(q) {
  if (words(q).length > 11) return null;
  for (const [what, says, level] of LEVERS) { const m = says(q); if (m) return { what, level: (now) => level(now, m) }; }
  return null;
}

const airOff = only("(cancel|clear|close|disable|get rid of|hide|kill|lose|no more|remove|shut off|stop|switch off|take away|turn off) (the|its|that)? <air> again?", "<air> (off|view off|away)");
const airOn = only("((show|give|get) me?|let me see|let's see|turn on|switch on|display|bring up|pull up) (the|its|that)? <air> again?", "<air> (on|view on)",
  "how (does|is) the? air (flow|flowing|move|moving) (through (it|this|the (pc|case|computer)))?", "how hot (is|does) (it|this|everything) (get|run)?");
export const airflow = (q) => (airOff(q) ? "off" : airOn(q) ? "on" : null);

// People ask for silence in too many ways for phrases ("turn off the sound for the fans"), so this one goes by single words: a short
// sentence that names the sound, or mutes the machine, and says which way. Not the assistant's own voice, not music.
const set = (list) => new Set(list.split(" "));
const SOUND = set("audio noise noises sound sounds volume"), MUTE = set("mute quiet quieten quieter silence unmute"), RUNS = set("computer engine fan fans it machine pc rig that them this");
const NOT_THIS = set("like mic microphone music notification notifications song video voice you your yourself");
const QUIET = set("cut disable down kill lose lower mute off quiet quieten quieter remove silence stop without"), LOUD = set("back enable hear louder on resume unmute up with");
export function sound(q) {
  const said = words(q), has = (some) => said.some((w) => some.has(w));
  if (said.length > 11 || has(NOT_THIS) || !(has(SOUND) || (has(MUTE) && has(RUNS)))) return null;
  if (!said.includes("unmute") && (has(QUIET) || within("no more|get rid of")(q))) return "off";
  return has(LOUD) ? "on" : null;
}

/* ---------------------------------------------------------------- the stage */
export const close = only("(close|dismiss|exit|hide|leave|put away) (<it>|the (board|design|model|page|scene|team|window|world))?", "(take me|go)? back to (the|my)? (galaxy|brain|graph)");
export const popOut = only("pop <it> out", "open <it> in (its|it's|a) (own|new|separate)? window", "(give|show) <it> (to me)? in? its own window", "make <it> (full screen|fullscreen)");
export const askedCost = within("(how much did|what did) <it> cost", "how long did <it> take", "how many tokens");

export const takeApart = within("(pull|take) <it> apart", "explode~d (view)?", "/exploded?/", "open <it> up", "show me the? inside", "(what's|what is) inside", "break <it> (down|apart)");
export const putTogether = within("put <it> back? together", "reassemble", "assemble (it|that)", "close (it|that) back? up", "back together");

const HOW = "(again|as it is|like this|now|off|out|properly)";
const picture = [
  within("(bring|get|give|show) (me|us)? back? (a|my|that|the)? (<mini>|finished (model|home|house)|<shot>|real (one|thing|version))", "(build|craft|create|make|turn) me? <home> (into|in to|to)? (a|an|the)? <mini>",
    "(back|switch|go back) to the (<mini>|photo|photograph)", "render (my|that|the|this) (plan|house|home|flat|apartment|place|model|design|product|<mini>)"),
  only("..12 (build|craft|create|give|make) me? (a|the) <mini> (of <home>|version)?", `(finish|photograph|render|shoot) <it> ${HOW}?`,
    `take (a|the|another) (new|product|proper|quick|studio)? (photo|photograph|picture|shot) (of (<it>|the (design|model|product|whole thing)))? ${HOW}?`,
    "(make|turn) <home> look? (into|in to|to)? (a|an)? (photo real|photoreal|photorealistic|photo realistic|photo quality|real|realistic|like a real? (photo|photograph))",
    "(make|turn) <home> (into|in to|to) (a|an)? (product|proper|real|studio)? (photo|photograph|picture|product shot)", "the? (<mini>|photo|photograph|product shot)"),
];
const namesPicture = within("..0 <mini>", "/\\S*(?:photo|picture|shot)\\S*/"), wantsToSee = within("back to|bring|get|give|show|switch to"),
  wantsToMake = within("build|craft|create|finish|make|photograph|render|shoot|take|turn"), afresh = within("again|another|new|re shoot|re take|reshoot|retake");
/** A finished picture of the model. -> null, or { named: a picture is spoken of; see: the one there is will do; again: a new one, whatever there is } */
export const askedPicture = (q) => (any(picture, q) ? { named: !!namesPicture(q), see: !!wantsToSee(q) || !wantsToMake(q), again: !!afresh(q) } : null);
export const backToModel = within("(show|give) me? back? (the|my)? (3d|live) live? (model|version|view)", "(back|go back|return|switch) to the 3d? live? model", "hide the (<mini>|render|picture|photo|photograph)",
  "show me the model");
export const savePicture = within("(download|export|keep|save) ..4 (<mini>|render|rendering|picture|image|photo|photograph)");

const lightOff = within("render <it>", "make <it> (real|solid)", "/solidify|materiali[sz]e/", "real materials", "(turn|switch) off? the hologram off?", "hologram off", "no more? hologram");
const lightOn = within("hologram|holographic|blueprint (mode|view)|x ray|xray|wireframe|wire frame"), stopping = within("off|no more|stop");
export const hologram = (q) => (lightOff(q) ? "off" : lightOn(q) && !stopping(q) && words(q).length <= 12 ? "on" : null);

const labelsOff = within("(clear|hide|lose|remove) the? (dimensions|labels|measurements|names)");
const labelsOn = within("(label|name|annotate) (it|them|everything|the (components|parts|pieces|rooms))", "(show|give) me? the? (dimensions|labels|measurements|names|room names|sizes)");
export const labels = (q) => (labelsOff(q) ? "off" : labelsOn(q) ? "on" : null);
const roofBack = only("(the|with the)? roof back? on");
const roofOn = within("(bring|close|place|put|show) me? (a|its|my|the)? roof"), roofOff = within("(hide|lift|lose|open|pop|remove|take) (off? the|a|its|my)? roof", "roof off", "(look|peek|see|show me) inside");
export const roof = (q) => (roofOn(q) || roofBack(q) ? "on" : roofOff(q) ? "off" : null);

/* ---------------------------------------------------------------- the camera */
const VIEWS = [
  ["above", { el: 78 }, within("from the? (top|above)", "/top ?(?:down ?)?view/", "/bird'?s? ?eye/", "overhead", "(look|looking) down")],
  ["low", { el: 3 }, within("from down? low", "low angle", "ground level", "eye level", "from (below|underneath)", "/worm'?s? ?eye/")],
  ["behind", { turn: 180 }, within("the other side", "from behind", "from the? back", "the back of (it|that)", "around the? back", "(turn|spin|flip) (it|that) (round|around)", "go (round|around)")],
  ["left", { turn: -90 }, within("from the? left", "the? left side", "(rotate|turn) it? (to the)? left")],
  ["right", { turn: 90 }, within("from the? right", "the? right side", "(rotate|turn) it? (to the)? right")],
  ["front", { az: 0, el: 8 }, within("from the? front", "front view", "(head|straight) on")],
  ["closer", { zoom: 1.75 }, within("zoom (way|right|all the way)? in", "closer", "get in close", "close up", "closeup")],
  ["back", { zoom: 0.56 }, within("zoom (way|right|all the way)? out", "further|farther", "pull back", "back up", "wider", "step back", "see (all|the whole) of it", "the whole thing")],
  ["still", { hold: 900000 }, within("stop (moving|orbiting|rotating|spinning|turning)", "hold (it|that)? still", "freeze (it|that|the camera|there)", "stay there")],
  ["turning", { spin: true }, within("(start|keep) (orbiting|rotating|spinning|turning)", "(spin|rotate) it", "give (it|me) a spin", "turntable", "turn table", "orbit around? it")],
];
// "put a tree on the left side", "zoom in on the door": those are about the build, and the brain has to read them
const change = within("add|build|change|color|colour|create|delete|design|draw|give|make|paint|place|put|remove|replace", "turn (it|the @) (into|in to|to)", "(at|into|on|to|toward|towards) (a|an|her|his|its|my|that|the|this) @");
/** Move the camera and nothing else: -> { name, how } or null */
export function view(q) {
  if (words(q).length > 13) return null;
  const rest = hear(q).replace(/\b(?:take|have) a look at (?:it|this|that)\b/, "").replace(/\b(from|to) the (?=left|right|top|front|back)/g, "$1 ");
  const hit = change(rest) && !only("give (it|me) a spin")(q) ? null : VIEWS.find(([, , says]) => says(q));
  return hit ? { name: hit[0], how: hit[1] } : null;
}
export const printFiles = within("(download|export|get me|give me|save|send me) ..6 (print|3d|stl|printer|cad) ..2 (file~s|model)", "(make|create) ..5 (cad|print|printable|printer|stl) ..2 file~s", "3d? print <it>");

/* ---------------------------------------------------------------- time of day and weather */
const HOUR = [["night", /night|dark/], ["dawn", /dawn|sunrise/], ["sunset", /sunset/], ["dusk", /dusk|evening|twilight/], ["golden hour", /golden/], ["afternoon", /afternoon/], ["morning", /morning/], ["noon", /./]];
const hourNamed = only("(make it|turn it (into|in to|to)?|switch it? to|set (it|the time) (of day)? to|change (it|the time) (of day)? to|take (it|me) to|show me? it? (at|in the|by)|let's (see|have|try) it? (at|in the)?|(see|have|try) it (at|in the)|go to) the? {hour: <time>} time?");
export function timeOfDay(q) {
  const said = hourNamed(q)?.hour?.trim();
  return !said ? null : said === "midnight" ? said : HOUR.find(([, says]) => says.test(said))[0];
}
export const studioLight = within("studio light~s", "studio lighting");
const sky = [
  ["clear", only("make it (clear|sunny)", "clear up? the? (fog|rain|skies|sky|storm|weather)", "(stop|end|get rid of) the (fog|lightning|rain|snow|storm|weather)")],
  ...[["storm", "lightning|storm|stormy|thunder storm|thunderstorm"], ["rain", "rain|rainy"], ["snow", "snow|blizzard|snowy"], ["fog", "fog|mist|foggy"]].map(([kind, named]) =>
    [kind, only(`(add|bring (in|on)|start|give me|make|summon|i want) (a|an|some|the)? (big|heavy|huge|light|little)? (${named})`, `make it (${named})`)]),
];
export const weather = (q) => sky.find(([, says]) => says(q))?.[0] || null;

/* ---------------------------------------------------------------- the shelf */
// the longer one first: "load up the jet" is not about something called "up the jet"
const SUMMON = "bring back|bring out|bring up|go to|load up|load|pull up|put up|switch to", FETCH = "get me|get|give me|let's (have|look at|see)|open up|open|see|show me|show";
const asksFor = only(`({plainly: ${SUMMON}}|{verb: ${FETCH}}) {name: @ ..7} (again|back|on the? (bench|stage|screen))?`);
const FILLER = set("3d a again an build demo design example for last latest me model my of old one our please previous saved scene showpiece that the this world your"), A_BUILD = /\b(?:build|model|design|showpiece|example|demo)(?: again)?$/;
const singular = (w) => (w.length > 3 && /[^s]s$/.test(w) ? w.slice(0, -1) : w);
export const titleWords = (title) => hear(title).split(" ").map(singular);
/**
 * "Pull up the jet engine": which of these builds ({ id, title, names }) is meant? -> { build, plainly, called, open } or null.
 * plainly: it was asked for as a saved build ("pull up ...", "... build"); called: by a name of its own; open: with "open". "Open the camera" is
 * none of these: that may be the camera itself.
 */
export function savedBuild(q, builds) {
  const m = asksFor(q);
  if (!m) return null;
  const name = m.name.trim(), wanted = name.split(" ").map(singular).filter((w) => !FILLER.has(w));
  if (!wanted.length || wanted.length > 5) return null;
  const own = name.replace(/^(?:the|my|that|your|our) /, ""), bare = own.replace(/ (?:build|model|design|showpiece|example|demo|one)$/, "");
  let best = null;
  for (const build of builds) {
    const title = titleWords(build.title), names = build.names || [], known = new Set([...title, ...names.flatMap(titleWords)]);
    if (!wanted.every((w) => known.has(w))) continue;
    const called = [own, bare, `the ${own}`].some((n) => names.includes(n)), score = (called ? 100 : 0) + (wanted.includes(title.at(-1)) ? 10 : 0) + (build.pin ? 5 : 0) + wanted.length / known.size;
    if (!best || score > best.score) best = { build, called, score };
  }
  if (!best) return null;
  const plainly = !!m.plainly || A_BUILD.test(name);
  return { build: best.build, plainly, called: best.called, open: /^ ?open/.test(m.verb || "") };
}
export const askedShelf = only("(show me?|open|pull up|bring up|list|let me see|let's see|see|(what's|what is|what are) (on|in)) all? (my|our|the|your)? (old|other|previous|saved)? (builds|collection|creations|designs|examples|gallery|models|shelf|showpieces)",
  "what (can i|can you|did you|have you) (build|built|made|make|pull up) (so far|before)?", "what (builds|models|designs) (do (i|we|you) have|are (there|saved))", "(my|the)? (saved builds|shelf|showpieces)");

/* ---------------------------------------------------------------- something new */
export const reopen = only("(open|reopen|re open|show me?|bring (back|up)|pull up) (the|that|my)? (last|latest|previous)? (world|scene|island|3d (world|scene|model)|design|body|model|build) (you (built|made|designed))? again?");
export const team = starting("(get|point|put|send|set|turn|unleash) <crew> (at|loose on|on|onto|to|to work on) @", "(assemble|gather|brief|deploy|call in|wake up?) <crew> @",
  "have <crew> (look (at|into)|research|audit|analyze|analyse|check|review|investigate|work on|handle|dig into) @");
export const teamCalled = (q) => /^\W*(?:[\w']+[\s,.:!]+){0,4}?team\s*[,:]\s\S/i.test(String(q || "")) && words(q).includes("team");
export const ownBody = starting("(build|create|design|give|make) (yourself|you) (a|your own?)? (physical|real|new)? (body|device|form|home|shell)", "design (a|your own?) (physical|real)? body (for yourself|of your own)");

const SOFTWARE = "(ad|app|automation|banner|dashboard|database|deck|email|flyer|form|funnel|interface|landing page|logo|page|poster|prompt|reel|site|skill|slide|thumbnail|ui|video|web app|web site|webapp|website|workflow)";
const FOR_ME = "(me|us)? (a|an|my|some|the)";
const softSoon = starting(`@ ${FOR_ME} ..6 ${SOFTWARE}`), softLater = starting(`@ ${FOR_ME} ..14 ${SOFTWARE}`);
const drawing = starting(`(design|prototype|model) ${FOR_ME} @`);
export const design = (q) => !!drawing(q) && !softSoon(q);
// hardware only, and narrow on purpose: "a content engine" and "a watch list" are not machines
const ENGINE = "/v\\d+/|v /\\d+/|jet|rocket|steam|car|radial|rotary|combustion|diesel|turbofan|turbo fan|turbojet|turbo jet|aircraft|motorcycle|wankel|(inline|flat) @|stirling|ion";
const MACHINE = "(3d printer~s|aircraft|airplane~s|bicycle~s|camera~s|clockwork|(cuckoo|grandfather|mechanical|pendulum) clock~s|differential~s|drone~s|"
  + `earbud~s|(${ENGINE}) engine~s|gaming (pc~s|computer~s|rig~s)|gear box|gearbox|gearboxes|gpu~s|graphics card~s|gyroscope~s|headphone~s|`
  + "helicopter~s|hypercar~s|(espresso|coffee|sewing) machine~s|microscope~s|motherboard~s|motorbike~s|motorcycle~s|"
  + "(brushless|electric|servo|stepper) motor~s|music box|padlock~s|quadcopter~s|race car~s|racecar~s|reactor~s|record player~s|robot~s|"
  + "robot~s arm~s|rocket~s|rover~s|satellite~s|sports car~s|submarine~s|supercar~s|telescope~s|"
  + "(automatic|car|dual clutch|manual) transmission~s|turbine~s|turbo charger~s|turbocharger~s|turntable~s|typewriter~s|watch|"
  + "watch movement~s|watches|wrist watch|wristwatch)";
const NOT_ONE = "(account|angle|bio|brand|budget|business|caption|channel|community|company|comparison|course|email|footage|history|idea~s|later|list|"
  + "name|newsletter|note~s|party|plan|post|report|review|roll|schedule|script|setting~s|setup|shop|shot|show|store|strategy)";
const makes = `(build|create|generate|make|render) ${FOR_ME} ..5`, aMachine = starting(`${makes} ${MACHINE}`), aboutMachine = starting(`${makes} ${MACHINE} ${NOT_ONE}`);
export const machine = (q) => !!aMachine(q) && !aboutMachine(q) && !softLater(q);

export const explain = starting("animate (a|an|how|the|what|why) @", "(explain|show me?|teach me) ..14 (with (a|an) 3d? (animation|model|scene)|visually|in 3d|as an animation)",
  "(make|create|build) me? (a|an) (3d|animated) (3d|animated)? (animation|explainer|explanation|lesson) (about|explaining|for|of|on)", "/visuali[sz]e/ how @");
const WEB = "(design|landing page|layout|page|screen|site|ui|web page|webpage|website)";
const AGAIN = "(clone|copy|re build|re create|re make|rebuild|recreate|redo|remake|replicate)", SEEN = "(<it>|(what's|what is) on (my|the) screen|what (you're|you are) (seeing|looking at)|the (design|page|screen|site|website))";
const samePage = only(`${AGAIN} ${SEEN} ${WEB}? (from (a|the)? (screenshot|look)|exactly|right)?`), thisPage = starting(`(build|make|create) me? (this|that) ${WEB}`);
export const page = (q) => !!samePage(q) || (!!thisPage(q) && words(q).length <= 14);

export const workshop = starting("(open|show me?|bring up|take me to|go to|start|launch|fire up) <my>? (bench|lab|work bench|workbench|workshop)");
export const workshopNamed = only("the? (workshop|workbench|work bench) mode?");

const DOING = within("build|convert|create|digitise|digitize|get|give|make|model|put|recreate|render|scan|show|turn"), THIS = within("this|that|it|(my|the) screen|on screen|what (you|you're|you are) see~ing?|what (i'm|i am) (showing|sharing)|/what i(?:'m| am) \\S+/"),
  IN_3D = within("3d|bench|workbench|work bench|hologram"), NEW_3D = within("(build|convert|digitise|digitize|model|recreate|scan|turn) me? (this|that|(my|the) screen|(what's|what is) on (my|the) screen|what (i'm|i am) (showing|sharing) you?)");
/** "Build this in 3D": what is on the screen or in front of the camera. -> null or { fresh: cannot be a change to a build that is there } */
export const thisIn3d = (q) => (words(q).length <= 18 && DOING(q) && THIS(q) && IN_3D(q) ? { fresh: !!NEW_3D(q) } : null);
const SKETCH = "(sketch|drawing|doodle)", AS = "(in 3d|as a 3d? world)";
export const sketched = only(`(build|create|generate|make|render) me? (this|that|what (i'm|i am|i have) (holding|showing you?|drawn|drew|sketched)|what i (drew|sketched)|what (you|you're|you are) (see|seeing)|my ${SKETCH}) ${SKETCH}? ${AS}?`,
  `turn (this|that|my ${SKETCH}) ${SKETCH}? into @ ..9`, `bring (this|that|my ${SKETCH}) ${SKETCH}? to life ${AS}?`, `make (this|that) ${SKETCH}? real ${AS}?`);
export const onPaper = within("holding|(hold|holding) up|camera|paper|whiteboard|in my hand");

const PLACE = "(3d|airport|black hole|canyon|castle|city|desert|diorama|farm|forest|galaxy|glacier|harbor|harbour|island|jungle|kingdom|landscape|"
  + "lighthouse|mountain~s|nebula|oasis|ocean|planet~s|scene|simulation|skyline|solar system|space station|temple|theme park|town|valley|"
  + "village|volcano|world)";
const aPlace = starting(`(build|conjure|craft|create|generate|give|make|render) ..15 ${PLACE}`), sayable = within("3d"),
  notAPlace = within("ad|app|calculator|crm|dashboard|extension|folder|form|landing page|note|plugin|portfolio|project|reel|store|tracker|video|web app|web site|webapp|website|wiki");
export const world = (q) => !!aPlace(q) && (!notAPlace(q) || !!sayable(q));

const HELD = "(book|chart|drawing|graph|note~s|paper|phone|receipt|sketch|whiteboard)";
export const lookAt = starting(`(take a)? look at (this|that|what (i'm|i am) (holding|showing)|my ${HELD})`, "(what's|what is) (this|that) (chart|drawing|graph|say|saying|thing)?", "what does <it> say",
  "read (this|that)", "what am i (holding|showing you)", "(check|see) (this|that)");
