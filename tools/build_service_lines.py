#!/usr/bin/env python3
"""Who loses access, and by how many minutes, if the county hospital stops offering a service line (D-214).

    python3 tools/build_service_lines.py [--cache DIR] [fips5 ...]

For each scored pilot: minutes from every road point to the nearest hospital offering the line, with and without
the county's own hospital, then the same for synthetic homes. Lines come from what each hospital reports to CMS
(Provider of Services, Q3 2026). Writes site/data/evidence/hospital_<fips5>.json: summaries, and a map of 2 km
squares holding road-point medians. No home's position is written.

Grade: SPECULATIVE. No public file records where residents went after a closure, so nothing here has been back-tested.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import build_care_destinations as care  # noqa: E402

OUT = ROOT / "site" / "data" / "evidence"
OWN = ("1", "3")            # by the hospital's own staff; "2", under arrangement, may be elsewhere and does not count
LINES = {                   # line: (name, provider subtypes, POS field or None for a licensed acute hospital)
    "emergency": ("Emergency care", ("01", "11", "28"), "DCTD_ER_SRVC_CD"),
    "inpatient": ("Inpatient stays", ("01", "11"), None),
    "surgery": ("Surgery", ("01", "11", "28"), "OPRTG_ROOM_SRVC_CD"),
    "obstetrics": ("Childbirth", ("01", "11"), "OB_SRVC_CD"),
}
LOCAL = {"01131": "010781", "16081": "131313", "20019": "171318", "54047": "510086"}   # the county's one open hospital
RADIUS_M = 160_000
SEEDS = 20
PACE = (1.25, 1 / 1.2)      # travel times if every assumed speed is 20% too fast, or 20% too slow
CELL = 2000
WORST = 0.10


def proper(s: str) -> str:
    """CMS writes names in capitals. Title case, except short words without a vowel (SCK, CHI stays Chi) and joining words."""
    out = [w if not re.search("[AEIOUY]", w.upper()) and w.isalpha() and w not in ("ST", "MT", "DR") else w.capitalize() for w in s.strip().split()]
    return " ".join(w.lower() if i and w in ("Of", "And", "The", "At", "For") else w for i, w in enumerate(out))


def offers(r: dict, line: str) -> bool:
    _, kinds, field = LINES[line]
    return (r["PGM_TRMNTN_CD"].strip() == "00" and r["PRVDR_CTGRY_SBTYP_CD"] in kinds
            and (field is None or r[field].strip() in OWN))


def hospitals(cache) -> list[dict]:
    out = []
    with open(care.fetch(care.HOSP, cache), encoding="latin-1") as f:
        for r in csv.DictReader(f):
            lines = [k for k in LINES if offers(r, k)]
            if lines:
                out.append({"id": r["PRVDR_NUM"], "name": proper(r["FAC_NAME"]), "street": r["ST_ADR"], "city": r["CITY_NAME"].strip().title(),
                            "state": r["STATE_CD"], "zip": r["ZIP_CD"][:5], "fips5": r["FIPS_STATE_CD"] + r["FIPS_CNTY_CD"].zfill(3),
                            "surveyed": r["CRTFCTN_DT"], "lines": lines})
    return out


def summary(before: np.ndarray, after: np.ndarray) -> dict:
    """One draw of homes. Worst-off tenth: the homes that gain the most minutes."""
    ok = np.isfinite(before) & np.isfinite(after)
    b, a = before[ok], after[ok]; add = a - b
    n = max(1, round(WORST * len(a))); w = np.argsort(-add, kind="stable")[:n]
    return {"worst_added": add[w].mean(), "worst_before": b[w].mean(), "worst_after": a[w].mean(),
            "median_added": np.median(add), "median_before": np.median(b), "median_after": np.median(a),
            "longest_before": np.sort(b)[-n:].mean(), "longest_after": np.sort(a)[-n:].mean(),
            "affected": (add >= 1).mean(), "past30": ((a > 30) & (b <= 30)).mean(), "past60": ((a > 60) & (b <= 60)).mean(),
            "over30_after": (a > 30).mean(), "no_route": 1 - ok.mean()}


def spread(draws: list[tuple[np.ndarray, np.ndarray]]) -> dict:
    """Middle value over the draws, and a range that also lets every road be 20% slower or faster than assumed."""
    mid = [summary(b, a) for b, a in draws]
    alt = mid + [summary(b * p, a * p) for b, a in draws for p in PACE]
    return {k: [round(float(np.median([m[k] for m in mid])), 3), round(float(min(m[k] for m in alt)), 3),
                round(float(max(m[k] for m in alt)), 3)] for k in mid[0]}


def towns(world: pathlib.Path) -> list[tuple[str, float, float]]:
    p = json.loads((world / "viewer_data" / "places.json").read_text())
    return [(t["name"], *t["pos"][:2]) for t in p["towns"]]


def build(fips: str, hosp: list[dict], cache: pathlib.Path) -> dict:
    import geopandas as gpd
    import pyproj
    from scipy.spatial import cKDTree
    from shapely.geometry import Point
    from tools.harness import households
    world = next((ROOT / "worlds").glob(f"{fips}_*"))
    tm = json.loads((world / "viewer_data/terrain_meta.json").read_text()); utm = tm["utm"]
    fwd = pyproj.Transformer.from_crs(4326, utm, always_xy=True)
    ox, oy = fwd.transform(*tm["enu_origin_deg"])
    us = gpd.read_file(care.fetch(care.TIGER + "COUNTY/tl_2024_us_county.zip", cache), columns=["GEOID", "STATEFP"]).to_crs(utm)
    me = us[us.GEOID == fips].geometry.iloc[0]; mid = me.centroid
    us["d"] = us.geometry.distance(mid)
    near = set(us[us.d <= RADIUS_M].GEOID); shp = us.set_index("GEOID").geometry
    cand = [dict(r) for r in hosp if r["fips5"] in near]
    got, town = care.geocode(cand), care.towns(cache)
    for i, r in enumerate(cand):
        r["xy"], r["placed"] = None, "none"
        for how, ll in (("address", got.get(i)), ("town", town.get((r["state"], r["city"].upper())))):
            if ll and shp[r["fips5"]].distance(Point(fwd.transform(*ll))) <= 15_000:
                r["xy"], r["placed"] = fwd.transform(*ll), how
                break
    local = next(r for r in cand if r["id"] == LOCAL[fips])
    parts, files = care.road_parts(us, me, mid, utm, cache)
    src = {}
    for k in LINES:
        on = [r for r in cand if r["xy"] and k in r["lines"]]
        src[k, "before"] = np.array([r["xy"] for r in on]).reshape(-1, 2)
        src[k, "after"] = np.array([r["xy"] for r in on if r is not local]).reshape(-1, 2)
        for r in on:                                   # one search per hospital, to name where people would go
            if np.hypot(r["xy"][0] - mid.x, r["xy"][1] - mid.y) <= 110_000 and r is not local:
                src["one", r["id"]] = np.array([r["xy"]])
    x0, y0, x1, y1 = me.bounds
    nodes, t = care.road_field(parts, src, (x0 - 2000, y0 - 2000, x1 + 2000, y1 + 2000))
    keep = care.grid_points(nodes); nodes = nodes[keep] - [ox, oy]; t = {k: v[keep] for k, v in t.items()}
    tree = cKDTree(nodes)
    homes = []
    for s in range(SEEDS):
        hh = households.make_households(fips, n=2000, seed=s)
        d, i = tree.query(hh[["x", "y"]].to_numpy())
        homes.append((hh[["x", "y"]].to_numpy(), i, d * 1.4 / (5000 / 60)))   # the walk to the road, at 5 km/h
    names = towns(world); T = cKDTree([n[1:] for n in names])
    inside = np.array([me.contains(Point(x + ox, y + oy)) for x, y in nodes])
    cell = np.floor(nodes / CELL).astype(int)
    out = {}
    for k, (label, _, field) in LINES.items():
        has = k in local["lines"]
        B, A = t[k, "before"], t[k, "after"]
        o = {"label": label, "offered_here": has, "field": field or "open short-term or critical access hospital"}
        o["result"] = spread([(B[i] + w, A[i] + w) for _, i, w in homes])
        xy, i, w = homes[0]
        if has:
            add = A[i] - B[i]; ok = np.isfinite(add); order = np.argsort(-np.where(ok, add, -1), kind="stable")[:round(WORST * len(add))]
            near_t = [names[j][0] for j in T.query(xy[order])[1]]
            o["worst_near"] = [[n, round(near_t.count(n) / len(near_t), 2)] for n in sorted(set(near_t), key=lambda n: -near_t.count(n))
                               if near_t.count(n) / len(near_t) >= .1][:4]
            ids = [r for r in cand if ("one", r["id"]) in t and k in r["lines"]]
            M = np.array([t["one", r["id"]][i] for r in ids]); M[~np.isfinite(M)] = np.inf
            to = M.argmin(0)
            go = [(ids[j]["name"], ids[j]["city"], ids[j]["state"], ids[j]["placed"], float((to == j).mean())) for j in set(to)]
            o["next_nearest"] = [[*g[:4], round(g[4], 2)] for g in sorted(go, key=lambda g: -g[4]) if g[4] >= .05]
        cells = {}
        for c, b, a, ins in zip(map(tuple, cell), B, A, inside):
            if ins and np.isfinite(a) and np.isfinite(b):
                cells.setdefault(c, []).append((b, a))
        o["cells"] = [[int(c[0]), int(c[1]), *(round(float(v)) for v in np.median(np.array(v), axis=0))] for c, v in sorted(cells.items())]
        out[k] = o
    poly = max(me.geoms, key=lambda g: g.area) if me.geom_type == "MultiPolygon" else me
    ring = [[round(x - ox), round(y - oy)] for x, y in poly.simplify(150).exterior.coords]
    return {"fips5": fips, "grade": "SPECULATIVE", "built": dt.date.today().isoformat(),
            "hospital": {**{x: local[x] for x in ("id", "name", "city", "state", "surveyed", "placed")}, "pos": [round(local["xy"][0] - ox), round(local["xy"][1] - oy)]},
            "homes": 2000, "draws": SEEDS, "pace": "20% slower to 20% faster than assumed", "cell_m": CELL, "outline": ring,
            "towns": [[n, round(x), round(y)] for n, x, y in names if me.contains(Point(x + ox, y + oy))],
            "sources": [{"name": "CMS Provider of Services, Q3 2026", "url": care.HOSP}, {"name": "Census TIGER roads, 2024", "url": care.TIGER}],
            "road_files": len(files), "lines": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fips", nargs="*"); ap.add_argument("--cache", type=pathlib.Path, default=ROOT / ".cache" / "care")
    a = ap.parse_args(); a.cache.mkdir(parents=True, exist_ok=True); OUT.mkdir(parents=True, exist_ok=True)
    hosp = hospitals(a.cache)
    for f in a.fips or care.PILOTS:
        d = build(f, hosp, a.cache)
        (OUT / f"hospital_{f}.json").write_text(json.dumps(d, separators=(",", ":")) + "\n")
        for k, v in d["lines"].items():
            r = v["result"]; print(f, k, "here" if v["offered_here"] else "NOT HERE", {x: r[x] for x in ("worst_added", "worst_after", "median_before", "median_after", "past30", "past60")}, v.get("next_nearest"), v.get("worst_near"))


if __name__ == "__main__":
    main()
