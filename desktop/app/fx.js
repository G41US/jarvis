// fx.js - Jarvis's cinematic layer on the PC page. The server sends "fx:{json}" over the socket (agent.py, mind.py) and the page
// reports his state ("jv-state" events); this turns them into moments: a boot sequence when he starts, a pulse when he's woken,
// orbiting rings while he thinks, a live mission board for jobs he's doing on his own, holographic cards that fly in for answers,
// ideas and "may I?" questions, a red glitch when something fails, a gold pulse when a job lands, and a CRT power-down on quit.
// Everything is CSS/SVG (no extra canvas), sits above the face and below the side card, and steps aside for reduced motion.

const $ = id => document.getElementById(id);
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const CX = '50%', CY = '46%';                 // the face's centre on the PC layout

document.head.appendChild(el('style', null, `
  #fx { position: fixed; inset: 0; pointer-events: none; z-index: 6; --gold: #f5c97a; --gold-hi: #ffe7b0; --red: #ff4d3d; --ink: #0b0805;
    font-family: 'Saira', system-ui, sans-serif; }
  #fx * { box-sizing: border-box; }
  .fx-mono { font-family: 'JetBrains Mono', ui-monospace, monospace; }

  /* ---------- boot ---------- */
  #fx-boot { position: fixed; inset: 0; z-index: 40; background: radial-gradient(circle at ${CX} ${CY}, #120c05 0%, #000 62%); pointer-events: auto;
    display: grid; place-items: center; clip-path: circle(150% at ${CX} ${CY}); }
  #fx-boot.open { clip-path: circle(0% at ${CX} ${CY}); transition: clip-path 1.1s cubic-bezier(.7, 0, .2, 1); }
  #fx-boot svg { position: absolute; left: ${CX}; top: ${CY}; width: min(78vmin, 760px); height: min(78vmin, 760px); transform: translate(-50%, -50%); overflow: visible; }
  #fx-boot circle { fill: none; stroke: var(--gold); stroke-linecap: round; }
  #fx-boot .r { stroke-dasharray: var(--len); stroke-dashoffset: var(--len); animation: fxDraw 1.5s cubic-bezier(.3, .7, .2, 1) forwards; }
  #fx-boot .spin { transform-origin: 50% 50%; animation: fxDraw 1.5s cubic-bezier(.3, .7, .2, 1) forwards, fxSpin 9s linear infinite; }
  @keyframes fxDraw { to { stroke-dashoffset: 0; } }
  @keyframes fxSpin { to { transform: rotate(360deg); } }
  #fx-boot .title { position: absolute; left: ${CX}; top: ${CY}; transform: translate(-50%, -50%); text-align: center; }
  #fx-boot .title b { display: block; font: 300 clamp(34px, 5.2vw, 72px)/1 'Saira'; letter-spacing: .42em; margin-right: -.42em; color: var(--gold-hi);
    text-shadow: 0 0 24px rgba(245, 201, 122, .55); opacity: 0; animation: fxIn .9s .55s forwards; }
  #fx-boot .title i { display: block; margin-top: 14px; font: 500 12px/1 'Saira'; letter-spacing: .34em; text-transform: uppercase; color: #8c7a62;
    font-style: normal; opacity: 0; animation: fxIn .9s .9s forwards; }
  @keyframes fxIn { from { opacity: 0; filter: blur(8px); letter-spacing: .8em; } to { opacity: 1; filter: none; } }
  #fx-boot .checks { position: absolute; left: 48px; bottom: 54px; font-size: 12px; line-height: 1.9; color: #8c7a62; letter-spacing: .06em; }
  #fx-boot .checks div { opacity: 0; transform: translateX(-8px); animation: fxRow .35s forwards; }
  #fx-boot .checks b { color: var(--gold); font-weight: 600; margin-left: 10px; }
  @keyframes fxRow { to { opacity: 1; transform: none; } }
  #fx-boot .bar { position: absolute; left: ${CX}; bottom: 64px; width: 240px; height: 2px; transform: translateX(-50%); background: rgba(245, 201, 122, .14); overflow: hidden; }
  #fx-boot .bar i { display: block; height: 100%; width: 0; background: var(--gold); box-shadow: 0 0 12px var(--gold); animation: fxBar 2.2s .2s cubic-bezier(.4, 0, .2, 1) forwards; }
  @keyframes fxBar { to { width: 100%; } }
  #fx-boot .scan { position: absolute; left: 0; right: 0; height: 120px; top: -120px;
    background: linear-gradient(180deg, transparent, rgba(245, 201, 122, .10) 70%, rgba(255, 231, 176, .55) 98%, transparent);
    animation: fxScan 1.6s .1s cubic-bezier(.5, 0, .3, 1) forwards; }
  @keyframes fxScan { to { top: 100%; } }

  /* ---------- wake pulse / success pulse ---------- */
  .fx-ring { position: fixed; left: ${CX}; top: ${CY}; width: 34vmin; height: 34vmin; margin: -17vmin 0 0 -17vmin; border-radius: 50%;
    border: 2px solid var(--gold); box-shadow: 0 0 30px rgba(245, 201, 122, .55), inset 0 0 30px rgba(245, 201, 122, .25);
    animation: fxRing 1.1s cubic-bezier(.15, .7, .3, 1) forwards; }
  .fx-ring.late { animation-delay: .16s; opacity: 0; border-width: 1px; }
  @keyframes fxRing { from { transform: scale(.55); opacity: .95; } to { transform: scale(2.6); opacity: 0; } }
  .fx-vignette { position: fixed; inset: 0; animation: fxVig 1.3s ease-out forwards; }
  .fx-vignette.gold { box-shadow: inset 0 0 18vmin rgba(245, 201, 122, .42); }
  .fx-vignette.red { box-shadow: inset 0 0 22vmin rgba(255, 60, 45, .5); animation-duration: .8s; }
  @keyframes fxVig { from { opacity: 1; } to { opacity: 0; } }

  /* ---------- thinking: orbiting arcs and a data stream ---------- */
  #fx-think { position: fixed; left: ${CX}; top: ${CY}; width: 62vmin; height: 62vmin; transform: translate(-50%, -50%) scale(.92); opacity: 0;
    transition: opacity .5s, transform .7s cubic-bezier(.2, .8, .2, 1); }
  #fx-think.on { opacity: 1; transform: translate(-50%, -50%) scale(1); }
  #fx-think svg { width: 100%; height: 100%; overflow: visible; }
  #fx-think circle { fill: none; stroke: var(--gold); transform-origin: 50% 50%; }
  #fx-think .a1 { stroke-width: 1.4; stroke-dasharray: 90 380; animation: fxSpin 2.4s linear infinite; filter: drop-shadow(0 0 6px var(--gold)); }
  #fx-think .a2 { stroke-width: 1; stroke-dasharray: 40 60 12 120; opacity: .7; animation: fxSpin 5s linear infinite reverse; }
  #fx-think .a3 { stroke-width: 3; stroke-dasharray: 2 14; opacity: .45; animation: fxSpin 14s linear infinite; }
  #fx-think .stream { position: absolute; top: 8%; bottom: 8%; width: 70px; overflow: hidden; font-size: 10px; line-height: 1.5; color: rgba(245, 201, 122, .55);
    -webkit-mask-image: linear-gradient(transparent, #000 30%, #000 70%, transparent); mask-image: linear-gradient(transparent, #000 30%, #000 70%, transparent); }
  #fx-think .stream.l { left: -96px; text-align: right; } #fx-think .stream.r { right: -96px; }
  #fx-think .stream div { animation: fxRise 3.2s linear infinite; }
  @keyframes fxRise { from { transform: translateY(40%); } to { transform: translateY(-60%); } }

  /* ---------- mission board and cards (right column) ---------- */
  #fx-col { position: fixed; right: 40px; top: 170px; width: min(360px, 30vw); display: flex; flex-direction: column; gap: 14px; max-height: calc(100vh - 290px); }
  .fx-card { position: relative; flex-shrink: 0; pointer-events: auto; border-radius: 20px; padding: 16px 18px 16px; overflow: hidden;
    background: linear-gradient(180deg, rgba(50, 32, 16, .70), rgba(20, 13, 6, .80)); border: 1px solid rgba(255, 214, 150, .18);
    -webkit-backdrop-filter: blur(18px) saturate(140%); backdrop-filter: blur(18px) saturate(140%);
    box-shadow: 0 22px 60px rgba(0, 0, 0, .5), 0 0 0 1px rgba(245, 201, 122, .04) inset; color: #fff6e8; }
  .fx-card::after { content: ''; position: absolute; inset: 0; pointer-events: none; border-radius: inherit;
    background: repeating-linear-gradient(180deg, rgba(255, 231, 176, .035) 0 1px, transparent 1px 3px); mix-blend-mode: screen; }
  .fx-card.fly { animation: fxFly .85s cubic-bezier(.16, .9, .25, 1) both; }
  .fx-card.fly::before { content: ''; position: absolute; left: 0; right: 0; top: -30%; height: 30%; pointer-events: none;
    background: linear-gradient(180deg, transparent, rgba(255, 231, 176, .35), transparent); animation: fxWipe .9s .25s ease-out both; }
  @keyframes fxFly { 0% { opacity: 0; transform: translate(calc(-50vw + 50% + 40px), 24vh) scale(.18); filter: blur(10px) brightness(2); }
    55% { opacity: 1; filter: blur(0) brightness(1.6); } 70% { transform: none; } 78% { opacity: .55; } 84% { opacity: 1; } 100% { transform: none; filter: none; } }
  @keyframes fxWipe { from { top: -30%; } to { top: 110%; } }
  .fx-card.out { animation: fxOut .45s ease-in forwards; }
  @keyframes fxOut { to { opacity: 0; transform: translateX(30px) scale(.96); filter: blur(6px); } }
  .fx-card .tag { display: flex; align-items: center; gap: 8px; font: 600 11px/1 'Saira'; letter-spacing: .2em; text-transform: uppercase; color: var(--gold); margin-bottom: 10px; }
  .fx-card .tag::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: currentColor; box-shadow: 0 0 10px currentColor; }
  .fx-card .tag span { margin-left: auto; color: #8c7a62; letter-spacing: .08em; }
  .fx-card p { margin: 0; font: 400 15px/1.45 'Saira'; color: #f3e6cf; }
  .fx-card .x { position: absolute; right: 10px; top: 8px; width: 26px; height: 26px; border: 0; background: none; color: #8c7a62; font-size: 18px; cursor: pointer; border-radius: 50%; }
  .fx-card .x:hover { color: #fff6e8; background: rgba(255, 214, 150, .08); }
  .fx-btns { display: flex; gap: 10px; margin-top: 14px; }
  .fx-btns button { flex: 1; height: 40px; border-radius: 12px; font: 600 14px/1 'Saira'; letter-spacing: .06em; cursor: pointer;
    border: 1px solid rgba(245, 201, 122, .35); background: rgba(245, 201, 122, .06); color: #fff6e8; transition: background .2s, transform .15s; }
  .fx-btns button.go { background: linear-gradient(180deg, #f8d58f, #e2ad55); color: #1a1006; border-color: transparent; box-shadow: 0 0 24px rgba(245, 201, 122, .35); }
  .fx-btns button:hover { transform: translateY(-1px); } .fx-btns button:active { transform: none; }

  #fx-board .task { padding: 10px 0 12px; border-top: 1px solid rgba(255, 214, 150, .08); }
  #fx-board .task:first-of-type { border-top: 0; padding-top: 2px; }
  #fx-board .goal { font: 500 14.5px/1.35 'Saira'; color: #fff6e8; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  #fx-board .meta { display: flex; align-items: center; gap: 8px; margin-top: 7px; font-size: 11.5px; color: #8c7a62; }
  #fx-board .chip { font: 600 10px/1 'Saira'; letter-spacing: .16em; padding: 4px 7px; border-radius: 999px; border: 1px solid currentColor; }
  #fx-board .chip.working { color: var(--gold); } #fx-board .chip.waiting { color: #ff9a3d; } #fx-board .chip.done { color: #9fd89a; } #fx-board .chip.failed { color: var(--red); }
  #fx-board .last { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  #fx-board .prog { position: relative; height: 2px; margin-top: 9px; background: rgba(245, 201, 122, .12); overflow: hidden; border-radius: 2px; }
  #fx-board .prog i { position: absolute; top: 0; bottom: 0; width: 35%; background: linear-gradient(90deg, transparent, var(--gold), transparent); animation: fxShim 1.4s ease-in-out infinite; }
  #fx-board .task.done .prog i, #fx-board .task.failed .prog i { animation: none; width: 100%; left: 0; background: currentColor; }
  #fx-board .task.done .prog { color: #9fd89a; } #fx-board .task.failed .prog { color: var(--red); }
  @keyframes fxShim { from { left: -35%; } to { left: 100%; } }

  /* ---------- "may I?" ---------- */
  #fx-ask { position: fixed; left: 40px; top: 170px; width: min(380px, 30vw); }      /* the empty left side: the face stays clear */
  #fx-ask .fx-card.fly { animation-name: fxFlyL; }
  @keyframes fxFlyL { 0% { opacity: 0; transform: translate(calc(50vw - 50% - 40px), 24vh) scale(.18); filter: blur(10px) brightness(2); }
    55% { opacity: 1; filter: blur(0) brightness(1.6); } 70% { transform: none; } 78% { opacity: .55; } 84% { opacity: 1; } 100% { transform: none; filter: none; } }
  #fx-ask .fx-card { border-color: rgba(255, 154, 61, .45); box-shadow: 0 26px 70px rgba(0, 0, 0, .6), 0 0 40px rgba(255, 154, 61, .16); }
  #fx-ask .tag { color: #ff9a3d; }
  #fx-ask .what { font: 500 19px/1.3 'Saira'; color: #fff6e8; margin: 2px 0 6px; }
  #fx-ask .why { font-size: 13px; color: #8c7a62; }
  #fx-ask .hint { margin-top: 10px; font-size: 12px; color: #8c7a62; text-align: center; letter-spacing: .04em; }
  #fx-ask .timer { position: absolute; left: 0; bottom: 0; height: 2px; background: #ff9a3d; animation: fxTimer var(--t, 300s) linear forwards; }
  @keyframes fxTimer { from { width: 100%; } to { width: 0; } }
  .fx-card.ok { animation: fxOk .7s ease-out forwards; } .fx-card.no { animation: fxOut .45s ease-in forwards; }
  @keyframes fxOk { 30% { box-shadow: 0 0 60px rgba(245, 201, 122, .8); border-color: var(--gold); } to { opacity: 0; transform: translateY(16px) scale(.97); } }

  /* ---------- errors ---------- */
  body.fx-glitch #three { animation: fxGlitch .55s steps(2) both; }
  @keyframes fxGlitch { 0% { transform: translate(0); filter: none; } 15% { transform: translate(-6px, 2px); filter: hue-rotate(-40deg) saturate(3) drop-shadow(5px 0 0 rgba(255, 50, 40, .8)); }
    30% { transform: translate(5px, -2px) skewX(-4deg); filter: drop-shadow(-5px 0 0 rgba(255, 50, 40, .7)); } 45% { transform: translate(-2px, 0); filter: brightness(1.6); }
    60% { transform: translate(3px, 1px); filter: hue-rotate(-30deg) saturate(2.4); } 100% { transform: none; filter: none; } }
  .fx-slices { position: fixed; inset: 0; background: repeating-linear-gradient(180deg, rgba(255, 60, 45, .10) 0 3px, transparent 3px 11px);
    animation: fxSlices .55s steps(4) forwards; }
  @keyframes fxSlices { 0% { transform: translateY(0); opacity: 1; } 100% { transform: translateY(22px); opacity: 0; } }
  .fx-toast { position: fixed; left: 50%; top: 26px; transform: translateX(-50%); padding: 8px 14px; border-radius: 999px; font: 600 12px/1 'Saira';
    letter-spacing: .14em; text-transform: uppercase; color: #fff; background: rgba(140, 22, 14, .82); border: 1px solid rgba(255, 90, 70, .6);
    box-shadow: 0 0 24px rgba(255, 60, 45, .45); animation: fxToast 2.6s ease forwards; }
  @keyframes fxToast { 0% { opacity: 0; transform: translate(-50%, -8px); } 10%, 80% { opacity: 1; transform: translate(-50%, 0); } 100% { opacity: 0; } }

  /* ---------- power-down ---------- */
  #fx-off { position: fixed; inset: 0; z-index: 41; background: #000; opacity: 0; animation: fxOffBg .25s 1s forwards; display: grid; place-items: center; }
  body.fx-off #three, body.fx-off #bg-rings, body.fx-off #bg-halo { animation: fxCrt 1.05s cubic-bezier(.6, 0, .9, .4) forwards; transform-origin: ${CX} ${CY}; }
  @keyframes fxCrt { 0% { transform: none; filter: none; } 55% { transform: scale(1.02, .006); filter: brightness(4); } 85% { transform: scale(.002, .006); filter: brightness(6); } 100% { transform: scale(0); opacity: 0; } }
  @keyframes fxOffBg { to { opacity: 1; } }
  #fx-off b { font: 300 22px/1 'Saira'; letter-spacing: .5em; color: #5a4a36; opacity: 0; animation: fxIn .6s 1.15s forwards; }

  @media (prefers-reduced-motion: reduce) { #fx * { animation-duration: .01s !important; animation-iteration-count: 1 !important; } #fx-think { display: none; } }
  @media (max-width: 900px) { #fx-col { right: 16px; width: calc(100vw - 32px); top: auto; bottom: 120px; } #fx-ask { left: 16px; width: calc(100vw - 32px); top: 90px; } }
`));

const root = el('div'); root.id = 'fx'; document.body.appendChild(root);
const col = el('div'); col.id = 'fx-col'; root.appendChild(col);
const later = (ms, f) => setTimeout(f, ms);
function flash(cls, ms) { const v = el('div', 'fx-vignette ' + cls); root.appendChild(v); later(ms, () => v.remove()); }

let audio = null;
function tone(seq) {                      // tiny UI sounds: [[freq, ms], ...]
  try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    let t = audio.currentTime;
    for (const [f, ms, vol = 0.04] of seq) {
      const o = audio.createOscillator(), g = audio.createGain(); o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(vol, t + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, t + ms / 1000);
      o.connect(g).connect(audio.destination); o.start(t); o.stop(t + ms / 1000 + 0.02); t += ms / 1000 * 0.8;
    }
  } catch { }
}

// ============ boot: rings draw in, the name resolves, system checks tick, then an iris opens onto the face ============
function boot() {
  if (calm || window.__jvFxBooted) return; window.__jvFxBooted = true;
  const b = el('div'); b.id = 'fx-boot';
  const rings = [[46, 1.2, ''], [42, .6, ''], [38, 2.4, 'spin'], [30, .8, ''], [49, .5, 'spin']];
  b.innerHTML = `<svg viewBox="0 0 100 100">${rings.map(([r, w, c], i) => {
    const len = (2 * Math.PI * r).toFixed(1);
    return `<circle class="r ${c}" cx="50" cy="50" r="${r}" stroke-width="${w * 0.12}" style="--len:${len};animation-delay:${i * 0.12}s${c ? `, ${i * 0.12}s` : ''};${c ? `stroke-dasharray:${(len / 9).toFixed(1)} ${(len / 18).toFixed(1)}` : ''};opacity:${0.35 + i * 0.12}"/>`;
  }).join('')}</svg>
  <div class="scan"></div>
  <div class="title"><b>JARVIS</b><i>Just A Rather Very Intelligent System</i></div>
  <div class="checks fx-mono"></div><div class="bar"><i></i></div>`;
  root.appendChild(b);
  const checks = ['CORE SYSTEMS', 'VOICE & HEARING', 'VISION', 'MEMORY', 'INNER VOICE', 'AUTONOMY'];
  checks.forEach((c, i) => { const r = el('div', null, `${c}<b>ONLINE</b>`); r.style.animationDelay = (0.5 + i * 0.26) + 's'; b.querySelector('.checks').appendChild(r); });
  tone([[220, 380, .03], [330, 380, .03], [440, 600, .035]]);
  later(2600, () => { b.classList.add('open'); tone([[660, 160, .03], [990, 420, .03]]); });
  later(3800, () => b.remove());
}

// ============ wake and success pulses ============
function pulse(kind) {
  root.appendChild(el('div', 'fx-ring')); const r2 = el('div', 'fx-ring late'); root.appendChild(r2);
  if (kind === 'success') { flash('gold', 1300); tone([[784, 140], [1175, 360]]); }
  later(1400, () => root.querySelectorAll('.fx-ring').forEach(r => r.remove()));
}

// ============ thinking ============
const think = el('div'); think.id = 'fx-think';
const glyphs = () => Array.from({ length: 40 }, () => Math.random().toString(16).slice(2, 8).toUpperCase()).join('<br>');
think.innerHTML = `<svg viewBox="0 0 100 100"><circle class="a3" cx="50" cy="50" r="49"/><circle class="a2" cx="50" cy="50" r="46"/><circle class="a1" cx="50" cy="50" r="43"/></svg>
  <div class="stream l fx-mono"><div>${glyphs()}</div></div><div class="stream r fx-mono"><div style="animation-delay:-1.6s">${glyphs()}</div></div>`;
root.appendChild(think);
let thinkUntil = 0, pageThinking = false;
function syncThink() { think.classList.toggle('on', pageThinking || Date.now() < thinkUntil); }
setInterval(syncThink, 500);

// ============ errors ============
let lastErr = 0;
function glitch(text) {
  if (Date.now() - lastErr < 2500) return; lastErr = Date.now();
  document.body.classList.add('fx-glitch'); const s = el('div', 'fx-slices'); root.appendChild(s); flash('red', 800);
  if (text) { const t = el('div', 'fx-toast', esc(text)); root.appendChild(t); later(2700, () => t.remove()); }
  tone([[140, 90, .05], [110, 160, .05]]);
  later(600, () => { document.body.classList.remove('fx-glitch'); s.remove(); });
}

// ============ power-down ============
function shutdown() {
  document.body.classList.add('fx-off'); const o = el('div', null, '<b>JARVIS OFFLINE</b>'); o.id = 'fx-off'; root.appendChild(o);
  tone([[440, 200, .03], [220, 500, .03]]);
}

// ============ cards ============
function card(kind, html, holdMs, cls = '') {
  const c = el('div', 'fx-card fly ' + cls, `<button class="x" title="Dismiss">×</button>${html}`);
  c.dataset.kind = kind;
  const close = () => { c.classList.add('out'); later(460, () => c.remove()); };
  c.querySelector('.x').onclick = close; c.ondblclick = close; c.close = close;
  col.appendChild(c);
  const cards = [...col.querySelectorAll('.fx-card:not(#fx-board):not(.out)')]; if (cards.length > 2) cards[0].close?.();   // the board and two cards fit
  if (holdMs) later(holdMs, () => c.isConnected && close());
  tone([[880, 90, .025], [1320, 160, .025]]);
  return c;
}
const now = () => new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
function resultCard(title, text, hold = 30000) { card('result', `<div class="tag">${esc(title)}<span>${now()}</span></div><p>${esc(text)}</p>`, hold); }
function ideaCard(text, goal) {
  const c = card('idea', `<div class="tag">An idea<span>${now()}</span></div><p>${esc(text)}</p><div class="fx-btns"><button class="go">Do it</button><button>Not now</button></div>`, 90000);
  const [yes, no] = c.querySelectorAll('.fx-btns button');
  yes.onclick = () => { fetch('/agent/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ goal }) }); c.close(); };
  no.onclick = () => c.close();
}
function reviewCard(d) {
  const bits = [`${d.failed} failed, ${d.couldnt} I couldn't do.`];
  if (d.learned?.length) bits.push('Learned: ' + d.learned[0]);
  if (d.improve?.length) bits.push('Next: ' + d.improve[0]);
  card('review', `<div class="tag">Self-review<span>yesterday</span></div><p>${esc(bits.join(' '))}</p>`, 45000);
}

// ============ "may I?" (agent steps and autonomy approvals share it) ============
const askBox = el('div'); askBox.id = 'fx-ask'; root.appendChild(askBox);
const asking = new Map();       // id -> {node, resolve(ok)}
function ask(id, goal, text, resolve, seconds = 300) {
  if (asking.has(id)) return;
  const c = el('div', 'fx-card fly', `<div class="tag">Permission required<span>${now()}</span></div>
    <div class="what">${esc(text)}</div><div class="why">${esc(goal)}</div>
    <div class="fx-btns"><button class="go">Allow</button><button>Deny</button></div>
    <div class="hint">or just say "yes" or "no"</div><div class="timer" style="--t:${seconds}s"></div>`);
  askBox.appendChild(c); asking.set(id, { node: c, resolve });
  const [yes, no] = c.querySelectorAll('.fx-btns button');
  yes.onclick = () => { resolve(true); settle(id, true); }; no.onclick = () => { resolve(false); settle(id, false); };
  tone([[523, 120, .04], [659, 120, .04], [523, 260, .04]]);
}
function settle(id, ok) {
  const a = asking.get(id); if (!a) return; asking.delete(id);
  a.node.classList.remove('fly'); a.node.classList.add(ok ? 'ok' : 'no'); later(720, () => a.node.remove());
}
const agentAnswer = (id, ok) => fetch('/agent/approve', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id, ok }) });

// ============ mission board: his jobs (do_task) and the background autonomy runs ============
const board = el('div', 'fx-card'); board.id = 'fx-board'; board.style.display = 'none';
board.innerHTML = '<div class="tag">Missions<span class="n"></span></div><div class="list"></div>';
col.prepend(board);
const tasks = new Map();      // id -> {goal, status, steps, last, at}
let hideBoardAt = 0;
function renderBoard() {
  const list = [...tasks.values()].sort((a, b) => b.at - a.at).slice(0, 5);
  const live = list.filter(t => t.status === 'working' || t.status === 'waiting').length;
  if (!list.length || (!live && Date.now() > hideBoardAt)) { board.style.display = 'none'; return; }
  if (board.style.display === 'none') { board.style.display = ''; board.classList.remove('fly'); void board.offsetWidth; board.classList.add('fly'); }
  board.querySelector('.n').textContent = live ? `${live} active` : 'all done';
  board.querySelector('.list').innerHTML = list.map(t => `<div class="task ${t.status}"><div class="goal">${esc(t.goal)}</div>
    <div class="meta"><span class="chip ${t.status}">${t.status.toUpperCase()}</span><span class="last fx-mono">${esc(t.last || (t.steps ? t.steps + ' steps' : 'starting'))}</span></div>
    <div class="prog"><i></i></div></div>`).join('');
}
function upsert(id, patch) { tasks.set(id, Object.assign(tasks.get(id) || { goal: '', status: 'working', steps: 0, last: '', at: Date.now() }, patch)); renderBoard(); }
setInterval(renderBoard, 2000);

// the autonomy runtime's runs and approvals come from polling (it has no socket of its own)
let autonomyOn = false;
async function pollAutonomy() {
  try {
    if (!autonomyOn) { autonomyOn = !!(await fetch('/autonomy/status').then(r => r.json())).enabled; if (!autonomyOn) return; }
    const runs = (await fetch('/autonomy/runs').then(r => r.json())).runs || [];
    for (const r of runs.slice(0, 5)) {
      const st = { queued: 'working', running: 'working', waiting_approval: 'waiting', completed: 'done', failed: 'failed', cancelled: 'failed', paused: 'waiting' }[r.status] || 'working';
      const key = 'run-' + r.run_id, old = tasks.get(key);
      if (!old && (st === 'done' || st === 'failed')) continue;           // finished before we looked: not news
      if (old && old.status !== st && (st === 'done' || st === 'failed')) { hideBoardAt = Date.now() + 15000; st === 'done' ? pulse('success') : glitch('Background job failed'); }
      upsert(key, { goal: r.goal, status: st, last: r.status.replace('_', ' '), at: (r.created_at || 0) * 1000 });
    }
    const aps = (await fetch('/autonomy/approvals').then(r => r.json())).approvals || [];
    for (const a of aps) ask('ap-' + a.approval_id, a.goal, (a.action || '').replace(/_/g, ' ') + (a.arguments?.path ? ': ' + a.arguments.path : ''),
      ok => fetch(`/autonomy/approvals/${a.approval_id}/resolve`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ approved: ok }) }),
      Math.max(10, Math.round(a.expires_at - Date.now() / 1000)));
    for (const id of [...asking.keys()]) if (id.startsWith('ap-') && !aps.some(a => 'ap-' + a.approval_id === id)) settle(id, true);
  } catch { }
}
setInterval(pollAutonomy, 4000);

// ============ the socket's fx messages ============
window.__jvFx = d => {
  switch (d.kind) {
    case 'task': upsert(d.task, { goal: d.goal, status: 'working', at: Date.now() }); thinkUntil = Date.now() + 4000; break;
    case 'thinking': thinkUntil = Date.now() + 5000; upsert(d.task, { status: 'working' }); break;
    case 'step': upsert(d.task, { steps: (tasks.get(d.task)?.steps || 0) + 1, last: d.text }); if (!d.ok) glitch(d.tool?.replace(/_/g, ' ') + " didn't work"); break;
    case 'approve': upsert(d.task, { status: 'waiting', last: 'waiting for you' }); ask(d.id, d.goal, d.text, ok => agentAnswer(d.id, ok)); break;
    case 'approved': case 'denied': settle(d.id, d.kind === 'approved'); upsert(d.task, { status: 'working' }); break;
    case 'done':
      hideBoardAt = Date.now() + 15000; upsert(d.task, { status: d.ok ? 'done' : 'failed', last: d.ok ? 'finished' : 'stopped' });
      if (d.ok) { pulse('success'); resultCard('Mission complete', d.text); } else { glitch('Mission stopped'); resultCard('Mission stopped', d.text); }
      break;
    case 'error': glitch(d.text); break;
    case 'idea': ideaCard(d.text, d.goal); break;
    case 'review': reviewCard(d); break;
    case 'result': resultCard(d.title || 'Result', d.text); break;
    case 'success': pulse('success'); break;
    case 'shutdown': shutdown(); break;
  }
};
for (const m of window.__jvFxQ || []) window.__jvFx(m); window.__jvFxQ = [];

// his state from the page: a pulse when he's woken, the rings while he thinks
let lastState = '';
addEventListener('jv-state', e => {
  const s = e.detail;
  if ((s === 'listening' || s === 'session') && (lastState === 'standby' || lastState === 'idle' || lastState === '')) pulse('wake');
  pageThinking = s === 'thinking'; syncThink(); lastState = s;
});

// jobs already running when the page opened
fetch('/agent/tasks').then(r => r.json()).then(j => (j.tasks || []).forEach(t => {
  if (t.status === 'working' || t.status === 'waiting') upsert(t.id, { goal: t.goal, status: t.status, steps: t.steps?.length || 0, at: t.started * 1000 });
  if (t.pending) ask(t.pending.id, t.goal, t.pending.text, ok => agentAnswer(t.pending.id, ok));
})).catch(() => { });

boot();
window.__jvFxDemo = { boot: () => { window.__jvFxBooted = false; boot(); }, pulse, glitch, shutdown, resultCard, ideaCard, reviewCard, ask, think: on => { pageThinking = on; syncThink(); } };
