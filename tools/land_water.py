#!/usr/bin/env python3
"""Greenery and water for the county viewer (D-068).

    python3 tools/land_water.py 16081            # write both files for a built world, print sizes

Two viewer files, both built from layers every county world already carries, so no new fetch:

    viewer_data/land_cover.png    the terrain's colour: what covers the ground, from the USDA NASS
                                  Cropland Data Layer the build already reads (layers/land_cover/,
                                  D-011, D-043). CDL's non-crop classes (forest, shrub, grass,
                                  wetland, water, developed, barren) are NLCD's, so one raster gives
                                  greenery, farmland and open water together. Classes are folded to
                                  ten, resampled by majority onto a grid in the viewer's own ENU
                                  frame, and written as an 8-bit palette PNG the viewer drapes on
                                  the terrain mesh as a texture.
    viewer_data/waterbodies.json  lakes, ponds, reservoirs and estuaries from USGS NHD waterbodies
                                  (layers_raw/hydrology/, D-045), as filled polygons with islands,
                                  in ENU metres, simplified and with the smallest ponds left to the
                                  land-cover colour. Swamps and marshes are not here: CDL's wetland
                                  classes colour them on the terrain.

Rivers and streams stay as NHD flowlines (hydrology.json). Alaska and Hawaii have no CDL: no
land_cover.png is written, and the viewer keeps its elevation colours there.

build_stage.py calls build() for every new or rebuilt county; tools/add_land_water.py adds the
same two files to counties already published, from their snapshots.
"""
from __future__ import annotations

import json, pathlib, struct, sys, zlib

import numpy as np

# ---------------- land cover classes ----------------
# (id, name, colour, CDL codes). Index 0 is "no data" and never drawn as a class. Colours are
# muted so the overlays (roads, buildings, power) stay readable on top. No data (outside the CDL
# window, which for the pilots is the county itself) is near the page background, so it reads as
# "not mapped" and never as a class.
CLASSES = [
    (0, "no data", "#3a4038", ()),
    (1, "open water", "#3f77bd", (83, 92, 111)),
    (2, "wetland", "#5a9c88", (87, 190, 195)),
    (3, "forest", "#3d7442", (63, 141, 142, 143)),
    (4, "shrubland", "#8f9a62", (64, 152)),
    (5, "grassland and pasture", "#a3bd66", (62, 171, 176, 181)),
    (6, "hay and alfalfa", "#b9c472", (36, 37, 58, 59, 60)),
    (7, "cropland", "#d4c078", ()),            # every other crop code; filled in by cdl_lut()
    (8, "developed", "#9a958f", (82, 121, 122, 123, 124)),
    (9, "barren", "#c0b090", (65, 131)),
    (10, "snow and ice", "#e3e9ee", (112,)),
]
# CDL crop codes: 1-61 field crops (less the hay and fallow-grass codes above), 66-77 tree crops,
# 204-254 more crops and double crops (USDA NASS CDL legend).
CROP_RANGES = [(1, 61), (66, 80), (204, 254)]
TEXTURE_RES_M = 60.0     # target pixel size; CDL is 30 m, the terrain mesh ~140-160 m
TEXTURE_MAX_PX = 2048    # long side cap: mid-range tablets take 4096, 2048 leaves headroom

WATER_FTYPES = {390: "lake", 436: "reservoir", 493: "estuary"}   # NHD FTYPE codes
WATER_MIN_KM2 = 0.02     # 2 ha: smaller farm ponds are left to the land-cover colour
WATER_SIMPLIFY_M = 12.0


def cdl_lut() -> np.ndarray:
    lut = np.zeros(256, dtype=np.uint8)
    for lo, hi in CROP_RANGES:
        lut[lo:hi + 1] = 7
    for cid, _name, _col, codes in CLASSES:
        for c in codes:
            lut[c] = cid
    return lut


def palette() -> list[tuple[int, int, int]]:
    return [tuple(int(col[i:i + 2], 16) for i in (1, 3, 5)) for _cid, _n, col, _c in CLASSES]


def png_palette(arr: np.ndarray, pal: list[tuple[int, int, int]]) -> bytes:
    """8-bit palette PNG, standard library only (the repack runner installs no imaging library)."""
    h, w = arr.shape
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    # filter type 0 on every row: palette indices compress best without prediction
    raw = b"".join(b"\x00" + arr[r].astype(np.uint8).tobytes() for r in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", b"".join(bytes(c) for c in pal))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def majority3(a: np.ndarray) -> np.ndarray:
    """3 x 3 majority filter over the classes, no-data kept. Single 30 m field-edge pixels make
    speckle that costs bytes and reads as noise at county scale: measured on Wilcox AL at 60 m,
    the PNG drops from 184 KB to 101 KB."""
    from scipy import ndimage
    best = np.zeros(a.shape, np.float32)
    arg = a.copy()
    for c in range(1, len(CLASSES)):
        m = a == c
        if not m.any():
            continue
        cnt = ndimage.uniform_filter(m.astype(np.float32), 3, mode="nearest")
        win = cnt > best + 1e-6
        best = np.where(win, cnt, best)
        arg = np.where(win, c, arg)
    return np.where(a == 0, 0, arg).astype(np.uint8)


def _frame(tm: dict):
    """The viewer's ENU frame from terrain_meta.json: (utm, ox, oy, x0, x1, y0, y1)."""
    import pyproj
    fwd = pyproj.Transformer.from_crs(4326, tm["utm"], always_xy=True)
    ox, oy = fwd.transform(*tm["enu_origin_deg"])
    xs, ys = tm["enu_x"], tm["enu_y"]
    return tm["utm"], ox, oy, min(xs[0], xs[-1]), max(xs[0], xs[-1]), min(ys[0], ys[-1]), max(ys[0], ys[-1])


def land_cover(cdl_path, tm: dict) -> tuple[np.ndarray, dict] | None:
    """Class grid covering the terrain mesh, north row first, or None when CDL does not cover it."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import Affine
    from rasterio.warp import reproject
    cdl_path = pathlib.Path(cdl_path)
    if cdl_path.stem.endswith("_none"):          # AK/HI placeholder written by fetch_cropland.py
        return None
    utm, ox, oy, x0, x1, y0, y1 = _frame(tm)
    span = max(x1 - x0, y1 - y0)
    res = max(TEXTURE_RES_M, span / TEXTURE_MAX_PX)
    W, H = max(2, round((x1 - x0) / res)), max(2, round((y1 - y0) / res))
    dst_t = Affine((x1 - x0) / W, 0, x0 + ox, 0, -(y1 - y0) / H, y1 + oy)
    with rasterio.open(cdl_path) as src:
        cls = cdl_lut()[src.read(1)]
        out = np.zeros((H, W), dtype=np.uint8)
        # fold to classes first, then take the majority: two forest codes at 30% each must beat
        # one grass code at 40%
        reproject(cls, out, src_transform=src.transform, src_crs=src.crs, src_nodata=0,
                  dst_transform=dst_t, dst_crs=utm, dst_nodata=0, resampling=Resampling.mode)
    if not out.any():
        return None
    out = majority3(out)
    counts = np.bincount(out.ravel(), minlength=len(CLASSES))
    valid = counts[1:].sum()
    shares = {CLASSES[i][1]: round(float(counts[i]) / valid, 4) for i in range(1, len(CLASSES)) if counts[i]}
    return out, {"shape": [H, W], "pixel_m": round((x1 - x0) / W, 1), "shares": shares}


def waterbodies(geojson_path, tm: dict) -> list[dict]:
    """Lakes, ponds, reservoirs and estuaries as ENU polygons: [{"rings": [outer, *holes], ...}]."""
    import pyproj, shapely
    from shapely.geometry import box, shape
    utm, ox, oy, x0, x1, y0, y1 = _frame(tm)
    fwd = pyproj.Transformer.from_crs(4326, utm, always_xy=True)

    def to_enu(xy):
        x, y = fwd.transform(xy[:, 0], xy[:, 1])
        return np.column_stack([np.asarray(x) - ox, np.asarray(y) - oy])
    clip = box(x0, y0, x1, y1)
    d = json.loads(pathlib.Path(geojson_path).read_text())
    out = []
    for f in d.get("features", []):
        p = {k.lower(): v for k, v in (f.get("properties") or {}).items()}
        kind = WATER_FTYPES.get(int(p["ftype"])) if p.get("ftype") is not None else None
        if kind is None or not f.get("geometry"):
            continue
        g = shapely.transform(shape(f["geometry"]), to_enu)
        if not g.is_valid:
            g = g.buffer(0)
        area_km2 = g.area / 1e6        # measured, not AREASQKM: the mirror and the service differ
        if area_km2 < WATER_MIN_KM2:
            continue
        g = g.intersection(clip).simplify(WATER_SIMPLIFY_M, preserve_topology=True)
        for part in getattr(g, "geoms", [g]):
            if part.geom_type != "Polygon" or part.area < WATER_MIN_KM2 * 1e6 / 4:
                continue
            rings = [part.exterior] + list(part.interiors)
            rings = [[[round(x), round(y)] for x, y in r.coords[:-1]] for r in rings if len(r.coords) >= 4]
            if rings:
                out.append({"rings": rings, "kind": kind, "name": p.get("gnis_name") or p.get("GNIS_NAME") or None,
                            "ha": round(part.area / 1e4, 1)})
    out.sort(key=lambda w: -w["ha"])     # largest first: the viewer draws the big lakes first
    return out


def meta_entries(cdl_meta: dict | None, lc: dict | None, n_water: int, hydro_meta: dict | None) -> dict:
    """layer_meta.json entries for the two layers (the viewer's provenance panel and legend)."""
    out = {}
    if lc is not None:
        year = (cdl_meta or {}).get("output", {}).get("year")
        out["land_cover"] = {
            "source": f"USDA NASS Cropland Data Layer {year or ''}".strip() + " (non-crop classes from NLCD)",
            "provenance": "observed", "license": "public domain", "vintage": str(year or "unknown"),
            "notes": f"classified 30 m satellite land cover folded to ten classes, majority-resampled to "
                     f"{lc['pixel_m']} m and draped on the terrain; crop-class accuracy is high, forest, "
                     f"shrub and wetland classes are less certain (NASS accuracy reports)",
            "classes": [{"id": cid, "name": n, "color": col} for cid, n, col, _ in CLASSES[1:]],
            "shares": lc["shares"]}
    out["waterbodies"] = {
        "source": "USGS NHD waterbodies (lakes, ponds, reservoirs, estuaries)",
        "provenance": "observed", "license": "public domain",
        "vintage": ((hydro_meta or {}).get("retrieved_utc") or "current")[:10],
        "notes": f"{n_water} polygons of {WATER_MIN_KM2 * 100:g} ha or more, simplified to "
                 f"{WATER_SIMPLIFY_M:g} m; smaller ponds and marshes show in the land-cover colour"}
    return out


def build(world: pathlib.Path, viewer_data: pathlib.Path | None = None) -> dict:
    """Write land_cover.png and waterbodies.json for a built world; return layer_meta entries."""
    vd = viewer_data or world / "viewer_data"
    tm = json.loads((vd / "terrain_meta.json").read_text())
    cdl = sorted((world / "layers" / "land_cover").glob("cdl_*.tif"))
    lc = land_cover(cdl[0], tm) if cdl else None
    png = vd / "land_cover.png"
    if lc is not None:
        png.write_bytes(png_palette(lc[0], palette()))
    elif png.exists():
        png.unlink()
    wb = sorted((world / "layers_raw" / "hydrology").glob("nhd_waterbodies_*.geojson"))
    wb = [p for p in wb if not p.stem.endswith("_r")] or wb
    water = waterbodies(wb[0], tm) if wb else []
    (vd / "waterbodies.json").write_text(json.dumps(water, separators=(",", ":")))
    rd = lambda p: json.loads(p.read_text()) if p.exists() else None
    return meta_entries(rd(world / "layers" / "land_cover" / "_meta.json"), lc and lc[1], len(water),
                        rd(world / "layers_raw" / "hydrology" / "_meta.json"))


if __name__ == "__main__":
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from county_config import get
    C = get(sys.argv[1] if len(sys.argv) > 1 else None)
    m = build(C.world)
    vd = C.world / "viewer_data"
    import gzip
    for f in ("land_cover.png", "waterbodies.json"):
        p = vd / f
        if p.exists():
            print(f"{f}: {p.stat().st_size / 1e3:.0f} KB raw, {len(gzip.compress(p.read_bytes(), 9)) / 1e3:.0f} KB gz")
    print(json.dumps(m, indent=1))
