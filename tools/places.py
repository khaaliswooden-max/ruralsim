#!/usr/bin/env python3
"""Names for the county viewer: what a person can click (D-070).

    python3 tools/places.py 31173            # write places.json for a built world, print a summary

One viewer file, viewer_data/places.json, built only from layers every county world already
carries, so no new fetch:

    towns        OSM place nodes that are settlements (city, town, village, hamlet, suburb,
                 locality). County, state and island nodes are left out: they are not places a
                 person lives, and a county node shares its name with the county seat's rival
                 town (Thurston County's node sits on Pender).
    streams      named USGS NHD flowlines, merged by name, with their length inside the county and
                 a label point on the longest stretch inside it.
    lakes        named USGS NHD waterbodies, merged by name, with their area.
    substations  OSM power=substation outlines: name, operator and voltages where OSM has them.
    utilities    the retail electric utilities EIA-861 lists for the county.
    water        EPA SDWIS active community systems: people served, source, and violations in the
                 last five years, split into health-based and the rest.

Everything is in the viewer's ENU metres. Positions are points only: no address, parcel, owner,
contact name, e-mail or phone number is read into the file (D-111, D-431). The viewer joins
hospitals, schools and bridges from facilities.json and bridges.json, which it already loads.

build_stage.py calls build() for every new or rebuilt county; tools/add_places.py adds the file to
counties already published, from their snapshots.
"""
from __future__ import annotations

import collections, csv, datetime as dt, json, pathlib, sys

SETTLEMENTS = {"city", "town", "village", "hamlet", "suburb", "quarter", "neighbourhood", "locality"}
STREAM_MIN_KM = 1.0       # a named stream shorter than this inside the county gets no label
STREAMS_MAX = 60          # the longest named streams only: labels, not an index of every ditch
WINDOW_YEARS = 5          # water-system violations counted over this many years before retrieval


def _rd(p: pathlib.Path):
    return json.loads(p.read_text()) if p.exists() else None


def _first(*paths):
    for p in paths:
        hits = sorted(p.parent.glob(p.name)) if any(c in p.name for c in "*?") else ([p] if p.exists() else [])
        hits = [h for h in hits if not h.stem.endswith("_r")] or hits
        if hits:
            return hits[0]
    return None


def _kv(v: str | None) -> str | None:
    """'345000;161000' -> '345 / 161 kV'."""
    if not v:
        return None
    out = []
    for part in str(v).replace(",", ";").split(";"):
        try:
            k = float(part) / 1000
        except ValueError:
            continue
        s = f"{k:g}"
        if s not in out:
            out.append(s)
    return f"{' / '.join(out)} kV" if out else None


def _title(s: str) -> str:
    """SDWIS names are upper case: 'WALTHILL, VILLAGE OF' -> 'Walthill, Village of'."""
    small = {"of", "the", "and", "at", "in"}
    caps = {"pws", "rwd", "sud", "wsc", "mud", "pud", "ppd", "wsd", "psd", "usa", "ii", "iii"}
    words = s.lower().split()
    return " ".join(w.upper() if w.strip(",.-") in caps else w if i and w in small else w[:1].upper() + w[1:]
                    for i, w in enumerate(words))


def build_places(world: pathlib.Path, tm: dict, boundaries: dict) -> dict:
    import pyproj
    from shapely.geometry import LineString, Point, Polygon, shape
    import numpy as np
    import shapely
    from shapely.ops import linemerge, unary_union

    fwd = pyproj.Transformer.from_crs(4326, tm["utm"], always_xy=True)
    ox, oy = fwd.transform(*tm["enu_origin_deg"])
    to_enu = lambda x, y: (lambda a, b: (a - ox, b - oy))(*fwd.transform(x, y))
    transform = lambda _f, g: shapely.transform(g, lambda a: np.column_stack(to_enu(a[:, 0], a[:, 1])))
    xs, ys = tm["enu_x"], tm["enu_y"]
    x0, x1, y0, y1 = min(xs[0], xs[-1]), max(xs[0], xs[-1]), min(ys[0], ys[-1]), max(ys[0], ys[-1])
    in_grid = lambda x, y: x0 <= x <= x1 and y0 <= y <= y1
    # a simplified boundary can keep a sliver island of one or two points: no area, so drop it
    parts = [r for r in (boundaries.get("county_parts") or [boundaries["county"]]) if len({tuple(q[:2]) for q in r}) >= 3]
    county = unary_union([Polygon(r) for r in parts]).buffer(0)

    def geom(f):
        """The feature's geometry in ENU, or None when the source holds a degenerate ring (under 4 points)."""
        try:
            return transform(to_enu, shape(f["geometry"])) if f.get("geometry") else None
        except (ValueError, TypeError, shapely.errors.GEOSException):
            return None
    r1 = lambda v: round(float(v), 1)
    raw = world / "layers_raw"
    out = {"towns": [], "streams": [], "lakes": [], "substations": [], "utilities": [], "water": []}

    # towns
    pl = _rd(raw / "osm" / "places.geojson")
    seen = set()
    for f in (pl or {}).get("features", []):
        p, g = f.get("properties") or {}, f.get("geometry") or {}
        name, kind = p.get("name"), p.get("place")
        if not name or kind not in SETTLEMENTS or g.get("type") != "Point" or "(historical)" in name:
            continue
        x, y = to_enu(*g["coordinates"][:2])
        if not in_grid(x, y) or (name, kind) in seen:
            continue
        seen.add((name, kind))
        out["towns"].append({"name": name, "kind": kind, "pos": [r1(x), r1(y)],
                             "in": bool(county.contains(Point(x, y)))})
    # Census estimates (D-073): a town takes the incorporated place it stands in, or one of its name
    civic = {}
    try:
        import civic as _civic
        civic = _civic.town_facts(world, tm)
    except ImportError:
        pass
    if civic.get("limits"):
        norm = lambda s: "".join(ch for ch in s.lower() if ch.isalnum())
        for t in out["towns"]:
            pt = Point(*t["pos"])
            hit = next((l for l in civic["limits"] if l[0].contains(pt) and norm(l[2]) == norm(t["name"])), None) \
                or next((l for l in civic["limits"] if norm(l[2]) == norm(t["name"]) and l[0].distance(pt) < 3000), None)
            if hit is None:
                # a hamlet or neighbourhood inside another place's limits: say so, never lend it that population
                inside = next((l for l in civic["limits"] if l[0].contains(pt)), None)
                if inside is not None:
                    t["within"] = inside[2]
                continue
            g, geoid, cname, cdp, est = hit
            t["census"] = {"geoid": geoid, "name": cname, "cdp": cdp}
            if est and "pop" in est:
                t["census"].update(pop=est["pop"], pop2020=est["pop2020"])
                if est.get("in_county") not in (None, est["pop"]):
                    t["census"]["in_county"] = est["in_county"]
        out["census"] = {"vintage": civic["vintage"], "county": civic.get("county"), "outside_towns": civic.get("balance")}
    if civic.get("ems") is not None and (world / "layers_raw" / "civic" / "ems.geojson").exists():
        out["ems"] = [dict(e, **{"in": bool(county.contains(Point(*e["pos"])))}) for e in civic["ems"] if in_grid(*e["pos"])]
        out["ems_retrieved"] = civic.get("retrieved")
    rank = {"city": 0, "town": 1, "village": 2, "suburb": 3, "hamlet": 4, "quarter": 5, "neighbourhood": 5, "locality": 6}
    out["towns"].sort(key=lambda t: (not t["in"], rank.get(t["kind"], 9), t["name"]))

    # streams and rivers
    fl = _first(raw / "hydrology" / "nhd_flowlines_*.geojson")
    by = collections.defaultdict(list)
    for f in (_rd(fl) or {}).get("features", []) if fl else []:
        p = f.get("properties") or {}
        name = p.get("gnis_name") or p.get("GNIS_NAME")
        g = geom(f) if name else None
        if g is not None:
            by[name].append(g)
    streams = []
    for name, geoms in by.items():
        inside = unary_union(geoms).intersection(county)
        km = inside.length / 1000
        if km < STREAM_MIN_KM:
            continue
        merged = linemerge(inside) if inside.geom_type == "MultiLineString" else inside
        parts = [g for g in getattr(merged, "geoms", [merged]) if isinstance(g, LineString)]
        if not parts:
            continue
        mid = max(parts, key=lambda g: g.length).interpolate(0.5, normalized=True)
        streams.append({"name": name, "km": round(km, 1), "pos": [r1(mid.x), r1(mid.y)]})
    streams.sort(key=lambda s: -s["km"])
    out["streams"] = streams[:STREAMS_MAX]

    # named lakes and reservoirs
    wb = _first(raw / "hydrology" / "nhd_waterbodies_*.geojson")
    lakes = collections.defaultdict(list)
    for f in (_rd(wb) or {}).get("features", []) if wb else []:
        p = f.get("properties") or {}
        name = p.get("gnis_name") or p.get("GNIS_NAME")
        g = geom(f) if name else None
        if g is not None:
            lakes[name].append(g.buffer(0))
    for name, geoms in lakes.items():
        g = unary_union(geoms)
        if g.is_empty:
            continue
        c = g.representative_point()
        if not in_grid(c.x, c.y):
            continue
        out["lakes"].append({"name": name, "ha": round(g.area / 1e4, 1), "pos": [r1(c.x), r1(c.y)],
                             "in": bool(county.intersects(g))})
    out["lakes"].sort(key=lambda l: (not l["in"], -l["ha"]))

    # substations
    pw = _rd(raw / "osm" / "power.geojson")
    for f in (pw or {}).get("features", []):
        p = f.get("properties") or {}
        g = geom(f) if p.get("power") == "substation" else None
        if g is None:
            continue
        c = g.centroid
        if not in_grid(c.x, c.y):
            continue
        out["substations"].append({"name": p.get("name"), "operator": p.get("operator"), "kv": _kv(p.get("voltage")),
                                    "pos": [r1(c.x), r1(c.y)], "in": bool(county.contains(c))})

    # retail electric utilities (EIA-861 service territory by county)
    tf = _first(raw / "grid" / "eia861_territory_*.csv")
    if tf:
        rows = list(csv.DictReader(tf.open(newline="")))
        out["utilities"] = sorted({r.get("Utility Name", "").strip() for r in rows} - {""})
        yrs = {r.get("Data Year") for r in rows if r.get("Data Year")}
        out["utilities_year"] = max(yrs) if yrs else None

    # drinking water: active community systems, violations in the last WINDOW_YEARS years
    sf = _first(raw / "water_systems" / "sdwis_systems_*.csv")
    vf = _first(raw / "water_systems" / "sdwis_violations_*.csv")
    meta = _rd(raw / "water_systems" / "_meta.json") or {}
    asof = (meta.get("retrieved_utc") or dt.date.today().isoformat())[:10]
    since = f"{int(asof[:4]) - WINDOW_YEARS}-01-01"
    viol = collections.defaultdict(lambda: [0, 0])
    for r in csv.DictReader(vf.open(newline="")) if vf else []:
        if (r.get("compl_per_begin_date") or "")[:10] >= since:
            viol[r.get("pwsid")][0] += 1
            viol[r.get("pwsid")][1] += (r.get("is_health_based_ind") == "Y")
    for r in csv.DictReader(sf.open(newline="")) if sf else []:
        if r.get("pws_activity_code") != "A" or r.get("pws_type_code") != "CWS" or not r.get("pwsid"):
            continue
        # some county extracts carry only the geographic-area record: no name, only the served
        # town. facilities.json then names the marker by its PWSID, and so does the join key here.
        city = (r.get("city_served") or "").split(",")[0]
        label = _title(r["pws_name"]) if r.get("pws_name") else (f"{_title(city)} water system" if city else "Water system")
        n, h = viol.get(r.get("pwsid"), [0, 0])
        try:
            pop = int(float(r.get("population_served_count") or 0)) or None
        except ValueError:
            pop = None
        out["water"].append({"name": label, "key": r.get("pws_name") or r["pwsid"], "id": r["pwsid"], "served": pop,
                             "source": {"GW": "groundwater", "SW": "surface water", "GU": "groundwater under surface water influence",
                                        "SWP": "purchased surface water", "GWP": "purchased groundwater"}.get(r.get("gw_sw_code") or ""),
                             "violations": n, "health_based": h})
    out["water_window"] = {"since": since, "asof": asof}
    return out


def meta_entry(pl: dict) -> dict:
    return {"places": {
        "source": "OSM places and substations; USGS NHD names; EIA-861 utilities; EPA SDWIS water systems",
        "provenance": "observed", "license": "ODbL (OSM) / public domain",
        "vintage": f"water systems {pl.get('water_window', {}).get('asof', 'unknown')}",
        "notes": f"{len(pl['towns'])} towns, {len(pl['streams'])} named streams, {len(pl['lakes'])} named lakes, "
                 f"{len(pl['substations'])} substations, {len(pl['utilities'])} utilities, {len(pl['water'])} community "
                 f"water systems{', ' + str(len(pl['ems'])) + ' fire/EMS stations' if 'ems' in pl else ''}"
                 f"{'; town populations ' + pl['census']['vintage'] if 'census' in pl else ''}. Points only; no addresses, parcels, owners or contact details"}}


def build(world: pathlib.Path, viewer_data: pathlib.Path | None = None) -> dict:
    """Write places.json for a built world; return its layer_meta entry."""
    vd = viewer_data or world / "viewer_data"
    pl = build_places(world, json.loads((vd / "terrain_meta.json").read_text()),
                      json.loads((vd / "boundaries.json").read_text()))
    (vd / "places.json").write_text(json.dumps(pl, separators=(",", ":")))
    return meta_entry(pl)


if __name__ == "__main__":
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from county_config import get
    C = get(sys.argv[1] if len(sys.argv) > 1 else None)
    m = build(C.world)
    import gzip
    p = C.world / "viewer_data" / "places.json"
    print(f"places.json: {p.stat().st_size / 1e3:.1f} KB raw, {len(gzip.compress(p.read_bytes(), 9)) / 1e3:.1f} KB gz")
    print(json.dumps(m, indent=1))
