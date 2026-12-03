"""fiscal_ranges (D-431, option F1.5; spec v0.3 output_schema.fiscal_ranges; D-117).

Property-tax revenue and abatement value per taxing unit, per build option, as {low, high} only.
No midpoint, mean, p50 or single total is ever written. The two ends are the extremes over every
corner of the assumption box (params/fiscal_assumed.yaml, plus the stated or assumed investment),
and the record names the input values behind each end. No seeds: a sampled p10-p90 would hide
the corner a county may actually face.

Inputs: observed rates (fiscal_facts.taxing_units, LR-14), observed assessment law
(reference/fiscal_state_facts.yaml), the card's stated investment and structured abatement terms
(labelled stated, never checked), and assumed ranges. Grade SPECULATIVE.

Not estimated, and listed under not_modelled: public-service costs, school-finance and other state
offsets, sales-tax revenue, and any net fiscal figure.
"""
from __future__ import annotations

import hashlib
import itertools
from functools import lru_cache
from pathlib import Path

import yaml

from tools.engines.ai_infra import fiscal, not_modelled

PARAMS = Path(__file__).resolve().parent / "params" / "fiscal_assumed.yaml"
RATE_DIVISOR = {"per_100": 100.0, "mills": 1000.0}
SCENARIO_LABEL = ("illustrative: the share is applied to every taxing unit for the whole horizon; which units "
                  "may abate, and for how long, differs by state and unit type (see question 3)")
NO_BUILD_REASON = ("the site's current levy is not observed (no parcel data, by rule); "
                   "ask the county appraisal district")
WHO = "county appraisal district or assessor; state comptroller or revenue department"


class StatedTermsInvalid(ValueError):
    pass


@lru_cache(maxsize=1)
def params() -> dict:
    return yaml.safe_load(PARAMS.read_text())


def params_sha256() -> str:
    return hashlib.sha256(PARAMS.read_bytes()).hexdigest()


def _rng(lo, hi):
    return {"low": lo, "high": hi}


def _taxable_path(c: dict, horizon: int, assess: dict) -> list[float]:
    """Taxable value (before rate) in years 1..horizon for one corner of the assumption box."""
    inv = c["investment_usd"]
    real = inv * c["real_property_share"] * c["appraisal_real_to_cost"] * assess["ratio_real"]
    eq_new = inv * (1 - c["real_property_share"]) * c["appraisal_equipment_to_cost_new"]
    out = []
    for t in range(1, horizon + 1):
        age = (t - 1) % int(c["equipment_refresh_years"])
        eq = eq_new * max(c["equipment_value_floor"], (1 - c["equipment_annual_depreciation"]) ** age)
        out.append(real + (eq * assess["ratio_equipment"] if assess["equipment_taxable"] else 0.0))
    return out


def _inputs(mw: float, stated_investment, assess: dict, state_src: str) -> list[dict]:
    p = params()
    inp = []
    if stated_investment is not None:
        v = float(stated_investment)
        inp.append({"name": "investment_usd", "low": v, "high": v, "unit": "USD", "provenance": "stated",
                    "source": "card stated_not_checked.announced_investment_usd (not checked by RuralSim)"})
    else:
        lo, hi = p["investment"]["capex_usd_per_mw_it"]
        inp.append({"name": "investment_usd", "low": mw * lo, "high": mw * hi, "unit": "USD", "provenance": "assumed",
                    "source": f"it_load_mw {mw:g} x capex_usd_per_mw_it {lo:g}-{hi:g} (params/fiscal_assumed.yaml)"})
    for name, key in [("real_property_share", ("split", "real_property_share")),
                      ("appraisal_real_to_cost", ("appraisal", "real_to_cost")),
                      ("appraisal_equipment_to_cost_new", ("appraisal", "equipment_to_cost_new")),
                      ("equipment_annual_depreciation", ("equipment", "annual_depreciation")),
                      ("equipment_value_floor", ("equipment", "value_floor")),
                      ("equipment_refresh_years", ("equipment", "refresh_years"))]:
        lo, hi = p[key[0]][key[1]]
        inp.append({"name": name, "low": lo, "high": hi, "unit": "years" if "years" in name else "share",
                    "provenance": "assumed", "source": f"params/fiscal_assumed.yaml {key[0]}.{key[1]}"})
    inp.append({"name": "assessment", "low": None, "high": None, "unit": None, "provenance": "observed",
                "source": state_src})
    return inp


def _corners(inputs: list[dict]):
    rng = [i for i in inputs if i["low"] is not None]
    names = [i["name"] for i in rng]
    for combo in itertools.product(*[sorted({i["low"], i["high"]}) for i in rng]):
        yield dict(zip(names, combo))


def _stated_terms(terms, unit_names: list[str]):
    if not terms:
        return None
    if not isinstance(terms, dict):
        raise StatedTermsInvalid("abatement_terms must be {share, years, taxing_units}")
    share, years = terms.get("share"), terms.get("years")
    if not isinstance(share, (int, float)) or not 0 <= share <= 1:
        raise StatedTermsInvalid("abatement_terms.share must be between 0 and 1")
    if not isinstance(years, int) or years < 1:
        raise StatedTermsInvalid("abatement_terms.years must be a whole number of years, at least 1")
    units = terms.get("taxing_units", "all")
    if units != "all":
        if not isinstance(units, list) or not units:
            raise StatedTermsInvalid("abatement_terms.taxing_units must be 'all' or a list of taxing-unit names")
        unknown = [u for u in units if u not in unit_names]
        if unknown:
            raise StatedTermsInvalid(f"abatement_terms names taxing units not in fiscal_facts: {unknown}")
    return {"share": float(share), "years": years, "applies_to": units}


def build(fiscal_facts: dict | None, options: list[dict], stated: dict | None) -> tuple[dict | None, list[dict]]:
    """(fiscal_ranges or None, not_modelled entries to append).

    options: [{option_id, is_no_build, it_load_mw}] where it_load_mw is the option's full build-out.
    stated: the card's stated_not_checked block (or None).
    """
    if fiscal_facts is None:
        return None, [not_modelled.entry("fiscal_ranges not computed: no fiscal_facts for this state", "not_observed",
                                         why="D-431 ranges are built from D-430 fiscal_facts (Texas and Kansas first)",
                                         who_can_answer=WHO)]
    units = [u for u in (fiscal_facts.get("taxing_units") or []) if u.get("rate") is not None]
    if not units:
        return None, [not_modelled.entry("fiscal_ranges not computed: taxing-unit rates missing for this county",
                                         "not_observed",
                                         why="D-431 ranges need each taxing unit's observed rate (LR-14)",
                                         who_can_answer=WHO)]
    state = fiscal_facts["state"]
    st = fiscal.reference()["states"][state]
    assess = st["assessment"]
    div = RATE_DIVISOR[assess["rate_unit"]]
    stated = stated or {}
    terms = _stated_terms(stated.get("abatement_terms"), [u["name"] for u in units])
    horizon = terms["years"] if terms else int(params()["horizon_years_default"])
    if terms:
        terms = {**terms, "years": min(terms["years"], horizon)}
    scen_defs = [(f"abated_{int(s * 100)}", {"share": s, "years": horizon, "applies_to": "all"}, SCENARIO_LABEL)
                 for s in (0.0, 0.5, 1.0)]
    if terms:
        scen_defs.append(("stated_terms", terms, "stated by the submitter, not checked by RuralSim"))

    per_option = []
    for o in options:
        if o["is_no_build"]:
            per_option.append({"option_id": o["option_id"], "scenarios": None, "reason": NO_BUILD_REASON})
            continue
        inputs = _inputs(float(o["it_load_mw"]), stated.get("announced_investment_usd"), assess, assess["source"])
        paths = [(c, _taxable_path(c, horizon, assess)) for c in _corners(inputs)]
        lo_c, lo_p = min(paths, key=lambda cp: sum(cp[1]))
        hi_c, hi_p = max(paths, key=lambda cp: sum(cp[1]))
        y1 = [p[0] for _, p in paths]
        scenarios = {}
        for name, sd, label in scen_defs:
            rows = []
            for u in units:
                r = float(u["rate"]) / div
                covered = sd["applies_to"] == "all" or u["name"] in sd["applies_to"]
                share = sd["share"] if covered else 0.0

                def net(path, r=r, share=share, yrs=sd["years"]):
                    return sum(v * r * ((1 - share) if t < yrs else 1.0) for t, v in enumerate(path))

                def gross(path, r=r):
                    return sum(v * r for v in path)

                y1_share = share if sd["years"] >= 1 else 0.0
                rows.append({
                    "name": u["name"], "type": u.get("type"), "rate": u["rate"], "rate_year": u.get("rate_year"),
                    "abated": covered,
                    "revenue_over_horizon_usd": _rng(round(net(lo_p)), round(net(hi_p))),
                    "revenue_year1_usd": _rng(round(min(y1) * r * (1 - y1_share)), round(max(y1) * r * (1 - y1_share))),
                    "abatement_value_over_horizon_usd": _rng(round(gross(lo_p) - net(lo_p)),
                                                             round(gross(hi_p) - net(hi_p))),
                })
            scenarios[name] = {"abatement_share": sd["share"], "abatement_years": sd["years"],
                               "applies_to": sd["applies_to"], "label": label, "by_taxing_unit": rows}
        per_option.append({"option_id": o["option_id"], "it_load_mw": o["it_load_mw"], "inputs": inputs,
                           "end_assumptions": {"basis": "revenue over the horizon", "low": lo_c, "high": hi_c},
                           "scenarios": scenarios})
    out = {
        "grade": "SPECULATIVE", "dollar_figures": "ranges only, no midpoint (D-431)",
        "state": state, "horizon_years": horizon,
        "horizon_basis": "stated abatement term" if terms else "default (params/fiscal_assumed.yaml)",
        "rates_held_at": "current rate_year of each taxing unit, nominal, undiscounted",
        "assessment": {k: assess[k] for k in ("basis", "ratio_real", "ratio_equipment", "equipment_taxable",
                                               "rate_unit", "source")},
        "params_fiscal_sha256": params_sha256(),
        "ends": "extremes over every corner of the assumption box; not sampled quantiles; no seeds",
        "taxing_units_without_rate": [u["name"] for u in (fiscal_facts.get("taxing_units") or [])
                                      if u.get("rate") is None],
        "per_option": per_option,
        "not_estimated": "public-service costs, school-finance and other state offsets, sales-tax revenue, "
                         "and any net fiscal figure",
    }
    return out, []
