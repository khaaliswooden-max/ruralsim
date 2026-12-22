#!/usr/bin/env python3
"""Days under a health-based drinking-water violation, per system, for the scored pilots (D-133).

    python3 tools/build_water_violations.py          # writes data/observed/water_<fips5>.json

Inputs: the pilots' EPA SDWIS violation files already in the repository
(worlds/*/layers_raw/water_systems/) and EPA's Public Water System Service Areas v3 polygons.

Per active community system and calendar year, it counts the days covered by at least one
health-based violation (is_health_based_ind = Y). Overlapping violations count once.
- Start: compl_per_begin_date.
- End: compl_per_end_date; else the return-to-compliance date; else the end of the window, because
  EPA still lists the violation as open.
Service areas are simplified to 30 m and kept in the viewer's ENU metres. No contact field is read.
Public domain (U.S. EPA).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib
import sys
import urllib.parse
import urllib.request

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "observed"
YEARS = range(2021, 2026)   # the last five complete calendar years
AREAS = ("https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/"
         "Water_System_Boundaries/FeatureServer/0/query")
PILOTS = ("01131", "16081", "20019", "54047")   # Thurston NE: no score on reservation land (D-420)
DAY = dt.timedelta(days=1)


def _d(v) -> dt.date | None:
    return None if v is None or pd.isna(v) else dt.date.fromisoformat(str(v)[:10])


def days_by_year(viol: pd.DataFrame, years=YEARS) -> dict[int, int]:
    """Days in each year under at least one violation (union of the intervals)."""
    last = dt.date(max(years), 12, 31)
    days = set()
    for v in viol.itertuples():
        a = _d(v.compl_per_begin_date)
        if a is None:
            continue
        b = _d(v.compl_per_end_date) or _d(v.rtc_date) or last
        a, b = max(a, dt.date(min(years), 1, 1)), min(b, last)
        while a <= b:
            days.add(a)
            a += DAY
    return {y: sum(d.year == y for d in days) for y in years}


def service_areas(ids: list[str]) -> tuple[dict, str]:
    q = {"where": "PWSID IN (" + ",".join(f"'{i}'" for i in ids) + ")", "outFields": "PWSID,Data_Provider_Type",
         "outSR": 4326, "f": "geojson"}
    raw = urllib.request.urlopen(urllib.request.Request(
        AREAS, data=urllib.parse.urlencode(q).encode(),
        headers={"User-Agent": "RuralSim/1.0 (+https://www.ruralsim.io; county twin build)"}), timeout=120).read()
    d = json.loads(raw)
    if d.get("exceededTransferLimit") or (d.get("properties") or {}).get("exceededTransferLimit"):
        raise RuntimeError("EPA service areas truncated")
    return {f["properties"]["PWSID"]: f for f in d["features"]}, hashlib.sha256(raw).hexdigest()


def build(fips: str) -> dict:
    import numpy as np
    import pyproj
    import shapely
    from shapely.geometry import mapping, shape
    world = next((ROOT / "worlds").glob(f"{fips}_*"))
    src = next((world / "layers_raw/water_systems").glob("sdwis_violations_*.csv"))
    retrieved = json.loads((src.parent / "_meta.json").read_text())["retrieved_utc"][:10]
    v = pd.read_csv(src, low_memory=False, dtype={"pwsid": str})
    s = pd.read_csv(src.with_name(src.name.replace("violations", "systems")), dtype={"pwsid": str})
    active = s[(s.pws_activity_code == "A") & (s.pws_type_code == "CWS")].pwsid.unique().tolist()
    areas, sha = service_areas(active)
    tm = json.loads((world / "viewer_data/terrain_meta.json").read_text())
    fwd = pyproj.Transformer.from_crs("EPSG:4326", tm["utm"], always_xy=True)
    ox, oy = fwd.transform(*tm["enu_origin_deg"])

    def enu(c):
        a, b = fwd.transform(c[:, 0], c[:, 1])
        return np.column_stack([a - ox, b - oy])
    systems = {}
    for w in sorted(active):
        h = v[(v.pwsid == w) & (v.is_health_based_ind == "Y")]
        systems[w] = {"days_by_year": days_by_year(h), "health_violations_all_time": int(len(h)), "area": None}
        if w in areas:
            g = shapely.transform(shape(areas[w]["geometry"]), enu).buffer(0).simplify(30)
            systems[w]["area_source"] = areas[w]["properties"]["Data_Provider_Type"]
            systems[w]["area"] = json.loads(json.dumps(mapping(g)), parse_float=lambda x: round(float(x)))
    return {"fips5": fips, "years": list(YEARS), "retrieved": retrieved,
            "sources": {"violations": {"name": "EPA SDWIS via Envirofacts", "file": str(src.relative_to(ROOT)),
                                       "sha256": hashlib.sha256(src.read_bytes()).hexdigest()},
                        "service_areas": {"name": "EPA Public Water System Service Areas v3", "url": AREAS,
                                          "sha256": sha, "retrieved": dt.date.today().isoformat()}},
            "license": "public domain (U.S. EPA)", "systems": systems}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for f in sys.argv[1:] or PILOTS:
        d = build(f)
        (OUT / f"water_{f}.json").write_text(json.dumps(d, separators=(",", ":")))
        print(f, {k: (sum(x["days_by_year"].values()), x["area"] is not None) for k, x in d["systems"].items()})


if __name__ == "__main__":
    main()
