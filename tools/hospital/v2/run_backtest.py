#!/usr/bin/env python3
"""The two looks of hospital back-test v2 (validation/backtest/cah_v2). Refuses until unsealed.

    python3 tools/hospital/v2/run_backtest.py --look 2025 --cache DIR    # first look: can say MISS, never PASS
    python3 tools/hospital/v2/run_backtest.py --look 2026 --cache DIR    # full rule, both years

Each command first counts who has filed. If the year is incomplete it stops there, having read no figure. If it is complete it
scores at once, so nobody can see "complete" and then choose the day. Every start is logged. The first look scores the forecasts committed at registration, then writes the FY2026 forecasts with the same frozen
parameters. They must be committed before the second look, which scores both files and never recomputes them.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import sys
import urllib.request

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from tools import mirror_cost_reports as mirror  # noqa: E402
from tools.hospital.v2 import data, engine, score, seal  # noqa: E402

MIN_FILED = 0.95  # a year is complete when this share of the year before's hospitals has a full-year report
DEADLINE = {2025: dt.date(2028, 6, 30), 2026: dt.date(2029, 6, 30)}  # after this an incomplete year is NOT SCORED
STARTS = seal.REG / "RUN_STARTS.jsonl"
result = lambda y: seal.REG / f"RESULTS_FY{y}.json"
locked = lambda y: seal.REG / f"FORECASTS_FY{y}.csv"


def git(*x) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(seal.ROOT), *x], capture_output=True, text=True)


def committed(p: pathlib.Path) -> bool:
    return not git("ls-files", "--error-unmatch", str(p)).returncode and not git("diff", "--quiet", "HEAD", "--", str(p)).returncode


def fetch(year: int, cache: pathlib.Path) -> tuple[pathlib.Path, dict]:
    cache.mkdir(parents=True, exist_ok=True); path = cache / f"hosp10fy{year}.zip"
    urllib.request.urlretrieve(mirror.BASE.format(year), path)
    with path.open("rb") as fh:
        return path, {"year": year, "sha256": hashlib.file_digest(fh, "sha256").hexdigest(), "bytes": path.stat().st_size}


def filed(year: int, path: pathlib.Path, before: int) -> dict:
    n = data.full_year_count(data.filings(year, path).values())
    return {"year": year, "full_year_reports": n, "year_before": before, "complete": n >= MIN_FILED * before}


def attrition(origin: pd.DataFrame, target: pd.DataFrame) -> dict:
    """Hospitals with a full-year report in the origin year and none in the target year."""
    gone = origin[~origin.ccn.isin(target.ccn)]
    return {"origin_full_year": len(origin), "no_full_year_report": len(gone),
            "their_median_margin_the_year_before": None if len(gone) <= 10 else round(float(gone.operating_margin.median()), 2),
            "median_margin_the_year_before_of_the_rest": round(float(origin[origin.ccn.isin(target.ccn)].operating_margin.median()), 2)}


def scored(year: int, truth: pd.DataFrame) -> dict[str, pd.DataFrame]:
    d = pd.read_csv(locked(year), dtype={"ccn": str})
    return {ch: score.with_truth(d[d.channel == ch], truth.set_index("ccn")[ch]) for ch in engine.CHANNELS}


def look(year: int, frames: dict[int, dict], earlier: dict | None) -> dict:
    """First look: each channel is MISS or OPEN. Second look: the full rule, except that an earlier MISS stands."""
    out = {}
    for ch, rules in engine.RULES.items():
        if year == seal.TARGETS[0]:
            out[ch] = score.first_look(frames[year][ch], rules)
            continue
        out[ch] = score.score(pd.concat([frames[y][ch] for y in seal.TARGETS]), rules)
        if earlier["channels"][ch]["verdict"] != "OPEN":
            out[ch] = {**out[ch], "verdict": earlier["channels"][ch]["verdict"], "decided_at_first_look": True}
    return out


def starts() -> list[dict]:
    return [json.loads(x) for x in STARTS.read_text().splitlines()] if STARTS.exists() else []


def log(kind: str, year: int, **more) -> None:
    with STARTS.open("a") as fh:
        fh.write(json.dumps({"event": kind, "year": year, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                             "head": git("rev-parse", "HEAD").stdout.strip(), **more}) + "\n")


def written_once(p: pathlib.Path) -> bool:
    """Committed, unchanged on disk, and touched by exactly one commit: nobody edited it between the looks."""
    return committed(p) and len(git("log", "--format=%H", "--", str(p)).stdout.split()) == 1


def may_run(year: int, after_crash: str | None) -> None:
    """Every reason not to run, checked before anything is downloaded."""
    first, second = seal.TARGETS
    need = [y for y in seal.TARGETS if y <= year]
    unseal = [seal.open_seal(y) for y in need][-1]
    if git("merge-base", "--is-ancestor", unseal["merge_commit"], "HEAD").returncode or not committed(seal.UNSEAL):
        raise SystemExit("the unseal record must be committed, on top of the merge it names")
    if moved := seal.changed_since(unseal["merge_commit"]):
        raise SystemExit(f"files differ from the merged pre-registration: {', '.join(moved)}")
    if result(year).exists():
        raise SystemExit(f"FY{year} has been scored: each look happens once")
    if any(x["event"] == "look" and x["year"] == year for x in starts()) and not after_crash:
        raise SystemExit(f"a look at FY{year} was started before; say what crashed with --after-crash, and log it in the pre-registration's amendments")
    if year == second and not (written_once(result(first)) and written_once(locked(second))):
        raise SystemExit("the first look and the FY2026 forecasts must be committed, once, before the second look")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--look", type=int, choices=seal.TARGETS, required=True); ap.add_argument("--cache", type=pathlib.Path, required=True)
    ap.add_argument("--after-crash", help="what stopped an earlier start before any score existed")
    a = ap.parse_args(); year, (first, second) = a.look, seal.TARGETS
    may_run(year, a.after_crash)
    base = data.load(); got = {y: fetch(y, a.cache) for y in seal.TARGETS if y <= year}
    path, info = got[year]
    before = data.full_year_count(base[base.file_year == year - 1].to_dict("records") if year == first else data.filings(first, got[first][0]).values())
    status = filed(year, path, before); print(json.dumps(status))
    late = dt.date.today() > DEADLINE[year]
    if not status["complete"]:
        log("incomplete", year, **status, sha256=info["sha256"])
        if late:
            result(year).write_text(json.dumps({"filed": status, "channels": {c: {"verdict": "NOT SCORED"} for c in engine.CHANNELS}}, indent=1) + "\n")
        raise SystemExit("incomplete: no figure was read" + (", and the deadline has passed: NOT SCORED" if late else ""))
    log("look", year, sha256=info["sha256"], after_crash=a.after_crash)  # on record before a figure is read
    rows = [r for y in got for r in data.parse(y, got[y][0])]
    full, public = (data.channels(pd.concat([base, pd.DataFrame(r, columns=data.HEAD)], ignore_index=True)) for r in (rows, data.suppress(rows)))
    of = lambda y: full[full.file_year == y]
    frames = {y: scored(y, of(y)) for y in got}
    earlier = json.loads(result(first).read_text()) if year == second else None
    out = {"run_date": dt.date.today().isoformat(), "unseal": json.loads(seal.UNSEAL.read_text()), "files": [i for _, i in got.values()], "filed": status,
           "attrition": attrition(of(year - 1), of(year)), "channels": look(year, frames, earlier),
           "filed_but_never_forecast": len(set(of(year).ccn) - set(pd.read_csv(locked(year), dtype={"ccn": str}).ccn))}
    if year == first:
        engine.locked_table(engine.matrices(public), json.loads(engine.PARAMS.read_text()), first).to_csv(locked(second), index=False, lineterminator="\n")
    result(year).write_text(json.dumps(out, indent=1) + "\n")
    print({c: v["verdict"] for c, v in out["channels"].items()})


if __name__ == "__main__":
    main()
