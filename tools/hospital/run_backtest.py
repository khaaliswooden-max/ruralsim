#!/usr/bin/env python3
"""The one scoring run of the hospital back-test (validation/backtest/cah_v1). Refuses until it is unsealed.

    python3 tools/hospital/run_backtest.py --cache DIR

Needs UNSEAL.json, written after Khaalis merges the pre-registration, naming the sha256 of every frozen file.
It downloads the yearly files as they stand on the run date, forecasts file years 2023 and 2024 with the frozen
parameters, scores once by the registered rule, and refuses to run again if a result exists.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import sys
import urllib.request

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from tools import mirror_cost_reports as mirror  # noqa: E402
from tools.hospital import engine, panel, score, seal  # noqa: E402

TARGET_YEARS = (2023, 2024)
MIN_FILED = 0.90  # a target year needs at least this share of the year before's full-year reports
RESULT, STARTS = seal.REG / "RESULTS.json", seal.REG / "RUN_STARTS.jsonl"


def attrition(p: pd.DataFrame, f: pd.DataFrame, t: int) -> dict:
    """What happened to every hospital that had a full-year report in the origin year."""
    a = f[f.file_year == t - 1].set_index("ccn")
    full, some = set(f[f.file_year == t].ccn), set(p[p.file_year == t].ccn)
    gone = a[~a.index.isin(full)]
    return {"origin_full_year": len(a), "target_full_year": int(a.index.isin(full).sum()),
            "partial_or_odd_period_only": int(gone.index.isin(some).sum()), "no_report": int((~gone.index.isin(some)).sum()),
            "median_margin_of_those_missing": None if len(gone) <= 10 else round(float(gone.operating_margin.median()), 2),
            "median_margin_of_those_scored": round(float(a[a.index.isin(full)].operating_margin.median()), 2)}


def evaluate(p: pd.DataFrame, params: dict, targets=TARGET_YEARS) -> dict:
    f = panel.channels(p); W = engine.matrices(f)
    filed = f.groupby("file_year").size()
    years = [t for t in targets if filed.get(t, 0) >= MIN_FILED * filed.get(t - 1, 0)]
    out = {"target_years_scored": years, "target_years_too_incomplete": [t for t in targets if t not in years],
           "attrition": {t: attrition(p, f, t) for t in years}, "channels": {}}
    for ch in panel.CHANNELS:
        d = [score.frame(W, f, ch, t, params) for t in years]
        out["channels"][ch] = score.score(pd.concat(d)) if len(d) == 2 else {"verdict": "NOT SCORED"}
    return out


def _file(a: tuple[int, pathlib.Path]) -> tuple[dict, list[dict]]:
    y, cache = a
    path = cache / f"hosp10fy{y}.zip"
    urllib.request.urlretrieve(mirror.BASE.format(y), path)
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while b := fh.read(1 << 22):
            h.update(b)
    return {"year": y, "sha256": h.hexdigest()}, mirror.parse(y, path, unsealed=True)[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=pathlib.Path, required=True); ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    unseal = seal.open_seal()
    if RESULT.exists():
        raise SystemExit("a result exists: v1 runs once. A change needs v2 on new held-out data.")
    git = lambda *x: subprocess.run(["git", "-C", str(seal.ROOT), *x], capture_output=True, text=True)
    if git("merge-base", "--is-ancestor", unseal["merge_commit"], "HEAD").returncode or git("ls-files", "--error-unmatch", str(seal.UNSEAL)).returncode:
        raise SystemExit("the unseal record must be committed, on top of the merge it names")
    with STARTS.open("a") as fh:  # every start is on record, finished or not
        fh.write(json.dumps({"started": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "head": git("rev-parse", "HEAD").stdout.strip()}) + "\n")
    a.cache.mkdir(parents=True, exist_ok=True)
    with cf.ProcessPoolExecutor(a.jobs) as ex:
        got = list(ex.map(_file, [(y, a.cache) for y in range(seal.FIRST_DEV_YEAR, max(TARGET_YEARS) + 1)]))
    p = pd.DataFrame([r for _, rows in got for r in rows], columns=mirror.HEAD)
    then = {f["year"]: f["sha256"] for f in json.loads((mirror.OUT / "cost_reports_meta.json").read_text())["files"]}
    files = [{**i, "same_as_registered": then.get(i["year"]) == i["sha256"]} for i, _ in got]
    out = {"run_date": dt.date.today().isoformat(), "unseal": unseal, "files": files,
           **evaluate(p, json.loads(engine.PARAMS.read_text()))}
    RESULT.write_text(json.dumps(out, indent=1) + "\n")
    print({c: v["verdict"] for c, v in out["channels"].items()})


if __name__ == "__main__":
    main()
