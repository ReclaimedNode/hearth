// calls.js: phone calls from the page. "Call Luigi's and book a table for four at seven" shows a card with who, which number and
// what for; nothing rings until you say yes. The card then follows the call and Jarvis says how it went.
// It also knows the short orders about calling YOU: "call me when it's done", "only call me if it's urgent", "my number is...".
//
//   /calls_prepare {task} -> {confirm_id, callee, pretty, ask, need_number}     /calls_number, /calls_go, /calls_cancel {confirm_id}
//   GET /api/calls?id=    -> {status, done, summary, outcome, recording}
// Works the same with the household's own phone line (phone_link.py) and with Retell (retell_line.py).

let J = null, asking = null, watching = 0;        // asking: the call that waits for a yes, or for a number

const CSS = `
#j-call{position:fixed;right:26px;bottom:96px;width:322px;z-index:88;display:none;--tone:#60c8ff;box-sizing:border-box;padding:14px 16px 16px;border-radius:14px;
  background:rgba(12,14,18,.96);border:1px solid color-mix(in srgb,var(--tone) 45%,transparent);box-shadow:0 12px 40px rgba(0,0,0,.5);
  font:13px/1.5 -apple-system,"Segoe UI",sans-serif;color:#c7d0d6;}
#j-call header{display:flex;align-items:center;gap:9px;margin-bottom:9px;font-weight:650;font-size:13px;color:var(--tone);}
#j-call header::before{content:"";width:9px;height:9px;border-radius:50%;background:var(--tone);}
#j-call button{font:600 12.5px/1 inherit;font-family:inherit;border:0;border-radius:8px;padding:9px 13px;cursor:pointer;background:#2a3138;color:#eaf0ec;}
#j-call button:focus-visible{outline:2px solid var(--tone);outline-offset:2px;}
#j-call header button{margin-left:auto;padding:6px 9px;}
#j-call h3{margin:0;font-size:15px;font-weight:650;color:#eaf0ec;} #j-call .num{color:#8a97a0;} #j-call p{margin:8px 0 0;}
#j-call .out{color:var(--tone);} #j-call a{color:#8fd6ff;} #j-call .row{display:flex;gap:8px;margin-top:12px;} #j-call .yes{background:#1d7a57;color:#fff;}`;
const TONE = { plan: '#60c8ff', ask: '#f0b446', live: '#34d399', over: '#8a97a0', bad: '#fb7185' };

// ---- the card can be moved: drag it by its top row; double-click that row to send it back to its corner.
// Where it was left is remembered in this browser, and it is always kept wholly inside the window.
const POS_KEY = 'jarvis-call-card-pos';
function clampPos(x, y, w, h, vw, vh) {
  const m = 8;
  return [Math.round(Math.max(m, Math.min(x, Math.max(m, vw - w - m)))),
          Math.round(Math.max(m, Math.min(y, Math.max(m, vh - h - m))))];
}
function placeCard(el, x, y) {
  const r = el.getBoundingClientRect();
  const [cx, cy] = clampPos(x, y, r.width, r.height, innerWidth, innerHeight);
  el.style.left = cx + 'px'; el.style.top = cy + 'px'; el.style.right = 'auto'; el.style.bottom = 'auto';
  return [cx, cy];
}
function homeCard(el) {
  for (const side of ['left', 'top', 'right', 'bottom']) el.style[side] = '';
  try { localStorage.removeItem(POS_KEY); } catch (_) {}
}
function savedPos() {
  try { const p = JSON.parse(localStorage.getItem(POS_KEY) || 'null');
        return (Array.isArray(p) && p.length === 2 && p.every(Number.isFinite)) ? p : null; } catch (_) { return null; }
}
function restoreCard(el) { const p = savedPos(); if (p && el.style.display !== 'none') placeCard(el, p[0], p[1]); }
function makeMovable(el, grip) {
  grip.style.cursor = 'grab'; grip.style.userSelect = 'none'; grip.style.touchAction = 'none';
  grip.title = 'Drag to move · double-click to put back';
  let off = null;
  grip.addEventListener('pointerdown', (e) => {
    if (e.button || e.target.closest('button')) return;          // the ✕ stays a button
    const r = el.getBoundingClientRect();
    off = [e.clientX - r.left, e.clientY - r.top];
    grip.style.cursor = 'grabbing';
    try { grip.setPointerCapture(e.pointerId); } catch (_) {}
    e.preventDefault();
  });
  grip.addEventListener('pointermove', (e) => { if (off) placeCard(el, e.clientX - off[0], e.clientY - off[1]); });
  const drop = () => {
    if (!off) return;
    off = null; grip.style.cursor = 'grab';
    const r = el.getBoundingClientRect();
    try { localStorage.setItem(POS_KEY, JSON.stringify([Math.round(r.left), Math.round(r.top)])); } catch (_) {}
  };
  grip.addEventListener('pointerup', drop);
  grip.addEventListener('pointercancel', drop);
  grip.addEventListener('dblclick', (e) => { if (!e.target.closest('button')) homeCard(el); });
  addEventListener('resize', () => restoreCard(el));             // a smaller window never leaves it out of reach
}

// ---------------------------------------------------------------- the card
// Everything on it is written as text, never as HTML: the summary comes from a phone call the other side took part in.
function make(tag, text, cls) { const e = document.createElement(tag); if (text) e.textContent = String(text); if (cls) e.className = cls; return e; }
function button(text, fn, cls) { const b = make('button', text, cls); b.type = 'button'; b.onclick = fn; return b; }
function card() {
  let el = document.getElementById('j-call');
  if (el) return el;
  document.head.appendChild(make('style', CSS));
  el = make('section'); el.id = 'j-call'; el.setAttribute('aria-live', 'polite'); el.setAttribute('aria-label', 'Phone call');
  const top = make('header'); top.append(make('span'), button('Close', () => (asking ? standDown() : hide())));
  el.append(top, make('h3'), make('div', '', 'num'), make('div', '', 'body'));
  document.body.appendChild(el);
  makeMovable(el, el.firstElementChild);
  return el;
}
/** Draw the card. who and num stay as they were when left out; the rest is this moment's. */
function draw({ title, tone, who, num, text, out, link, ask }) {
  const el = card(), body = el.querySelector('.body');
  el.style.display = 'block'; el.style.setProperty('--tone', TONE[tone]);
  el.querySelector('header span').textContent = title;
  if (who !== undefined) el.querySelector('h3').textContent = who || '';
  if (num !== undefined) el.querySelector('.num').textContent = num || '';
  body.replaceChildren(make('p', text));
  if (out) body.append(make('p', out, 'out'));
  const href = safeHttpUrl(link);
  if (href) { const a = make('a', 'Play the recording'); a.href = href; a.target = '_blank'; a.rel = 'noopener'; const p = make('p'); p.append(a); body.append(p); }
  if (ask) { const row = make('div', '', 'row'); row.append(button('Yes, call', dial, 'yes'), button('No', standDown)); body.append(row); }
  restoreCard(el);
}
function hide() { const el = document.getElementById('j-call'); if (el) el.style.display = 'none'; clearInterval(watching); asking = null; }
function safeHttpUrl(u) {
  // knowledge-galaxy: no address means no link (new URL('', page) IS the page: every card linked back to Jarvis)
  if (!u || !String(u).trim()) return null;
  try { const x = new URL(String(u), location.href); return /^https?:$/.test(x.protocol) && x.href !== location.href ? x.href : null; } catch (_) { return null; }
}


// ---------------------------------------------------------------- one call, from the wish to the report
async function send(path, body, ms = 20000) { try { return (await J.post(path, body || {}, ms)) || {}; } catch (_) { return {}; } }

async function plan(task) {
  clearInterval(watching); asking = null;
  draw({ title: 'Setting up the call', tone: 'plan', who: '', num: '', text: 'One moment, sir.' });
  const r = await send('/calls_prepare', { task, session: J.session }, 40000);
  if (r.confirm_id) return adopt(r);
  const why = r.error || 'I could not set that call up, sir.';
  draw({ title: 'No call', tone: 'bad', text: why });
  return J.say(why);
}
/** A call that is ready to be made: from here, or from the chat ("book me a table at Joe's"). */
async function adopt(r) {
  if (!r || !r.confirm_id) return;
  clearInterval(watching); asking = r;
  const who = r.callee || (r.kind === 'sweep' ? `${r.count} places, one question` : '');
  draw({ title: r.need_number ? 'Which number?' : 'Shall I call?', tone: 'ask', who, num: r.pretty, text: r.ask, ask: !r.need_number });
  return J.say(r.ask);
}
async function number(said) {
  const r = await send('/calls_number', { confirm_id: asking.confirm_id, number: said }, 15000);
  if (r.error || !r.number) return J.say(r.error || 'I can\'t dial that number, sir.');
  return adopt({ ...asking, need_number: false, number: r.number, pretty: r.pretty || r.number, ask: r.ask });
}
async function dial() {
  const call = asking; asking = null;                    // a second "yes" can't ring twice
  if (!call) return;
  const r = await send('/calls_go', { confirm_id: call.confirm_id }, 30000);
  if (r.call_id) { draw({ title: 'Calling', tone: 'plan', text: 'It is ringing.' }); follow(r.call_id, r.callee || call.callee); return J.say(r.say); }
  if (r.sweep_id) { draw({ title: 'Calling them all', tone: 'live', text: r.say }); return J.say(r.say); }      // the comparison arrives as a card
  const why = r.error || 'The line would not connect, sir.';
  if (r.retryable) asking = call;                        // the server kept it: another yes tries again
  draw({ title: r.retryable ? 'Try again?' : 'No connection', tone: r.retryable ? 'ask' : 'bad', text: why, ask: !!r.retryable });
  return J.say(why);
}
async function standDown() { hide(); await send('/calls_cancel', {}, 8000); return J.say('Very good, sir. No call.'); }

const NOW = { registered: ['Calling', 'plan', 'It is ringing.'], ongoing: ['On the call', 'live', 'I\'m talking to them. I\'ll report back, sir.'] };
const THEN = { ended: ['Call ended', 'over'], not_connected: ['No answer', 'ask'], error: ['Call failed', 'bad'] };
function follow(id, who) {
  clearInterval(watching);
  let lost = 0, busy = false;
  const mine = watching = setInterval(async () => {
    if (busy) return;
    busy = true;
    let d = null;
    try { d = await (await fetch('/api/calls?id=' + encodeURIComponent(id))).json(); } catch (_) {}
    busy = false;
    if (mine !== watching) return;                       // the card moved on to another call meanwhile
    if (d && d.done) {
      clearInterval(mine);
      const [title, tone] = THEN[d.status] || THEN.ended, said = d.summary || `The call to ${who || 'them'} is over, sir.`;
      draw({ title, tone, text: said, out: d.outcome, link: d.recording });
      if (J.setLastNote) J.setLastNote(said);
      await J.say(said);
      if (J.listen) J.listen();                          // the report may end with a question: a plain "yes" is heard
      return;
    }
    const now = d && NOW[d.status];
    if (now) { lost = 0; draw({ title: now[0], tone: now[1], text: now[2] }); }
    else if (++lost > 40) { clearInterval(mine); draw({ title: 'Lost sight of it', tone: 'over', text: 'I can no longer see how that call is going, sir. Ask me about it in a moment.' }); }
  }, 1500);
}

// ---------------------------------------------------------------- what is meant by it
const LEAD = /^(?:(?:hey|ok|okay|yes|please|jarvis|and|so)[\s,:]+)*(?:(?:can|could|would|will) you\s+|i (?:want|need|would like|'d like) you to\s+|go ahead and\s+|please\s+)*/i;
const plain = (q) => String(q || '').trim().replace(LEAD, '').replace(/[\s.!?]+$/, '');
const YES = /^(?:yes|yeah|yep|yup|sure|ok(?:ay)?|please do|affirmative|do it|go (?:ahead|for it)|dial|(?:call|ring) (?:them|him|her|it)|lock it in|confirm|book it|(?:make|place) the call)\b/i;
const NO = /^(?:ok(?:ay)?,? |yeah,? )?(?:no|nope|cancel|stop|never ?mind|don'?t|stand down|forget it|hold off|not now)\b/i;
const DOUBT = /\b(?:no|not|don'?t|wait|hold on|change|instead|but|actually|cancel|later|different|first)\b/i;
const ME = '(?:(?:call|ring|phone) (?:me|my (?:phone|cell))|give me a (?:call|ring))';
const URGENT = '(?:urgent|important|emergenc(?:y|ies)|big|critical|can\'?t wait)';
const T = {
  urgent: new RegExp(`\\b${ME} (?:only )?(?:for|if|when|about|in case|should|unless)\\b.{0,40}\\b${URGENT}|\\bif .{0,30}\\b${URGENT}\\b.{0,40}\\b${ME}\\b`, 'i'),
  quiet: /^(?:stop|don'?t|quit|no more) (?:calling|call|ringing|ring|phoning)(?: me)?(?: any ?more| again)?$/i,
  whenDone: new RegExp(`^${ME} (?:when|once|as soon as|after) .*\\b(?:done|finished|complete|ready|over)$`, 'i'),
  now: new RegExp(`^${ME}(?: now| right now)?$`, 'i'),
  briefing: new RegExp(`^${ME} (?:with|for) (?:the|my) briefing(?: every (?:morning|day))?(?: (?:at|now)\\b ?(.*))?$`, 'i'),
  briefingAt: /^(?:morning )?briefing calls? at (.+)$/i,
  noBriefing: /^(?:stop|no more|cancel) (?:the |my )?(?:morning|briefing) calls?$/i,
  numberIs: /^my (?:(?:cell|phone|mobile)(?: number)?|number) is\b(.*(?:\d|\b(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)\b).*)$/i,
  numberAsk: /^(?:do you (?:have|know) my|what(?:'s| is) my|is my) (?:(?:cell|phone|mobile)(?: number)?|number)\b/i,
  howWent: /\b(?:did they (?:answer|pick up|say)|what did they say|how did (?:the|that) call go|any luck with the call)\b/i,
  whatSaid: /^(?:what did (.+?) say(?: on the (?:call|phone))?|when did (?:i|we) (?:last )?call (.+)|find the call (?:to|with|about) (.+))$/i,
  open: /^(?:what(?:'s| is) (?:still )?open|(?:my |any )?open (?:loops?|items?)|anything (?:open|outstanding|pending))$/i,
  close: /^close (?:the )?(?:loop|open item) (?:about |on |for )?(.+)$/i,
};
// an order to ring somebody else, or to do what takes a call. Not "the call", "on a call", "call me if...", "don't call".
const ORDER = [/\b(?:call|ring|phone|dial)\b/i, /\bgive .{1,40}\b(?:a )?(?:call|ring)\b/i, /\bon the (?:phone|line) with\b|\bget .+ on the line\b|\b(?:put me through|connect me) (?:to|with)\b/i,
  /\b(?:book|reserve|make|get)\b (?:me |us )?(?:a |an )?(?:table|reservation|booking|appointment)\b/i, /\bget (?:me |us )?quotes?\b/i,
  /\b(?:cancel|reschedule|move|push(?: back| up)?|check on|the status of) (?:my|our|his|her) /i];
const NO_ORDER = new RegExp(`\\b${ME}\\b.{0,30}\\b(?:if|when|only|unless|in case|should)\\b|\\b(?:don'?t|only) (?:call|ring)\\b|`
  + '\\b(?:a|the|my|our|this|that|another) (?:phone |video |zoom )?call\\b|\\bcall (?:at|with|about|from) ', 'i');
// said ABOUT a call, or about something in the house or the calendar: that is for the chat, not for the phone
const ABOUT = /^(?:remind|what|who|whom|when|where|why|how|did|do|does|have|has|is|are|was|were|the|my|i|we|he|she|they|it|add|schedule)\b|\b(?:timer|alarm|reminder|meeting|event|subscription|download)s?\b/i;
const GIVE = /\bgive (?!me\b).{1,40}\ba (?:call|ring)\b/i;
const isOrder = (q) => !ABOUT.test(q) && ORDER.some((re) => re.test(q)) && (GIVE.test(q) || !NO_ORDER.test(q));

function noted(q) {                                       // "only call me if it's urgent", said on the way to something
  const to = [[/\b(?:meeting|presentation|interview|client|on a call)\b/i, 'Have a good meeting.'], [/\b(?:gym|lunch|dinner|breakfast)\b/i, 'Enjoy it.'],
    [/\b(?:sleep|bed|nap|rest)\b/i, 'Sleep well.'], [/\b(?:going|heading|stepping) out|leaving|driving|on the road|travel|flight\b/i, 'I\'ll look after things here.']].find(([re]) => re.test(q));
  return `Very good, sir. ${to ? to[1] + ' ' : ''}I'll only ring you if it can't wait.`;
}
async function tell(path, body, or) { const d = await send(path, body); return J.say(d.say || d.error || or); }

function routes() {
  const when = (test, handler, name) => ({ name: name || 'calls', re: { test: (q) => !!test(plain(q), String(q || '').trim()) }, handler });
  const said = (key, fn) => when((q) => T[key].test(q), (q) => fn(plain(q).match(T[key]) || [], q));
  const brief = (at) => tell('/calls_briefcall', !at || /^(?:right )?now$/i.test(at) ? { now: true } : { at }, 'I couldn\'t set the briefing call, sir.');
  const R = (window.__jarvisRoutes = window.__jarvisRoutes || []);
  R.push(
    said('howWent', () => { const el = document.getElementById('j-call'), p = el && el.style.display === 'block' && el.querySelector('.body p');
      return p ? J.say(p.textContent) : tell('/calls_recall', { q: '' }, 'I have no calls to report, sir.'); }),
    said('urgent', async (m, q) => { const d = await send('/calls_urgent', { on: true }); return J.say(d.error || (d.say ? noted(q) : 'I couldn\'t set that, sir.')); }),
    said('whenDone', () => tell('/calls_ringme', {}, 'I couldn\'t set that, sir.')),
    said('noBriefing', () => tell('/calls_briefcall', { off: true }, 'I couldn\'t change the briefing call, sir.')),
    said('quiet', () => tell('/calls_urgent', { on: false }, 'I couldn\'t change that, sir.')),
    said('numberAsk', () => tell('/calls_myinfo', {}, 'I couldn\'t check, sir.')),
    said('numberIs', (m) => tell('/calls_mynumber', { number: m[1].trim() }, 'I couldn\'t keep that number, sir.')),
    said('briefing', (m) => brief((m[1] || '').trim())),
    said('briefingAt', (m) => brief(m[1].trim())),
    said('open', () => tell('/assist_loops', {}, 'I couldn\'t look, sir.')),
    said('close', (m) => tell('/assist_loops', { close: m[1].trim() }, 'I couldn\'t look, sir.')),
    said('whatSaid', (m) => tell('/calls_recall', { q: (m[1] || m[2] || m[3]).trim() }, 'I couldn\'t look that call up, sir.')),
    said('now', () => tell('/calls_callme', { reason: 'you asked me to ring you' }, 'I couldn\'t ring you, sir.')),
    when(isOrder, (q) => plan(plain(q))),
  );
  // while a call waits for its yes or its number, those come before everything else on the page; otherwise they match nothing
  R.unshift(
    when((q, raw) => asking && !asking.need_number && YES.test(raw) && !DOUBT.test(raw), dial),
    when((q, raw) => asking && NO.test(raw), standDown),
    when((q, raw) => asking && asking.need_number && (raw.match(/\d/g) || []).length >= 7, (q) => number(q)),
  );
}

window.__jarvisCallAdopt = adopt;
const waiting = setInterval(() => { if (!window.__jarvis) return; clearInterval(waiting); J = window.__jarvis; routes(); }, 150);
setTimeout(() => clearInterval(waiting), 20000);
