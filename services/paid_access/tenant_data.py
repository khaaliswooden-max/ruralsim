"""Tenant data: isolated keys, and a guard that keeps residents' personal data out (D-111, D-413).

Calibrated county data is the county's own. It lives in a private bucket (never the public
data.ruralsim.io bucket) under tenants/<tenant_id>/, and is reached only through short-lived
signed URLs issued after an authorization check.
"""
from __future__ import annotations

import csv
import io
import re

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_PD_COLUMNS = re.compile(
    r"(^|_)(first|last|full|owner|resident|customer|patient|account_holder)?_?name($|_)|"
    r"address|street|^addr|email|phone|mobile|ssn|social_security|birth|^dob$|"
    r"driver|license_no|meter_?id|account_?(no|number|id)|parcel_owner|latitude|longitude|^lat$|^lon$",
    re.I)
_PD_VALUES = [re.compile(p) for p in (
    r"[\w.+-]+@[\w-]+\.[\w.-]+",                       # e-mail
    r"\b\d{3}-\d{2}-\d{4}\b",                          # SSN
    r"\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b",            # US phone
    r"\b\d{1,6}\s+\w+(\s\w+)*\s(st|street|rd|road|ave|avenue|dr|drive|ln|lane|hwy|cr)\b",  # street address
)]


class PersonalData(Exception):
    pass


def object_key(tenant_id: str, name: str) -> str:
    if not tenant_id.startswith("rst_") or not _NAME.match(name):
        raise ValueError("bad tenant id or object name")
    return f"tenants/{tenant_id}/{name}"


def check_upload(name: str, data: bytes, max_rows_scanned: int = 50_000) -> None:
    """Refuse a file that carries residents' personal data. Aggregate county data only."""
    if not name.lower().endswith(".csv"):
        raise PersonalData("only CSV uploads are accepted until a reviewed parser exists for others")
    text = data.decode("utf-8", errors="strict")
    rows = csv.reader(io.StringIO(text))
    header = next(rows, [])
    bad = [h for h in header if _PD_COLUMNS.search(h.strip())]
    if bad:
        raise PersonalData(f"columns look like personal data: {bad}")
    for i, row in enumerate(rows):
        if i >= max_rows_scanned:
            break
        for cell in row:
            if any(p.search(cell) for p in _PD_VALUES):
                raise PersonalData(f"row {i + 2} holds a value that looks like personal data")
