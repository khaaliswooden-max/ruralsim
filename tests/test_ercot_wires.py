"""ERCOT competitive-area wires exposure (D-127) and the EIA delivery-companies mirror."""
import sys
from pathlib import Path

import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from tools.engines.ai_infra import ercot_wires as ew  # noqa: E402

CFG = yaml.safe_load((ROOT / "tools/engines/ai_infra/params/assumed.yaml").read_text())


def frames():
    terr = pd.DataFrame({"county_fips": ["48001", "48001", "48002"], "utility_number": [1, 44372, 2]})
    sales = pd.DataFrame({
        "state": ["TX"] * 4, "part": ["D", "D", "D", "A"], "ba_code": ["ERCO"] * 4,
        "residential_revenue_kusd": [10_000.0, 30_000.0, 20_000.0, 5_000.0],
        "residential_mwh": [100_000.0, 200_000.0, 100_000.0, 40_000.0],     # 0.10, 0.15, 0.20 $/kWh
        "total_mwh": [0, 0, 0, 1_000_000.0]})
    deliv = pd.DataFrame({"utility_number": [44372], "utility_name": ["Oncor Electric Delivery Company LLC"],
                          "ba_code": ["ERCO"], "residential_revenue_kusd": [50_000.0], "residential_mwh": [1_000_000.0],
                          "residential_customers": [80_000.0], "total_revenue_kusd": [100_000.0],
                          "total_mwh": [3_000_000.0]})
    return terr, sales, deliv


def test_all_in_price_is_mwh_weighted_percentiles():
    _, sales, _ = frames()
    p = ew.all_in_price(sales)
    assert p["low"] == pytest.approx(0.10) and p["high"] == pytest.approx(0.20)
    assert p["mean"] == pytest.approx(60_000 / 400_000)


def test_exposure_matches_the_closed_form_at_both_corners():
    terr, sales, deliv = frames()
    out = ew.build("48001", terr, sales, deliv, CFG)
    assert out["status"] == "computed" and out["grade"] == "SPECULATIVE"
    u = out["per_tdu"][0]
    crf = CFG["rates"]["capital_recovery_factor"]
    s_t = 3_000_000 / (1_000_000 + 3_000_000)
    r_lo, r_hi = 1 / 3, 1 / 2                    # energy share 1/3, revenue share 1/2
    S_lo, S_hi = 1e6 * 1000 * 0.10, 1e6 * 1000 * 0.20
    x = u["exposure"]["ercot_transmission_upgrade"]
    assert u["ercot_energy_share"]["value"] == pytest.approx(s_t)
    assert x["bill_change_pct_per_100m_capital"]["low"] == pytest.approx(100 * crf[0] * 1e8 * s_t * r_lo / S_hi)
    assert x["bill_change_pct_per_100m_capital"]["high"] == pytest.approx(100 * crf[1] * 1e8 * s_t * r_hi / S_lo)
    c = x["capital_for_1pct_bill_change_usd"]
    assert c["low"] == pytest.approx(0.01 * S_lo / (crf[1] * s_t * r_hi))
    # Closing the loop: at C_1% (low end) the high-corner bill change is exactly 1%.
    assert crf[1] * c["low"] * s_t * r_hi / S_lo == pytest.approx(0.01)
    d = u["exposure"]["own_distribution_upgrade"]["bill_change_pct_per_100m_capital"]
    assert d["high"] == pytest.approx(x["bill_change_pct_per_100m_capital"]["high"] / s_t)
    assert u["exposure"]["direct_interconnection_large_load"]["bill_change_pct_per_100m_capital"]["high"] == 0.0
    assert u["tariff_2026_12_01"]["base_rate_case"]["docket"] == "58306"


def test_blocked_until_mirrored_and_not_applicable_without_a_tdu():
    terr, sales, deliv = frames()
    assert ew.build("48001", terr, sales, None, CFG)["status"] == "blocked"
    assert ew.build("48002", terr, sales, deliv, CFG)["status"] == "not_applicable"


def test_reference_cites_a_docket_or_says_not_read():
    ref = ew.reference()
    for un, t in ref["tdus"].items():
        assert (t["residential"] and t["base_rate_case"]["docket"]) or (t["residential"] is None and t["report"] is None)
    assert ref["transmission_cost_rule"]["project"] == "58000"


def test_delivery_mirror_reads_the_three_row_header():
    from mirror_eia_delivery import LayoutChanged, read_delivery
    hdr0 = ["Data Year", "Utility Number", "Utility Name", "Part", "Service Type", "Data Type", "State", "Ownership",
            "BA Code", "RESIDENTIAL", None, None, "TOTAL", None, None]
    hdr1 = [None] * 9 + ["Revenues", "Sales", "Customers"] * 2
    hdr2 = [None] * 5 + ["Data Type\nO = Observed\nI = Imputed"] + [None] * 3 + ["Thousand Dollars", "Megawatthours", "Count"] * 2
    hdr0b = [None] * 15
    names = ["Data Year", "Utility Number", "Utility Name", "Part", "Service Type", None, "State", "Ownership", "BA Code"]
    raw = pd.DataFrame([hdr0, hdr1, [n if n else h for n, h in zip(names + [None] * 6, hdr2)],
                        [2024, 44372, "Oncor", "C", "Delivery", "O", "TX", "Investor Owned", "ERCO",
                         2421736.9, 46669589.0, 3477215.0, 4907350.6, 162339107.0, 4010973.0],
                        [None] * 15])
    raw.iloc[0, 9:] = ["RESIDENTIAL", None, None, "TOTAL", None, None]
    d = read_delivery(raw)
    assert len(d) == 1 and d.iloc[0]["utility_number"] == 44372
    assert d.iloc[0]["residential_delivery_usd_per_kwh"] == pytest.approx(2421736.9 / 46669589.0)
    with pytest.raises(LayoutChanged):
        read_delivery(raw.drop(columns=[9, 10, 11]).T.reset_index(drop=True).T)
