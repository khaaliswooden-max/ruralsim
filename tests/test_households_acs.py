"""Household incomes calibrated to ACS quintiles (D-104). Offline: uses the committed ACS copy."""
import pytest
import numpy as np
import pandas as pd

from tools.harness import households as H


def _row(**kw):
    base = {"mean_q1": 8000, "mean_q2": 20000, "mean_q3": 40000, "mean_q4": 65000, "mean_q5": 150000,
            "upper_q1": 13000, "upper_q2": 30000, "upper_q3": 52000, "upper_q4": 85000}
    base.update(kw)
    return pd.Series({**base, **{k + "_moe": 0.0 for k in base}})


def test_quintile_means_and_bands_match_acs_without_moe():
    inc, d = H.acs_incomes(_row(), 50000, np.random.default_rng(0))
    q = np.sort(inc)
    fifths = np.array_split(q, 5)
    for k, part in enumerate(fifths):
        assert abs(part.mean() / [8000, 20000, 40000, 65000, 150000][k] - 1) < 0.03
    assert q[len(q) // 5 - 1] <= 13000 + 1 and q.min() >= 0


def test_moe_draws_are_repaired_to_valid_bands():
    r = _row(mean_q1=12900)              # mean almost at its upper limit
    r["upper_q1_moe"] = 5000.0           # limits may cross when drawn
    for s in range(50):
        lo, u, m = H._draw_acs(r, np.random.default_rng(s))
        assert u == sorted(u)
        assert all(lo[k] < m[k] < u[k] for k in range(4)) and m[4] > u[3]


def test_pilot_uses_acs_and_missing_county_falls_back():
    hh = H.make_households("01131", n=500, seed=0)
    assert hh.attrs["provenance"]["income_model"] == H.MODEL
    assert H.acs_row("99999") is None


def test_d420_tribal_land_masked_from_synthetic_population():
    from tools.harness import households as h
    t, nations = h.tribal_mask("31173")
    if t is None:
        pytest.skip("Thurston world not present locally")
    assert "Winnebago Reservation" in nations
    assert h.tribal_mask("01131") == (None, [])
    assert h.tribal_mask("20019") == (None, [])        # Osage sliver at the state line is not tribal land


@pytest.mark.parametrize("fips", ["01131", "16081", "20019", "54047"])
def test_every_household_stands_inside_its_county(fips):
    """D-135: the building layer covers the bounding box; residents of neighbours are not residents."""
    from shapely import contains_xy
    hh = H.make_households(fips, n=2000, seed=0)
    county = H.county_polygon(fips).buffer(H.EDGE_M + 26)   # a road on the line, then 25 m of jitter
    assert contains_xy(county, hh["x"].to_numpy(), hh["y"].to_numpy()).all()


@pytest.mark.parametrize("fips", ["01131", "16081", "20019", "54047"])
def test_households_follow_census_population(fips):
    """D-136: each neighbourhood draws its share of the county's people."""
    p, w = H._settlement(fips)
    import json
    d = json.loads((H.DATA / "observed" / f"settlement_{fips}.json").read_text())
    pop = np.array(d["people"], float)
    assert pop.min() >= 50      # no count from 1 to 10 is published
    got = np.bincount(np.array(d["points"])[:, 2].astype(int), weights=w, minlength=len(pop))
    assert np.allclose(got, pop) and len(H.make_households(fips, seed=1)) == 2000
