#!/usr/bin/env python3
"""Rebuild published land cover from the current national Cropland Data Layer (D-216).

    python3 tools/refresh_land_cover.py --dry-run          # build and measure, write nothing
    python3 tools/refresh_land_cover.py                    # every county on an older vintage
    python3 tools/refresh_land_cover.py --fips 48217       # just these counties
    python3 tools/refresh_land_cover.py --world 20019      # a county committed in worlds/, no R2 needed

Texas and Kansas were built while CropScape was down (D-043) from Planetary Computer's 2021 copy,
which covers only part of many counties: 43% of Hill TX has no land cover. This tool reads each
county's window of the 2025 national raster (cdl/2025_30m_cdls_cog.tif), rebuilds land_cover.png with
tools/land_water.py and rewrites it with the land_cover entry of layer_meta.json. Nothing else in
current/ changes, and snapshots, which hold what the county was built from, are not touched.

A county already on the current vintage is skipped, so the run resumes: layer_meta.json, which carries
the vintage, is written after the image. Alaska and Hawaii have no Cropland Data Layer and are skipped.
A county whose new image would cover less ground than the one it replaces is refused and reported.
Do not run it beside another tool that rewrites layer_meta.json (add_detail.py, add_places.py,
add_civic.py, add_land_water.py): the last writer would win. Needs R2_ACCOUNT_ID, R2_ACCESS_KEY_ID,
R2_SECRET_ACCESS_KEY, R2_BUCKET (not for --world); rasterio, pyproj, numpy, scipy.
"""
from __future__ import annotations

import argparse, collections, concurrent.futures as cf, gzip, json, pathlib, sys, tempfile, time, warnings

import numpy as np

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import land_water  # noqa: E402

LOSS_LIMIT = 0.02      # share of the image that may lose cover before the county is refused
LEFT_LIMIT = 0.02      # a gap larger than this after the rebuild is reported (coast, border)


def window_tif(src_path: str, tm: dict, out: pathlib.Path) -> None:
    """Copy the part of a national raster under the county's terrain mesh, plus 300 m, to `out`."""
    import rasterio
    from rasterio.warp import transform_bounds
    from rasterio.windows import from_bounds
    utm, ox, oy, x0, x1, y0, y1 = land_water._frame(tm)
    with rasterio.open(src_path) as src:
        b = transform_bounds(utm, src.crs, x0 + ox - 300, y0 + oy - 300, x1 + ox + 300, y1 + oy + 300)
        win = from_bounds(*b, src.transform).round_offsets().round_lengths()
        arr = src.read(1, window=win, boundless=True, fill_value=0)
        with rasterio.open(out, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1, dtype="uint8",
                           crs=src.crs, transform=src.window_transform(win), nodata=0) as dst:
            dst.write(arr, 1)


def read_classes(png: bytes) -> np.ndarray:
    from rasterio.io import MemoryFile
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")            # a viewer image carries no georeference
        with MemoryFile(png) as m, m.open() as src:
            return src.read(1)


def rebuild(cdl_path: str, year: int, tm: dict, old_png: bytes) -> tuple[bytes, dict, float, float]:
    """(new png, new layer_meta entry, uncovered share before, uncovered share after)."""
    with tempfile.TemporaryDirectory() as d:
        tif = pathlib.Path(d) / f"cdl_window_{year}.tif"
        window_tif(cdl_path, tm, tif)
        lc = land_water.land_cover(tif, tm)
    if lc is None:
        raise ValueError(f"the {year} raster has no data here")
    before, after = float((read_classes(old_png) == 0).mean()), float((lc[0] == 0).mean())
    if after > before + LOSS_LIMIT:
        raise ValueError(f"new image covers less ({before:.0%} uncovered before, {after:.0%} after)")
    entry = land_water.meta_entries({"output": {"year": year}}, lc[1], 0, None)["land_cover"]
    return land_water.png_palette(lc[0], land_water.palette()), entry, before, after


def one(s3, bucket: str, entry: dict, dry: bool, cdl_path: str, year: int) -> tuple[str, str, float, float]:
    from add_detail import _viewer_file
    from add_places import _get
    from publish_world import SHORT
    fips, cur = entry["fips5"], f"worlds/{entry['dir']}/current"
    try:
        raw = _viewer_file(s3, bucket, cur, "layer_meta.json")
        if raw is None:
            return fips, "error: no layer_meta.json", 0, 0
        lm = json.loads(raw)
        if "land_cover" not in lm:
            return fips, "no land cover", 0, 0
        if lm["land_cover"].get("vintage") == str(year):
            return fips, "current", 0, 0
        tm, old = _viewer_file(s3, bucket, cur, "terrain_meta.json"), _get(s3, bucket, f"{cur}/viewer_data/land_cover.png")
        if tm is None or old is None:
            return fips, "error: no terrain_meta.json or land_cover.png", 0, 0
        png, lm["land_cover"], before, after = rebuild(cdl_path, year, json.loads(tm), old)
        if not dry:
            meta = json.dumps(lm, indent=2).encode()
            # the vintage in layer_meta.json marks the county done, so the plain copy goes last
            for name, body, ct in (("land_cover.png", png, "image/png"),
                                   ("layer_meta.json.gz", gzip.compress(meta, 9, mtime=0), "application/gzip"),
                                   ("layer_meta.json", meta, "application/json")):
                s3.put_object(Bucket=bucket, Key=f"{cur}/viewer_data/{name}", Body=body, ContentType=ct, CacheControl=SHORT)
        return fips, "rebuilt", before, after
    except Exception as e:  # noqa: BLE001
        return fips, f"error: {type(e).__name__}: {str(e)[:140]}", 0, 0


def local(fips: str, cdl_path: str, year: int, dry: bool) -> None:
    vd = next((REPO / "worlds").glob(f"{fips}_*")) / "viewer_data"
    lm = json.loads((vd / "layer_meta.json").read_text())
    png, lm["land_cover"], before, after = rebuild(cdl_path, year, json.loads((vd / "terrain_meta.json").read_text()),
                                                   (vd / "land_cover.png").read_bytes())
    if not dry:
        (vd / "land_cover.png").write_bytes(png)
        (vd / "layer_meta.json").write_text(json.dumps(lm, indent=2))
    print(f"{fips}: uncovered {before:.1%} -> {after:.1%} of the image, {len(png) / 1e3:.0f} KB{' (dry run)' if dry else ''}")


def main(argv=None):
    from detail import CDL_YEAR, DATA_BASE, GDAL_HTTP
    import os
    for k, v in GDAL_HTTP.items():
        os.environ.setdefault(k, v)                # GDAL reads its options from the environment
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fips", nargs="*", default=[])
    ap.add_argument("--world", nargs="*", default=[], help="counties committed in worlds/, rebuilt in place")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args(argv)
    cdl = f"/vsicurl/{DATA_BASE}/cdl/{CDL_YEAR}_30m_cdls_cog.tif"
    if a.world:
        for f in a.world:
            local(f, cdl, CDL_YEAR, a.dry_run)
        return
    from publish_world import bucket, client
    s3, b = client(), bucket()
    idx = json.loads(s3.get_object(Bucket=b, Key="worlds/index.json")["Body"].read())
    entries = [c for c in idx["counties"] if not a.fips or c["fips5"] in set(a.fips)]
    print(f"{len(entries)} published viewers{' (dry run)' if a.dry_run else ''}, land cover {CDL_YEAR}", flush=True)
    n, gaps, t0 = collections.Counter(), [], time.time()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for i, (f, status, g0, g1) in enumerate(ex.map(lambda e: one(s3, b, e, a.dry_run, cdl, CDL_YEAR), entries), 1):
            n["error" if status.startswith("error") else status] += 1
            if status == "rebuilt":
                gaps.append((g0, g1))
                if g1 > LEFT_LIMIT:
                    print(f"  {f}: {g1:.0%} still uncovered (was {g0:.0%})", flush=True)
            elif status.startswith("error"):
                print(f"  {f}: {status}", flush=True)
            if i % 200 == 0:
                print(f"  {i}/{len(entries)} in {time.time() - t0:.0f} s", flush=True)
    g = np.array(gaps or [(0, 0)])
    print(f"{'would rebuild' if a.dry_run else 'rebuilt'} {n['rebuilt']}, already current {n['current']}, "
          f"no land cover {n['no land cover']}, errors {n['error']}; image left uncovered "
          f"{g[:, 0].mean():.1%} -> {g[:, 1].mean():.1%} on average, over {LEFT_LIMIT:.0%} in "
          f"{(g[:, 0] > LEFT_LIMIT).sum()} -> {(g[:, 1] > LEFT_LIMIT).sum()} counties")
    if n["error"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
