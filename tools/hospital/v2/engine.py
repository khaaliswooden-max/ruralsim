#!/usr/bin/env python3
"""Hospital forecasts v2: next year's operating margin, and the 4% yearly fall in acute days (D-217).

    python3 tools/hospital/v2/engine.py --fit    # refit params.json, then rewrite FORECASTS_FY2025.csv

operating_margin: half the state rule (nine tenths of: half last year, half own five-year mean; one tenth: the state's
median hospital), half a linear model that adds money flows, balance sheet, payers and volume. acute_days: last year less 4%, nothing fitted. It is the one
sentence v1's pass came down to, tested on its own. 80% ranges come from forecasts of past years whose fit never saw them.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from tools.hospital import engine as v1, panel as v1panel  # noqa: E402
from tools.hospital.v2 import data, seal  # noqa: E402

PARAMS = pathlib.Path(__file__).with_name("params.json")
LOCKED = seal.REG / "FORECASTS_FY2025.csv"
FIT_TARGETS = range(2013, seal.LAST_OPEN_YEAR + 1)   # a change needs two years before it
PANDEMIC = (2020, 2021, 2022)
# Ranges are for an ordinary year. A shock every hospital shares will break them, and the test should say so.
RANGE_TARGETS = [t for t in range(2017, seal.LAST_OPEN_YEAR + 1) if t not in PANDEMIC]
CHANNELS = {"operating_margin": "points", "acute_days": "days a year"}
# What each channel must beat: rules anyone can work out from published reports, nothing fitted. v1's engine is reported beside.
RULES = {"operating_margin": ("last", "half", "state_rule"), "acute_days": ("last", "half")}
ACUTE_TREND = 0.96
CLIP = {"operating_margin": (-50.0, 50.0), "acute_days": (0.0, np.inf)}
LEVELS = ("cash_flow_days", "relief", "labor_share", "discount", "log_opex", "log_revenue", "log_charges",
          "receivable_days", "liquidity", "equity", "days_cash_on_hand", "medicare_share", "medicaid_share", "length_of_stay",
          "outpatient_share", "log_fte", "acute_days", "swing_days")
RIDGE = 0.1  # the inputs overlap; a light pull toward zero steadies the weights
FEATURES = ("to_own_mean", "to_own_median", "change", "change_2yr", "to_typical", "to_state", "state_change",
            *LEVELS, *(f"d_{c}" for c in LEVELS), "government", "for_profit")
V1_PARAMS = json.loads(v1.PARAMS.read_text())


def matrices(f: pd.DataFrame) -> dict:
    W = {c: v1panel.wide(f, c) for c in dict.fromkeys((*CHANNELS, *LEVELS, "covid_days"))}
    return {**W, "info": f.set_index(["ccn", "file_year"])[["state", "size", "ownership"]]}


def history(W: dict, ch: str, t: int) -> tuple[pd.Series, pd.Series, pd.Series]:
    """(last value, own mean over up to five years, own past yearly move). Reads nothing after t."""
    y = W[ch][t].dropna()
    Y = W[ch].loc[y.index, [c for c in W[ch].columns if c <= t]]
    return y, Y.loc[:, Y.columns > t - 5].mean(axis=1), Y.loc[:, Y.columns > t - 6].diff(axis=1).abs().mean(axis=1)


def features(W: dict, t: int) -> pd.DataFrame:
    """Everything the margin model knows at the end of year t."""
    M, y = W["operating_margin"], W["operating_margin"][t].dropna()
    lag = lambda c, k: W[c][t - k].reindex(y.index)
    who = W["info"].xs(t, level="file_year").reindex(y.index)
    x = pd.DataFrame(index=y.index)
    x["to_own_mean"] = history(W, "operating_margin", t)[1] - y
    x["to_own_median"] = M.loc[y.index, [c for c in M.columns if t - 3 < c <= t]].median(axis=1) - y
    moved = y - lag("operating_margin", 1)
    x["change"], x["change_2yr"] = moved.fillna(0.0), ((y - lag("operating_margin", 2)) / 2).fillna(0.0) if t - 2 in M else 0.0
    x["to_typical"], x["to_state"] = y.median() - y, y.groupby(who.state).transform("median") - y
    x["state_change"] = moved.groupby(who.state).transform("median").fillna(0.0)
    for c in LEVELS:
        x[c] = lag(c, 0); x[f"d_{c}"] = x[c] - lag(c, 1)
    x["government"], x["for_profit"] = (who.ownership == "government") * 1.0, (who.ownership == "for_profit") * 1.0
    return x[list(FEATURES)]


def _changes(W, t):
    y = W["operating_margin"][t - 1].dropna()
    return (W["operating_margin"][t].reindex(y.index) - y).dropna()


def least_absolute(X: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Least absolute deviations by reweighted least squares, with a light ridge on all but the first column."""
    s = X.std(0); s[s == 0] = 1.0
    A, w = X / s, np.ones(len(v))
    R = np.eye(A.shape[1]) * RIDGE * len(v) / 10; R[0, 0] = 0.0
    for _ in range(100):
        G = (A * w[:, None]).T
        b = np.linalg.solve(G @ A + R, G @ v)
        w = 1 / np.maximum(np.abs(v - A @ b), .01)
    return b / s


def fit_margin(W: dict, targets) -> dict:
    d = {t: _changes(W, t) for t in targets}
    X, v = pd.concat([features(W, t - 1).loc[d[t].index] for t in targets]), pd.concat(d.values())
    fill, lo, hi = X.median(), X.quantile(.01), X.quantile(.99)
    Z = X.fillna(fill).clip(lo, hi, axis=1); mid = Z.mean()
    b = least_absolute(np.column_stack([np.ones(len(Z)), Z - mid]), v.to_numpy())
    return {"intercept": float(b[0]),
            "x": {c: [float(q) for q in (b[i + 1], mid[c], fill[c], lo[c], hi[c])] for i, c in enumerate(FEATURES)}}


def points(W: dict, ch: str, t: int, P: dict) -> pd.DataFrame:
    """Forecasts for t + 1 by the engine and by every rule it must beat."""
    y, mean, moves = history(W, ch, t)
    out = pd.DataFrame({"last": y, "half": .5 * y + .5 * mean, "moves": moves})
    if ch == "acute_days":
        out["engine"] = ACUTE_TREND * y
        return out
    x, p = features(W, t), pd.DataFrame(P["x"], index=["b", "mid", "fill", "lo", "hi"])
    z = x.fillna(p.loc["fill"]).clip(p.loc["lo"], p.loc["hi"], axis=1) - p.loc["mid"]
    who = W["info"].xs(t, level="file_year").reindex(y.index)
    out["state_rule"] = .9 * out.half + .1 * y.groupby(who.state).transform("median")
    out["engine"] = (.5 * out.state_rule + .5 * (y + P["intercept"] + z @ p.loc["b"])).clip(*CLIP[ch])
    out["v1"] = v1.forecast(W, ch, t, V1_PARAMS).engine
    return out


def fit_ranges(W: dict, ch: str, targets, fits: dict) -> dict:
    """One range per forecaster, from its own errors in past years, scaled by how much the hospital has moved before."""
    D = [points(W, ch, t - 1, fits.get(t)).assign(truth=W[ch][t]).dropna(subset=["truth"]) for t in targets]
    D = pd.concat(D); mid = float(D.moves.median()); out = {}
    S = np.column_stack([np.ones(len(D)), D.moves.fillna(mid), D["last"].abs()])
    for m in ("engine", *RULES[ch], *(["v1"] if "v1" in D else [])):
        e = D.truth - D[m]
        a = np.maximum(v1.least_absolute(S, e.abs().to_numpy()), 0)
        a = [float(a[0]), float(a[1]), mid, float(a[2]), float(e.abs().quantile(.1)) or 1e-6]
        r = e / v1.scale(D["last"], D.moves, a)
        out[m] = {"scale": a, "q10": float(r.quantile(.1)), "q90": float(r.quantile(.9))}
    return out


def fit(W: dict, fit_targets=FIT_TARGETS, range_targets=RANGE_TARGETS) -> dict:
    loo = {t: fit_margin(W, [k for k in fit_targets if k != t]) for t in range_targets}
    return {"operating_margin": {**fit_margin(W, fit_targets), "ranges": fit_ranges(W, "operating_margin", range_targets, loo)},
            "acute_days": {"ranges": fit_ranges(W, "acute_days", range_targets, {})}}


def forecast(W: dict, ch: str, origin: int, params: dict) -> pd.DataFrame:
    P = params[ch]; out = points(W, ch, origin, P)
    for m, r in P["ranges"].items():
        s = v1.scale(out["last"], out.moves, r["scale"])
        out[f"{m}_lo"], out[f"{m}_hi"] = (out[m] + r["q10"] * s).clip(*CLIP[ch]), (out[m] + r["q90"] * s).clip(*CLIP[ch])
    who = W["info"].xs(origin, level="file_year").reindex(out.index)
    out["past_swings"] = np.where(out.moves.isna(), "unknown", np.where(out.moves > out.moves.median(), "larger half", "smaller half"))
    return out.drop(columns="moves").join(who)


def locked_table(W: dict, params: dict, origin: int) -> pd.DataFrame:
    """Every forecast for one target year. A hospital whose last count of acute days was 1 to 10 is left out of that channel."""
    out = []
    for ch in CHANNELS:
        d = forecast(W, ch, origin, params)
        if ch == "acute_days":
            d = d[~W[ch][origin].reindex(d.index).between(0, 11, inclusive="neither")]
        out.append(d.rename_axis("ccn").reset_index().assign(channel=ch, target_year=origin + 1))
    d = pd.concat(out, ignore_index=True)
    front = ["channel", "target_year", "ccn", "state", "size", "ownership", "past_swings", "engine", "engine_lo", "engine_hi"]
    return d[front + [c for c in d.columns if c not in front]].round(3)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--fit", action="store_true", required=True); ap.parse_args()
    W = matrices(data.channels(data.load()))
    p = json.loads(json.dumps(fit(W)), parse_float=lambda v: float(f"{float(v):.8g}"))
    PARAMS.write_text(json.dumps(p, indent=1) + "\n")
    t = locked_table(W, p, seal.LAST_OPEN_YEAR)
    t.to_csv(LOCKED, index=False, lineterminator="\n")
    print(t.groupby("channel")[["last", "engine"]].median(), len(t))


if __name__ == "__main__":
    main()
