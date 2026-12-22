#!/usr/bin/env python3
"""Score hospital forecasts by the registered rule (validation/backtest/cah_v1/PREREGISTRATION.md §6).

    python3 tools/hospital/score.py --synthetic   # show that a bad engine fails and a good one can pass
    python3 tools/hospital/score.py --development # leave-one-year-out rehearsal on development hospitals
    python3 tools/hospital/score.py --sensitivity # how large an error the rule can see

Input: one row per hospital and target year with truth, engine, naive, both intervals and the group columns.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from tools.hospital import engine, panel, seal  # noqa: E402

RULE = {"level": 0.80, "max_ratio": 0.97, "coverage": (0.75, 0.85), "part_coverage": (0.70, 0.90), "years": 2,
        "min_hospitals": 300, "group_min": 30, "group_family_alpha": 0.05, "group_coverage_floor": 0.70}
GROUPS = ("state", "size", "ownership", "hospital_seen", "past_swings")


def interval_score(t, lo, hi, a=1 - RULE["level"]):
    return (hi - lo) + 2 / a * np.maximum(lo - t, 0) + 2 / a * np.maximum(t - hi, 0)


def _sums(d: pd.DataFrame) -> tuple[pd.Index, np.ndarray]:
    """Per hospital: n, |error| engine, |error| naive, covered, interval score engine, interval score naive, |error| one-line rule."""
    s = pd.DataFrame({"n": 1.0, "e": (d.truth - d.engine).abs(), "b": (d.truth - d.naive).abs(),
                      "c": ((d.truth >= d.engine_lo) & (d.truth <= d.engine_hi)).astype(float),
                      "ie": interval_score(d.truth, d.engine_lo, d.engine_hi), "ib": interval_score(d.truth, d.naive_lo, d.naive_hi),
                      "s": (d.truth - d.simple).abs()})
    g = s.groupby(d.ccn).sum()
    return g.index, g.to_numpy()


def _ratio(S: np.ndarray, top: int, bottom: int) -> tuple[float, float]:
    """A ratio of totals and its standard error, clustered by hospital: two years of one hospital are not two witnesses."""
    r, m = S[:, top].sum() / S[:, bottom].sum(), len(S)
    return r, float(np.sqrt(m / (m - 1) * ((S[:, top] - r * S[:, bottom]) ** 2).sum()) / S[:, bottom].sum())


def score(d: pd.DataFrame, rule: dict = RULE) -> dict:
    _, S = _sums(d)
    n, e, b, c, ie, ib, s = S.sum(0)
    if d.target_year.nunique() != rule["years"] or len(S) < rule["min_hospitals"]:
        return {"verdict": "NOT SCORED", "hospitals": len(S)}
    _, se = _ratio(S, 1, 2)
    ci = [e / b - _z(.95) * se, e / b + _z(.95) * se]
    lo, hi = rule["coverage"]
    years = {int(y): float((g.truth - g.engine).abs().mean() / (g.truth - g.naive).abs().mean()) for y, g in d.groupby("target_year")}
    cover = {int(y): float(((g.truth >= g.engine_lo) & (g.truth <= g.engine_hi)).mean()) for y, g in d.groupby("target_year")}
    ylo, yhi = rule["part_coverage"]
    swings = {k: float(((g.truth >= g.engine_lo) & (g.truth <= g.engine_hi)).mean())
              for k, g in d.groupby("past_swings") if k in ("larger half", "smaller half")}
    vs_simple, se_s = _ratio(S, 1, 6)
    held = d[d.hospital_seen == "held_out"]
    held_ratio = float((held.truth - held.engine).abs().mean() / (held.truth - held.naive).abs().mean()) if len(held) else None
    tests = {"beats_naive_by_3pct": e / b <= rule["max_ratio"], "beats_naive_beyond_chance": ci[1] < 1,
             "beats_naive_in_every_year": max(years.values()) < 1,
             "beats_naive_on_held_out_hospitals": held_ratio is not None and held_ratio < 1,
             "beats_one_line_rule": vs_simple + _z(.95) * se_s < 1,  # beyond chance: a tie must not pass half the time
             "coverage_in_band": lo <= c / n <= hi, "coverage_holds_each_year": all(ylo <= v <= yhi for v in cover.values()),
             "coverage_holds_for_steady_and_volatile": len(swings) == 2 and all(ylo <= v <= yhi for v in swings.values()),
             "interval_score_beats_naive": ie / ib < 1}
    groups = group_table(d, rule)
    tests["no_failing_group"] = not any(g["verdict"] == "FAILS" for g in groups)
    return {"verdict": "PASS" if all(tests.values()) else "MISS", "tests": {k: bool(v) for k, v in tests.items()},
            "hospitals": len(S), "rows": int(n), "mae_engine": e / n, "mae_naive": b / n, "ratio": e / b,
            "ratio_ci90": ci, "ratio_by_year": years,
            "ratio_held_out_hospitals": held_ratio, "ratio_to_one_line_rule": vs_simple,
            "ratio_to_one_line_rule_ci90": [vs_simple - _z(.95) * se_s, vs_simple + _z(.95) * se_s], "coverage": c / n, "coverage_by_year": cover, "coverage_by_past_swings": swings,
            "interval_score_ratio": ie / ib, "groups": groups}


def group_table(d: pd.DataFrame, rule: dict = RULE) -> list[dict]:
    """A group fails when the engine is worse than naive there, or covers under 70%, beyond chance for the family."""
    big, out = [], []
    for col in GROUPS:
        for name, g in d.groupby(col):
            _, S = _sums(g)
            row = {"by": col, "group": str(name), "hospitals": len(S)}
            if len(S) < rule["group_min"]:
                out.append({**row, "verdict": "CANNOT TELL"})
            else:
                big.append((row, S))
    for row, S in big:
        (ratio, se_r), (cover, se_c) = _ratio(S, 1, 2), _ratio(S, 3, 0)
        z = _z(1 - rule["group_family_alpha"] / (2 * len(big)))  # two tests per group
        worse, under = ratio - z * se_r > 1, cover + z * se_c < rule["group_coverage_floor"]
        out.append({**row, "ratio": ratio, "coverage": cover, "verdict": "FAILS" if worse or under else "HOLDS" if ratio < 1 else "WORSE, WITHIN CHANCE"})
    return sorted(out, key=lambda r: (r["verdict"] != "FAILS", -(r.get("ratio") or 0)))


def _z(p: float) -> float:
    from statistics import NormalDist
    return NormalDist().inv_cdf(p)


def frame(W: dict, info: pd.DataFrame, ch: str, target: int, params: dict) -> pd.DataFrame:
    """Forecasts beside the truth. Groups come from the origin year, so an outcome cannot choose its group."""
    d = engine.forecast(W, ch, target - 1, params)
    d["truth"] = W[ch][target].reindex(d.index)
    g = info[info.file_year == target - 1].set_index("ccn")[["state", "size", "ownership"]]
    d = d.dropna(subset=["truth"]).join(g)
    d["past_swings"] = np.where(d.moves.isna(), "unknown", np.where(d.moves > d.moves.median(), "larger half", "smaller half"))
    d["hospital_seen"] = ["held_out" if seal.held_out(c) else "development" for c in d.index]
    d["target_year"] = target
    return d.rename_axis("ccn").reset_index()


# --- synthetic hospitals -------------------------------------------------------------------------

def synthetic(kind: str, seed: int, hospitals: int = 1200) -> pd.DataFrame:
    """Two years of outcomes with a known answer. No real outcome is used."""
    r = np.random.default_rng(seed)
    n = hospitals
    ccn = np.arange(n)
    state = r.choice([f"S{i:02d}" for i in range(20)], n, p=np.r_[np.full(10, .075), np.full(10, .025)])
    size, own = r.choice(["small", "middle", "large"], n), r.choice(["nonprofit", "government", "for_profit"], n, p=[.56, .40, .04])
    seen = np.where(r.random(n) < .3, "held_out", "development")
    vol = np.exp(r.normal(0, .5, n))  # some hospitals swing more than others
    level, rows = r.normal(0, 8, n), []
    own_mean = level + vol * r.standard_t(4, n) * 4 / np.sqrt(5)  # what five past years show of the true level
    last = level + vol * r.standard_t(4, n) * 4
    for y in (2023, 2024):
        # In a random walk nothing beats the last value; otherwise hospitals drift back to their own level.
        centre = last if kind == "random_walk" else last + .45 * (level - last)
        noise = vol * r.standard_t(4, n) * 4
        truth = centre + noise
        eng, half = centre.copy(), 1.533 * 4 * vol  # 80% of a t with 4 degrees of freedom
        if kind == "copies_last_value":
            eng = last.copy()
        elif kind == "modest":
            eng = last + .2 * (level - last)  # finds under half of the real pull
        elif kind == "good_but_common_shock":
            truth = truth + (6 if y == 2023 else 0)  # every hospital moves together, as in 2021
        elif kind == "copies_one_line_rule":
            eng = .5 * last + .5 * own_mean
        elif kind == "random_walk":
            eng = last + .25 * (level - last)  # shrinks toward a mean that does not exist
        elif kind == "always_optimistic":
            eng = centre + 5
        elif kind == "overconfident":
            half = half * .5
        elif kind == "uselessly_wide":
            half = half * 4
        elif kind == "fails_small_government":
            bad = (size == "small") & (own == "government")
            eng = np.where(bad, last - 1.2 * (level - last), centre)
        elif kind == "fails_one_state":
            eng = np.where(state == "S03", centre + 9, centre)
        elif kind == "memorised_development":
            eng = np.where(seen == "development", centre, last - .4 * (level - last))
        elif kind == "two_wrong_years_cancel":
            half = half * (.76 if y == 2023 else 1.45)
        elif kind == "wrong_for_volatile_hospitals":
            half = half * np.where(vol > np.median(vol), .72, 1.45)
        nh = 1.533 * 4 * vol * 1.15
        rows.append(pd.DataFrame({"ccn": ccn, "target_year": y, "truth": truth, "engine": eng, "naive": last, "engine_lo": eng - half,
                                  "engine_hi": eng + half, "naive_lo": last - nh, "naive_hi": last + nh, "state": state, "size": size,
                                  "ownership": own, "hospital_seen": seen,
                                  "simple": .5 * last + .5 * own_mean, "past_swings": np.where(vol > np.median(vol), "larger half", "smaller half")}))
        last = truth
    return pd.concat(rows, ignore_index=True)


KINDS = ("good", "modest", "good_but_common_shock", "copies_last_value", "copies_one_line_rule", "random_walk", "always_optimistic", "overconfident", "uselessly_wide",
         "two_wrong_years_cancel", "wrong_for_volatile_hospitals", "fails_one_state", "fails_small_government", "memorised_development")


def _trial(a: tuple[str, int]) -> dict:
    return score(synthetic(*a))


def synthetic_report(trials: int = 200) -> list[dict]:
    out = []
    with cf.ProcessPoolExecutor() as ex:
        for k in KINDS:
            res = list(ex.map(_trial, [(k, 1000 + i) for i in range(trials)], chunksize=10))
            why = pd.DataFrame([r["tests"] for r in res])
            out.append({"engine": k, "trials": trials, "pass_rate": float(np.mean([r["verdict"] == "PASS" for r in res])),
                        "fails_by": {c: round(float(1 - why[c].mean()), 3) for c in why if why[c].mean() < 1}})
    return out


def _rehearse(a: tuple[str, int]) -> pd.DataFrame:
    ch, u = a
    f = panel.channels(panel.load()); W = engine.matrices(f)
    fitted = engine.fit_channel(W, ch, [k for k in engine.TARGETS if k != u])
    return frame(W, f, ch, u, {"channels": {ch: fitted}}).assign(channel=ch)


def development_report() -> dict:
    """Rehearsal: fit without the target year, forecast it. The builder has seen these years; this is not evidence."""
    jobs = [(ch, u) for ch in panel.CHANNELS for u in engine.TARGETS]
    with cf.ProcessPoolExecutor() as ex:
        frames = dict(zip(jobs, ex.map(_rehearse, jobs)))
    out = {}
    for ch in panel.CHANNELS:
        out[ch] = {"by_year": {}, "by_pair_of_years": {}}
        for u in engine.TARGETS:
            r = score(frames[ch, u], {**RULE, "years": 1})
            out[ch]["by_year"][u] = {k: round(r[k], 3) for k in ("hospitals", "mae_naive", "ratio", "ratio_to_one_line_rule", "coverage", "interval_score_ratio")}
            if (ch, u + 1) in frames:
                q = score(pd.concat([frames[ch, u], frames[ch, u + 1]]))
                # No held-out hospital is in the development panel, so that one test is left out here.
                bad = [k for k, v in q["tests"].items() if not v and k != "beats_naive_on_held_out_hospitals"]
                out[ch]["by_pair_of_years"][f"{u}-{u + 1}"] = {"ratio": round(q["ratio"], 3), "ratio_to_one_line_rule": round(q["ratio_to_one_line_rule"], 3),
                                                             "ratio_to_one_line_rule_ci90": [round(x, 3) for x in q["ratio_to_one_line_rule_ci90"]], "coverage": round(q["coverage"], 3), "would_miss_on": bad,
                                                             "failing_groups": [f'{g["by"]}={g["group"]}' for g in q["groups"] if g["verdict"] == "FAILS"]}
    return out


def _shift(a: tuple[int, int, str]) -> bool:
    """Does an otherwise perfect engine still pass when it is k units off in one whole year, or in one state?"""
    seed, k, where = a
    d = synthetic("good", seed)
    if where == "one_state":
        d.loc[d.state == "S03", ["engine", "engine_lo", "engine_hi"]] += k
    else:
        d.loc[d.target_year == 2023, "truth"] += k
    return score(d)["verdict"] == "PASS"


def _forward(a: tuple[str, int]) -> pd.DataFrame:
    ch, u = a
    f = panel.channels(panel.load()); W = engine.matrices(f)
    fitted = engine.fit_channel(W, ch, [t for t in engine.TARGETS if t < u])
    return frame(W, f, ch, u, {"channels": {ch: fitted}})


def sensitivity_report(trials: int = 200) -> dict:
    """How big an error the rule can see, and a stricter rehearsal fitted only on the years before each target."""
    out = {"pass_rate_when_off_by": {"one_year": {}, "one_state": {}}, "fitted_on_earlier_years_only": {}}
    jobs = [(ch, u) for ch in panel.CHANNELS for u in range(2018, 2023)]
    with cf.ProcessPoolExecutor() as ex:
        for where, row in out["pass_rate_when_off_by"].items():
            for k in range(1, 7):
                row[k] = float(np.mean(list(ex.map(_shift, [(1000 + i, k, where) for i in range(trials)], chunksize=20))))
        frames = dict(zip(jobs, ex.map(_forward, jobs)))
    for ch, u in jobs:
        if (ch, u + 1) in frames:
            q = score(pd.concat([frames[ch, u], frames[ch, u + 1]]))
            out["fitted_on_earlier_years_only"].setdefault(ch, {})[f"{u}-{u + 1}"] = {
                "ratio": round(q["ratio"], 3), "coverage": round(q["coverage"], 3),
                "would_miss_on": [k for k, v in q["tests"].items() if not v and k != "beats_naive_on_held_out_hospitals"]}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true"); ap.add_argument("--development", action="store_true"); ap.add_argument("--sensitivity", action="store_true")
    a = ap.parse_args()
    out = {}
    if a.synthetic:
        out["synthetic"] = synthetic_report()
    if a.development:
        out["development"] = development_report()
    if a.sensitivity:
        out["sensitivity"] = sensitivity_report()
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
