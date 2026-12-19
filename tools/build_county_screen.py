#!/usr/bin/env python3
"""Free Texas county screen data (D-128): one summary file and one file per county for the
168 Texas counties with RUCC 2023 codes 4-9, read from the mirrored public tables.

    PYTHONPATH=. python tools/build_county_screen.py            # writes site/data/screen/
    PYTHONPATH=. python tools/build_county_screen.py --out DIR

Runs in the engine environment (tools/engines/ai_infra/requirements.txt). Every value is a public
fact with its source, or an assumption interval from params/fiscal_assumed.yaml labelled as one.
Nothing here is a result: the page computes bounds from these facts in the browser, with the
same equations as fiscal_exact.py (parity-tested to the cent). No personal data: taxing units,
utilities and agreement registries only; agreement counterparties are not copied at all. No
political column of county_master.csv is read (D-007).
"""
from __future__ import annotations

import argparse, datetime, hashlib, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import yaml  # noqa: E402

from tools.engines.ai_infra import data, ercot_wires, fiscal, fiscal_exact, fiscal_ranges  # noqa: E402

STATE = "TX"
RUCC = (4, 9)
COLS = ["fips5", "state_abbr", "county_name", "rucc_2023", "pop_2020_census", "geography_vintage"]  # D-007: no political columns
OUT = ROOT / "site" / "data" / "screen"


def counties() -> pd.DataFrame:
    m = pd.read_csv(ROOT / "data" / "county_master.csv", dtype={"fips5": str}, usecols=COLS)
    m = m[(m.state_abbr == STATE) & (m.geography_vintage.astype(str) == "2024")
          & m.rucc_2023.between(*RUCC)]
    return m.sort_values("fips5").reset_index(drop=True)


def _num(v):
    return None if v is None or v != v else round(float(v), 6)


def utilities(fips5, terr, sales, ud, sf, delivery):
    out = []
    for un, name in terr[terr.county_fips == fips5][["utility_number", "utility_name"]].drop_duplicates("utility_number").itertuples(index=False):
        un = int(un)
        own = ud[ud.utility_number == un].ownership_type
        own = own.iloc[0] if len(own) else (sf[sf.utility_number == un].ownership.iloc[0] if (sf.utility_number == un).any() else None)
        row = {"num": un, "name": name, "ownership": own}
        s = sales[(sales.utility_number == un) & (sales.state == STATE) & (sales.part == "A")]
        d = delivery[delivery.utility_number == un] if delivery is not None else pd.DataFrame()
        if len(s) and s.residential_mwh.sum() > 0:
            row.update(kind="bundled", residential_usd_per_kwh=_num(s.residential_revenue_kusd.sum() / s.residential_mwh.sum()),
                       source="EIA-861 2024 Sales_Ult_Cust Part A (average revenue per kWh, not a tariff)")
        elif len(d) and d.residential_mwh.sum() > 0:
            row.update(kind="wires_only", residential_delivery_usd_per_kwh=_num(d.residential_revenue_kusd.sum() / d.residential_mwh.sum()),
                       source="EIA-861 2024 Delivery_Companies (delivery only; energy is billed by a retail provider)")
        elif (sf.utility_number == un).any():
            r = sf[sf.utility_number == un].iloc[0]
            row.update(kind="short_form", all_sector_usd_per_kwh=_num(r.avg_rate_all_sectors_usd_per_kwh),
                       source="EIA-861S 2024 (all sectors; small utility)")
        else:
            row.update(kind="no_sales_row", source="EIA-861 2024: listed in the county, no sales row")
        out.append(row)
    return out


def county_record(c, ctx) -> tuple[dict, dict]:
    fips5 = c.fips5
    ff, _ = fiscal.build(fips5, STATE)
    units_all = (ff or {}).get("taxing_units") or []
    units = [u for u in units_all if u.get("rate") is not None]
    site = fiscal_exact.site_rate_interval(units_all) if units_all else None
    items = ((ff or {}).get("local_agreements_found") or {}).get("items") or []
    scheds, pstats = fiscal_exact.precedent_schedules(items)
    by_prog = {p: len({it.get("agreement_id") for it in items if it.get("program") == p}) for p in ("ch312", "ch380_381", "jeti", "ch313")}
    util = utilities(fips5, *ctx["eia"])
    wires = ercot_wires.build(fips5, ctx["eia"][0], ctx["eia"][1], ctx["eia"][4], ctx["cfg"], ctx["ref_ercot"])
    w_out = None
    if wires.get("status") == "computed":
        w_out = {"all_in_usd_per_kwh": {k: wires["all_in_residential_price_usd_per_kwh"][k] for k in ("low", "high")},
                 "crf": [wires["capital_recovery_factor"]["low"], wires["capital_recovery_factor"]["high"]],
                 "rule": {k: wires["transmission_cost_rule"][k] for k in ("project", "adopted", "effective")},
                 "tdus": [{"num": u["utility_number"], "name": u["utility_name"],
                           "bill_1000_kwh_usd": (u["tariff_2026_12_01"].get("bill_1000_kwh_usd")),
                           "docket": ((u["tariff_2026_12_01"].get("base_rate_case") or {}).get("docket")),
                           "per_100m_pct": {k: u["exposure"][k]["bill_change_pct_per_100m_capital"]
                                            for k in ("ercot_transmission_upgrade", "own_distribution_upgrade")}}
                          for u in wires["per_tdu"]],
                 "left_out": wires["left_out"]}
    detail = {
        "fips5": fips5, "name": c.county_name, "rucc_2023": int(c.rucc_2023), "pop_2020": int(c.pop_2020_census),
        "units": [{"name": u["name"], "type": u.get("type"), "rate": _num(u["rate"]), "mo_rate": _num(u.get("mo_rate")),
                   "is_rate": _num(u.get("is_rate"))} for u in units],
        "units_not_rated": [u["name"] for u in units_all if u.get("rate") is None],
        "site_rate": ({k: site[k] for k in ("low", "high", "basis", "low_units", "high_units")} if site else None),
        "agreements": {"by_program": by_prog, "ch312_schedules": [list(s) for s in scheds], "ch312_stats": pstats,
                       "school_limitations": sorted({f'{it["program"]} {it["agreement_id"]}|{it.get("taxing_unit")}'
                                                     for it in items if it.get("program") in ("jeti", "ch313")})},
        "utilities": util, "ercot_wires": w_out,
    }
    summary = {"fips5": fips5, "name": c.county_name, "rucc": int(c.rucc_2023), "pop": int(c.pop_2020_census),
               "units": len(units), "site_lo": site["low"] if site else None, "site_hi": site["high"] if site else None,
               **{k: v for k, v in by_prog.items()}, "utilities": len(util),
               "wires_only": sum(1 for u in util if u["kind"] == "wires_only")}
    return detail, summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    (out / "tx").mkdir(parents=True, exist_ok=True)
    cfg = yaml.safe_load((ROOT / "tools/engines/ai_infra/params/assumed.yaml").read_text())
    eia = (data.eia("eia861_service_territory"), data.eia("eia861_sales_ult_cust"), data.eia("eia861_utility_data"),
           data.eia("eia861_short_form"), data.eia_delivery_companies())
    ctx = {"eia": eia, "cfg": cfg, "ref_ercot": ercot_wires.reference()}
    tx = fiscal.reference()["states"][STATE]
    fparams = fiscal_ranges.params()
    rows = []
    for c in counties().itertuples(index=False):
        d, s = county_record(c, ctx)
        (out / "tx" / f"{c.fips5}.json").write_text(json.dumps(d, separators=(",", ":"), allow_nan=False))
        rows.append(s)
    meta = {
        "state": STATE, "universe": "Texas counties with RUCC 2023 codes 4-9 (USDA ERS)", "counties": len(rows),
        "assessment": tx["assessment"], "jeti": tx.get("jeti"),
        "assumed": {"capex_usd_per_mw_it": fparams["investment"]["capex_usd_per_mw_it"],
                    "real_property_share": fparams["split"]["real_property_share"],
                    "appraisal_real_to_cost": fparams["appraisal"]["real_to_cost"],
                    "appraisal_equipment_to_cost_new": fparams["appraisal"]["equipment_to_cost_new"],
                    "equipment_annual_depreciation": fparams["equipment"]["annual_depreciation"],
                    "equipment_value_floor": fparams["equipment"]["value_floor"],
                    "equipment_refresh_years": fparams["equipment"]["refresh_years"],
                    "horizon_years_default": fparams["horizon_years_default"],
                    "source": "tools/engines/ai_infra/params/fiscal_assumed.yaml",
                    "params_fiscal_sha256": fiscal_ranges.params_sha256()},
        "sources": {
            "taxing_units": "Texas Comptroller, Tax Rates and Levies 2025 (LR-14, D-123)",
            "agreements": "Texas Comptroller registries: Chapter 312, 380/381, 403 (JETI), 313 (D-125)",
            "utilities": "EIA-861 2024 (service territory, sales, short form, delivery companies)",
            "wires": "PUCT TDU rate reports as of 2026-12-01; PUCT Project 58000 order of 2026-12-17 (D-127)",
            "rucc": "USDA ERS Rural-Urban Continuum Codes 2023", "population": "Census 2020"},
        "grade": "SPECULATIVE", "decision": "D-128",
        "built_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    summary = {"meta": meta, "counties": rows}
    (out / "tx.json").write_text(json.dumps(summary, separators=(",", ":"), allow_nan=False))
    h = hashlib.sha256((out / "tx.json").read_bytes()).hexdigest()[:12]
    print(f"{len(rows)} counties -> {out} (summary sha256 {h})")


if __name__ == "__main__":
    main()
