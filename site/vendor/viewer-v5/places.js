// RuralSim county viewer, v5 (D-070): names you can click. Labels, hover, a card per place,
// fly-to, search by name and a #place= link. One shared copy on ruralsim.io, served compressed and
// cached across counties like three.js; a county viewer imports it only when its places.json exists.
// Everything here is optional: the map works without it.
// Privacy (D-070): public names and counts only. Search is by name, never by address; no
// addresses, parcels, owners, contacts, meters or feeders are read or shown.
export function mountPlaces({THREE, P, mapEl, mapSize, camera, renderer, controls, groups, FIT, spherical, setView,
                             requestRender, hideHint, esc, COARSE, CAPTURE, CNAME, about, terrainReady}){
  const pcss = document.createElement('style');
  pcss.textContent = `
#rs-labels{position:absolute;inset:0;z-index:2;pointer-events:none;overflow:hidden}
.rs-lb{position:absolute;left:0;top:0;white-space:nowrap;font-weight:600;font-size:13px;color:#1b252e;cursor:pointer;pointer-events:auto;
  text-shadow:0 0 3px #fbfcf9,0 0 3px #fbfcf9,0 0 5px #fbfcf9,0 0 7px #fbfcf9;padding:1px 3px;border-radius:4px}
.rs-lb:hover{background:rgba(251,252,249,.9)}
.rs-lb.big{font-size:15px;font-weight:750}.rs-lb.out{color:#5d686e;font-weight:500;font-size:12px}
.rs-lb.small{font-size:12px;font-weight:500}
.rs-lb.water{color:#1d4f7a;font-style:italic;font-weight:500;font-size:12px}
.rs-lb.sel{color:#9a3412}
.rs-lb.pt:after{content:'';position:absolute;left:50%;bottom:-7px;width:6px;height:6px;margin-left:-4px;border-radius:50%;background:#1b252e;border:1.5px solid #fbfcf9}
.rs-lb.pt.out:after{background:#7d878c}.rs-lb.pt.sel:after{display:none}
#rs-tip{position:absolute;z-index:6;pointer-events:none;background:#1b252e;color:#fff;font-size:12px;line-height:1.35;padding:6px 9px;border-radius:6px;white-space:nowrap;transform:translate(-50%,calc(-100% - 14px))}
#rs-pin{position:absolute;z-index:3;width:12px;height:12px;margin:-8px 0 0 -8px;border-radius:50%;background:#c2410c;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.35);pointer-events:none}
#rs-find{position:absolute;z-index:5;left:16px;top:16px;width:320px}
#rs-find input{box-sizing:border-box;width:100%;height:38px;border:1px solid #c2c9bc;border-radius:19px;background:rgba(251,252,249,.97);padding:0 14px 0 34px;font:inherit;color:#1b252e}
#rs-find:before{content:'⌕';position:absolute;left:13px;top:8px;color:#56636b;font-size:16px}
#rs-find ul{list-style:none;margin:4px 0 0;padding:4px;background:#fbfcf9;border:1px solid #c2c9bc;border-radius:10px;box-shadow:0 8px 24px rgba(27,37,46,.16)}
#rs-find li{display:flex;justify-content:space-between;gap:10px;padding:6px 10px;border-radius:6px;cursor:pointer}
#rs-find li[aria-selected=true],#rs-find li:hover{background:#e8ebe3}
#rs-find li span{color:#56636b;font-size:12px}
#rs-card{position:absolute;z-index:6;left:16px;top:64px;width:340px;max-height:calc(100% - 80px);overflow:auto;background:#fbfcf9;border:1px solid #c2c9bc;border-radius:12px;box-shadow:0 10px 30px rgba(27,37,46,.18)}
#rs-card .crumb{padding:10px 40px 0 14px;font-size:12px;color:#56636b}
#rs-card .crumb button{border:0;background:none;padding:0;color:#255d8c;cursor:pointer}
#rs-card h2{margin:2px 14px 0;font-weight:750;font-size:21px;line-height:1.15;letter-spacing:-.01em}
#rs-card .sub{margin:2px 14px 10px;color:#56636b}
#rs-card .sec{border-top:1px solid #dde2d6;padding:8px 14px}
#rs-card h3{margin:0 0 4px;font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.06em;color:#56636b}
#rs-card .kv{display:flex;justify-content:space-between;gap:12px}#rs-card .kv>span:first-child{white-space:nowrap}#rs-card .kv>span:last-child{text-align:right;font-weight:600}
#rs-card .src{font-size:11px;color:#6b767c;margin-top:2px}
#rs-card .gap{color:#8f5427}
#rs-card .nav{display:flex;gap:8px;padding:10px 14px 12px;border-top:1px solid #dde2d6}
#rs-card .nav button{flex:1;min-width:0;border:1px solid #c2c9bc;background:#f4f6f1;border-radius:8px;padding:7px 4px;font-size:12px;font-weight:600;cursor:pointer;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#rs-card .nav button:disabled{opacity:.45;cursor:default}
#rs-card .x{position:absolute;right:6px;top:4px;width:32px;height:32px;border:0;background:none;font-size:20px;color:#56636b;cursor:pointer}
#rs-card .lk{border:0;background:none;padding:0;color:#255d8c;cursor:pointer;text-align:right;font-weight:600}
@media (max-width:760px){
  #rs-find{left:12px;right:64px;top:96px;width:auto}
  #rs-card{position:fixed;left:0;right:0;bottom:0;top:auto;width:auto;max-height:60vh;border-radius:16px 16px 0 0;z-index:30}
}`;
  document.head.appendChild(pcss);
  const lblEl = document.createElement('div'); lblEl.id = 'rs-labels'; mapEl.appendChild(lblEl);
  const tip = document.createElement('div'); tip.id = 'rs-tip'; tip.hidden = true; mapEl.appendChild(tip);
  const pin = document.createElement('div'); pin.id = 'rs-pin'; pin.hidden = true; mapEl.appendChild(pin);
  const card = document.createElement('section'); card.id = 'rs-card'; card.hidden = true;
  card.setAttribute('aria-live', 'polite'); card.setAttribute('aria-label', 'Selected place'); mapEl.appendChild(card);
  const find = document.createElement('div'); find.id = 'rs-find'; find.setAttribute('role', 'search');
  find.innerHTML = `<input type="search" aria-label="Find a place by name" placeholder="Find a town, creek, lake, school…" autocomplete="off"
    role="combobox" aria-expanded="false" aria-controls="rs-find-list"><ul id="rs-find-list" role="listbox" hidden></ul>`;
  mapEl.appendChild(find);

  const titled = s => String(s || '').toLowerCase().replace(/\b\w/g, c => c.toUpperCase()).replace(/\bOf\b/g, 'of');
  const unq = s => String(s || '').replace(/^'+|'+$/g, '').trim();
  const km = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) / 1000;
  const fmtKm = d => d < 10 ? d.toFixed(1) : d.toFixed(0);
  const slug = s => String(s || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const KIND = {town:'Town', stream:'River or creek', lake:'Lake', substation:'Substation', hospital:'Hospital',
    school:'School', water:'Water system', bridge:'Bridge'};
  const PLURAL = {town:'Towns', stream:'Rivers and creeks', lake:'Lakes', substation:'Substations', hospital:'Hospitals',
    school:'Schools', water:'Water systems', bridge:'Bridges'};
  const LAYER_OF = {stream:'hydrology', lake:'waterbodies', substation:'grid_assets', hospital:'facilities',
    school:'facilities', water:'facilities', bridge:'bridges'};
  const COND = {G:'good', F:'fair', P:'poor'};
  let F = [], byId = new Map(), PL = null, T = null, sel = null;

  Promise.allSettled([terrainReady, P.places ?? Promise.resolve(null), P.facilities, P.bridges]).then(([t, pl, fac, br]) => {
    T = t.value || null; PL = pl.value || {}; const f = fac.value || {}, b = br.value || [];
    const add = o => { o.id = `${o.type}/${slug(o.name) || o.i}`; let id = o.id, n = 2;
      while (byId.has(id)) id = `${o.id}-${n++}`; o.id = id; byId.set(id, o); F.push(o); };
    (PL.towns || []).forEach((x, i) => add({type:'town', i, name:x.name, pos:x.pos, in:x.in, kind:x.kind,
      cls: !x.in ? 'out' : (x.kind === 'city' || x.kind === 'town' ? 'big' : (x.kind === 'village' ? '' : 'small')),
      pri: x.in ? ({city:0, town:1, village:2}[x.kind] ?? 4) : 6, zoom: ({city:1, town:1, village:1}[x.kind] ? (x.in ? 9 : 1.3) : (x.in ? 0.45 : 0.25)), dot:true}));
    (PL.streams || []).forEach((x, i) => add({type:'stream', i, name:x.name, pos:x.pos, km:x.km, cls:'water', pri:3 + i / 100,
      zoom: i < 6 ? 9 : 0.5}));
    (PL.lakes || []).forEach((x, i) => add({type:'lake', i, name:x.name, pos:x.pos, ha:x.ha, in:x.in, cls:'water', pri:3.5,
      zoom: x.in && x.ha >= 20 ? 9 : 0.4}));
    (PL.substations || []).forEach((x, i) => add({type:'substation', i, name:x.name || 'Substation', named:!!x.name, pos:x.pos,
      kv:x.kv, operator:x.operator, in:x.in, cls:'small', pri:5, zoom: x.name ? 0.3 : 0}));
    (f.hospitals || []).forEach((x, i) => add({type:'hospital', i, name:titled(x.name), raw:x, pos:x.pos, cls:'small', pri:4, zoom:0.35, dot:true}));
    (f.schools || []).forEach((x, i) => x.name && add({type:'school', i, name:x.name, pos:x.pos, cls:'small', pri:7, zoom:0.18}));
    const wq = new Map((PL.water || []).map(w => [w.key, w]));
    (f.water_systems || []).forEach((x, i) => { const q = wq.get(x.name);
      add({type:'water', i, name: q ? q.name : titled(x.name), raw:x, q, pos:x.pos, cls:'small', pri:8, zoom:0}); });
    b.forEach((x, i) => add({type:'bridge', i, name: unq(x.carries) ? `${titled(unq(x.carries))} over ${titled(unq(x.crosses))}` : 'Bridge',
      raw:x, pos:x.pos, pri:9, zoom:0}));
    for (const o of F) o.h = T ? T.terrH(o.pos[0], o.pos[1]) : 0;
    placeLabels();
    const m = /(?:^|[#&])place=([^&]+)/.exec(location.hash);
    if (m && byId.has(decodeURIComponent(m[1]))) select(byId.get(decodeURIComponent(m[1])), {fly:true, keepHash:true});
  });

  // ---- labels: priority order, the zoom each appears at, and no two overlapping ----
  const v3 = new THREE.Vector3(), pool = [];
  const toScreen = o => { v3.set(o.pos[0], o.h + 20, -o.pos[1]).project(camera);
    if (v3.z > 1) return null; const {w, h} = mapSize(); return [(v3.x + 1) / 2 * w, (1 - v3.y) / 2 * h]; };
  const layerOn = o => !LAYER_OF[o.type] || groups[LAYER_OF[o.type]]?.visible !== false;
  function placeLabels(){
    if (!F.length) return;
    const {w, h} = mapSize(), zr = spherical().radius / FIT.r, boxes = [];
    const cand = F.filter(o => o.zoom && zr <= o.zoom && layerOn(o) || o === sel).sort((a, b) => (a === sel ? -1 : b === sel ? 1 : a.pri - b.pri));
    let n = 0;
    for (const o of cand){
      const s = toScreen(o); if (!s || s[0] < -40 || s[1] < -10 || s[0] > w + 40 || s[1] > h + 10) continue;
      const fs = o.cls === 'big' ? 15 : o.cls ? 12 : 13, tw = o.name.length * fs * 0.56 + 8, th = fs + 6;
      const bx = [s[0] - tw / 2, s[1] - th - 4, s[0] + tw / 2, s[1] - 2];
      if (o !== sel && boxes.some(q => bx[0] < q[2] && bx[2] > q[0] && bx[1] < q[3] && bx[3] > q[1])) continue;
      boxes.push(bx);
      const el = pool[n] || (pool[n] = Object.assign(document.createElement('div'), {}));
      if (!el.parentNode){ lblEl.appendChild(el); el.onclick = e => { e.stopPropagation(); select(byId.get(el.dataset.id), {fly:true}); }; }
      el.className = `rs-lb ${o.cls || ''}${o.dot ? ' pt' : ''}${o === sel ? ' sel' : ''}`; el.textContent = o.name; el.dataset.id = o.id;
      el.style.transform = `translate(${Math.round(bx[0])}px,${Math.round(bx[1])}px)`; el.hidden = false; n++;
    }
    for (let i = n; i < pool.length; i++) pool[i].hidden = true;
    if (sel){ const s = toScreen(sel); pin.hidden = !s; if (s){ pin.style.left = s[0] + 'px'; pin.style.top = s[1] + 'px'; } }
    else pin.hidden = true;
  }
  const render0 = renderer.render.bind(renderer);
  renderer.render = (s, c) => { render0(s, c); placeLabels(); };

  // ---- hover and click on the map: the nearest named thing within reach of the pointer ----
  function nearest(px, py, maxPx){
    let best = null, bd = maxPx * maxPx;
    for (const o of F){ if (!layerOn(o)) continue; const s = toScreen(o); if (!s) continue;
      const d = (s[0] - px) ** 2 + (s[1] - py) ** 2; if (d < bd){ bd = d; best = o; } }
    return best;
  }
  const canvas = renderer.domElement; let down = null;
  canvas.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; });
  canvas.addEventListener('pointermove', e => {
    if (e.buttons || COARSE) { tip.hidden = true; return; }
    const r = mapEl.getBoundingClientRect(), o = nearest(e.clientX - r.left, e.clientY - r.top, 12);
    canvas.style.cursor = o ? 'pointer' : '';
    if (!o){ tip.hidden = true; return; }
    const s = toScreen(o); tip.innerHTML = `<b>${esc(o.name)}</b> · ${esc(KIND[o.type].toLowerCase())}`;
    tip.style.left = s[0] + 'px'; tip.style.top = s[1] + 'px'; tip.hidden = false;
  });
  canvas.addEventListener('pointerleave', () => { tip.hidden = true; });
  canvas.addEventListener('pointerup', e => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
    const r = mapEl.getBoundingClientRect(), o = nearest(e.clientX - r.left, e.clientY - r.top, COARSE ? 22 : 12);
    if (o) select(o, {fly:true});
  });

  // ---- fly: keep the tilt and heading, move the centre, ease the distance ----
  const RADIUS = {town:9000, stream:16000, lake:6000, substation:3500, hospital:3500, school:3000, water:3500, bridge:2500};
  function flyTo(o){
    const s = spherical(), r1 = o.type === 'town' && (o.kind === 'city' || o.kind === 'town') ? 14000
      : o.type === 'lake' ? Math.max(3000, Math.sqrt(o.ha * 1e4) * 6) : RADIUS[o.type];
    const r = Math.min(r1, FIT.r), t0 = controls.target.clone(), t1 = new THREE.Vector3(o.pos[0], 0, -o.pos[1]);
    const ra = s.radius, reduce = matchMedia('(prefers-reduced-motion: reduce)').matches || CAPTURE;
    const step = k => { const e = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2;
      controls.target.lerpVectors(t0, t1, e);
      camera.position.copy(controls.target).add(new THREE.Vector3().setFromSphericalCoords(ra + (r - ra) * e, Math.max(s.phi, 1e-4), s.theta));
      controls.update(); };
    if (reduce){ step(1); requestRender(); return; }
    const start = performance.now();
    const tick = now => { const k = Math.min((now - start) / 700, 1); step(k); if (k < 1) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  }

  // ---- the card ----
  const kv = (k, v) => `<div class="kv"><span>${k}</span><span>${v}</span></div>`;
  const sec = (h, body, src) => `<div class="sec"><h3>${h}</h3>${body}${src ? `<div class="src">${src}</div>` : ''}</div>`;
  const link = o => `<button type="button" class="lk" data-go="${esc(o.id)}">${esc(o.name)}</button>`;
  const near = (o, type, maxKm) => F.filter(x => x.type === type && x !== o && km(x.pos, o.pos) <= maxKm)
    .sort((a, b) => km(a.pos, o.pos) - km(b.pos, o.pos));
  const ofType = type => F.filter(x => x.type === type && (x.in !== false || type !== 'town'))
    .sort((a, b) => a.pos[0] - b.pos[0]);
  const isCAH = h => /critical access/i.test(h.raw?.type || '');
  function body(o){
    const W = PL.water_window || {};
    const wline = w => w.q ? `${w.q.served ? w.q.served.toLocaleString('en-US') + ' served · ' : ''}${w.q.violations} violation${w.q.violations === 1 ? '' : 's'}${w.q.health_based ? `, ${w.q.health_based} health-based` : ''}` : 'no SDWIS detail';
    if (o.type === 'town'){
      const hosp = F.filter(x => x.type === 'hospital').sort((a, b) => km(a.pos, o.pos) - km(b.pos, o.pos))[0];
      const water = near(o, 'water', 3), schools = near(o, 'school', 3), poor = near(o, 'bridge', 3).filter(x => x.raw.cond === 'P').length;
      const util = (PL.utilities || []).find(u => new RegExp(`\\b${o.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(u));
      return sec('Services', (hosp ? kv('Nearest hospital', `${link(hosp)}${isCAH(hosp) ? ' · Critical Access' : ''}, ${/derived/.test(hosp.raw.provenance || '') ? 'about ' : ''}${fmtKm(km(hosp.pos, o.pos))} km`) : kv('Nearest hospital', '<span class="gap">none in this map</span>')) +
          kv('Electric utility', util ? esc(util) : PL.utilities?.length === 1 ? esc(PL.utilities[0]) : (PL.utilities?.length ? `one of ${PL.utilities.length} listed for the county` : '<span class="gap">not listed</span>')) +
          kv('Drinking water', water.length ? water.slice(0, 3).map(link).join('<br>') : '<span class="gap">no system mapped here</span>'),
          `Straight-line distances · EIA-861${PL.utilities_year ? ' (' + esc(PL.utilities_year) + ')' : ''} · EPA SDWIS`) +
        sec('Within 3 km', kv('Schools', schools.length ? schools.slice(0, 3).map(link).join('<br>') : '0') + kv('Bridges rated poor', String(poor)),
          'Counts and public names only; never addresses or owners');
    }
    if (o.type === 'stream') return sec('Inside the county', kv('Length', `${o.km} km`), 'USGS National Hydrography Dataset');
    if (o.type === 'lake') return sec(o.in ? 'Lake' : 'Outside the county', kv('Area', `${o.ha >= 100 ? (o.ha / 100).toFixed(1) + ' km²' : o.ha + ' ha'}`), 'USGS National Hydrography Dataset');
    if (o.type === 'substation') return sec('What public data says', kv('Voltage', o.kv ? esc(o.kv) : '<span class="gap">not tagged</span>') +
        kv('Operator', o.operator ? esc(o.operator) : '<span class="gap">not tagged</span>'), 'OpenStreetMap, ODbL') +
      sec('What it does not say', 'Loading, capacity and feeder layout are not public. RuralSim never shows a utility’s private network data.');
    if (o.type === 'hospital'){
      const towns = F.filter(x => x.type === 'town' && x.in).sort((a, b) => km(a.pos, o.pos) - km(b.pos, o.pos));
      return sec('Hospital', kv('Type', esc(o.raw.type || 'hospital')) + kv('Position', /derived/.test(o.raw.provenance || '') ? '<span class="gap">derived: placed at the town centre</span>' : 'observed'), 'CMS Hospital General Information') +
        (towns.length ? sec('Straight-line distance', towns.slice(0, 8).map(t => kv(link(t), fmtKm(km(t.pos, o.pos)) + ' km')).join(''), 'Drive times along the road network come later, tagged as derived') : '');
    }
    if (o.type === 'school'){ const t = F.filter(x => x.type === 'town').sort((a, b) => km(a.pos, o.pos) - km(b.pos, o.pos))[0];
      return sec('School', t ? kv('Nearest town', `${link(t)}, ${fmtKm(km(t.pos, o.pos))} km`) : '', 'OpenStreetMap, ODbL'); }
    if (o.type === 'water'){ const q = o.q;
      return sec('The system', (q?.served ? kv('People served', q.served.toLocaleString('en-US')) : '') + (q?.source ? kv('Source', esc(q.source)) : '') +
          kv('Position', 'at the town it serves'), 'EPA SDWIS') +
        (q ? sec(`Violations since ${esc((W.since || '').slice(0, 4))}`, kv('Health-based', String(q.health_based)) + kv('Monitoring, reporting and other', String(q.violations - q.health_based)),
          `EPA SDWIS, retrieved ${esc(W.asof || '')}`) : ''); }
    if (o.type === 'bridge'){ const x = o.raw;
      return sec('National Bridge Inventory', kv('Condition', esc(COND[x.cond] || 'not rated')) + (unq(x.carries) ? kv('Carries', esc(titled(unq(x.carries)))) : '') +
        (unq(x.crosses) ? kv('Crosses', esc(titled(unq(x.crosses)))) : '') + (x.year_built ? kv('Built', esc(x.year_built)) : ''), 'FHWA NBI'); }
    return '';
  }
  function subtitle(o){
    if (o.type === 'town') return `${titled(o.kind)}${o.in ? '' : ' · outside the county'}`;
    if (o.type === 'substation') return o.in ? 'Substation' : 'Substation · outside the county';
    if (o.type === 'hospital') return isCAH(o) ? 'Critical Access Hospital' : 'Hospital';
    return KIND[o.type];
  }
  function select(o, {fly = false, keepHash = false} = {}){
    sel = o || null; tip.hidden = true;
    if (!sel){ card.hidden = true; placeLabels(); requestRender();
      if (/place=/.test(location.hash)) history.replaceState(null, '', location.pathname + location.search);
      return; }
    const list = ofType(o.type), i = list.indexOf(o), prev = list[i - 1], next = list[i + 1];
    card.innerHTML = `<button type="button" class="x" aria-label="Close">×</button>
      <div class="crumb"><button type="button" data-fit>${CNAME}</button> › ${PLURAL[o.type]}</div>
      <h2>${esc(o.name)}</h2><div class="sub">${esc(subtitle(o))}</div>${body(o)}
      <div class="nav"><button type="button" data-go="${prev ? esc(prev.id) : ''}" ${prev ? '' : 'disabled'} aria-label="Previous">‹ ${prev ? esc(prev.name) : 'first'}</button>
      <button type="button" data-fit>Whole county</button>
      <button type="button" data-go="${next ? esc(next.id) : ''}" ${next ? '' : 'disabled'} aria-label="Next">${next ? esc(next.name) : 'last'} ›</button></div>`;
    card.hidden = false; hideHint();
    card.querySelector('.x').onclick = () => select(null);
    card.querySelectorAll('[data-fit]').forEach(bt => bt.onclick = () => { select(null); setView(0, spherical().theta, FIT.r); fitTarget(); });
    card.querySelectorAll('[data-go]').forEach(bt => bt.dataset.go && (bt.onclick = () => select(byId.get(bt.dataset.go), {fly:true})));
    if (!keepHash) history.replaceState(null, '', `${location.pathname}${location.search}#place=${encodeURIComponent(o.id).replace(/%2F/g, '/')}`);
    if (fly) flyTo(o); placeLabels(); requestRender();
  }
  const fitTarget = () => P.boundaries.then(b => { const all = (b.county_parts || [b.county]).flat();
    const xs = all.map(p => p[0]), ys = all.map(p => p[1]);
    controls.target.set((Math.min(...xs) + Math.max(...xs)) / 2, 0, -(Math.min(...ys) + Math.max(...ys)) / 2);
    setView(0, spherical().theta, FIT.r); });
  addEventListener('keydown', e => { if (e.key === 'Escape' && sel && about.hidden) select(null); });
  controls.addEventListener('change', () => { tip.hidden = true; });

  // ---- search by name: never by address ----
  const input = find.querySelector('input'), ul = find.querySelector('ul'); let hits = [], act = -1;
  const show = () => { ul.hidden = !hits.length; input.setAttribute('aria-expanded', String(!!hits.length));
    ul.innerHTML = hits.map((o, i) => `<li role="option" id="rs-o${i}" aria-selected="${i === act}" data-i="${i}">${esc(o.name)}<span>${esc(KIND[o.type])}</span></li>`).join('');
    input.setAttribute('aria-activedescendant', act >= 0 ? `rs-o${act}` : ''); };
  input.addEventListener('input', () => { const q = input.value.trim().toLowerCase(); act = -1;
    hits = q.length < 2 ? [] : F.filter(o => o.type !== 'bridge' && (o.type !== 'substation' || o.named) && o.name.toLowerCase().includes(q))
      .sort((a, b) => (b.name.toLowerCase().startsWith(q) - a.name.toLowerCase().startsWith(q)) || (a.in === false) - (b.in === false) || a.pri - b.pri).slice(0, 8);
    show(); });
  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp'){ e.preventDefault(); if (!hits.length) return;
      act = (act + (e.key === 'ArrowDown' ? 1 : -1) + hits.length) % hits.length; show(); }
    else if (e.key === 'Enter' && hits.length){ pick(hits[Math.max(act, 0)]); }
    else if (e.key === 'Escape'){ hits = []; show(); input.blur(); } });
  ul.addEventListener('pointerdown', e => { const li = e.target.closest('li'); if (li){ e.preventDefault(); pick(hits[+li.dataset.i]); } });
  input.addEventListener('blur', () => setTimeout(() => { hits = []; show(); }, 150));
  const pick = o => { input.value = o.name; hits = []; show(); select(o, {fly:true}); };
  window.__RURALSIM_PLACES = {select: id => select(byId.get(id), {fly:true}), ids: () => F.map(o => o.id)};
}
