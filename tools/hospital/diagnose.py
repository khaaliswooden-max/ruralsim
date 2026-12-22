#!/usr/bin/env python3
"""After the run: why did a channel miss? Descriptive only; it changes no verdict and tunes nothing (D-213).

    python3 tools/hospital/diagnose.py --cache DIR   # DIR: the files run_backtest.py fetched

Each term of the frozen engine is switched off in turn. A ratio above the full engine's means the term helped.
FY2023 and FY2024 are spent once this has run: no later version may be tested on them.
"""
from __future__ import annotations

import argparse
import copy
import json
import pathlib
import sys

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from tools import mirror_cost_reports as mirror  # noqa: E402
from tools.hospital import engine, panel, score, seal  # noqa: E402

OUT = seal.REG / "DIAGNOSIS.json"
YEARS = (2023, 2024)


def ratio(d: pd.DataFrame) -> float:
    return round(float((d.truth - d.engine).abs().sum() / (d.truth - d.naive).abs().sum()), 3)


def diagnose(p: pd.DataFrame, params: dict) -> dict:
    f = panel.channels(p); W = engine.matrices(f); out = {}
    for ch in panel.CHANNELS:
        run = lambda prm: pd.concat([score.frame(W, f, ch, t, prm) for t in YEARS])
        d = run(params); r = {"ratio": ratio(d), "by_year": {}, "ratio_without_term": {}, "ratio_with_only_term": {}}
        for t, g in d.groupby("target_year"):
            r["by_year"][int(t)] = {"median_actual_change": round(float((g.truth - g.naive).median()), 2),
                                    "median_forecast_change": round(float((g.engine - g.naive).median()), 2),
                                    "share_above_forecast": round(float((g.truth > g.engine).mean()), 3), "ratio": ratio(g)}
        for term in engine.FEATURES[ch]:
            q = copy.deepcopy(params); q["channels"][ch]["b"][term] = 0.0
            r["ratio_without_term"][term] = ratio(run(q))
            q = copy.deepcopy(params); q["channels"][ch]["b"] = {k: v if k == term else 0.0 for k, v in q["channels"][ch]["b"].items()}
            r["ratio_with_only_term"][term] = ratio(run(q))
        out[ch] = r
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--cache", type=pathlib.Path, required=True); a = ap.parse_args()
    if not (seal.REG / "RESULTS.json").exists():
        raise SystemExit("diagnosis only after the registered run")
    rows = [r for y in range(seal.FIRST_DEV_YEAR, max(YEARS) + 1) for r in mirror.parse(y, a.cache / f"hosp10fy{y}.zip", unsealed=True)[0]]
    out = diagnose(pd.DataFrame(rows, columns=mirror.HEAD), json.loads(engine.PARAMS.read_text()))
    OUT.write_text(json.dumps(out, indent=1) + "\n"); print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
