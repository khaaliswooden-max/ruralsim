"""fiscal_ranges (D-431, spec v0.3, D-117): ranges only, no midpoint; ends from the assumption-box corners."""
import pytest

pytest.importorskip("yaml")
pytest.importorskip("pandas")

from tools.engines.ai_infra import fiscal_ranges, not_modelled  # noqa: E402

OPTS = [{"option_id": "no_build", "is_no_build": True, "it_load_mw": 0.0},
        {"option_id": "as_filed", "is_no_build": False, "it_load_mw": 10.0}]


def facts(state, units):
    return {"state": state, "taxing_units": units}


KS_UNITS = [{"name": "County", "type": "county", "rate": 100.0, "rate_year": 2025},
            {"name": "USD 101", "type": "school_district", "rate": 50.0, "rate_year": 2025},
            {"name": "Drainage", "type": "special_district", "rate": None, "rate_year": None}]
TX_UNITS = [{"name": "County", "type": "county", "rate": 0.5, "rate_year": 2025}]


def unit(fr, option, scen, name):
    o = next(o for o in fr["per_option"] if o["option_id"] == option)
    return next(u for u in o["scenarios"][scen]["by_taxing_unit"] if u["name"] == name)


def walk(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield path + "/" + str(k), k, v
            yield from walk(v, path + "/" + str(k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from walk(v, f"{path}[{i}]")


def test_ks_hand_calculation_real_property_only():
    fr, ent = fiscal_ranges.build(facts("KS", KS_UNITS), OPTS, None)
    assert ent == [] and fr["grade"] == "SPECULATIVE" and fr["horizon_years"] == 10
    u = unit(fr, "as_filed", "abated_0", "County")
    # low: 10 MW x $8M x 0.20 real x 0.60 appraisal x 25% assessed x 100 mills = $240,000 a year
    assert u["revenue_year1_usd"] == {"low": 240000, "high": 1500000}
    assert u["revenue_over_horizon_usd"] == {"low": 2400000, "high": 15000000}
    assert u["abatement_value_over_horizon_usd"] == {"low": 0, "high": 0}
    assert fr["taxing_units_without_rate"] == ["Drainage"]


def test_full_abatement_moves_all_revenue_into_the_abatement_value():
    fr, _ = fiscal_ranges.build(facts("KS", KS_UNITS), OPTS, None)
    gross = unit(fr, "as_filed", "abated_0", "USD 101")["revenue_over_horizon_usd"]
    full = unit(fr, "as_filed", "abated_100", "USD 101")
    half = unit(fr, "as_filed", "abated_50", "USD 101")
    assert full["revenue_over_horizon_usd"] == {"low": 0, "high": 0}
    assert full["abatement_value_over_horizon_usd"] == gross
    assert half["revenue_over_horizon_usd"]["high"] == pytest.approx(gross["high"] / 2, abs=1)


def test_no_midpoint_anywhere_and_every_dollar_figure_is_a_low_high_pair():
    fr, _ = fiscal_ranges.build(facts("TX", TX_UNITS), OPTS, None)
    banned = {"p50", "mid", "midpoint", "mean", "median", "average", "total", "point_estimate"}
    for path, k, v in walk(fr):
        assert str(k).lower() not in banned, path
        if str(k).endswith("_usd") and k != "investment_usd":
            assert set(v) == {"low", "high"} and v["low"] <= v["high"], path
    assert fr["dollar_figures"] == "ranges only, no midpoint (D-431)"


def test_no_build_has_no_range_and_says_why():
    fr, _ = fiscal_ranges.build(facts("TX", TX_UNITS), OPTS, None)
    nb = fr["per_option"][0]
    assert nb["scenarios"] is None and "not observed" in nb["reason"]


def test_tx_taxes_equipment_and_ends_name_their_corner():
    fr, _ = fiscal_ranges.build(facts("TX", TX_UNITS), OPTS, None)
    o = fr["per_option"][1]
    lo, hi = o["end_assumptions"]["low"], o["end_assumptions"]["high"]
    assert lo["investment_usd"] == 80e6 and hi["investment_usd"] == 150e6
    assert lo["equipment_annual_depreciation"] == 0.30 and hi["equipment_annual_depreciation"] == 0.15
    u = unit(fr, "as_filed", "abated_0", "County")
    # TX year 1 high: $150M at 100% appraisal (real and new equipment) x $0.50 per $100 = $750,000
    assert u["revenue_year1_usd"]["high"] == 750000
    assert fr["assessment"]["equipment_taxable"] is True and fr["params_fiscal_sha256"]


def test_stated_investment_and_terms_are_used_and_labelled_stated():
    stated = {"announced_investment_usd": 500e6,
              "abatement_terms": {"share": 0.5, "years": 7, "taxing_units": ["County"]}}
    fr, _ = fiscal_ranges.build(facts("KS", KS_UNITS), OPTS, stated)
    o = fr["per_option"][1]
    inv = next(i for i in o["inputs"] if i["name"] == "investment_usd")
    assert inv["provenance"] == "stated" and inv["low"] == inv["high"] == 500e6
    assert fr["horizon_years"] == 7 and fr["horizon_basis"] == "stated abatement term"
    st = o["scenarios"]["stated_terms"]
    assert "not checked" in st["label"]
    assert unit(fr, "as_filed", "stated_terms", "County")["abated"] is True
    school = unit(fr, "as_filed", "stated_terms", "USD 101")
    assert school["abated"] is False and school["abatement_value_over_horizon_usd"] == {"low": 0, "high": 0}


@pytest.mark.parametrize("terms,msg", [
    ({"share": 1.5, "years": 10}, "between 0 and 1"),
    ({"share": 0.5, "years": 0}, "at least 1"),
    ({"share": 0.5, "years": 5, "taxing_units": ["Nowhere"]}, "not in fiscal_facts"),
])
def test_malformed_stated_terms_are_refused_not_patched(terms, msg):
    with pytest.raises(fiscal_ranges.StatedTermsInvalid) as e:
        fiscal_ranges.build(facts("KS", KS_UNITS), OPTS, {"abatement_terms": terms})
    assert msg in str(e.value)


def test_missing_inputs_give_null_and_a_not_modelled_entry():
    fr, ent = fiscal_ranges.build(None, OPTS, None)
    assert fr is None and "no fiscal_facts" in ent[0]["topic"]
    fr, ent = fiscal_ranges.build(facts("KS", None), OPTS, None)
    assert fr is None and "rates missing" in ent[0]["topic"]


def test_core_fiscal_entry_is_narrowed_and_names_both_blocks():
    e = next(e for e in not_modelled.core() if e["topic"].startswith("fiscal impact"))
    assert "net fiscal figure" in e["topic"] and "revenue, incentives" not in e["topic"]
    assert "fiscal_facts" in e["why"] and "fiscal_ranges" in e["why"]
