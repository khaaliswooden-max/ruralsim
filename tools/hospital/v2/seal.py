"""What hospital back-test v2 may not see before its looks (D-217): any cost report beginning in FY2025 or later.

v1's seal was opened by its own run, so it no longer stops anyone reading FY2025. This one does. The mirror may
hash a sealed file as bytes and, for `--check` only, read the filing list (dates and status, no figures).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[3]
REG = ROOT / "validation" / "backtest" / "cah_v2"
UNSEAL = REG / "UNSEAL.json"
FIRST_YEAR, LAST_OPEN_YEAR, TARGETS = 2011, 2024, (2025, 2026)
FROZEN_FILES = ("validation/backtest/cah_v2/PREREGISTRATION.md", "validation/backtest/cah_v2/FORECASTS_FY2025.csv",
                "tools/hospital/v2/seal.py", "tools/hospital/v2/data.py", "tools/hospital/v2/engine.py", "tools/hospital/v2/params.json",
                "tools/hospital/v2/score.py", "tools/hospital/v2/run_backtest.py", "data/hospital/cah_panel_v2.csv",
                # v1 code and numbers that v2 reads: channel definitions, the hospital filter, the fitted v1 engine
                "tools/hospital/panel.py", "tools/hospital/engine.py", "tools/hospital/params.json", "tools/hospital/seal.py", "tools/mirror_cost_reports.py")


class SealedError(RuntimeError):
    """Raised when code asks for a sealed year."""


def digest(b: bytes) -> str:
    return hashlib.sha256(b.replace(b"\r\n", b"\n")).hexdigest()


def frozen_hashes() -> dict[str, str]:
    """Line endings are normalised so a Windows checkout hashes the same."""
    return {f: digest((ROOT / f).read_bytes()) for f in FROZEN_FILES}


def changed_since(merge_commit: str) -> list[str]:
    """Frozen files that differ from the merge itself. A record written later cannot vouch for a later edit."""
    out = []
    for f, h in frozen_hashes().items():
        r = subprocess.run(["git", "-C", str(ROOT), "show", f"{merge_commit}:{f}"], capture_output=True)
        if r.returncode or digest(r.stdout) != h:
            out.append(f)
    return out


def open_seal(year: int) -> dict:
    """The unseal record names the merge that approved it, this year, and every frozen file as it is on disk."""
    if not UNSEAL.exists():
        raise SealedError(f"{UNSEAL.relative_to(ROOT) if UNSEAL.is_relative_to(ROOT) else UNSEAL} does not exist: v2 is registered, not run")
    u = json.loads(UNSEAL.read_text())
    if not re.fullmatch("[0-9a-f]{40}", str(u.get("merge_commit", ""))):
        raise SealedError("the unseal record names no merge commit for the pre-registration")
    if year not in u.get("years", []) or year not in TARGETS:
        raise SealedError(f"FY{year} is not named in the unseal record")
    changed = [f for f, h in frozen_hashes().items() if u.get("sha256", {}).get(f) != h]
    if changed:
        raise SealedError(f"files differ from the frozen ones: {', '.join(changed)}")
    return u


def check(year: int) -> None:
    if year > LAST_OPEN_YEAR:
        open_seal(year)
