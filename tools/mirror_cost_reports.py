#!/usr/bin/env python3
"""Mirror CMS hospital cost reports (Form 2552-10) for Critical Access Hospitals (D-212).

    python3 tools/mirror_cost_reports.py --cache DIR [--jobs 3]

Writes data/hospital/cah_panel_dev.csv (one row per report, development years and hospitals only)
and data/hospital/cost_reports_meta.json (url, bytes, sha256 and last-modified date of every yearly
file, sealed ones included). A sealed year is streamed through sha256 and never stored or parsed.
Only tools/hospital/run_backtest.py may parse one, and only with a valid unseal record.

A yearly file holds reports whose period BEGINS in that federal fiscal year. CMS overwrites a report
when it is settled or reopened, so a later download can differ: the sha256 is the vintage.
Public domain (CMS). Counts of 1 to 10 are blanked and flagged.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import sys
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from tools.hospital import seal  # noqa: E402

OUT = seal.ROOT / "data" / "hospital"
BASE = "https://downloads.cms.gov/files/hcris/hosp10fy{}.zip"
SEALED_YEARS = range(seal.LAST_DEV_YEAR + 1, 2027)
# name -> (worksheet, line, column). Lines are CMS's line * 100.
FIELDS = {
    "net_patient_revenue": ("G300000", "00300", "00100"), "operating_expense": ("G300000", "00400", "00100"),
    "contributions": ("G300000", "00600", "00100"), "investment_income": ("G300000", "00700", "00100"),
    "government_appropriations": ("G300000", "02300", "00100"), "covid_phe_funding": ("G300000", "02450", "00100"),
    "other_income_total": ("G300000", "02500", "00100"), "other_expense_total": ("G300000", "02800", "00100"),
    "net_income": ("G300000", "02900", "00100"),
    "cash": ("G000000", "00100", "00100"), "temporary_investments": ("G000000", "00200", "00100"),
    "investments": ("G000000", "03100", "00100"), "total_assets": ("G000000", "03600", "00100"),
    "depreciation": ("A700003", "00300", "00900"),
    "beds": ("S300001", "01400", "00200"), "acute_days": ("S300001", "00100", "00800"),
    "swing_snf_days": ("S300001", "00500", "00800"),
    "swing_nf_days": ("S300001", "00600", "00800"), "nursery_days": ("S300001", "01300", "00800"),
    "labor_delivery_cost": ("A000000", "05200", "00700"),
    "salaries": ("A000000", "20000", "00100"),
}
COUNTS = ("acute_days", "swing_days_total", "nursery_days")
SWING = ("swing_snf_days", "swing_nf_days")  # summed on reading: publishing a part beside the total would reveal a small count
OWNER = {**{str(i): "nonprofit" for i in (1, 2)}, **{str(i): "for_profit" for i in (3, 4, 5, 6)},
         **{str(i): "government" for i in range(7, 14)}}
STATE = dict(zip(("01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 "
                  "33 34 35 36 37 38 39 41 42 43 44 45 46 47 49 50 51 52 53").split(),
                 ("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM "
                  "NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY").split()))
STATE.update({"67": "TX", "74": "TX", "45": "TX", "05": "CA", "55": "CA", "75": "CA"})
HEAD = ["ccn", "state", "file_year", "period_begin", "period_end", "days_in_period", "report_status", "ownership",
        *(k for k in FIELDS if k not in SWING), "swing_days_total", "suppressed_1_to_10"]


def fetch(y: int, cache: pathlib.Path) -> dict:
    """Download a development year, or hash a sealed one as a stream of bytes."""
    url, h, n = BASE.format(y), hashlib.sha256(), 0
    path = cache / f"hosp10fy{y}.zip"
    is_sealed = y > seal.LAST_DEV_YEAR
    if path.exists() and not is_sealed:
        with path.open("rb") as f:
            while b := f.read(1 << 22):
                h.update(b); n += len(b)
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as r:
            mod = r.headers.get("Last-Modified")
        return {"year": y, "url": url, "bytes": n, "sha256": h.hexdigest(), "last_modified": mod, "sealed": False}
    with urllib.request.urlopen(url, timeout=120) as r:
        mod, f = r.headers.get("Last-Modified"), None if is_sealed else path.open("wb")
        while b := r.read(1 << 22):
            h.update(b); n += len(b)
            if f:
                f.write(b)
        if f:
            f.close()
    return {"year": y, "url": url, "bytes": n, "sha256": h.hexdigest(), "last_modified": mod, "sealed": is_sealed}


def date(s: str) -> dt.date:
    return dt.datetime.strptime(s, "%m/%d/%Y").date()


def parse(y: int, path: pathlib.Path, unsealed: bool = False) -> tuple[list[dict], dict]:
    if y > seal.LAST_DEV_YEAR or unsealed:
        seal.open_seal()

    def member(n):
        """Lines of one file in the archive. A truncated or wrong download stops the run; it never looks like an empty year."""
        p = subprocess.Popen(["unzip", "-p", str(path), f"HOSP10_{y}_{n}.csv"], stdout=subprocess.PIPE)
        yield from p.stdout
        if p.wait():
            raise RuntimeError(f"cannot read HOSP10_{y}_{n}.csv in {path.name} (unzip exit {p.returncode})")

    rows, refused = {}, 0
    for r in csv.reader(b.decode("latin-1") for b in member("rpt")):
        ccn = r[2]
        if not seal.is_cah(ccn):
            continue
        if seal.held_out(ccn) and not unsealed:
            refused += 1
            continue
        a, b = date(r[5]), date(r[6])
        rows[r[0].encode()] = {"ccn": ccn, "state": STATE.get(ccn[:2], ""), "file_year": y, "period_begin": a.isoformat(),
                               "period_end": b.isoformat(), "days_in_period": (b - a).days + 1, "report_status": r[4],
                               "ownership": OWNER.get(r[1], "")}
    want = {tuple(x.encode() for x in v): k for k, v in FIELDS.items()}
    for line in member("nmrc"):
        rec, ws, ln, col, val = line.rstrip().split(b",", 4)
        k = want.get((ws, ln, col))
        if k and rec in rows:
            rows[rec][k] = float(val)
    if not rows or not any("operating_expense" in r for r in rows.values()):
        raise RuntimeError(f"no usable report in {path.name}")
    for r in rows.values():
        r["swing_days_total"] = sum(r.pop(k, None) or 0.0 for k in SWING)
    return list(rows.values()), {"reports_kept": len(rows), "reports_refused_held_out": refused}


def suppress(rows: list[dict]) -> list[dict]:
    """For publication only. The scoring run works on the full counts, so no outcome decides who is scored."""
    out = []
    for r in rows:
        small = [k for k in COUNTS if 0 < (r.get(k) or 0) <= 10]
        out.append({**r, **{k: None for k in small}, "suppressed_1_to_10": " ".join(small)})
    return out


def _parse(a):
    return a[0], parse(*a)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=pathlib.Path, default=seal.ROOT / ".cache" / "hcris")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    a.cache.mkdir(parents=True, exist_ok=True); OUT.mkdir(parents=True, exist_ok=True)
    dev = range(seal.FIRST_DEV_YEAR, seal.LAST_DEV_YEAR + 1)
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        files = list(ex.map(lambda y: fetch(y, a.cache), [*dev, *SEALED_YEARS]))
    rows = []
    with cf.ProcessPoolExecutor(a.jobs) as ex:
        for y, (rs, info) in ex.map(_parse, [(y, a.cache / f"hosp10fy{y}.zip") for y in dev]):
            rows += rs
            next(f for f in files if f["year"] == y).update(info)
    rows.sort(key=lambda r: (r["ccn"], r["period_begin"]))
    with (OUT / "cah_panel_dev.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, HEAD, lineterminator="\n"); w.writeheader()
        w.writerows({k: (int(v) if isinstance(v, float) and v == int(v) else v) for k, v in r.items()} for r in suppress(rows))
    (OUT / "cost_reports_meta.json").write_text(json.dumps({
        "source": "CMS Healthcare Cost Report Information System, hospital Form CMS-2552-10",
        "retrieved": dt.date.today().isoformat(), "license": "public domain (U.S. CMS)",
        "seal": {"years": f"file year {seal.LAST_DEV_YEAR + 1} and later",
                 "hospitals": f"sha256('{seal.SALT}' + ccn) mod 10 < {seal.HELD_OUT_TENTHS}"},
        "files": files, "fields": {k: " ".join(v) for k, v in FIELDS.items()}}, indent=1) + "\n")
    print(len(rows), "reports", len({r["ccn"] for r in rows}), "hospitals")


if __name__ == "__main__":
    main()
