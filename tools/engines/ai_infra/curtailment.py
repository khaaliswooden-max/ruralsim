"""curtailment: interruptible (non-firm) service for a site on a proposal card (D-141).

Until D-141 every site load was firm: the grid screen placed the full net peak on the network and
D-122's `curtailable_share_of_peak` only scaled the unrecovered-capacity term in rate_impact. Some
utilities now offer large loads service that they may cut (SSVEC calls the Cochise campus "fully
interruptible and non-firm"). This module reports what that changes, beside the results that
exist, and changes none of them:

  - FIRM-PLANNING GRID. The seeded engine solves a second time at the firm share of the grid peak,
    (facility peak - on-site firm MW - solar credit) x (1 - share), with the same draws (same rng
    stream as the full-peak solve), and the rate model runs on that solve's upgrade list. Storage is
    left out of that firm peak: it is what carries the site through a cut, so it is not also counted
    as a peak credit. The deterministic mode (D-126) compares the firm peak with the overload
    threshold it already finds. The VERDICT STAYS ON FULL PEAK (decided by
    Khaalis 2026-12-14): judge_card is not changed, and every record says which screen sets it.
  - CUT NEEDED. The MW that must be cut so the site fits under the overload threshold at county
    peak, as an interval over the corners, and whether the non-firm share covers it.
  - RIDE-THROUGH. Hours on-site storage carries the non-firm share when it is cut, plus stated
    backup MW. Usable storage is the storage MWh times the seeded engine's peak-availability
    interval (params/assumed.yaml onsite.storage_peak_availability), read, not drawn.
  - CURTAILMENT HOURS. Only two sources, never a default (D-122's stated-only rule):
      stated     max_hours_per_year on the card;
      computed   trigger local_headroom only, from an hourly load shape for the county's balancing
                 authority (LR-15, EIA-930) through a load-duration calculation. Headroom at hour h
                 is taken as the threshold plus the county load below its peak in that hour, MW for
                 MW (assumed: flows at the point of interconnection track county load linearly).
      Any other trigger (system_emergency, price, utility_discretion) is indeterminate: the
      contract decides those hours, and the record says so.
  - FIRM-CONVERSION STRESS. If the utility later makes the load firm, the full-peak screen applies
    in that year: reported, not scored, at the stated year or the ends of an assumed range
    (params/interruptible_assumed.yaml, its own sha; params_sha256 unchanged).

Every output is SPECULATIVE. A card with no curtailable share gets no `interruptible` block and its
record is unchanged.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import yaml

PARAMS_PATH = Path(__file__).resolve().parent / "params" / "interruptible_assumed.yaml"
TRIGGERS = ("local_headroom", "system_emergency", "price", "utility_discretion")
CURTAILMENT_KEYS = {"trigger", "max_hours_per_year", "max_event_hours", "notice_minutes",
                    "price_trigger_usd_per_mwh", "firm_conversion_year"}
VERDICT_SCREEN = ("full_peak: the full-peak screen sets every grid verdict; the firm-planning screen is reported "
                  "beside it until a FERC rule or a filed state tariff defines non-firm service (D-141, decided "
                  "by Khaalis 2026-12-14)")
LABEL = "interruptible service (D-141): reported beside the full-peak results, never in place of them; SPECULATIVE"


def params() -> dict:
    return yaml.safe_load(PARAMS_PATH.read_text())


def share(terms) -> float:
    """The curtailable share of peak, 0 when the card states none."""
    return float((terms or {}).get("curtailable_share_of_peak") or 0.0)


def applies(terms) -> bool:
    return share(terms) > 0


# --- card validation (called from proposal.terms_problems) --------------------------------------

def problems(oid, terms: dict) -> list[str]:
    """A malformed `large_load_terms.curtailment` block refuses the card, never patched."""
    c = terms.get("curtailment")
    if c is None:
        return []
    p = f"option {oid}: large_load_terms.curtailment"
    if not isinstance(c, dict):
        return [f"{p} must be a mapping"]
    why = [f"{p}.{k} is not a known term" for k in sorted(set(c) - CURTAILMENT_KEYS)]
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    if share(terms) <= 0:
        why.append(f"{p} needs large_load_terms.curtailable_share_of_peak above 0")
    if "trigger" in c and c["trigger"] not in TRIGGERS:
        why.append(f"{p}.trigger must be one of {', '.join(TRIGGERS)}")
    for k in ("max_hours_per_year", "notice_minutes", "price_trigger_usd_per_mwh"):
        if k in c and not (num(c[k]) and c[k] >= 0):
            why.append(f"{p}.{k} must be 0 or more")
    if "max_hours_per_year" in c and num(c["max_hours_per_year"]) and c["max_hours_per_year"] > 8760:
        why.append(f"{p}.max_hours_per_year cannot exceed 8760")
    if "max_event_hours" in c and not (num(c["max_event_hours"]) and c["max_event_hours"] > 0):
        why.append(f"{p}.max_event_hours must be above 0")
    if c.get("trigger") == "price" and "price_trigger_usd_per_mwh" not in c:
        why.append(f"{p}.price_trigger_usd_per_mwh is required when the trigger is price")
    if "price_trigger_usd_per_mwh" in c and c.get("trigger") != "price":
        why.append(f"{p}.price_trigger_usd_per_mwh applies only when the trigger is price")
    if "firm_conversion_year" in c and not (isinstance(c["firm_conversion_year"], int)
                                            and not isinstance(c["firm_conversion_year"], bool)
                                            and c["firm_conversion_year"] >= 1):
        why.append(f"{p}.firm_conversion_year must be a whole number of years, 1 or more")
    return why


# --- pieces --------------------------------------------------------------------------------------

def _iv(lo, hi) -> dict:
    return {"low": None if lo is None else round(float(lo), 1), "high": None if hi is None else round(float(hi), 1)}


def ride_through_hours(storage_mwh: float, availability: tuple, cut_mw: float, backup_mw: float = 0.0):
    """Hours storage (plus backup MW, which serves first) carries a cut of cut_mw. None means no
    storage is drawn (backup covers it, or nothing is cut): unlimited by storage."""
    need = cut_mw - backup_mw
    if need <= 0:
        return None
    return storage_mwh * availability / need


def ride_through(storage_mwh, availability, nonfirm_mw: tuple, backup_mw, backup_stated: bool) -> dict:
    """Interval of hours over storage availability and the non-firm MW interval (full non-firm cut)."""
    a_lo, a_hi = availability
    lo = ride_through_hours(storage_mwh, a_lo, nonfirm_mw[1], backup_mw)
    hi = ride_through_hours(storage_mwh, a_hi, nonfirm_mw[0], backup_mw)
    out = {"storage_mwh": storage_mwh, "storage_usable_share": list(availability), "backup_mw": backup_mw,
           "backup_basis": "stated" if backup_stated else "not stated on the card: counted as 0 MW",
           "hours_at_full_nonfirm_cut": _iv(lo, hi)}
    if lo is None and hi is None:
        out["reading"] = "stated backup covers the whole non-firm share: storage is not needed (fuel not modelled)"
    elif not storage_mwh:
        out["reading"] = "no storage on the card: every cut stops that share of the site"
    else:
        out["reading"] = (f"storage carries a full non-firm cut for {lo:.1f}-{hi:.1f} h; any longer cut stops that "
                          "share of the site")
    return out


def cut_needed(peak: tuple, threshold: tuple, inf: bool) -> dict:
    """MW to cut so the site fits under the overload threshold at county peak: the tight corner pairs
    the high peak with the low threshold, the loose corner the low peak with the high threshold."""
    t_lo, t_hi = threshold
    hi = max(peak[1] - t_lo, 0.0) if t_lo is not None else None
    lo = 0.0 if inf else (max(peak[0] - t_hi, 0.0) if t_hi is not None else None)
    return _iv(lo, hi)


def coverage(cut: dict, nonfirm: tuple, firm: tuple, threshold: tuple, inf: bool) -> str:
    if cut["high"] is None:
        return "indeterminate: no corner solved"
    if cut["high"] == 0:
        return "no cut is needed at county peak at any corner: the full peak fits under the threshold"
    if cut["high"] <= nonfirm[0]:
        return "the non-firm share covers the cut at every corner"
    t_hi = threshold[1]
    if not inf and t_hi is not None and firm[0] >= t_hi:
        return "the firm share alone exceeds the threshold at every corner: cutting the non-firm share is not enough"
    return "the non-firm share covers the cut at some corners and not others"


def local_headroom_hours(shape, county_peak_mw: float, threshold_mw: float, site_peak_mw: float,
                         nonfirm_mw: float, ride_mwh: float, backup_mw: float = 0.0) -> dict:
    """Load-duration calculation for trigger local_headroom at one corner.

    shape: hourly county load as a share of its annual peak (max 1). Headroom at hour h is
    threshold + county_peak x (1 - shape[h]) (assumed MW for MW). The site runs at its peak every
    hour (conservative). A cut in hour h is min(site_peak - headroom, non-firm MW) when positive;
    the part above the non-firm MW is firm load that still overloads."""
    s = np.asarray(shape, dtype=float)
    if s.size == 0 or not np.isfinite(s).all() or s.max() <= 0:
        raise ValueError("shape must be finite and positive somewhere")
    s = s / s.max()
    over = site_peak_mw - (threshold_mw + county_peak_mw * (1.0 - s))
    cut = np.clip(over, 0.0, nonfirm_mw)
    firm_over = np.clip(over - nonfirm_mw, 0.0, None)
    on = cut > 0
    events, start = [], None
    for i, flag in enumerate(np.append(on, False)):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            events.append((start, i))
            start = None
    longest = max((b - a for a, b in events), default=0)
    beyond = 0
    for a, b in events:
        need = float(np.clip(cut[a:b] - backup_mw, 0.0, None).sum())
        if need > ride_mwh:
            beyond += 1
    return {"hours": int(on.sum()), "events": len(events), "longest_event_h": int(longest),
            "curtailed_mwh": round(float(cut.sum()), 1),
            "events_beyond_ride_through": beyond,
            "hours_firm_share_still_over": int((firm_over > 0).sum()),
            "hours_in_shape": int(s.size)}


def firm_conversion(c: dict, full_reading: str | None, P: dict) -> dict:
    yr = c.get("firm_conversion_year")
    return {"year": yr if yr is not None else P["firm_conversion_year"],
            "basis": "stated" if yr is not None else "assumed range (params/interruptible_assumed.yaml)",
            "reading": ("if the utility makes the load firm, the full-peak screen applies from that year"
                        + (f": {full_reading}" if full_reading else "")),
            "scored": False}


# --- the deterministic block (beside physics_exact) ----------------------------------------------

def screen(terms: dict, onsite: dict, backup: dict | None, grid: dict | None, cfg: dict,
           shape=None, shape_source: dict | None = None) -> dict:
    """Interruptible block for one build option at full build-out. grid is physics_exact.grid()'s
    record (overload threshold over the corners, site_peak_mw interval, corners with county peaks).
    shape is an hourly county-BA load shape (LR-15) or None."""
    P = params()
    f = share(terms)
    c = terms.get("curtailment") or {}
    on = onsite or {}
    out = {"label": LABEL, "grade": "SPECULATIVE", "verdict_screen": VERDICT_SCREEN,
           "curtailable_share_of_peak": f, "terms": {k: c.get(k) for k in sorted(CURTAILMENT_KEYS)},
           "terms_basis": "stated on the card" if c else "no curtailment block: only the share is stated"}
    if not grid or grid.get("status") not in ("computed",) or "site_peak_mw" not in grid:
        out["status"] = "indeterminate"
        out["reason"] = f"no overload threshold: grid {(grid or {}).get('status', 'not run')}"
        return out
    pk = (grid["site_peak_mw"]["low"], grid["site_peak_mw"]["high"])
    # Stated on-site firm MW serves the site; storage is counted for ride-through only, never also as
    # a peak credit, so it is not counted twice (the full-peak deterministic screen gives it no credit
    # either).
    o = cfg["onsite"]
    st = on.get("storage_mwh", 0) or 0
    fm = on.get("firm_mw", 0) or 0
    net = (max(pk[0] - fm, 0.0), max(pk[1] - fm, 0.0))
    firm = (net[0] * (1 - f), net[1] * (1 - f))
    nonfirm = (net[0] * f, net[1] * f)
    thr = grid.get("overload_threshold_mw") or {}
    t = (thr.get("low"), thr.get("high"))
    inf = bool(thr.get("high_note"))
    from tools.engines.ai_infra import physics_exact   # local: physics_exact imports pandapower
    out.update(status="computed",
               facility_peak_mw=_iv(*pk), net_peak_mw=_iv(*net), firm_peak_mw=_iv(*firm), nonfirm_mw=_iv(*nonfirm),
               net_peak_note=("facility peak less stated on-site firm MW; storage counts for ride-through only, "
                              "not as a peak credit"),
               full_peak_reading=grid.get("reading"),
               firm_planning_reading=physics_exact._grid_reading(firm[0], firm[1], t[0], t[1], inf))
    cut = cut_needed(net, t, inf)
    out["cut_needed_at_county_peak_mw"] = cut
    out["coverage"] = coverage(cut, nonfirm, firm, t, inf)
    b_mw = (backup or {}).get("mw")
    out["ride_through"] = ride_through(st, tuple(o["storage_peak_availability"]), nonfirm,
                                       float(b_mw or 0.0), b_mw is not None)
    # hours
    trig = c.get("trigger")
    if c.get("max_hours_per_year") is not None:
        hrs = {"status": "stated", "max_hours_per_year": c["max_hours_per_year"],
               "max_event_hours": c.get("max_event_hours"),
               "note": "a cap on the card, not a forecast; the contract may cut fewer hours"}
    elif trig != "local_headroom":
        hrs = {"status": "indeterminate",
               "reason": (f"trigger {trig}: hours depend on contract terms and system events RuralSim does not model"
                          if trig else "no trigger stated: RuralSim does not infer contract terms (D-122, D-141)")}
    elif shape is None:
        hrs = {"status": "blocked", "reason": "no hourly load shape for the county's balancing authority (LR-15 "
                                              "not in R2, or no BA code for the county's utilities)"}
    else:
        corners = grid.get("corners") or []
        tight = next((r for r in corners if r.get("threshold_mw") == t[0]), None)
        loose = next((r for r in corners if r.get("status") == "computed" and r.get("threshold_mw") == t[1]), None)
        a_lo, a_hi = o["storage_peak_availability"]
        res = {}
        if tight is not None and t[0] is not None:
            res["tight_corner"] = local_headroom_hours(shape, tight["county_peak_mw"], t[0], net[1], nonfirm[1],
                                                       st * a_lo, float(b_mw or 0.0))
        if inf:
            res["loose_corner"] = {"hours": 0, "note": "no overload up to 2,000 MW at the loosest corner"}
        elif loose is not None and t[1] is not None:
            res["loose_corner"] = local_headroom_hours(shape, loose["county_peak_mw"], t[1], net[0], nonfirm[0],
                                                       st * a_hi, float(b_mw or 0.0))
        hrs = {"status": "computed" if res else "indeterminate", **res,
               "shape_source": shape_source,
               "assumed": "headroom tracks county load MW for MW; the site runs at its peak every hour"}
    out["curtailment_hours"] = hrs
    out["firm_conversion"] = firm_conversion(c, grid.get("reading"), P)
    return out


# --- the seeded block (beside power_flow / rate_impact per seed) ---------------------------------

def summarise_seeded(per_seed: list[dict]) -> dict | None:
    """Compact summary of the per-seed firm-planning solves (seed_rec['interruptible'])."""
    rows = [s["interruptible"] for s in per_seed if s.get("interruptible")]
    if not rows:
        return None
    pf = [r["power_flow_firm_planning"] for r in rows]
    ok = [p for p in pf if p.get("status") == "computed"]
    def clean(p):
        # D-140: a constraint nobody tested is not a pass, so "indeterminate" never counts as clean
        return (p.get("thermal_overloads_n0") == 0 and p.get("voltage_violations_n0") == 0
                and not p.get("required_upgrades"))
    full = [s["power_flow"] for s in per_seed if s.get("interruptible")]
    full_ok = [p for p in full if p.get("status") == "computed"]
    return {"label": LABEL, "verdict_screen": VERDICT_SCREEN, "seeds": len(rows),
            "firm_peak_mw_median": float(np.median([r["firm_peak_mw"] for r in rows])),
            "seeds_computed": len(ok),
            "firm_planning_upgrade_free_share": (sum(clean(p) for p in ok) / len(ok)) if ok else None,
            "full_peak_upgrade_free_share": (sum(clean(p) for p in full_ok) / len(full_ok)) if full_ok else None,
            "firm_planning_upgrades_median_count": (float(np.median([len(p.get("required_upgrades") or [])
                                                                     for p in ok])) if ok else None)}


def not_modelled_entries(option_ids) -> list[dict]:
    from tools.engines.ai_infra import not_modelled
    ids = list(option_ids)
    return [
        not_modelled.entry("Site response to a curtailment", "not_modelled",
                           "how fast the site actually drops load when told to; the screen assumes it complies",
                           "the utility and the site operator", ids),
        not_modelled.entry("System stability when a large load trips", "not_modelled",
                           "frequency and voltage stability when hundreds of MW drop at once; steady-state screen only",
                           "the balancing authority or a dynamic study", ids),
        not_modelled.entry("Curtailment contract terms the card leaves out", "not_observed",
                           "trigger, hours, notice and price RuralSim does not infer; missing terms read indeterminate",
                           "the utility's filed service agreement", ids),
    ]


# --- LR-15: the county's hourly load shape --------------------------------------------------------

def county_ba(cands: list[dict], sales) -> dict | None:
    """The balancing authority of the county's largest candidate utility by total MWh, from the
    EIA-861 Sales_Ult_Cust BA code column. None when the column or a code is missing."""
    if sales is None or "ba_code" not in getattr(sales, "columns", ()):
        return None
    best = None
    for c in cands:
        rows = sales[(sales.utility_number == c["utility_number"]) & sales.ba_code.notna()]
        if not len(rows):
            continue
        codes = rows.ba_code.astype(str).str.strip()
        codes = codes[codes != ""]
        if not len(codes):
            continue
        mwh = float(c.get("total_mwh") or 0.0)
        if best is None or mwh > best["total_mwh"]:
            best = {"ba_code": codes.mode().iloc[0], "utility_number": c["utility_number"],
                    "utility_name": c.get("utility_name"), "total_mwh": mwh}
    return best


def ba_shape(hourly, ba_code: str):
    """Hourly demand for one BA as a share of its annual peak, or None. Rows with a missing or
    non-positive demand are dropped (EIA-930 has gaps) and the hours either side are joined, so an
    event may span a gap; the count is reported."""
    if hourly is None:
        return None, None
    d = hourly[hourly.ba_code == ba_code].sort_values("utc_hour")
    v = d.demand_mw.to_numpy(dtype=float)
    keep = np.isfinite(v) & (v > 0)
    if keep.sum() < 24 * 300:   # under 300 days of usable hours: not a year's shape
        return None, {"ba_code": ba_code, "usable_hours": int(keep.sum()), "reason": "under 300 days of usable hours"}
    v = v[keep]
    return v / v.max(), {"ba_code": ba_code, "source": "EIA-930 hourly demand (LR-15)",
                         "usable_hours": int(keep.sum()), "dropped_hours": int((~keep).sum()),
                         "note": "the BA's shape scaled to the county's peak; the county's own hourly load is not observed"}
