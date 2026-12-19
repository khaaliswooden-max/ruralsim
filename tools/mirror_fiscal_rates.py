#!/usr/bin/env python3
"""LR-14 taxing-unit rates for fiscal_facts and fiscal_ranges (D-430, D-431, D-118), in R2.

    python3 tools/mirror_fiscal_rates.py                    # TX and KS -> R2
    python3 tools/mirror_fiscal_rates.py --state TX --local out/   # no upload (testing)

Writes fiscal/<ST>/taxing_units.parquet with the columns the engine reads (fips5, name, type, rate,
rate_year, levy, levy_year, source), plus rate_unit and note, and a _meta.json beside it.

Texas: the Comptroller's "Tax Rates and Levies" spreadsheets, one per unit type (county, city,
school district, special district), https://comptroller.texas.gov/taxes/property-tax/rates .
Rates are dollars per $100 of taxable value; levies are dollars. The Comptroller marks with an
asterisk a unit whose appraisal district did not supply its rate: those rows keep their name and
get rate null, never a guess. The sheets' header text is matched by keyword, not position; if a
needed column is not found the run stops and prints every header it saw.

Kansas: the Property Valuation Division publishes no per-unit mill levies online (checked
2026-12-03: https://ksrevenue.gov/pvdstatistics.html). What it publishes is Table IV, the
average levy on all tangible property per county, in mills, as a PDF. Each county therefore gets
ONE row, type all_units_county_average, which stands for every taxing unit combined; its rural
and urban averages are kept in the note. fiscal_ranges then shows one combined range per county,
not one per unit. Per-unit levies would need the PVD's statistical report on request.

Public domain (Texas Comptroller; Kansas Department of Revenue).
"""
from __future__ import annotations

import argparse, datetime, json, pathlib, re, sys, tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import pandas as pd  # noqa: E402

TX_YEAR = 2025
TX_URL = "https://comptroller.texas.gov/taxes/property-tax/docs/{y}-{kind}-rates-levies.xlsx"
TX_KINDS = {"county": "county", "city": "city", "school-district": "school_district",
            "special-district": "special_district"}
KS_YEAR = 2025
KS_URL = "https://ksrevenue.gov/pdf/23-25tableivavglevies.pdf"
COLUMNS = ["fips5", "name", "type", "rate", "rate_year", "levy", "levy_year", "rate_unit", "source", "note"]
# D-123: added after the engine columns, so every earlier reader is unchanged. Texas only; Kansas rows carry nulls.
TX_EXTRA = ["unit_id", "split", "mo_rate", "is_rate", "market_value", "taxable_value"]
ALL_COLUMNS = COLUMNS + TX_EXTRA


class LayoutChanged(RuntimeError):
    pass


def counties(state: str) -> dict[str, str]:
    """Normalised county name -> fips5, from the repo's national county table."""
    t = pd.read_csv(REPO / "national" / "tier_a_county_stats.csv", dtype={"fips5": str},
                    usecols=["fips5", "county_name", "state_abbr"])
    t = t[t.state_abbr == state]
    return {norm(n.removesuffix(" County")): f for n, f in zip(t.county_name, t.fips5)}


def norm(s) -> str:
    s = re.sub(r"^\s*\d+\s*[-.]?\s*", "", str(s))           # a leading county number, if any
    s = s.replace("*", "").replace(" COUNTY", "").replace(" County", "")
    return re.sub(r"[^a-z]", "", s.lower())


def _num(v):
    if v is None or (isinstance(v, float) and v != v):
        return None
    s = re.sub(r"[$,\s]", "", str(v))
    try:
        return float(s)
    except ValueError:
        return None


# --- Texas -------------------------------------------------------------------------------------

def tx_columns(headers: list[str], unit_type: str = "") -> dict[str, int]:
    h = [str(x).strip().lower() for x in headers]

    def find(pred, what):
        hits = [i for i, x in enumerate(h) if pred(x)]
        if not hits:
            raise LayoutChanged(f"no {what} column; headers seen: {headers}")
        return hits[0]

    def opt(pred):
        hits = [i for i, x in enumerate(h) if pred(x)]
        return hits[0] if hits else None
    # The county: by name where the sheet has one, else the first county column (a name or the
    # Comptroller's county number; tx_fips reads both).
    county = opt(lambda x: x == "county name")
    if county is None:
        county = find(lambda x: "county" in x and "rate" not in x and "levy" not in x, "county")
    rate_cols = [i for i, x in enumerate(h) if "rate" in x]
    totals = [i for i in rate_cols if "total" in h[i]]
    if not rate_cols:
        raise LayoutChanged(f"no rate column; headers seen: {headers}")
    # The county sheet has GF, R&B and FMFC totals before "TOTAL COUNTY TAX RATE"; the unit's total
    # is the header that starts with "total" (D-123: run 49349711611 read the GF total).
    lead = [i for i in totals if h[i].startswith("total")]
    rate = (lead or totals or rate_cols)[0]
    if len(rate_cols) > 1 and not totals:
        raise LayoutChanged(f"several rate columns and none says total; headers seen: {headers}")
    levy_cols = [i for i, x in enumerate(h) if "levy" in x]
    levy_tot = [i for i in levy_cols if "total" in h[i]]
    levy = (levy_tot or levy_cols or [None])[0]
    # The unit's own name. The 2025 sheets also carry "CAD NAME" (the appraisal district, which is
    # named for the county) before "TAXING UNIT NAME"; run 49349711611 matched CAD NAME, so every
    # Texas unit was published under its county's name (D-123). A column naming the appraisal
    # district (cad), the county, or an id is never the unit name.
    def unit_name(x):
        return (x != h[county] and "cad" not in x.split() and "county" not in x and not x.endswith(" id")
                and "version" not in x
                and "rate" not in x and "levy" not in x)
    name = opt(lambda x: unit_name(x) and x in ("taxing unit name", "tu name", "unit name"))
    if name is None:
        try:
            name = find(lambda x: unit_name(x) and any(k in x for k in ("name", "unit", "district", "city", "jurisdiction")),
                        "unit name")
        except LayoutChanged:
            if unit_type != "county":
                raise
            name = county                                   # the county sheet: the unit is the county
    # Optional columns (D-123): kept when present, null when not; never required.
    extra = {
        "unit_id": opt(lambda x: x in ("taxing unit id", "tu id")),
        "split": opt(lambda x: x == "split"),
        "mo_rate": opt(lambda x: x in ("m&o rate", "m & o rate")),
        "is_rate": opt(lambda x: x in ("i&s rate", "i & s rate")),
        "market_value": opt(lambda x: x == "market value"),
        "taxable_value": opt(lambda x: x == "taxable value" or x.startswith("taxable value for general")
                             or x == "taxable value m&o"),
    }
    return {"county": county, "name": name, "rate": rate, "levy": levy, **extra}


def tx_fips(cname, cmap: dict[str, str]) -> str | None:
    """A Texas county by name, or by the Comptroller's county number (001-254). The numbers run in
    the same order as the FIPS codes, so number n is FIPS 48 + (2n - 1): Harris 101 -> 48201,
    Travis 227 -> 48453 (run 47100470683 found numbers, not names, in the county column)."""
    s = str(cname).strip()
    if re.fullmatch(r"\d{1,3}(\.0)?", s):
        n = int(float(s))
        f = f"48{2 * n - 1:03d}" if 1 <= n <= 254 else None
        return f if f in cmap.values() else None
    return cmap.get(norm(s))


def _extra(r: list, c: dict, k: str):
    i = c.get(k)
    if i is None:
        return None
    v = r[i]
    if k == "unit_id":
        return None if v is None or str(v).strip() in ("", "nan") else str(v).strip()
    if k == "split":
        return str(v).strip().upper() == "X"
    return _num(v)


def _filled(row) -> list[str]:
    return [str(x).strip().lower() for x in row if x is not None and str(x).strip() not in ("", "nan", "None")]


def header_row(raw: pd.DataFrame) -> int | None:
    """The first row that reads like column headers: 3+ filled cells, one naming the county and a
    different one naming a rate. A sheet title such as 'COUNTY RATES AND LEVIES' is one cell, so it
    never qualifies (run 47097368766 stopped on exactly that)."""
    for i in range(min(25, len(raw))):
        cells = _filled(raw.iloc[i].tolist())
        if len(cells) < 3:
            continue
        county = [j for j, x in enumerate(cells) if "county" in x and "rate" not in x and "levy" not in x]
        rate = [j for j, x in enumerate(cells) if "rate" in x]
        if county and rate and set(rate) - set(county):
            return i
    return None


def preview(raw: pd.DataFrame, start: int = 0, n: int = 12) -> list[list[str]]:
    return [_filled(raw.iloc[i].tolist()) for i in range(start, min(start + n, len(raw)))]


def tx_frame(raw: pd.DataFrame, unit_type: str, year: int, url: str, cmap: dict[str, str]) -> pd.DataFrame:
    """raw: the sheet read with header=None. Finds the header row, then parses every unit row."""
    hdr = header_row(raw)
    if hdr is None:
        raise LayoutChanged(f"{url}: no header row (a 'county' cell and a separate 'rate' cell, 3+ filled cells) "
                            f"in the first 25 rows; they read: {preview(raw)}")
    headers = [str(x) for x in raw.iloc[hdr].tolist()]
    try:
        c = tx_columns(headers, unit_type)
    except LayoutChanged as e:
        raise LayoutChanged(f"{url}: {e}; rows around the header: {preview(raw, hdr, 4)}") from None
    rows, unmatched = [], set()
    for r in raw.iloc[hdr + 1:].itertuples(index=False):
        r = list(r)
        cname, uname = r[c["county"]], r[c["name"]]
        if uname is None or str(uname).strip() in ("", "nan") or cname is None or str(cname).strip() in ("", "nan"):
            continue
        fips = tx_fips(cname, cmap)
        if fips is None:
            if "total" not in str(cname).lower():
                unmatched.add(str(cname))
            continue
        not_supplied = "*" in str(uname) and "**" not in str(uname)
        rate = None if not_supplied else _num(r[c["rate"]])
        levy = _num(r[c["levy"]]) if c["levy"] is not None else None
        rows.append({"fips5": fips, "name": str(uname).replace("*", "").strip(), "type": unit_type,
                     "rate": rate, "rate_year": year if rate is not None else None,
                     "levy": levy, "levy_year": year if levy is not None else None,
                     "rate_unit": "per_100", "source": url,
                     "note": "appraisal district did not supply this unit's rate (Comptroller asterisk)" if not_supplied
                     else ("community college district (Comptroller double asterisk)" if "**" in str(uname) else None),
                     **{k: _extra(r, c, k) for k in TX_EXTRA}})
    if unmatched:
        raise LayoutChanged(f"{url}: county names not matched to FIPS: {sorted(unmatched)[:20]}")
    if not rows:
        raise LayoutChanged(f"{url}: header found ({headers}) but no unit rows parsed")
    d = pd.DataFrame(rows, columns=ALL_COLUMNS)
    if unit_type != "county":
        # A unit sheet whose names are mostly county names has matched the wrong column (D-123).
        cnames = {f: n for n, f in cmap.items()}
        same = sum(norm(n) == cnames.get(f) for n, f in zip(d.name, d.fips5))
        if same > 0.5 * len(d):
            raise LayoutChanged(f"{url}: {same} of {len(d)} {unit_type} names equal their county's name; "
                                f"the unit-name column is wrong; headers seen: {headers}")
    return d


def texas(year: int = TX_YEAR) -> tuple[pd.DataFrame, dict]:
    from eia_files import ensure
    cmap = counties("TX")
    frames, files = [], {}
    for kind, utype in TX_KINDS.items():
        url = TX_URL.format(y=year, kind=kind)
        path = ensure(url, sub="fiscal", name=f"tx-{year}-{kind}.xlsx")
        raw = pd.read_excel(path, header=None, dtype=object)
        f = tx_frame(raw, utype, year, url, cmap)
        frames.append(f)
        files[url] = int(len(f))
    d = pd.concat(frames, ignore_index=True)
    missing = sorted(set(cmap.values()) - set(d.fips5))
    meta = {"state": "TX", "year": year, "rate_unit": "per_100", "sources": files,
            "counties_with_rows": int(d.fips5.nunique()), "counties_without_rows": missing,
            "units": int(len(d)), "units_rate_not_supplied": int(d.rate.isna().sum()),
            "license": "public domain (Texas Comptroller of Public Accounts)"}
    return d, meta


# --- Kansas ------------------------------------------------------------------------------------

KS_TOKEN = re.compile(r"[A-Za-z][A-Za-z.']*|\d[\d,]*(?:\.\d+)?|\.\d+|[-\u2013\u2014]|\S")
KS_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?|\.\d+")
KS_VALUES = 9   # 3 years x (rural, urban, county average); the last three are the latest year


def ks_rows(text: str, cmap: dict[str, str], year: int, url: str, strict: bool = True) -> pd.DataFrame:
    """One row per county from PVD Table IV.

    Reads the text as one token stream, not line by line: pypdf can run two table rows onto one
    line (run 47101289053 lost 11 counties that way). A county name counts only when the next
    nine tokens are all values; a dash is a value that was not published.

    A county name next to another county name is skipped: pypdf's plain extraction can emit a
    block of names and then all their values (run 47104682931: Greeley..Harvey, Osborne..
    Pottawatomie), and the last name of the block would otherwise take the first county's
    numbers. Those counties come from the layout-mode text instead (see kansas()).
    With strict=False, missing counties are returned short instead of raising.
    """
    toks = KS_TOKEN.findall(text)
    is_name = [cmap.get(norm(t)) is not None for t in toks]
    rows = {}
    for i, t in enumerate(toks):
        fips = cmap.get(norm(t))
        if fips is None or fips in rows:
            continue
        if (i > 0 and is_name[i - 1]) or (i + 1 < len(toks) and is_name[i + 1]):
            continue
        vals = toks[i + 1:i + 1 + KS_VALUES]
        if len(vals) < KS_VALUES or not all(KS_NUM.fullmatch(v) or v in "-\u2013\u2014" for v in vals):
            continue
        v = [float(x.replace(",", "")) if KS_NUM.fullmatch(x) else None for x in vals]
        rural, urban, county = v[6], v[7], v[8]
        if county is None:
            continue
        rows[fips] = {**{k: None for k in TX_EXTRA}, "fips5": fips, "name": "All taxing units combined (county average levy)",
                      "type": "all_units_county_average", "rate": county, "rate_year": year,
                      "levy": None, "levy_year": None, "rate_unit": "mills", "source": url,
                      "note": (f"PVD Table IV average levy on all tangible property, in mills; rural average {rural}, "
                               f"urban average {urban}. Not a single unit's levy: per-unit levies are not published online.")}
    missing = sorted(set(cmap.values()) - set(rows))
    if missing and strict:
        ks_missing(text, cmap, missing, url)
    return pd.DataFrame(list(rows.values()), columns=ALL_COLUMNS)


def ks_missing(text: str, cmap: dict[str, str], missing: list[str], url: str):
    """Print the text around each missed county, so the next fix is read from the log, not guessed."""
    names, flat = {f: n for n, f in cmap.items()}, re.sub(r"\s+", " ", text)
    for f in missing:
        hits = [m.start() for m in re.finditer(names[f], flat, re.I)][:2]
        print(f"KS miss {f} {names[f]}: " + (" | ".join(repr(flat[h:h + 120]) for h in hits) or "name not in text"))
    raise LayoutChanged(f"{url}: {len(cmap) - len(missing)} of {len(cmap)} Kansas counties parsed; missing {missing}")


def ks_merge(layout: str, plain: str, cmap: dict[str, str], year: int, url: str) -> pd.DataFrame:
    """Rows from the layout-mode text (which keeps each printed row on its own line), filled in from
    the plain text. A county read from both must give the same numbers, or the run stops: two
    readings that disagree mean one of them took another county's values."""
    a = ks_rows(layout, cmap, year, url, strict=False).set_index("fips5")
    b = ks_rows(plain, cmap, year, url, strict=False).set_index("fips5")
    both = a.index.intersection(b.index)
    differ = [f for f in both if a.at[f, "rate"] != b.at[f, "rate"] or a.at[f, "note"] != b.at[f, "note"]]
    if differ:
        raise LayoutChanged(f"{url}: layout and plain readings disagree for {sorted(differ)[:10]}, e.g. "
                            f"{differ[0]}: {a.at[differ[0], 'rate']} vs {b.at[differ[0], 'rate']}")
    d = pd.concat([a, b.drop(both)]).reset_index()
    missing = sorted(set(cmap.values()) - set(d.fips5))
    if missing:
        print("Layout-mode text around the misses:")
        try:
            ks_missing(layout, cmap, missing, url)
        except LayoutChanged:
            pass
        print("Plain text around the misses:")
        ks_missing(plain, cmap, missing, url)
    return d[ALL_COLUMNS].sort_values("fips5").reset_index(drop=True)


def kansas(year: int = KS_YEAR) -> tuple[pd.DataFrame, dict]:
    from eia_files import ensure
    from pypdf import PdfReader
    path = ensure(KS_URL, sub="fiscal", name="ks-23-25-tableiv.pdf")
    pages = PdfReader(str(path)).pages
    text = "\n".join(p.extract_text() or "" for p in pages)
    if f"{year} County Average Rate" not in re.sub(r"\s+", " ", text):
        raise LayoutChanged(f"{KS_URL}: no '{year} County Average Rate' header; the table has moved on a year")
    layout = "\n".join(p.extract_text(extraction_mode="layout") or "" for p in pages)
    d = ks_merge(layout, text, counties("KS"), year, KS_URL)
    meta = {"state": "KS", "year": year, "rate_unit": "mills", "sources": {KS_URL: int(len(d))},
            "counties_with_rows": int(len(d)), "granularity": "one combined row per county (county average levy)",
            "license": "public domain (Kansas Department of Revenue, Property Valuation Division)"}
    return d, meta


# --- write -------------------------------------------------------------------------------------

def write(df: pd.DataFrame, path: pathlib.Path) -> None:
    import duckdb
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(); con.register("df", df)
    con.sql(f"COPY df TO '{path}' (FORMAT parquet, COMPRESSION zstd)")


def build_state(out: pathlib.Path, st: str, now: str) -> dict:
    d, meta = {"TX": texas, "KS": kansas}[st]()
    key = f"fiscal/{st}/"
    write(d, out / key / "taxing_units.parquet")
    meta = {**meta, "lr": "LR-14", "decisions": "D-430, D-431, D-118, D-123", "written_utc": now}
    (out / key / "_meta.json").write_text(json.dumps(meta, indent=2))
    return meta


def build(out: pathlib.Path, states: list[str]) -> dict:
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    return {f"fiscal/{st}/": build_state(out, st, now) for st in states}


def main(argv=None):
    """Each state is built and uploaded on its own: a layout change in one leaves the other published.
    Exits non-zero if any state failed, after the others have uploaded."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", nargs="*", default=["TX", "KS"], choices=["TX", "KS"])
    ap.add_argument("--local", metavar="DIR")
    a = ap.parse_args(argv)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    s3 = None
    if not a.local:
        from publish_world import bucket, client
        s3 = client()
    written, failed = {}, {}
    with tempfile.TemporaryDirectory() as d:
        out = pathlib.Path(a.local) if a.local else pathlib.Path(d)
        for st in a.state:
            key = f"fiscal/{st}/"
            try:
                meta = build_state(out, st, now)
            except LayoutChanged as e:
                failed[st] = str(e)
                print(f"{st} FAILED, not uploaded: {e}", file=sys.stderr)
                continue
            if s3 is not None:  # data first, _meta.json last
                s3.upload_file(str(out / key / "taxing_units.parquet"), bucket(), key + "taxing_units.parquet",
                               ExtraArgs={"ContentType": "application/octet-stream", "CacheControl": "public, max-age=86400"})
                s3.upload_file(str(out / key / "_meta.json"), bucket(), key + "_meta.json",
                               ExtraArgs={"ContentType": "application/json", "CacheControl": "public, max-age=300"})
            written[key] = meta
    print(json.dumps({"uploaded" if s3 else "written": written, "failed": failed}, indent=2))
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
