#!/usr/bin/env python3
"""EIA-930 hourly demand by balancing authority, one year, in R2 (LR-15, D-141).

    python3 tools/mirror_eia930.py                  # build and upload
    python3 tools/mirror_eia930.py --local out/     # build into out/, no upload

The interruptible-service screen (tools/engines/ai_infra/curtailment.py) needs an hourly load
shape to count how many hours a non-firm load would be cut when local headroom runs out. RuralSim
has no hourly county load. EIA-930 publishes hourly demand for every U.S. balancing authority;
the engine scales the BA's shape to the county's peak and says so. This writes:

    eia/930/2024/ba_hourly_demand.parquet      ba_code, utc_hour, demand_mw
    eia/930/2024/_meta.json

Source: EIA Hourly Electric Grid Monitor six-month BALANCE files. The column names below were
written from EIA's published layout and NOT checked against a downloaded file when this was
written (www.eia.gov was not reachable from the build session); `LayoutChanged` stops the run
rather than guess if a column is missing. Demand uses "Demand (MW) (Adjusted)" where EIA fills
it and "Demand (MW)" otherwise; the meta file counts how many hours took each.

Add-only: no existing table or meta file is rebuilt, so no seeded or deterministic result changes.
Public domain (U.S. EIA).
"""
from __future__ import annotations

import argparse, datetime, json, pathlib, sys, tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import pandas as pd  # noqa: E402

from eia_files import ensure  # noqa: E402

YEAR = 2024
PREFIX = f"eia/930/{YEAR}/"
NAME = "ba_hourly_demand"
BASE = "https://www.eia.gov/electricity/gridmonitor/sixMonthFiles/"
FILES = [f"EIA930_BALANCE_{YEAR}_Jan_Jun.csv", f"EIA930_BALANCE_{YEAR}_Jul_Dec.csv"]
COL_BA, COL_UTC = "Balancing Authority", "UTC Time at End of Hour"
COL_DEMAND, COL_ADJ = "Demand (MW)", "Demand (MW) (Adjusted)"


class LayoutChanged(RuntimeError):
    pass


def _num(s: pd.Series) -> pd.Series:
    """EIA writes thousands with commas in these files; blanks are missing."""
    return pd.to_numeric(s.astype(str).str.replace(",", "", regex=False).str.strip(), errors="coerce")


def read_balance(raw: pd.DataFrame) -> pd.DataFrame:
    """One six-month BALANCE file read as strings: ba_code, utc_hour, demand_mw, demand_basis."""
    raw = raw.rename(columns=lambda c: str(c).strip())
    need = {COL_BA, COL_UTC, COL_DEMAND}
    if not need <= set(raw.columns):
        raise LayoutChanged(f"EIA-930 BALANCE: missing columns {sorted(need - set(raw.columns))}")
    d = pd.DataFrame({"ba_code": raw[COL_BA].astype(str).str.strip(),
                      "utc_hour": pd.to_datetime(raw[COL_UTC], errors="coerce", utc=True)})
    reported = _num(raw[COL_DEMAND])
    adjusted = _num(raw[COL_ADJ]) if COL_ADJ in raw.columns else pd.Series(float("nan"), index=raw.index)
    d["demand_mw"] = adjusted.where(adjusted.notna(), reported)
    d["demand_basis"] = pd.Series("adjusted", index=raw.index).where(adjusted.notna(), "reported")
    d.loc[d.demand_mw.isna(), "demand_basis"] = "missing"
    d = d[d.utc_hour.notna() & (d.ba_code != "")]
    if d.empty:
        raise LayoutChanged("EIA-930 BALANCE: no rows with a BA and a UTC hour")
    return d


def build(out: pathlib.Path) -> dict:
    parts = []
    for f in FILES:
        p = ensure(BASE + f, sub="eia930", name=f)
        parts.append(read_balance(pd.read_csv(p, dtype=str)))
    d = (pd.concat(parts, ignore_index=True)
         .drop_duplicates(["ba_code", "utc_hour"], keep="last")
         .sort_values(["ba_code", "utc_hour"]))
    d = d[d.utc_hour.dt.year == YEAR]
    from mirror_eia import write_parquet
    write_parquet(d[["ba_code", "utc_hour", "demand_mw"]], out / f"{NAME}.parquet")
    basis = d.demand_basis.value_counts().to_dict()
    meta = {"year": YEAR, "table": NAME, "layer_request": "LR-15", "decision": "D-141",
            "source": [BASE + f for f in FILES], "license": "public domain (U.S. EIA)",
            "rows": int(len(d)), "balancing_authorities": int(d.ba_code.nunique()),
            "hours_by_demand_basis": {k: int(v) for k, v in basis.items()},
            "note": "Demand (MW) (Adjusted) where EIA fills it, Demand (MW) otherwise; missing hours kept as null",
            "written_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    (out / "_meta.json").write_text(json.dumps(meta, indent=2))
    return meta


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", metavar="DIR")
    a = ap.parse_args(argv)
    if a.local:
        out = pathlib.Path(a.local); out.mkdir(parents=True, exist_ok=True)
        print(json.dumps(build(out), indent=2))
        return
    from publish_world import bucket, client
    s3 = client()
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp)
        meta = build(out)
        s3.upload_file(str(out / f"{NAME}.parquet"), bucket(), PREFIX + f"{NAME}.parquet",
                       ExtraArgs={"ContentType": "application/octet-stream", "CacheControl": "public, max-age=86400"})
        s3.put_object(Bucket=bucket(), Key=PREFIX + "_meta.json", Body=json.dumps(meta, indent=2).encode(),
                      ContentType="application/json", CacheControl="public, max-age=300")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
