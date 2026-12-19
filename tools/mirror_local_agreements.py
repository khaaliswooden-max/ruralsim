#!/usr/bin/env python3
"""LR-14 local agreements for Texas: what each county's taxing units have already given away (D-125).

    python3 tools/mirror_local_agreements.py                 # -> R2 fiscal/TX/local_agreements.parquet
    python3 tools/mirror_local_agreements.py --local out/    # no upload (testing)

One row per agreement and county (and, for Chapter 312, per taxing unit and property type), from
four Texas Comptroller registries, all public domain:

  ch312     Chapter 312 tax abatements, with each taxing unit's abated share in years 1-10.
            https://assets.comptroller.texas.gov/open-data-files/ch312-abatement-detail.csv
            (the open-data file behind https://comptroller.texas.gov/economy/development/search-tools/ch312/abatements-simple.php)
  ch380_381 Chapter 380/381 economic development agreements (cities and counties).
            https://assets.comptroller.texas.gov/open-data-files/ch380.csv
  jeti      Chapter 403 (JETI) school-district value limitation agreements in force.
            https://comptroller.texas.gov/economy/development/prop-tax/jeti/current-agreements.php
  ch313     Chapter 313 school-district value limitation applications and agreements (the program
            JETI replaced; agreements signed before 2023 still run).
            https://comptroller.texas.gov/economy/development/prop-tax/ch313/agreement-docs.php

Institutional data only. Every contact field in the registries (officers, clerks, phone numbers,
emails, addresses, taxpayer ids, account numbers, the people who filed) is dropped on read and never
written. A counterparty name is kept only when every part of it names a business (LLC, Inc, LP,
Corp, Company, ...); otherwise it is written "not shown (may name a person)", and for Chapter
380/381 the summary text goes with it.

Unknowns stay null: Chapter 380/381 summaries are free text, so a structured share or term is not
derived from them; Chapter 313 and JETI limitation amounts depend on the district and are not in
the registries. Each is listed in the table's _meta.json under not_modelled.

County: Chapter 312 by the reporting appraisal district ("Hill CAD" -> Hill); Chapter 380/381 by the
counties the filer names (up to six); JETI and Chapter 313 by school district, through the
Comptroller's 2025 school-district rates sheet (a district spanning counties gets a row in each).
"""
from __future__ import annotations

import argparse, datetime, io, json, pathlib, re, sys, tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import pandas as pd  # noqa: E402

import mirror_fiscal_rates as mfr  # noqa: E402

CH312_URL = "https://assets.comptroller.texas.gov/open-data-files/ch312-abatement-detail.csv"
CH380_URL = "https://assets.comptroller.texas.gov/open-data-files/ch380.csv"
JETI_URL = "https://comptroller.texas.gov/economy/development/prop-tax/jeti/current-agreements.php"
CH313_URL = "https://comptroller.texas.gov/economy/development/prop-tax/ch313/agreement-docs.php"
ISD_URL = mfr.TX_URL.format(y=mfr.TX_YEAR, kind="school-district")

COLUMNS = ["fips5", "program", "agreement_id", "status", "local_government", "taxing_unit", "taxing_unit_role",
           "property_type", "counterparty", "naics", "data_center_naics", "effective_date", "expiration_date",
           "first_tax_year", "term_years", "abated_share_by_year", "base_value_usd", "agreement_amount_usd",
           "investment_usd_text", "limitation", "scope", "summary", "source", "note"]

# Dropped on read; never written (no personal data).
PERSONAL = re.compile(r"officer|clerk|phone|email|address|zip|contact|taxpayer id|account number|authorized user|"
                      r"person completing|ent_cntc|ent_full_ad|offc_|city$|state$", re.I)
ENTITY = re.compile(r"\b(llc|l\.l\.c|inc|incorporated|corp|corporation|company|co\.|lp|l\.p|llp|ltd|limited|plc|"
                    r"partners|partnership|holdings|group|trust company|bank|services|energy|solar|wind|power|"
                    r"datacenters?|data centers?|technologies|systems|industries|enterprises|properties|"
                    r"development|manufacturing|isd|county|city|district|authority|university|association|homes|realty|"
                    r"builders?|construction|foundation|chamber|health|network|capital|investments?|equities|"
                    r"real estate|business trust|land|estates|hospital|church|college|school)\b", re.I)
HIDDEN = "not shown (may name a person)"
# Appraisal districts that serve more than one county: the registry does not say which county the
# property is in, so the agreement is written to each, with a note.
MULTI_CAD = {"potterrandall": ["potter", "randall"]}
DATA_CENTER_NAICS = "518210"


class LayoutChanged(RuntimeError):
    pass


def counterparty(name) -> str | None:
    """A business name as filed, or HIDDEN when any '&'- or ','-joined part is not plainly a business."""
    if name is None or str(name).strip() in ("", "nan", "None"):
        return None
    parts = [p.strip() for p in re.split(r"\s*&\s*|\s+and\s+", str(name)) if p.strip()]
    return str(name).strip() if parts and all(ENTITY.search(p) for p in parts) else HIDDEN


def _s(v):
    return None if v is None or (isinstance(v, float) and v != v) or str(v).strip() in ("", "nan", "None") else str(v).strip()


def _num(v):
    v = _s(v)
    if v is None:
        return None
    try:
        return float(re.sub(r"[$,%\s]", "", v))
    except ValueError:
        return None


def _date(v):
    v = _s(v)
    if v is None:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S.%fZ"):
        try:
            return datetime.datetime.strptime(v, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _row(**kw):
    return {c: kw.get(c) for c in COLUMNS}


def need(df: pd.DataFrame, cols: list[str], url: str):
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise LayoutChanged(f"{url}: columns missing {missing}; columns seen: {list(df.columns)}")


def drop_personal(df: pd.DataFrame) -> pd.DataFrame:
    return df[[c for c in df.columns if not PERSONAL.search(str(c))]]


# --- Chapter 312 -------------------------------------------------------------------------------

def ch312(df: pd.DataFrame, cmap: dict[str, str], url: str = CH312_URL) -> list[dict]:
    df = df.rename(columns=lambda c: str(c).strip())
    need(df, ["Record ID", "CAD Name (Reporting Entity)", "Abatement Status", "Taxing Unit Name",
              "Year 1 Abatement", "Year 10 Abatement", "Effective Date of Agreement", "Expiration Date of Agreement"], url)
    df = drop_personal(df)
    rows, unmatched = [], set()
    for r in df.to_dict("records"):
        cad = _s(r.get("CAD Name (Reporting Entity)")) or ""
        key = mfr.norm(re.sub(r"\s+(CAD|Central Appraisal District|Appraisal District)$", "", cad, flags=re.I))
        fl = [cmap[k] for k in MULTI_CAD.get(key, [key]) if k in cmap]
        if not fl:
            unmatched.add(cad)
            continue
        multi = len(fl) > 1
        unit = _s(r.get("Taxing Unit Name"))
        sched = [_num(r.get(f"Year {i} Abatement")) for i in range(1, 11)]
        has_sched = unit is not None and any(v is not None for v in sched)
        naics = _s(r.get("NAICS Code"))
        term = _num(r.get("Length of Abatement Term"))
        for fips in fl:
          rows.append(_row(
            fips5=fips, program="ch312", agreement_id=_s(r.get("Record ID")), status=_s(r.get("Abatement Status")),
            local_government=_s(r.get("Lead Taxing Unit Name")), taxing_unit=unit,
            taxing_unit_role=(_s(r.get("Taxing Unit Type")) or "").replace("  ", " ").strip().lower() or None,
            property_type=_s(r.get("Property Type Abated")) or _s(r.get("Property Type")),
            counterparty=counterparty(r.get("Property Owner Name")), naics=naics,
            data_center_naics=(naics == DATA_CENTER_NAICS),
            effective_date=_date(r.get("Effective Date of Agreement")),
            expiration_date=_date(r.get("Expiration Date of Agreement")),
            term_years=int(term) if term else None,
            abated_share_by_year=json.dumps([None if v is None else round(v / 100, 4) for v in sched]) if has_sched else None,
            base_value_usd=_num(r.get("Base Value of Abated Property")),
            scope=_s(r.get("Reinvestment Zone Name")), source=url,
            note="; ".join(x for x in [
                None if has_sched else "agreement row without a per-unit schedule (the unit rows follow it)",
                f"{cad} serves {len(fl)} counties and the registry does not say which; written to each" if multi else None]
                if x) or None))
    if unmatched - {""}:
        raise LayoutChanged(f"{url}: appraisal districts not matched to a county: {sorted(unmatched)[:20]}")
    return rows


# --- Chapter 380/381 ---------------------------------------------------------------------------

def ch380(df: pd.DataFrame, cmap: dict[str, str], url: str = CH380_URL) -> list[dict]:
    df = df.rename(columns=lambda c: str(c).strip())
    cty = [c for c in df.columns if c.startswith("County affected by agreement")]
    need(df, ["Agreement Number", "Local Government Name", "Government Type", "Entity Name", "Effective Date",
              "Agreement status"], url)
    if not cty:
        raise LayoutChanged(f"{url}: no 'County affected by agreement' columns; columns seen: {list(df.columns)}")
    df = drop_personal(df)
    rows, unmatched = [], set()
    for r in df.to_dict("records"):
        cp = counterparty(r.get("Entity Name"))
        amt = _num(r.get("totl_agmt_am"))
        seen = set()
        for c in cty:
            name = _s(r.get(c))
            if name is None:
                continue
            fips = cmap.get(mfr.norm(name))
            if fips is None:
                unmatched.add(name)
                continue
            if fips in seen:
                continue
            seen.add(fips)
            rows.append(_row(
                fips5=fips, program="ch380_381", agreement_id=_s(r.get("Agreement Number")),
                status=_s(r.get("Agreement status")),
                local_government=f"{_s(r.get('Local Government Name'))} ({_s(r.get('Government Type'))})",
                counterparty=cp, effective_date=_date(r.get("Effective Date")),
                expiration_date=_date(r.get("Expiration Date")),
                agreement_amount_usd=amt if amt else None,
                scope=_s(r.get("Focus/Scope of agreement")),
                summary=None if cp == HIDDEN else _s(r.get("Summary of Agreement")),
                source=url, note="terms are free text in the registry; no share or term is derived from them"))
    # Filers write county names by hand; an unmatched name is reported in _meta, not guessed.
    return rows, sorted(unmatched)


# --- JETI and Chapter 313 (school districts) ---------------------------------------------------

def isd_counties(raw_isd: pd.DataFrame, cmap: dict[str, str]) -> dict[str, list[str]]:
    d = mfr.tx_frame(raw_isd, "school_district", mfr.TX_YEAR, ISD_URL, cmap)
    out: dict[str, list[str]] = {}
    for n, f in zip(d.name, d.fips5):
        out.setdefault(isd_key(n), [])
        if f not in out[isd_key(n)]:
            out[isd_key(n)].append(f)
    return out


# Registry spellings that differ from the rates sheet (checked by hand against both, 2026-12-19).
ISD_ALIASES = {"culbersoncountyallamooreisd": "culbersoncountyallamoreisd",
               "riograndecitycisd": "riograndecitygrullaisd"}


def isd_lookup(isd: dict[str, list[str]], name) -> list[str] | None:
    """Exact key, then a known alias, then the one district whose name matches without its suffix
    (ISD, CISD, CCSD) or the word County. Ambiguous or absent: None (reported, never guessed)."""
    k = isd_key(name)
    k = ISD_ALIASES.get(k, k)
    if k in isd:
        return isd[k]
    def base(x):
        return re.sub(r"(ccsd|cisd|csd|isd)$", "", x.replace("county", ""))
    hits = [v for kk, v in isd.items() if base(kk) == base(k)]
    return hits[0] if len(hits) == 1 else None


def isd_key(name) -> str:
    s = str(name).lower().replace("consolidated independent school district", "cisd")
    s = s.replace("independent school district", "isd")
    s = s.replace("consolidated csd", "ccsd")
    s = re.sub(r"\bc\.?i\.?s\.?d\.?\b", "cisd", s)
    return re.sub(r"[^a-z]", "", s)


def school_program(table: pd.DataFrame, isd: dict[str, list[str]], program: str, url: str) -> tuple[list[dict], list[str]]:
    rows, unmatched = [], set()
    for r in table.to_dict("records"):
        name = _s(r.get("School District"))
        fl = isd_lookup(isd, name) if name else None
        if not fl:
            unmatched.add(str(name))
            continue
        for f in fl:
            if program == "jeti":
                lim = _s(r.get("Limitation Percentage"))
                rows.append(_row(
                    fips5=f, program="jeti", agreement_id=_s(r.get("Application #")), status="current agreement",
                    local_government=name, taxing_unit=name, taxing_unit_role="school district (M&O value limitation)",
                    counterparty=counterparty(r.get("Applicant")), scope=_s(r.get("Project Type")),
                    investment_usd_text=_s(r.get("Proposed Investment")),
                    limitation=f"{lim} of the district's M&O taxable value is limited (Tax Code ch. 403)" if lim else None,
                    source=url, note=_isd_note("limitation amount and years not in the registry table; see the agreement PDF", fl)))
            else:
                yr = _num(r.get("First Full Tax Year"))
                rows.append(_row(
                    fips5=f, program="ch313", agreement_id=_s(r.get("App. No.")), status=_s(r.get("Phase")),
                    local_government=name, taxing_unit=name, taxing_unit_role="school district (M&O value limitation)",
                    counterparty=counterparty(r.get("Applying Entity")),
                    effective_date=_date(r.get("Application Date")), first_tax_year=int(yr) if yr else None,
                    limitation="M&O taxable value limited for 10 years from the first year of the limitation "
                               "(Tax Code ch. 313, expired for new applications 2022-12-31)",
                    source=url, note=_isd_note("limitation amount depends on the district's category; not in the registry table", fl)))
    return rows, sorted(unmatched)


def _isd_note(base: str, fl: list[str]) -> str:
    return base if len(fl) == 1 else (base + f"; the district spans {len(fl)} counties and the table does not say "
                                      "which the property is in, so it is written to each")


def html_table(path: pathlib.Path, want: list[str], url: str) -> pd.DataFrame:
    for t in pd.read_html(io.StringIO(path.read_text(errors="replace"))):
        if all(c in t.columns for c in want):
            return t
    raise LayoutChanged(f"{url}: no table with columns {want}")


# --- build and write ---------------------------------------------------------------------------

def texas() -> tuple[pd.DataFrame, dict]:
    from eia_files import ensure
    cmap = mfr.counties("TX")
    p312 = ensure(CH312_URL, sub="fiscal", name="tx-ch312-abatement-detail.csv")
    p380 = ensure(CH380_URL, sub="fiscal", name="tx-ch380.csv")
    pjeti = ensure(JETI_URL, sub="fiscal", name="tx-jeti-current-agreements.html")
    p313 = ensure(CH313_URL, sub="fiscal", name="tx-ch313-agreement-docs.html")
    pisd = ensure(ISD_URL, sub="fiscal", name=f"tx-{mfr.TX_YEAR}-school-district.xlsx")
    rows = ch312(pd.read_csv(p312, dtype=str, encoding="utf-8-sig", encoding_errors="replace"), cmap)
    r380, un380 = ch380(pd.read_csv(p380, dtype=str, encoding="utf-8-sig", encoding_errors="replace"), cmap)
    isd = isd_counties(pd.read_excel(pisd, header=None, dtype=object), cmap)
    rj, unj = school_program(html_table(pjeti, ["Application #", "School District", "Limitation Percentage"], JETI_URL),
                             isd, "jeti", JETI_URL)
    r313, un313 = school_program(html_table(p313, ["School District", "App. No.", "First Full Tax Year"], CH313_URL),
                                 isd, "ch313", CH313_URL)
    d = pd.DataFrame(rows + r380 + rj + r313, columns=COLUMNS)
    d["data_center_naics"] = d["data_center_naics"].astype("boolean")
    meta = {"state": "TX", "lr": "LR-14", "decisions": "D-430, D-125",
            "sources": {CH312_URL: len(rows), CH380_URL: len(r380), JETI_URL: len(rj), CH313_URL: len(r313)},
            "counties_with_rows": int(d.fips5.nunique()),
            "unmatched": {"ch380_381 county names as filed": un380, "jeti school districts": unj,
                          "ch313 school districts": un313},
            "counterparties_hidden": int((d.counterparty == HIDDEN).sum()),
            "not_modelled": ["Chapter 380/381 terms (free text; no share or term derived)",
                             "Chapter 313 and JETI limitation amounts and years (in the agreement PDFs only)",
                             "Chapter 312 agreements a lead unit did not report to its appraisal district",
                             "county-level agreements outside these four registries (PILOTs, development agreements)"],
            "personal_data": "none: contact, filer, address, phone, email, taxpayer-id and account fields dropped on read",
            "license": "public domain (Texas Comptroller of Public Accounts)"}
    return d, meta


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", metavar="DIR")
    a = ap.parse_args(argv)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    d, meta = texas()
    meta["written_utc"] = now
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(a.local) if a.local else pathlib.Path(tmp)
        key = "fiscal/TX/"
        mfr.write(d, out / key / "local_agreements.parquet")
        (out / key / "local_agreements_meta.json").write_text(json.dumps(meta, indent=2))
        if not a.local:
            from publish_world import bucket, client
            s3 = client()
            s3.upload_file(str(out / key / "local_agreements.parquet"), bucket(), key + "local_agreements.parquet",
                           ExtraArgs={"ContentType": "application/octet-stream", "CacheControl": "public, max-age=86400"})
            s3.upload_file(str(out / key / "local_agreements_meta.json"), bucket(), key + "local_agreements_meta.json",
                           ExtraArgs={"ContentType": "application/json", "CacheControl": "public, max-age=300"})
    print(json.dumps({"uploaded" if not a.local else "written": meta}, indent=2))


if __name__ == "__main__":
    main()
