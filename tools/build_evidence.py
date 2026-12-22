#!/usr/bin/env python3
"""The county evidence view's data: every quality-of-life number beside its source, provenance tag and back-test record (D-214).

    python3 tools/build_evidence.py

Values and tags come from the harness itself, never typed by hand. Writes site/data/evidence/county_<fips5>.json for
the scored pilots and site/data/evidence/backtests.json, the record of every channel ever scored.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.harness import provenance  # noqa: E402

OUT = ROOT / "site" / "data" / "evidence"
BLOB = "validation/backtest/"
NAMES = {   # indicator: (plain name, unit, decimals)
    "minutes_to_emergency_care": ("Drive to the county hospital", "min", 0),
    "minutes_to_primary_care": ("Drive to the nearest safety-net clinic", "min", 0),
    "minutes_to_obstetric_care": ("Drive to the nearest hospital that delivers babies", "min", 0),
    "ems_response_minutes_p90": ("Ambulance arrival, starting from the hospital", "min", 0),
    "outage_hours_per_year": ("Hours without power in a year", "h", 1),
    "longest_outage_hours": ("Longest single outage", "h", 0),
    "usable_download_mbps": ("Best advertised download speed", "Mbps", 0),
    "usable_upload_mbps": ("Best advertised upload speed", "Mbps", 0),
    "broadband_cost_share_of_income": ("Broadband cost as a share of income", "%", 1),
    "income_after_essentials": ("Income left after essentials", "$", 0),
    "jobs_reachable_within_45_min": ("Jobs within 45 minutes", "jobs", 0),
    "energy_cost_share_of_income": ("Energy bills as a share of income", "%", 1),
    "days_under_health_based_violation": ("Days a year under a health-based water violation", "days", 0),
    "supply_interruption_hours": ("Hours without running water in a year", "h", 0),
    "minutes_to_grocery": ("Drive to a grocery store", "min", 0),
    "detour_minutes_from_closed_or_posted_bridges": ("Extra drive if poor bridges closed", "min", 1),
    "school_travel_minutes_one_way": ("Drive to the nearest school", "min", 0),
    "household_can_do_remote_learning": ("Homes offered enough internet for remote learning", "% of homes", 0),
    "night_noise_dba_at_dwelling": ("Night noise at home", "dBA", 0),
    "pm25_annual": ("Fine-particle air pollution", "µg/m³", 1),
    "change_in_utility_rates_and_local_taxes": ("Change in rates and local taxes", "%", 0),
}
DOMAINS = {"care_access": "Care", "power_reliability": "Power", "connectivity": "Internet", "economic_security": "Money",
           "water": "Water", "mobility": "Getting around", "education_access": "School", "environment": "Environment",
           "cost_burden": "Rates and taxes"}


def number(ind: str, v) -> dict | None:
    """The middle home and the range that holds the middle 80% of homes. The range is spread between homes, not error."""
    v = v.dropna()
    if not len(v):
        return None
    unit, dec = NAMES[ind][1:]
    if unit == "% of homes":
        return {"value": round(100 * float(v.mean()), dec)}
    k = 100 if unit == "%" and ind.endswith("share_of_income") else 1
    q = [round(k * float(v.quantile(p)), dec) for p in (.5, .1, .9)]
    return {"value": q[0], "low": q[1], "high": q[2]}


def county(fips: str) -> dict:
    from tools.harness import engines, households, run_experiment
    hh = households.make_households(fips, n=2000, seed=0)
    vals, tags = engines.baseline_indicators(fips, run_experiment.get_net(fips), hh)
    rows = []
    for dom, ind in provenance.indicators():
        col = ind if ind in vals else f"{ind}__reported"
        st = provenance.status(tags.get(ind))
        rows.append({"id": ind, "domain": DOMAINS[dom], "name": NAMES[ind][0], "unit": NAMES[ind][1], "status": st,
                     "source": tags.get(ind) or "No public source by place, so the value is left out",
                     "scored": ind in vals, "coverage": round(float(vals[col].notna().mean()), 3) if col in vals else 0,
                     "code": provenance.code_line(ind), "backtest": None,
                     **({"n": number(ind, vals[col])} if st != "missing" and col in vals else {})})
    p = next(r for r in csv.DictReader(open(ROOT / "pilots" / "pilot_counties.csv")) if r["fips5"] == fips)
    return {"fips5": fips, "name": p["county_name"], "state": p["state_abbr"], "built": dt.date.today().isoformat(),
            "world": next((ROOT / "worlds").glob(f"{fips}_*")).name, "homes": 2000, "rows": rows}


def backtests() -> list[dict]:
    r = json.loads((ROOT / BLOB / "cah_v1" / "RESULTS.json").read_text())["channels"]
    note = {"operating_margin": "7% closer than last year's value, but no better than a one-line rule",
            "days_cash_on_hand": "4% further off than last year's value", "swing_days": "1% further off than last year's value",
            "acute_days": "6% closer than last year's value; a fixed 4% yearly decline does as well"}
    name = {"operating_margin": "Hospital operating margin, one year ahead", "days_cash_on_hand": "Hospital days cash on hand, one year ahead",
            "swing_days": "Hospital swing-bed days, one year ahead", "acute_days": "Hospital acute days, one year ahead"}
    v2, h = BLOB + "v2/RESULTS_2026-11-24.md", BLOB + "cah_v1/RESULTS_2026-12-22.md"
    out = [{"channel": "Data-center water use", "verdict": "MISS", "grade": "SPECULATIVE", "note": "2 of 2 sites missed; 4 to 15 times too low at one", "url": v2},
           {"channel": "Electric rates near a data center", "verdict": "MISS", "grade": "SPECULATIVE", "note": "1 of 1 scored site missed", "url": v2}]
    for c in ("operating_margin", "days_cash_on_hand", "swing_days", "acute_days"):
        out.append({"channel": name[c], "verdict": r[c]["verdict"], "grade": "PLAUSIBLE" if r[c]["verdict"] == "PASS" else "SPECULATIVE",
                    "note": note[c], "hospitals": r[c]["hospitals"], "url": h})
    out.append({"channel": "Grid overload near a data center", "verdict": "NO TEST", "grade": "NOT CITABLE",
                "note": "3 of 3 sites passed, but the engine could not have said no, so the pass is no evidence", "url": v2})
    return sorted(out, key=lambda x: ("MISS", "NO TEST", "PASS").index(x["verdict"]))


def main():
    from concurrent.futures import ProcessPoolExecutor
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as ex:
        for f, d in zip(provenance.PILOTS, ex.map(county, provenance.PILOTS)):
            (OUT / f"county_{f}.json").write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n")
    (OUT / "backtests.json").write_text(json.dumps(backtests(), ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
