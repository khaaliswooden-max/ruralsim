"""Turn cost-report rows into the four tested channels, and refuse sealed rows (D-212)."""
from __future__ import annotations

import pathlib

import numpy as np
import pandas as pd

from tools.hospital import seal

PANEL = seal.ROOT / "data" / "hospital" / "cah_panel_dev.csv"
CHANNELS = {"operating_margin": "points", "days_cash_on_hand": "days", "acute_days": "days a year", "swing_days": "days a year"}
CLIP = {"operating_margin": (-50.0, 50.0), "days_cash_on_hand": (0.0, 730.0)}
FULL_YEAR = (350, 380)
OPEX_SIZE = (20e6, 40e6)  # rounded near the FY2022 development terciles; fixed here


def load(path: pathlib.Path = PANEL) -> pd.DataFrame:
    p = pd.read_csv(path, dtype={"ccn": str})
    for ccn, y in zip(p.ccn, p.file_year):
        seal.check(ccn, int(y))
    return p


def channels(p: pd.DataFrame) -> pd.DataFrame:
    """Full-year reports only, one per hospital and file year, with the four channels and the drivers."""
    f = p[p.days_in_period.between(*FULL_YEAR)].sort_values("period_end").drop_duplicates(["ccn", "file_year"], keep="last").copy()
    z = lambda c: f[c].fillna(0.0)
    year = 365.0 / f.days_in_period
    rev = (f.net_patient_revenue + z("other_income_total") - z("contributions") - z("investment_income")
           - z("government_appropriations") - z("covid_phe_funding"))
    ok = (f.net_patient_revenue > 0) & (rev > 0) & (f.operating_expense > 0)
    f["operating_margin"] = ((rev - f.operating_expense) / rev * 100).where(ok)
    daily = (f.operating_expense - z("depreciation")) / f.days_in_period
    has_balance = f.cash.notna() | f.temporary_investments.notna()
    f["days_cash_on_hand"] = ((z("cash") + z("temporary_investments") + z("investments")) / daily).where((daily > 0) & has_balance)
    f["acute_days"] = f.acute_days * year
    hidden = f.suppressed_1_to_10.fillna("").str.contains("swing")
    f["swing_days"] = ((z("swing_snf_days") + z("swing_nf_days")) * year).where(~hidden)
    for c, (lo, hi) in CLIP.items():
        f[c] = f[c].clip(lo, hi)
    f["log_opex"] = np.log(f.operating_expense.where(f.operating_expense > 0) * year)
    f["cash_flow_days"] = ((f.net_income + z("depreciation")) / f.operating_expense * 365).where(ok).clip(-150, 150)
    f["covid_days"] = (z("covid_phe_funding") / f.operating_expense * 365).where(ok).clip(0, 150)
    f["size"] = pd.cut(f.operating_expense * year, [-np.inf, *OPEX_SIZE, np.inf], labels=["small", "middle", "large"], right=False).astype(str)
    return f


def wide(f: pd.DataFrame, col: str) -> pd.DataFrame:
    return f.pivot(index="ccn", columns="file_year", values=col)
