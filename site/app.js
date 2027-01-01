// Shared site behaviour: the county jump box in the header ("/" to focus) and small helpers
// for pages that keep their filters in the URL, so a view can be bookmarked or sent to a colleague.

const cache = {};
export const getJSON = f => (cache[f] ??= fetch(`/data/${f}.json`).then(r => r.ok ? r.json() : null).catch(() => null));
export const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// ---- URL state: read once on load, write back on every change without adding history entries
export function urlState(defaults) {
  const q = new URLSearchParams(location.search);
  const state = { ...defaults };
  for (const k in defaults) if (q.has(k)) {
    const v = q.get(k);
    state[k] = typeof defaults[k] === 'boolean' ? v === '1' : typeof defaults[k] === 'number' ? Number(v) : v;
  }
  const save = s => {
    const out = new URLSearchParams();
    for (const k in defaults) if (s[k] !== defaults[k] && s[k] !== '' && s[k] != null)
      out.set(k, typeof s[k] === 'boolean' ? (s[k] ? '1' : '0') : s[k]);
    const qs = out.toString();
    history.replaceState(null, '', location.pathname + (qs ? `?${qs}` : '') + location.hash);
  };
  return [state, save];
}

export function copyLinkButton(btn) {
  btn.addEventListener('click', async () => {
    const old = btn.textContent;
    try { await navigator.clipboard.writeText(location.href); btn.textContent = 'Link copied'; }
    catch { btn.textContent = 'Copy failed: use the address bar'; }
    setTimeout(() => btn.textContent = old, 1800);
  });
}

export function downloadCSV(name, header, rows) {
  const cell = v => v == null ? '' : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v);
  const text = [header, ...rows].map(r => r.map(cell).join(',')).join('\r\n');
  const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(new Blob([text], { type: 'text/csv' })), download: name });
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ---- county search (D-218): what people type, not what the file holds
const STATES = { AL: 'Alabama', AK: 'Alaska', AZ: 'Arizona', AR: 'Arkansas', CA: 'California', CO: 'Colorado', CT: 'Connecticut',
  DE: 'Delaware', DC: 'District of Columbia', FL: 'Florida', GA: 'Georgia', HI: 'Hawaii', ID: 'Idaho', IL: 'Illinois', IN: 'Indiana',
  IA: 'Iowa', KS: 'Kansas', KY: 'Kentucky', LA: 'Louisiana', ME: 'Maine', MD: 'Maryland', MA: 'Massachusetts', MI: 'Michigan',
  MN: 'Minnesota', MS: 'Mississippi', MO: 'Missouri', MT: 'Montana', NE: 'Nebraska', NV: 'Nevada', NH: 'New Hampshire',
  NJ: 'New Jersey', NM: 'New Mexico', NY: 'New York', NC: 'North Carolina', ND: 'North Dakota', OH: 'Ohio', OK: 'Oklahoma',
  OR: 'Oregon', PA: 'Pennsylvania', RI: 'Rhode Island', SC: 'South Carolina', SD: 'South Dakota', TN: 'Tennessee', TX: 'Texas',
  UT: 'Utah', VT: 'Vermont', VA: 'Virginia', WA: 'Washington', WV: 'West Virginia', WI: 'Wisconsin', WY: 'Wyoming' };
const GENERIC = new Set(['county', 'parish', 'borough', 'census', 'area', 'municipality', 'city', 'and', 'planning', 'region']);
// Accents, periods and apostrophes go; any other punctuation is a space; "Saint" is "St".
export const fold = s => String(s ?? '').normalize('NFD').replace(/[\u0300-\u036f.'\u2018\u2019]/g, '').toLowerCase()
  .replace(/[^a-z0-9]+/g, ' ').trim().replace(/\bsaint\b/g, 'st').replace(/\bsainte\b/g, 'ste');
export function countyKey(name, st, fips) {
  const n = fold(name), s = fold(st), full = fold(STATES[st]);
  return { n, fips: String(fips), keys: [`${n} ${s}`, `${n} ${full}`], words: n.split(' '), place: [s, ...full.split(' ')] };
}
// 0 best to 3 weakest, -1 no match. Each typed word must start a word of the county or its state. `stateAlone` false
// means a state only narrows a county name, so "texas" finds the two Texas Counties and not all of Texas.
export function countyRank(q, k, stateAlone = true) {
  q = fold(q);
  if (!q || k.fips.startsWith(q) || k.keys.some(s => s.startsWith(q))) return 0;
  const t = q.split(' '), named = w => k.words.some(x => x.startsWith(w) && !GENERIC.has(x));
  if (t.every(w => k.fips === w || [...k.words, ...k.place].some(x => x.startsWith(w))) && (stateAlone || t.some(named)))
    return k.words[0].startsWith(t[0]) ? 1 : 2;
  return (stateAlone ? k.keys[0] : k.n).includes(q) ? 3 : -1;
}

// ---- county jump box
async function countyIndex() {
  const [nat, pilots, worlds, val] = await Promise.all(['national', 'pilots', 'worlds', 'validation'].map(getJSON));
  const pilotDir = Object.fromEntries((pilots || []).map(p => [p.fips, p.dir]));
  const checked = new Set((val?.counties || []).map(c => c.fips5));
  return (nat || []).map(r => ({
    fips: r.fips, name: r.name, st: r.st, pop: r.pop || 0, key: countyKey(r.name, r.st, r.fips),
    viewer: pilotDir[r.fips] ? `/worlds/${pilotDir[r.fips]}/viewer/` : (worlds || {})[r.fips] || null,
    checked: checked.has(r.fips),
  }));
}

function mountJump() {
  const bar = document.querySelector('header.bar');
  if (!bar) return;
  // Pages hold an empty .jump slot in the bar so the box takes no new room when it mounts (CLS 0).
  const slot = bar.querySelector('.jump');
  const box = slot || document.createElement('div');
  box.className = 'jump';
  box.innerHTML = `
    <input type="search" id="jumpq" placeholder="Find a county" autocomplete="off" spellcheck="false"
      role="combobox" aria-expanded="false" aria-controls="jumplist" aria-autocomplete="list" aria-label="Find a county by name or FIPS code">
    <kbd aria-hidden="true">/</kbd>
    <ul id="jumplist" role="listbox" hidden></ul>`;
  if (!slot) bar.querySelector('nav')?.after(box);
  const input = box.querySelector('input'), list = box.querySelector('ul');
  let index = null, hits = [], sel = 0;

  const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); };
  const primary = h => h.viewer || `/national?q=${h.fips}`;
  const paint = () => {
    list.innerHTML = hits.length ? hits.map((h, i) => `
      <li role="option" id="jh${i}" aria-selected="${i === sel}" data-i="${i}">
        <a class="nm" href="${esc(primary(h))}" tabindex="-1">${esc(h.name)}, ${esc(h.st)} <span>${h.fips}</span></a>
        <span class="acts">${h.viewer ? `<a href="${esc(h.viewer)}" tabindex="-1">3D</a>` : ''}<a href="/national?q=${h.fips}" tabindex="-1">Data</a>${h.checked ? `<a href="/validation?q=${h.fips}" tabindex="-1">Checks</a>` : ''}</span>
      </li>`).join('') : '<li class="none">No county matches</li>';
    list.hidden = false; input.setAttribute('aria-expanded', 'true');
    if (hits.length) input.setAttribute('aria-activedescendant', `jh${sel}`);
  };
  const search = async () => {
    const q = input.value;
    if (!fold(q)) return close();
    index ??= await countyIndex();
    hits = index.map(r => [countyRank(q, r.key), r]).filter(([k]) => k >= 0)
      .sort(([a, x], [b, y]) => a - b || y.pop - x.pop).slice(0, 8).map(([, r]) => r);
    sel = 0; paint();
  };
  box.closest('details')?.addEventListener('toggle', e => { if (e.target.open) input.focus(); });
  input.addEventListener('focus', () => { countyIndex().then(i => index ??= i); });
  input.addEventListener('input', search);
  input.addEventListener('keydown', e => {
    if (e.key === 'Escape') { input.value = ''; close(); input.blur(); return; }
    if (list.hidden || !hits.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sel = (sel + (e.key === 'ArrowDown' ? 1 : hits.length - 1)) % hits.length; paint(); }
    if (e.key === 'Enter') { e.preventDefault(); location.href = primary(hits[sel]); }
  });
  input.addEventListener('blur', () => setTimeout(close, 150));
  document.addEventListener('keydown', e => {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
    e.preventDefault();
    const shut = box.closest('details'); if (shut) shut.open = true;   // the homepage keeps the box behind its search button
    input.focus();
  });
}

// ---- header menus: opening one closes the other, and a click elsewhere, tabbing out or Escape closes both
function mountMenus() {
  const menus = [...document.querySelectorAll('header.bar details')];
  const closeAll = except => menus.forEach(m => { if (m !== except) m.open = false; });
  menus.forEach(m => m.addEventListener('toggle', () => { if (m.open) closeAll(m); }));
  for (const type of ['click', 'focusin']) document.addEventListener(type, e => closeAll(menus.find(m => m.contains(e.target))));
  document.addEventListener('keydown', e => {
    const open = e.key === 'Escape' && menus.find(m => m.open);
    if (open) { open.open = false; if (open.contains(document.activeElement)) open.querySelector('summary').focus(); }
  });
}

if (typeof document !== 'undefined') { mountJump(); mountMenus(); }   // Node imports this file in tests
