#!/usr/bin/env python3
"""Broadband offered to homes, all fixed technologies, for the scored pilots (D-138).

    FCC_USERNAME=... FCC_TOKEN=... python3 tools/build_broadband.py [--cache DIR] [--as-of DATE]

Reads the FCC Broadband Data Collection's fixed-availability files (copper, cable, fiber, fixed
wireless and satellite) for each pilot's state and keeps the pilot county. For every location, the best
terrestrial offer: the highest advertised download, then upload, sold to homes and "low latency".
Satellite does not count as an offer, but it is claimed almost everywhere, so its rows give the
denominator: every location any provider reports, including those with no terrestrial offer (0/0).

Writes data/observed/broadband_<fips5>.json: per H3 hexagon, five [down, up] pairs, at the 10th, 30th,
50th, 70th and 90th percentile of its locations. A hexagon with 10 locations or fewer is merged into its
parent, and again until it has more than 10; no count from 1 to 10 is written. No location id is written.

These are advertised maximum speeds, not measured ones: an upper bound on what a home can use.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import pathlib
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "observed"
API = "https://broadbandmap.fcc.gov/api/public/map/"
PILOTS = ("01131", "16081", "20019", "54047")   # not Thurston NE (D-420)
TERRESTRIAL = {"10": "copper", "40": "cable", "50": "fiber", "70": "unlicensed fixed wireless",
               "71": "licensed fixed wireless", "72": "licensed-by-rule fixed wireless"}
SATELLITE = {"60", "61"}
MIN_LOCATIONS = 11
QUANTILES = (0.1, 0.3, 0.5, 0.7, 0.9)


def get(path: str) -> bytes:
    h = {"username": (os.environ.get("FCC_USERNAME") or os.environ.get("FCC_BDC_USERNAME") or "").strip(),
         "User-Agent": "RuralSim/1.0"}
    if os.environ.get("FCC_TOKEN"):
        h["hash_value"] = os.environ["FCC_TOKEN"].strip()
    return urllib.request.urlopen(urllib.request.Request(API + path, headers=h), timeout=600).read()


def best_offers(rows):
    """rows: DataFrame of one county's records -> one row per location: h3, down, up (0, 0 if none)."""
    rows = rows.assign(ok=rows.technology.isin(TERRESTRIAL) & rows.business_residential_code.isin(["R", "X"])
                       & (rows.low_latency.astype(str) == "1"))
    d = rows.max_advertised_download_speed.astype(float).where(rows.ok, 0.0)
    u = rows.max_advertised_upload_speed.astype(float).where(rows.ok, 0.0)
    t = rows.assign(down=d, up=u).sort_values(["location_id", "down", "up"])
    return t.groupby("location_id").tail(1)[["location_id", "h3_res8_id", "down", "up"]]


def merge_small(best, minimum: int = MIN_LOCATIONS) -> dict[str, list]:
    """Hexagon -> its locations' offers; a small hexagon joins its parent until it is large enough."""
    import h3
    cells: dict[str, list] = {}
    for c, d, u in zip(best.h3_res8_id, best.down, best.up):
        cells.setdefault(c, []).append((d, u))
    done = {}
    for res in range(8, 0, -1):
        for c in [c for c in cells if h3.get_resolution(c) == res]:
            v = cells.pop(c)
            if len(v) >= minimum:
                done[c] = v
            else:
                cells.setdefault(h3.cell_to_parent(c, res - 1), []).extend(v)
    return done


def quantiles(offers: list) -> list:
    s = sorted(offers)
    return [[round(x, 1) for x in s[min(int(q * len(s)), len(s) - 1)]] for q in QUANTILES]


def main():
    import pandas as pd
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=pathlib.Path, default=ROOT / ".cache" / "bdc")
    ap.add_argument("--as-of")
    a = ap.parse_args()
    a.cache.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    as_of = a.as_of or max(x["as_of_date"][:10] for x in json.loads(get("listAsOfDates"))["data"]
                           if x["data_type"] == "availability")
    files = [f for f in json.loads(get(f"downloads/listAvailabilityData/{as_of}?category=State"))["data"]
             if f.get("subcategory") == "Location Coverage" and f.get("file_type") == "csv"
             and f.get("technology_type") == "Fixed Broadband" and str(f["technology_code"]) in {*TERRESTRIAL, *SATELLITE}]
    cols = ["location_id", "technology", "max_advertised_download_speed", "max_advertised_upload_speed",
            "low_latency", "business_residential_code", "block_geoid", "h3_res8_id"]
    for fips in PILOTS:
        parts, src = [], []
        for f in files:
            if f["state_fips"] != fips[:2]:
                continue
            p = a.cache / f"{as_of}_{f['file_id']}.zip"
            if not p.exists():
                p.write_bytes(get(f"downloads/downloadFile/availability/{f['file_id']}"))
            src.append({"file_id": f["file_id"], "file_name": f.get("file_name"),
                        "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
            z = zipfile.ZipFile(p)
            for n in z.namelist():
                for c in pd.read_csv(io.BytesIO(z.read(n)), usecols=cols, dtype=str, chunksize=500_000):
                    parts.append(c[c.block_geoid.str.zfill(15).str[:5] == fips])
        best = best_offers(pd.concat(parts))
        cells = merge_small(best)
        served = lambda d, u: float(((best.down >= d) & (best.up >= u)).mean())   # noqa: E731
        out = {"fips5": fips, "as_of": as_of, "retrieved": dt.date.today().isoformat(),
               "source": "FCC National Broadband Map, Broadband Data Collection, fixed availability", "api": API,
               "files": src, "locations": int(len(best)), "share_100_20": round(served(100, 20), 3),
               "share_25_3": round(served(25, 3), 3), "share_upload_3": round(served(0, 3), 3),
               "quantiles": QUANTILES, "cells": {c: quantiles(v) for c, v in sorted(cells.items())}}
        (OUT / f"broadband_{fips}.json").write_text(json.dumps(out, separators=(",", ":")))
        print(fips, {k: out[k] for k in ("locations", "share_100_20", "share_25_3", "share_upload_3")}, len(cells), "cells", flush=True)


if __name__ == "__main__":
    main()
