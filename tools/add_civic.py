#!/usr/bin/env python3
"""Add public civic data to county viewers that are already published (D-073, D-070 step 3).

    python3 tools/add_civic.py --dry-run               # fetch and build, write nothing
    python3 tools/add_civic.py                         # every published county
    python3 tools/add_civic.py --fips 20049 30001      # just these counties

For each county: fetch Census place estimates and limits, HIFLD utility areas, USGS fire/EMS
stations and the county's FCC fiber hexagons (tools/civic.py), with the same snapshot files
tools/add_places.py reads; rebuild places.json (now with town populations and stations) and write
areas.json. Uploads, in order: the fetched files to worlds/<dir>/civic/<date>/ (a record of what
was read), then viewer_data/areas.json, places.json and layer_meta.json (and .gz), then the viewer
upgraded to v8 last. Snapshots are not touched. A county whose viewer is already v8 and has
areas.json is skipped, so the run resumes. National files (the Census estimates and place outlines,
the FCC fiber mirror on R2) are downloaded once per run. Needs R2_ACCOUNT_ID, R2_ACCESS_KEY_ID,
R2_SECRET_ACCESS_KEY, R2_BUCKET; pyproj, shapely, numpy, geopandas, duckdb, h3.
"""
from __future__ import annotations

import argparse, collections, concurrent.futures as cf, datetime as dt, gzip, json, pathlib, sys, tempfile, threading, time

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

from add_places import SNAPSHOT_FILES, _get, _list  # noqa: E402

_lock = threading.Lock()


def one(s3, bucket: str, entry: dict, src, dry: bool) -> tuple[str, str, int]:
    import civic, places
    from build_site import SHARED_VENDOR, SITE_URL, VIEWER_CURRENT, upgrade_viewer
    from publish_world import SHORT
    base = f"worlds/{entry['dir']}"
    cur = f"{base}/current"
    html = _get(s3, bucket, f"{cur}/viewer/index.html")
    if html is None:
        return entry["fips5"], "error: no published viewer", 0
    html = html.decode()
    if VIEWER_CURRENT in html and _get(s3, bucket, f"{cur}/viewer_data/areas.json.gz") is not None:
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
        bnd = _get(s3, bucket, f"{cur}/viewer_data/boundaries.json")
        if bnd is None and (gz := _get(s3, bucket, f"{cur}/viewer_data/boundaries.json.gz")) is not None:
            bnd = gzip.decompress(gz)
        if tm is None or meta is None or bnd is None:
            return entry["fips5"], "error: current viewer has no terrain_meta/layer_meta/boundaries", 0
        (vd / "terrain_meta.json").write_bytes(tm)
        (vd / "boundaries.json").write_bytes(bnd)
        snap_root = f"{base}/snapshots/{snap}/"
        for sub, prefixes in SNAPSHOT_FILES.items():
            for k in _list(s3, bucket, snap_root + sub):
                name = k.rsplit("/", 1)[1]
                if name == "_meta.json" or name.startswith(prefixes):
                    dst = world / sub / name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(s3.get_object(Bucket=bucket, Key=k)["Body"].read())
        try:
            with _lock:   # the national files load once, under one thread
                src.pep(); src.places(); src.fiber_path()
            civic.fetch(world, entry["fips5"], civic.grid_bbox(json.loads(tm)), src)
            entries = civic.build(world, vd)
            entries.update(places.build(world, vd))
        except Exception as e:  # noqa: BLE001
            return entry["fips5"], f"error: build {type(e).__name__}: {str(e)[:120]}", 0
        lm = json.loads(meta)
        lm.update(entries)
        (vd / "layer_meta.json").write_text(json.dumps(lm, indent=2))
        out = [vd / "areas.json", vd / "places.json", vd / "layer_meta.json"]
        for f in list(out):
            g = f.with_name(f.name + ".gz")
            g.write_bytes(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
            out.append(g)
        nbytes = sum(f.stat().st_size for f in out if f.suffix == ".gz")
        new_html, status = upgrade_viewer(html, three_base=SITE_URL + SHARED_VENDOR)
        if status == "unrecognised":
            return entry["fips5"], "unrecognised viewer", 0
        if dry:
            return entry["fips5"], "added", nbytes
        try:
            day = dt.date.today().isoformat()
            for f in sorted((world / "layers_raw" / "civic").iterdir()):
                s3.upload_file(str(f), bucket, f"{base}/civic/{day}/{f.name}", ExtraArgs={"CacheControl": SHORT})
            for f in out:
                ct = "application/gzip" if f.suffix == ".gz" else "application/json"
                s3.upload_file(str(f), bucket, f"{cur}/viewer_data/{f.name}", ExtraArgs={"ContentType": ct, "CacheControl": SHORT})
            s3.put_object(Bucket=bucket, Key=f"{cur}/viewer/index.html", Body=new_html.encode(),
                          ContentType="text/html; charset=utf-8", CacheControl=SHORT)
        except Exception as e:  # noqa: BLE001
            return entry["fips5"], f"error: write {str(e)[:120]}", 0
    return entry["fips5"], "added", nbytes


def main(argv=None):
    import civic
    from publish_world import bucket, client
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fips", nargs="*", default=[])
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--cache", type=pathlib.Path, default=REPO / ".cache" / "civic")
    a = ap.parse_args(argv)
    s3, b = client(), bucket()
    src = civic.Sources(a.cache, bdc_reader=civic.r2_fiber_reader(s3, b, a.cache))
    idx = json.loads(s3.get_object(Bucket=b, Key="worlds/index.json")["Body"].read())
    entries = [c for c in idx["counties"] if not a.fips or c["fips5"] in set(a.fips)]
    print(f"{len(entries)} published viewers{' (dry run)' if a.dry_run else ''}", flush=True)
    n, added_bytes, t0 = collections.Counter(), 0, time.time()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for i, (f, status, nb) in enumerate(ex.map(lambda e: one(s3, b, e, src, a.dry_run), entries), 1):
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
