"""LR-14 mirror (D-118 follow-up): Texas sheets parsed by header keyword; Kansas Table IV one combined row per county."""
import pandas as pd
import pytest

import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
import mirror_fiscal_rates as m  # noqa: E402

TX = {"anderson": "48001", "hill": "48217"}


def sheet(rows):
    return pd.DataFrame(rows, dtype=object)


def test_tx_finds_header_below_a_title_and_reads_total_rate_and_levy():
    raw = sheet([["2025 Special District Tax Rates and Levies", None, None, None, None],
                 [None, None, None, None, None],
                 ["County", "District Name", "M&O Rate", "Total Rate", "Total Levy"],
                 ["001 ANDERSON", "Anderson ESD 1", "0.08", "0.10", "$1,234,567.89"],
                 ["HILL", "Hill Hosp Dist*", "0.1", "0.2", "100"],
                 ["Hill", "Hill College**", "0.05", "0.07", "2000"],
                 ["Total", None, None, None, None]])
    d = m.tx_frame(raw, "special_district", 2025, "u", TX)
    assert list(d.fips5) == ["48001", "48217", "48217"]
    assert d.loc[0, "rate"] == 0.10 and d.loc[0, "levy"] == 1234567.89 and d.loc[0, "rate_unit"] == "per_100"
    assert pd.isna(d.loc[1, "rate"]) and "did not supply" in d.loc[1, "note"] and d.loc[1, "name"] == "Hill Hosp Dist"
    assert d.loc[2, "rate"] == 0.07 and "community college" in d.loc[2, "note"]


def test_tx_county_sheet_uses_county_as_the_unit():
    raw = sheet([["County", "Tax Rate", "Levy"], ["Hill", "0.55", "9000"]])
    d = m.tx_frame(raw, "county", 2025, "u", TX)
    assert d.loc[0, "name"] == "Hill" and d.loc[0, "type"] == "county" and d.loc[0, "rate"] == 0.55


def test_tx_layout_change_stops_the_run_and_names_the_headers():
    with pytest.raises(m.LayoutChanged) as e:
        m.tx_frame(sheet([["County", "Unit", "M&O Rate", "I&S Rate"], ["Hill", "X", "1", "2"]]), "city", 2025, "u", TX)
    assert "none says total" in str(e.value)
    with pytest.raises(m.LayoutChanged) as e:
        m.tx_frame(sheet([["County", "Unit", "Total Rate"], ["Nowhere", "X", "1"]]), "city", 2025, "u", TX)
    assert "not matched to FIPS" in str(e.value)


def test_ks_table_iv_one_combined_row_per_county_and_refuses_a_partial_table():
    ks = {"allen": "20001", "anderson": "20003"}
    text = ("AVERAGE COUNTY LEVIES ON TANGIBLE PROPERTY VALUATION\n"
            "Allen 150.1 160.2 155.3 151.1 161.2 156.3 155.000 165.500 160.752\n"
            "Anderson 140.0 150.0 145.0 141.0 151.0 146.0 142.000 152.000 147.123\n")
    d = m.ks_rows(text, ks, 2025, "u")
    a = d.set_index("fips5").loc["20001"]
    assert a["rate"] == 160.752 and a["rate_unit"] == "mills" and a["type"] == "all_units_county_average"
    assert "rural average 155.0" in a["note"] and "Not a single unit's levy" in a["note"]
    with pytest.raises(m.LayoutChanged):
        m.ks_rows(text.splitlines()[1], ks, 2025, "u")


def test_ks_rows_run_together_on_one_line_and_dashes_still_parse():
    """Run 47101289053: pypdf ran neighbouring rows onto one line and 11 counties were lost."""
    ks = {"greeley": "20071", "greenwood": "20073", "harper": "20077"}
    text = ("Greeley 150.1 160.2 155.3 151.1 161.2 156.3 155.000 - 160.752 "
            "Greenwood 140.0 150.0 145.0 141.0 151.0 146.0 142.000 152.000 147.123\n"
            "Page 3 Harper\n101.5 102.5 103.5 104.5 105.5 106.5 107.5 108.5 1,109.5\n")
    d = m.ks_rows(text, ks, 2025, "u").set_index("fips5")
    assert d.loc["20071", "rate"] == 160.752 and "urban average None" in d.loc["20071", "note"]
    assert d.loc["20073", "rate"] == 147.123 and d.loc["20077", "rate"] == 1109.5


def test_ks_name_block_is_not_given_another_countys_numbers():
    """Run 47104682931: plain text gave 'Greeley Greenwood Hamilton Harper Harvey <values>', and
    Harvey took the first nine values. Names next to names are skipped; layout text fills them."""
    ks = {"greeley": "20071", "harvey": "20079"}
    vals = "228.681 158.505 185.265 140.375 124.268 286.828 213.637 216.125 206.691"
    plain = f"Greeley Harvey {vals} 1.0 2.0 3.0 4.0 5.0 6.0 7.0 8.0 9.0\n"
    short = m.ks_rows(plain, ks, 2025, "u", strict=False)
    assert short.empty
    with pytest.raises(m.LayoutChanged):
        m.ks_rows(plain, ks, 2025, "u")
    layout = f"  Greeley     {vals}\n  Harvey      1.0 2.0 3.0 4.0 5.0 6.0 7.0 8.0 9.0\n"
    d = m.ks_merge(layout, plain, ks, 2025, "u").set_index("fips5")
    assert d.loc["20071", "rate"] == 206.691 and d.loc["20079", "rate"] == 9.0


def test_ks_merge_fills_from_plain_and_stops_when_the_readings_disagree(capsys):
    ks = {"allen": "20001", "anderson": "20003"}
    allen = "Allen 150.1 160.2 155.3 151.1 161.2 156.3 155.000 165.500 160.752\n"
    anderson = "Anderson 140.0 150.0 145.0 141.0 151.0 146.0 142.000 152.000 147.123\n"
    d = m.ks_merge(allen, allen + anderson, ks, 2025, "u")
    assert list(d.fips5) == ["20001", "20003"]
    with pytest.raises(m.LayoutChanged) as e:
        m.ks_merge(allen.replace("160.752", "999.0"), allen + anderson, ks, 2025, "u")
    assert "disagree" in str(e.value)
    with pytest.raises(m.LayoutChanged) as e:
        m.ks_merge(allen, allen, ks, 2025, "u")
    assert "missing ['20003']" in str(e.value) and "KS miss 20003 anderson" in capsys.readouterr().out


def test_ks_miss_prints_the_text_around_the_county(capsys):
    with pytest.raises(m.LayoutChanged):
        m.ks_rows("Harvey 1.0 2.0 n/a", {"harvey": "20079"}, 2025, "u")
    assert "KS miss 20079 harvey: 'Harvey 1.0 2.0 n/a'" in capsys.readouterr().out


def test_one_state_failing_does_not_block_the_other(monkeypatch, tmp_path):
    pytest.importorskip("duckdb", reason="pipeline environment (requirements.txt)")
    import pandas as pd
    monkeypatch.setattr(m, "texas", lambda: (pd.DataFrame(columns=m.COLUMNS), {"state": "TX"}))
    monkeypatch.setattr(m, "kansas", lambda: (_ for _ in ()).throw(m.LayoutChanged("ks moved")))
    with pytest.raises(SystemExit) as e:
        m.main(["--state", "TX", "KS", "--local", str(tmp_path)])
    assert e.value.code == 1
    assert (tmp_path / "fiscal/TX/_meta.json").exists() and not (tmp_path / "fiscal/KS").exists()


def test_counties_map_covers_both_states():
    assert len(m.counties("TX")) == 254 and len(m.counties("KS")) == 105
    assert m.counties("TX")[m.norm("HILL")] == "48217"


def test_mirrored_kansas_table_flows_through_fiscal_facts_into_ranges(monkeypatch):
    pytest.importorskip("yaml")
    from tools.engines.ai_infra import fiscal, fiscal_ranges
    text = "Allen 150.1 160.2 155.3 151.1 161.2 156.3 155.000 165.500 160.752\n"
    d = m.ks_rows(text, {"allen": "20001"}, 2025, "u")
    monkeypatch.setattr(fiscal.data, "fiscal_table", lambda st, t: d if t == "taxing_units" else None)
    ff, _ = fiscal.build("20001", "KS")
    assert ff["taxing_units"][0]["rate"] == 160.752
    fr, ent = fiscal_ranges.build(ff, [{"option_id": "a", "is_no_build": False, "it_load_mw": 10.0}], None)
    u = fr["per_option"][0]["scenarios"]["abated_0"]["by_taxing_unit"][0]
    assert ent == [] and u["type"] == "all_units_county_average"
    # 10 MW x $8M x 0.20 x 0.60 x 25% x 160.752 mills = $385,805 a year at the low end
    assert u["revenue_year1_usd"]["low"] == 385805


def test_tx_title_row_naming_county_and_rates_is_not_taken_for_the_header():
    # Run 47097368766: the county sheet opens with the title 'COUNTY RATES AND LEVIES' in one cell.
    title = ["COUNTY RATES AND LEVIES"] + [None] * 4
    raw = sheet([title, [None] * 5, ["County", "Tax Rate", "Levy", None, None], ["Hill", "0.55", "9000", None, None]])
    assert m.header_row(raw) == 2
    d = m.tx_frame(raw, "county", 2025, "u", TX)
    assert d.loc[0, "fips5"] == "48217" and d.loc[0, "rate"] == 0.55


def test_tx_no_header_found_shows_the_rows_it_read():
    with pytest.raises(m.LayoutChanged) as e:
        m.tx_frame(sheet([["COUNTY RATES AND LEVIES", None, None], ["Hill", "1", "2"]]), "county", 2025, "u", TX)
    assert "they read" in str(e.value) and "county rates and levies" in str(e.value)


def test_tx_county_numbers_map_to_fips():
    # Run 47100470683: the Comptroller's county column holds numbers 001-254.
    cm = m.counties("TX")
    assert m.tx_fips("101", cm) == "48201" and m.tx_fips("227", cm) == "48453" and m.tx_fips(1, cm) == "48001"
    assert m.tx_fips("254", cm) == "48507" and m.tx_fips("255", cm) is None
    raw = sheet([["COUNTY RATES AND LEVIES", None, None, None], ["County", "County Name", "Total Rate", "Levy"],
                 ["109", "HILL COUNTY", "0.55", "9000"]])
    d = m.tx_frame(raw, "county", 2025, "u", cm)
    assert d.loc[0, "fips5"] == "48217" and d.loc[0, "name"] == "HILL COUNTY"


# --- D-123: the Comptroller's 2025 headers, copied from the published sheets -----------------------

HDR_CITY = ["CAD ID", "CAD NAME", "COUNTY ID", "COUNTY NAME", "TAXING UNIT ID", "TAXING UNIT NAME", "SPLIT",
            "VERSION NAME", "VERSION DATE", "MARKET VALUE", "TAXABLE VALUE", "NO-NEW-REVENUE RATE",
            "VOTER-APPROVAL RATE", "M&O RATE", "I&S RATE", "TOTAL TAX RATE", "CALCULATED LEVY"]
HDR_SPECIAL = [h if h != "TAXING UNIT NAME" else "TU NAME" for h in HDR_CITY]
HDR_COUNTY = ["CAD ID", "CAD NAME", "COUNTY ID", "COUNTY NAME", "TAXING UNIT ID", "VERSION NAME", "VERSION DATE",
              "MARKET VALUE", "TAXABLE VALUE FOR GENERAL/ROAD AND BRIDGE FUNDS", "TAXABLE VALUE FOR FMFC FUND",
              "NO-NEW-REVENUE RATE", "VOTER-APPROVAL RATE", "GF M&O TAX RATE", "GF I&S TAX RATE", "GF TOTAL RATE",
              "R&B M&O TAX RATE", "R&B I&S TAX RATE", "R&B TOTAL RATE", "FMFC M&O RATE", "FMFC I&S RATE",
              "FMFC TOTAL  RATE", "TOTAL COUNTY TAX RATE", "CALCULATED LEVY"]


def test_2025_city_sheet_names_the_unit_not_the_appraisal_district():
    """Run 49349711611 published every Texas unit under its CAD NAME (the county's name)."""
    raw = sheet([["CITY RATES AND LEVIES"] + [None] * 16, ["2025 CITY REPORT"] + [None] * 16, HDR_CITY,
                 ["109", "Hill", "109", "Hill", "109-109-03-109-109", "Hillsboro", None, "Working", "01/28/2026",
                  "1463300588", "925297396", "0.7215", "0.8024", "0.6824", "0.12", "0.8024", "7424586"],
                 ["1", "Anderson", "001", "Anderson", "001-102-03-001-001", "Frankston", "X", "Working", "01/28/2026",
                  "143702134", "109086780", "0.31951", "0.354502", "0.354502", "0", "0.354502", "386715"]])
    d = m.tx_frame(raw, "city", 2025, "u", TX).set_index("name")
    assert list(d.index) == ["Hillsboro", "Frankston"]
    h = d.loc["Hillsboro"]
    assert h.fips5 == "48217" and h.rate == 0.8024 and h.levy == 7424586
    assert h.mo_rate == 0.6824 and h.is_rate == 0.12 and h.taxable_value == 925297396 and h.market_value == 1463300588
    assert h.unit_id == "109-109-03-109-109" and not h.split and d.loc["Frankston", "split"]


def test_2025_special_district_sheet_reads_tu_name_and_asterisks():
    raw = sheet([HDR_SPECIAL,
                 ["109", "Hill", "109", "Hill", "109-201-40-109-109", "Hill County ESD #1", None, "Working", "x",
                  "8866932000", "4618588000", "0.03", "0.03", "0.03", "0", "0.03", "1385576"],
                 ["109", "Hill", "109", "Hill", "109-299-40-109-109", "Hill PID*", None, "Working", "x",
                  "10", "10", "0", "0", "0", "0", "0", "0"]])
    d = m.tx_frame(raw, "special_district", 2025, "u", TX)
    assert list(d.name) == ["Hill County ESD #1", "Hill PID"]
    assert d.loc[0, "rate"] == 0.03 and pd.isna(d.loc[1, "rate"]) and "did not supply" in d.loc[1, "note"]


def test_2025_county_sheet_reads_the_total_county_rate_not_the_general_fund_total():
    """Run 49349711611 read GF TOTAL RATE (Hill 0.387769) instead of TOTAL COUNTY TAX RATE (0.452647)."""
    row = ["109", "Hill", "109", "Hill", "109-000-00-109-109", "Working", "x", "10997510000", "5634483000", "1",
           "0.4", "0.3", "0.3", "0.087769", "0.387769", "0.064878", "0", "0.064878", "0", "0", "0", "0.452647", "25504550"]
    d = m.tx_frame(sheet([HDR_COUNTY, row]), "county", 2025, "u", TX)
    assert d.loc[0, "name"] == "Hill" and d.loc[0, "rate"] == 0.452647 and d.loc[0, "levy"] == 25504550
    assert d.loc[0, "taxable_value"] == 5634483000


def test_a_unit_sheet_named_after_its_counties_stops_the_run():
    hdr = ["County", "Unit Name", "Total Rate"]
    raw = sheet([hdr, ["Hill", "Hill", "0.5"], ["Anderson", "Anderson", "0.4"], ["Hill", "Hillsboro", "0.8"]])
    with pytest.raises(m.LayoutChanged) as e:
        m.tx_frame(raw, "city", 2025, "u", TX)
    assert "equal their county's name" in str(e.value)
