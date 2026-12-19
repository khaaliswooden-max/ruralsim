"""physics_exact: the deterministic physics mode beside the seeded one (D-126).

The seeded engine (power_flow.run, cooling_water.run) is unchanged and stays the cross-check. This
module answers the same questions without sampling: it runs the equations at the ends of each
input interval and solves for the input value at which an answer crosses a bar.

GRID. The network is the observed OSM topology (network.py). Each electrical parameter that the
seeded engine draws is held at an interval end instead:
  - line and transformer ratings at the ends of the quantile window the seeded engine samples
    (ACTIVSg p10 and p90), background utilisation at its ends, the county peak at its ends;
    thermal headroom is monotone in each, so the low-headroom corner (low ratings, high background,
    high county peak) and the high-headroom corner bound the overload threshold exactly;
  - line reactance and X/R at both ends, every combination (flow splits are not monotone in them);
  - voltage-support parameters at their adverse ends in the low corner and favourable ends in the
    high corner (assumed monotone, not proven; the record says so).
For each corner the site is connected at the point of interconnection and its load raised until a
line or transformer that was within its limit in the base case exceeds it, or a new voltage
violation appears: a scan over a fixed MW grid, then bisection to 1 MW. The answer is the
overload threshold as an interval [MW_low, MW_high] over the corners: below MW_low no corner
overloads; above MW_high every corner does.

NEW SUBSTATION (fixes the defect D-211 records: the seeded engine adds a customer substation in
every run, so it cannot answer "no"). Three answers, each guaranteed over the box:
  - "no": at every corner the load stays in the distribution class and fits the headroom of an
    existing supplied in-county substation transformer whose low side is distribution voltage;
  - "yes": at every corner the load is above the distribution class (a transmission-voltage load
    takes its own step-down substation, assumed practice, labelled), or exceeds every such
    transformer's headroom;
  - "depends": otherwise, with the reason.

WATER. Annual cooling water is the integral over the weather record of the daily equation
    W = sum_days heat(d) * e(d) / L_v * (1 + 1/(CoC - 1)),   heat = IT_avg * PUE * 24 h,
with e(d) the share of heat rejected by evaporation (cooling_water.py). W is monotone in every
parameter (up in PUE, load factor, latent share, evaporated share; down in cycles of
concentration and the adiabatic set point), so its bounds are at the corners: `model_box`.
`physical_envelope` re-derives the intensity range from thermodynamics alone, because back-test
v2 (D-211) found the engine 4-15x low at Crook OR with the model box: the envelope's upper end is
all rejected heat evaporated at the lowest cycles of concentration, W_max = PUE * (1 + 1/(CoC_min - 1))
/ L_v per IT kWh (about 3.3 L/kWh at PUE 1.5, CoC 3); its lower end is 0 for adiabatic and dry
designs (the spray may never run) and the model box's low end for evaporative towers. The
envelope is not fitted to any back-test site.

Break-evens, closed form:
  - WUE* = bar * PS / E_IT: the water intensity (L per IT kWh) at which annual draw reaches the bar
    share (default 10%) of the county's public supply, as an interval over IT energy;
  - the same for the source gauge's low flow on the peak day;
  - the IT MW at which the model box's annual draw reaches the bar, as an interval.

Every output is SPECULATIVE until back-test v3 (validation/backtest/v3/PREREGISTRATION.md) passes.
"""
from __future__ import annotations

import copy
import itertools
import math

import numpy as np
import pandapower as pp

from tools.engines.ai_infra import cooling_water, power_flow
from tools.engines.ai_infra.power_flow import ACTIVSG_KV, kv_band

LABEL = ("deterministic: equations run at interval ends, thresholds solved; bounds hold for the stated input "
         "intervals only; SPECULATIVE until back-test v3 passes")
DISTRIBUTION_REACH_KM = 15.0   # assumed: longest distribution feeder run considered for a direct connection
SCAN_MW = [1, 2, 5, 10, 20, 35, 50, 75, 100, 150, 200, 300, 450, 600, 800, 1000, 1500, 2000]
L_V_KWH_PER_KG = cooling_water.LATENT_KWH_PER_KG


# --- grid ---------------------------------------------------------------------------------------

class FixedParams(power_flow.Params):
    """power_flow.Params with every draw replaced by a stated value (no rng)."""

    def __init__(self, cfg, activsg, state, corner: dict):
        self.cfg, self.rng = cfg, None
        self.case = "case_ACTIVSg10k" if state in power_flow.WEST else "case_ACTIVSg70k"
        self.lines = activsg[self.case]["lines"]
        self.trafos = activsg[self.case]["transformers"]
        n = cfg["network"]
        self.corner = corner
        self.bg = corner["background_utilisation"]
        self.vm_ext = corner["ext_grid_vm_pu"]
        self.xkm = {k: (v[0] if corner["x_end"] == "low" else v[1]) for k, v in n["x_ohm_per_km"].items()}
        self.vk = corner["transformer_vk_percent"]
        self.reg_vm = corner["regulation_vm_pu"]
        self.reg_q_share = corner["regulation_q_share_of_load"]
        self.q = corner["rating_quantile"]
        self._rating, self._xr = {}, {}

    def rating_mva(self, kv):
        if kv not in self._rating:
            n = self.cfg["network"]
            if kv < 69:
                key = "34.5" if abs(kv - 34.5) < 3 else ("46" if 40 <= kv < 60 else "<34.5")
                lo, hi = n["ratings_below_69kv_mva"][key]
                self._rating[kv] = lo if self.q <= 0.1 else hi
            else:
                near = min(ACTIVSG_KV, key=lambda a: abs(a - kv))
                d = self.lines.get(str(near)) or self.lines[min(self.lines, key=lambda a: abs(int(a) - kv))]
                self._rating[kv] = float(np.interp(self.q, [0.1, 0.25, 0.5, 0.75, 0.9], d["rateA_MVA_p10_25_50_75_90"]))
        return self._rating[kv]

    def x_over_r(self, kv):
        if kv not in self._xr:
            near = min(ACTIVSG_KV, key=lambda a: abs(a - kv))
            d = self.lines.get(str(near)) or self.lines[min(self.lines, key=lambda a: abs(int(a) - kv))]
            lo, _, hi = d["x_over_r_p10_50_90"]
            if kv < 69:
                lo, hi = 1.5, 2.5
            self._xr[kv] = lo if self.corner["xr_end"] == "low" else hi
        return self._xr[kv]

    def trafo_mva(self, hv, lv):
        best = None
        for k, d in self.trafos.items():
            a, b = (float(x) for x in k.split("/"))
            if abs(a - hv) <= 5 and abs(b - lv) <= 5:
                best = d
        if best is None:
            lo, hi = self.cfg["network"]["transformer_mva_fallback"]
            return (lo if self.q <= 0.1 else hi), "assumed fallback"
        return float(np.interp(self.q, [0.1, 0.5, 0.9], best["rateA_MVA_p10_50_90"])), "ACTIVSg"


def grid_corners(cfg) -> list[dict]:
    """Low-headroom and high-headroom ends x every reactance and X/R end."""
    n = cfg["network"]
    out = []
    for headroom in ("low", "high"):
        lo = headroom == "low"
        base = {"headroom": headroom,
                "rating_quantile": 0.1 if lo else 0.9,
                "background_utilisation": n["background_utilisation"][1 if lo else 0],
                "county_load_factor": cfg["load"]["county_load_factor"][0 if lo else 1],
                "ext_grid_vm_pu": n["ext_grid_vm_pu"][0 if lo else 1],
                "regulation_vm_pu": n["regulation_vm_pu"][0 if lo else 1],
                "regulation_q_share_of_load": n["regulation_q_share_of_load"][0 if lo else 1],
                "transformer_vk_percent": n["transformer_vk_percent"][1 if lo else 0]}
        for xe, xre in itertools.product(("low", "high"), ("low", "high")):
            out.append({**base, "x_end": xe, "xr_end": xre})
    return out


def _calibrated_base(network, P, county_peak_mw, county_pf, cfg):
    net = power_flow._build_pp(network, P, county_peak_mw, county_pf, power_flow.load_buses_for(network))
    mode = power_flow._solve(net)
    lo_v, hi_v = cfg["network"]["voltage_band_pu"]
    inc = [b["id"] for b in network.buses if b["in_county"] and b.get("supplied")]

    def bad():
        if mode != "ac":
            return set()
        vm = net.res_bus.vm_pu.reindex(inc).dropna()
        return {int(i) for i, v in vm.items() if v < lo_v or v > hi_v}
    b = bad()
    for _ in range(cfg["network"]["regulation_calibration_steps"]):
        if not b or mode != "ac" or not len(net.gen):
            break
        net.gen["min_q_mvar"] *= 1.5
        net.gen["max_q_mvar"] *= 1.5
        mode = power_flow._solve(net)
        if mode is None:
            return None, None
        b = bad()
    return (net, mode) if mode else (None, None)


def _violations(net, mode, P, network, cfg, exclude_lines=(), site_bus=None):
    lim = 1.0 - P.bg
    lo_v, hi_v = cfg["network"]["voltage_band_pu"]
    ol = {("l", int(i)) for i, v in net.res_line.loading_percent.items()
          if v / 100.0 > lim and int(i) not in exclude_lines and net.line.at[i, "in_service"]}
    ol |= {("t", int(i)) for i, v in net.res_trafo.loading_percent.items() if v / 100.0 > lim}
    vb = set()
    if mode == "ac":
        inc = [b["id"] for b in network.buses if b["in_county"] and b.get("supplied")]
        if site_bus is not None:
            inc = inc + [site_bus]
        vm = net.res_bus.vm_pu.reindex(inc).dropna()
        vb = {int(i) for i, v in vm.items() if v < lo_v or v > hi_v}
    return ol, vb


def overload_threshold(network, site_xy, poi, county_peak_mw, county_pf, site_pf, cfg, activsg, state, corner,
                       route_km, mw_max: float = 2000.0) -> dict:
    """The site MW at which a new overload or voltage violation first appears, at one corner."""
    P = FixedParams(cfg, activsg, state, corner)
    net, mode = _calibrated_base(network, P, county_peak_mw, county_pf, cfg)
    if net is None:
        return {"status": "indeterminate", "reason": "base case did not solve"}
    base_ol, base_v = _violations(net, mode, P, network, cfg)
    if poi["type"] == "substation":
        poi_bus = poi["bus"]
        excl = set()
    else:
        li = poi["line"]
        l = network.lines[li]
        if li not in net.line.index:
            return {"status": "indeterminate", "reason": "tapped line is not in service"}
        row = net.line.loc[li]
        net.line.at[li, "in_service"] = False
        poi_bus = pp.create_bus(net, vn_kv=l["kv"], name="switching station")
        excl = set()
        for f_, t_, share in ((l["f"], poi_bus, poi["frac"]), (poi_bus, l["t"], 1 - poi["frac"])):
            pp.create_line_from_parameters(net, f_, t_, max(row.length_km * share, 0.05), row.r_ohm_per_km,
                                           row.x_ohm_per_km, row.c_nf_per_km, row.max_i_ka, name=row["name"])
        base_ol = {x for x in base_ol if x != ("l", li)}
    kv = poi["kv"]
    site_bus = pp.create_bus(net, vn_kv=kv, name="site")
    x = P.xkm[kv_band(kv)]
    tap = pp.create_line_from_parameters(net, poi_bus, site_bus, max(route_km, 0.05), x / P.x_over_r(kv), x,
                                         cfg["network"]["b_uS_per_km"] / (2 * math.pi * 60) * 1e3,
                                         10 * mw_max / (math.sqrt(3) * kv), name="site tap")
    excl.add(int(tap))
    load = pp.create_load(net, site_bus, 0.0, 0.0, name="site")
    tanphi = math.tan(math.acos(site_pf))
    # Base case re-solved with the tap in place at 0 MW, so a voltage the POI already had is not
    # counted as new at the site bus (only what the load itself causes is).
    m0 = power_flow._solve(net)
    if m0 is None:
        return {"status": "indeterminate", "reason": "base case with the site tap at 0 MW did not solve"}
    base_ol, base_v = _violations(net, m0, P, network, cfg, exclude_lines=excl, site_bus=site_bus)

    def fails(mw):
        net.load.at[load, "p_mw"] = mw
        net.load.at[load, "q_mvar"] = mw * tanphi
        m = power_flow._solve(net)
        if m is None:
            return True, "diverged"
        ol, vb = _violations(net, m, P, network, cfg, exclude_lines=excl, site_bus=site_bus)
        new_ol, new_v = ol - base_ol, vb - base_v
        if new_ol:
            return True, "thermal"
        if m == "ac" and new_v:
            return True, "voltage"
        return False, None

    prev = 0.0
    for mw in [m for m in SCAN_MW if m <= mw_max]:
        bad, why = fails(mw)
        if bad:
            lo, hi = prev, float(mw)
            while hi - lo > 1.0:
                mid = (lo + hi) / 2
                b2, w2 = fails(mid)
                if b2:
                    hi, why = mid, w2
                else:
                    lo = mid
            return {"status": "computed", "threshold_mw": round(lo, 1), "first_fail_mw": round(hi, 1), "limit": why,
                    **({"note": f"fails at the first scan step ({SCAN_MW[0]} MW): threshold below it"}
                       if prev == 0.0 else {}),
                    "base_case_solve": mode, "corner": corner}
        prev = float(mw)
    return {"status": "computed", "threshold_mw": None, "limit": f"no overload up to {mw_max:g} MW",
            "base_case_solve": mode, "corner": corner}


def grid(network, site_xy, site_mw, county_avg_mw: float, cfg, activsg, state,
         site_pf_range=None, county_pf_range=None) -> dict:
    """Overload threshold interval and the new-substation answer for one site. site_mw is the
    facility peak, a number or a (low, high) interval (IT MW x the PUE interval)."""
    mw_lo, mw_hi = (site_mw, site_mw) if isinstance(site_mw, (int, float)) else site_mw
    ic = cfg["interconnection"]
    L = cfg["load"]
    if not any(b.get("supplied") for b in network.buses):
        return {"status": "blocked", "reason": "no OSM transmission connected to a source in or around the county"}
    # Interconnection class over the threshold-scale interval.
    t = ic["thresholds_mw"]
    s_lo, s_hi = ic["threshold_scale"]
    classes = set()
    for s, site_mw in itertools.product((s_lo, s_hi), (mw_lo, mw_hi)):
        if site_mw <= t["distribution_max"] * s:
            classes.add("distribution")
        elif site_mw <= t["subtransmission_max"] * s:
            classes.add("subtransmission")
        elif site_mw <= t["hv_max"] * s:
            classes.add("hv")
        else:
            classes.add("ehv")
    cls = "hv" if "hv" in classes else sorted(classes)[0]
    poi_cls = "subtransmission" if cls == "distribution" else cls
    poi = power_flow.choose_poi(network, site_xy, poi_cls, cfg)
    if poi is None:
        out = {"status": "indeterminate", "reason": f"no supplied line or substation for class {poi_cls}",
               "interconnection_classes_over_box": sorted(classes), "site_peak_mw": {"low": mw_lo, "high": mw_hi}}
        out["new_substation"] = new_substation(network, site_xy, (mw_lo, mw_hi), county_avg_mw, cfg, activsg, state,
                                               classes)
        return out
    rf_lo, rf_hi = ic["routing_factor"]
    site_pf = (site_pf_range or L["facility_power_factor"])[0]
    cpf = (county_pf_range or L["county_power_factor"])[0]
    runs = []
    for c in grid_corners(cfg):
        cpeak = county_avg_mw / c["county_load_factor"]
        route = poi["dist_km"] * (rf_hi if c["headroom"] == "low" else rf_lo)
        r = overload_threshold(network, site_xy, poi, cpeak, cpf, site_pf, cfg, activsg, state, c, route)
        r["county_peak_mw"] = cpeak
        runs.append(r)
    got = [r["threshold_mw"] for r in runs if r["status"] == "computed"]
    inf = [r for r in runs if r["status"] == "computed" and r["threshold_mw"] is None]
    lo = min([g for g in got if g is not None], default=None)
    hi = None if inf else max([g for g in got if g is not None], default=None)
    out = {"status": "computed" if got or inf else "indeterminate",
           "interconnection_classes_over_box": sorted(classes), "poi": poi,
           "overload_threshold_mw": {"low": lo, "high": hi,
                                     "high_note": "no overload up to 2,000 MW at some corner" if inf else None},
           "site_peak_mw": {"low": mw_lo, "high": mw_hi},
           "reading": _grid_reading(mw_lo, mw_hi, lo, hi, inf),
           "corners_run": len(runs), "corners_indeterminate": sum(1 for r in runs if r["status"] != "computed"),
           "limit_at_low_end": next((r["limit"] for r in runs if r.get("threshold_mw") == lo), None),
           "voltage_support_params": "held at adverse ends in the low-headroom corner, favourable in the high (assumed "
                                     "monotone, not proven)",
           "corners": runs}
    out["new_substation"] = new_substation(network, site_xy, (mw_lo, mw_hi), county_avg_mw, cfg, activsg, state, classes)
    return out


def _grid_reading(mw_lo, mw_hi, lo, hi, inf):
    span = f"{mw_lo:.0f}" if mw_lo == mw_hi else f"{mw_lo:.0f}-{mw_hi:.0f}"
    if lo is None and not inf:
        return "indeterminate: no corner solved"
    if lo is not None and mw_hi < lo:
        return f"a {span} MW peak is below the overload threshold at every corner ({lo:g} MW at the tightest)"
    if hi is not None and mw_lo >= hi:
        return f"a {span} MW peak is above the overload threshold at every corner ({hi:g} MW at the loosest)"
    return f"a {span} MW peak overlaps the threshold interval: it depends on ratings no one has published"


def new_substation(network, site_xy, site_mw: tuple, county_avg_mw, cfg, activsg, state, classes) -> dict:
    """'no', 'yes' or 'depends', guaranteed over the box (see module docstring)."""
    L = cfg["load"]
    dist_kv_hi = cfg["interconnection"]["classes_kv"]["distribution"][1]
    if "distribution" not in classes:
        return {"answer": "yes", "reason": "above the distribution class at every corner of the class thresholds; a "
                "transmission-voltage load takes its own step-down substation (assumed practice)"}
    site_mva_hi = site_mw[1] / L["facility_power_factor"][0]
    site_mva_lo = site_mw[0] / L["facility_power_factor"][1]
    sx, sy = site_xy
    cands = []
    load_buses = set(power_flow.load_buses_for(network))
    n_loads = max(len(load_buses), 1)
    for j, t in enumerate(network.trafos):
        lv = network.buses[t["lv"]]
        if not (lv.get("supplied") and lv["in_county"] and t["kv_lv"] <= dist_kv_hi):
            continue
        dist = math.hypot(lv["x"] - sx, lv["y"] - sy) / 1000
        heads = {}
        for c in grid_corners(cfg)[:: 4]:          # one low and one high corner (impedance does not matter here)
            P = FixedParams(cfg, activsg, state, c)
            mva, _ = P.trafo_mva(t["kv_hv"], t["kv_lv"])
            existing = (county_avg_mw / c["county_load_factor"]) / n_loads if t["lv"] in load_buses else 0.0
            heads[c["headroom"]] = mva * (1 - P.bg) - existing
        cands.append({"trafo": j, "kv": [t["kv_hv"], t["kv_lv"]], "dist_km": dist,
                      "headroom_mva": {"low": heads["low"], "high": heads["high"]}})
    if not cands:
        return {"answer": "depends",
                "reason": "no supplied in-county substation with a distribution-voltage transformer in OSM; distribution "
                          "substations are often unmapped, so absence is not evidence"}
    reach = DISTRIBUTION_REACH_KM
    near = [c for c in cands if c["dist_km"] <= reach]
    if not near:
        return {"answer": "depends", "reason": f"no distribution-voltage transformer is mapped in OSM within {reach:g} km; "
                "distribution substations are often unmapped, so absence is not evidence", "candidates": cands[:5]}
    always = classes == {"distribution"} and any(c["headroom_mva"]["low"] >= site_mva_hi for c in near)
    never = all(c["headroom_mva"]["high"] < site_mva_lo for c in near)
    if always:
        best = max(near, key=lambda c: c["headroom_mva"]["low"])
        return {"answer": "no", "reason": f"fits the headroom of an existing transformer {best['dist_km']:.1f} km away at "
                "every corner", "candidates": near}
    if never and classes == {"distribution"}:
        return {"answer": "yes", "reason": f"exceeds the headroom of every distribution transformer within {reach:g} km "
                "at every corner", "candidates": near}
    return {"answer": "depends", "reason": "fits at some corners and not others, or the class itself depends on "
            "the threshold scale", "candidates": near}


# --- water --------------------------------------------------------------------------------------

def _annual_m3(weather, it_avg_mw, pue, cooling, cfg, fixed: dict) -> tuple[float, float]:
    c = copy.deepcopy(cfg)
    for k, v in fixed.items():
        c["cooling"][k] = v
    wd, _, _, _ = cooling_water.daily_withdrawal_m3(weather, it_avg_mw, pue, cooling, c, None)
    years = len(wd) / 365.25
    return float(wd.sum() / years), float(np.max(wd)) if len(wd) else 0.0


WATER_UP = {"evaporative": {"evaporative_latent_share_offset": +1, "cycles_of_concentration": -1},
            "adiabatic_hybrid": {"adiabatic_setpoint_daily_mean_c": -1, "adiabatic_evaporated_share_of_heat": +1,
                                 "cycles_of_concentration": -1},
            "dry": {}}


def water(weather, it_mw: float, cooling: str, county_use: dict | None, source_gauge: dict | None, cfg,
          bar_share: float = 0.10) -> dict:
    """Model-box bounds, physical envelope and break-evens for one cooling type."""
    L = cfg["load"]
    pue_lo, pue_hi = L["pue"]
    lf_lo, lf_hi = L["facility_load_factor"]
    c = cfg["cooling"]
    ends = {}
    for side in ("low", "high"):
        fixed = {}
        for k, sign in WATER_UP[cooling].items():
            lo, hi = c[k]
            fixed[k] = (hi if sign > 0 else lo) if side == "high" else (lo if sign > 0 else hi)
        pue = pue_hi if side == "high" else pue_lo
        it_avg = it_mw * (lf_hi if side == "high" else lf_lo)
        ann, peak = _annual_m3(weather, it_avg, pue, cooling, cfg, fixed) if cooling != "dry" else (0.0, 0.0)
        ends[side] = {"annual_m3": ann, "peak_day_m3": peak, "inputs": {**fixed, "pue": pue, "it_avg_mw": it_avg}}
    e_it_kwh = {"low": it_mw * lf_lo * 1000 * 8766, "high": it_mw * lf_hi * 1000 * 8766}
    coc_min = c["cycles_of_concentration"][0]
    wue_max = pue_hi * (1 + 1 / (coc_min - 1)) / L_V_KWH_PER_KG          # L per IT kWh (1 kg = 1 L)
    wue_env_lo = 0.0 if cooling in ("adiabatic_hybrid", "dry") else ends["low"]["annual_m3"] * 1000 / e_it_kwh["low"]
    if cooling == "dry":
        wue_max = 0.0
    out = {"cooling_type": cooling, "status": "computed",
           "model_box": {"annual_withdrawal_m3": {"low": ends["low"]["annual_m3"], "high": ends["high"]["annual_m3"]},
                         "peak_day_withdrawal_m3": {"low": ends["low"]["peak_day_m3"], "high": ends["high"]["peak_day_m3"]},
                         "wue_l_per_it_kwh": {"low": ends["low"]["annual_m3"] * 1000 / e_it_kwh["low"],
                                              "high": ends["high"]["annual_m3"] * 1000 / e_it_kwh["high"]},
                         "ends": {k: v["inputs"] for k, v in ends.items()}},
           "physical_envelope": {"wue_l_per_it_kwh": {"low": wue_env_lo, "high": wue_max},
                                 "annual_withdrawal_m3": {"low": wue_env_lo * e_it_kwh["low"] / 1000,
                                                          "high": wue_max * e_it_kwh["high"] / 1000},
                                 "basis": ("upper: all rejected heat evaporated (latent heat 0.681 kWh/kg) at the "
                                           f"highest PUE ({pue_hi:g}) and lowest cycles of concentration ({coc_min:g}); "
                                           "lower: 0 where the design may never evaporate, else the model box's low end; "
                                           "re-derived after back-test v2's water miss (D-211), not fitted to any site")}}
    be = {}
    if county_use and county_use.get("ps_wfrto"):
        ps_l_yr = county_use["ps_wfrto"] * cooling_water.M3_PER_MGAL * 365.25 * 1000
        be["public_supply"] = {
            "bar": f"{bar_share:.0%} of county public-supply withdrawals (USGS 2015)",
            "wue_l_per_it_kwh": {"low": bar_share * ps_l_yr / e_it_kwh["high"], "high": bar_share * ps_l_yr / e_it_kwh["low"]},
            "it_mw_at_model_box": _mw_at(bar_share * ps_l_yr / 1000, ends, it_mw),
            "reading": None}
        w = be["public_supply"]["wue_l_per_it_kwh"]
        env = out["physical_envelope"]["wue_l_per_it_kwh"]
        be["public_supply"]["reading"] = (
            "below the bar at every point of the physical envelope" if env["high"] < w["low"] else
            "above the bar at every point of the physical envelope" if env["low"] > w["high"] else
            "the bar lies inside the physical envelope: the cooling design and its operation decide it")
    else:
        be["public_supply"] = {"status": "indeterminate: no USGS 2015 public-supply row for this county"}
    if source_gauge and source_gauge.get("p10_min_cfs"):
        lf_m3 = source_gauge["p10_min_cfs"] * cooling_water.CFS_TO_M3_PER_DAY
        be["source_low_flow_peak_day"] = {
            "bar": f"{bar_share:.0%} of the source gauge's low flow (p10 of daily minima)",
            "gauge": source_gauge.get("site_no"),
            "peak_day_m3_at_bar": bar_share * lf_m3,
            "model_box_peak_day_share": {"low": ends["low"]["peak_day_m3"] / lf_m3 if lf_m3 else None,
                                         "high": ends["high"]["peak_day_m3"] / lf_m3 if lf_m3 else None}}
    out["break_even"] = be
    return out


def _mw_at(bar_m3_yr: float, ends: dict, it_mw: float) -> dict:
    """W is proportional to IT MW at fixed parameters: MW* = MW * bar / W at each end."""
    lo_w, hi_w = ends["low"]["annual_m3"], ends["high"]["annual_m3"]
    return {"low": it_mw * bar_m3_yr / hi_w if hi_w else None, "high": it_mw * bar_m3_yr / lo_w if lo_w else None}
