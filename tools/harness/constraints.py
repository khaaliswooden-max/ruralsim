"""Hard-constraint checks from specs/rqli_spec.yaml. Any violation rejects the
portfolio, whatever its mean score. Political-variable exclusion is enforced upstream
in denylist.py at every data load; here we re-verify the indicator set itself.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import denylist, rqli


def check_all(card: dict, base_vals: pd.DataFrame, int_vals: pd.DataFrame,
              base_scores: np.ndarray, int_scores: np.ndarray,
              extra: dict | None = None) -> dict:
    """Return {constraint_id: {passed, note}}. A constraint nothing in the run could break is not a
    pass: passed is None and status "not_tested" (D-140). `extra` carries intervention-specific
    numbers (e.g. lowest-quintile rate change)."""
    extra = extra or {}
    res = {}

    # no_loss_of_essential_service
    domains = {d["id"]: d for d in rqli.SPEC["domains"]}
    essential = ["care_access", "power_reliability", "water"]
    worst_drop, tested = 0.0, []
    for did in essential:
        d = domains[did]
        b = base_vals.apply(lambda r: rqli.domain_score(d, r.to_dict()), axis=1)
        i = int_vals.apply(lambda r: rqli.domain_score(d, r.to_dict()), axis=1)
        mask = b.notna() & i.notna()
        if mask.any() and not base_vals.equals(int_vals):
            tested.append(did)
            drop = float((b[mask] - i[mask]).max())
            worst_drop = max(worst_drop, drop)
    def untested(note):
        return {"passed": None, "status": "not_tested", "note": note}

    res["no_loss_of_essential_service"] = {
        "passed": bool(worst_drop <= 1e-9),
        "note": f"max per-household essential-domain score drop = {worst_drop:.4f} (domains with data: {', '.join(tested)})",
    } if tested else untested("this card changes no household indicator")

    # protect_lowest_income_quintile
    rate = extra.get("lowest_quintile_rate_change_pct")
    res["protect_lowest_income_quintile"] = untested("no rate model in this card") if rate is None else {
        "passed": bool(rate <= 2.0), "note": f"lowest-quintile rate change {rate:.2f}%"}

    # water_within_recharge
    res["water_within_recharge"] = untested("no withdrawal model in this run (cards adding water load must supply one)")

    # no_displacement
    housing = extra.get("max_housing_cost_share_after")
    res["no_displacement"] = untested("no housing-cost channel in this card") if housing is None else {
        "passed": bool(housing <= 0.30), "note": f"max housing cost share {housing:.3f}"}

    # worst_off_decile_not_worse_off (90% confidence across seeds handled by caller)
    b10 = np.sort(base_scores)[: max(1, len(base_scores) // 10)].mean()
    i10 = np.sort(int_scores)[: max(1, len(int_scores) // 10)].mean()
    res["worst_off_decile_not_worse_off"] = untested("this card changes no household indicator") \
        if base_vals.equals(int_vals) and np.array_equal(base_scores, int_scores) else {
        "passed": bool(i10 >= b10 - 1e-9),
        "note": f"baseline worst-decile {b10:.4f} -> {i10:.4f} (per-seed; 90% CI checked across seeds)",
    }

    # political_variables_excluded: verify no forbidden column leaked into the tables
    denylist.assert_clean_columns(base_vals.columns, context="baseline indicators")
    denylist.assert_clean_columns(int_vals.columns, context="intervention indicators")
    res["political_variables_excluded"] = {
        "passed": True,
        "note": "denylist clean on all indicator tables (files fenced at load time)",
    }
    return res
