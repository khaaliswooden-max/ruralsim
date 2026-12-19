"""ercot_wires: residential exposure in ERCOT's competitive areas, deterministic (D-127).

Why this exists. In Texas's competitive areas the wires company (TDU: Oncor, CenterPoint, AEP
Texas, TNMP, Lubbock) sells no energy. EIA lists it in no Part A sales row, so the seeded rate model
(rate_impact.py) reports it "missing: no Sales_Ult_Cust row" and says nothing for most of the
state's rural population. That model is not changed. This module adds a closed-form, bounded
answer beside it.

Inputs, all observed unless tagged:
  - TDU residential delivery revenue R, MWh E and customers N, and totals (EIA-861 2024,
    Delivery_Companies, Part C);
  - the residential delivery tariff as of 2026-12-01 (PUCT monthly TDU rate reports, with the
    base-rate-case docket: reference/ercot_tdu.yaml);
  - the all-in residential price P that retail electric providers actually billed in Texas, as an
    interval: the 10th to 90th percentile of REP average revenue per kWh, weighted by MWh
    (EIA-861 2024 Sales_Ult_Cust Part D, Texas);
  - the capital recovery factor CRF (assumed interval, params/assumed.yaml, the seeded engine's);
  - the transmission cost rule adopted in PUCT Project 58000 on 2026-12-17, effective 2027-01-06.

Equations, for a capital cost C recovered from TDU T's customers:
  annual revenue requirement     RR = CRF * C
  residential all-in spend       S  = E * 1000 * P                      ($/yr)
  share of RR landing on T       a  = s_T for ERCOT transmission (12CP across ERCOT; s_T is T's
                                       share of ERCOT energy, a stated proxy for its 12CP share)
                                    = 1   for T's own distribution plant
                                    = 0   for direct interconnection costs of a large load
                                          under a 25.194 agreement (25.192(e)(6), by rule)
  residential share within T     r in [min(E/E_tot, R/R_tot), max(...)]  (energy and revenue
                                       shares of T's delivery, both observed, bracket the
                                       class allocation, which is not published in one place)
  residential bill change        d = RR * a * r / S
d is monotone in every input (up in CRF, a, r; down in P), so its bounds are the two corners.
The capital at which d reaches 1% is closed form: C_1% = 0.01 * S / (CRF * a * r).

What is left out, and says so in the record: the large load's own wires payments (its 12CP
billing, at least 85% of contracted peak under 25.193), which would offset part of RR; so d is
gross, an upper bound in that respect. REP energy-price effects of the load are not modelled.
Every output is SPECULATIVE.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import yaml

REF = Path(__file__).resolve().parent / "reference" / "ercot_tdu.yaml"
LABEL = ("deterministic: closed-form bounds over observed EIA-861 2024 delivery data, PUCT tariffs as of "
         "2026-12-01 and assumed capital recovery; SPECULATIVE")
LEFT_OUT = ["the large load's own wires payments (12CP billing, minimum 85% of contracted peak, 16 TAC 25.193), "
            "which offset part of the cost: figures here are gross",
            "the load's effect on wholesale energy prices and so on REP offers",
            "16 TAC 25.194 (who counts as a large load customer) was not read"]


def reference() -> dict:
    return yaml.safe_load(REF.read_text())


def all_in_price(sales, state: str = "TX", q=(0.10, 0.90)) -> dict | None:
    """MWh-weighted percentiles of retail-provider average residential revenue per kWh (Part D)."""
    d = sales[(sales.state == state) & (sales.part == "D") & (sales.residential_mwh > 0)]
    if d.empty:
        return None
    p = (d.residential_revenue_kusd / d.residential_mwh).to_numpy(float)
    w = d.residential_mwh.to_numpy(float)
    o = np.argsort(p)
    p, cw = p[o], np.cumsum(w[o]) / w.sum()
    pick = lambda x: float(p[np.searchsorted(cw, x)])  # noqa: E731
    return {"low": pick(q[0]), "high": pick(q[1]), "mean": float((d.residential_revenue_kusd.sum()) / w.sum()),
            "providers": int(len(d)), "basis": f"EIA-861 2024 Sales_Ult_Cust Part D ({state}): p{int(q[0]*100)}-"
            f"p{int(q[1]*100)} of retail-provider average residential revenue per kWh, MWh-weighted; mean shown "
            "for reference only, beside its bounds"}


def ercot_energy_mwh(sales, delivery) -> float:
    """ERCOT retail energy: bundled sales in BA ERCO (co-ops, municipals) plus TDU deliveries."""
    a = sales[(sales.part == "A") & (sales.ba_code == "ERCO")].total_mwh.sum()
    c = delivery[delivery.ba_code == "ERCO"].total_mwh.sum()
    return float(a + c)


def residential_exposure(row, price: dict, crf: tuple, a: float) -> dict:
    E, R, N = float(row.residential_mwh), float(row.residential_revenue_kusd) * 1000, float(row.residential_customers)
    Et, Rt = float(row.total_mwh), float(row.total_revenue_kusd) * 1000
    shares = sorted([E / Et, R / Rt])
    S = {"low": E * 1000 * price["low"], "high": E * 1000 * price["high"]}
    per_100m = {"low": crf[0] * 1e8 * a * shares[0] / S["high"], "high": crf[1] * 1e8 * a * shares[1] / S["low"]}
    out = {"residential_share_of_cost": {"low": shares[0], "high": shares[1],
                                         "basis": "energy and revenue shares of the TDU's delivery (EIA-861 2024)"},
           "bill_change_pct_per_100m_capital": {k: 100 * v for k, v in per_100m.items()},
           "usd_per_customer_year_per_100m": {"low": crf[0] * 1e8 * a * shares[0] / N,
                                              "high": crf[1] * 1e8 * a * shares[1] / N},
           "capital_for_1pct_bill_change_usd": ({"low": 0.01 * S["low"] / (crf[1] * a * shares[1]),
                                                 "high": 0.01 * S["high"] / (crf[0] * a * shares[0])} if a > 0 else None)}
    return out


def build(fips5: str, territory, sales, delivery, cfg, ref: dict | None = None) -> dict:
    """Per competitive-area TDU listed for the county. Returns a record block."""
    ref = ref or reference()
    if delivery is None:
        return {"label": LABEL, "status": "blocked",
                "reason": "eia861_delivery_companies is not in R2 yet: run \"Mirror EIA delivery companies\" (D-127)"}
    nums = set(territory[territory.county_fips == fips5].utility_number.astype(int))
    tdu = delivery[delivery.utility_number.isin(nums) & (delivery.residential_mwh > 0)]
    if tdu.empty:
        return {"label": LABEL, "status": "not_applicable",
                "reason": "no ERCOT competitive-area wires company is listed for this county (EIA-861 2024)"}
    price = all_in_price(sales)
    if price is None:
        return {"label": LABEL, "status": "indeterminate", "reason": "no Texas retail-provider rows (Part D)"}
    crf = tuple(cfg["rates"]["capital_recovery_factor"])
    ercot = ercot_energy_mwh(sales, delivery)
    tr = ref["transmission_cost_rule"]
    units = []
    for _, row in tdu.sort_values("utility_number").iterrows():
        un = int(row.utility_number)
        r = ref["tdus"].get(un) or {}
        res = r.get("residential")
        s_t = float(row.total_mwh) / ercot
        deliv = float(row.residential_revenue_kusd) / float(row.residential_mwh)
        unit = {
            "utility_number": un, "utility_name": row.utility_name,
            "delivery_2024": {"residential_customers": int(row.residential_customers),
                              "residential_mwh": float(row.residential_mwh),
                              "residential_delivery_usd_per_kwh": deliv,
                              "source": "EIA-861 2024 Delivery_Companies"},
            "tariff_2026_12_01": ({**res, "source": f"PUCT monthly TDU rate report ({r['report']})",
                                   "base_rate_case": r.get("base_rate_case")} if res else
                                  {"status": "not read: not in the PUCT TDU rate reports"}),
            "all_in_1000_kwh_usd": {"low": 1000 * price["low"], "high": 1000 * price["high"]},
            "wires_share_of_all_in": ({"low": res["bill_1000_kwh_usd"] / (1000 * price["high"]),
                                       "high": res["bill_1000_kwh_usd"] / (1000 * price["low"])} if res else None),
            "ercot_energy_share": {"value": s_t, "basis": "stated proxy for the TDU's 12CP share: its 2024 "
                                   "delivered energy over ERCOT retail energy (EIA-861 2024)"},
            "exposure": {
                "ercot_transmission_upgrade": residential_exposure(row, price, crf, s_t),
                "own_distribution_upgrade": residential_exposure(row, price, crf, 1.0),
                "direct_interconnection_large_load": {
                    "bill_change_pct_per_100m_capital": {"low": 0.0, "high": 0.0},
                    "basis": f"by rule from {tr['effective'].split(' ')[0]}: excluded from transmission cost of "
                             "service for a 25.194 standard large load agreement (16 TAC 25.192(e)(6), Project "
                             f"{tr['project']}); before that date, or for a load outside 25.194, not covered"}}}
        units.append(unit)
    return {"label": LABEL, "grade": "SPECULATIVE", "status": "computed",
            "all_in_residential_price_usd_per_kwh": price,
            "capital_recovery_factor": {"low": crf[0], "high": crf[1], "basis": "assumed (params/assumed.yaml)"},
            "transmission_cost_rule": tr,
            "equations": ["RR = CRF * C", "S = E_res * 1000 * P", "d = RR * a * r / S", "C_1% = 0.01 * S / (CRF * a * r)"],
            "left_out": LEFT_OUT, "per_tdu": units}
