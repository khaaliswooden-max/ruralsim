// County evidence page (D-214): every number with its source, provenance tag and back-test record, and the drive-time
// effect of the hospital losing a service line. Reads site/data/evidence/ only; nothing is computed here but layout.
import { esc, getJSON, urlState } from '/app.js';

const REPO = 'https://github.com/khaaliswooden-max/ruralsim/blob/main/';
const LINES = ['emergency', 'inpatient', 'surgery', 'obstetrics'];
const [state, save] = urlState({ c: '01131', v: 'evidence', line: 'emergency' });
if (!/^(01131|16081|20019|54047)$/.test(state.c)) state.c = '01131';
if (!/^(evidence|hospital)$/.test(state.v)) state.v = 'evidence';
if (!LINES.includes(state.line)) state.line = 'emergency';

const $ = s => document.querySelector(s), view = $('#view');
const n0 = x => Math.round(x).toLocaleString('en-US');
const pc = x => x > 0 && x < .005 ? 'under 1%' : `${Math.round(100 * x)}%`;
const span = (lo, hi, f = n0) => f(lo) === f(hi) ? '' : `${f(lo)} to ${f(hi)}`;

// ---------------------------------------------------------------- evidence view
const HOW = {
  observed: ['Observed', 'read straight from a public record'],
  derived: ['Derived', 'calculated from public records'],
  definition: ['Set to zero', 'a change measured from today, so zero by definition'],
  missing: ['Missing', 'no public source by place, so left blank'],
};
const how = s => `<span class="how"><i class="k-${s}"></i>${HOW[s][0]}</span>`;

const SAID = {   // tags written for the ledger, said plainly
  'derived + assumed (turnout 6 min assumed; station=hospital)': 'Roads from OpenStreetMap. Assumes six minutes to get moving and an ambulance based at the hospital',
  'derived (NBI poor bridges removed from OSM graph)': 'Bridges rated poor in the National Bridge Inventory, taken out of the OpenStreetMap roads',
};
function source(r) {   // "derived (X; speeds assumed)" -> "X; speeds assumed"
  if (SAID[r.source]) return SAID[r.source];
  const t = r.source.replace(/^(observed|derived)( \+ assumed)? \(/, '').replace(/\)(;|$)/, '$1').replace('OSM road graph to observed', 'OpenStreetMap roads to recorded').replace(/^baseline definition.*/, 'The starting point every scenario is compared with');
  return t[0].toUpperCase() + t.slice(1);
}

function value(r) {
  if (!r.n) return '<span class="v dim">Not known</span>';
  const u = r.unit.startsWith('%') ? '%' : ` ${r.unit}`, f = x => x.toLocaleString('en-US');
  const rng = r.n.low != null && r.n.low !== r.n.high ? `<small>${f(r.n.low)} to ${f(r.n.high)} across homes</small>` : '';
  return `<span class="v">${f(r.n.value)}${esc(u)}${rng}</span>`;
}

function evidence(d, tests) {
  const by = s => d.rows.filter(r => r.status === s);
  const grp = (s, t) => by(s).length ? `<div class="grp"><div class="sq">${by(s).map(r => `<a class="k-${s}" href="#${r.id}" aria-label="${esc(r.name)}: ${HOW[s][0]}" title="${esc(r.name)}"></a>`).join('')}</div><b>${by(s).length} ${t}</b>${HOW[s][1]}</div>` : '';
  let dom = '';
  const rows = d.rows.map(r => {
    const head = r.domain !== dom ? `<tr class="dom"><th colspan="5" scope="colgroup">${esc(dom = r.domain)}</th></tr>` : '';
    const notes = [/assumed|OSM/.test(r.source) && 'Rests on an assumption', r.status !== 'missing' && !r.scored && `Not scored: known for ${pc(r.coverage)} of homes`].filter(Boolean);
    return `${head}<tr id="${r.id}"><th scope="row">${esc(r.name)}</th><td>${value(r)}</td>
      <td>${how(r.status)}${notes.map(t => `<span class="sub">${t}</span>`).join('')}</td>
      <td class="src">${esc(source(r))}${r.code ? ` <a href="${REPO}${r.code.replace(':', '#L')}" >See the code<span class="visually-hidden"> for ${esc(r.name)}</span></a>` : ''}</td>
      <td data-l="Back-test: ">${r.status === 'missing' ? '<span class="dim">nothing to test</span>' : r.status === 'definition' ? '<span class="dim">not needed</span>' : 'never tested'}</td></tr>`;
  }).join('');
  const testable = d.rows.filter(r => r.n && r.status !== 'definition').length, done = d.rows.filter(r => r.backtest).length;
  const T = { MISS: ['not_met', 'Missed'], 'NO TEST': ['flag', 'No evidence'], PASS: ['met', 'Passed'] };
  view.innerHTML = `
    <div class="headline"><h2>${esc(d.name)}, ${d.state}</h2><a href="/worlds/${d.world}/viewer/">3D map</a><a href="/national?q=${d.fips5}">Census figures</a></div>
    <div class="strip">${grp('observed', 'observed')}${grp('derived', 'derived')}${grp('definition', 'set to zero')}${grp('missing', 'missing')}</div>
    <section class="panel" aria-labelledby="nums"><header><h2 id="nums">The 21 numbers</h2><span class="meta">${done} of the ${testable} values shown ${done === 1 ? 'has' : 'have'} been tested against outcomes. Middle home of ${n0(d.homes)} simulated homes.</span></header>
      <div class="gridwrap"><table class="grid ev"><thead><tr><th scope="col">Number</th><th scope="col">Value today</th><th scope="col">How we know</th><th scope="col">Source</th><th scope="col">Back-test</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="small" style="margin-top:10px">“Across homes” is the span that holds the middle 80% of homes. It shows how homes differ, not how wrong the number may be; that error is not known, because these numbers have not been tested.</p></section>
    <section class="panel" aria-labelledby="rec"><header><h2 id="rec">Every back-test so far</h2><span class="meta">Forecasts scored against real outcomes, misses first. None of them is one of the 21 numbers above.</span></header>
      <div class="gridwrap"><table class="grid ev rec"><thead><tr><th scope="col">Result</th><th scope="col">Forecast</th><th scope="col">What happened</th><th scope="col">Grade</th></tr></thead><tbody>
      ${tests.map(t => `<tr><td><span class="tag ${T[t.verdict][0]}">${T[t.verdict][1]}</span></td><th scope="row"><a href="${REPO}${t.url}">${esc(t.channel)}</a></th><td>${esc(t.note)}${t.hospitals ? `<span class="sub">Scored on ${n0(t.hospitals)} hospitals</span>` : ''}</td><td data-l="Grade: ">${esc(t.grade)}</td></tr>`).join('')}</tbody></table></div></section>`;
}

// ---------------------------------------------------------------- hospital scenario view
const VERB = { emergency: 'emergency care', inpatient: 'an overnight hospital stay', surgery: 'surgery', obstetrics: 'childbirth' };
const BINS = { added: [1, 10, 20, 30, 40], today: [0, 15, 30, 45, 60] };
const bin = (m, e) => { let i = 0; while (i < e.length && m >= e[i]) i++; return i; };

function slope(r, cut) {   // one row per group of homes: where the drive is now, where it goes
  const small = innerWidth < 560;
  const rows = [cut && [small ? 'Lose the most' : 'Homes that lose the most', 'worst-off tenth', r.worst_before, r.worst_after], ['Middle home', 'half drive further', r.median_before, r.median_after],
    ['Longest drives', 'furthest tenth', r.longest_before, r.longest_after]].filter(Boolean);
  const W = small ? 316 : 460, L = small ? 128 : 176, R = 30, H = 46, max = Math.ceil(Math.max(...rows.map(x => x[3][2])) / 15) * 15, x = m => L + (W - L - R) * m / max;
  const h = rows.length * H + 26;
  const ticks = Array.from({ length: max / 15 + 1 }, (_, i) => i * 15).filter(t => !small || t % 30 === 0 || t === max && max % 30);
  return `<svg viewBox="0 0 ${W} ${h}" role="img" aria-label="${rows.map(q => `${q[0]}: ${cut ? `${n0(q[2][0])} minutes now, ` : ''}${n0(q[3][0])} minutes ${cut ? 'after' : 'today'}`).join('; ')}">
    ${ticks.map(t => `<line class="ax" x1="${x(t)}" x2="${x(t)}" y1="0" y2="${h - 22}"/><text class="t" x="${x(t)}" y="${h - 6}" font-size="12" text-anchor="middle">${t}${t === max ? ' min' : ''}</text>`).join('')}
    ${rows.map((q, i) => { const y = i * H + 24, a = x(q[2][0]), b = x(q[3][0]); return `<text x="0" y="${y - 2}" font-size="13.5" font-weight="600">${q[0]}</text><text class="t" x="0" y="${y + 14}" font-size="12">${q[1]}</text>
      <line class="rng" x1="${x(q[3][1])}" x2="${x(q[3][2])}" y1="${y}" y2="${y}"/>
      ${cut ? `<line class="go" x1="${a}" x2="${b}" y1="${y}" y2="${y}"/><circle class="was" cx="${a}" cy="${y}" r="5"/><text x="${a}" y="${y - 11}" font-size="12.5" text-anchor="middle">${n0(q[2][0])}</text>` : ''}
      <circle class="now" cx="${b}" cy="${y}" r="6.5"/><text x="${b}" y="${y - 11}" font-size="13" font-weight="650" text-anchor="middle">${n0(q[3][0])}</text>`; }).join('')}</svg>
    <div class="key">${cut ? '<span><svg viewBox="0 0 20 12"><circle class="was" cx="10" cy="6" r="4"/></svg>Now</span><span><svg viewBox="0 0 20 12"><circle class="now" cx="10" cy="6" r="5.5"/></svg>After the cut</span>' : '<span><svg viewBox="0 0 20 12"><circle class="now" cx="10" cy="6" r="5.5"/></svg>Today</span>'}<span><svg viewBox="0 0 20 12"><line class="rng" x1="5" x2="15" y1="6" y2="6"/></svg>If traffic runs 20% faster or slower</span></div>`;
}

function map(d, l, cut) {
  const e = BINS[cut ? 'added' : 'today'], s = d.cell_m, xs = d.outline.map(p => p[0]), ys = d.outline.map(p => p[1]);
  const x0 = Math.min(...xs) - s, x1 = Math.max(...xs) + s, y0 = Math.min(...ys) - s, y1 = Math.max(...ys) + s, W = x1 - x0, H = y1 - y0, k = Math.max(W / Math.min(560, view.clientWidth - 34), H / 560);
  const paths = Array(6).fill('');
  for (const c of l.cells) paths[bin(cut ? c[3] - c[2] : c[3], e)] += `M${c[0] * s} ${-c[1] * s}h${s}v${-s}h${-s}z`;
  const ring = 'M' + d.outline.map(p => `${p[0]} ${-p[1]}`).join('L') + 'Z';
  const [hx, hy] = d.hospital.pos, fs = 13 * k, city = d.hospital.city, placed = [[hx - 12 * k, -hy - 12 * k, hx + 18 * k + city.length * fs * .6, -hy + 12 * k]];
  const inside = (x, y) => { let on = false; for (let i = 0, j = d.outline.length - 1; i < d.outline.length; j = i++) { const a = d.outline[i], b = d.outline[j]; if ((a[1] > y) !== (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) on = !on; } return on; };
  const names = [];
  for (const [n, x, y] of d.towns) {
    if (names.length >= 9) break;
    if (n === city || !inside(x, y)) continue;
    const w = n.length * fs * .56, side = x + w + 8 * k > x1 ? -1 : 1, b = side > 0 ? [x - 4 * k, -y - fs, x + w + 8 * k, -y + fs * .5] : [x - w - 8 * k, -y - fs, x + 4 * k, -y + fs * .5];
    if (placed.some(p => b[0] < p[2] && b[2] > p[0] && b[1] < p[3] && b[3] > p[1])) continue;
    placed.push(b); names.push(`<circle cx="${x}" cy="${-y}" r="${2.6 * k}" fill="var(--ink)"/><text x="${x + side * 6 * k}" y="${-y + fs * .33}" font-size="${fs}" text-anchor="${side > 0 ? 'start' : 'end'}">${esc(n)}</text>`);
  }
  const lab = cut ? ['No change', 'Under 10', '10 to 20', '20 to 30', '30 to 40', '40 or more'] : [null, 'Under 15', '15 to 30', '30 to 45', '45 to 60', '60 or more'];
  return `<div class="map" id="map"><svg viewBox="${x0} ${-y1} ${W} ${H}" role="img" aria-label="Map of ${cut ? 'minutes added to the drive' : 'minutes to drive today'} in each 2 km square. The table below lists the same figures by town.">
      <clipPath id="edge"><path d="${ring}"/></clipPath><g clip-path="url(#edge)" shape-rendering="crispEdges">${paths.map((p, i) => p && `<path d="${p}" fill="var(--s${i})"/>`).join('')}</g>
      <path d="${ring}" fill="none" stroke="var(--contour)" stroke-width="${1.6 * k}"/><rect id="hot" width="${s}" height="${s}" fill="none" stroke="var(--ink)" stroke-width="${2 * k}" visibility="hidden"/>
      ${names.join('')}<text x="${hx + 14 * k}" y="${-hy + fs * .35}" font-size="${fs}">${esc(city)}</text>
      <g transform="translate(${hx} ${-hy}) scale(${k})"><circle r="10" fill="var(--miss)" stroke="var(--card)" stroke-width="2"/><path d="M-5 0H5M0-5V5" stroke="var(--card)" stroke-width="2.6"/></g></svg><div class="tip" hidden></div></div>
    <div class="key">${lab.map((t, i) => t && `<span><i style="background:var(--s${i})"></i>${t}</span>`).filter(Boolean).join('')}<span><svg viewBox="0 0 20 20" style="height:16px"><circle cx="10" cy="10" r="9" fill="var(--miss)"/><path d="M5 10H15M10 5V15" stroke="var(--card)" stroke-width="2.4"/></svg>${esc(d.hospital.name)}</span></div>`;
}

function hover(d, l, cut) {
  const box = $('#map'), svg = box.querySelector('svg'), tip = box.querySelector('.tip'), hot = $('#hot'), s = d.cell_m;
  const at = new Map(l.cells.map(c => [`${c[0]},${c[1]}`, c]));
  const off = () => { tip.hidden = true; hot.setAttribute('visibility', 'hidden'); };
  svg.addEventListener('pointermove', ev => {
    const p = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(svg.getScreenCTM().inverse()), c = at.get(`${Math.floor(p.x / s)},${Math.floor(-p.y / s)}`);
    if (!c) return off();
    hot.setAttribute('x', c[0] * s); hot.setAttribute('y', -(c[1] + 1) * s); hot.setAttribute('visibility', 'visible');
    tip.innerHTML = cut ? `<b>${c[3] - c[2] >= 1 ? `${c[3] - c[2]} minutes further` : 'No change'}</b>${c[2]} now, ${c[3]} after` : `<b>${c[3]} minutes</b>to ${VERB[state.line]} today`;
    tip.hidden = false;
    const r = box.getBoundingClientRect(), x = ev.clientX - r.left;
    tip.style.left = `${Math.max(0, Math.min(x + 14, r.width - tip.offsetWidth))}px`; tip.style.top = `${ev.clientY - r.top + 16}px`;
  });
  svg.addEventListener('pointerleave', off);
}

function towns(d, l, cut) {
  const s = d.cell_m, rows = [];
  for (const [n, x, y] of d.towns) {
    const c = l.cells.find(q => q[0] === Math.floor(x / s) && q[1] === Math.floor(y / s));
    if (c) rows.push([n, c[2], c[3]]);
  }
  rows.sort((a, b) => cut ? (b[2] - b[1]) - (a[2] - a[1]) : b[2] - a[2]);
  return `<details class="tbl"><summary>Same figures by town (${rows.length})</summary><div class="gridwrap"><table class="grid"><thead><tr><th scope="col">Town</th>${cut ? '<th scope="col" class="n">Now</th><th scope="col" class="n">After</th><th scope="col" class="n">Added</th>' : '<th scope="col" class="n">Today</th>'}</tr></thead><tbody>
    ${rows.map(([n, a, b]) => `<tr><th scope="row">${esc(n)}</th>${cut ? `<td class="n">${a}</td><td class="n">${b}</td><td class="n">${b - a}</td>` : `<td class="n">${b}</td>`}</tr>`).join('')}</tbody></table></div></details>`;
}

function hospital(d, county) {
  const l = d.lines[state.line], r = l.result, cut = l.offered_here, H = esc(d.hospital.name), what = VERB[state.line];
  const near = (l.worst_near || []).filter(w => w[1] >= .1).slice(0, 3);
  const hero = cut ? `<div class="num">+${n0(r.worst_added[0])}<small>minutes each way</small></div>
      <div class="what">for the worst-off tenth of homes, if ${H} stopped offering ${what}</div>
      <p>Their drive would go from ${n0(r.worst_before[0])} to ${n0(r.worst_after[0])} minutes. Likely range: ${span(r.worst_added[1], r.worst_added[2])} minutes added.${near.length ? ` They live mostly near ${near.map(w => esc(w[0])).join(', ').replace(/, ([^,]*)$/, ' and $1')}: the homes closest to the hospital lose the most.` : ''}</p>`
    : `<div class="num">${n0(r.longest_before[0])}<small>minutes each way</small></div>
      <div class="what">is what the furthest tenth of homes already drive for ${what}</div>
      <p>There is nothing left to cut: ${H} is not listed as offering ${what === 'surgery' || what === 'childbirth' ? what : 'it'}. The middle home drives ${n0(r.median_before[0])} minutes. Likely range for the furthest tenth: ${span(r.longest_before[1], r.longest_before[2])} minutes.</p>`;
  const tile = (v, t) => `<div><b>${pc(v[0])}</b>${t}${span(v[1], v[2], pc) ? `<br>Range ${span(v[1], v[2], pc)}` : ''}</div>`;
  view.innerHTML = `
    <div class="headline"><h2>${H}, ${esc(d.hospital.city)}, ${d.hospital.state}</h2><a href="/worlds/${county.world}/viewer/">3D map</a></div>
    <div class="picks" style="margin-top:16px"><fieldset><legend>Service the hospital would stop offering</legend><div class="seg" id="lines">
      ${LINES.map(k => `<button type="button" data-l="${k}" aria-pressed="${k === state.line}">${esc(d.lines[k].label)}${d.lines[k].offered_here ? '<small>Offered here</small>' : '<small>Not offered here</small>'}</button>`).join('')}</div></fieldset></div>
    <div class="answer"><div><div class="hero">${hero}</div>
        <figure class="fig"><h3>${cut ? 'Drive now and after the cut' : 'The drive today'}</h3><p class="sub">Minutes one way to the nearest hospital offering ${what}</p>${slope(r, cut)}</figure></div>
      <figure class="fig"><h3>${cut ? 'Minutes added to the drive' : 'Minutes to drive today'}</h3><p class="sub">Every 2 km square with a road, whether or not anyone lives there</p>${map(d, l, cut)}${towns(d, l, cut)}</figure></div>
    ${cut ? `<div class="shares">${tile(r.affected, 'of homes would drive further')}${tile(r.past30, 'of homes would pass the 30-minute mark')}${tile(r.past60, 'of homes would pass the 60-minute mark')}${tile(r.over30_after, 'of homes would be over 30 minutes in all')}</div>` : ''}
    <div class="twocol">${cut ? `<section class="panel" aria-labelledby="where"><header><h2 id="where">Where they would go</h2><span class="meta">Share of affected homes, by next nearest hospital</span></header>
      <ul class="go-to">${l.next_nearest.map(g => `<li><span>${esc(g[0])}, ${esc(g[1])}, ${g[2]}</span><span class="pc">${pc(g[4])}</span><span class="bar2" style="width:${100 * g[4]}%"></span></li>`).join('')}</ul></section>` : ''}
      <section class="panel" aria-labelledby="care"><header><h2 id="care">Read before use</h2><span class="tag ink">SPECULATIVE</span></header>
      <ul class="plain"><li>This has never been tested. No public record shows how drives changed after a rural hospital cut a service, so there is nothing to score it against.</li>
        <li>It assumes everyone goes to the nearest hospital that offers the service. Many people do not, and it ignores weather, beds, ambulances and insurance.</li>
        <li>Driving speeds are assumed. The range covers traffic ${esc(d.pace)}, across ${d.draws} draws of ${n0(d.homes)} simulated homes. It does not cover the other gaps listed here.</li>
        <li>The effect on the hospital’s money is left out. It has no test, and our forecast of hospital margins missed its own back-test.</li>
        <li>Services come from <a href="${esc(d.sources[0].url)}">${esc(d.sources[0].name)}</a>; roads from <a href="${esc(d.sources[1].url)}">${esc(d.sources[1].name)}</a>. This hospital was last surveyed ${d.hospital.surveyed.replace(/(\d{4})(\d\d)(\d\d)/, '$1-$2-$3')}.</li></ul></section></div>`;
  hover(d, l, cut);
  $('#lines').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; state.line = b.dataset.l; save(state); hospital(d, county); $(`#lines [data-l="${state.line}"]`).focus({ preventScroll: true }); });
}

// ---------------------------------------------------------------- page
let turn = 0;
async function draw() {
  const me = ++turn;
  for (const b of document.querySelectorAll('#counties button')) b.setAttribute('aria-pressed', b.dataset.c === state.c);
  for (const b of document.querySelectorAll('#views button')) b.setAttribute('aria-pressed', b.dataset.v === state.v);
  const hosp = state.v === 'hospital';
  const [c, x] = await Promise.all([getJSON(`evidence/county_${state.c}`), getJSON(hosp ? `evidence/hospital_${state.c}` : 'evidence/backtests')]);
  if (me !== turn) return;
  if (!c || !x) { view.innerHTML = '<p class="err">The county’s numbers did not load. Check your connection and reload the page.</p>'; return; }
  document.title = `${c.name}, ${c.state}: ${hosp ? 'if the hospital cut a service' : 'evidence'} · RuralSim`;
  hosp ? hospital(x, c) : evidence(c, x);
}
const pick = (box, key) => $(box).addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; state[key] = b.dataset[key]; save(state); draw(); });
pick('#counties', 'c'); pick('#views', 'v');
let phone = innerWidth < 560;
addEventListener('resize', () => { if (phone !== (innerWidth < 560)) { phone = !phone; draw(); } });
await draw();
if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
