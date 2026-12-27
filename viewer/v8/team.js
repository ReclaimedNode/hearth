// team.js: the board that shows a team job (team_link.py). On the left what was asked, who leads, and, once they are back, the
// verdict, the next moves and the bill. On the right one card for each specialist: the brief first, then what they found.
// Click a card for the whole report. It is drawn from GET /fable/team/<id>, once or twice a second, and fits a phone too.
//
//   openTeam(el, job, { onEvent(event, data) }) -> { close(), status, last, ... }     fable.js puts it on the stage
//   events: "briefed", "deciding", "verdict", "failed"
// Reports come from the web, so every word on the board is written as text, never as HTML.

const CSS = `
.team{position:absolute;inset:0;overflow:auto;box-sizing:border-box;padding:76px 26px 26px;background:#0b0d10;color:#dfe3e6;display:grid;gap:26px;align-content:start;
  grid-template-columns:minmax(250px,340px) minmax(0,1fr);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif;-webkit-font-smoothing:antialiased;}
.team h1{margin:0 0 6px;font-size:23px;line-height:1.25;font-weight:650;color:#f3f1ea;overflow-wrap:anywhere;} .team h2{margin:22px 0 6px;font-size:14px;font-weight:650;color:#f3f1ea;}
.team p{margin:0;overflow-wrap:anywhere;} .team .soft{color:#98a1a8;} .team .n{font-variant-numeric:tabular-nums;}
.team .lead{margin-top:14px;padding:12px 14px;border-radius:12px;background:#171c21;border-left:3px solid #60c8ff;} .team .lead.done{border-color:#34d399;} .team .lead.error{border-color:#ff6b5d;}
.team .verdict{font-size:16px;color:#f3f1ea;} .team ol{margin:0;padding-left:20px;} .team li{padding:2px 0;}
.team dl{margin:0;display:grid;grid-template-columns:1fr auto;gap:4px 14px;} .team dd{margin:0;text-align:right;} .team dl .sum{border-top:1px solid #2c343b;padding-top:6px;font-weight:650;color:#f3f1ea;}
.team .crew{display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));align-content:start;}
.team .crew button{all:unset;box-sizing:border-box;cursor:pointer;display:flex;flex-direction:column;gap:6px;min-height:150px;padding:14px 16px;border-radius:12px;background:#12161a;border-top:3px solid #3a444d;}
.team .crew button:hover{background:#1a2026;} .team .crew button:focus-visible,.team .report button:focus-visible{outline:2px solid #60c8ff;outline-offset:2px;}
.team .crew .working{border-color:#60c8ff;} .team .crew .done{border-color:#34d399;} .team .crew .failed{border-color:#ff6b5d;}
.team .crew b{font-size:16px;font-weight:650;color:#f3f1ea;} .team .crew p{display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden;} .team .crew .foot{margin-top:auto;font-size:13px;}
.team .bar{height:2px;border-radius:2px;overflow:hidden;background:#232a30;visibility:hidden;} .team .working .bar{visibility:visible;} .team .bar::after{content:"";display:block;width:35%;height:100%;background:#60c8ff;animation:team-bar 1.6s ease-in-out infinite alternate;}
@keyframes team-bar{from{transform:translateX(0);}to{transform:translateX(186%);}}
.team .report{position:fixed;inset:auto;right:22px;top:70px;bottom:22px;left:auto;width:min(520px,calc(100vw - 44px));height:auto;max-height:none;margin:0;box-sizing:border-box;overflow:auto;padding:20px 22px;border:0;border-radius:14px;
  background:#1a2026;color:#dfe3e6;box-shadow:0 20px 60px rgba(0,0,0,.6);font:15px/1.55 -apple-system,"Segoe UI",sans-serif;} .team .report h1{font-size:20px;margin-right:80px;} .team .report p{white-space:pre-wrap;}
.team .report button{position:absolute;right:16px;top:16px;border:0;border-radius:8px;padding:9px 13px;font:600 13px/1 inherit;font-family:inherit;background:#2a3138;color:#fff;cursor:pointer;}
@media (max-width:760px){.team{grid-template-columns:minmax(0,1fr);}}
@media (prefers-reduced-motion:reduce){.team .bar::after{animation:none;width:100%;}}`;

const STAGE = { planning: 'Reading the job and choosing the team.', working: 'The team is out. The reports come in here.', deciding: 'All reports are in. Weighing them.', done: 'Decided.', error: 'Stopped.' };
const CARD = { queued: 'Waiting to start', working: 'Looking into it', done: 'Reported back', failed: 'Came back without a report' };
const OVER = ['done', 'error'];
const dollars = (c) => '$' + c.toFixed(c >= 0.1 || !c ? 2 : 4);
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const people = (n) => `${n} specialist${n === 1 ? '' : 's'}`;
const put = (tag, cls, ...inside) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...inside.filter((x) => x != null)); return e; };
const heading = (task) => { const t = String(task || 'The team').replace(/^\s*(?:hey |ok(?:ay)? )?jarvis[\s,.:!]*/i, ''); return t.charAt(0).toUpperCase() + t.slice(1); };

export function openTeam(el, job, { onEvent } = {}) {
  if (!document.getElementById('team-css')) { const s = put('style', '', CSS); s.id = 'team-css'; document.head.append(s); }
  const title = put('h1', '', heading(job.task)), who = put('p', 'soft'), time = put('span', 'n', '0:00'), stage = put('p'), lead = put('div', 'lead', stage, put('p', 'soft', time));
  const verdict = put('p', 'verdict'), after = put('div'), crew = put('div', 'crew');
  const root = put('div', 'team', put('div', '', title, who, lead, after), crew);
  el.append(root);

  const cards = new Map();                 // who -> the button and its parts
  let status = 'planning', last = null, began = performance.now(), took = null, open = null, timer = 0, closed = false;
  const tick = setInterval(() => { time.textContent = clock(took ?? (performance.now() - began) / 1000); }, 500);
  const tell = (event, d) => { if (onEvent) onEvent(event, d); };

  function report(w) {
    if (open) open.remove();
    const x = put('button', '', 'Close'); x.type = 'button';
    x.onclick = () => { const back = cards.get(w.who); open.remove(); open = null; if (back) back.card.focus(); };
    open = put('dialog', 'report', x, put('h1', '', w.name || ''), put('h2', '', 'What they were asked'), put('p', '', w.brief || 'Nothing noted.'),
      put('h2', '', 'What they found'), put('p', '', w.report || (w.state === 'failed' ? w.headline || CARD.failed : 'Still working on it.')));
    open.onkeydown = (e) => { if (e.key === 'Escape') { e.stopPropagation(); x.onclick(); } };
    root.append(open); open.show(); x.focus();
  }
  function specialist(w) {
    let c = cards.get(w.who);
    if (!c) {
      c = { state: put('span', 'soft'), text: put('p'), foot: put('span', 'foot soft n') };
      c.card = put('button', '', put('b', '', w.name || w.who), c.state, put('div', 'bar'), c.text, c.foot); c.card.type = 'button';
      c.card.onclick = () => report(c.now);
      cards.set(w.who, c); crew.append(c.card);
    }
    c.now = w; c.card.className = w.state || 'queued';
    c.state.textContent = CARD[w.state] || CARD.queued;
    c.text.textContent = (OVER.includes(w.state) || w.state === 'failed' ? w.headline : w.brief) || '';
    c.foot.textContent = [w.secs && OVER.concat('failed').includes(w.state) ? `${Math.round(w.secs)} seconds` : '', w.searches ? `${w.searches} web searches` : '', w.cost ? dollars(w.cost) : ''].filter(Boolean).join(', ');
  }
  function bill(d) {
    const r = d.receipt || {}, n = (d.workers || []).length;
    if (r.local) return put('p', 'soft', 'Run on your own machines: no charge.');
    return put('dl', 'n', put('dt', '', d.boss_model || 'The lead'), put('dd', '', dollars(r.boss || 0)), put('dt', '', people(n)), put('dd', '', dollars(r.workers || 0)),
      put('dt', 'sum', 'Total'), put('dd', 'sum', dollars(r.total || 0)));
  }
  function draw(d) {
    last = d;
    if (d.title) title.textContent = d.title;
    const n = (d.workers || []).length;
    who.textContent = n ? `${d.boss_model || 'The lead'} and ${people(n)}` : d.boss_model ? `${d.boss_model} leads` : '';
    (d.workers || []).forEach(specialist);
    if (took === null && d.elapsed !== undefined) began = performance.now() - d.elapsed * 1000;
    if (d.status === status) return;
    status = d.status;
    stage.textContent = STAGE[status] || ''; lead.className = 'lead ' + status;
    if (!OVER.includes(status)) return tell(status === 'working' ? 'briefed' : status, d);
    took = d.built || d.elapsed || 0; clearInterval(tick); time.textContent = clock(took);
    verdict.textContent = d.spoken || d.message || '';
    const moves = (d.actions || []).map((a) => put('li', '', String(a)));
    after.replaceChildren(...[verdict.textContent && put('h2', '', status === 'done' ? 'The verdict' : 'What went wrong'), verdict.textContent && verdict,
      moves.length && put('h2', '', 'Next moves'), moves.length && put('ol', '', ...moves), n && put('h2', '', 'The bill'), n && bill(d)].filter(Boolean));
    tell(status === 'done' ? 'verdict' : 'failed', d);
  }
  async function look() {
    if (closed) return;
    let d = null;
    try { d = await (await fetch(`/fable/team/${encodeURIComponent(job.id)}`, { cache: 'no-store' })).json(); } catch (_) { /* asked again in a moment */ }
    if (closed) return;
    if (d && d.error) { status = 'error'; clearInterval(tick); stage.textContent = d.error; lead.className = 'lead error'; return tell('failed', { message: d.error }); }
    if (d) draw(d);
    if (!OVER.includes(status)) timer = setTimeout(look, 600);
  }
  stage.textContent = STAGE.planning;
  look();
  return { id: job.id, kind: 'team', stage: 'team', get last() { return last; }, get status() { return status; },
    close() { closed = true; clearTimeout(timer); clearInterval(tick); root.remove(); },
    cmd() {}, quick() {}, beatDone() {}, edit: async () => ({ error: 'The team has finished that job, sir. Give them a new one.' }) };
}
