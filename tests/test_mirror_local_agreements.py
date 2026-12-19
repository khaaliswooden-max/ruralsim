"""LR-14 local agreements (D-125): four Comptroller registries, no personal data, unknowns null."""
import json
import sys, pathlib

import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
import mirror_local_agreements as m  # noqa: E402

CMAP = {"hill": "48217", "potter": "48375", "randall": "48381", "mclennan": "48309"}


def ch312_frame(rows):
    cols = ["Record ID", "CAD Name (Reporting Entity)", "Lead Taxing Unit Name", "Reinvestment Zone Name",
            "Abatement Status", "Taxing Unit Name", "Taxing Unit Type", "Property Type Abated ",
            "Effective Date of Agreement", "Expiration Date of Agreement", "Base Value of Abated Property",
            "Property Owner Name", "NAICS Code", "Length of Abatement Term", "Authorized User Name", "Taxpayer ID",
            "Property Account Number"] + [f"Year {i} Abatement" for i in range(1, 11)]
    return pd.DataFrame([dict(zip(cols, r)) for r in rows], columns=cols, dtype=str)


def sched(*v):
    return [f"{x}%" for x in v] + ["0%"] * (10 - len(v))


def test_ch312_schedule_county_and_no_personal_fields():
    df = ch312_frame([["000004075", "Hill CAD", "Hill County", "RZ 1", "Active", "Hill County", "Lead Taxing unit",
                       "All Property", "01/01/2024", "12/31/2033", "1000", "Acme Data LLC", "518210", "10",
                       "Jane Clerk", "12-3456789", "R000123"] + sched(70, 60, 55, 55, 50, 0, 40, 40, 40, 30)])
    rows = m.ch312(df, CMAP)
    assert len(rows) == 1
    r = rows[0]
    assert r["fips5"] == "48217" and r["program"] == "ch312" and r["data_center_naics"] is True
    assert json.loads(r["abated_share_by_year"])[:6] == [0.7, 0.6, 0.55, 0.55, 0.5, 0.0]
    assert r["effective_date"] == "2024-01-01" and r["counterparty"] == "Acme Data LLC"
    flat = json.dumps(rows)
    assert "Jane Clerk" not in flat and "12-3456789" not in flat and "R000123" not in flat


def test_ch312_person_is_never_named_and_multi_county_cad_is_written_to_each():
    df = ch312_frame([["1", "Potter Randall CAD", "Amarillo City", "RZ", "Active", "Amarillo City", "Lead",
                       "Real", "01/01/2024", "", "5", "Mario Example", "", "", "", "", ""] + sched(50)])
    rows = m.ch312(df, CMAP)
    assert {r["fips5"] for r in rows} == {"48375", "48381"}
    assert all(r["counterparty"] == m.HIDDEN and "serves 2 counties" in r["note"] for r in rows)
    assert m.counterparty("P150 LLC & Brian Example") == m.HIDDEN
    assert m.counterparty("Buc-ee's Hillsboro, LLC") == "Buc-ee's Hillsboro, LLC"


def test_ch312_unknown_appraisal_district_stops_the_run():
    df = ch312_frame([["1", "Nowhere CAD", "X", "RZ", "Active", "X", "Lead", "Real", "", "", "", "", "", "", "", "",
                       ""] + sched(50)])
    with pytest.raises(m.LayoutChanged):
        m.ch312(df, CMAP)


def test_ch380_contacts_dropped_counties_matched_summary_hidden_with_a_person():
    cols = ["Agreement Number", "Local Government Name", "Government Type", "County affected by agreement",
            "County affected by agreement (2)", "Entity Name", "Effective Date", "Expiration Date",
            "Focus/Scope of agreement", "Summary of Agreement", "Agreement status", "Officer phone number",
            "General/open records email address", "ent_cntc_nm", "totl_agmt_am"]
    df = pd.DataFrame([["0015161", "Hillsboro", "City", "Hill", "", "Buc-ee's Hillsboro, LLC", "2024-01-01", "",
                        "Commerce", "Sales tax grant", "Active", "2545550100", "clerk@example.gov", "Pat Doe", "250000"],
                       ["0004745", "Hillsboro", "City", "Hill", "McLennan", "Pat Doe", "2020-01-01", "",
                        "Commerce", "Grant to Pat Doe", "Active", "", "", "", ""]], columns=cols, dtype=str)
    rows, unmatched = m.ch380(df, CMAP)
    assert unmatched == [] and len(rows) == 3
    assert rows[0]["agreement_amount_usd"] == 250000 and rows[0]["summary"] == "Sales tax grant"
    assert {r["fips5"] for r in rows[1:]} == {"48217", "48309"}
    assert all(r["counterparty"] == m.HIDDEN and r["summary"] is None for r in rows[1:])
    flat = json.dumps(rows)
    assert "2545550100" not in flat and "clerk@example.gov" not in flat and "Pat Doe" not in flat


def test_school_programs_map_districts_by_name_with_aliases_and_report_misses():
    isd = {"hillsboroisd": ["48217"], "axtellisd": ["48309", "48217"], "schleichercountyisd": ["48413"],
           "culbersoncountyallamoreisd": ["48109"]}
    jeti = pd.DataFrame([{"Application #": "J0099", "Applicant": "Example Chips Inc.", "School District": "Hillsboro ISD",
                          "Project Type": "Semiconductors", "Proposed Investment": "$1 billion",
                          "Limitation Percentage": "50%"}])
    rows, un = m.school_program(jeti, isd, "jeti", "u")
    assert un == [] and rows[0]["fips5"] == "48217" and rows[0]["limitation"].startswith("50%")
    t313 = pd.DataFrame([{"School District": "Axtell ISD", "App. No.": "1454", "Applying Entity": "Hubbard Wind, LLC",
                          "Application Date": "05/01/2020", "First Full Tax Year": "2022", "Phase": "Agreement"},
                         {"School District": "Schleicher ISD", "App. No.": "1", "Applying Entity": "A LLC",
                          "Application Date": "", "First Full Tax Year": "", "Phase": "Agreement"},
                         {"School District": "Culberson County-Allamoore ISD", "App. No.": "2", "Applying Entity": "B LLC",
                          "Application Date": "", "First Full Tax Year": "", "Phase": "Agreement"},
                         {"School District": "Nowhere ISD", "App. No.": "3", "Applying Entity": "C LLC",
                          "Application Date": "", "First Full Tax Year": "", "Phase": "Agreement"}])
    rows, un = m.school_program(t313, isd, "ch313", "u")
    assert un == ["Nowhere ISD"]
    ax = [r for r in rows if r["agreement_id"] == "1454"]
    assert {r["fips5"] for r in ax} == {"48309", "48217"} and "spans 2 counties" in ax[0]["note"]
    assert {r["fips5"] for r in rows if r["agreement_id"] in ("1", "2")} == {"48413", "48109"}
