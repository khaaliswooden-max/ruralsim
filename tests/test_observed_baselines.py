"""Observed baselines (stage 2 of the evidence brief): counts are right, gaps stay gaps."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("networkx")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import build_water_violations as W  # noqa: E402
from tools import mirror_eia_reliability as R  # noqa: E402
from tools.harness import engines  # noqa: E402


def viol(*rows):
    return pd.DataFrame(rows, columns=["compl_per_begin_date", "compl_per_end_date", "rtc_date"])


def test_overlapping_violations_count_each_day_once():
    v = viol(("2021-01-01", "2021-01-31", None), ("2021-01-15", "2021-02-10", None))
    assert W.days_by_year(v)[2021] == 41


def test_open_violation_runs_to_return_to_compliance_or_window_end():
    assert W.days_by_year(viol(("2024-12-01", None, "2025-01-10")))== {2021: 0, 2022: 0, 2023: 0, 2024: 31, 2025: 10}
    assert W.days_by_year(viol(("2010-01-01", None, None))) == {2021: 365, 2022: 365, 2023: 365, 2024: 366, 2025: 365}


def test_violation_outside_the_window_adds_nothing():
    assert sum(W.days_by_year(viol(("2019-01-01", "2020-12-31", None))).values()) == 0


def test_household_outside_every_service_area_has_no_value():
    d = json.loads((ROOT / "data/observed/water_20019.json").read_text())
    far = pd.DataFrame({"x": [1e7], "y": [1e7]})
    assert np.isnan(engines.violation_days("20019", far)).all()
    assert d["years"] == [2021, 2022, 2023, 2024, 2025]


def test_thin_indicators_are_reported_not_scored():
    o = pd.DataFrame({"a": [1.0] * 9 + [np.nan], "b": [1.0] * 8 + [np.nan] * 2, "c": [np.nan] * 10})
    out, tags = engines.settle(o, {"a": "observed (x)", "b": "observed (x)", "c": "observed (x)"})
    assert "a" in out and "b" not in out and "b__reported" in out and "c" not in out
    assert tags["c"].startswith("missing") and "not scored" in tags["b"] and "not scored" not in tags["a"]


def eia(**at):
    row = [2025, 7, "Test Co", "KS", "Cooperative"] + ["."] * 23
    for k, v in at.items():
        row[int(k[1:])] = v
    return row


def test_eia_row_prefers_ieee_falls_back_and_never_reads_a_dot():
    r = R.parse(eia(_5=120.0, _8=60.0, _17=999.0, _14=50))
    assert (r["standard"], r["saidi_min_with_med"], r["saidi_min_without_med"]) == ("IEEE", 120.0, 60.0)
    r = R.parse(eia(_17=90.0, _23=50))
    assert (r["standard"], r["saidi_min_with_med"], r["saidi_min_without_med"]) == ("other", 90.0, None)
    assert R.parse(eia()) is None and R.parse(["Data Year"] + [None] * 27) is None


def test_outage_hours_match_the_filed_minutes_and_ambiguity_is_a_gap():
    from tools.harness import households
    rel = pd.read_csv(ROOT / "data/observed/eia861_reliability.csv", dtype={"utility_id": str})
    apco = rel[(rel.utility_id == "733") & (rel.state == "WV")]
    v = engines.outage_hours("54047", households.make_households("54047", n=50))
    assert len(apco) == 5 and np.allclose(v, apco.saidi_min_with_med.mean() / 60)
    # Chautauqua: the co-op and Evergy overlap on the map and the co-op files no reliability data
    assert np.isnan(engines.outage_hours("20019", households.make_households("20019", n=50))).mean() > 0.9


def test_obstetric_and_clinic_filters():
    from tools import build_care_destinations as C
    h = {"PGM_TRMNTN_CD": "00", "PRVDR_CTGRY_SBTYP_CD": "11", "OB_SRVC_CD": "1"}
    assert C.is_obstetric(h)
    for k, v in (("PGM_TRMNTN_CD", "01"), ("PRVDR_CTGRY_SBTYP_CD", "04"), ("OB_SRVC_CD", "2"), ("OB_SRVC_CD", "0"),
                 ("OB_SRVC_CD", "")):
        assert not C.is_obstetric(h | {k: v}), (k, v)
    assert C.is_clinic({"pgm_trmntn_cd": "00 ", "prvdr_type_id": "9"})
    assert not C.is_clinic({"pgm_trmntn_cd": "07", "prvdr_type_id": "9"})


def test_road_field_finds_the_nearest_source_and_fills_long_segments():
    pytest.importorskip("scipy")
    from tools import build_care_destinations as C
    # one straight 10 km road at 60 km/h with vertices only at its ends; a clinic stands at x = 0
    a, b, k = np.array([[0.0, 0.0]]), np.array([[10_000.0, 0.0]]), np.array([60.0])
    xy, t = C.road_field([(a, b, k)], {"primary": np.array([[0.0, 0.0]]), "obstetric": np.empty((0, 2))},
                         (-1, -1, 10_001, 1))
    assert len(xy) > 90 and np.allclose(t["primary"], xy[:, 0] / 1000, atol=0.01)
    assert np.isnan(t["obstetric"]).all()


def test_no_pilot_hospital_is_an_obstetric_destination():
    """All four pilot hospitals report no obstetric care, so every obstetric trip leaves the county."""
    for f in ("01131", "16081", "20019", "54047"):
        d = json.loads((ROOT / f"data/observed/care_{f}.json").read_text())
        assert all(r["city"] not in ("CAMDEN", "DRIGGS", "SEDAN", "WELCH") for r in d["destinations"]
                   if r["kind"] == "obstetric")
        assert not {"street", "phone", "zip"} & set().union(*(r.keys() for r in d["destinations"]))


def bdc(*rows):
    c = ["location_id", "technology", "max_advertised_download_speed", "max_advertised_upload_speed", "low_latency",
         "business_residential_code", "h3_res8_id"]
    return pd.DataFrame(rows, columns=c)


def test_best_offer_ignores_satellite_and_business_only_but_keeps_the_location():
    from tools import build_broadband as B
    b = B.best_offers(bdc(("1", "61", "220", "20", "1", "X", "h"), ("2", "61", "220", "20", "1", "X", "h"),
                          ("2", "10", "25", "3", "1", "R", "h"), ("2", "50", "1000", "1000", "1", "B", "h"),
                          ("3", "71", "100", "20", "0", "X", "h"))).set_index("location_id")
    assert b.loc["1", ["down", "up"]].tolist() == [0, 0]       # satellite only: no land-based offer
    assert b.loc["2", ["down", "up"]].tolist() == [25, 3]      # fiber sold to businesses only does not count
    assert b.loc["3", ["down", "up"]].tolist() == [0, 0]       # high latency does not count


def test_small_hexagons_merge_until_no_count_is_ten_or_less():
    pytest.importorskip("h3")
    import h3
    from tools import build_broadband as B
    a = h3.latlng_to_cell(32.0, -87.3, 8)
    kids = h3.cell_to_children(h3.cell_to_parent(a, 7), 8)
    d = pd.DataFrame([(k, 25.0, 3.0) for k in kids for _ in range(2)] + [(a, 0.0, 0.0)] * 11,
                     columns=["h3_res8_id", "down", "up"])
    m = B.merge_small(d)
    assert a in m and len(m[a]) == 13 and all(len(v) > 10 for v in m.values())
    assert sum(map(len, m.values())) == len(d)


def test_energy_bill_is_the_lead_band_average_and_flat_beyond_the_bands():
    d = pd.read_csv(ROOT / "data/observed/energy_costs_lead.csv", dtype={"fips5": str})
    d = d[d.fips5 == "54047"]
    got = engines.energy_cost("54047", d.income_mean.to_numpy())
    assert np.allclose(got, d.energy_cost_usd_per_year)
    assert engines.energy_cost("54047", np.array([1.0, 1e7])).tolist() == [got[0], got[-1]]
    assert np.isnan(engines.energy_cost("99999", np.array([1.0]))).all()


def test_no_typed_in_number_sets_a_baseline_any_more():
    from tools.harness import provenance as p
    assert not [i for i, v in p.table("20019", n=60).items() if v["status"] == "assumed"]


def test_county_level_cards_do_not_depend_on_the_sample_size():
    """EXP-0007 took the county to be ten times the sample: 686 households gave +16.7%, 2,000 gave +5.7%."""
    people, homes = engines.county_size("01131")
    assert people == 10_600 and 3_000 < homes < 4_500
    small, large = (engines.eng_exp0007_datacenter("01131", pd.DataFrame({"x": range(n)}), {"it_load_mw": 20}, None)
                    for n in (100, 2000))
    assert small == large
