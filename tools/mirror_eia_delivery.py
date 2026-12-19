#!/usr/bin/env python3
"""EIA-861 Delivery_Companies (2024) in R2, for ERCOT competitive areas (D-127).

    python3 tools/mirror_eia_delivery.py                 # build and upload
    python3 tools/mirror_eia_delivery.py --local out/    # build into out/, no upload

In Texas's competitive areas the wires company (TDU) sells no energy, so it has no row in
Sales_Ult_Cust Part A, and the engine's rate model reports it as "missing". EIA publishes the
TDUs' delivery-only revenue, MWh and customers by sector in a separate sheet, Delivery_Companies.
This writes that one sheet, in the same column names as `eia861_sales_ult_cust`:

    eia/2024/eia861_delivery_companies.parquet
    eia/2024/eia861_delivery_companies_meta.json

It is add-only: no table mirror_eia.py writes is rebuilt or re-uploaded, and eia/2024/_meta.json
is not touched, so no seeded result can change. Public domain (U.S. EIA).
"""
from __future__ import annotations

import argparse, datetime, io, json, pathlib, sys, tempfile, zipfile

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import pandas as pd  # noqa: E402

from eia_files import EIA861, ensure  # noqa: E402
from mirror_eia import snake, strings, write_parquet  # noqa: E402

YEAR = 2024
PREFIX = f"eia/{YEAR}/"
NAME = "eia861_delivery_companies"
SHEET_FILE = f"Delivery_Companies_{YEAR}.xlsx"
UNIT = {"Thousand Dollars": "revenue_kusd", "Megawatthours": "mwh", "Count": "customers"}


class LayoutChanged(RuntimeError):
    pass


def read_delivery(raw: pd.DataFrame) -> pd.DataFrame:
    """raw: the sheet read with header=None (three header rows: sector, measure, unit)."""
    sector, measure, label = raw.iloc[0].ffill(), raw.iloc[1], raw.iloc[2]
    cols = []
    for s, m, lab in zip(sector, measure, label):
        if pd.notna(m) and str(lab) in UNIT:
            cols.append(f"{snake(s)}_{UNIT[str(lab)]}")
        else:
            cols.append("data_type" if str(lab).startswith("Data Type") else snake(lab))
    need = {"utility_number", "utility_name", "part", "state", "ba_code", "residential_revenue_kusd",
            "residential_mwh", "residential_customers", "total_revenue_kusd", "total_mwh", "total_customers"}
    if not need <= set(cols):
        raise LayoutChanged(f"{SHEET_FILE}: missing columns {sorted(need - set(cols))}")
    d = raw.iloc[3:].copy()
    d.columns = cols
    d = d[pd.to_numeric(d["utility_number"], errors="coerce").notna()].copy()
    d["utility_number"] = d["utility_number"].astype(int)
    for c in cols:
        if c.endswith(("_revenue_kusd", "_mwh", "_customers")):
            d[c] = pd.to_numeric(d[c], errors="coerce")   # "." (not applicable) becomes null
    # average delivery revenue per kWh (not a tariff): thousand dollars / MWh = $/kWh
    d["residential_delivery_usd_per_kwh"] = (d["residential_revenue_kusd"] / d["residential_mwh"]).where(
        d["residential_mwh"] > 0)
    if d.empty:
        raise LayoutChanged(f"{SHEET_FILE}: no utility rows")
    return strings(d)


def build(out: pathlib.Path) -> dict:
    z = zipfile.ZipFile(ensure(EIA861))
    raw = pd.read_excel(io.BytesIO(z.read(SHEET_FILE)), sheet_name=0, header=None)
    d = read_delivery(raw)
    write_parquet(d, out / f"{NAME}.parquet")
    meta = {"year": YEAR, "table": NAME, "source": f"{EIA861} ({SHEET_FILE})",
            "license": "public domain (U.S. EIA)", "rows": int(len(d)),
            "utilities": sorted(d["utility_name"].unique().tolist()),
            "decision": "D-127",
            "note": "delivery-only (Part C) revenue is wires revenue; energy is billed by retail electric providers",
            "written_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    (out / f"{NAME}_meta.json").write_text(json.dumps(meta, indent=2))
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
        s3.put_object(Bucket=bucket(), Key=PREFIX + f"{NAME}_meta.json", Body=json.dumps(meta, indent=2).encode(),
                      ContentType="application/json", CacheControl="public, max-age=300")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
