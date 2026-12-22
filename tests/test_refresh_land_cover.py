"""tools/refresh_land_cover.py (D-216): a county on an older, partial land-cover file is rebuilt from
the current national raster; a rerun skips it, and a rebuild that would cover less is refused."""
import io, json, pathlib, sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
np = pytest.importorskip("numpy")
pytest.importorskip("rasterio")
pytest.importorskip("pyproj")
pytest.importorskip("scipy")
pytest.importorskip("boto3")

import land_water as lw  # noqa: E402
import refresh_land_cover as rl  # noqa: E402

CUR = "worlds/48217_x/current/viewer_data/"
ENTRY = {"fips5": "48217", "dir": "48217_x"}
TM = {"utm": "EPSG:32614", "enu_origin_deg": [-97.1, 32.0], "enu_x": [-6000, 6000], "enu_y": [6000, -6000]}


class S3:
    class exceptions:
        class NoSuchKey(Exception):
            pass

    def __init__(self, objs): self.objs, self.puts = dict(objs), []
    def get_object(self, Bucket, Key):
        if Key not in self.objs:
            raise self.exceptions.NoSuchKey(Key)
        return {"Body": io.BytesIO(self.objs[Key])}
    def put_object(self, Bucket, Key, Body, **k): self.objs[Key] = Body; self.puts.append(Key.rsplit("/", 1)[1])


def national(path, left=141, right=176):
    """A CONUS Albers raster around the county: forest west, pasture east (0 = no data)."""
    import pyproj, rasterio
    from rasterio.transform import from_origin
    x, y = pyproj.Transformer.from_crs(4326, 5070, always_xy=True).transform(*TM["enu_origin_deg"])
    a = np.full((800, 800), left, np.uint8)
    a[:, 400:] = right
    with rasterio.open(path, "w", driver="GTiff", height=800, width=800, count=1, dtype="uint8", crs="EPSG:5070",
                       transform=from_origin(x - 12000, y + 12000, 30, 30), nodata=0) as d:
        d.write(a, 1)
    return str(path)


def published(gap):
    old = np.full((200, 200), 3, np.uint8)
    old[:, :round(200 * gap)] = 0
    meta = {"roads": {"source": "kept"}, "land_cover": {"vintage": "2021"}}
    return S3({CUR + "land_cover.png": lw.png_palette(old, lw.palette()), CUR + "terrain_meta.json": json.dumps(TM).encode(),
               CUR + "layer_meta.json": json.dumps(meta).encode()})


def test_partial_county_is_rebuilt_once_and_nothing_else_changes(tmp_path):
    cdl, s3 = national(tmp_path / "n.tif"), published(0.43)
    before = dict(s3.objs)
    f, st, g0, g1 = rl.one(s3, "b", ENTRY, True, cdl, 2025)
    assert (f, st) == ("48217", "rebuilt") and g0 == pytest.approx(0.43) and g1 == 0
    assert s3.objs == before                                        # a dry run writes nothing
    assert rl.one(s3, "b", ENTRY, False, cdl, 2025)[1] == "rebuilt"
    assert s3.puts == ["land_cover.png", "layer_meta.json.gz", "layer_meta.json"]    # the done-marker goes last
    a = rl.read_classes(s3.objs[CUR + "land_cover.png"])
    assert a.shape == (200, 200) and (a[:, :90] == 3).all() and (a[:, 110:] == 5).all()   # west stays west
    lm = json.loads(s3.objs[CUR + "layer_meta.json"])
    assert lm["land_cover"]["vintage"] == "2025" and lm["roads"] == {"source": "kept"}
    assert rl.one(s3, "b", ENTRY, False, cdl, 2025)[1] == "current"


def test_a_rebuild_that_covers_less_is_refused(tmp_path):
    s3 = published(0.0)
    st = rl.one(s3, "b", ENTRY, False, national(tmp_path / "n.tif", right=0), 2025)[1]
    assert st.startswith("error") and "covers less" in st and not s3.puts


def test_counties_without_land_cover_are_left_alone():
    s3 = S3({CUR + "layer_meta.json": b'{"roads": {}}'})
    assert rl.one(s3, "b", ENTRY, False, "unused", 2025)[1] == "no land cover" and not s3.puts
