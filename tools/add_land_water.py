#!/usr/bin/env python3
"""Add greenery and water to county viewers that are already published (D-068).

    python3 tools/add_land_water.py --dry-run               # build the files, write nothing
    python3 tools/add_land_water.py                         # every published county
    python3 tools/add_land_water.py --fips 20049 30001      # just these counties

New and rebuilt counties get land_cover.png and waterbodies.json from build_stage.py. The
counties published before D-068 already hold everything needed in their immutable snapshot:
the Cropland Data Layer window (layers/land_cover/) and the NHD waterbodies
(layers_raw/hydrology/). This tool reads those from R2, builds the two files with
tools/land_water.py, and writes them, with the updated layer_meta.json, into the county's
current/viewer_data/. The upgraded index.html (viewer v3) goes last, so a viewer never points at
files that are not there yet. Snapshots are not touched: the derived files are reproducible from
the snapshot plus this commit. A county whose viewer is already v3 and has waterbodies.json is
skipped, so the run resumes. Needs R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY,
R2_BUCKET, and rasterio, pyproj, shapely, scipy, numpy.
"""
from __future__ import annotations

import argparse, collections, concurrent.futures as cf, gzip, json, pathlib, sys, tempfile, time

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))


def _get(s3, bucket, key) -> bytes | None:
    try:
        return s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    except s3.exceptions.NoSuchKey:
        return None


def _list(s3, bucket, prefix) -> list[str]:
    keys = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        keys += [o["Key"] for o in page.get("Contents", [])]
    return keys


def one(s3, bucket: str, entry: dict, dry: bool) -> tuple[str, str, int]:
    import land_water
    from build_site import SHARED_VENDOR, SITE_URL, VIEWER_CURRENT, upgrade_viewer
    from publish_world import SHORT
    base = f"worlds/{entry['dir']}"
    cur = f"{base}/current"
    html = _get(s3, bucket, f"{cur}/viewer/index.html")
    if html is None:
        return entry["fips5"], "error: no published viewer", 0
    html = html.decode()
    if VIEWER_CURRENT in html and _get(s3, bucket, f"{cur}/viewer_data/waterbodies.json.gz") is not None:
        return entry["fips5"], "current", 0
    snap = entry.get("snapshot")
    if not snap:
        return entry["fips5"], "error: index entry has no snapshot", 0
    with tempfile.TemporaryDirectory() as d:
        world = pathlib.Path(d) / entry["dir"]
        vd = world / "viewer_data"
        vd.mkdir(parents=True)
        tm = _get(s3, bucket, f"{cur}/viewer_data/terrain_meta.json")
        meta = _get(s3, bucket, f"{cur}/viewer_data/layer_meta.json")
        if tm is None or meta is None:
            return entry["fips5"], "error: current viewer has no terrain_meta/layer_meta", 0
        (vd / "terrain_meta.json").write_bytes(tm)
        snap_root = f"{base}/snapshots/{snap}/"
        for sub in ("layers/land_cover/", "layers_raw/hydrology/"):
            for k in _list(s3, bucket, snap_root + sub):
                name = k.rsplit("/", 1)[1]
                if name == "_meta.json" or name.startswith(("cdl_", "nhd_waterbodies_")):
                    dst = world / sub / name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(s3.get_object(Bucket=bucket, Key=k)["Body"].read())
        try:
            entries = land_water.build(world, vd)
        except Exception as e:  # noqa: BLE001
            return entry["fips5"], f"error: build {type(e).__name__}: {str(e)[:120]}", 0
        lm = json.loads(meta)
        lm.update(entries)
        (vd / "layer_meta.json").write_text(json.dumps(lm, indent=2))
        out = [vd / "waterbodies.json", vd / "layer_meta.json"]
        for f in list(out):
            g = f.with_name(f.name + ".gz")
            g.write_bytes(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
            out.append(g)
        if (vd / "land_cover.png").exists():
            out.append(vd / "land_cover.png")
        nbytes = sum(f.stat().st_size for f in out if f.suffix in (".png", ".gz"))
        new_html, status = upgrade_viewer(html, three_base=SITE_URL + SHARED_VENDOR)
        if status == "unrecognised":
            return entry["fips5"], "unrecognised viewer", 0
        if dry:
            return entry["fips5"], "added", nbytes
        try:
            for f in out:
                ct = {".png": "image/png", ".gz": "application/gzip"}.get(f.suffix, "application/json")
                s3.upload_file(str(f), bucket, f"{cur}/viewer_data/{f.name}",
                               ExtraArgs={"ContentType": ct, "CacheControl": SHORT})
            s3.put_object(Bucket=bucket, Key=f"{cur}/viewer/index.html", Body=new_html.encode(),
                          ContentType="text/html; charset=utf-8", CacheControl=SHORT)
        except Exception as e:  # noqa: BLE001
            return entry["fips5"], f"error: write {str(e)[:120]}", 0
    return entry["fips5"], "added", nbytes


def main(argv=None):
    from publish_world import bucket, client
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fips", nargs="*", default=[])
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args(argv)
    s3, b = client(), bucket()
    idx = json.loads(s3.get_object(Bucket=b, Key="worlds/index.json")["Body"].read())
    entries = [c for c in idx["counties"] if not a.fips or c["fips5"] in set(a.fips)]
    print(f"{len(entries)} published viewers{' (dry run)' if a.dry_run else ''}", flush=True)
    n, added_bytes, t0 = collections.Counter(), 0, time.time()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for i, (f, status, nb) in enumerate(ex.map(lambda e: one(s3, b, e, a.dry_run), entries), 1):
            key = "error" if status.startswith("error") else status
            n[key] += 1
            added_bytes += nb
            if key not in ("added", "current"):
                print(f"  {f}: {status}", flush=True)
            if i % 200 == 0:
                print(f"  {i}/{len(entries)} in {time.time() - t0:.0f} s", flush=True)
    print(f"{'would add' if a.dry_run else 'added'} {n['added']}, already current {n['current']}, "
          f"unrecognised {n['unrecognised viewer']}, errors {n['error']}; "
          f"{added_bytes / max(n['added'], 1) / 1e3:.0f} KB added per county on average")
    if n["error"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
