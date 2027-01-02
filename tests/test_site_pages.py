"""The site's county search and result wording (D-218)."""
import csv
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tools import build_site

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


def counties():
    with open(ROOT / "national" / "tier_a_county_stats.csv") as fh:
        return [[r["fips5"], r["county_name"], r["state_abbr"], float(r["pop_2024_estimate"] or 0)] for r in csv.DictReader(fh)]


def search(queries, state_alone):
    """{query: [fips, best first]} from the function every search box on the site uses."""
    code = ("import { countyKey, countyRank } from './site/app.js';\n"
            "import { readFileSync } from 'node:fs';\n"
            "const P = JSON.parse(readFileSync(0)); const K = P.rows.map(r => [countyKey(r[1], r[2], r[0]), r]);\n"
            "console.log(JSON.stringify(Object.fromEntries(P.queries.map(q => [q, K.map(([k, r]) => [countyRank(q, k, P.alone), r])\n"
            "  .filter(([n]) => n >= 0).sort(([a, x], [b, y]) => a - b || y[3] - x[3]).map(([, r]) => r[0])]))));\n")
    r = subprocess.run([NODE, "--input-type=module", "-e", code], cwd=ROOT, capture_output=True, text=True, check=True,
                       input=json.dumps({"rows": counties(), "queries": queries, "alone": state_alone}))
    return json.loads(r.stdout)


TYPED = {  # the first five are the site check's failures
    "hill county, tx": "48217", "hill tx": "48217", "hill texas": "48217", "st louis": "29189", "dona ana": "35013",
    "Hill County, Texas": "48217", "Doña Ana, NM": "35013", "saint louis city": "29510", "St. Louis, MN": "27137",
    "prince georges": "24033", "obrien": "19141", "miami dade fl": "12086", "48217": "48217", "los ang": "06037",
    "dona ana new mexico": "35013", "ste genevieve": "29186"}


@pytest.mark.skipif(NODE is None, reason="node not installed")
@pytest.mark.parametrize("state_alone", [True, False])
def test_search_finds_what_people_type(state_alone):
    got = search(list(TYPED), state_alone)
    assert {q: f[:1] for q, f in got.items()} == {q: [f] for q, f in TYPED.items()}


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_a_state_alone_matches_only_where_asked():
    states = {f: s for f, _, s, _ in counties()}
    table = search(["texas", "texas county", "zzz", ""], False)
    assert {states[f] for f in table["texas"]} == {"MO", "OK"} == {states[f] for f in table["texas county"]}
    assert table["zzz"] == [] and len(table[""]) == 3144
    jump = search(["tx"], True)["tx"]
    assert sum(states[f] == "TX" for f in jump) == 254


def test_no_name_that_worked_before_is_lost():
    """Every county is still found by its full name, as the old search did."""
    if NODE is None:
        pytest.skip("node not installed")
    rows = counties()[::25]
    got = search([r[1] for r in rows], False)
    assert all(r[0] in got[r[1]] for r in rows)


def experiments():
    dirs = build_site.county_dirs()
    return {e["id"]: e for e in build_site.build_experiments(build_site.build_pilots(dirs))}


def test_the_drone_premise_is_reported_and_the_verdict_is_untouched():
    e = experiments()["EXP-0006"]
    assert "road baseline of under 40 percent" in e["hypothesis"]
    assert e["verdict"] == "met" and e["premise"]["held"] is False
    assert f"{e['baseline_mean']:.1f}%" in e["premise"]["note"]
    assert [k for k, v in experiments().items() if "premise" in v] == ["EXP-0006"]


def test_pages_say_how_many_protections_were_not_tested():
    met = [e for e in experiments().values() if e["verdict"] == "met"]
    assert met and all(any(c["passed"] is None for c in e["constraints"]) for e in met)
    assert "not tested`" in (ROOT / "site/experiments.html").read_text()


def test_unknown_address_page_is_not_listed_or_indexed():
    html = (ROOT / "site/404.html").read_text()
    assert 'content="noindex"' in html and 'href="/"' in html and "canonical" not in html


def test_no_other_site_may_embed_a_page():
    """D-225: the rule covers every address on the site."""
    rules = json.loads((ROOT / "vercel.json").read_text())["headers"]
    every = {h["key"]: h["value"] for r in rules if r["source"] == "/(.*)" for h in r["headers"]}
    assert "frame-ancestors 'self'" in every["Content-Security-Policy"]
    assert every["X-Frame-Options"] == "SAMEORIGIN" and every["X-Content-Type-Options"] == "nosniff"
    assert not any("<iframe" in p.read_text() for p in (ROOT / "site").glob("*.html"))


def test_no_page_says_only_the_pilots_are_in_3d():
    """All 3,144 counties are built; the five are pilots, not the extent of the 3D work (D-226)."""
    import re
    from pathlib import Path
    site = Path(__file__).resolve().parents[1] / "site"
    stale = re.compile(r"five (real )?(rural )?(U\.S\. )?counties,? rebuilt|pilot counties in 3D|3D pilot counties", re.I)
    for page in site.glob("*.html"):
        assert not stale.search(page.read_text()), page.name


def nav_of(page):
    return page.read_text().split('aria-label="Site">', 1)[1].split("</nav>", 1)[0]


def test_every_page_but_the_homepage_has_the_same_header():
    """The header is copied into each page by hand; only the mark on the current page may differ."""
    navs = {}
    for p in sorted((ROOT / "site").glob("*.html")):
        if p.name == "index.html":
            continue
        nav = nav_of(p)
        assert nav.count("aria-current") == (0 if p.name in ("404.html", "aldrich-khaalis-wooden.html", "privacy.html") else 1), p.name
        navs[p.name] = nav.replace(' aria-current="page"', "")
    odd = [n for n, nav in navs.items() if nav != navs["404.html"]]
    assert not odd, f"header differs from 404.html: {odd}"
    assert "https://www.truecounty.io" in navs["404.html"]


def test_the_homepage_is_the_film_the_header_and_the_footer():
    """D-232: nothing else on the page, and its menu reaches everything the other pages' menu does."""
    import re
    html = (ROOT / "site/index.html").read_text()
    assert html.count("<section") == 1 and "<table" not in html and html.count("<header") == html.count("<footer") == 1
    links = lambda s: set(re.findall(r'href="([^"]+)"', s))
    assert links(nav_of(ROOT / "site/404.html")) <= links(nav_of(ROOT / "site/index.html"))
    moved = (ROOT / "site/experiments.html").read_text()
    assert 'id="pilots"' in moved and "Read before use" in moved
    assert "RuralSim takes no money from data center developers" in (ROOT / "site/company.html").read_text()


def test_the_film_calls_nobody_a_customer():
    """D-232: nobody in the footage is a customer or has agreed to be named."""
    for f in ("index.html", "hero.js"):
        text = (ROOT / "site" / f).read_text().lower()
        assert not any(w in text for w in ("customer", "client", "idaho farm", "national forest")), f
    assert "No agency or hospital shown endorses RuralSim" in (ROOT / "site/index.html").read_text()


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_the_reel_sends_no_more_than_the_reader_wants():
    """D-229: 4K only where it shows, a cropped file on phones, nothing on slow or reduced-motion settings."""
    code = ("globalThis.document = { getElementById: () => null };\n"
            "const { pickReel: p, holdBack: h } = await import('./site/hero.js');\n"
            "console.log(JSON.stringify([p({ width: 1920, dpr: 2, av1: true }), p({ width: 1440, dpr: 1 }),\n"
            "  p({ width: 1920, dpr: 2, net: { downlink: 3 } }), p({ width: 390, dpr: 3, av1: true }),\n"
            "  h({ reduce: true }), h({ net: { saveData: true } }), h({ net: { effectiveType: '3g' } }), h({ net: { effectiveType: '4g' } })]))")
    r = subprocess.run([NODE, "--input-type=module", "-e", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert json.loads(r.stdout) == ["/media/hero-2160.av1.mp4", "/media/hero-1080.mp4", "/media/hero-1080.mp4",
                                    "/media/hero-phone.av1.mp4", True, True, True, False]
    for size in ("2160", "1080", "phone"):
        for kind in (".av1.mp4", ".mp4"):
            assert (ROOT / f"site/media/hero-{size}{kind}").stat().st_size > 100_000


def test_each_page_names_the_scripts_it_may_run():
    """D-231: every inline script is allowed by hash, so none is allowed by a blanket rule or missed."""
    import base64, hashlib, re, sys
    sys.path.insert(0, str(ROOT / "tools"))
    import build_site as bs
    pages = sorted((ROOT / "site").glob("*.html"))
    pages += sorted((ROOT / "worlds").glob("*/viewer/index.html"))
    assert pages
    for p in pages:
        html = bs.script_policy(bs.head_tags(p.read_text(), "/x"))
        policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]*)"', html)
        assert policy and policy.start() < html.index("<script"), p
        assert "unsafe" not in policy[1], p
        for attrs, body in re.findall(r"<script\b([^>]*)>(.*?)</script>", html, re.S):
            if "src=" in attrs:
                assert re.search(r'src="/(?!/)', attrs), (p, attrs)
            elif "ld+json" not in attrs:
                assert base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() in policy[1], p
        assert not re.search(r"<[a-z][^>]*\son[a-z]+=", html), f"inline event handler in {p}"


def test_security_contact_has_not_expired():
    import datetime, re
    text = (ROOT / "site/.well-known/security.txt").read_text()
    assert re.search(r"^Contact: https://", text, re.M)
    expires = re.search(r"^Expires: (\d{4}-\d\d-\d\d)", text, re.M)[1]
    assert datetime.date.fromisoformat(expires) > datetime.date.today(), "renew the Expires date"


def test_every_build_step_is_pinned_to_an_exact_version():
    import re
    for f in (ROOT / ".github/workflows").glob("*.yml"):
        for use in re.findall(r"uses:\s*(\S+)", f.read_text()):
            assert re.search(r"@[0-9a-f]{40}$", use), (f.name, use)


def test_every_page_names_the_company_by_its_exact_legal_name():
    """D-423: 'RuralSim, LLC' with the comma, in every footer; GRAD stays gone (D-422)."""
    import re
    for p in (ROOT / "site").glob("*.html"):
        html = p.read_text()
        assert html.split('<footer class="foot">', 1)[1].count("© 2027 RuralSim, LLC") == 1, p.name
        assert not re.search(r"RuralSim,? LLC", html.replace("RuralSim, LLC", "")), p.name
        assert not re.search(r"in formation|Get Rural America", html), p.name
    assert "RuralSim is built by RuralSim, LLC, a Texas company" in (ROOT / "site/company.html").read_text()
