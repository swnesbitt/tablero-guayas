/* Los próximos 10 días: daily rain at the 25 canton seats from the global ensembles.
 *
 * Reads the ensemble viewer's city summary (ens-view, streams/guayas_cities.json) straight
 * from the same site, so it follows that export hourly without touching the Tablero build.
 * Only 00Z and 12Z cycles are used: the 06/18Z ones carry fewer models, and a "grand
 * ensemble" that silently loses two systems between refreshes would mislead.
 *
 * Days run 12-12 UTC = 07-07 Ecuador time (the gauges' rain day). A day already over when
 * the page loads is dropped, and ten are shown. The first three overlap the 3 km WRF
 * ensemble above and are marked so; WRF is the better guide there, and the two can
 * differ a lot at foothill cantons, so the two sources are never blended.
 */
(function () {
  const ENS = '../ens-view/';
  const ND = 10, WRF_DAYS = 3, LATE = 5;
  const CUTS = [1, 10, 25, 50, 100];          // <1, 1-10, 10-25, 25-50, 50-100, >=100 mm/day
  const ORDER = ['grand', 'ifs_ens', 'aifs_ens', 'gefs_p25', 'aigefs_ens', 'icon_eps'];
  const G = { doc: null, cycle: null, model: 'grand', sort: 'def', err: null };

  const TX = {
    es: { title: 'Ensambles globales · Próximos 10 días', link: 'Abrir el visor de ensambles globales',
      sub: '5 modelos, unos 200 miembros', head: 'Lluvia diaria por cabecera cantonal (07:00 a 07:00, hora de Ecuador)',
      how: 'mediana · P90 (mm en el día)', place: 'Cabecera cantonal', canton: 'cantón',
      grand: 'Gran ensamble', mem: 'miemb.', members: 'miembros', nodata: 'sin datos',
      wrf: 'Días 1–3 · vea el ensamble WRF arriba', mid: 'Días 4–5', late: 'Días 6–10 · menor habilidad',
      sort: 'Ordenar', sdef: 'Ciudades principales primero', swet: 'Más lluvia (P90)', sabc: 'Alfabético',
      init: 'ciclo', loading: 'Cargando los ensambles globales…',
      fail: 'Los ensambles globales no están disponibles en este momento.',
      tip: (a, b, c) => `Mediana ${a} mm · P90 ${b} mm` + (c == null ? '' : ` · ${c}% de los miembros ≥ 25 mm`),
      note: 'El valor de cada ciudad es la celda de unos 28 km que la contiene, no una estación. ' +
            'ICON-EPS llega a 7 días y GEFS a 10: el gran ensamble usa los miembros disponibles cada día (el número bajo cada fecha).',
      days: ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'],
      mon: ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'] },
    en: { title: 'Global ensembles · Next 10 days', link: 'Open the global ensemble viewer',
      sub: '5 models, about 200 members', head: 'Daily rain by canton seat (07:00 to 07:00 Ecuador time)',
      how: 'median · P90 (mm in the day)', place: 'Canton seat', canton: 'canton',
      grand: 'Grand ensemble', mem: 'mem.', members: 'members', nodata: 'no data',
      wrf: 'Days 1–3 · see the WRF ensemble above', mid: 'Days 4–5', late: 'Days 6–10 · lower skill',
      sort: 'Sort', sdef: 'Main cities first', swet: 'Wettest (P90)', sabc: 'Alphabetical',
      init: 'cycle', loading: 'Loading the global ensembles…',
      fail: 'The global ensembles are not available right now.',
      tip: (a, b, c) => `Median ${a} mm · P90 ${b} mm` + (c == null ? '' : ` · ${c}% of members ≥ 25 mm`),
      note: "Each city's value is the roughly 28 km cell that contains it, not a station. " +
            'ICON-EPS reaches 7 days and GEFS 10: the grand ensemble uses whichever members exist each day (the count under each date).',
      days: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'],
      mon: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] },
  };
  const lang = () => (typeof S !== 'undefined' && S.lang === 'en') ? 'en' : 'es';
  const T = (k) => TX[lang()][k];
  const cls = (v) => { let k = 0; for (const c of CUTS) if (v >= c) k++; return k; };
  const fmt = (v) => (v < 1 ? '0' : String(Math.round(v)));
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const helpBtn = (k) => `<button class="help" data-help="${k}" aria-label="?" aria-expanded="false">?</button>`;

  async function load() {
    try {
      const m = await (await fetch(`${ENS}manifest.json?t=${Math.floor(Date.now() / 60000)}`, { cache: 'no-store' })).json();
      const c = (m.cycles || []).find((x) => /^\d{8}(00|12)$/.test(x.cycle) && x.cities_summary);
      if (!c) throw new Error('no 00/12Z cycle with city data');
      G.doc = await (await fetch(`${ENS}data/${c.cycle}/streams/${c.cities_summary}`)).json();
      G.cycle = c.cycle;
    } catch (e) { G.err = String(e); }
    render();
  }

  function pill(a, b, c) {
    if (a == null || b == null) return `<span class="g10na">${T('nodata')}</span>`;
    return `<span class="g10pill" title="${esc(T('tip')(fmt(a), fmt(b), c))}"><span class="k${cls(a)}">${fmt(a)}</span><span class="k${cls(b)}">${fmt(b)}</span></span>`;
  }

  function render() {
    const host = document.getElementById('g10');
    if (!host) return;
    document.getElementById('g10title').textContent = T('title');
    document.getElementById('g10sub').textContent = T('sub');
    document.getElementById('g10h').textContent = T('head');
    document.getElementById('g10link').textContent = T('link');
    if (!G.doc) { host.innerHTML = `<p class="g10msg">${G.err ? T('fail') : T('loading')}</p>`; return; }
    const d = G.doc, now = Date.now();
    // days not yet over, at most ten
    const keep = d.days.map((x, i) => ({ i, s: Date.parse(x.start), e: Date.parse(x.end) }))
      .filter((x) => x.e > now).slice(0, ND);
    const models = ORDER.filter((k) => d.models[k]);
    if (!d.models[G.model]) G.model = models[0];
    const m = d.models[G.model];
    const btns = models.map((k) => `<button type="button" data-m="${k}" class="${k === G.model ? 'on' : ''}" aria-pressed="${k === G.model}">${k === 'grand' ? T('grand') : esc(d.models[k].label)}<span class="n">${d.models[k].members}</span></button>`).join('');
    const band = (j) => (j < WRF_DAYS ? 'wrf' : j >= LATE ? 'late' : '');
    const lt = (ms) => new Date(ms - 5 * 3600e3);          // Ecuador time, UTC-5, no DST
    const dh = keep.map((x, j) => {
      const dd = lt(x.s + 12 * 3600e3), n = m.n[x.i];     // a 07-07 day is named for the date it mostly covers
      return `<th class="${band(j)}"><span class="dw">${T('days')[dd.getUTCDay()]} ${dd.getUTCDate()}</span>${T('mon')[dd.getUTCMonth()]}<span class="nm${n && n < m.members ? ' short' : ''}">${n ? n + ' ' + T('mem') : T('nodata')}</span></th>`;
    }).join('');
    const nw = keep.filter((_, j) => j < WRF_DAYS).length, nm = keep.filter((_, j) => j >= WRF_DAYS && j < LATE).length;
    const nl = keep.length - nw - nm;
    let rows = d.places.map((p, i) => ({ p, i, wet: keep.reduce((s, x) => s + (m.p90[i][x.i] || 0), 0) }));
    if (G.sort === 'wet') rows.sort((a, b) => b.wet - a.wet);
    if (G.sort === 'abc') rows.sort((a, b) => a.p.seat.localeCompare(b.p.seat, 'es'));
    const body = rows.map(({ p, i }) => `<tr><td class="place">${esc(p.seat)}${p.seat === p.canton ? '' : `<small>${T('canton')} ${esc(p.canton)}</small>`}</td>` +
      keep.map((x, j) => `<td class="${band(j)}">${pill(m.p50[i][x.i], m.p90[i][x.i], m.pge25[i][x.i])}</td>`).join('') + '</tr>').join('');
    const cyc = `${G.cycle.slice(6, 8)}/${G.cycle.slice(4, 6)} ${G.cycle.slice(8)}Z`;
    const attrib = [d.models.grand && d.models.grand.attribution, d.provenance].filter(Boolean).join(' · ');
    host.innerHTML =
      `<div class="g10bar"><div class="seg g10seg" role="group" aria-label="ensemble">${btns}</div>` +
      `<label class="g10sort"><span>${T('sort')}</span><select id="g10sortsel">` +
      [['def', 'sdef'], ['wet', 'swet'], ['abc', 'sabc']].map(([v, k]) => `<option value="${v}"${v === G.sort ? ' selected' : ''}>${T(k)}</option>`).join('') +
      `</select></label></div>` +
      `<div class="g10key"><span class="g10pill" aria-hidden="true"><span class="k2">12</span><span class="k3">31</span></span> ${T('how')}${helpBtn('g10pill')}` +
      `<span class="g10scale">${['< 1', '1–10', '10–25', '25–50', '50–100', '≥ 100'].map((s, k) => `<span class="k${k}">${s}</span>`).join('')}</span></div>` +
      `<div class="g10tw"><table class="g10t"><thead>` +
      `<tr class="band"><th class="place"></th>${nw ? `<th colspan="${nw}" class="wrf">${T('wrf')}</th>` : ''}${nm ? `<th colspan="${nm}">${T('mid')}</th>` : ''}${nl ? `<th colspan="${nl}" class="late">${T('late')}${helpBtn('g10late')}</th>` : ''}</tr>` +
      `<tr><th class="place">${T('place')}<small>${G.model === 'grand' ? T('grand') : esc(m.label)} · ${m.members} ${T('members')} · ${T('init')} ${cyc}</small></th>${dh}</tr>` +
      `</thead><tbody>${body}</tbody></table></div>` +
      `<p class="g10note">${T('note')}</p><p class="g10note g10src">${esc(attrib)}</p>`;
    host.querySelectorAll('.g10seg button').forEach((b) => (b.onclick = () => { G.model = b.dataset.m; render(); }));
    document.getElementById('g10sortsel').onchange = (e) => { G.sort = e.target.value; render(); };
  }

  window.renderEns10 = render;
  render();
  load();
})();
