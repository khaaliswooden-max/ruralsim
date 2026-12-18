#!/usr/bin/env python3
"""Town detail tiles: 10 m terrain, 30 m land cover and real building outlines near towns (D-074).

    python3 tools/detail.py 31173                 # build viewer_data/detail/ for a built world
    python3 tools/detail.py 31173 --cdl <tif|url> # land cover from another CDL raster

The county mesh is sampled every ~160 m and its land-cover texture every 60 m, so the county
opens fast on a phone (D-500). Near towns that is too coarse: a creek bank, a rail cut or a
block of houses disappears. This step cuts the area around each town into 3 km squares on a
grid fixed to the county's ENU origin and writes, for each square, one small binary file the
viewer fetches only when someone opens that town or zooms in close:

    terrain       USGS 3DEP 1/3 arc-second (~10 m), resampled to a 10 m grid (301 x 301,
                  edges shared with the next square), read as windows of USGS's own
                  Cloud-Optimized GeoTIFFs (prd-tnm.s3.amazonaws.com, public domain)
    land cover    USDA NASS Cropland Data Layer at its native 30 m (100 x 100), folded into the
                  county texture's ten classes, no smoothing
    buildings     outlines from OpenStreetMap, filled from Overture where OSM has none (D-037),
                  outer ring only, 0.25 m precision, with a height and a class; no name,
                  address or any other tag is kept (D-070 privacy lines)

Which squares: every town in the county from places.json that is a Census place or an OSM city,
town, village or suburb, its Census limits from areas.json when it has them (otherwise a radius
by OSM class), cut to 4.5 km around the town's point so a
big city cannot take the whole allowance, larger towns first, at most MAX_CELLS squares.

File format (little-endian), viewer_data/detail/<id>.bin:
    b"RSD1", u32 header length, header JSON, zero padding to 4 bytes, then in order
    int16[301*301]   terrain: decimetres above header.z0, row 0 north; each row stores its
                     first value as the change from the row above and the rest as the change
                     from the cell to the west (compresses ~2x better than heights)
    uint8[100*100]   land-cover class (land_water.CLASSES; 0 = no data), row 0 north
    padding to 2 bytes
    uint16[n]        vertex count per building
    uint16[n]        height, decimetres
    int16[2*sum]     x, y per vertex in quarter metres from the square's south-west corner
    uint8[n]         class: 0 house/other, 1 commercial, 2 industrial, 3 farm, 4 civic

viewer_data/detail.json lists the squares (id, ENU rectangle, bytes) and the sources.
"""
from __future__ import annotations

import argparse, datetime, gzip, json, math, os, pathlib, struct, sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import heights  # noqa: E402

CELL_M = 3000.0
DEM_M = 10.0
LC_M = 30.0
N_DEM = int(CELL_M / DEM_M) + 1        # 301: shared edges
N_LC = int(CELL_M / LC_M)              # 100
MAX_CELLS = 96
TOWN_CAP_M = 4500.0                    # a town's area is cut to this radius around its point
RADIUS = {"city": 2500.0, "town": 1500.0, "village": 900.0, "suburb": 900.0, "hamlet": 450.0,
          "locality": 350.0, "neighbourhood": 400.0, "quarter": 600.0}
KIND_RANK = {"city": 0, "town": 1, "suburb": 2, "village": 3, "quarter": 4, "hamlet": 5,
             "neighbourhood": 6, "locality": 7}
DEM_URL = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/current/{t}/USGS_13_{t}.tif"
DEM_SOURCE = "USGS 3D Elevation Program, 1/3 arc-second (~10 m) seamless DEM, current release"
DATA_BASE = (os.environ.get("RURALSIM_DATA_BASE") or "https://data.ruralsim.io").rstrip("/")
CDL_YEAR = int(os.environ.get("RURALSIM_CDL_YEAR", "2025"))
GDAL_HTTP = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
                 GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="2", VSI_CACHE="TRUE")

KIND_CODE = {"commercial": 1, "retail": 1, "supermarket": 1, "office": 1, "hotel": 1,
             "industrial": 2, "warehouse": 2, "manufacture": 2,
             "farm_auxiliary": 3, "barn": 3, "silo": 3, "agricultural": 3, "greenhouse": 3, "cowshed": 3,
             "stable": 3, "church": 4, "school": 4, "hospital": 4, "public": 4, "civic": 4,
             "religious": 4, "education": 4, "government": 4, "fire_station": 4, "chapel": 4}


def cell_id(i: int, j: int) -> str:
    return f"x{i}y{j}"


def cell_rect(i: int, j: int) -> tuple[float, float, float, float]:
    return i * CELL_M, j * CELL_M, (i + 1) * CELL_M, (j + 1) * CELL_M


# ---------------- which squares ----------------
def _town_area(t: dict, limits: dict):
    from shapely.geometry import Point, Polygon, MultiPolygon
    p = Point(*t["pos"])
    g = None
    lim = limits.get((t.get("census") or {}).get("geoid"))
    if lim:
        polys = [Polygon(r[0], r[1:]) for r in lim["rings"] if len(r[0]) >= 3]
        g = MultiPolygon(polys).buffer(0) if polys else None
    if g is None or g.is_empty:
        g = p.buffer(RADIUS.get(t.get("kind"), 500.0))
    else:
        g = g.buffer(150.0)
    return g.intersection(p.buffer(TOWN_CAP_M))


def select_cells(tm: dict, places: dict, areas: dict | None, max_cells: int = MAX_CELLS):
    """[(i, j), ...] in priority order, and the towns each square serves."""
    xs, ys = tm["enu_x"], tm["enu_y"]
    gx0, gx1, gy0, gy1 = min(xs[0], xs[-1]), max(xs[0], xs[-1]), min(ys[0], ys[-1]), max(ys[0], ys[-1])
    limits = {t["geoid"]: t for t in (areas or {}).get("town_limits", []) if t.get("geoid")}
    # a Census place, or what OSM maps as a city, town, village or suburb; an unincorporated
    # hamlet or locality with no Census place is left to the county mesh (Wilcox AL: 48 of 55)
    towns = [t for t in places.get("towns", []) if t.get("in", True) and t.get("pos")
             and (t.get("census") or t.get("kind") in ("city", "town", "village", "suburb"))]
    towns.sort(key=lambda t: (-((t.get("census") or {}).get("pop") or 0), KIND_RANK.get(t.get("kind"), 9), t["name"]))
    order, serves = [], {}
    for t in towns:
        g = _town_area(t, limits)
        if g.is_empty:
            continue
        x0, y0, x1, y1 = g.bounds
        from shapely.geometry import box
        for i in range(math.floor(x0 / CELL_M), math.floor(x1 / CELL_M) + 1):
            for j in range(math.floor(y0 / CELL_M), math.floor(y1 / CELL_M) + 1):
                r = cell_rect(i, j)
                if r[0] < gx0 or r[2] > gx1 or r[1] < gy0 or r[3] > gy1:
                    continue                      # the square must sit inside the county mesh
                if not g.intersects(box(*r)):
                    continue
                if (i, j) not in serves:
                    if len(order) >= max_cells:
                        continue
                    order.append((i, j)); serves[(i, j)] = []
                serves[(i, j)].append(t["name"])
    return order, serves


# ---------------- terrain ----------------
def _dem_tiles(w: float, s: float, e: float, n: float) -> list[str]:
    out = []
    for lat in range(math.floor(s) + 1, math.floor(n) + 2):
        for lon in range(math.floor(w), math.floor(e) + 1):
            if lon >= 0:
                continue                           # western hemisphere only (USGS naming)
            out.append(f"n{lat:02d}w{-lon:03d}")
    return out


class Raster:
    """Windows of one or more geographic or projected rasters, resampled to a UTM grid."""

    def __init__(self, urls: list[str], categorical: bool = False):
        import rasterio
        for k, v in GDAL_HTTP.items():
            os.environ.setdefault(k, v)            # GDAL reads its options from the environment
        self.srcs = []
        for u in urls:
            try:
                self.srcs.append(rasterio.open(u if not u.startswith("http") else f"/vsicurl/{u}"))
            except Exception as e:  # noqa: BLE001  (a missing 1-degree tile: ocean, border)
                print(f"detail: {u.rsplit('/', 1)[-1]} not readable ({str(e)[:80]})", flush=True)
        self.categorical = categorical

    def close(self):
        for s in self.srcs:
            s.close()

    def sample(self, utm: str, west: float, north: float, res: float, n: int, ll_bounds) -> np.ndarray:
        """n x n grid whose pixel centres start at (west, north) in UTM metres, spacing res."""
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.transform import Affine
        from rasterio.warp import reproject, transform_bounds
        from rasterio.windows import from_bounds
        nod = 0 if self.categorical else np.nan
        out = np.full((n, n), nod, dtype=np.uint8 if self.categorical else np.float32)
        dst_t = Affine(res, 0, west - res / 2, 0, -res, north + res / 2)
        for src in self.srcs:
            b = transform_bounds("EPSG:4326", src.crs, *ll_bounds)
            sb = src.bounds
            if b[2] <= sb.left or b[0] >= sb.right or b[3] <= sb.bottom or b[1] >= sb.top:
                continue
            win = from_bounds(max(b[0], sb.left), max(b[1], sb.bottom), min(b[2], sb.right), min(b[3], sb.top),
                              src.transform).round_offsets().round_lengths()
            if win.width < 1 or win.height < 1:
                continue
            arr = src.read(1, window=win, boundless=False)
            if not self.categorical:
                arr = arr.astype(np.float32)
                if src.nodata is not None:
                    arr[arr == src.nodata] = np.nan
                arr[arr < -1000] = np.nan
            tmp = np.full_like(out, nod)
            reproject(arr, tmp, src_transform=src.window_transform(win), src_crs=src.crs,
                      src_nodata=nod, dst_transform=dst_t, dst_crs=utm, dst_nodata=nod,
                      resampling=Resampling.nearest if self.categorical else Resampling.bilinear)
            fill = (tmp != 0) if self.categorical else np.isfinite(tmp)
            out[fill] = tmp[fill]
        return out


def encode_dem(z: np.ndarray) -> tuple[bytes, float]:
    z0 = float(np.floor(np.nanmin(z)))
    q = np.round((z - z0) * 10.0).astype(np.int64)
    d = np.empty_like(q)
    d[:, 1:] = q[:, 1:] - q[:, :-1]
    d[0, 0] = q[0, 0]
    d[1:, 0] = q[1:, 0] - q[:-1, 0]
    if d.max() > 32767 or d.min() < -32768:
        raise ValueError("terrain step too large for int16")
    return d.astype("<i2").tobytes(), z0


def decode_dem(b: bytes, z0: float, n: int = N_DEM) -> np.ndarray:
    d = np.frombuffer(b, dtype="<i2").astype(np.int64).reshape(n, n)
    col0 = np.cumsum(d[:, 0])
    q = np.cumsum(np.concatenate([col0[:, None], d[:, 1:]], axis=1), axis=1)
    return q / 10.0 + z0


# ---------------- buildings ----------------
def footprints(world: pathlib.Path, fips: str, cells: list[tuple[int, int]], to_enu) -> dict:
    """{(i, j): [(ring ENU ndarray, height m, class code)]} for buildings whose point is in a square."""
    import geojson_lines
    from shapely import STRtree
    from shapely.geometry import shape, Polygon, MultiPolygon
    want = set(cells)
    out = {c: [] for c in cells}
    if not want:
        return out
    xs = [c[0] for c in cells]; ys = [c[1] for c in cells]
    bx0, bx1, by0, by1 = min(xs) * CELL_M, (max(xs) + 1) * CELL_M, min(ys) * CELL_M, (max(ys) + 1) * CELL_M

    def outer(g):
        if g["type"] == "Polygon":
            return g["coordinates"][0] if g["coordinates"] else None
        if g["type"] == "MultiPolygon":
            rs = [p[0] for p in g["coordinates"] if p]
            return max(rs, key=len) if rs else None
        return None

    def take(f, h, kind, osm_polys=None):
        ring = outer(f.get("geometry") or {})
        if not ring or len(ring) < 4:
            return
        lon = [c[0] for c in ring]; lat = [c[1] for c in ring]
        ex, ey = to_enu(lon, lat)
        cx, cy = float(np.mean(ex)), float(np.mean(ey))
        if not (bx0 <= cx < bx1 and by0 <= cy < by1):
            return
        key = (math.floor(cx / CELL_M), math.floor(cy / CELL_M))
        if key not in want:
            return
        poly = Polygon(list(zip(ex, ey)))
        if not poly.is_valid:
            poly = poly.buffer(0)
            if isinstance(poly, MultiPolygon):
                poly = max(poly.geoms, key=lambda p: p.area)
        if poly.is_empty or poly.area < 8.0 or poly.geom_type != "Polygon":
            return
        poly = poly.simplify(0.3, preserve_topology=True)
        if osm_polys is not None:
            osm_polys.append(poly)
        r = np.asarray(poly.exterior.coords)[:-1]
        if len(r) < 3 or len(r) > 2000:
            return
        if poly.exterior.is_ccw is False:
            r = r[::-1]
        out[key].append((r, h, kind))

    raw = world / "layers_raw"
    osm_f = raw / "osm" / "buildings.geojson"
    osm_polys = []
    if osm_f.exists():
        for f in geojson_lines.iter_features(osm_f):
            p = f.get("properties") or {}
            b = (p.get("building") or "yes").lower()
            take(f, heights.osm_height(p), KIND_CODE.get(b, 0), osm_polys)
    ovt_f = raw / "buildings_overture" / f"overture_buildings_{fips}.geojson"
    if ovt_f.exists():
        tree = STRtree(osm_polys) if osm_polys else None
        for f in geojson_lines.iter_features(ovt_f):
            g = f.get("geometry")
            if not g:
                continue
            ring = outer(g)
            if not ring:
                continue
            ex, ey = to_enu([c[0] for c in ring], [c[1] for c in ring])
            from shapely.geometry import Point
            pt = Point(float(np.mean(ex)), float(np.mean(ey)))
            if tree is not None and len(tree.query(pt, predicate="within")):
                continue                            # already drawn from OSM
            p = f.get("properties") or {}
            take(f, heights.overture_height(p), KIND_CODE.get((p.get("class") or "").lower(), 0))
    return out


# ---------------- one square ----------------
def encode_cell(header: dict, dem_b: bytes, lc: np.ndarray, blds: list) -> bytes:
    hj = json.dumps(header, separators=(",", ":")).encode()
    pad = (-(8 + len(hj))) % 4
    parts = [b"RSD1", struct.pack("<I", len(hj)), hj, b"\0" * pad, dem_b, lc.astype(np.uint8).tobytes()]
    off = 8 + len(hj) + pad + len(dem_b) + lc.size
    if off % 2:
        parts.append(b"\0")
    x0, y0 = header["rect"][0], header["rect"][1]
    counts = np.array([len(b[0]) for b in blds], dtype="<u2")
    hs = np.array([min(65535, round(b[1] * 10)) for b in blds], dtype="<u2")
    coords = (np.concatenate([np.round((b[0] - [x0, y0]) * 4.0) for b in blds]).clip(-32768, 32767).astype("<i2")
              if blds else np.zeros((0, 2), dtype="<i2"))
    kinds = np.array([b[2] for b in blds], dtype=np.uint8)
    parts += [counts.tobytes(), hs.tobytes(), coords.tobytes(), kinds.tobytes()]
    return b"".join(parts)


def decode_cell(b: bytes) -> dict:
    """Python mirror of the viewer's reader (tests and spot checks)."""
    assert b[:4] == b"RSD1"
    hl = struct.unpack("<I", b[4:8])[0]
    h = json.loads(b[8:8 + hl])
    off = 8 + hl + (-(8 + hl)) % 4
    nd = h["dem_n"] * h["dem_n"] * 2
    z = decode_dem(b[off:off + nd], h["z0"], h["dem_n"]); off += nd
    nl = h["lc_n"] * h["lc_n"]
    lc = np.frombuffer(b[off:off + nl], dtype=np.uint8).reshape(h["lc_n"], h["lc_n"]); off += nl
    off += off % 2
    n = h["buildings"]
    counts = np.frombuffer(b[off:off + 2 * n], dtype="<u2"); off += 2 * n
    hs = np.frombuffer(b[off:off + 2 * n], dtype="<u2") / 10.0; off += 2 * n
    nv = int(counts.sum())
    coords = np.frombuffer(b[off:off + 4 * nv], dtype="<i2").reshape(nv, 2) / 4.0; off += 4 * nv
    kinds = np.frombuffer(b[off:off + n], dtype=np.uint8); off += n
    assert off == len(b), (off, len(b))
    return {"header": h, "z": z, "lc": lc, "counts": counts, "heights": hs, "coords": coords, "kinds": kinds}


def cdl_source(world: pathlib.Path) -> tuple[str | None, str]:
    """The national CDL mirror (newest release) when readable, else the county's own CDL file."""
    url = f"{DATA_BASE}/cdl/{CDL_YEAR}_30m_cdls_cog.tif"
    try:
        import rasterio
        for k, v in GDAL_HTTP.items():
            os.environ.setdefault(k, v)
        with rasterio.open(f"/vsicurl/{url}"):
            return url, f"USDA NASS Cropland Data Layer {CDL_YEAR} (RuralSim's copy of the national 30 m raster)"
    except Exception:  # noqa: BLE001
        pass
    own = sorted((world / "layers" / "land_cover").glob("cdl_*.tif"))
    own = [p for p in own if not p.stem.endswith("_none")]
    if own:
        yr = own[-1].stem.rsplit("_", 1)[-1]
        return str(own[-1]), f"USDA NASS Cropland Data Layer {yr} (county file)"
    return None, "none"


def build(world: pathlib.Path, vd: pathlib.Path | None = None, cdl: str | None = None,
          max_cells: int = MAX_CELLS, dem_urls=None, log=print) -> dict:
    """Write viewer_data/detail/*.bin and detail.json; return layer_meta entries ({} if no towns)."""
    import pyproj
    import land_water
    vd = vd or world / "viewer_data"
    tm = json.loads((vd / "terrain_meta.json").read_text())
    pf = vd / "places.json"
    if not pf.exists():
        return {}
    places = json.loads(pf.read_text())
    af = vd / "areas.json"
    areas = json.loads(af.read_text()) if af.exists() else None
    cells, serves = select_cells(tm, places, areas, max_cells)
    out_dir = vd / "detail"
    if out_dir.exists():
        for p in out_dir.glob("*.bin*"):
            p.unlink()
    if not cells:
        (vd / "detail.json").unlink(missing_ok=True); (vd / "detail.json.gz").unlink(missing_ok=True)
        return {}
    utm = tm["utm"]
    fwd = pyproj.Transformer.from_crs(4326, utm, always_xy=True)
    inv = pyproj.Transformer.from_crs(utm, 4326, always_xy=True)
    ox, oy = fwd.transform(*tm["enu_origin_deg"])

    def to_enu(lon, lat):
        x, y = fwd.transform(lon, lat)
        return np.asarray(x) - ox, np.asarray(y) - oy

    def ll_bounds(r, pad=200.0):
        cx = [r[0] - pad, r[2] + pad, r[0] - pad, r[2] + pad]
        cy = [r[1] - pad, r[1] - pad, r[3] + pad, r[3] + pad]
        lo, la = inv.transform([x + ox for x in cx], [y + oy for y in cy])
        return min(lo), min(la), max(lo), max(la)

    allb = [ll_bounds(cell_rect(*c)) for c in cells]
    w, s = min(b[0] for b in allb), min(b[1] for b in allb)
    e, n = max(b[2] for b in allb), max(b[3] for b in allb)
    dem = Raster(dem_urls or [DEM_URL.format(t=t) for t in _dem_tiles(w, s, e, n)])
    cdl_path, cdl_label = (cdl, f"USDA NASS Cropland Data Layer ({pathlib.Path(cdl).name})") if cdl else cdl_source(world)
    cover = Raster([cdl_path], categorical=True) if cdl_path else None
    lut = land_water.cdl_lut()
    log(f"detail: {len(cells)} squares for {len({t for v in serves.values() for t in v})} towns; "
        f"terrain from {len(dem.srcs)} USGS tiles; land cover: {cdl_label}")
    blds = footprints(world, tm.get("fips") or world.name[:5], cells, to_enu)
    out_dir.mkdir(parents=True, exist_ok=True)
    index, total, n_b, skipped = [], 0, 0, 0
    try:
        for (i, j) in cells:
            r = cell_rect(i, j)
            lb = ll_bounds(r)
            z = dem.sample(utm, r[0] + ox, r[3] + oy, DEM_M, N_DEM, lb)
            good = np.isfinite(z)
            if good.mean() < 0.5:
                skipped += 1
                continue
            if not good.all():
                from scipy.ndimage import distance_transform_edt
                idx = distance_transform_edt(~good, return_distances=False, return_indices=True)
                z = z[tuple(idx)]
            dem_b, z0 = encode_dem(z)
            if cover is not None:
                raw = cover.sample(utm, r[0] + ox + LC_M / 2, r[3] + oy - LC_M / 2, LC_M, N_LC, lb)
                lc = lut[raw]
            else:
                lc = np.zeros((N_LC, N_LC), np.uint8)
            bl = blds.get((i, j), [])
            header = {"v": 1, "id": cell_id(i, j), "rect": list(r), "dem_n": N_DEM, "dem_m": DEM_M,
                      "z0": z0, "lc_n": N_LC, "lc_m": LC_M, "buildings": len(bl),
                      "towns": serves[(i, j)]}
            data = encode_cell(header, dem_b, lc, bl)
            f = out_dir / f"{cell_id(i, j)}.bin"
            f.write_bytes(data)
            gz = gzip.compress(data, compresslevel=9, mtime=0)
            (out_dir / f"{f.name}.gz").write_bytes(gz)
            index.append({"id": cell_id(i, j), "rect": list(r), "towns": serves[(i, j)],
                          "buildings": len(bl), "bytes": len(gz)})
            total += len(gz); n_b += len(bl)
    finally:
        dem.close()
        if cover is not None:
            cover.close()
    if not index:
        (vd / "detail.json").unlink(missing_ok=True); (vd / "detail.json.gz").unlink(missing_ok=True)
        return {}
    retrieved = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    (vd / "detail.json").write_text(json.dumps({
        "v": 1, "cell_m": CELL_M, "dem_m": DEM_M, "lc_m": LC_M, "tiles": index,
        "terrain_source": DEM_SOURCE, "land_cover_source": cdl_label, "retrieved": retrieved,
        "classes": [[c[0], c[1], c[2]] for c in land_water.CLASSES]}, separators=(",", ":")))
    (vd / "detail.json.gz").write_bytes(gzip.compress((vd / "detail.json").read_bytes(), compresslevel=9, mtime=0))
    log(f"detail: wrote {len(index)} squares ({skipped} without terrain), {n_b} building outlines, "
        f"{total / 1e3:.0f} KB gzipped, {total / max(len(index), 1) / 1e3:.0f} KB a square")
    return {"detail": {
        "source": f"{DEM_SOURCE}; {cdl_label}; OpenStreetMap building outlines"
                  + (" + Overture Maps" if (world / "layers_raw" / "buildings_overture").exists() else ""),
        "provenance": "observed (terrain, land cover, outlines), derived (building heights without a mapped height)",
        "license": "public domain (USGS, USDA) / ODbL 1.0 (OSM, Overture)",
        "vintage": f"retrieved {retrieved}",
        "notes": f"{len(index)} squares of 3 km near towns, loaded only when a town is opened or the map "
                 f"is zoomed in close; 10 m terrain, 30 m land cover, {n_b} outlines with height and class only"}}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("fips")
    ap.add_argument("--cdl", help="CDL raster path or URL (default: national mirror, then county file)")
    ap.add_argument("--max-cells", type=int, default=MAX_CELLS)
    a = ap.parse_args()
    from county_config import get
    world = get(a.fips).world
    entries = build(world, cdl=a.cdl, max_cells=a.max_cells)
    lm_f = world / "viewer_data" / "layer_meta.json"
    if entries and lm_f.exists():
        lm = json.loads(lm_f.read_text())
        lm.update(entries)
        lm_f.write_text(json.dumps(lm, indent=2))


if __name__ == "__main__":
    main()
