// The county screen's arithmetic: a line-for-line port of tools/engines/ai_infra/fiscal_exact.py
// (D-124, D-125) and the linear wires scaling of ercot_wires.py (D-127). No DOM, so Node runs it in
// tests/test_screen_parity.py, which checks every output against the Python to the cent.
// Bounds are the exact min and max over the corners of the assumption box (the module docstring
// there proves why); nothing is sampled and no single figure is returned (D-431).

const DIV = { per_100: 100, per_1000: 1000 };
const CONT = ['investment_usd', 'real_property_share', 'appraisal_real_to_cost', 'appraisal_equipment_to_cost_new',
  'equipment_annual_depreciation', 'equipment_value_floor'];

export function g(t, d, f, n) { return Math.max(f, Math.pow(1 - d, (t - 1) % n)); }

export function values(x, H, a) {
  const I = x.investment_usd, s = x.real_property_share;
  const vr = I * s * x.appraisal_real_to_cost * a.ratio_real;
  const ve = I * (1 - s) * x.appraisal_equipment_to_cost_new * (a.equipment_taxable ? a.ratio_equipment : 0);
  const out = [];
  for (let t = 1; t <= H; t++) out.push(vr + ve * g(t, x.equipment_annual_depreciation, x.equipment_value_floor, x.equipment_refresh_years));
  return out;
}

// box: {name: [low, high]} from the assumed parameters and the user's inputs
export function box(assumed, { mw, investment }) {
  const b = {};
  b.investment_usd = investment != null ? [investment, investment]
    : [mw * assumed.capex_usd_per_mw_it[0], mw * assumed.capex_usd_per_mw_it[1]];
  for (const k of CONT.slice(1)) b[k] = assumed[k];
  b.equipment_refresh_years = assumed.equipment_refresh_years;
  return b;
}

export function* corners(b) {
  const names = CONT.filter(k => k in b);
  const ends = names.map(k => [...new Set([b[k][0], b[k][1]])].sort((p, q) => p - q));
  const idx = names.map(() => 0);
  for (;;) {
    const c = {};
    names.forEach((k, i) => { c[k] = ends[i][idx[i]]; });
    for (let n = b.equipment_refresh_years[0]; n <= b.equipment_refresh_years[1]; n++) yield { ...c, equipment_refresh_years: n };
    let i = names.length - 1;
    while (i >= 0 && ++idx[i] === ends[i].length) { idx[i] = 0; i--; }
    if (i < 0) return;
  }
}

function minmax(vals) { let lo = Infinity, hi = -Infinity; for (const v of vals) { if (v < lo) lo = v; if (v > hi) hi = v; } return { low: lo, high: hi }; }

// Revenue to one unit over H years, abated by alpha for the first Y years: exact [min, max].
export function unitBounds(b, H, a, rate, alpha = 0, Y = 0) {
  const r = rate / DIV[a.rate_unit];
  const vals = [];
  for (const c of corners(b)) {
    const V = values(c, H, a);
    let s = 0; V.forEach((v, i) => { s += v * (i + 1 <= Y ? 1 - alpha : 1); });
    vals.push(r * s);
  }
  return minmax(vals);
}

// Any Chapter 312 schedule already granted in the county, applied to this unit (D-125).
export function precedentBounds(b, H, a, rate, scheds) {
  if (!scheds.length) return null;
  const r = rate / DIV[a.rate_unit];
  const vals = [];
  for (const c of corners(b)) {
    const V = values(c, H, a);
    for (const sc of scheds) { let s = 0; V.forEach((v, t) => { s += v * (1 - (sc[t] ?? 0)); }); vals.push(r * s); }
  }
  return minmax(vals);
}

// School district under a JETI value limitation: M&O on (1 - lambda) of value for `years` years.
export function jetiBounds(b, H, a, mo, is, shares, years) {
  const div = DIV[a.rate_unit];
  const vals = [];
  for (const c of corners(b)) {
    const V = values(c, H, a);
    for (const lam of shares) { let s = 0; V.forEach((v, t) => { s += v * (mo * (1 - lam * (t < years ? 1 : 0)) + is) / div; }); vals.push(s); }
  }
  return minmax(vals);
}

// Taxable value in any one year, and the all-units levy in any one year over the site-rate interval.
export function siteYear(b, H, a, site) {
  let lo = Infinity, hi = -Infinity;
  for (const c of corners(b)) for (const v of values(c, H, a)) { if (v < lo) lo = v; if (v > hi) hi = v; }
  const div = DIV[a.rate_unit];
  return { value: { low: lo, high: hi }, levy: { low: lo * site.low / div, high: hi * site.high / div } };
}

// Residential bill change for a capital cost C (USD): linear in C (ercot_wires.py).
export function wires(per100m, C) { return { low: per100m.low * C / 1e8, high: per100m.high * C / 1e8 }; }

export function screen(detail, meta, inp) {
  const a = meta.assessment, b = box(meta.assumed, inp), H = inp.years, alpha = inp.abatement, Y = Math.min(inp.abateYears, H);
  const units = detail.units.map(u => {
    const row = { name: u.name, type: u.type, rate: u.rate, revenue: unitBounds(b, H, a, u.rate, alpha, Y) };
    if (u.type === 'school_district') {
      if (u.mo_rate != null && meta.jeti) row.jeti = jetiBounds(b, H, a, u.mo_rate, u.is_rate ?? 0, meta.jeti.shares, meta.jeti.years);
    } else row.precedent = precedentBounds(b, H, a, u.rate, detail.agreements.ch312_schedules);
    return row;
  });
  return { box: b, units, site: detail.site_rate ? siteYear(b, H, a, detail.site_rate) : null };
}
