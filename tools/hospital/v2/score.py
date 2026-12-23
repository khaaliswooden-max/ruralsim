#!/usr/bin/env python3
"""Score hospital forecasts v2 by the registered rule (validation/backtest/cah_v2/PREREGISTRATION.md section 5).

    python3 tools/hospital/v2/score.py --synthetic   # a bad engine fails, a good one can pass
    python3 tools/hospital/v2/score.py --rehearsal   # past years, each fitted only on the years before it

Input: one row per hospital and target year, with truth, every forecaster, its range, and the group columns.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import pathlib
import sys
from statistics import NormalDist

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from tools.hospital.v2 import data, engine, seal  # noqa: E402

RULE = {"max_ratio": 0.97, "coverage": (0.75, 0.85), "part_coverage": (0.70, 0.90), "min_hospitals": 300,
        "group_min": 30, "group_family_alpha": 0.05, "group_coverage_floor": 0.70}
GROUPS = ("state", "size", "ownership", "past_swings")
Z90 = NormalDist().inv_cdf(.95)


def _held(d, m="engine"):
    return ((d.truth >= d[f"{m}_lo"]) & (d.truth <= d[f"{m}_hi"])).astype(float)


def _interval_score(d, m):
    lo, hi = d[f"{m}_lo"], d[f"{m}_hi"]
    return (hi - lo) + 10 * (lo - d.truth).clip(lower=0) + 10 * (d.truth - hi).clip(lower=0)


def _ratio(ccn, top, bottom) -> tuple[float, float]:
    """A ratio of totals and its standard error, clustered by hospital: two years of one hospital are not two witnesses."""
    i = pd.factorize(ccn)[0]
    a, b = np.bincount(i, np.asarray(top, float)), np.bincount(i, np.asarray(bottom, float))
    r, m = a.sum() / b.sum(), len(a)
    return float(r), float(np.sqrt(m / (m - 1) * ((a - r * b) ** 2).sum()) / b.sum())


def _against(d, rules) -> dict:
    e, out = (d.truth - d.engine).abs(), {}
    for m in rules:
        r, se = _ratio(d.ccn, e, (d.truth - d[m]).abs())
        out[m] = {"ratio": r, "ci90": [r - Z90 * se, r + Z90 * se], "range_score_ratio": float(_interval_score(d, "engine").sum() / _interval_score(d, m).sum())}
    return out


def _centred(d, rules):
    """The same frame with each forecaster's shared yearly error taken out, so guessing the national drift earns nothing."""
    d = d.copy()
    for m in ("engine", *rules):
        d[m] += (d.truth - d[m]).groupby(d.target_year).transform("median")
    return d


def _drift(d, rules) -> dict:
    return {int(y): {m: float((g.truth - g[m]).median()) for m in ("engine", *rules)} for y, g in d.groupby("target_year")}


def _beside(d) -> dict | None:
    """v1's margin engine is a fitted model, not a rule anyone could write down. It is reported beside v2 and decides nothing."""
    return _against(d, ("v1",))["v1"] if "v1" in d and d.v1.notna().all() else None


def year_tests(d: pd.DataFrame, rules, rule: dict = RULE) -> dict:
    """The tests one year alone can fail. Failing one at the first look is final; passing them all proves nothing yet."""
    lo, hi = rule["part_coverage"]
    return {"beats_every_rule_this_year": all(v["ratio"] < 1 for v in _against(d, rules).values()),
            "range_honest_this_year": bool(lo <= _held(d).mean() <= hi)}


def first_look(d: pd.DataFrame, rules, rule: dict = RULE) -> dict:
    if d.ccn.nunique() < rule["min_hospitals"]:
        return {"verdict": "NOT SCORED", "hospitals": int(d.ccn.nunique())}
    t = year_tests(d, rules, rule)
    return {"verdict": "OPEN" if all(t.values()) else "MISS", "tests": t, "hospitals": int(d.ccn.nunique()),
            "mae": {m: float((d.truth - d[m]).abs().mean()) for m in ("engine", *rules)},
            "against": _against(d, rules), "median_error_by_year": _drift(d, rules), "beside_v1_not_a_test": _beside(d), "coverage": float(_held(d).mean()), "groups": group_table(d, rule)}


def score(d: pd.DataFrame, rules, rule: dict = RULE) -> dict:
    """`rules` with a state rule is the margin channel, which must also win with every shared yearly error removed."""
    years = {int(y): g for y, g in d.groupby("target_year")}
    if len(years) != 2 or min(g.ccn.nunique() for g in years.values()) < rule["min_hospitals"]:
        return {"verdict": "NOT SCORED", "years": sorted(years)}
    A, each = _against(d, rules), {y: year_tests(g, rules, rule) for y, g in years.items()}
    swings = {k: float(_held(g).mean()) for k, g in d.groupby("past_swings") if k != "unknown"}
    (lo, hi), (plo, phi), cover = rule["coverage"], rule["part_coverage"], float(_held(d).mean())
    groups = group_table(d, rule)
    tests = {"beats_last_by_3pct": A["last"]["ratio"] <= rule["max_ratio"],
             "beats_every_rule_beyond_chance": all(v["ci90"][1] < 1 for v in A.values()),
             "beats_every_rule_each_year": all(t["beats_every_rule_this_year"] for t in each.values()),
             "coverage_in_band": lo <= cover <= hi,
             "coverage_holds_each_year": all(t["range_honest_this_year"] for t in each.values()),
             "coverage_holds_for_steady_and_volatile": len(swings) == 2 and all(plo <= v <= phi for v in swings.values()),
             "range_beats_every_rule": all(v["range_score_ratio"] < 1 for v in A.values()),
             **({"beats_every_rule_without_shared_drift": all(v["ci90"][1] < 1 for v in _against(_centred(d, rules), rules).values())} if "state_rule" in rules else {}),
             "no_failing_group": not any(g["verdict"] == "FAILS" for g in groups)}
    return {"verdict": "PASS" if all(tests.values()) else "MISS", "tests": {k: bool(v) for k, v in tests.items()},
            "hospitals": int(d.ccn.nunique()), "rows": len(d), "mae": {m: float((d.truth - d[m]).abs().mean()) for m in ("engine", *rules)},
            "against": A, "against_without_shared_drift": _against(_centred(d, rules), rules), "median_error_by_year": _drift(d, rules), "beside_v1_not_a_test": _beside(d), "ratio_by_year": {y: {m: v["ratio"] for m, v in _against(g, rules).items()} for y, g in years.items()},
            "coverage": cover, "coverage_by_year": {y: float(_held(g).mean()) for y, g in years.items()}, "coverage_by_past_swings": swings,
            "groups": groups}


def group_table(d: pd.DataFrame, rule: dict = RULE) -> list[dict]:
    """A group fails when the engine is worse than last year's value there, or covers under 70%, beyond chance for the family."""
    big, out = [], []
    for col in GROUPS:
        for name, g in d.groupby(col):
            row = {"by": col, "group": str(name), "hospitals": int(g.ccn.nunique())}
            big.append((row, g)) if row["hospitals"] >= rule["group_min"] else out.append({**row, "verdict": "CANNOT TELL"})
    z = NormalDist().inv_cdf(1 - rule["group_family_alpha"] / max(2 * len(big), 1))
    for row, g in big:
        r, se = _ratio(g.ccn, (g.truth - g.engine).abs(), (g.truth - g["last"]).abs())
        c, sc = _ratio(g.ccn, _held(g), pd.Series(1.0, g.index))
        bad = r - z * se > 1 or c + z * sc < rule["group_coverage_floor"]
        out.append({**row, "ratio": r, "coverage": c, "verdict": "FAILS" if bad else "HOLDS" if r < 1 else "WORSE, WITHIN CHANCE"})
    return sorted(out, key=lambda r: (r["verdict"] != "FAILS", -(r.get("ratio") or 0)))


# --- synthetic hospitals: outcomes with a known answer, no real one used ---------------------------

KINDS = ("good", "small_edge", "rule_plus_lucky_drift", "copies_last", "copies_half_rule", "too_high_5", "ranges_half_width", "ranges_4x", "ranges_cancel_across_years",
         "ranges_wrong_for_volatile", "one_state_9_off", "wrong_way_small_government", "good_in_one_year_only", "good_but_6_point_shock")


def synthetic(kind: str, seed: int, n: int = 1300) -> pd.DataFrame:
    r = np.random.default_rng(seed)
    state = r.choice([f"S{i:02d}" for i in range(20)], n, p=np.r_[np.full(10, .075), np.full(10, .025)])
    size, own = r.choice(["small", "middle", "large"], n), r.choice(["nonprofit", "government", "for_profit"], n, p=[.56, .40, .04])
    vol, level, rows = np.exp(r.normal(0, .5, n)), r.normal(0, 8, n), []
    shock = lambda s=4.0: vol * r.standard_t(4, n) * s
    mean5, last = level + shock(4 / np.sqrt(5)), level + shock()
    for y in seal.TARGETS:
        signal = r.normal(0, 3.0, n)  # what peers, money and balance sheets show and history does not
        half = .5 * last + .5 * mean5
        centre = half + signal
        truth, width = centre + shock(), 1.533 * 4 * vol
        eng = {"small_edge": half + .06 * signal, "rule_plus_lucky_drift": half + 1.5, "copies_last": last, "copies_half_rule": half,
               "too_high_5": centre + 5, "one_state_9_off": centre + 9 * (state == "S03"),
               "wrong_way_small_government": np.where((size == "small") & (own == "government"), last - 1.2 * (centre - last), centre),
               "good_in_one_year_only": centre if y == seal.TARGETS[0] else half - .5 * signal}.get(kind, centre)
        w = width * {"ranges_half_width": .5, "ranges_4x": 4, "ranges_cancel_across_years": .68 if y == seal.TARGETS[0] else 1.7,
                     "small_edge": 1.2, "copies_half_rule": 1.2, "rule_plus_lucky_drift": 1.2, "copies_last": 1.4}.get(kind, 1)  # honest ranges, so only the forecast is at fault
        if kind == "ranges_wrong_for_volatile":
            w = width * np.where(vol > np.median(vol), .68, 1.6)
        if kind == "rule_plus_lucky_drift":
            truth = truth + 1.5  # every hospital rises, as in 2023 and 2024
        if kind == "good_but_6_point_shock" and y == seal.TARGETS[0]:
            truth = truth + 6
        d = {"ccn": np.arange(n), "target_year": y, "truth": truth, "engine": eng, "engine_lo": eng - w, "engine_hi": eng + w,
             "state": state, "size": size, "ownership": own, "past_swings": np.where(vol > np.median(vol), "larger half", "smaller half")}
        for m, v in {"last": last, "half": half, "state_rule": .9 * half + .1 * pd.Series(last).groupby(state).transform("median").to_numpy(), "v1": .55 * last + .45 * mean5}.items():
            d |= {m: v, f"{m}_lo": v - 1.2 * width, f"{m}_hi": v + 1.2 * width}
        rows.append(pd.DataFrame(d)); last = truth
    return pd.concat(rows, ignore_index=True)


def _trial(a):
    d = synthetic(*a); rules = engine.RULES["operating_margin"]
    return score(d, rules), first_look(d[d.target_year == seal.TARGETS[0]], rules)["verdict"]


def synthetic_report(trials: int = 200) -> list[dict]:
    out = []
    with cf.ProcessPoolExecutor() as ex:
        for k in KINDS:
            res = list(ex.map(_trial, [(k, 2000 + i) for i in range(trials)], chunksize=10))
            why = pd.DataFrame([r["tests"] for r, _ in res])
            out.append({"engine": k, "pass_rate": float(np.mean([r["verdict"] == "PASS" for r, _ in res])),
                        "missed_at_first_look": float(np.mean([v == "MISS" for _, v in res])),
                        "fails_by": {c: round(float(1 - why[c].mean()), 3) for c in why if why[c].mean() < 1}})
    return out


# --- rehearsal on spent years ----------------------------------------------------------------------

def with_truth(d: pd.DataFrame, truth: pd.Series) -> pd.DataFrame:
    """Outcomes beside forecasts that already exist. A hospital with no outcome is not scored."""
    return d.assign(truth=d.ccn.map(truth)).dropna(subset=["truth"])


def _rehearse(t: int) -> dict:
    """Forecast year t with parameters fitted only on earlier years."""
    W = engine.matrices(data.channels(data.load()))
    P = engine.fit(W, range(2013, t), [u for u in range(max(2015, t - 8), t) if u not in engine.PANDEMIC])
    return {ch: with_truth(engine.locked_table(W, P, t - 1).query("channel == @ch"), W[ch][t]) for ch in engine.CHANNELS}


def rehearsal(years=range(2018, 2025)) -> dict:
    with cf.ProcessPoolExecutor() as ex:
        F = dict(zip(years, ex.map(_rehearse, years)))
    out = {}
    for ch, rules in engine.RULES.items():
        o = out[ch] = {"by_year": {}, "by_pair_of_years": {}}
        for t in years:
            f = first_look(F[t][ch], rules)
            o["by_year"][t] = {"hospitals": f["hospitals"], "mae": {k: round(v, 2) for k, v in f["mae"].items()}, "ratio": {m: round(v["ratio"], 3) for m, v in f["against"].items()},
                               "to_v1": f["beside_v1_not_a_test"] and round(f["beside_v1_not_a_test"]["ratio"], 3), "coverage": round(f["coverage"], 3), "first_look": f["verdict"]}
            if t + 1 in F:
                q = score(pd.concat([F[t][ch], F[t + 1][ch]]), rules)
                o["by_pair_of_years"][f"{t}-{t + 1}"] = {
                    "verdict": q["verdict"], "ratio": {m: [round(v["ratio"], 3), round(v["ci90"][1], 3)] for m, v in q["against"].items()},
                    "ratio_without_shared_drift": {m: [round(v["ratio"], 3), round(v["ci90"][1], 3)] for m, v in q["against_without_shared_drift"].items()},
                    "coverage": round(q["coverage"], 3), "misses_on": [k for k, v in q["tests"].items() if not v],
                    "failing_groups": [f'{g["by"]}={g["group"]}' for g in q["groups"] if g["verdict"] == "FAILS"]}
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--synthetic", action="store_true"); ap.add_argument("--rehearsal", action="store_true")
    a = ap.parse_args(); out = {}
    if a.synthetic:
        out["synthetic"] = synthetic_report()
    if a.rehearsal:
        out["rehearsal"] = rehearsal()
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
