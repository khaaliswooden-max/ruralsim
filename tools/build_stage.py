#!/usr/bin/env python3
"""Assemble the OpenUSD stage for one pilot county (fips5 argument) from fetched layers.

Scene format: OpenUSD, one stage per county, one sublayer per data source.
Coordinates: ENU metres. Projection: the county's UTM zone (tools/county_config.py); origin = county
centroid (recorded as customData). Every layer carries provenance metadata.
Also exports a compact JSON scene bundle per layer for the web viewer.
"""
import json, os, pathlib, datetime, re, sys
import numpy as np
import geopandas as gpd
from shapely.geometry import mapping
import rasterio
import rasterio.enums
from pxr import Usd, UsdGeom, Gf, Sdf

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from county_config import get
import geojson_lines
from places import SETTLEMENTS
C = get(sys.argv[1] if len(sys.argv) > 1 else None)
FIPS = C.fips
COUNTY = C.slug
REPO = pathlib.Path(__file__).resolve().parent.parent
W = C.world
RAW, LAYERS = W / "layers_raw", W / "layers"
STAGE_TMP = pathlib.Path(f"/tmp/ruralsim_stage/{FIPS}"); STAGE_TMP.mkdir(parents=True, exist_ok=True)
STAGE = STAGE_TMP  # USD atomic-save needs rename; final copy to W/stage at end
VIEWER_DATA = W / "viewer_data"; VIEWER_DATA.mkdir(parents=True, exist_ok=True)

UTM = C.utm
geom_wgs = C.geom
ORIGIN = (geom_wgs.centroid.x, geom_wgs.centroid.y)  # lon, lat

import pyproj
fwd = pyproj.Transformer.from_crs(4326, UTM, always_xy=True)
ox, oy = fwd.transform(*ORIGIN)

def enu(lon, lat):
    x, y = fwd.transform(lon, lat)
    return x - ox, y - oy

def enu_coords(coords):
    xs, ys = fwd.transform(*zip(*coords)) if False else fwd.transform([c[0] for c in coords], [c[1] for c in coords])
    return list(zip(np.asarray(xs) - ox, np.asarray(ys) - oy))

# DEM sampler: overlays are draped onto observed terrain (1:1, no exaggeration)
_DEM = {"arr": None, "inv": None, "fallback": None}


def _dem_load():
    """Read the DEM into memory once. demz() used rasterio's sample() per point, which
    decompresses a GeoTIFF block on every call: fine for a rural county, but the rerun
    (43845007357) spent 4+ hours in build_stage for DC and Monroe FL, whose bboxes hold
    hundreds of thousands of buildings and millions of road vertices (D-038)."""
    with rasterio.open(next((LAYERS / "terrain").glob("dem_*_*.tif"))) as src:
        # Overlays need ~1 cell per 40 m at most; cap the in-memory grid at ~60 M cells
        # (240 MB) so the largest counties (Yukon-Koyukuk AK) stay inside runner memory.
        k = 1
        while (src.height // k) * (src.width // k) > 60_000_000:
            k += 1
        if k > 1:
            arr = src.read(1, out_shape=(src.height // k, src.width // k),
                           resampling=rasterio.enums.Resampling.average).astype("float32")
            tr = src.transform * rasterio.Affine.scale(src.width / (src.width // k),
                                                       src.height / (src.height // k))
        else:
            arr = src.read(1).astype("float32")
            tr = src.transform
        nd = src.nodata
        if nd is not None and np.isfinite(nd):
            arr[arr == nd] = np.nan
        arr[arr <= 0] = np.nan
        _DEM["arr"], _DEM["inv"] = arr, ~tr
    h, w = arr.shape
    c, r = _DEM["inv"] * ORIGIN
    r, c = int(r), int(c)
    v0 = arr[r, c] if 0 <= r < h and 0 <= c < w else np.nan
    # fallback = elevation at county centroid (was hardcoded 340 m = pilot 1;
    # buried every unplaceable Teton overlay 1.2 km under the terrain)
    _DEM["fallback"] = float(v0) if np.isfinite(v0) else 0.0


def demz(lon, lat, default=None):
    if _DEM["arr"] is None:
        _dem_load()
    arr = _DEM["arr"]
    if default is None:
        default = _DEM["fallback"]
    c, r = _DEM["inv"] * (lon, lat)
    r, c = int(np.floor(r)), int(np.floor(c))
    if 0 <= r < arr.shape[0] and 0 <= c < arr.shape[1]:
        v = arr[r, c]
        if np.isfinite(v):
            return float(v)
    return default

LAYER_META = {}  # layer_id -> meta dict (provenance etc.)

def register(layer_id, source, provenance, license_, vintage, notes=""):
    LAYER_META[layer_id] = {"source": source, "provenance": provenance,
                            "license": license_, "vintage": vintage, "notes": notes}

def write_layer(name, builder):
    path = STAGE / f"{name}.usda"
    stage = Usd.Stage.CreateNew(str(path))
    builder(stage)
    m = LAYER_META.get(name, {})
    stage.SetMetadata("customLayerData", {"ruralsim": {**m, "layer": name}})
    stage.GetRootLayer().Save()
    return path.name

# ---------------- terrain ----------------
MAX_MESH_CELLS = 3_000_000


def mesh_step(height, width, res_deg):
    """Every step-th DEM cell becomes a mesh vertex: ~160 m, widened to stay under MAX_MESH_CELLS.

    D-060: at ~160 m Yukon-Koyukuk AK (02290) needs ~15 M vertices, built as Python
    objects, and its runner was killed (build #47); Coconino AZ, the largest built before,
    needed ~2 M."""
    step = max(1, round(160 / (res_deg * 111320)))
    while (-(-height // step)) * (-(-width // step)) > MAX_MESH_CELLS:
        step += 1
    return step


def build_terrain(stage):
    from rasterio.fill import fillnodata
    with rasterio.open(next((LAYERS / "terrain").glob("dem_*_*.tif"))) as src:
        # ~160 m effective for the stage mesh; payload resolution varies by
        # source (20 m from 1/3 arc-second, 30 m from the 1 arc-second fallback)
        step = mesh_step(src.height, src.width, abs(src.transform.a))
        # read only every step-th cell: the full grid is ~0.8 GB for Yukon-Koyukuk AK
        from rasterio.windows import Window
        arr = np.stack([src.read(1, window=Window(0, r, src.width, 1))[0, ::step]
                        for r in range(0, src.height, step)]).astype("float32")
        t = src.transform
    # nodata cells sit outside the county-buffer clip polygon (raster corners).
    # Fill them by edge interpolation so the mesh has no fabricated 0 m pits;
    # county-interior cells remain 100% observed. Payload GeoTIFF keeps nodata.
    valid = np.isfinite(arr)
    arr = fillnodata(arr, mask=valid.astype("uint8"))
    if not np.isfinite(arr).all():
        # fillnodata leaves holes >100 px from valid data (coarser 30 m fallback
        # grids have deeper corners); nearest-fill the remainder - all such cells
        # are outside the county polygon and already tagged derived
        from scipy.ndimage import distance_transform_edt
        ind = distance_transform_edt(~np.isfinite(arr), return_distances=False,
                                     return_indices=True)
        arr = arr[tuple(ind)]
    H, Wd = arr.shape
    pts = []
    for r in range(H):
        lat = t.f + r * step * t.e
        for c in range(Wd):
            lon = t.c + c * step * t.a
            z = arr[r, c]
            x, y = enu(lon, lat)
            pts.append(Gf.Vec3f(float(x), float(z), float(y)))  # Y-up: z=elev
    face_counts, face_idx = [], []
    for r in range(H - 1):
        for c in range(Wd - 1):
            i = r * Wd + c
            face_counts.append(4)
            face_idx += [i, i + 1, i + 1 + Wd, i + Wd]
    mesh = UsdGeom.Mesh.Define(stage, "/Terrain")
    mesh.CreatePointsAttr(pts)
    mesh.CreateFaceVertexCountsAttr(face_counts)
    mesh.CreateFaceVertexIndicesAttr(face_idx)
    mesh.CreateSubdivisionSchemeAttr("none")
    mesh.CreateDisplayColorAttr([(0.45, 0.55, 0.38)])
    # viewer export: float32 grid (nodata-filled) + transform for client-side mesh build
    arr.astype("float32").tofile(VIEWER_DATA / "terrain_grid.f32")
    Hg, Wg = arr.shape
    lons = [t.c + c * t.a * step for c in range(Wg)]
    lats = [t.f + r * t.e * step for r in range(Hg)]
    # reference lon/lat for the 1D axis projections must be THIS county's
    # centroid — hardcoding pilot-1 coords shifted Teton's grid +104 km in y
    xs1 = fwd.transform(lons, [ORIGIN[1]] * Wg)[0]
    ys1 = fwd.transform([ORIGIN[0]] * Hg, lats)[1]
    (VIEWER_DATA / "terrain_meta.json").write_text(json.dumps(
        {"shape": [Hg, Wg], "enu_origin_deg": list(ORIGIN), "utm": UTM,
         "enu_x": [round(float(x - ox), 1) for x in xs1],
         "enu_y": [round(float(y - oy), 1) for y in ys1]}))
_dem_meta = json.loads(((LAYERS / "terrain") / "_meta.json").read_text())
register("terrain", _dem_meta["source"], "observed", "public domain",
         "2012-2024 tile vintages",
         f"Stage/viewer mesh at ~160 m; cells outside county-buffer clip filled by GDAL "
         f"fillnodata interpolation (derived); interior cells observed; "
         f"{_dem_meta['output']['resolution_m']} m GeoTIFF payload retains nodata")

# ---------------- boundaries ----------------
COUNTY_PARTS = sorted(([geom_wgs] if geom_wgs.geom_type == "Polygon" else list(geom_wgs.geoms)),
                      key=lambda g: -g.area)
def build_boundaries(stage):
    # a county can be several polygons (Monroe FL's Keys, the Aleutians): one curve each
    for prim_name, geom, color in [
            (f"County_{k}" if k else "County", part, (0.9, 0.9, 0.9))
            for k, part in enumerate(COUNTY_PARTS)]:
        coords = list(geom.exterior.coords)
        pts = [Gf.Vec3f(float(x), demz(c[0], c[1]) + 3.0, float(y))
               for c, (x, y) in zip(coords, enu_coords(coords))]
        c = UsdGeom.BasisCurves.Define(stage, f"/Boundaries/{prim_name}")
        c.CreatePointsAttr(pts)
        c.CreateCurveVertexCountsAttr([len(pts)])
        c.CreateTypeAttr("linear")
        c.CreateWidthsAttr([60.0])
        c.CreateDisplayColorAttr([color])
    # tribal reservations
    try:
        tr = gpd.read_file(RAW / "tribal" / f"tribal_{FIPS}.geojson")
        for i, row in tr.iterrows():
            g = row.geometry
            polys = [g] if g.geom_type == "Polygon" else list(g.geoms)
            for j, p in enumerate(polys):
                tcoords = list(p.exterior.coords)
                pts = [Gf.Vec3f(float(x), demz(c[0], c[1]) + 4.0, float(y))
                       for c, (x, y) in zip(tcoords, enu_coords(tcoords))]
                # USD prim names allow letters, digits and _ only ("Twenty-Nine Palms")
                prim = re.sub(r"[^A-Za-z0-9_]", "_", str(row["namelsad"]))
                c = UsdGeom.BasisCurves.Define(stage, f"/Boundaries/Tribal/{prim}_{j}")
                c.CreatePointsAttr(pts)
                c.CreateCurveVertexCountsAttr([len(pts)])
                c.CreateTypeAttr("linear"); c.CreateWidthsAttr([80.0])
                c.CreateDisplayColorAttr([(0.85, 0.6, 0.2)])
    except Exception as e:
        print("tribal boundaries skipped:", e)
    # viewer
    (VIEWER_DATA / "boundaries.json").write_text(json.dumps({
        # "county" stays one ring (the largest part) for older viewers; all parts below
        "county": [list(p) for p in enu_coords(list(COUNTY_PARTS[0].exterior.coords))],
        "county_parts": [[list(p) for p in enu_coords(list(part.exterior.coords))] for part in COUNTY_PARTS],
        "tribal": [{"name": r["namelsad"],
                    "rings": [[list(p) for p in enu_coords(list(poly.exterior.coords))]
                              for poly in ([r.geometry] if r.geometry.geom_type == "Polygon" else list(r.geometry.geoms))]}
                   for _, r in gpd.read_file(RAW / "tribal" / f"tribal_{FIPS}.geojson").iterrows()]}))
register("boundaries",
         ("Census 2023 cartographic county polygon" if C.is_pilot else "Census TIGERweb county polygon (current TIGER/Line)")
         + " + TIGER AIANNH (via USFS EDW)",
         "observed", "public domain", "2023/2024" if C.is_pilot else "current/2024", "tribal jurisdiction marked per guardrails")

# ---------------- generic line/point/polygon loaders ----------------
def lines_from_geojson(path, key_filter=None):
    d = json.loads(pathlib.Path(path).read_text())
    out = []
    for f in d["features"]:
        g = f["geometry"]; p = f["properties"]
        if key_filter and not key_filter(p):
            continue
        if g["type"] == "LineString":
            out.append((p, g["coordinates"]))
        elif g["type"] == "MultiLineString":
            for part in g["coordinates"]:
                out.append((p, part))
    return out

def write_curves(stage, root, lines, color_fn, width=30.0, zoff=2.0, viewer=None):
    """lines: list of (props, coords). viewer: list to append viewer segments.
    Curves are draped on the DEM (zoff metres above sampled ground).

    All curves of a layer go into ONE BasisCurves prim (per-curve colour as a uniform
    primvar). One prim per line made USD prim creation the bottleneck and grew worse
    than linearly: 40 k road lines took 132 s, and DC, Manhattan, Monroe FL and
    Capitol Planning Region CT ran into GitHub's 5-hour job limit in build_stage (D-039)."""
    vcount = 0
    pts, counts, colors = [], [], []
    for i, (props, coords) in enumerate(lines):
        if len(coords) < 2:
            continue
        enu_xy = enu_coords(coords)
        pts += [Gf.Vec3f(float(x), demz(c[0], c[1]) + zoff, float(y))
                for c, (x, y) in zip(coords, enu_xy)]
        counts.append(len(coords))
        colors.append(color_fn(props))
        if viewer is not None:
            viewer.append({"pts": [[round(x, 1), round(y, 1)] for x, y in enu_xy],
                           "cls": color_fn(props).__class__ and props})
            vcount += 1
    if counts:
        c = UsdGeom.BasisCurves.Define(stage, f"/{root}/curves")
        c.CreatePointsAttr(pts)
        c.CreateCurveVertexCountsAttr(counts)
        c.CreateTypeAttr("linear")
        c.CreateWidthsAttr([width])
        c.CreateDisplayColorPrimvar(UsdGeom.Tokens.uniform).Set(colors)
    return vcount

ROAD_COLORS = {"motorway": (0.85, 0.3, 0.2), "trunk": (0.85, 0.3, 0.2),
               "primary": (0.9, 0.5, 0.15), "secondary": (0.9, 0.7, 0.2),
               "tertiary": (0.8, 0.8, 0.5)}
def road_color(p):
    return ROAD_COLORS.get(p.get("highway", ""), (0.55, 0.55, 0.55))

def build_roads(stage):
    lines = lines_from_geojson(RAW / "osm" / "roads.geojson")
    segs = []
    write_curves(stage, "Roads", lines, road_color, viewer=segs)
    (VIEWER_DATA / "roads.json").write_text(json.dumps(
        [{"pts": s["pts"], "hwy": s["cls"].get("highway", "road"), "name": s["cls"].get("name")} for s in segs]))
    print("roads:", len(lines))
_osm_meta_f = RAW / "osm" / "_meta.json"
_osm_meta = json.loads(_osm_meta_f.read_text()) if _osm_meta_f.exists() else {}
if _osm_meta.get("source", "").startswith("OpenStreetMap via Geofabrik"):
    _ts = ", ".join(sorted({str(e.get("replication_timestamp") or "unknown") for e in _osm_meta.get("extracts", [])}))
    register("roads", "OpenStreetMap via Geofabrik state extract (D-028)", "observed", "ODbL 1.0",
             f"retrieved {_osm_meta.get('retrieved_utc', '')[:10]}; extract snapshot {_ts}",
             "TIGER cross-check deferred (Census www2 blocked from build network)")
else:  # pilot builds fetched via Overpass (D-022); label unchanged so restaging is byte-stable
    register("roads", "OpenStreetMap via Overpass", "observed", "ODbL 1.0", "retrieved 2026-11-11",
             "TIGER cross-check deferred (Census www2 blocked from build network)")

def build_rail(stage):
    lines = lines_from_geojson(RAW / "rail" / f"rail_ntad_{FIPS}.geojson")
    segs = []
    write_curves(stage, "Rail", lines, lambda p: (0.3, 0.3, 0.35), width=45.0, viewer=segs)
    (VIEWER_DATA / "rail.json").write_text(json.dumps([{"pts": s["pts"], "owner": s["cls"].get("RROWNER1")} for s in segs]))
    print("rail:", len(lines))
register("rail", "BTS NTAD North American Rail Network", "observed", "public domain", "NTAD current")

def build_hydrology(stage):
    lines = lines_from_geojson(RAW / "hydrology" / f"nhd_flowlines_{FIPS}.geojson")
    segs = []
    write_curves(stage, "Hydrology", lines, lambda p: (0.25, 0.45, 0.8), width=25.0, viewer=segs)
    (VIEWER_DATA / "hydrology.json").write_text(json.dumps(
        [{"pts": s["pts"], "name": s["cls"].get("gnis_name")} for s in segs]))
    print("flowlines:", len(lines))
register("hydrology", "USGS NHD flowlines+waterbodies (ArcGIS REST)", "observed", "public domain",
         "current", "flowlines clipped to county envelope; buffer-zone flowlines partial")

def build_power(stage):
    lines = lines_from_geojson(RAW / "osm" / "power.geojson", lambda p: p.get("power") in ("line", "minor_line"))
    segs = []
    write_curves(stage, "Grid/Lines", lines,
                 lambda p: (0.9, 0.2, 0.7) if p.get("power") == "line" else (0.6, 0.4, 0.7),
                 width=22.0, viewer=segs)
    (VIEWER_DATA / "power_lines.json").write_text(json.dumps(
        [{"pts": s["pts"], "kind": s["cls"].get("power"), "voltage": s["cls"].get("voltage")} for s in segs]))
    # substations + generators as instanced markers
    d = json.loads((RAW / "osm" / "power.geojson").read_text())
    subs, gens = [], []
    def centroid_of(g):
        if g["type"] == "Point":
            return g["coordinates"]
        if g["type"] == "LineString":
            cs = g["coordinates"]
        elif g["type"] == "Polygon":
            cs = g["coordinates"][0]
        elif g["type"] == "MultiPolygon":
            cs = g["coordinates"][0][0]
        else:
            return None
        return [sum(c[0] for c in cs) / len(cs), sum(c[1] for c in cs) / len(cs)]
    for f in d["features"]:
        p = f["properties"]; g = f["geometry"]
        c0 = centroid_of(g)
        if not c0 or p.get("power") not in ("substation", "generator"):
            continue
        x, y = enu(*c0)
        if p.get("power") == "substation":
            subs.append((x, y, c0))
        elif p.get("power") == "generator":
            gens.append((x, y, c0, p.get("generator:source", "unknown")))
    # D-065: one PointInstancer per kind, as for buildings (D-039). One prim per point stalled
    # Kern CA (06029): 509,400 OSM power features, nearly all individually mapped solar panels,
    # ran 5 h 45 min in this loop until the 6-hour limit (build #47).
    if subs:
        inst = UsdGeom.PointInstancer.Define(stage, "/Grid/Substations")
        cube = UsdGeom.Cube.Define(stage, "/Grid/Substations/prototypes/box")
        cube.CreateSizeAttr(25.0)
        cube.CreateDisplayColorAttr([(0.9, 0.2, 0.7)])
        inst.CreatePrototypesRel().SetTargets([cube.GetPath()])
        inst.CreateProtoIndicesAttr([0] * len(subs))
        inst.CreatePositionsAttr([Gf.Vec3f(float(x), demz(*ll) + 12.5, float(y)) for x, y, ll in subs])
    if gens:
        inst = UsdGeom.PointInstancer.Define(stage, "/Grid/Generators")
        cyl = UsdGeom.Cylinder.Define(stage, "/Grid/Generators/prototypes/mast")
        cyl.CreateRadiusAttr(3.0); cyl.CreateHeightAttr(80.0)
        cyl.CreateDisplayColorAttr([(0.95, 0.95, 0.95)])
        inst.CreatePrototypesRel().SetTargets([cyl.GetPath()])
        inst.CreateProtoIndicesAttr([0] * len(gens))
        inst.CreatePositionsAttr([Gf.Vec3f(float(x), demz(*ll) + 40.0, float(y)) for x, y, ll, _ in gens])
    (VIEWER_DATA / "power_points.json").write_text(json.dumps(
        {"substations": [[round(x, 1), round(y, 1)] for x, y, _ in subs],
         "generators": [[round(x, 1), round(y, 1), s] for x, y, _, s in gens]}))
    print("power lines:", len(lines), "subs:", len(subs), "gens:", len(gens))
register("grid", "OSM power=* (cross-check per manifest); EIA-860/861 tabular in layers_raw/grid",
         "observed", "ODbL 1.0 / public domain", "2024-2026",
         "EIA Atlas transmission REST deferred; feeders NOT public - to be synthesized as 'assumed'")

# ---------------- buildings ----------------
def infer_height(props):
    b = (props.get("building") or "").lower()
    if b in ("farm_auxiliary", "barn", "silo"): return 6.0
    if b in ("commercial", "retail", "supermarket"): return 6.5
    if b in ("industrial", "warehouse"): return 8.0
    if b in ("church", "school", "hospital", "public"): return 9.0
    if b in ("house", "residential", "detached", "yes", ""): return 4.5
    return 5.0

OVT_FILE = RAW / "buildings_overture" / f"overture_buildings_{FIPS}.geojson"


def _safe_shape(g):
    """shapely geometry, or None: OSM relations can carry degenerate rings shapely refuses."""
    from shapely.geometry import shape as _shape
    try:
        return _shape(g)
    except (ValueError, TypeError, KeyError):
        return None


def overture_fill(osm_polys):
    """Overture non-OSM footprints whose centre is not inside an OSM building (D-037).

    osm_polys: shapely footprints of the OSM buildings kept near the county. Overture
    covers the county plus ~1 km too, so OSM buildings further out cannot match (D-067)."""
    if not OVT_FILE.exists():
        return []
    ovt = list(geojson_lines.iter_features(OVT_FILE))
    if not ovt:
        return []
    from shapely import STRtree
    from shapely.geometry import shape as _shape
    pts = [_shape(f["geometry"]).representative_point() for f in ovt]  # Overture: valid by spec
    dup = set()
    if osm_polys and pts:
        hit = STRtree(osm_polys).query(pts, predicate="within")
        dup = set(int(i) for i in hit[0])
    keep = [f for i, f in enumerate(ovt) if i not in dup]
    print(f"overture fill: {len(keep)} added, {len(dup)} already in OSM", flush=True)
    return keep


def _ovt_height(p):
    if p.get("height"):
        return round(float(p["height"]), 1)
    if p.get("num_floors"):
        return round(3.0 * float(p["num_floors"]) + 1.5, 1)
    return infer_height({"building": p.get("class") or ""})


def build_buildings(stage):
    # Draw buildings in the county plus ~1 km, as the Overture fill already is (D-037).
    # The OSM layer covers the whole buffered bbox, which for Monroe FL reaches Miami and
    # for DC most of the inner suburbs: hundreds of thousands of buildings outside the
    # county, each a USD prim (D-038). Roads and other context layers keep the bbox.
    # Streamed one feature at a time, keeping only what is drawn: Los Angeles's bbox
    # outgrew a 16 GB runner when the layer was loaded whole (D-067).
    from shapely.prepared import prep as _prep
    near = _prep(geom_wgs.buffer(0.01))
    n = n_all = 0; viewer = []; osm_polys = []
    positions, scales = [], []  # one PointInstancer, not one prim per building (D-039)

    def add(f, src):
        nonlocal n
        g = f["geometry"]
        if g["type"] == "Polygon":
            ring = g["coordinates"][0]
        elif g["type"] == "MultiPolygon":
            ring = g["coordinates"][0][0]
        else:
            return
        h = infer_height(f["properties"]) if src == "osm" else _ovt_height(f["properties"])
        xs, ys = zip(*enu_coords(ring))
        cx, cy = float(np.mean(xs)), float(np.mean(ys))
        w = float(max(xs) - min(xs)); dep = float(max(ys) - min(ys))
        if w < 2 or dep < 2:
            return
        base = demz(float(np.mean([c[0] for c in ring])), float(np.mean([c[1] for c in ring])))
        positions.append(Gf.Vec3f(cx, base + h / 2, cy))
        scales.append(Gf.Vec3f(max(w, 3), h, max(dep, 3)))
        n += 1
        v = {"c": [round(cx, 1), round(cy, 1)], "w": round(w, 1), "d": round(dep, 1), "h": h,
             "kind": (f["properties"].get("building", "yes") if src == "osm"
                      else f["properties"].get("class") or "yes")}
        if src == "ovt":
            v["src"] = f["properties"].get("source") or "Overture"
        viewer.append(v)

    n_osm = 0
    for f in geojson_lines.iter_features(RAW / "osm" / "buildings.geojson"):
        n_all += 1
        if not f.get("geometry"):
            continue
        shp = _safe_shape(f["geometry"])
        if shp is None or shp.is_empty or not near.contains(shp.representative_point()):
            continue
        n_osm += 1
        if f["geometry"]["type"] in ("Polygon", "MultiPolygon"):
            osm_polys.append(shp)
        add(f, "osm")
        if n_all % 500_000 == 0:
            print(f"  buildings read: {n_all}, kept {n_osm}", flush=True)
    print(f"buildings: {n_osm} of {n_all} OSM footprints within ~1 km of the county", flush=True)
    for f in overture_fill(osm_polys):
        add(f, "ovt")
    del osm_polys
    if n:
        inst = UsdGeom.PointInstancer.Define(stage, "/Buildings/instancer")
        cube = UsdGeom.Cube.Define(stage, "/Buildings/instancer/prototypes/box")
        cube.CreateSizeAttr(1.0)
        cube.CreateDisplayColorAttr([(0.75, 0.72, 0.68)])
        inst.CreatePrototypesRel().SetTargets([cube.GetPath()])
        inst.CreateProtoIndicesAttr([0] * n)
        inst.CreatePositionsAttr(positions)
        inst.CreateScalesAttr(scales)
    with open(VIEWER_DATA / "buildings.json", "w") as fh:
        json.dump(viewer, fh)
    print("buildings extruded:", n)
_ovt_meta_f = RAW / "buildings_overture" / "_meta.json"
if _ovt_meta_f.exists():  # D-037: OSM first, Overture (Microsoft/Google ML, Esri) fills gaps
    _om = json.loads(_ovt_meta_f.read_text())
    register("buildings", f"OpenStreetMap building footprints + Overture Maps buildings release "
             f"{_om['release']} (non-OSM: {', '.join(sorted(_om.get('by_source', {})))})",
             "observed (footprint), derived (height)", "ODbL 1.0",
             f"OSM {_osm_meta.get('retrieved_utc', '')[:10] or 'per roads'}; Overture {_om['release']}",
             "OSM first; Overture footprint kept only where its centre is not inside an OSM "
             "building; heights from Overture height/floors when present, else footprint class")
else:
    register("buildings", "OpenStreetMap building footprints", "observed (footprint), derived (height)",
             "ODbL 1.0", "retrieved 2026-11-11",
             "heights inferred from footprint class per manifest rule; MS footprints fallback not needed")

# ---------------- facilities: hospitals, schools, water systems ----------------
def _geom_ll(f):
    """Representative lon/lat for any OSM geometry (overpass `out geom` turns
    ways into LineStrings and relations into Polygons). Centroid of vertices;
    Point is exact. Skipping non-Point features dropped 33 of 60 McDowell
    schools and forced Wilcox's hospital onto a town-centroid fallback even
    though its way was mapped (2026-11-12)."""
    g = f["geometry"]; t = g["type"]; c = g["coordinates"]
    if t == "Point":
        return c[0], c[1]
    if t == "LineString":
        pts = c
    elif t == "Polygon":
        pts = c[0]
    elif t == "MultiPolygon":
        pts = [p for poly in c for p in poly[0]]
    else:
        return None
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))

import re as _re
def _norm_name(s):
    return _re.sub(r"[^A-Z0-9 ]", "", str(s).upper())

_NAME_STOP = {"HOSPITAL", "MEDICAL", "CENTER", "CENTRE", "THE", "OF", "AND", "AT", "CITY", "COMMUNITY", "COUNTY", "MEMORIAL", "REGIONAL", "HEALTH", "CARE"}

def build_facilities(stage):
    hosp = pd_read(REPO / "data" / "facility_hospital.csv")
    hc = hosp[hosp["fips5"] == FIPS]
    osm_hc = json.loads((RAW / "osm" / "healthcare.geojson").read_text())["features"]
    viewer = {"hospitals": [], "schools": [], "water_systems": []}
    i = 0
    for _, r in hc.iterrows():
        # match to OSM by significant name tokens (punctuation-insensitive),
        # any geometry type via centroid; else place at town centroid
        name = str(r["Facility Name"])
        toks = [t for t in _norm_name(name).split() if t not in _NAME_STOP and len(t) > 1]
        frag = name.split()[0].upper()
        xy = ll = None
        for f in osm_hc:
            nm = _norm_name(f["properties"].get("name") or "")
            hit = (len(toks) >= 2 and all(t in nm for t in toks[:2])) or (toks and toks[0] in nm) or (frag in nm)
            if hit:
                ll = _geom_ll(f)
                if ll: xy = enu(*ll); break
        tag = "observed (OSM geocoded)" if xy else "derived (town-centroid fallback)"
        if not xy:
            town = str(r["City/Town"]).upper()
            pl = json.loads((RAW / "osm" / "places.geojson").read_text())["features"]
            for f in pl:
                if (f["properties"].get("name") or "").upper() == town:
                    ll = f["geometry"]["coordinates"]; xy = enu(*ll); break
        if not xy:
            continue
        cyl = UsdGeom.Cylinder.Define(stage, f"/Facilities/Hospitals/h{i}")
        cyl.CreateRadiusAttr(30.0); cyl.CreateHeightAttr(40.0)
        UsdGeom.XformCommonAPI(cyl).SetTranslate((float(xy[0]), demz(*ll) + 20.0, float(xy[1])))
        UsdGeom.Mesh(cyl.GetPrim()).CreateDisplayColorAttr([(0.9, 0.1, 0.15)])
        cyl.GetPrim().SetCustomData({"name": name, "type": r["Hospital Type"],
                                     "emergency": r["Emergency Services"], "provenance": tag})
        viewer["hospitals"].append({"name": name, "type": r["Hospital Type"], "pos": [round(xy[0],1), round(xy[1],1)], "provenance": tag})
        i += 1
    sc = json.loads((RAW / "osm" / "schools.geojson").read_text())["features"]
    j = 0
    for f in sc:
        ll = _geom_ll(f)   # ways/relations included via centroid, not dropped
        if not ll:
            continue
        x, y = enu(*ll)
        cone = UsdGeom.Cone.Define(stage, f"/Facilities/Schools/s{j}")
        cone.CreateRadiusAttr(25.0); cone.CreateHeightAttr(25.0)
        UsdGeom.XformCommonAPI(cone).SetTranslate((float(x), demz(*ll) + 12.5, float(y)))
        UsdGeom.Mesh(cone.GetPrim()).CreateDisplayColorAttr([(0.2, 0.5, 0.9)])
        viewer["schools"].append({"name": f["properties"].get("name"), "pos": [round(x,1), round(y,1)]})
        j += 1
    wsy = pd_read(RAW / "water_systems" / f"sdwis_systems_{FIPS}.csv")
    wsy = wsy[wsy.get("pws_activity_code", "A") == "A"] if "pws_activity_code" in wsy.columns else wsy
    town_xy, town_ll = {}, {}
    for f in json.loads((RAW / "osm" / "places.geojson").read_text())["features"]:
        # settlements only (D-070): a county node shares its name with a town (Thurston County's
        # node sits on Pender) and used to overwrite it, so a village's system landed 7 km away
        if f["properties"].get("place") not in SETTLEMENTS or f["geometry"]["type"] != "Point":
            continue
        nm = (f["properties"].get("name") or "").upper()
        if nm in town_xy:
            continue
        town_xy[nm] = enu(*f["geometry"]["coordinates"])
        town_ll[nm] = f["geometry"]["coordinates"]
    k = 0
    def town_in_name(n):
        """'THURSTON, VILLAGE OF' / 'CITY OF PENDER' / 'TOWN OF X' -> the town's name."""
        m = re.match(r"^(?:(?:CITY|VILLAGE|TOWN)\s+OF\s+)?([A-Z .'-]+?)(?:,\s*(?:CITY|VILLAGE|TOWN)\s+OF)?(?:\s+\(.*\))?$", n.upper())
        return m.group(1).strip() if m else ""
    def _s(v):
        # pandas NaN is truthy - "nan" must not win the or-chain (0/11 Chautauqua
        # systems placed 2026-11-12 because city_name was all-NaN and str(nan)
        # short-circuited the populated city_served)
        s = "" if v is None else str(v)
        return "" if s.lower() == "nan" else s
    # D-030: positions from place_water_systems.py when present (OSM place, then Census
    # Gazetteer place); otherwise the original OSM-place name match (pilot builds).
    locf = RAW / "water_systems" / f"sdwis_locations_{FIPS}.csv"
    loc = {}
    if locf.exists():
        wsy = wsy.drop_duplicates("pwsid")
        for _, lr in pd_read(locf).iterrows():
            if _s(lr.get("lon")) and _s(lr.get("lat")):
                loc[_s(lr.get("pwsid"))] = (float(lr["lon"]), float(lr["lat"]), _s(lr.get("method")))
    for _, r in wsy.iterrows():
        if locf.exists():
            hit = loc.get(_s(r.get("pwsid")))
            if not hit:
                continue
            ll = (hit[0], hit[1])
            xy = enu(*ll)
        else:
            # the town served first, then the town in the system's own name, and the operator's
            # mailing city last (D-070): Thurston's village system has no served town and a mailing
            # address in Pender, so it was drawn in Pender
            cands = [_s(r.get("city_served")).split(",")[0], town_in_name(_s(r.get("pws_name"))), _s(r.get("city_name"))]
            city = next((c.upper() for c in cands if c and c.upper() in town_xy), "")
            xy = town_xy.get(city)
            if not xy:
                continue
            ll = town_ll[city]
        sp = UsdGeom.Sphere.Define(stage, f"/Facilities/WaterSystems/w{k}")
        sp.CreateRadiusAttr(18.0)
        UsdGeom.XformCommonAPI(sp).SetTranslate((float(xy[0]) + 40.0 * (k % 3), demz(*ll) + 18.0, float(xy[1])))
        UsdGeom.Mesh(sp.GetPrim()).CreateDisplayColorAttr([(0.2, 0.75, 0.75)])
        viewer["water_systems"].append({"name": _s(r.get("pws_name")) or _s(r.get("pwsid")) or "PWS",
                                        "pop": _s(r.get("population_served_count")), "pos": [round(xy[0],1), round(xy[1],1)]})
        k += 1
    (VIEWER_DATA / "facilities.json").write_text(json.dumps(viewer))
    print("hospitals:", i, "schools:", j, "water systems:", k)
register("facilities", "CMS Hospital General Information (bundle) + OSM schools + EPA SDWIS",
         "observed (facility attrs); derived (some positions)", "public domain / ODbL", "2024-2026",
         "NCES EDGE school layer deferred (nces.ed.gov blocked); OSM schools interim")

def pd_read(p):
    import pandas as pd
    return pd.read_csv(p, dtype=str, low_memory=False)

# ---------------- bridges ----------------
def build_bridges(stage):
    d = json.loads((RAW / "bridges" / f"nbi_{FIPS}.geojson").read_text())
    cond_color = {"G": (0.2, 0.7, 0.2), "F": (0.85, 0.7, 0.1), "P": (0.9, 0.15, 0.1)}
    viewer = []
    i = 0
    import math
    for f in d["features"]:
        ll = f["geometry"]["coordinates"]
        x, y = enu(*ll)
        if not (math.isfinite(x) and math.isfinite(y)):
            continue
        cond = f["properties"].get("bridge_condition") or "?"
        cube = UsdGeom.Cube.Define(stage, f"/Bridges/b{i}")
        cube.CreateSizeAttr(15.0)
        UsdGeom.XformCommonAPI(cube).SetTranslate((float(x), demz(*ll) + 7.5, float(y)))
        UsdGeom.Mesh(cube.GetPrim()).CreateDisplayColorAttr([cond_color.get(cond, (0.5, 0.5, 0.5))])
        cube.GetPrim().SetCustomData({k: v for k, v in f["properties"].items() if v})
        viewer.append({"pos": [round(x,1), round(y,1)], "cond": cond,
                       "carries": f["properties"].get("carries"), "crosses": f["properties"].get("crosses"),
                       "year_built": f["properties"].get("year_built")})
        i += 1
    (VIEWER_DATA / "bridges.json").write_text(json.dumps(viewer))
    print("bridges:", i)
register("bridges", "FHWA National Bridge Inventory 2024", "observed", "public domain", "2024",
         "condition codes G/F/P from NBI BRIDGE_CONDITION")

# ---------------- land tenure ----------------
def build_land_tenure(stage):
    try:
        lt = gpd.read_file(RAW / "land_tenure" / f"land_tenure_{FIPS}.geojson")
    except Exception as e:
        print("land tenure skipped:", e); return
    viewer = []
    own_color = {"TRIB": (0.85, 0.6, 0.2), "USACE": (0.3, 0.4, 0.7), "SDNR": (0.3, 0.65, 0.3),
                 "CNTY": (0.6, 0.6, 0.4)}
    for i, row in lt.iterrows():
        g = row.geometry
        polys = [g] if g.geom_type == "Polygon" else (list(g.geoms) if g.geom_type == "MultiPolygon" else [])
        for j, p in enumerate(polys[:3]):
            lcoords = list(p.exterior.coords)
            pts = [Gf.Vec3f(float(x), demz(c[0], c[1]) + 2.5, float(y))
                   for c, (x, y) in zip(lcoords, enu_coords(lcoords))]
            c = UsdGeom.BasisCurves.Define(stage, f"/LandTenure/p{i}_{j}")
            c.CreatePointsAttr(pts); c.CreateCurveVertexCountsAttr([len(pts)])
            c.CreateTypeAttr("linear"); c.CreateWidthsAttr([40.0])
            c.CreateDisplayColorAttr([own_color.get(row.get("Mang_Type"), (0.5, 0.5, 0.5))])
        viewer.append({"type": row.get("Mang_Type"), "name": row.get("Unit_Nm")})
    (VIEWER_DATA / "land_tenure.json").write_text(json.dumps(viewer))
    print("land tenure parcels:", len(lt))
register("land_tenure", "USGS PAD-US 3.0 Fee Manager", "observed", "public domain", "3.0",
         "tribal fee parcels overlap tribal_boundaries; jurisdiction marker authoritative there")

# ---------------- root stage ----------------
def build_root(layer_files):
    path = STAGE / f"{FIPS}_{COUNTY}.usda"
    stage = Usd.Stage.CreateNew(str(path))
    root = stage.GetRootLayer()
    root.subLayerPaths = [f"./{f}" for f in layer_files]
    stage.SetMetadata("metersPerUnit", 1.0)
    stage.SetMetadata("upAxis", "Y")
    stage.SetMetadata("customLayerData", {"ruralsim": {
        "county_fips": FIPS, "county": f"{C.county_name}, {C.st}",
        "coordinate_system": "local ENU metres; origin at county centroid",
        "enu_origin_wgs84": list(ORIGIN), "projection": UTM,
        "built_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "fidelity_tier": "T1 geometry (observed layers) / feeders-broadband-solar assumed",
        "layers": LAYER_META,
        "guardrails": ["no real-person data", "election tables excluded from objective",
                       "tribal data sovereignty: jurisdiction marked, tribal layers observed-only"],
    }})
    root.Save()
    print("root stage:", path)

order = ["terrain", "land_tenure", "boundaries", "roads", "rail", "hydrology",
         "grid", "buildings", "bridges", "facilities"]
builders = {"terrain": build_terrain, "boundaries": build_boundaries, "roads": build_roads,
            "rail": build_rail, "hydrology": build_hydrology, "grid": build_power,
            "buildings": build_buildings, "facilities": build_facilities,
            "bridges": build_bridges, "land_tenure": build_land_tenure}
files = []
for name in order:
    print(f"--- {name}")
    files.append(write_layer(name, builders[name]))
build_root(files)

# population scrubber series (context only; observed Census estimates)
import pandas as pd
cy = pd.read_csv(REPO / "data" / "county_year.csv", dtype={"fips5": str}, low_memory=False)
cy = cy[cy["fips5"] == FIPS].sort_values("year")
pop = [{"year": int(r["year"]), "population": int(r["population"]),
        "vintage": int(r["popest_vintage"])}
       for _, r in cy.iterrows()
       if np.isfinite(r["population"]) and 2010 <= int(r["year"]) <= 2024]
(VIEWER_DATA / "population_series.json").write_text(json.dumps(pop))
print("population series:", len(pop), "years")

# materialize viewer from template (keeps all county viewers on one code path)
import shutil
tpl = (REPO / "tools" / "viewer_template.html").read_text()
vdir = W / "viewer"; vdir.mkdir(parents=True, exist_ok=True)
html = (tpl.replace("{{COUNTY_NAME}}", C.county_name).replace("{{ST}}", C.st)
           .replace("{{FIPS}}", FIPS).replace("{{KIND}}", "pilot" if C.is_pilot else "county").replace("{{UTM}}", UTM.replace("EPSG:", "EPSG:")))
(vdir / "index.html").write_text(html)
vendor_src = REPO / "worlds" / "31173_thurston_ne" / "viewer" / "vendor"
vendor_dst = vdir / "vendor"
if vendor_src.exists() and not vendor_dst.exists():
    shutil.copytree(vendor_src, vendor_dst)
print("viewer materialized at", vdir)
# copy stage to repo (/mnt does not support USD's atomic rename writes)
import shutil
final_dir = W / "stage"; final_dir.mkdir(parents=True, exist_ok=True)
for f in STAGE_TMP.glob("*.usda"):
    shutil.copyfile(f, final_dir / f.name)
print("stage copied to", final_dir)
# greenery and water for the viewer (D-068): land-cover texture + lake polygons, from layers
# already fetched (CDL, NHD waterbodies). A failure here is reported in the layer panel and the
# log; it does not stop a county build, because every other layer is still good.
try:
    import land_water
    LAYER_META.update(land_water.build(W, VIEWER_DATA))
    print("land cover + waterbodies:", ", ".join(sorted(k for k in ("land_cover", "waterbodies") if k in LAYER_META)))
except Exception as e:  # noqa: BLE001
    print(f"LAND_WATER FAILED: {type(e).__name__}: {e}")
    LAYER_META["land_cover"] = {"source": "USDA NASS Cropland Data Layer", "provenance": "missing",
                                "license": "public domain", "vintage": "", "notes": f"build failed: {e}"[:300]}
# names a person can click (D-070): towns, named streams and lakes, substations, utilities and
# community water systems, from layers already fetched. Optional like land cover: a failure is
# logged and the viewer simply shows no labels.
# public civic data (D-073): Census town populations and limits, utility areas, fire/EMS stations,
# FCC fiber by hexagon. Fetched here if the county has none yet; optional like the rest.
try:
    import civic
    if not (W / "layers_raw" / "civic" / "_meta.json").exists():
        _cache = REPO / ".cache" / "civic"
        _reader = None
        if os.environ.get("R2_ACCESS_KEY_ID"):
            from publish_world import bucket as _bucket, client as _client
            _reader = civic.r2_fiber_reader(_client(), _bucket(), _cache)
        civic.fetch(W, FIPS, civic.grid_bbox(json.loads((VIEWER_DATA / "terrain_meta.json").read_text())),
                    civic.Sources(_cache, bdc_reader=_reader))
    LAYER_META.update(civic.build(W, VIEWER_DATA))
    print("civic:", ", ".join(f"{k}: {v['notes'].split('.')[0]}" for k, v in LAYER_META.items()
                              if k in ("town_limits", "utility_territories", "fiber")))
except Exception as e:  # noqa: BLE001
    print(f"CIVIC FAILED: {type(e).__name__}: {e}")
try:
    import places
    LAYER_META.update(places.build(W, VIEWER_DATA))
    print("places:", LAYER_META["places"]["notes"].split(". ")[0])
except Exception as e:  # noqa: BLE001
    print(f"PLACES FAILED: {type(e).__name__}: {e}")
(VIEWER_DATA / "layer_meta.json").write_text(json.dumps(LAYER_META, indent=2))
print("stage assembly complete")
