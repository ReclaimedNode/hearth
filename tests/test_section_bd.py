#!/usr/bin/env python3
"""Section BD: "stop", and other words said while the assistant is talking. The page's own ear.js, with stand-ins for the page around it, is told what the recogniser wrote.
Needs node; without it this section is skipped.

    python3 tests/test_section_bd.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

V8 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "viewer", "v8")
RUN = r"""
import fs from "fs"; import path from "path"; import { pathToFileURL } from "url";
const src = process.argv[2], dir = fs.mkdtempSync(process.argv[3] + "/m-");
const put = (n, s) => fs.writeFileSync(path.join(dir, n), s);
put("package.json", '{"type":"module"}');
put("desk.js", `export const now={handsFree:false,speaking:false,expecting:false,talking:false,busy:false,strict:false,sharing:()=>false};export const set=(o)=>Object.assign(now,o);
const els={};export const $=(id)=>els[id]||(els[id]={dataset:{},style:{},textContent:"",h:[],addEventListener(e,f){this.h.push(f)},click(){this.h.forEach(f=>f())}});export const status=(t="")=>{$("j-status").textContent=t;};export const kept={get:()=>null,set(){}};`);
put("mouth.js", `export const T={cut:0,held:false,resumed:0};export const said={line:"",lately:"",ended:0};export const cut=()=>{T.cut++;};export const isHeld=()=>T.held;export const hold=()=>T.held=true;export const release=()=>{T.held=false};export const onVoice=new Set();export const speak=()=>{};`);
put("interrupt.js", `import {T} from "./mouth.js";export const audio=()=>{};export const interrupt={onPause(){},onResume(){},start(){},stop(){},meant(){T.held=false},falseAlarm(){T.held=false;T.resumed++},learn(){}};`);
put("orders.js", fs.readFileSync(src + "/orders.js", "utf8").replaceAll('"/v8/', '"./'));
put("phrases.js", fs.readFileSync(src + "/phrases.js", "utf8").replaceAll('"/v8/', '"./'));
put("ear.js", fs.readFileSync(src + "/ear.js", "utf8").replaceAll('"/v8/', '"./'));
globalThis.window = globalThis; let rec; globalThis.SpeechRecognition = class { constructor() { rec = this; } start() {} stop() {} };
const M = await import(pathToFileURL(dir + "/mouth.js")), D = await import(pathToFileURL(dir + "/desk.js")), E = await import(pathToFileURL(dir + "/ear.js"));
const asked = []; E.connect((t) => asked.push(t)); D.$("j-wake").click();
const LINE = "The library opens at nine on weekdays, and the new books arrive on Thursday afternoon.";
const play = (text, paused, line = LINE) => { M.T.cut = 0; M.T.resumed = 0; M.T.held = paused; asked.length = 0; D.set({ speaking: true, expecting: false, busy: false }); M.said.line = line; M.said.lately = line; const r = [{ transcript: text }]; r.isFinal = true; rec.onresult({ results: [r] }); clearTimeout(0); return M.T.cut ? (asked.length ? "ask: " + asked[0] : "stops") : "goes on"; };
console.log(JSON.stringify(JSON.parse(fs.readFileSync(0, "utf8")).map(([text, paused, , line]) => play(text, paused, line)))); process.exit(0);
"""
LINE = "The library opens at nine on weekdays, and the new books arrive on Thursday afternoon."
# what was written down, whether a voice had made it pause, what has to happen, and the line it was saying
CASES = [
    ('Stop.', True, 'stops'),
    ('Stop', True, 'stops'),
    ('Top.', True, 'stops'),
    ('Step.', True, 'stops'),
    ('Stopped.', True, 'stops'),
    ('Stop stop.', True, 'stops'),
    ('Stop, stop, stop!', True, 'stops'),
    ('Okay, stop.', True, 'stops'),
    ('Jarvis, stop.', True, 'stops'),
    ('Can you stop?', True, 'stops'),
    ('Stop it please.', True, 'stops'),
    ('Stop talking.', True, 'stops'),
    ('Weekdays stop.', True, 'stops'),
    ('Thursday, top.', True, 'stops'),
    ('Stock.', True, 'stops'),
    ('Hm.', True, 'goes on'),
    ('Books.', True, 'goes on'),
    ('Stop.', False, 'stops'),
    ('The library opens at nine on weekdays stop.', False, 'stops'),
    ('on weekdays, and the new books, stop!', False, 'stops'),
    ('Stop. The library opens at nine on weekdays', False, 'stops'),
    ('The library opens at nine on weekdays', False, 'goes on'),
    ('The library opens at nine on week days and the new box', False, 'goes on'),
    ('The bus stop is closed.', False, 'goes on', 'The bus stop is closed today.'),
    ('to the next bus stop.', False, 'goes on', 'Walk to the next bus stop.'),
    ('Top.', False, 'goes on'),
    ('What time does it open on Sunday?', True, 'ask'),
    ('Stop. What about Sunday?', True, 'ask'),
    ('Stop, Jarvis.', True, 'stops'),
    ('Please just stop now.', True, 'stops'),
    ('I said stop.', True, 'stops'),
    ("Don't stop.", True, 'ask'),
    ('Stop the music.', True, 'ask'),
    ('Stop the timer.', False, 'ask'),
    ('Stop the timer.', True, 'ask'),
    ('What is the top book?', True, 'ask'),
    ('No, the other shop.', True, 'ask'),
    ('Stop.', True, 'stops', 'The bus stop is closed today.'),
    ('Stop.', False, 'stops', 'The bus stop is closed today.'),
    ('Wait.', True, 'stops'),
    ('Wait, wait.', True, 'stops'),
    ('The library opens at nine on weekdays, and top.', False, 'goes on'),
]
node = shutil.which("node")
if not node:
    print("SKIP: node is not installed")
    sys.exit(0)
work = tempfile.mkdtemp(prefix="hearth-bd-")
try:
    f = os.path.join(work, "run.mjs")
    with open(f, "w", encoding="utf-8") as h:
        h.write(RUN)
    p = subprocess.run([node, f, V8, work], input=json.dumps(CASES), capture_output=True, text=True, timeout=60)
    got = json.loads(p.stdout) if p.returncode == 0 else []
finally:
    shutil.rmtree(work, ignore_errors=True)
bad = 0 if got else 1
if not got:
    print("FAIL the page's part didn't run", p.stderr[-800:])
for case, g in zip(CASES, got):
    ok = g == case[2] or g.startswith(case[2] + ":")
    bad += not ok
    print(("PASS " if ok else "FAIL ") + f"{'paused' if case[1] else 'still talking'}: {case[0]!r} -> {g}" + ("" if ok else f" (wanted: {case[2]})"))
print(f"\n{len(CASES) - bad}/{len(CASES)} passed")
sys.exit(1 if bad else 0)
