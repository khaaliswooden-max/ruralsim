#!/usr/bin/env python3
"""Hospital engine v1: next fiscal year's margin, cash and patient days for one Critical Access Hospital (D-212).

    python3 tools/hospital/engine.py --fit     # refit params.json and the development scorecard

forecast = last value + b . x, clipped to the channel's range. Every x is known at the end of the origin year and
each one states a mechanism (specs/hospital_engine_spec.yaml). b minimises absolute error on development hospitals
and target years 2015 to 2022. The 80% interval is the forecast plus the 10th and 90th percentile of past forecast
errors, scaled by how much this hospital has moved before; the errors come from fits that never saw their target year.
"""
from __future__ import annotations

import json
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from tools.hospital import panel, seal  # noqa: E402

PARAMS = seal.ROOT / "tools" / "hospital" / "params.json"
TARGETS = range(2015, seal.LAST_DEV_YEAR + 1)
FEATURES = {
    "operating_margin": ("shift", "to_own_mean", "to_own_median", "to_typical", "cost_growth"),
    "days_cash_on_hand": ("shift", "to_own_mean", "to_own_median", "cash_flow", "covid_burn", "dilution"),
    "acute_days": ("drift", "to_own_mean", "to_own_median", "momentum"),
    "swing_days": ("drift", "to_own_median", "momentum"),
}


def matrices(f: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {c: panel.wide(f, c) for c in (*panel.CHANNELS, "log_opex", "cash_flow_days", "covid_days")}


def features(W: dict, ch: str, t: int, typical: float | None = None) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """(x, last value, own volatility) for every hospital with a value in origin year t. Reads nothing after t."""
    Y = W[ch].loc[:, [c for c in W[ch].columns if c <= t]]
    y = Y[t].dropna()
    Y = Y.loc[y.index]
    opex = W["log_opex"].loc[y.index]
    prev = Y[t - 1] if t - 1 in Y else pd.Series(np.nan, y.index)
    grow = (opex[t] - opex[t - 1]).clip(-.3, .3).fillna(0.0) if t - 1 in opex else 0.0
    x = pd.DataFrame({
        "shift": 1.0, "drift": y / 100, "momentum": (y - prev).fillna(0.0),
        "to_own_mean": Y.loc[:, Y.columns > t - 5].mean(axis=1) - y,
        "to_own_median": Y.loc[:, Y.columns > t - 3].median(axis=1) - y,
        "to_typical": (y.median() if typical is None else typical) - y, "cost_growth": grow * 100,
        "cash_flow": W["cash_flow_days"].loc[y.index, t].fillna(0.0), "covid_burn": W["covid_days"].loc[y.index, t].fillna(0.0),
        "dilution": y * grow}, index=y.index)
    moves = Y.loc[:, Y.columns > t - 6].diff(axis=1).abs().mean(axis=1)
    return x[list(FEATURES[ch])], y, moves


def least_absolute(X: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Least absolute deviations by reweighted least squares."""
    s = X.std(0); s[s == 0] = 1.0
    A, w, eps = X / s, np.ones(len(v)), 1e-3 * np.median(np.abs(v)) + 1e-9
    for _ in range(200):
        G = (A * w[:, None]).T
        b = np.linalg.solve(G @ A + 1e-6 * np.eye(A.shape[1]), G @ v)
        w = 1 / np.maximum(np.abs(v - A @ b), eps)
    return b / s


def _stack(W, ch, targets):
    xs, ds = [], []
    for u in targets:
        x, y, _ = features(W, ch, u - 1)
        d = (W[ch][u].reindex(y.index) - y).dropna()
        xs.append(x.loc[d.index]); ds.append(d)
    return pd.concat(xs), pd.concat(ds)


def scale(y: pd.Series, moves: pd.Series, a: list[float]) -> pd.Series:
    return (a[0] + a[1] * moves.fillna(a[2]) + a[3] * y.abs()).clip(lower=a[4])


def fit_channel(W: dict, ch: str, targets=TARGETS) -> dict:
    X, d = _stack(W, ch, targets)
    b = least_absolute(X.values, d.values)
    err, nai, ys, mv = [], [], [], []
    for u in targets:  # leave the target year out, so the errors are honest
        Xo, do = _stack(W, ch, [k for k in targets if k != u])
        bo = least_absolute(Xo.values, do.values)
        x, y, m = features(W, ch, u - 1)
        dd = (W[ch][u].reindex(y.index) - y).dropna()
        err.append(dd - x.loc[dd.index] @ bo); nai.append(dd); ys.append(y[dd.index]); mv.append(m[dd.index])
    err, nai, ys, mv = map(pd.concat, (err, nai, ys, mv))
    mid = float(mv.median())
    S = np.column_stack([np.ones(len(ys)), mv.fillna(mid), ys.abs()])
    out = {"b": dict(zip(FEATURES[ch], map(float, b)))}
    for name, e in (("engine", err), ("naive", nai)):
        a = np.maximum(least_absolute(S, e.abs().values), 0)
        a = [float(a[0]), float(a[1]), mid, float(a[2]), float(np.quantile(e.abs(), .1)) or 1e-6]
        r = e / scale(ys, mv, a)
        out[name] = {"scale": a, "q10": float(r.quantile(.1)), "q90": float(r.quantile(.9))}
    return out


def fit(f: pd.DataFrame) -> dict:
    W = matrices(f)
    return {"version": "hospital-v1", "fitted_on": {"target_years": [min(TARGETS), max(TARGETS)], "hospitals": int(f.ccn.nunique())},
            "channels": {c: fit_channel(W, c) for c in panel.CHANNELS}}


def forecast(W: dict, ch: str, origin: int, params: dict) -> pd.DataFrame:
    """Engine, naive and one-line-rule forecasts for origin + 1. The rule is half last year, half the 5-year mean, unfitted."""
    P = params["channels"][ch]
    x, y, moves = features(W, ch, origin)
    lo, hi = panel.CLIP.get(ch, (0.0, np.inf))
    own = W[ch].loc[y.index, [c for c in W[ch].columns if origin - 5 < c <= origin]].mean(axis=1)
    out = pd.DataFrame({"naive": y, "simple": .5 * y + .5 * own, "engine": (y + x @ pd.Series(P["b"])[list(x.columns)]).clip(lo, hi)})
    out["moves"] = moves
    for m in ("engine", "naive"):
        s = scale(y, moves, P[m]["scale"])
        out[f"{m}_lo"], out[f"{m}_hi"] = (out[m] + P[m]["q10"] * s).clip(lo, hi), (out[m] + P[m]["q90"] * s).clip(lo, hi)
    return out


def main():
    f = panel.channels(panel.load())
    p = fit(f)
    PARAMS.write_text(json.dumps(json.loads(json.dumps(p), parse_float=lambda v: float(f"{float(v):.6g}")), indent=1) + "\n")
    print(json.dumps({c: v["b"] for c, v in p["channels"].items()}, indent=1))


if __name__ == "__main__":
    main()
