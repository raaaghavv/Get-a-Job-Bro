// Get a Job Bro dashboard. Plain JavaScript, no build step.
/* ── state ──────────────────────────────────────────────── */
const THRESHOLD = 70;
const S = {
  jobs: [], leads: [], runs: [], runJobs: [], viewingRun: null,
  tab: 'jobs', verdict: 'all', status: 'todo', sort: 'score', q: '',
  hideReviewed: true, profile: {}, schedule: {}, loaded: false, drawerUrl: null,
  focus: null,        // {kind: 'kpi'|'score'|'source', value, label} from a KPI card or chart bar
  otherSources: [],   // board names folded into the "Other" bar
};
const $ = id => document.getElementById(id);

/* ── utils ──────────────────────────────────────────────── */
const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;')
  .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { } },
};
const plural = (n, w, p) => `${n} ${n === 1 ? w : (p || w + 's')}`;

const ICONS = {
  pin: '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
  clock: '<circle cx="12" cy="12" r="9.5"/><path d="M12 7v5l3 2"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  globe: '<circle cx="12" cy="12" r="9.5"/><path d="M2.5 12h19M12 2.5a14.5 14.5 0 0 1 0 19 14.5 14.5 0 0 1 0-19"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  ext: '<path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  warn: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4M12 17h.01"/>',
  bulb: '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5M9 18h6M10 22h4"/>',
  file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4M16 13H8M16 17H8M10 9H8"/>',
  copy: '<rect width="13" height="13" x="9" y="9" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  target: '<circle cx="12" cy="12" r="9.5"/><circle cx="12" cy="12" r="5.5"/><circle cx="12" cy="12" r="1.5"/>',
  zap: '<path d="M13 2 4 14h7l-1 8 9-12h-7Z"/>',
  send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
  sparkle: '<path d="M12 2.5l2.2 6.3 6.3 2.2-6.3 2.2L12 19.5l-2.2-6.3L3.5 11l6.3-2.2Z"/>',
  calendar: '<rect width="18" height="18" x="3" y="4" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
  receipt: '<path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/><path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8M12 17.5v-11"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
  search: '<circle cx="11" cy="11" r="7.5"/><path d="m20.5 20.5-4.2-4.2"/>',
  skip: '<circle cx="12" cy="12" r="9.5"/><path d="m5.3 5.3 13.4 13.4"/>',
  chev: '<path d="m9 18 6-6-6-6"/>',
  briefcase: '<rect width="20" height="14" x="2" y="7" rx="2"/><path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2"/>',
};
const icon = (n, extra = '') => `<svg class="i" ${extra} viewBox="0 0 24 24">${ICONS[n] || ''}</svg>`;

// Posting age in days from free text ("2026-11-27", "3 days ago", "yesterday"…); null if unknown.
function ageDays(p) {
  p = String(p || '').toLowerCase().trim();
  if (!p) return null;
  const iso = p.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (iso) {
    const d = new Date(+iso[1], +iso[2] - 1, +iso[3]);
    const now = new Date(); now.setHours(0, 0, 0, 0);
    return Math.max(0, Math.round((now - d) / 864e5));
  }
  if (/just now|hour|minute|today|few/.test(p)) return 0;
  if (p.includes('yesterday')) return 1;
  const m = p.match(/(\d+)\s*\+?\s*(d\b|day|week|month)/);
  if (m) return +m[1] * ({ d: 1, day: 1, week: 7, month: 30 }[m[2]] || 1);
  return null;
}
function ageLabel(job) {
  const a = ageDays(job.posted_date);
  if (a === null) return null;
  if (a === 0) return 'Today';
  if (a === 1) return 'Yesterday';
  if (a < 7) return `${a}d ago`;
  if (a < 30) return `${Math.round(a / 7)}w ago`;
  return `${Math.round(a / 30)}mo ago`;
}
// "Delhi, Delhi, India" -> "Delhi"; "Gurugram, Haryana, India" -> "Gurugram, Haryana"
const shortLoc = l => {
  const parts = String(l || '').replace(/\s*\(.*?\)/g, '').split(',').map(p => p.trim())
    .filter(p => p && !/^india$/i.test(p));
  return parts.filter((p, i) => parts.findIndex(q => q.toLowerCase() === p.toLowerCase()) === i).join(', ');
};
const SOURCE_NAMES = { linkedin: 'LinkedIn', naukri: 'Naukri', instahyre: 'Instahyre', indeed: 'Indeed',
  glassdoor: 'Glassdoor', wellfound: 'Wellfound', cutshort: 'Cutshort' };
const sourceName = s => {
  const k = String(s || '').toLowerCase().replace(/^(www\.|in\.)/, '').replace(/\.(com|co\.in|io|in)$/, '');
  return SOURCE_NAMES[k] || k.replace(/^./, c => c.toUpperCase());
};
const isRemote = l => /remote|hybrid|anywhere|work from home|wfh/i.test(l || '');

const AVATAR_TONES = [
  ['#e8effd', '#1e4fbf', 'rgba(77,143,245,.16)', '#9cc0fa'],
  ['#e5f4ea', '#1a7f42', 'rgba(92,197,132,.15)', '#7fd6a0'],
  ['#fbeee6', '#a24a22', 'rgba(217,119,87,.17)', '#ecaa8f'],
  ['#f1eafb', '#6a3fc0', 'rgba(150,120,235,.17)', '#c2adf4'],
  ['#fbf1d9', '#8a5d06', 'rgba(226,181,79,.15)', '#e8c578'],
  ['#e4f3f4', '#1b6f78', 'rgba(70,180,190,.15)', '#86d2d9'],
];
function avatar(name, size) {
  const s = String(name || '?').trim();
  let h = 0; for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const t = AVATAR_TONES[h % AVATAR_TONES.length];
  const dark = document.documentElement.dataset.resolved === 'dark';
  const letters = (s.match(/[A-Za-z0-9]/g) || ['?']).slice(0, 1).join('').toUpperCase();
  const st = size ? `width:${size}px;height:${size}px;font-size:${Math.round(size * .4)}px;` : '';
  return `<div class="avatar" style="${st}background:${dark ? t[2] : t[0]};color:${dark ? t[3] : t[1]}" aria-hidden="true">${esc(letters)}</div>`;
}

function scoreTone(sc) { return sc >= 80 ? 'var(--good)' : sc >= THRESHOLD ? 'var(--accent)' : 'var(--warn)'; }
function ring(score, size = 52) {
  const sc = Math.max(0, Math.min(100, +score || 0));
  const r = 21, c = 2 * Math.PI * r;
  return `<div class="ring" style="width:${size}px;height:${size}px" title="Match score ${sc} of 100">
    <svg viewBox="0 0 52 52" style="width:${size}px;height:${size}px"><circle class="bg" cx="26" cy="26" r="${r}"/>
    <circle class="fg" cx="26" cy="26" r="${r}" stroke="${scoreTone(sc)}" stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - sc / 100)}"/></svg>
    <b>${esc(score ?? '–')}</b></div>`;
}
function verdictTag(v) {
  if (v === 'apply') return `<span class="tag good">${icon('check')}Apply</span>`;
  if (v === 'review') return `<span class="tag warn">${icon('eye')}Review</span>`;
  if (v === 'skip') return `<span class="tag">${icon('skip')}Skip</span>`;
  return '';
}
function infoTags(job, { full = false } = {}) {
  const out = [];
  if (job.location) out.push(`<span class="tag" title="${esc(job.location)}">${icon(isRemote(job.location) ? 'globe' : 'pin')}<span class="t">${esc(shortLoc(job.location) || job.location)}</span></span>`);
  const age = ageLabel(job);
  if (age) {
    const a = ageDays(job.posted_date);
    out.push(`<span class="tag ${a <= 2 ? 'accent' : ''}">${icon(a <= 2 ? 'zap' : 'clock')}${esc(age)}</span>`);
  }
  if (job.applicants_count != null) {
    const n = +job.applicants_count;
    out.push(`<span class="tag ${n > 100 ? 'bad' : n < 25 ? 'good' : ''}">${icon('users')}${n >= 200 ? '200+' : n} applicants</span>`);
  }
  if (job.source) out.push(`<span class="tag">${esc(sourceName(job.source))}</span>`);
  if (full && job.employment_type) out.push(`<span class="tag">${icon('briefcase')}${esc(job.employment_type)}</span>`);
  if (full && job.seniority_level) out.push(`<span class="tag">${esc(job.seniority_level)}</span>`);
  return out.join('');
}

/* ── tooltip ────────────────────────────────────────────── */
const tip = $('tip');
document.addEventListener('pointermove', e => {
  const t = e.target.closest?.('[data-tip]');
  if (!t) { tip.classList.remove('show'); return; }
  tip.innerHTML = t.dataset.tip;
  const w = tip.offsetWidth, h = tip.offsetHeight;
  let x = e.clientX + 14, y = e.clientY - h - 12;
  if (x + w > innerWidth - 8) x = e.clientX - w - 14;
  if (y < 8) y = e.clientY + 16;
  tip.style.left = x + 'px'; tip.style.top = y + 'px';
  tip.classList.add('show');
});
document.addEventListener('pointerleave', () => tip.classList.remove('show'));

/* ── toast ──────────────────────────────────────────────── */
function toast(msg, kind = 'ok') {
  const el = document.createElement('div');
  el.className = 'toast';
  el.innerHTML = `${icon(kind === 'ok' ? 'check' : 'warn', `class="i ${kind === 'ok' ? 'ok' : 'err'}"`)}<span>${esc(msg)}</span>`;
  $('toasts').appendChild(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 260); }, kind === 'ok' ? 2600 : 5000);
}

/* ── theme ──────────────────────────────────────────────── */
const darkMQ = matchMedia('(prefers-color-scheme: dark)');
function applyTheme(choice) {
  const root = document.documentElement;
  if (choice === 'light' || choice === 'dark') root.dataset.theme = choice; else delete root.dataset.theme;
  root.dataset.resolved = choice === 'system' || !choice ? (darkMQ.matches ? 'dark' : 'light') : choice;
  document.querySelectorAll('[data-theme-choice]').forEach(b =>
    b.setAttribute('aria-checked', String(b.dataset.themeChoice === (choice || 'system'))));
}
let themeChoice = store.get('theme') || 'system';
applyTheme(themeChoice);
darkMQ.addEventListener('change', () => { applyTheme(themeChoice); renderAll(); });

/* ── hero ───────────────────────────────────────────────── */
function greetingWord() {
  const h = new Date().getHours();
  return h < 5 ? 'Working late' : h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}
function fmtDateTime(d) {
  return d.toLocaleString(undefined, { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
}
function renderHero() {
  $('today').textContent = new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
  const name = S.profile.first_name;
  $('greeting').innerHTML = `${esc(greetingWord())}${name ? `, <em>${esc(name)}</em>` : ''}.`;

  const todo = S.jobs.filter(j => (j.status || 'none') === 'none');
  const ready = todo.filter(j => j.verdict === 'apply').length;
  const worth = todo.filter(j => j.verdict === 'review' && (j.score || 0) >= THRESHOLD).length;
  let lede;
  if (!S.loaded) lede = 'Loading your matches…';
  else if (!S.jobs.length) lede = 'No matches yet. Hit “Run hunt” and let’s get you hired.';
  else if (ready) lede = `<b>${plural(ready, 'role')} ${ready === 1 ? 'is' : 'are'} ready for you to apply to</b>${worth ? `, and ${worth} more worth a closer look` : ''}.`;
  else if (worth) lede = `Nothing marked <i>apply</i> right now, but <b>${plural(worth, 'strong match', 'strong matches')}</b> ${worth === 1 ? 'is' : 'are'} worth a look.`;
  else lede = 'You’re all caught up. Nice work.';
  $('lede').innerHTML = lede;

  const pills = [];
  const last = S.runs[0];
  if (last) pills.push(`<span class="pill">${icon('clock')}Last run ${esc(fmtDateTime(new Date(last.finished_at)))}</span>`);
  if (S.schedule.next_run) pills.push(`<span class="pill">${icon('calendar')}Next run ${esc(fmtDateTime(new Date(S.schedule.next_run)))}</span>`);
  if (last && last.cost_usd != null) {
    const tip = `<b>Last run cost</b><br>$${(+last.cost_usd).toFixed(2)} Claude · ${last.claude_calls ?? '?'} calls<br>${last.firecrawl_credits != null ? last.firecrawl_credits + ' Firecrawl credits' : 'Firecrawl credits n/a'}`;
    pills.push(`<span class="pill" data-tip="${esc(tip)}">${icon('receipt')}$${(+last.cost_usd).toFixed(2)} last run</span>`);
  }
  $('meta-row').innerHTML = pills.join('');
}

/* ── focus filters (KPI cards + chart bars) ──────────────── */
const sourceKey = j => j.source ? sourceName(j.source) : 'Unknown';
const KPI = {
  ready:   { label: 'Ready to apply', test: j => j.verdict === 'apply' && (j.status || 'none') === 'none', verdict: 'apply', status: 'todo' },
  strong:  { label: `Strong matches (${THRESHOLD}+)`, test: j => (j.score || 0) >= THRESHOLD, verdict: 'all', status: 'all' },
  fresh:   { label: 'Posted this week', test: j => { const a = ageDays(j.posted_date); return a !== null && a <= 7; }, verdict: 'all', status: 'all' },
  applied: { label: 'Applied', test: j => j.status === 'applied', verdict: 'all', status: 'applied' },
};
function focusMatch(f, j) {
  if (f.kind === 'kpi') return KPI[f.value].test(j);
  if (f.kind === 'score') { const sc = +j.score || 0; return sc >= f.value[0] && sc <= f.value[1]; }
  if (f.kind === 'source') return f.value.includes(sourceKey(j));
  return true;
}
const sameFocus = (a, b) => !!a && !!b && a.kind === b.kind && JSON.stringify(a.value) === JSON.stringify(b.value);
function setFocus(f, verdict = 'all', status = 'all') {
  if (sameFocus(S.focus, f)) { clearFocus(); return; }   // clicking the same thing again toggles it off
  const from = document.activeElement?.closest?.('[data-action]');
  const refocus = from && `[data-action="${from.dataset.action}"]` +
    (from.dataset.k ? `[data-k="${from.dataset.k}"]` : from.dataset.name ? `[data-name="${CSS.escape(from.dataset.name)}"]` : from.dataset.lo ? `[data-lo="${from.dataset.lo}"]` : '');
  S.focus = f; S.verdict = verdict; S.status = status;
  $('status-filter').value = status;
  renderAll();
  // Re-rendering replaced the clicked element; restore focus without jumping,
  // then scroll after this task so nothing cancels the smooth scroll.
  if (refocus) document.querySelector(refocus)?.focus({ preventScroll: true });
  setTimeout(() => {
    const top = $('matches-head').getBoundingClientRect().top + scrollY - 76;
    scrollTo({ top, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }, 0);
}
function clearFocus() {
  S.focus = null; S.verdict = 'all'; S.status = 'todo';
  $('status-filter').value = 'todo';
  renderAll();
}
// A KPI that is defined by the verdict/status controls stops being true once
// the user changes those controls by hand; the chart and other KPIs survive.
function dropFocusTiedToControls() {
  if (S.focus?.kind === 'kpi' && (S.focus.value === 'ready' || S.focus.value === 'applied')) S.focus = null;
}
function renderFocusRow() {
  $('focus-row').innerHTML = S.focus ? `<button class="focus-pill" data-action="clear-focus" aria-label="Clear filter: ${esc(S.focus.label)}">
    Showing: <b>${esc(S.focus.label)}</b><span class="x">${icon('x')}</span></button>` : '';
}

/* ── stats ──────────────────────────────────────────────── */
function renderStats() {
  const todo = S.jobs.filter(j => (j.status || 'none') === 'none');
  const ready = todo.filter(j => j.verdict === 'apply').length;
  const strong = S.jobs.filter(j => (j.score || 0) >= THRESHOLD).length;
  const fresh = S.jobs.filter(j => { const a = ageDays(j.posted_date); return a !== null && a <= 7; }).length;
  const applied = S.jobs.filter(j => j.status === 'applied').length;
  const tiles = [
    ['ready', 'send', 'tone-accent', 'Ready to apply', ready, ready ? 'Marked “apply”, not done yet' : 'Nothing waiting'],
    ['strong', 'target', 'tone-good', 'Strong matches', strong, `Scored ${THRESHOLD}+ of ${S.jobs.length}`],
    ['fresh', 'zap', 'tone-warn', 'Posted this week', fresh, 'Apply early, fewer applicants'],
    ['applied', 'check', 'tone-neutral', 'Applied', applied, applied ? 'Keep it going' : 'Mark jobs as you apply'],
  ];
  $('stats').innerHTML = tiles.map(([k, ic, tone, label, v, hint], i) => {
    const on = S.focus?.kind === 'kpi' && S.focus.value === k;
    return `<div class="card stat ${on ? 'active' : ''}" role="button" tabindex="0" aria-pressed="${on}"
      data-action="kpi" data-k="${k}" aria-label="${esc(label)}: ${v}. Show these jobs" style="animation:rise .4s ${i * 50}ms both">
      <div class="label"><span class="ic ${tone}">${icon(ic)}</span>${label}</div>
      <div class="value">${S.loaded ? v : '–'}</div>
      <div class="hint">${esc(hint)}</div>
      <span class="view">${on ? 'Showing' : 'View'}${icon('chev')}</span>
    </div>`;
  }).join('');
}

/* ── charts ─────────────────────────────────────────────── */
// Rounded-top bar from the baseline (4px data-end radius).
function barPath(x, y, w, h, r = 4) {
  if (h <= 0) return '';
  r = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

function renderScoreChart() {
  const el = $('chart-scores');
  const bins = [];
  for (let lo = 50; lo < 100; lo += 5) bins.push({ lo, hi: lo + 4, n: 0 });
  bins[bins.length - 1].hi = 100;
  let below = 0;
  for (const j of S.jobs) {
    const s = +j.score || 0;
    if (s < 50) { below++; continue; }
    const b = bins.find(b => s >= b.lo && s <= b.hi); if (b) b.n++;
  }
  while (bins.length > 4 && bins[0].n === 0 && bins[0].hi < THRESHOLD - 5) bins.shift();
  if (!S.jobs.length) { el.innerHTML = `<div class="empty" style="padding:30px 0"><p>No scores yet.</p></div>`; return; }

  const W = Math.max(280, el.clientWidth || 480), H = 168, padL = 4, padB = 24, padT = 18;
  const max = Math.max(1, ...bins.map(b => b.n));
  const plotH = H - padB - padT, slot = (W - padL) / bins.length, bw = Math.min(46, slot - 2 * Math.max(2, slot * .16));
  const tx = bins.findIndex(b => b.lo >= THRESHOLD);
  const threshX = padL + tx * slot;
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Histogram of match scores">`;
  svg += `<line class="grid" x1="0" x2="${W}" y1="${H - padB}" y2="${H - padB}"/>`;
  bins.forEach((b, i) => {
    const x = padL + i * slot + (slot - bw) / 2, h = (b.n / max) * plotH, y = padT + plotH - h;
    const strong = b.lo >= THRESHOLD;
    const on = S.focus?.kind === 'score' && S.focus.value[0] === b.lo;
    const dim = S.focus?.kind === 'score' && !on;
    const tipTxt = `<b>Score ${b.lo}–${b.hi}</b><br>${plural(b.n, 'job')}${strong ? ' · strong match' : ''}${b.n ? '<br>Click to show them' : ''}`;
    const act = b.n ? `data-action="score" data-lo="${b.lo}" data-hi="${b.hi}" role="button" tabindex="0" aria-label="Score ${b.lo} to ${b.hi}: ${plural(b.n, 'job')}"` : '';
    svg += `<g class="col ${on ? 'on' : ''} ${dim ? 'dim' : ''}" ${act} data-tip="${esc(tipTxt)}"><rect class="hit" x="${padL + i * slot}" y="0" width="${slot}" height="${H}"/>
      <path class="bar" d="${barPath(x, y, bw, h)}" fill="${strong ? 'var(--bar)' : 'var(--bar-dim)'}"/>
      ${b.n ? `<text class="val" x="${x + bw / 2}" y="${y - 6}" text-anchor="middle">${b.n}</text>` : ''}
      <text x="${x + bw / 2}" y="${H - 7}" text-anchor="middle">${b.lo}${b.hi === 100 ? '+' : ''}</text></g>`;
  });
  if (tx > 0) svg += `<line class="thresh" x1="${threshX}" x2="${threshX}" y1="4" y2="${H - padB}"/>
    <text x="${threshX + 6}" y="11" style="fill:var(--text-2);font-weight:500">${THRESHOLD} · worth applying →</text>`;
  svg += '</svg>';
  el.innerHTML = svg + (below ? `<div class="desc" style="margin:8px 0 0">${plural(below, 'job')} scored under 50.</div>` : '');
}

function renderSourceChart() {
  const counts = {};
  for (const j of S.jobs) { const k = j.source ? sourceName(j.source) : 'Unknown'; counts[k] = (counts[k] || 0) + 1; }
  const rows = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  const top = rows.slice(0, 6), rest = rows.slice(6).reduce((s, r) => s + r[1], 0);
  S.otherSources = rows.slice(6).map(r => r[0]);
  if (rest) top.push(['Other', rest]);
  if (!top.length) { $('chart-sources').innerHTML = `<div class="empty" style="padding:30px 0"><p>Nothing yet.</p></div>`; return; }
  const max = Math.max(...top.map(r => r[1])), total = S.jobs.length;
  $('chart-sources').innerHTML = top.map(([name, n]) => {
    const names = name === 'Other' ? S.otherSources : [name];
    const strong = S.jobs.filter(j => names.includes(sourceKey(j)) && (j.score || 0) >= THRESHOLD).length;
    const t = `<b>${esc(name)}</b><br>${plural(n, 'job')} · ${Math.round(n / total * 100)}%<br>${strong} strong match${strong === 1 ? '' : 'es'}<br>Click to show them`;
    const on = S.focus?.kind === 'source' && S.focus.label === `From ${name}`;
    const dim = S.focus?.kind === 'source' && !on;
    return `<div class="hbar ${on ? 'on' : ''} ${dim ? 'dim' : ''}" role="button" tabindex="0" aria-pressed="${on}"
      data-action="source" data-name="${esc(name)}" aria-label="${esc(name)}: ${plural(n, 'job')}" data-tip="${esc(t)}"><span class="name">${esc(name)}</span>
      <div class="rail"><div class="fill" style="width:${(n / max) * 100}%"></div></div><span class="num">${n}</span></div>`;
  }).join('');
}

function renderRunsChart() {
  const el = $('chart-runs');
  const runs = [...S.runs].reverse().slice(-12);
  if (!runs.length) { el.innerHTML = `<div class="empty" style="padding:30px 0"><p>No runs yet.</p></div>`; return; }
  const W = Math.max(280, el.clientWidth || 600), H = 190, padB = 26, padT = 18;
  const max = Math.max(1, ...runs.map(r => r.total || 0));
  const plotH = H - padB - padT, slot = W / runs.length, bw = Math.min(56, slot * .56);
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Scored jobs per run">`;
  for (let g = 1; g <= 2; g++) { const y = padT + plotH * (1 - g / 2); svg += `<line class="grid" x1="0" x2="${W}" y1="${y}" y2="${y}" stroke-dasharray="2 4"/>`; }
  svg += `<line class="grid" x1="0" x2="${W}" y1="${H - padB}" y2="${H - padB}"/>`;
  runs.forEach((r, i) => {
    const tot = r.total || 0, up = r.above_threshold || 0, lo = Math.max(0, tot - up);
    const x = i * slot + (slot - bw) / 2;
    const hUp = (up / max) * plotH, hLo = (lo / max) * plotH;
    const yUp = padT + plotH - hUp, yLo = yUp - hLo;
    const d = new Date(r.finished_at);
    const t = `<b>${esc(fmtDateTime(d))}</b><br>${up} strong · ${lo} below 70<br>$${(+r.cost_usd || 0).toFixed(2)}`;
    // Strong matches sit on the baseline; a 2px surface gap separates the segments.
    svg += `<g class="col" data-tip="${esc(t)}"><rect class="hit" x="${i * slot}" y="0" width="${slot}" height="${H}"/>
      ${hLo > 0 ? `<path class="bar" d="${barPath(x, yLo, bw, Math.max(0, hLo - 2))}" fill="var(--bar-dim)"/>` : ''}
      <path class="bar" d="${up ? (hLo > 0 ? `M${x},${yUp + hUp}V${yUp}H${x + bw}V${yUp + hUp}Z` : barPath(x, yUp, bw, hUp)) : ''}" fill="var(--bar)"/>
      <text class="val" x="${x + bw / 2}" y="${yLo - 6}" text-anchor="middle">${tot}</text>
      <text x="${x + bw / 2}" y="${H - 8}" text-anchor="middle">${esc(d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' }))}</text></g>`;
  });
  el.innerHTML = svg + '</svg>';
}

/* ── jobs ───────────────────────────────────────────────── */
function filteredJobs() {
  const q = S.q.trim().toLowerCase();
  let jobs = S.jobs.filter(j => S.verdict === 'all' || j.verdict === S.verdict);
  jobs = jobs.filter(j => {
    const st = j.status || 'none';
    return S.status === 'all' || (S.status === 'todo' ? st === 'none' : st === S.status);
  });
  if (S.focus) jobs = jobs.filter(j => focusMatch(S.focus, j));
  if (q) jobs = jobs.filter(j => [j.title, j.company, j.location, j.source, ...(j.match_reasons || [])]
    .some(v => String(v || '').toLowerCase().includes(q)));
  const age = j => { const a = ageDays(j.posted_date); return a === null ? 1e9 : a; };
  if (S.sort === 'score') jobs.sort((a, b) => (b.score || 0) - (a.score || 0));
  else if (S.sort === 'fresh') jobs.sort((a, b) => age(a) - age(b) || (b.score || 0) - (a.score || 0));
  else jobs.sort((a, b) => String(a.company || '').localeCompare(String(b.company || '')));
  return jobs;
}

function jobCard(job, i = 0) {
  const st = job.status || 'none';
  const preview = (job.match_reasons || [])[0];
  return `<div class="card job ${st === 'skipped' ? 'is-skipped' : ''}" role="button" tabindex="0" data-action="open" data-url="${esc(job.url)}" style="animation-delay:${Math.min(i, 12) * 25}ms">
    ${ring(job.score)}
    <div style="min-width:0">
      <h3 class="title">${esc(job.title || 'Untitled role')}</h3>
      <div class="company">${esc(job.company || 'Unknown company')}</div>
      ${preview ? `<div class="preview">${esc(preview)}</div>` : ''}
      <div class="tags">${verdictTag(job.verdict)}${infoTags(job)}</div>
    </div>
    <div class="job-actions">
      <div class="quick">
        <a class="btn sm icon ghost" href="${esc(job.url || '#')}" target="_blank" rel="noopener noreferrer" data-stop aria-label="Open posting" data-tip="Open posting">${icon('ext')}</a>
        <button class="btn sm ${st === 'applied' ? 'good-on' : ''}" data-action="status" data-set="applied" data-url="${esc(job.url)}" data-stop>
          ${icon('check')}${st === 'applied' ? 'Applied' : 'Mark applied'}</button>
      </div>
    </div>
  </div>`;
}

function renderVerdictChips() {
  const counts = { all: S.jobs.length, apply: 0, review: 0, skip: 0 };
  for (const j of S.jobs) if (counts[j.verdict] != null) counts[j.verdict]++;
  const chips = [['all', 'All'], ['apply', 'Apply'], ['review', 'Review']];
  if (counts.skip) chips.push(['skip', 'Skip']);
  $('verdict-chips').innerHTML = chips.map(([k, l]) =>
    `<button class="chip" data-action="verdict" data-v="${k}" aria-pressed="${S.verdict === k}">${l} <span class="n">${counts[k]}</span></button>`).join('');
}

function renderJobs() {
  renderVerdictChips();
  renderFocusRow();
  const list = $('jobs-list');
  if (!S.loaded) { list.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div>'; return; }
  const jobs = filteredJobs();
  $('jobs-sub').textContent = S.jobs.length ? `${jobs.length} of ${S.jobs.length} shown` : '';
  if (!S.jobs.length) {
    list.innerHTML = emptyState('briefcase', 'No matches yet', 'Hit “Run hunt” and your matches will show up here.'); return;
  }
  if (!jobs.length) {
    list.innerHTML = S.focus && !S.q
      ? emptyState('inbox', `No jobs in “${S.focus.label}”`, 'Clear the filter above to see everything.')
      : emptyState('search', 'Nothing matches these filters', S.status === 'todo' ? 'You may have handled them all. Try “All statuses”.' : 'Try a different search or filter.');
    return;
  }
  list.innerHTML = jobs.map(jobCard).join('');
}

function emptyState(ic, title, body) {
  return `<div class="empty"><div class="em-ic">${icon(ic)}</div><h4>${esc(title)}</h4><p>${esc(body)}</p></div>`;
}

/* ── leads ──────────────────────────────────────────────── */
function renderLeads() {
  const all = S.leads;
  const leads = all.filter(l => !S.hideReviewed || !l.status || l.status === 'none')
    .sort((a, b) => String(b.first_seen || '').localeCompare(String(a.first_seen || '')));
  $('leads-hide').setAttribute('aria-pressed', String(S.hideReviewed));
  $('leads-sub').textContent = all.length ? `${leads.length} of ${all.length} shown` : '';
  const el = $('leads-list');
  if (!leads.length) {
    el.innerHTML = all.length ? emptyState('check', 'All leads reviewed', 'Turn off “Hide reviewed” to see them again.')
      : emptyState('inbox', 'No leads yet', 'Postings from sources we can’t scrape, like LinkedIn, appear here.');
    return;
  }
  el.innerHTML = leads.map((l, i) => {
    const st = l.status || 'none';
    return `<div class="card job ${st === 'skipped' ? 'is-skipped' : ''}" style="cursor:default;animation-delay:${Math.min(i, 12) * 25}ms">
      ${avatar(l.company || l.title)}
      <div style="min-width:0">
        <h3 class="title">${esc(l.title || 'Untitled')}</h3>
        <div class="company">${esc(l.company || '')}</div>
        ${l.description ? `<div class="preview" style="-webkit-line-clamp:2">${esc(l.description)}</div>` : ''}
        <div class="tags">${infoTags(l)}${l.first_seen ? `<span class="tag">${icon('calendar')}Seen ${esc(l.first_seen)}</span>` : ''}</div>
      </div>
      <div class="job-actions"><div class="quick">
        <a class="btn sm" href="${esc(l.url || '#')}" target="_blank" rel="noopener noreferrer">${icon('ext')}Open</a>
        <button class="btn sm ${st === 'applied' ? 'good-on' : ''}" data-action="status" data-set="applied" data-url="${esc(l.url)}">${icon('check')}${st === 'applied' ? 'Applied' : 'Applied'}</button>
        <button class="btn sm ${st === 'skipped' ? 'muted-on' : ''}" data-action="status" data-set="skipped" data-url="${esc(l.url)}">${icon('skip')}Skip</button>
      </div></div>
    </div>`;
  }).join('');
}

/* ── history ────────────────────────────────────────────── */
function renderHistory() {
  const viewing = !!S.viewingRun;
  $('history-overview').hidden = viewing;
  $('history-run').hidden = !viewing;
  if (viewing) {
    const r = S.viewingRun;
    $('run-title').textContent = `Run of ${fmtDateTime(new Date(r.finished_at))}`;
    $('run-meta').textContent = `${r.total ?? 0} jobs · ${r.above_threshold ?? 0} strong · $${(+r.cost_usd || 0).toFixed(2)}`;
    const jobs = [...S.runJobs].sort((a, b) => (b.score || 0) - (a.score || 0));
    $('run-jobs').innerHTML = jobs.length ? jobs.map(jobCard).join('') : emptyState('inbox', 'No jobs in this run', 'Nothing cleared the bar that time.');
    return;
  }
  renderRunsChart();
  $('runs-sub').textContent = S.runs.length ? plural(S.runs.length, 'run') : '';
  if (!S.runs.length) { $('runs-list').innerHTML = emptyState('calendar', 'No runs yet', 'Your weekly runs will be listed here.'); return; }
  $('runs-list').innerHTML = S.runs.map((r, i) => {
    const d = new Date(r.finished_at), open = !!r.run_id;
    return `<div class="card run ${open ? 'openable' : ''}" ${open ? `role="button" tabindex="0" data-action="open-run" data-run="${esc(r.run_id)}"` : ''} style="animation-delay:${i * 30}ms">
      <div class="cal"><span class="m">${esc(d.toLocaleDateString(undefined, { month: 'short' }))}</span><span class="d">${d.getDate()}</span></div>
      <div><div class="big">${esc(d.toLocaleDateString(undefined, { weekday: 'long' }))}, ${esc(d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }))}</div>
        <div class="small">${open ? 'View this run’s jobs' : 'Job list not archived for this run'}</div></div>
      <div class="nums">
        <div><b>${r.total ?? 0}</b><span>scored</span></div>
        <div><b>${r.above_threshold ?? 0}</b><span>strong</span></div>
        <div><b>$${(+r.cost_usd || 0).toFixed(2)}</b><span>cost</span></div>
      </div>
      <span style="color:var(--muted)">${open ? '<svg class="i" viewBox="0 0 24 24"><path d="m9 18 6-6-6-6"/></svg>' : ''}</span>
    </div>`;
  }).join('');
}

async function openRun(id) {
  try {
    const res = await fetch(`/api/runs/${encodeURIComponent(id)}`);
    if (!res.ok) throw new Error();
    S.runJobs = await res.json();
    S.viewingRun = S.runs.find(r => r.run_id === id) || null;
    renderHistory(); scrollTo({ top: 0, behavior: 'smooth' });
  } catch { toast('That run’s job list is no longer available.', 'err'); }
}

/* ── drawer ─────────────────────────────────────────────── */
function findJob(url) {
  return S.jobs.find(j => j.url === url) || S.runJobs.find(j => j.url === url);
}
function openDrawer(url) {
  const job = findJob(url);
  if (!job) return;
  S.drawerUrl = url;
  renderDrawer(job);
  $('overlay').classList.add('open');
  const d = $('drawer'); d.classList.add('open'); d.setAttribute('aria-hidden', 'false');
  document.body.style.overflow = 'hidden';
  setTimeout(() => d.querySelector('[data-action="close-drawer"]')?.focus(), 50);
  loadLetter(job);
}
function closeDrawer() {
  S.drawerUrl = null;
  $('overlay').classList.remove('open');
  const d = $('drawer'); d.classList.remove('open'); d.setAttribute('aria-hidden', 'true');
  document.body.style.overflow = '';
}
function renderDrawer(job) {
  const st = job.status || 'none';
  const list = (items, tone, ic) => (items || []).map(t =>
    `<li><span class="b ${tone}">${icon(ic)}</span><span>${esc(t)}</span></li>`).join('');
  $('drawer').innerHTML = `
    <div class="drawer-head">
      <div class="drawer-top">
        ${avatar(job.company, 48)}
        <div style="flex:1;min-width:0">
          <h2 id="d-title">${esc(job.title || 'Untitled role')}</h2>
          <div class="company">${esc(job.company || '')}</div>
        </div>
        ${ring(job.score, 56)}
        <button class="btn icon ghost" data-action="close-drawer" aria-label="Close">${icon('x')}</button>
      </div>
      <div class="tags" style="margin-top:14px">${verdictTag(job.verdict)}${infoTags(job, { full: true })}</div>
      <div class="drawer-actions">
        <a class="btn primary" href="${esc(job.url || '#')}" target="_blank" rel="noopener noreferrer">${icon('ext')}Open posting</a>
        <button class="btn ${st === 'applied' ? 'good-on' : ''}" data-action="status" data-set="applied" data-url="${esc(job.url)}">${icon('check')}${st === 'applied' ? 'Applied' : 'Mark applied'}</button>
        <button class="btn ${st === 'skipped' ? 'muted-on' : ''}" data-action="status" data-set="skipped" data-url="${esc(job.url)}">${icon('skip')}${st === 'skipped' ? 'Skipped' : 'Skip'}</button>
      </div>
    </div>
    <div class="drawer-body">
      ${job.suggested_angle ? `<div class="block"><h4>How to pitch it</h4>
        <div class="callout">${icon('bulb')}<span>${esc(job.suggested_angle)}</span></div></div>` : ''}
      ${(job.match_reasons || []).length ? `<div class="block"><h4>Why it fits</h4>
        <ul class="checklist">${list(job.match_reasons, 'tone-good', 'check')}</ul></div>` : ''}
      ${(job.red_flags || []).length ? `<div class="block"><h4>Watch out for</h4>
        <ul class="checklist">${list(job.red_flags, 'tone-warn', 'warn')}</ul></div>` : ''}
      <div class="block"><h4><span class="grow">Cover letter</span>
        <button class="btn sm ghost" id="copy-letter" data-action="copy-letter" hidden>${icon('copy')}Copy</button></h4>
        <div class="letter muted" id="letter">Loading…</div></div>
    </div>`;
}
async function loadLetter(job) {
  const el = $('letter'), btn = $('copy-letter');
  try {
    const res = await fetch(`/api/cover-letter?company=${encodeURIComponent(job.company || '')}&title=${encodeURIComponent(job.title || '')}`);
    if (S.drawerUrl !== job.url) return;
    if (res.ok) {
      el.textContent = (await res.json()).content; el.classList.remove('muted'); btn.hidden = false;
    } else {
      el.textContent = job.verdict === 'apply' ? 'No cover letter was saved for this job.' : 'Cover letters are written only for jobs marked “apply”.';
    }
  } catch { el.textContent = 'Couldn’t load the cover letter.'; }
}

/* ── status ─────────────────────────────────────────────── */
async function setStatus(url, want) {
  const item = findJob(url) || S.leads.find(l => l.url === url);
  const current = item?.status || 'none';
  const next = current === want ? 'none' : want;   // clicking again undoes it
  try {
    const res = await fetch('/api/status', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, status: next }),
    });
    if (!res.ok) throw new Error();
    for (const it of [...S.jobs, ...S.leads, ...S.runJobs]) if (it.url === url) it.status = next;
    if (next === 'applied') toast('Marked as applied. Good luck!');
    else if (next === 'skipped') toast('Skipped. It’s hidden from “To do”.');
    renderAll();
    if (S.drawerUrl === url) { const j = findJob(url); const letter = $('letter')?.outerHTML; const copyHidden = $('copy-letter')?.hidden; renderDrawer(j); if (letter) { $('letter').outerHTML = letter; $('copy-letter').hidden = copyHidden; } }
  } catch { toast('Couldn’t save that. Is the server still running?', 'err'); }
}

/* ── run agent ──────────────────────────────────────────── */
let runTimer = null;
function setStep(n, state) {
  const el = $(`step-${n}`); if (!el) return;
  el.className = 'step ' + (state || '');
  el.querySelector('.dot').innerHTML = state === 'done' ? icon('check') : state === 'error' ? icon('x') : '';
  const done = [1, 2, 3, 4].filter(i => $(`step-${i}`).classList.contains('done')).length;
  const running = [1, 2, 3, 4].some(i => $(`step-${i}`).classList.contains('running'));
  $('run-bar').style.width = `${Math.min(100, (done + (running ? .45 : 0)) * 25)}%`;
}
function runAgent() {
  const btn = $('run-btn');
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner" style="width:14px;height:14px"></span><span class="hide-sm">Hunting…</span>`;
  $('run-card').classList.add('show');
  for (let i = 1; i <= 4; i++) setStep(i, '');
  const t0 = Date.now();
  clearInterval(runTimer);
  runTimer = setInterval(() => {
    const s = Math.floor((Date.now() - t0) / 1000);
    $('run-elapsed').textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  }, 1000);

  const es = new EventSource('/api/run');
  const finish = () => {
    es.close(); clearInterval(runTimer);
    btn.disabled = false;
    btn.innerHTML = `<svg class="i" viewBox="0 0 24 24"><path d="M21 12a9 9 0 0 1-15.5 6.2L3 15.8"/><path d="M3 21v-5.2h5.2"/><path d="M3 12a9 9 0 0 1 15.5-6.2L21 8.2"/><path d="M21 3v5.2h-5.2"/></svg><span class="hide-sm">Run hunt</span>`;
  };
  es.onmessage = ({ data }) => {
    const ev = JSON.parse(data);
    if (ev.step === 'busy') { finish(); $('run-card').classList.remove('show'); toast('A run is already in progress.', 'err'); return; }
    if (ev.step === 'error') {
      finish();
      for (let i = 1; i <= 4; i++) if ($(`step-${i}`).classList.contains('running')) setStep(i, 'error');
      toast(`Run failed: ${ev.message}`, 'err');
      return;
    }
    if (ev.step === 'complete') {
      finish();
      for (let i = 1; i <= 4; i++) setStep(i, 'done');
      setTimeout(() => $('run-card').classList.remove('show'), 1600);
      toast(`Done: ${ev.above_threshold} strong matches out of ${ev.total}.`);
      loadAll();
      return;
    }
    if (typeof ev.step === 'number') setStep(ev.step, ev.status === 'running' ? 'running' : 'done');
  };
  es.onerror = () => { finish(); $('run-card').classList.remove('show'); toast('Lost connection to the server.', 'err'); };
}

/* ── stop server ────────────────────────────────────────── */
async function stopServer() {
  try {
    const res = await fetch('/api/shutdown', { method: 'POST', headers: { 'X-Requested-With': 'job-agent-ui' } });
    if (!res.ok) { const e = await res.json().catch(() => ({})); toast(e.detail || 'Couldn’t stop the server.', 'err'); return; }
  } catch (e) { /* the connection can drop as the server exits */ }
  document.body.innerHTML = `<div class="stopped"><div>
    <img class="brand-mark" src="/icon.svg" alt="" style="width:56px;height:56px;border-radius:16px;margin:0 auto">
    <h1>See you next week.</h1><p>The dashboard is off. Open this link again any time and it starts back up.</p></div></div>`;
}

/* ── tabs ───────────────────────────────────────────────── */
function setTab(tab) {
  S.tab = tab;
  document.querySelectorAll('[data-action="tab"]').forEach(b => b.setAttribute('aria-selected', String(b.dataset.tab === tab)));
  for (const t of ['jobs', 'leads', 'history']) $(`view-${t}`).hidden = t !== tab;
  if (tab === 'history') { S.viewingRun = null; }
  renderAll();
}

function renderCounts() {
  $('count-jobs').textContent = S.loaded ? S.jobs.length : '';
  $('count-leads').textContent = S.loaded ? S.leads.filter(l => !l.status || l.status === 'none').length : '';
  $('count-history').textContent = S.loaded ? S.runs.length : '';
}

function renderAll() {
  renderHero(); renderCounts();
  if (S.tab === 'jobs') { renderStats(); renderScoreChart(); renderSourceChart(); renderJobs(); }
  else if (S.tab === 'leads') renderLeads();
  else renderHistory();
}

/* ── events ─────────────────────────────────────────────── */
document.addEventListener('click', e => {
  const menu = $('menu');
  if (!e.target.closest('.menu-wrap')) menu.classList.remove('open');
  const a = e.target.closest('[data-action]');
  if (!a) return;
  // Buttons inside a clickable card shouldn't also open the card.
  if (a.dataset.action === 'open' && e.target.closest('[data-stop]')) {
    const inner = e.target.closest('[data-stop]');
    if (inner.dataset.action) handle(inner, e);
    return;
  }
  handle(a, e);
});
function handle(a, e) {
  const act = a.dataset.action;
  if (act === 'tab') setTab(a.dataset.tab);
  else if (act === 'run') runAgent();
  else if (act === 'menu') { const m = $('menu'); m.classList.toggle('open'); a.setAttribute('aria-expanded', String(m.classList.contains('open'))); }
  else if (act === 'theme') { themeChoice = a.dataset.themeChoice; store.set('theme', themeChoice); applyTheme(themeChoice); renderAll(); if (S.drawerUrl) { const j = findJob(S.drawerUrl); renderDrawer(j); loadLetter(j); } }
  else if (act === 'stop') { $('menu').classList.remove('open'); $('stop-dialog').showModal(); }
  else if (act === 'stop-cancel') $('stop-dialog').close();
  else if (act === 'stop-confirm') { $('stop-dialog').close(); stopServer(); }
  else if (act === 'verdict') { S.verdict = a.dataset.v; dropFocusTiedToControls(); renderAll(); }
  else if (act === 'kpi') { const k = KPI[a.dataset.k]; setFocus({ kind: 'kpi', value: a.dataset.k, label: k.label }, k.verdict, k.status); }
  else if (act === 'score') { const lo = +a.dataset.lo, hi = +a.dataset.hi; setFocus({ kind: 'score', value: [lo, hi], label: `Score ${lo}–${hi}` }); }
  else if (act === 'source') { const n = a.dataset.name; setFocus({ kind: 'source', value: n === 'Other' ? [...S.otherSources] : [n], label: `From ${n}` }); }
  else if (act === 'clear-focus') clearFocus();
  else if (act === 'open') openDrawer(a.dataset.url);
  else if (act === 'close-drawer') closeDrawer();
  else if (act === 'status') { e.preventDefault(); setStatus(a.dataset.url, a.dataset.set); }
  else if (act === 'leads-hide') { S.hideReviewed = !S.hideReviewed; renderLeads(); }
  else if (act === 'open-run') openRun(a.dataset.run);
  else if (act === 'close-run') { S.viewingRun = null; S.runJobs = []; renderHistory(); }
  else if (act === 'copy-letter') {
    navigator.clipboard.writeText($('letter').textContent).then(() => toast('Cover letter copied.'), () => toast('Couldn’t copy. Select the text instead.', 'err'));
  }
}
document.addEventListener('keydown', e => {
  const a = e.target.closest?.('[role="button"][data-action]');
  if (a && (e.key === 'Enter' || e.key === ' ') && e.target === a) { e.preventDefault(); handle(a, e); }
  if (e.key === 'Escape') { if (S.drawerUrl) closeDrawer(); $('menu').classList.remove('open'); }
  if (e.key === '/' && !/input|textarea|select/i.test(document.activeElement.tagName) && S.tab === 'jobs') { e.preventDefault(); $('q').focus(); }
});
$('q').addEventListener('input', e => { S.q = e.target.value; renderJobs(); });
$('status-filter').addEventListener('change', e => { S.status = e.target.value; dropFocusTiedToControls(); renderAll(); });
$('sort').addEventListener('change', e => { S.sort = e.target.value; renderJobs(); });
let resizeT; addEventListener('resize', () => { clearTimeout(resizeT); resizeT = setTimeout(renderAll, 150); });

/* ── data ───────────────────────────────────────────────── */
const getJSON = (u, fallback) => fetch(u).then(r => r.ok ? r.json() : fallback).catch(() => fallback);
async function loadAll() {
  const [jobs, leads, runs, profile, schedule] = await Promise.all([
    getJSON('/api/jobs', []), getJSON('/api/leads', []), getJSON('/api/run-stats?limit=50', []),
    getJSON('/api/profile', {}), getJSON('/api/schedule', {}),
  ]);
  Object.assign(S, { jobs, leads, runs, profile, schedule, loaded: true });
  renderAll();
  setTimeout(() => document.body.classList.add('settled'), 1200);
}

renderAll();
loadAll();
