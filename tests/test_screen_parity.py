"""The county screen's JavaScript (site/screen-calc.js) against fiscal_exact.py, to the cent (D-128)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.engines.ai_infra import fiscal, fiscal_exact as fx, fiscal_ranges

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node not installed")

ASSESS = fiscal.reference()["states"]["TX"]["assessment"]
P = fiscal_ranges.params()
ASSUMED = {"capex_usd_per_mw_it": P["investment"]["capex_usd_per_mw_it"],
           "real_property_share": P["split"]["real_property_share"],
           "appraisal_real_to_cost": P["appraisal"]["real_to_cost"],
           "appraisal_equipment_to_cost_new": P["appraisal"]["equipment_to_cost_new"],
           "equipment_annual_depreciation": P["equipment"]["annual_depreciation"],
           "equipment_value_floor": P["equipment"]["value_floor"],
           "equipment_refresh_years": P["equipment"]["refresh_years"]}
CASES = [  # mw, investment, years, alpha, Y, rate
    (100, None, 10, 0.0, 0, 0.452647), (100, None, 10, 0.5, 7, 1.1425), (6.5, None, 15, 1.0, 10, 0.8024),
    (300, 2.5e9, 20, 0.25, 5, 0.3994), (1, None, 1, 0.0, 0, 0.0612)]
SCHEDS = [[1.0, 1.0, 1.0, 0.8, 0.6, 0.0, 0.4, 0.2, 0.1, 0.0], [0.5] * 10]


def js(payload):
    code = ("import * as c from './site/screen-calc.js';\n"
            "const P = JSON.parse(process.argv[1]); const out = [];\n"
            "for (const k of P.cases) { const b = c.box(P.assumed, {mw: k[0], investment: k[1]});\n"
            "  out.push({u: c.unitBounds(b, k[2], P.a, k[5], k[3], k[4]), p: c.precedentBounds(b, k[2], P.a, k[5], P.s),\n"
            "            j: c.jetiBounds(b, k[2], P.a, k[5] * 0.6, k[5] * 0.4, [0.5, 0.75], 10),\n"
            "            y: c.siteYear(b, k[2], P.a, {low: 1.19, high: 2.82})}); }\n"
            "console.log(JSON.stringify(out));\n")
    r = subprocess.run([NODE, "--input-type=module", "-e", code, json.dumps(payload)], cwd=ROOT,
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def test_js_matches_python_to_the_cent():
    out = js({"cases": CASES, "assumed": ASSUMED, "a": ASSESS, "s": SCHEDS})
    for (mw, inv, H, alpha, Y, rate), o in zip(CASES, out):
        inputs = fiscal_ranges._inputs(mw, inv, ASSESS, ASSESS["source"])
        b = fx.box(inputs)
        lo, hi, _, _ = fx.bounds(b, H, ASSESS, rate, alpha, Y)
        assert abs(o["u"]["low"] - lo) < 0.005 and abs(o["u"]["high"] - hi) < 0.005
        plo, phi = fx.precedent_bounds(b, H, ASSESS, rate, [tuple(s) for s in SCHEDS])
        assert abs(o["p"]["low"] - plo) < 0.005 and abs(o["p"]["high"] - phi) < 0.005
        jlo, jhi = fx.jeti_bounds(b, H, ASSESS, rate * 0.6, rate * 0.4, [0.5, 0.75], 10)
        assert abs(o["j"]["low"] - jlo) < 0.005 and abs(o["j"]["high"] - jhi) < 0.005
        vlo = min(min(fx.values(c, H, ASSESS)) for c in fx.corners(b))
        vhi = max(max(fx.values(c, H, ASSESS)) for c in fx.corners(b))
        assert abs(o["y"]["value"]["low"] - vlo) < 0.005 and abs(o["y"]["value"]["high"] - vhi) < 0.005
        assert abs(o["y"]["levy"]["high"] - vhi * 2.82 / 100) < 0.005
