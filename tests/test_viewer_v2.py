"""Progressive viewer and shared three.js (D-500 fixes 2 and 3): template, upgrade and gzip paths."""
import pathlib, sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import build_site as bs  # noqa: E402

TPL = (REPO / "tools" / "viewer_template.html").read_text()
PILOT = (REPO / "worlds" / "01131_wilcox_al" / "viewer" / "index.html").read_text()   # a v1 viewer


def test_template_is_current_with_gz_off_and_local_vendor():
    assert bs.VIEWER_CURRENT in TPL and bs.GZ_OFF in TPL
    assert '"./vendor/three.module.js"' in TPL and "'./vendor/OrbitControls.js'" in TPL
    # one importmap + module block, holding everything county-independent
    i, j = bs._script_block(TPL)
    assert "{{" not in TPL[i:j]
    for marker in ("__RURALSIM_FIRST_DRAW", "__RURALSIM_READY", "Promise.allSettled", "loadstatus"):
        assert marker in TPL[i:j], marker


def test_upgrade_v1_pilot_keeps_head_and_hud_and_swaps_script():
    html, st = bs.upgrade_viewer(PILOT, three_base="https://www.ruralsim.com" + bs.SHARED_VENDOR)
    assert st == "upgraded" and bs.VIEWER_CURRENT in html and bs.GZ_OFF in html   # pilot read plain files
    old_head = PILOT[:PILOT.index('<script type="importmap">')]
    assert "pilot twin v0.1</title>" in old_head                                   # the title's ending is the one change (D-223)
    assert html[:html.index('<script type="importmap">')] == old_head.replace("pilot twin v0.1</title>", "3D map</title>")
    assert '"https://www.ruralsim.com/vendor/three-r160/three.module.js"' in html
    assert "'https://www.ruralsim.com/vendor/three-r160/OrbitControls.js'" in html
    assert "./vendor/" not in html
    again, st2 = bs.upgrade_viewer(html, three_base="https://www.ruralsim.com" + bs.SHARED_VENDOR)
    assert st2 == "current" and again == html                              # idempotent


def test_upgrade_keeps_gzip_state_of_a_repacked_v1_viewer(tmp_path):
    (tmp_path / "roads.json").write_text("[]")
    v1 = PILOT.replace("{{", "")
    gz_html, gz = bs.gzip_viewer(v1, tmp_path)                             # D-055 legacy patch
    assert gz and "DecompressionStream" in gz_html
    html, st = bs.upgrade_viewer(gz_html)
    assert st == "upgraded" and bs.GZ_ON in html and bs.GZ_OFF not in html


def test_gzip_viewer_flips_the_v2_flag_and_writes_files(tmp_path):
    (tmp_path / "boundaries.json").write_text('{"county": []}')
    html, gz = bs.gzip_viewer(TPL, tmp_path)
    assert [g.name for g in gz] == ["boundaries.json.gz"] and bs.GZ_ON in html
    assert bs.gzip_viewer(html, tmp_path) == (html, [])


def test_upgrade_leaves_unknown_pages_alone():
    assert bs.upgrade_viewer("<html><body>hi</body></html>") == ("<html><body>hi</body></html>", "unrecognised")


def test_shared_vendor_files_match_the_world_copies():
    for f in ("three.module.js", "OrbitControls.js"):
        shared = (REPO / "site" / "vendor" / f"three-r{bs.THREE_REV}" / f).read_bytes()
        assert shared == (REPO / "worlds" / "01131_wilcox_al" / "viewer" / "vendor" / f).read_bytes()
    assert f"REVISION = '{bs.THREE_REV}'" in (REPO / "site" / "vendor" / f"three-r{bs.THREE_REV}" / "three.module.js").read_text()


def _as_v2(gz_flag: str) -> str:
    """A published D-500 (v2) viewer: same page, older script block, its own gzip flag."""
    i, j = bs._script_block(PILOT)
    block = ('<script type="importmap">{"imports": {"three": "./vendor/three.module.js"}}</script>\n'
             "<script type=\"module\">// RURALSIM_VIEWER v2\n" + gz_flag +
             "\nconst getData = f => fetch(f).then(r => new Response(r.body.pipeThrough(new DecompressionStream('gzip'))));"
             "\nconst DATA = '../viewer_data/'; window.__RURALSIM_READY = true;\n</script>")
    return PILOT[:i] + block + PILOT[j:]


def test_upgrade_v2_to_current_keeps_its_gzip_flag():
    # D-068: v2 always mentions DecompressionStream, so its flag, not that word, decides .gz
    for flag in (bs.GZ_ON, bs.GZ_OFF):
        html, st = bs.upgrade_viewer(_as_v2(flag))
        assert st == "upgraded" and bs.VIEWER_CURRENT in html and flag in html
        assert "land_cover.png" in html and "waterbodies.json" in html


def _as_v3(gz_flag: str) -> str:
    """A published D-068 (v3) viewer: same page, v3 script block, its own gzip flag."""
    return _as_v2(gz_flag).replace("RURALSIM_VIEWER v2", "RURALSIM_VIEWER v3")


def test_upgrade_v3_and_v4_keep_their_gzip_flag():
    # a v3 or v4 block mentions DecompressionStream too, so its flag decides .gz, not the v1 rule
    for old in ("RURALSIM_VIEWER v3", "RURALSIM_VIEWER v4", "RURALSIM_VIEWER v5", "RURALSIM_VIEWER v6", "RURALSIM_VIEWER v7",
                "RURALSIM_VIEWER v8", "RURALSIM_VIEWER v9", "RURALSIM_VIEWER v10", "RURALSIM_VIEWER v11", "RURALSIM_VIEWER v12", "RURALSIM_VIEWER v13"):
        for flag in (bs.GZ_ON, bs.GZ_OFF):
            html, st = bs.upgrade_viewer(_as_v3(flag).replace("RURALSIM_VIEWER v3", old))
            assert st == "upgraded" and bs.VIEWER_CURRENT in html and flag in html
    assert bs.VIEWER_CURRENT == "RURALSIM_VIEWER v15"


def test_v6_phones_hold_back_layers_too_big_for_their_memory():
    # D-071: Los Angeles' 30 MB of buildings crashed an iPhone tab; on a phone, roads and buildings
    # over the limit wait for a tap, and the page still reaches READY without them
    i, j = bs._script_block(TPL)
    block = TPL[i:j]
    assert "fetchHeavy('roads', 'roads.json')" in block and "fetchHeavy('buildings', 'buildings.json')" in block
    assert "const HEAVY_BYTES = 6e6;" in block and "has('full')" in block
    assert "roads && BUILDERS.roads(T, roads)" in block and "bl && BUILDERS.buildings(T, bl)" in block
    assert "markHeld(k)" in block


def test_v5_names_are_optional_and_never_searched_by_address():
    # D-070: places.json is optional (a county not yet back-filled still loads), the place goes in
    # the link, and search is by name only
    i, j = bs._script_block(TPL)
    block = TPL[i:j]
    assert "fetchOptJ('places.json')" in block and "import(PLACES_JS)" in block
    # the click-a-name code is a shared module on the site (D-500 byte budget), loaded only with places.json
    mod = (REPO / "site" / bs.VIEWER_VENDOR.strip("/") / "places.js").read_text()
    assert "export function mountPlaces(" in mod
    assert "#place=" in mod and "__RURALSIM_PLACES" in mod and "search by name: never by address" in mod
    for field in ("address", "phone", "email", "owner", "parcel"):   # nothing read that could locate a person
        assert f".{field}" not in mod, field


def test_upgrade_points_places_module_at_the_site():
    html, _ = bs.upgrade_viewer(PILOT, three_base="https://www.ruralsim.com" + bs.SHARED_VENDOR)
    assert "'https://www.ruralsim.com/vendor/viewer-v10/places.js'" in html
    local, _ = bs.upgrade_viewer(PILOT, three_base=bs.SHARED_VENDOR)       # pilots on this site itself
    assert "'/vendor/viewer-v10/places.js'" in local and "'/vendor/viewer-v10/detail.js'" in local and "./vendor/" not in local


def test_v4_draws_north_up_and_builds_its_own_chrome():
    # D-069: one mirrored parent group puts data north at -z, so the default camera sees north up
    i, j = bs._script_block(TPL)
    block = TPL[i:j]
    assert "world.scale.set(1, 1, -1)" in block and "world.add(g)" in block and "scene.add(g)" not in block
    # the chrome reads the county from the title every viewer already has, so an upgraded
    # (script-only) page gets the new layout too; the old HUD, slider and note are hidden
    assert "RuralSim — {{COUNTY_NAME}} {{ST}} ({{FIPS}})" in TPL
    for old in ("#hud", "#scrub", "#note", "#disclose"):
        assert old in block
    assert "Screening-grade" in block and bs.CREDIT in block and "A GRAD company" not in block
    assert "RuralSim, LLC" not in block                      # the site names the company, the viewers do not (D-423)


def test_old_credit_is_swapped_in_a_current_viewer_and_repack_no_longer_skips_it():
    three = bs.SITE_URL + bs.SHARED_VENDOR
    now, _ = bs.upgrade_viewer(PILOT, three_base=three)
    out = now.replace(bs.CREDIT, bs.OLD_CREDIT).replace(bs.GZ_OFF, bs.GZ_ON)     # a published v9 viewer
    fixed, st = bs.upgrade_viewer(out, three_base=three)
    assert st == "upgraded" and "GRAD company" not in fixed and fixed.count(bs.CREDIT) >= 2
    assert bs.upgrade_viewer(fixed, three_base=three) == (fixed, "current")
    import io, repack_viewers

    class S3:
        def __init__(self, h): self.h, self.put = h, None
        def get_object(self, **k): return {"Body": io.BytesIO(self.h.encode())}
        def put_object(self, **k): self.put = k["Body"].decode()
    e = {"fips5": "01131", "dir": "x"}
    s3 = S3(out)
    assert repack_viewers.one(s3, "b", e, False)[1] == "repacked" and s3.put == fixed
    assert repack_viewers.one(S3(fixed), "b", e, False)[1] == "current"


def test_old_title_is_swapped_in_a_current_viewer_and_repack_no_longer_skips_it():
    # D-223: the script reads county, state and FIPS code from the title, so only the ending changes
    import io, re, repack_viewers
    three = bs.SITE_URL + bs.SHARED_VENDOR
    now = bs.upgrade_viewer(PILOT, three_base=three)[0].replace(bs.GZ_OFF, bs.GZ_ON)
    title = lambda h: re.search(r"<title>(.*?)</title>", h)[1]
    assert re.fullmatch(r"RuralSim — .+ [A-Z]{2} \(\d{5}\) 3D map", title(now)) and "v0.1" not in TPL
    for kind in ("pilot", "county"):
        out = now.replace(" 3D map</title>", f" {kind} twin v0.1</title>")          # published before D-223
        assert out != now and bs.upgrade_viewer(out, three_base=three) == (now, "upgraded")

        class S3:
            put = None
            def __init__(self, h): self.h = h
            def get_object(self, **k): return {"Body": io.BytesIO(self.h.encode())}
            def put_object(self, **k): self.put = k["Body"].decode()
        s3 = S3(out)
        assert repack_viewers.one(s3, "b", {"fips5": "01131", "dir": "x"}, False)[1] == "repacked" and s3.put == now
        assert repack_viewers.one(S3(now), "b", {"fips5": "01131", "dir": "x"}, False)[1] == "current"


def test_repack_moves_a_map_from_the_old_address_to_the_new_one():
    # D-227: 3,144 published maps name www.ruralsim.io; the next repack moves them without a version bump
    import repack_viewers
    three = bs.SITE_URL + bs.SHARED_VENDOR
    now = bs.upgrade_viewer(bs.brand_viewer_html(PILOT, home=bs.SITE_URL + "/"), three_base=three)[0].replace(bs.GZ_OFF, bs.GZ_ON)
    old = now.replace(bs.SITE_URL, bs.OLD_SITE_URL)
    assert old != now and bs.upgrade_viewer(old, three_base=three) == (now, "upgraded")
    assert bs.upgrade_viewer(now, three_base=three) == (now, "current")


def test_old_address_forwards_everything_but_the_shared_viewer_code():
    # Published maps on data.ruralsim.io import modules from www.ruralsim.io/vendor/. A redirect carries no CORS
    # header, so forwarding that folder would blank every county map (D-227).
    import json, re
    rules = json.loads((bs.ROOT / "vercel.json").read_text())["redirects"]
    old = [r for r in rules if any(h["type"] == "host" and re.fullmatch(h["value"], "www.ruralsim.io") for h in r["has"])]
    assert len(old) == 1 and old[0]["destination"] == bs.SITE_URL + "/:path*"
    pat = re.fullmatch(r"/:path\((.*)\)", old[0]["source"])[1]
    for path in ("", "screen", "worlds/01131_wilcox_al/viewer/", "vendors", "sitemap.xml"):
        assert re.fullmatch(pat, path), path
    for path in ("vendor/three-r160/three.module.js", "vendor/viewer-v10/places.js", "_vercel/insights/script.js"):
        assert not re.fullmatch(pat, path), path


def test_camera_reaches_the_opening_distance():
    # D-215: North Slope opens 765 km up and Los Angeles 475 km on a phone; the camera stopped drawing at 400 km
    assert "controls.maxDistance = FIT.r * 4; camera.far = Math.max(400000, FIT.r * 8);" in TPL


def test_repack_moves_published_v9_to_v13_viewers_to_the_current_one():
    import io, repack_viewers
    three = bs.SITE_URL + bs.SHARED_VENDOR
    now = bs.upgrade_viewer(PILOT, three_base=three)[0].replace(bs.GZ_OFF, bs.GZ_ON)

    class S3:
        def __init__(self, h): self.h, self.put = h, None
        def get_object(self, **k): return {"Body": io.BytesIO(self.h.encode())}
        def put_object(self, **k): self.put = k["Body"].decode()
    e = {"fips5": "02050", "dir": "x"}
    for old in (bs.VIEWER_V9, bs.VIEWER_V10, bs.VIEWER_V11, bs.VIEWER_V12, bs.VIEWER_V13, bs.VIEWER_V14):
        s3 = S3(now.replace(bs.VIEWER_CURRENT, old))
        assert repack_viewers.one(s3, "b", e, False)[1] == "repacked" and s3.put == now
    assert repack_viewers.one(S3(now), "b", e, False)[1] == "current"


def test_terrain_over_the_limit_is_thinned_as_it_downloads():
    # D-217, D-220: Bethel AK's 28.7 million terrain points crashed an iPhone. Every k-th row and column is
    # picked out of the stream, whatever the chunk sizes, and a short download is an error, not a wrong map
    import json, shutil, subprocess
    assert "const MAX_POINTS = LOW_MEM && !FULL ? 2e6 : 2e7;" in TPL
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    fn = TPL[TPL.index("async function fetchTerrain("):TPL.index("const fetchImg = ")]
    js = """const MAX_POINTS = 1000, ok = r => r; let file, step;
      const fetchB = async () => file.buffer;
      const getData = async () => new Response(new ReadableStream({start(c){ const b = new Uint8Array(file.buffer);
        for (let i = 0; i < b.length; i += step) c.enqueue(b.slice(i, i + step)); c.close(); }}));
      """ + fn + """
      const run = async (R, C, s, cut = 0) => { step = s;
        file = Float32Array.from({length: R * C - cut}, (_, i) => Math.floor(i / C) * 1000 + i % C);
        const tm = {utm: 'z', shape: [R, C], enu_x: Array.from({length: C}, (_, i) => i * 90), enu_y: Array.from({length: R}, (_, i) => -i * 180)};
        const o = await fetchTerrain(tm, 'x'), g = new Float32Array(o.buf), [h, w] = o.tm.shape, k = Math.round(o.tm.enu_x[1] / 90);
        return [h, w, k, o.tm.enu_y[1], o.tm.utm, g.length === h * w && g.every((v, i) => v === Math.floor(i / w) * k * 1000 + i % w * k)]; };
      (async () => console.log(JSON.stringify([await run(61, 100, 7), await run(61, 100, 1), await run(60, 100, 1e6), await run(4, 5, 3),
        await run(61, 100, 64, 9).catch(e => e.message)])))()"""
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out[0] == out[1] == [21, 34, 3, -540, "z", True] and out[2] == [20, 34, 3, -540, "z", True]
    assert out[3] == [4, 5, 1, -180, "z", True]                               # under the limit: untouched
    assert out[4] == "terrain grid is 24364 bytes, not 24400"


def test_v10_phone_holds_back_rivers_and_lakes_and_opens_below_the_controls():
    assert "fetchHeavy('hydrology', 'hydrology.json')" in TPL and "fetchHeavy('waterbodies', 'waterbodies.json', fetchOptJ)" in TPL
    for k in ("hydrology", "waterbodies"):
        assert f"BUILDERS.{k}(T, " in TPL and f"\n  {k}: (T, " in TPL
    css = (REPO / "site" / bs.VIEWER_VENDOR.strip("/") / "places.js").read_text()
    assert "right:64px;top:142px" in css and "#rs-views button{height:30px" in css and "{top: 180," in TPL   # 142 + 30 < 180
    assert "if (FIT.c) controls.target.copy(FIT.c); setView(0, 0, FIT.r);" in TPL      # reset brings a moved map back
    assert "controls.touches.ONE = top ? THREE.TOUCH.PAN : THREE.TOUCH.ROTATE;" in TPL


def test_v11_terrain_outside_the_measured_area_is_smooth_and_measured_points_are_untouched():
    # D-221: the build stretched the last measured heights outward, which drew as streaks
    import json, shutil, subprocess
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    js = TPL[TPL.index("function smoothFill("):TPL.index("const fetchImg = ")] + """
      const w = 64, h = 50, z = new Float32Array(w * h), known = new Uint8Array(w * h);
      for (let r = 0; r < h; r++) for (let c = 0; c < w; c++){ const i = r * w + c;
        z[i] = c % 2 ? 900 : 100; known[i] = r < 20 ? 1 : 0; }                    // ridges, streaked down past row 20
      const was = z.slice(), missing = smoothFill(z, w, h, known);
      let kept = true, rough = 0, lo = 1e9, hi = -1e9;
      for (let i = 0; i < z.length; i++) if (known[i]) kept &&= z[i] === was[i];
        else { lo = Math.min(lo, z[i]); hi = Math.max(hi, z[i]); if (i % w) rough = Math.max(rough, Math.abs(z[i] - z[i - 1])); }
      const none = new Float32Array([1, 2, 3, 4]); smoothFill(none, 2, 2, new Uint8Array(4));
      console.log(JSON.stringify([missing, kept, rough, lo, hi, [...none]]))"""
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out[0] == 64 * 30 and out[1] and out[2] < 1 and 100 <= out[3] <= out[4] <= 900
    assert out[5] == [1, 2, 3, 4]                                                      # nothing measured: left as is


def test_v12_terrain_is_drawn_where_it_belongs():
    # D-222: the file's rows are parallels of latitude, which curve on the map. Heights here are the point's own
    # latitude and longitude, so any height read off the straightened grid says where it really came from.
    import json, shutil, subprocess
    pyproj = pytest.importorskip("pyproj")
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    lon0, lat0, utm, W, H = -160.2, 60.85, "EPSG:32604", 240, 150            # Bethel AK's frame, far from its meridian
    fwd = pyproj.Transformer.from_crs(4326, utm, always_xy=True)
    ox, oy = fwd.transform(lon0, lat0)
    lons, lats = [-166 + 13 * c / (W - 1) for c in range(W)], [62.5 - 4 * r / (H - 1) for r in range(H)]
    tm = {"utm": utm, "enu_origin_deg": [lon0, lat0], "shape": [H, W],
          "enu_x": [round(fwd.transform(v, lat0)[0] - ox, 1) for v in lons], "enu_y": [round(fwd.transform(lon0, v)[1] - oy, 1) for v in lats]}
    x, y = fwd.transform(-153.2, 62.45)                                       # a corner the curve carries past the file's box
    ring = [[-1000, -1000], [1000, -1000], [x - ox, y - oy]]
    js = TPL[TPL.index("const utmToDeg"):TPL.index("const fetchImg = ")] + f"""
      const tm = {json.dumps(tm)}, lons = {json.dumps(lons)}, lats = {json.dumps(lats)}, b = {{county: {json.dumps(ring)}}};
      const of = f => straighten(tm, Float32Array.from({{length: tm.shape[0] * tm.shape[1]}}, (_, i) => f(i / lons.length | 0, i % lons.length)), b);
      const A = of((r, c) => lons[c]), B = of((r, c) => lats[r]), w = A.tm.shape[1], out = [];
      for (let i = 0; i < A.grid.length; i += 97) if (A.inside[i]) out.push([A.tm.enu_x[i % w], A.tm.enu_y[i / w | 0], A.grid[i], B.grid[i]]);
      const flat = straighten({{...tm, utm: 'x'}}, new Float32Array([7]), b);
      console.log(JSON.stringify([out, A.tm.shape, A.tm.enu_y[0], flat.grid[0], Math.min(...A.inside)]))"""
    pts, shape, top, flat, least = json.loads(subprocess.run(["node", "-"], input=js, capture_output=True, text=True, check=True).stdout)
    assert len(pts) > 200 and least == 0 and flat == 7                        # ground the file lacks is marked; no known zone: as is
    assert shape[0] > H and top >= y - oy                                     # the box grows to hold the whole county
    for ex, ey, lon, lat in pts:
        if not (lons[1] < lon < lons[-2] and lats[-2] < lat < lats[1]):
            continue                                                          # clamped at the file's edge
        px, py = fwd.transform(lon, lat)
        assert abs(px - ox - ex) < 60 and abs(py - oy - ey) < 60              # cells are 2,900 by 3,000 m


def test_v11_a_pinch_never_zooms_the_page():
    # D-221: a finger on a place name zoomed the whole page, and the full-screen map left no way back
    assert "#rs-app,#rs-app *{touch-action:pan-x pan-y}" in TPL
    assert "@media (pointer:coarse){#rs-map .rs-lb{pointer-events:none}}" in TPL and "__RURALSIM_PLACES?.select(named)" in TPL


def test_v7_five_views_change_presets_not_facts():
    # D-070 step 2: five views, carried in the link; a view picks layers, label order and card order only
    mod = (REPO / "site" / bs.VIEWER_VENDOR.strip("/") / "places.js").read_text()
    for k, label in (("everyone", "Everyone"), ("leaders", "County leaders"), ("utilities", "Utilities"),
                     ("health", "Hospitals & EMS"), ("residents", "Residents")):
        assert f"{k}:" in mod and f"label:'{label}'" in mod
    assert "hashSet('view'" in mod and "hashGet('view')" in mod and "hashSet('place'" in mod
    assert "What public data does not show" in mod and "never takes an address" in mod


def test_v8_civic_layers_load_on_demand_and_hide_small_hexagons():
    # D-073 (D-070 step 3): areas.json is fetched only when a layer or card needs it, so the opening
    # page weighs the same; hexagons under five fiber locations are never drawn; every new layer
    # names its federal source
    i, j = bs._script_block(TPL)
    assert "terrainReady, fetchOptJ})" in TPL[i:j]
    mod = (REPO / "site" / bs.VIEWER_VENDOR.strip("/") / "places.js").read_text()
    assert "fetchOptJ('areas.json')" in mod and "arP ??=" in mod
    assert "off:['town_limits','territories','fiber']" in mod          # Everyone opens without them
    assert "fewer than 5 locations are counted in totals but never drawn" in mod
    for src in ("U.S. Census Bureau", "HIFLD", "USGS National Structures Dataset", "FCC National Broadband Map"):
        assert src in mod, src
    assert "local z = +north" in mod                                   # overlays sit in the mirrored world (D-069)
    for field in ("address", "phone", "email", "owner", "parcel"):
        assert f".{field}" not in mod, field


def test_v9_town_detail_loads_only_when_zoomed_in():
    """D-074: detail.json and detail.js are fetched only after the map is zoomed in close; the
    squares are drawn over the county mesh and every overlay is re-draped onto them."""
    tpl = (REPO / "tools" / "viewer_template.html").read_text()
    assert "const DETAIL_JS = './vendor/detail.js';" in tpl
    i = tpl.index("const startDetail")
    assert "spherical().radius > Math.min(15000, 0.6 * FIT.r)" in tpl[i:i + 400] and "fetchOptJ('detail.json')" in tpl[i:i + 800]
    assert "P.detail" not in tpl and "fetchOptJ('detail.json')" not in tpl[:i]   # nothing on open
    mod = (REPO / "site" / bs.VIEWER_VENDOR.strip("/") / "detail.js").read_text()
    assert "export function mountDetail" in mod and "T.fineH" in mod and "function redrape" in mod
    code = "\n".join(ln for ln in mod.splitlines() if not ln.lstrip().startswith("//")).lower()
    for word in ("addr", "street", "owner", "phone"):          # outlines carry height and class only
        assert word not in code
    for old in ("viewer-v7", "viewer-v8"):                     # live v8 to v13 viewers still use them
        assert (REPO / "site" / "vendor" / old / "places.js").exists()


def test_hawaiian_home_lands_are_not_called_tribal():
    # D-224: Census files them with tribal areas; the five Hawaii maps name them for what they are
    assert "const HHL = COUNTY.st === 'HI';" in TPL
    assert "HHL ? 'County and Hawaiian Home Land boundaries' : 'County and tribal boundaries'" in TPL
    assert "${HHL ? 'Hawaiian Home Lands' : 'tribal areas'}" in TPL


def test_v15_logo_loads_from_the_site_and_no_blueprint_colour_is_left():
    # D-226, D-230: published viewers live on data.ruralsim.io, so the logo's address must follow HOME
    assert "${esc(HOME.replace(/\\/?$/, '/'))}brand/ruralsim-wordmark.svg" in TPL
    i, j = bs._script_block(TPL)
    mods = [(REPO / "site" / bs.VIEWER_VENDOR.strip("/") / f).read_text() for f in ("places.js", "detail.js")]
    for text in (TPL[i:j], *mods):
        for old in ("#143d8f", "#0f3176", "#10337a", "#1f4a9d", "#4a6db8", "#bccaea", "#a3ccff", "#f2c230", "0x143d8f", "0x0f3176"):
            assert old not in text, old
