#!/usr/bin/env python3
"""Cost-report rows for hospital back-test v2: every Critical Access Hospital, FY2011 to FY2024 (D-219).

    python3 tools/hospital/v2/data.py --cache DIR   # writes data/hospital/cah_panel_v2.csv from the files v1 downloaded

FY2023, FY2024 and v1's held-out hospitals were spent by v1, so v2 may build on them. FY2025 on is sealed.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import hashlib
import json
import pathlib
import subprocess
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from tools import mirror_cost_reports as v1  # noqa: E402
from tools.hospital import panel as v1panel, seal as v1seal  # noqa: E402
from tools.hospital.v2 import seal  # noqa: E402

PANEL = seal.ROOT / "data" / "hospital" / "cah_panel_v2.csv"
KEEP = ("net_patient_revenue", "operating_expense", "contributions", "investment_income", "government_appropriations", "covid_phe_funding",
        "other_income_total", "net_income", "cash", "temporary_investments", "investments", "total_assets", "depreciation", "acute_days", "salaries",
        "swing_snf_days", "swing_nf_days")
FIELDS = {**{k: v1.FIELDS[k] for k in KEEP},
          "gross_charges": ("G300000", "00100", "00100"), "allowances": ("G300000", "00200", "00100"),
          "receivables": ("G000000", "00400", "00100"), "current_assets": ("G000000", "01100", "00100"),
          "current_liabilities": ("G000000", "04500", "00100"), "fund_balance": ("G000000", "05900", "00100"),
          "outpatient_charges": ("G200000", "02800", "00200"), "all_charges": ("G200000", "02800", "00300"), "fte": ("S300001", "01400", "01000"),
          "medicare_days": ("S300001", "01400", "00600"), "medicaid_days": ("S300001", "01400", "00700"), "total_days": ("S300001", "01400", "00800"),
          "discharges": ("S300001", "01400", "01500")}
RAW_ONLY = ("swing_snf_days", "swing_nf_days", "medicare_days", "medicaid_days", "total_days", "discharges")  # read, turned into a rounded share, never published
SHARES = ("medicare_share", "medicaid_share", "length_of_stay")
COUNTS = ("acute_days", "swing_days_total")
HEAD = ["ccn", "state", "file_year", "period_begin", "period_end", "days_in_period", "ownership", *(k for k in FIELDS if k not in RAW_ONLY), "swing_days_total", *SHARES]


def _lines(year: int, path: pathlib.Path, name: str):
    """A truncated or wrong download stops the run; it never looks like an empty year."""
    p = subprocess.Popen(["unzip", "-p", str(path), f"HOSP10_{year}_{name}.csv"], stdout=subprocess.PIPE)
    yield from p.stdout
    if p.wait():
        raise RuntimeError(f"cannot read HOSP10_{year}_{name}.csv in {path.name} (unzip exit {p.returncode})")


def filings(year: int, path: pathlib.Path) -> dict[bytes, dict]:
    """The filing list: who filed, for which dates. It holds no financial figure and no day count."""
    rows = {}
    for r in csv.reader(b.decode("latin-1") for b in _lines(year, path, "rpt")):
        if v1seal.is_cah(r[2]):
            a, b = v1.date(r[5]), v1.date(r[6])
            rows[r[0].encode()] = {"ccn": r[2], "state": v1.STATE.get(r[2][:2], ""), "file_year": year, "period_begin": a.isoformat(),
                                   "period_end": b.isoformat(), "days_in_period": (b - a).days + 1, "ownership": v1.OWNER.get(r[1], "")}
    return rows


def full_year_count(rows) -> int:
    lo, hi = v1panel.FULL_YEAR
    return len({r["ccn"] for r in rows if lo <= r["days_in_period"] <= hi})


def parse(year: int, path: pathlib.Path) -> list[dict]:
    seal.check(year)
    rows = filings(year, path)
    want = {tuple(x.encode() for x in v): k for k, v in FIELDS.items()}
    for line in _lines(year, path, "nmrc"):
        rec, ws, ln, col, val = line.rstrip().split(b",", 4)
        k = want.get((ws, ln, col))
        if k and rec in rows:
            rows[rec][k] = float(val)
    if not any("operating_expense" in r for r in rows.values()):
        raise RuntimeError(f"no usable report in {path.name}")
    return [derive(r) for r in rows.values()]


def derive(r: dict) -> dict:
    """Payer shares and length of stay, rounded, and blank where a part or the rest is a count of 1 to 10."""
    get = lambda k: r.pop(k, None) or 0.0
    small = lambda n: 0 < n <= 10
    r["swing_days_total"] = get("swing_snf_days") + get("swing_nf_days")
    total, stays = get("total_days"), get("discharges")
    for k in ("medicare", "medicaid"):
        n = get(f"{k}_days")
        r[f"{k}_share"] = None if total <= 10 or small(n) or small(total - n) else round(min(max(n / total, 0.0), 1.0), 2)
    r["length_of_stay"] = round(min(total / stays, 60.0), 1) if stays > 10 and total > 10 else None
    return r


def suppress(rows: list[dict]) -> list[dict]:
    """What is published, and what every forecast is built from. Outcomes are scored on the full counts."""
    return [{**r, **{k: None for k in COUNTS if 0 < (r.get(k) or 0) <= 10}} for r in rows]


def load(path: pathlib.Path = PANEL) -> pd.DataFrame:
    p = pd.read_csv(path, dtype={"ccn": str})
    for y in p.file_year.unique():
        seal.check(int(y))
    return p


def channels(p: pd.DataFrame) -> pd.DataFrame:
    """v1's channel definitions, unchanged, plus the ratios the v2 engine reads."""
    f = v1panel.channels(p)
    year, div = 365.0 / f.days_in_period, lambda a, b: a / b.where(b > 0)
    f["log_revenue"] = np.log(f.net_patient_revenue.where(f.net_patient_revenue > 0) * year)
    f["log_charges"] = np.log(f.gross_charges.where(f.gross_charges > 0) * year)
    f["labor_share"] = div(f.salaries, f.operating_expense).clip(0, 1)
    f["discount"] = div(f.allowances, f.gross_charges).clip(0, 1)
    f["relief"] = div(f.covid_phe_funding.fillna(0.0), f.operating_expense).clip(0, 1)
    f["receivable_days"] = (div(f.receivables, f.net_patient_revenue) * f.days_in_period).clip(0, 1000)
    f["liquidity"] = div(f.current_assets - f.current_liabilities, f.operating_expense).clip(-2, 2)
    f["equity"] = div(f.fund_balance, f.total_assets).clip(-2, 2)
    f["outpatient_share"] = div(f.outpatient_charges, f.all_charges).clip(0, 1)
    f["log_fte"] = np.log(f.fte.where(f.fte > 0))
    return f


def _job(a):
    return parse(*a)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--cache", type=pathlib.Path, required=True); ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    run = {f["year"]: f["sha256"] for f in json.loads((v1seal.REG / "RESULTS.json").read_text())["files"]}
    years = range(seal.FIRST_YEAR, seal.LAST_OPEN_YEAR + 1)
    for y in years:
        with (a.cache / f"hosp10fy{y}.zip").open("rb") as fh:
            if hashlib.file_digest(fh, "sha256").hexdigest() != run[y]:
                raise SystemExit(f"FY{y} is not the file v1 scored")
    with cf.ProcessPoolExecutor(a.jobs) as ex:
        rows = [r for rs in ex.map(_job, [(y, a.cache / f"hosp10fy{y}.zip") for y in years]) for r in rs]
    rows.sort(key=lambda r: (r["ccn"], r["period_begin"]))
    with PANEL.open("w", newline="") as fh:
        w = csv.DictWriter(fh, HEAD, lineterminator="\n"); w.writeheader()
        w.writerows({k: (int(v) if isinstance(v, float) and v == int(v) else v) for k, v in r.items()} for r in suppress(rows))
    print(len(rows), "reports", len({r["ccn"] for r in rows}), "hospitals")


if __name__ == "__main__":
    main()
