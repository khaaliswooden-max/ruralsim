# Evidence checklist

The working checklist for Khaalis's evidence brief of 2026-12-22: raise RuralSim's evidence, not its
feature count. Updated in the pull request that changes a line. An honest miss is a success; a pass the
engine could not have failed is a failure.

## Status

- [x] Stage 1 · full test suite on every pull request (D-131)
- [x] Stage 1 · `test_publish_world.py` skips instead of ending the run (D-131)
- [x] Stage 1 · LIMITS §7 corrected (D-131)
- [x] Stage 2 · provenance table for the 21 RQLI indicators, with code lines (D-132)
- [x] Stage 2 · FCC broadband, all fixed technologies, replaces assumed bandwidth; broadband cost withdrawn to missing (D-138)
- [x] Stage 2 · SDWIS replaces the missing water-violation indicator: known for 28% to 89% of households, so reported and not scored (D-133, D-136)
- [x] Stage 2 · EIA-861 reliability replaces assumed outage hours: scored in two pilots, reported in Wilcox (58%), missing in Chautauqua; longest outage withdrawn to missing (D-134)
- [x] Stage 2 · synthetic households kept inside their county: 8% to 61% of them were not (D-135)
- [x] Stage 2 · households placed by Census population instead of mapped buildings (D-136)
- [x] Stage 2 · primary care and obstetric destinations separated from the nearest hospital (D-137)
- [x] Stage 2 · energy bills from DOE LEAD; essentials share and supply hours withdrawn to missing (D-139)
- [x] Stage 2 · a constraint nobody tested is no longer recorded as passed; two cards no longer depend on sample size (D-140)
- [x] Stage 2 · eight live cards rerun as new ledger records; one verdict changed, EXP-0002 met to not met (`experiments/RERUN_OBSERVED_BASELINES_2026-12-22.md`)
- [x] Stage 3 · CMS 2552-10 mirror: source, vintage, sha256, defects recorded
- [x] Stage 3 · hospital engine specified (`specs/hospital_engine_spec.yaml`)
- [x] Stage 3 · back-test pre-registered, held-out years sealed, bad engine shown to fail
- [x] Stage 3 · an independent reviewer has tried to break the pre-registration: 12 findings, 5 fixed, 7 disclosed or corrected (`validation/backtest/cah_v1/REVIEW.md`)
- [x] **STOP** · Khaalis merges the pre-registration before anything is scored
- [x] Stage 4 · frozen, run once, misses published first: three miss, one passes thinly (D-213, `validation/backtest/cah_v1/RESULTS_2026-12-22.md`)
- [x] Stage 5 · evidence view and hospital scenario view, worst-off tenth first (D-214, `/evidence`)
- [x] Hospital back-test v2 · pre-registered on fiscal 2025 and 2026, new seal, 2025 forecasts committed (D-219, `validation/backtest/cah_v2`)
- [ ] **STOP** · Khaalis merges the v2 pre-registration before anything is scored
- [ ] Hospital back-test v2 · first look, when fiscal 2025 is complete (about spring 2027)
- [ ] Hospital back-test v2 · second look, when fiscal 2026 is complete (about spring 2028)

## Before and after

| Measure | Before (`968ed4e`) | After stage 1 | After stage 4 | After stage 5 |
|---|---|---|---|---|
| Distinct tests run on every pull request | 0 (46 paid-access and 1 parity test on path filters) | 602 | 658 | 673 |
| Test files that contributed no test | 2 of 28 | 0 of 29 | 0 of 32 | 0 of 33 |
| Held-out comparisons scored by a method that could fail | 27 (24 water site-years, 3 rate events; v1 and v2) | 27 | 10,375 (27, and 10,348 hospital-years by channel; far fewer independent, since each hospital counts up to eight times) | 10,375 |
| Channels tested by a method that could fail | 2 (water, rates); the grid "passes" could not fail (D-211) | 2 | 6 (adds margin, days cash, swing days: missed; acute days: passed) | 6; service-line loss is shown but untested |

Indicators per scored pilot (of 21), from `docs/RQLI_PROVENANCE.md`:

| | Observed | Derived | Assumed | Definition | Missing |
|---|---|---|---|---|---|
| Before stage 2 | 0 | 5 | 9 | 1 | 6 |
| After SDWIS (D-133) | 1 (not scored) | 5 | 9 | 1 | 5 |
| After EIA-861 (D-134): Wilcox, Teton, McDowell | 2 (outages scored in Teton and McDowell only) | 5 | 7 | 1 | 6 |
| After EIA-861 (D-134): Chautauqua | 1 (not scored) | 5 | 7 | 1 | 7 |
| After care destinations (D-137): Wilcox, Teton, McDowell | 2 | 6 | 7 | 1 | 5 |
| After care destinations (D-137): Chautauqua | 1 | 6 | 7 | 1 | 6 |
| After FCC broadband (D-138): Wilcox, Teton, McDowell | 2 | 9 | 3 | 1 | 6 |
| After FCC broadband (D-138): Chautauqua | 1 | 9 | 3 | 1 | 7 |
| **End of stage 2 (D-139): Wilcox, Teton, McDowell** | 2 | 10 | 0 | 1 | 8 |
| **End of stage 2 (D-139): Chautauqua** | 1 | 10 | 0 | 1 | 9 |
