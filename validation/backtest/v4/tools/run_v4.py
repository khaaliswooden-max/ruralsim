"""Back-test v4: run and score the deterministic water interval once (D-233).

    python -m validation.backtest.v4.tools.run_v4

Everything scored here is fixed by PREREGISTRATION.md §5 to §7. The runner refuses to start unless
the registration is on main, the engine files are the registered ones and no result exists.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import json
import math
import subprocess
from pathlib import Path

import yaml

from tools.engines.ai_infra import data, physics_exact

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[2]
RESULTS = HERE / "RESULTS.json"
HOURS = 8766
SITE_SHARE = 0.70
DATA_HOST = "https://data.ruralsim.io"


class Refused(Exception):
    pass


def interval(weather, mwh: float, cooling: str, cfg: dict) -> tuple[float, float]:
    """Engine low and high, m3 per year, with the site's heat fixed to its reported electricity (§5.4)."""
    c = copy.deepcopy(cfg)
    c["load"]["pue"] = [1.0, 1.0]
    c["load"]["facility_load_factor"] = [1.0, 1.0]
    b = physics_exact.water(weather, mwh / HOURS, cooling, None, None, c)["model_box"]["annual_withdrawal_m3"]
    return b["low"], b["high"]


def simple_rule_ratio(v2_sites: dict) -> float:
    """m3 per MWh, pooled over the two v2 water sites, 2014-2020 (§7)."""
    m3 = mwh = 0.0
    for s in v2_sites["scored_sites"]:
        for w in s["observed"].get("W1_water") or []:
            if 2014 <= w["year"] <= 2020:
                m3 += w["m3"]
                mwh += s["load"]["operator_disclosed_mwh"][w["year"]] if "load" in s else \
                    s["before"]["load"]["operator_disclosed_mwh"][w["year"]]
    return m3 / mwh


def score_year(observed: float, low: float, high: float, center: float) -> dict:
    """One site-year: the engine's verdict and the simple rule's, at the same high-to-low ratio."""
    if low > 0:
        k = math.sqrt(high / low)
        rule = [center / k, center * k]
        rule_ok = rule[0] <= observed <= rule[1]
    else:
        rule, rule_ok = None, True          # an interval from zero earns no credit over the rule (§7)
    verdict = "PASS" if low <= observed <= high else ("MISS, engine too high" if observed < low else "MISS, engine too low")
    return {"low_m3": low, "high_m3": high, "verdict": verdict,
            "observed_over_high": observed / high if high else None, "observed_over_low": observed / low if low else None,
            "rule_m3": rule, "rule_right": rule_ok}


def grade(sites: list[dict]) -> dict:
    """§6: all three conditions, or the test misses."""
    for s in sites:
        n = sum(y["verdict"] == "PASS" for y in s["years"])
        s["years_passed"], s["years_scored"] = n, len(s["years"])
        s["verdict"] = "PASS" if n / len(s["years"]) >= SITE_SHARE - 1e-9 else "MISS"
    ys = [y for s in sites for y in s["years"]]
    engine, rule = sum(y["verdict"] == "PASS" for y in ys), sum(y["rule_right"] for y in ys)
    passed = sum(s["verdict"] == "PASS" for s in sites)
    explicit = sum(s["verdict"] == "PASS" for s in sites if s["cooling_wording"] == "explicit")
    cond = {"at_most_one_site_misses": len(sites) >= 6 and len(sites) - passed <= 1,
            "two_explicit_sites_pass": explicit >= 2, "beats_simple_rule": engine > rule}
    return {"verdict": "PASS" if all(cond.values()) else "MISS", "conditions": cond, "sites_passed": passed,
            "sites_scored": len(sites), "explicit_sites_passed": explicit, "site_years": len(ys),
            "engine_site_years_right": engine, "simple_rule_site_years_right": rule,
            "grade": "PLAUSIBLE, for the §6 statement only" if all(cond.values()) else "SPECULATIVE"}


def _git(*a) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True).stdout.strip()


def preflight(sites: dict) -> str:
    if RESULTS.exists():
        raise Refused("v4 has already run; it is never rerun (§8)")
    if data.BASE != DATA_HOST:
        raise Refused(f"data host is {data.BASE}, not {DATA_HOST}")
    for f, want in sites["frozen"].items():
        if hashlib.sha256((ROOT / f).read_bytes()).hexdigest() != want:
            raise Refused(f"{f} is not the registered version")
    for f in ("PREREGISTRATION.md", "sites.yaml", "tools/run_v4.py"):
        rel = (HERE / f).relative_to(ROOT).as_posix()
        try:
            same = _git("rev-parse", f"origin/main:{rel}") == _git("hash-object", rel)
        except subprocess.CalledProcessError:
            same = False
        if not same:
            raise Refused(f"{rel} is not the version on main")
    return _git("rev-parse", "origin/main")


def main() -> None:
    reg = yaml.safe_load((HERE / "sites.yaml").read_text())
    commit = preflight(reg)
    cfg = yaml.safe_load((ROOT / "tools/engines/ai_infra/params/assumed.yaml").read_text())
    ratio = simple_rule_ratio(yaml.safe_load((HERE.parent / "v2" / "sites.yaml").read_text()))
    weather = {s["id"]: data.power_daily(s["fips5"]) for s in reg["scored_sites"]}   # every input first
    for k, w in weather.items():
        if w[["t2m_c", "t2mwet_c"]].isna().any().any():
            raise Refused(f"{k}: gaps in the weather record")
    out = []
    for s in reg["scored_sites"]:
        ys = []
        for y in s["years"]:
            lo, hi = interval(weather[s["id"]], y["mwh"], s["cooling"], cfg)
            ys.append({**y, **score_year(y["m3"], lo, hi, ratio * y["mwh"])})
        out.append({**{k: s[k] for k in ("id", "fips5", "county", "site", "cooling", "cooling_wording")}, "years": ys})
    res = {"backtest": "v4", "decision": "D-233", "registration_commit": commit,
           "run_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "data_host": data.BASE, "frozen": reg["frozen"], "simple_rule_m3_per_mwh": ratio,
           "summary": grade(out), "sites": out,
           "not_scored": reg["not_selected"],
           "label": "Simulated, screening-grade results with assumed parameters. Decision support, not a finding."}
    RESULTS.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res["summary"], indent=1))


if __name__ == "__main__":
    main()
