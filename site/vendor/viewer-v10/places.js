// RuralSim county viewer, v8 (D-070 steps 1 to 3, D-073): names you can click, five views, and public
// civic data: Census town populations and limits, electric service areas (HIFLD), fire and EMS
// stations (USGS) and FCC fiber availability by H3 hexagon. Outlines and hexagons come from
// areas.json, fetched only when a layer or card needs them. A hexagon with fewer than five fiber
// locations is never drawn (it could single out a home); it still counts in the totals.
// v7: five views. Labels,
// hover, a card per place, fly-to, search by name, a #place= link, and a "View as" switcher
// (#view=). A view only changes which layers start on, which names show first and the order of a
// card's facts; it never changes the facts, so every stakeholder sees the same numbers. One shared copy on ruralsim.io, served compressed and
// cached across counties like three.js; a county viewer imports it only when its places.json exists.
// Everything here is optional: the map works without it.
// Privacy (D-070): public names and counts only. Search is by name, never by address; no
// addresses, parcels, owners, contacts, meters or feeders are read or shown.
export function mountPlaces({THREE, P, mapEl, mapSize, camera, renderer, controls, groups, FIT, spherical, setView,
                             requestRender, hideHint, esc, COARSE, CAPTURE, CNAME, about, terrainReady, fetchOptJ}){
  const pcss = document.createElement('style');
  pcss.textContent = `
#rs-labels{position:absolute;inset:0;z-index:2;pointer-events:none;overflow:hidden}
.rs-lb{position:absolute;left:0;top:0;white-space:nowrap;font-weight:600;font-size:13px;color:#1b252e;cursor:pointer;pointer-events:auto;
  text-shadow:0 0 3px #fcfbf7,0 0 3px #fcfbf7,0 0 5px #fcfbf7,0 0 7px #fcfbf7;padding:1px 3px;border-radius:4px}
.rs-lb:hover{background:rgba(252,251,247,.9)}
.rs-lb.big{font-size:15px;font-weight:750}.rs-lb.out{color:#55616b;font-weight:500;font-size:12px}
.rs-lb.small{font-size:12px;font-weight:500}
.rs-lb.water{color:#1f4fd0;font-style:italic;font-weight:500;font-size:12px}
.rs-lb.sel{color:#1f4fd0}
.rs-lb.pt:after{content:'';position:absolute;left:50%;bottom:-7px;width:6px;height:6px;margin-left:-4px;border-radius:50%;background:#1b252e;border:1.5px solid #fcfbf7}
.rs-lb.pt.out:after{background:#7a8794}.rs-lb.pt.ems:after{background:#c2410c}.rs-lb.terr{color:#3d4f63;font-style:italic}.rs-lb.pt.sel:after{display:none}
#rs-tip{position:absolute;z-index:6;pointer-events:none;background:#1b252e;color:#f4f1e8;font-size:12px;line-height:1.35;padding:6px 9px;border-radius:6px;white-space:nowrap;transform:translate(-50%,calc(-100% - 14px))}
#rs-pin{position:absolute;z-index:3;width:12px;height:12px;margin:-8px 0 0 -8px;border-radius:50%;background:#c2410c;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.35);pointer-events:none}
#rs-find{position:absolute;z-index:5;left:16px;top:16px;width:320px}
#rs-find input{box-sizing:border-box;width:100%;height:38px;border:1px solid #cdc9bb;border-radius:19px;background:rgba(252,251,247,.97);padding:0 14px 0 34px;font:inherit;color:#1b252e}
#rs-find input::placeholder{color:#55616b;opacity:1}
#rs-find:before{content:'⌕';position:absolute;left:13px;top:8px;color:#55616b;font-size:16px}
#rs-find ul{list-style:none;margin:4px 0 0;padding:4px;background:#fcfbf7;border:1px solid #cdc9bb;border-radius:10px;box-shadow:0 8px 24px rgba(27,37,46,.16)}
#rs-find li{display:flex;justify-content:space-between;gap:10px;padding:6px 10px;border-radius:6px;cursor:pointer}
#rs-find li[aria-selected=true],#rs-find li:hover{background:#e7e4d9}
#rs-find li span{color:#55616b;font-size:12px}
#rs-card{position:absolute;z-index:6;left:16px;top:104px;width:340px;max-height:calc(100% - 120px);overflow:auto;background:#fcfbf7;border:1px solid #cdc9bb;border-radius:12px;box-shadow:0 10px 30px rgba(27,37,46,.18)}
#rs-card .crumb{padding:10px 40px 0 14px;font-size:12px;color:#55616b}
#rs-card .crumb button{border:0;background:none;padding:0;color:#1f4fd0;cursor:pointer}
#rs-card h2{margin:2px 14px 0;font-weight:750;font-size:21px;line-height:1.15;letter-spacing:-.01em}
#rs-card .sub{margin:2px 14px 10px;color:#55616b}
#rs-card .sec{border-top:1px solid #e7e4d9;padding:8px 14px}
#rs-card h3{margin:0 0 4px;font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.06em;color:#55616b}
#rs-card .kv{display:flex;justify-content:space-between;gap:12px}#rs-card .kv>span:first-child{white-space:nowrap}#rs-card .kv>span:last-child{text-align:right;font-weight:600}
#rs-card .src{font-size:11px;color:#55616b;margin-top:2px}
#rs-card .gap{color:#1f4fd0}
#rs-card .nav{display:flex;gap:8px;padding:10px 14px 12px;border-top:1px solid #e7e4d9}
#rs-card .nav button{flex:1;min-width:0;border:1px solid #cdc9bb;background:#e7e4d9;border-radius:8px;padding:7px 4px;font-size:12px;font-weight:600;cursor:pointer;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#rs-card .nav button:disabled{opacity:.45;cursor:default}
#rs-card .x{position:absolute;right:6px;top:4px;width:32px;height:32px;border:0;background:none;font-size:20px;color:#55616b;cursor:pointer}
#rs-card .lk{border:0;background:none;padding:0;color:#1f4fd0;cursor:pointer;text-align:right;font-weight:600}
#rs-views{position:absolute;z-index:5;left:16px;top:62px;right:72px;display:flex;flex-wrap:wrap;gap:6px;align-items:center}
#rs-views span{font-size:12px;font-weight:600;color:#55616b;background:rgba(252,251,247,.9);border-radius:10px;padding:2px 8px}
#rs-views button{height:30px;border:1px solid #cdc9bb;border-radius:15px;background:rgba(252,251,247,.97);padding:0 12px;font:inherit;font-size:13px;font-weight:600;color:#1b252e;cursor:pointer;white-space:nowrap}
#rs-views button[aria-pressed=true]{background:#1f4fd0;border-color:#1f4fd0;color:#ffffff}
#rs-card ul.ls{list-style:none;margin:0;padding:0}#rs-card ul.ls li{display:flex;justify-content:space-between;gap:10px;padding:2px 0}
#rs-card .towns{display:flex;flex-wrap:wrap;gap:6px}
#rs-card .towns button{border:1px solid #cdc9bb;background:#e7e4d9;border-radius:14px;padding:4px 10px;font:inherit;font-size:13px;font-weight:600;cursor:pointer}
#rs-card .bar{height:6px;border-radius:3px;background:#e7e4d9;margin:3px 0 6px}#rs-card .bar i{display:block;height:100%;border-radius:3px;background:#1d6a3a}
#rs-card .note{font-size:12px;color:#55616b;margin-top:4px}
.rs-lg{display:flex;gap:10px;flex-wrap:wrap;font-size:11px;color:#55616b;padding:2px 0 6px 30px}.rs-lg i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}
@media (max-width:760px){
  #rs-views{left:12px;right:64px;top:142px;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none}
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
    school:'School', water:'Water system', bridge:'Bridge', ems:'Fire / EMS station', territory:'Electric utility area', fiber:'Fiber hexagon'};
  const PLURAL = {town:'Towns', stream:'Rivers and creeks', lake:'Lakes', substation:'Substations', hospital:'Hospitals',
    school:'Schools', water:'Water systems', bridge:'Bridges', ems:'Fire and EMS stations', territory:'Electric utility areas', fiber:'Fiber by hexagon'};
  const LAYER_OF = {stream:'hydrology', lake:'waterbodies', substation:'grid_assets', hospital:'facilities',
    school:'facilities', water:'facilities', bridge:'bridges', ems:'ems', territory:'territories'};
  const COND = {G:'good', F:'fair', P:'poor'};
  let F = [], byId = new Map(), PL = null, T = null, sel = null, BR = [];

  // ---- the link: #view=utilities&place=town/pender; each part is kept when the other changes ----
  const hashGet = k => new URLSearchParams(location.hash.slice(1)).get(k);
  const hashSet = (k, v) => { const h = new URLSearchParams(location.hash.slice(1));
    if (v) h.set(k, v); else h.delete(k);
    const s = h.toString().replace(/%2F/g, '/');
    history.replaceState(null, '', location.pathname + location.search + (s ? '#' + s : '')); };

  // ---- five views (D-070 step 2): presets only. `layers` lists what starts on (the rest start
  // off); `zoom` and `pri` bring a kind of name forward; `first` orders a town card's services ----
  const ALL = null;
  const VIEWS = {
    everyone:  {label:'Everyone', layers:ALL, off:['town_limits','territories','fiber']},
    leaders:   {label:'County leaders', layers:['land_cover','hydrology','waterbodies','roads','rail','bridges','facilities','ems','town_limits','boundaries','terrain'],
                zoom:{hospital:9, school:0.6}, pri:{hospital:-2}, first:['hospital','water','utility','ems']},
    utilities: {label:'Utilities', layers:['waterbodies','roads','rail','grid_lines','grid_assets','territories','fiber','boundaries','terrain'],
                zoom:{substation:9, territory:9}, pri:{substation:-4, territory:-5}, first:['utility','fiber','hospital','water']},
    health:    {label:'Hospitals & EMS', layers:['waterbodies','roads','facilities','ems','boundaries','terrain'],
                zoom:{hospital:9, school:0, ems:9}, pri:{hospital:-4, ems:-3}, first:['hospital','ems','water','utility']},
    residents: {label:'Residents', layers:['land_cover','hydrology','waterbodies','roads','buildings','bridges','facilities','ems','boundaries','terrain'],
                zoom:{school:0.6}, pri:{}, first:['water','hospital','ems','utility','fiber']},
  };
  let VK = VIEWS[hashGet('view')] ? hashGet('view') : 'everyone', V = VIEWS[VK];
  const zoomOf = o => o.zoom === 0 ? 0 : V.zoom?.[o.type] ?? o.zoom,   // never labels what is unlabelled by default
        priOf = o => o.pri + (V.pri?.[o.type] ?? 0);

  const ready = Promise.allSettled([terrainReady, P.places ?? Promise.resolve(null), P.facilities, P.bridges]).then(([t, pl, fac, br]) => {
    T = t.value || null; PL = pl.value || {}; const f = fac.value || {}, b = br.value || []; BR = b;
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
    (PL.ems || []).forEach((x, i) => add({type:'ems', i, name:x.name, raw:x, pos:x.pos, in:x.in, cls: x.in ? 'small ems' : 'out ems', pri: x.in ? 6 : 8.5, zoom:0.3, dot:true}));
    (PL.towns || []).forEach((x, i) => { const o = F.find(q => q.type === 'town' && q.i === i); if (o){ o.census = x.census; o.within = x.within; } });
    b.forEach((x, i) => add({type:'bridge', i, name: unq(x.carries) ? `${titled(unq(x.carries))} over ${titled(unq(x.crosses))}` : 'Bridge',
      raw:x, pos:x.pos, pri:9, zoom:0}));
    for (const o of F) o.h = T ? T.terrH(o.pos[0], o.pos[1]) : 0;
    placeLabels();
    const id = hashGet('place');
    if (id && byId.has(id)) select(byId.get(id), {fly:true, keepHash:true});
    else if (VK !== 'everyone') brief();
  });

  // ---- labels: priority order, the zoom each appears at, and no two overlapping ----
  const v3 = new THREE.Vector3(), pool = [];
  const toScreen = o => { v3.set(o.pos[0], o.h + 20, -o.pos[1]).project(camera);
    if (v3.z > 1) return null; const {w, h} = mapSize(); return [(v3.x + 1) / 2 * w, (1 - v3.y) / 2 * h]; };
  const layerOn = o => !LAYER_OF[o.type] || groups[LAYER_OF[o.type]]?.visible !== false;
  function placeLabels(){
    if (!F.length) return;
    const {w, h} = mapSize(), zr = spherical().radius / FIT.r, boxes = [];
    const cand = F.filter(o => zoomOf(o) && zr <= zoomOf(o) && layerOn(o) || o === sel).sort((a, b) => (a === sel ? -1 : b === sel ? 1 : priOf(a) - priOf(b)));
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
    const r = mapEl.getBoundingClientRect(), o = nearest(e.clientX - r.left, e.clientY - r.top, COARSE ? 22 : 12) || areaAt(e);
    if (o) select(o, {fly: o.type !== 'fiber' && o.type !== 'territory'});
  });

  // ---- fly: keep the tilt and heading, move the centre, ease the distance ----
  const RADIUS = {town:9000, stream:16000, lake:6000, substation:3500, hospital:3500, school:3000, water:3500, bridge:2500, ems:3500, territory:20000, fiber:3000};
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
      const areasHere = (AR?.territories || []).filter(t => t.rings.some(r => inRing(o.pos[0], o.pos[1], r)));
      const ems = F.filter(x => x.type === 'ems').sort((a, b) => km(a.pos, o.pos) - km(b.pos, o.pos))[0];
      const lim = AR?.town_limits?.find(t => t.geoid === o.census?.geoid);
      const fib = AR?.fiber ? (lim ? AR.fiber.cells.filter(h => lim.rings.some(r => inRing(h.ring.reduce((a, q) => a + q[0], 0) / h.ring.length, h.ring.reduce((a, q) => a + q[1], 0) / h.ring.length, r)))
        : AR.fiber.cells.filter(h => km([h.ring[0][0], h.ring[0][1]], o.pos) <= 1.5)) : null;
      const rows = {
        ems: ems ? kv('Nearest fire / EMS station', `${link(ems)}, ${fmtKm(km(ems.pos, o.pos))} km`) : (PL.ems ? kv('Nearest fire / EMS station', '<span class="gap">none in this map</span>') : ''),
        fiber: fib ? kv(lim ? 'Fiber in town limits' : 'Fiber within 1.5 km', fib.length ? `${fib.reduce((a, h) => a + h.n, 0).toLocaleString('en-US')} locations` : '<span class="gap">none drawn</span>') : '',
        hospital: hosp ? kv('Nearest hospital', `${link(hosp)}${isCAH(hosp) ? ' · Critical Access' : ''}, ${/derived/.test(hosp.raw.provenance || '') ? 'about ' : ''}${fmtKm(km(hosp.pos, o.pos))} km`) : kv('Nearest hospital', '<span class="gap">none in this map</span>'),
        utility: kv('Electric utility', areasHere.length ? areasHere.map(t => byId.has('territory/' + slug(t.name)) ? link(byId.get('territory/' + slug(t.name))) : esc(t.name)).join('<br>') : util ? esc(util) : PL.utilities?.length === 1 ? esc(PL.utilities[0]) : (PL.utilities?.length ? `one of ${PL.utilities.length} listed for the county` : '<span class="gap">not listed</span>')),
        water: kv('Drinking water', water.length ? water.slice(0, 3).map(link).join('<br>') : '<span class="gap">no system mapped here</span>')};
      const c = o.census, CV = PL.census?.vintage || '';
      const people = c ? (c.pop != null ? kv('Residents', `${c.pop.toLocaleString('en-US')}`) +
          (c.pop2020 ? kv('Since 2020', `${c.pop >= c.pop2020 ? 'up' : 'down'} ${Math.abs(100 * (c.pop - c.pop2020) / c.pop2020).toFixed(1)}%`) : '') +
          (c.in_county != null ? kv('Inside this county', c.in_county.toLocaleString('en-US')) : '')
        : `<div class="note">${c.cdp ? 'A Census-designated place: the Census Bureau publishes no yearly estimate for it.' : 'No Census estimate for this place.'}</div>`)
        : o.within ? `<div class="note">Inside the limits of ${esc(o.within)}; the Census counts its people there.</div>` : '';
      const order = (V.first || ['hospital', 'utility', 'water']).concat(['hospital', 'ems', 'utility', 'water', 'fiber']).filter((k, i, a) => a.indexOf(k) === i);
      return (people ? sec('People', people, c?.pop != null ? `U.S. Census Bureau, ${esc(CV)}${c.pop2020 ? '; change from the July 2020 estimate' : ''}` : 'U.S. Census Bureau') : '') +
        sec('Services', order.map(k => rows[k] || '').join(''),
          `Straight-line distances · ${areasHere.length ? 'HIFLD utility areas (approximate)' : 'EIA-861' + (PL.utilities_year ? ' (' + esc(PL.utilities_year) + ')' : '')} · EPA SDWIS${PL.ems ? ' · USGS' : ''}${fib ? ` · FCC fiber, as of ${esc(AR.fiber.as_of || '')}, hexagons of 5+ locations` : ''}`) +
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
    if (o.type === 'ems'){
      const towns = F.filter(x => x.type === 'town' && x.in).sort((a, b) => km(a.pos, o.pos) - km(b.pos, o.pos));
      return sec('Station', kv('Listed as', esc(o.raw.kind || 'Fire / EMS station')) + (o.in === false ? kv('Where', 'outside the county') : ''),
          'USGS National Structures Dataset') +
        (towns.length ? sec('Straight-line distance', towns.slice(0, 6).map(t => kv(link(t), fmtKm(km(t.pos, o.pos)) + ' km')).join('')) : '') +
        sec('What the federal file does not say', 'Which stations run an ambulance, how they are staffed, and response times. RuralSim shows only what the file lists.');
    }
    if (o.type === 'territory'){ const t = o.raw;
      return sec('Electric utility area', kv('Share of the county', `${t.share >= 0.995 ? 'all' : Math.max(1, Math.round(100 * t.share)) + '%'}`) +
          `<div class="bar"><i style="width:${Math.min(100, 100 * t.share)}%"></i></div>` +
          (t.type ? kv('Type', esc(t.type)) : '') + (t.eia_id ? kv('EIA utility ID', esc(t.eia_id)) : '') + (t.validated ? kv('Outline checked', esc(t.validated)) : ''),
          'HIFLD Electric Retail Service Territories, via NTIA') +
        sec('Read with care', 'Outlines are approximate and can overlap; a wholesale supplier can share an area with the retail utility. Which utility serves a given home is for the utility to say.');
    }
    if (o.type === 'fiber'){ const h = o.raw;
      return sec('This hexagon (about 0.7 km²)', kv('Locations where fiber is offered', h.n.toLocaleString('en-US')) + kv('Providers offering fiber', String(h.p)) +
          (h.d ? kv('Fastest advertised download', `${h.d.toLocaleString('en-US')} Mbps`) : ''), `FCC National Broadband Map, as of ${esc(AR?.fiber?.as_of || '')}`) +
        sec('Read with care', 'Offered means a provider reports it can connect a location within 10 business days, not that anyone subscribes. Hexagons with fewer than 5 locations are counted in totals but never drawn.');
    }
    if (o.type === 'bridge'){ const x = o.raw;
      return sec('National Bridge Inventory', kv('Condition', esc(COND[x.cond] || 'not rated')) + (unq(x.carries) ? kv('Carries', esc(titled(unq(x.carries)))) : '') +
        (unq(x.crosses) ? kv('Crosses', esc(titled(unq(x.crosses)))) : '') + (x.year_built ? kv('Built', esc(x.year_built)) : ''), 'FHWA NBI'); }
    return '';
  }
  function subtitle(o){
    if (o.type === 'town' && o.census?.pop != null) return `${titled(o.kind)}${o.in ? '' : ' · outside the county'} · ${o.census.pop.toLocaleString('en-US')} residents`;
    if (o.type === 'town') return `${titled(o.kind)}${o.in ? '' : ' · outside the county'}`;
    if (o.type === 'substation') return o.in ? 'Substation' : 'Substation · outside the county';
    if (o.type === 'hospital') return isCAH(o) ? 'Critical Access Hospital' : 'Hospital';
    return KIND[o.type];
  }
  function select(o, {fly = false, keepHash = false} = {}){
    sel = o || null; tip.hidden = true;
    if (!sel){ card.hidden = true; placeLabels(); requestRender();
      hashSet('place', null);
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
    if (!keepHash && o.type !== 'fiber') hashSet('place', o.id);
    if (!AR && o.type === 'town' && (o.census || PL.census)) areas();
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


  // ---- areas.json (D-073): town limits, electric service areas, fiber hexagons; fetched once, on demand ----
  const world = groups.terrain?.parent;
  for (const k of ['ems', 'town_limits', 'territories', 'fiber']) if (!groups[k] && world){
    const g = new THREE.Group(); g.name = k; world.add(g); groups[k] = g; }
  let AR = null, arP = null;
  const areas = () => arP ??= (fetchOptJ ? fetchOptJ('areas.json') : Promise.resolve(null)).then(a => { AR = a || {}; onAreas(); return AR; },
    e => { console.warn('RuralSim: areas.json', e); AR = {}; return AR; });
  const TCOL = [0x2f6db5, 0xb5532f, 0x6b8e23, 0x8e44ad, 0xc29a1c, 0x1f8a8a, 0x9c2f5e, 0x5d5d5d];
  const FCOL = n => n >= 100 ? 0x1f5c3a : n >= 20 ? 0x3f8f5c : 0x8cc49a;
  const drape = (ring, lift = 12) => { const pts = [];
    for (let i = 0; i <= ring.length; i++){ const a = ring[i % ring.length], b = ring[(i + 1) % ring.length];
      if (i === ring.length){ pts.push(a); break; }
      const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 150));
      for (let k = 0; k < n; k++) pts.push([a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n]); }
    return pts.map(([x, y]) => new THREE.Vector3(x, (T ? T.terrH(x, y) : 0) + lift, y)); };   // groups sit in the mirrored world: local z = +north
  const outline = (rings, color, opacity = 1, lift) => rings.map(r => new THREE.Line(new THREE.BufferGeometry().setFromPoints(drape(r, lift)),
    new THREE.LineBasicMaterial({color, transparent: opacity < 1, opacity, depthTest: false})));
  const built = {};
  const BUILD = {
    town_limits: () => (AR.town_limits || []).forEach(t => groups.town_limits.add(...outline(t.rings, t.in ? 0xc2410c : 0x9aa3a8, 0.95, 10))),
    territories: () => (AR.territories || []).forEach((t, i) => groups.territories.add(...outline(t.rings, TCOL[i % TCOL.length], 1, 20))),
    fiber: () => { const cells = AR.fiber?.cells || []; if (!cells.length) return;
      const pos = [], col = [], c = new THREE.Color();
      cells.forEach(h => { const cx = h.ring.reduce((a, q) => a + q[0], 0) / h.ring.length, cy = h.ring.reduce((a, q) => a + q[1], 0) / h.ring.length;
        const y = (T ? T.terrH(cx, cy) : 0) + 25; c.setHex(FCOL(h.n));
        h.ring.forEach((q, k) => { const r = h.ring[(k + 1) % h.ring.length];
          pos.push(cx, y, cy, q[0], y, q[1], r[0], y, r[1]); for (let j = 0; j < 3; j++) col.push(c.r, c.g, c.b); }); });
      const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
      g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
      const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({vertexColors: true, transparent: true, opacity: 0.55, depthTest: false, side: THREE.DoubleSide}));
      m.renderOrder = 5; groups.fiber.add(m); },
  };
  const ensure = k => areas().then(() => { if (!built[k] && BUILD[k]){ built[k] = true; BUILD[k](); } requestRender(); });
  function onAreas(){
    (AR.territories || []).forEach((t, i) => { if (!byId.has('territory/' + slug(t.name)))
      { const o = {type:'territory', i, name:t.name, raw:t, pos:t.pos, in:true, cls:'small terr', pri:4.5, zoom:0.5}; o.id = 'territory/' + slug(t.name);
        o.h = T ? T.terrH(o.pos[0], o.pos[1]) : 0; byId.set(o.id, o); F.push(o); } });
    if (sel) select(sel, {keepHash:true}); else if (!card.hidden && BRIEF[VK]) brief();
  }
  // new layer rows, after the page's own rows exist; off by default except EMS points
  const ROWS = [['ems', 'Fire and EMS stations', 'ems_stations', '<span style="width:10px;height:10px;border-radius:50%;background:#c2410c"></span>', true],
    ['town_limits', 'Town limits', 'town_limits', '<span style="width:22px;border-top:2px dotted #c2410c"></span>', false],
    ['territories', 'Electric utility areas', 'utility_territories', '<span style="width:22px;border-top:3px solid #2f6db5"></span>', false, 'approximate'],
    ['fiber', 'Fiber offered, by hexagon', 'fiber', '<span style="width:10px;height:10px;background:#3f8f5c;opacity:.7"></span>', false]];
  Promise.all([P.meta, ready]).then(([meta]) => setTimeout(() => {
    const rowsEl = document.getElementById('rs-rows'); if (!rowsEl) return;
    const after = document.getElementById('ck_facilities')?.closest('.rs-row')?.nextElementSibling;
    for (const [id, label, mk, sw, on, tag] of ROWS){
      const m = meta[mk]; if (!m || (id === 'ems' && !(PL?.ems || []).length)) continue;
      const row = document.createElement('div'); row.className = 'rs-row';
      row.innerHTML = `<input type="checkbox" ${on ? 'checked' : ''} id="ck_${id}"><span class="rs-sw" aria-hidden="true">${sw}</span>` +
        `<label for="ck_${id}">${label}</label>${tag ? `<span class="rs-tag">${tag}</span>` : ''}` +
        `<button type="button" class="rs-chev" aria-expanded="false" aria-label="Source for ${label}">⌄</button>`;
      const prov = document.createElement('div'); prov.className = 'rs-prov'; prov.hidden = true;
      prov.innerHTML = `<div><b>Source</b> ${esc(m.source)}</div>` + (m.vintage ? `<div><b>Vintage</b> ${esc(m.vintage)}</div>` : '') +
        `<div><b>License</b> ${esc(m.license || '')}</div><div><b>Provenance</b> ${esc(m.provenance || 'observed')}</div>` +
        (m.notes ? `<div>${esc(m.notes)}</div>` : '');
      const chev = row.querySelector('.rs-chev');
      chev.onclick = () => { prov.hidden = !prov.hidden; chev.setAttribute('aria-expanded', String(!prov.hidden)); chev.textContent = prov.hidden ? '⌄' : '⌃'; };
      groups[id].visible = on;
      row.querySelector('input').onchange = e => { groups[id].visible = e.target.checked; if (e.target.checked && id !== 'ems') ensure(id);
        placeLabels(); requestRender(); };
      rowsEl.insertBefore(row, after || null); rowsEl.insertBefore(prov, after || null);
      if (id === 'fiber'){ const lg = document.createElement('div'); lg.className = 'rs-lg';
        lg.innerHTML = '<span><i style="background:#8cc49a"></i>5–19</span><span><i style="background:#3f8f5c"></i>20–99</span><span><i style="background:#1f5c3a"></i>100+ locations</span>';
        rowsEl.insertBefore(lg, after || null); }
    }
    if (VK !== 'everyone') setLayers();
  }, 0), () => {});

  // ---- a tap on open ground: a fiber hexagon, else the utility areas there, else the town whose limits hold it ----
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  const inRing = (x, y, r) => { let c = false; for (let i = 0, j = r.length - 1; i < r.length; j = i++){
    const [xi, yi] = r[i], [xj, yj] = r[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; } return c; };
  function ground(e){
    const r = mapEl.getBoundingClientRect(); ndc.set((e.clientX - r.left) / r.width * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera); const hit = ray.intersectObjects(groups.terrain.children, true)[0];
    if (hit) return [hit.point.x, -hit.point.z];
    const t = -ray.ray.origin.y / ray.ray.direction.y; return t > 0 ? [ray.ray.origin.x + ray.ray.direction.x * t, -(ray.ray.origin.z + ray.ray.direction.z * t)] : null;
  }
  function areaAt(e){
    if (!AR) return null; const g = ground(e); if (!g) return null;
    if (groups.fiber.visible && built.fiber){ const h = (AR.fiber?.cells || []).find(c => inRing(g[0], g[1], c.ring));
      if (h) return {type:'fiber', id:'fiber/' + Math.round(g[0]) + '/' + Math.round(g[1]), name:`Fiber: ${h.n.toLocaleString('en-US')} locations`, raw:h, pos:g, h:T ? T.terrH(g[0], g[1]) : 0}; }
    if (groups.territories.visible && built.territories){ const ts = (AR.territories || []).filter(t => t.rings.some(r => inRing(g[0], g[1], r)));
      if (ts.length) return byId.get('territory/' + slug(ts[0].name)); }
    if (groups.town_limits.visible && built.town_limits){ const tl = (AR.town_limits || []).find(t => t.rings.some(r => inRing(g[0], g[1], r)));
      if (tl){ const o = F.find(x => x.type === 'town' && x.census?.geoid === tl.geoid); if (o) return o; } }
    return null;
  }

  // ---- the view switcher and each view's brief ----
  const vbar = document.createElement('div'); vbar.id = 'rs-views'; vbar.setAttribute('role', 'group'); vbar.setAttribute('aria-label', 'View as');
  vbar.innerHTML = '<span>View as</span>' + Object.entries(VIEWS).map(([k, v]) =>
    `<button type="button" data-v="${k}" aria-pressed="${k === VK}">${esc(v.label)}</button>`).join('');
  mapEl.appendChild(vbar);
  const setLayers = () => {
    const boxes = [...document.querySelectorAll('#rs-rows input[type=checkbox]:not(:disabled)')];
    for (const b of boxes){ const id = b.id.replace(/^ck_/, ''), on = (!V.layers || V.layers.includes(id)) && !(V.off || []).includes(id);
      if (b.checked !== on){ b.checked = on; b.onchange?.({target: b}); } }
  };
  function setViewKey(k, {brief: showBrief = true} = {}){
    VK = k; V = VIEWS[k];
    vbar.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === k)));
    hashSet('view', k === 'everyone' ? null : k);
    setLayers();
    if (sel) select(sel, {keepHash:true}); else if (showBrief && k !== 'everyone') brief(); else { card.hidden = true; }
    placeLabels(); requestRender();
  }
  vbar.addEventListener('click', e => { const b = e.target.closest('button[data-v]'); if (b) setViewKey(b.dataset.v); });
  // rows are built from layer_meta: the opening view is applied once the civic rows above are added

  const inCounty = type => F.filter(x => x.type === type && x.in !== false);
  const BRIEF = {
    leaders: () => {
      const n = k => BR.filter(x => (x.cond || '?') === k).length, W = PL.water_window || {};
      const hb = inCounty('water').filter(w => w.q?.health_based > 0).length;
      const towns = inCounty('town').filter(t => ['city', 'town', 'village'].includes(t.kind));
      const C = PL.census, pc = (a, b) => `${a >= b ? 'up' : 'down'} ${Math.abs(100 * (a - b) / b).toFixed(1)}%`;
      const big = towns.filter(t => t.census?.pop != null).sort((a, b) => b.census.pop - a.census.pop).slice(0, 6);
      const people = C?.county ? sec('People', kv('Residents', C.county.pop.toLocaleString('en-US')) + kv('Since 2020', pc(C.county.pop, C.county.pop2020)) +
          (C.outside_towns ? kv('Outside any incorporated town', `${C.outside_towns.pop.toLocaleString('en-US')} (${Math.round(100 * C.outside_towns.pop / C.county.pop)}%)`) : '') +
          big.map(t => kv(link(t), `${t.census.pop.toLocaleString('en-US')} · ${pc(t.census.pop, t.census.pop2020)}`)).join(''),
          `U.S. Census Bureau, ${esc(C.vintage)}: one vintage for the county and its towns`) : '';
      return people + sec('The county as a whole', kv('Cities, towns and villages', String(towns.length)) +
          kv('Hospitals', `${inCounty('hospital').length}${inCounty('hospital').some(isCAH) ? ` · ${inCounty('hospital').filter(isCAH).length} Critical Access` : ''}`) +
          kv('Schools', String(inCounty('school').length)) + kv('Community water systems', String(inCounty('water').length)) +
          (PL.ems ? kv('Fire and EMS stations', String(inCounty('ems').length)) : ''),
          'Counts only, from the layers on this map') +
        sec('Bridges by condition', kv('Good', String(n('G'))) + kv('Fair', String(n('F'))) + kv('Poor', String(n('P'))) +
          (n('?') ? kv('Not rated', String(n('?'))) : ''), 'FHWA National Bridge Inventory') +
        sec('Drinking water', kv('Systems with a health-based violation', `${hb} of ${inCounty('water').length}`),
          `EPA SDWIS${W.since ? ', since ' + esc(W.since.slice(0, 4)) : ''}. A count, not a ranking`);
    },
    utilities: () => {
      const subs = inCounty('substation'), named = subs.filter(s => s.named);
      if (!AR) areas();
      const TS = AR?.territories || [], fb = AR?.fiber;
      return (TS.length ? sec('Electric utility areas', TS.map((t, i) => kv(`<span style="display:inline-block;width:10px;height:3px;background:#${TCOL[i % TCOL.length].toString(16).padStart(6, '0')};vertical-align:middle;margin-right:6px"></span>` +
            (byId.has('territory/' + slug(t.name)) ? link(byId.get('territory/' + slug(t.name))) : esc(t.name)), t.share >= 0.995 ? 'all' : Math.max(1, Math.round(100 * t.share)) + '%')).join(''),
            'HIFLD retail service territories via NTIA: share of the county inside each outline. Approximate; overlaps are real') : '') +
        sec('Retail electric utilities', (PL.utilities || []).length
          ? `<ul class="ls">${PL.utilities.map(u => `<li>${esc(u)}</li>`).join('')}</ul>` : '<span class="gap">none listed</span>',
          `EIA-861${PL.utilities_year ? ' (' + esc(PL.utilities_year) + ')' : ''}: utilities reporting sales in the county`) +
        (fb ? sec('Fiber', kv('Locations where fiber is offered', fb.locations.toLocaleString('en-US')) + kv('In hexagons drawn (5+ each)', fb.drawn.toLocaleString('en-US')),
            `FCC National Broadband Map, as of ${esc(fb.as_of || '')}. Offered, not subscribed`) : '') +
        sec('Substations in the county', kv('Mapped', String(subs.length)) + kv('With a public name', String(named.length)) +
          (named.length ? named.slice(0, 8).map(s => kv(link(s), s.kv ? esc(s.kv) : '')).join('') : ''), 'OpenStreetMap, ODbL') +
        sec('What public data does not show', 'Loading, capacity, feeder layout and customer records are not public. RuralSim never shows a utility’s private network data.');
    },
    health: () => {
      const hs = F.filter(x => x.type === 'hospital'), towns = inCounty('town');
      const far = towns.map(t => [t, Math.min(...hs.map(h => km(h.pos, t.pos)))]).filter(x => isFinite(x[1]) && x[1] >= 1)
        .sort((a, b) => b[1] - a[1]).slice(0, 6);
      return sec('Hospitals on this map', hs.length ? hs.map(h => kv(link(h), isCAH(h) ? 'Critical Access' : esc(h.raw?.type || 'hospital'))).join('')
          : '<span class="gap">none on this map</span>', 'CMS Hospital General Information') +
        (far.length ? sec('Towns farthest from a hospital', far.map(([t, d]) => kv(link(t), `${fmtKm(d)} km`)).join(''),
          'Straight-line distance to the nearest hospital; drive times come later, tagged as derived') : '') +
        (PL.ems ? (() => { const es = F.filter(x => x.type === 'ems');
          const farE = towns.map(t => [t, Math.min(...es.map(h => km(h.pos, t.pos)))]).filter(x => isFinite(x[1]) && x[1] >= 1).sort((a, b) => b[1] - a[1]).slice(0, 4);
          return sec('Fire and EMS stations', kv('In the county', String(inCounty('ems').length)) + kv('Within reach of the map, outside it', String(es.length - inCounty('ems').length)) +
              (farE.length ? '<div class="note">Towns farthest from any station:</div>' + farE.map(([t, d]) => kv(link(t), `${fmtKm(d)} km`)).join('') : ''),
              'USGS National Structures Dataset. It does not say which stations run an ambulance'); })()
          : sec('Fire and EMS stations', '<span class="gap">not on this map yet</span>', 'USGS National Structures Dataset'));
    },
    residents: () => {
      const rank = {city:0, town:1, village:2};
      const towns = inCounty('town').sort((a, b) => (rank[a.kind] ?? 3) - (rank[b.kind] ?? 3) || a.name.localeCompare(b.name)).slice(0, 16);
      return sec('Start from your town', towns.length ? `<div class="towns">${towns.map(t =>
          `<button type="button" data-go="${esc(t.id)}">${esc(t.name)}</button>`).join('')}</div>` : '<span class="gap">no towns on this map</span>',
          'Or search by name above. Search never takes an address') +
        sec('What a town card shows', 'How many people live there (Census), your drinking-water system and its EPA record, the nearest hospital and fire or EMS station, the electric utility, fiber offered in town, and schools and bridges nearby.');
    },
  };
  function brief(){
    if (!BRIEF[VK]) return;
    card.innerHTML = `<button type="button" class="x" aria-label="Close">×</button>
      <div class="crumb"><button type="button" data-fit>${CNAME}</button> › ${esc(V.label)}</div>
      <h2>${esc(V.label)}</h2><div class="sub">Same facts for everyone; this view changes only what comes first</div>${BRIEF[VK]()}`;
    card.hidden = false;
    card.querySelector('.x').onclick = () => { card.hidden = true; };
    card.querySelectorAll('[data-fit]').forEach(bt => bt.onclick = () => { card.hidden = true; setView(0, spherical().theta, FIT.r); fitTarget(); });
    card.querySelectorAll('[data-go]').forEach(bt => bt.onclick = () => select(byId.get(bt.dataset.go), {fly:true}));
  }

  window.__RURALSIM_PLACES = {select: id => select(byId.get(id), {fly:true}), ids: () => F.map(o => o.id),
    view: k => VIEWS[k] && setViewKey(k), views: () => Object.keys(VIEWS)};
}
