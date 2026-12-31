// RuralSim county viewer, v9 (D-074, D-070 step 4): town detail. Near each town the county is cut
// into 3 km squares (viewer_data/detail.json lists them; tools/detail.py writes them). When the map
// is zoomed in close, the squares around the centre are fetched (50-100 KB each) and drawn over the
// county mesh: terrain every 10 m (USGS 3DEP 1/3 arc-second) instead of every ~160 m, land cover at
// its native 30 m (USDA CDL) instead of 60 m, and each building as its real outline instead of a box.
// Everything else on the map (roads, rivers, outlines, markers) is moved onto the finer surface, and
// the squares blend into the county mesh over their outer edge so no seam shows. Squares far from the
// view are dropped again, so a phone never holds more than a few. Outlines carry a height and a
// class only; no name, address or other tag reaches the browser (D-070 privacy lines).
export function mountDetail({THREE, T, index, groups, controls, camera, spherical, requestRender, fetchB, FIT, DATA,
                             mask, SHEET_RGB, FADE, LAND = {}, LOW_MEM}){
  const CELL = index.cell_m, LOAD_R = Math.min(15000, 0.6 * (FIT?.r || 25000)), MAX_KEEP = LOW_MEM ? 8 : 24, PER_PASS = LOW_MEM ? 4 : 9;
  const tiles = new Map(index.tiles.map(t => [t.id, t]));
  const loaded = new Map();                  // id -> {i, j, rect, z, n, mesh, bmesh, cover}
  const pending = new Set();
  const key = (i, j) => `x${i}y${j}`;
  const L = (i, j) => loaded.has(key(i, j));
  const {tm, mesh: cMesh, TW, TH} = T;
  const step = Math.abs(tm.enu_x[1] - tm.enu_x[0]);
  const BAND = Math.max(250, 1.6 * step);
  const EX = T.exag, BASE = T.base;
  const PAL = (index.classes || []).map((c, i) => { const v = parseInt(String(LAND[i] || c[2]).slice(1), 16); return [v >> 16, (v >> 8) & 255, v & 255]; });   // sRGB bytes, as the county texture
  const C0 = new THREE.Color(0x55654a), C1 = new THREE.Color(0x8a7d5a), C2 = new THREE.Color(0x9aa5b0);
  const SHEET = new THREE.Color().setRGB(SHEET_RGB[0] / 255, SHEET_RGB[1] / 255, SHEET_RGB[2] / 255);
  const KIND_COL = [0xf0ebdf, 0xe3d9c9, 0xccd1d4, 0xc08f6c, 0xe2d2a8].map(c => new THREE.Color(c));

  // ---- heights: the county mesh, blended to a loaded square's 10 m grid inside the loaded area ----
  function fineAt(d, x, y){
    const n = d.n, s = (n - 1) / CELL;
    const fx = Math.min(Math.max((x - d.rect[0]) * s, 0), n - 1.001), fy = Math.min(Math.max((d.rect[3] - y) * s, 0), n - 1.001);
    const c0 = Math.floor(fx), r0 = Math.floor(fy), tx = fx - c0, ty = fy - r0, z = d.z, i = r0 * n + c0;
    return z[i] * (1 - tx) * (1 - ty) + z[i + 1] * tx * (1 - ty) + z[i + n] * (1 - tx) * ty + z[i + n + 1] * tx * ty;
  }
  // distance from (x, y) in square (i, j) to the edge of the loaded area, given which squares count as loaded
  function edgeDist(i, j, x, y, has){
    const [x0, y0, x1, y1] = [i * CELL, j * CELL, (i + 1) * CELL, (j + 1) * CELL];
    let d = Infinity;
    const l = has(i - 1, j), r = has(i + 1, j), b = has(i, j - 1), t = has(i, j + 1);
    if (!l) d = Math.min(d, x - x0); if (!r) d = Math.min(d, x1 - x);
    if (!b) d = Math.min(d, y - y0); if (!t) d = Math.min(d, y1 - y);
    if (l && b && !has(i - 1, j - 1)) d = Math.min(d, Math.hypot(x - x0, y - y0));
    if (r && b && !has(i + 1, j - 1)) d = Math.min(d, Math.hypot(x1 - x, y - y0));
    if (l && t && !has(i - 1, j + 1)) d = Math.min(d, Math.hypot(x - x0, y1 - y));
    if (r && t && !has(i + 1, j + 1)) d = Math.min(d, Math.hypot(x1 - x, y1 - y));
    return d;
  }
  // effective height (exaggerated, as T.terrH) for a set of loaded squares
  const effective = (set) => (x, y) => {
    const i = Math.floor(x / CELL), j = Math.floor(y / CELL), d = set.get(key(i, j));
    const c = T.coarseH(x, y);
    if (!d) return c;
    const has = (a, b) => set.has(key(a, b));
    let w = Math.min(1, Math.max(0, edgeDist(i, j, x, y, has) / BAND)); w = w * w * (3 - 2 * w);
    return c + w * ((fineAt(d, x, y) - BASE) * EX - c);
  };
  let E = effective(loaded);
  T.fineH = (x, y) => E(x, y);

  // ---- move everything already drawn by (new - old) height inside the changed area ----
  function redrape(Eold, Enew, box){
    const inBox = (x, y) => x >= box[0] && x <= box[2] && y >= box[1] && y <= box[3];
    const seen = new Set();
    for (const [name, g] of Object.entries(groups)){
      if (name === 'terrain' || name === 'waterbodies') continue;   // lake fills are flat: left at their level
      g.traverse(o => {
        if (o.userData.detail) return;                       // squares' own buildings: rebuilt
        if (o.isInstancedMesh){
          const a = o.instanceMatrix.array; let moved = false;
          for (let k = 0; k < o.count; k++){
            const x = a[k * 16 + 12], y = a[k * 16 + 14];
            if (!inBox(x, y)) continue;
            a[k * 16 + 13] += Enew(x, y) - Eold(x, y); moved = true;
          }
          if (moved){ o.instanceMatrix.needsUpdate = true; o.computeBoundingSphere?.(); }
          return;
        }
        const geo = o.geometry, pos = geo?.attributes?.position;
        if (!pos || seen.has(geo) || !(o.isLine || o.isMesh || o.isPoints)) return;
        seen.add(geo);
        const a = pos.array; let moved = false;
        for (let k = 0; k < a.length; k += 3){
          const x = a[k], y = a[k + 2];
          if (!inBox(x, y)) continue;
          a[k + 1] += Enew(x, y) - Eold(x, y); moved = true;
        }
        if (moved){ pos.needsUpdate = true; geo.computeBoundingSphere(); }
      });
    }
  }

  // ---- the county mesh: squares fully under loaded squares are left out, edge vertices sink under ----
  const cPos = cMesh.geometry.attributes.position, cIdx0 = cMesh.geometry.index.array.slice();
  function updateCoarse(){
    const inside = (x, y) => L(Math.floor(x / CELL), Math.floor(y / CELL));
    const a = cPos.array;
    for (let r = 0; r < TH; r++) for (let c = 0; c < TW; c++){
      const k = (r * TW + c) * 3, x = a[k], y = a[k + 2];
      a[k + 1] = inside(x, y) ? E(x, y) - 2 * EX : T.coarseH(x, y);
    }
    cPos.needsUpdate = true;
    const keep = [];
    for (let t = 0; t < cIdx0.length; t += 3){
      let all = true;
      for (let q = 0; q < 3 && all; q++){ const k = cIdx0[t + q] * 3; all = inside(a[k], a[k + 2]); }
      if (!all) keep.push(cIdx0[t], cIdx0[t + 1], cIdx0[t + 2]);
    }
    cMesh.geometry.setIndex(keep.length === cIdx0.length ? Array.from(cIdx0) : keep);
    cMesh.geometry.computeVertexNormals(); cMesh.geometry.computeBoundingSphere();
  }

  // ---- one square: terrain mesh with its own 30 m land-cover texture ----
  function parse(buf){
    const dv = new DataView(buf), hl = dv.getUint32(4, true);
    const h = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, hl)));
    let off = 8 + hl + ((4 - (8 + hl) % 4) % 4);
    const n = h.dem_n, d = new Int16Array(buf.slice(off, off + n * n * 2)); off += n * n * 2;
    const z = new Float32Array(n * n);
    let rowStart = 0;
    for (let r = 0; r < n; r++){
      rowStart += d[r * n]; let q = rowStart; z[r * n] = q / 10 + h.z0;
      for (let c = 1; c < n; c++){ q += d[r * n + c]; z[r * n + c] = q / 10 + h.z0; }
    }
    const lc = new Uint8Array(buf, off, h.lc_n * h.lc_n); off += h.lc_n * h.lc_n; off += off % 2;
    const nb = h.buildings;
    const counts = new Uint16Array(buf.slice(off, off + 2 * nb)); off += 2 * nb;
    const hs = new Uint16Array(buf.slice(off, off + 2 * nb)); off += 2 * nb;
    let nv = 0; for (const c of counts) nv += c;
    const xy = new Int16Array(buf.slice(off, off + 4 * nv)); off += 4 * nv;
    const kinds = new Uint8Array(buf, off, nb);
    return {h, n, z, lc: lc.slice(), counts, hs, xy, kinds: kinds.slice(), rect: h.rect};
  }
  function coverTexture(d){
    const N = d.h.lc_n, px = new Uint8Array(N * N * 4), m = mask(), s = d.h.lc_m;
    for (let r = 0; r < N; r++) for (let c = 0; c < N; c++){
      const k = r * N + c, cl = d.lc[k], col = PAL[cl] || PAL[0];
      let R = cl ? col[0] : 214, G = cl ? col[1] : 207, B = cl ? col[2] : 192;
      const out = m && !m.at(d.rect[0] + (c + 0.5) * s, d.rect[3] - (r + 0.5) * s);
      if (out){ R += (SHEET_RGB[0] - R) * FADE; G += (SHEET_RGB[1] - G) * FADE; B += (SHEET_RGB[2] - B) * FADE; }
      px[k * 4] = R; px[k * 4 + 1] = G; px[k * 4 + 2] = B; px[k * 4 + 3] = 255;
    }
    const tex = new THREE.DataTexture(px, N, N, THREE.RGBAFormat);
    tex.magFilter = THREE.NearestFilter; tex.minFilter = THREE.LinearFilter; tex.colorSpace = THREE.SRGBColorSpace;
    tex.flipY = false; tex.needsUpdate = true;
    return tex;
  }
  function terrainMesh(d){
    const n = d.n, sp = CELL / (n - 1), verts = new Float32Array(n * n * 3), uv = new Float32Array(n * n * 2), idx = [];
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++){
      const k = r * n + c, x = d.rect[0] + c * sp, y = d.rect[3] - r * sp;
      verts[k * 3] = x; verts[k * 3 + 1] = E(x, y); verts[k * 3 + 2] = y;
      uv[k * 2] = c / (n - 1); uv[k * 2 + 1] = r / (n - 1);
    }
    for (let r = 0; r < n - 1; r++) for (let c = 0; c < n - 1; c++){
      const i = r * n + c; idx.push(i, i + 1, i + n, i + 1, i + n + 1, i + n);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(verts, 3));
    geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    geo.setIndex(idx); geo.computeVertexNormals();
    // elevation colours as the county mesh uses them, for when land cover is switched off
    const cols = new Float32Array(n * n * 3), tmp = new THREE.Color(), mk = mask();
    for (let k = 0; k < n * n; k++){
      const t = (d.z[k] - BASE) / (T.top - BASE + 1e-6);
      if (t < 0.55) tmp.copy(C0).lerp(C1, Math.max(t, 0) / 0.55); else tmp.copy(C1).lerp(C2, Math.min((t - 0.55) / 0.45, 1));
      if (mk && !mk.at(verts[k * 3], verts[k * 3 + 2])) tmp.lerp(SHEET, FADE);
      cols[k * 3] = tmp.r; cols[k * 3 + 1] = tmp.g; cols[k * 3 + 2] = tmp.b;
    }
    d.elev = cols; d.white = new Float32Array(cols.length).fill(1);
    geo.setAttribute('color', new THREE.BufferAttribute(T.coverOn ? d.white.slice() : cols.slice(), 3));
    d.cover = coverTexture(d);
    const mat = new THREE.MeshLambertMaterial({map: T.coverOn ? d.cover : null, vertexColors: true,
      polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -2});
    const m = new THREE.Mesh(geo, mat); m.userData.detail = d.h.id;
    return m;
  }
  function reheight(d){
    const a = d.mesh.geometry.attributes.position.array;
    for (let k = 0; k < a.length; k += 3) a[k + 1] = E(a[k], a[k + 2]);
    d.mesh.geometry.attributes.position.needsUpdate = true;
    d.mesh.geometry.computeVertexNormals(); d.mesh.geometry.computeBoundingSphere();
  }
  // ---- real outlines, extruded: walls and a flat roof, one mesh per square ----
  function buildingMesh(d){
    const pos = [], col = [], {counts, hs, xy, kinds} = d;
    let o = 0;
    const x0 = d.rect[0], y0 = d.rect[1];
    for (let b = 0; b < counts.length; b++){
      const nv = counts[b], ring = [];
      for (let k = 0; k < nv; k++) ring.push([x0 + xy[(o + k) * 2] / 4, y0 + xy[(o + k) * 2 + 1] / 4]);
      o += nv;
      let lo = Infinity; for (const [x, y] of ring) lo = Math.min(lo, E(x, y));
      const bot = lo - 1, top = lo + hs[b] / 10, wc = KIND_COL[kinds[b]] || KIND_COL[0], rc = wc.clone().offsetHSL(0, 0, 0.06);
      for (let k = 0; k < nv; k++){
        const [ax, ay] = ring[k], [bx, by] = ring[(k + 1) % nv];
        pos.push(ax, bot, ay, bx, bot, by, bx, top, by, ax, bot, ay, bx, top, by, ax, top, ay);
        for (let q = 0; q < 6; q++) col.push(wc.r, wc.g, wc.b);
      }
      const tri = THREE.ShapeUtils.triangulateShape(ring.map(([x, y]) => new THREE.Vector2(x, y)), []);
      for (const t of tri) for (const q of t){ pos.push(ring[q][0], top, ring[q][1]); col.push(rc.r, rc.g, rc.b); }
    }
    if (!pos.length) return null;
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    geo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    geo.computeVertexNormals();
    const m = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({vertexColors: true, side: THREE.DoubleSide}));
    m.userData.detail = d.h.id;
    return m;
  }
  // the county's boxes stand in for buildings until a square is loaded; inside one, its outlines replace them
  const hidden = new Map();   // InstancedMesh -> Map(index -> Float32Array(16))
  function syncBoxes(){
    groups.buildings.traverse(o => {
      if (!o.isInstancedMesh || o.userData.detail) return;
      const a = o.instanceMatrix.array, h = hidden.get(o) || new Map(); let ch = false;
      for (let k = 0; k < o.count; k++){
        const x = a[k * 16 + 12], y = a[k * 16 + 14], inL = L(Math.floor(x / CELL), Math.floor(y / CELL));
        if (inL && !h.has(k)){ h.set(k, a.slice(k * 16, k * 16 + 16)); a.fill(0, k * 16, k * 16 + 15); ch = true; }
        else if (!inL && h.has(k)){
          const m = h.get(k); h.delete(k);
          m[13] = E(m[12], m[14]);              // a box stands on the surface at its centre
          a.set(m, k * 16); ch = true;
        }
      }
      hidden.set(o, h);
      if (ch){ o.instanceMatrix.needsUpdate = true; o.computeBoundingSphere?.(); }
    });
  }

  // squares are stored gzipped beside the plain file and unpacked here, whatever the page's own gzip setting
  // (a host that already unpacked it on the way is fine too: the gzip magic bytes decide)
  const getBin = id => typeof DecompressionStream !== 'function' ? fetchB('detail/' + id + '.bin')
    : fetch(DATA + 'detail/' + id + '.bin.gz').then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.arrayBuffer(); })
      .then(buf => { const b = new Uint8Array(buf, 0, 2);
        return b[0] === 0x1f && b[1] === 0x8b
          ? new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer() : buf; })
      .catch(() => fetchB('detail/' + id + '.bin'));

  // ---- what to load: squares near the centre when zoomed in close; drop the farthest beyond the cap ----
  let busy = false, more = false;
  async function update(){
    if (busy) return; busy = true; more = false;
    try {
      const r = spherical().radius, tx = controls.target.x, ty = -controls.target.z;
      const want = [];
      if (r < LOAD_R){
        const reach = Math.min(5000, Math.max(1500, 0.45 * r));
        for (const t of tiles.values()){
          const dx = Math.max(t.rect[0] - tx, 0, tx - t.rect[2]), dy = Math.max(t.rect[1] - ty, 0, ty - t.rect[3]);
          const dist = Math.hypot(dx, dy);
          if (dist <= reach && !loaded.has(t.id) && !pending.has(t.id)) want.push([dist, t]);
        }
        want.sort((a, b) => a[0] - b[0]);
        more = want.length > PER_PASS;
      }
      const add = [];
      await Promise.all(want.slice(0, PER_PASS).map(([, t]) => { pending.add(t.id);
        return getBin(t.id).then(buf => add.push(parse(buf)))
          .catch(e => console.warn('RuralSim: detail square', t.id, e)).finally(() => pending.delete(t.id)); }));
      // the farthest squares go when over the cap (and every square when zoomed far out)
      const drop = [];
      const far = [...loaded.values()].map(d => [Math.hypot((d.rect[0] + d.rect[2]) / 2 - tx, (d.rect[1] + d.rect[3]) / 2 - ty), d])
        .sort((a, b) => b[0] - a[0]);
      let n = loaded.size + add.length;
      for (const [dist, d] of far){
        if (n > MAX_KEEP || r > 2.5 * LOAD_R){ drop.push(d); n--; }
      }
      if (!add.length && !drop.length) return;
      const before = new Map(loaded), Eold = E;
      for (const d of drop) loaded.delete(d.h.id);
      for (const d of add){ const id = d.h.id; const m = /^x(-?\d+)y(-?\d+)$/.exec(id); d.i = +m[1]; d.j = +m[2]; loaded.set(id, d); }
      E = effective(loaded);
      // the changed area: changed squares and their neighbours (their edge blend changes too)
      let box = [Infinity, Infinity, -Infinity, -Infinity];
      for (const d of [...add, ...drop]){
        box = [Math.min(box[0], d.rect[0] - CELL), Math.min(box[1], d.rect[1] - CELL),
               Math.max(box[2], d.rect[2] + CELL), Math.max(box[3], d.rect[3] + CELL)];
      }
      for (const d of drop){
        groups.terrain.remove(d.mesh); d.mesh.geometry.dispose(); d.mesh.material.dispose(); d.cover?.dispose();
        if (d.bmesh){ groups.buildings.remove(d.bmesh); d.bmesh.geometry.dispose(); d.bmesh.material.dispose(); }
      }
      redrape(Eold, E, box);
      for (const d of loaded.values()){
        if (!before.has(d.h.id)) continue;
        const near = d.rect[2] >= box[0] && d.rect[0] <= box[2] && d.rect[3] >= box[1] && d.rect[1] <= box[3];
        if (near){ reheight(d); if (d.bmesh){ groups.buildings.remove(d.bmesh); d.bmesh.geometry.dispose(); d.bmesh = buildingMesh(d); d.bmesh && groups.buildings.add(d.bmesh); } }
      }
      for (const d of add){
        d.mesh = terrainMesh(d); groups.terrain.add(d.mesh);
        d.bmesh = buildingMesh(d); if (d.bmesh) groups.buildings.add(d.bmesh);
      }
      updateCoarse(); syncBoxes(); showBadge();
      requestRender();
    } finally { busy = false; }
  }
  T.onCover = () => { for (const d of loaded.values()){ const m = d.mesh.material, c = d.mesh.geometry.attributes.color;
    m.map = T.coverOn ? d.cover : null; c.copyArray(T.coverOn ? d.white : d.elev); c.needsUpdate = true; m.needsUpdate = true; }
    requestRender(); };

  // ---- a quiet note on the map while detail is showing ----
  const badge = document.createElement('div');
  badge.id = 'rs-detail';
  const css = document.createElement('style');
  css.textContent = '#rs-detail{position:absolute;z-index:4;left:50%;transform:translateX(-50%);bottom:12px;background:rgba(252,251,247,.94);'
    + 'border:1px solid #cdc9bb;border-radius:14px;padding:4px 12px;font-size:12px;color:#1b252e;pointer-events:none;white-space:nowrap}'
    + '@media (max-width:760px){#rs-detail{bottom:auto;top:184px;left:12px;transform:none;max-width:calc(100% - 76px);overflow:hidden;text-overflow:ellipsis}}';
  document.head.appendChild(css);
  badge.hidden = true;
  controls.domElement.parentElement?.appendChild(badge);
  function showBadge(){
    const towns = [...new Set([...loaded.values()].flatMap(d => d.h.towns || []))];
    badge.hidden = !loaded.size;
    badge.textContent = loaded.size ? `Town detail${towns.length ? ': ' + towns.slice(0, 3).join(', ') + (towns.length > 3 ? '…' : '') : ''}`
      + ' · 10 m terrain · 30 m land cover · building outlines' : '';
  }

  // zoomed in on high ground, the orbit centre (y = 0 elsewhere) would sit far under the surface and
  // the camera could swing below it: keep the centre on the ground while detail is in play
  function settle(){
    if (spherical().radius > LOAD_R) return;
    const dy = T.terrH(controls.target.x, -controls.target.z) - controls.target.y;
    if (Math.abs(dy) < 2) return;
    controls.target.y += dy; camera.position.y += dy; controls.update();
  }
  // and never let the camera itself pass under the ground (exaggerated mountains are steep)
  function above(){
    if (spherical().radius > LOAD_R) return;
    const p = camera.position, g = T.terrH(p.x, -p.z) + 40 * EX;
    if (p.y < g){ p.y = g; camera.lookAt(controls.target); }
  }
  controls.addEventListener('change', above);
  let t0 = 0;
  const kick = () => { clearTimeout(t0); t0 = setTimeout(() => { settle(); update().then(() => { settle(); if (more) kick(); }); }, 250); };
  controls.addEventListener('change', kick);
  kick();
  return {update, loaded, effective: () => E};
}
