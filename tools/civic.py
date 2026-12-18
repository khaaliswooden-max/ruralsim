#!/usr/bin/env python3
"""Public civic data for the county viewer: D-070 step 3 (D-073).

    python3 tools/civic.py 31173 --bdc-dir <dir>     # fetch layers_raw/civic/ for a built world, then build
    python3 tools/civic.py 31173 --build-only        # rebuild areas.json and places.json from layers_raw/civic/

Four public sources, each published by a federal agency:

    towns        Census Bureau population estimates for incorporated places (Vintage 2024,
                 sub-est2024.csv), and town limits from the Census cartographic boundary file
                 (cb_2024_us_place_500k). Vintage 2024 matches the county headline (D-069), so a
                 town and its county are never compared across two vintages. Census-designated
                 places (CDPs) get limits but no annual estimate: the Bureau publishes none.
    territories  electric retail service territories (HIFLD, as republished by NTIA's National
                 Broadband Availability Map). Approximate outlines; the federal file says so.
                 Only ID, name, type and dates are read: never the address, phone or web fields.
    ems          USGS National Structures Dataset, "Fire Stations/EMS Stations" and "Ambulance
                 Services". Name and point only.
    fiber        FCC Broadband Data Collection fiber availability per H3 resolution-8 hexagon
                 (about 0.7 km2), from the R2 mirror tools/mirror_bdc_fiber.py writes. A hexagon
                 with fewer than FIBER_MIN locations is not drawn: it could single out a home.
                 Those locations still count in the county total.

Fetched files go to layers_raw/civic/ (fetch()). build() writes viewer_data/areas.json (outlines
and hexagons, loaded by the viewer only when a layer that needs them is turned on) and returns the
layer_meta entries; tools/places.py reads layers_raw/civic/ for town populations and EMS points.
No address, parcel, owner, contact name, e-mail or phone number is read into any file (D-111,
D-431); on tribal land only these federal facts appear, with no score or ranking (D-420).
"""
from __future__ import annotations

import csv, datetime as dt, io, json, pathlib, sys, time, urllib.parse, urllib.request, zipfile

PEP_URL = "https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/cities/totals/sub-est2024.csv"
PEP_VINTAGE = "Vintage 2024"
PLACES_URL = "https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_place_500k.zip"
TERRITORY_URL = ("https://services3.arcgis.com/OYP7N6mAJJCyH6hd/arcgis/rest/services/"
                 "Electric_Retail_Service_Territories_HIFLD/FeatureServer/0/query")
EMS_URL = "https://carto.nationalmap.gov/arcgis/rest/services/structures/MapServer/{layer}/query"
EMS_LAYERS = {15: "Ambulance service", 16: "Fire / EMS station"}
UA = "RuralSim/1.0 (+https://www.ruralsim.io; county twin build)"

FIBER_MIN = 5            # hexagons with fewer fiber locations are counted, never drawn
TERRITORY_MIN_SHARE = 0.0005  # under this share of the county a territory is a boundary sliver (a village's own utility still passes)
SIMPLIFY_M = 25.0        # outline simplification in metres: display only


def _get(url: str, params: dict | None = None, tries: int = 4, timeout: int = 120) -> bytes:
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
                return r.read()
        except Exception:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))
    raise RuntimeError("unreachable")


def _arcgis(url: str, bbox: tuple, fields: str, extra: dict | None = None) -> dict:
    """Every feature intersecting a lon/lat box, as GeoJSON in EPSG:4326, paged."""
    feats, offset = [], 0
    while True:
        p = {"geometry": ",".join(f"{v:.5f}" for v in bbox), "geometryType": "esriGeometryEnvelope",
             "inSR": 4326, "outSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": fields,
             "returnGeometry": "true", "resultOffset": offset, "resultRecordCount": 1000, "f": "geojson", **(extra or {})}
        d = json.loads(_get(url, p))
        if "error" in d:
            raise RuntimeError(f"{url}: {d['error']}")
        page = d.get("features", [])
        feats += page
        if len(page) < 1000 and not d.get("exceededTransferLimit") and not (d.get("properties") or {}).get("exceededTransferLimit"):
            break
        offset += len(page)
    return {"type": "FeatureCollection", "features": feats}


class Sources:
    """National files, downloaded once per run and shared by every county."""

    def __init__(self, cache: pathlib.Path, bdc_dir: pathlib.Path | None = None, bdc_reader=None):
        self.cache = cache
        cache.mkdir(parents=True, exist_ok=True)
        self.bdc_dir, self.bdc_reader = bdc_dir, bdc_reader
        self._pep = self._places = self._fiber = None

    def _file(self, url: str) -> pathlib.Path:
        p = self.cache / url.rsplit("/", 1)[1]
        if not p.exists():
            p.write_bytes(_get(url, timeout=600))
        return p

    def pep(self) -> list[dict]:
        if self._pep is None:
            raw = self._file(PEP_URL).read_bytes().decode("latin-1")
            self._pep = [r for r in csv.DictReader(io.StringIO(raw)) if r["SUMLEV"] in ("050", "157", "162")]
        return self._pep

    def places(self):
        if self._places is None:
            import geopandas as gpd
            self._places = gpd.read_file(self._file(PLACES_URL))
        return self._places

    def fiber_path(self):
        """(as_of, path) of fiber_h3.parquet: a local mirror directory, or a reader callable; (None, None) if neither."""
        if self._fiber is None:
            if self.bdc_reader is not None:
                self._fiber = self.bdc_reader()
            elif self.bdc_dir is not None:
                path = sorted(self.bdc_dir.glob("*/fiber_h3.parquet"))[-1]
                self._fiber = (path.parent.name, path)
            else:
                self._fiber = (None, None)
        return self._fiber

    def fiber(self, fips5: str) -> tuple[str | None, list]:
        """One county's hexagons, read straight from the parquet (the national file is 5 M rows)."""
        import duckdb
        as_of, path = self.fiber_path()
        if path is None:
            return None, []
        rows = duckdb.connect().execute("select h3_res8_id, fiber_locations, providers, max_down_mbps "
                                        "from read_parquet(?) where fips5 = ? order by 1", [str(path), fips5]).fetchall()
        return as_of, rows


def r2_fiber_reader(s3, bucket: str, cache: pathlib.Path):
    """A Sources.bdc_reader: the newest broadband/bdc/<as_of>/fiber_h3.parquet on R2, downloaded once."""
    def read():
        keys = []
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="broadband/bdc/"):
            keys += [o["Key"] for o in page.get("Contents", []) if o["Key"].endswith("/fiber_h3.parquet")]
        if not keys:
            raise FileNotFoundError("no broadband/bdc/*/fiber_h3.parquet on R2 (run the BDC fiber mirror)")
        key = sorted(keys)[-1]
        dst = cache / ("fiber_h3_" + key.split("/")[2] + ".parquet")
        if not dst.exists():
            s3.download_file(bucket, key, str(dst))
        return key.split("/")[2], dst
    return read


def fetch(world: pathlib.Path, fips5: str, bbox: tuple, src: Sources) -> dict:
    """Write layers_raw/civic/ for one county. bbox: lon/lat (w, s, e, n) of the county grid."""
    out = world / "layers_raw" / "civic"
    out.mkdir(parents=True, exist_ok=True)
    st = fips5[:2]
    meta = {"retrieved_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "files": {}}

    # Census: estimates for places in this state, and place outlines in the box
    rows = [r for r in src.pep() if r["STATE"] == st and (r["SUMLEV"] != "157" or r["COUNTY"] == fips5[2:])
            and (r["SUMLEV"] != "050" or r["COUNTY"] == fips5[2:])]
    keep = ("SUMLEV", "STATE", "COUNTY", "PLACE", "FUNCSTAT", "NAME", "POPESTIMATE2020", "POPESTIMATE2024")
    with (out / "pep_places.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, keep, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    meta["files"]["pep_places.csv"] = {"source": PEP_URL, "vintage": PEP_VINTAGE, "rows": len(rows)}
    pl = src.places()
    sel = pl.cx[bbox[0]:bbox[2], bbox[1]:bbox[3]]
    sel = sel[sel["STATEFP"] == st][["GEOID", "NAME", "NAMELSAD", "LSAD", "geometry"]]
    (out / "census_places.geojson").write_text(sel.to_json(drop_id=True))
    meta["files"]["census_places.geojson"] = {"source": PLACES_URL, "features": len(sel)}

    # electric retail service territories: identity fields only, generalised by the server
    terr = _arcgis(TERRITORY_URL, bbox, "ID,NAME,TYPE,SOURCEDATE,VAL_DATE,YEAR",
                   {"maxAllowableOffset": 0.0005, "geometryPrecision": 5})
    for f in terr["features"]:
        f["properties"] = {k: f["properties"].get(k) for k in ("ID", "NAME", "TYPE", "SOURCEDATE", "VAL_DATE", "YEAR")}
    (out / "territories.geojson").write_text(json.dumps(terr, separators=(",", ":")))
    meta["files"]["territories.geojson"] = {"source": TERRITORY_URL.rsplit("/query", 1)[0], "features": len(terr["features"])}

    # fire, EMS and ambulance stations: name and point only
    ems = []
    for layer, kind in EMS_LAYERS.items():
        for f in _arcgis(EMS_URL.format(layer=layer), bbox, "NAME,FCODE,LOADDATE")["features"]:
            p = f.get("properties") or {}
            ems.append({"type": "Feature", "geometry": f.get("geometry"),
                        "properties": {"name": p.get("NAME") or p.get("name"), "kind": kind,
                                       "loaddate": p.get("LOADDATE") or p.get("loaddate")}})
    (out / "ems.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": ems}, separators=(",", ":")))
    meta["files"]["ems.geojson"] = {"source": EMS_URL.format(layer="15,16").rsplit("/query", 1)[0], "features": len(ems)}

    # FCC fiber hexagons for this county
    as_of, hexes = src.fiber(fips5)
    if as_of:
        with (out / "fiber_h3.csv").open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["h3_res8_id", "fiber_locations", "providers", "max_down_mbps"])
            w.writerows(hexes)
        meta["files"]["fiber_h3.csv"] = {"source": "FCC National Broadband Map, BDC fixed availability, fiber (technology 50)",
                                         "as_of": as_of, "hexagons": len(hexes)}
    (out / "_meta.json").write_text(json.dumps(meta, indent=1))
    return meta


def _fmt_date(ms) -> str | None:
    try:
        return dt.datetime.fromtimestamp(int(ms) / 1000, dt.timezone.utc).date().isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _title(s: str) -> str:
    """'CUMING COUNTY PUBLIC PWR DIST' -> 'Cuming County Public Power District'; 'CITY OF PENDER - (NE)' -> 'City of Pender (NE)'."""
    import re
    s = (s or "").strip()
    if not s.isupper():
        return s
    s = re.sub(r"\s*-+\s*\(", " (", s.title())
    s = re.sub(r"\bPwr\b", "Power", re.sub(r"\bDist\b", "District", s))
    s = re.sub(r"\b(Of|And|The)\b", lambda m: m.group(1).lower(), s)
    s = re.sub(r"\((\w\w)\)", lambda m: f"({m.group(1).upper()})", s)
    return s.replace("E C A", "ECA").replace("Wapa--", "WAPA –")


def build_areas(world: pathlib.Path, tm: dict, boundaries: dict) -> dict:
    """areas.json: town limits, utility territories and fiber hexagons, in ENU metres."""
    import numpy as np
    import pyproj
    import shapely
    from shapely.geometry import Polygon, shape
    from shapely.ops import unary_union

    raw = world / "layers_raw" / "civic"
    fwd = pyproj.Transformer.from_crs(4326, tm["utm"], always_xy=True)
    ox, oy = fwd.transform(*tm["enu_origin_deg"])
    to_enu = lambda g: shapely.transform(g, lambda a: np.column_stack(
        (lambda x, y: (x - ox, y - oy))(*fwd.transform(a[:, 0], a[:, 1]))))
    parts = [r for r in (boundaries.get("county_parts") or [boundaries["county"]]) if len({tuple(q[:2]) for q in r}) >= 3]
    county = unary_union([Polygon(r) for r in parts]).buffer(0)
    xs, ys = tm["enu_x"], tm["enu_y"]
    grid = shapely.box(min(xs[0], xs[-1]), min(ys[0], ys[-1]), max(xs[0], xs[-1]), max(ys[0], ys[-1]))

    def rings(g) -> list:
        """Polygon/MultiPolygon -> [[ [x,y],... ] outer rings only, whole metres]."""
        g = g.simplify(SIMPLIFY_M, preserve_topology=True)
        out = []
        for p in getattr(g, "geoms", [g]):
            if p.geom_type == "Polygon" and not p.is_empty and p.area > 1:
                out.append([[round(x), round(y)] for x, y in p.exterior.coords[:-1]])
        return out

    def load(name):
        p = raw / name
        return json.loads(p.read_text()) if p.exists() else None

    out = {"town_limits": [], "territories": [], "fiber": None}
    pep = _pep_index(raw)
    for f in (load("census_places.geojson") or {}).get("features", []):
        try:
            g = to_enu(shape(f["geometry"])).buffer(0).intersection(grid)
        except Exception:  # noqa: BLE001
            continue
        if g.is_empty:
            continue
        p = f["properties"]
        est = pep.get(p["GEOID"][2:])
        out["town_limits"].append({"name": p["NAME"], "geoid": p["GEOID"], "cdp": p.get("LSAD") == "57",
                                   "pop": est and est["pop"], "in": bool(g.intersects(county)), "rings": rings(g)})

    ca = county.area
    for f in (load("territories.geojson") or {}).get("features", []):
        try:
            g = to_enu(shape(f["geometry"])).buffer(0)
        except Exception:  # noqa: BLE001
            continue
        share = g.intersection(county).area / ca if ca else 0
        if share < TERRITORY_MIN_SHARE:
            continue
        p = f["properties"]
        inside = g.intersection(county)
        lp = (max(getattr(inside, "geoms", [inside]), key=lambda q: q.area) if not inside.is_empty else g).representative_point()
        out["territories"].append({"pos": [round(lp.x), round(lp.y)], "name": _title(p.get("NAME")), "eia_id": p.get("ID"), "type": (p.get("TYPE") or "").title()
                                   if p.get("TYPE") not in (None, "NOT AVAILABLE") else None,
                                   "share": round(share, 3), "validated": _fmt_date(p.get("VAL_DATE")),
                                   "rings": rings(g.intersection(grid))})
    out["territories"].sort(key=lambda t: -t["share"])

    fp = raw / "fiber_h3.csv"
    if fp.exists():
        import h3
        rows = list(csv.DictReader(fp.open(newline="")))
        fmeta = (load("_meta.json") or {}).get("files", {}).get("fiber_h3.csv", {})
        cells, total, shown = [], 0, 0
        for r in rows:
            n = int(r["fiber_locations"])
            total += n
            if n < FIBER_MIN:
                continue
            shown += n
            ring = [to_enu(shapely.Point(lng, lat)) for lat, lng in h3.cell_to_boundary(r["h3_res8_id"])]
            cells.append({"n": n, "p": int(r["providers"]), "d": int(float(r["max_down_mbps"] or 0)),
                          "ring": [[round(q.x), round(q.y)] for q in ring]})
        out["fiber"] = {"as_of": fmeta.get("as_of"), "min": FIBER_MIN, "locations": total, "drawn": shown,
                        "hexes": len(rows), "cells": cells}
    return out


def _pep_index(raw: pathlib.Path) -> dict:
    """5-digit PLACE code -> {pop, pop2020, name, in_county}; plus '_county' and '_balance' (outside every place)."""
    p = raw / "pep_places.csv"
    idx = {}
    if not p.exists():
        return idx
    for r in csv.DictReader(p.open(newline="")):
        try:
            v = {"pop": int(r["POPESTIMATE2024"]), "pop2020": int(r["POPESTIMATE2020"]), "name": r["NAME"]}
        except (TypeError, ValueError):
            continue
        if r["SUMLEV"] == "050":
            idx["_county"] = v
        elif r["SUMLEV"] == "162":
            idx.setdefault(r["PLACE"], {}).update(v)
        elif r["PLACE"] == "99990":          # SUMLEV 157: "Balance of <county>", outside every place
            idx["_balance"] = v
        else:                                # SUMLEV 157: the part of a place inside this county
            idx.setdefault(r["PLACE"], {})["in_county"] = v["pop"]
    return idx


def town_facts(world: pathlib.Path, tm: dict) -> dict:
    """For places.py: Census estimates matched to town points, and EMS points, in ENU."""
    import numpy as np
    import pyproj
    import shapely
    from shapely.geometry import shape

    raw = world / "layers_raw" / "civic"
    if not raw.exists():
        return {}
    fwd = pyproj.Transformer.from_crs(4326, tm["utm"], always_xy=True)
    ox, oy = fwd.transform(*tm["enu_origin_deg"])
    to_enu = lambda g: shapely.transform(g, lambda a: np.column_stack(
        (lambda x, y: (x - ox, y - oy))(*fwd.transform(a[:, 0], a[:, 1]))))
    pep = _pep_index(raw)
    limits = []
    cp = raw / "census_places.geojson"
    for f in json.loads(cp.read_text())["features"] if cp.exists() else []:
        try:
            g = to_enu(shape(f["geometry"])).buffer(0)
        except Exception:  # noqa: BLE001
            continue
        p = f["properties"]
        limits.append((g, p["GEOID"], p["NAME"], p.get("LSAD") == "57", pep.get(p["GEOID"][2:])))
    ems = []
    ep = raw / "ems.geojson"
    for f in json.loads(ep.read_text())["features"] if ep.exists() else []:
        g = f.get("geometry") or {}
        if g.get("type") != "Point" or not (f.get("properties") or {}).get("name"):
            continue
        x, y = fwd.transform(*g["coordinates"][:2])
        ems.append({"name": f["properties"]["name"], "kind": f["properties"].get("kind"),
                    "pos": [round(x - ox, 1), round(y - oy, 1)]})
    seen, uniq = set(), []
    for e in ems:   # a station listed in both layers, or twice, once
        k = (e["name"].lower(), round(e["pos"][0] / 50), round(e["pos"][1] / 50))
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    meta = json.loads((raw / "_meta.json").read_text()) if (raw / "_meta.json").exists() else {}
    return {"limits": limits, "county": pep.get("_county"), "balance": pep.get("_balance"), "ems": uniq,
            "vintage": PEP_VINTAGE, "retrieved": (meta.get("retrieved_utc") or "")[:10]}


def meta_entries(areas: dict, world: pathlib.Path) -> dict:
    meta = json.loads((world / "layers_raw" / "civic" / "_meta.json").read_text())
    retrieved = meta.get("retrieved_utc", "")[:10]
    vals = sorted({t["validated"] for t in areas["territories"] if t.get("validated")})
    out = {
        "town_limits": {"source": "U.S. Census Bureau cartographic boundary file, places (2024); population estimates, Vintage 2024",
                        "provenance": "observed", "license": "public domain", "vintage": "2024",
                        "notes": f"{len(areas['town_limits'])} places. Census-designated places have limits but no annual estimate"},
        "utility_territories": {"source": "HIFLD Electric Retail Service Territories (via NTIA National Broadband Availability Map)",
                                "provenance": "observed", "license": "public domain",
                                "vintage": f"validated {vals[0]}–{vals[-1]}" if vals else "unknown",
                                "notes": f"{len(areas['territories'])} utilities. Approximate outlines; overlaps are real (wholesale and retail)"},
        "ems_stations": {"source": "USGS National Structures Dataset (fire/EMS stations, ambulance services)",
                         "provenance": "observed", "license": "public domain", "vintage": f"retrieved {retrieved}",
                         "notes": "Name and point only"},
    }
    if areas.get("fiber"):
        f = areas["fiber"]
        out["fiber"] = {"source": "FCC National Broadband Map, Broadband Data Collection (fiber, technology 50)",
                        "provenance": "observed", "license": "public domain", "vintage": f"as of {f['as_of']}",
                        "notes": f"{f['locations']} locations where fiber is offered, in {f['hexes']} H3 hexagons; "
                                 f"hexagons with under {f['min']} locations are counted but not drawn"}
    return out


def build(world: pathlib.Path, viewer_data: pathlib.Path | None = None) -> dict:
    """Write areas.json for a world whose layers_raw/civic/ exists; return its layer_meta entries."""
    vd = viewer_data or world / "viewer_data"
    if not (world / "layers_raw" / "civic" / "_meta.json").exists():
        return {}
    areas = build_areas(world, json.loads((vd / "terrain_meta.json").read_text()),
                        json.loads((vd / "boundaries.json").read_text()))
    (vd / "areas.json").write_text(json.dumps(areas, separators=(",", ":")))
    return meta_entries(areas, world)


def grid_bbox(tm: dict) -> tuple:
    """Lon/lat box of the world grid, from terrain_meta."""
    import pyproj
    inv = pyproj.Transformer.from_crs(tm["utm"], 4326, always_xy=True)
    fwd = pyproj.Transformer.from_crs(4326, tm["utm"], always_xy=True)
    ox, oy = fwd.transform(*tm["enu_origin_deg"])
    xs, ys = tm["enu_x"], tm["enu_y"]
    pts = [inv.transform(ox + x, oy + y) for x in (xs[0], xs[-1]) for y in (ys[0], ys[-1])]
    return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


if __name__ == "__main__":
    import argparse, gzip
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from county_config import get
    import places
    ap = argparse.ArgumentParser()
    ap.add_argument("fips")
    ap.add_argument("--bdc-dir", type=pathlib.Path)
    ap.add_argument("--cache", type=pathlib.Path, default=pathlib.Path(".cache/civic"))
    ap.add_argument("--build-only", action="store_true")
    a = ap.parse_args()
    C = get(a.fips)
    vd = C.world / "viewer_data"
    if not a.build_only:
        tm = json.loads((vd / "terrain_meta.json").read_text())
        m = fetch(C.world, C.fips, grid_bbox(tm), Sources(a.cache, a.bdc_dir))
        print(json.dumps(m["files"], indent=1))
    lm = build(C.world)
    lm.update(places.build(C.world))
    mp = vd / "layer_meta.json"
    if mp.exists():
        allm = json.loads(mp.read_text())
        allm.update(lm)
        mp.write_text(json.dumps(allm, indent=2))
    for n in ("areas.json", "places.json"):
        p = vd / n
        print(f"{n}: {p.stat().st_size / 1e3:.1f} KB raw, {len(gzip.compress(p.read_bytes(), 9)) / 1e3:.1f} KB gz")
    print(json.dumps(lm, indent=1))
