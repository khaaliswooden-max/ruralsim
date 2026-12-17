"""tools/places.py (D-070): the names a person can click, built from layers a county already has;
and the water-system placement fix in build_stage.py."""
import csv, json, math, os, pathlib, sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
pytest.importorskip("pyproj")
pytest.importorskip("shapely")
import places  # noqa: E402

W = REPO / "worlds" / "31173_thurston_ne"


@pytest.fixture(scope="module")
def pl():
    vd = W / "viewer_data"
    return places.build_places(W, json.loads((vd / "terrain_meta.json").read_text()),
                               json.loads((vd / "boundaries.json").read_text()))


def test_towns_are_settlements_only(pl):
    names = {(t["name"], t["kind"]) for t in pl["towns"]}
    assert ("Pender", "village") in names and ("Thurston", "village") in names
    assert all(t["kind"] in places.SETTLEMENTS for t in pl["towns"])          # no county node
    inside = {t["name"] for t in pl["towns"] if t["in"]}
    assert {"Pender", "Walthill", "Winnebago", "Rosalie", "Thurston", "Macy"} <= inside
    assert "Sloan" not in inside                                              # Iowa, across the river


def test_streams_lakes_substations_utilities(pl):
    s = {x["name"]: x for x in pl["streams"]}
    assert "Missouri River" in s and s["Missouri River"]["km"] > 10
    assert len(pl["streams"]) <= places.STREAMS_MAX
    assert any(l["name"] == "Badger Lake" for l in pl["lakes"])
    raun = next(x for x in pl["substations"] if x["name"] == "Raun Substation")
    assert raun["kv"] == "345 / 161 kV" and raun["in"] is False
    assert places._kv("115000;69000") == "115 / 69 kV" and places._kv(None) is None
    assert "City of Pender - (NE)" in pl["utilities"] and len(pl["utilities"]) == 7


def test_water_systems_carry_counts_and_no_contact_details(pl):
    w = {x["name"]: x for x in pl["water"]}
    th = w["Thurston, Village of"]
    assert th["served"] == 110 and th["source"] == "groundwater" and th["violations"] >= th["health_based"] >= 0
    assert pl["water_window"]["since"] < pl["water_window"]["asof"]
    blob = json.dumps(pl)
    # the SDWIS extract holds operator contact fields; none of them may reach the viewer (D-111)
    rows = list(csv.DictReader((W / "layers_raw" / "water_systems" / "sdwis_systems_31173.csv").open()))
    for r in rows:
        for k in ("admin_name", "email_addr", "phone_number", "address_line1", "address_line2"):
            v = (r.get(k) or "").strip()
            if v and not (k == "admin_name" and v in (r.get("pws_name") or "")):   # an office, not a person
                assert v not in blob, k


def test_thurston_village_water_system_is_in_thurston_not_pender():
    # D-070: the system's record has no served town and a mailing city of Pender; it was drawn there
    vd = W / "viewer_data"
    fac = json.loads((vd / "facilities.json").read_text())
    pos = next(x["pos"] for x in fac["water_systems"] if x["name"] == "THURSTON, VILLAGE OF")
    pl = json.loads((vd / "places.json").read_text())
    town = {t["name"]: t["pos"] for t in pl["towns"]}
    assert math.dist(pos, town["Thurston"]) < 100 and math.dist(pos, town["Pender"]) > 5000


def test_every_pilot_has_places_and_its_meta():
    for vd in sorted((REPO / "worlds").glob("*/viewer_data")):
        pl = json.loads((vd / "places.json").read_text())
        assert pl["towns"] and "places" in json.loads((vd / "layer_meta.json").read_text()), vd
