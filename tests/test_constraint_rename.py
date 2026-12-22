"""The worst-off constraint is emitted under its new id with unchanged logic (D-105)."""
import numpy as np
import pandas as pd
import yaml

from tools.harness import constraints


def _check(base, after):
    vals = pd.DataFrame({"minutes_to_emergency_care": np.ones(len(base))})
    return constraints.check_all({"id": "EXP-TEST"}, vals, vals.copy(), np.array(base), np.array(after))


def test_new_id_only_and_logic_unchanged():
    base = np.linspace(0.1, 1.0, 50)
    same = _check(base, base)
    assert "worst_off_decile_not_worse_off" in same and "worst_off_decile_must_gain" not in same
    assert same["worst_off_decile_not_worse_off"]["status"] == "not_tested"   # nothing changed: not a pass (D-140)
    better = base + 0.01
    assert _check(base, better)["worst_off_decile_not_worse_off"]["passed"] is True
    worse = base.copy()
    worse[np.argsort(base)[:5]] -= 0.05                               # lower the bottom tenth
    assert not _check(base, worse)["worst_off_decile_not_worse_off"]["passed"]


def test_spec_records_former_id():
    spec = yaml.safe_load(open("specs/rqli_spec.yaml"))
    c = next(c for c in spec["hard_constraints"] if c["id"] == "worst_off_decile_not_worse_off")
    assert c["former_ids"] == ["worst_off_decile_must_gain"]


def test_site_labels_both_constraint_ids():
    """D-105: the site must label runs made before and after the rename."""
    from tools import build_site
    a = build_site.CONSTRAINT_NAMES["worst_off_decile_must_gain"]
    b = build_site.CONSTRAINT_NAMES["worst_off_decile_not_worse_off"]
    assert a == b == "Worst-off tenth of households is not made worse off"


def test_a_constraint_the_run_could_not_break_is_not_a_pass():
    """D-140: without a rate, water or housing model those three are not tested; with one they can fail."""
    base = np.linspace(0.1, 1.0, 50)
    r = _check(base, base)
    for k in ("protect_lowest_income_quintile", "water_within_recharge", "no_displacement", "no_loss_of_essential_service"):
        assert r[k]["passed"] is None and r[k]["status"] == "not_tested", k
    vals = pd.DataFrame({"minutes_to_emergency_care": np.full(50, 20.0)})
    r = constraints.check_all({"id": "EXP-TEST"}, vals, vals + 5, base, base, extra={"lowest_quintile_rate_change_pct": 3.0})
    assert r["no_loss_of_essential_service"]["passed"] is False
    assert r["protect_lowest_income_quintile"]["passed"] is False
