#!/usr/bin/env python3
"""Build the public RuralSim website into public/ (static; Vercel serves it as-is).

    python3 tools/build_site.py

Standard library only, so the Vercel build image needs no installs. Inputs are the
committed outputs of the simulation pipeline: worlds/*/viewer + viewer_data + renders,
experiments/ledger (latest 20-seed run per card), national/, pilots/. Political columns
in pilots/ are never read into the site (D-007).
"""
from __future__ import annotations

import base64, csv, glob, hashlib, json, math, os, re, shutil, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = ROOT / "public"

ARCHETYPE = {
    "great_plains_farming": "Great Plains farming",
    "appalachian_persistent_poverty": "Appalachian persistent poverty",
    "black_belt_persistent_poverty": "Black Belt persistent poverty",
    "mountain_west_recreation": "Mountain West recreation",
    "tribal_lands": "Tribal lands",
}

# Pre-stated success criteria, transcribed from experiments/seed_experiments.yaml.
# value(primary) -> the number compared with the threshold, per seed.
CARDS = {
    "EXP-0001": dict(label="Change in 90th-percentile ambulance response time", unit="%",
                     value=lambda p: p.get("change_pct"), op="<=", threshold=-15),
    "EXP-0002": dict(label="Change in mean travel time to primary care", unit="%",
                     value=lambda p: p.get("change_pct"), op="<=", threshold=-30),
    "EXP-0003": dict(label="Change in hospital-feeder outage hours per year", unit="%",
                     value=lambda p: p.get("change_pct"), op="<=", threshold=-50),
    "EXP-0004": dict(label="Unserved households covered at 100/20 Mbps", unit="%",
                     value=lambda p: 100 * p["share_unserved_covered"], op=">=", threshold=95),
    "EXP-0005": dict(label="Field-robot missions completed", unit="%",
                     value=lambda p: p.get("mission_completion_rate"), op=">=", threshold=90),
    "EXP-0006": dict(label="Households reachable within 30 minutes by drone", unit="%",
                     value=lambda p: 100 * p["drone_intervention"], op=">=", threshold=80,
                     baseline=lambda p: 100 * p["road_baseline"], baseline_label="by road today",
                     premise_under=40),   # the hypothesis: "against a road baseline of under 40 percent" (D-218)
    "EXP-0007": dict(label="Electricity rate change for the lowest-income fifth", unit="%",
                     value=lambda p: p.get("lowest_quintile_rate_change_pct_with_onsite"), op="<=", threshold=2),
    "EXP-0008": dict(label="Winters with all 72 outage hours served", unit="%",
                     value=lambda p: 100 * p["share_served"], op=">=", threshold=95),
    "EXP-0009": dict(label="Clinic AI availability during internet outages", unit="%",
                     value=lambda p: p.get("availability_during_outages_pct"), op=">=", threshold=99),
    "EXP-0010": dict(label="Conditional statement only", unit="", value=None, op=None, threshold=None),
}

CONSTRAINT_NAMES = {
    "no_loss_of_essential_service": "No household loses an essential service",
    "protect_lowest_income_quintile": "Lowest-income fifth is not made worse off",
    "water_within_recharge": "Water use stays within recharge",
    "no_displacement": "No one is displaced",
    "worst_off_decile_must_gain": "Worst-off tenth of households is not made worse off",
    "worst_off_decile_not_worse_off": "Worst-off tenth of households is not made worse off",  # D-105 rename
    "political_variables_excluded": "Political variables excluded",
}


def pct(vals, q):
    s = sorted(vals)
    k = (len(s) - 1) * q / 100
    f, c = math.floor(k), math.ceil(k)
    return s[f] if f == c else s[f] + (s[c] - s[f]) * (k - f)


def mean(xs):
    return sum(xs) / len(xs)


# ---- viewer data slimming (site copy only; repo data is untouched) ----
# Lines are draped on the terrain by sampling height at each vertex, so points are only
# dropped when they sit within EPS metres of the simplified line AND no resulting segment
# exceeds LMAX metres (keeps the drape following the ~130 m terrain grid). Coordinates are
# rounded to whole metres: <= 0.5 m error, invisible at county scale.
SLIM_EPS, SLIM_LMAX = 2.0, 150.0
LINE_FILES = ("roads.json", "hydrology.json", "rail.json", "power_lines.json")


def simplify_line(pts):
    n = len(pts)
    if n < 3:
        return pts
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        ax, ay = pts[a][0], pts[a][1]
        dx, dy = pts[b][0] - ax, pts[b][1] - ay
        seg = math.hypot(dx, dy)
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i][0] - ax, pts[i][1] - ay
            d = abs(dx * py - dy * px) / seg if seg > 0 else math.hypot(px, py)
            if d > best:
                best, bi = d, i
        if best > SLIM_EPS or seg > SLIM_LMAX:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]


def slim_viewer_data(vd):
    """Rewrite line and building files in a copied viewer_data dir. Returns (before, after) bytes."""
    before = after = 0
    for f in sorted(vd.iterdir()):
        if f.suffix != ".json":
            continue
        raw = f.read_bytes()
        before += len(raw)
        if f.name in LINE_FILES:
            d = json.loads(raw)
            for e in d:
                e["pts"] = [[round(p[0]), round(p[1])] + [round(v, 1) for v in p[2:]]
                            for p in simplify_line(e["pts"])]
            raw = json.dumps(d, separators=(",", ":")).encode()
        elif f.name == "buildings.json":
            d = json.loads(raw)
            for e in d:
                e["c"] = [round(v) for v in e["c"]]
            raw = json.dumps(d, separators=(",", ":")).encode()
        f.write_bytes(raw)
        after += len(raw)
    return before, after


# Gzipped viewer data (D-055). R2's r2.dev URL serves files uncompressed: Cook IL's viewer
# downloaded 219 MB of JSON, Maricopa AZ 235 MB. Each viewer_data file is also published
# gzipped as <name>.gz (application/gzip, no Content-Encoding, so nothing decompresses it on
# the way) and the viewer inflates it with the browser's DecompressionStream. Browsers
# without DecompressionStream fall back to the plain file, which stays published.
FETCH_PLAIN = "const fetchJ = async f => (await fetch(DATA + f)).json();"
FETCH_GZ = ("const getData = async f => { if (typeof DecompressionStream !== 'function') return fetch(DATA + f); "
            "const r = await fetch(DATA + f + '.gz'); if (!r.ok) return fetch(DATA + f); "
            "return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))); };\n"
            "const fetchJ = async f => (await getData(f)).json();")
TERRAIN_PLAIN = "await (await fetch(DATA + 'terrain_grid.f32')).arrayBuffer()"
TERRAIN_GZ = "await (await getData('terrain_grid.f32')).arrayBuffer()"
GZ_SUFFIXES = (".json", ".f32")


def _write_gz(vd) -> list:
    import gzip
    out = []
    for f in sorted(vd.iterdir()):
        if f.suffix in GZ_SUFFIXES:
            g = f.with_name(f.name + ".gz")
            g.write_bytes(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
            out.append(g)
    return out


def gzip_viewer(html: str, vd) -> tuple[str, list]:
    """Write <file>.gz beside each viewer_data file and point the viewer at them.
    Returns (html, [gz paths]); html unchanged and no files written when the viewer
    already reads .gz files or is not a template RuralSim knows."""
    if GZ_OFF in html:                          # v2 template (D-500): one flag
        return html.replace(GZ_OFF, GZ_ON, 1), _write_gz(vd)
    if GZ_ON in html or "DecompressionStream" in html:
        return html, []
    if FETCH_PLAIN not in html or TERRAIN_PLAIN not in html:
        return html, []
    return html.replace(FETCH_PLAIN, FETCH_GZ, 1).replace(TERRAIN_PLAIN, TERRAIN_GZ, 1), _write_gz(vd)


# Progressive viewer and shared three.js (D-500 fixes 2 and 3). Every county viewer carries the
# same importmap + module script; only the head and HUD differ by county. A viewer built from an
# older template is upgraded by swapping that block for the current template's, keeping its
# gzip state. three.js and OrbitControls then load from one versioned copy on SITE_URL
# (site/vendor/three-r<rev>/), served compressed and cached across counties, instead of a
# 1.27 MB uncompressed copy per county on R2.
VIEWER_V2 = "RURALSIM_VIEWER v2"
VIEWER_V3 = "RURALSIM_VIEWER v3"        # D-068: land-cover terrain and lake polygons
VIEWER_V4 = "RURALSIM_VIEWER v4"        # D-069: north-up map, new page chrome built by the script
VIEWER_V5 = "RURALSIM_VIEWER v5"        # D-070: names you can click, cards, search, place links
VIEWER_V6 = "RURALSIM_VIEWER v6"        # D-071: phones hold back layers too big for their memory
VIEWER_V7 = "RURALSIM_VIEWER v7"        # D-070 step 2: five stakeholder views, #view= in the link
VIEWER_V8 = "RURALSIM_VIEWER v8"        # D-073 (D-070 step 3): Census towns, utility areas, EMS, fiber by hex
VIEWER_V9 = "RURALSIM_VIEWER v9"        # D-074 (D-070 step 4): town detail, 10 m terrain, 30 m cover, outlines
VIEWER_V10 = "RURALSIM_VIEWER v10"      # D-220: large counties open on a phone; phone layout
VIEWER_V11 = "RURALSIM_VIEWER v11"      # D-221: no terrain streaks outside the county; a pinch never zooms the page
VIEWER_V12 = "RURALSIM_VIEWER v12"      # D-222: terrain drawn in its true position
VIEWER_V13 = "RURALSIM_VIEWER v13"      # D-224: Hawaiian Home Lands are not called tribal areas
VIEWER_V14 = "RURALSIM_VIEWER v14"      # D-226: blueprint colours
VIEWER_CURRENT = "RURALSIM_VIEWER v15"  # D-230: paper page, land in natural colours
GZ_OFF, GZ_ON = "const USE_GZ = false;", "const USE_GZ = true;"
THREE_REV = "160"
SHARED_VENDOR = f"/vendor/three-r{THREE_REV}/"
# D-070: the click-a-name code is one shared module beside three.js, versioned with the viewer
# (vendor files are cached as immutable, so a change to it ships in a new folder).
VIEWER_VENDOR = "/vendor/viewer-v10/"    # v15 (D-230): places.js + detail.js for the paper page; v14 viewers use viewer-v9, v9 to v13 viewer-v8
# Public text names no parent company: there is none (D-422), and no LLC until Texas accepts the filing (Q6, Dec 15 2026). v4 to v9 viewers
# went out with the old credit; it is swapped in place, without a version bump, so no back-fill treats them as out of date.
OLD_CREDIT = "RuralSim · A GRAD company"
CREDIT = "RuralSim is a free, open-source county simulation."
# D-223: page titles ended "county twin v0.1" long after the viewer had moved on. Swapped in place like the credit.
# The viewer script reads the county, state and FIPS code from the title, so that part must not change.
OLD_TITLE = re.compile(r"(<title>RuralSim — [^<]*\(\d{5}\)) (?:pilot|county) twin v0\.1</title>")
_BLOCK_START = '<script type="importmap">'


def _script_block(html: str) -> tuple[int, int] | None:
    """(start, end) of the importmap + module script block, or None if not a RuralSim viewer."""
    i = html.find(_BLOCK_START)
    j = html.rfind("</script>")
    if i < 0 or j < i:
        return None
    return i, j + len("</script>")


def upgrade_viewer(html: str, three_base: str | None = None) -> tuple[str, str]:
    """(html, status). Status: 'upgraded' (old script swapped for v2), 'current' (already v2,
    vendor base applied if asked) or 'unrecognised' (left as is). `three_base` is where
    three.module.js and OrbitControls.js load from: SHARED_VENDOR on this site, or
    SITE_URL + SHARED_VENDOR for viewers served from R2. None keeps ./vendor/. places.js (D-070)
    follows to VIEWER_VENDOR on the same site."""
    span = _script_block(html)
    if span is None:
        return html, "unrecognised"
    block = html[span[0]:span[1]]
    status = "current"
    if VIEWER_CURRENT not in block:
        if any(v in block for v in (VIEWER_V2, VIEWER_V3, VIEWER_V4, VIEWER_V5, VIEWER_V6, VIEWER_V7, VIEWER_V8, VIEWER_V9, VIEWER_V10, VIEWER_V11, VIEWER_V12, VIEWER_V13, VIEWER_V14)):   # v2 (D-500) to v4: the one flag says whether it reads .gz
            gz = GZ_ON in block
        # v1 viewers: generic script that reads ../viewer_data/ and sets __RURALSIM_READY
        elif "const DATA = '../viewer_data/';" not in block or "__RURALSIM_READY" not in block:
            return html, "unrecognised"
        else:
            gz = "DecompressionStream" in block  # it was repacked for .gz files (D-055)
        tpl = (ROOT / "tools" / "viewer_template.html").read_text()
        t0, t1 = _script_block(tpl)
        new = tpl[t0:t1]
        if gz:
            new = new.replace(GZ_OFF, GZ_ON, 1)
        block, status = new, "upgraded"
    head, retitled = OLD_TITLE.subn(r"\1 3D map</title>", html[:span[0]], count=1)
    if retitled:
        status = "upgraded"
    if OLD_CREDIT in block:
        block, status = block.replace(OLD_CREDIT, CREDIT), "upgraded"
    if three_base and three_base.startswith(SITE_URL) and OLD_SITE_URL + "/" in head + block:   # D-227: map on the old address
        head, block = (x.replace(OLD_SITE_URL + "/", SITE_URL + "/") for x in (head, block))
        status = "upgraded"
    if three_base:
        base = three_base if three_base.endswith("/") else three_base + "/"
        block = (block.replace('"./vendor/three.module.js"', f'"{base}three.module.js"')
                      .replace("'./vendor/OrbitControls.js'", f"'{base}OrbitControls.js'"))
        if base.endswith(SHARED_VENDOR):           # same site, its viewer folder (D-070)
            for mod in ("places.js", "detail.js"):
                block = block.replace(f"'./vendor/{mod}'", f"'{base[:-len(SHARED_VENDOR)]}{VIEWER_VENDOR}{mod}'")
    return head + block + html[span[1]:], status


SITE_URL = "https://www.ruralsim.com"
# D-227: the site's address until 2026-12-30. Published maps load /vendor/ from it, so vercel.json sends every
# path there to SITE_URL except /vendor/. upgrade_viewer moves a map to SITE_URL whenever it is next repacked.
OLD_SITE_URL = "https://www.ruralsim.io"

# Vercel Web Analytics for plain HTML (vercel.com/docs/analytics/quickstart). The script is served by
# Vercel at this same-origin path, so it goes only on pages served from this site, never on R2 viewers.
ANALYTICS = ('<script>window.va = window.va || function () { (window.vaq = window.vaq || []).push(arguments); };</script>\n'
             '<script defer src="/_vercel/insights/script.js"></script>\n')
OG_IMAGE = f"{SITE_URL}/img/og-card.png"  # 1200x630: the wordmark over the reel's first frame, no claims


def _attr(s):
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def head_tags(html, path):
    """Canonical, Open Graph and Twitter card tags plus the analytics script, built from the page's own
    <title> and meta description so the copy lives in one place. `path` is the clean URL path ("/", "/national")."""
    title = re.search(r"<title>(.*?)</title>", html, re.S)
    desc = re.search(r'<meta name="description" content="([^"]*)"', html)
    title = title.group(1).strip() if title else "RuralSim"
    url = SITE_URL + path
    tags = [f'<link rel="canonical" href="{url}">',
            '<meta property="og:site_name" content="RuralSim">',
            '<meta property="og:type" content="website">',
            f'<meta property="og:url" content="{url}">',
            f'<meta property="og:title" content="{_attr(title)}">',
            f'<meta property="og:image" content="{OG_IMAGE}">',
            '<meta property="og:image:width" content="1200">',
            '<meta property="og:image:height" content="630">',
            '<meta property="og:image:alt" content="ruralsim wordmark">',
            '<meta name="twitter:card" content="summary_large_image">',
            '<meta name="twitter:site" content="@ruralsimio">',
            f'<meta name="twitter:title" content="{_attr(title)}">',
            f'<meta name="twitter:image" content="{OG_IMAGE}">']
    if desc:
        tags[5:5] = [f'<meta property="og:description" content="{desc.group(1)}">']
        tags.append(f'<meta name="twitter:description" content="{desc.group(1)}">')
    return html.replace("</head>", "\n".join(tags) + "\n" + ANALYTICS + "</head>", 1)


def script_policy(html):
    """D-231: name the scripts this page may run, so an injected one does not. Files come from this site only; each
    inline script (import maps included) is allowed by its hash. The page's other rules are headers in vercel.json."""
    inline = {body for attrs, body in re.findall(r"<script\b([^>]*)>(.*?)</script>", html, re.S)
              if "src=" not in attrs and "ld+json" not in attrs}
    hashes = sorted("'sha256-" + base64.b64encode(hashlib.sha256(b.encode()).digest()).decode() + "'" for b in inline)
    tag = f'<meta http-equiv="Content-Security-Policy" content="{" ".join(["script-src", "'self'", SITE_URL, *hashes])}">'
    return re.sub(r'(<meta charset="?utf-8"?\s*/?>)', lambda m: m[1] + "\n" + tag, html, count=1, flags=re.I)


def _on_our_domain(url):
    """True for https URLs on ruralsim.com, ruralsim.io or a subdomain of either (www, data). Google accepts them
    in this sitemap while Search Console holds the domain as a verified property. r2.dev and any other host are never listed: nothing verifies them as ours."""
    host = urllib.parse.urlsplit(url).hostname or ""
    return url.startswith("https://") and any(host == d or host.endswith("." + d) for d in ("ruralsim.com", "ruralsim.io"))


def county_sitemap_entries(counties, base, skip):
    """(viewer URL, lastmod) for every published county whose viewer is on our domain; `skip` holds the
    pilots' FIPS, which are listed from this site instead. lastmod is the snapshot's publish date."""
    out = []
    for c in sorted(counties, key=lambda c: c["fips5"]):
        url = _viewer_url(base, c)
        if c["fips5"] in skip or not _on_our_domain(url):
            continue
        out.append((url, (c.get("published_utc") or "")[:10] or None))
    return out


def write_robots_and_sitemap(entries):
    """robots.txt (allow all, name the sitemap) and sitemap.xml. `entries` are (absolute URL, lastmod or None)."""
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n")
    urls = "".join(f"  <url><loc>{_attr(u)}</loc>" + (f"<lastmod>{d}</lastmod>" if d else "") + "</url>\n"
                   for u, d in entries)
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                     '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     f"{urls}</urlset>\n")


def brand_viewer_html(html, home="/", overture=False):
    """Site chrome for a county viewer: link home, favicons, OSM credit, disclosure lines. `home` is "/" for
    viewers served by this site and the full site URL for viewers served from R2 (D-031)."""
    back = (f'<a href="{home}" id="sitehome" style="position:fixed;z-index:10;left:12px;bottom:12px;'
            'font:500 13px/1 \'Public Sans\',system-ui,sans-serif;color:#12181d;background:#d9a441;'
            'padding:9px 12px;border-radius:6px;text-decoration:none">All counties</a>')
    ico = "" if home == "/" else home.rstrip("/")
    html = html.replace("<body>", "<body>\n" + back, 1)
    html = html.replace("</head>", f'<link rel="icon" href="{ico}/favicon.svg" type="image/svg+xml">\n'
                        f'<link rel="icon" href="{ico}/favicon-32.png" type="image/png" sizes="32x32">\n'
                        f'<link rel="apple-touch-icon" href="{ico}/apple-touch-icon.png">\n</head>', 1)
    # the build-time note box sits bottom-left; nudge it above the link
    html = html.replace("#note { position:fixed; left:12px; bottom:12px;",
                        "#note { position:fixed; left:12px; bottom:56px;", 1)
    osm = ('<a href="https://www.openstreetmap.org/copyright" id="osmcredit" style="position:fixed;z-index:10;'
           'right:12px;bottom:10px;font:12px/1.3 \'Public Sans\',system-ui,sans-serif;color:#9aa4ad;'
           'text-decoration:none">Map data © OpenStreetMap contributors'
           + (', Overture Maps Foundation' if overture else '') + '</a>')
    html = html.replace("<body>", "<body>\n" + osm, 1)
    disc = ('<div id="disclose" style="position:fixed;z-index:10;right:12px;bottom:28px;max-width:44ch;'
            'text-align:right;font:12px/1.35 \'Public Sans\',system-ui,sans-serif;color:#c3cbd2">'
            "RuralSim is a free, open-source county simulation. "
            "Simulated, screening-grade results with assumed parameters. Decision support, not a finding.</div>")
    return html.replace("<body>", "<body>\n" + disc, 1)


def evidence_link(html, fips):
    """Link a pilot's 3D view to its evidence and hospital views (D-214). The viewer script builds its own page, so the
    link is added once that exists: in the top bar, and in the layers note, which is the one phones show."""
    js = ("<script>(function(){var u='/evidence?c=%s',go=function(){var b=document.querySelector('#rs-bar a'),n=document.querySelector('#rs-panel .pnote');"
          "if(!b||!n)return false;b.insertAdjacentHTML('afterend','<a href=\"'+u+'\">Evidence</a><a href=\"'+u+'&v=hospital\">If the hospital cut a service</a>');"
          "n.insertAdjacentHTML('beforeend',' <a href=\"'+u+'\">Sources and tests behind this county</a>');return true};"
          "if(!go()){var o=new MutationObserver(function(){if(go())o.disconnect()});o.observe(document.body,{childList:true})}})()</script>") % fips
    return html.replace("</body>", js + "\n</body>", 1)


_REMOTE_INDEX = None


def remote_index():
    """Published counties from <RURALSIM_DATA_BASE>/worlds/index.json (D-031), fetched once
    per build: (base URL, list of county entries). Empty when the variable is unset or the
    index is unreachable, so the site still builds with the pilots alone."""
    global _REMOTE_INDEX
    if _REMOTE_INDEX is not None:
        return _REMOTE_INDEX
    base = os.environ.get("RURALSIM_DATA_BASE", "").rstrip("/")
    counties = []
    if base:
        try:
            req = urllib.request.Request(f"{base}/worlds/index.json", headers={"User-Agent": "ruralsim-site-build"})
            with urllib.request.urlopen(req, timeout=60) as r:
                counties = json.load(r).get("counties", [])
        except Exception as e:
            print(f"  remote worlds index unavailable ({e}); publishing pilots only")
    _REMOTE_INDEX = (base, counties)
    return _REMOTE_INDEX


# D-228: map pages open at data.ruralsim.com; the same bucket's data files stay on data.ruralsim.io, which run
# records and the build tools name. So only the page address moves, never RURALSIM_DATA_BASE.
DATA_HOST, MAP_HOST = "https://data.ruralsim.io", "https://data.ruralsim.com"


def _viewer_url(base, c):
    # R2 public URLs serve no index document, so a viewer link must name index.html (D-033);
    # older index entries ending in "/" are completed here
    v = c.get("viewer") or f"worlds/{c['dir']}/current/viewer/index.html"
    base = MAP_HOST if base == DATA_HOST else base
    return f"{base}/{v + 'index.html' if v.endswith('/') else v}"


def remote_worlds():
    """{fips5: viewer URL} for every county published to object storage."""
    base, counties = remote_index()
    return {c["fips5"]: _viewer_url(base, c) for c in counties}


def _summarise(checks):
    st = [c.get("status") for c in checks]
    return {"checks": len(st), "pass": st.count("PASS"), "flag": st.count("FLAG"), "fail": st.count("FAIL"),
            "issues": [{"check": c.get("check"), "status": c.get("status"), "world": c.get("world"),
                        "dataset": c.get("dataset"), "note": c.get("note")}
                       for c in checks if c.get("status") in ("FLAG", "FAIL")]}


def build_validation(dirs):
    """One row per built county for the validation dashboard (D-034): the pilots from the
    reports committed in validation/, every other county from the published index."""
    rows = []
    with open(ROOT / "pilots" / "pilot_counties.csv") as fh:
        pil = {r["fips5"]: r for r in csv.DictReader(fh)}
    for fips, name in dirs.items():
        p = ROOT / "validation" / f"{name}_validation.json"
        if not p.exists():
            continue
        r = pil.get(fips, {})
        rows.append({"fips5": fips, "name": r.get("county_name", name), "state": r.get("state_abbr", ""),
                     "kind": "pilot", "built": None, "viewer": f"/worlds/{name}/viewer/",
                     "report": f"https://github.com/khaaliswooden-max/ruralsim/blob/main/validation/{name}_validation.md",
                     **_summarise(json.loads(p.read_text()))})
    base, counties = remote_index()
    for c in counties:
        if c["fips5"] in dirs:
            continue  # pilots stay on this site
        v = dict(c.get("validation") or {})
        snap = c.get("snapshot", "")
        report = f"{base}/worlds/{c['dir']}/snapshots/{snap}/validation/{c['dir']}_validation"
        if "issues" not in v and snap:  # published before D-034: read the report once
            try:
                req = urllib.request.Request(report + ".json", headers={"User-Agent": "ruralsim-site-build"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    v = _summarise(json.load(r))
            except Exception:
                v.setdefault("issues", [])
        rows.append({"fips5": c["fips5"], "name": c.get("name", c["dir"]), "state": c.get("state", ""),
                     "kind": "published", "built": (c.get("published_utc") or "")[:10],
                     "viewer": _viewer_url(base, c), "report": report + ".md", **v})
    rows.sort(key=lambda r: r["fips5"])
    return rows


def county_dirs():
    """World dirs to publish: the pilot counties only, and only once their viewer is built.
    Other counties built with tools/build_county.py stay local until added to pilots/."""
    with open(ROOT / "pilots" / "pilot_counties.csv") as fh:
        pilots = {r["fips5"] for r in csv.DictReader(fh)}
    out = {}
    for d in sorted((ROOT / "worlds").iterdir()):
        if d.is_dir() and d.name[:5] in pilots and (d / "viewer" / "index.html").exists():
            out[d.name[:5]] = d.name
    return out


def build_pilots(dirs):
    with open(ROOT / "pilots" / "pilot_counties.csv") as fh:
        rows = {r["fips5"]: r for r in csv.DictReader(fh)}
    geo = json.load(open(ROOT / "pilots" / "pilot_county_boundaries.geojson"))
    # one shared scale: km per unit identical for every county, so sizes are comparable
    shapes = []
    for f in geo["features"]:
        fips = f["properties"]["fips5"]
        g = f["geometry"]
        rings = g["coordinates"] if g["type"] == "Polygon" else [r for poly in g["coordinates"] for r in poly]
        lat0 = float(rows[fips]["centroid_lat"])
        kx = 111.32 * math.cos(math.radians(lat0))
        pts = [[(x * kx, -y * 110.57) for x, y in ring] for ring in rings]
        xs = [p[0] for r in pts for p in r]; ys = [p[1] for r in pts for p in r]
        minx, miny = min(xs), min(ys)
        pts = [[(x - minx, y - miny) for x, y in r] for r in pts]
        w, h = max(xs) - minx, max(ys) - miny
        d = " ".join("M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in r) + " Z" for r in pts)
        shapes.append((fips, w, h, d))
    pilots = []
    for fips, w, h, d in shapes:
        r = rows[fips]
        pilots.append({
            "fips": fips, "dir": dirs[fips],
            "name": r["county_name"], "state": r["state_abbr"],
            "archetype": ARCHETYPE.get(r["archetype"], r["archetype"]),
            "selection_rule": r["selection_rule"],
            "land_area_sqmi": round(float(r["land_area_sqmi"])),
            "pop_2024": int(float(r["pop_2024_estimate"])),
            "peak_pop": int(float(r["peak_pop"])), "peak_decade": r["peak_pop_decade"],
            "pct_of_peak": round(float(r["pop_2020_pct_of_peak"])),
            "poverty_rate": float(r["poverty_rate_2023"]),
            "median_income": int(float(r["median_hh_income_2023"])),
            "hospitals": r["hospitals"],
            "width_km": round(w, 2), "height_km": round(h, 2), "path": d,
        })
    order = ["31173", "16081", "54047", "20019", "01131"]
    pilots.sort(key=lambda p: order.index(p["fips"]) if p["fips"] in order else 99)
    return pilots


def withdrawn():
    """Withdrawn cards (experiments/WITHDRAWN.json, D-421). Their ledger files stay; the site shows
    only the tombstone notice, never their results."""
    f = ROOT / "experiments" / "WITHDRAWN.json"
    return json.loads(f.read_text()) if f.exists() else {"notice": "", "withdrawn": []}


def build_experiments(pilots):
    # stdlib-only: card text fields are read from the YAML with a small regex reader
    gone = {w["card"] for w in withdrawn()["withdrawn"]}
    import_yaml_free = (ROOT / "experiments" / "seed_experiments.yaml").read_text()
    names = {p["fips"]: f'{p["name"]}, {p["state"]}' for p in pilots}
    cards = []
    for cid, spec in CARDS.items():
        if cid in gone:
            continue
        files = sorted(glob.glob(str(ROOT / "experiments" / "ledger" / cid / "*_20seeds.json")))
        if not files:
            continue
        run = json.load(open(files[-1]))
        seeds = run["seed_results"]
        block = re.search(rf"- id: {cid}\n(.*?)(?=\n- id: |\Z)", import_yaml_free, re.S).group(1)

        def field(key):
            m = re.search(rf"^\s+{key}:\s*(.+?)\s*$", block, re.M)
            return m.group(1).strip().strip("'\"") if m else ""
        fips = re.search(r"counties:\s*\n?\s*-?\s*\[?'?\"?(\d{5})", block).group(1)
        entry = {
            "id": cid, "title": run["title"], "county": names.get(fips, fips), "fips": fips,
            "hypothesis": field("hypothesis"), "criterion": field("success_criterion"),
            "risks": field("risks_to_residents"), "provenance": run["provenance_floor"],
            "label": spec["label"], "unit": spec["unit"], "op": spec["op"], "threshold": spec["threshold"],
            "constraints_all": run["constraints_passed_all_seeds"],
        }
        cons = {}
        for s in seeds:
            for k, v in s["constraints"].items():
                cons.setdefault(k, []).append(v["passed"])
        entry["constraints"] = [{"name": CONSTRAINT_NAMES.get(k, k), "passed": None if None in v else all(v),
                                 "seeds_failed": v.count(False)} for k, v in cons.items()]
        rq = {}
        for side in ("rqli_baseline", "rqli_intervention"):
            rq[side] = {k: round(mean([s[side][k] for s in seeds]), 4)
                        for k in ("p10", "p50", "p90", "mean", "worst_off_decile_mean")}
        entry["rqli"] = rq
        if spec["value"] is None:
            entry["values"] = []
            entry["verdict"] = "conditional"
            entry["statement"] = seeds[0]["primary"].get("statement", "")
        else:
            vals = [float(spec["value"](s["primary"])) for s in seeds]
            entry["values"] = [round(v, 3) for v in vals]
            lo, hi = pct(vals, 5), pct(vals, 95)
            entry["interval90"] = [round(lo, 2), round(hi, 2)]
            entry["mean"] = round(mean(vals), 2)
            ok = hi <= spec["threshold"] if spec["op"] == "<=" else lo >= spec["threshold"]
            # met = the whole 90% interval clears the threshold AND no hard constraint is broken (untested ones are shown, D-140)
            entry["criterion_cleared"] = bool(ok)
            entry["verdict"] = "met" if ok and run["constraints_passed_all_seeds"] else "not_met"
            if "baseline" in spec:
                entry["baseline_mean"] = round(mean([spec["baseline"](s["primary"]) for s in seeds]), 2)
                entry["baseline_label"] = spec["baseline_label"]
            if "premise_under" in spec:   # a claim in the hypothesis that the success line does not test (D-218)
                under, seen = spec["premise_under"], entry["baseline_mean"]
                entry["premise"] = {
                    "held": seen < under, "short": f"Its road baseline was wrong: {seen:.0f}%, not under {under}%",
                    "note": (f"The other half of the hypothesis was wrong: it assumed roads reach under {under}% of homes in "
                             f"that time, and they reach {seen:.1f}% today. The success line does not test that half, so the "
                             f"drone adds {entry['mean'] - seen:.0f} points, not the {spec['threshold'] - under} or more the "
                             "hypothesis implied.")}
        cards.append(entry)
    return cards


NAT_COLS = [
    ("fips5", "fips", str), ("county_name", "name", str), ("state_abbr", "st", str),
    ("rucc_2023", "rucc", float), ("nonmetro_2023", "nonmetro", float),
    ("pop_2024_estimate", "pop", float), ("pop_change_2020_2024_pct", "chg", float),
    ("pop_2020_pct_of_peak", "peakpct", float), ("median_hh_income_2023", "income", float),
    ("poverty_rate_2023", "poverty", float), ("n_hospitals", "hosp", float),
    ("n_critical_access_hospitals", "cah", float), ("pct_65_plus_2020", "age65", float),
    ("typ_persistent_poverty_1721", "pp", float),
]


def build_national():
    rows = []
    with open(ROOT / "national" / "tier_a_county_stats.csv") as fh:
        for r in csv.DictReader(fh):
            o = {}
            for src, dst, t in NAT_COLS:
                v = r.get(src, "")
                if t is float:
                    try:
                        v = float(v)
                        v = None if math.isnan(v) else (int(v) if v.is_integer() else round(v, 1))
                    except ValueError:
                        v = None
                o[dst] = v
            rows.append(o)
    return rows


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    dirs = county_dirs()
    pilots = build_pilots(dirs)

    # static pages + assets
    for p in SITE.iterdir():
        (shutil.copytree if p.is_dir() else shutil.copy2)(p, OUT / p.name)
    pages = []
    for page in sorted(OUT.glob("*.html")):
        path = "/" if page.stem == "index" else f"/{page.stem}"  # cleanUrls: /national.html -> /national
        if page.stem == "404":   # Vercel serves it for any unknown address: no canonical link, not in the sitemap
            continue
        page.write_text(script_policy(head_tags(page.read_text(), path)))
        pages.append(path)

    # 3D worlds: viewer + data + renders; add a link back to the site
    for fips, name in dirs.items():
        src, dst = ROOT / "worlds" / name, OUT / "worlds" / name
        for sub in ("viewer", "viewer_data"):
            if (src / sub).exists():
                shutil.copytree(src / sub, dst / sub)
        idx = dst / "viewer" / "index.html"
        html, _ = upgrade_viewer(brand_viewer_html(idx.read_text()), three_base=SHARED_VENDOR)  # D-500
        if (SITE / "data" / "evidence" / f"county_{fips}.json").exists():
            html = evidence_link(html, fips)
        idx.write_text(script_policy(head_tags(html, f"/worlds/{name}/viewer/")))
        b0, b1 = slim_viewer_data(dst / "viewer_data")
        print(f"  {name}: viewer data {b0/1e6:.1f} -> {b1/1e6:.1f} MB")

    data = OUT / "data"
    data.mkdir(exist_ok=True)
    (data / "pilots.json").write_text(json.dumps(pilots))
    worlds = {f: u for f, u in remote_worlds().items() if f not in dirs}  # pilots stay on this site
    (data / "worlds.json").write_text(json.dumps(worlds, separators=(",", ":")))
    print(f"  remote 3D counties linked: {len(worlds)}")
    val = build_validation(dirs)
    (data / "validation.json").write_text(json.dumps({"universe": 3144, "counties": val}, separators=(",", ":")))
    print(f"  validation dashboard: {len(val)} counties")
    (data / "experiments.json").write_text(json.dumps(build_experiments(pilots)))
    w = withdrawn()
    (data / "withdrawn.json").write_text(json.dumps({
        "notice": w["notice"], "cards": [x["card"] for x in w["withdrawn"]], "decision": w.get("decision", ""),
        "url": "https://github.com/khaaliswooden-max/ruralsim/blob/main/docs/DECISIONS.md"}))
    (data / "national.json").write_text(json.dumps(build_national(), separators=(",", ":")))
    shutil.copy2(ROOT / "national" / "tier_a_county_stats.csv", data / "tier_a_county_stats.csv")

    base, counties = remote_index()
    remote = county_sitemap_entries(counties, base, set(dirs))
    write_robots_and_sitemap([(SITE_URL + p, None) for p in sorted(pages, key=lambda p: (p != "/", p))]
                             + [(f"{SITE_URL}/worlds/{name}/viewer/", None) for name in dirs.values()]
                             + remote)
    print(f"  sitemap: {len(pages) + len(dirs) + len(remote)} URLs ({len(remote)} county worlds"
          f"{'' if remote or not counties else '; none listed: RURALSIM_DATA_BASE is not on our domains'})")

    n = sum(1 for _ in OUT.rglob("*") if _.is_file())
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"site built: {n} files, {size:.1f} MB -> {OUT}")


if __name__ == "__main__":
    main()
