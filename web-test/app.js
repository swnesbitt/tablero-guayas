'use strict';
const CK = (typeof CARTO_KEY === 'string') ? CARTO_KEY : '';
const GLYPHS = new URL('assets/fonts/', document.baseURI).href + '{fontstack}/{range}.pbf';
const $ = (id) => document.getElementById(id);
const help = (k) => `<button class="help" data-help="${k}" aria-label="?" aria-expanded="false">?</button>`;
const PROD_HELP = { p50: 'p50', p90: 'p90map', pe025: 'prob', pe050: 'prob', pe100: 'prob', nb025: 'nbprob', nb050: 'nbprob', nb100: 'nbprob', w50: 'wind', wsoil: 'wsoil', flow: 'flow', rstat: 'rstat', fprob: 'fprob', gflow: 'ggflow', pct: 'pct', rp: 'rp' };
function openHelp(btn) {
  const pop = $('pop'), k = btn.dataset.help, h = HELP[k];
  document.querySelectorAll('.help[aria-expanded="true"]').forEach((b) => b.setAttribute('aria-expanded', 'false'));
  if (!h || (!pop.hidden && pop.dataset.k === k && pop.dataset.src === String(btn.getBoundingClientRect().top))) { pop.hidden = true; pop.dataset.k = ''; return; }
  pop.textContent = h[S.lang] || h.en; pop.dataset.k = k; pop.dataset.src = String(btn.getBoundingClientRect().top);
  pop.hidden = false; btn.setAttribute('aria-expanded', 'true');
  const r = btn.getBoundingClientRect(), pw = pop.offsetWidth, ph = pop.offsetHeight;
  let x = Math.min(Math.max(12, r.left + r.width / 2 - pw / 2), innerWidth - pw - 12);
  let y = r.bottom + 6; if (y + ph > innerHeight - 8) y = Math.max(8, r.top - ph - 6);
  pop.style.left = x + 'px'; pop.style.top = y + 'px';
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('.help');
  if (b) { e.preventDefault(); e.stopPropagation(); openHelp(b); return; }
  if (!e.target.closest('#pop')) { $('pop').hidden = true; $('pop').dataset.k = ''; }
}, true);
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') $('pop').hidden = true; });
addEventListener('scroll', () => { $('pop').hidden = true; }, true);
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

const S = { rmodel: 'rri', lang: 'es', period: 0, prod: 'p50', cycle: null, meta: null, fields: null, rivers: null,
  geo: null, riverGeo: null, blocks: {}, sel: null, canton: null, map: null, marker: null,
  rri: null, rriGeo: null,     // TEST: WRF-RRI Hydro rivers (scripts/rri_rivers.py → rri/)
  wh: null, whGeo: null };     // TEST: WRF-Hydro, experimental (wrfhydro/ops/products.py → wrfh/)

/* ---------------------------------------------------------------- palettes */
const RAIN = { levels: [1, 2.5, 5, 10, 15, 20, 25, 50, 100],
  colors: ['#e3f0fb', '#c6dff5', '#9ec9ec', '#6fabdf', '#4a8fd1', '#2f74bf', '#f5d327', '#f08a1c', '#d7261e'] };
const PROB = { levels: [10, 20, 30, 40, 50, 60, 70, 80, 90, 100],
  colors: ['#efe9f6', '#ddd1ec', '#c7b5e0', '#b099d3', '#9a7dc6', '#8462b8', '#6e48a8', '#583194', '#431d7c', '#2f0e62'] };
/* WRF soil moisture, % of saturation: one hue (OKLab h 179°), lightness 0.96 -> 0.37 monotonic */
const SOIL = { levels: [0, 20, 40, 60, 80, 90], colors: ['#e8f4f1', '#bfe3da', '#84c8b9', '#47a594', '#1f7b6c', '#0b4a40'],
  labels: ['< 20', '20–40', '40–60', '60–80', '80–90', '≥ 90'] };
const WIND = { levels: [4, 6, 8, 10, 12, 15, 18, 22],
  colors: ['#e0f3f0', '#b2e0d6', '#7cc8b8', '#4aa99a', '#2a8a8a', '#26667f', '#3b4a8a', '#5b2f87'] };
const FLOW = { levels: [1, 5, 20, 50, 100, 300, 1000, 3000],
  colors: ['#edf8b1', '#c7e9b4', '#7fcdbb', '#41b6c4', '#1d91c0', '#225ea8', '#253494', '#081d58'] };   // YlGnBu (2026-11-29: more contrast)
const GYOR = ['#3a9a4a', '#f5d327', '#f08a1c', '#d7261e'];
const PCT = { levels: [0, 75, 90, 99], colors: GYOR, labels: ['< P75', 'P75–90', 'P90–99', '≥ P99'] };
const RPC = { levels: [0, 1, 2, 3], colors: GYOR, labels: ['< 2', '2–5', '5–10', '≥ 10'] };
const rpColor = (c) => GYOR[c <= 0 ? 0 : c === 1 ? 1 : c === 2 ? 2 : 3];      /* c = classes passed: 1 = 2 yr, 2 = 5 yr, 3+ = 10 yr+ */

const PRODUCTS = [
  { grp: 'Rain', items: [['p50', 'Median'], ['p90', 'P90']] },
  { grp: 'Likelihood', items: [['pe025', '≥ 25 mm'], ['pe050', '≥ 50 mm'], ['pe100', '≥ 100 mm']] },
  // 2026-11-29 (Steve): 'Likelihood within 12 km' (nb025/050/100) removed from the tablero
  { grp: 'Wind', items: [['w50', 'Max 10 m wind']] },
  { grp: 'Soil (WRF model)', items: [['wsoil', 'Soil moisture']] },
  // TEST (Steve, 2026-11-28 "Simplify ... WRF-hydro rivers, RRI inundation"): one group; rivers from WRF-Hydro, inundation from
  // WRF-RRI Hydro.  The WRF-RRI Hydro river views (flow, rstat) are no longer buttons; old links map to hflow / hstat.
  // 2026-11-29 (Steve): WRF-Hydro is no longer a separate map product; the river views are WRF-RRI Hydro and WRF-Hydro appears
  // only as a thin grey median line on the WRF-RRI Hydro hydrographs.  Old hflow/hstat links map to flow/rstat.
  { grp: 'Rivers and inundation (WRF)', items: [['flow', 'Streamflow'], ['rstat', 'River status'], ['fprob', 'Inundation']] },
  // TEST: GEOGLOWS as its own panel (Steve, 2026-11-26): never drawn on the WRF-RRI Hydro map
  { grp: 'GEOGLOWS (provisional, global model)', items: [['gflow', 'Streamflow'], ['pct', 'Percentile'], ['rp', 'Return period']] },
  // TEST (Steve, 2026-11-28): WRF-Hydro, experimental, complementary to WRF-RRI Hydro (not coupled to it)
];
const isRRI = (p) => p === 'flow' || p === 'rstat' || p === 'fprob';
const isGG = (p) => p === 'gflow' || p === 'pct' || p === 'rp';
const isWH = (p) => p === 'hflow' || p === 'hstat';
const isRiver = (p) => isRRI(p) || isGG(p) || isWH(p);
/* WRF-RRI Hydro river status vs the past 30 days of hourly analyzed flow (scripts/rri_rivers.py): 0 at or below its p90, 3 above
 * the p90 but not the max, 1 above the max, 2 tidal reach (25-h mean, no comparison), -1 no WRF-RRI Hydro value in the period
 * (the WRF-RRI Hydro forecast ends before the WRF one).  Green/orange/red pass validate_palette.js in light mode (CVD ΔE ≥ 9.6). */
const RST = { ok: '#1f8a70', p90: '#FF5F05', max: '#C8102E', tidal: '#7d7d7d', none: '#cfcfc8' };   // tidal neutral gray (2026-11-29), not a flow blue
const TIDE = { base: '#e8e8e2', dash: '#3a3a3a', sw: 'repeating-linear-gradient(90deg,#3a3a3a 0 3px,#e8e8e2 3px 6px)' };   // tidal hatching (2026-11-29)
const RSTC = { 0: RST.ok, 3: RST.p90, 1: RST.max, 2: RST.tidal };
const RST_KEYS = [[RST.ok, 'at or below 30-day p90'], [RST.p90, 'above 30-day p90'], [RST.max, 'above 30-day max'], [RST.tidal, 'tidal (25-h mean)'], [RST.none, 'no WRF-RRI Hydro value']];
const rpCls = (T) => T == null ? -1 : T < 2 ? 0 : T < 5 ? 1 : T < 10 ? 2 : 3;     /* La Capilla gauge return period */
const isProb = (p) => p.startsWith('pe') || p.startsWith('nb');

function classColor(pal, v) {
  let c = null;
  for (let i = 0; i < pal.levels.length; i++) if (v >= pal.levels[i]) c = pal.colors[i];
  return c;
}
function hex(c) { const n = parseInt(c.slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255]; }

/* ---------------------------------------------------------------- data */
async function getBytes(url) {
  const r = await fetch(url, { cache: 'no-cache' });
  if (!r.ok) throw new Error(url + ' ' + r.status);
  const b = new Uint8Array(await r.arrayBuffer());
  if (b[0] === 0x1f && b[1] === 0x8b) {
    const s = new Blob([b]).stream().pipeThrough(new DecompressionStream('gzip'));
    return new Uint8Array(await new Response(s).arrayBuffer());
  }
  return b;
}
const getJSON = async (url) => JSON.parse(new TextDecoder().decode(await getBytes(url)));
const u16 = (b) => new Uint16Array(b.buffer, b.byteOffset, b.byteLength / 2);

async function loadCycle(c) {
  S.cycle = c;
  const base = `data/${c}/`;
  const [meta, fb] = await Promise.all([getJSON(base + 'meta.json'), getBytes(base + 'fields.bin.gz')]);
  S.meta = meta; S.fields = u16(fb); S.blocks = {};
  const nm = document.getElementById('nmem'); if (nm) nm.textContent = meta.members.length;
  S.rivers = meta.rivers ? await getJSON(base + 'rivers.json').catch(() => null) : null;
  // WRF soil moisture (scripts/soil_fields.py → soil/): uint8 (slots, p10/p50/p90, ny, nx), 255 = not land soil
  [S.soil, S.soilB] = await Promise.all([getJSON(`soil/${c}.json`).catch(() => null), getBytes(`soil/${c}.bin.gz`).catch(() => null)]);
  if (!S.soil || !S.soilB || S.soilB.length !== S.soil.shape.reduce((a, b) => a * b, 1)) { S.soil = null; S.soilB = null; }
  S.rri = await getJSON(`rri/${c}.json`).catch(() => null);           // TEST: WRF-RRI Hydro rivers for this WRF cycle (or a fallback cycle)
  if (S.rri && !S.rriGeo) S.rriGeo = await getJSON('rri/static/reaches.json').catch(() => null);
  if (!S.rriGeo) S.rri = null;
  S.wh = null;     // 2026-11-29 (Steve): WRF-Hydro is off the tablero (it stays in the restricted /hidro/ viewer)
  if (S.wh && !(S.wh.points && S.wh.points.length)) S.wh = null;
  if (S.wh && S.wh.reaches && !S.whGeo) S.whGeo = await getJSON('wrfh/static/reaches.json').catch(() => null);
  S.whBin = null;                                                     // per-reach series, fetched when a reach is opened
  S.cser = await getJSON(base + 'cantons.json').catch(() => null);      // canton-mean series (newer cycles only)
  // TEST: the briefing rewritten with the new prompts (scripts/briefing_test.py), when one exists for this cycle
  S.brief = await getJSON(`briefing-test/${c}.json`).catch(() => null);
  mergeRivers(); mergeRRI(); mergeWH();
}

function fieldIndex(name, k) {
  return S.meta.fields.findIndex((f) => f[0] === name && f[1] === k);
}
function fieldAt(name, k, j, i) {
  const g = S.meta.grid, f = fieldIndex(name, k);
  return S.fields[f * g.ny * g.nx + j * g.nx + i] / S.meta.fields[f][2];
}

const mercY = (lat) => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360));
function cellOf(lng, lat) {
  const g = S.meta.grid;
  const i = Math.round((lng - g.lon0) / (g.lon1 - g.lon0) * (g.nx - 1));
  const j = Math.round((mercY(lat) - mercY(g.lat0)) / (mercY(g.lat1) - mercY(g.lat0)) * (g.ny - 1));
  return (i < 0 || j < 0 || i >= g.nx || j >= g.ny) ? null : { i, j };
}

async function pointSeries(j, i) {
  const g = S.meta.grid, B = g.blk, by = Math.floor(j / B), bx = Math.floor(i / B);
  const key = by + '_' + bx;
  if (!S.blocks[key]) S.blocks[key] = getBytes(`data/${S.cycle}/pt_${key}.bin.gz`).then(u16);
  const a = await S.blocks[key];
  const w = Math.min(B, g.nx - bx * B), yy = j - by * B, xx = i - bx * B;
  const NT = S.meta.nh;
  const off = (yy * w + xx) * 9 * NT;
  const out = {};
  S.meta.series.forEach((n, s) => {
    out[n] = Array.from(a.subarray(off + s * NT, off + (s + 1) * NT), (v) => v / 10);
  });
  return out;
}

/* ---------------------------------------------------------------- time */
const fmt = (opts) => new Intl.DateTimeFormat(S.lang === 'es' ? 'es-EC' : 'en-US', Object.assign({ timeZone: 'UTC', hour12: false }, opts));
const localDate = (s) => new Date(s + ':00Z');                     // naive local strings, formatted as UTC
function initLocal() { return new Date(Date.parse(S.meta.init) + S.meta.tz_h * 3600e3); }
function hourLocal(h) { return new Date(initLocal().getTime() + h * 3600e3); }
function periodName(k) {
  const p = S.meta.periods[k], n = p.hours != null ? p.hours : p.h1 - p.h0;
  if (k === 3) return t('Total {n} h', { n });
  if (k > 3) {                                              // 12-hour window, e.g. "mié 05–17"
    const d = localDate(p.start_local), e = localDate(p.end_local);
    const wd = fmt({ weekday: 'short' }).format(d), hr = (x) => String(x.getUTCHours()).padStart(2, '0');
    return `${wd} ${hr(d)}–${hr(e)}` + (n === 12 ? '' : ` (${n} h)`);
  }
  return t('Day') + ' ' + (k + 1) + (n === 24 ? '' : ` · ${n} h`);
}
/* Compact two-line button text: [title, range]. Full dates stay in periodLabel (tooltips, exports). */
function periodShort(k) {
  const p = S.meta.periods[k], d = localDate(p.start_local), e = localDate(p.end_local);
  const wd = (x) => fmt({ weekday: 'short' }).format(x), hm = (x) => String(x.getUTCHours()).padStart(2, '0') + ':00';
  if (k > 3) {
    const n = p.hours != null ? p.hours : p.h1 - p.h0;
    return [fmt({ weekday: 'short', day: 'numeric' }).format(d), `${hm(d)} → ${hm(e)}` + (n === 12 ? '' : ` (${n} h)`)];
  }
  return [periodName(k), `${wd(d)} ${hm(d)} → ${wd(e)} ${hm(e)}`];
}
function periodLabel(k) {
  const p = S.meta.periods[k], f = fmt({ weekday: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  return f.format(localDate(p.start_local)) + ' → ' + f.format(localDate(p.end_local));
}

/* ---------------------------------------------------------------- i18n */
function applyLang() {
  LANG = S.lang;
  document.documentElement.lang = S.lang;
  document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
  document.querySelectorAll('[data-i18n-title]').forEach((el) => { el.title = t(el.dataset.i18nTitle); });
  document.querySelectorAll('[data-i18n-aria]').forEach((el) => el.setAttribute('aria-label', t(el.dataset.i18nAria)));
  document.querySelectorAll('[data-i18n-alt]').forEach((el) => { el.alt = t(el.dataset.i18nAlt); });
  document.title = t('Guayas Dashboard');
  $('lang').textContent = S.lang === 'es' ? 'EN' : 'ES';
  if (window.renderCopy) renderCopy();
  if (window.renderEns10) renderEns10();
  if (window.renderOpsNote) renderOpsNote();
}

/* Operational notice (2026-12-01): optional data/notice.json
 *   {"until": ISO time, "es": text, "en": text, "link": url, "link_es": label, "link_en": label}
 * shown as a banner under the header until `until`; a missing or expired file shows nothing. */
let OPSNOTE = null;
async function loadOpsNote() {
  OPSNOTE = await getJSON('data/notice.json').catch(() => null);
  renderOpsNote();
}
function renderOpsNote() {
  const el = $('opsnote'); if (!el) return;
  const n = OPSNOTE;
  if (!n || (n.until && Date.parse(n.until) < Date.now())) { el.hidden = true; return; }
  el.textContent = (n[S.lang] || n.es || '') + ' ';
  if (n.link) {
    const a = document.createElement('a');
    a.href = n.link; a.target = '_blank'; a.rel = 'noopener';
    a.textContent = n['link_' + S.lang] || n.link_es || n.link;
    el.appendChild(a);
  }
  el.hidden = false;
}
window.renderOpsNote = renderOpsNote;

/* ---------------------------------------------------------------- UI: header, summary */
function renderHeader() {
  const f = fmt({ weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  // The WRF group header already names the ensemble, resolution and members; the stamp keeps the run time.
  $('stamp').textContent = `${t('Ensemble initialized')} ${f.format(initLocal())} (${S.meta.init.slice(11, 13)}Z)`
    + (S.meta.lag ? ` · ${t('updated with the {h}Z run', { h: S.meta.lag.slice(8, 10) })}` : '');
  // staged publishing: the first build of a cycle goes out before the IFS-driven members finish
  const old = document.getElementById('prelim'); if (old) old.remove();
  // ?prelim previews the badge on the TEST site (no cycle so far is preliminary); drop it when promoting
  if (S.meta.preliminary || new URLSearchParams(location.search).has('prelim')) {
    const b = document.createElement('span');
    b.id = 'prelim'; b.className = 'prelim';
    // ETA of the final version in Ecuador time (meta.final_eta; older cycles: init + 11 h 45 min)
    const eta = new Date((S.meta.final_eta ? Date.parse(S.meta.final_eta) : Date.parse(S.meta.init) + 11.75 * 3600e3) + S.meta.tz_h * 3600e3);
    const hm = fmt({ hour: '2-digit', minute: '2-digit' }).format(eta);
    b.textContent = `${t('PRELIMINARY')} · ${t('final ~{t}', { t: hm })}`;
    b.title = t('prelimtitle', { n: S.meta.members.length, t: hm });
    $('stamp').after(b);
  }
}
function renderSummary() {
  $('disc').innerHTML = t('disclaimer');
  const el = $('sumtxt');
  el.innerHTML = '';
  // TEST: switch between the new-prompt briefing and the production one
  const useNew = S.brief && S.briefMode !== 'old';
  const s = useNew ? S.brief : S.meta.summary;
  if (S.brief) {
    const bar = document.createElement('div'); bar.className = 'brieftog';
    for (const [mode, label] of [['new', t('New wording (test)')], ['old', t('Current wording')]]) {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = label;
      b.setAttribute('aria-pressed', String((mode === 'new') === useNew));
      b.onclick = () => { S.briefMode = mode; renderSummary(); };
      bar.appendChild(b);
    }
    el.appendChild(bar);
  }
  if (!s || !s[S.lang] || !s[S.lang].length) {
    el.insertAdjacentHTML('beforeend', `<p class="none">${t('Automatic summary not available for this cycle.')}</p>`);
    return;
  }
  const paras = s[S.lang].filter((x, i, a) => !(i === a.length - 1 && i > 0 && x.length < 260 && /oficial|official/i.test(x)));
  for (const para of paras) {
    const lines = para.split('\n');
    if (lines.length > 1 || /^- /.test(lines[0])) {      // section: heading line, then "- " bullets (from 2026-11-17)
      const head = /^- /.test(lines[0]) ? null : lines.shift();
      if (head) { const h = document.createElement('h3'); h.textContent = head.replace(/:$/, ''); el.appendChild(h); }
      const ul = document.createElement('ul');
      for (const ln of lines) { const li = document.createElement('li'); li.textContent = ln.replace(/^-\s*/, ''); ul.appendChild(li); }
      el.appendChild(ul);
    } else { const p = document.createElement('p'); p.textContent = para; el.appendChild(p); }
  }
}

/* ---------------------------------------------------------------- UI: left */
function renderDays() {
  const el = $('days'); el.innerHTML = '';
  const pick = (k) => () => { S.period = k; renderDays(); renderTable(); drawField(); refreshDetail(); };
  const h0 = String(localDate(S.meta.periods[0].start_local).getUTCHours()).padStart(2, '0');
  const dh = document.createElement('div'); dh.className = 'halfh first';
  dh.textContent = t('24-hour periods ({h}–{h})').replace(/\{h\}/g, h0);
  el.appendChild(dh);
  S.meta.periods.slice(0, 4).forEach((p, k) => {
    const b = document.createElement('button');
    b.className = k === S.period ? 'on' : '';
    b.setAttribute('aria-pressed', k === S.period);
    const [t1, t2] = periodShort(k);
    b.title = periodLabel(k);
    b.innerHTML = `<b>${t1}</b><span>${t2}</span>`;
    b.onclick = pick(k);
    el.appendChild(b);
  });
  if (S.meta.periods.length > 4) {
    const h = document.createElement('div'); h.className = 'halfh'; h.textContent = t('12-hour periods (05–17, 17–05)');
    el.appendChild(h);
    const row = document.createElement('div'); row.className = 'halves';
    S.meta.periods.forEach((p, k) => {
      if (k < 4) return;
      const b = document.createElement('button');
      b.className = k === S.period ? 'on' : '';
      b.setAttribute('aria-pressed', k === S.period);
      const [t1, t2] = periodShort(k);
      b.title = periodLabel(k);
      b.innerHTML = `<b>${t1}</b><span>${t2}</span>`;
      b.onclick = pick(k);
      row.appendChild(b);
    });
    el.appendChild(row);
  }
}
// The canton table draws median and P90 as one split pill, the same object as the 10-day
// section below (ens10.js), so the two read alike: six classes, 25/50/100 mm warm colors.
const PILL_CUTS = [1, 10, 25, 50, 100];
const pillCls = (v) => PILL_CUTS.reduce((k, c) => k + (v >= c ? 1 : 0), 0);
const pillNum = (v) => (v < 1 ? '0' : String(Math.round(v)));
function pill(a, b) {
  return `<span class="g10pill" title="${t('Median')} ${a.toFixed(1)} mm · P90 ${b.toFixed(1)} mm">` +
    `<span class="k${pillCls(a)}">${pillNum(a)}</span><span class="k${pillCls(b)}">${pillNum(b)}</span></span>`;
}
function renderTable() {
  const rows = S.meta.cantons.slice().sort((a, b) => b.per[S.period][1] - a.per[S.period][1]);
  const tb = $('ctab'); tb.innerHTML = '';
  for (const r of rows) {
    const tr = document.createElement('tr');
    tr.tabIndex = 0;
    if (r.id === S.canton) tr.className = 'sel';
    const L = r.loc && r.loc[S.period];
    tr.innerHTML = `<td>${r.name}</td><td class="pp">${pill(r.per[S.period][0], r.per[S.period][1])}</td>` +
      (L ? `<td class="pp loc" title="${t('locpilltitle', { a: L[2], b: L[3], c: L[4] })}"><b>${L[0]}%</b> · ${L[1]}%</td>` : '<td></td>');
    const pick = () => {
      S.canton = S.canton === r.id ? null : r.id;
      renderTable(); highlightCanton();
      if (isRiver(S.prod)) return;                       // rivers: the canton is only outlined
      if (S.canton && S.cser && S.cser[r.id]) { S.sel = { kind: 'canton', id: r.id, name: r.name }; if (S.marker) S.marker.remove(); }
      else if (!S.canton && S.sel && S.sel.kind === 'canton') S.sel = null;
      refreshDetail();
    };
    tr.onclick = pick;
    tr.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } };
    tb.appendChild(tr);
  }
}

/* ---------------------------------------------------------------- UI: products */
function prodLabel(p) {
  if (p === 'p50') return t('Median rain');
  if (p === 'p90') return t('P90 rain');
  if (p.startsWith('nb')) return t('Chance of ≥ {t} mm within 12 km', { t: +p.slice(2) });
  if (isProb(p)) return t('Chance of ≥ {t} mm', { t: +p.slice(2) });
  if (p === 'w50') return t('Max 10 m wind (median)');
  if (p === 'wsoil') return t('Soil moisture (WRF model)');
  return t({ flow: 'Streamflow', rstat: 'River status', fprob: 'Flood probability', gflow: 'Streamflow', pct: 'Percentile', rp: 'Return period',
    hflow: 'Streamflow', hstat: 'River status' }[p]);
}
function renderProds() {
  const el = $('prods'); el.innerHTML = '';
  for (const g of PRODUCTS) {
    const d = document.createElement('div'); d.className = 'grp';
    d.innerHTML = `<small>${t(g.grp)}</small>`;
    const seg = document.createElement('div'); seg.className = 'seg';
    for (const [k0, lab] of g.items) {
      const k = k0;
      const b = document.createElement('button');
      b.textContent = t(lab); b.className = k === S.prod ? 'on' : '';
      b.setAttribute('aria-pressed', k === S.prod);
      b.onclick = () => {
        const kind = (q) => isRRI(q) ? 'rri' : isGG(q) ? 'gg' : isWH(q) ? 'wh' : 'wx';
        const was = kind(S.prod), now = kind(k);
        S.prod = k; renderProds(); drawField(); renderLegend();
        if (was !== now) { S.sel = now === 'wx' ? S.sel : null; if (now !== 'wx' && S.marker) S.marker.remove(); }
        refreshDetail();
      };
      seg.appendChild(b);
    }
    d.appendChild(seg); el.appendChild(d);
  }
  $('hint').textContent = isWH(S.prod) ? t('Click on a WRF-Hydro river or forecast point') : isRiver(S.prod) ? t('Click a river for its hydrograph') : t('Click the map for a time series');
}
function renderLegend() {
  const p = S.prod;
  $('legend').classList.toggle('rleg', isRiver(p) || p === 'wsoil');      // river and soil legends: narrow, one class per line
  if (isWH(p)) return whLegend();
  if (isRiver(p)) return riverLegend();
  if (p === 'wsoil') return soilLegend();
  let pal, unit, labels;
  if (p === 'p50' || p === 'p90') { pal = RAIN; unit = 'mm'; }
  else if (isProb(p)) { pal = PROB; unit = '%'; }
  else if (p === 'w50') { pal = WIND; unit = 'm/s'; }
  else if (p === 'flow') { pal = FLOW; unit = 'm³/s'; }
  else if (p === 'pct') { pal = PCT; unit = ''; labels = PCT.labels; }
  else { pal = RPC; unit = t('yr'); labels = RPC.labels; }
  const per = periodName(S.period);
  const cells = pal.colors.map((c, i) => `<div><i class="sw" style="background:${c === RST.tidal ? TIDE.sw : c}"></i><span>${labels ? labels[i] : pal.levels[i]}</span></div>`).join('');
  $('legend').innerHTML = `<div class="t">${prodLabel(p)} · ${per}${unit ? ' (' + unit + ')' : ''}${help(PROD_HELP[p])}</div><div class="row">${cells}</div>`;
  $('legend').querySelectorAll('i.sw').forEach((x) => { x.style.display = 'block'; });
}

/* TEST (2026-11-28, Steve): the soil center value is the ensemble mean when soil_fields.py ran with TABLERO_SOIL_CENTER=mean */
const soilMean = () => !!(S.soil && S.soil.center === 'mean');
/* TEST: WRF soil moisture legend, with the start-of-forecast / end-of-period switch */
function soilLegend() {
  const cell = (c, l) => `<div><i class="sw" style="background:${c === RST.tidal ? TIDE.sw : c}"></i><span>${l}</span></div>`;
  let h = `<div class="t">${t('Soil moisture (WRF model)')} · ${t('top 10 cm, % of saturation')}${help(soilMean() ? 'wsoilmean' : 'wsoil')}</div>`;
  if (!S.soil) {
    $('legend').innerHTML = h + `<div class="lsub">${t('soil not available')}</div>`; return;
  }
  const v = S.soil.valid[Math.max(0, soilSlot())];
  h += `<div class="lseg"><button type="button" data-s="1" aria-pressed="${!!S.soilStart}">${t('Start of the forecast')}</button>` +
    `<button type="button" data-s="0" aria-pressed="${!S.soilStart}">${t('End of the period')}</button></div>`;
  h += `<div class="row">${SOIL.colors.map((c, i) => cell(c, SOIL.labels[i] + ' %')).join('')}</div>`;
  h += `<div class="lsub">${t('soil valid {t}', { t: fmtZ(v) })} · ${t(soilMean() ? 'ensemble mean of {n} members' : 'median of {n} WRF members', { n: S.soil.members.length })}</div>`;
  $('legend').innerHTML = h;
  $('legend').querySelectorAll('i.sw').forEach((x) => { x.style.display = 'block'; });
  $('legend').querySelectorAll('.lseg button').forEach((b) => { b.onclick = () => { S.soilStart = b.dataset.s === '1'; drawField(); refreshDetail(); }; });
}

/* TEST: river legend. Inside the WRF-RRI Hydro area the rivers are the WRF-RRI Hydro model; outside it, and for
 * cycles without WRF-RRI Hydro, GEOGLOWS v2 (provisional). */
const fmtZ = (iso) => {           // "mié 25 nov 19:00 (00Z)" in Ecuador time
  const d = new Date(Date.parse(iso) + S.meta.tz_h * 3600e3);
  return `${fmt({ weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(d)} (${iso.slice(11, 13)}Z)`;
};
const rriRun = (r) => `${r.rri_cycle.slice(0, 4)}-${r.rri_cycle.slice(4, 6)}-${r.rri_cycle.slice(6, 8)}T${r.rri_cycle.slice(8)}:00Z`;
function rriEnd() {                // last WRF-RRI Hydro forecast hour, Ecuador time
  const r = S.rri; return hourLocal(r.h0 + r.nh - 1);
}
function rriCycleNote() {
  const r = S.rri; if (!r) return '';
  let s = t('rri run {t}', { t: fmtZ(rriRun(r)) }) + ` · ${r.n}/${r.expected} ${t('members')}`;
  const fb = r.fallback;
  if (fb && fb.reason === 'incomplete') s += ` · ${t('rri fallback incomplete', { n: fb.n, m: fb.expected })}`;
  else if (fb && fb.reason === 'missing') s += ` · ${t('rri fallback missing')}`;
  else if (fb && fb.reason === 'partial') s += ` · ${t('rri partial')}`;
  return s;
}
function riverLegend() {
  const p = S.prod, per = periodName(S.period), cell = (c, l) => `<div><i class="sw" style="background:${c === RST.tidal ? TIDE.sw : c}"></i><span>${l}</span></div>`;
  let h = '';
  if (isGG(p)) {               // GEOGLOWS panel: the production legend, labeled provisional
    const pal = p === 'gflow' ? FLOW : p === 'pct' ? PCT : RPC;
    const row = pal.colors.map((c, i) => cell(c, pal.labels ? pal.labels[i] : pal.levels[i])).join('');
    const unit = p === 'gflow' ? ' (m³/s)' : p === 'rp' ? ` (${t('yr')})` : '';
    h = `<div class="t">${t('GEOGLOWS (provisional, global model)')} · ${prodLabel(p)} · ${per}${unit}${help(PROD_HELP[p])}</div><div class="row">${row}</div>`;
  } else if (S.rri && p === 'fprob') {     // flood probability: whole forecast window, not per period
    const f = S.rri.flood;
    if (f) {
      h = `<div class="t">${t('Flood probability')} · ${t('whole WRF-RRI Hydro forecast')}${help('fprob')}</div>` +
        `<div class="row">${f.ramp.map(([v, c]) => cell(`rgb(${c.join(',')})`, Math.round(v * 100) + '%')).join('')}</div>` +
        `<div class="lsub">${t('fprob legend note')}</div><div class="lsub">${rriCycleNote()}</div><div class="lsub">${t('models line')}</div>`;
    } else h = `<div class="t">${t('Flood probability')}${help('fprob')}</div><div class="lsub">${t('fprob missing')}</div>`;
  } else if (S.rri) {
    const row = p === 'flow' ? FLOW.colors.map((c, i) => cell(c, FLOW.levels[i])).join('') + cell('repeating-linear-gradient(90deg,#ffffff 0 3px,#1d91c0 3px 6px)', t('tidal, hatched (25-h mean)'))
      : RST_KEYS.map(([c, l]) => c === RST.tidal ? cell('repeating-linear-gradient(90deg,#ffffff 0 3px,#1f8a70 3px 6px)', t('tidal, hatched (25-h mean)')) : cell(c, t(l))).join('');
    h += `<div class="t">${prodLabel(p)} · ${per}${p === 'flow' ? ' (m³/s)' : ''}${help(PROD_HELP[p])}</div><div class="row">${row}</div>`;
    h += `<div class="lsub">${rriCycleNote()}</div><div class="lsub">${t('rri area note')}</div>`;
  } else {
    h = `<div class="t">${prodLabel(p)}${help(PROD_HELP[p])}</div><div class="lsub">${t('rri not available')}</div>`;
  }
  $('legend').innerHTML = h;
  $('legend').querySelectorAll('i.sw').forEach((x) => { x.style.display = 'block'; });
}

/* TEST: WRF-Hydro (experimental) legend: streamflow or river status per period. */
const WH_TAG = () => `<span class="xtag">${t('experimental / under evaluation')}</span>`;
function whNote() {
  const w = S.wh; if (!w) return '';
  const c = String(w.cycle || ''), ci = c.length >= 10 ? `${c.slice(0,4)}-${c.slice(4,6)}-${c.slice(6,8)}T${c.slice(8,10)}:00Z` : w.start;
  return `${w.n}/${w.expected} ${t('members')} · ${t('wh run {s}', { s: fmtZ(ci) })}`;
}
function whLegend() {
  const p = S.prod, per = periodName(S.period), cell = (c, l) => `<div><i class="sw" style="background:${c === RST.tidal ? TIDE.sw : c}"></i><span>${l}</span></div>`;
  let h = `<div class="t">${t('WRF-Hydro')} · ${prodLabel(p)} · ${per}${p === 'hflow' ? ' (m³/s)' : ''}${help(p === 'hflow' ? 'whflow' : 'whstat')}</div>`;
  if (!S.wh) { $('legend').innerHTML = h + `<div class="lsub">${WH_TAG()} ${t('wh not available')}</div>`; return; }
  if (p === 'hflow') {            // as the WRF-RRI Hydro Streamflow legend
    h += `<div class="row">${FLOW.colors.map((c, i) => cell(c, FLOW.levels[i])).join('')}${cell(RST.tidal, t('wh tidal key'))}</div>`;
  } else {                        // as the WRF-RRI Hydro River status legend; tidal reaches (RRI's class) are not evaluated
    h += `<div class="row">${RST_KEYS.map(([c, l]) => cell(c, t(l === 'no WRF-RRI Hydro value' ? 'no WRF-Hydro value' : l === 'tidal (25-h mean)' ? 'wh tidal key' : l))).join('')}</div>`;
  }
  h += `<div class="lsub">${WH_TAG()} ${whNote()}</div><div class="lsub">${t('models line')}</div>`;
  h += `<div class="lsub">${t('wh area note')}</div>`;
  $('legend').innerHTML = h;
  $('legend').querySelectorAll('i.sw').forEach((x) => { x.style.display = 'block'; });
}
function mergeWH() {
  const np_ = S.meta ? S.meta.periods.length : 4;
  if (S.whGeo) {                  // per-period WRF-Hydro values onto its reach network (hv<k> m³/s, hs<k> status)
    const R = new Map((S.wh && S.wh.reaches ? S.wh.reaches : []).map((r) => [r.id, r]));
    for (const f of S.whGeo.features) {
      const r = R.get(f.properties.id), pr = f.properties;
      for (let k = 0; k < np_; k++) {
        const pk = r && r.per[k];
        pr['hv' + k] = pk && pk[0] != null ? pk[0] : -1;
        pr['hs' + k] = pk ? pk[1] : -1;
      }
    }
    if (S.map && S.map.getSource('whr')) S.map.getSource('whr').setData(S.wh ? S.whGeo : { type: 'FeatureCollection', features: [] });
  }
  S.whPts = { type: 'FeatureCollection', features: (S.wh ? S.wh.points : []).map((p) => {
    const pr = { id: p.id, name: t(p.name) };
    for (let k = 0; k < np_; k++) pr['ws' + k] = p.rp ? rpCls(p.rp.T_med) + 10 : p.per[k] ? p.per[k][1] : -1;   // La Capilla: RP class + 10
    return { type: 'Feature', geometry: { type: 'Point', coordinates: [p.lon, p.lat] }, properties: pr };
  }) };
  if (S.map && S.map.getSource('whp')) S.map.getSource('whp').setData(S.whPts);
  if (S.map) syncWH();
}
/* TEST: WRF-Hydro reaches and points (streamflow / river status). */
function syncWH() {
  const m = S.map; if (!m || !m.getLayer('whp')) return;
  const p = S.prod, on = isWH(p) && !!S.wh;
  for (const id of ['whp', 'whp-lab', 'whr', 'whr-tide']) m.setLayoutProperty(id, 'visibility', on && ((id !== 'whr' && id !== 'whr-tide') || S.whGeo) ? 'visible' : 'none');
  m.setLayoutProperty('whr-hit', 'visibility', on && S.whGeo ? 'visible' : 'none');
  if (on) {
    const k = S.period, wkm = (a) => ['interpolate', ['linear'], ['get', 'km2'], 200, a[0], 2000, a[1], 10000, a[2], 30000, a[3]];
    m.setPaintProperty('whp', 'circle-color',
      ['match', ['get', 'ws' + k], 0, RST.ok, 3, RST.p90, 1, RST.max, 2, RST.tidal, 10, GYOR[0], 11, GYOR[1], 12, GYOR[2], 13, GYOR[3], RST.none]);
    // tidal reaches (RRI's "Tramo con marea", status 2): neutral gray-blue, thin, in both views
    m.setPaintProperty('whr', 'line-color', p === 'hflow' ? ['case', ['==', ['get', 'hs' + k], 2], TIDE.base, ['<', ['get', 'hv' + k], 0], RST.none, stepExpr('hv' + k, FLOW)]
      : ['match', ['get', 'hs' + k], 0, RST.ok, 3, RST.p90, 1, RST.max, 2, TIDE.base, RST.none]);
    m.setPaintProperty('whr', 'line-opacity', 1);
    m.setPaintProperty('whr', 'line-width', ['case', ['==', ['get', 'hs' + k], 2], wkm([2.6, 3.4, 4.4, 5.5]), wkm([1.2, 2.2, 3.6, 5.5])]);
    m.setFilter('whr-tide', ['==', ['get', 'hs' + k], 2]);
    m.setPaintProperty('whr-tide', 'line-width', wkm([2.6, 3.4, 4.4, 5.5]));
  }
}

/* ---------------------------------------------------------------- map */
function baseStyle() {
  const dark = document.documentElement.dataset.theme === 'dark';
  const s = dark ? 'dark_nolabels' : 'light_nolabels';
  return { version: 8, glyphs: GLYPHS, transition: { duration: 0, delay: 0 }, sources: { base: { type: 'raster', tileSize: 256,
    tiles: [`https://basemaps.cartocdn.com/${s}/{z}/{x}/{y}{r}.png?key=${CK}`],
    attribution: '&copy; OpenStreetMap &copy; CARTO · GADM · WRF-RRI Hydro (UIUC) · GEOGLOWS · HydroBASINS' } },
    layers: [{ id: 'base', type: 'raster', source: 'base' }] };
}

/* soil: slot shown = hour 0 ("start of the forecast") or the end of the chosen period */
function soilSlot() {
  if (!S.soil) return -1;
  return S.soilStart ? 0 : S.soil.hours.indexOf(S.meta.periods[S.period].h1);
}
const soilAt = (slot, st, j, i) => { const g = S.meta.grid, v = S.soilB[((slot * 3 + st) * g.ny + j) * g.nx + i]; return v === 255 ? null : v; };
function fieldCanvas() {
  const g = S.meta.grid, cv = document.createElement('canvas');
  cv.width = g.nx; cv.height = g.ny;
  const ctx = cv.getContext('2d'), img = ctx.createImageData(g.nx, g.ny);
  const p = S.prod, soil = p === 'wsoil', pal = soil ? SOIL : (p === 'p50' || p === 'p90') ? RAIN : isProb(p) ? PROB : WIND;
  const slot = soil ? soilSlot() : -1;
  const f = soil ? -1 : fieldIndex(p, S.period);
  if (!soil && f < 0) return cv.toDataURL();   // river products have no field: a transparent image (a page opened with ?prod=flow used to throw here and leave the map empty)
  const sc = soil ? 1 : S.meta.fields[f][2], off = f * g.ny * g.nx;
  const lut = pal.colors.map(hex);
  for (let j = 0; j < g.ny; j++) for (let i = 0; i < g.nx; i++) {
    const v = soil ? (slot < 0 ? null : soilAt(slot, 1, j, i)) : S.fields[off + j * g.nx + i] / sc;
    if (v == null) { img.data[((g.ny - 1 - j) * g.nx + i) * 4 + 3] = 0; continue; }
    let c = -1;
    for (let q = 0; q < pal.levels.length; q++) if (v >= pal.levels[q]) c = q;
    const o = ((g.ny - 1 - j) * g.nx + i) * 4;
    if (c < 0) { img.data[o + 3] = 0; continue; }
    const inside = g.inprov[j * g.nx + i] === '1' || (g.inbasin && g.inbasin[j * g.nx + i] === '1');
    img.data[o] = lut[c][0]; img.data[o + 1] = lut[c][1]; img.data[o + 2] = lut[c][2];
    img.data[o + 3] = inside ? 225 : 70;
  }
  ctx.putImageData(img, 0, 0);
  return cv.toDataURL();
}

function drawField() {
  const m = S.map; if (!m || !m.getSource('fld')) return;
  const river = isRiver(S.prod);
  m.setLayoutProperty('fld', 'visibility', river ? 'none' : 'visible');
  if (!river) m.getSource('fld').updateImage({ url: fieldCanvas(), coordinates: S.meta.grid.corners });
  styleRivers(); syncFlood(); syncWH();
  renderLegend();
}

function mergeRivers() {
  if (!S.riverGeo) return;
  const R = S.rivers ? S.rivers.reaches : {};
  for (const f of S.riverGeo.features) {
    const r = R[f.properties.id], pr = f.properties;
    const np_ = S.meta ? S.meta.periods.length : 4;
    for (let k = 0; k < np_; k++) {
      const pk = r && r.per[k];
      pr['v' + k] = pk && pk[0] != null ? pk[0] : -1;
      pr['p' + k] = pk && pk[1] != null ? pk[1] : -1;
      pr['r' + k] = pk && pk[2] != null ? pk[2] : -1;
    }
  }
  if (S.map && S.map.getSource('riv')) S.map.getSource('riv').setData(S.riverGeo);
}

/* TEST: per-period WRF-RRI Hydro values onto the reach network (rv<k> m³/s, rs<k> status) and the forecast points. */
function mergeRRI() {
  if (!S.rriGeo) return;
  const R = new Map((S.rri ? S.rri.reaches : []).map((r) => [r.id, r]));
  const np_ = S.meta ? S.meta.periods.length : 4;
  for (const f of S.rriGeo.features) {
    const r = R.get(f.properties.id), pr = f.properties;
    pr.has = r ? 1 : 0; pr.td = r && r.tidal ? 1 : 0;      // tidal flag: hatching (status may now be 0/1/3 there)
    for (let k = 0; k < np_; k++) {
      const pk = r && r.per[k];
      pr['rv' + k] = pk && pk[0] != null ? pk[0] : -1;
      pr['rs' + k] = pk ? pk[1] : -1;
    }
  }
  S.rriPts = { type: 'FeatureCollection', features: (S.rri ? S.rri.points : []).map((p) => {
    const pr = { id: p.id, name: t(p.name) };
    for (let k = 0; k < np_; k++) pr['rs' + k] = p.rp ? rpCls(p.rp.T_med) + 10 : p.per[k][1];   // La Capilla: RP class + 10
    return { type: 'Feature', geometry: { type: 'Point', coordinates: [p.lon, p.lat] }, properties: pr };
  }) };
  if (S.map && S.map.getSource('rri')) {
    S.map.getSource('rri').setData(S.rri ? S.rriGeo : { type: 'FeatureCollection', features: [] });
    S.map.getSource('rrip').setData(S.rriPts);
  }
  if (S.map) syncFlood();
}
/* Flood probability (flood_weighted_probability_30m.tif via the /rri/ exporter): already resampled to Mercator rows. */
function syncFlood() {
  const m = S.map; if (!m || !m.getLayer('riv')) return;
  const f = S.rri && S.rri.flood, show = !!(f && S.prod === 'fprob');
  if (!show) { if (m.getLayer('rrif')) m.setLayoutProperty('rrif', 'visibility', 'none'); return; }
  const [w, so, e, n] = f.bounds, coords = [[w, n], [e, n], [e, so], [w, so]], url = 'rri/' + f.png;
  if (!m.getSource('rrif')) {
    m.addSource('rrif', { type: 'image', url, coordinates: coords });
    m.addLayer({ id: 'rrif', type: 'raster', source: 'rrif', paint: { 'raster-opacity': 0.85, 'raster-fade-duration': 0 } }, 'cant');
  } else if (m.getSource('rrif').url !== url) m.getSource('rrif').updateImage({ url, coordinates: coords });
  m.setLayoutProperty('rrif', 'visibility', 'visible');
}

function stepExpr(prop, pal) {
  const e = ['step', ['get', prop], '#9a9a90'];
  pal.levels.forEach((l, i) => { e.push(l, pal.colors[i]); });
  return e;
}
function styleRivers() {
  const m = S.map; if (!m.getLayer('riv')) return;
  const k = S.period, p = S.prod;
  const width = ['interpolate', ['linear'], ['get', 'ord'], 1, 0.6, 3, 1.4, 5, 2.6, 7, 4.2, 9, 6];
  // TEST: separate panels. WRF-RRI Hydro products draw only WRF-RRI Hydro; GEOGLOWS products only GEOGLOWS; rain/wind keep GEOGLOWS as faint context
  styleRRI();
  m.setLayoutProperty('riv', 'visibility', isRRI(p) || isWH(p) ? 'none' : 'visible');
  m.setLayoutProperty('riv-hit', 'visibility', isGG(p) ? 'visible' : 'none');
  if (!isGG(p)) {
    m.setPaintProperty('riv', 'line-color', '#4f92cc');
    m.setPaintProperty('riv', 'line-opacity', 0.5);
    m.setPaintProperty('riv', 'line-width', ['interpolate', ['linear'], ['get', 'ord'], 1, 0.3, 5, 1, 9, 2.4]);
    return;
  }
  const expr = p === 'gflow' ? stepExpr('v' + k, FLOW)
    : p === 'pct' ? ['case', ['<', ['get', 'p' + k], 0], '#9a9a90', stepExpr('p' + k, PCT)]
    : ['case', ['<', ['get', 'r' + k], 0], '#9a9a90',
      ['step', ['get', 'r' + k], GYOR[0], 1, GYOR[1], 2, GYOR[2], 3, GYOR[3]]];
  m.setPaintProperty('riv', 'line-color', expr);
  m.setPaintProperty('riv', 'line-opacity', 1);
  m.setPaintProperty('riv', 'line-width', width);
}

function styleRRI() {
  const m = S.map; if (!m.getLayer('rri')) return;
  const k = S.period, p = S.prod, river = isRRI(p);
  const wkm = (a) => ['interpolate', ['linear'], ['get', 'km2'], 200, a[0], 2000, a[1], 10000, a[2], 30000, a[3]];
  for (const id of ['rrip', 'rrip-lab']) m.setLayoutProperty(id, 'visibility', river && S.rri ? 'visible' : 'none');
  m.setLayoutProperty('rri', 'visibility', S.rri && river ? 'visible' : 'none');
  m.setLayoutProperty('rri-hit', 'visibility', S.rri && river && p !== 'fprob' ? 'visible' : 'none');
  if (m.getLayer('rri-tide')) m.setLayoutProperty('rri-tide', 'visibility', S.rri && river ? 'visible' : 'none');   // hatching also on the flood view's thin context rivers
  if (p === 'fprob') {           // flood probability is the main layer: rivers as thin context, points neutral but clickable
    m.setPaintProperty('rri', 'line-color', css('--ink2')); m.setPaintProperty('rri', 'line-opacity', 0.55);
    m.setPaintProperty('rri', 'line-width', wkm([0.4, 0.7, 1.1, 1.6]));
    m.setPaintProperty('rrip', 'circle-color', css('--panel'));
    if (m.getLayer('rri-tide')) m.setPaintProperty('rri-tide', 'line-color', TIDE.dash);
    return;
  }
  if (!river) {
    m.setPaintProperty('rri', 'line-color', '#4f92cc'); m.setPaintProperty('rri', 'line-opacity', 0.5);
    m.setPaintProperty('rri', 'line-width', wkm([0.4, 0.8, 1.5, 2.4]));
    return;
  }
  const st = ['match', ['get', 'rs' + k], 0, RST.ok, 3, RST.p90, 1, RST.max, 2, TIDE.base, RST.none];
  // 2026-11-29 (Steve): tidal reaches colored by their (25-h mean) streamflow under the hatching in the flow view
  m.setPaintProperty('rri', 'line-color', p === 'flow' ? ['case', ['<', ['get', 'rv' + k], 0], RST.none, stepExpr('rv' + k, FLOW)] : st);
  m.setPaintProperty('rri', 'line-opacity', 1);
  m.setPaintProperty('rri', 'line-width', ['case', ['==', ['get', 'td'], 1], wkm([2.6, 3.4, 4.4, 5.5]), wkm([1.2, 2.2, 3.6, 5.5])]);
  if (m.getLayer('rri-tide')) { m.setFilter('rri-tide', ['==', ['get', 'td'], 1]); m.setPaintProperty('rri-tide', 'line-color', '#ffffff'); m.setPaintProperty('rri-tide', 'line-width', wkm([2.6, 3.4, 4.4, 5.5])); }
  m.setPaintProperty('rrip', 'circle-color', ['match', ['get', 'rs' + k], 0, RST.ok, 3, RST.p90, 1, RST.max, 2, RST.tidal,
    10, GYOR[0], 11, GYOR[1], 12, GYOR[2], 13, GYOR[3], RST.none]);
}

function highlightCanton() {
  if (S.map && S.map.getLayer('cant-sel')) S.map.setFilter('cant-sel', ['==', ['get', 'id'], S.canton || '']);
}

function addLayers() {
  const m = S.map, g = S.meta.grid;
  m.addSource('fld', { type: 'image', url: fieldCanvas(), coordinates: g.corners });
  m.addLayer({ id: 'fld', type: 'raster', source: 'fld', paint: { 'raster-resampling': 'nearest', 'raster-fade-duration': 0 } });
  m.addSource('cant', { type: 'geojson', data: S.geo.cantons });
  m.addLayer({ id: 'cant', type: 'line', source: 'cant', paint: { 'line-color': css('--ink2'), 'line-width': 0.7, 'line-opacity': 0.7 } });
  if (S.geo.basin) {                    // Guayas basin (HydroBASINS), a thin blue line under the province outline
    m.addSource('basin', { type: 'geojson', data: S.geo.basin });
    m.addLayer({ id: 'basin', type: 'line', source: 'basin', paint: { 'line-color': css('--basin'), 'line-width': 1.2, 'line-opacity': 0.9 } });
  }
  m.addSource('prov', { type: 'geojson', data: S.geo.province });
  m.addLayer({ id: 'prov', type: 'line', source: 'prov', paint: { 'line-color': css('--ink'), 'line-width': 1.8 } });
  m.addSource('riv', { type: 'geojson', data: S.riverGeo || { type: 'FeatureCollection', features: [] } });
  m.addLayer({ id: 'riv', type: 'line', source: 'riv', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: {} });
  m.addLayer({ id: 'riv-hit', type: 'line', source: 'riv', paint: { 'line-width': 12, 'line-opacity': 0 } });
  // TEST: WRF-RRI Hydro river network and forecast points
  m.addSource('rri', { type: 'geojson', data: S.rri && S.rriGeo ? S.rriGeo : { type: 'FeatureCollection', features: [] } });
  m.addLayer({ id: 'rri', type: 'line', source: 'rri', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: {} });
  m.addLayer({ id: 'rri-tide', type: 'line', source: 'rri', filter: ['==', ['get', 'td'], 1], layout: { 'line-cap': 'butt' },
    paint: { 'line-color': TIDE.dash, 'line-dasharray': [1, 1] } });
  m.addLayer({ id: 'rri-hit', type: 'line', source: 'rri', paint: { 'line-width': 14, 'line-opacity': 0 } });
  m.addSource('rrip', { type: 'geojson', data: S.rriPts || { type: 'FeatureCollection', features: [] } });
  m.addLayer({ id: 'rrip', type: 'circle', source: 'rrip', paint: { 'circle-radius': 7, 'circle-color': RST.none,
    'circle-stroke-color': css('--ink'), 'circle-stroke-width': 1.6 } });
  m.addLayer({ id: 'cant-sel', type: 'line', source: 'cant', filter: ['==', ['get', 'id'], ''],
    paint: { 'line-color': css('--accent'), 'line-width': 3.2 } });
  m.addSource('seats', { type: 'geojson', data: S.geo.seats });
  m.addLayer({ id: 'seats', type: 'circle', source: 'seats', paint: {
    'circle-radius': ['case', ['==', ['get', 'id'], 'Guayaquil'], 5, 3],
    'circle-color': css('--panel'), 'circle-stroke-color': css('--ink'), 'circle-stroke-width': 1.4 } });
  /* Short names where the seat's official name is not what people call the town. */
  const lab = ['match', ['get', 'name'], 'General Villamil', 'Playas', 'Velasco Ibarra', 'El Empalme',
    'Marcelino Maridueña', 'Maridueña', 'San Jacinto de Yaguachi', 'Yaguachi', 'El Salitre', 'Salitre', ['get', 'name']];
  m.addLayer({ id: 'seat-lab', type: 'symbol', source: 'seats', filter: ['!=', ['get', 'id'], 'Guayaquil'], layout: {
    'text-field': lab, 'text-font': ['Noto Sans Medium'], 'text-size': 11, 'text-padding': 3,
    'text-variable-anchor': ['top', 'bottom', 'left', 'right', 'top-left', 'top-right', 'bottom-left', 'bottom-right'],
    'text-radial-offset': 0.55, 'text-justify': 'auto' },
    paint: { 'text-color': css('--ink'), 'text-halo-color': css('--panel'), 'text-halo-width': 1.6 } });
  // Guayaquil sits above the other labels: always drawn, and the others are placed around it.
  m.addLayer({ id: 'gye-lab', type: 'symbol', source: 'seats', filter: ['==', ['get', 'id'], 'Guayaquil'], layout: {
    'text-field': ['get', 'name'], 'text-font': ['Noto Sans Medium'], 'text-size': 15, 'text-padding': 3,
    'text-variable-anchor': ['left', 'bottom-left', 'top-left', 'top'], 'text-radial-offset': 0.6,
    'text-allow-overlap': true, 'text-ignore-placement': false },
    paint: { 'text-color': css('--ink'), 'text-halo-color': css('--panel'), 'text-halo-width': 2 } });
  // TEST: WRF-Hydro (experimental) forecast points
  m.addSource('whr', { type: 'geojson', data: S.wh && S.whGeo ? S.whGeo : { type: 'FeatureCollection', features: [] } });
  m.addLayer({ id: 'whr', type: 'line', source: 'whr', layout: { visibility: 'none', 'line-cap': 'round', 'line-join': 'round' }, paint: {} });
  m.addLayer({ id: 'whr-tide', type: 'line', source: 'whr', filter: ['==', ['get', 'hs0'], 2], layout: { visibility: 'none', 'line-cap': 'butt' },
    paint: { 'line-color': TIDE.dash, 'line-dasharray': [1, 1] } });
  m.addLayer({ id: 'whr-hit', type: 'line', source: 'whr', layout: { visibility: 'none' }, paint: { 'line-width': 14, 'line-opacity': 0 } });
  m.addSource('whp', { type: 'geojson', data: S.whPts || { type: 'FeatureCollection', features: [] } });
  m.addLayer({ id: 'whp', type: 'circle', source: 'whp', layout: { visibility: 'none' }, paint: { 'circle-radius': 7, 'circle-color': RST.none,
    'circle-stroke-color': css('--ink'), 'circle-stroke-width': 1.6 } });
  m.addLayer({ id: 'whp-lab', type: 'symbol', source: 'whp', layout: { visibility: 'none',
    'text-field': ['get', 'name'], 'text-font': ['Noto Sans Medium'], 'text-size': 11, 'text-anchor': 'left', 'text-offset': [0.9, 0],
    'text-optional': true }, paint: { 'text-color': css('--ink'), 'text-halo-color': css('--panel'), 'text-halo-width': 1.6 } });
  m.addLayer({ id: 'rrip-lab', type: 'symbol', source: 'rrip', layout: {
    'text-field': ['get', 'name'], 'text-font': ['Noto Sans Medium'], 'text-size': 11, 'text-anchor': 'left', 'text-offset': [0.9, 0],
    'text-optional': true }, paint: { 'text-color': css('--ink'), 'text-halo-color': css('--panel'), 'text-halo-width': 1.6 } });
  styleRivers(); highlightCanton(); syncFlood(); syncWH();
}

function toast(msg) {
  const el = $('toast'); el.textContent = msg; el.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { el.hidden = true; }, 2200);
}

function cantonAt(lng, lat) {
  const inRing = (r) => {
    let c = false;
    for (let a = 0, b = r.length - 1; a < r.length; b = a++) {
      const [xa, ya] = r[a], [xb, yb] = r[b];
      if ((ya > lat) !== (yb > lat) && lng < (xb - xa) * (lat - ya) / (yb - ya) + xa) c = !c;
    }
    return c;
  };
  for (const f of S.geo.cantons.features) {
    const polys = f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates;
    if (polys.some((p) => inRing(p[0]) && !p.slice(1).some(inRing))) return f.properties.name;
  }
  return null;
}

function setMarker(lnglat) {
  if (S.marker) S.marker.remove();
  S.marker = new maplibregl.Marker({ color: css('--accent'), scale: 0.7 }).setLngLat(lnglat).addTo(S.map);
}

function onClick(e) {
  if (isWH(S.prod)) {                // TEST: WRF-Hydro forecast points only
    const b = 8, pt = e.point, box = [[pt.x - b, pt.y - b], [pt.x + b, pt.y + b]];
    const ly = ['whp', 'whr-hit'].filter((l) => S.map.getLayer(l) && S.map.getLayoutProperty(l, 'visibility') === 'visible');
    const hw = S.wh && ly.length ? S.map.queryRenderedFeatures(box, { layers: ly }) : [];
    const ph = hw.find((f) => f.layer.id === 'whp');
    if (ph) { S.sel = { kind: 'whp', id: ph.properties.id }; setMarker(ph.geometry.coordinates); refreshDetail(); return; }
    if (hw.length) {
      hw.sort((a, c) => (c.properties.km2 || 0) - (a.properties.km2 || 0));
      S.sel = { kind: 'whr', id: hw[0].properties.id, lnglat: [e.lngLat.lng, e.lngLat.lat] }; setMarker(e.lngLat); refreshDetail(); return;
    }
    toast(t('Click on a WRF-Hydro river or forecast point')); return;
  }
  if (isRiver(S.prod)) {
    const b = 6, pt = e.point, box = [[pt.x - b, pt.y - b], [pt.x + b, pt.y + b]];
    // TEST: WRF-RRI Hydro panel: forecast points first, then reaches; GEOGLOWS panel: GEOGLOWS reaches only
    const rl = S.rri && isRRI(S.prod) ? ['rrip', 'rri-hit'].filter((l) => S.map.getLayer(l)) : [];
    const rh = rl.length ? S.map.queryRenderedFeatures(box, { layers: rl }) : [];
    const ph = rh.find((f) => f.layer.id === 'rrip');
    if (ph) { S.sel = { kind: 'rrip', id: ph.properties.id }; setMarker(ph.geometry.coordinates); refreshDetail(); return; }
    if (rh.length) {
      rh.sort((a, c) => (c.properties.km2 || 0) - (a.properties.km2 || 0));
      S.sel = { kind: 'rri', id: rh[0].properties.id, lnglat: [e.lngLat.lng, e.lngLat.lat] };
      setMarker(e.lngLat); refreshDetail(); return;
    }
    const hits = isGG(S.prod) ? S.map.queryRenderedFeatures(box, { layers: ['riv-hit'] }) : [];
    if (!hits.length) { toast(t(S.prod === 'fprob' && S.rri ? 'Tap one of the forecast points for its hydrograph' : isRRI(S.prod) && S.rri ? 'Click on an WRF-RRI Hydro river (inside the model area)' : 'Click on a river, not between them')); return; }
    hits.sort((a, c) => (c.properties.ord || 0) - (a.properties.ord || 0));
    S.sel = { kind: 'river', id: hits[0].properties.id, lnglat: [e.lngLat.lng, e.lngLat.lat] };
    setMarker(e.lngLat); refreshDetail();
    return;
  }
  const c = cellOf(e.lngLat.lng, e.lngLat.lat);
  if (!c) { toast(t('Outside the forecast area')); return; }
  S.sel = { kind: 'point', lnglat: [e.lngLat.lng, e.lngLat.lat], cell: c, name: null };
  if (S.canton) { S.canton = null; renderTable(); highlightCanton(); }
  setMarker(e.lngLat); refreshDetail();
}

/* ---------------------------------------------------------------- charts */
const W = 380, H = 150, ML = 36, MR = 10, MT = 10, MB = 22;
function axes(xmax, ymax, opts = {}) {
  const x0 = opts.xmin || 0;                     // TEST: WRF-RRI Hydro charts start before the WRF run (analysis, fallback cycles)
  const x = (h) => ML + (W - ML - MR) * (h - x0) / (xmax - x0);
  const y = (v) => H - MB - (H - MT - MB) * Math.min(v, ymax) / ymax;
  let s = '';
  const k = S.period;
  if (opts.time) {
    const p = S.meta.periods[k], a = Math.max(p.h0, x0), b = Math.min(p.h1, xmax);
    if (b > a) s += `<rect x="${x(a)}" y="${MT}" width="${x(b) - x(a)}" height="${H - MT - MB}" fill="${css('--soft')}"/>`;
    for (const d of [24, 48]) if (d > x0 && d < xmax) s += `<line x1="${x(d)}" x2="${x(d)}" y1="${MT}" y2="${H - MB}" stroke="${css('--line')}"/>`;
    const l0 = initLocal().getUTCHours(), mod = (v, n) => ((v % n) + n) % n;
    const every = xmax - x0 > 100 ? 24 : 12;
    for (let h = Math.ceil(x0); h <= xmax; h++) {
      if (mod(l0 + h, every) !== 0) continue;
      const d = hourLocal(h);
      const lab = mod(l0 + h, 24) === 0 ? fmt({ weekday: 'short', day: 'numeric' }).format(d) : '12h';
      s += `<line x1="${x(h)}" x2="${x(h)}" y1="${H - MB}" y2="${H - MB + 3}" stroke="${css('--muted')}"/>`;
      s += `<text x="${x(h)}" y="${H - 6}" text-anchor="middle">${lab}</text>`;
    }
  }
  const step = niceStep(ymax);
  for (let v = 0; v <= ymax + 1e-9; v += step) {
    s += `<line x1="${ML}" x2="${W - MR}" y1="${y(v)}" y2="${y(v)}" stroke="${css('--line')}" stroke-width="${v ? 0.6 : 1}"/>`;
    s += `<text x="${ML - 5}" y="${y(v) + 3}" text-anchor="end">${+v.toFixed(1)}</text>`;
  }
  return { x, y, s };
}
const fmtQ = (v) => v == null ? '–' : Math.round(v).toLocaleString(S.lang === 'es' ? 'es-EC' : 'en-US');
function niceStep(m) {
  const raw = m / 4, p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / p;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
}
function niceMax(v, floor) { const m = Math.max(v, floor); const s = niceStep(m * 1.08); return Math.ceil(m * 1.08 / s) * s; }
function pathOf(xs, ys, x, y) { return xs.map((h, i) => (i ? 'L' : 'M') + x(h).toFixed(1) + ',' + y(ys[i]).toFixed(1)).join(''); }
const ALT_GREY = '#8e8e8e';      // WRF-Hydro median on WRF-RRI Hydro hydrographs (2026-11-29)
/* WRF-Hydro median for a WRF-RRI Hydro point (same point ids) or reach (nearest WRF-Hydro reach to the RRI reach midpoint,
 * within 2 km and with a drainage area within a factor of 2).  Display only: the two models are not coupled. */
async function whAltFor(sel) {
  const W_ = S.wh; if (!W_) return null;
  const pack = (med) => ({ xs: med.map((_, i) => W_.h0 + i), ys: med.map((v) => (v == null ? null : v)), label: 'WRF-Hydro' });
  if (sel.kind === 'rrip') { const p = W_.points.find((x) => x.id === sel.id); return p && p.med ? pack(p.med) : null; }
  if (!(W_.reaches && S.whGeo && S.rriGeo)) return null;
  const f = S.rriGeo.features.find((x) => x.properties.id === sel.id); if (!f) return null;
  const cs = f.geometry.type === 'LineString' ? f.geometry.coordinates : f.geometry.coordinates.flat();
  const [lo0, la0] = cs[Math.floor(cs.length / 2)], kx = Math.cos(la0 * Math.PI / 180) * 111.2, a0 = f.properties.km2;
  let best = null, bd = 2.0;
  for (const g of S.whGeo.features) {
    const a = g.properties.km2; if (a0 && a && (a / a0 > 2 || a0 / a > 2)) continue;
    if (g.properties.lake) continue;
    const gc = g.geometry.type === 'LineString' ? g.geometry.coordinates : g.geometry.coordinates.flat();
    for (const [x, y] of gc) { const d = Math.hypot((x - lo0) * kx, (y - la0) * 111.2); if (d < bd) { bd = d; best = g.properties.id; } }
  }
  if (best == null) return null;
  try { const ser = await whReachSeries(best); return pack(ser.med); } catch (e) { return null; }
}
function bandOf(xs, lo, hi, x, y) {
  return pathOf(xs, hi, x, y) + xs.slice().reverse().map((h, i) => 'L' + x(h).toFixed(1) + ',' + y(lo[lo.length - 1 - i]).toFixed(1)).join('') + 'Z';
}

/* A band (p10–p90) + median line chart with a hover readout. */
function bandChart(title, xs, lo, mid, hi, opt = {}) {
  const ymax = niceMax(Math.max(...hi, ...(opt.extra || [0])), opt.floor || 1);
  const A = axes(opt.xmax || S.meta.nh, ymax, { time: true, xmin: opt.xmin });
  let s = A.s;
  for (const th of opt.thresholds || []) {
    if (th.v > ymax) continue;
    s += `<line x1="${ML}" x2="${W - MR}" y1="${A.y(th.v)}" y2="${A.y(th.v)}" stroke="${th.c}" stroke-width="1.6" stroke-dasharray="${th.dash || ''}"/>`;
    s += `<text x="${W - MR - 2}" y="${A.y(th.v) - 3}" text-anchor="end" style="fill:${th.tc || th.c}">${th.label}</text>`;
  }
  s += `<path d="${bandOf(xs, lo, hi, A.x, A.y)}" fill="${css('--band')}" stroke="none"/>`;
  if (opt.ana && opt.ana.xs.length) s += `<path d="${pathOf(opt.ana.xs, opt.ana.ys, A.x, A.y)}" fill="none" stroke="${css('--ink')}" stroke-width="1.5"/>`;
  if (opt.det) s += `<path d="${pathOf(xs, opt.det, A.x, A.y)}" fill="none" stroke="${css('--ink2')}" stroke-width="1.3" stroke-dasharray="4 3"/>`;
  if (opt.alt && opt.alt.xs.length) s += `<path d="${pathOf(opt.alt.xs, opt.alt.ys, A.x, A.y)}" fill="none" stroke="${ALT_GREY}" stroke-width="1.1"/>`;
  s += `<path d="${pathOf(xs, mid, A.x, A.y)}" fill="none" stroke="${css('--accent')}" stroke-width="2"/>`;
  s += `<line class="xh" x1="0" x2="0" y1="${MT}" y2="${H - MB}" stroke="${css('--ink2')}" stroke-width="1" visibility="hidden"/>`;
  s += `<circle class="xd" r="3.5" fill="${css('--accent')}" stroke="${css('--panel')}" stroke-width="2" visibility="hidden"/>`;
  const div = document.createElement('div'); div.className = 'chart';
  div.innerHTML = `<div class="ct">${title}${opt.help ? help(opt.help) : ''}</div><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${title}">${s}</svg><div class="ro"></div>`;
  const svg = div.querySelector('svg'), ro = div.querySelector('.ro'), xh = svg.querySelector('.xh'), xd = svg.querySelector('.xd');
  const unit = opt.unit || '';
  const f = fmt({ weekday: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  const show = (ev) => {
    const r = svg.getBoundingClientRect();
    const px = (ev.clientX - r.left) * W / r.width;
    let best = 0;
    xs.forEach((h, i) => { if (Math.abs(A.x(h) - px) < Math.abs(A.x(xs[best]) - px)) best = i; });
    if (opt.ana && opt.ana.xs.length && px < A.x(xs[0]) - 2) {      // analysis part of an WRF-RRI Hydro chart
      let j = 0; opt.ana.xs.forEach((h, i) => { if (Math.abs(A.x(h) - px) < Math.abs(A.x(opt.ana.xs[j]) - px)) j = i; });
      const X = A.x(opt.ana.xs[j]), v = opt.ana.ys[j];
      xh.setAttribute('x1', X); xh.setAttribute('x2', X); xh.setAttribute('visibility', 'visible');
      xd.setAttribute('visibility', 'hidden');
      ro.textContent = `${f.format(hourLocal(opt.ana.xs[j]))} · ${opt.ana.label} ${v == null ? '–' : fmtQ(v)} ${unit}`;
      return;
    }
    const X = A.x(xs[best]);
    xh.setAttribute('x1', X); xh.setAttribute('x2', X); xh.setAttribute('visibility', 'visible');
    xd.setAttribute('cx', X); xd.setAttribute('cy', A.y(mid[best])); xd.setAttribute('visibility', 'visible');
    const d = opt.det ? ` · det ${opt.det[best].toFixed(1)}` : '';
    if (opt.labels) {                            // WRF-RRI Hydro: most likely (median) and the member range
      let alt = '';
      if (opt.alt && opt.alt.xs.length) { const j = opt.alt.xs.indexOf(xs[best]); if (j >= 0 && opt.alt.ys[j] != null) alt = ` · ${opt.alt.label} ${fmtQ(opt.alt.ys[j])}`; }
      ro.textContent = `${f.format(hourLocal(xs[best]))} · ${opt.labels[0]} ${fmtQ(mid[best])} · ${opt.labels[1]} ${fmtQ(lo[best])}–${fmtQ(hi[best])}${alt} ${unit}`;
      return;
    }
    ro.textContent = `${f.format(hourLocal(xs[best]))} · p10 ${lo[best].toFixed(1)} · p50 ${mid[best].toFixed(1)} · p90 ${hi[best].toFixed(1)}${d} ${unit}`;
  };
  svg.addEventListener('pointermove', show);
  svg.addEventListener('pointerleave', () => { xh.setAttribute('visibility', 'hidden'); xd.setAttribute('visibility', 'hidden'); ro.textContent = ''; });
  return div;
}

function probChart(vals) {               // vals[day][thr] in %
  const A = axes(3, 100);
  const cols = [css('--y25'), css('--o50'), css('--r100')];
  let s = A.s.replace(/>(\d+)<\/text>/g, '>$1%</text>');
  const gw = (W - ML - MR) / 3, bw = gw / 4.6;
  vals.forEach((d, k) => {
    const gx = ML + gw * k;
    if (k === S.period) s += `<rect x="${gx + 2}" y="${MT}" width="${gw - 4}" height="${H - MT - MB}" fill="${css('--soft')}"/>`;
    d.forEach((v, q) => {
      const x0 = gx + gw / 2 - 1.5 * bw - 2 + q * (bw + 2), y0 = A.y(v), h = H - MB - y0;
      if (h > 0) s += `<path d="M${x0},${H - MB}V${y0 + Math.min(4, h)}q0,-4 4,-4h${bw - 8}q4,0 4,4V${H - MB}Z" fill="${cols[q]}"/>`;
      s += `<text x="${x0 + bw / 2}" y="${y0 - 3}" text-anchor="middle" style="fill:${css('--ink')}">${Math.round(v)}</text>`;
    });
    s += `<text x="${gx + gw / 2}" y="${H - 6}" text-anchor="middle">${t('Day')} ${k + 1}</text>`;
  });
  const div = document.createElement('div'); div.className = 'chart';
  div.innerHTML = `<div class="ct">${t('Share of members reaching each amount')}${help('probbars')}</div>
    <div class="key">${S.meta.thresholds.map((th, q) => `<span><i style="background:${cols[q]}"></i>≥ ${th} mm</span>`).join('')}</div>
    <svg viewBox="0 0 ${W} ${H}" role="img">${s}</svg>`;
  return div;
}

/* ---------------------------------------------------------------- right panel */
async function refreshDetail() {
  const el = $('detail');
  if (S.sel && S.sel.kind === 'whp' && !(isWH(S.prod) && S.wh && S.wh.points.some((p) => p.id === S.sel.id))) S.sel = null;
  if (S.sel && S.sel.kind === 'whr' && !(isWH(S.prod) && S.wh && S.wh.reaches && S.whGeo)) S.sel = null;
  if (S.sel && S.sel.kind !== 'whp' && S.sel.kind !== 'whr' && isWH(S.prod)) S.sel = null;
  if (!S.sel && isWH(S.prod)) {
    if (!S.wh) { el.innerHTML = `<h4>${t('WRF-Hydro')}</h4><p class="note">${WH_TAG()} ${t('wh not available')}</p>`; return; }
    S.sel = { kind: 'whp', id: S.wh.points.some((p) => p.id === 'Guayas_Guayaquil') ? 'Guayas_Guayaquil' : S.wh.points[0].id };
  }
  if (S.sel && S.sel.kind === 'whp') return whDetail(el);
  if (S.sel && S.sel.kind === 'whr') return whReachDetail(el);
  if (!S.sel) {
    if (isRRI(S.prod) && S.rri && S.rri.points.some((p) => p.id === 'Guayas_Guayaquil')) {
      S.sel = { kind: 'rrip', id: 'Guayas_Guayaquil' };
    } else if (isRRI(S.prod)) {
      el.innerHTML = `<h4>${t('WRF-RRI Hydro')}</h4><p class="note">${t('rri not available')}</p>`; return;
    } else if (isGG(S.prod)) {
      S.sel = { kind: 'river', id: 670063921, label: t('Guayas River at Guayaquil') };
    } else {
      const g = S.geo.seats.features.find((f) => f.properties.id === 'Guayaquil').geometry.coordinates;
      S.sel = { kind: 'point', lnglat: g, cell: cellOf(g[0], g[1]), name: 'Guayaquil' };
    }
  }
  const rriSel = S.sel.kind === 'rri' || S.sel.kind === 'rrip';
  if ((S.sel.kind === 'river' && !isGG(S.prod)) || (rriSel && !isRRI(S.prod))) { S.sel = null; return refreshDetail(); }
  if (rriSel && !(S.rri && (S.sel.kind === 'rrip' ? S.rri.points.some((p) => p.id === S.sel.id) : S.rri.reaches.some((r) => r.id === S.sel.id)))) { S.sel = null; return refreshDetail(); }
  if ((S.sel.kind === 'point' || S.sel.kind === 'canton') && isRiver(S.prod)) { S.sel = null; return refreshDetail(); }
  if (S.sel.kind === 'canton' && !(S.cser && S.cser[S.sel.id])) { S.sel = null; return refreshDetail(); }
  el.innerHTML = `<p class="sub">${t('Loading…')}</p>`;
  if (S.sel.kind === 'river') return riverDetail(el);
  if (rriSel) return rriDetail(el);
  if (S.prod === 'wsoil') return soilDetail(el);
  let ser, probVals;
  if (S.sel.kind === 'canton') {
    ser = S.cser[S.sel.id];
    const row = S.meta.cantons.find((c) => c.id === S.sel.id);
    probVals = [0, 1, 2].map((k) => row.per[k].slice(2, 5));
    el.innerHTML = `<h4>${t('canton')} ${S.sel.name}</h4><div class="sub">${t('Canton average')} · ${prodLabel(S.prod)}</div>` +
      `<p class="cnote">${t('cantonavg note')}</p>` +
      (row.loc ? `<p class="cnote"><b>${t('Localized heavy rain')}:</b> ${[0, 1, 2].map((k) => `${periodName(k)} ${t('locline', { a: row.loc[k][0], b: row.loc[k][1], c: row.loc[k][2], d: row.loc[k][3] })}`).join(' · ')}</p>` : '');
  } else {
    const { lnglat, cell } = S.sel;
    ser = await pointSeries(cell.j, cell.i);
    probVals = [0, 1, 2].map((k) => S.meta.thresholds.map((th) => fieldAt('pe' + String(th).padStart(3, '0'), k, cell.j, cell.i)));
    const cant = cantonAt(lnglat[0], lnglat[1]);
    const where = S.sel.name || (cant ? `${t('canton')} ${cant}` : '');
    el.innerHTML = `<h4>${where || t('Rain')}</h4><div class="sub">${t('Point forecast')} · ${lnglat[1].toFixed(3)}°, ${lnglat[0].toFixed(3)}° · ${prodLabel(S.prod)}</div>` +
      `<p class="cnote">${t('point note')}</p>`;
  }
  const xs = Array.from({ length: S.meta.nh }, (_, h) => h + 1);
  const key = `<div class="key"><span><i style="background:${css('--accent')}"></i>${t('median')}</span><span><i style="background:${css('--band')}"></i>${t('p10–p90 range')}</span></div>`;
  if (S.prod === 'w50') {
    el.insertAdjacentHTML('beforeend', key);
    el.appendChild(bandChart(t('Hourly max 10 m wind (m/s)'), xs, ser.w10, ser.w50, ser.w90, { floor: 5, unit: 'm/s', help: 'windts' }));
    el.insertAdjacentHTML('beforeend', `<p class="note">${t('wind note')}</p>`);
  } else if (isProb(S.prod)) {
    el.appendChild(probChart(probVals));
    const n = S.meta.members.length;
    el.insertAdjacentHTML('beforeend', `<p class="note">${t('likelihood note', { n, p: Math.round(1000 / n) / 10 })}</p>`);
  } else {
    el.insertAdjacentHTML('beforeend', key);
    el.appendChild(bandChart(t('Hourly rain (mm)'), xs, ser.r10, ser.r50, ser.r90, { floor: 2, unit: 'mm', help: 'hourly' }));
    el.insertAdjacentHTML('beforeend', `<p class="note">${t('accum note')}</p>`);
    const th = [[25, '--y25'], [50, '--o50'], [100, '--r100']].map(([v, c]) => ({ v, c: css(c), tc: css('--ink2'), label: v + ' mm' }));
    el.appendChild(bandChart(t('Accumulated rain (mm)'), xs, ser.a10, ser.a50, ser.a90, { floor: 10, unit: 'mm', thresholds: th, help: 'accum' }));
  }
}

/* TEST: WRF-RRI Hydro reach or forecast point. */
async function rriDetail(el) {
  const R = S.rri, isPt = S.sel.kind === 'rrip';
  const r = isPt ? R.points.find((p) => p.id === S.sel.id) : R.reaches.find((x) => x.id === S.sel.id);
  const f = isPt ? null : S.rriGeo.features.find((x) => x.properties.id === S.sel.id);
  const area = f && f.properties.km2 ? ` · ${t('drainage area')} ${Math.round(f.properties.km2).toLocaleString(S.lang === 'es' ? 'es-EC' : 'en-US')} km²` : '';
  const title = isPt ? t(r.name) : (r.tidal ? t('Estuary reach') : t('River reach'));
  const sel0 = S.sel, alt = (r.tidal || S.prod === 'fprob') ? null : await whAltFor(S.sel);
  if (S.sel !== sel0) return;                                        // the selection changed while loading
  el.innerHTML = `<h4>${title}</h4><div class="sub">${area.replace(/^ · /, '')}</div><p class="cnote">${rriCycleNote()}</p>`;
  if (S.prod === 'fprob' && R.flood && R.flood.km2_50 != null)
    el.insertAdjacentHTML('beforeend', `<p class="cnote"><b>${t('Flood probability')}:</b> ${t('fprob area', { a: fmtQ(R.flood.km2_50) })}</p>`);
  // status badges for the three days: tidal -> 25-h mean only; La Capilla -> gauge return period; else vs the 30-day max
  const badge = (k) => {
    const [v, st, ratio] = r.per[k];
    let line;
    if (st === -1 && v == null) line = t('beyond the WRF-RRI Hydro forecast');
    else if (st === 2) line = t('25-h mean');
    else if (st === -1) line = t('no data');
    else line = st === 1 ? t('{r}× the 30-day max', { r: ratio.toFixed(ratio < 1.1 ? 2 : 1).replace('.', S.lang === 'es' ? ',' : '.') })
      : st === 3 ? t('above the 30-day p90 ({p}% of the max)', { p: Math.round(ratio * 100) })
      : t('{p}% of the 30-day max', { p: Math.round(ratio * 100) });
    const dot = RSTC[st] && st !== 2 ? `<i class="sdot" style="background:${RSTC[st]}"></i>` : '';
    line = dot + line;
    const name = fmt({ weekday: 'short', day: 'numeric' }).format(localDate(S.meta.periods[k].start_local));
    return `<div class="badge">${name}<b>${v == null ? '–' : fmtQ(v)}</b>${line}</div>`;
  };
  el.insertAdjacentHTML('beforeend', `<div class="ct" style="font-size:12px;font-weight:600;color:var(--ink2)">${t('Most likely peak flow (m³/s)')}${help('badges')}</div><div class="badges">${[0, 1, 2].map(badge).join('')}</div>`);
  if (r.rp) {
    const rp = r.rp, T = (v) => v >= 100 ? '>100' : String(Math.max(1, Math.round(v)));
    const o = { t: T(rp.T_med), a: T(rp.T_min), b: T(rp.T_max), y: rp.years, per: rp.period.replace('-', '–'), k: String(rp.scale).replace('.', S.lang === 'es' ? ',' : '.'), q2: fmtQ(rp.q2), q10: fmtQ(rp.q10) }; o.rg = t(o.a === o.b ? 'rgOne' : 'rgMany', { a: o.a, b: o.b });
    el.insertAdjacentHTML('beforeend', `<p class="cnote"><b>${t('La Capilla gauge record')}:</b> ${rp.T_med >= 2 ? t('rpT', o) : t('rpLo', o)}</p>`);
  }
  // hydrograph: hours from the WRF start; analysis (black) before the WRF-RRI Hydro forecast, then median + member range
  const ff = (a) => { let last = null; return a.map((v) => (v == null ? last : (last = v))).map((v) => (v == null ? 0 : v)); };
  const xs = r.med.map((_, i) => R.h0 + i);
  const ana = { xs: r.ana.map((_, i) => R.h0 - r.ana.length + i), ys: ff(r.ana), label: t('analysis') };
  const xmin = Math.min(0, R.h0 - Math.min(r.ana.length, 24));
  ana.ys = ana.ys.filter((_, i) => ana.xs[i] >= xmin); ana.xs = ana.xs.filter((h) => h >= xmin);
  const th = r.ana_max ? [{ v: r.ana_max, c: RST.max, tc: css('--ink2'), label: t('30-day max'), dash: '5 3' }] : [];
  if (r.ana_p90) th.push({ v: r.ana_p90, c: RST.p90, tc: css('--ink2'), label: t('30-day p90'), dash: '2 3' });
  if (r.rp) th.push({ v: r.rp.q2 / r.rp.scale, c: GYOR[1], tc: css('--ink2'), label: t('2-yr daily flow'), dash: '5 3' });
  const hi = ff(r.hi), dmax = Math.max(...hi);
  const thr = th.filter((x) => x.v <= dmax * 2);
  el.insertAdjacentHTML('beforeend', `<div class="key"><span><i style="background:${css('--accent')}"></i>${t('most likely (median)')}</span><span><i style="background:${css('--band')}"></i>${t('range of the {n} members', { n: R.n })}</span>${ana.xs.length ? `<span><i style="background:${css('--ink')}"></i>${t('analysis')}</span>` : ''}${alt ? `<span><i style="background:${ALT_GREY};height:2px"></i>${t('WRF-Hydro (median)')}</span>` : ''}</div>`);
  if (alt) { alt.ys = alt.ys.map((v) => (v == null ? null : v)); const k = alt.ys.map((v, i) => v != null && alt.xs[i] >= xmin);
    alt.xs = alt.xs.filter((_, i) => k[i]); alt.ys = alt.ys.filter((_, i) => k[i]); }
  el.appendChild(bandChart(t(r.tidal ? 'Discharge, 25-h mean (m³/s)' : 'Discharge (m³/s)'), xs, ff(r.lo), ff(r.med), hi,
    { floor: 1, unit: 'm³/s', help: 'hydro', xmin, xmax: Math.max(S.meta.nh, R.h0 + R.nh - 1), ana, labels: [t('most likely'), t('range')],
      thresholds: thr, alt, extra: [...thr.map((x) => x.v), ...ana.ys, ...(alt ? alt.ys : [])] }));
  const end = fmt({ weekday: 'long', hour: '2-digit', minute: '2-digit' }).format(rriEnd());   // (RRI panel)
  if (alt) el.insertAdjacentHTML('beforeend', `<p class="note">${t('wh alt note')}</p>`);
}

/* TEST: WRF-Hydro (experimental) forecast point or reach, mirroring the WRF-RRI Hydro detail: status badges per period
 * (peak vs the 30-day analysis p90 and max; La Capilla: gauge return period), the hydrograph, RRI's hydrograph for the
 * same point and cycle where RRI has one (display only, the models are not coupled), and -- outside RRI's lowlands --
 * an "estimated stage" option from the HAND synthetic rating curves (m above the normal water level). */
const whFF = (a) => { let last = null; return a.map((v) => (v == null ? last : (last = v))).map((v) => (v == null ? 0 : v)); };
const fmtM = (v) => v == null ? '–' : v.toFixed(1).replace('.', S.lang === 'es' ? ',' : '.');
function whBadges(r, hper, helpKey) {
  const badge = (k) => {
    const [v, st, ratio] = r.per[k] || [null, -1, null];
    let line = st === 2 ? t('wh tidal badge') : st === -1 ? (v == null ? t('beyond the WRF-Hydro forecast') : t('no data'))
      : st === 1 ? t('{r}× the 30-day max', { r: ratio.toFixed(ratio < 1.1 ? 2 : 1).replace('.', S.lang === 'es' ? ',' : '.') })
      : st === 3 ? t('above the 30-day p90 ({p}% of the max)', { p: Math.round(ratio * 100) }) : t('{p}% of the 30-day max', { p: Math.round(ratio * 100) });
    const dot = RSTC[st] && st !== 2 ? `<i class="sdot" style="background:${RSTC[st]}"></i>` : '';
    const hs = hper && hper[k] != null ? `<div class="hst">${t('stage ≈ {h} m', { h: fmtM(hper[k]) })}</div>` : '';
    const name = fmt({ weekday: 'short', day: 'numeric' }).format(localDate(S.meta.periods[k].start_local));
    return `<div class="badge">${name}<b>${v == null ? '–' : fmtQ(v)}</b>${dot}${line}${hs}</div>`;
  };
  return `<div class="ct" style="font-size:12px;font-weight:600;color:var(--ink2)">${t('Most likely peak flow (m³/s)')}${help(helpKey)}</div><div class="badges">${[0, 1, 2].map(badge).join('')}</div>`;
}
function whStageSwitch(el, has, redraw) {
  if (!has) { S.whStage = false; return; }
  el.insertAdjacentHTML('beforeend', `<div class="lseg"><button type="button" data-h="0" aria-pressed="${!S.whStage}">${t('Streamflow')}</button>` +
    `<button type="button" data-h="1" aria-pressed="${!!S.whStage}">${t('Estimated stage')}</button></div>`);
  el.querySelectorAll('.lseg button[data-h]').forEach((b) => { b.onclick = () => { S.whStage = b.dataset.h === '1'; redraw(); }; });
}
function whHydro(el, W_, ser, opt) {
  // ser: {med, lo, hi, ana} discharge; opt: {stage: {med, lo, hi, ana}|null, th: thresholds, extra: [], xmax}
  const xs = ser.med.map((_, i) => W_.h0 + i), xmin = Math.min(0, W_.h0 - 24);
  const mk = (a) => { const ys = whFF(a), x0 = W_.h0 - a.length; const o = { xs: [], ys: [], label: t('analysis') };
    ys.forEach((v, i) => { if (x0 + i >= xmin) { o.xs.push(x0 + i); o.ys.push(v); } }); return o; };
  const st = S.whStage && opt.stage;
  const S_ = st ? opt.stage : ser, ana = mk(S_.ana || []);
  const hi = whFF(S_.hi);
  el.insertAdjacentHTML('beforeend', `<div class="key"><span><i style="background:${css('--accent')}"></i>${t('most likely (median)')}</span><span><i style="background:${css('--band')}"></i>${t('range of the {n} members', { n: W_.n })}</span>${ana.xs.length ? `<span><i style="background:${css('--ink')}"></i>${t('analysis')}</span>` : ''}</div>`);
  if (st) {
    el.appendChild(bandChart(t('Estimated stage above normal (m), from synthetic rating curves'), xs, whFF(S_.lo), whFF(S_.med), hi,
      { floor: 0.5, unit: 'm', help: 'whstage', xmin, xmax: opt.xmax, ana, labels: [t('most likely'), t('range')], extra: ana.ys }));
    el.insertAdjacentHTML('beforeend', `<p class="note">${t('wh stage note', { q: fmtQ(opt.qref) })}</p>`);
    return;
  }
  const thr = (opt.th || []).filter((x) => x.v <= Math.max(...hi) * 2);
  el.appendChild(bandChart(t('Discharge, WRF-Hydro (m³/s)'), xs, whFF(S_.lo), whFF(S_.med), hi,
    { floor: 1, unit: 'm³/s', help: 'whflow', xmin, xmax: opt.xmax, ana, labels: [t('most likely'), t('range')], thresholds: thr,
      extra: [...thr.map((x) => x.v), ...ana.ys, ...(opt.extra || [])] }));
}
function whThresholds(r) {
  if (r.tidal || r.est) return [];             // tidal: no comparison with past flows (as the RRI panel)
  const th = r.ana_max ? [{ v: r.ana_max, c: RST.max, tc: css('--ink2'), label: t('30-day max'), dash: '5 3' }] : [];
  if (r.ana_p90) th.push({ v: r.ana_p90, c: RST.p90, tc: css('--ink2'), label: t('30-day p90'), dash: '2 3' });
  if (r.rp) th.push({ v: r.rp.q2 / r.rp.scale, c: GYOR[1], tc: css('--ink2'), label: t('2-yr daily flow'), dash: '5 3' });
  return th;
}
function whDetail(el) {
  const W_ = S.wh, r = W_.points.find((p) => p.id === S.sel.id);
  el.innerHTML = `<h4>${t(r.name)}</h4><div class="sub">${t('WRF-Hydro')} · ${WH_TAG()}</div><p class="cnote">${whNote()}</p>`;
  const stg = r.stage && r.stage.med ? r.stage : null;
  el.insertAdjacentHTML('beforeend', whBadges(r, stg ? stg.per : null, S.prod === 'hstat' ? 'whstat' : 'whflow'));
  if (r.rp) {
    const rp = r.rp, T = (v) => v >= 100 ? '>100' : String(Math.max(1, Math.round(v)));
    const o = { t: T(rp.T_med), a: T(rp.T_min), b: T(rp.T_max), y: rp.years, per: rp.period.replace('-', '–'), k: String(rp.scale).replace('.', S.lang === 'es' ? ',' : '.'), q2: fmtQ(rp.q2), q10: fmtQ(rp.q10) }; o.rg = t(o.a === o.b ? 'rgOne' : 'rgMany', { a: o.a, b: o.b });
    el.insertAdjacentHTML('beforeend', `<p class="cnote"><b>${t('La Capilla gauge record')}:</b> ${rp.T_med >= 2 ? t('rpT', o) : t('rpLo', o)} ${t('wh rp note')}</p>`);
  }
  if (r.tidal || r.est || (r.rri && r.rri.tidal)) el.insertAdjacentHTML('beforeend', `<p class="cnote">${t('wh estuary note')}</p>`);
  if (r.stage && r.stage.lowland) el.insertAdjacentHTML('beforeend', `<p class="cnote">${t('wh stage lowland')}</p>`);
  const R = r.rri, rhi = R ? whFF(R.hi) : [];
  const xmax = Math.max(S.meta.nh, W_.h0 + W_.nh - 1, R ? R.h0 + R.med.length - 1 : 0);
  const box = document.createElement('div'); el.appendChild(box);
  const draw = () => {
    box.innerHTML = '';
    whStageSwitch(box, !!stg, draw);
    whHydro(box, W_, r, { stage: stg, th: whThresholds(r), extra: rhi, xmax, qref: stg && stg.q_ref });
    if (R && !S.whStage) {
      const rx = R.med.map((_, i) => R.h0 + i), xmin = Math.min(0, W_.h0 - 24);
      box.appendChild(bandChart(t(R.tidal ? 'Discharge, WRF-RRI Hydro, 25-h mean (m³/s)' : 'Discharge, WRF-RRI Hydro (m³/s)'), rx, whFF(R.lo), whFF(R.med), rhi,
        { floor: 1, unit: 'm³/s', help: 'hydro', xmin, xmax, labels: [t('most likely'), t('range')], extra: [...whFF(r.hi), ...whThresholds(r).map((x) => x.v)] }));
      box.insertAdjacentHTML('beforeend', `<p class="note">${t('wh rri compare note')}${R.tidal ? ' ' + t('wh tidal note') : ''}</p>`);
    } else if (r.basin === 'south' && !S.whStage) box.insertAdjacentHTML('beforeend', `<p class="note">${t('wh south note')}</p>`);
    box.insertAdjacentHTML('beforeend', `<p class="note">${t('wh note', { n: W_.n, d: W_.ana_days })}</p>`);
  };
  draw();
}
async function whReachSeries(id) {
  const W_ = S.wh, B = W_.reach_bin;
  if (!S.whBin || S.whBin.cycle !== W_.cycle) S.whBin = { cycle: W_.cycle, b: await getBytes('wrfh/' + B.file) };
  const nc = B.shape[1], nt = W_.nh, u = new Uint16Array(S.whBin.b.buffer, S.whBin.b.byteOffset + id * nc * 2, nc);
  const d = (a) => Array.from(a, (v) => (v === 65535 ? null : Math.expm1(v / 1000)));
  return { med: d(u.subarray(0, nt)), lo: d(u.subarray(nt, 2 * nt)), hi: d(u.subarray(2 * nt, 3 * nt)), ana: d(u.subarray(3 * nt, 3 * nt + 48)) };
}
async function whSrc() {
  if (!S.whSrc) {
    const [j, b] = await Promise.all([getJSON('wrfh/static/src.json'), getBytes('wrfh/static/src.bin.gz')]);
    S.whSrc = { j, u: new Uint16Array(b.buffer, b.byteOffset, b.byteLength / 2) };
  }
  return S.whSrc;
}
function whToStage(src, id, qref, arr) {
  const ns = src.j.shape[1], H = src.j.stages, Q = Array.from(src.u.subarray(id * ns, (id + 1) * ns), (v) => Math.expm1(v / 1000));
  return arr.map((q) => {
    if (q == null) return null;
    const x = Math.max(q - qref, 0);
    if (x <= Q[0]) return H[0];
    for (let i = 1; i < ns; i++) if (x <= Q[i]) return Q[i] > Q[i - 1] ? H[i - 1] + (H[i] - H[i - 1]) * (x - Q[i - 1]) / (Q[i] - Q[i - 1]) : H[i];
    return H[ns - 1];
  });
}
async function whReachDetail(el) {
  const W_ = S.wh, id = S.sel.id, r = W_.reaches[id];
  const f = S.whGeo.features.find((x) => x.properties.id === id);
  const area = f && f.properties.km2 ? ` · ${t('drainage area')} ${Math.round(f.properties.km2).toLocaleString(S.lang === 'es' ? 'es-EC' : 'en-US')} km²` : '';
  el.innerHTML = `<h4>${t(f && f.properties.lake ? 'Reservoir reach' : (r.tidal || r.est) ? 'Estuary reach' : 'River reach')}</h4><div class="sub">${t('WRF-Hydro')}${area} · ${WH_TAG()}</div><p class="cnote">${whNote()}</p>`;
  el.insertAdjacentHTML('beforeend', whBadges(r, r.hper || null, S.prod === 'hstat' ? 'whstat' : 'whflow'));
  if (r.tidal || r.est) el.insertAdjacentHTML('beforeend', `<p class="cnote">${t('wh estuary note')}</p>`);
  if (!r.hper) el.insertAdjacentHTML('beforeend', `<p class="cnote">${t('wh reach no stage')}</p>`);
  let ser;
  try { ser = await whReachSeries(id); } catch (e) { el.insertAdjacentHTML('beforeend', `<p class="note">${t('no data')}</p>`); return; }
  let stg = null;
  if (r.hper && r.qref != null) {
    try { const src = await whSrc(); const cv = (a) => whToStage(src, id, r.qref, a).map((v) => v == null ? null : Math.round(v * 100) / 100);
      stg = { med: cv(ser.med), lo: cv(ser.lo), hi: cv(ser.hi), ana: cv(ser.ana) }; } catch (e) { stg = null; }
  }
  if (S.sel.kind !== 'whr' || S.sel.id !== id) return;              // the selection changed while loading
  const box = document.createElement('div'); el.appendChild(box);
  const xmax = Math.max(S.meta.nh, W_.h0 + W_.nh - 1);
  const draw = () => {
    box.innerHTML = '';
    whStageSwitch(box, !!stg, draw);
    whHydro(box, W_, ser, { stage: stg, th: whThresholds(r), xmax, qref: r.qref });
    box.insertAdjacentHTML('beforeend', `<p class="note">${t('wh note', { n: W_.n, d: W_.ana_days })}</p>`);
  };
  draw();
}

/* TEST: WRF soil moisture at a point (3 km cell) or canton mean: p10/p50/p90 across WRF members at hour 0 and period ends */
function soilDetail(el) {
  const sel = S.sel, isC = sel.kind === 'canton';
  const name = isC ? `${t('canton')} ${sel.name}` : (sel.name || (cantonAt(sel.lnglat[0], sel.lnglat[1]) ? `${t('canton')} ${cantonAt(sel.lnglat[0], sel.lnglat[1])}` : t('Point forecast')));
  el.innerHTML = `<h4>${name}</h4><div class="sub">${isC ? t('Canton average') : t('Point forecast')} · ${prodLabel('wsoil')}</div>`;
  if (!S.soil) { el.insertAdjacentHTML('beforeend', `<p class="note">${t('soil not available')}</p>`); return; }
  const H = S.soil.hours;
  let rows = null;
  if (isC) rows = S.soil.cantons[sel.id] || null;
  else if (sel.cell) { rows = H.map((_, k) => [0, 1, 2].map((st) => soilAt(k, st, sel.cell.j, sel.cell.i))); if (rows.some((r) => r.includes(null))) rows = null; }
  if (!rows) { el.insertAdjacentHTML('beforeend', `<p class="note">${t('soil no land')}</p>`); return; }
  const ctr = soilMean() ? t('ensemble mean') : t('median');
  const key = `<div class="key"><span><i style="background:${css('--accent')}"></i>${ctr}</span><span><i style="background:${css('--band')}"></i>${t('p10–p90 range')}</span></div>`;
  el.insertAdjacentHTML('beforeend', key);
  el.appendChild(bandChart(t('Soil moisture, top 10 cm (% of saturation)'), H, rows.map((r) => r[0]), rows.map((r) => r[1]), rows.map((r) => r[2]),
    { floor: 100, unit: '%', help: soilMean() ? 'wsoilmean' : 'wsoil', xmin: 0, labels: [ctr, 'p10–p90'] }));
  el.insertAdjacentHTML('beforeend', `<p class="note">${t(soilMean() ? 'soil note mean' : 'soil note', { n: S.soil.members.length, x: S.soil.excluded.length ? t('soil mpas note') : '' })}</p>`);
}

function riverDetail(el) {
  const id = S.sel.id, f = S.riverGeo.features.find((x) => x.properties.id === id);
  const r = S.rivers && S.rivers.reaches[id];
  const label = S.sel.label || `${t('Reach')} ${id}`;
  const area = f && f.properties.km2 ? ` · ${t('drainage area')} ${Math.round(f.properties.km2).toLocaleString()} km²` : '';
  el.innerHTML = `<h4>${label}</h4><div class="sub">${t('GEOGLOWS (provisional, global model)')} · ${S.rivers ? S.rivers.cycle.slice(0, 8) + ' 00Z' : ''}${area}</div>` +
    `<p class="cnote">${t('gg panel note')}</p>`;
  if (!r) { el.insertAdjacentHTML('beforeend', `<p class="sub">${t('no data')}</p>`); return; }
  const rpT = S.meta.rp_years;
  const badge = (k) => {
    const [v, p, c] = r.per[k];
    const rp = c == null ? t('no data') : c === 0 ? t('below 2 yr') : `≥ ${rpT[c - 1]} ${t('yr')}`;
    return `<div class="badge">${fmt({ weekday: 'short', day: 'numeric' }).format(localDate(S.meta.periods[k].start_local))}<b>P${p == null ? '–' : Math.round(p)}</b>${rp}</div>`;
  };
  el.insertAdjacentHTML('beforeend', `<div class="ct" style="font-size:12px;font-weight:600;color:var(--ink2)">${t('Peak daily flow')}${help('ggbadges')}</div><div class="badges">${[0, 1, 2].map(badge).join('')}</div>`);
  const xs = r.p50.map((_, i) => i * S.rivers.step_h);
  const rpv = f && f.properties.rp ? f.properties.rp : [];
  const det = r.det && r.det.every((v) => v != null) ? r.det : null;
  const dmax = Math.max(...r.p90, ...(det || []));
  const th = rpv.map((v, i) => ({ v, c: rpColor(i + 1), tc: css('--ink2'), label: `${rpT[i]} ${t('yr')}`, dash: '5 3' }))
    .filter((x) => x.v <= dmax * 2.5);
  el.insertAdjacentHTML('beforeend', `<div class="key"><span><i style="background:${css('--accent')}"></i>${t('ensemble median')}</span><span><i style="background:${css('--band')}"></i>${t('p10–p90 range')}</span><span><i style="background:${css('--ink2')}"></i>${t('deterministic (HRES)')}</span></div>`);
  el.appendChild(bandChart(t('Discharge (m³/s)'), xs, r.p10, r.p50, r.p90,
    { floor: 1, unit: 'm³/s', det, help: 'gghydro', thresholds: th, extra: th.map((x) => x.v) }));
  el.insertAdjacentHTML('beforeend', `<p class="note">${t('river note')}</p>`);
}

/* ---------------------------------------------------------------- boot */
function renderAll() {
  if (window.obsText) window.obsText();
  applyLang(); renderHeader(); renderSummary(); renderDays(); renderTable(); renderProds(); renderLegend();
}

async function init() {
  try { S.lang = localStorage.getItem('tg.lang') || 'es'; } catch (e) { /* storage blocked */ }
  const qp = new URLSearchParams(location.search);
  if (qp.get('lang') === 'en' || qp.get('lang') === 'es') S.lang = qp.get('lang');
  if (PRODUCTS.some((g) => g.items.some((i) => i[0] === qp.get('prod')))) S.prod = qp.get('prod');
  else if (/^nb(025|050|100)$/.test(qp.get('prod') || '')) S.prod = 'pe' + qp.get('prod').slice(2);   // retired 12 km likelihood links
  else if (qp.get('prod') === 'hinund') S.prod = 'fprob';   // retired WRF-Hydro inundation link -> WRF-RRI Hydro flood probability
  else if (qp.get('prod') === 'flow' || qp.get('prod') === 'hflow') S.prod = 'flow';      // WRF-Hydro map views retired (2026-11-29)
  else if (qp.get('prod') === 'rstat' || qp.get('prod') === 'hstat') S.prod = 'rstat';
  if (/^[1-4]$/.test(qp.get('day') || '')) S.period = +qp.get('day') - 1;
  LANG = S.lang;
  let latest;
  try {
    latest = await getJSON('data/latest.json');
    [S.geo, S.riverGeo] = await Promise.all([getJSON('data/static/geo.json'), getJSON('data/static/rivers.json')]);
    await loadCycle(latest.cycle);
    loadOpsNote();
  } catch (e) {
    console.error(e);
    document.querySelector('main').innerHTML = `<div class="err">${t('Could not load the forecast data. Reload the page in a few minutes.')}</div>`;
    return;
  }
  const sel = $('cycle');
  for (const c of latest.cycles) {
    const o = document.createElement('option'); o.value = c;
    o.textContent = `${c.slice(0, 4)}-${c.slice(4, 6)}-${c.slice(6, 8)} ${c.slice(8)}Z`; sel.appendChild(o);
  }
  sel.value = latest.cycle;
  sel.onchange = async () => { await loadCycle(sel.value); S.sel = null; renderAll(); drawField(); refreshDetail(); if (window.obsCycle) window.obsCycle(); };
  $('lang').onclick = () => {
    S.lang = S.lang === 'es' ? 'en' : 'es';
    try { localStorage.setItem('tg.lang', S.lang); } catch (e) { /* ignore */ }
    if (S.sel && S.sel.label) S.sel.label = t('Guayas River at Guayaquil');
    mergeRRI(); mergeWH(); renderAll(); refreshDetail();
  };
  $('theme').onclick = () => {
    const r = document.documentElement;
    r.dataset.theme = r.dataset.theme === 'dark' ? 'light' : 'dark';
    if (S.map) { const c = S.map.getCenter(), z = S.map.getZoom(); S.map.setStyle(baseStyle()); S.map.once('styledata', () => { addLayers(); S.map.jumpTo({ center: c, zoom: z }); }); }
    refreshDetail();
  };
  renderAll();
  refreshDetail();

  const probe = document.createElement('canvas');
  if (!(probe.getContext('webgl2') || probe.getContext('webgl'))) {
    $('map').innerHTML = `<div class="err">${t('Your browser could not start the map (WebGL is unavailable). Try another browser or disable fingerprinting protection for this site.')}</div>`;
    return;
  }
  // TEST (Steve, 2026-11-26): first load fits the Guayas basin (HydroBASINS L6, static geo.json) for every product; product
  // buttons never re-zoom.  The page has no URL-driven map view to preserve; the province is the fallback without a basin.
  const b = turfBounds(S.geo.province.geometry);   // (Steve, 2026-11-27): default provincial view, as in the FSG-UIUC agreement
  S.map = new maplibregl.Map({ container: 'map', style: baseStyle(), bounds: b, fitBoundsOptions: { padding: { top: 12, right: 12, left: 12, bottom: 64 } }, preserveDrawingBuffer: true,
    attributionControl: { compact: true }, dragRotate: false, pitchWithRotate: false });
  S.map.touchZoomRotate.disableRotation();
  S.map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-left');
  S.map.on('load', () => { addLayers(); });
  S.map.on('click', onClick);
  S.map.on('mousemove', (e) => {
    const river = isRiver(S.prod) && S.map.getLayer('riv-hit') &&
      S.map.queryRenderedFeatures([[e.point.x - 6, e.point.y - 6], [e.point.x + 6, e.point.y + 6]], { layers: (isGG(S.prod) ? ['riv-hit'] : isWH(S.prod) ? ['whp', 'whr-hit'] : ['rri-hit', 'rrip']).filter((l) => S.map.getLayer(l)) }).length;
    S.map.getCanvas().style.cursor = (!isRiver(S.prod) || river) ? 'pointer' : '';
  });
}
function turfBounds(g) {
  let x0 = 180, y0 = 90, x1 = -180, y1 = -90;
  const walk = (c) => { if (typeof c[0] === 'number') { x0 = Math.min(x0, c[0]); x1 = Math.max(x1, c[0]); y0 = Math.min(y0, c[1]); y1 = Math.max(y1, c[1]); } else c.forEach(walk); };
  walk(g.coordinates);
  return [[x0, y0], [x1, y1]];
}
const READY = init();
