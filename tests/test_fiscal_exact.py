"""fiscal_exact (D-124): closed-form equations, exact bounds, derivatives and break-even abatement."""
import json
import math

import pytest

pytest.importorskip("yaml")
pytest.importorskip("scipy")

from tools.engines.ai_infra import fiscal, fiscal_exact as fx, fiscal_ranges  # noqa: E402

KS = fiscal.reference()["states"]["KS"]["assessment"]
TX = fiscal.reference()["states"]["TX"]["assessment"]
OPTS = [{"option_id": "no_build", "is_no_build": True, "it_load_mw": 0.0},
        {"option_id": "as_filed", "is_no_build": False, "it_load_mw": 10.0}]


def box(mw=10.0, assess=TX, stated=None):
    return fx.box(fiscal_ranges._inputs(mw, stated, assess, assess["source"]))


def test_kansas_hand_calculation_matches_d118():
    """10 MW, 100 mills: $240,000 to $1,500,000 a year, real property only (equipment exempt)."""
    b = box(assess=KS)
    lo, hi, alo, ahi = fx.bounds(b, 1, KS, 100.0)
    assert round(lo) == 240000 and round(hi) == 1500000
    assert alo["investment_usd"] == 80e6 and alo["real_property_share"] == 0.20 and alo["appraisal_real_to_cost"] == 0.60
    lo10, hi10, _, _ = fx.bounds(b, 10, KS, 100.0)
    assert round(lo10) == 2400000 and round(hi10) == 15000000


def test_texas_year_one_by_hand():
    """Year 1, $0.50 per $100, 10 MW at $8M/MW, 20% real at 0.6, equipment new at 0.7:
    80M x (0.2 x 0.6 + 0.8 x 0.7) x 0.005 = 80M x 0.68 x 0.005 = $272,000."""
    x = {"investment_usd": 80e6, "real_property_share": 0.2, "appraisal_real_to_cost": 0.6,
         "appraisal_equipment_to_cost_new": 0.7, "equipment_annual_depreciation": 0.3,
         "equipment_value_floor": 0.05, "equipment_refresh_years": 4}
    assert fx.net(x, 1, TX, 0.5) == pytest.approx(272000)
    # year 2: equipment at 0.7 of new
    assert fx.net(x, 2, TX, 0.5) - fx.net(x, 1, TX, 0.5) == pytest.approx(80e6 * (0.12 + 0.56 * 0.7) * 0.005)


def test_closed_form_sums_equal_the_year_loop():
    for d in (0.15, 0.3, 0.6):
        for f in (0.05, 0.2, 0.5):
            for n in (4, 5, 7):
                for H in (1, 3, 10, 23):
                    loop = sum(fx.g(t, d, f, n) for t in range(1, H + 1))
                    assert fx.g_sum(H, d, f, n) == pytest.approx(loop, rel=1e-12)
    x = {"investment_usd": 1e8, "real_property_share": 0.3, "appraisal_real_to_cost": 0.8,
         "appraisal_equipment_to_cost_new": 0.85, "equipment_annual_depreciation": 0.22,
         "equipment_value_floor": 0.1, "equipment_refresh_years": 6}
    for alpha, Y in ((0, 0), (0.5, 4), (1.0, 10), (0.3, 15)):
        assert fx.net_closed(x, 10, TX, 0.9, alpha, Y) == pytest.approx(fx.net(x, 10, TX, 0.9, alpha, Y), rel=1e-12)


def test_bounds_equal_fiscal_ranges_and_no_interior_point_beats_them():
    b = box()
    lo, hi, _, _ = fx.bounds(b, 10, TX, 0.5)
    fr, _ = fiscal_ranges.build({"state": "TX", "taxing_units": [{"name": "C", "type": "county", "rate": 0.5}]},
                                OPTS, None)
    u = fr["per_option"][1]["scenarios"]["abated_0"]["by_taxing_unit"][0]["revenue_over_horizon_usd"]
    assert (round(lo), round(hi)) == (u["low"], u["high"])
    omin, omax = fx.verify_by_optimizer(b, 10, TX, 0.5, starts=6)
    assert omin >= lo - 1e-6 * abs(lo) and omax <= hi + 1e-6 * abs(hi)


def test_analytic_gradient_matches_central_differences():
    b = box()
    m = fx.midpoint(b)
    grad = fx.gradient(m, 10, TX, 0.7, alpha=0.4, Y=6)
    for k in fx.CONTINUOUS:
        h = 1e-6 * max(1.0, abs(m[k]))
        up = fx.net({**m, k: m[k] + h}, 10, TX, 0.7, 0.4, 6)
        dn = fx.net({**m, k: m[k] - h}, 10, TX, 0.7, 0.4, 6)
        assert grad[k] == pytest.approx((up - dn) / (2 * h), rel=1e-5, abs=1e-3), k
    a = 0.4
    num = (fx.net(m, 10, TX, 0.7, a + 1e-6, 6) - fx.net(m, 10, TX, 0.7, a - 1e-6, 6)) / 2e-6
    assert grad["abatement_share"] == pytest.approx(num, rel=1e-6)
    assert grad["rate"] == pytest.approx(fx.net(m, 10, TX, 0.7, 0.4, 6) / 0.7)


def test_ranking_puts_investment_first_when_it_is_assumed_and_drops_it_when_stated():
    r = fx.sensitivity(box(), 10, TX, 0.5)
    assert r[0]["input"] == "investment_usd" and r[0]["rank"] == 1
    assert all(r[i]["contribution_usd"] >= r[i + 1]["contribution_usd"] for i in range(len(r) - 1))
    stated = fx.sensitivity(box(stated=1.2e8), 10, TX, 0.5)
    inv = next(x for x in stated if x["input"] == "investment_usd")
    assert inv["contribution_usd"] == 0 and stated[0]["input"] != "investment_usd"


def test_breakeven_abatement_closed_form_matches_root_finding():
    from scipy.optimize import brentq
    x = fx.midpoint(box())
    n0 = fx.net(x, 10, TX, 0.5)
    T = 0.4 * n0
    a = fx.breakeven_alpha(x, 10, TX, 0.5, 10, T)
    root = brentq(lambda al: fx.net(x, 10, TX, 0.5, al, 10) - T, 0, 1, xtol=1e-14)
    assert a == pytest.approx(root, abs=1e-12) and a == pytest.approx(0.6)
    assert fx.breakeven_alpha(x, 10, TX, 0.5, 10, 0.0) == 1.0          # property tax alone never goes negative
    assert fx.breakeven_alpha(x, 10, TX, 0.5, 10, 2 * n0) is None      # no abatement is small enough


def test_breakeven_over_the_box_is_an_interval_that_holds_at_every_corner():
    b = box()
    T = 1.0e6
    be = fx.breakeven_alpha_bounds(b, 10, TX, 0.5, 10, T)
    assert 0 <= be["low"] <= be["high"] <= 1
    for c in fx.corners(b):
        assert fx.net(c, 10, TX, 0.5, be["low"] - 1e-9 if be["low"] > 0 else 0, 10) >= T - 1e-3
        if be["high"] < 1:
            assert fx.net(c, 10, TX, 0.5, min(1, be["high"] + 1e-6), 10) <= T + 1e-3


def test_debt_service_amortization():
    assert fx.debt_service(1_000_000, 0.05, 20) == pytest.approx(80242.59, abs=0.01)
    assert fx.debt_service(1_000_000, 0.0, 20) == 50000


def test_site_rate_interval_one_isd_at_most_one_city_any_specials():
    units = [{"name": "County", "type": "county", "rate": 0.45}, {"name": "A ISD", "type": "school_district", "rate": 1.0},
             {"name": "B ISD", "type": "school_district", "rate": 1.2}, {"name": "Town", "type": "city", "rate": 0.8},
             {"name": "Ville", "type": "city", "rate": 0.4}, {"name": "ESD", "type": "special_district", "rate": 0.03},
             {"name": "PID", "type": "special_district", "rate": None}]
    s = fx.site_rate_interval(units)
    assert s["low"] == pytest.approx(1.45) and s["high"] == pytest.approx(0.45 + 1.2 + 0.8 + 0.03)
    assert s["not_rated"] == ["PID"] and "Ville" not in s["high_units"]


def test_record_block_bounds_only_no_build_null_and_fiscal_ranges_unchanged():
    facts = {"state": "TX", "taxing_units": [{"name": "County", "type": "county", "rate": 0.45},
                                              {"name": "A ISD", "type": "school_district", "rate": 1.0}]}
    before, _ = fiscal_ranges.build(facts, OPTS, None)
    blk = fx.build(facts, OPTS, None, targets={"County": 1.0e6})
    after, _ = fiscal_ranges.build(facts, OPTS, None)
    assert before == after
    assert blk["grade"] == "SPECULATIVE" and blk["per_option"][0]["units"] is None
    u = blk["per_option"][1]["units"][0]
    assert set(u["revenue_over_horizon_usd"]) == {"low", "high"}
    assert u["breakeven_abatement"]["target_provenance"] == "stated"
    assert "equations" in blk and "V_r" in blk["equations"]
    assert fx.build(None, OPTS, None) is None


def test_global_measure_catches_the_floor_the_midpoint_derivative_misses():
    r = {x["input"]: x for x in fx.sensitivity(box(), 10, TX, 0.5)}
    floor = r["equipment_value_floor"]
    assert floor["dN_dx"] == 0                      # the floor never binds at the box midpoint
    assert floor["width_removed_if_known_usd"]["high"] > 0  # it binds at the fast-depreciation, long-cycle corner
    assert all(0 - 1e-6 <= x["width_removed_if_known_usd"]["low"] <= x["width_removed_if_known_usd"]["high"]
               for x in r.values())


def test_precedent_schedules_keep_both_ends_of_a_year6_hole_and_bound_n():
    items = [{"program": "ch312", "agreement_id": "A", "abated_share_by_year": json.dumps([.7, .6, .55, .55, .5, 0, .4, .4, .4, .3])},
             {"program": "ch312", "agreement_id": "B", "abated_share_by_year": json.dumps([.5] * 5 + [0] * 5)},
             {"program": "ch380_381", "agreement_id": "C", "abated_share_by_year": None}]
    sc, st = fx.precedent_schedules(items)
    assert st == {"agreements": 2, "schedules": 3, "year6_holes": 1}
    assert (.7, .6, .55, .55, .5, .5, .4, .4, .4, .3) in sc and (.7, .6, .55, .55, .5, 0.0, .4, .4, .4, .3) in sc
    b = box()
    lo, hi = fx.precedent_bounds(b, 10, TX, 0.5, sc)
    nlo, nhi, _, _ = fx.bounds(b, 10, TX, 0.5)
    assert 0 < lo < nlo and hi < nhi


def test_jeti_limits_only_the_m_and_o_part():
    b = box()
    lo0, hi0 = fx.jeti_bounds(b, 10, TX, 0.75, 0.25, [0.0], 10)
    nlo, nhi, _, _ = fx.bounds(b, 10, TX, 1.0)
    assert (round(lo0), round(hi0)) == (round(nlo), round(nhi))
    lo, hi = fx.jeti_bounds(b, 10, TX, 0.75, 0.25, [0.5, 0.75], 10)
    assert hi == pytest.approx(nhi * (0.75 * 0.5 + 0.25)) and lo == pytest.approx(nlo * (0.75 * 0.25 + 0.25))
