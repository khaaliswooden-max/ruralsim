#!/usr/bin/env python3
"""Mirror EIA-861 distribution reliability, 2021 to 2025, for every reporting utility (D-134).

    python3 tools/mirror_eia_reliability.py [--cache DIR]

Writes data/observed/eia861_reliability.csv (one row per utility, state and year),
eia861_county_utilities.csv (which utilities EIA lists in each scored pilot county) and
eia861_reliability_meta.json (url, sha256 and size of each source file).

SAIDI is the minutes the average customer was without power in the year, major event days included,
because those are the outages people live through. A utility reports under the IEEE standard or
"other"; the column used is recorded. "." means not reported and stays blank. Utilities on the
short form (mostly small co-ops) do not report reliability at all. Public domain (U.S. EIA).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import pathlib
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "observed"
YEARS = range(2021, 2026)
BASE = "https://www.eia.gov/electricity/data/eia861/"
PILOTS = {("AL", "Wilcox"): "01131", ("ID", "Teton"): "16081", ("KS", "Chautauqua"): "20019",
          ("WV", "McDowell"): "54047"}


def url(y: int) -> str:
    return BASE + (f"zip/f861{y}.zip" if y == max(YEARS) else f"archive/zip/f861{y}.zip")


def num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse(row) -> dict | None:
    """One utility row, or None for headers. IEEE figures win; 'other standard' is the fallback."""
    if len(row) < 24 or not isinstance(row[0], (int, float)) or row[1] is None:
        return None
    for std, a, b, cust in (("IEEE", 5, 8, 14), ("other", 17, 20, 23)):
        if num(row[a]) is not None:
            return {"year": int(row[0]), "utility_id": str(row[1]).strip(), "utility": str(row[2]).strip(),
                    "state": row[3], "ownership": row[4], "standard": std, "saidi_min_with_med": num(row[a]),
                    "saidi_min_without_med": num(row[b]), "saifi_with_med": num(row[a + 1]), "customers": num(row[cust])}
    return None


def main():
    import openpyxl
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=pathlib.Path, default=ROOT / ".cache" / "eia861")
    cache = ap.parse_args().cache
    cache.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    rows, terr, files = [], [], []
    for y in YEARS:
        f = cache / f"f861{y}.zip"
        if not f.exists():
            f.write_bytes(urllib.request.urlopen(urllib.request.Request(
                url(y), headers={"User-Agent": "RuralSim/1.0"}), timeout=300).read())
        raw = f.read_bytes()
        files.append({"year": y, "url": url(y), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
        z = zipfile.ZipFile(io.BytesIO(raw))

        def sheet(prefix):
            n = next(x for x in z.namelist() if x.startswith(prefix))
            return openpyxl.load_workbook(io.BytesIO(z.read(n)), read_only=True).worksheets[0].iter_rows(values_only=True)
        rows += [p for p in map(parse, sheet("Reliability")) if p]
        if y == max(YEARS):
            terr = [{"fips5": PILOTS[r[4], r[5]], "utility_id": str(r[1]), "utility": r[2],
                     "short_form": r[3] or "", "year": y} for r in sheet("Service_Territory") if (r[4], r[5]) in PILOTS]
    for name, data in (("eia861_reliability.csv", rows), ("eia861_county_utilities.csv", terr)):
        with open(OUT / name, "w", newline="") as fh:
            w = csv.DictWriter(fh, list(data[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(data)
    (OUT / "eia861_reliability_meta.json").write_text(json.dumps(
        {"source": "U.S. EIA, Form EIA-861 annual data files", "license": "public domain (U.S. EIA)",
         "rows": len(rows), "files": files}, indent=1) + "\n")
    print(len(rows), "rows;", len(terr), "pilot utilities")


if __name__ == "__main__":
    main()
