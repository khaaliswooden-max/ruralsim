"""Tests for the deterministic physics mode (tools/engines/ai_infra/physics_exact.py, D-126).
Offline: the toy county from test_ai_infra and synthetic weather."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest
import yaml

pytest.importorskip("pandapower", reason="AI-infra engine env not installed: "
                    "pip install -r tools/engines/ai_infra/requirements.txt (separate venv, D-103)")

import pandas as pd  # noqa: E402

from tools.engines.ai_infra import cooling_water, network, physics_exact as px, power_flow  # noqa: E402

HERE = Path(__file__).resolve().parents[1] / "tools" / "engines" / "ai_infra" / "params"
CFG = yaml.safe_load((HERE / "assumed.yaml").read_text())
ACT = json.loads((HERE / "activsg_distributions.json").read_text())
ID = lambda x, y: (x, y)  # noqa: E731

from shapely.geometry import box  # noqa: E402

COUNTY = box(0, 0, 20000, 20000)


def line(coords, kv, oid):
    return {"type": "Feature", "properties": {"power": "line", "voltage": kv, "osm_id": oid},
            "geometry": {"type": "LineString", "coordinates": coords}}


def sub(x, y, kv, oid):
    s = 50
    ring = [[x - s, y - s], [x + s, y - s], [x + s, y + s], [x - s, y + s], [x - s, y - s]]
    return {"type": "Feature", "properties": {"power": "substation", "voltage": kv, "osm_id": oid},
            "geometry": {"type": "LineString", "coordinates": ring}}


def toy():
    """115 kV in from outside, a 115/46 kV substation, a 46 kV line to a 46 kV substation."""
    return [sub(10000, 10000, "115000;46000", 1), sub(15000, 10000, "46000", 2),
            line([[-5000, 10000], [10000, 10000]], "115000", 10),
            line([[10000, 10000], [15000, 10000]], "46000", 11)]


def toy_dist():
    """115 kV in from outside to a 115/12.47 kV distribution substation."""
    return [sub(10000, 10000, "115000;12470", 1), line([[-5000, 10000], [10000, 10000]], "115000", 10)]


@pytest.fixture(scope="module")
def net46():
    return network.build(toy(), ID, COUNTY, CFG["network"])


@pytest.fixture(scope="module")
def g5(net46):
    return px.grid(net46, (16000, 10000), 5.0, 20.0, CFG, ACT, "AL")


def test_grid_corners_bound_the_threshold(g5):
    assert g5["status"] == "computed" and g5["corners_run"] == 8 == len(px.grid_corners(CFG))
    th = [r["threshold_mw"] for r in g5["corners"]]
    assert g5["overload_threshold_mw"]["low"] == min(th) and g5["overload_threshold_mw"]["high"] == max(th)
    low_c = [r["threshold_mw"] for r in g5["corners"] if r["corner"]["headroom"] == "low"]
    high_c = [r["threshold_mw"] for r in g5["corners"] if r["corner"]["headroom"] == "high"]
    assert max(low_c) < min(high_c)          # tight ratings / high background bind first
    assert g5["reading"].startswith("a 5 MW peak overlaps")


def test_threshold_is_bisected_to_one_mw(net46):
    c = px.grid_corners(CFG)[4]
    poi = power_flow.choose_poi(net46, (16000, 10000), "subtransmission", CFG)
    cpeak = 20.0 / c["county_load_factor"]
    cpf, spf = CFG["load"]["county_power_factor"][0], CFG["load"]["facility_power_factor"][0]
    r = px.overload_threshold(net46, (16000, 10000), poi, cpeak, cpf, spf, CFG, ACT, "AL", c, 1.2)
    t = r["threshold_mw"]
    assert r["status"] == "computed" and t is not None
    assert 0 < r["first_fail_mw"] - t <= 1.0          # passes at threshold_mw, fails within 1 MW above it
    lower = max(m for m in px.SCAN_MW if m <= t) if t >= px.SCAN_MW[0] else None
    if lower is not None:   # scanning only up to a passing step finds no overload
        assert px.overload_threshold(net46, (16000, 10000), poi, cpeak, cpf, spf, CFG, ACT, "AL", c, 1.2,
                                     mw_max=lower)["threshold_mw"] is None


def test_grid_reading_three_ways():
    assert "below the overload threshold at every corner" in px._grid_reading(10, 20, 30.0, 90.0, [])
    assert "above the overload threshold at every corner" in px._grid_reading(100, 120, 30.0, 90.0, [])
    assert "overlaps" in px._grid_reading(20, 40, 30.0, 90.0, [])
    assert "overlaps" in px._grid_reading(100, 120, 30.0, None, [{"x": 1}])   # no overload at some corner


def test_grid_draws_nothing_and_leaves_the_seeded_engine_unchanged(net46):
    before = copy.deepcopy(net46.summary)
    a = power_flow.run(net46, (16000, 10000), 20.0, 0.98, 2.0, 0.95, CFG, ACT, "AL", np.random.default_rng(7))
    px.grid(net46, (16000, 10000), (20.0, 30.0), 20.0, CFG, ACT, "AL")
    b = power_flow.run(net46, (16000, 10000), 20.0, 0.98, 2.0, 0.95, CFG, ACT, "AL", np.random.default_rng(7))
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    assert net46.summary == before


def test_new_substation_can_answer_no_yes_and_depends(net46, g5):
    nd = network.build(toy_dist(), ID, COUNTY, CFG["network"])
    small = px.grid(nd, (10500, 10500), 3.0, 5.0, CFG, ACT, "AL")["new_substation"]
    assert small["answer"] == "no"                        # the defect D-211 records: the seeded engine never says no
    mid = px.grid(nd, (10500, 10500), 6.0, 5.0, CFG, ACT, "AL")["new_substation"]
    assert mid["answer"] == "depends"                     # fits the high-headroom corner only
    big = px.grid(net46, (16000, 10000), 1000.0, 20.0, CFG, ACT, "AL")
    assert big["status"] == "indeterminate" and big["new_substation"]["answer"] == "yes"
    assert g5["new_substation"]["answer"] == "depends"    # no distribution transformer mapped: absence is not evidence
    far = px.grid(nd, (30000, 30000), 3.0, 5.0, CFG, ACT, "AL")["new_substation"]
    assert far["answer"] == "depends" and "within" in far["reason"]


def _weather(tw, tdb, days=3653):
    return pd.DataFrame({"t2mwet_c": np.full(days, tw), "t2m_c": np.full(days, tdb)})


W = _weather(20.0, 27.0)
USE = {"ps_wfrto": 5.0}          # Mgal/d county public supply
GAUGE = {"p10_min_cfs": 50.0, "site_no": "x"}


@pytest.mark.parametrize("ct", ["evaporative", "adiabatic_hybrid"])
def test_water_box_envelope_and_seeded_draws_inside(ct):
    r = px.water(W, 20.0, ct, USE, GAUGE, CFG)
    box_ = r["model_box"]["annual_withdrawal_m3"]
    env = r["physical_envelope"]["annual_withdrawal_m3"]
    assert 0 < box_["low"] < box_["high"] <= env["high"]
    assert env["low"] <= box_["low"]
    if ct == "adiabatic_hybrid":
        assert env["low"] == 0.0
    # Every seeded draw falls inside the box (monotone corners bound the sampled engine).
    for s in range(20):
        ann = cooling_water.run(W, 20.0 * CFG["load"]["facility_load_factor"][0], CFG["load"]["pue"][0], ct, None,
                                (None, None), {}, CFG, np.random.default_rng(s))["annual_withdrawal_m3"]
        assert ann <= box_["high"] * 1.0001
    for s in range(20):
        P = np.random.default_rng(s)
        lf = P.uniform(*CFG["load"]["facility_load_factor"])
        pue = P.uniform(*CFG["load"]["pue"])
        ann = cooling_water.run(W, 20.0 * lf, pue, ct, None, (None, None), {}, CFG, P)["annual_withdrawal_m3"]
        assert box_["low"] * 0.9999 <= ann <= box_["high"] * 1.0001


def test_envelope_upper_end_is_the_closed_form():
    r = px.water(W, 20.0, "evaporative", USE, GAUGE, CFG)
    pue, coc = CFG["load"]["pue"][1], CFG["cooling"]["cycles_of_concentration"][0]
    assert r["physical_envelope"]["wue_l_per_it_kwh"]["high"] == pytest.approx(pue * (1 + 1 / (coc - 1)) / 0.681, rel=1e-3)
    assert 3.2 < r["physical_envelope"]["wue_l_per_it_kwh"]["high"] < 3.4


def test_dry_cooling_is_zero_and_below_any_bar():
    r = px.water(W, 20.0, "dry", USE, GAUGE, CFG)
    assert r["model_box"]["annual_withdrawal_m3"] == {"low": 0.0, "high": 0.0}
    assert r["break_even"]["public_supply"]["reading"].startswith("below")


def test_break_even_intensity_and_mw_close_the_loop():
    r = px.water(W, 20.0, "evaporative", USE, GAUGE, CFG)
    be = r["break_even"]["public_supply"]
    lf_lo, lf_hi = CFG["load"]["facility_load_factor"]
    bar_l = 0.10 * 5.0 * cooling_water.M3_PER_MGAL * 365.25 * 1000
    assert be["wue_l_per_it_kwh"]["low"] == pytest.approx(bar_l / (20.0 * lf_hi * 1000 * 8766))
    assert be["wue_l_per_it_kwh"]["high"] == pytest.approx(bar_l / (20.0 * lf_lo * 1000 * 8766))
    # Annual draw is linear in IT MW: at MW* the model box's high end equals the bar.
    mw_star = be["it_mw_at_model_box"]["low"]
    r2 = px.water(W, mw_star, "evaporative", USE, GAUGE, CFG)
    assert r2["model_box"]["annual_withdrawal_m3"]["high"] == pytest.approx(bar_l / 1000, rel=1e-6)
    assert "peak_day_m3_at_bar" in r["break_even"]["source_low_flow_peak_day"]


def test_missing_public_supply_is_indeterminate_not_zero():
    r = px.water(W, 20.0, "evaporative", None, None, CFG)
    assert r["break_even"]["public_supply"]["status"].startswith("indeterminate")
    assert "source_low_flow_peak_day" not in r["break_even"]
