"""What the hospital engine may not see before its back-test is run (D-212).

Two seals. Years: cost reports whose period begins in federal fiscal year 2023 or later. Hospitals:
30% of Critical Access Hospitals, chosen by a hash of their CMS number, at every year. The build may
hash a sealed file as bytes; it may not parse one. `open_seal()` is the only way through, and it needs
an UNSEAL.json that exists only after the pre-registration is merged (validation/backtest/cah_v1).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
REG = ROOT / "validation" / "backtest" / "cah_v1"
UNSEAL = REG / "UNSEAL.json"
FIRST_DEV_YEAR, LAST_DEV_YEAR = 2011, 2022
SALT, HELD_OUT_TENTHS = "ruralsim-cah-v1:", 3
FROZEN_FILES = ("validation/backtest/cah_v1/PREREGISTRATION.md", "specs/hospital_engine_spec.yaml",
                "tools/hospital/engine.py", "tools/hospital/params.json", "tools/hospital/score.py",
                "tools/hospital/panel.py", "tools/hospital/run_backtest.py", "tools/hospital/seal.py", "tools/mirror_cost_reports.py")


class SealedError(RuntimeError):
    """Raised when code asks for a sealed year or a held-out hospital."""


def is_cah(ccn: str) -> bool:
    return len(ccn) == 6 and ccn[2:].isdigit() and 1300 <= int(ccn[2:]) <= 1399


def held_out(ccn: str) -> bool:
    return int(hashlib.sha256((SALT + ccn).encode()).hexdigest(), 16) % 10 < HELD_OUT_TENTHS


def sealed(ccn: str, file_year: int) -> bool:
    return file_year > LAST_DEV_YEAR or held_out(ccn)


def frozen_hashes() -> dict[str, str]:
    """Line endings are normalised so a Windows checkout hashes the same."""
    return {f: hashlib.sha256((ROOT / f).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for f in FROZEN_FILES}


def open_seal() -> dict:
    """The unseal record, if it exists, names the merge that approved it, and matches every frozen file on disk."""
    if not UNSEAL.exists():
        raise SealedError(f"{UNSEAL.relative_to(ROOT)} does not exist: the back-test is registered, not run")
    u = json.loads(UNSEAL.read_text())
    if not re.fullmatch("[0-9a-f]{40}", str(u.get("merge_commit", ""))):
        raise SealedError("the unseal record names no merge commit for the pre-registration")
    changed = [f for f, h in frozen_hashes().items() if u.get("sha256", {}).get(f) != h]
    if changed:
        raise SealedError(f"files differ from the frozen ones: {', '.join(changed)}")
    return u


def check(ccn: str, file_year: int) -> None:
    if sealed(ccn, file_year):
        open_seal()
