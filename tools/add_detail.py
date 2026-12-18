#!/usr/bin/env python3
"""Add town detail squares to county viewers that are already published (D-074, D-070 step 4).

    python3 tools/add_detail.py --dry-run               # build, write nothing
    python3 tools/add_detail.py                         # every published county
    python3 tools/add_detail.py --fips 20049 30001      # just these counties
    python3 tools/add_detail.py --part 2/4              # the second quarter of the county list

For each county: read its published places.json, areas.json and terrain_meta.json and its
snapshot's building outlines (OSM, and Overture where the build had them), then tools/detail.py
reads USGS 10 m terrain and the national 30 m CDL by window and writes the 3 km squares. Uploads,
in order: viewer_data/detail/*.bin(.gz), detail.json(.gz) and layer_meta.json(.gz), then the
viewer upgraded to v9 last. Snapshots are not touched. A county whose viewer is already v9 is
skipped, so the run resumes. --part splits the list so the workflow can run shards side by side
(each GitHub job stops at 6 hours). Needs R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY,
R2_BUCKET; rasterio, pyproj, shapely, numpy, scipy.
"""
from __future__ import annotations

import argparse, collections, concurrent.futures as cf, gzip, json, pathlib, sys, tempfile, time

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

from add_places import _get, _list  # noqa: E402

# what detail.build() reads from a county's snapshot, by folder and file prefix
SNAPSHOT_FILES = {"layers_raw/osm/": ("buildings.geojson",),
                  "layers_raw/buildings_overture/": ("overture_buildings_",),
                  "layers/land_cover/": ("cdl_",)}


def _viewer_file(s3, bucket, cur, name) -> bytes | None:
    b = _get(s3, bucket, f"{cur}/viewer_data/{name}")
    if b is None and (gz := _get(s3, bucket, f"{cur}/viewer_data/{name}.gz")) is not None:
        b = gzip.decompress(gz)
    return b


def one(s3, bucket: str, entry: dict, dry: bool) -> tuple[str, str, int]:
    import detail
    from build_site import SHARED_VENDOR, SITE_URL, VIEWER_CURRENT, upgrade_viewer
    from publish_world import SHORT
    base = f"worlds/{entry['dir']}"
    cur = f"{base}/current"
    html = _get(s3, bucket, f"{cur}/viewer/index.html")
    if html is None:
        return entry["fips5"], "error: no published viewer", 0
    html = html.decode()
    if VIEWER_CURRENT in html:
        return entry["fips5"], "current", 0
    snap = entry.get("snapshot")
    if not snap:
        return entry["fips5"], "error: index entry has no snapshot", 0
    with tempfile.TemporaryDirectory() as d:
        world = pathlib.Path(d) / entry["dir"]
        vd = world / "viewer_data"
        vd.mkdir(parents=True)
        need = {n: _viewer_file(s3, bucket, cur, n) for n in ("terrain_meta.json", "layer_meta.json", "places.json",
                                                              "areas.json", "boundaries.json")}
        if need["terrain_meta.json"] is None or need["layer_meta.json"] is None:
            return entry["fips5"], "error: current viewer has no terrain_meta/layer_meta", 0
        for n, b in need.items():
            if b is not None:
                (vd / n).write_bytes(b)
        snap_root = f"{base}/snapshots/{snap}/"
        if need["places.json"] is not None:
            for sub, prefixes in SNAPSHOT_FILES.items():
                for k in _list(s3, bucket, snap_root + sub):
                    name = k.rsplit("/", 1)[1]
                    if name.startswith(prefixes) and not name.endswith(".gz"):
                        dst = world / sub / name
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        s3.download_file(bucket, k, str(dst))
        try:
            entries = detail.build(world, vd, log=lambda *a: None)
        except Exception as e:  # noqa: BLE001
            return entry["fips5"], f"error: build {type(e).__name__}: {str(e)[:120]}", 0
        out = []
        if entries:
            lm = json.loads(need["layer_meta.json"])
            lm.update(entries)
            (vd / "layer_meta.json").write_text(json.dumps(lm, indent=2))
            out = sorted((vd / "detail").iterdir()) + [vd / "detail.json", vd / "layer_meta.json"]
            for f in (vd / "detail.json", vd / "layer_meta.json"):
                g = f.with_name(f.name + ".gz")
                g.write_bytes(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
                out.append(g)
        nbytes = sum(f.stat().st_size for f in out if f.suffix == ".gz")
        new_html, status = upgrade_viewer(html, three_base=SITE_URL + SHARED_VENDOR)
        if status == "unrecognised":
            return entry["fips5"], "unrecognised viewer", 0
        if dry:
            return entry["fips5"], "added" if entries else "no towns", nbytes
        try:
            for f in out:
                rel = f.relative_to(vd).as_posix()
                ct = ("application/gzip" if f.suffix == ".gz" else "application/octet-stream" if f.suffix == ".bin"
                      else "application/json")
                s3.upload_file(str(f), bucket, f"{cur}/viewer_data/{rel}", ExtraArgs={"ContentType": ct, "CacheControl": SHORT})
            s3.put_object(Bucket=bucket, Key=f"{cur}/viewer/index.html", Body=new_html.encode(),
                          ContentType="text/html; charset=utf-8", CacheControl=SHORT)
        except Exception as e:  # noqa: BLE001
            return entry["fips5"], f"error: write {str(e)[:120]}", 0
    return entry["fips5"], "added" if entries else "no towns", nbytes


def shard(entries: list, part: str | None) -> list:
    if not part:
        return entries
    k, n = (int(x) for x in part.split("/"))
    if not 1 <= k <= n:
        raise SystemExit(f"--part {part}: expected k/n with 1 <= k <= n")
    return [e for i, e in enumerate(sorted(entries, key=lambda e: e["fips5"])) if i % n == k - 1]


def main(argv=None):
    from publish_world import bucket, client
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fips", nargs="*", default=[])
    ap.add_argument("--part", help="k/n: every n-th county starting at the k-th, by FIPS")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args(argv)
    s3, b = client(), bucket()
    idx = json.loads(s3.get_object(Bucket=b, Key="worlds/index.json")["Body"].read())
    entries = shard([c for c in idx["counties"] if not a.fips or c["fips5"] in set(a.fips)], a.part)
    print(f"{len(entries)} published viewers{' (dry run)' if a.dry_run else ''}"
          f"{f', part {a.part}' if a.part else ''}", flush=True)
    n, added_bytes, t0 = collections.Counter(), 0, time.time()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for i, (f, status, nb) in enumerate(ex.map(lambda e: one(s3, b, e, a.dry_run), entries), 1):
            key = "error" if status.startswith("error") else status
            n[key] += 1
            added_bytes += nb
            if key not in ("added", "current", "no towns"):
                print(f"  {f}: {status}", flush=True)
            if i % 100 == 0:
                print(f"  {i}/{len(entries)} in {time.time() - t0:.0f} s", flush=True)
    print(f"{'would add' if a.dry_run else 'added'} {n['added']}, no towns {n['no towns']}, "
          f"already current {n['current']}, unrecognised {n['unrecognised viewer']}, errors {n['error']}; "
          f"{added_bytes / max(n['added'], 1) / 1e6:.1f} MB added per county on average")
    if n["error"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
