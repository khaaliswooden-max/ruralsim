"""tools/add_civic.py against a mocked R2 bucket (D-073): a county published before D-073 gets
areas.json, town populations in places.json and the v8 viewer; a rerun skips it. The federal
fetches are replaced by the files the pilot already holds."""
import json, os, pathlib, shutil, sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
boto3 = pytest.importorskip("boto3")
moto = pytest.importorskip("moto")
pytest.importorskip("shapely")
pytest.importorskip("h3")


def test_published_county_gets_civic_data(monkeypatch, tmp_path):
    os.environ.update(R2_ACCOUNT_ID="test", R2_ACCESS_KEY_ID="test", R2_SECRET_ACCESS_KEY="test", R2_BUCKET="ruralsim-test")
    import add_civic as ac
    import build_site as bs
    import civic
    import publish_world as pw
    src_raw = REPO / "worlds" / "31173_thurston_ne" / "layers_raw" / "civic"

    def fake_fetch(world, fips5, bbox, src):
        assert fips5 == "31173" and bbox[0] < -96.5 < bbox[2]
        shutil.copytree(src_raw, world / "layers_raw" / "civic")
        return {}
    monkeypatch.setattr(civic, "fetch", fake_fetch)

    class NoNational:
        def pep(self): pass
        def places(self): pass
        def fiber_path(self): pass

    with moto.mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        pw.client = lambda: s3
        s3.create_bucket(Bucket="ruralsim-test")
        entry = pw.publish("31173", s3)
        cur = f"worlds/{entry['dir']}/current"
        for k in ("areas.json", "areas.json.gz"):
            s3.delete_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/{k}")
        html = s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html")["Body"].read().decode()
        s3.put_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html",
                      Body=html.replace(bs.VIEWER_CURRENT, bs.VIEWER_V7).encode())

        f, status, nbytes = ac.one(s3, "ruralsim-test", entry, NoNational(), dry=False)
        assert (f, status) == ("31173", "added") and nbytes > 1_000
        get = lambda k: json.loads(s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/{k}")["Body"].read())
        ar, pl, meta = get("areas.json"), get("places.json"), get("layer_meta.json")
        assert ar["territories"] and ar["fiber"]["cells"] and ar["town_limits"]
        assert next(t for t in pl["towns"] if t["name"] == "Pender")["census"]["pop"] == 1089 and pl["ems"]
        assert {"fiber", "utility_territories", "ems_stations", "town_limits", "places", "roads"} <= set(meta)
        day_files = [o["Key"] for o in s3.list_objects_v2(Bucket="ruralsim-test", Prefix=f"worlds/{entry['dir']}/civic/")["Contents"]]
        assert any(k.endswith("/fiber_h3.csv") for k in day_files)
        html = s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html")["Body"].read().decode()
        assert bs.VIEWER_CURRENT in html and bs.VIEWER_VENDOR + "places.js" in html
        assert ac.one(s3, "ruralsim-test", entry, NoNational(), dry=False)[1] == "current"
