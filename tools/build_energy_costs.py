#!/usr/bin/env python3
"""Household energy bills by income band for the scored pilots, from DOE's LEAD tool (D-139).

    python3 tools/build_energy_costs.py [--cache DIR]

DOE's Low-Income Energy Affordability Data (2022 update) estimates yearly electricity, gas and other
fuel costs by county and income band. It is itself a model: Census survey records fitted to county
totals and utility data. Writes data/observed/energy_costs_lead.csv: one row per pilot and band, with
occupied homes, mean income and mean yearly cost (each fuel averaged over the homes that report it, then added).
CC BY 4.0, U.S. DOE / NREL.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "data" / "observed"
URL = "https://data.openei.org/files/6219/{}-2022-LEAD-data.zip"
PILOTS = {"01131": "AL", "16081": "ID", "20019": "KS", "54047": "WV"}   # not Thurston NE (D-420)


def bands(d):
    """LEAD rows of one county -> mean income and energy cost per income band, poorest first."""
    import pandas as pd
    c = d.groupby("AMI150")[[f"{k}{t}UNITS" for k in ("HINCP", "ELEP", "GASP", "FULP") for t in ("*", " ")]].sum()
    each = {k: c[f"{k}*UNITS"] / c[f"{k} UNITS"] for k in ("HINCP", "ELEP", "GASP", "FULP")}
    return pd.DataFrame({"occupied_homes": d.groupby("AMI150").UNITS.sum().round().astype(int),
                         "income_mean": each["HINCP"].round(),
                         "energy_cost_usd_per_year": (each["ELEP"] + each["GASP"].fillna(0) + each["FULP"].fillna(0)).round()
                         }).sort_values("income_mean").reset_index()


def main():
    import pandas as pd
    from tools.build_settlement import fetch
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=pathlib.Path, default=ROOT / ".cache" / "lead")
    a = ap.parse_args()
    a.cache.mkdir(parents=True, exist_ok=True)
    parts, files = [], []
    for fips, st in PILOTS.items():
        f = fetch(URL.format(st), a.cache)
        files.append({"url": URL.format(st), "sha256": hashlib.sha256(f.read_bytes()).hexdigest()})
        with zipfile.ZipFile(f) as z:
            d = pd.read_csv(z.open(f"{st} AMI Counties 2022.csv"), dtype={"FIP": str})
        t = bands(d[d.FIP.str.zfill(5) == fips])
        t.insert(0, "fips5", fips)
        parts.append(t)
    pd.concat(parts).to_csv(OUT / "energy_costs_lead.csv", index=False, lineterminator="\n")
    (OUT / "energy_costs_lead_meta.json").write_text(json.dumps(
        {"source": "DOE Low-Income Energy Affordability Data (LEAD), 2022 update", "license": "CC BY 4.0",
         "files": files}, indent=1) + "\n")


if __name__ == "__main__":
    main()
