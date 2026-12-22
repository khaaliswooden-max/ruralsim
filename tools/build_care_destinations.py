#!/usr/bin/env python3
"""Minutes to primary care and to obstetric care, separate from "the nearest hospital" (D-135).

    python3 tools/build_care_destinations.py [--cache DIR] [fips5 ...]

Destinations, from the CMS Provider of Services files (Q3 2026), active providers only:
- obstetric: short-term (subtype 01) and critical access (11) hospitals that report obstetric care
  by their own staff (OB_SRVC_CD 1 or 3). Code 2, "under arrangement", may be delivered elsewhere
  and does not count.
- primary: Rural Health Clinics and Federally Qualified Health Center sites. Private physician
  offices are in no public file with a location, so this is the nearest safety-net clinic.
Only name, city, state, provider number and the service code are kept; no contact field is read.

Addresses of institutions go to the Census geocoder. One it cannot match, or puts more than 15 km
outside the provider's own county, is placed at its town's centre (Census Gazetteer) and marked
"town"; if the town is not in the Gazetteer it is listed without a position and not used. Travel uses Census TIGER 2024 roads (all roads in the pilot county and every county that
touches it, primary and secondary roads beyond) with assumed speeds, so a trip can cross the county
line, which the in-county OSM graph of the emergency indicator cannot do.

Writes data/observed/care_<fips5>.json: the destinations and a field of minutes at road points.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import pathlib
import sys
import urllib.request
import zipfile

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.build_settlement import fetch  # noqa: E402
OUT = ROOT / "data" / "observed"
CMS = "https://data.cms.gov/sites/default/files/2026-10/"
HOSP = CMS + "e5a8afbb-a1f4-4d3b-bdb9-3968e194da0e/Hospital_and_other.DATA.Q3_2026.csv"
CLIN = CMS + "d7e32873-6bf0-4719-9048-376972900d5c/POS_iQIES.DATA.Q3_2026.csv"
TIGER = "https://www2.census.gov/geo/tiger/TIGER2024/"
GAZ = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_place_national.zip"
GEOCODER = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
PILOTS = ("01131", "16081", "20019", "54047")   # not Thurston NE (D-420)
RADIUS_M = {"obstetric": 160_000, "primary": 120_000}   # straight line from the middle of the county
KMH = {"S1100": 105, "S1200": 80, "S1400": 50, "S1630": 60, "S1640": 40}   # assumed, as in the OSM graph
OTHER_KMH = 20      # tracks and private roads, assumed
ACCESS_KMH = 40     # destination to the nearest mapped road, assumed


def is_obstetric(r: dict) -> bool:
    return (r["PGM_TRMNTN_CD"].strip() == "00" and r["PRVDR_CTGRY_SBTYP_CD"] in ("01", "11")
            and r["OB_SRVC_CD"].strip() in ("1", "3"))


def is_clinic(r: dict) -> bool:
    return r["pgm_trmntn_cd"].strip() == "00" and r["prvdr_type_id"].strip() in ("9", "15")


def destinations(cache) -> list[dict]:
    out = []
    with open(fetch(HOSP, cache), encoding="latin-1") as f:
        for r in csv.DictReader(f):
            if is_obstetric(r):
                out.append({"id": r["PRVDR_NUM"], "kind": "obstetric", "name": r["FAC_NAME"], "street": r["ST_ADR"],
                            "city": r["CITY_NAME"], "state": r["STATE_CD"], "zip": r["ZIP_CD"][:5],
                            "fips5": r["FIPS_STATE_CD"] + r["FIPS_CNTY_CD"].zfill(3)})
    with open(fetch(CLIN, cache), encoding="latin-1") as f:
        for r in csv.DictReader(f):
            if is_clinic(r):
                out.append({"id": r["prvdr_num"], "kind": "primary", "name": r["fac_name"], "street": r["st_adr"],
                            "city": r["city_name"], "state": r["state_cd"], "zip": r["zip_cd"][:5],
                            "fips5": r["fips_state_cd"].strip().zfill(2) + r["fips_cnty_cd"].strip().zfill(3)})
    return out


def geocode(rows: list[dict]) -> dict[str, tuple[float, float]]:
    buf = io.StringIO()
    w = csv.writer(buf)
    for i, r in enumerate(rows):
        w.writerow([i, r["street"], r["city"], r["state"], r["zip"]])
    b = "ruralsimboundary"
    body = (f'--{b}\r\nContent-Disposition: form-data; name="benchmark"\r\n\r\nPublic_AR_Current\r\n'
            f'--{b}\r\nContent-Disposition: form-data; name="addressFile"; filename="a.csv"\r\n'
            f'Content-Type: text/csv\r\n\r\n{buf.getvalue()}\r\n--{b}--\r\n').encode()
    raw = urllib.request.urlopen(urllib.request.Request(GEOCODER, data=body, headers={
        "Content-Type": f"multipart/form-data; boundary={b}", "User-Agent": "RuralSim/1.0"}), timeout=600).read()
    got = {}
    for r in csv.reader(io.StringIO(raw.decode())):
        if len(r) > 5 and r[2] == "Match":
            got[int(r[0])] = tuple(map(float, r[5].split(",")))
    return got


def towns(cache) -> dict[tuple[str, str], tuple[float, float]]:
    z = zipfile.ZipFile(fetch(GAZ, cache))
    out = {}
    for r in csv.DictReader(io.StringIO(z.read(z.namelist()[0]).decode("utf-8-sig")), delimiter="\t"):
        r = {k.strip(): v.strip() for k, v in r.items()}
        name = r["NAME"].rsplit(" ", 1)[0].upper()     # drop "city", "town", "CDP"
        out.setdefault((r["USPS"], name), (float(r["INTPTLONG"]), float(r["INTPTLAT"])))
    return out


def road_field(parts, sources, houses_box):
    """Minutes to the nearest source at every road vertex inside houses_box (projected metres)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    from scipy.spatial import cKDTree
    a = np.concatenate([p[0] for p in parts])
    b = np.concatenate([p[1] for p in parts])
    kmh = np.concatenate([p[2] for p in parts])
    nodes, inv = np.unique(np.concatenate([a, b]), axis=0, return_inverse=True)
    i, j = inv.ravel()[:len(a)], inv.ravel()[len(a):]
    w = np.hypot(*(a - b).T) / (kmh * 1000 / 60)
    keep = i != j
    n = len(nodes)
    # parallel edges: keep the fastest (coo would add them up)
    lo, hi = np.minimum(i, j)[keep], np.maximum(i, j)[keep]
    order = np.lexsort((w[keep], hi, lo))
    lo, hi, ww = lo[order], hi[order], np.maximum(w[keep][order], 1e-6)
    first = np.r_[True, (lo[1:] != lo[:-1]) | (hi[1:] != hi[:-1])]
    tree = cKDTree(nodes)
    inside = np.flatnonzero((nodes[:, 0] >= houses_box[0]) & (nodes[:, 0] <= houses_box[2])
                            & (nodes[:, 1] >= houses_box[1]) & (nodes[:, 1] <= houses_box[3]))
    out = {}
    for kind, xy in sources.items():
        if not len(xy):
            out[kind] = np.full(n, np.nan)
            continue
        d, k = tree.query(xy)
        acc = np.maximum(d * 1.4 / (ACCESS_KMH * 1000 / 60), 1e-6)
        # one extra node joined to every source by its access time: a single search finds the nearest
        s = np.full(len(xy), n)
        sl, sh, sw = np.r_[lo[first], k], np.r_[hi[first], s], np.r_[ww[first], acc]
        o = np.lexsort((sw, sh, sl))
        sl, sh, sw = sl[o], sh[o], sw[o]
        f = np.r_[True, (sl[1:] != sl[:-1]) | (sh[1:] != sh[:-1])]
        g = coo_matrix((sw[f], (sl[f], sh[f])), shape=(n + 1, n + 1)).tocsr()
        t = dijkstra(g, directed=False, indices=n)
        out[kind] = np.where(np.isfinite(t), t, np.nan)[:n]
    # A straight road has vertices only at its ends: add a point every 100 m along it, reached
    # from whichever end is quicker.
    mark = np.zeros(n, bool)
    mark[inside] = True
    e = mark[lo[first]] & mark[hi[first]]
    p, q, m = lo[first][e], hi[first][e], ww[first][e]
    steps = np.ceil(np.hypot(*(nodes[p] - nodes[q]).T) / 100).astype(int) - 1
    k = np.repeat(np.arange(len(p)), np.maximum(steps, 0))
    x = (np.arange(len(k)) - np.repeat(np.r_[0, np.cumsum(np.maximum(steps, 0))[:-1]], np.maximum(steps, 0)) + 1) \
        / (steps[k] + 1)
    mid = nodes[p[k]] + (nodes[q[k]] - nodes[p[k]]) * x[:, None]
    return np.r_[nodes[inside], mid], {
        kind: np.r_[t[inside], np.minimum(t[p[k]] + m[k] * x, t[q[k]] + m[k] * (1 - x))] for kind, t in out.items()}


def road_parts(us, me, mid, utm: str, cache) -> tuple[list, list[dict]]:
    """Road segments with assumed speeds: every road in the county and its neighbours, main roads out to the search radius."""
    import geopandas as gpd
    ring = us[us.geometry.distance(me) < 1].GEOID
    states = sorted(set(us[us.d <= max(RADIUS_M.values())].STATEFP))
    urls = [TIGER + f"ROADS/tl_2024_{g}_roads.zip" for g in ring] + \
           [TIGER + f"PRISECROADS/tl_2024_{s}_prisecroads.zip" for s in states]
    parts, files = [], []
    for u in urls:
        p = fetch(u, cache)
        files.append({"url": u, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
        g = gpd.read_file(p, columns=["MTFCC"]).to_crs(utm)
        g = g[g.geometry.distance(mid) <= max(RADIUS_M.values())].explode(index_parts=False)
        xy = g.geometry.get_coordinates()
        row = np.repeat(np.arange(len(g)), g.geometry.count_coordinates())
        c = np.round(xy.to_numpy(), 1)
        same = row[1:] == row[:-1]
        k = g.MTFCC.map(KMH).fillna(OTHER_KMH).to_numpy(float)[row[1:]]
        parts.append((c[:-1][same], c[1:][same], k[same]))
    return parts, files


def grid_points(nodes) -> np.ndarray:
    """A road point every 200 m is enough to place a household: the index of the one nearest each cell's middle."""
    cell = np.floor(nodes / 200).astype(int)
    off = np.hypot(*(nodes / 200 - cell - 0.5).T)
    o = np.lexsort((off, cell[:, 1], cell[:, 0]))
    return o[np.r_[True, (np.diff(cell[o], axis=0) != 0).any(1)]]


def build(fips: str, dest: list[dict], cache: pathlib.Path) -> dict:
    import geopandas as gpd
    import pyproj
    from shapely.geometry import Point
    world = next((ROOT / "worlds").glob(f"{fips}_*"))
    tm = json.loads((world / "viewer_data/terrain_meta.json").read_text())
    ox, oy = pyproj.Transformer.from_crs(4326, tm["utm"], always_xy=True).transform(*tm["enu_origin_deg"])
    us = gpd.read_file(fetch(TIGER + "COUNTY/tl_2024_us_county.zip", cache), columns=["GEOID", "STATEFP"]).to_crs(tm["utm"])
    me = us[us.GEOID == fips].geometry.iloc[0]
    mid = me.centroid
    us["d"] = us.geometry.distance(mid)
    near = {k: set(us[us.d <= r].GEOID) for k, r in RADIUS_M.items()}
    cand = [r for r in dest if r["fips5"] in near[r["kind"]]]
    got = geocode(cand)
    fwd = pyproj.Transformer.from_crs(4326, tm["utm"], always_xy=True)
    town, shp = towns(cache), us.set_index("GEOID").geometry
    for i, r in enumerate(cand):
        r["xy"], r["placed"] = None, "none"
        for how, ll in (("address", got.get(i)), ("town", town.get((r["state"], r["city"].strip().upper())))):
            if ll:
                xy = fwd.transform(*ll)
                if shp[r["fips5"]].distance(Point(xy)) <= 15_000:
                    r["xy"], r["placed"] = xy, how
                    break
    parts, files = road_parts(us, me, mid, tm["utm"], cache)
    src = {k: np.array([r["xy"] for r in cand if r["kind"] == k and r["xy"]]).reshape(-1, 2) for k in RADIUS_M}
    x0, y0, x1, y1 = me.bounds
    nodes, t = road_field(parts, src, (x0 - 2000, y0 - 2000, x1 + 2000, y1 + 2000))
    keep = grid_points(nodes)
    n2 = lambda v: None if np.isnan(v) else round(float(v), 1)   # noqa: E731
    pts = [[round(float(x - ox)), round(float(y - oy)), n2(p), n2(b)] for (x, y), p, b in
           zip(nodes[keep], t["primary"][keep], t["obstetric"][keep])]
    pub = [{k: r[k] for k in ("id", "kind", "name", "city", "state", "placed")} |
           {"pos": None if r["xy"] is None else [round(r["xy"][0] - ox), round(r["xy"][1] - oy)]} for r in cand]
    return {"fips5": fips, "vintage": "CMS Provider of Services Q3 2026; TIGER 2024",
            "retrieved": dt.date.today().isoformat(), "license": "public domain (CMS, U.S. Census Bureau)",
            "speeds_kmh_assumed": KMH | {"other": OTHER_KMH}, "radius_m": RADIUS_M,
            "sources": [{"url": u, "sha256": hashlib.sha256(fetch(u, cache).read_bytes()).hexdigest()}
                        for u in (HOSP, CLIN, GAZ)] + files,
            "destinations": pub, "point_columns": ["x", "y", "primary_min", "obstetric_min"], "points": pts}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fips", nargs="*")
    ap.add_argument("--cache", type=pathlib.Path, default=ROOT / ".cache" / "care")
    a = ap.parse_args()
    a.cache.mkdir(parents=True, exist_ok=True)
    dest = destinations(a.cache)
    for f in a.fips or PILOTS:
        d = build(f, dest, a.cache)
        (OUT / f"care_{f}.json").write_text(json.dumps(d, separators=(",", ":")))
        for k in RADIUS_M:
            c = [r for r in d["destinations"] if r["kind"] == k]
            v = np.array([p[2 if k == "primary" else 3] or np.nan for p in d["points"]], float)
            print(f, k, len(c), "sites,", sum(r["placed"] == "town" for r in c), "at town centre,",
                  sum(r["pos"] is None for r in c), "not placed; road-point minutes p50/p90/max",
                  *np.round(np.nanpercentile(v, [50, 90, 100])), "| no route", f"{np.isnan(v).mean():.1%}")


if __name__ == "__main__":
    main()
