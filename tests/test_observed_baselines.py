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
