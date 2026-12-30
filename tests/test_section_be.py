#!/usr/bin/env python3
"""Section BE: what one sees while talking to it: that it hears somebody, what it understood, and why it did nothing; and which requests are for something made up.
The page's own ear.js with stand-ins around it.
Needs node for the first part; without it that part is skipped.

    python3 tests/test_section_be.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

V8 = os.path.join(ROOT, "viewer", "v8")
RUN = r"""
import fs from "fs"; import path from "path"; import { pathToFileURL } from "url";
const src = process.argv[2], dir = fs.mkdtempSync(process.argv[3] + "/m-");
const put = (n, s) => fs.writeFileSync(path.join(dir, n), s);
put("package.json", '{"type":"module"}');
put("desk.js", `export const now={handsFree:false,speaking:false,expecting:false,talking:false,busy:false,strict:false,sharing:()=>false};export const set=(o)=>Object.assign(now,o);
const els={};export const $=(id)=>els[id]||(els[id]={dataset:{},style:{},textContent:"",h:[],addEventListener(e,f){this.h.push(f)},click(){this.h.forEach(f=>f())}});export const status=(t="")=>{$("j-status").textContent=t;};export const kept={get:()=>null,set(){}};`);
put("mouth.js", `export const T={spoke:0,cut:0,held:false,resumed:0};export const said={line:"",lately:"",ended:0};export const cut=()=>{T.cut++;};export const isHeld=()=>T.held;export const hold=()=>T.held=true;export const release=()=>{T.held=false};export const onVoice=new Set();export const speak=async()=>{T.spoke++;};`);
put("interrupt.js", `import {T} from "./mouth.js";export const audio=()=>{};export const interrupt={onPause(){},onResume(){},start(){},stop(){},meant(){T.held=false},falseAlarm(){T.held=false;T.resumed++},learn(){}};`);
put("orders.js", fs.readFileSync(src + "/orders.js", "utf8").replaceAll('"/v8/', '"./'));
put("phrases.js", fs.readFileSync(src + "/phrases.js", "utf8").replaceAll('"/v8/', '"./'));
put("ear.js", fs.readFileSync(src + "/ear.js", "utf8").replaceAll('"/v8/', '"./'));
globalThis.window = globalThis; let rec; globalThis.SpeechRecognition = class { constructor() { rec = this; } start() {} stop() {} };
const M = await import(pathToFileURL(dir + "/mouth.js")), D = await import(pathToFileURL(dir + "/desk.js")), E = await import(pathToFileURL(dir + "/ear.js"));
const asked = []; E.connect((t) => asked.push(t)); D.$("j-wake").click();
const now = D.now, line = () => D.$("j-status").textContent, out = [], ok = (what, yes) => out.push((yes ? "PASS " : "FAIL ") + what + (yes ? "" : " | " + line()));
const hears = (text) => { asked.length = 0; rec.onresult({ results: [Object.assign([{ transcript: text }], { isFinal: true })] }); };
ok("the greeting waits for the microphone", M.T.spoke === 0);
ok("the first sentence after the button needs no name", now.expecting);
rec.onspeechstart(); ok("somebody talks: it shows", now.hearing === true);
rec.onspeechend(); ok("the sentence is over: it stops showing", now.hearing === false);
hears("Tell me a long story about a lighthouse."); ok("and it is asked", asked.length === 1 && line().includes("Tell me a long story"));
hears("Tell me a long story about a lighthouse."); ok("later, without the name: not asked, but it says what it heard", !asked.length && line().includes("I heard") && line().includes("say"));
hears("Hey Jarvis, tell me a story."); ok("with the name: asked", asked.length === 1);
D.set({ busy: true }); hears("Hey Jarvis, and another."); ok("called while it is busy: it says so", !asked.length && line().includes("still busy"));
const before = line(); hears("Pass the salt."); ok("not called while it is busy: nothing", !asked.length && line() === before); D.set({ busy: false });
let filmed = 0; globalThis.__reflexFilming = () => filmed++; hears("Pass the salt."); ok("the filming hook alone doesn't take the sentence", !filmed && line().includes("Pass the salt"));
globalThis.__reflexIsFilming = () => true; hears("Pass the salt."); ok("filming: the reflex decides", filmed === 1);
D.set({ speaking: true }); rec.onspeechstart(); ok("its own voice doesn't show as somebody's", !now.hearing); D.set({ speaking: false });
rec.onspeechstart(); rec.onend(); ok("the microphone closed in the middle: nothing stays lit", !now.hearing);
globalThis.__reflexIsFilming = () => false; hears("x".repeat(90)); ok("a long sentence is shortened", line().includes("…") && !line().includes("x".repeat(70)));
rec.onspeechstart(); D.$("j-wake").click(); ok("switched off: nothing stays lit", !now.hearing && !now.expecting);
const I = (await import(pathToFileURL(dir + "/interrupt.js"))).interrupt, LINE = "The library opens at nine on weekdays, and the new books arrive on Thursday.";
D.$("j-wake").click();
const burst = (text, line = LINE) => { M.T.cut = 0; let dropped = 0; rec.scrap = (ms, then) => then(text); rec.drop = () => dropped++; M.T.held = false; M.said.line = M.said.lately = line; D.set({ speaking: true }); I.onBurst(); const yes = M.T.cut === 1 && dropped === 1; D.set({ speaking: false }); return yes; };
for (const t of ["Stop, stop.", "Stop.", "brary opens at nine stop.", "ine on wee stop, stop."]) ok("a short burst over its voice stops it: " + t, burst(t));
asked.length = 0; hears("Stop."); ok("the end of that stop isn't asked as a question", !asked.length);
for (const t of ["the library opens at", "Please don't stop.", "Hm.", "Stop the timer.", ""]) ok("this one doesn't: " + t, !burst(t));
ok("its own line has the word in it", !burst("walk to the bus stop.", "Walk to the next bus stop."));
const rest = (ms) => new Promise((r) => setTimeout(r, ms));
D.set({ speaking: false, hearing: false, busy: false }); M.T.spoke = 0; await rest(300); const click = () => D.$("j-wake").click();
click(); click(); await rest(100); ok("switched on: silent until the microphone is open", now.handsFree && M.T.spoke === 0);
rec.onaudiostart(); await rest(400); ok("then it says so, once", M.T.spoke === 1);
click(); M.T.spoke = 0; click(); rec.onaudiostart(); click(); await rest(400); ok("switched off again at once: it says nothing", M.T.spoke === 0);
click(); rec.onaudiostart(); rec.onspeechstart(); await rest(400); ok("somebody is talking already: it says nothing", M.T.spoke === 0); rec.onspeechend();
const says0 = (t) => { rec.onresult({ results: [Object.assign([{ transcript: t }], { isFinal: true })] }); };
M.said.lately = "Listening mode activated, sir."; M.said.ended = Date.now(); D.set({ expecting: true }); asked.length = 0; says0("Activated, sir. Tell me a joke."); ok("the end of its own line is taken off", asked.join() === "Tell me a joke.");
M.said.ended = Date.now() - 9000; D.set({ expecting: true }); asked.length = 0; says0("Activated, sir. Tell me a joke."); ok("but not a while later", asked.join().startsWith("Activated"));
M.said.lately = ""; M.said.ended = 0;
const says = (t) => { rec.onresult({ results: [Object.assign([{ transcript: t }], { isFinal: true })] }); };
D.set({ expecting: true }); asked.length = 0; says("Tell me about..."); ok("half a sentence waits", !asked.length && line().includes("go on"));
says("My note."); ok("and is one with the rest", asked.join() === "Tell me about My note.");
D.set({ expecting: true }); asked.length = 0; says("Remind me to call the"); await rest(2500); ok("nothing more comes: it is asked as it is", asked.join() === "Remind me to call the");
D.set({ expecting: true }); asked.length = 0; says("Tell me about..."); rec.onspeechstart(); await rest(2500); ok("while they talk it goes on waiting", !asked.length); rec.onspeechend(); says("the boiler."); ok("then it asks", asked.length === 1);
D.set({ expecting: true }); asked.length = 0; says("Tell me about..."); says("Stop."); await rest(2500); ok("stop forgets the half", !asked.length);
D.set({ expecting: true }); says("What are you thinking of?"); ok("a question that ends so doesn't wait", asked.length === 1);
D.set({ expecting: false }); asked.length = 0; says("Pass me the"); ok("talk that isn't meant for it doesn't wait", !line().includes("go on"));
D.set({ strict: true, expecting: false, busy: false, speaking: false, hearing: false }); if (now.handsFree) click(); M.T.spoke = 0; click(); rec.onaudiostart(); await rest(400);
ok("by its name only: after the button nothing is taken yet", M.T.spoke === 1 && !now.expecting && line().includes("Jarvis"));
asked.length = 0; says("Tell me about the weather."); ok("by its name only: a sentence without it does nothing", !asked.length && line().includes("I heard"));
says("Hey Jarvis, tell me a joke."); ok("by its name only: with it, it is asked", asked.join() === "tell me a joke.");
asked.length = 0; E.goOn(); ok("by its name only: after an answer it needs the name again", !now.expecting); says("What about Sunday?"); ok("by its name only: a follow-up without it does nothing", !asked.length);
says("Jarvis."); says("What time is it?"); ok("the name alone, and then the question", asked.join() === "What time is it?");
for (const hey of ["Hey, Jarvis.", "Hey, Jarvis", "Hi, Jarvis!", "Hello, Jarvis.", "Okay, Jarvis.", "Hey. Jarvis."]) { D.set({ expecting: false, busy: false }); asked.length = 0; says(hey); const quiet = !asked.length && now.expecting; says("Who wrote Hamlet?"); ok("a call with a comma is the name alone: " + hey, quiet && asked.join() === "Who wrote Hamlet?"); }
for (const [t, q] of [["What time is it, Jarvis?", "What time is it"], ["Thanks, Jarvis.", "Thanks"], ["Good morning, Jarvis.", "Good morning"], ["Yes, Jarvis.", "Yes"]]) { D.set({ expecting: false, busy: false }); asked.length = 0; says(t); ok("something said before the name is still asked: " + t, asked.join() === q); }
D.set({ expecting: false }); now.waiting = { kind: "call" }; asked.length = 0; says("Okay, Jarvis."); ok("okay is an answer when it has asked for one", asked.join() === "Okay"); now.waiting = null; D.set({ expecting: false });
// strict, the way it starts (desk.js): only when it is spoken to
D.set({ strict: true, expecting: false, handsFree: true, busy: false, speaking: false, hearing: false }); globalThis.__reflexHear = null;
const no = (t) => { D.set({ expecting: false }); M.T.spoke = 0; asked.length = 0; says(t); return !asked.length && !M.T.spoke; }, yes = (t, q) => { D.set({ expecting: false }); asked.length = 0; says(t); return asked.join("|") === q; };
for (const t of ["What a lovely morning.", "Yes.", "Thank you.", "I told Jarvis about it yesterday.", "Me and Jarvis had a talk.", "Jarvis is slow today.", "Jarvis said it would rain.", "Did you ask Jarvis what time it is?", "Stop.", "Can you turn that off?"]) ok("strict: not for it: " + t, no(t));
for (const [t, q] of [["Jarvis, what time is it?", "what time is it?"], ["Hey Jarvis turn on the lights", "turn on the lights"], ["Okay, Jarvis, is it raining?", "is it raining?"], ["Jarvis is it raining", "is it raining"], ["Jarvis is the door shut?", "is the door shut?"],
  ["What time is it, Jarvis?", "What time is it"], ["That's enough of that. Jarvis, play some music.", "play some music."], ["Good morning, Jarvis, how are you?", "how are you?"]]) ok("strict: for it: " + t, yes(t, q));
M.said.lately = "It is noon, sir."; M.said.ended = 0; E.goOn(); ok("strict: after an answer it waits for its name", !now.expecting && line().includes("say")); asked.length = 0; says("And tomorrow then?"); ok("and leaves the next sentence alone", !asked.length);
M.said.lately = "Shall I send it, sir?"; E.goOn(); asked.length = 0; says("Yes, please."); ok("strict: not even a yes counts without it", !asked.length); says("Jarvis, yes."); ok("with it, it does", asked.join() === "yes."); M.said.lately = "";
asked.length = 0; D.set({ expecting: false }); says("Jarvis."); ok("strict: the name alone, then the question", !asked.length && now.expecting); says("What time is it?"); ok("which needs no name", asked.join() === "What time is it?");
const over = (t) => { D.set({ speaking: true, expecting: false }); M.said.line = M.said.lately = LINE; M.T.held = true; M.T.cut = M.T.resumed = 0; asked.length = 0; says(t); const r = [M.T.cut > 0, asked.join()]; D.set({ speaking: false }); M.T.held = false; M.said.line = M.said.lately = ""; return r; };
ok("strict: people talking while it talks don't stop it", !over("Pass me the salt, will you?")[0] && M.T.resumed === 1);
ok("strict: stop does, and asks nothing", over("Stop.").join() === "true,"); await rest(2600);
ok("strict: so does its name, with what follows", over("Jarvis, what about Sunday?").join() === "true,what about Sunday?");
D.set({ handsFree: true }); click(); await rest(20); click(); ok("strict: the button opens the ear, and the name is still needed", now.handsFree && !now.expecting);
console.log(out.join("\n")); process.exit(0);
"""
# The real interrupt.js, told how loud it is 60 times a second: its own voice coming back, and somebody's short words over it.
LOUD = r"""import fs from "fs"; import {pathToFileURL} from "url";
const d=fs.mkdtempSync(process.argv[3] + "/s-"); fs.writeFileSync(d+"/package.json",'{"type":"module"}');
fs.writeFileSync(d+"/desk.js","export const now={handsFree:true,speaking:true,talking:false};export const kept={get:()=>null,set(){}};");
fs.writeFileSync(d+"/mouth.js","export const S={h:false};export const hold=()=>S.h?false:(S.h=true);export const isHeld=()=>S.h;export const release=()=>{S.h=false};");
fs.writeFileSync(d+"/interrupt.js",fs.readFileSync(process.argv[2],"utf8").replaceAll('"/v8/','"./'));
globalThis.window=globalThis; globalThis.addEventListener=()=>{}; let T=0; Object.defineProperty(globalThis,"performance",{value:{now:()=>T}}); const timers=[]; globalThis.setTimeout=(f,ms)=>{timers.push([T+ms,f]);return timers.length}; globalThis.clearTimeout=(i)=>{if(timers[i-1])timers[i-1][1]=null};
console.debug=()=>{};
const {interrupt:I}=await import(pathToFileURL(d+"/interrupt.js")), M=await import(pathToFileURL(d+"/mouth.js"));
let seed=1; const rnd=()=>(seed=(seed*16807)%2147483647)/2147483647;
// words: [start, voiced length] in ms after 3000; level: how loud the person is; back: how much of its own voice comes back
function run(words,level,back,s){ seed=s; Object.assign(I,{stream:{},echo:.06,own:0,room:.008,demand:2.6,loudFor:0,sayingFor:0,at:T,pausedAt:0,deafUntil:0,burst:0,burstAt:-1e6}); M.S.h=false; let paused=0,bursts=0; I.onPause=()=>paused++; I.onBurst=()=>{if(!M.S.h)bursts++}; I.onResume=()=>{};
 const t0=T; while(T-t0<9000){ T+=16; for(const x of timers) if(x[1]&&x[0]<=T){const f=x[1];x[1]=null;f()} const t=T-t0; const syl=Math.max(0,Math.sin(t/110))*(((t%2600)<2200)?1:0); window.__voiceLevel=M.S.h?0:.15+.5*syl*(.6+.4*rnd());
  let own=window.__voiceLevel*back*(.6+.8*rnd()); let me=0; for(const [a,l] of words) if(t>3000+a&&t<3000+a+l) me=level*Math.sin(Math.PI*(t-3000-a)/l)**.5*(.8+.4*rnd()); I.hears(Math.hypot(own,me)+.004*rnd()); }
 return [paused>0,bursts>0]; }
const many = (words) => { let n = 0; for (let s = 1; s <= 40; s++) { const r = run(words, .3, .12, s * 77); n += r[0] || r[1]; } return n; };
console.log(JSON.stringify([many([]), many([[0, 140]]), many([[0, 140], [420, 140]]), many([[0, 330], [430, 140]])])); process.exit(0);
"""
results = []


def check(what, yes):
    results.append(bool(yes))
    print(("PASS " if yes else "FAIL ") + what)


import re  # noqa: E402
import name_link  # noqa: E402
served = name_link.page(open(os.path.join(V8, "ear.js"), encoding="utf-8").read(), "Hearth")
wake = re.compile(re.search(r"const SPOKEN_TO = /(.*)/i;", served).group(1), re.I)
for t in ("Heart rate was high today.", "Hearth and home.", "Heart of the matter.", "I love the hearth.", "The heart is a muscle."):
    check("a household's own name: not for it: " + t, not wake.search(t))
for t in ("Hearth, what time is it?", "Hey Hearth turn on the lights", "Heart, what time is it?", "Heart what time is it", "Hearth."):
    check("a household's own name: for it: " + t, bool(wake.search(t)))

node = shutil.which("node")
if node:
    work = tempfile.mkdtemp(prefix="hearth-be-")
    try:
        f = os.path.join(work, "run.mjs")
        with open(f, "w", encoding="utf-8") as h:
            h.write(RUN)
        p = subprocess.run([node, f, V8, work], capture_output=True, text=True, timeout=60)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    lines = [x for x in p.stdout.splitlines() if x[:5] in ("PASS ", "FAIL ")]
    for x in lines:
        check(x[5:], x.startswith("PASS"))
    check("all of the page's part ran", p.returncode == 0 and len(lines) == (74 + 11))
    if p.returncode:
        print(p.stderr[-800:])
    work = tempfile.mkdtemp(prefix="hearth-be-")
    try:
        f = os.path.join(work, "loud.mjs")
        with open(f, "w", encoding="utf-8") as h:
            h.write(LOUD)
        p = subprocess.run([node, f, os.path.join(V8, "interrupt.js"), work], capture_output=True, text=True, timeout=60)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    check(f"its own voice is never taken for somebody; one stop, two stops and okay-stop always are: {p.stdout.strip() or p.stderr[-400:]}", p.stdout.strip() == "[0,40,40,40]")
else:
    print("SKIP: node is not installed")

os.environ.setdefault("HEARTH_TEST", "1")
_src = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read()
_at = _src.index("MADE_UP_RE = ")
_ns = {"re": re}
exec(_src[_at:_src.index("re.I)", _at) + 5], _ns)  # noqa: S102  (one pattern out of server.py, without starting a hub)
_desk = open(os.path.join(V8, "desk.js"), encoding="utf-8").read()
check("only by its name, unless somebody chose otherwise", 'strict: kept.get("jarvis-strict") !== "0"' in _desk)
_at = _src.index("REFERS_RE = ")
exec(_src[_at:_src.index("# \"Tell me a story about a lighthouse\"", _at)], _ns)  # noqa: S102
ex = _ns["as_example"]
STORY = "A keeper on a rock polished his lens."
for a in ("The network brain at your service, sir: " + STORY, "The network brain, present and correct, sir \u2014 and since the notes matched nothing, it is my own [no source in the notes]. " + STORY,
          "The network brain is lit and listening, sir \u2014 my own thread [no source in the notes]. " + STORY):
    check("an earlier answer goes along without its brain and without sources it didn't have: " + a[:44], ex(a) == STORY)
for a in ("It is 8:41 PM [sir's message].", "It is 8:41 PM [no notes matched this question].", "It is 8:41 PM [notes].", "It is 8:41 PM [general knowledge]."):
    check("a source that is none goes: " + a[14:], ex(a) == "It is 8:41 PM.")
check("a list and a link stay", ex("- [ ] milk\n[the shop](https://x.example)") == "- [ ] milk\n[the shop](https://x.example)")
check("an aside about the notes goes", ex("It is 8:41 PM, sir, and the notes matched nothing to contradict it.") == "It is 8:41 PM, sir." and ex("It is 8:44 PM \u2014 and no notes matched the question.") == "It is 8:44 PM.")
check("what the notes do say stays", ex("The notes say 14 March [1], and the boiler is fine.") == "The notes say 14 March [1], and the boiler is fine.")
_m = re.search(r"NOT_IN_NOTES_RE = (re\.compile\(.*?re\.I\))", _src, re.S)
_not = eval(_m[1], _ns)  # noqa: S307
for a in ("The notes are bare, sir.", "Your notes hold nothing on that.", "The notes are silent on it.", "Nothing in the notes covers it, sir."):
    check("still the sign to look on the web: " + a, _not.search(a))
check("real sources stay", ex("It was on 14 March [12], says the page [W1].") == "It was on 14 March [12], says the page [W1].")
check("a tag stays", ex("[NEW_THREAD]") == "[NEW_THREAD]" and ex("[MODE: local]") == "[MODE: local]")
check("an answer about brains isn't emptied", ex("You are on the network brain, sir.") == "You are on the network brain, sir.")
check("nothing stays nothing", ex("") == "" and ex(None) == "")
for a in ("391, sir \u2014 arithmetic needs no notes.", "391, sir \u2014 a matter of sums, not of notes.", "391, sir \u2014 general knowledge, untouched by any note here.", "391, sir \u2014 common knowledge, and the notes needn't be troubled."):
    check("an aside about needing no notes goes: " + a[11:], ex(a) == "391, sir.")
# what changes all the time is looked up straight away, whatever the brain would say; sir's own things, sums and the clock are not. From the server itself, in a program of its own
p = subprocess.run([sys.executable, "-B", "-c", r"""
import json, server as S
Q = {"recent": ["How much does a PlayStation 5 cost right now?", "Who won the last Super Bowl?", "What's the price of bitcoin?", "Who is the CEO of Intel?", "What is the newest iPhone?", "Is there a new version of Home Assistant?", "How much is a gallon of gas today?",
                "Who's the president of France?"],
     "not": ["Who won the 1998 World Cup?", "Who won?", "What time is it?", "What is 17 times 23?", "How much is 15% of 80?", "What's the price of our house?", "How much did my last vacation cost?", "What's my latest invoice?", "What's the latest note?", "Who wrote Hamlet?",
             "Who is Dana?", "Is there a new version of you?", "What's on my calendar today?", "Turn on the lights", "What is the newest device on the network?"]}
SAID = ["The notes decline to answer, sir: the memos say nothing of it.", "The notes and pages are silent on football.", "The provided records do not contain information regarding the price.", "Nothing in these notes touches on it, sir.", "I can't say, sir."]
print(json.dumps([[q for q in Q["recent"] if not S.is_recent(q)], [q for q in Q["not"] if S.is_recent(q)], [a for a in SAID if not S.says_nothing(a, "Who is it?")], [a for a in SAID if S.says_nothing(a, "What is my dentist's number?")],
                  [a for a in ("Lima, sir.", "391, sir \u2014 arithmetic needs no notes.", "The boiler was serviced on 14 March [1].") if S.says_nothing(a, "What is it?")], [bool(S.PLAIN_RE.search(q)) for q in ("What time is it?", "What's 15 percent of 80?", "What day is it tomorrow?", "What's the date?", "What time is it in Tokyo?", "What is a mile?", "What day is the party?", "What's the date of the party?")],
                  len(S.PERSONA.split())]))
"""], cwd=ROOT, capture_output=True, text=True, timeout=120)
got = json.loads(p.stdout.strip().splitlines()[-1]) if p.returncode == 0 else [[p.stderr[-500:]]] * 7
check(f"prices, winners, who is in charge, new versions: looked up at once {got[0] or ''}", not got[0])
check(f"sir's own things, sums, the clock, long ago, the house's own tools: not {got[1] or ''}", not got[1])
check(f"\"it isn't there\" is understood however it is said {got[2] or ''}", not got[2])
check(f"but a question about sir's own things doesn't go to a search engine for it {got[3] or ''}", not got[3])
check(f"an answer isn't taken for that {got[4] or ''}", not got[4])
check("the clock and sums need neither notes nor the web", got[5] == [True] * 4 + [False] * 4)
check(f"the instructions stay short: {got[6]} words", isinstance(got[6], int) and got[6] <= 380)

for q, back in (("Tell me a long story about a lighthouse.", False), ("Tell me another story.", True), ("Make up a poem about him", True), ("Tell me a joke.", False)):
    check(f"points back into the conversation: {q} {back}", bool(_ns["REFERS_RE"].search(q)) is back)

for q in ("Tell me a long story about a lighthouse.", "Tell me a joke.", "Write a short poem about our boiler.", "Tell me another story", "Can you read us a bedtime story?", "make up a silly limerick"):
    check("made up: " + q, _ns["MADE_UP_RE"].search(q))
for q in ("Tell me the story of how the boiler was fixed in 2019.", "Tell me about my last holiday.", "When was the boiler serviced?", "What is the story with the garage door?",
          "Tell me a story of my grandfather's farm", "Add a joke book to the list", "Tell me what happened"):
    check("not made up: " + q, not _ns["MADE_UP_RE"].search(q))

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
