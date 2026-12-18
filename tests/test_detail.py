"""Town detail squares (D-074, D-070 step 4): selection, the binary format, and a build of
Thurston NE from the files the pilot holds (its own DEM and CDL stand in for the national ones)."""
import json, pathlib, shutil, sys

import numpy as np
import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
pytest.importorskip("rasterio")
pytest.importorskip("shapely")
import detail, heights  # noqa: E402

THURSTON = REPO / "worlds" / "31173_thurston_ne"


def test_terrain_codec_round_trips_to_the_decimetre():
    rng = np.random.default_rng(1)
    z = 400 + np.cumsum(rng.normal(0, 0.8, (detail.N_DEM, detail.N_DEM)), axis=1)
    b, z0 = detail.encode_dem(z.astype(np.float32))
    back = detail.decode_dem(b, z0)
    assert np.abs(back - z).max() <= 0.051 and len(b) == detail.N_DEM ** 2 * 2


def test_square_file_round_trips():
    z = np.full((detail.N_DEM, detail.N_DEM), 512.3, np.float32)
    dem_b, z0 = detail.encode_dem(z)
    lc = np.arange(detail.N_LC * detail.N_LC, dtype=np.uint8).reshape(detail.N_LC, -1) % 11
    ring = np.array([[10.0, 10.0], [30.0, 10.0], [30.0, 25.5], [10.0, 25.5]]) + [3000, 6000]
    hdr = {"v": 1, "id": "x1y2", "rect": [3000.0, 6000.0, 6000.0, 9000.0], "dem_n": detail.N_DEM, "dem_m": 10.0,
           "z0": z0, "lc_n": detail.N_LC, "lc_m": 30.0, "buildings": 2, "towns": ["Pender"]}
    b = detail.encode_cell(hdr, dem_b, lc, [(ring, 7.5, 4), (ring[::-1], 4.5, 0)])
    d = detail.decode_cell(b)
    assert np.allclose(d["z"], 512.3, atol=0.06) and (d["lc"] == lc).all()
    assert list(d["counts"]) == [4, 4] and list(d["heights"]) == [7.5, 4.5] and list(d["kinds"]) == [4, 0]
    assert np.allclose(d["coords"][:4] + [3000, 6000], ring)


def test_squares_sit_inside_the_county_mesh_and_cover_the_towns():
    vd = THURSTON / "viewer_data"
    tm = json.loads((vd / "terrain_meta.json").read_text())
    pl = json.loads((vd / "places.json").read_text())
    ar = json.loads((vd / "areas.json").read_text())
    cells, serves = detail.select_cells(tm, pl, ar)
    xs, ys = tm["enu_x"], tm["enu_y"]
    for i, j in cells:
        r = detail.cell_rect(i, j)
        assert min(xs) <= r[0] and r[2] <= max(xs) and min(ys) <= r[1] and r[3] <= max(ys)
    served = {t for v in serves.values() for t in v}
    assert {"Pender", "Walthill", "Winnebago", "Macy"} <= served
    pender = next(t for t in pl["towns"] if t["name"] == "Pender")["pos"]
    assert any(detail.cell_rect(*c)[0] <= pender[0] < detail.cell_rect(*c)[2]
               and detail.cell_rect(*c)[1] <= pender[1] < detail.cell_rect(*c)[3] for c in cells)
    few, _ = detail.select_cells(tm, pl, ar, max_cells=3)
    assert few == cells[:3]                                    # the cap keeps the largest towns first


def test_heights_prefer_mapped_values():
    assert heights.osm_height({"building": "house", "height": "12 m"}) == 12.0
    assert heights.osm_height({"building": "yes", "building:levels": "3"}) == 10.5
    assert heights.osm_height({"building": "barn"}) == 6.0
    assert heights.overture_height({"num_floors": 2}) == 7.5 and heights.overture_height({"class": "school"}) == 9.0


def test_build_thurston_from_its_own_rasters(tmp_path):
    world = tmp_path / "31173_thurston_ne"
    shutil.copytree(THURSTON / "viewer_data", world / "viewer_data",
                    ignore=shutil.ignore_patterns("detail", "detail.json"))
    (world / "layers_raw" / "osm").mkdir(parents=True)
    feats = json.loads((THURSTON / "layers_raw" / "osm" / "buildings.geojson").read_text())["features"]
    # a mapped address must never reach the output
    feats[0]["properties"].update({"addr:street": "Secret Street", "addr:housenumber": "77", "name": "Private Name"})
    (world / "layers_raw" / "osm" / "buildings.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    dem = next((THURSTON / "layers" / "terrain").glob("dem_*.tif"))
    cdl = next((THURSTON / "layers" / "land_cover").glob("cdl_*.tif"))
    entries = detail.build(world, dem_urls=[str(dem)], cdl=str(cdl), log=lambda *a: None)
    idx = json.loads((world / "viewer_data" / "detail.json").read_text())
    assert entries["detail"]["provenance"].startswith("observed") and idx["tiles"]
    assert sum(t["buildings"] for t in idx["tiles"]) > 100
    for t in idx["tiles"]:
        raw = (world / "viewer_data" / "detail" / f"{t['id']}.bin").read_bytes()
        assert b"Secret" not in raw and b"Private" not in raw and b"addr" not in raw
        d = detail.decode_cell(raw)
        assert set(d["header"]) == {"v", "id", "rect", "dem_n", "dem_m", "z0", "lc_n", "lc_m", "buildings", "towns"}
        assert 300 < d["z"].min() <= d["z"].max() < 500                  # Thurston sits at 340-470 m
        assert (d["lc"] > 0).mean() > 0.9
        assert (world / "viewer_data" / "detail" / f"{t['id']}.bin.gz").stat().st_size == t["bytes"]
