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
