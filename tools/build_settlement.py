#!/usr/bin/env python3
"""Where a county's people live, for placing synthetic households (D-136).

    python3 tools/build_settlement.py [--cache DIR] [fips5 ...]

Mapped buildings are too few (241 in Wilcox AL, 508 in Chautauqua KS) and count barns as homes.
Instead:
- how many: 2020 Census block populations, joined into neighbourhoods of at least 50 residents
  before anything is written. No block count, and no count from 1 to 10, reaches the output. (The
  Census Bureau adds noise to block counts, so single blocks would not deserve trust anyway.)
- where inside a neighbourhood: points every 100 m along local streets and state roads (TIGER 2024)
  that touch one of its inhabited blocks, equally likely. That last step is an assumption, tagged.
Spreading whole block groups along their roads was tried first and failed its check: it put 13% of
Chautauqua's households in incorporated places, where 54% of residents live (D-136).
Public domain (U.S. Census Bureau).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import urllib.request

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "observed"
PILOTS = ("01131", "16081", "20019", "54047")   # not Thurston NE (D-420)
TIGER = "https://www2.census.gov/geo/tiger/TIGER2024/"
STEP_M = 100
MIN_PEOPLE = 50
EDGE_M = 30       # a road is often the line between two blocks


def fetch(url: str, cache: pathlib.Path) -> pathlib.Path:
    f = cache / url.rsplit("/", 1)[1]
    if not f.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "RuralSim/1.0"})
        f.write_bytes(urllib.request.urlopen(req, timeout=600).read())
    return f


def neighbourhoods(xy: np.ndarray, pop: np.ndarray, minimum: int = MIN_PEOPLE) -> np.ndarray:
    """Join blocks until every group holds `minimum` people: the smallest group goes to the one
    whose centre is nearest, again and again. Returns a group number per block."""
    label = np.arange(len(pop))
    c, p = xy.astype(float).copy(), pop.astype(float).copy()
    live = np.ones(len(pop), bool)
    while live.sum() > 1:
        i = np.flatnonzero(live)[np.argmin(p[live])]
        if p[i] >= minimum:
            break
        d = np.hypot(*(c - c[i]).T)
        d[~live] = np.inf
        d[i] = np.inf
        j = int(np.argmin(d))
        c[j] = (c[j] * p[j] + c[i] * p[i]) / (p[j] + p[i])
        p[j] += p[i]
        live[i] = False
        label[label == i] = j
    return np.unique(label, return_inverse=True)[1]


def build(fips: str, cache: pathlib.Path) -> dict:
    import geopandas as gpd
    import pyproj
    import shapely
    world = next((ROOT / "worlds").glob(f"{fips}_*"))
    tm = json.loads((world / "viewer_data/terrain_meta.json").read_text())
    ox, oy = pyproj.Transformer.from_crs(4326, tm["utm"], always_xy=True).transform(*tm["enu_origin_deg"])
    urls = [TIGER + f"TABBLOCK20/tl_2024_{fips[:2]}_tabblock20.zip", TIGER + f"ROADS/tl_2024_{fips}_roads.zip"]
    blk_f, road_f = (fetch(u, cache) for u in urls)
    blk = gpd.read_file(blk_f, columns=["GEOID20", "POP20", "COUNTYFP20"],
                        where=f"COUNTYFP20 = '{fips[2:]}' AND POP20 > 0").to_crs(tm["utm"])
    roads = gpd.read_file(road_f, columns=["MTFCC"]).to_crs(tm["utm"])
    lines = np.asarray(roads[roads.MTFCC.isin(["S1200", "S1400"])].explode(index_parts=False).geometry.values)
    n = np.maximum(np.ceil(shapely.length(lines) / STEP_M).astype(int), 1)
    k = np.repeat(np.arange(len(lines)), n)
    j = np.arange(len(k)) - np.repeat(np.r_[0, np.cumsum(n)[:-1]], n)
    pts = shapely.line_interpolate_point(lines[k], (j + 0.5) / n[k], normalized=True)
    hit, b = shapely.STRtree(np.asarray(blk.geometry.values)).query(pts, predicate="dwithin", distance=EDGE_M)
    # a block with no road point within reach is joined with its people to a neighbour that has one
    reach = np.unique(b)
    pop, mid = blk.POP20.to_numpy(float), shapely.get_coordinates(shapely.centroid(np.asarray(blk.geometry.values)))
    group = np.full(len(blk), -1)
    group[reach] = neighbourhoods(mid[reach], pop[reach])
    lost = np.flatnonzero(group < 0)
    for i in lost:
        group[i] = group[reach[np.argmin(np.hypot(*(mid[reach] - mid[i]).T))]]
    people = np.bincount(group, weights=pop).astype(int)
    pairs = np.unique(np.c_[hit, group[b]], axis=0)      # a point may front two neighbourhoods
    xy = shapely.get_coordinates(pts)[pairs[:, 0]] - (ox, oy)
    return {"fips5": fips, "vintage": "2020 Census population; TIGER 2024 roads and blocks",
            "license": "public domain (U.S. Census Bureau)", "step_m": STEP_M,
            "sources": [{"url": u, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
                        for u, f in zip(urls, (blk_f, road_f))],
            "min_people": MIN_PEOPLE, "people": people.tolist(),
            "point_columns": ["x", "y", "neighbourhood"],
            "points": [[round(float(x)), round(float(y)), int(i)] for (x, y), i in zip(xy, pairs[:, 1])]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fips", nargs="*")
    ap.add_argument("--cache", type=pathlib.Path, default=ROOT / ".cache" / "care")
    a = ap.parse_args()
    a.cache.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for f in a.fips or PILOTS:
        d = build(f, a.cache)
        (OUT / f"settlement_{f}.json").write_text(json.dumps(d, separators=(",", ":")))
        p = d["people"]
        print(f, len(p), "neighbourhoods, population", sum(p), "smallest", min(p), "|", len(d["points"]), "points")


if __name__ == "__main__":
    main()
