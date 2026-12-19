"""fiscal_exact: the deterministic fiscal layer (D-124). Closed-form equations, exact bounds,
derivatives and break-even thresholds for property tax on a proposed site, per taxing unit.

Beside fiscal_ranges (D-118), not instead of it: fiscal_ranges and every other record field are
produced exactly as before. fiscal_exact reads the same inputs (observed rates, observed state
assessment law, the card's stated investment and terms, params/fiscal_assumed.yaml) and adds what
a sampled or corner-only range cannot give: why the ends are where they are, which input moves the
answer most, and the input value at which an answer crosses a bar.

Equations (t = contract year 1..H; everything nominal, rates held at their observed year):

    real property     V_r      = I * s * a_r * rho_r                                (constant)
    equipment         V_e(t)   = I * (1 - s) * a_e * rho_e * g(t)                   (0 where not taxable)
                      g(t)     = max(f, (1 - d) ** k(t)),   k(t) = (t - 1) mod n    (declining balance,
                                                              floor f, age reset every n years)
    taxable value     V(t)     = V_r + V_e(t)
    levy, unit u      R_u(t)   = (rate_u / D) * V(t)       D = 100 (TX, per $100) or 1000 (KS, mills)
    abatement         A_u(t)   = alpha * R_u(t) * 1[t <= Y]                         (step function)
    net to unit       N_u      = sum_t R_u(t) - A_u(t)
    debt service      D(t)     = P * i / (1 - (1 + i) ** -m)   for t <= m           (level payment)

Closed form of the equipment sum within one refresh cycle, used and tested against the year loop:
    sum_{k=0}^{K-1} max(f, q**k) = (1 - q**j) / (1 - q) + f * (K - j),  q = 1 - d,
    j = min(K, ceil(ln f / ln q))  (ages before the floor binds).

Exact bounds. Unknown inputs are closed intervals with provenance. N_u is multilinear in
(I, s, a_r, a_e, rate, alpha) and, for fixed n, monotone in d (down) and f (up): g is a pointwise
max of functions each monotone in d and f. A multilinear function of box variables attains its
extremes at corners, so the extremes of N_u over the continuous box are at its 2^k corners; the
integer refresh cycle n is not monotone (the reset year moves) and is enumerated exhaustively. The
result is a guaranteed [min, max] over the box, not a percentile. `verify_by_optimizer` checks the
claim with a bounded optimizer from many starts and is run in the tests.

Derivatives. For every input: dN/dx analytically at the box midpoint, the elasticity
(dN/dx * x / N) and the contribution |dN/dx| * half-width, ranked. The refresh cycle is an
integer, so its entry is the change from the midpoint's floor to its ceiling, labelled discrete.
A midpoint value is written only beside the bounds it sits in (D-431: never one figure).

Break-even thresholds, solved on the equations: the abatement share alpha* at which a unit's
revenue over the horizon falls to a bar T (closed form, since N is linear in alpha; checked by
Brent root-finding in the tests). Over the box alpha* is an interval: for alpha below its low end
the unit clears T at every corner; above its high end it misses T at every corner; between, the
answer depends on inputs no one has published. With T = 0 and Y >= H the answer is always 100%:
property tax alone cannot go negative. The bar is the county's own number (labelled stated).

Grade SPECULATIVE. Deterministic is not certain: calculus removes sampling noise, not ignorance of
the inputs (docs/LIMITS.md section 7). Public-service costs, school-finance and state offsets,
sales-tax revenue and any net fiscal figure stay not estimated (D-430, D-406).
"""
from __future__ import annotations

import itertools
import math

from tools.engines.ai_infra import fiscal, fiscal_ranges

RATE_DIVISOR = fiscal_ranges.RATE_DIVISOR
CONTINUOUS = ("investment_usd", "real_property_share", "appraisal_real_to_cost", "appraisal_equipment_to_cost_new",
              "equipment_annual_depreciation", "equipment_value_floor")
INTEGER = ("equipment_refresh_years",)
LABEL = ("deterministic: closed-form equations over an assumption box; bounds are the exact min and max over "
         "the box, not percentiles; SPECULATIVE until a fiscal back-test passes (D-406)")


# --- the equations ------------------------------------------------------------------------------

def g(t: int, d: float, f: float, n: int) -> float:
    """Equipment value as a share of new value in contract year t (1-based)."""
    return max(f, (1.0 - d) ** ((t - 1) % int(n)))


def cycle_sum(K: int, d: float, f: float) -> float:
    """sum_{k=0}^{K-1} max(f, (1-d)^k), in closed form."""
    if K <= 0:
        return 0.0
    q = 1.0 - d
    if f <= 0:
        j = K
    elif f >= 1:
        j = 0
    else:
        j = min(K, max(0, math.ceil(math.log(f) / math.log(q)))) if 0 < q < 1 else K
    geo = (1 - q ** j) / (1 - q) if q != 1 else float(j)
    return geo + f * (K - j)


def g_sum(H: int, d: float, f: float, n: int, start: int = 1, weights=None) -> float:
    """sum_{t=start}^{H} g(t), in closed form: whole cycles plus a partial one (weights=None)."""
    if weights is not None:
        return sum(w * g(t, d, f, n) for t, w in zip(range(1, H + 1), weights))
    n = int(n)
    total = 0.0
    t = start
    while t <= H:
        k0 = (t - 1) % n
        span = min(n - k0, H - t + 1)
        total += cycle_sum(k0 + span, d, f) - cycle_sum(k0, d, f)
        t += span
    return total


def values(x: dict, H: int, assess: dict) -> list[float]:
    """V(t), t = 1..H, for one point x of the box."""
    I, s = x["investment_usd"], x["real_property_share"]
    vr = I * s * x["appraisal_real_to_cost"] * assess["ratio_real"]
    ve = I * (1 - s) * x["appraisal_equipment_to_cost_new"] * (assess["ratio_equipment"] if assess["equipment_taxable"] else 0.0)
    d, f, n = x["equipment_annual_depreciation"], x["equipment_value_floor"], x["equipment_refresh_years"]
    return [vr + ve * g(t, d, f, n) for t in range(1, H + 1)]


def weights(H: int, alpha: float, Y: int) -> list[float]:
    return [1.0 - alpha if t <= Y else 1.0 for t in range(1, H + 1)]


def net(x: dict, H: int, assess: dict, rate: float, alpha: float = 0.0, Y: int = 0) -> float:
    """N = sum_t (rate/D) V(t) (1 - alpha 1[t<=Y]): the unit's revenue over the horizon."""
    r = rate / RATE_DIVISOR[assess["rate_unit"]]
    return r * sum(v * w for v, w in zip(values(x, H, assess), weights(H, alpha, Y)))


def net_closed(x: dict, H: int, assess: dict, rate: float, alpha: float = 0.0, Y: int = 0) -> float:
    """The same N from the closed-form sums (tested equal to net())."""
    r = rate / RATE_DIVISOR[assess["rate_unit"]]
    I, s = x["investment_usd"], x["real_property_share"]
    vr = I * s * x["appraisal_real_to_cost"] * assess["ratio_real"]
    ve = I * (1 - s) * x["appraisal_equipment_to_cost_new"] * (assess["ratio_equipment"] if assess["equipment_taxable"] else 0.0)
    d, f, n = x["equipment_annual_depreciation"], x["equipment_value_floor"], int(x["equipment_refresh_years"])
    Yc = max(0, min(Y, H))
    W = H - alpha * Yc
    G_all = g_sum(H, d, f, n)
    G_ab = g_sum(Yc, d, f, n) if Yc else 0.0
    return r * (vr * W + ve * (G_all - alpha * G_ab))


def debt_service(principal: float, annual_rate: float, years: int) -> float:
    """Level annual payment on a bond or loan: P i / (1 - (1+i)^-m); P/m when i = 0."""
    if years <= 0:
        raise ValueError("years must be at least 1")
    if annual_rate == 0:
        return principal / years
    return principal * annual_rate / (1 - (1 + annual_rate) ** -years)


# --- the box ------------------------------------------------------------------------------------

def box(inputs: list[dict]) -> dict:
    """{name: (low, high)} from a fiscal_ranges-style input list (assessment row dropped)."""
    return {i["name"]: (float(i["low"]), float(i["high"])) for i in inputs if i["low"] is not None}


def corners(b: dict):
    names = [k for k in CONTINUOUS if k in b]
    ns = range(int(b["equipment_refresh_years"][0]), int(b["equipment_refresh_years"][1]) + 1)
    for combo in itertools.product(*[sorted({b[k][0], b[k][1]}) for k in names]):
        for n in ns:
            yield {**dict(zip(names, combo)), "equipment_refresh_years": n}


def midpoint(b: dict) -> dict:
    m = {k: (lo + hi) / 2 for k, (lo, hi) in b.items()}
    m["equipment_refresh_years"] = int(round(m["equipment_refresh_years"]))
    return m


def bounds(b: dict, H: int, assess: dict, rate: float, alpha: float = 0.0, Y: int = 0):
    """(min, max, argmin, argmax) of N over the box: exact (see module docstring)."""
    best_lo = best_hi = None
    for c in corners(b):
        v = net(c, H, assess, rate, alpha, Y)
        if best_lo is None or v < best_lo[0]:
            best_lo = (v, c)
        if best_hi is None or v > best_hi[0]:
            best_hi = (v, c)
    return best_lo[0], best_hi[0], best_lo[1], best_hi[1]


def verify_by_optimizer(b: dict, H: int, assess: dict, rate: float, alpha=0.0, Y=0, starts: int = 40, seed: int = 0):
    """Bounded optimizer (L-BFGS-B, many starts, each integer n) over the continuous box. Returns the
    most extreme (min, max) it finds. Used in tests to check that no interior point beats the corners."""
    import numpy as np
    from scipy.optimize import minimize
    names = [k for k in CONTINUOUS if k in b]
    lo = np.array([b[k][0] for k in names]); hi = np.array([b[k][1] for k in names])
    rng = np.random.default_rng(seed)
    found_min, found_max = math.inf, -math.inf
    for n in range(int(b["equipment_refresh_years"][0]), int(b["equipment_refresh_years"][1]) + 1):
        scale = np.where(hi > lo, hi - lo, 1.0)

        def f(z, sign, n=n):
            x = dict(zip(names, lo + z * scale)); x["equipment_refresh_years"] = n
            return sign * net(x, H, assess, rate, alpha, Y)
        for _ in range(starts):
            z0 = rng.uniform(0, 1, len(names))
            for sign in (1.0, -1.0):
                r = minimize(f, z0, args=(sign,), method="L-BFGS-B", bounds=[(0, 1)] * len(names))
                v = sign * r.fun
                found_min, found_max = min(found_min, v), max(found_max, v)
    return found_min, found_max


# --- derivatives --------------------------------------------------------------------------------

def gradient(x: dict, H: int, assess: dict, rate: float, alpha: float = 0.0, Y: int = 0) -> dict:
    """dN/dx_i, analytic, at the point x (continuous inputs, the rate and alpha)."""
    r = rate / RATE_DIVISOR[assess["rate_unit"]]
    I, s = x["investment_usd"], x["real_property_share"]
    ar, ae = x["appraisal_real_to_cost"], x["appraisal_equipment_to_cost_new"]
    d, f, n = x["equipment_annual_depreciation"], x["equipment_value_floor"], int(x["equipment_refresh_years"])
    rho_r = assess["ratio_real"]
    rho_e = assess["ratio_equipment"] if assess["equipment_taxable"] else 0.0
    w = weights(H, alpha, Y)
    gs = [g(t, d, f, n) for t in range(1, H + 1)]
    W, Gw = sum(w), sum(wi * gi for wi, gi in zip(w, gs))
    dg_dd = []
    dg_df = []
    for t in range(1, H + 1):
        k = (t - 1) % n
        if (1 - d) ** k > f:
            dg_dd.append(-k * (1 - d) ** (k - 1) if k else 0.0); dg_df.append(0.0)
        else:
            dg_dd.append(0.0); dg_df.append(1.0)
    ce = I * (1 - s) * ae * rho_e
    N = r * (I * s * ar * rho_r * W + ce * Gw)
    ab_years = [t <= Y for t in range(1, H + 1)]
    V = values(x, H, assess)
    return {
        "investment_usd": N / I if I else 0.0,
        "real_property_share": r * I * (ar * rho_r * W - ae * rho_e * Gw),
        "appraisal_real_to_cost": r * I * s * rho_r * W,
        "appraisal_equipment_to_cost_new": r * I * (1 - s) * rho_e * Gw,
        "equipment_annual_depreciation": r * ce * sum(wi * di for wi, di in zip(w, dg_dd)),
        "equipment_value_floor": r * ce * sum(wi * di for wi, di in zip(w, dg_df)),
        "rate": N / rate if rate else 0.0,
        "abatement_share": -r * sum(v for v, a in zip(V, ab_years) if a),
    }


def sensitivity(b: dict, H: int, assess: dict, rate: float, alpha: float = 0.0, Y: int = 0) -> list[dict]:
    """Every input ranked by |dN/dx| x half-width at the box midpoint (the one fact that would
    settle the question comes first)."""
    m = midpoint(b)
    N = net(m, H, assess, rate, alpha, Y)
    grad = gradient(m, H, assess, rate, alpha, Y)
    rows = []
    for k in CONTINUOUS:
        if k not in b:
            continue
        lo, hi = b[k]
        half = (hi - lo) / 2
        rows.append({"input": k, "low": lo, "high": hi, "at_midpoint": m[k], "dN_dx": grad[k],
                     "elasticity": grad[k] * m[k] / N if N else None,
                     "contribution_usd": abs(grad[k]) * half, "kind": "continuous"})
    nlo, nhi = (int(v) for v in b["equipment_refresh_years"])
    if nhi > nlo:
        a = int(math.floor((nlo + nhi) / 2)); c = a + 1
        da = net({**m, "equipment_refresh_years": a}, H, assess, rate, alpha, Y)
        dc = net({**m, "equipment_refresh_years": c}, H, assess, rate, alpha, Y)
        step = dc - da
        rows.append({"input": "equipment_refresh_years", "low": nlo, "high": nhi, "at_midpoint": (nlo + nhi) / 2,
                     "dN_dx": step, "elasticity": None,
                     "contribution_usd": abs(step) * (nhi - nlo) / 2,
                     "kind": f"discrete: change in N from {a} to {c} years"})
    # The midpoint derivative is local: an input can matter only near a corner (the equipment floor
    # binds only when depreciation is fast and the refresh cycle long) and show 0 at the midpoint.
    # So each row also carries an exact global measure: how much of the bounds' width would go if
    # that one input were known: an interval, from the value that helps least to the one that helps most.
    lo, hi, _, _ = bounds(b, H, assess, rate, alpha, Y)
    for r in rows:
        k = r["input"]
        widths = []
        for v in sorted({b[k][0], b[k][1]}) if k != "equipment_refresh_years" else range(int(b[k][0]), int(b[k][1]) + 1):
            plo, phi, _, _ = bounds({**b, k: (v, v)}, H, assess, rate, alpha, Y)
            widths.append(phi - plo)
        r["width_removed_if_known_usd"] = {"low": (hi - lo) - max(widths), "high": (hi - lo) - min(widths)}
    rows.sort(key=lambda r: -r["contribution_usd"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


# --- break-even ---------------------------------------------------------------------------------

def breakeven_alpha(x: dict, H: int, assess: dict, rate: float, Y: int, target: float) -> float | None:
    """alpha* in [0, 1] with N(alpha*) = target, closed form (N is linear in alpha).
    None when even alpha = 0 misses the target (no abatement is small enough); 1.0 when even full
    abatement for Y years clears it."""
    n0 = net(x, H, assess, rate, 0.0, Y)
    slope = n0 - net(x, H, assess, rate, 1.0, Y)      # revenue given up per unit of alpha
    if n0 < target:
        return None
    if slope <= 0 or n0 - slope >= target:
        return 1.0
    return (n0 - target) / slope


def breakeven_alpha_bounds(b: dict, H: int, assess: dict, rate: float, Y: int, target: float) -> dict:
    """alpha* over the whole box. N(alpha) - target is increasing in every revenue-raising input,
    so alpha* is lowest at the low-revenue corner and highest at the high-revenue corner (both at
    alpha = 0); we take the extremes over all corners to be safe."""
    vals = []
    for c in corners(b):
        vals.append((breakeven_alpha(c, H, assess, rate, Y, target), c))
    numeric = [v for v, _ in vals if v is not None]
    never = sum(1 for v, _ in vals if v is None)
    if not numeric:
        return {"low": None, "high": None, "reading": "the target is above the unit's revenue at every corner, "
                "even with no abatement", "corners_never": never, "corners": len(vals)}
    lo, hi = min(numeric), max(numeric)
    if never:
        reading = (f"at {never} of {len(vals)} corners no abatement is small enough to reach the target; "
                   f"elsewhere the break-even runs {lo:.1%} to {hi:.1%}")
        lo = 0.0
    else:
        reading = (f"below {lo:.1%} abated the unit reaches the target at every corner of the box; above "
                   f"{hi:.1%} it misses at every corner; in between it depends on inputs not yet published")
    return {"low": lo, "high": hi, "reading": reading, "corners_never": never, "corners": len(vals)}


# --- what the county has already given (D-125) ---------------------------------------------------

def net_schedule(x: dict, H: int, assess: dict, rate: float, sched: list[float]) -> float:
    """N with a year-by-year abated share s_t (Chapter 312 schedules): r sum_t V(t) (1 - s_t)."""
    r = rate / RATE_DIVISOR[assess["rate_unit"]]
    s = list(sched) + [0.0] * max(0, H - len(sched))
    return r * sum(v * (1 - s[t]) for t, v in enumerate(values(x, H, assess)))


def precedent_schedules(items: list[dict] | None) -> tuple[list[tuple], dict]:
    """Distinct Chapter 312 per-unit schedules on record in the county, as interval endpoints.
    The registry shows 0% in year 6 between nonzero years 5 and 7 in about a third of all unit rows
    statewide (880 of 2,918, read 2026-12-19); it may be a registry defect, so such a year 6 is the
    interval [0, max(year 5, year 7)] and both ends are kept. N is linear in each s_t, so the ends
    suffice for exact bounds."""
    import json as _json
    out, ids, holes = set(), set(), 0
    for it in items or []:
        if it.get("program") != "ch312" or not it.get("abated_share_by_year"):
            continue
        sc = [float(v or 0) for v in _json.loads(it["abated_share_by_year"])]
        if not any(sc):
            continue
        ids.add(it.get("agreement_id"))
        if len(sc) >= 7 and sc[5] == 0 and sc[4] > 0 and sc[6] > 0:
            holes += 1
            out.add(tuple(sc))
            out.add(tuple(sc[:5] + [max(sc[4], sc[6])] + sc[6:]))
        else:
            out.add(tuple(sc))
    return sorted(out), {"agreements": len(ids), "schedules": len(out), "year6_holes": holes}


def precedent_bounds(b: dict, H: int, assess: dict, rate: float, scheds: list[tuple]) -> tuple[float, float]:
    vals = [net_schedule(c, H, assess, rate, list(sc)) for c in corners(b) for sc in scheds]
    return min(vals), max(vals)


def jeti_bounds(b: dict, H: int, assess: dict, mo_rate: float, is_rate: float, shares: list[float], years: int):
    """School district under a Chapter 403 (JETI) limitation: the M&O part of the rate applies to
    (1 - lambda) of the value for `years` years; I&S applies to all of it."""
    div = RATE_DIVISOR[assess["rate_unit"]]
    vals = []
    for c in corners(b):
        V = values(c, H, assess)
        for lam in shares:
            vals.append(sum(v * (mo_rate * (1 - lam * (t < years)) + is_rate) / div for t, v in enumerate(V)))
    return min(vals), max(vals)


# --- site-combined rate (which units cover the site is not observed) -----------------------------

def site_rate_interval(units: list[dict]) -> dict:
    """The combined rate at a site anywhere in the county, as an exact interval over which units
    cover it: one county (always), one school district (any), at most one city (or none, outside
    city limits), and any subset of special districts (none to all). Units without a rate are listed."""
    rated = [u for u in units if u.get("rate") is not None]
    by = {t: [u for u in rated if u.get("type") == t] for t in ("county", "school_district", "city", "special_district")}
    other = [u for u in rated if u.get("type") not in by and u.get("type") != "all_units_county_average"]
    combined = [u for u in rated if u.get("type") == "all_units_county_average"]
    if combined:
        r = combined[0]["rate"]
        return {"low": r, "high": r, "basis": "one combined county-average rate (Kansas, D-119)",
                "low_units": [combined[0]["name"]], "high_units": [combined[0]["name"]], "not_rated": []}
    cty = by["county"]
    lo = sum(u["rate"] for u in cty); hi = lo
    lo_u = [u["name"] for u in cty]; hi_u = list(lo_u)
    if by["school_district"]:
        a = min(by["school_district"], key=lambda u: u["rate"]); z = max(by["school_district"], key=lambda u: u["rate"])
        lo += a["rate"]; hi += z["rate"]; lo_u.append(a["name"]); hi_u.append(z["name"])
    if by["city"]:
        z = max(by["city"], key=lambda u: u["rate"])
        hi += z["rate"]; hi_u.append(z["name"])
    for u in by["special_district"] + other:
        hi += u["rate"]; hi_u.append(u["name"])
    return {"low": lo, "high": hi,
            "basis": ("county + the lowest school district, outside city limits, in no special district; up to "
                      "county + the highest school district + the highest city + every special district (an upper "
                      "bound: no site is in all of them)"),
            "low_units": lo_u, "high_units": hi_u,
            "not_rated": [u["name"] for u in units if u.get("rate") is None]}


# --- the record block ---------------------------------------------------------------------------

def _range(lo, hi):
    return {"low": round(lo), "high": round(hi)}


def build(fiscal_facts: dict | None, options: list[dict], stated: dict | None, targets: dict | None = None):
    """(fiscal_exact or None). Same inputs as fiscal_ranges.build; never raises on a card that
    fiscal_ranges accepted. targets: optional {unit name: revenue bar over the horizon, USD}, stated."""
    if fiscal_facts is None:
        return None
    units = [u for u in (fiscal_facts.get("taxing_units") or []) if u.get("rate") is not None]
    if not units:
        return None
    state = fiscal_facts["state"]
    assess = fiscal.reference()["states"][state]["assessment"]
    stated = stated or {}
    terms = fiscal_ranges._stated_terms(stated.get("abatement_terms"), [u["name"] for u in units])
    H = terms["years"] if terms else int(fiscal_ranges.params()["horizon_years_default"])
    Y = min(terms["years"], H) if terms else H
    site = site_rate_interval(fiscal_facts.get("taxing_units") or [])
    agreements = ((fiscal_facts.get("local_agreements_found") or {}).get("items")) or []
    scheds, pstats = precedent_schedules(agreements)
    jeti_ref = fiscal.reference()["states"][state].get("jeti")
    per_option = []
    for o in options:
        if o["is_no_build"]:
            per_option.append({"option_id": o["option_id"], "units": None, "reason": fiscal_ranges.NO_BUILD_REASON})
            continue
        inputs = fiscal_ranges._inputs(float(o["it_load_mw"]), stated.get("announced_investment_usd"), assess, assess["source"])
        b = box(inputs)
        vlo = min(min(values(c, H, assess)) for c in corners(b))
        vhi = max(max(values(c, H, assess)) for c in corners(b))
        rows = []
        for u in units:
            rate = float(u["rate"])
            lo, hi, alo, ahi = bounds(b, H, assess, rate)
            row = {"name": u["name"], "type": u.get("type"), "rate": rate,
                   "revenue_over_horizon_usd": _range(lo, hi),
                   "low_at": alo, "high_at": ahi,
                   "ranked_inputs": sensitivity(b, H, assess, rate)}
            if u.get("type") == "school_district":
                if u.get("mo_rate") is not None and jeti_ref:
                    jlo, jhi = jeti_bounds(b, H, assess, float(u["mo_rate"]), float(u.get("is_rate") or 0.0),
                                           jeti_ref["shares"], int(jeti_ref["years"]))
                    row["if_jeti_limitation_usd"] = {**_range(jlo, jhi), "limitation_shares": jeti_ref["shares"],
                                                     "years": jeti_ref["years"], "basis": jeti_ref["basis"]}
                row["school_value_limitations_on_record"] = sorted(
                    {f'{it["program"]} {it["agreement_id"]}' for it in agreements
                     if it.get("program") in ("jeti", "ch313") and it.get("taxing_unit") == u["name"]})
            elif scheds:
                plo, phi = precedent_bounds(b, H, assess, rate, scheds)
                row["if_county_precedent_usd"] = {**_range(plo, phi), **pstats,
                                                  "basis": "any Chapter 312 schedule a taxing unit in this county has "
                                                           "granted before, applied to this unit (school districts "
                                                           "cannot appear: none does in the registry)"}
            if targets and u["name"] in targets:
                T = float(targets[u["name"]])
                row["breakeven_abatement"] = {"target_usd": T, "target_provenance": "stated",
                                              "abatement_years": Y,
                                              **breakeven_alpha_bounds(b, H, assess, rate, Y, T)}
            rows.append(row)
        r_site = {k: site[k] for k in ("low", "high")}
        div = RATE_DIVISOR[assess["rate_unit"]]
        per_option.append({
            "option_id": o["option_id"], "it_load_mw": o["it_load_mw"],
            "taxable_value_any_year_usd": _range(vlo, vhi),
            "site_all_units_year_usd": _range(vlo * r_site["low"] / div, vhi * r_site["high"] / div),
            "units": rows})
    return {
        "label": LABEL, "grade": "SPECULATIVE", "dollar_figures": "bounds only; a midpoint appears only in "
        "ranked_inputs, beside the bounds it lies in (D-431)",
        "state": state, "horizon_years": H, "abatement_years": Y,
        "equations": __doc__.split("Equations")[1].split("Closed form")[0].strip(),
        "bounds_method": "corners of the continuous box (multilinear and monotone, proven in the module) x every "
                         "integer refresh cycle; checked by a bounded optimizer in the tests",
        "site_rate_interval": site,
        "on_record": {"chapter_312_precedent": pstats,
                      "by_program": {p: len({it.get("agreement_id") for it in agreements if it.get("program") == p})
                                     for p in ("ch312", "ch380_381", "jeti", "ch313")}},
        "params_fiscal_sha256": fiscal_ranges.params_sha256(),
        "per_option": per_option,
        "not_estimated": "public-service costs, school-finance and other state offsets, sales-tax revenue, "
                         "and any net fiscal figure",
    }
