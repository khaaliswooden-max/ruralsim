"""Greenery and water for the county viewer (D-068): class folding, PNG, raster and lake polygons."""
import json, pathlib, struct, sys, zlib

import numpy as np
import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import land_water as lw  # noqa: E402

rasterio = pytest.importorskip("rasterio")
pyproj = pytest.importorskip("pyproj")

ORIGIN = (-96.25, 37.15)          # a Kansas point, UTM 14N
UTM = "EPSG:32614"


def _tm(half=4000.0, n=41):
    xs = list(np.linspace(-half, half, n))
    return {"shape": [n, n], "enu_origin_deg": list(ORIGIN), "utm": UTM,
            "enu_x": [round(x, 1) for x in xs], "enu_y": [round(y, 1) for y in xs[::-1]]}


def _decode_png(b: bytes) -> tuple[np.ndarray, list]:
    assert b[:8] == b"\x89PNG\r\n\x1a\n"
    pos, chunks = 8, {}
    while pos < len(b):
        n = struct.unpack(">I", b[pos:pos + 4])[0]
        tag = b[pos + 4:pos + 8]
        chunks.setdefault(tag, b"")
        chunks[tag] += b[pos + 8:pos + 8 + n]
        assert zlib.crc32(tag + b[pos + 8:pos + 8 + n]) & 0xFFFFFFFF == struct.unpack(">I", b[pos + 8 + n:pos + 12 + n])[0]
        pos += 12 + n
    w, h, depth, ctype = struct.unpack(">IIBB", chunks[b"IHDR"][:10])
    assert (depth, ctype) == (8, 3)
    raw = zlib.decompress(chunks[b"IDAT"])
    rows = [raw[r * (w + 1):(r + 1) * (w + 1)] for r in range(h)]
    assert all(r[0] == 0 for r in rows)
    pal = chunks[b"PLTE"]
    return np.array([list(r[1:]) for r in rows], dtype=np.uint8), [tuple(pal[i:i + 3]) for i in range(0, len(pal), 3)]


def test_cdl_codes_fold_to_greenery_water_and_crops():
    lut = lw.cdl_lut()
    names = {cid: n for cid, n, _c, _k in lw.CLASSES}
    expect = {0: "no data", 1: "cropland", 5: "cropland", 24: "cropland", 36: "hay and alfalfa",
              37: "hay and alfalfa", 111: "open water", 121: "developed", 131: "barren",
              141: "forest", 142: "forest", 143: "forest", 152: "shrubland", 176: "grassland and pasture",
              190: "wetland", 195: "wetland", 225: "cropland", 75: "cropland"}
    for code, name in expect.items():
        assert names[lut[code]] == name, code


def test_palette_png_round_trips():
    a = np.array([[0, 1, 2], [3, 10, 7]], dtype=np.uint8)
    got, pal = _decode_png(lw.png_palette(a, lw.palette()))
    assert (got == a).all() and len(pal) == len(lw.CLASSES)
    assert pal[3] == tuple(int(lw.CLASSES[3][2][i:i + 2], 16) for i in (1, 3, 5))


def _cdl_tif(path, left_code, right_code):
    """CDL-like raster in CONUS Albers, 30 m, covering the test frame: one code west, one east."""
    to5070 = pyproj.Transformer.from_crs(4326, 5070, always_xy=True)
    x, y = to5070.transform(*ORIGIN)
    n = 400
    arr = np.full((n, n), left_code, dtype=np.uint8)
    arr[:, n // 2:] = right_code
    t = rasterio.Affine(30, 0, x - 30 * n / 2, 0, -30, y + 30 * n / 2)
    with rasterio.open(path, "w", driver="GTiff", height=n, width=n, count=1, dtype="uint8",
                       crs="EPSG:5070", transform=t, nodata=0) as dst:
        dst.write(arr, 1)


def test_land_cover_lands_in_the_viewer_frame(tmp_path):
    p = tmp_path / "cdl_99999_2025.tif"
    _cdl_tif(p, 141, 111)                                       # forest west, water east
    cls, info = lw.land_cover(p, _tm())
    H, W = cls.shape
    assert info["pixel_m"] == pytest.approx(8000 / W, abs=0.1) and 100 <= W <= 160
    assert (cls[:, : W // 2 - 3] == 3).all() and (cls[:, W // 2 + 3:] == 1).all()
    assert set(info["shares"]) == {"forest", "open water"}
    assert lw.land_cover(tmp_path / "cdl_99999_none.tif", _tm()) is None   # Alaska / Hawaii placeholder


def _square(cx, cy, half_m):
    inv = pyproj.Transformer.from_crs(UTM, 4326, always_xy=True)
    ox, oy = pyproj.Transformer.from_crs(4326, UTM, always_xy=True).transform(*ORIGIN)
    ring = [(cx - half_m, cy - half_m), (cx + half_m, cy - half_m), (cx + half_m, cy + half_m),
            (cx - half_m, cy + half_m), (cx - half_m, cy - half_m)]
    return [list(inv.transform(x + ox, y + oy)) for x, y in ring]


def test_waterbodies_keep_lakes_and_drop_ponds_and_marsh(tmp_path):
    feats = [
        {"type": "Feature", "properties": {"FTYPE": 436, "GNIS_NAME": "Test Reservoir"},
         "geometry": {"type": "Polygon", "coordinates": [_square(1000, -500, 400)]}},      # 64 ha
        {"type": "Feature", "properties": {"ftype": 390, "gnis_name": None},                  # mirror's lower case
         "geometry": {"type": "Polygon", "coordinates": [_square(-2000, 1500, 150)]}},     # 9 ha
        {"type": "Feature", "properties": {"FTYPE": 390},
         "geometry": {"type": "Polygon", "coordinates": [_square(0, 0, 40)]}},             # 0.64 ha pond
        {"type": "Feature", "properties": {"FTYPE": 466},
         "geometry": {"type": "Polygon", "coordinates": [_square(2000, 2000, 500)]}},      # marsh
    ]
    p = tmp_path / "nhd_waterbodies_99999.geojson"
    p.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    wb = lw.waterbodies(p, _tm())
    assert [w["kind"] for w in wb] == ["reservoir", "lake"]
    assert wb[0]["name"] == "Test Reservoir" and wb[0]["ha"] == pytest.approx(64, rel=0.02)
    xs = [pt[0] for pt in wb[0]["rings"][0]]
    ys = [pt[1] for pt in wb[0]["rings"][0]]
    assert min(xs) == pytest.approx(600, abs=2) and max(ys) == pytest.approx(-100, abs=2)


def test_meta_entries_name_the_sources():
    m = lw.meta_entries({"output": {"year": 2025}}, {"pixel_m": 60.0, "shares": {"forest": 1.0}}, 3, None)
    assert "Cropland Data Layer 2025" in m["land_cover"]["source"] and m["land_cover"]["provenance"] == "observed"
    assert [c["name"] for c in m["land_cover"]["classes"]][0] == "open water"
    assert "3 polygons" in m["waterbodies"]["notes"]
    assert "land_cover" not in lw.meta_entries(None, None, 0, None)
