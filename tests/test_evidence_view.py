"""The county evidence view and hospital scenario view (D-214): what the pages show must be what the engine and the ledger say."""
import json
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
EV = ROOT / "site" / "data" / "evidence"
PILOTS = ("01131", "16081", "20019", "54047")
SITE = sorted((ROOT / "site").glob("*.html"))


def load(name):
    return json.loads((EV / f"{name}.json").read_text())


@pytest.mark.parametrize("fips", PILOTS)
def test_every_indicator_has_a_source_a_tag_and_a_back_test_record(fips):
    from tools.harness import provenance
    rows = load(f"county_{fips}")["rows"]
    assert [r["id"] for r in rows] == [i for _, i in provenance.indicators()] and len(rows) == 21
    for r in rows:
        assert r["source"] and r["status"] in ("observed", "derived", "definition", "missing") and "backtest" in r
        assert ("n" in r) == (r["status"] != "missing"), f"{r['id']}: a missing indicator must show no number"


def test_published_values_are_what_the_engine_computes_today():
    pytest.importorskip("geopandas")
    from tools import build_evidence
    now, was = build_evidence.county("16081"), load("county_16081")
    assert now["rows"] == was["rows"], "site/data/evidence is stale: run tools/build_evidence.py"


def test_back_test_record_matches_the_results_and_leads_with_misses():
    from tools import build_evidence
    tests = load("backtests")
    assert tests == build_evidence.backtests()
    got = [t["verdict"] for t in tests]
    assert got == sorted(got, key=("MISS", "NO TEST", "PASS").index)
    assert got.count("MISS") == 5 and got.count("PASS") == 1
    grid = next(t for t in tests if t["channel"].startswith("Grid"))
    assert (grid["verdict"], grid["grade"]) == ("NO TEST", "NOT CITABLE")    # D-211
    assert all((ROOT / t["url"]).exists() for t in tests)


@pytest.mark.parametrize("fips", PILOTS)
def test_hospital_scenario_is_coherent_and_publishes_no_home(fips):
    d = load(f"hospital_{fips}")
    assert d["grade"] == "SPECULATIVE"
    assert set(d) == {"fips5", "grade", "built", "hospital", "homes", "draws", "pace", "cell_m", "outline", "towns", "sources", "lines", "road_files"}
    for l in d["lines"].values():
        r = l["result"]
        assert all(v[1] <= v[0] <= v[2] for v in r.values())
        if l["offered_here"]:
            assert r["worst_added"][0] >= r["median_added"][0] > 0
            assert abs(sum(n[4] for n in l["next_nearest"]) - 1) < .15
        else:
            assert r["worst_added"] == [0, 0, 0] and all(c[2] == c[3] for c in l["cells"])
        assert all(c[3] >= c[2] for c in l["cells"])


def test_worst_off_tenth_is_the_tenth_that_loses_most():
    np = pytest.importorskip("numpy")
    pytest.importorskip("geopandas")
    from tools.build_service_lines import proper, summary
    before = np.array([5.0] * 10 + [50.0] * 90); after = np.array([65.0] * 10 + [51.0] * 90)
    s = summary(before, after)
    assert (s["worst_added"], s["worst_before"], s["worst_after"], s["median_added"]) == (60, 5, 65, 1)
    assert (s["past30"], s["past60"], s["affected"]) == (.1, .1, 1)
    assert summary(before, before)["worst_added"] == 0
    assert proper("SCK HEALTH OF WINFIELD") == "SCK Health of Winfield"


def test_no_tribal_pilot_in_either_view():
    assert not list(EV.glob("*31173*"))                                     # D-420
    assert "31173" not in (ROOT / "site" / "evidence.html").read_text() + (ROOT / "site" / "evidence.js").read_text()


def test_every_page_links_the_evidence_and_carries_both_disclosures():
    for p in SITE:
        t = re.sub(r"\s+", " ", p.read_text())
        assert '<a href="/evidence"' in t, p.name
        assert "RuralSim is built by the team behind Get Rural America Done." in t, p.name
        assert "Simulated, screening-grade results with assumed parameters. Decision support, not a finding." in t, p.name


def test_no_page_hard_codes_a_light_background():
    for p in SITE:
        assert not re.search(r"background:\s*#fff", p.read_text()), f"{p.name}: use var(--card), or dark mode breaks"


def test_pilot_viewers_link_to_their_evidence():
    from tools.build_site import evidence_link
    h = evidence_link("<body>x</body>", "16081")
    assert "/evidence?c=16081" in h and h.endswith("</body>")
