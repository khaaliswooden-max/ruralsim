"""tools/civic.py (D-073, D-070 step 3): Census town populations and limits, electric utility areas,
fire/EMS stations and FCC fiber hexagons, from the files fetched into layers_raw/civic/."""
import csv, json, pathlib, sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
pytest.importorskip("pyproj")
pytest.importorskip("shapely")
pytest.importorskip("h3")
import civic, places  # noqa: E402

W = REPO / "worlds" / "31173_thurston_ne"
VD = W / "viewer_data"


@pytest.fixture(scope="module")
def areas():
    return civic.build_areas(W, json.loads((VD / "terrain_meta.json").read_text()), json.loads((VD / "boundaries.json").read_text()))


@pytest.fixture(scope="module")
def pl():
    return places.build_places(W, json.loads((VD / "terrain_meta.json").read_text()), json.loads((VD / "boundaries.json").read_text()))


def test_town_populations_are_one_vintage_and_never_lent(pl):
    t = {x["name"]: x for x in pl["towns"]}
    assert t["Pender"]["census"]["pop"] == 1089 and t["Pender"]["census"]["pop2020"] == 1127
    assert t["Macy"]["census"]["cdp"] is True and "pop" not in t["Macy"]["census"]       # no yearly estimate for a CDP
    c = pl["census"]
    assert c["vintage"] == civic.PEP_VINTAGE and c["county"]["pop"] == 6637               # same as the county headline
    assert c["outside_towns"]["pop"] == 3568
    # a place that spans counties keeps its whole population and says how much is here
    assert t["Emerson"]["census"]["pop"] == 813 and t["Emerson"]["census"]["in_county"] == 114
    # nothing but a name match carries a population
    for x in pl["towns"]:
        if x.get("census", {}).get("pop") is not None:
            assert "".join(ch for ch in x["census"]["name"].lower() if ch.isalnum()) == "".join(ch for ch in x["name"].lower() if ch.isalnum())


def test_utility_areas_identity_only(areas):
    names = [t["name"] for t in areas["territories"]]
    assert names[0] == "Northeast Power" and "City of Pender (NE)" in names
    assert all(civic.TERRITORY_MIN_SHARE <= t["share"] <= 1 for t in areas["territories"])
    raw = json.loads((W / "layers_raw" / "civic" / "territories.geojson").read_text())
    for f in raw["features"]:                                                             # never address or phone
        assert set(f["properties"]) <= {"ID", "NAME", "TYPE", "SOURCEDATE", "VAL_DATE", "YEAR"}


def test_ems_points_name_only(pl):
    e = {x["name"]: x for x in pl["ems"]}
    assert e["Macy Volunteer Fire Department"]["in"] is True and e["Bancroft Fire and Rescue"]["in"] is False
    for x in pl["ems"]:
        assert set(x) == {"name", "kind", "pos", "in"}


def test_fiber_small_hexagons_are_counted_not_drawn(areas):
    f = areas["fiber"]
    rows = list(csv.DictReader((W / "layers_raw" / "civic" / "fiber_h3.csv").open()))
    assert f["locations"] == sum(int(r["fiber_locations"]) for r in rows) and f["hexes"] == len(rows)
    assert all(c["n"] >= civic.FIBER_MIN for c in f["cells"])
    assert f["drawn"] == sum(c["n"] for c in f["cells"]) < f["locations"]
    assert all(len(c["ring"]) >= 6 for c in f["cells"])
    assert set(f["cells"][0]) == {"n", "p", "d", "ring"}                                  # no location, address or id


def test_no_contact_fields_reach_the_viewer(areas, pl):
    blob = json.dumps(areas) + json.dumps(pl)
    for bad in ("TELEPHONE", "ADDRESS", "WEBSITE", "ZIPCODE", "h3_res8_id"):
        assert bad not in blob


def test_title_case_of_federal_names():
    assert civic._title("CUMING COUNTY PUBLIC PWR DIST") == "Cuming County Public Power District"
    assert civic._title("CITY OF PENDER - (NE)") == "City of Pender (NE)"
    assert civic._title("Already Mixed") == "Already Mixed"


def test_pep_index_and_build_without_civic(tmp_path):
    (tmp_path / "layers_raw" / "civic").mkdir(parents=True)
    (tmp_path / "layers_raw" / "civic" / "pep_places.csv").write_text(
        "SUMLEV,STATE,COUNTY,PLACE,FUNCSTAT,NAME,POPESTIMATE2020,POPESTIMATE2024\n"
        "050,31,173,00000,A,Thurston County,6759,6637\n162,31,000,38750,A,Pender village,1127,1089\n"
        "157,31,173,99990,S,Balance of Thurston County,3621,3568\n")
    idx = civic._pep_index(tmp_path / "layers_raw" / "civic")
    assert idx["38750"]["pop"] == 1089 and idx["_county"]["pop"] == 6637 and idx["_balance"]["pop"] == 3568
    assert civic.build(tmp_path / "nowhere") == {}                                        # no civic data: nothing written
