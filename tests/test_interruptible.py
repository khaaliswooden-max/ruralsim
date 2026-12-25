"""Interruptible (non-firm) service on proposal cards (D-141, LR-15). Offline: toy networks,
synthetic load shapes, and hand-built EIA-930 rows."""
import copy
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from tools.engines.ai_infra import curtailment as cu

HERE = Path(__file__).resolve().parents[1] / "tools" / "engines" / "ai_infra" / "params"
CFG = yaml.safe_load((HERE / "assumed.yaml").read_text())
FULL = {"curtailable_share_of_peak": 1.0}


# --- card terms ----------------------------------------------------------------------------------

@pytest.mark.parametrize("c,reason", [
    ({"trigger": "whenever"}, "trigger must be one of"),
    ({"surprise": 1}, "not a known term"),
    ({"trigger": "price"}, "required when the trigger is price"),
    ({"trigger": "local_headroom", "price_trigger_usd_per_mwh": 100}, "only when the trigger is price"),
    ({"max_hours_per_year": 9000}, "cannot exceed 8760"),
    ({"max_hours_per_year": -1}, "0 or more"),
    ({"max_event_hours": 0}, "above 0"),
    ({"firm_conversion_year": 2.5}, "whole number"),
    ("all of it", "must be a mapping"),
])
def test_malformed_curtailment_block_is_refused(c, reason):
    assert any(reason in r for r in cu.problems("x", {**FULL, "curtailment": c}))


def test_curtailment_block_needs_a_curtailable_share():
    assert any("above 0" in r for r in cu.problems("x", {"curtailment": {"trigger": "utility_discretion"}}))
    assert any("above 0" in r for r in cu.problems("x", {"curtailable_share_of_peak": 0,
                                                         "curtailment": {"trigger": "utility_discretion"}}))


def test_well_formed_block_passes_and_no_block_is_silent():
    ok = {**FULL, "curtailment": {"trigger": "price", "price_trigger_usd_per_mwh": 100, "max_hours_per_year": 200,
                                  "max_event_hours": 4, "notice_minutes": 10, "firm_conversion_year": 5}}
    assert cu.problems("x", ok) == []
    assert cu.problems("x", {"curtailable_share_of_peak": 0.3}) == []


def test_applies_only_with_a_share_above_zero():
    assert not cu.applies(None) and not cu.applies({}) and not cu.applies({"curtailable_share_of_peak": 0})
    assert cu.applies({"curtailable_share_of_peak": 0.01})


def test_proposal_card_refuses_a_bad_block_and_carries_a_good_one():
    pytest.importorskip("h3")
    from tools.engines.ai_infra import proposal
    c0, _ = proposal.load(Path(__file__).parent / "fixtures" / "PC-2026-0000.yaml")
    c = copy.deepcopy(c0)
    c["options"][1]["large_load_terms"] = {"curtailment": {"trigger": "utility_discretion"}}
    with pytest.raises(proposal.Refused) as e:
        proposal.compile_card(c, "x")
    assert any("above 0" in r for r in e.value.reasons)
    t = {**FULL, "curtailment": {"trigger": "utility_discretion"}}
    c = copy.deepcopy(c0)
    c["options"][1]["large_load_terms"] = t
    e = proposal.compile_card(c, "x")
    oid = c["options"][1]["option_id"]
    assert all(s["large_load_terms"] == t for s in e["scenarios"] if s["option_id"] == oid)


# --- closed-form pieces --------------------------------------------------------------------------

def test_ride_through_is_storage_over_the_cut_at_both_ends():
    r = cu.ride_through(24000, (0.5, 1.0), (6000.0, 6000.0), 0.0, False)
    assert r["hours_at_full_nonfirm_cut"] == {"low": 2.0, "high": 4.0}
    assert "not stated" in r["backup_basis"]
    r = cu.ride_through(1000, (0.5, 1.0), (100.0, 100.0), 150.0, True)
    assert r["hours_at_full_nonfirm_cut"] == {"low": None, "high": None} and "covers the whole" in r["reading"]
    r = cu.ride_through(0, (0.5, 1.0), (100.0, 120.0), 0.0, False)
    assert "no storage" in r["reading"]


def test_cut_needed_pairs_tight_and_loose_corners():
    assert cu.cut_needed((100, 150), (80, 200), False) == {"low": 0.0, "high": 70.0}
    assert cu.cut_needed((300, 400), (80, 200), False) == {"low": 100.0, "high": 320.0}
    assert cu.cut_needed((300, 400), (80, None), True)["low"] == 0.0


def test_coverage_readings():
    assert "no cut" in cu.coverage({"low": 0, "high": 0}, (50, 60), (50, 60), (100, 200), False)
    assert "covers the cut at every corner" in cu.coverage({"low": 0, "high": 40}, (50, 60), (50, 60), (100, 200), False)
    assert "firm share alone" in cu.coverage({"low": 150, "high": 300}, (50, 60), (250, 300), (100, 200), False)
    assert "some corners" in cu.coverage({"low": 0, "high": 80}, (50, 60), (100, 120), (100, 200), False)


def test_load_duration_hours_events_and_ride_through():
    # county peak 100 MW; shape 1.0 for 3 h, 0.5 otherwise; threshold 50 MW; site 120 MW, all non-firm
    shape = np.full(24, 0.5)
    shape[5:8] = 1.0
    shape[15] = 1.0
    r = cu.local_headroom_hours(shape, 100.0, 50.0, 120.0, 120.0, ride_mwh=150.0)
    # at shape 1.0 headroom 50 -> cut 70; at 0.5 headroom 100 -> cut 20 every other hour
    assert r["hours"] == 24 and r["events"] == 1 and r["longest_event_h"] == 24
    assert r["curtailed_mwh"] == pytest.approx(4 * 70 + 20 * 20)
    assert r["events_beyond_ride_through"] == 1
    r = cu.local_headroom_hours(shape, 100.0, 50.0, 90.0, 90.0, ride_mwh=200.0)
    # cut only where shape is 1.0: 40 MW in two events (3 h, 1 h)
    assert (r["hours"], r["events"], r["longest_event_h"]) == (4, 2, 3)
    assert r["events_beyond_ride_through"] == 0
    r = cu.local_headroom_hours(shape, 100.0, 50.0, 90.0, 10.0, ride_mwh=0.0)
    assert r["hours_firm_share_still_over"] == 4 and r["curtailed_mwh"] == pytest.approx(40.0)


def test_load_duration_rejects_an_empty_shape():
    with pytest.raises(ValueError):
        cu.local_headroom_hours([], 1, 1, 1, 1, 0)


def _grid(lo=100.0, hi=300.0, peak=(220.0, 300.0)):
    return {"status": "computed", "site_peak_mw": {"low": peak[0], "high": peak[1]},
            "overload_threshold_mw": {"low": lo, "high": hi, "high_note": None},
            "reading": "full-peak reading",
            "corners": [{"status": "computed", "threshold_mw": lo, "county_peak_mw": 80.0},
                        {"status": "computed", "threshold_mw": hi, "county_peak_mw": 60.0}]}


def test_screen_reports_beside_full_peak_and_never_invents_hours():
    pytest.importorskip("pandapower")
    t = {"curtailable_share_of_peak": 0.5, "curtailment": {"trigger": "utility_discretion"}}
    s = cu.screen(t, {"storage_mwh": 400}, {"mw": None}, _grid(), CFG)
    assert s["status"] == "computed" and s["full_peak_reading"] == "full-peak reading"
    assert s["verdict_screen"].startswith("full_peak")
    assert s["firm_peak_mw"] == {"low": 110.0, "high": 150.0}
    assert "overlaps" in s["firm_planning_reading"]
    assert s["curtailment_hours"]["status"] == "indeterminate"
    assert s["firm_conversion"]["basis"].startswith("assumed") and s["firm_conversion"]["scored"] is False
    # no trigger at all: indeterminate, never a default
    s = cu.screen({"curtailable_share_of_peak": 0.5}, {}, None, _grid(), CFG)
    assert s["curtailment_hours"]["status"] == "indeterminate" and "does not infer" in s["curtailment_hours"]["reason"]
    # stated cap passes through as stated
    s = cu.screen({**t, "curtailment": {"trigger": "utility_discretion", "max_hours_per_year": 100}}, {}, None,
                  _grid(), CFG)
    assert s["curtailment_hours"] == {"status": "stated", "max_hours_per_year": 100, "max_event_hours": None,
                                      "note": s["curtailment_hours"]["note"]}


def test_screen_local_headroom_blocked_then_computed():
    pytest.importorskip("pandapower")
    t = {"curtailable_share_of_peak": 1.0, "curtailment": {"trigger": "local_headroom"}}
    s = cu.screen(t, {"storage_mwh": 600}, None, _grid(), CFG)
    assert s["curtailment_hours"]["status"] == "blocked"
    # tight corner: threshold 250 MW at an 80 MW county peak, site 300 MW. Off-peak (shape 0.2) the
    # headroom is 250 + 64 = 314 MW, so only the six peak hours a day are cut, by 50 MW.
    shape = np.tile(np.r_[np.full(18, 0.2), np.full(6, 1.0)], 365)
    s = cu.screen(t, {"storage_mwh": 600}, None, _grid(lo=250.0), CFG, shape, {"ba_code": "TEST"})
    h = s["curtailment_hours"]
    assert h["status"] == "computed" and h["shape_source"] == {"ba_code": "TEST"}
    assert (h["tight_corner"]["hours"], h["tight_corner"]["events"], h["tight_corner"]["longest_event_h"]) == (
        6 * 365, 365, 6)
    assert h["tight_corner"]["curtailed_mwh"] == pytest.approx(6 * 365 * 50)
    # 600 MWh x 0.5 usable = 300 MWh = 6 h x 50 MW: exactly carried, not beyond
    assert h["tight_corner"]["events_beyond_ride_through"] == 0
    assert h["loose_corner"]["hours"] == 0
    assert s["coverage"] == "the non-firm share covers the cut at every corner"


def test_screen_without_a_threshold_is_indeterminate():
    s = cu.screen(FULL, {}, None, {"status": "blocked", "reason": "x"}, CFG)
    assert s["status"] == "indeterminate" and "blocked" in s["reason"]


def test_storage_is_not_a_peak_credit_in_the_screen():
    pytest.importorskip("pandapower")
    a = cu.screen({"curtailable_share_of_peak": 0.5}, {}, None, _grid(), CFG)
    b = cu.screen({"curtailable_share_of_peak": 0.5}, {"storage_mwh": 10000}, None, _grid(), CFG)
    assert a["firm_peak_mw"] == b["firm_peak_mw"]
    c = cu.screen({"curtailable_share_of_peak": 0.5}, {"firm_mw": 20}, None, _grid(), CFG)
    assert c["net_peak_mw"] == {"low": 200.0, "high": 280.0}


# --- the deterministic grid on a toy network ------------------------------------------------------

def test_screen_on_a_real_threshold_from_the_toy_network():
    pytest.importorskip("pandapower")
    from shapely.geometry import box
    from tools.engines.ai_infra import network, physics_exact as px
    from tests.test_physics_exact import toy
    act = json.loads((HERE / "activsg_distributions.json").read_text())
    net = network.build(toy(), lambda x, y: (x, y), box(0, 0, 20000, 20000), CFG["network"])
    g = px.grid(net, (16000, 10000), (40.0, 60.0), 20.0, CFG, act, "AL")
    s = cu.screen({"curtailable_share_of_peak": 0.75}, {}, None, g, CFG)
    assert s["status"] == "computed"
    assert s["firm_peak_mw"] == {"low": 10.0, "high": 15.0}
    assert s["full_peak_reading"] == g["reading"]
    if g["overload_threshold_mw"]["low"] is not None:
        assert s["cut_needed_at_county_peak_mw"]["high"] == pytest.approx(
            max(60.0 - g["overload_threshold_mw"]["low"], 0.0), abs=0.1)


# --- the seeded firm-planning solve -------------------------------------------------------------

def test_firm_planning_solve_uses_the_full_peak_draws():
    pytest.importorskip("pandapower")
    from shapely.geometry import box
    from tools.engines.ai_infra import network, power_flow
    from tests.test_physics_exact import toy
    act = json.loads((HERE / "activsg_distributions.json").read_text())
    net = network.build(toy(), lambda x, y: (x, y), box(0, 0, 20000, 20000), CFG["network"])
    a = power_flow.run(net, (16000, 10000), 20.0, 0.95, 30.0, 0.95, CFG, act, "AL", np.random.default_rng([1, 0, 4]))
    b = power_flow.run(net, (16000, 10000), 20.0, 0.95, 30.0, 0.95, CFG, act, "AL", np.random.default_rng([1, 0, 4]))
    assert json.dumps(a, default=str, sort_keys=True) == json.dumps(b, default=str, sort_keys=True)
    assert a["background_utilisation"] == power_flow.run(net, (16000, 10000), 5.0, 0.95, 30.0, 0.95, CFG, act, "AL",
                                                         np.random.default_rng([1, 0, 4]))["background_utilisation"]


def test_seeded_summary():
    rows = [{"power_flow": {"status": "computed", "thermal_overloads_n0": 2, "voltage_violations_n0": 0,
                            "required_upgrades": [{"type": "line_new"}]},
             "interruptible": {"firm_peak_mw": 0.0, "power_flow_firm_planning": {
                 "status": "computed", "thermal_overloads_n0": 0, "voltage_violations_n0": 0, "required_upgrades": []}}}
            for _ in range(3)]
    s = cu.summarise_seeded(rows)
    assert s["firm_planning_upgrade_free_share"] == 1.0 and s["full_peak_upgrade_free_share"] == 0.0
    assert s["seeds"] == 3 and s["verdict_screen"].startswith("full_peak")
    assert cu.summarise_seeded([{"power_flow": {}}]) is None


def test_not_modelled_entries_are_valid():
    pytest.importorskip("pandapower")
    from tools.engines.ai_infra import not_modelled
    e = cu.not_modelled_entries(["as_filed"])
    assert len(e) == 3 and all(x["status"] in not_modelled.STATUSES for x in e)


def test_run_proposal_adds_nothing_for_a_firm_card():
    pytest.importorskip("pandapower")
    pytest.importorskip("h3")
    from tools.engines.ai_infra import proposal, run_proposal
    c, _ = proposal.load(Path(__file__).parent / "fixtures" / "PC-2026-0000.yaml")
    e = proposal.compile_card(c, "x")
    assert run_proposal.interruptible_entries(e) == []
    assert all(run_proposal.interruptible_deterministic(e, o["option_id"], {}, [], CFG) is None for o in e["options"])
    c["options"][1]["large_load_terms"] = {"curtailable_share_of_peak": 0.4}
    e = proposal.compile_card(c, "x")
    assert len(run_proposal.interruptible_entries(e)) == 3


# --- LR-15 ---------------------------------------------------------------------------------------

def test_county_ba_picks_the_largest_utility():
    sales = pd.DataFrame({"utility_number": [1, 1, 2], "ba_code": ["AZPS", "AZPS", "SRP"]})
    cands = [{"utility_number": 1, "utility_name": "A", "total_mwh": 10.0},
             {"utility_number": 2, "utility_name": "B", "total_mwh": 50.0}]
    assert cu.county_ba(cands, sales)["ba_code"] == "SRP"
    assert cu.county_ba(cands, pd.DataFrame({"utility_number": [1]})) is None
    assert cu.county_ba(cands, None) is None


def test_ba_shape_normalises_and_refuses_a_short_year():
    h = pd.DataFrame({"ba_code": "X", "utc_hour": pd.date_range("2024-01-01", periods=8784, freq="h", tz="UTC"),
                      "demand_mw": np.r_[np.full(8783, 500.0), np.nan]})
    s, src = cu.ba_shape(h, "X")
    assert s.max() == 1.0 and src["dropped_hours"] == 1 and src["usable_hours"] == 8783
    s, src = cu.ba_shape(h.iloc[:100], "X")
    assert s is None and "300 days" in src["reason"]
    assert cu.ba_shape(None, "X") == (None, None)


def test_mirror_reads_the_balance_layout():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import mirror_eia930 as m
    raw = pd.DataFrame({"Balancing Authority": ["AZPS", "AZPS", "SRP"],
                        "UTC Time at End of Hour": ["01/01/2024 01:00:00 AM", "01/01/2024 02:00:00 AM",
                                                    "01/01/2024 01:00:00 AM"],
                        "Demand (MW)": ["3,512", "3,400", ""],
                        "Demand (MW) (Adjusted)": ["3,520", "", ""]}, dtype=str)
    d = m.read_balance(raw)
    assert list(d.demand_mw[:2]) == [3520.0, 3400.0]
    assert list(d.demand_basis) == ["adjusted", "reported", "missing"]
    with pytest.raises(m.LayoutChanged):
        m.read_balance(raw.drop(columns=["Demand (MW)"]))


def test_interruptible_seed_solves_at_the_firm_share_with_the_same_draws():
    pytest.importorskip("pandapower")
    pytest.importorskip("h3")
    from shapely.geometry import box
    from tools.engines.ai_infra import network, power_flow, run_proposal
    from tests.test_ai_infra import _cand
    from tests.test_physics_exact import toy
    act = json.loads((HERE / "activsg_distributions.json").read_text())
    net = network.build(toy(), lambda x, y: (x, y), box(0, 0, 20000, 20000), CFG["network"])
    sites = {"a": {"xy": (16000, 10000)}}
    row = {"mean_q1": 8000.0, "mean_q1_moe": 1500.0}
    go = lambda share, on: run_proposal.interruptible_seed(  # noqa: E731
        {"option_id": "a"}, {"curtailable_share_of_peak": share}, 40.0, on, CFG["onsite"], 30.0, 0.95, 0.95, 40.0, 1e5,
        0.0, net, sites, _cand(True)[:1], row, CFG, act, "AL", "01001", 0)
    r = go(0.5, {"storage_mwh": 1000})
    assert r["firm_peak_mw"] == 20.0          # storage is not a peak credit here
    ref = power_flow.run(net, (16000, 10000), 20.0, 0.95, 30.0, 0.95, CFG, act, "AL", np.random.default_rng([1001, 0, 4]))
    assert json.dumps(r["power_flow_firm_planning"], default=str, sort_keys=True) == json.dumps(ref, default=str,
                                                                                                sort_keys=True)
    assert set(r["rate_impact_firm_planning"]) == set(run_proposal.rate_impact.ALLOCATIONS)
    r = go(1.0, {})
    assert r["firm_peak_mw"] == 0.0 and r["power_flow_firm_planning"]["required_upgrades"] == []
