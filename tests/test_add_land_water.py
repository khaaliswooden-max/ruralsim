"""tools/add_land_water.py against a mocked R2 bucket (D-068): a county published before D-068
gets land_cover.png, waterbodies.json and the v3 viewer from its own snapshot; a rerun skips it."""
import json, os, pathlib, sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
boto3 = pytest.importorskip("boto3")
moto = pytest.importorskip("moto")
pytest.importorskip("rasterio")


def test_published_county_gets_greenery_and_water():
    os.environ.update(R2_ACCOUNT_ID="test", R2_ACCESS_KEY_ID="test", R2_SECRET_ACCESS_KEY="test",
                      R2_BUCKET="ruralsim-test")
    import add_land_water as alw
    import build_site as bs
    import publish_world as pw
    with moto.mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        pw.client = lambda: s3
        s3.create_bucket(Bucket="ruralsim-test")
        entry = pw.publish("31173", s3)
        cur = f"worlds/{entry['dir']}/current"
        # make it look like a pre-D-068 publish: v2 viewer, no new files, old layer_meta
        for k in ("land_cover.png", "waterbodies.json", "waterbodies.json.gz"):
            s3.delete_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/{k}")
        html = s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html")["Body"].read().decode()
        assert bs.VIEWER_CURRENT in html
        s3.put_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html",
                      Body=html.replace(bs.VIEWER_CURRENT, bs.VIEWER_V2).encode())
        meta = json.loads(s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/layer_meta.json")["Body"].read())
        meta.pop("land_cover"), meta.pop("waterbodies")
        s3.put_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/layer_meta.json", Body=json.dumps(meta).encode())

        f, status, nbytes = alw.one(s3, "ruralsim-test", entry, dry=False)
        assert (f, status) == ("31173", "added") and nbytes > 10_000
        keys = {o["Key"].rsplit("/", 1)[1] for o in
                s3.list_objects_v2(Bucket="ruralsim-test", Prefix=f"{cur}/viewer_data/")["Contents"]}
        assert {"land_cover.png", "waterbodies.json", "waterbodies.json.gz", "layer_meta.json.gz"} <= keys
        png = s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/land_cover.png")
        assert png["ContentType"] == "image/png" and png["Body"].read()[:4] == b"\x89PNG"
        meta = json.loads(s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer_data/layer_meta.json")["Body"].read())
        assert meta["land_cover"]["vintage"] == "2023" and "waterbodies" in meta and "roads" in meta
        html = s3.get_object(Bucket="ruralsim-test", Key=f"{cur}/viewer/index.html")["Body"].read().decode()
        assert bs.VIEWER_CURRENT in html and bs.GZ_ON in html
        assert alw.one(s3, "ruralsim-test", entry, dry=False)[1] == "current"
