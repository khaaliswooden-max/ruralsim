"""tools/add_places.py against a mocked R2 bucket (D-070): a county published before D-070 gets
places.json and the v5 viewer from its own snapshot; a rerun skips it."""
import json, os, pathlib, sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
boto3 = pytest.importorskip("boto3")
moto = pytest.importorskip("moto")
pytest.importorskip("shapely")


def test_published_county_gets_places():
    os.environ.update(R2_ACCOUNT_ID="test", R2_ACCESS_KEY_ID="test", R2_SECRET_ACCESS_KEY="test",
                      R2_BUCKET="ruralsim-test")
    import add_places as ap
    import build_site as bs
    import publish_world as pw
    with moto.mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        pw.client = lambda: s3
        s3.create_bucket(Bucket="ruralsim-test")
        entry = pw.publish("31173", s3)
        cur = f"worlds/{entry['dir']}/current"
        # make it look like a pre-D-070 publish: v4 viewer, no places.json, old layer_meta
        for k in ("places.json", "places.json.gz"):
            s3.delete_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/{k}")
        html = s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html")["Body"].read().decode()
        assert bs.VIEWER_CURRENT in html
        s3.put_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html",
                      Body=html.replace(bs.VIEWER_CURRENT, bs.VIEWER_V4).encode())
        meta = json.loads(s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/layer_meta.json")["Body"].read())
        meta.pop("places", None)
        s3.put_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/layer_meta.json", Body=json.dumps(meta).encode())

        f, status, nbytes = ap.one(s3, "ruralsim-test", entry, dry=False)
        assert (f, status) == ("31173", "added") and nbytes > 1_000
        pl = json.loads(s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/places.json")["Body"].read())
        assert any(t["name"] == "Pender" for t in pl["towns"]) and pl["water"]
        meta = json.loads(s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/layer_meta.json")["Body"].read())
        assert "places" in meta and "roads" in meta
        html = s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html")["Body"].read().decode()
        assert bs.VIEWER_CURRENT in html and bs.GZ_ON in html
        assert ap.one(s3, "ruralsim-test", entry, dry=False)[1] == "current"
