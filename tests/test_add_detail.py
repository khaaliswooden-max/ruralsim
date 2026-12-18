"""tools/add_detail.py against a mocked R2 bucket (D-074): a county published before D-074 gets its
town detail squares and the v9 viewer; a rerun skips it. USGS and the national CDL are replaced
by the rasters the pilot already holds."""
import json, os, pathlib, sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
boto3 = pytest.importorskip("boto3")
moto = pytest.importorskip("moto")
pytest.importorskip("rasterio")
pytest.importorskip("shapely")


def test_published_county_gets_town_detail(monkeypatch):
    os.environ.update(R2_ACCOUNT_ID="test", R2_ACCESS_KEY_ID="test", R2_SECRET_ACCESS_KEY="test", R2_BUCKET="ruralsim-test")
    import add_detail as ad
    import build_site as bs
    import detail
    import publish_world as pw
    w = REPO / "worlds" / "31173_thurston_ne"
    dem = str(next((w / "layers" / "terrain").glob("dem_*.tif")))
    cdl = str(next((w / "layers" / "land_cover").glob("cdl_*.tif")))
    real = detail.build
    monkeypatch.setattr(detail, "build", lambda world, vd=None, **k: real(world, vd, dem_urls=[dem], cdl=cdl, log=k.get("log", print)))

    with moto.mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        pw.client = lambda: s3
        s3.create_bucket(Bucket="ruralsim-test")
        entry = pw.publish("31173", s3)
        cur = f"worlds/{entry['dir']}/current"
        # as published before D-074: no squares, viewer v8
        for o in s3.list_objects_v2(Bucket="ruralsim-test", Prefix=f"{cur}/viewer_data/detail")["Contents"]:
            s3.delete_object(Bucket="ruralsim-test", Key=o["Key"])
        html = s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html")["Body"].read().decode()
        s3.put_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html",
                      Body=html.replace(bs.VIEWER_CURRENT, bs.VIEWER_V8).encode())

        assert ad.one(s3, "ruralsim-test", entry, dry=True)[1] == "added"
        assert "Contents" not in s3.list_objects_v2(Bucket="ruralsim-test", Prefix=f"{cur}/viewer_data/detail")
        f, status, nbytes = ad.one(s3, "ruralsim-test", entry, dry=False)
        assert (f, status) == ("31173", "added") and nbytes > 100_000
        get = lambda k: s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/{k}")["Body"].read()
        idx = json.loads(get("detail.json"))
        assert idx["tiles"] and json.loads(get("layer_meta.json"))["detail"]["source"].startswith("USGS")
        t = idx["tiles"][0]
        assert detail.decode_cell(get(f"detail/{t['id']}.bin"))["header"]["id"] == t["id"]
        assert len(get(f"detail/{t['id']}.bin.gz")) == t["bytes"]
        html = s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html")["Body"].read().decode()
        assert bs.VIEWER_CURRENT in html and bs.VIEWER_VENDOR + "detail.js" in html
        assert ad.one(s3, "ruralsim-test", entry, dry=False)[1] == "current"


def test_parts_split_the_county_list_without_overlap():
    import add_detail as ad
    entries = [{"fips5": f"{i:05d}"} for i in range(1, 11)]
    parts = [ad.shard(entries, f"{k}/4") for k in range(1, 5)]
    assert sorted(e["fips5"] for p in parts for e in p) == [e["fips5"] for e in entries]
    assert ad.shard(entries, None) == entries
    with pytest.raises(SystemExit):
        ad.shard(entries, "5/4")
