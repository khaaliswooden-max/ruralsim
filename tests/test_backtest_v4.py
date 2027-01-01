"""Back-test v4 runner and scorer (D-233), on made-up weather only: no engine output for a v4 site."""
import hashlib

import numpy as np
import pytest
import yaml

pd = pytest.importorskip("pandas")
try:
    from tools.engines.ai_infra import gate
    from validation.backtest.v4.tools import run_v4 as v4
except ImportError as e:
    pytest.skip(f"engine environment only: {e}", allow_module_level=True)

CFG = yaml.safe_load((v4.ROOT / "tools/engines/ai_infra/params/assumed.yaml").read_text())
REG = yaml.safe_load((v4.HERE / "sites.yaml").read_text())


def test_heat_is_the_reported_electricity():
    hot = pd.DataFrame({"t2m_c": np.full(1461, 40.0), "t2mwet_c": np.full(1461, 20.0)})   # sprays every day
    lo, hi = v4.interval(hot, 100_000, "adiabatic_hybrid", CFG)
    kwh = 100_000 * 1000
    assert lo == pytest.approx(kwh * 0.2 / 0.681 / 1000 * 1.2, rel=1e-6)
    assert hi == pytest.approx(kwh * 0.5 / 0.681 / 1000 * 1.5, rel=1e-6)
    assert hi / lo == pytest.approx(3.125)
    assert CFG["load"]["pue"] == [1.1, 1.5]                         # the shared parameters are not edited


def test_score_year():
    assert v4.score_year(5, 4, 9, 6)["verdict"] == "PASS"
    assert v4.score_year(3, 4, 9, 6)["verdict"] == "MISS, engine too high"
    assert v4.score_year(10, 4, 9, 6)["verdict"] == "MISS, engine too low"
    assert v4.score_year(5, 4, 9, 6)["rule_m3"] == [4, 9]
    assert v4.score_year(5, 0, 9, 600)["rule_right"]                # an interval from zero earns no credit


def sites(passes, rule_right=0):
    """Six sites; `passes` lists the years each gets right out of 5."""
    return [{"cooling_wording": "explicit" if i < 3 else "outside_air",
             "years": [{"verdict": "PASS" if j < n else "MISS, engine too low", "rule_right": j < rule_right}
                       for j in range(5)]} for i, n in enumerate(passes)]


@pytest.mark.parametrize("passes, rule, want", [
    ([5, 5, 5, 5, 5, 5], 0, "PASS"), ([4, 4, 4, 4, 4, 0], 0, "PASS"), ([3, 4, 4, 4, 4, 4], 0, "PASS"),
    ([4, 4, 4, 4, 3, 3], 0, "MISS"), ([3, 3, 5, 5, 5, 5], 0, "MISS"), ([5, 5, 5, 5, 5, 5], 5, "MISS")])
def test_grade(passes, rule, want):
    assert v4.grade(sites(passes, rule))["verdict"] == want


def test_registration_is_consistent():
    assert sum(len(s["years"]) for s in REG["scored_sites"]) == 28
    assert sum(s["cooling_wording"] == "explicit" for s in REG["scored_sites"]) == 3
    if not v4.RESULTS.exists():                                     # after the run the engine may move on
        for f, h in REG["frozen"].items():
            assert hashlib.sha256((v4.ROOT / f).read_bytes()).hexdigest() == h, f
    r = v4.simple_rule_ratio(yaml.safe_load((v4.HERE.parent / "v2" / "sites.yaml").read_text()))
    assert r > 0


def test_ordinary_runs_are_refused_on_all_ten_counties():
    for s in REG["scored_sites"] + REG["not_selected"]:
        with pytest.raises(gate.Refused):
            gate.check(s["fips5"], None, lambda y: True)


def test_never_rerun(monkeypatch, tmp_path):
    done = tmp_path / "RESULTS.json"
    done.write_text("{}")
    monkeypatch.setattr(v4, "RESULTS", done)
    with pytest.raises(v4.Refused, match="already run"):
        v4.preflight(REG)
