'use strict';
/* PNG downloads for the ensemble box: canton table, map, right-panel charts.
 * Each image is framed like the page: blue group band, title, run line, content, CliMAS source with logo. */
const PNG_LOGO = new Image(); PNG_LOGO.src = 'assets/climas-logo.png';
const PC = { bg: '#fbfbfa', panel: '#ffffff', ink: '#15150f', ink2: '#55554c', line: '#e3e3dc', ens: '#0b3d91',
  y25: '#f5d327', o50: '#f08a1c', r100: '#d7261e' };
const PFONT = '"Source Sans 3", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
const SC = 2;                                            // export at 2x for sharp text

function frame(body, title, file, opt = {}) {
  const band = opt.band || t('WRF ensemble').toUpperCase(), color = opt.color || PC.ens, stamp = opt.stamp || $('stamp').textContent;
  const pad = 18 * SC, top = 86 * SC, foot = 58 * SC;
  const m = document.createElement('canvas').getContext('2d');           // size the frame to its longest line
  m.font = `600 ${17 * SC}px ${PFONT}`; let need = m.measureText(title).width;
  m.font = `${12.5 * SC}px ${PFONT}`; need = Math.max(need, m.measureText(stamp).width);
  m.font = `${11 * SC}px ${PFONT}`;
  need = Math.max(need, m.measureText(t('Unofficial forecast') + ' · ' + t('Always check INAMHI') + ' · elnino-ec.climas.illinois.edu/tablero-guayas').width + 50 * SC);
  const W = Math.ceil(Math.max(body.width + 2 * pad, need + 2 * pad, 560 * SC)), H = top + body.height + foot;
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const x = c.getContext('2d');
  x.fillStyle = PC.bg; x.fillRect(0, 0, W, H);
  x.fillStyle = color; x.fillRect(0, 0, W, 5 * SC);
  x.textBaseline = 'top';
  x.fillStyle = color; x.font = `700 ${12 * SC}px ${PFONT}`; x.fillText(band, pad, 16 * SC);
  x.fillStyle = PC.ink; x.font = `600 ${17 * SC}px ${PFONT}`; x.fillText(title, pad, 34 * SC);
  x.fillStyle = PC.ink2; x.font = `${12.5 * SC}px ${PFONT}`; x.fillText(stamp, pad, 58 * SC);
  const bx = Math.round((W - body.width) / 2);
  x.drawImage(body, bx, top);
  x.strokeStyle = PC.line; x.lineWidth = SC; x.strokeRect(bx + 0.5, top + 0.5, body.width - 1, body.height - 1);
  const fy = top + body.height + 14 * SC, lh = 28 * SC;
  x.fillStyle = PC.line; x.fillRect(0, fy - 6 * SC, W, SC);
  let tx = pad;
  if (PNG_LOGO.complete && PNG_LOGO.naturalWidth) {
    const lw = lh * PNG_LOGO.naturalWidth / PNG_LOGO.naturalHeight;
    x.drawImage(PNG_LOGO, pad, fy + 4 * SC, lw, lh); tx = pad + lw + 10 * SC;
  }
  x.fillStyle = PC.ink; x.font = `600 ${12 * SC}px ${PFONT}`; x.fillText(t('Source: CliMAS, University of Illinois'), tx, fy + 6 * SC);
  x.fillStyle = PC.ink2; x.font = `${11 * SC}px ${PFONT}`;
  x.fillText(t('Unofficial forecast') + ' · ' + t('Always check INAMHI') + ' · elnino-ec.climas.illinois.edu/tablero-guayas', tx, fy + 21 * SC);
  c.toBlob((blob) => {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a'); a.href = url; a.download = file; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60e3);
  }, 'image/png');
}

const perTag = () => (S.period < 3 ? `d${S.period + 1}` : S.period === 3 ? 'total' : `12h${S.period - 3}`);
const perText = () => `${periodName(S.period)} (${periodLabel(S.period)})`;

/* (1) Canton table, drawn directly so the whole list fits regardless of the panel's scroll. */
function pngTable() {
  const rows = S.meta.cantons.slice().sort((a, b) => b.per[S.period][1] - a.per[S.period][1]);
  const rh = 26 * SC, head = 30 * SC, cw = [250 * SC, 100 * SC, 100 * SC], W = cw[0] + cw[1] + cw[2], H = head + rows.length * rh + 34 * SC;
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const x = c.getContext('2d');
  x.fillStyle = PC.panel; x.fillRect(0, 0, W, H);
  x.textBaseline = 'middle';
  x.fillStyle = PC.ink2; x.font = `600 ${11 * SC}px ${PFONT}`;
  x.fillText(t('Canton').toUpperCase(), 12 * SC, head / 2);
  x.textAlign = 'right';
  x.fillText(t('Median').toUpperCase(), cw[0] + cw[1] - 12 * SC, head / 2);
  x.fillText('P90', W - 12 * SC, head / 2);
  x.fillStyle = PC.line; x.fillRect(0, head - SC, W, SC);
  rows.forEach((r, i) => {
    const y = head + i * rh;
    x.textAlign = 'left'; x.fillStyle = PC.ink; x.font = `${13 * SC}px ${PFONT}`;
    x.fillText(r.name, 12 * SC, y + rh / 2);
    [r.per[S.period][0], r.per[S.period][1]].forEach((v, k) => {
      const right = (k === 0 ? cw[0] + cw[1] : W) - 12 * SC, bw = 60 * SC, bh = 18 * SC;
      const col = v >= 100 ? PC.r100 : v >= 50 ? PC.o50 : v >= 25 ? PC.y25 : null;
      if (col) { x.fillStyle = col; x.fillRect(right - bw, y + (rh - bh) / 2, bw, bh); }
      x.textAlign = 'right'; x.fillStyle = v >= 100 ? '#ffffff' : PC.ink; x.font = `${12.5 * SC}px ${PFONT}`;
      x.fillText(v.toFixed(1), right - 6 * SC, y + rh / 2);
    });
    x.fillStyle = PC.line; x.fillRect(0, y + rh - SC, W, SC);
  });
  // color key in place of a footnote, so nothing runs past the edge
  const ky = H - 23 * SC; let kx = 12 * SC;
  x.textAlign = 'left'; x.font = `${11 * SC}px ${PFONT}`;
  x.fillStyle = PC.ink2; x.fillText(t('Canton mean, mm:'), kx, ky); kx += x.measureText(t('Canton mean, mm:')).width + 10 * SC;
  for (const [col, lab] of [[PC.y25, '≥ 25'], [PC.o50, '≥ 50'], [PC.r100, '≥ 100']]) {
    x.fillStyle = col; x.fillRect(kx, ky - 7 * SC, 22 * SC, 14 * SC); kx += 26 * SC;
    x.fillStyle = PC.ink2; x.fillText(lab, kx, ky); kx += x.measureText(lab).width + 12 * SC;
  }
  frame(c, `${t('Canton rainfall (mm)')} · ${perText()}`, `climas_tablero_cantones_${S.cycle}_${perTag()}.png`);
}

const skip = (el) => el.classList && (el.classList.contains('help') || el.classList.contains('png') ||
  el.classList.contains('maplibregl-ctrl-top-left') || el.id === 'hint' || el.id === 'toast');

/* (2) Map, captured from the page without its floating legend; the legend is drawn below the map
 * so it never hides part of the province. */
function legendStrip(W) {
  const p = S.prod;
  let pal, unit = '', labels = null;
  if (p === 'p50' || p === 'p90') { pal = RAIN; unit = 'mm'; }
  else if (isProb(p)) { pal = PROB; unit = '%'; }
  else if (p === 'w50') { pal = WIND; unit = 'm/s'; }
  else if (p === 'wsoil') { pal = SOIL; unit = '%'; labels = SOIL.labels; }   // TEST: WRF soil moisture
  else if (p === 'flow' || p === 'gflow') { pal = FLOW; unit = 'm³/s'; }
  else if (p === 'pct') { pal = PCT; labels = PCT.labels; }
  else if (p === 'fprob' && S.rri && S.rri.flood) {     // TEST: WRF-RRI Hydro flood probability (whole forecast window)
    pal = { colors: S.rri.flood.ramp.map(([, c]) => `rgb(${c.join(',')})`) };
    labels = S.rri.flood.ramp.map(([v]) => Math.round(v * 100) + '%');
  }
  else if (p === 'rstat' && S.rri) {          // TEST: WRF-RRI Hydro river status (GEOGLOWS outside the WRF-RRI Hydro area is not in the strip)
    pal = { colors: RST_KEYS.map(([c]) => c) };
    labels = RST_KEYS.map(([, l]) => t(l));
  }
  else { pal = RPC; unit = t('yr'); labels = RPC.labels; }
  const H = 64 * SC, c = document.createElement('canvas'); c.width = W; c.height = H;
  const x = c.getContext('2d');
  x.fillStyle = PC.panel; x.fillRect(0, 0, W, H);
  x.textBaseline = 'top'; x.fillStyle = PC.ink; x.font = `600 ${12.5 * SC}px ${PFONT}`;
  const src = isGG(p) ? t('GEOGLOWS (provisional, global model)') + ' · ' : isRiver(p) ? t('WRF-RRI Hydro') + ' · ' : '';
  const per = p === 'fprob' ? t('whole WRF-RRI Hydro forecast') : p === 'wsoil' && S.soilStart ? t('Start of the forecast') : p === 'wsoil' ? t('End of the period') + ' · ' + periodName(S.period) : periodName(S.period);
  x.fillText(`${src}${prodLabel(p)} · ${per}${unit ? ' (' + unit + ')' : ''}`, 14 * SC, 10 * SC);
  const n = pal.colors.length, sw = Math.min((p === 'rstat' && S.rri ? 104 : 56) * SC, (W - 28 * SC) / n), y0 = 32 * SC;
  pal.colors.forEach((col, i) => {
    x.fillStyle = col; x.fillRect(14 * SC + i * sw, y0, sw, 11 * SC);
    x.fillStyle = PC.ink2; x.font = `${11 * SC}px ${PFONT}`; x.textAlign = 'center';
    x.fillText(String(labels ? labels[i] : pal.levels[i]), 14 * SC + i * sw + sw / 2, y0 + 14 * SC);
  });
  x.textAlign = 'left';
  return c;
}

async function pngMap() {
  if (!S.map) return;
  await new Promise((r) => { S.map.once('idle', r); S.map.triggerRepaint(); });
  const noLegend = (el) => skip(el) || el.id === 'legend';
  const wrap = document.querySelector('#mid .mapwrap'), cv = S.map.getCanvas();
  const r = wrap.getBoundingClientRect(), cr = cv.getBoundingClientRect();
  // At most ~4 MP: iOS Safari refuses big canvases (and caps total canvas memory), which is what made
  // the old html2canvas copy of the 3x-density WebGL canvas fail on phones.
  const sc = Math.min(SC, Math.sqrt(4e6 / (r.width * r.height)));
  const W = Math.round(r.width * sc), H = Math.round(r.height * sc);
  const map = document.createElement('canvas'); map.width = W; map.height = H;
  const mx = map.getContext('2d');
  if (!mx) throw new Error(`canvas ${W}x${H} refused`);
  mx.fillStyle = PC.panel; mx.fillRect(0, 0, W, H);
  const clean = (c) => { try { c.getContext('2d').getImageData(0, 0, 1, 1); return true; } catch (e) { return false; } };
  // the map itself straight from the WebGL buffer (kept by preserveDrawingBuffer), no html2canvas copy
  mx.drawImage(cv, (cr.left - r.left) * sc, (cr.top - r.top) * sc, cr.width * sc, cr.height * sc);
  if (!clean(map)) throw new Error('map layer tainted');
  // place labels, marker and pop-up: html2canvas of the DOM only, map canvas left out.  Safari can taint
  // a canvas that html2canvas drew SVG into, so it is checked on a scratch copy and, if tainted, the
  // labels are drawn by hand instead.
  let dom = null;
  if (window.html2canvas) {
    try {
      dom = await html2canvas(wrap, { scale: sc, backgroundColor: null, useCORS: true,
        ignoreElements: (el) => noLegend(el) || el.tagName === 'CANVAS' || el.classList.contains('maplibregl-popup'),
        onclone: (doc) => { for (const q of ['#mid .mapwrap', '#map', '#map .maplibregl-canvas-container'])
          doc.querySelectorAll(q).forEach((e) => (e.style.background = 'transparent')); } });
      if (!clean(dom)) { console.warn('png: html2canvas layer tainted, drawing labels by hand'); dom = null; }
    } catch (e) { console.warn('png: html2canvas layer failed', e); dom = null; }
  }
  if (dom) mx.drawImage(dom, 0, 0, W, H);
  else wrap.querySelectorAll('.maplibregl-marker').forEach((m) => {
    const b = m.getBoundingClientRect(), txt = (m.textContent || '').trim();
    const x0 = (b.left - r.left) * sc, y0 = (b.top - r.top) * sc, cs = getComputedStyle(m);
    if (!txt) {                                            // the point marker: a navy pin
      const cx = x0 + b.width * sc / 2, cy = y0 + b.height * sc * 0.4, rr = Math.min(b.width, b.height) * sc * 0.35;
      mx.fillStyle = PC.ens; mx.beginPath(); mx.arc(cx, cy, rr, 0, 2 * Math.PI); mx.fill();
      mx.fillStyle = '#fff'; mx.beginPath(); mx.arc(cx, cy, rr * 0.4, 0, 2 * Math.PI); mx.fill();
      return;
    }
    const fs = parseFloat(cs.fontSize) || 13;
    mx.font = `${cs.fontWeight || 600} ${fs * sc}px ${PFONT}`; mx.textBaseline = 'middle';
    const ty = y0 + b.height * sc / 2, dot = 5 * sc;
    mx.lineWidth = 3 * sc; mx.strokeStyle = '#fff'; mx.fillStyle = '#fff';
    mx.beginPath(); mx.arc(x0 + dot, ty, dot, 0, 2 * Math.PI); mx.fill();
    mx.lineWidth = 1.6 * sc; mx.strokeStyle = PC.ink; mx.stroke();
    mx.lineWidth = 3 * sc; mx.strokeStyle = 'rgba(255,255,255,0.9)'; mx.strokeText(txt, x0 + 3 * dot, ty);
    mx.fillStyle = PC.ink; mx.fillText(txt, x0 + 3 * dot, ty);
  });
  if (!clean(map)) throw new Error('labels layer tainted');
  const leg = legendStrip(W);
  const body = document.createElement('canvas'); body.width = W; body.height = H + leg.height;
  const bx = body.getContext('2d');
  if (!bx) throw new Error(`canvas ${W}x${H + leg.height} refused`);
  bx.drawImage(map, 0, 0); bx.drawImage(leg, 0, H);
  bx.fillStyle = PC.line; bx.fillRect(0, H, W, SC);
  const fp = S.prod === 'fprob' && S.rri;     // TEST: flood probability covers the whole WRF-RRI Hydro forecast, named by the WRF-RRI Hydro run shown
  frame(body, fp ? `${t('WRF-RRI Hydro')} · ${prodLabel(S.prod)} · ${t('whole WRF-RRI Hydro forecast')} · WRF-RRI Hydro ${S.rri.rri_cycle.slice(8)}Z ${S.rri.rri_cycle.slice(6, 8)}/${S.rri.rri_cycle.slice(4, 6)}`
    : `${prodLabel(S.prod)} · ${perText()}`, `climas_tablero_mapa_${S.prod}_${S.cycle}_${fp ? 'rri' + S.rri.rri_cycle : perTag()}.png`);
}

/* (3) Right-panel charts as shown. */
async function pngCharts() {
  if (!window.html2canvas) return;
  const el = $('detail');
  const body = await html2canvas(el, { scale: SC, backgroundColor: PC.panel, ignoreElements: skip,
    windowHeight: el.scrollHeight, height: el.scrollHeight });
  const where = (el.querySelector('h4') || {}).textContent || '';
  const slug = where.normalize('NFD').replace(/[^\w]+/g, '-').replace(/^-|-$/g, '').toLowerCase() || 'punto';
  frame(body, `${where} · ${prodLabel(S.prod)}`, `climas_tablero_${slug}_${S.prod}_${S.cycle}.png`);
}

/* (4) The 10-day global ensemble table (ens10.js) for the model on screen: key, every column
 * (the panel scrolls sideways on a phone), notes and attribution; light theme whatever the page shows. */
async function pngGlob() {
  if (!window.html2canvas || !document.querySelector('#g10 .g10t')) return;
  const host = $('g10'), tw = host.querySelector('.g10t').scrollWidth + 24;
  const body = await html2canvas(host, { scale: SC, backgroundColor: PC.panel, width: tw, windowWidth: Math.max(tw + 40, innerWidth),
    height: host.scrollHeight + 400,
    ignoreElements: (el) => skip(el) || (el.classList && el.classList.contains('g10bar')),
    onclone: (doc) => {
      doc.documentElement.removeAttribute('data-theme');
      const st = doc.createElement('style');                     // html2canvas splits letter-spaced text into gaps
      st.textContent = '#g10 *{letter-spacing:0!important;font-variant-numeric:normal!important;font-kerning:none!important;font-variant-ligatures:none!important} #g10 .g10key{white-space:nowrap}';
      doc.head.appendChild(st);
      const g = doc.getElementById('g10'); g.style.width = tw + 'px';
      doc.querySelector('.g10tw').style.overflow = 'visible';
      doc.querySelectorAll('.g10t .place').forEach((e) => (e.style.position = 'static'));
    } });
  const trim = document.createElement('canvas');                // drop the slack below the notes
  const h = Math.min(body.height, Math.ceil((host.scrollHeight - host.querySelector('.g10bar').offsetHeight) * SC) + 8 * SC);
  trim.width = body.width; trim.height = h; trim.getContext('2d').drawImage(body, 0, 0);
  const sel = (host.querySelector('.g10seg button.on') || {}).dataset || {};
  const stamp = (host.querySelector('.g10t th.place small') || {}).textContent || '';
  frame(trim, $('g10h').textContent, `climas_tablero_10dias_${sel.m || 'grand'}_${host.dataset.cycle || ''}.png`,
    { band: $('g10title').textContent.toUpperCase(), color: '#5b3f99', stamp });
}

READY.then(() => {
  const busy = (btn, fn) => async () => {
    const old = btn.textContent; btn.disabled = true; btn.textContent = '…';
    try { await fn(); } catch (e) { console.error(e); toast(t('Could not create the image.') + (e && e.message ? ` (${e.message})` : '')); }
    btn.disabled = false; btn.textContent = old;
  };
  $('pngtable').onclick = busy($('pngtable'), pngTable);
  $('pngmap').onclick = busy($('pngmap'), pngMap);
  $('pngcharts').onclick = busy($('pngcharts'), pngCharts);
  if ($('pngg10')) $('pngg10').onclick = busy($('pngg10'), pngGlob);
});
